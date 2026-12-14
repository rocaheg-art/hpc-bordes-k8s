#!/usr/bin/env bash
set -euo pipefail

# Instala cliente NFS, valida montaje manual de /srv/datos y une el worker a k3s
# Uso: sudo ./instalar-worker.sh <IP_LIDER> <K3S_TOKEN> [IP_WORKER]

IP_LIDER="${1:?Debes indicar la IP del nodo lider}"
K3S_TOKEN="${2:?Debes indicar el token de k3s del nodo lider}"
IP_WORKER="${3:-$(hostname -I | awk '{print $1}')}"
K3S_VERSION="${K3S_VERSION:-v1.33.1+k3s1}"

echo "[worker] Instalando cliente NFS y comprobando montaje manual desde ${IP_LIDER}:/srv/datos..."
export DEBIAN_FRONTEND=noninteractive
if ! command -v mount.nfs >/dev/null 2>&1; then
  apt-get update -y && apt-get install -y --no-install-recommends nfs-common curl ca-certificates
fi

mkdir -p /mnt/datos-test
if mountpoint -q /mnt/datos-test; then
  umount /mnt/datos-test || true
fi
mount -t nfs -o vers=4 "${IP_LIDER}:/" /mnt/datos-test 2>/dev/null || mount -t nfs "${IP_LIDER}:/srv/datos" /mnt/datos-test
echo "[worker] Montaje NFS verificado en /mnt/datos-test:"
df -hT /mnt/datos-test
ls -la /mnt/datos-test
umount /mnt/datos-test

echo "[worker] Uniendo worker (${IP_WORKER}) al cluster k3s en https://${IP_LIDER}:6443..."
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${K3S_VERSION}" \
  K3S_URL="https://${IP_LIDER}:6443" \
  K3S_TOKEN="${K3S_TOKEN}" \
  sh -s - agent \
  --node-ip="${IP_WORKER}" \
  --kubelet-arg="fail-swap-on=false"

echo "[worker] k3s-agent instalado y unido correctamente."
