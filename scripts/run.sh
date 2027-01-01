#!/usr/bin/env bash
# Bash orchestration for Linux/macOS, optional Microsoft .NET extractor.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PYTHON_BIN="${PYTHON_BIN:-python3}"
if [[ "${1:-}" == "--dotnet" ]]; then
    shift
    dotnet run --project dotnet/DataTrust.Extractor -- fixtures run/stage.json
    "$PYTHON_BIN" -m datatrust --stage run/stage.json "$@"
else
    "$PYTHON_BIN" -m datatrust "$@"
fi
