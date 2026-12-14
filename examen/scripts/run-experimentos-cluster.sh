#!/usr/bin/env bash
set -euo pipefail

# Barrido experimental en el clúster real k3s + NFS + GHCR (Parte 3 del Examen):
#   Estrategias: block y lpt
#   Paralelismo: 1, 2, 4, 8
#   Repeticiones: 3 (total = 24 ejecuciones, completions = 16 sobre las 5,000 fotos de Stanford Dogs)
# Salida: examen/tiempos-cluster.csv

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
EXAM_DIR="${ROOT_DIR}/examen"
CSV_OUT="${EXAM_DIR}/tiempos-cluster.csv"
DETAILS_DIR="${EXAM_DIR}/evidencias/detalles"
mkdir -p "${DETAILS_DIR}"

STRATEGIES=(block lpt)
PARALLELISMS=(1 2 4 8)
REPS=(1 2 3)
COMPLETIONS=16
MAX_IMAGES=5000

KCTL() { docker exec k3s-lider kubectl "$@"; }

if [ "${RESUME:-0}" != "1" ] || [ ! -f "${CSV_OUT}" ]; then
  echo "strategy,parallelism,repetition,completions,num_images,errors,wall_seconds,throughput_img_s,mean_compute_s,max_compute_s,min_compute_s,imbalance,mean_list_s,startup_overhead_s,slowest_index,fastest_index,job_start,job_completion" > "${CSV_OUT}"
fi

run_idx=0
total_runs=$(( ${#STRATEGIES[@]} * ${#PARALLELISMS[@]} * ${#REPS[@]} ))

for strategy in "${STRATEGIES[@]}"; do
  for p in "${PARALLELISMS[@]}"; do
    for rep in "${REPS[@]}"; do
      run_idx=$((run_idx + 1))
      if [ "${RESUME:-0}" = "1" ] && grep -q "^${strategy},${p},${rep}," "${CSV_OUT}"; then
        echo "[${run_idx}/${total_runs}] Omitiendo ${strategy} p=${p} rep=${rep} (ya registrada)"
        continue
      fi

      JOB_NAME="k3s-${strategy}-p${p}-r${rep}"
      KCTL delete job "${JOB_NAME}" --ignore-not-found=true --wait=true >/dev/null 2>&1 || true
      docker exec k3s-lider bash -c "rm -rf /srv/datos/salida/exp && mkdir -p /srv/datos/salida/exp && chmod 777 /srv/datos/salida/exp"

      python3 -c '
import sys
from pathlib import Path
tpl = Path(sys.argv[1]).read_text()
vals = {
    "JOB_NAME": sys.argv[2],
    "COMPLETIONS": sys.argv[3],
    "PARALLELISM": sys.argv[4],
    "STRATEGY": sys.argv[5],
    "INPUT_DIR": "/data/entrada/images/Images",
    "OUTPUT_DIR": "/data/salida/exp",
    "MAX_IMAGES": sys.argv[6],
    "SAVE_EDGES": "0",
    "FAIL_INDEX": "-1",
    "IMAGE_PULL_POLICY": "IfNotPresent",
}
for k, v in vals.items():
    tpl = tpl.replace("${" + k + "}", v)
print(tpl)
' "${EXAM_DIR}/manifiestos/job-cluster.yaml" "${JOB_NAME}" "${COMPLETIONS}" "${p}" "${strategy}" "${MAX_IMAGES}" \
        | docker exec -i k3s-lider kubectl apply -f - >/dev/null

      echo "[${run_idx}/${total_runs}] Ejecutando ${JOB_NAME} (strategy=${strategy}, p=${p}, rep=${rep}, fotos=${MAX_IMAGES} por NFS)..."
      KCTL wait --for=condition=complete --timeout=600s "job/${JOB_NAME}" >/dev/null
      sleep 0.5

      JOB_JSON=$(KCTL get job "${JOB_NAME}" -o json)
      rm -rf /tmp/k3s_exp_out && mkdir -p /tmp/k3s_exp_out
      docker cp k3s-lider:/srv/datos/salida/exp/. /tmp/k3s_exp_out/ >/dev/null
      python3 "${ROOT_DIR}/app/merge.py" /tmp/k3s_exp_out >/dev/null

      if [ "${p}" -eq 4 ] && [ "${rep}" -eq 1 ]; then
        cp /tmp/k3s_exp_out/summary.json "${DETAILS_DIR}/summary-${strategy}-p4.json"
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
throughput = s["total_images"] / wall
startup = max(0.0, s["first_worker_start_epoch"] - t_start)

fields = [
    strategy,
    str(p),
    str(rep),
    str(comp),
    str(s["total_images"]),
    str(s["total_errors"]),
    f"{wall:.3f}",
    f"{throughput:.2f}",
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
' "${JOB_JSON}" /tmp/k3s_exp_out/summary.json "${strategy}" "${p}" "${rep}" "${COMPLETIONS}")

      echo "${ROW}" >> "${CSV_OUT}"
      echo "    -> ${ROW}"
      rm -rf /tmp/k3s_exp_out
      KCTL delete job "${JOB_NAME}" --ignore-not-found=true --wait=true >/dev/null 2>&1 || true
    done
  done
done

echo "[run-experimentos-cluster] Barrido de ${total_runs} ejecuciones completado: ${CSV_OUT}"
