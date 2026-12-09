import json
import pathlib
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

source = pathlib.Path(sys.argv[1]).resolve()
output = pathlib.Path(sys.argv[2]).resolve()
root = pathlib.Path(tempfile.mkdtemp(prefix="sre-portfolio-"))
processes = []
base = "http://127.0.0.1"
proxy = base + ":18480/"
prom = base + ":19090"

def config(name, value):
    path = root / name
    path.write_text(value, encoding="utf-8")
    return str(path)

def run(name, *args):
    log = (root / f"{name}.log").open("w")
    with log:
        proc = subprocess.Popen(args, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    processes.append(proc)
    return proc

def http(url):
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except OSError:
        return 0, b""

def wait(url, expected):
    for _ in range(45):
        if http(url)[0] == expected:
            return
        time.sleep(0.5)
    raise RuntimeError(f"{url} did not return {expected}; logs: {root}")

def app():
    return run("upstream", sys.executable, "-m", "http.server", "18481",
               "--bind", "127.0.0.1", "--directory", str(root / "site"))

def query(expr, start, end):
    params = urllib.parse.urlencode(dict(query=expr, start=start, end=end, step=1))
    status, data = http(f"{prom}/api/v1/query_range?{params}")
    if status != 200:
        raise RuntimeError(f"Prometheus query failed: {status}")
    return json.loads(data)["data"]["result"]

try:
    (root / "site").mkdir()
    (root / "site" / "index.html").write_text("Portfolio lab OK", encoding="utf-8")
    nginx = config("nginx.conf", """
pid nginx.pid;
error_log nginx-error.log info;
events {}
http {
    access_log nginx-access.log;
    client_body_temp_path client-body;
    proxy_temp_path proxy;
    fastcgi_temp_path fastcgi;
    uwsgi_temp_path uwsgi;
    scgi_temp_path scgi;
    server {
        listen 127.0.0.1:18480;
        location / { proxy_pass http://127.0.0.1:18481; }
    }
}
""")
    bb = config("blackbox.yml", """
modules:
  http_ok:
    prober: http
    timeout: 2s
    http:
      preferred_ip_protocol: ip4
""")
    rules = config("rules.yml", """
groups:
  - name: portfolio
    interval: 1s
    rules:
      - alert: DemoServiceDown
        expr: probe_success{job="demo_http"} == 0
        for: 3s
        labels:
          severity: warning
""")
    prom_cfg = config("prom.yml", f"""
global:
  scrape_interval: 1s
rule_files:
  - {rules}
scrape_configs:
  - job_name: node
    static_configs:
      - targets: ["127.0.0.1:19100"]
  - job_name: demo_http
    metrics_path: /probe
    params:
      module: [http_ok]
      target: ["{proxy}"]
    static_configs:
      - targets: ["127.0.0.1:19115"]
""")
    upstream = app()
    run("nginx", str(source / "usr/sbin/nginx"), "-p", str(root) + "/", "-c", nginx, "-g", "daemon off;")
    run("node", str(source / "usr/bin/prometheus-node-exporter"), "--web.listen-address=127.0.0.1:19100")
    run("blackbox", str(source / "usr/bin/prometheus-blackbox-exporter"),
        "--web.listen-address=127.0.0.1:19115", "--config.file=" + bb)
    run("prometheus", str(source / "usr/bin/prometheus"),
        "--web.listen-address=127.0.0.1:19090", "--config.file=" + prom_cfg,
        "--storage.tsdb.path=" + str(root / "data"))
    wait(proxy, 200)
    wait(prom + "/-/ready", 200)
    began = time.time()
    time.sleep(8)
    stages = {"initial": http(proxy)[0]}
    upstream.terminate()
    upstream.wait(timeout=5)
    fail_at = time.time()
    wait(proxy, 502)
    stages["outage"] = http(proxy)[0]
    time.sleep(9)
    status, data = http(prom + "/api/v1/alerts")
    if status != 200:
        raise RuntimeError("Prometheus alert query failed")
    stages["alert"] = json.loads(data)["data"]["alerts"]
    app()
    recovered_at = time.time()
    wait(proxy, 200)
    stages["recovered"] = http(proxy)[0]
    time.sleep(7)
    ended = time.time()
    stages["timeline"] = [began, fail_at, recovered_at, ended]
    stages["probe"] = query('probe_success{job="demo_http"}', began, ended)
    stages["node_up"] = query('up{job="node"}', began, ended)
    stages["cpu"] = query('100 * (1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5s])))', began, ended)
    stages["memory"] = query('100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)', began, ended)
    stages["disk"] = query('100 * (1 - node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"})', began, ended)
    stages["proxy_log"] = [line for line in (root / "nginx-error.log").read_text().splitlines() if "connect() failed" in line]
    assert [stages[k] for k in ("initial", "outage", "recovered")] == [200, 502, 200]
    assert stages["proxy_log"] and stages["probe"] and stages["node_up"]
    assert any(a["labels"]["alertname"] == "DemoServiceDown" and a["state"] == "firing" for a in stages["alert"])
    output.write_text(json.dumps(stages, indent=2), encoding="utf-8")
    print("Verified: HTTP 200 / 502 / 200, DemoServiceDown firing, Nginx connection refused")
finally:
    for proc in reversed(processes):
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
