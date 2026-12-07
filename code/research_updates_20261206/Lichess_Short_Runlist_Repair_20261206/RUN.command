#!/bin/bash
set -euo pipefail
lichess_package="$(cd -- "$(dirname -- "$0")" && pwd)"
exec python3 "$lichess_package/bootstrap.py" "$@"
