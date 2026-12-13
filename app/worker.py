#!/usr/bin/env python3
"""
Worker de detección de bordes por lotes para Jobs indexados de Kubernetes.

Aplica el pipeline:
  Escala de grises -> Desenfoque Gaussiano 3x3 -> Filtro Sobel -> Umbral binario

Soporta tres estrategias de reparto de carga:
  - block  : bloques contiguos sobre la lista ordenada
  - cyclic : foto i asignada a tarea (i mod total_tasks)
  - lpt    : Longest Processing Time (ordena por tamaño en bytes descendente y
             asigna cada foto a la tarea con menor carga acumulada)
"""

import csv
import heapq
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import List, Tuple

import numpy as np
from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"}


def list_images(input_dir: Path, max_images: int) -> List[Path]:
    """Lista imágenes en orden determinista para que todos los pods vean el mismo orden."""
    files = [
        p
        for p in input_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS and not p.name.startswith(".")
    ]
    files.sort(key=lambda p: str(p.relative_to(input_dir)))
    if max_images > 0:
        files = files[:max_images]
    return files


def assign_files(files: List[Path], index: int, total_tasks: int, strategy: str) -> List[Path]:
    """Selecciona el subconjunto de archivos asignado a este índice."""
    n = len(files)
    if strategy == "block":
        base, rem = divmod(n, total_tasks)
        start = index * base + min(index, rem)
        end = start + base + (1 if index < rem else 0)
        return files[start:end]

    if strategy == "cyclic":
        return files[index::total_tasks]

    if strategy == "lpt":
        sized: List[Tuple[int, str, Path]] = []
        for p in files:
            try:
                sz = p.stat().st_size
            except OSError:
                sz = 0
            sized.append((sz, str(p), p))
        # Mayor tamaño primero; desempate determinista por ruta
        sized.sort(key=lambda x: (-x[0], x[1]))

        # Min-heap de (bytes_acumulados, task_idx)
        heap: List[Tuple[int, int]] = [(0, i) for i in range(total_tasks)]
        heapq.heapify(heap)
        assigned: List[Path] = []
        for sz, _, path in sized:
            load, task_id = heapq.heappop(heap)
            if task_id == index:
                assigned.append(path)
            heapq.heappush(heap, (load + sz, task_id))
        return assigned

    raise ValueError(f"Estrategia no soportada: {strategy}. Usa block, cyclic o lpt.")


def detect_edges_pipeline(img_path: Path, threshold: float) -> Tuple[np.ndarray, int, int, float]:
    """Ejecuta gris -> Gaussiano 3x3 -> Sobel -> umbral y retorna (bordes_u8, w, h, edge_ratio)."""
    with Image.open(img_path) as im:
        gray_im = im.convert("L")
        width, height = gray_im.size
        arr = np.asarray(gray_im, dtype=np.float32)

    if height < 5 or width < 5:
        edges = np.zeros((height, width), dtype=np.uint8)
        return edges, width, height, 0.0

    # 1. Desenfoque Gaussiano 3x3 (kernel [1,2,1; 2,4,2; 1,2,1] / 16)
    p = np.pad(arr, 1, mode="edge")
    blurred = (
        p[0:-2, 0:-2] + 2.0 * p[0:-2, 1:-1] + p[0:-2, 2:]
        + 2.0 * p[1:-1, 0:-2] + 4.0 * p[1:-1, 1:-1] + 2.0 * p[1:-1, 2:]
        + p[2:, 0:-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]
    ) * (1.0 / 16.0)

    # 2. Filtro Sobel (Gx, Gy) y magnitud de gradiente
    b = np.pad(blurred, 1, mode="edge")
    gx = (
        -b[0:-2, 0:-2] + b[0:-2, 2:]
        - 2.0 * b[1:-1, 0:-2] + 2.0 * b[1:-1, 2:]
        - b[2:, 0:-2] + b[2:, 2:]
    )
    gy = (
        -b[0:-2, 0:-2] - 2.0 * b[0:-2, 1:-1] - b[0:-2, 2:]
        + b[2:, 0:-2] + 2.0 * b[2:, 1:-1] + b[2:, 2:]
    )
    mag = np.hypot(gx, gy)

    # 3. Umbral binario
    edge_mask = mag >= threshold
    edges = np.where(edge_mask, np.uint8(255), np.uint8(0))
    edge_ratio = float(edge_mask.mean())
    return edges, width, height, edge_ratio


def main() -> int:
    start_wall = time.time()
    t_total_start = time.perf_counter()

    index = int(os.environ.get("JOB_COMPLETION_INDEX", "0"))
    total_tasks = int(os.environ.get("TOTAL_TASKS", "16"))
    strategy = os.environ.get("STRATEGY", "block").strip().lower()
    input_dir = Path(os.environ.get("INPUT_DIR", "/data/entrada"))
    output_dir = Path(os.environ.get("OUTPUT_DIR", "/data/salida"))
    max_images = int(os.environ.get("MAX_IMAGES", "5000"))
    save_edges = os.environ.get("SAVE_EDGES", "0") == "1"
    threshold = float(os.environ.get("EDGE_THRESHOLD", "60"))
    node_name = os.environ.get("NODE_NAME", socket.gethostname())
    fail_index = int(os.environ.get("FAIL_INDEX", "-1"))

    output_dir.mkdir(parents=True, exist_ok=True)

    # Prueba controlada de tolerancia a fallos (backoffLimitPerIndex)
    if fail_index >= 0 and index == fail_index:
        marker = output_dir / f".fail-injected-idx-{index}"
        if not marker.exists():
            marker.write_text(f"Fallo simulado en primer intento del indice {index} en {node_name}\n")
            print(
                f"[worker {index:04d}] FALLO INYECTADO en intento 1 (FAIL_INDEX={fail_index}). "
                f"Saliendo con codigo 1 para probar backoffLimitPerIndex.",
                flush=True,
            )
            return 1
        print(
            f"[worker {index:04d}] Reintento detectado tras fallo simulado; continuando procesamiento normal.",
            flush=True,
        )

    if not input_dir.exists():
        print(f"[worker {index:04d}] ERROR: INPUT_DIR no existe: {input_dir}", file=sys.stderr)
        return 2

    # 1. Listado y asignación de archivos
    t_list_start = time.perf_counter()
    all_files = list_images(input_dir, max_images)
    my_files = assign_files(all_files, index, total_tasks, strategy)
    list_seconds = time.perf_counter() - t_list_start

    edges_dir = output_dir / "bordes"
    if save_edges:
        edges_dir.mkdir(parents=True, exist_ok=True)

    # 2. Procesamiento por lote
    t_comp_start = time.perf_counter()
    rows = []
    errors = 0
    total_bytes = 0
    total_megapixels = 0.0

    for img_path in my_files:
        rel_name = str(img_path.relative_to(input_dir))
        try:
            file_bytes = img_path.stat().st_size
            t0 = time.perf_counter()
            edges, width, height, edge_ratio = detect_edges_pipeline(img_path, threshold)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            mpix = (width * height) / 1_000_000.0

            if save_edges:
                out_name = f"idx{index:02d}_{img_path.stem}.png"
                Image.fromarray(edges, mode="L").save(edges_dir / out_name)

            total_bytes += file_bytes
            total_megapixels += mpix
            rows.append({
                "index": index,
                "file": rel_name,
                "bytes": file_bytes,
                "width": width,
                "height": height,
                "megapixels": round(mpix, 6),
                "ms": round(elapsed_ms, 3),
                "edge_ratio": round(edge_ratio, 6),
                "status": "ok",
            })
        except Exception as exc:
            errors += 1
            rows.append({
                "index": index,
                "file": rel_name,
                "bytes": 0,
                "width": 0,
                "height": 0,
                "megapixels": 0.0,
                "ms": 0.0,
                "edge_ratio": 0.0,
                "status": f"error:{type(exc).__name__}",
            })

    compute_seconds = time.perf_counter() - t_comp_start
    total_seconds = time.perf_counter() - t_total_start
    end_wall = time.time()

    # 3. Escritura de part-XXXX.csv y part-XXXX.json
    csv_path = output_dir / f"part-{index:04d}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["index", "file", "bytes", "width", "height", "megapixels", "ms", "edge_ratio", "status"],
        )
        writer.writeheader()
        writer.writerows(rows)

    summary = {
        "index": index,
        "total_tasks": total_tasks,
        "strategy": strategy,
        "node_name": node_name,
        "pod_hostname": socket.gethostname(),
        "num_images": len(my_files),
        "processed_ok": len(my_files) - errors,
        "errors": errors,
        "total_bytes": total_bytes,
        "total_megapixels": round(total_megapixels, 4),
        "list_seconds": round(list_seconds, 4),
        "compute_seconds": round(compute_seconds, 4),
        "total_seconds": round(total_seconds, 4),
        "start_epoch": round(start_wall, 4),
        "end_epoch": round(end_wall, 4),
    }
    json_path = output_dir / f"part-{index:04d}.json"
    json_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(
        f"[worker {index:04d}] nodo={node_name} estrategia={strategy} "
        f"fotos={len(my_files)} errores={errors} "
        f"list={list_seconds:.3f}s compute={compute_seconds:.3f}s total={total_seconds:.3f}s",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
