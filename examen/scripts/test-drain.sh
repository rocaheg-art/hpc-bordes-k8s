#!/usr/bin/env bash
set -euo pipefail

# Prueba de tolerancia a fallos de nodo (Defensa en vivo):
# Drena k3s-worker2 a mitad de un Job indexado de 16 tareas sobre 5,000 fotos y demuestra
# que Kubernetes reprograma los índices interrumpidos en los nodos sanos hasta completar 16/16.

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
EXAM_DIR="${ROOT_DIR}/examen"
EVID_FILE="${EXAM_DIR}/evidencias/prueba-drain.txt"
mkdir -p "${EXAM_DIR}/evidencias"

KCTL() { docker exec k3s-lider kubectl "$@"; }

exec > >(tee "${EVID_FILE}") 2>&1

echo "=== PRUEBA DE FALLO DE NODO: kubectl drain k3s-worker2 ==="
KCTL uncordon k3s-worker2 >/dev/null 2>&1 || true
KCTL delete job bordes-drain --ignore-not-found=true --wait=true >/dev/null 2>&1 || true
docker exec k3s-lider bash -c "rm -rf /srv/datos/salida/drain && mkdir -p /srv/datos/salida/drain && chmod 777 /srv/datos/salida/drain"

python3 -c '
import sys
from pathlib import Path
tpl = Path(sys.argv[1]).read_text()
vals = {
    "JOB_NAME": "bordes-drain",
    "COMPLETIONS": "16",
    "PARALLELISM": "4",
    "STRATEGY": "lpt",
    "INPUT_DIR": "/data/entrada/images/Images",
    "OUTPUT_DIR": "/data/salida/drain",
    "MAX_IMAGES": "5000",
    "SAVE_EDGES": "0",
    "FAIL_INDEX": "-1",
    "IMAGE_PULL_POLICY": "IfNotPresent",
}
for k, v in vals.items():
    tpl = tpl.replace("${" + k + "}", v)
print(tpl)
' "${EXAM_DIR}/manifiestos/job-cluster.yaml" | docker exec -i k3s-lider kubectl apply -f -

echo "[1] Esperando a que existan pods activos en k3s-worker2..."
for _ in $(seq 1 30); do
  if KCTL get pods -l job-name=bordes-drain -o wide | grep -q "Running.*k3s-worker2"; then
    break
  fi
  sleep 1
done

echo ""
echo "[2] Estado ANTES del drain (kubectl get pods -o wide):"
KCTL get pods -l job-name=bordes-drain -o wide

echo ""
echo "[3] Ejecutando: kubectl drain k3s-worker2 --ignore-daemonsets --delete-emptydir-data --force"
KCTL drain k3s-worker2 --ignore-daemonsets --delete-emptydir-data --force

echo ""
echo "[4] Estado de nodos inmediatamente después del drain:"
KCTL get nodes -o wide

echo ""
echo "[5] Esperando a que el Job bordes-drain complete 16/16 en los nodos restantes..."
KCTL wait --for=condition=complete --timeout=240s job/bordes-drain

echo ""
echo "[6] Estado FINAL de pods tras reprogramación (kubectl get pods -o wide):"
KCTL get pods -l job-name=bordes-drain -o wide

echo ""
echo "[7] Verificación de integridad con merge.py:"
rm -rf /tmp/drain_out && mkdir -p /tmp/drain_out
docker cp k3s-lider:/srv/datos/salida/drain/. /tmp/drain_out/
python3 "${ROOT_DIR}/app/merge.py" /tmp/drain_out
rm -rf /tmp/drain_out

echo ""
echo "[8] Restaurando k3s-worker2 con kubectl uncordon:"
KCTL uncordon k3s-worker2
KCTL get nodes
KCTL delete job bordes-drain --ignore-not-found=true --wait=true >/dev/null 2>&1 || true
