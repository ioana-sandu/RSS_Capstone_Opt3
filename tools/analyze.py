#!/usr/bin/env python3
"""Turn the measurement logs into the Results tables and plots.

Inputs (each run directory holds the gateway --log file iot-gateway.jsonl AND the senders'
--send-log CSVs, named send_*.csv):
  --plain-dir   run without authentication (gateway --mode plain)
  --hmac-dir    run with HMAC             (gateway --mode hmac)
  --bench       CSV from bench_verify.py (optional)
  --reboot      CSV from reboot_test.py (optional)

Outputs in --out:
  results_tables.md         Markdown tables; every number names its source file
  overhead_summary.csv      the same numbers, machine-readable
  fig_bytes.png             bytes per message, field breakdown
  fig_verify_time.png       gateway check time per message (ECDF)
  fig_latency.png           end-to-end latency (ECDF)

  python3 analyze.py --plain-dir ../logs/plain --hmac-dir ../logs/hmac \
      --bench ../results/bench_verify.csv --reboot ../results/reboot_test_output.csv --out ../results
"""
import argparse
import csv
import glob
import json
import os
import statistics

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

# Reference palette (dataviz skill), light mode, print-friendly
C_PLAIN = "#257de0"   # categorical slot 1, blue
C_HMAC = "#f47230"    # categorical slot 2, orange
INK = "#191919"
INK2 = "#666666"
GRID = "#e6e6e6"


def rel(path, base):
    return os.path.relpath(path, base).replace("\\", "/")


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return float("nan")
    k = (len(xs) - 1) * p / 100
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def stats(xs):
    return {"n": len(xs), "mean": statistics.fmean(xs), "median": statistics.median(xs),
            "p95": pct(xs, 95), "p99": pct(xs, 99), "max": max(xs)}


def load_run(d, mode):
    acc_path = os.path.join(d, "iot-gateway.jsonl")
    acc = [json.loads(l) for l in open(acc_path, encoding="utf-8") if l.strip()]
    acc = [r for r in acc if r.get("mode") == mode]
    sends = {}
    send_files = sorted(glob.glob(os.path.join(d, "send_*.csv")))
    for p in send_files:
        for row in csv.DictReader(open(p, encoding="utf-8")):
            k = (row["device"], int(row["seq"])) if mode == "plain" else (row["device"], int(row["epoch"]), int(row["seq"]))
            sends[k] = int(row["send_ns"])
    lat = []
    for r in acc:
        k = (r["device"], r["seq"]) if mode == "plain" else (r["device"], r["epoch"], r["seq"])
        if k in sends:
            lat.append((r["done_ns"] - sends[k]) / 1e6)  # ms
    n_sent = len(sends)
    return {
        "acc_path": acc_path, "send_files": send_files,
        "bytes": [r["bytes"] for r in acc],
        "verify_us": [r["verify_ns"] / 1000 for r in acc],
        "hmac_us": [r["hmac_ns"] / 1000 for r in acc],
        "lat_ms": lat, "n_acc": len(acc), "n_sent": n_sent,
    }


def style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(INK2)
    ax.tick_params(colors=INK2, labelsize=9)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def ecdf_plot(series, xlabel, title, source, path, logx=False):
    fig, ax = plt.subplots(figsize=(6.4, 3.6), dpi=200)
    style(ax)
    for label, xs, color in series:
        xs = sorted(xs)
        ys = [(i + 1) / len(xs) for i in range(len(xs))]
        ax.step(xs, ys, where="post", color=color, linewidth=2, label=label)
        med = statistics.median(xs)
        ax.plot([med], [0.5], "o", color=color, markersize=8, markeredgecolor="white", markeredgewidth=2, zorder=3)
        ax.annotate(f"{label}: median {med:.3g}", (med, 0.5), textcoords="offset points",
                    xytext=(8, -14 if color == C_PLAIN else 8), fontsize=8.5, color=INK)
    if logx:
        ax.set_xscale("log")
    ax.set_xlabel(xlabel, color=INK, fontsize=10)
    ax.set_ylabel("fraction of messages ≤ x", color=INK, fontsize=10)
    ax.set_ylim(0, 1.02)
    ax.set_title(title, color=INK, fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=9, loc="lower right")
    fig.text(0.01, 0.01, "Source: " + source, fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def bytes_plot(plain_b, hmac_b, source, path):
    """Horizontal bars: plain message vs HMAC message split into (same fields | epoch | tag)."""
    tag_field = len(', "tag": ""') + 64  # json.dumps default separators, as in the original sender
    epoch_field = hmac_b - plain_b - tag_field
    fig, ax = plt.subplots(figsize=(6.4, 2.4), dpi=200)
    style(ax)
    ax.grid(axis="y", visible=False)
    y = [1, 0]
    ax.barh(y[0], plain_b, color=C_PLAIN, height=0.5, edgecolor="white", linewidth=2)
    ax.barh(y[1], plain_b, color=C_PLAIN, height=0.5, edgecolor="white", linewidth=2)
    ax.barh(y[1], epoch_field, left=plain_b, color="#9c9c9c", height=0.5, edgecolor="white", linewidth=2)
    ax.barh(y[1], tag_field, left=plain_b + epoch_field, color=C_HMAC, height=0.5, edgecolor="white", linewidth=2)
    ax.set_yticks(y, ["no auth", "HMAC"], color=INK, fontsize=10)
    ax.text(plain_b + 3, y[0], f"{plain_b} B", va="center", fontsize=9, color=INK)
    ax.text(hmac_b + 3, y[1], f"{hmac_b} B  (+{hmac_b - plain_b} B, +{100 * (hmac_b - plain_b) / plain_b:.0f}%)",
            va="center", fontsize=9, color=INK)
    ax.text(plain_b + epoch_field + tag_field / 2, y[1], f"tag {tag_field} B", va="center", ha="center",
            fontsize=8, color="white")
    ax.set_xlim(0, hmac_b * 1.45)
    ax.set_xlabel("UDP payload bytes per message (median)", color=INK, fontsize=10)
    ax.set_title("Bytes per message", color=INK, fontsize=11, loc="left")
    fig.text(0.01, 0.01, "Source: " + source + "   grey = epoch field", fontsize=7, color=INK2)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plain-dir", required=True)
    ap.add_argument("--hmac-dir", required=True)
    ap.add_argument("--bench")
    ap.add_argument("--reboot")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    base = os.path.abspath(os.path.join(a.out, ".."))

    P, H = load_run(a.plain_dir, "plain"), load_run(a.hmac_dir, "hmac")
    pa, ha = rel(P["acc_path"], base), rel(H["acc_path"], base)
    ps = ", ".join(rel(p, base) for p in P["send_files"])
    hs = ", ".join(rel(p, base) for p in H["send_files"])

    md, rows = [], []

    def add(metric, unit, pv, hv, src_p, src_h):
        d = hv - pv
        rel_pct = 100 * d / pv if pv else float("nan")
        rel_txt = f"{rel_pct:+.0f}%" if pv else "n/a"
        md.append(f"| {metric} | {unit} | {pv:.4g} | {hv:.4g} | {d:+.4g} ({rel_txt}) | `{src_p}` / `{src_h}` |")
        rows.append([metric, unit, pv, hv, d, rel_pct, src_p, src_h])

    md.append("### Table R1 - Overhead of authentication (end-to-end runs)\n")
    md.append(f"Messages: no auth {P['n_acc']} accepted of {P['n_sent']} sent; "
              f"HMAC {H['n_acc']} accepted of {H['n_sent']} sent.\n")
    md.append("| Metric | Unit | No auth | HMAC | Difference | Source (no auth / HMAC) |")
    md.append("|---|---|---|---|---|---|")
    bp, bh = statistics.median(P["bytes"]), statistics.median(H["bytes"])
    add("Payload bytes per message (median)", "B", bp, bh, pa, ha)
    sp, sh = stats(P["verify_us"]), stats(H["verify_us"])
    for k in ("median", "mean", "p95", "p99"):
        add(f"Gateway check time per message ({k})", "µs", sp[k], sh[k], pa, ha)
    add("of which HMAC + compare_digest (median)", "µs", 0.0, statistics.median(H["hmac_us"]), pa, ha)
    lp, lh = stats(P["lat_ms"]), stats(H["lat_ms"])
    for k in ("median", "mean", "p95", "p99"):
        add(f"End-to-end latency ({k})", "ms", lp[k], lh[k], f"{pa} + {ps}", f"{ha} + {hs}")

    if a.bench:
        B = {"plain": [], "hmac": []}
        for r in csv.DictReader(open(a.bench, encoding="utf-8")):
            B[r["mode"]].append(int(r["check_ns"]) / 1000)
        bs = rel(os.path.abspath(a.bench), base)
        md.append("\n### Table R2 - Gateway check time, isolated micro-benchmark (no network)\n")
        md.append("| Mode | n | median µs | mean µs | p95 µs | p99 µs | Source |")
        md.append("|---|---|---|---|---|---|---|")
        for m in ("plain", "hmac"):
            s = stats(B[m])
            md.append(f"| {m} | {s['n']} | {s['median']:.2f} | {s['mean']:.2f} | {s['p95']:.2f} | {s['p99']:.2f} | `{bs}` |")
        mp, mh = statistics.median(B["plain"]), statistics.median(B["hmac"])
        md.append(f"\nAdded cost of authentication (median): {mh - mp:.2f} µs per message "
                  f"-> at most ~{1e6 / mh:,.0f} msg/s on one core for the HMAC check (source: `{bs}`).")

    if a.reboot:
        rs = rel(os.path.abspath(a.reboot), base)
        md.append(f"\n### Table R3 - Reboot test verdicts (source: `{rs}`)\n")
        md.append("| Phase | Case | Expected | Observed | Result |")
        md.append("|---|---|---|---|---|")
        for r in csv.DictReader(open(a.reboot, encoding="utf-8")):
            md.append(f"| {r['phase']} | {r['case']} | {r['expected']} | {r['observed']} | {r['result']} |")

    with open(os.path.join(a.out, "results_tables.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    with open(os.path.join(a.out, "overhead_summary.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["metric", "unit", "no_auth", "hmac", "diff", "diff_pct", "source_no_auth", "source_hmac"])
        w.writerows(rows)

    bytes_plot(int(bp), int(bh), f"{pa}, {ha}", os.path.join(a.out, "fig_bytes.png"))
    ecdf_plot([("no auth", P["verify_us"], C_PLAIN), ("HMAC", H["verify_us"], C_HMAC)],
              "gateway check time per message (µs, log scale)", "Verification time at the gateway",
              f"{pa}, {ha} (field verify_ns)", os.path.join(a.out, "fig_verify_time.png"), logx=True)
    ecdf_plot([("no auth", P["lat_ms"], C_PLAIN), ("HMAC", H["lat_ms"], C_HMAC)],
              "end-to-end latency, send -> accepted (ms)", "End-to-end latency",
              f"{pa}, {ha}, send_*.csv", os.path.join(a.out, "fig_latency.png"))
    print("\n".join(md))
    print(f"\nwritten to {a.out}: results_tables.md, overhead_summary.csv, fig_bytes.png, fig_verify_time.png, fig_latency.png")


if __name__ == "__main__":
    main()
