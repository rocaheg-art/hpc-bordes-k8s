#!/usr/bin/env bash
set -euo pipefail

# Corrida de demostración (Fase 2):
# 8 tareas indexadas, 4 pods en paralelo, 400 fotos guardando bordes y generando mosaico.png
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "${ROOT_DIR}/datos/dataset.env"

export JOB_NAME="bordes-demo"
export COMPLETIONS="8"
export PARALLELISM="4"
export STRATEGY="${1:-lpt}"
export INPUT_DIR="/data/entrada/${INPUT_SUBDIR}"
export OUTPUT_DIR="/data/salida/demo"
export MAX_IMAGES="400"
export SAVE_EDGES="1"
export FAIL_INDEX="-1"

mkdir -p "${ROOT_DIR}/resultados"
rm -rf "${ROOT_DIR}/datos/salida/demo"
mkdir -p "${ROOT_DIR}/datos/salida/demo"

kubectl delete job "${JOB_NAME}" --ignore-not-found=true >/dev/null 2>&1 || true

RENDERED="/tmp/job-${JOB_NAME}.yaml"
python3 -c '
import os, sys
from pathlib import Path
tpl = Path(sys.argv[1]).read_text()
for key in ["JOB_NAME","COMPLETIONS","PARALLELISM","STRATEGY","INPUT_DIR","OUTPUT_DIR","MAX_IMAGES","SAVE_EDGES","FAIL_INDEX"]:
    tpl = tpl.replace("${" + key + "}", os.environ[key])
Path(sys.argv[2]).write_text(tpl)
' "${ROOT_DIR}/k8s/job-bordes.yaml" "${RENDERED}"

echo "[demo] Lanzando Job ${JOB_NAME} (completions=${COMPLETIONS}, parallelism=${PARALLELISM}, estrategia=${STRATEGY}, fotos=${MAX_IMAGES})..."
kubectl apply -f "${RENDERED}"
kubectl wait --for=condition=complete --timeout=180s "job/${JOB_NAME}"

echo "[demo] Distribución de pods por nodo (kubectl get pods -o wide):"
kubectl get pods -l "job-name=${JOB_NAME}" -o wide | tee "${ROOT_DIR}/resultados/demo-pods-wide.txt"

python3 "${ROOT_DIR}/app/merge.py" "${ROOT_DIR}/datos/salida/demo" --mosaic-out "${ROOT_DIR}/resultados/mosaico.png"
cp "${ROOT_DIR}/datos/salida/demo/summary.json" "${ROOT_DIR}/resultados/demo-summary.json"
echo "[demo] Mosaico guardado en ${ROOT_DIR}/resultados/mosaico.png"
