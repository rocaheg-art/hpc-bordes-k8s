#!/usr/bin/env bash
set -euo pipefail

# Mide arranque de pod en frío (sin imagen) vs caliente (con imagen en caché)
# y ejecuta la corrida de demostración de la Parte 2 (8 tareas, p=4, 400 fotos por NFS).

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
EXAM_DIR="${ROOT_DIR}/examen"
EVID_DIR="${EXAM_DIR}/evidencias"
mkdir -p "${EVID_DIR}"

KCTL() {
  docker exec k3s-lider kubectl "$@"
}

echo "[pull-test] Verificando que k3s-worker1 no tenga bordes:1.0 en caché..."
docker exec k3s-worker1 crictl rmi ghcr.io/rocaheg-art/bordes:1.0 >/dev/null 2>&1 || true

measure_pod_startup() {
  local pod_name="$1"
  local label="$2"
  KCTL delete pod "${pod_name}" --ignore-not-found=true >/dev/null 2>&1 || true

  local t0
  t0=$(python3 -c 'import time; print(f"{time.time():.4f}")')
  cat <<EOF | docker exec -i k3s-lider kubectl apply -f - >/dev/null
apiVersion: v1
kind: Pod
metadata:
  name: ${pod_name}
spec:
  nodeName: k3s-worker1
  restartPolicy: Never
  containers:
    - name: probe
      image: ghcr.io/rocaheg-art/bordes:1.0
      imagePullPolicy: IfNotPresent
      command: ["python", "-c", "import time; print('STARTED_EPOCH=' + str(time.time()))"]
      volumeMounts:
        - name: datos-nfs
          mountPath: /data
  volumes:
    - name: datos-nfs
      persistentVolumeClaim:
        claimName: pvc-datos-nfs
EOF

  # Esperar a que termine el pod
  for _ in $(seq 1 120); do
    phase=$(KCTL get pod "${pod_name}" -o jsonpath='{.status.phase}' 2>/dev/null || echo "")
    [ "${phase}" = "Succeeded" ] && break
    [ "${phase}" = "Failed" ] && { KCTL describe pod "${pod_name}"; exit 1; }
    sleep 0.5
  done
  local t1
  t1=$(python3 -c 'import time; print(f"{time.time():.4f}")')

  local pod_json pod_log
  pod_json=$(KCTL get pod "${pod_name}" -o json)
  pod_log=$(KCTL logs "${pod_name}")
  if [ "${label}" = "cold" ]; then
    KCTL describe pod "${pod_name}" > "${EVID_DIR}/pull-frio-events.txt"
  else
    KCTL describe pod "${pod_name}" > "${EVID_DIR}/pull-caliente-events.txt"
  fi

  python3 -c '
import json, sys
from datetime import datetime

label, t0, t1 = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
pod = json.loads(sys.argv[4])
log = sys.argv[5]
cs = pod["status"]["containerStatuses"][0]["state"]["terminated"]
created = datetime.fromisoformat(pod["metadata"]["creationTimestamp"].replace("Z","+00:00")).timestamp()
started = datetime.fromisoformat(cs["startedAt"].replace("Z","+00:00")).timestamp()
finished = datetime.fromisoformat(cs["finishedAt"].replace("Z","+00:00")).timestamp()
app_start = None
for line in log.splitlines():
    if line.startswith("STARTED_EPOCH="):
        app_start = float(line.split("=",1)[1])
res = {
    "mode": label,
    "node": pod["spec"]["nodeName"],
    "image": pod["spec"]["containers"][0]["image"],
    "wall_create_to_succeeded_s": round(t1 - t0, 3),
    "k8s_created_to_container_started_s": round(max(0.0, started - created), 3),
    "k8s_created_to_finished_s": round(max(0.0, finished - created), 3),
    "create_to_python_start_s": round(app_start - t0, 3) if app_start else None,
}
print(json.dumps(res))
' "${label}" "${t0}" "${t1}" "${pod_json}" "${pod_log}"

  KCTL delete pod "${pod_name}" --ignore-not-found=true >/dev/null 2>&1 || true
}

echo "[pull-test] 1) Midiendo arranque EN FRÍO (descarga real desde ghcr.io)..."
COLD_JSON=$(measure_pod_startup "probe-cold" "cold")
echo "  -> ${COLD_JSON}"

echo "[pull-test] 2) Midiendo arranque EN CALIENTE (imagen en caché local)..."
WARM_JSON=$(measure_pod_startup "probe-warm" "warm")
echo "  -> ${WARM_JSON}"

python3 -c '
import json, sys
from pathlib import Path
out = {"cold": json.loads(sys.argv[1]), "warm": json.loads(sys.argv[2])}
Path(sys.argv[3]).write_text(json.dumps(out, indent=2))
' "${COLD_JSON}" "${WARM_JSON}" "${EVID_DIR}/pull-frio-vs-caliente.json"

echo "[demo-cluster] Ejecutando Job demo (8 tareas, p=4, 400 fotos, SAVE_EDGES=1, NFS + GHCR)..."
docker exec k3s-lider bash -c "rm -rf /srv/datos/salida/demo && mkdir -p /srv/datos/salida/demo && chmod 777 /srv/datos/salida/demo"
KCTL delete job bordes-examen-demo --ignore-not-found=true >/dev/null 2>&1 || true

python3 -c '
import sys
from pathlib import Path
tpl = Path(sys.argv[1]).read_text()
vals = {
    "JOB_NAME": "bordes-examen-demo",
    "COMPLETIONS": "8",
    "PARALLELISM": "4",
    "STRATEGY": "lpt",
    "INPUT_DIR": "/data/entrada/images/Images",
    "OUTPUT_DIR": "/data/salida/demo",
    "MAX_IMAGES": "400",
    "SAVE_EDGES": "1",
    "FAIL_INDEX": "-1",
    "IMAGE_PULL_POLICY": "IfNotPresent",
}
for k, v in vals.items():
    tpl = tpl.replace("${" + k + "}", v)
print(tpl)
' "${EXAM_DIR}/manifiestos/job-cluster.yaml" | docker exec -i k3s-lider kubectl apply -f -

KCTL wait --for=condition=complete --timeout=240s job/bordes-examen-demo
KCTL get pods -l job-name=bordes-examen-demo -o wide | tee "${EVID_DIR}/demo-cluster-pods-wide.txt"

# Consolidar resultados del demo desde el contenedor líder (o copiando salida)
rm -rf /tmp/demo_cluster_out && mkdir -p /tmp/demo_cluster_out
docker cp k3s-lider:/srv/datos/salida/demo/. /tmp/demo_cluster_out/
python3 "${ROOT_DIR}/app/merge.py" /tmp/demo_cluster_out --mosaic-out "${EVID_DIR}/mosaico-cluster.png"
cp /tmp/demo_cluster_out/summary.json "${EVID_DIR}/demo-cluster-summary.json"
rm -rf /tmp/demo_cluster_out
KCTL delete job bordes-examen-demo --ignore-not-found=true >/dev/null 2>&1 || true
echo "[demo-cluster] Evidencias y mosaico-cluster.png listos."
