"""Reusable brand loader and matplotlib/mplsoccer helpers for Nik Studio."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.offsetbox import AnchoredOffsetbox, HPacker, TextArea

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BRAND_DIR = PROJECT_ROOT / "04_brand"
CONFIG_PATH = BRAND_DIR / "styles" / "brand_config.json"
MPLSTYLE_PATH = BRAND_DIR / "styles" / "nik_studio_broadcast.mplstyle"
FONTS_DIR = BRAND_DIR / "fonts"


def load_brand_config() -> dict[str, Any]:
    """Load the Nik Studio JSON brand configuration."""
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def register_brand_fonts() -> list[str]:
    """Register any .ttf/.otf font files placed in 04_brand/fonts/."""
    loaded: list[str] = []
    if not FONTS_DIR.exists():
        return loaded
    for font_path in sorted(FONTS_DIR.glob("*")):
        if font_path.suffix.lower() in {".ttf", ".otf"}:
            font_manager.fontManager.addfont(str(font_path))
            loaded.append(font_path.name)
    return loaded


def apply_nik_studio_style() -> dict[str, Any]:
    """Register local brand fonts, apply nik_studio_broadcast.mplstyle, and return config."""
    register_brand_fonts()
    plt.style.use(str(MPLSTYLE_PATH))
    return load_brand_config()


def add_nik_studio_bug(fig: plt.Figure, subtitle: str | None = None) -> None:
    """Stamp the top-right NIK STUDIO broadcast bug and optional data source footer."""
    cfg = load_brand_config()
    colors = cfg["colors"]
    nik_box = TextArea(
        "NIK",
        textprops={"color": colors["text_primary"], "fontsize": 14, "fontweight": "bold"},
    )
    studio_box = TextArea(
        "STUDIO",
        textprops={"color": colors["accent_primary"], "fontsize": 14, "fontweight": "bold"},
    )
    packed = HPacker(children=[nik_box, studio_box], align="baseline", pad=0, sep=4)
    anchored = AnchoredOffsetbox(
        loc="upper right",
        child=packed,
        frameon=False,
        bbox_to_anchor=(0.985, 0.975),
        bbox_transform=fig.transFigure,
        pad=0,
    )
    fig.add_artist(anchored)
    if subtitle:
        fig.text(
            0.015,
            0.015,
            subtitle,
            ha="left",
            va="bottom",
            fontsize=9,
            color=colors["text_muted"],
        )
