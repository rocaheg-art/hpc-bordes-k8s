#!/usr/bin/env bash
set -euo pipefail

# Crea el clúster kind (1 control-plane + 3 workers) y carga la imagen bordes:1.0
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
export DATA_DIR="${ROOT_DIR}/datos"

KIND_BIN="${KIND_BIN:-$(command -v kind || true)}"
if [ -z "${KIND_BIN}" ] && [ -x "/Users/robertohernandez/Documents/Inteligencia artificial/examen/.bin/kind" ]; then
  KIND_BIN="/Users/robertohernandez/Documents/Inteligencia artificial/examen/.bin/kind"
fi
if [ -z "${KIND_BIN}" ]; then
  echo "ERROR: kind no encontrado en PATH" >&2
  exit 1
fi

mkdir -p "${DATA_DIR}/entrada" "${DATA_DIR}/salida"

GENERATED_CFG="${ROOT_DIR}/k8s/kind-config.generated.yaml"
if command -v envsubst >/dev/null 2>&1; then
  envsubst < "${ROOT_DIR}/k8s/kind-config.yaml" > "${GENERATED_CFG}"
else
  python3 -c '
import os, sys
from pathlib import Path
src = Path(sys.argv[1]).read_text()
dst = src.replace("${DATA_DIR}", os.environ["DATA_DIR"])
Path(sys.argv[2]).write_text(dst)
' "${ROOT_DIR}/k8s/kind-config.yaml" "${GENERATED_CFG}"
fi

if "${KIND_BIN}" get clusters | grep -qx "hpc-bordes"; then
  echo "[crear-cluster] Eliminando cluster previo hpc-bordes..."
  "${KIND_BIN}" delete cluster --name hpc-bordes
fi

echo "[crear-cluster] Creando cluster kind hpc-bordes (1 control-plane + 3 workers, K8s v1.33.1)..."
"${KIND_BIN}" create cluster --config "${GENERATED_CFG}" --wait 120s

echo "[crear-cluster] Cargando imagen bordes:1.0 en los nodos del cluster..."
if ! "${KIND_BIN}" load docker-image bordes:1.0 --name hpc-bordes; then
  echo "[crear-cluster] Fallback: importando bordes:1.0 via ctr en cada nodo (containerd v2 en K8s 1.33+)..."
  TMP_IMG="/tmp/bordes-1.0.tar"
  docker save bordes:1.0 -o "${TMP_IMG}"
  for node in $("${KIND_BIN}" get nodes --name hpc-bordes); do
    docker exec -i "${node}" ctr --namespace=k8s.io images import - < "${TMP_IMG}"
  done
  rm -f "${TMP_IMG}"
fi

echo "[crear-cluster] Nodos listos:"
kubectl get nodes -o wide
