"""Altair chart specifications for the Streamlit dashboard.

All charts consume the already-calculated Pandas frames from ``dashboard.data``
(or the A/B result frames).  Each chart exposes tooltips so the visuals remain
inspectable rather than decorative.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import altair as alt

from dashboard.labels import CATEGORY_LABELS, CITY_LABELS

NAVY = "#17486A"
TEAL = "#0E7C86"
ORANGE = "#DE8A3D"
SKY = "#78A9CD"
INK = "#18344F"
GRID = "#E8EEF4"
PALE = "#DDEAF3"
RED = "#C9584F"


def _style(chart: alt.TopLevelMixin, height: int = 300) -> alt.TopLevelMixin:
    """Shared BI-style formatting: light grid, compact labels, top legends."""
    return (
        chart.properties(height=height)
        .configure_view(stroke=None)
        .configure_axis(
            labelColor="#53677D", titleColor=INK, titleFontSize=12, titleFontWeight="normal",
            labelFontSize=11, gridColor=GRID, domainColor="#D6E0EA", tickColor="#D6E0EA",
            titlePadding=12,
        )
        .configure_legend(labelColor="#40566F", titleColor=INK, labelFontSize=11, orient="top", direction="horizontal", title=None)
        .configure_title(color=INK, fontSize=14, fontWeight=600, anchor="start")
    )


def daily_trend_chart(daily: pd.DataFrame) -> alt.TopLevelMixin:
    """Dual-axis daily trend: bars = paid orders, line = paid amount."""
    df = daily.copy()
    df["paid_amount_wan"] = df["paid_amount"] / 10_000
    base = alt.Chart(df)
    bars = base.mark_bar(color=SKY, opacity=0.75, cornerRadius=2).encode(
        x=alt.X("order_date:T", title=None, axis=alt.Axis(format="%m-%d", labelAngle=0, tickCount=10)),
        y=alt.Y("paid_orders:Q", title="支付订单量（单，柱）", axis=alt.Axis(titleColor=NAVY)),
        tooltip=[
            alt.Tooltip("order_date:T", title="日期", format="%Y-%m-%d"),
            alt.Tooltip("paid_orders:Q", title="支付订单量", format=",d"),
            alt.Tooltip("paid_amount_wan:Q", title="实付金额（万元）", format=".1f"),
            alt.Tooltip("cancel_rate:Q", title="取消率", format=".1%"),
        ],
    )
    line = base.mark_line(color=ORANGE, strokeWidth=2.4).encode(
        x="order_date:T",
        y=alt.Y("paid_amount_wan:Q", title="实付金额（万元，线）", axis=alt.Axis(titleColor=ORANGE)),
        tooltip=[
            alt.Tooltip("order_date:T", title="日期", format="%Y-%m-%d"),
            alt.Tooltip("paid_amount_wan:Q", title="实付金额（万元）", format=".2f"),
            alt.Tooltip("paid_orders:Q", title="支付订单量", format=",d"),
        ],
    )
    return _style(alt.layer(bars, line).resolve_scale(y="independent"), height=330)


def cohort_heatmap(retention: pd.DataFrame) -> alt.TopLevelMixin:
    """Cohort × month-index heatmap with percentage labels."""
    df = retention.copy()
    if df.empty:
        raise ValueError("retention is empty")
    cohorts = df["cohort_label"].drop_duplicates().tolist()
    months = sorted(df["month_label"].unique(), key=lambda x: int(str(x).lstrip("M")))
    low = max(0.0, float(df["retention_pct"].min()) - 5.0)
    base = alt.Chart(df).encode(
        x=alt.X("month_label:O", title="首购后第 k 个自然月（M0 = 首购当月）", sort=months, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("cohort_label:O", title="首购月队列", sort=cohorts, axis=alt.Axis(labelAngle=0)),
        tooltip=[
            alt.Tooltip("cohort_label:N", title="首购月队列"),
            alt.Tooltip("month_label:N", title="观察月"),
            alt.Tooltip("cohort_size:Q", title="队列规模", format=",d"),
            alt.Tooltip("retained_users:Q", title="当月活跃用户", format=",d"),
            alt.Tooltip("retention_pct:Q", title="活跃留存率（%）", format=".1f"),
        ],
    )
    rect = base.mark_rect(stroke="white", strokeWidth=2, cornerRadius=3).encode(
        color=alt.Color(
            "retention_pct:Q", title="活跃留存率（%）",
            scale=alt.Scale(range=["#F7EEBC", "#B7DDD0", "#52A8AC", "#1A647D", "#123B5B"], domain=[low, 100]),
            legend=alt.Legend(orient="bottom", direction="horizontal", gradientLength=260, title="活跃留存率（%）"),
        )
    )
    text = base.mark_text(fontSize=12, fontWeight="bold").encode(
        text="pct_label:N",
        color=alt.condition(alt.datum.retention_pct >= 92, alt.value("#FFFFFF"), alt.value(INK)),
    )
    return _style(alt.layer(rect, text), height=315)


def rfm_segment_chart(summary: pd.DataFrame) -> alt.TopLevelMixin:
    """Grouped horizontal bars: user share vs paid-amount contribution."""
    order = summary.sort_values("paid_amount_share", ascending=False)["value_segment"].tolist()
    long = summary.melt(
        id_vars=["value_segment", "users", "paid_amount"],
        value_vars=["user_share_pct", "paid_amount_share_pct"],
        var_name="metric", value_name="share_pct",
    )
    long["metric"] = long["metric"].map({"user_share_pct": "用户数占比", "paid_amount_share_pct": "实付金额贡献"})
    base = alt.Chart(long).encode(
        y=alt.Y("value_segment:N", title=None, sort=order),
        x=alt.X("share_pct:Q", title="占比（%）"),
        xOffset=alt.XOffset("metric:N", sort=["用户数占比", "实付金额贡献"]),
        color=alt.Color("metric:N", title=None, scale=alt.Scale(domain=["用户数占比", "实付金额贡献"], range=["#8EBCDA", NAVY])),
        tooltip=[
            alt.Tooltip("value_segment:N", title="价值分层"),
            alt.Tooltip("metric:N", title="口径"),
            alt.Tooltip("share_pct:Q", title="占比（%）", format=".1f"),
            alt.Tooltip("users:Q", title="用户数", format=",d"),
            alt.Tooltip("paid_amount:Q", title="实付金额（元）", format=",.2f"),
        ],
    )
    return _style(base.mark_bar(cornerRadius=3), height=300)


def user_behavior_chart(behavior: pd.DataFrame) -> alt.TopLevelMixin:
    """Monthly registrations and active buyers on one count axis."""
    df = behavior.copy()
    long = df.melt(
        id_vars=["month", "paid_orders", "paid_amount"],
        value_vars=["new_users", "active_buyers"],
        var_name="metric",
        value_name="people",
    )
    long["metric"] = long["metric"].map({"new_users": "新增注册用户", "active_buyers": "活跃买家"})
    order = ["新增注册用户", "活跃买家"]
    chart = alt.Chart(long).mark_bar(cornerRadius=3).encode(
        x=alt.X("month:T", title=None, axis=alt.Axis(format="%Y-%m", labelAngle=0)),
        xOffset=alt.XOffset("metric:N", sort=order),
        y=alt.Y("people:Q", title="人数（人）", scale=alt.Scale(zero=True)),
        color=alt.Color("metric:N", title=None, scale=alt.Scale(domain=order, range=[SKY, NAVY])),
        tooltip=[
            alt.Tooltip("month:T", title="月份", format="%Y-%m"),
            alt.Tooltip("metric:N", title="指标"),
            alt.Tooltip("people:Q", title="人数", format=",d"),
            alt.Tooltip("paid_orders:Q", title="支付订单量（月）", format=",d"),
            alt.Tooltip("paid_amount:Q", title="实付金额（元）", format=",d"),
        ],
    )
    return _style(chart, height=300)


def merchant_top_chart(performance: pd.DataFrame, top_n: int = 10) -> alt.TopLevelMixin:
    """Top merchants by GMV, colored by category."""
    df = performance.nlargest(top_n, "gmv").copy()
    df["gmv_wan"] = df["gmv"] / 10_000
    df["city_cn"] = df["city"].map(CITY_LABELS).fillna(df["city"])
    df["category_cn"] = df["category"].map(CATEGORY_LABELS).fillna(df["category"])
    chart = alt.Chart(df).mark_bar(cornerRadius=3).encode(
        x=alt.X("gmv_wan:Q", title="GMV（万元）"),
        y=alt.Y("merchant_name:N", title=None, sort="-x"),
        color=alt.Color("category_cn:N", title=None, scale=alt.Scale(scheme="tableau10")),
        tooltip=[
            alt.Tooltip("merchant_name:N", title="商家"),
            alt.Tooltip("city_cn:N", title="城市"),
            alt.Tooltip("category_cn:N", title="品类"),
            alt.Tooltip("gmv_wan:Q", title="GMV（万元）", format=".2f"),
            alt.Tooltip("paid_orders:Q", title="支付订单量", format=",d"),
            alt.Tooltip("aov:Q", title="客单价（元）", format=".2f"),
            alt.Tooltip("cancel_rate:Q", title="取消率", format=".1%"),
        ],
    )
    return _style(chart, height=330)


def merchant_distribution_chart(performance: pd.DataFrame) -> alt.TopLevelMixin:
    """Bubble scatter: order scale vs AOV, size = GMV, color = cancellation rate."""
    df = performance.loc[(performance["paid_orders"] > 0) & performance["aov"].notna()].copy()
    df["gmv_wan"] = df["gmv"] / 10_000
    df["cancel_rate_pct"] = df["cancel_rate"] * 100.0
    df["city_cn"] = df["city"].map(CITY_LABELS).fillna(df["city"])
    df["category_cn"] = df["category"].map(CATEGORY_LABELS).fillna(df["category"])
    upper_color = max(15.0, float(df["cancel_rate_pct"].max()))
    chart = alt.Chart(df).mark_circle(opacity=0.78, stroke="white", strokeWidth=0.8).encode(
        x=alt.X("paid_orders:Q", title="支付订单量（单，对数刻度）", scale=alt.Scale(type="log")),
        y=alt.Y("aov:Q", title="客单价（元）", scale=alt.Scale(zero=False)),
        size=alt.Size("gmv_wan:Q", title="GMV（万元）", scale=alt.Scale(range=[28, 950]), legend=alt.Legend(orient="right", title="GMV（万元）")),
        color=alt.Color(
            "cancel_rate_pct:Q", title="取消率（%）",
            scale=alt.Scale(range=["#DDEBE8", "#F1BC84", "#C9574D"], domain=[0, upper_color]),
            legend=alt.Legend(orient="right", title="取消率（%）"),
        ),
        tooltip=[
            alt.Tooltip("merchant_name:N", title="商家"),
            alt.Tooltip("category_cn:N", title="品类"),
            alt.Tooltip("city_cn:N", title="城市"),
            alt.Tooltip("paid_orders:Q", title="支付订单量", format=",d"),
            alt.Tooltip("aov:Q", title="客单价（元）", format=".2f"),
            alt.Tooltip("gmv_wan:Q", title="GMV（万元）", format=".2f"),
            alt.Tooltip("cancel_rate_pct:Q", title="取消率（%）", format=".1f"),
        ],
    )
    return _style(chart, height=330)


def delivery_hourly_chart(hourly: pd.DataFrame) -> alt.TopLevelMixin:
    """24-hour fulfillment profile: bars = volume, line = late rate."""
    df = hourly.copy()
    base = alt.Chart(df)
    bars = base.mark_bar(color=SKY, opacity=0.78, cornerRadius=2).encode(
        x=alt.X("order_hour:O", title="下单小时（24 小时制）", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("deliveries:Q", title="配送单量（单，柱）", axis=alt.Axis(titleColor=NAVY)),
        tooltip=[
            alt.Tooltip("order_hour:Q", title="下单小时"),
            alt.Tooltip("deliveries:Q", title="配送单量", format=",d"),
            alt.Tooltip("avg_actual_minutes:Q", title="平均配送时长（分钟）", format=".1f"),
            alt.Tooltip("avg_promised_minutes:Q", title="平均承诺时长（分钟）", format=".1f"),
        ],
    )
    line = base.mark_line(color=ORANGE, strokeWidth=2.4, point=alt.OverlayMarkDef(size=55, filled=True, color=ORANGE)).encode(
        x="order_hour:O",
        y=alt.Y("late_rate_pct:Q", title="超时率（%，线）", axis=alt.Axis(titleColor=ORANGE)),
        tooltip=[
            alt.Tooltip("order_hour:Q", title="下单小时"),
            alt.Tooltip("late_rate_pct:Q", title="超时率（%）", format=".1f"),
            alt.Tooltip("late_orders:Q", title="超时订单", format=",d"),
            alt.Tooltip("avg_delay_minutes_when_late:Q", title="超时订单平均延误（分钟）", format=".1f"),
        ],
    )
    return _style(alt.layer(bars, line).resolve_scale(y="independent"), height=320)


def _horizontal_rate_chart(df: pd.DataFrame, label_field: str, title: str, max_value: float | None = None) -> alt.TopLevelMixin:
    upper = max(10.0, float(df["late_rate_pct"].max()) * 1.18) if max_value is None else max_value
    base = alt.Chart(df).encode(
        y=alt.Y(f"{label_field}:N", title=None, sort="-x"),
        x=alt.X("late_rate_pct:Q", title="超时率（%）", scale=alt.Scale(domain=[0, upper])),
    )
    bars = base.mark_bar(color=TEAL, cornerRadiusEnd=3).encode(
        tooltip=[
            alt.Tooltip(f"{label_field}:N", title="对象"),
            alt.Tooltip("deliveries:Q", title="配送单量", format=",d"),
            alt.Tooltip("late_orders:Q", title="超时订单", format=",d"),
            alt.Tooltip("late_rate_pct:Q", title="超时率（%）", format=".1f"),
            alt.Tooltip("avg_actual_minutes:Q", title="平均配送时长（分钟）", format=".1f"),
        ],
    )
    labels = base.mark_text(align="left", baseline="middle", dx=4, color=INK, fontSize=11, fontWeight=600).encode(
        text=alt.Text("late_rate_pct:Q", format=".1f")
    )
    return _style(alt.layer(bars, labels), height=max(220, min(330, 28 * len(df) + 45)))


def city_late_rate_chart(city_delivery: pd.DataFrame) -> alt.TopLevelMixin:
    """City late rates, horizontal bars sorted from highest to lowest."""
    df = city_delivery.sort_values("late_rate_pct").copy()
    df["city_cn"] = df["city"].map(CITY_LABELS).fillna(df["city"])
    return _horizontal_rate_chart(df, "city_cn", "各城市超时率")


def merchant_late_rate_chart(merchant_delivery: pd.DataFrame, min_deliveries: int = 50, top_n: int = 8) -> alt.TopLevelMixin | None:
    """Highest-late-rate merchants among those with enough delivered orders."""
    df = merchant_delivery.loc[merchant_delivery["deliveries"] >= min_deliveries].nlargest(top_n, "late_rate_pct").copy()
    if df.empty:
        return None
    df["merchant_label"] = df["merchant_name"] + " · " + df["city"].map(CITY_LABELS).fillna(df["city"])
    return _horizontal_rate_chart(df, "merchant_label", "高延误商家")


def campaign_volume_chart(summary: pd.DataFrame) -> alt.TopLevelMixin:
    """Campaign participants vs paid orders (both are counts)."""
    order = summary.sort_values("paid_orders", ascending=False)["campaign_name"].tolist()
    long = summary.melt(
        id_vars=["campaign_name", "paid_amount", "platform_subsidy"],
        value_vars=["participating_users", "paid_orders"],
        var_name="metric", value_name="count",
    )
    long["metric"] = long["metric"].map({"participating_users": "参与用户数", "paid_orders": "支付订单量"})
    chart = alt.Chart(long).mark_bar(cornerRadius=3).encode(
        y=alt.Y("campaign_name:N", title=None, sort=order),
        x=alt.X("count:Q", title="人数 / 订单数"),
        xOffset=alt.XOffset("metric:N", sort=["参与用户数", "支付订单量"]),
        color=alt.Color("metric:N", title=None, scale=alt.Scale(domain=["参与用户数", "支付订单量"], range=[SKY, NAVY])),
        tooltip=[
            alt.Tooltip("campaign_name:N", title="活动"),
            alt.Tooltip("metric:N", title="指标"),
            alt.Tooltip("count:Q", title="数量", format=",d"),
        ],
    )
    return _style(chart, height=245)


def campaign_efficiency_chart(summary: pd.DataFrame) -> alt.TopLevelMixin:
    """Descriptive activity leverage: tagged-order GMV per 1 yuan platform subsidy."""
    df = summary.loc[summary["platform_subsidy"] > 0].copy()
    df["label"] = df["gmv_per_subsidy_yuan"].map(lambda value: f"{value:.1f}×")
    upper = max(1.0, float(df["gmv_per_subsidy_yuan"].max()) * 1.25)
    base = alt.Chart(df).encode(
        y=alt.Y("campaign_name:N", title=None, sort="-x"),
        x=alt.X("gmv_per_subsidy_yuan:Q", title="活动订单 GMV / 平台补贴（倍）", scale=alt.Scale(domain=[0, upper])),
        tooltip=[
            alt.Tooltip("campaign_name:N", title="活动"),
            alt.Tooltip("gmv:Q", title="活动订单 GMV（元）", format=",.2f"),
            alt.Tooltip("platform_subsidy:Q", title="平台补贴（元）", format=",.2f"),
            alt.Tooltip("gmv_per_subsidy_yuan:Q", title="GMV / 补贴（倍）", format=".2f"),
            alt.Tooltip("budget_utilization:Q", title="预算使用率", format=".1%"),
        ],
    )
    bars = base.mark_bar(color=ORANGE, cornerRadiusEnd=3)
    labels = base.mark_text(align="left", baseline="middle", dx=4, color=INK, fontSize=11, fontWeight=600).encode(text="label:N")
    return _style(alt.layer(bars, labels), height=245)


def _experiment_long(overview: pd.DataFrame, field: str, label: str) -> pd.DataFrame:
    df = overview.copy()
    df["group_label"] = df["group_name"].map({"control": "对照组", "treatment": "实验组"})
    df["value"] = df[field] * 100.0 if field == "conversion_rate" else df[field] / df["invited_users"]
    df["value_label"] = df["value"].map(lambda value: f"{value:.2f}%" if field == "conversion_rate" else f"{value:.2f} 元")
    return df


def experiment_conversion_chart(overview: pd.DataFrame) -> alt.TopLevelMixin:
    df = _experiment_long(overview, "conversion_rate", "conversion_pct")
    base = alt.Chart(df).encode(
        x=alt.X("group_label:N", title=None, sort=["对照组", "实验组"]),
        y=alt.Y("value:Q", title="下单转化率（%）", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("group_label:N", title=None, scale=alt.Scale(domain=["对照组", "实验组"], range=[SKY, ORANGE]), legend=None),
    )
    bars = base.mark_bar(width=78, cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
        tooltip=[
            alt.Tooltip("group_label:N", title="组别"),
            alt.Tooltip("invited_users:Q", title="受邀用户", format=",d"),
            alt.Tooltip("converted_users:Q", title="转化用户", format=",d"),
            alt.Tooltip("value:Q", title="下单转化率（%）", format=".2f"),
        ]
    )
    labels = base.mark_text(dy=-11, fontSize=14, fontWeight="bold", color=INK).encode(text="value_label:N")
    return _style(alt.layer(bars, labels), height=310)


def experiment_profit_chart(overview: pd.DataFrame) -> alt.TopLevelMixin:
    df = _experiment_long(overview, "contribution_profit", "profit_per_invited")
    upper = max(1.0, float(df["value"].max()) * 1.25)
    base = alt.Chart(df).encode(
        x=alt.X("group_label:N", title=None, sort=["对照组", "实验组"]),
        y=alt.Y("value:Q", title="受邀用户人均贡献利润（元）", scale=alt.Scale(zero=True)),
        color=alt.Color("group_label:N", title=None, scale=alt.Scale(domain=["对照组", "实验组"], range=[SKY, ORANGE]), legend=None),
    )
    bars = base.mark_bar(width=78, cornerRadiusTopLeft=5, cornerRadiusTopRight=5).encode(
        tooltip=[
            alt.Tooltip("group_label:N", title="组别"),
            alt.Tooltip("value:Q", title="人均贡献利润（元）", format=".2f"),
            alt.Tooltip("contribution_profit:Q", title="贡献利润合计（元）", format=",.2f"),
            alt.Tooltip("experiment_subsidy:Q", title="实验补贴合计（元）", format=",.2f"),
        ]
    )
    labels = base.mark_text(dy=-11, fontSize=14, fontWeight="bold", color=INK).encode(text="value_label:N")
    return _style(alt.layer(bars, labels), height=310)
