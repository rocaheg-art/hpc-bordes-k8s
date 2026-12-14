#!/usr/bin/env python3
"""
Compara los resultados de la línea base en kind (resultados/tiempos.csv) contra
el clúster k3s + NFS + GHCR (examen/tiempos-cluster.csv) sobre las mismas 5,000 fotos
de Stanford Dogs.

Produce:
  - examen/tabla-comparativa.csv
  - examen/comparativa-resumen.json
  - examen/comparativa-kind-vs-cluster.png  (T(p), S(p), E(p) en la misma figura)
  - examen/throughput-y-cuello-botella.png  (fotos/s + desglose list/compute/pull)
"""

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
EXAM_DIR = ROOT_DIR / "examen"
KIND_CSV = ROOT_DIR / "resultados" / "tiempos.csv"
CLUSTER_CSV = EXAM_DIR / "tiempos-cluster.csv"
PULL_JSON = EXAM_DIR / "evidencias" / "pull-frio-vs-caliente.json"

STRATEGIES = ["block", "lpt"]
PARALLELISMS = [1, 2, 4, 8]


def load_and_agg(csv_path: Path):
    grouped = defaultdict(list)
    with csv_path.open("r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            s = r["strategy"]
            if s not in STRATEGIES:
                continue
            p = int(r["parallelism"])
            grouped[(s, p)].append({
                "wall_s": float(r["wall_seconds"]),
                "num_images": int(r["num_images"]),
                "mean_compute_s": float(r["mean_compute_s"]),
                "max_compute_s": float(r["max_compute_s"]),
                "imbalance": float(r["imbalance"]),
                "mean_list_s": float(r["mean_list_s"]),
                "startup_s": float(r["startup_overhead_s"]),
            })

    out = {}
    for s in STRATEGIES:
        t1 = float(np.mean([x["wall_s"] for x in grouped[(s, 1)]]))
        out[s] = []
        for p in PARALLELISMS:
            grp = grouped[(s, p)]
            t_mean = float(np.mean([x["wall_s"] for x in grp]))
            t_std = float(np.std([x["wall_s"] for x in grp], ddof=1)) if len(grp) > 1 else 0.0
            sp = t1 / t_mean
            ep = sp / p
            f_amd = ((1.0 / sp) - (1.0 / p)) / (1.0 - (1.0 / p)) if p > 1 else None
            imgs = grp[0]["num_images"]
            out[s].append({
                "strategy": s,
                "parallelism": p,
                "T_mean_s": round(t_mean, 3),
                "T_std_s": round(t_std, 3),
                "S_p": round(sp, 4),
                "E_p": round(ep, 4),
                "amdahl_f": round(f_amd, 4) if f_amd is not None else "",
                "throughput_img_s": round(imgs / t_mean, 2),
                "imbalance_I": round(float(np.mean([x["imbalance"] for x in grp])), 4),
                "mean_compute_s": round(float(np.mean([x["mean_compute_s"] for x in grp])), 4),
                "mean_list_s": round(float(np.mean([x["mean_list_s"] for x in grp])), 4),
                "startup_s": round(float(np.mean([x["startup_s"] for x in grp])), 3),
            })
    return out


def main() -> int:
    kind_agg = load_and_agg(KIND_CSV)
    k3s_agg = load_and_agg(CLUSTER_CSV)
    pull_data = json.loads(PULL_JSON.read_text(encoding="utf-8")) if PULL_JSON.exists() else {}

    # Tabla comparativa CSV
    rows = []
    for env_name, agg in [("kind", kind_agg), ("k3s-nfs", k3s_agg)]:
        for s in STRATEGIES:
            for r in agg[s]:
                rows.append({"env": env_name, **r})

    csv_out = EXAM_DIR / "tabla-comparativa.csv"
    with csv_out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # Figura 1: T(p), S(p) y E(p) en kind vs clúster k3s+NFS en la misma figura
    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.4), dpi=200)
    styles = {
        ("kind", "block"): ("#ef4444", "--", "o", "kind — block"),
        ("kind", "lpt"): ("#22c55e", "--", "s", "kind — lpt"),
        ("k3s-nfs", "block"): ("#b91c1c", "-", "o", "k3s+NFS — block"),
        ("k3s-nfs", "lpt"): ("#15803d", "-", "s", "k3s+NFS — lpt"),
    }

    # Panel 1: T(p)
    for (env, s), (col, ls, mk, lbl) in styles.items():
        agg = kind_agg if env == "kind" else k3s_agg
        vals = [x["T_mean_s"] for x in agg[s]]
        axes[0].plot(PARALLELISMS, vals, color=col, linestyle=ls, marker=mk, linewidth=2.0, markersize=5.5, label=lbl)
    axes[0].set_title("Tiempo de pared T(p)", fontsize=10.5, fontweight="bold")
    axes[0].set_xlabel("Paralelismo p (pods)")
    axes[0].set_ylabel("Tiempo T(p) [segundos]")
    axes[0].set_xticks(PARALLELISMS)
    axes[0].grid(True, linestyle="--", alpha=0.35)
    axes[0].legend(fontsize=8, frameon=True)

    # Panel 2: S(p)
    axes[1].plot(PARALLELISMS, PARALLELISMS, ":", color="#64748b", linewidth=1.4, label="Ideal S(p) = p")
    for (env, s), (col, ls, mk, lbl) in styles.items():
        agg = kind_agg if env == "kind" else k3s_agg
        vals = [x["S_p"] for x in agg[s]]
        axes[1].plot(PARALLELISMS, vals, color=col, linestyle=ls, marker=mk, linewidth=2.0, markersize=5.5, label=lbl)
    axes[1].set_title("Speedup S(p) = T(1) / T(p)", fontsize=10.5, fontweight="bold")
    axes[1].set_xlabel("Paralelismo p (pods)")
    axes[1].set_ylabel("Speedup S(p)")
    axes[1].set_xticks(PARALLELISMS)
    axes[1].grid(True, linestyle="--", alpha=0.35)
    axes[1].legend(fontsize=8, frameon=True)

    # Panel 3: E(p)
    axes[2].axhline(1.0, linestyle=":", color="#64748b", linewidth=1.4, label="Ideal E(p) = 1.0")
    for (env, s), (col, ls, mk, lbl) in styles.items():
        agg = kind_agg if env == "kind" else k3s_agg
        vals = [x["E_p"] for x in agg[s]]
        axes[2].plot(PARALLELISMS, vals, color=col, linestyle=ls, marker=mk, linewidth=2.0, markersize=5.5, label=lbl)
    axes[2].set_title("Eficiencia E(p) = S(p) / p", fontsize=10.5, fontweight="bold")
    axes[2].set_xlabel("Paralelismo p (pods)")
    axes[2].set_ylabel("Eficiencia E(p)")
    axes[2].set_xticks(PARALLELISMS)
    axes[2].set_ylim(0, 1.12)
    axes[2].grid(True, linestyle="--", alpha=0.35)
    axes[2].legend(fontsize=8, frameon=True)

    fig.suptitle("Comparativa kind (hostPath) vs Clúster k3s + NFS + GHCR — Stanford Dogs (5,000 fotos, 16 tareas)", fontsize=11.5, fontweight="bold")
    fig.tight_layout()
    fig.savefig(EXAM_DIR / "comparativa-kind-vs-cluster.png", bbox_inches="tight")
    plt.close(fig)

    # Figura 2: Throughput (fotos/s) y análisis de cuello de botella (list_s vs compute_s)
    fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.3), dpi=200)

    for (env, s), (col, ls, mk, lbl) in styles.items():
        agg = kind_agg if env == "kind" else k3s_agg
        vals = [x["throughput_img_s"] for x in agg[s]]
        axes[0].plot(PARALLELISMS, vals, color=col, linestyle=ls, marker=mk, linewidth=2.1, markersize=5.5, label=lbl)
    axes[0].set_title("Productividad del clúster (fotos / segundo)", fontsize=10.5, fontweight="bold")
    axes[0].set_xlabel("Paralelismo p (pods simultáneos)")
    axes[0].set_ylabel("Throughput [fotos / s]")
    axes[0].set_xticks(PARALLELISMS)
    axes[0].grid(True, linestyle="--", alpha=0.35)
    axes[0].legend(fontsize=8.5, frameon=True)

    # Panel derecho: comparación de mean_list_s y mean_compute_s en p=8 (cuello de botella)
    cats = ["kind\nblock (p=8)", "kind\nlpt (p=8)", "k3s+NFS\nblock (p=8)", "k3s+NFS\nlpt (p=8)"]
    list_vals = [
        kind_agg["block"][-1]["mean_list_s"],
        kind_agg["lpt"][-1]["mean_list_s"],
        k3s_agg["block"][-1]["mean_list_s"],
        k3s_agg["lpt"][-1]["mean_list_s"],
    ]
    comp_vals = [
        kind_agg["block"][-1]["mean_compute_s"],
        kind_agg["lpt"][-1]["mean_compute_s"],
        k3s_agg["block"][-1]["mean_compute_s"],
        k3s_agg["lpt"][-1]["mean_compute_s"],
    ]
    x = np.arange(len(cats))
    axes[1].bar(x, list_vals, width=0.52, color="#f59e0b", label="Listado / stat() (list_seconds)")
    axes[1].bar(x, comp_vals, width=0.52, bottom=list_vals, color="#2563eb", label="Cómputo Sobel + lectura (compute_seconds)")
    for i, (lv, cv) in enumerate(zip(list_vals, comp_vals)):
        axes[1].text(i, lv + cv + 0.35, f"{lv+cv:.1f}s\n(list {lv:.2f}s)", ha="center", va="bottom", fontsize=8.3, fontweight="bold")
    axes[1].set_title("Desglose por pod a máxima carga (p = 8)", fontsize=10.5, fontweight="bold")
    axes[1].set_ylabel("Tiempo promedio por pod [s]")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(cats, fontsize=8.5)
    axes[1].set_ylim(0, max(l + c for l, c in zip(list_vals, comp_vals)) + 3.8)
    axes[1].grid(True, axis="y", linestyle="--", alpha=0.35)
    axes[1].legend(fontsize=8.2, frameon=True)

    fig.suptitle("Throughput y diagnóstico de cuello de botella (CPU vs Red/NFS vs Metadatos)", fontsize=11.5, fontweight="bold")
    fig.tight_layout()
    fig.savefig(EXAM_DIR / "throughput-y-cuello-botella.png", bbox_inches="tight")
    plt.close(fig)

    summary = {
        "kind": kind_agg,
        "k3s_nfs": k3s_agg,
        "pull_cold_vs_warm": pull_data,
        "peak_throughput": {
            "kind": max((r for s in STRATEGIES for r in kind_agg[s]), key=lambda d: d["throughput_img_s"]),
            "k3s_nfs": max((r for s in STRATEGIES for r in k3s_agg[s]), key=lambda d: d["throughput_img_s"]),
        },
    }
    (EXAM_DIR / "comparativa-resumen.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== COMPARATIVA kind vs k3s+NFS (5,000 fotos Stanford Dogs) ===")
    print(f"{'Entorno':<8} {'Estrat.':<6} {'p':>2} {'T(p)[s]':>9} {'S(p)':>7} {'E(p)':>7} {'Img/s':>8} {'I':>7} {'List[s]':>8} {'Comp[s]':>8}")
    for r in rows:
        print(
            f"{r['env']:<8} {r['strategy']:<6} {r['parallelism']:>2} "
            f"{r['T_mean_s']:>9.2f} {r['S_p']:>7.3f} {r['E_p']*100:>6.1f}% "
            f"{r['throughput_img_s']:>8.1f} {r['imbalance_I']:>7.3f} "
            f"{r['mean_list_s']:>8.3f} {r['mean_compute_s']:>8.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
