"""Shared matplotlib styling (static report figures; every figure has a CSV table twin)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
# categorical slots in fixed order (validated palette); 'other'/'no data' use neutral greys
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]
NEUTRAL, NEUTRAL_LIGHT = "#9c9c9c", "#f2f2f2"
SEQ_STEPS = ["#9dc8f7", "#6aabf1", "#257de0", "#1757ac", "#0e3d7e"]  # ordinal bins, light -> dark
SEQ_CMAP = LinearSegmentedColormap.from_list("seq_blue", ["#f4f8fe", "#cce3fd", "#6aabf1", "#257de0", "#0e3d7e"])
DIV_NEG, DIV_POS, DIV_MID = "#dc3c3d", "#257de0", "#efefef"
SOURCE = "Източник: Регистър на спортните клубове (ММС), data.egov.bg, CC0; собствени изчисления."


def setup() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 9, "text.color": TEXT, "axes.labelcolor": TEXT2,
        "axes.edgecolor": GRID, "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.spines.top": False,
        "axes.spines.right": False, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "axes.axisbelow": True, "figure.facecolor": SURFACE, "axes.facecolor": SURFACE,
        "savefig.facecolor": SURFACE, "figure.dpi": 110, "savefig.dpi": 160, "legend.frameon": False,
    })


def titled(fig, title: str, subtitle: str, note: str, source: str = SOURCE, top: float = 0.985) -> None:
    fig.text(0.012, top, title, fontsize=12, fontweight="bold", ha="left", va="top", color=TEXT)
    fig.text(0.012, top - 0.045, subtitle, fontsize=9, ha="left", va="top", color=TEXT2)
    import textwrap

    width = int(fig.get_figwidth() * 16.5)
    wrapped = "\n".join(textwrap.wrap(note, width=width))
    fig.text(0.012, 0.012, f"{source}\n{wrapped}", fontsize=7, ha="left", va="bottom", color=TEXT2)


def save(fig, path) -> None:
    fig.savefig(path)
    plt.close(fig)
