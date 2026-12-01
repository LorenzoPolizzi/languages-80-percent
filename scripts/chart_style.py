"""Shared editorial chart styling (Our World in Data / Financial Times inspired)
for all notebooks in the Languages to 80% project.
"""

from __future__ import annotations

from pathlib import Path
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

BG_COLOR = "#FAF9F6"
PANEL_BG = "#FFFFFF"
INK = "#0F172A"
MUTED = "#64748B"
LIGHT_GRID = "#E2E8F0"
SOFT_GRAY = "#CBD5E1"
CORAL = "#E11D48"

SCENARIO_PALETTE = {
    "World Population": "#2563EB",
    "Online Population": "#0D9488",
    "Global Travelers (2019)": "#D97706",
    "Tourists in the U.S. (2024, Top 14)": "#059669",
    "Tourists in EU-27 (2024)": "#7C3AED",
}

FIGURES_DIR = Path(__file__).resolve().parent.parent / "reports" / "figures"


def apply_editorial_style() -> None:
    """Apply clean, publication-grade matplotlib defaults."""
    plt.rcParams.update({
        "figure.dpi": 130,
        "savefig.dpi": 300,
        "figure.facecolor": BG_COLOR,
        "axes.facecolor": BG_COLOR,
        "savefig.facecolor": BG_COLOR,
        "font.family": "sans-serif",
        "font.sans-serif": ["Inter", "Helvetica Neue", "DejaVu Sans", "Arial"],
        "text.color": INK,
        "axes.labelcolor": MUTED,
        "xtick.color": MUTED,
        "ytick.color": INK,
        "axes.edgecolor": SOFT_GRAY,
        "axes.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": LIGHT_GRID,
        "grid.linewidth": 0.8,
        "grid.alpha": 0.85,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "legend.frameon": False,
    })


def add_header(fig: plt.Figure, title: str, subtitle: str, y_title: float = 0.96, y_sub: float = 0.905, x: float = 0.04) -> None:
    """Add left-aligned editorial headline and plain-English subtitle."""
    fig.text(x, y_title, title, fontsize=15.5, fontweight="bold", color=INK, ha="left", va="top")
    fig.text(x, y_sub, subtitle, fontsize=10.5, color=MUTED, ha="left", va="top")


def add_source(fig: plt.Figure, text: str, y: float = 0.018, x: float = 0.04) -> None:
    """Add subtle bottom-left source attribution."""
    fig.text(x, y, text, fontsize=8.5, color=MUTED, ha="left", va="bottom")


def fmt_pop(val: float) -> str:
    """Human-friendly number formatter (1.46B, 342M, 83K)."""
    if val >= 1e9:
        return f"{val / 1e9:.2f}B"
    if val >= 1e6:
        return f"{val / 1e6:.1f}M"
    if val >= 1e3:
        return f"{val / 1e3:.0f}K"
    return f"{val:.0f}"


def save_figure(fig: plt.Figure, filename: str) -> Path:
    """Export high-DPI PNG to reports/figures/ for blog post & portfolio use."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / filename
    fig.savefig(out, dpi=300, bbox_inches="tight", facecolor=BG_COLOR)
    return out
