# ☸️ Proyecto HPC: Detección de bordes por lotes con Jobs indexados en Kubernetes

**Equipo 6:** Angel, Rosa, Pame y Roberto Carlos Hernández  
**Dataset asignado:** [Stanford Dogs](http://vision.stanford.edu/aditya86/ImageNetDogs/) (`stanforddogs` — 5,000 fotos de 20,580)  
**Clúster:** `kind` (1 `control-plane` + 3 `workers`, Kubernetes `v1.33.1`, `containerd 2.1.1`)

---

## Arquitectura

```text
datos/entrada/ (host)  ──[hostPath /data]──▶  3 nodos worker (kind K8s v1.33.1)
                                                      │
                        Job Indexed (completions=16, parallelism=p, backoffLimitPerIndex=2)
                                                      │
                       ┌──────────────────────────────┼──────────────────────────────┐
                       ▼                              ▼                              ▼
              Pod index 0..15               app/worker.py (bordes:1.0)     part-XXXX.{csv,json}
        (block | cyclic | lpt)       gris → Gauss 3x3 → Sobel → umbral     + bordes/*.png (demo)
                                                      │
                                                      ▼
                            app/merge.py  ──▶  resultados.csv, summary.json, mosaico.png
                                                      │
                                                      ▼
                          scripts/analyze.py ──▶ tabla-metricas.csv y gráficas (S(p), E(p), I)
```

---

## Estructura del repositorio

```text
hpc-bordes-k8s/
├── app/
│   ├── Dockerfile              # Imagen bordes:1.0 (python:3.11-slim + numpy + pillow)
│   ├── requirements.txt
│   ├── worker.py               # Pipeline de bordes + estrategias block, cyclic, lpt + inyección de fallos
│   └── merge.py                # Consolida part-*.csv / part-*.json, calcula I y arma mosaico.png
├── k8s/
│   ├── kind-config.yaml        # Clúster kind: 1 control-plane + 3 workers (K8s v1.33.1) con /data
│   └── job-bordes.yaml         # Plantilla de Job indexado con backoffLimitPerIndex y límites CPU/RAM
├── scripts/
│   ├── descargar-datos.sh      # Descarga cualquiera de los 8 datasets y genera datos/dataset.env
│   ├── crear-cluster.sh        # Crea el clúster kind y carga la imagen bordes:1.0
│   ├── run-demo.sh             # Corrida demo (Fase 2): 8 tareas, p=4, 400 fotos, mosaico.png
│   ├── test-fallos.sh          # Prueba de tolerancia a fallos (Fase 3): fallo en índice 3
│   ├── run-experimentos.sh     # Barrido automatizado de 36 corridas (3 estrategias × 4 p × 3 reps)
│   └── analyze.py              # Calcula T(p), S(p), E(p), f (Amdahl), I y genera gráficas
├── resultados/
│   ├── tiempos.csv             # 36 ejecuciones completas (180,000 fotos procesadas, 0 errores)
│   ├── tabla-metricas.csv      # Resumen agregado por estrategia y paralelismo
│   ├── analisis-resumen.json   # Estadísticas y correlaciones por imagen
│   ├── grafica-speedup.png     # Gráfica de Speedup S(p) y Eficiencia E(p)
│   ├── grafica-desbalance.png  # Tiempo por índice y factor de desbalance I
│   ├── grafica-correlacion.png # Bytes vs ms y Megapíxeles vs ms (5,000 fotos)
│   ├── mosaico.png             # Mosaico 4×4 de detección de bordes (corrida demo)
│   ├── demo-pods-wide.txt      # Evidencia kubectl get pods -o wide (distribución en 3 workers)
│   ├── fallos-pods.txt         # Evidencia pods de prueba de tolerancia a fallos
│   └── fallos-describe-job.txt # Evidencia kubectl describe job con reintento del índice 3
├── Reporte_Tecnico_HPC_Kubernetes.pdf  # Reporte técnico final (5 páginas)
├── .gitignore                  # Excluye datos/ del repositorio
└── README.md
```

---

## Reproducción paso a paso desde cero

### Requisitos previos
- Docker Desktop / Docker Engine >= 24 (recomendado >= 4 CPU y 4–6 GB RAM)
- `kind` >= 0.23 y `kubectl` >= 1.33
- Python >= 3.10 con `numpy`, `pillow`, `matplotlib`
- `curl`, `tar`, `unzip`

### 1. Descargar el dataset asignado (Equipo 6: Stanford Dogs)
```bash
./scripts/descargar-datos.sh stanforddogs
```
Esto descarga y descomprime las imágenes en `datos/entrada/` y genera `datos/dataset.env` (`INPUT_SUBDIR=images/Images`, `MAX_IMAGES=5000`).

### 2. Prueba local (Fase 1) y construcción de la imagen `bordes:1.0`
```bash
for i in 0 1 2 3; do
  JOB_COMPLETION_INDEX=$i TOTAL_TASKS=4 STRATEGY=block \
  INPUT_DIR="$PWD/datos/entrada/images/Images" OUTPUT_DIR="$PWD/datos/salida/local_test" \
  MAX_IMAGES=400 SAVE_EDGES=1 python3 app/worker.py
done
python3 app/merge.py datos/salida/local_test

docker build -t bordes:1.0 app/
```

### 3. Crear clúster `kind` (3 workers) y correr la demostración (Fase 2)
```bash
./scripts/crear-cluster.sh
./scripts/run-demo.sh block
```
Al terminar, verás `kubectl get pods -o wide` repartido en los 3 nodos worker y el mosaico en `resultados/mosaico.png`.

### 4. Prueba de tolerancia a fallos y barrido de 36 experimentos (Fase 3)
```bash
# Prueba de backoffLimitPerIndex provocando exit 1 en el primer intento del índice 3
./scripts/test-fallos.sh

# Barrido completo de 36 corridas (en macOS usar caffeinate -i para evitar reposo)
./scripts/run-experimentos.sh
```
*(Si necesitas reanudar una corrida interrumpida, ejecuta `RESUME=1 ./scripts/run-experimentos.sh`.)*

### 5. Análisis y generación de gráficas (Fase 4)
```bash
python3 scripts/analyze.py
```

---

## Resumen de resultados (Stanford Dogs — 5,000 fotos, 16 tareas)

| Estrategia | p=1 T(s) | p=2 T(s) / S / E | p=4 T(s) / S / E | p=8 T(s) / S / E | Desbalance I (p=4) |
| --- | ---: | ---: | ---: | ---: | ---: |
| **Bloques (`block`)** | 169.3 | 103.0 / 1.64× / 82.2% | 53.0 / 3.20× / 79.9% | **34.0 / 4.98× / 62.3%** | 1.141 |
| **Cíclica (`cyclic`)** | 178.3 | 103.0 / 1.73× / 86.6% | 62.7 / 2.85× / 71.1% | 51.3 / 3.47× / 43.4% | 1.182 |
| **Por tamaño (`lpt`)** | 179.7 | **95.3 / 1.88× / 94.2%** | **55.0 / 3.27× / 81.7%** | 60.0 / 2.99× / 37.4% | **1.115** |

Consulta el análisis completo, tablas de fracción serial de Amdahl $f$ y respuestas a las 5 preguntas en [`Reporte_Tecnico_HPC_Kubernetes.pdf`](Reporte_Tecnico_HPC_Kubernetes.pdf).
