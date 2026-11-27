"""Generate Nik Studio branded charts for EP01 (Replacing Salah for Under €20M).

Outputs high-DPI PNGs to both:
- 02_analysis/exports/charts/
- 05_episodes/ep01_replacing_salah/02_data_charts/
"""

from __future__ import annotations

from pathlib import Path
import sys

import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from mplsoccer import Pitch, Radar, grid
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "02_analysis" / "src"))

from brand import add_nik_studio_bug, apply_nik_studio_style  # noqa: E402

DATA_PATH = PROJECT_ROOT / "01_data" / "processed" / "salah_rw_scouting_2025_26.csv"
CHARTS_DIR = PROJECT_ROOT / "02_analysis" / "exports" / "charts"
EP_CHARTS_DIR = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "02_data_charts"


def save_chart(fig: plt.Figure, filename: str) -> None:
    """Save opaque 300 DPI PNGs for standalone exports and transparent PNGs for HyperFrames overlays."""
    for folder in (CHARTS_DIR, EP_CHARTS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
        fig.savefig(folder / filename, dpi=300, facecolor=fig.get_facecolor())
    hf_charts = PROJECT_ROOT / "05_episodes" / "ep01_replacing_salah" / "05_hyperframes_project" / "assets" / "charts"
    hf_charts.mkdir(parents=True, exist_ok=True)
    fig.savefig(hf_charts / filename, dpi=300, transparent=True)
    plt.close(fig)


def build_scatter(cfg: dict, df: pd.DataFrame) -> None:
    """Chart 1: Market Value (€M) vs G+A per 90 with €20M Moneyball gate."""
    c = cfg["colors"]
    sub = df[(df["season"] == "2025-26") & df["ga_per90"].notna()].copy()

    fig, ax = plt.subplots(figsize=(16, 9))
    ax.set_xlim(8, 56)
    ax.set_ylim(0.10, 0.72)

    # Shaded Moneyball Value Zone (<= €20M)
    ax.axvspan(8, 20, color=c["accent_primary"], alpha=0.06, zorder=0)
    ax.axvline(20, color=c["accent_alert"], linestyle="--", linewidth=1.8, alpha=0.9, zorder=1)
    ax.axhline(0.30, color=c["reference_line"], linestyle="--", linewidth=1.1, alpha=0.6, zorder=1)

    ax.text(
        20.5,
        0.68,
        "€20M MONEYBALL CEILING -> ELIMINATED ABOVE",
        color=c["accent_alert"],
        fontsize=10.5,
        fontweight="bold",
        family="monospace",
    )
    ax.text(
        8.8,
        0.68,
        "SUB-€20M ZONE",
        color=c["accent_primary"],
        fontsize=10.5,
        fontweight="bold",
        family="monospace",
    )

    label_offsets = {
        "Mohamed Salah": (0.9, 0.018),
        "Maghnes Akliouche": (-1.0, 0.032),
        "Yankuba Minteh": (-1.2, -0.042),
        "Anis Hadj Moussa": (-1.0, 0.018),
        "Gustav Isaksen": (-0.6, 0.035),
        "Ilias Akhomach": (-0.6, -0.048),
    }
    label_ha = {
        "Anis Hadj Moussa": "right",
        "Maghnes Akliouche": "right",
        "Yankuba Minteh": "right",
        "Gustav Isaksen": "center",
        "Ilias Akhomach": "center",
    }

    for _, row in sub.iterrows():
        status = row["status"]
        x = float(row["market_value_eur_m"])
        y = float(row["ga_per90"])
        if status == "Finalist":
            ax.scatter(
                x,
                y,
                s=260,
                color=c["accent_primary"],
                edgecolors=c["accent_alert"],
                linewidths=2.4,
                zorder=5,
            )
            lbl_color = c["text_primary"]
        elif status == "Benchmark":
            ax.scatter(
                x,
                y,
                s=220,
                color=c["accent_compare"],
                edgecolors=c["text_primary"],
                linewidths=1.8,
                zorder=4,
            )
            lbl_color = c["text_primary"]
        else:
            ax.scatter(
                x,
                y,
                s=130,
                color=c["text_muted"],
                alpha=0.55,
                edgecolors=c["grid_border"],
                linewidths=1.2,
                zorder=3,
            )
            lbl_color = c["text_muted"]

        dx, dy = label_offsets.get(row["player"], (0.8, 0.015))
        extra = ""
        if row["player"] == "Ilias Akhomach":
            extra = " (1.9 xG / 0G)"
        elif row["player"] == "Gustav Isaksen":
            extra = " (0.28 G/90)"
        elif row["player"] == "Mohamed Salah":
            extra = " (25/26 Baseline)"
        ax.text(
            x + dx,
            y + dy,
            f"{row['player']} · €{x:.0f}M\n{y:.2f} G+A/90{extra}",
            color=lbl_color,
            fontsize=10,
            ha=label_ha.get(row["player"], "left"),
            fontweight="bold" if status != "Eliminated" else "normal",
            family="monospace",
        )

    ax.set_title(
        "THE €20M MONEYBALL GAUNTLET: MARKET VALUE VS OUTPUT (2025-26)",
        loc="left",
        fontsize=19,
        fontweight="bold",
        color=c["text_primary"],
        pad=18,
    )
    ax.set_xlabel("Market Value (€ Millions)", fontsize=12, color=c["text_muted"])
    ax.set_ylabel("Goals + Assists per 90 Minutes", fontsize=12, color=c["text_muted"])

    add_nik_studio_bug(
        fig,
        subtitle="Data: FBref / FootyStats / Transfermarkt (2025-26 Domestic Leagues)  |  Model: Nik Studio EP01",
    )
    save_chart(fig, "01_market_value_vs_ga_scatter.png")


def build_radar(cfg: dict) -> None:
    """Chart 2: mplsoccer.Radar comparing Mohamed Salah (25/26) vs Gustav Isaksen (€14M)."""
    c = cfg["colors"]
    params = [
        "Goals / 90",
        "Assists / 90",
        "G+A / 90",
        "League Mins",
        "Appearances",
        "Budget Headroom\n(vs €50M Cap)",
    ]
    low = [0.0, 0.0, 0.0, 500.0, 10.0, 0.0]
    high = [0.40, 0.35, 0.70, 2600.0, 38.0, 40.0]

    # Exact verified 2025-26 figures:
    # Salah: 0.29 G/90, 0.29 A/90, 0.59 G+A/90, 2146 mins, 27 apps, 50 - 35 = 15M headroom
    # Isaksen: 0.28 G/90, 0.06 A/90, 0.34 G+A/90, 1600 mins, 30 apps, 50 - 14 = 36M headroom
    salah_vals = [0.29, 0.29, 0.59, 2146.0, 27.0, 15.0]
    isaksen_vals = [0.28, 0.06, 0.34, 1600.0, 30.0, 36.0]

    radar = Radar(
        params=params,
        min_range=low,
        max_range=high,
        round_int=[False, False, False, True, True, True],
        num_rings=4,
        ring_width=1,
        center_circle_radius=1,
    )

    fig, axs = grid(
        figheight=11,
        grid_height=0.70,
        title_height=0.13,
        title_space=0.03,
        endnote_height=0.04,
        endnote_space=0.02,
        axis=False,
        grid_key="radar",
    )
    fig.set_facecolor(c["canvas_bg"])
    radar.setup_axis(facecolor=c["canvas_bg"], ax=axs["radar"])
    ax = axs["radar"]
    radar.draw_circles(
        ax=ax,
        facecolor=c["surface_card"],
        edgecolor=c["grid_border"],
        lw=1.0,
        alpha=0.85,
    )

    radar.draw_radar_compare(
        isaksen_vals,
        salah_vals,
        ax=ax,
        kwargs_radar={
            "facecolor": c["accent_primary"],
            "alpha": 0.28,
            "edgecolor": c["accent_primary"],
            "linewidth": 2.5,
        },
        kwargs_compare={
            "facecolor": c["accent_compare"],
            "alpha": 0.22,
            "edgecolor": c["accent_compare"],
            "linewidth": 2.2,
            "linestyle": "--",
        },
    )

    radar.draw_range_labels(ax=ax, fontsize=9.5, color=c["text_muted"], fontfamily="monospace")
    radar.draw_param_labels(ax=ax, fontsize=11.5, color=c["text_primary"], fontweight="bold")

    fig.text(
        0.04,
        0.96,
        "ISAKSEN (€14M) VS SALAH (2025-26)",
        fontsize=18,
        fontweight="bold",
        color=c["text_primary"],
    )
    fig.text(
        0.04,
        0.928,
        "97% OF SALAH'S 25/26 SCORING RATE (0.28 VS 0.29 G/90) WITH €36M BUDGET HEADROOM",
        fontsize=10.5,
        fontweight="bold",
        color=c["accent_alert"],
        family="monospace",
    )

    fig.text(0.04, 0.892, "■ GUSTAV ISAKSEN (LAZIO · €14M)", fontsize=10.5, fontweight="bold", color=c["accent_primary"])
    fig.text(0.38, 0.892, "-- MOHAMED SALAH (LIVERPOOL · €35M)", fontsize=10.5, fontweight="bold", color=c["accent_compare"])

    add_nik_studio_bug(
        fig,
        subtitle="Data: FBref / FootballTransfers (2025-26 Serie A & Premier League)  |  Nik Studio Crisp Glass Radar",
    )
    save_chart(fig, "02_salah_vs_isaksen_radar.png")


def build_pitch_map(cfg: dict) -> None:
    """Chart 3: mplsoccer.Pitch tactical role split for replacing Salah under €20M."""
    c = cfg["colors"]
    pitch = Pitch(
        pitch_type="statsbomb",
        half=True,
        pitch_color=c["canvas_bg"],
        line_color=c["pitch_lines"],
        linewidth=1.5,
    )
    fig, ax = pitch.draw(figsize=(16, 9))
    ax.set_position([0.08, 0.06, 0.84, 0.80])

    # Right touchline 1v1 progression corridor -> Ilias Akhomach (€15M)
    akhomach_zone = FancyBboxPatch(
        (68, 66),
        34,
        12,
        boxstyle="round,pad=0.3,rounding_size=1.5",
        facecolor=c["accent_alert"],
        alpha=0.22,
        edgecolor=c["accent_alert"],
        linewidth=2.0,
        zorder=3,
    )
    ax.add_patch(akhomach_zone)
    pitch.arrows(70, 70, 98, 68, width=2.8, headwidth=5, color=c["accent_alert"], ax=ax, zorder=4)
    ax.text(
        85,
        75.5,
        "ILIAS AKHOMACH (€15M) · TOUCHLINE 1v1 PROGRESSOR\n20 apps · 894 mins · 1.9 xG / 0.9 xA (0G -> Variance Alpha)",
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        color=c["text_primary"],
        bbox={"facecolor": c["surface_card"], "edgecolor": c["accent_alert"], "pad": 6, "alpha": 0.95},
        zorder=5,
    )

    # Right half-space inverted shooting channel -> Gustav Isaksen (€14M)
    isaksen_zone = FancyBboxPatch(
        (82, 49),
        24,
        15,
        boxstyle="round,pad=0.3,rounding_size=1.5",
        facecolor=c["accent_primary"],
        alpha=0.24,
        edgecolor=c["accent_primary"],
        linewidth=2.2,
        zorder=3,
    )
    ax.add_patch(isaksen_zone)
    pitch.arrows(84, 60, 104, 48, width=3.2, headwidth=5.5, color=c["accent_primary"], ax=ax, zorder=4)
    ax.text(
        76,
        52.0,
        "GUSTAV ISAKSEN (€14M) · INVERTED SHOT THREAT\n30 apps · 1,600 mins · 5G 1A (0.28 G/90 · ~2.10 shots/90)",
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        color=c["text_primary"],
        bbox={"facecolor": c["surface_card"], "edgecolor": c["accent_primary"], "pad": 6, "alpha": 0.95},
        zorder=5,
    )

    # Central penalty-box benchmark zone -> Mohamed Salah 25/26
    salah_zone = FancyBboxPatch(
        (98, 30),
        16,
        18,
        boxstyle="round,pad=0.3,rounding_size=1.5",
        facecolor=c["accent_compare"],
        alpha=0.20,
        edgecolor=c["accent_compare"],
        linewidth=2.0,
        linestyle="--",
        zorder=3,
    )
    ax.add_patch(salah_zone)
    ax.text(
        106,
        24.5,
        "SALAH BENCHMARK (25/26)\n7G 7A · 0.55 xG/90 · ~2.1 Chances/90",
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        color=c["text_primary"],
        bbox={"facecolor": c["surface_card"], "edgecolor": c["accent_compare"], "pad": 6, "alpha": 0.95},
        zorder=5,
    )

    fig.text(
        0.04,
        0.95,
        "TACTICAL ZONE BLUEPRINT: SPLITTING SALAH'S OUTPUT UNDER €20M",
        fontsize=19,
        fontweight="bold",
        color=c["text_primary"],
    )
    fig.text(
        0.04,
        0.915,
        "WHY RECRUITMENT SPLITS DIRECT GOAL THREAT (ISAKSEN) VS 1v1 PROGRESSION ALPHA (AKHOMACH)",
        fontsize=11,
        fontweight="bold",
        color=c["accent_primary"],
        family="monospace",
    )

    add_nik_studio_bug(
        fig,
        subtitle="Tactical Zone Diagram (Illustrative Pitch Zones + Verified 2025-26 Season Output)  |  Nik Studio",
    )
    save_chart(fig, "03_rw_tactical_pitch_zones.png")


def main() -> None:
    cfg = apply_nik_studio_style()
    df = pd.read_csv(DATA_PATH)
    build_scatter(cfg, df)
    build_radar(cfg)
    build_pitch_map(cfg)
    print("Generated 3 Nik Studio charts in:", CHARTS_DIR, "and", EP_CHARTS_DIR)


if __name__ == "__main__":
    main()
