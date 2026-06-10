#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "[miFinca] Construyendo imagen..."
podman build -f dockerfile -t localhost/mifinca:localatest .
echo "[miFinca] ✓ localhost/mifinca:localatest"
