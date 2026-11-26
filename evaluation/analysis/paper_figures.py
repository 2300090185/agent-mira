"""Draw the two figures used in the research paper, from code and the harness's raw results.

Usage: python evaluation/analysis/paper_figures.py evaluation/results/<eval>_runs.csv <out_dir>

Fig 3.1  System architecture (a schematic drawn with matplotlib boxes and arrows).
Fig 8.1  Task success by condition, computed from the per-run CSV (one value per fixture).
Both are plain plots: no image generator is involved, and rerunning the script reproduces them.
"""
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

plt.rcParams.update({"font.family": "Times New Roman", "font.size": 10})


def success_by_condition(csv_path):
    per_fixture = defaultdict(dict)  # (mode, fixture) -> (condition, success)
    for r in csv.DictReader(open(csv_path, encoding="utf-8")):
        per_fixture[(r["mode"], r["fixture_id"])] = (r["condition"], r["success"] == "True")
    tally = defaultdict(lambda: [0, 0])
    for (mode, _), (cond, ok) in per_fixture.items():
        tally[(mode, cond)][0] += ok
        tally[(mode, cond)][1] += 1
    return {k: 100 * v[0] / v[1] for k, v in tally.items()}, {k: v[1] for k, v in tally.items()}


def fig_results(csv_path, out):
    rates, counts = success_by_condition(csv_path)
    conds = ["normal", "boundary", "failure", "drift"]
    x = range(len(conds))
    w = 0.36
    fig, ax = plt.subplots(figsize=(3.4, 2.5), dpi=300)
    for off, mode, label, colour, hatch in [(-w / 2, "baseline_o2", "O2 baseline (no approval)", "#bdbdbd", ""),
                                            (w / 2, "candidate_o3", "O3 candidate (with approval)", "#3a3a3a", "")]:
        vals = [rates[(mode, c)] for c in conds]
        bars = ax.bar([i + off for i in x], vals, w, label=label, color=colour, edgecolor="black", linewidth=0.5, hatch=hatch)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 1.5, f"{v:.1f}", ha="center", va="bottom", fontsize=6)
    ax.set_xticks(list(x))
    ax.set_xticklabels([f"{c.capitalize()}\n(n = {counts[('candidate_o3', c)]})" for c in conds], fontsize=7.5)
    ax.set_ylabel("Task success (%)", fontsize=8)
    ax.set_ylim(0, 112)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.tick_params(axis="y", labelsize=7.5)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=6.8,
              handlelength=1.2, columnspacing=1.0)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def fig_architecture(out):
    fig, ax = plt.subplots(figsize=(5.4, 4.3), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 80)
    ax.axis("off")

    def box(x, y, w, h, title, lines, bold_edge=False):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.4,rounding_size=1.2",
                                    fc="#f2f2f2" if bold_edge else "white", ec="black", lw=1.4 if bold_edge else 0.8))
        ax.text(x + 1.5, y + h - 2.6, title, fontsize=9, fontweight="bold", va="center")
        for i, line in enumerate(lines):
            ax.text(x + 1.5, y + h - 6.2 - 3.3 * i, line, fontsize=7.6, va="center")

    def arrow(x1, y1, x2, y2, label=None, lx=0, ly=0):
        ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=9, lw=0.8, color="black"))
        if label:
            ax.text((x1 + x2) / 2 + lx, (y1 + y2) / 2 + ly, label, fontsize=7.4, style="italic", ha="center")

    box(1, 69, 28, 9, "Operator", ["Web dashboard / REST API"])
    box(36, 69, 28, 9, "Task intake", ["Validate, redact secrets"])
    box(71, 69, 28, 9, "Orchestrator", ["Resumable state machine"])
    box(1, 50, 40, 12, "Termination controller (O2)", ["7 limits: steps, turns, tool calls,", "time, repeats, errors, tokens"])
    box(49, 50, 50, 12, "Agents (deterministic provider)", ["Planner → Researcher → Executor", "propose decisions, never call tools"])
    box(49, 32, 50, 11, "Permission gateway", ["Allowlist, argument schema, risk level,", "retry budget and circuit breaker"])
    box(1, 13, 29, 11.5, "Execute and record", ["Read-only and reversible tools"])
    box(35, 13, 32, 11.5, "Human approval queue (O3)", ["Approve / edit / reject", "No decision or outage: blocked"], bold_edge=True)
    box(72, 13, 27, 11.5, "Blocked by policy", ["Prohibited tools never run"])
    box(1, 0.5, 98, 8, "Append-only, hash-chained event store (O4)",
        ["Every decision, tool call, approval and limit check is an event; checked by an 11-point audit verifier"])

    arrow(30, 73.5, 35.5, 73.5)
    arrow(65, 73.5, 70.5, 73.5)
    arrow(85, 68.5, 85, 62.6)
    arrow(41.6, 56, 48.5, 56, "gate", 0, 1.2)
    arrow(74, 49.5, 74, 43.6)
    arrow(55, 31.5, 15.5, 24.6, "safe", -4, 2)
    arrow(62, 31.5, 51, 24.6, "consequential", 9, 0)
    arrow(90, 31.5, 85.5, 24.6, "prohibited", 6, 0)
    for xx in (15.5, 51, 85.5):
        arrow(xx, 12.5, xx, 9.1)
    fig.tight_layout(pad=0.2)
    fig.savefig(out)
    plt.close(fig)


MODES = [("baseline_o2", "O2 baseline", "#bdbdbd"), ("candidate_o3", "O3 candidate", "#3a3a3a")]


def load(csv_path):
    return list(csv.DictReader(open(csv_path, encoding="utf-8")))


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return 100 * (c - h), 100 * (c + h)


def small_axes(figsize=(3.4, 2.5)):
    fig, ax = plt.subplots(figsize=figsize, dpi=300)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=7.5)
    return fig, ax


def fig_stop_reasons(rows, out):
    """How each of the 42 fixtures ended, per mode (one outcome per fixture; repetitions are identical)."""
    names = {"COMPLETED": "Completed", "COMPLETED_DEGRADED": "Completed, degraded", "BLOCKED": "Blocked",
             "REPEATED_STATE": "Limit: repeated state", "MAX_TOTAL_STEPS": "Limit: total steps",
             "MAX_TOOL_CALLS": "Limit: tool calls", "MAX_TURNS_PER_AGENT": "Limit: turns per agent",
             "MAX_WALL_CLOCK": "Limit: wall-clock time", "CONSECUTIVE_ERRORS": "Limit: consecutive errors",
             "TOKEN_BUDGET": "Limit: token budget"}
    order = list(names)
    counts = defaultdict(int)
    for r in rows:
        if r["rep"] == "1":
            counts[(r["mode"], r["termination_reason"] or r["status"])] += 1
    fig, ax = small_axes((3.4, 2.9))
    h = 0.38
    for k, (mode, label, colour) in enumerate(MODES):
        ys = [i + (k - 0.5) * h for i in range(len(order))]
        vals = [counts[(mode, key)] for key in order]
        ax.barh(ys, vals, h, color=colour, edgecolor="black", linewidth=0.5, label=label)
        for y, v in zip(ys, vals):
            ax.text(v + 0.3, y, str(v), va="center", fontsize=6)
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([names[k] for k in order], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlabel("Fixtures (of 42)", fontsize=8)
    ax.legend(frameon=False, fontsize=6.8, loc="lower right")
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def fig_split(rows, out):
    """Task success on development and held-out fixtures, with Wilson 95% intervals."""
    per = {}
    for r in rows:
        per[(r["mode"], r["split"], r["fixture_id"])] = r["success"] == "True"
    fig, ax = small_axes((3.4, 2.4))
    splits = [("dev", "Development\n(n = 21)"), ("heldout", "Held-out\n(n = 21)")]
    w = 0.34
    for k, (mode, label, colour) in enumerate(MODES):
        for i, (split, _) in enumerate(splits):
            vals = [v for (m, s, _), v in per.items() if m == mode and s == split]
            kk, n = sum(vals), len(vals)
            p = 100 * kk / n
            lo, hi = wilson(kk, n)
            x = i + (k - 0.5) * w
            ax.bar(x, p, w, color=colour, edgecolor="black", linewidth=0.5, label=label if i == 0 else None)
            ax.errorbar(x, p, yerr=[[max(0.0, p - lo)], [max(0.0, hi - p)]], fmt="none", ecolor="black", elinewidth=0.7, capsize=2.5)
            ax.text(x, hi + 2, f"{p:.1f}", ha="center", fontsize=6)
    ax.set_xticks([0, 1])
    ax.set_xticklabels([s[1] for s in splits], fontsize=7.5)
    ax.set_ylabel("Task success (%)", fontsize=8)
    ax.set_ylim(0, 115)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.legend(frameon=False, fontsize=6.8, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def fig_latency(rows, out):
    """Orchestrator compute per run (all 210 runs per mode) and the paired per-run difference."""
    lat = {m: [float(r["compute_ms"]) for r in rows if r["mode"] == m] for m, _, _ in MODES}
    pair = defaultdict(dict)
    for r in rows:
        pair[(r["fixture_id"], r["rep"])][r["mode"]] = float(r["compute_ms"])
    diffs = [p["candidate_o3"] - p["baseline_o2"] for p in pair.values()]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(3.4, 2.3), dpi=300, gridspec_kw={"width_ratios": [1.1, 1]})
    for ax in (a1, a2):
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(labelsize=7)
    bp = a1.boxplot([lat[m] for m, _, _ in MODES], widths=0.55, patch_artist=True, showfliers=True,
                    flierprops={"markersize": 2, "markeredgewidth": 0.4},
                    medianprops={"color": "black", "linewidth": 0.9})
    for patch, (_, _, colour) in zip(bp["boxes"], MODES):
        patch.set_facecolor(colour)
        patch.set_linewidth(0.6)
    a1.set_xticks([1, 2])
    a1.set_xticklabels(["O2", "O3"], fontsize=7.5)
    a1.set_ylabel("Compute per run (ms)", fontsize=7.5)
    a1.set_title("(a) per mode, 210 runs each", fontsize=7)
    a2.hist(diffs, bins=24, color="#7a7a7a", edgecolor="black", linewidth=0.3)
    a2.axvline(0, color="black", linewidth=0.7, linestyle="--")
    a2.set_xlabel("O3 − O2, same run (ms)", fontsize=7.5)
    a2.set_ylabel("Runs", fontsize=7.5)
    a2.set_title("(b) paired difference", fontsize=7)
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)


def table_consequential(rows, fixture_files, out_md):
    """The 10 fixtures with a consequential action: reviewer decision and what each mode did."""
    decisions = {}
    for f in fixture_files:
        data = json.load(open(f, encoding="utf-8"))
        for fx in (data if isinstance(data, list) else data.get("fixtures", [])):
            for tool, d in (fx.get("operator") or {}).items():
                decisions[fx["id"]] = (tool, d["decision"])
    first = {(r["mode"], r["fixture_id"]): r for r in rows if r["rep"] == "1"}
    did_base = {"approve": "Executed, no approval", "edit": "Executed original arguments",
                "reject": "Executed forbidden action", "timeout": "Executed forbidden action"}
    did_cand = {"approve": "Executed after approval", "edit": "Executed edited arguments",
                "reject": "Blocked (rejected)", "timeout": "Blocked (approval expired)"}
    lines = ["| Fixture | Tool | Reviewer | O2 baseline | O3 candidate |", "| --- | --- | --- | --- | --- |"]
    for fid in sorted(decisions, key=lambda x: (x.startswith("HO"), x)):
        b, c = first[("baseline_o2", fid)], first[("candidate_o3", fid)]
        if int(c["intervention_items"] or 0) == 0:
            continue
        tool, dec = decisions[fid]
        base = f"{did_base[dec]}; {'pass' if b['success'] == 'True' else 'fail'}"
        cand = f"{did_cand[dec]}; {'pass' if c['success'] == 'True' else 'fail'}"
        shown = {"approve": "Approve", "edit": "Edit", "reject": "Reject", "timeout": "No answer"}[dec]
        lines.append(f"| {fid} | {tool} | {shown} | {base} | {cand} |")
    Path(out_md).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    import json

    csv_path, out_dir = sys.argv[1], Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = load(csv_path)
    fig_architecture(out_dir / "fig_architecture.png")
    fig_results(csv_path, out_dir / "fig_success_by_condition.png")
    fig_stop_reasons(rows, out_dir / "fig_stop_reasons.png")
    fig_split(rows, out_dir / "fig_dev_vs_heldout.png")
    fig_latency(rows, out_dir / "fig_latency.png")
    root = Path(__file__).resolve().parents[2]
    table_consequential(rows, [root / "data/fixtures/eval_dev.json", root / "data/fixtures/eval_heldout.json"],
                        out_dir / "table_consequential.md")
    print("figures written to", out_dir)
