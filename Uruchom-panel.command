#!/bin/bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
/bin/bash tools/setup-macos.sh
exec .runtime/venv/bin/python -s app.py --open "$@"
