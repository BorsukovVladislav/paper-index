#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/setup.py
docker compose up --build --wait -d
echo 'http://127.0.0.1:8338/'
echo 'http://127.0.0.1:8338/docs'
