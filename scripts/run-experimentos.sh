#!/usr/bin/env bash
set -euo pipefail

# Barrido automatizado de 36 experimentos (Fase 3):
#   3 estrategias (block, cyclic, lpt) x 4 paralelismos (1, 2, 4, 8) x 3 repeticiones
#   Siempre con completions=16 sobre las fotos definidas en datos/dataset.env (5,000 Stanford Dogs).
# Genera resultados/tiempos.csv sin intervención manual.

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
source "${ROOT_DIR}/datos/dataset.env"

RESULTS_DIR="${ROOT_DIR}/resultados"
DETAILS_DIR="${RESULTS_DIR}/detalles"
CSV_OUT="${RESULTS_DIR}/tiempos.csv"
mkdir -p "${RESULTS_DIR}" "${DETAILS_DIR}"

STRATEGIES=(block cyclic lpt)
PARALLELISMS=(1 2 4 8)
REPS=(1 2 3)
COMPLETIONS=16

if [ "${RESUME:-0}" != "1" ] || [ ! -f "${CSV_OUT}" ]; then
  echo "strategy,parallelism,repetition,completions,num_images,errors,wall_seconds,mean_compute_s,max_compute_s,min_compute_s,imbalance,mean_list_s,startup_overhead_s,slowest_index,fastest_index,job_start,job_completion" > "${CSV_OUT}"
fi

run_idx=0
total_runs=$(( ${#STRATEGIES[@]} * ${#PARALLELISMS[@]} * ${#REPS[@]} ))

for strategy in "${STRATEGIES[@]}"; do
  for p in "${PARALLELISMS[@]}"; do
    for rep in "${REPS[@]}"; do
      run_idx=$((run_idx + 1))
      if [ "${RESUME:-0}" = "1" ] && grep -q "^${strategy},${p},${rep}," "${CSV_OUT}"; then
        echo "[${run_idx}/${total_runs}] Omitiendo ${strategy} p=${p} rep=${rep} (ya registrada en tiempos.csv)"
        continue
      fi
      export JOB_NAME="bordes-${strategy}-p${p}-r${rep}"
      export COMPLETIONS="${COMPLETIONS}"
      export PARALLELISM="${p}"
      export STRATEGY="${strategy}"
      export INPUT_DIR="/data/entrada/${INPUT_SUBDIR}"
      export OUTPUT_DIR="/data/salida/exp"
      export MAX_IMAGES="${MAX_IMAGES}"
      export SAVE_EDGES="0"
      export FAIL_INDEX="-1"

      rm -rf "${ROOT_DIR}/datos/salida/exp"
      mkdir -p "${ROOT_DIR}/datos/salida/exp"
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

      echo "[${run_idx}/${total_runs}] Ejecutando ${JOB_NAME} (strategy=${strategy}, p=${p}, rep=${rep}, fotos=${MAX_IMAGES})..."
      kubectl apply -f "${RENDERED}" >/dev/null
      kubectl wait --for=condition=complete --timeout=600s "job/${JOB_NAME}" >/dev/null

      JOB_JSON=$(kubectl get job "${JOB_NAME}" -o json)
      python3 "${ROOT_DIR}/app/merge.py" "${ROOT_DIR}/datos/salida/exp" >/dev/null

      # Guardar muestra detallada de p=4, rep=1 por estrategia para análisis de correlación y desbalance por índice
      if [ "${p}" -eq 4 ] && [ "${rep}" -eq 1 ]; then
        cp "${ROOT_DIR}/datos/salida/exp/summary.json" "${DETAILS_DIR}/summary-${strategy}-p4.json"
        cp "${ROOT_DIR}/datos/salida/exp/resultados.csv" "${DETAILS_DIR}/resultados-${strategy}-p4.csv"
      fi

      ROW=$(python3 -c '
import json, sys
from datetime import datetime
from pathlib import Path

job = json.loads(sys.argv[1])
s = json.loads(Path(sys.argv[2]).read_text())
strategy, p, rep, comp = sys.argv[3], int(sys.argv[4]), int(sys.argv[5]), int(sys.argv[6])

st = job["status"]["startTime"]
ct = job["status"]["completionTime"]
t_start = datetime.fromisoformat(st.replace("Z", "+00:00")).timestamp()
t_end = datetime.fromisoformat(ct.replace("Z", "+00:00")).timestamp()
wall = max(0.001, t_end - t_start)
startup = max(0.0, s["first_worker_start_epoch"] - t_start)

fields = [
    strategy,
    str(p),
    str(rep),
    str(comp),
    str(s["total_images"]),
    str(s["total_errors"]),
    f"{wall:.3f}",
    "{:.4f}".format(s["mean_compute_seconds"]),
    "{:.4f}".format(s["max_compute_seconds"]),
    "{:.4f}".format(s["min_compute_seconds"]),
    "{:.4f}".format(s["load_imbalance"]),
    "{:.4f}".format(s["mean_list_seconds"]),
    f"{startup:.3f}",
    str(s["slowest_task"]["index"]),
    str(s["fastest_task"]["index"]),
    st,
    ct,
]
print(",".join(fields))
' "${JOB_JSON}" "${ROOT_DIR}/datos/salida/exp/summary.json" "${strategy}" "${p}" "${rep}" "${COMPLETIONS}")

      echo "${ROW}" >> "${CSV_OUT}"
      echo "    -> ${ROW}"

      kubectl delete job "${JOB_NAME}" --ignore-not-found=true >/dev/null 2>&1 || true
    done
  done
done

echo "[run-experimentos] Barrido de ${total_runs} ejecuciones completado: ${CSV_OUT}"
