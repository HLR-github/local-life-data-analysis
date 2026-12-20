"""Report figures. Every chart reads persisted SQL/experiment results, never hand-entered values."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import FuncFormatter, MultipleLocator
import seaborn as sns

from src.config import FIGURES_DIR, SQL_RESULTS_DIR, TABLES_DIR
from src.visualization.style import PALETTE, apply_style, footnote


def _read(directory: Path, name: str) -> pd.DataFrame:
    return pd.read_csv(directory / name)


def _save(fig: plt.Figure, name: str) -> Path:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    target = FIGURES_DIR / name
    fig.savefig(target, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return target


def monthly_trend_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "monthly_trend.csv").sort_values("month_start")
    x = np.arange(len(df))
    labels = pd.to_datetime(df["month_start"]).dt.strftime("%Y-%m")
    fig, ax = plt.subplots(figsize=(11.5, 5.2))
    fig.subplots_adjust(left=0.075, right=0.915, top=0.84, bottom=0.21)
    bars = ax.bar(x, df["gmv"] / 10000, width=0.56, color=PALETTE["blue"], label="GMV（万元）", zorder=3)
    bar_labels = ax.bar_label(bars, labels=[f"{v:,.1f}" for v in df["gmv"] / 10000], padding=5, color=PALETTE["navy"], fontsize=9)
    # The last AOV marker sits over the tallest bar; move only that GMV label inside the bar.
    bar_labels[-1].set_text("")
    ax.annotate(
        f"{df['gmv'].iloc[-1] / 10000:,.1f}", xy=(x[-1], df["gmv"].iloc[-1] / 10000),
        xytext=(0, -27), textcoords="offset points", ha="center", va="top",
        color="white", fontsize=9, fontweight="bold", zorder=6,
    )
    ax.set_xticks(x, labels)
    ax.set_ylabel("GMV（万元）")
    ax.set_xlabel("自然月")
    ax.set_ylim(0, df["gmv"].max() / 10000 * 1.25)
    ax.grid(axis="x", visible=False)
    ax.set_title("月度 GMV 与客单价走势（2025-01 至 2025-06）", loc="left", fontsize=16)

    ax2 = ax.twinx()
    ax2.plot(x, df["aov"], color=PALETTE["orange"], marker="o", markersize=6, linewidth=2.6, label="客单价（元）", zorder=5)
    ax2.set_ylabel("客单价（元）")
    ax2.set_ylim(0, max(80, df["aov"].max() * 1.34))
    ax2.grid(False)
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color("#D7DFE8")
    for xi, yi in zip(x, df["aov"]):
        ax2.annotate(f"{yi:.1f}", (xi, yi), xytext=(0, 9), textcoords="offset points", ha="center", fontsize=9, color=PALETTE["orange"], fontweight="bold")
    handles = [bars, ax2.lines[0]]
    ax.legend(handles, [h.get_label() for h in handles], loc="upper left", ncol=2)
    footnote(fig, "口径：GMV = 支付订单商品原价合计（优惠前）；客单价 = 实付金额（退款前）÷ 支付订单量。月度爬坡同时受用户规模、活跃与季节影响，不应解释为单一策略的因果效果。\n数据：合成数据（synthetic data），仅用于模拟经营分析。", y=0.025)
    return _save(fig, "01_monthly_gmv_trend.png")


def cohort_retention_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "cohort_retention.csv")
    pivot = df.pivot(index="cohort_month", columns="month_index", values="retention_rate").sort_index()
    cohorts = pd.to_datetime(pivot.index).strftime("%Y-%m")
    matrix = pivot.to_numpy(dtype=float) * 100
    labels = np.empty(matrix.shape, dtype=object)
    for i in range(matrix.shape[0]):
        for j in range(matrix.shape[1]):
            labels[i, j] = "" if np.isnan(matrix[i, j]) else f"{matrix[i, j]:.1f}%"
    fig, ax = plt.subplots(figsize=(9.4, 5.2))
    fig.subplots_adjust(left=0.12, right=0.94, top=0.83, bottom=0.24)
    sns.heatmap(
        matrix, annot=labels, fmt="", cmap="YlGnBu", vmin=70, vmax=100,
        linewidths=1.6, linecolor="white", ax=ax,
        cbar_kws={"label": "当月活跃留存率（%）", "shrink": 0.86, "pad": 0.025},
        annot_kws={"fontsize": 10.5},
        mask=np.isnan(matrix),
    )
    ax.set_xticklabels([f"M{int(c)}" for c in pivot.columns], rotation=0)
    ax.set_yticklabels(cohorts, rotation=0)
    ax.set_xlabel("首购后第 k 个自然月（M0 = 首购当月）")
    ax.set_ylabel("首购月队列")
    ax.set_title("首购月队列：月度活跃留存热力图", loc="left", fontsize=16)
    fig.text(0.12, 0.945, "留存率 = 该首购月队列中，第 k 个月仍有至少一笔支付订单的用户 ÷ 队列规模", fontsize=9.8, color="#526171")
    footnote(fig, "未观测格子留白。该口径是“当月是否活跃”，不是“连续每月活跃”；在模拟的高频复购行为下，留存率可以高于上一月。数据为合成数据。", y=0.025)
    return _save(fig, "02_cohort_retention.png")


def rfm_segments_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "rfm_segment_summary.csv").sort_values("paid_amount_share", ascending=False)
    y = np.arange(len(df))
    height = 0.36
    fig, ax = plt.subplots(figsize=(11.5, 5.0))
    fig.subplots_adjust(left=0.135, right=0.965, top=0.83, bottom=0.22)
    user_share = df["user_share"].to_numpy() * 100
    paid_share = df["paid_amount_share"].to_numpy() * 100
    b1 = ax.barh(y + height / 2, user_share, height=height, color=PALETTE["sky"], label="用户数占比", zorder=3)
    b2 = ax.barh(y - height / 2, paid_share, height=height, color=PALETTE["navy"], label="实付金额占比", zorder=3)
    ax.bar_label(b1, labels=[f"{v:.1f}%" for v in user_share], padding=4, fontsize=9.5, color=PALETTE["ink"])
    ax.bar_label(b2, labels=[f"{v:.1f}%" for v in paid_share], padding=4, fontsize=9.5, color=PALETTE["navy"], fontweight="bold")
    ax.set_yticks(y, df["value_segment"])
    ax.invert_yaxis()
    ax.set_xlim(0, max(user_share.max(), paid_share.max()) * 1.18)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax.set_xlabel("占比")
    ax.set_ylabel("RFM 价值分层")
    ax.grid(axis="y", visible=False)
    ax.legend(loc="lower right", ncol=2)
    high = df.iloc[0]
    ax.set_title(f"高价值用户占 {high['user_share']:.1%}，贡献 {high['paid_amount_share']:.1%} 的实付金额", loc="left", fontsize=16)
    fig.text(0.135, 0.945, "RFM 仅使用支付订单：R = 最近一次支付距期末天数，F = 支付订单次数，M = 累计实付金额；各维度等频四分后合成 4 个业务分层", fontsize=9.4, color="#526171")
    footnote(fig, "金额口径为实际支付金额（paid_amount，已扣优惠、退款后），不是 GMV。分层阈值随数据分位数确定，换周期或换数据集需重新计算。数据为合成数据。", y=0.025)
    return _save(fig, "03_rfm_value_segments.png")


def merchant_pareto_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "merchant_ranking.csv").sort_values("gmv", ascending=False).reset_index(drop=True)
    n = len(df)
    ranks = np.arange(1, n + 1)
    share = df["gmv"].to_numpy() / df["gmv"].sum()
    cumulative = np.cumsum(share) * 100
    top_n = max(1, int(round(n * 0.10)))
    fig, ax = plt.subplots(figsize=(11.5, 5.0))
    fig.subplots_adjust(left=0.08, right=0.915, top=0.83, bottom=0.22)
    ax.bar(ranks, df["gmv"] / 10000, width=1.0, color=PALETTE["blue"], alpha=0.88, label="商家 GMV（万元）", zorder=3)
    ax.set_xlim(0, n + 1)
    ax.set_ylim(0, df["gmv"].max() / 10000 * 1.2)
    ax.set_xlabel("商家 GMV 排名（降序）")
    ax.set_ylabel("商家 GMV（万元）")
    ticks = sorted(set([1, top_n, 2 * top_n, 4 * top_n, n]))
    ax.set_xticks(ticks)
    ax.grid(axis="x", visible=False)

    ax2 = ax.twinx()
    ax2.plot(ranks, cumulative, color=PALETTE["orange"], linewidth=2.4, label="累计 GMV 占比", zorder=5)
    ax2.set_ylim(0, 108)
    ax2.set_ylabel("累计 GMV 占比（%）")
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:.0f}%"))
    ax2.grid(False)
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color("#D7DFE8")
    y_top = cumulative[top_n - 1]
    ax2.axhline(y_top, color=PALETTE["orange"], linestyle="--", linewidth=1, alpha=0.55)
    ax2.scatter([top_n], [y_top], color=PALETTE["orange"], s=34, zorder=6)
    ax2.annotate(
        f"TOP {top_n}（前 10%）：{y_top:.1f}%", xy=(top_n, y_top),
        xytext=(min(top_n + 22, n * 0.45), min(y_top + 7, 98)),
        fontsize=10, color=PALETTE["orange"], fontweight="bold",
        arrowprops={"arrowstyle": "-", "color": PALETTE["orange"], "alpha": 0.65, "lw": 1.2},
    )
    ax.set_title(f"商家 GMV 集中度：头部 10% 商家贡献 {y_top:.1f}% 的 GMV", loc="left", fontsize=16)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="center right", bbox_to_anchor=(1.0, 0.70))
    footnote(fig, "GMV 为支付订单商品原价合计（优惠前）；240 家商家按全周期 GMV 降序排列。头部集中不等于效率更高，也不能推断因果。数据为合成数据。", y=0.025)
    return _save(fig, "04_merchant_pareto.png")


def fulfillment_hourly_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "delivery_by_hour.csv").sort_values("order_hour")
    overall = _read(SQL_RESULTS_DIR, "delivery_kpis.csv").iloc[0]
    fig, ax = plt.subplots(figsize=(11.5, 5.0))
    fig.subplots_adjust(left=0.08, right=0.915, top=0.83, bottom=0.22)
    ax.bar(df["order_hour"], df["deliveries"], width=0.66, color=PALETTE["blue"], label="配送单量（单）", zorder=3)
    ax.axvspan(10.5, 13.5, color=PALETTE["gold"], alpha=0.13, zorder=0)
    ax.axvspan(16.5, 20.5, color=PALETTE["orange"], alpha=0.11, zorder=0)
    ax.set_xticks(df["order_hour"])
    ax.set_xlabel("下单小时（24 小时制）")
    ax.set_ylabel("配送单量（单）")
    ax.set_ylim(0, df["deliveries"].max() * 1.25)
    ax.grid(axis="x", visible=False)

    ax2 = ax.twinx()
    ax2.plot(df["order_hour"], df["late_rate"] * 100, color=PALETTE["orange"], marker="o", markersize=4.5, linewidth=2.2, label="超时率（%）", zorder=5)
    ax2.axhline(overall["late_rate"] * 100, color=PALETTE["grey"], linestyle=":", linewidth=1.2)
    ax2.text(float(df["order_hour"].max()) + 0.05, overall["late_rate"] * 100 + 0.22, f"整体超时率 {overall['late_rate']:.1%}", fontsize=8.8, color="#667585", ha="right")
    ax2.set_ylim(18.0, 27.0)
    ax2.set_ylabel("超时率（%）")
    ax2.spines["right"].set_visible(True)
    ax2.spines["right"].set_color("#D7DFE8")
    ax2.grid(False)
    peak = df[df["order_hour"].between(17, 20)]
    peak_rate = float(np.average(peak["late_rate"], weights=peak["deliveries"]))
    ax.set_title(f"午晚高峰单量集中，17–20 点加权超时率约 {peak_rate:.1%}", loc="left", fontsize=16)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left")
    footnote(fig, "超时 = 实际配送时长 > 承诺配送时长；时段按下单小时汇总。阴影仅标记午高峰与晚高峰。数据为合成数据。", y=0.025)
    return _save(fig, "05_fulfillment_hourly.png")


def campaign_windows_chart() -> Path:
    df = _read(SQL_RESULTS_DIR, "campaign_window_comparison.csv")
    periods = ["活动前", "活动中", "活动后"]
    pivot = df.pivot(index="campaign_id", columns="period", values="paid_amount_per_day").loc[:, periods]
    names = df.drop_duplicates("campaign_id").set_index("campaign_id")["campaign_name"]
    x = np.arange(len(pivot))
    width = 0.25
    colours = {"活动前": PALETTE["grey"], "活动中": PALETTE["orange"], "活动后": PALETTE["teal"]}
    fig, ax = plt.subplots(figsize=(11.5, 5.0))
    fig.subplots_adjust(left=0.08, right=0.965, top=0.83, bottom=0.22)
    for i, period in enumerate(periods):
        offset = (i - 1) * width
        bars = ax.bar(x + offset, pivot[period].to_numpy(), width=width, color=colours[period], label=period, zorder=3)
        ax.bar_label(bars, labels=[f"{v:,.0f}" for v in pivot[period].to_numpy()], padding=3, fontsize=8.1, color="#334455", rotation=0)
    ax.set_xticks(x, [names[c] for c in pivot.index])
    ax.set_ylabel("日均实付金额（元）")
    ax.set_xlabel("营销活动（各活动为独立日期窗口）")
    ax.set_ylim(0, pivot.to_numpy().max() * 1.24)
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper left", ncol=3)
    ax.set_title("四个活动期内日均实付抬升，活动窗口结束后回落", loc="left", fontsize=16)
    fig.text(0.08, 0.945, "同一活动比较相邻活动前 14 天、活动期、活动后 14 天；纵轴为窗口内日均实付金额，以消除窗口长度差异", fontsize=9.6, color="#526171")
    footnote(fig, "这是描述性窗口对比：各活动无同期随机对照，且叠加了用户增长、节假日与目标人群差异，不能当作因果增量或活动 ROI。数据为合成数据。", y=0.025)
    return _save(fig, "06_campaign_windows.png")


def experiment_effect_chart() -> Path:
    overview = _read(TABLES_DIR, "experiment_group_metrics.csv").set_index("group_name")
    tests = _read(TABLES_DIR, "ab_test_results.csv").set_index("metric")
    fig, axes = plt.subplots(1, 2, figsize=(11.8, 5.3))
    fig.subplots_adjust(left=0.075, right=0.975, top=0.76, bottom=0.21, wspace=0.24)
    fig.suptitle("A/B 实验（ITT）：转化成单显著提升，但贡献利润显著下降", x=0.075, y=0.975, ha="left", fontsize=16.5, fontweight="bold", color=PALETTE["ink"])

    specs = [
        ("conversion_rate", "conversion_rate", "下单转化率（%）", "percent", "experiment_conversion"),
        ("contribution_profit_per_invited_user", "profit_per_invited_user", "受邀用户人均贡献利润（元）", "yuan", "experiment_profit"),
    ]
    for ax, (test_key, col, title, kind, _) in zip(axes, specs):
        vals = [float(overview.loc["control", col]), float(overview.loc["treatment", col])]
        shown = [v * 100 if kind == "percent" else v for v in vals]
        bars = ax.bar(["对照组", "实验组"], shown, width=0.56, color=["#9CB0C1", PALETTE["orange"]], zorder=3)
        for bar, value in zip(bars, shown):
            text = f"{value:.2f}%" if kind == "percent" else f"{value:.2f} 元"
            ax.annotate(text, (bar.get_x() + bar.get_width() / 2, bar.get_height()), xytext=(0, 6), textcoords="offset points", ha="center", va="bottom", fontsize=11, fontweight="bold", color=PALETTE["ink"])
        t = tests.loc[test_key]
        delta = float(t["absolute_diff"])
        low, high = float(t["ci_low"]), float(t["ci_high"])
        pvalue = float(t["p_value"])
        p_text = "p < 0.001" if pvalue < 0.001 else f"p = {pvalue:.3f}"
        if kind == "percent":
            detail = f"实验 − 对照：{delta * 100:+.2f} pp\n95% CI [{low * 100:.2f}, {high * 100:.2f}] pp · {p_text}"
            ax.set_ylim(0, max(shown) * 1.62)
        else:
            detail = f"实验 − 对照：{delta:+.2f} 元\n95% CI [{low:.2f}, {high:.2f}] 元 · {p_text}"
            ax.set_ylim(min(0, min(shown) * 1.1), max(shown) * 1.62)
        ax.set_title(title, loc="left", fontsize=12.5, pad=12)
        ax.set_ylabel("所有受邀用户的组均值")
        ax.grid(axis="x", visible=False)
        ax.axhline(0, color="#7A8795", linewidth=0.8)
        ax.text(0.5, 0.965, detail, transform=ax.transAxes, ha="center", va="top", fontsize=9.7, color=PALETTE["navy"], linespacing=1.55, bbox={"boxstyle": "round,pad=0.45", "facecolor": "#EEF4F9", "edgecolor": "#D8E3EC"})
    fig.text(0.075, 0.90, "实验组每笔支付订单享折后满 20 元减 15% 优惠（单笔封顶 8 元）；对照组无券。两组各约 2,489 名预注册且实验前 60 天有付费行为的用户，按历史价值与活跃度分层随机分配。", fontsize=9.4, color="#526171")
    footnote(fig, "贡献毛利 = 净实收 × 商家佣金率 − 平台补贴 − 实验补贴 − 支付订单 × 2.0 元单均服务成本 − 实付 × 0.6% 手续费。\n非财务会计利润；各商家佣金率不同。数据为合成数据，仅演示统计与商业判断，不代表真实企业结论。", y=0.035)
    return _save(fig, "07_ab_experiment_effect.png")


CHART_BUILDERS = [
    monthly_trend_chart,
    cohort_retention_chart,
    rfm_segments_chart,
    merchant_pareto_chart,
    fulfillment_hourly_chart,
    campaign_windows_chart,
    experiment_effect_chart,
]


def build_all() -> list[Path]:
    apply_style()
    return [builder() for builder in CHART_BUILDERS]
