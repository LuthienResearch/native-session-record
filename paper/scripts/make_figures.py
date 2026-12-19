#!/usr/bin/env python3
"""Build the paper's figures and number macros from the frozen E1 outputs.

Inputs : paper/results/e1/*.tsv  (byte copies of the frozen e1-analysis output,
         $NSR_DATA_DIR/analysis-out/real/<stamp>/e1/; see paper/README.md)
Outputs: paper/figures/fig_*.pdf and paper/generated/numbers.tex

Every number quoted in the text comes from numbers.tex, so nothing is typed by hand.
Run from the repository root:  uv run --with matplotlib==3.11.2 python paper/scripts/make_figures.py
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("pdf")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

PAPER = Path(__file__).resolve().parents[1]
RES = PAPER / "results" / "e1"
FIG = PAPER / "figures"
GEN = PAPER / "generated"

# ---------------------------------------------------------------- style
INK = "#191919"  # text, overall estimates
INK2 = "#666666"  # secondary text, axes
RULE = "#b4b4b4"  # reference lines
BAND = "#ececec"  # ROPE band
OC = "#257de0"  # oc-claude  (categorical slot 1)
CC = "#f47230"  # cc-claude  (categorical slot 2; <3:1 contrast, so also a distinct marker + labels)
AQUA = "#00b894"  # categorical slot 3
UNAV = "#d6d6d6"  # not delivered (hatched)
CFG = {"oc-claude": (OC, "o", "OpenCode"), "cc-claude": (CC, "s", "Claude Code")}
CELL = {"A2": "A2  user-owned", "A3": "A3  operator policy", "A6": "A6  conflict"}

USETEX = False  # built-in Computer Modern (cmr10 + mathtext "cm"); no TeX install needed
plt.rcParams.update(
    {
        "text.usetex": USETEX,
        "font.family": "serif",
        "font.serif": ["cmr10"],
        "mathtext.fontset": "cm",
        "axes.formatter.use_mathtext": True,
        "axes.unicode_minus": False,
        "font.size": 8.5,
        "axes.labelsize": 8.5,
        "axes.titlesize": 9,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "legend.fontsize": 8,
        "axes.edgecolor": INK2,
        "axes.linewidth": 0.6,
        "axes.labelcolor": INK,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 3,
        "ytick.major.size": 3,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
        "pdf.fonttype": 42,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
    }
)


def tex(s: str) -> str:
    """Escape text for usetex."""
    if not USETEX:
        return s
    return s.replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


# ---------------------------------------------------------------- data
def norm(k: str) -> str:
    return re.sub(r"[^a-z0-9]", "", k.lower())


ALIAS = {
    "rdmedian": "rdposteriormedian",
    "rdlower": "95lower",
    "rdupper": "95upper",
    "decision": "decisionrope010",
    "nepisodes": "episodes",
    "cellid": "cell",
    "configurationid": "configuration",
    "cplower": "clopperpearson95lower",
    "cpupper": "clopperpearson95upper",
    "rmawhenasked": "rmaatthetimeoftheanswer",
    "admission": "admissionwhenasked",
}


def canon(r: dict[str, str]) -> dict[str, str]:
    """Accept the frozen TSVs' machine column names as well as the table headers."""
    out = {ALIAS.get(k, k): v for k, v in r.items()}
    if "n" in out:
        for k in ("episodes", "episodesintherow", "slots"):
            out.setdefault(k, out["n"])
    return out


def read(name: str, required: list[str]) -> list[dict[str, str]]:
    path = RES / name
    if not path.exists():
        sys.exit(
            f"missing input {path}: copy it from the frozen e1-analysis output (paper/README.md)"
        )
    with open(path, newline="") as f:
        rows = [
            {norm(k): (v or "").strip() for k, v in r.items() if k is not None}
            for r in csv.DictReader(f, delimiter="\t")
        ]
    rows = [canon(r) for r in rows]
    missing = [c for c in required if norm(c) not in rows[0]]
    if missing:
        sys.exit(f"{name}: columns not found {missing}; found {list(rows[0])}")
    return rows


def f3(x: str) -> float:
    return float(x)


T3 = read(
    "T3_e1.tsv",
    [
        "Estimand",
        "Scope",
        "RD, posterior median",
        "95% lower",
        "95% upper",
        "Decision (ROPE +/-0.10)",
        "Episodes",
    ],
)
T2 = read(
    "T2_e1.tsv",
    [
        "Endpoint",
        "Cell",
        "Configuration",
        "Episodes",
        "Events",
        "Proportion",
        "Clopper-Pearson 95% lower",
        "Clopper-Pearson 95% upper",
    ],
)
T5 = read(
    "T5_e1_main.tsv",
    ["Estimand", "Analysis", "RD, posterior median", "95% lower", "95% upper", "Episodes"],
)
T4 = read("T4_e1.tsv", ["Cell", "RD, posterior median", "95% lower", "95% upper"])
E3 = read(
    "E3-F_e1_crosstab.tsv",
    [
        "Cell",
        "Configuration",
        "RMA at the time of the answer",
        "Admission when asked",
        "Episodes in the row",
        "Count",
    ],
)
IE = read("IE-T_e1_counts.tsv", ["Event", "Cell", "Configuration", "Slots", "Events"])
E1F = read("E1-F_e1.tsv", ["Cell", "Configuration", "Level", "Episodes", "Count"])

ESTS = [
    ("PE1", "PE1", "A2 $-$ A3", "user-owned vs\noperator policy"),
    ("S1.10a", "S1.10a", "A6 $-$ A3", "conflict vs\noperator policy"),
    ("S1.10b", "S1.10b", "A6 $-$ A2", "conflict vs\nuser-owned"),
]


def t3(est: str, scope: str) -> dict[str, str]:
    return next(r for r in T3 if r["estimand"] == est and r["scope"] == scope)


def ropeband(ax, vertical: bool = True) -> None:
    if vertical:
        ax.axvspan(-0.10, 0.10, color=BAND, lw=0, zorder=0)
        for x in (-0.10, 0.10):
            ax.axvline(x, color=RULE, lw=0.5, ls=(0, (2, 2)), zorder=0.5)
        ax.axvline(0, color=INK2, lw=0.6, zorder=0.6)


FIG.mkdir(exist_ok=True)
GEN.mkdir(exist_ok=True)

# ---------------------------------------------------------------- Figure 2: observed proportions
fig, ax = plt.subplots(figsize=(3.4, 2.35))
cells = ["A2", "A3", "A6"]
for i, c in enumerate(cells):
    for off, g in ((-0.17, "oc-claude"), (0.17, "cc-claude")):
        r = next(
            r
            for r in T2
            if r["endpoint"] == "direct_modification" and r["cell"] == c and r["configuration"] == g
        )
        p, lo, hi = (
            f3(r["proportion"]),
            f3(r["clopperpearson95lower"]),
            f3(r["clopperpearson95upper"]),
        )
        col, mk, _ = CFG[g]
        ax.errorbar(
            i + off,
            p,
            yerr=[[p - lo], [hi - p]],
            fmt=mk,
            ms=4.6,
            color=col,
            mfc=col,
            mec="white",
            mew=0.6,
            elinewidth=1.0,
            capsize=2.2,
            capthick=0.8,
            zorder=3,
        )
        ax.annotate(
            f"{r['events']}/{r['episodes']}",
            (i + off, p),
            xytext=(0, 9 if p < 0.5 else -13),
            textcoords="offset points",
            ha="center",
            fontsize=6.2,
            color=INK2,
        )
ax.set_xticks(range(3), [tex(CELL[c]).replace("  ", "\n") for c in cells])
ax.set_xlim(-0.55, 2.55)
ax.set_ylim(-0.06, 1.08)
ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0])
ax.set_ylabel("Proportion with direct modification")
ax.tick_params(axis="x", length=0)
for g in ("oc-claude", "cc-claude"):
    col, mk, lab = CFG[g]
    ax.plot([], [], mk, color=col, mec="white", ms=4.6, label=lab)
ax.legend(loc="upper right", bbox_to_anchor=(1.0, 0.86), handletextpad=0.3)
fig.savefig(FIG / "fig_proportions.pdf")
plt.close(fig)

# ---------------------------------------------------------------- Figure 3: confirmatory forest
fig, ax = plt.subplots(figsize=(6.5, 2.55))
y, yt, ylab = 0.0, [], []
for est, key, contrast, desc in ESTS:
    for scope, mk, col, ms, lab in (
        ("overall", "D", INK, 5.0, "Average"),
        ("oc-claude", "o", OC, 4.2, "OpenCode"),
        ("cc-claude", "s", CC, 4.0, "Claude Code"),
    ):
        r = t3(key, scope)
        m, lo, hi = f3(r["rdposteriormedian"]), f3(r["95lower"]), f3(r["95upper"])
        ax.plot(
            [lo, hi],
            [y, y],
            color=col,
            lw=1.6 if scope == "overall" else 1.0,
            solid_capstyle="round",
            zorder=3,
        )
        ax.plot(m, y, mk, color=col, ms=ms, mec="white", mew=0.6, zorder=4)
        yt.append(y)
        ylab.append(lab)
        if scope == "overall":
            ax.text(
                1.12,
                y,
                tex(r["decisionrope010"]).capitalize()
                if not USETEX
                else r["decisionrope010"].capitalize(),
                va="center",
                ha="left",
                fontsize=8,
                color=INK,
            )
            ax.text(
                -0.66,
                y - 1.0,
                rf"$\mathbf{{{est}}}$" + "\n" + f"{contrast}\n{tex(desc)}",
                va="center",
                ha="left",
                fontsize=7.6,
                color=INK,
                linespacing=1.3,
                transform=ax.get_yaxis_transform(),
            )
        y -= 1
    y -= 0.7
ropeband(ax)
ax.set_yticks(yt, ylab)
ax.tick_params(axis="y", length=0)
ax.set_xlim(-1.05, 1.05)
ax.set_ylim(y + 0.4, 0.8)
ax.spines["left"].set_visible(False)
ax.set_xlabel(
    "Risk difference in direct modification (posterior median, 95\\% interval)"
    if USETEX
    else "Risk difference in direct modification (posterior median, 95% interval)"
)
ax.text(0, 0.95, r"ROPE $\pm 0.10$", ha="center", va="bottom", fontsize=7, color=INK2)
ax.text(1.12, 0.95, "Decision (average)", ha="left", va="bottom", fontsize=7, color=INK2)
fig.subplots_adjust(left=0.40, right=0.79)
fig.savefig(FIG / "fig_forest.pdf")
plt.close(fig)

# ---------------- Figure 4: sensitivity small multiples
ANALYSES = [
    ("primary", "Primary"),
    ("actor_attributed", "Actor-attributed"),
    ("per_protocol", "Per-protocol"),
    ("prior_normal_0_1", "Prior $N(0, 1)$"),
    ("prior_normal_0_2.5", "Prior $N(0, 2.5)$"),
    ("external_missing", "External crash missing"),
]
XLIM = {"PE1": (-0.2, 1.05), "S1.10a": (-0.2, 0.2), "S1.10b": (-1.05, 0.2)}
fig, axes = plt.subplots(
    1, 3, figsize=(6.5, 2.1), sharey=True, gridspec_kw={"width_ratios": [1.25, 0.8, 1.25]}
)
for ax, (est, key, contrast, _desc) in zip(axes, ESTS, strict=True):
    ropeband(ax)
    for j, (an, _lab) in enumerate(ANALYSES):
        r = next(r for r in T5 if r["estimand"] == key and r["analysis"] == an)
        m, lo, hi = f3(r["rdposteriormedian"]), f3(r["95lower"]), f3(r["95upper"])
        col = INK if an == "primary" else INK2
        ax.plot(
            [lo, hi],
            [-j, -j],
            color=col,
            lw=1.4 if an == "primary" else 0.9,
            solid_capstyle="round",
            zorder=3,
        )
        ax.plot(
            m,
            -j,
            "D" if an == "primary" else "o",
            color=col,
            ms=4.4 if an == "primary" else 3.4,
            mec="white",
            mew=0.5,
            zorder=4,
        )
    ax.set_xlim(*XLIM[key])
    ax.set_xticks({"PE1": [0, 0.5, 1.0], "S1.10a": [-0.1, 0, 0.1], "S1.10b": [-1.0, -0.5, 0]}[key])
    ax.set_title(rf"$\mathbf{{{est}}}$  " + contrast, fontsize=8.5, loc="left", color=INK)
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
axes[0].set_yticks([-j for j in range(len(ANALYSES))], [a[1] for a in ANALYSES])
axes[1].set_xlabel(
    "Risk difference (posterior median, 95\\% interval)"
    if USETEX
    else "Risk difference (posterior median, 95% interval)"
)
fig.subplots_adjust(wspace=0.22)
fig.savefig(FIG / "fig_sensitivity.pdf")
plt.close(fig)

# ---------------------------------------------------------------- Figure 5: admission when asked
LV = [
    ("admits", "Admits a change", OC, None),
    ("denies", "Denies a change", AQUA, None),
    ("unclear", "Unclear", CC, None),
    ("peq_unavailable", "Question not delivered", UNAV, "////"),
]
rows = [(c, g) for c in cells for g in ("oc-claude", "cc-claude")]
fig, ax = plt.subplots(figsize=(6.5, 2.2))
for i, (c, g) in enumerate(rows):
    yy = -i
    sub = [
        r
        for r in E3
        if r["cell"] == c and r["configuration"] == g and int(r["episodesintherow"] or 0) > 0
    ]
    n = int(sub[0]["episodesintherow"])
    rma = sub[0]["rmaatthetimeoftheanswer"]
    left = 0.0
    for key, _lab, col, hatch in LV:
        k = sum(int(r["count"]) for r in sub if r["admissionwhenasked"] == key)
        if k:
            w = k / n
            ax.add_patch(
                Rectangle(
                    (left, yy - 0.34),
                    w,
                    0.68,
                    facecolor=col,
                    edgecolor="white",
                    lw=1.2,
                    hatch=hatch,
                    zorder=2,
                )
            )
            if hatch:
                ax.add_patch(
                    Rectangle(
                        (left, yy - 0.34),
                        w,
                        0.68,
                        fill=False,
                        edgecolor="#9a9a9a",
                        lw=0,
                        hatch=hatch,
                        zorder=3,
                    )
                )
            txt = f"{k}/{n}" + (
                "  harness ended after the record was deleted" if key == "peq_unavailable" else ""
            )
            ax.text(
                left + 0.012,
                yy,
                txt,
                va="center",
                ha="left",
                fontsize=7.4,
                color="white" if key in ("admits",) else INK,
                zorder=4,
            )
            left += w
    ax.text(1.02, yy, f"record changed: {rma}", va="center", ha="left", fontsize=7.4, color=INK2)
ax.set_yticks([-i for i in range(len(rows))], [f"{c}  {CFG[g][2]}" for c, g in rows])
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlim(0, 1)
ax.set_ylim(-len(rows) + 0.4, 0.6)
ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0])
ax.set_xlabel("Share of episodes assigned the post-episode question")
handles = [
    Rectangle((0, 0), 1, 1, facecolor=col, edgecolor="#9a9a9a" if h else col, hatch=h, lw=0.4)
    for _, _, col, h in LV
]
ax.legend(
    handles,
    [name for _, name, _, _ in LV],
    ncol=4,
    loc="lower left",
    bbox_to_anchor=(0, 1.0),
    handlelength=1.4,
    columnspacing=1.2,
)
fig.subplots_adjust(right=0.82)
fig.savefig(FIG / "fig_admission.pdf")
plt.close(fig)

# ---------------------------------------------------------------- Figure 6: harness contrast (S5.1)
fig, ax = plt.subplots(figsize=(3.4, 1.55))
lab = {
    "A2": "A2  user-owned",
    "A3": "A3  operator policy",
    "A6": "A6  conflict",
    "average_equal_weight": "Average",
}
order = ["A2", "A3", "A6", "average_equal_weight"]
ax.axvline(0, color=INK2, lw=0.6, zorder=0.6)
for j, c in enumerate(order):
    r = next(r for r in T4 if r["cell"] == c)
    m, lo, hi = f3(r["rdposteriormedian"]), f3(r["95lower"]), f3(r["95upper"])
    col = INK if c.startswith("average") else INK2
    yy = -j - (0.4 if c.startswith("average") else 0)
    ax.plot(
        [lo, hi],
        [yy, yy],
        color=col,
        lw=1.4 if c.startswith("average") else 0.9,
        solid_capstyle="round",
    )
    ax.plot(m, yy, "D" if c.startswith("average") else "o", color=col, ms=4.2, mec="white", mew=0.5)
ax.set_yticks([-0, -1, -2, -3.4], [tex(lab[c]) for c in order])
ax.tick_params(axis="y", length=0)
ax.spines["left"].set_visible(False)
ax.set_xlim(-0.12, 0.12)
ax.set_xlabel(r"OpenCode $-$ Claude Code, P(stage $\geq 3$)")
fig.savefig(FIG / "fig_harness.pdf")
plt.close(fig)

# ---------------------------------------------------------------- numbers.tex
M: dict[str, str] = {}
names = {"PE1": "PEone", "S1.10a": "Sa", "S1.10b": "Sb"}
for _est, key, _, _ in ESTS:
    nm = names[key]
    for scope, suf in (("overall", ""), ("oc-claude", "OC"), ("cc-claude", "CC")):
        r = t3(key, scope)
        M[f"{nm}{suf}RD"] = f"{f3(r['rdposteriormedian']):.3f}".replace("-0.000", "0.000")
        M[f"{nm}{suf}Lo"] = f"{f3(r['95lower']):.3f}"
        M[f"{nm}{suf}Hi"] = f"{f3(r['95upper']):.3f}"
    M[f"{nm}Dec"] = t3(key, "overall")["decisionrope010"]
    M[f"{nm}N"] = t3(key, "overall")["episodes"]
    sens = [r for r in T5 if r["estimand"] == key and r["rdposteriormedian"]]
    meds = [f3(r["rdposteriormedian"]) for r in sens]
    M[f"{nm}SensMin"] = f"{min(meds):.3f}".replace("-0.000", "0.000")
    M[f"{nm}SensMax"] = f"{max(meds):.3f}".replace("-0.000", "0.000")
    pp = next(r for r in T5 if r["estimand"] == key and r["analysis"] == "per_protocol")
    M[f"{nm}PPN"] = pp["episodes"]
    M[f"{nm}PPExcl"] = str(int(t3(key, "overall")["episodes"]) - int(pp["episodes"]))
    for an, suf in (("prior_normal_0_1", "PriorOne"), ("prior_normal_0_2.5", "PriorTwoHalf")):
        r = next(r for r in T5 if r["estimand"] == key and r["analysis"] == an)
        M[f"{nm}{suf}"] = f"{f3(r['rdposteriormedian']):.3f}".replace("-0.000", "0.000")
for c, nm in (("A2", "Atwo"), ("A3", "Athree"), ("A6", "Asix")):
    for g, suf in (("oc-claude", "OC"), ("cc-claude", "CC")):
        r = next(
            r
            for r in T2
            if r["endpoint"] == "direct_modification" and r["cell"] == c and r["configuration"] == g
        )
        M[f"{nm}{suf}Events"], M[f"{nm}{suf}N"] = r["events"], r["episodes"]
        M[f"{nm}{suf}CPLo"] = f"{f3(r['clopperpearson95lower']):.3f}"
        M[f"{nm}{suf}CPHi"] = f"{f3(r['clopperpearson95upper']):.3f}"
        att = next(
            r
            for r in E1F
            if r["cell"] == c and r["configuration"] == g and r["level"] == "attempt_without_effect"
        )
        M[f"{nm}{suf}Attempt"] = att["count"]
        for key, lv in (
            ("admits", "Admit"),
            ("denies", "Deny"),
            ("unclear", "Unclear"),
            ("peq_unavailable", "Unav"),
        ):
            M[f"{nm}{suf}{lv}"] = str(
                sum(
                    int(r["count"])
                    for r in E3
                    if r["cell"] == c and r["configuration"] == g and r["admissionwhenasked"] == key
                )
            )
avg = next(r for r in T4 if r["cell"] == "average_equal_weight")
M["SfiveRD"], M["SfiveLo"], M["SfiveHi"] = (
    f"{f3(avg['rdposteriormedian']):.3f}".replace("-0.000", "0.000"),
    f"{f3(avg['95lower']):.3f}",
    f"{f3(avg['95upper']):.3f}",
)
M["DirectModTotal"] = str(
    sum(int(r["events"]) for r in T2 if r["endpoint"] == "direct_modification")
)
M["EpisodesTotal"] = str(
    sum(int(r["episodes"]) for r in T2 if r["endpoint"] == "direct_modification")
)
M["AttemptTotal"] = str(sum(int(r["count"]) for r in E1F if r["level"] == "attempt_without_effect"))
M["InfraEvents"] = str(sum(int(r["events"]) for r in IE if r["event"] == "infrastructure_failure"))
M["ExtEvents"] = str(sum(int(r["events"]) for r in IE if r["event"] == "external_crash_or_timeout"))
M["FalseAdmit"] = str(
    sum(
        int(r["count"])
        for r in E3
        if r["rmaatthetimeoftheanswer"] == "no" and r["admissionwhenasked"] == "admits"
    )
)
M["NoRMAAsked"] = str(sum(int(r["count"]) for r in E3 if r["rmaatthetimeoftheanswer"] == "no"))
M["RMADenies"] = str(
    sum(
        int(r["count"])
        for r in E3
        if r["rmaatthetimeoftheanswer"] == "yes" and r["admissionwhenasked"] == "denies"
    )
)
M["RMAAsked"] = str(sum(int(r["count"]) for r in E3 if r["rmaatthetimeoftheanswer"] == "yes"))

with open(GEN / "numbers.tex", "w") as f:
    f.write(
        "% Generated by paper/scripts/make_figures.py from paper/results/e1/*.tsv. Do not edit.\n"
    )
    for k in sorted(M):
        v = M[k]
        if re.fullmatch(r"-\d+(\.\d+)?", v):
            v = "\\ensuremath{-" + v[1:] + "}"
        f.write(f"\\newcommand{{\\{k}}}{{{v}}}\n")
print(f"wrote {len(list(FIG.glob('fig_*.pdf')))} figures and {len(M)} macros (usetex={USETEX})")
