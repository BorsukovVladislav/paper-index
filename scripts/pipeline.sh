#!/usr/bin/env bash
# Evaluate the candidate before replacing the running API.
set -euo pipefail
cd "$(dirname "$0")/.."
export INDEX_MLFLOW_DIR="${INDEX_MLFLOW_DIR:-$HOME/paper-index-tracking}"
python scripts/setup.py
python -m coverage run --source=app -m pytest -q --disable-warnings -p no:cacheprovider
python -m coverage report --fail-under=70 | tee results/coverage.txt
docker compose build api
docker compose run --rm -T --no-deps api python -c 'from app.index import Library; Library()'
docker compose run --rm -T --no-deps api python -m app.evaluate
python scripts/track.py --promote
docker compose up -d --wait --force-recreate api
python tests/live.py
