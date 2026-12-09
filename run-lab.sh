#!/usr/bin/env bash
set -euo pipefail

project=$(cd -- "$(dirname -- "$0")" && pwd)
packages=(nginx prometheus prometheus-node-exporter prometheus-blackbox-exporter)
scratch=$(mktemp -d)
mkdir "$scratch/unpacked"
cd "$scratch"
apt-get download "${packages[@]}"
for package in ./*.deb; do
    dpkg-deb -x "$package" "$scratch/unpacked"
done
python3 "$project/run_lab.py" "$scratch/unpacked" "$project/incident.json"