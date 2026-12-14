#!/usr/bin/env python3
"""
Analiza resultados/tiempos.csv y los archivos detallados de ejecución para:
  - Calcular T(p), Speedup S(p), Eficiencia E(p), fracción serial de Amdahl f y desbalance I
  - Cuantificar correlaciones (tamaño en bytes vs megapíxeles vs ms) sobre las 5,000 fotos
  - Producir tabla-metricas.csv, analisis-resumen.json y gráficas con ejes y unidades
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT_DIR / "resultados"
DETAILS_DIR = RESULTS_DIR / "detalles"

STRATEGIES = ["block", "cyclic", "lpt"]
STRATEGY_LABELS = {
    "block": "Bloques (block)",
    "cyclic": "Cíclica (cyclic)",
    "lpt": "Por tamaño (LPT)",
}
STRATEGY_COLORS = {
    "block": "#dc2626",
    "cyclic": "#2563eb",
    "lpt": "#16a34a",
}


def load_tiempos(csv_path: Path):
    rows = []
    with csv_path.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append({
                "strategy": r["strategy"],
                "p": int(r["parallelism"]),
                "rep": int(r["repetition"]),
                "completions": int(r["completions"]),
                "num_images": int(r["num_images"]),
                "errors": int(r["errors"]),
                "wall_s": float(r["wall_seconds"]),
                "mean_compute_s": float(r["mean_compute_s"]),
                "max_compute_s": float(r["max_compute_s"]),
                "min_compute_s": float(r["min_compute_s"]),
                "imbalance": float(r["imbalance"]),
                "mean_list_s": float(r["mean_list_s"]),
                "startup_s": float(r["startup_overhead_s"]),
                "slowest_index": int(r["slowest_index"]),
                "fastest_index": int(r["fastest_index"]),
            })
    return rows


def main() -> int:
    tiempos_path = RESULTS_DIR / "tiempos.csv"
    if not tiempos_path.exists():
        raise FileNotFoundError(f"No se encontró {tiempos_path}")

    rows = load_tiempos(tiempos_path)
    grouped = defaultdict(list)
    for r in rows:
        grouped[(r["strategy"], r["p"])].append(r)

    parallelisms = sorted({r["p"] for r in rows})
    table_rows = []
    metrics_by_strategy = {}

    for strat in STRATEGIES:
        t1_vals = [x["wall_s"] for x in grouped[(strat, 1)]]
        t1_mean = float(np.mean(t1_vals))
        strat_list = []

        for p in parallelisms:
            grp = grouped[(strat, p)]
            wall_mean = float(np.mean([x["wall_s"] for x in grp]))
            wall_std = float(np.std([x["wall_s"] for x in grp], ddof=1)) if len(grp) > 1 else 0.0
            imb_mean = float(np.mean([x["imbalance"] for x in grp]))
            list_mean = float(np.mean([x["mean_list_s"] for x in grp]))
            startup_mean = float(np.mean([x["startup_s"] for x in grp]))
            comp_mean = float(np.mean([x["mean_compute_s"] for x in grp]))
            comp_max = float(np.mean([x["max_compute_s"] for x in grp]))

            speedup = t1_mean / wall_mean
            efficiency = speedup / p
            amdahl_f = None
            if p > 1:
                amdahl_f = ((1.0 / speedup) - (1.0 / p)) / (1.0 - (1.0 / p))

            rec = {
                "strategy": strat,
                "parallelism": p,
                "reps": len(grp),
                "T_mean_s": round(wall_mean, 3),
                "T_std_s": round(wall_std, 3),
                "S_p": round(speedup, 4),
                "E_p": round(efficiency, 4),
                "amdahl_f": round(amdahl_f, 4) if amdahl_f is not None else "",
                "imbalance_I": round(imb_mean, 4),
                "mean_compute_s": round(comp_mean, 4),
                "max_compute_s": round(comp_max, 4),
                "mean_list_s": round(list_mean, 4),
                "startup_overhead_s": round(startup_mean, 3),
            }
            table_rows.append(rec)
            strat_list.append(rec)
        metrics_by_strategy[strat] = strat_list

    # Guardar tabla de métricas
    tabla_path = RESULTS_DIR / "tabla-metricas.csv"
    with tabla_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(table_rows[0].keys()))
        writer.writeheader()
        writer.writerows(table_rows)

    # Analizar correlación bytes vs megapíxeles vs ms usando resultados-block-p4.csv
    corr_stats = {}
    detail_csv = DETAILS_DIR / "resultados-block-p4.csv"
    if detail_csv.exists():
        bytes_arr, mp_arr, ms_arr = [], [], []
        by_idx = defaultdict(lambda: {"count": 0, "bytes": 0, "mp": 0.0, "ms": 0.0, "max_img": ("", 0.0, 0)})
        with detail_csv.open("r", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                if r["status"] != "ok":
                    continue
                b = int(r["bytes"])
                mp = float(r["megapixels"])
                ms = float(r["ms"])
                idx = int(r["index"])
                bytes_arr.append(b)
                mp_arr.append(mp)
                ms_arr.append(ms)
                d = by_idx[idx]
                d["count"] += 1
                d["bytes"] += b
                d["mp"] += mp
                d["ms"] += ms
                if ms > d["max_img"][1]:
                    d["max_img"] = (r["file"], ms, b)

        b_np = np.array(bytes_arr, dtype=np.float64)
        mp_np = np.array(mp_arr, dtype=np.float64)
        ms_np = np.array(ms_arr, dtype=np.float64)

        r_bytes_ms = float(np.corrcoef(b_np, ms_np)[0, 1])
        r_mp_ms = float(np.corrcoef(mp_np, ms_np)[0, 1])
        r_bytes_mp = float(np.corrcoef(b_np, mp_np)[0, 1])

        corr_stats = {
            "n_images": len(ms_np),
            "bytes_min": int(b_np.min()),
            "bytes_median": int(np.median(b_np)),
            "bytes_max": int(b_np.max()),
            "mp_min": round(float(mp_np.min()), 4),
            "mp_median": round(float(np.median(mp_np)), 4),
            "mp_max": round(float(mp_np.max()), 4),
            "ms_min": round(float(ms_np.min()), 3),
            "ms_median": round(float(np.median(ms_np)), 3),
            "ms_max": round(float(ms_np.max()), 3),
            "pearson_r_bytes_vs_ms": round(r_bytes_ms, 4),
            "r2_bytes_vs_ms": round(r_bytes_ms ** 2, 4),
            "pearson_r_mp_vs_ms": round(r_mp_ms, 4),
            "r2_mp_vs_ms": round(r_mp_ms ** 2, 4),
            "pearson_r_bytes_vs_mp": round(r_bytes_mp, 4),
        }

        # Gráfica de correlación (bytes vs ms y megapíxeles vs ms)
        fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.4), dpi=200)
        axes[0].scatter(b_np / 1024.0, ms_np, s=6, alpha=0.35, color="#2563eb", edgecolors="none")
        axes[0].set_title(f"Tamaño de archivo vs Tiempo (r = {r_bytes_ms:.3f}, R² = {r_bytes_ms**2:.3f})", fontsize=10.5, fontweight="bold")
        axes[0].set_xlabel("Tamaño del archivo JPEG (KiB)")
        axes[0].set_ylabel("Tiempo de procesamiento (ms)")
        axes[0].grid(True, linestyle="--", alpha=0.35)

        axes[1].scatter(mp_np, ms_np, s=6, alpha=0.35, color="#16a34a", edgecolors="none")
        axes[1].set_title(f"Resolución (MP) vs Tiempo (r = {r_mp_ms:.3f}, R² = {r_mp_ms**2:.3f})", fontsize=10.5, fontweight="bold")
        axes[1].set_xlabel("Resolución de la imagen (Megapíxeles)")
        axes[1].set_ylabel("Tiempo de procesamiento (ms)")
        axes[1].grid(True, linestyle="--", alpha=0.35)

        fig.suptitle("Costo de procesamiento por foto — Stanford Dogs (5,000 imágenes)", fontsize=12, fontweight="bold")
        fig.tight_layout()
        fig.savefig(RESULTS_DIR / "grafica-correlacion.png", bbox_inches="tight")
        plt.close(fig)

    # Gráfica 1: Speedup y Eficiencia
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.5), dpi=200)

    # Panel Speedup
    axes[0].plot(parallelisms, parallelisms, "--", color="#64748b", linewidth=1.4, label="Ideal S(p) = p")
    for strat in STRATEGIES:
        sp = [x["S_p"] for x in metrics_by_strategy[strat]]
        axes[0].plot(
            parallelisms, sp, marker="o", linewidth=2.2, markersize=6,
            color=STRATEGY_COLORS[strat], label=STRATEGY_LABELS[strat]
        )
    axes[0].set_title("Speedup S(p) vs Paralelismo", fontsize=11, fontweight="bold")
    axes[0].set_xlabel("Paralelismo p (pods simultáneos)")
    axes[0].set_ylabel("Speedup S(p) = T(1) / T(p)")
    axes[0].set_xticks(parallelisms)
    axes[0].grid(True, linestyle="--", alpha=0.35)
    axes[0].legend(frameon=True, fontsize=9)

    # Panel Eficiencia
    axes[1].axhline(1.0, linestyle="--", color="#64748b", linewidth=1.4, label="Ideal E(p) = 1.0")
    for strat in STRATEGIES:
        ep = [x["E_p"] for x in metrics_by_strategy[strat]]
        axes[1].plot(
            parallelisms, ep, marker="s", linewidth=2.2, markersize=6,
            color=STRATEGY_COLORS[strat], label=STRATEGY_LABELS[strat]
        )
    axes[1].set_title("Eficiencia E(p) vs Paralelismo", fontsize=11, fontweight="bold")
    axes[1].set_xlabel("Paralelismo p (pods simultáneos)")
    axes[1].set_ylabel("Eficiencia E(p) = S(p) / p")
    axes[1].set_xticks(parallelisms)
    axes[1].set_ylim(0, 1.12)
    axes[1].grid(True, linestyle="--", alpha=0.35)
    axes[1].legend(frameon=True, fontsize=9)

    fig.suptitle("Escalabilidad en Kubernetes (16 tareas, 5,000 fotos Stanford Dogs)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "grafica-speedup.png", bbox_inches="tight")
    plt.close(fig)

    # Gráfica 2: Desbalance de carga (por índice y promedio por estrategia)
    per_strategy_details = {}
    for strat in STRATEGIES:
        sp = DETAILS_DIR / f"summary-{strat}-p4.json"
        if sp.exists():
            per_strategy_details[strat] = json.loads(sp.read_text(encoding="utf-8"))

    fig, axes = plt.subplots(1, 2, figsize=(11.8, 4.5), dpi=200)
    if per_strategy_details:
        indices = np.arange(16)
        width = 0.27
        for offset_i, strat in enumerate(STRATEGIES):
            if strat in per_strategy_details:
                times = [t["compute_seconds"] for t in per_strategy_details[strat]["per_task"]]
                axes[0].bar(
                    indices + (offset_i - 1) * width, times, width=width,
                    color=STRATEGY_COLORS[strat], alpha=0.88, label=STRATEGY_LABELS[strat]
                )
        axes[0].set_title("Tiempo de cómputo por índice (p = 4, 16 tareas)", fontsize=10.5, fontweight="bold")
        axes[0].set_xlabel("Índice de tarea (JOB_COMPLETION_INDEX)")
        axes[0].set_ylabel("Tiempo de cómputo (s)")
        axes[0].set_xticks(indices)
        axes[0].grid(True, axis="y", linestyle="--", alpha=0.35)
        axes[0].legend(frameon=True, fontsize=8.5)

    # Panel derecho: I promedio global por estrategia
    imb_means = [float(np.mean([r["imbalance"] for r in rows if r["strategy"] == s])) for s in STRATEGIES]
    imb_stds = [float(np.std([r["imbalance"] for r in rows if r["strategy"] == s], ddof=1)) for s in STRATEGIES]
    bars = axes[1].bar(
        [STRATEGY_LABELS[s] for s in STRATEGIES],
        imb_means,
        yerr=imb_stds,
        capsize=5,
        color=[STRATEGY_COLORS[s] for s in STRATEGIES],
        alpha=0.88,
        width=0.52,
    )
    axes[1].axhline(1.0, linestyle="--", color="#64748b", linewidth=1.4, label="Reparto perfecto (I = 1.0)")
    for bar, val, err in zip(bars, imb_means, imb_stds):
        axes[1].text(
            bar.get_x() + bar.get_width() / 2.0,
            val + err + 0.015,
            f"I = {val:.3f}",
            ha="center", va="bottom", fontsize=9.5, fontweight="bold"
        )
    axes[1].set_title("Desbalance promedio I = max(tᵢ) / promedio(tᵢ)", fontsize=10.5, fontweight="bold")
    axes[1].set_ylabel("Factor de desbalance I (adimensional)")
    axes[1].set_ylim(0.8, max(v + e for v, e in zip(imb_means, imb_stds)) + 0.12)
    axes[1].grid(True, axis="y", linestyle="--", alpha=0.35)
    axes[1].legend(frameon=True, fontsize=8.5)

    fig.suptitle("Comparación de estrategias de balanceo de carga (block vs cyclic vs LPT)", fontsize=12, fontweight="bold")
    fig.tight_layout()
    fig.savefig(RESULTS_DIR / "grafica-desbalance.png", bbox_inches="tight")
    plt.close(fig)

    summary_out = {
        "total_runs": len(rows),
        "metrics_by_strategy": metrics_by_strategy,
        "global_imbalance_by_strategy": {
            s: {
                "mean_I": round(float(np.mean([r["imbalance"] for r in rows if r["strategy"] == s])), 4),
                "min_I": round(float(np.min([r["imbalance"] for r in rows if r["strategy"] == s])), 4),
                "max_I": round(float(np.max([r["imbalance"] for r in rows if r["strategy"] == s])), 4),
            }
            for s in STRATEGIES
        },
        "correlation_stats": corr_stats,
        "p4_task_summaries": {
            s: {
                "load_imbalance": d["load_imbalance"],
                "slowest_task": d["slowest_task"],
                "fastest_task": d["fastest_task"],
                "mean_list_seconds": d["mean_list_seconds"],
                "nodes_distribution": d["nodes_distribution"],
            }
            for s, d in per_strategy_details.items()
        },
    }
    (RESULTS_DIR / "analisis-resumen.json").write_text(json.dumps(summary_out, indent=2), encoding="utf-8")

    # Imprimir tabla resumen en consola
    print("\n=== TABLA DE RENDIMIENTO (T(p), S(p), E(p), f, I) ===")
    print(f"{'Estrategia':<10} {'p':>2} {'T(p) [s]':>10} {'S(p)':>8} {'E(p)':>8} {'Amdahl f':>10} {'I':>8} {'List [s]':>9} {'Start [s]':>10}")
    for r in table_rows:
        f_str = f"{r['amdahl_f']:.4f}" if r["amdahl_f"] != "" else "   —   "
        print(
            f"{r['strategy']:<10} {r['parallelism']:>2} {r['T_mean_s']:>10.3f} "
            f"{r['S_p']:>8.3f} {r['E_p']:>8.3f} {f_str:>10} {r['imbalance_I']:>8.4f} "
            f"{r['mean_list_s']:>9.3f} {r['startup_overhead_s']:>10.3f}"
        )
    print("\nGráficas generadas: grafica-speedup.png, grafica-desbalance.png, grafica-correlacion.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
