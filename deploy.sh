#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

APP_URL="https://mifinca.milocalhost.work/"

echo "[miFinca] Construyendo imagen local..."
"$(dirname "$0")/build.sh"

echo "[miFinca] Recreando contenedor web..."
podman compose up -d --force-recreate

echo "[miFinca] Esperando respuesta de ${APP_URL}..."
for _ in $(seq 1 30); do
  if curl -fsSI "${APP_URL}" >/tmp/mifinca-deploy-healthcheck.txt 2>/dev/null; then
    echo "[miFinca] Despliegue activo en ${APP_URL}"
    exit 0
  fi
  sleep 2
done

echo "[miFinca] No pude confirmar la URL ${APP_URL} despues del despliegue."
exit 1
