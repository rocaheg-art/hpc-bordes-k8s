#!/bin/bash
set -e

mount --make-rshared / || true
if [ ! -e /dev/kmsg ]; then
  ln -s /dev/console /dev/kmsg || true
fi

# Asegurar resolución DNS local entre los 3 nodos del clúster k3s
for entry in "172.30.0.10 k3s-lider" "172.30.0.11 k3s-worker1" "172.30.0.12 k3s-worker2"; do
  if ! grep -q "$entry" /etc/hosts; then
    echo "$entry" >> /etc/hosts
  fi
done

exec /sbin/init
