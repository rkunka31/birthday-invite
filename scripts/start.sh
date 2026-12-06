#!/usr/bin/env bash
# Start the remote server. Extra options pass through, e.g. --demo or --host 0.0.0.0
cd "$(dirname "$0")/.."
command -v termux-wake-lock >/dev/null && termux-wake-lock
exec python3 -m remote "$@"
