#!/usr/bin/env python3
"""
Consolida las salidas parciales (part-XXXX.csv y part-XXXX.json) generadas por los
pods worker en:
  - resultados.csv : tabla completa por imagen
  - summary.json   : métricas globales y desbalance de carga I = max(t_i) / mean(t_i)
  - mosaico.png    : mosaico 4x4 de muestras de bordes si existen imágenes en bordes/
"""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from PIL import Image, ImageOps


def build_mosaic(edges_dir: Path, out_path: Path, cols: int = 4, rows: int = 4, cell_size: int = 240) -> bool:
    edge_files = sorted(edges_dir.glob("*.png"))
    if not edge_files:
        return False

    total_cells = cols * rows
    # Seleccionar muestras espaciadas uniformemente para ver variedad de índices/razas
    if len(edge_files) > total_cells:
        step = len(edge_files) / total_cells
        selected = [edge_files[int(i * step)] for i in range(total_cells)]
    else:
        selected = edge_files[:total_cells]

    pad = 8
    canvas_w = cols * cell_size + (cols + 1) * pad
    canvas_h = rows * cell_size + (rows + 1) * pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), color=(18, 20, 26))

    for idx, img_path in enumerate(selected):
        r, c = divmod(idx, cols)
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            fitted = ImageOps.fit(rgb, (cell_size, cell_size), method=Image.Resampling.LANCZOS)
        x = pad + c * (cell_size + pad)
        y = pad + r * (cell_size + pad)
        canvas.paste(fitted, (x, y))

    canvas.save(out_path)
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Consolida resultados de detección de bordes.")
    parser.add_argument("output_dir", nargs="?", default="/data/salida", help="Directorio con part-XXXX.{csv,json}")
    parser.add_argument("--mosaic-out", default=None, help="Ruta opcional para guardar mosaico.png")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    part_jsons = sorted(out_dir.glob("part-*.json"))
    part_csvs = sorted(out_dir.glob("part-*.csv"))

    if not part_jsons:
        print(f"ERROR: No se encontraron archivos part-*.json en {out_dir}", file=sys.stderr)
        return 1

    # 1. Consolidar CSV
    merged_csv = out_dir / "resultados.csv"
    total_rows = 0
    header_written = False
    with merged_csv.open("w", newline="", encoding="utf-8") as fout:
        writer = None
        for pcsv in part_csvs:
            with pcsv.open("r", newline="", encoding="utf-8") as fin:
                reader = csv.DictReader(fin)
                if not header_written and reader.fieldnames:
                    writer = csv.DictWriter(fout, fieldnames=reader.fieldnames)
                    writer.writeheader()
                    header_written = True
                if writer is not None:
                    for row in reader:
                        writer.writerow(row)
                        total_rows += 1

    # 2. Consolidar JSON y calcular desbalance de carga
    parts = [json.loads(p.read_text(encoding="utf-8")) for p in part_jsons]
    parts.sort(key=lambda d: d["index"])

    compute_times = [p["compute_seconds"] for p in parts]
    list_times = [p["list_seconds"] for p in parts]
    mean_compute = sum(compute_times) / len(compute_times)
    max_compute = max(compute_times)
    min_compute = min(compute_times)
    imbalance = (max_compute / mean_compute) if mean_compute > 0 else 1.0

    slowest = max(parts, key=lambda d: d["compute_seconds"])
    fastest = min(parts, key=lambda d: d["compute_seconds"])
    nodes_dist = dict(Counter(p["node_name"] for p in parts))

    summary = {
        "strategy": parts[0].get("strategy", "unknown"),
        "num_tasks": len(parts),
        "total_images": sum(p["num_images"] for p in parts),
        "total_processed_ok": sum(p["processed_ok"] for p in parts),
        "total_errors": sum(p["errors"] for p in parts),
        "total_rows_csv": total_rows,
        "total_bytes": sum(p["total_bytes"] for p in parts),
        "total_megapixels": round(sum(p["total_megapixels"] for p in parts), 4),
        "min_compute_seconds": round(min_compute, 4),
        "mean_compute_seconds": round(mean_compute, 4),
        "max_compute_seconds": round(max_compute, 4),
        "load_imbalance": round(imbalance, 4),
        "mean_list_seconds": round(sum(list_times) / len(list_times), 4),
        "max_list_seconds": round(max(list_times), 4),
        "slowest_task": {
            "index": slowest["index"],
            "compute_seconds": slowest["compute_seconds"],
            "num_images": slowest["num_images"],
            "total_bytes": slowest["total_bytes"],
            "total_megapixels": slowest["total_megapixels"],
            "node_name": slowest["node_name"],
        },
        "fastest_task": {
            "index": fastest["index"],
            "compute_seconds": fastest["compute_seconds"],
            "num_images": fastest["num_images"],
            "total_bytes": fastest["total_bytes"],
            "total_megapixels": fastest["total_megapixels"],
            "node_name": fastest["node_name"],
        },
        "first_worker_start_epoch": min(p["start_epoch"] for p in parts),
        "last_worker_end_epoch": max(p["end_epoch"] for p in parts),
        "nodes_distribution": nodes_dist,
        "per_task": [
            {
                "index": p["index"],
                "node_name": p["node_name"],
                "num_images": p["num_images"],
                "total_bytes": p["total_bytes"],
                "total_megapixels": p["total_megapixels"],
                "list_seconds": p["list_seconds"],
                "compute_seconds": p["compute_seconds"],
                "total_seconds": p["total_seconds"],
            }
            for p in parts
        ],
    }

    summary_path = out_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # 3. Generar mosaico si hay imágenes de bordes
    mosaic_created = False
    edges_dir = out_dir / "bordes"
    if edges_dir.exists():
        mosaic_path = Path(args.mosaic_out) if args.mosaic_out else (out_dir / "mosaico.png")
        mosaic_created = build_mosaic(edges_dir, mosaic_path)

    print(
        f"[merge] tareas={summary['num_tasks']} fotos={summary['total_images']} "
        f"errores={summary['total_errors']} estrategia={summary['strategy']} "
        f"mean={summary['mean_compute_seconds']}s max={summary['max_compute_seconds']}s "
        f"I={summary['load_imbalance']} mosaico={mosaic_created}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
