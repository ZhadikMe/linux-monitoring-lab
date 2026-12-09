# Linux Monitoring and Recovery Lab

A local incident simulation on Ubuntu 24.04 under WSL. Nginx forwards requests to a small Python service. Blackbox Exporter probes the endpoint, Node Exporter reports host metrics, and Prometheus evaluates an availability alert.

## What the lab verifies

1. Nginx returns HTTP 200 while the service is running.
2. Stopping the upstream causes HTTP 502 and a connection refusal in the Nginx log.
3. Prometheus marks the HTTP probe as unsuccessful and the DemoServiceDown alert starts firing.
4. Restarting the upstream restores HTTP 200. The node exporter stays available throughout the incident.

The probe and system metrics distinguish an application outage from a failure of the monitoring endpoint. The script checks the expected status codes, the alert and the Nginx log before writing the report.

![Prometheus probe during the lab incident](probe-recovery.png)

## Run locally

Requires Ubuntu 24.04, Python 3, and access to the configured Ubuntu package repositories. No root privileges are needed. The script downloads and extracts packages into a temporary directory, starts local processes on loopback and stops the processes at the end.

```bash
bash run-lab.sh
```

The run writes `incident.json` with the HTTP status changes, the alert state, time series and Nginx error log entries. Ports used: 18480, 18481, 19090, 19100 and 19115. This is a standalone portfolio lab with a deliberately stopped test service.
