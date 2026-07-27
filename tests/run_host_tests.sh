#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/embedded-desktop-robot-pycache"

cd "$project_dir"
python3 -m unittest discover -s tests -v
(
    cd cloud/minimax-gateway
    python3 -m unittest discover -s tests -v
)
python3 -m py_compile gen_config.py cloud/minimax-gateway/app/*.py
bash -n flash.sh
git diff --check
