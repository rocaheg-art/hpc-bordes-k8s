#!/usr/bin/env bash
set -euo pipefail

# Prueba de tolerancia a fallos con backoffLimitPerIndex (Fase 3)
# Provoca fallo (exit 1) en el primer intento del índice 3 y documenta el reintento aislado.
ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "${ROOT_DIR}/datos/dataset.env"

export JOB_NAME="bordes-fallo"
export COMPLETIONS="8"
export PARALLELISM="4"
export STRATEGY="cyclic"
export INPUT_DIR="/data/entrada/${INPUT_SUBDIR}"
export OUTPUT_DIR="/data/salida/fallo"
export MAX_IMAGES="400"
export SAVE_EDGES="0"
export FAIL_INDEX="3"

mkdir -p "${ROOT_DIR}/resultados"
rm -rf "${ROOT_DIR}/datos/salida/fallo"
mkdir -p "${ROOT_DIR}/datos/salida/fallo"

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

echo "[test-fallos] Lanzando Job ${JOB_NAME} con FAIL_INDEX=${FAIL_INDEX} y backoffLimitPerIndex=2..."
kubectl apply -f "${RENDERED}"
kubectl wait --for=condition=complete --timeout=180s "job/${JOB_NAME}"

echo "[test-fallos] Guardando evidencias de kubectl get pods y kubectl describe job..."
kubectl get pods -l "job-name=${JOB_NAME}" -o wide | tee "${ROOT_DIR}/resultados/fallos-pods.txt"
kubectl describe job "${JOB_NAME}" > "${ROOT_DIR}/resultados/fallos-describe-job.txt"
python3 "${ROOT_DIR}/app/merge.py" "${ROOT_DIR}/datos/salida/fallo"
kubectl delete job "${JOB_NAME}" --ignore-not-found=true >/dev/null 2>&1 || true
echo "[test-fallos] Evidencia guardada en resultados/fallos-describe-job.txt y resultados/fallos-pods.txt"
