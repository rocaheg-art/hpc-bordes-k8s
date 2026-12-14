#!/usr/bin/env bash
set -euo pipefail

# Instala k3s en modo servidor (líder) y configura el servidor NFS en /srv/datos
# Uso: sudo ./instalar-lider.sh [IP_LIDER] [SUBRED_NFS]

IP_LIDER="${1:-$(hostname -I | awk '{print $1}')}"
SUBRED_NFS="${2:-*}"
K3S_VERSION="${K3S_VERSION:-v1.33.1+k3s1}"

echo "[lider] Configurando servidor NFS en /srv/datos (IP=${IP_LIDER}, red=${SUBRED_NFS})..."
export DEBIAN_FRONTEND=noninteractive
if ! command -v exportfs >/dev/null 2>&1; then
  apt-get update -y && apt-get install -y --no-install-recommends nfs-kernel-server nfs-common rpcbind curl ca-certificates
fi

mkdir -p /srv/datos/entrada /srv/datos/salida
chmod 777 /srv/datos /srv/datos/entrada /srv/datos/salida

cat > /etc/exports <<EOF
/srv/datos ${SUBRED_NFS}(rw,sync,no_subtree_check,no_root_squash,fsid=0)
EOF

systemctl enable rpcbind nfs-server 2>/dev/null || true
systemctl restart rpcbind || true
systemctl restart nfs-server || systemctl restart nfs-kernel-server
exportfs -ra
exportfs -v

echo "[lider] Instalando k3s server (${K3S_VERSION}) en ${IP_LIDER}..."
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${K3S_VERSION}" sh -s - server \
  --node-ip="${IP_LIDER}" \
  --advertise-address="${IP_LIDER}" \
  --tls-san="${IP_LIDER}" \
  --write-kubeconfig-mode=644 \
  --disable=traefik \
  --kubelet-arg="fail-swap-on=false"

echo "[lider] Esperando a que el nodo líder esté Ready..."
for _ in $(seq 1 60); do
  if k3s kubectl get nodes 2>/dev/null | grep -q " Ready "; then
    break
  fi
  sleep 2
done

k3s kubectl get nodes -o wide
echo "[lider] Token para unir workers:"
cat /var/lib/rancher/k3s/server/node-token
