"""The README's channel chart, drawn from the dashboard export. Run with: make export"""

import matplotlib
import pandas as pd

from config import ROOT

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

FIGURE = ROOT / "docs/results/figures/channel_signup.png"


def main() -> None:
    frame = pd.read_csv(ROOT / "tableau/exports/channel_funnel.csv")
    total = frame[frame["contact_year"] == 2018].groupby("channel")[["signed", "leads"]].sum()
    total = total.drop("unknown or blank")  # a tracking gap, not a channel
    rate = (100 * total["signed"] / total["leads"]).sort_values()
    figure, axis = plt.subplots(figsize=(8, 4.2))
    bars = axis.barh(rate.index.str.capitalize(), rate, height=0.65,
                     color=["#c2410c" if "search" in name else "#bdbdbd" for name in rate.index])
    labels = [f"{value:.1f}%  of {int(total.loc[name, 'leads']):,} leads" for name, value in rate.items()]
    axis.bar_label(bars, labels=labels, padding=4, fontsize=9)
    axis.set_title("Seller leads that signed up, 2018", loc="left")
    axis.set_xlim(0, rate.max() * 1.45)
    axis.set_xticks([])
    axis.spines[["top", "right", "bottom"]].set_visible(False)
    figure.tight_layout()
    figure.savefig(FIGURE, dpi=150)
    plt.close(figure)


if __name__ == "__main__":
    main()
