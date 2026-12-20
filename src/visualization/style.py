"""Shared visual style for report figures."""
from __future__ import annotations

import matplotlib.pyplot as plt
import seaborn as sns

# Colour-blind-friendly navy / orange / teal palette; red is reserved for risk.
PALETTE = {
    "navy": "#173B57",
    "blue": "#2F6690",
    "sky": "#7FB3D5",
    "orange": "#E07A3F",
    "gold": "#E9B44C",
    "teal": "#2A9D8F",
    "red": "#C44536",
    "grey": "#8C98A4",
    "light": "#E8EEF4",
    "ink": "#1D2A35",
}

FONT_STACK = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "DejaVu Sans"]


def apply_style() -> None:
    """Apply a consistent, Windows-friendly reporting theme."""
    sns.set_theme(
        context="notebook",
        style="whitegrid",
        rc={
            "font.sans-serif": FONT_STACK,
            "font.family": "sans-serif",
            "axes.unicode_minus": False,
            "figure.facecolor": "white",
            "axes.facecolor": "#FBFCFE",
            "axes.edgecolor": "#D7DFE8",
            "axes.labelcolor": PALETTE["ink"],
            "axes.titlecolor": PALETTE["ink"],
            "axes.titlesize": 14,
            "axes.titleweight": "bold",
            "axes.titlepad": 14,
            "axes.labelsize": 11,
            "axes.labelpad": 8,
            "xtick.color": "#526171",
            "ytick.color": "#526171",
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "grid.color": "#E1E8EF",
            "grid.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "legend.frameon": False,
            "legend.fontsize": 9.5,
            "savefig.dpi": 190,
            "savefig.facecolor": "white",
            "figure.dpi": 110,
        },
    )


def footnote(fig: plt.Figure, text: str, y: float = -0.015) -> None:
    """Place a small synthetic-data / metric-definition note below a figure."""
    fig.text(0.01, y, text, ha="left", va="top", fontsize=8.3, color="#687786", wrap=True)
