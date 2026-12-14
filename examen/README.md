# 🖥️ Examen HPC: Detección de bordes en un clúster real (`k3s` + NFS + GHCR)

**Alumno:** Roberto Carlos Hernández (`rocaheg-art`) — Modalidad individual  
**Dataset:** Stanford Dogs (`5,000` fotos, mismas imágenes exactas que la línea base de `kind`)  
**Imagen pública multi-arquitectura:** `ghcr.io/rocaheg-art/bordes:1.0` (`linux/amd64` y `linux/arm64`)

---

## Ruta elegida y topología del clúster

Se eligió la arquitectura **k3s + NFSv4 `ReadWriteMany` + GHCR** con **3 nodos Linux Ubuntu 24.04.5 LTS** independientes en red privada dedicada (`172.30.0.0/24`) — desplegados de forma reproducible con `examen/cluster-local/docker-compose.yaml` y los mismos scripts `instalar-lider.sh` / `instalar-worker.sh` reutilizables directamente sobre 3 laptops Ubuntu físicas o 3 VMs Linux en la nube.

### Especificaciones de los nodos

| Nodo | Rol en `k3s` | IP privada | SO / Kernel | Runtime | Almacenamiento |
| --- | --- | --- | --- | --- | --- |
| `k3s-lider` | `control-plane,master` + servidor NFSv4 | `172.30.0.10` | Ubuntu 24.04.5 LTS / Linux 7.0.14 | `containerd://2.0.5-k3s1` | Exporta `/srv/datos` (ext4, 185 MB) |
| `k3s-worker1` | `agent` (worker) + cliente NFS | `172.30.0.11` | Ubuntu 24.04.5 LTS / Linux 7.0.14 | `containerd://2.0.5-k3s1` | Monta NFS `172.30.0.10:/` vía PVC |
| `k3s-worker2` | `agent` (worker) + cliente NFS | `172.30.0.12` | Ubuntu 24.04.5 LTS / Linux 7.0.14 | `containerd://2.0.5-k3s1` | Monta NFS `172.30.0.10:/` vía PVC |

*(Host físico: Apple Silicon 8 núcleos híbridos, 8 GB RAM total / 4 GB asignados a Docker Desktop; costo en nube: **$0.00 USD**).*

### Diagrama de red y puertos

```text
                      Red privada k3s-net (172.30.0.0/24)
        ┌──────────────────────────────────────────────────────────┐
        │   k3s-lider (172.30.0.10)                                │
        │   • k3s server v1.33.1+k3s1   (6443/TCP, 10250/TCP)      │
        │   • Flannel VXLAN             (8472/UDP)                 │
        │   • NFSv4 kernel server       (2049/TCP) -> /srv/datos   │
        └───────────────┬──────────────────────────┬───────────────┘
                        │ 6443/TCP, 8472/UDP,      │ 6443/TCP, 8472/UDP,
                        │ 2049/TCP (NFSv4 RWX)     │ 2049/TCP (NFSv4 RWX)
                        ▼                          ▼
        ┌──────────────────────────┐   ┌──────────────────────────┐
        │ k3s-worker1 (172.30.0.11)│   │ k3s-worker2 (172.30.0.12)│
        │ • k3s agent + nfs-common │   │ • k3s agent + nfs-common │
        │ • PVC pvc-datos-nfs      │   │ • PVC pvc-datos-nfs      │
        └──────────────┬───────────┘   └───────────┬──────────────┘
                       └─────────────┬─────────────┘
                                     ▼ HTTPS (443)
                   ghcr.io/rocaheg-art/bordes:1.0 (amd64 + arm64)
```

---

## Estructura de `examen/`

```text
examen/
├── README.md                              # Esta documentación
├── Reporte_Examen_HPC_Cluster.pdf         # Reporte comparativo final (4 páginas)
├── tiempos-cluster.csv                    # 24 ejecuciones reales (block y lpt × p=1,2,4,8 × 3 reps)
├── tabla-comparativa.csv                  # Comparativa agregada kind vs k3s+NFS
├── comparativa-resumen.json               # Resumen JSON con throughput y pull frío vs caliente
├── comparativa-kind-vs-cluster.png        # Gráfica T(p), S(p) y E(p) en la misma figura
├── throughput-y-cuello-botella.png        # Fotos/s y desglose list_seconds vs compute_seconds
├── cluster-local/
│   ├── Dockerfile                         # Nodo Ubuntu 24.04 + systemd + NFS + k3s v1.33.1
│   ├── entrypoint.sh
│   └── docker-compose.yaml                # 3 nodos en red 172.30.0.0/24 con volumen ext4 /srv/datos
├── manifiestos/
│   ├── pv-nfs.yaml                        # PersistentVolume NFSv4.1 ReadWriteMany
│   ├── pvc-nfs.yaml                       # PersistentVolumeClaim Bound a pv-datos-nfs
│   └── job-cluster.yaml                   # Job indexado con GHCR, PVC y topologySpreadConstraints
├── scripts/
│   ├── instalar-lider.sh                  # Instala NFS server y k3s server en el líder
│   ├── instalar-worker.sh                 # Verifica montaje NFS manual y une worker a k3s
│   ├── medir-arranque-y-demo.sh           # Pull frío vs caliente + demo 8 tareas / 400 fotos
│   ├── test-drain.sh                      # Prueba en vivo de kubectl drain k3s-worker2
│   ├── run-experimentos-cluster.sh        # Barrido automatizado de 24 ejecuciones
│   └── analyze-comparativa.py             # Genera tablas y gráficas comparativas vs kind
└── evidencias/
    ├── k3s-nodes-wide.txt                 # kubectl get nodes -o wide (3 nodos Ready)
    ├── nfs-y-worker1.txt                  # Montaje manual NFSv4 comprobado en k3s-worker1
    ├── pv-pvc.txt                         # kubectl get pv,pvc (Bound, RWX)
    ├── pull-frio-vs-caliente.json         # Arranque en frío (12.78 s) vs caliente (0.77 s)
    ├── demo-cluster-pods-wide.txt         # 8 pods distribuidos en los 3 nodos
    ├── mosaico-cluster.png                # Mosaico 4×4 generado desde el clúster k3s+NFS
    └── prueba-drain.txt                   # Evidencia completa de kubectl drain + recuperación 16/16
```

---

## Reproducción paso a paso

### Opción 1: Reproducir localmente con los 3 nodos Ubuntu 24.04 (`cluster-local`)
```bash
# 1. Levantar los 3 nodos Ubuntu 24.04
docker compose -f examen/cluster-local/docker-compose.yaml up -d --build

# 2. Instalar NFS + k3s server en k3s-lider
docker exec -i -e INSTALL_K3S_SKIP_DOWNLOAD=true k3s-lider bash -s -- 172.30.0.10 172.30.0.0/24 < examen/scripts/instalar-lider.sh
TOKEN=$(docker exec k3s-lider cat /var/lib/rancher/k3s/server/node-token)

# 3. Verificar montaje NFS y unir k3s-worker1 y k3s-worker2
docker exec -i -e INSTALL_K3S_SKIP_DOWNLOAD=true k3s-worker1 bash -s -- 172.30.0.10 "$TOKEN" 172.30.0.11 < examen/scripts/instalar-worker.sh
docker exec -i -e INSTALL_K3S_SKIP_DOWNLOAD=true k3s-worker2 bash -s -- 172.30.0.10 "$TOKEN" 172.30.0.12 < examen/scripts/instalar-worker.sh

# 4. Crear PV/PVC NFS, medir pull frío vs caliente y correr demo
./examen/scripts/medir-arranque-y-demo.sh

# 5. Ejecutar barrido de 24 corridas, prueba drain y análisis comparativo
./examen/scripts/run-experimentos-cluster.sh
./examen/scripts/test-drain.sh
python3 examen/scripts/analyze-comparativa.py
```

### Opción 2: Reproducir en 3 laptops físicas Ubuntu o 3 VMs en nube
1. En el nodo líder: `sudo ./examen/scripts/instalar-lider.sh <IP_LIDER> <SUBRED_CIDR>`
2. En cada worker: `sudo ./examen/scripts/instalar-worker.sh <IP_LIDER> <TOKEN> <IP_WORKER>`
3. Copiar/descargar el dataset en `/srv/datos/entrada` del líder y aplicar `pv-nfs.yaml`, `pvc-nfs.yaml` y `job-cluster.yaml`.

### Comandos para la defensa en vivo
```bash
# Ver los 3 nodos Ready
docker exec k3s-lider kubectl get nodes -o wide

# Ejecutar prueba real de drenado de nodo a mitad de un Job
./examen/scripts/test-drain.sh
```

---

## Resumen comparativo (`kind` vs `k3s + NFSv4 + GHCR`)

| Entorno | Estrategia | p=1 T(s) | p=2 (S / E) | p=4 (S / E) | p=8 T(s) / S / E | Pico fotos/s |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `kind` (`hostPath`) | `block` | 169.3 s | 1.64× / 82.2% | 3.20× / 79.9% | 34.0 s / 4.98× / 62.3% | 147.1 |
| `kind` (`hostPath`) | `lpt` | 179.7 s | 1.88× / 94.2% | 3.27× / 81.7% | 60.0 s / 2.99× / 37.4% | 90.9 *(p=4)* |
| `k3s + NFS` (`RWX`) | `block` | 142.7 s | **1.98× / 99.1%** | **3.72× / 93.0%** | 24.7 s / 5.78× / 72.3% | 202.7 |
| `k3s + NFS` (`RWX`) | `lpt` | **137.7 s** | 1.92× / 96.0% | 3.69× / 92.2% | **23.3 s / 5.90× / 73.8%** | **214.3** |

- **Arranque en frío (pull `ghcr.io/rocaheg-art/bordes:1.0`):** `12.78 s` hasta iniciar Python (`17.12 s` pared).
- **Arranque en caliente (caché local):** `0.77 s` hasta iniciar Python (`3.46 s` pared) — **16.6× más rápido**.
