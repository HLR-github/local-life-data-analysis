"""本地生活平台经营分析看板（Streamlit）。

启动（项目根目录）::

    streamlit run dashboard/app.py

所有数据均为固定随机种子生成的 synthetic data，不代表任何真实平台。
看板复用 dashboard.data 的 Pandas 计算与 src.analysis.ab_test 的实验引擎，
A/B 实验始终基于全部分组受邀用户，不受页面筛选影响。
"""
from __future__ import annotations

import html
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dashboard import charts
from dashboard.data import (
    DEFAULT_DB_PATH,
    assign_merchant_tiers,
    campaign_period_kpis,
    campaign_summary_scoped,
    city_delivery,
    daily_operations,
    date_bounds,
    delivery_overview,
    filter_users,
    flag_delivery_anomalies,
    hourly_delivery,
    load_database,
    merchant_delivery,
    merchant_performance,
    merchant_tier_summary,
    monthly_operations,
    monthly_user_behavior,
    overview_summary,
    prepare_delivery,
    select_orders,
    user_period_kpis,
    user_retention_and_rfm,
)
from dashboard.labels import age, category, city, income
from src.analysis.ab_test import analyze_experiment

st.set_page_config(
    page_title="本地生活经营分析 · Local Life Analytics",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

PAGE_OPTIONS = ["经营总览", "用户分析", "商家分析", "履约分析", "营销活动 & A/B 实验"]
PAGE_META = {
    "经营总览": ("OPERATIONS OVERVIEW", "经营总览", "从订单规模到实付质量，快速定位平台当前的经营状态。"),
    "用户分析": ("USER GROWTH", "用户分析", "围绕新增、活跃、复购、留存与价值分层，观察增长质量。"),
    "商家分析": ("MERCHANT PERFORMANCE", "商家分析", "用 GMV、订单规模、客单价与取消率识别商家经营差异。"),
    "履约分析": ("FULFILLMENT QUALITY", "履约分析", "从时段、城市与商家维度定位超时风险与异常订单。"),
    "营销活动 & A/B 实验": ("MARKETING & EXPERIMENT", "营销活动与 A/B 实验", "区分历史活动的描述性对比与随机实验的因果评估。"),
}
CANCELLATION_LABELS = {
    "user_change_mind": "用户主动取消",
    "delivery_too_slow": "配送过慢",
    "payment_timeout": "支付超时",
    "merchant_sold_out": "商家售罄",
    "other": "其他原因",
}
TONES = ["#1B6E8A", "#0E7C86", "#D28A3C", "#587D9F", "#B35C55"]

CSS = """
<style>
:root { --ink:#18344F; --navy:#17486A; --teal:#0E7C86; --orange:#DE8A3D; --line:#E4ECF3; --muted:#6A7E91; }
html, body, [class*="css"] { font-family: "Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif; }
.stApp { background: linear-gradient(180deg, #F3F7FA 0px, #FAFCFD 260px); color: var(--ink); }
.block-container { max-width: 1480px; padding-top: 1.75rem; padding-bottom: 3rem; }
[data-testid="stSidebar"] { background: #F5F8FB; border-right: 1px solid #E0E9F1; min-width: 318px; }
[data-testid="stSidebar"] > div:first-child { padding-top: 1.3rem; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: var(--ink); }
h1, h2, h3 { color: var(--ink); letter-spacing: -0.2px; }
.side-brand { display:flex; align-items:center; gap:11px; margin:0 0 16px 0; padding:0 2px 14px; border-bottom:1px solid #E1EAF2; }
.brand-mark { width:38px; height:38px; border-radius:10px; background:linear-gradient(135deg,#17486A,#0E7C86); color:#fff; display:flex; align-items:center; justify-content:center; font-weight:800; font-size:13px; letter-spacing:.5px; }
.brand-title { font-size:14px; font-weight:800; color:#18344F; letter-spacing:1.4px; line-height:1.25; }
.brand-sub { font-size:12px; color:#70869A; margin-top:3px; }
.side-kicker { font-size:10px; font-weight:700; color:#7D93A7; letter-spacing:1.4px; margin:12px 0 3px; }
.side-note { font-size:11.8px; line-height:1.65; color:#6B8195; background:#EAF2F7; border:1px solid #DAE8F0; border-radius:9px; padding:10px 11px; margin-top:14px; }
[data-testid="stSidebar"] label p { font-size:12.5px; color:#36546B; font-weight:600; }
.hero { position:relative; overflow:hidden; background:linear-gradient(112deg,#102F46 0%,#184B68 57%,#126C76 100%); color:#fff; border-radius:17px; padding:25px 30px 24px; box-shadow:0 10px 28px rgba(19,58,84,.17); }
.hero:after { content:""; position:absolute; width:290px; height:290px; border-radius:50%; right:-70px; top:-150px; border:42px solid rgba(255,255,255,.055); }
.hero:before { content:""; position:absolute; width:165px; height:165px; border-radius:50%; right:145px; bottom:-110px; border:27px solid rgba(255,255,255,.04); }
.hero-kicker { font-family:Consolas,"Courier New",monospace; font-size:10.5px; letter-spacing:2.1px; color:#9FD8DF; font-weight:700; margin-bottom:7px; }
.hero h1 { margin:0; padding:0; color:#fff; font-size:29px; line-height:1.25; font-weight:750; letter-spacing:-0.3px; }
.hero p { margin:8px 0 0; color:#D8E8F1; font-size:13px; line-height:1.6; max-width:800px; }
.hero-meta { position:absolute; right:28px; top:24px; text-align:right; z-index:2; }
.hero-tag { display:inline-block; border:1px solid rgba(185,228,233,.36); background:rgba(8,34,50,.22); color:#D6F2F4; border-radius:999px; padding:4px 11px; font-size:10px; letter-spacing:0.65px; font-weight:600; white-space:nowrap; }
.hero-date { margin-top:13px; color:#F4FAFC; font-size:13px; font-weight:650; letter-spacing:.35px; }
.hero-count { margin-top:4px; color:#A9CEDB; font-size:11px; }
.scope-line { display:flex; gap:8px; flex-wrap:wrap; align-items:center; padding:11px 4px 0; color:#6C8194; font-size:11.5px; line-height:1.8; }
.scope-tag { display:inline-block; border:1px solid #DCE8F0; background:#F7FAFC; border-radius:6px; padding:1px 8px; color:#415D73; }
.section-head { display:flex; align-items:baseline; gap:11px; flex-wrap:wrap; margin:22px 0 8px; border-left:3px solid var(--teal); padding-left:10px; }
.section-head h2 { margin:0; padding:0; font-size:16.5px; line-height:1.3; font-weight:750; color:var(--ink); }
.section-head span { font-size:11.5px; color:#7C8FA1; line-height:1.5; }
.mini-title { font-size:13px; font-weight:700; color:#24475F; margin:2px 0 1px; }
.kpi-grid { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:12px; margin:8px 0 4px; }
.kpi-grid.cols-4 { grid-template-columns:repeat(4,minmax(0,1fr)); }
.kpi-card { background:#fff; border:1px solid #E3ECF3; border-top:3px solid var(--tone); border-radius:11px; padding:14px 15px 12px; box-shadow:0 4px 14px rgba(24,52,79,.04); min-width:0; }
.kpi-label { color:#61768A; font-size:12px; font-weight:650; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.kpi-value { color:#18344F; font-size:25px; line-height:1.25; font-weight:750; margin:6px 0 4px; letter-spacing:-0.45px; font-variant-numeric:tabular-nums; white-space:nowrap; }
.kpi-sub { color:#7A8D9F; font-size:11px; line-height:1.5; min-height:2.75em; }
.insight-box { background:#F2F8FA; border:1px solid #DCEBF1; border-left:3px solid var(--teal); border-radius:9px; padding:12px 16px 11px; margin:9px 0 3px; }
.insight-box.warn { background:#FFF9F1; border-color:#F2E2CE; border-left-color:var(--orange); }
.insight-title { color:#17486A; font-size:12.5px; font-weight:750; margin-bottom:3px; letter-spacing:.15px; }
.insight-box ul { margin:0; padding-left:18px; }
.insight-box li { color:#405A70; font-size:12.5px; line-height:1.8; margin:0; }
.chart-note { color:#728699; font-size:11px; line-height:1.65; margin:4px 1px 4px; }
.chart-card { height:100%; }
.ab-banner { display:flex; justify-content:space-between; align-items:center; gap:14px; flex-wrap:wrap; border:1px solid #D7E8E7; background:linear-gradient(100deg,#F1FAF8,#F8FBFC); border-radius:11px; padding:13px 17px; margin:20px 0 6px; }
.ab-banner strong { color:#0F646B; font-size:14.5px; font-weight:750; }
.ab-banner small { color:#6C8A90; font-size:11px; margin-left:9px; }
.pill { display:inline-block; padding:2px 9px; border:1px solid #9BD0CD; background:#E0F4F1; color:#0B6C72; border-radius:999px; font-size:10.5px; font-weight:700; margin-right:7px; white-space:nowrap; }
.reco { background:#F5FAFA; border:1px solid #CFE7E4; border-left:4px solid #0E7C86; border-radius:10px; padding:15px 18px; margin:10px 0 5px; }
.reco h4 { margin:0 0 5px; color:#0E6068; font-size:14px; }
.reco p { margin:4px 0; color:#38586E; font-size:12.5px; line-height:1.8; }
.reco .caution { color:#8A6A42; font-size:11px; }
div[data-testid="stDataFrame"] { border:1px solid #E1EBF2; border-radius:9px; overflow:hidden; }
div[data-testid="stExpander"] { border-radius:10px; }
[data-testid="stCaptionContainer"] { color:#73879A; }
@media (max-width: 1280px) { .kpi-grid { grid-template-columns:repeat(3,minmax(0,1fr)); } .hero-meta { position:static; text-align:left; margin-top:12px; } .hero-meta .hero-tag { display:none; } }
@media (max-width: 760px) { .kpi-grid, .kpi-grid.cols-4 { grid-template-columns:repeat(2,minmax(0,1fr)); } .hero { padding:21px 20px; } .hero h1 { font-size:24px; } }
</style>
"""


# ---------------------------------------------------------------------------
# Formatting and small reusable UI building blocks
# ---------------------------------------------------------------------------
def _missing(value: object) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def fmt_int(value: object) -> str:
    return "—" if _missing(value) else f"{int(value):,}"


def fmt_wan(value: object) -> str:
    return "—" if _missing(value) else f"¥{float(value) / 10_000:,.2f}万"


def fmt_yuan(value: object, digits: int = 2) -> str:
    return "—" if _missing(value) else f"¥{float(value):,.{digits}f}"


def fmt_pct(value: object, digits: int = 2) -> str:
    return "—" if _missing(value) else f"{float(value) * 100:.{digits}f}%"


def fmt_p(value: object) -> str:
    if _missing(value):
        return "p 不可计算"
    number = float(value)
    return "p < 0.001" if number < 0.001 else f"p = {number:.3f}"


def section(title: str, note: str = "") -> None:
    note_html = f"<span>{html.escape(note)}</span>" if note else ""
    st.markdown(f'<div class="section-head"><h2>{html.escape(title)}</h2>{note_html}</div>', unsafe_allow_html=True)


def kpi_grid(items: list[tuple[str, str, str]]) -> None:
    cards = []
    for index, (label, value, sub) in enumerate(items):
        tone = TONES[index % len(TONES)]
        cards.append(
            f'<div class="kpi-card" style="--tone:{tone}">'
            f'<div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value">{html.escape(str(value))}</div>'
            f'<div class="kpi-sub">{html.escape(sub)}</div></div>'
        )
    columns_class = "cols-4" if len(items) == 4 else ""
    st.markdown(f'<div class="kpi-grid {columns_class}">{"".join(cards)}</div>', unsafe_allow_html=True)


def insight(title: str, lines: list[str], warn: bool = False) -> None:
    lis = "".join(f"<li>{html.escape(line)}</li>" for line in lines if line)
    klass = "insight-box warn" if warn else "insight-box"
    st.markdown(f'<div class="{klass}"><div class="insight-title">{html.escape(title)}</div><ul>{lis}</ul></div>', unsafe_allow_html=True)


def show_chart(chart: object) -> None:
    st.altair_chart(chart, width="stretch", theme=None)


def note(text: str) -> None:
    st.markdown(f'<div class="chart-note">{text}</div>', unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def _cached_database(path: str, modified_ns: int) -> dict[str, pd.DataFrame]:
    """Read once per DB version; modified_ns is an explicit cache key."""
    return load_database(path)


def _date_bounds_from_input(raw: object, minimum: pd.Timestamp, maximum: pd.Timestamp) -> tuple[pd.Timestamp, pd.Timestamp]:
    if isinstance(raw, (tuple, list)):
        if len(raw) == 2:
            return pd.Timestamp(raw[0]).normalize(), pd.Timestamp(raw[1]).normalize()
        if len(raw) == 1:
            value = pd.Timestamp(raw[0]).normalize()
            return value, value
        return minimum, maximum
    if raw is None:
        return minimum, maximum
    value = pd.Timestamp(raw).normalize()
    return value, value


# ---------------------------------------------------------------------------
# Sidebar filters
# ---------------------------------------------------------------------------
def render_sidebar(tables: dict[str, pd.DataFrame]) -> dict[str, object]:
    users = tables["users"]
    merchants = tables["merchants"]
    campaigns = tables["marketing_campaigns"]
    minimum, maximum = date_bounds(tables["orders"])
    with st.sidebar:
        st.markdown(
            '<div class="side-brand"><div class="brand-mark">LL</div><div>'
            '<div class="brand-title">LOCAL LIFE</div><div class="brand-sub">经营分析工作台 · Analytics</div>'
            '</div></div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div class="side-kicker">01 / DATA WINDOW</div>', unsafe_allow_html=True)
        raw_dates = st.date_input(
            "观察日期（闭区间）",
            value=(minimum.date(), maximum.date()),
            min_value=minimum.date(),
            max_value=maximum.date(),
            help="日期筛选作用于订单观察窗口。用户页的队列留存固定使用全周期历史；RFM 以所选结束日为观察日。",
            key="filter_dates",
        )
        start_date, end_date = _date_bounds_from_input(raw_dates, minimum, maximum)
        if start_date > end_date:
            st.error("开始日期不能晚于结束日期，请调整观察日期。")
            st.stop()
        if start_date < minimum:
            start_date = minimum
        if end_date > maximum:
            end_date = maximum

        st.markdown('<div class="side-kicker">02 / BUSINESS DIMENSIONS</div>', unsafe_allow_html=True)
        city_options = ["__ALL__"] + sorted(merchants["city"].dropna().unique().tolist())
        merchant_city = st.selectbox(
            "商家城市", options=city_options,
            format_func=lambda value: "全部城市" if value == "__ALL__" else city(value),
            key="filter_merchant_city",
        )
        category_options = ["__ALL__"] + sorted(merchants["category"].dropna().unique().tolist())
        merchant_category = st.selectbox(
            "商家品类", options=category_options,
            format_func=lambda value: "全部品类" if value == "__ALL__" else category(value),
            key="filter_category",
        )
        merchant_names = sorted(merchants["merchant_name"].dropna().unique().tolist())
        selected_merchant_names = st.multiselect(
            "指定商家（可搜索，多选）", options=merchant_names,
            placeholder="全部商家 · 可输入名称搜索",
            key="filter_merchants",
            help="与城市、品类条件和用户画像同时生效（AND 关系）。",
        )
        selected_merchant_ids = merchants.loc[
            merchants["merchant_name"].isin(selected_merchant_names), "merchant_id"
        ].tolist()

        with st.expander("用户画像 · 人群圈选", expanded=False):
            user_city_options = ["__ALL__"] + sorted(users["city"].dropna().unique().tolist())
            user_city = st.selectbox(
                "用户所在城市", options=user_city_options,
                format_func=lambda value: "全部城市" if value == "__ALL__" else city(value),
                key="filter_user_city",
            )
            age_options = ["__ALL__"] + [value for value in ["18-24", "25-30", "31-40", "41-50", "51+"] if value in set(users["age_group"])]
            age_group = st.selectbox(
                "年龄组", options=age_options,
                format_func=lambda value: "全部年龄段" if value == "__ALL__" else age(value),
                key="filter_age",
            )
            income_options = ["__ALL__"] + [value for value in ["low", "medium", "high"] if value in set(users["income_band"])]
            income_band = st.selectbox(
                "收入分层（代理变量）", options=income_options,
                format_func=lambda value: "全部收入层" if value == "__ALL__" else income(value),
                key="filter_income",
                help="合成数据中的相对收入分层，仅用于演示人群分析，并非真实用户画像。",
            )

        with st.expander("营销活动 · 仅影响营销页", expanded=False):
            campaign_order = campaigns.sort_values("start_time")["campaign_name"].tolist()
            selected_campaign_names = st.multiselect(
                "选择活动（可多选）", options=campaign_order,
                placeholder="全部活动",
                key="filter_campaigns",
            )
            st.caption("活动筛选不作用于 A/B 实验；随机实验固定使用全部分组受邀用户。")
        selected_campaign_ids = campaigns.loc[
            campaigns["campaign_name"].isin(selected_campaign_names), "campaign_id"
        ].tolist()

        st.markdown(
            '<div class="side-note"><b>synthetic data</b> · 本看板使用固定随机种子生成的模拟本地生活平台数据，'
            '不代表美团、滴滴、快手或任何真实企业的数据与经营结论。</div>',
            unsafe_allow_html=True,
        )
        st.caption("DuckDB → Pandas / SQL → Streamlit · 2025 H1")

    return {
        "start_date": start_date,
        "end_date": end_date,
        "minimum": minimum,
        "maximum": maximum,
        "merchant_city": merchant_city,
        "merchant_category": merchant_category,
        "merchant_names": selected_merchant_names,
        "merchant_ids": selected_merchant_ids,
        "user_city": user_city,
        "age_group": age_group,
        "income_band": income_band,
        "campaign_names": selected_campaign_names,
        "campaign_ids": selected_campaign_ids,
    }


def render_hero(page: str, filters: dict[str, object], order_count: int) -> None:
    kicker, title, description = PAGE_META[page]
    start_date: pd.Timestamp = filters["start_date"]  # type: ignore[assignment]
    end_date: pd.Timestamp = filters["end_date"]  # type: ignore[assignment]
    st.markdown(
        f'<div class="hero"><div class="hero-kicker">{kicker}</div><h1>{html.escape(title)}</h1>'
        f'<p>{html.escape(description)}</p>'
        f'<div class="hero-meta"><span class="hero-tag">SYNTHETIC DATA · 模拟经营数据</span>'
        f'<div class="hero-date">{start_date:%Y.%m.%d} — {end_date:%Y.%m.%d}</div>'
        f'<div class="hero-count">当前范围 · {order_count:,} 笔订单</div></div></div>',
        unsafe_allow_html=True,
    )
    chips: list[str] = []
    city_choice = filters["merchant_city"]
    category_choice = filters["merchant_category"]
    chips.append("全部城市" if city_choice == "__ALL__" else city(city_choice))
    chips.append("全部品类" if category_choice == "__ALL__" else category(category_choice))
    if filters["merchant_names"]:
        chips.append(f"指定商家 {len(filters['merchant_names'])} 家")
    if filters["user_city"] != "__ALL__":
        chips.append("用户城市 " + city(filters["user_city"]))
    if filters["age_group"] != "__ALL__":
        chips.append(age(filters["age_group"]))
    if filters["income_band"] != "__ALL__":
        chips.append(income(filters["income_band"]))
    if filters["campaign_names"]:
        chips.append(f"活动 {len(filters['campaign_names'])} 个")
    if filters["start_date"] != filters["minimum"] or filters["end_date"] != filters["maximum"]:
        chips.append("日期已调整")
    tags = "".join(f'<span class="scope-tag">{html.escape(item)}</span>' for item in chips)
    st.markdown(f'<div class="scope-line"><span>筛选口径</span>{tags}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Page 1 · Operations overview
# ---------------------------------------------------------------------------
def render_overview(orders_scope: pd.DataFrame) -> None:
    section("核心经营指标", "支付订单 = completed + refunded；取消单不计入 GMV 与实付")
    if orders_scope.empty:
        st.warning("当前筛选范围没有订单。请调整侧栏日期、商家或用户画像条件。")
        return
    k = overview_summary(orders_scope)
    kpi_grid([
        ("GMV", fmt_wan(k["gmv"]), "支付订单商品原价合计 · 优惠前"),
        ("支付订单量", f'{fmt_int(k["paid_orders"])} 单', f'总订单 {k["total_orders"]:,} 单 · 支付率 {k["paid_orders"] / k["total_orders"]:.2%}'),
        ("支付金额", fmt_wan(k["paid_amount"]), "实付合计 · 已扣优惠，退款前"),
        ("平均客单价", fmt_yuan(k["aov"]), "支付金额 ÷ 支付订单量"),
        ("订单取消率", fmt_pct(k["cancel_rate"]), f'取消 {k["cancelled_orders"]:,} 单 ÷ 总订单'),
    ])
    daily = daily_operations(orders_scope)
    peak = daily.loc[daily["paid_amount"].idxmax()]
    cancelled = orders_scope.loc[orders_scope["status"] == "cancelled"]
    if not cancelled.empty:
        reason_counts = cancelled["cancellation_reason"].fillna("other").value_counts()
        top_reason = CANCELLATION_LABELS.get(str(reason_counts.index[0]), str(reason_counts.index[0]))
        reason_text = f"取消单首要原因为「{top_reason}」，占 {reason_counts.iloc[0] / len(cancelled):.1%}（{reason_counts.iloc[0]:,} 单）"
    else:
        reason_text = "当前范围没有取消订单"
    insight("经营解读", [
        f'规模：支付订单 {k["paid_orders"]:,} 单，覆盖 {daily.shape[0]:,} 个自然日，日均 {k["paid_orders"] / daily.shape[0]:,.0f} 单；'
        f'实付金额最高的日期为 {peak["order_date"]:%Y-%m-%d}（{peak["paid_amount"] / 10_000:,.2f} 万元）。',
        f'质量：退款 {k["refunded_orders"]:,} 单，退款订单实付 {k["refund_amount"]:,.2f} 元，退款订单占支付订单 {k["refund_rate"]:.2%}；'
        f'支付订单平均实付 {k["aov"]:,.2f} 元，优惠合计 {k["total_discount"]:,.2f} 元。',
        f'风险：订单取消率 {k["cancel_rate"]:.2%}，{reason_text}。',
        '提示：本数据为合成数据，月度爬坡同时受模拟用户规模、活跃与季节因素影响，不应解读为单一策略的因果效果。',
    ])

    section("每日经营趋势", "柱：支付订单量（左轴） · 线：实付金额（右轴） · 悬停查看取消率")
    if len(daily) < 7:
        note("当前观察窗口不足 7 天，日度序列波动较大，建议结合更长周期判断趋势。")
    show_chart(charts.daily_trend_chart(daily))

    section("月度经营明细", "自然月；口径与上方指标一致，随筛选范围实时重算")
    monthly = monthly_operations(orders_scope)
    monthly_view = pd.DataFrame({
        "月份": monthly["month"].dt.strftime("%Y-%m"),
        "总订单": monthly["total_orders"].map(fmt_int),
        "支付订单": monthly["paid_orders"].map(fmt_int),
        "取消订单": monthly["cancelled_orders"].map(fmt_int),
        "GMV（元）": monthly["gmv"].map(lambda value: f"{value:,.2f}"),
        "实付金额（元）": monthly["paid_amount"].map(lambda value: f"{value:,.2f}"),
        "客单价（元）": monthly["aov"].map(lambda value: "—" if _missing(value) else f"{value:,.2f}"),
        "取消率": monthly["cancel_rate"].map(fmt_pct),
    })
    st.dataframe(monthly_view, hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Page 2 · User growth and value
# ---------------------------------------------------------------------------
def render_user(
    orders_scope: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    filters: dict[str, object],
    selected_users: pd.DataFrame,
) -> None:
    if selected_users.empty:
        st.warning("当前用户画像筛选没有匹配用户。请调整用户城市、年龄组或收入分层。")
        return
    start_date: pd.Timestamp = filters["start_date"]  # type: ignore[assignment]
    end_date: pd.Timestamp = filters["end_date"]  # type: ignore[assignment]
    history_orders = select_orders(
        tables,
        merchant_ids=filters["merchant_ids"] or None,
        merchant_cities=[filters["merchant_city"]] if filters["merchant_city"] != "__ALL__" else None,
        categories=[filters["merchant_category"]] if filters["merchant_category"] != "__ALL__" else None,
        user_ids=selected_users["user_id"].tolist(),
    )
    retention, rfm_summary = user_retention_and_rfm(selected_users, history_orders, end_date)
    k = user_period_kpis(orders_scope, selected_users, start_date, end_date, retention)

    section("用户增长与价值指标", "新增 = 注册口径；活跃买家 = 当前范围内至少 1 笔支付订单的去重用户")
    kpi_grid([
        ("新增注册用户", f'{fmt_int(k["new_users"])} 人', f'{start_date:%Y-%m-%d} 至 {end_date:%Y-%m-%d} 注册'),
        ("活跃买家", f'{fmt_int(k["active_buyers"])} 人', "范围内至少 1 笔支付订单 · 非登录活跃"),
        ("用户复购率", fmt_pct(k["repurchase_rate"]), "支付 ≥2 单买家 ÷ 活跃买家"),
        ("M1 次月留存率", fmt_pct(k["m1_retention"]), f'首购次月仍活跃 · 加权 {fmt_int(k["m1_cohort_users"])} 人可观测'),
        ("买家人均实付", fmt_yuan(k["paid_amount_per_buyer"]), "实付金额 ÷ 活跃买家 · 非订单客单价"),
    ])
    if orders_scope.empty:
        st.info("所选日期范围内没有支付订单，复购与行为趋势为空；全周期队列留存继续展示，RFM 以所选结束日为观察日。")
    note("留存和 RFM 使用当前人群与商家范围内的全周期历史订单，不随起始日期截断；队列留存不受结束日期影响，RFM 的最近一次消费只观察至所选结束日。")

    rows: list[str] = []
    if not rfm_summary.empty:
        high = rfm_summary.loc[rfm_summary["value_segment"] == "高价值用户"]
        if not high.empty:
            high_row = high.iloc[0]
            rows.append(
                f'价值集中：高价值用户占 {high_row["user_share"]:.1%}，贡献 {high_row["paid_amount_share"]:.1%} 的实付金额；'
                f'分层仅使用支付订单的 R/F/M，阈值由当前样本四分位决定。'
            )
    if not _missing(k["repeat_buyer_paid_share"]):
        rows.append(f'复购贡献：支付 ≥2 单的买家贡献 {k["repeat_buyer_paid_share"]:.1%} 的实付金额；该金额占比不等于复购率。')
    rows.append(
        f'留存解读：M1 为“首购次月仍有至少一笔支付订单”的当月活跃留存，按可观测队列规模加权；'
        f'高频复购下部分月份留存率可高于上月，且这不是连续活跃留存。'
    )
    insight("用户解读", rows)

    st.markdown('<div style="height:6px"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.22, 1.0], gap="large")
    with left:
        st.markdown('<div class="mini-title">首购月队列 · 月度活跃留存</div>', unsafe_allow_html=True)
        if retention.empty:
            st.info("当前人群范围内没有可计算的队列留存。")
        else:
            show_chart(charts.cohort_heatmap(retention))
            note("行 = 首次支付所在自然月；列 Mk = 首购后第 k 个自然月（M0 即首购当月）。格子 = 当月有支付订单的队列用户 ÷ 队列规模；浅色空格为未观测月份。")
    with right:
        st.markdown('<div class="mini-title">RFM 价值分层 · 用户占比 vs 实付贡献</div>', unsafe_allow_html=True)
        if rfm_summary.empty:
            st.info("当前人群在所选结束日前没有支付订单，无法计算 RFM。")
        else:
            show_chart(charts.rfm_segment_chart(rfm_summary))
            note("R = 距观察日天数，F = 支付订单数，M = 累计实付金额；各维度按当前样本等频四分（4 为最优），总分解合为四层。")
        with st.expander("查看 RFM 分层明细", expanded=False):
            if not rfm_summary.empty:
                rfm_view = pd.DataFrame({
                    "价值分层": rfm_summary["value_segment"],
                    "用户数": rfm_summary["users"].map(fmt_int),
                    "用户占比": rfm_summary["user_share"].map(fmt_pct),
                    "平均支付订单": rfm_summary["avg_paid_orders"].map(lambda value: f"{value:.2f}"),
                    "平均实付（元）": rfm_summary["avg_paid_amount"].map(lambda value: f"{value:,.2f}"),
                    "实付贡献": rfm_summary["paid_amount_share"].map(fmt_pct),
                })
                st.dataframe(rfm_view, hide_index=True, width="stretch")
            else:
                st.caption("暂无可展示的分层。")

    section("用户行为趋势", "新增注册按 signup_date 归属月份；活跃买家按支付订单归属月份；起止日非整月时，首末月为部分月份")
    behavior = monthly_user_behavior(orders_scope, selected_users, start_date, end_date)
    if behavior.empty:
        st.info("当前范围没有可展示的月份。")
    else:
        show_chart(charts.user_behavior_chart(behavior))
        note("新增注册衡量获客，活跃买家衡量消费；两者不是同一口径。注册用户数来自所选用户人群，活跃买家受订单范围与用户人群共同约束。")
        behavior_view = pd.DataFrame({
            "月份": behavior["month"].dt.strftime("%Y-%m"),
            "新增注册": behavior["new_users"].map(fmt_int),
            "活跃买家": behavior["active_buyers"].map(fmt_int),
            "支付订单": behavior["paid_orders"].map(fmt_int),
            "实付金额（元）": behavior["paid_amount"].map(lambda value: f"{value:,.2f}"),
            "买家 ARPPU（元）": behavior["arppu"].map(lambda value: "—" if _missing(value) else f"{value:,.2f}"),
            "人均支付订单": behavior["paid_orders_per_buyer"].map(lambda value: "—" if _missing(value) else f"{value:.2f}"),
        })
        st.dataframe(behavior_view, hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# Page 3 · Merchants
# ---------------------------------------------------------------------------
def render_merchant(orders_scope: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> None:
    section("商家经营规模与质量", "口径：支付订单含 completed + refunded；排名随筛选范围重算")
    if orders_scope.empty:
        st.warning("当前筛选范围没有商家订单。请调整侧栏日期、商家城市、品类或用户画像条件。")
        return
    performance = merchant_performance(orders_scope, tables["merchants"])
    tiered = assign_merchant_tiers(performance)
    tier_summary = merchant_tier_summary(tiered)
    head_n = max(1, int(np.ceil(len(tiered) * 0.10)))
    head_share = float(tiered.nlargest(head_n, "gmv")["gmv"].sum() / tiered["gmv"].sum())
    high_cancel = tiered.loc[(tiered["cancel_rate"] >= 0.10) & (tiered["total_orders"] >= 20)]
    top_paid = tiered.sort_values(["paid_amount", "merchant_id"], ascending=[False, True]).iloc[0]
    kpi_grid([
        ("活跃商家", f'{fmt_int(len(tiered))} 家', "所选范围至少有 1 笔订单"),
        ("商家平均实付", fmt_wan(tiered["paid_amount"].mean()), "各商家实付金额的算术平均"),
        ("GMV 头部 10% 贡献", fmt_pct(head_share), f'GMV 降序前 {head_n} 家 ÷ 全部商家'),
        ("加权商家取消率", fmt_pct(tiered["cancelled_orders"].sum() / tiered["total_orders"].sum()), "取消单 ÷ 总订单 · 按订单量加总"),
    ])
    top_head_merchant = tiered.nlargest(head_n, "gmv").sort_values("gmv", ascending=False).iloc[0]
    insight("商家解读", [
        f'集中度：GMV 最高的 {head_n} 家商家贡献 {head_share:.1%} 的 GMV；GMV 榜首为 {top_head_merchant["merchant_name"]}（{city(top_head_merchant["city"])} · {category(top_head_merchant["category"])}，{top_head_merchant["gmv"] / 10_000:,.2f} 万元）。',
        f'质量：实付金额榜首为 {top_paid["merchant_name"]}，实付 {top_paid["paid_amount"] / 10_000:,.2f} 万元、客单价 {top_paid["aov"]:,.2f} 元、取消率 {top_paid["cancel_rate"]:.2%}；头部规模不等同于效率或盈利质量。',
        f'风险：{len(high_cancel)} 家商家满足“取消率 ≥10% 且总订单 ≥20 单”（共 {len(tiered)} 家有订单商家），建议优先检查出餐/库存与取消原因，而非直接下结论。',
    ])

    st.markdown('<div style="height:6px"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.12, 1.0], gap="large")
    with left:
        st.markdown('<div class="mini-title">商家 GMV 排名 · Top 10</div>', unsafe_allow_html=True)
        show_chart(charts.merchant_top_chart(tiered, top_n=10))
        note("柱长 = GMV（支付订单商品原价合计，优惠前），颜色 = 商家品类；悬停查看城市、实付、客单价与取消率。")
    with right:
        st.markdown('<div class="mini-title">商家经营分布 · 规模 × 客单价 × 风险</div>', unsafe_allow_html=True)
        show_chart(charts.merchant_distribution_chart(tiered))
        note("横轴 = 支付订单量（对数刻度）；纵轴 = 客单价（实付 ÷ 支付订单量）；气泡大小 = GMV；颜色 = 取消率。仅展示有支付订单的商家。")

    section("商家经营表现分层", "按实付金额降序做等频四分位；T1 最高 25%，T4 最低 25%；取消率按订单量加权重算")
    tier_view = pd.DataFrame({
        "层级": tier_summary["performance_tier"],
        "商家数": tier_summary["merchants"].map(fmt_int),
        "商家占比": tier_summary["merchant_share"].map(fmt_pct),
        "总订单": tier_summary["total_orders"].map(fmt_int),
        "支付订单": tier_summary["paid_orders"].map(fmt_int),
        "实付金额（元）": tier_summary["paid_amount"].map(lambda value: f"{value:,.2f}"),
        "实付份额": tier_summary["paid_amount_share"].map(fmt_pct),
        "商家平均实付（元）": tier_summary["avg_paid_amount_per_merchant"].map(lambda value: f"{value:,.2f}"),
        "平均商家客单价（元）": tier_summary["avg_merchant_aov"].map(lambda value: f"{value:,.2f}"),
        "加权取消率": tier_summary["cancel_rate"].map(fmt_pct),
    })
    st.dataframe(tier_view, hide_index=True, width="stretch")
    note("“平均商家客单价”是各商家客单价的算术平均，不等同于平台客单价（实付合计 ÷ 支付订单合计）。")

    section("商家经营明细", "按实付金额降序 · 点击列头可排序 · 完整口径见 data/data_dictionary.md")
    detail = pd.DataFrame({
        "排名": tiered["paid_amount_rank"].astype(int),
        "商家": tiered["merchant_name"],
        "城市": tiered["city"].map(city),
        "品类": tiered["category"].map(category),
        "支付订单": tiered["paid_orders"].map(fmt_int),
        "总订单": tiered["total_orders"].map(fmt_int),
        "GMV（元）": tiered["gmv"].map(lambda value: f"{value:,.2f}"),
        "实付金额（元）": tiered["paid_amount"].map(lambda value: f"{value:,.2f}"),
        "客单价（元）": tiered["aov"].map(lambda value: "—" if _missing(value) else f"{value:,.2f}"),
        "取消率": tiered["cancel_rate"].map(fmt_pct),
        "退款率": tiered["refund_rate"].map(fmt_pct),
        "经营分层": tiered["performance_tier"],
    })
    st.dataframe(detail, hide_index=True, width="stretch", height=390)


# ---------------------------------------------------------------------------
# Page 4 · Delivery and fulfillment
# ---------------------------------------------------------------------------
def render_delivery(orders_scope: pd.DataFrame, tables: dict[str, pd.DataFrame]) -> None:
    section("履约核心指标", "履约样本 = 所选范围内有 delivery 记录的支付订单；超时 = 实际配送时长 > 承诺时长")
    delivered = prepare_delivery(orders_scope, tables["delivery"], tables["merchants"])
    if delivered.empty:
        st.warning("当前筛选范围没有配送记录。请调整侧栏日期、商家城市、品类或用户画像条件。")
        return
    k = delivery_overview(delivered)
    anomalies = flag_delivery_anomalies(delivered)
    kpi_grid([
        ("平均配送时长", f'{k["avg_actual_minutes"]:.1f} 分钟', f'承诺均值 {k["avg_promised_minutes"]:.1f} 分钟 · 样本 {k["deliveries"]:,} 单'),
        ("P90 配送时长", f'{k["p90_actual_minutes"]:.0f} 分钟', "90% 的配送订单实际时长不超过该值"),
        ("超时配送率", fmt_pct(k["late_rate"]), f'超时 {k["late_orders"]:,} 单 ÷ 履约 {k["deliveries"]:,} 单'),
        ("超时单平均延误", f'{k["avg_delay_minutes_when_late"]:.1f} 分钟', "仅统计实际 > 承诺的订单 · 实际 − 承诺"),
        ("异常关注订单", f'{len(anomalies):,} 单', "已退款 / 严重超时 / 明显超时 · 运营排查规则"),
    ])
    anomaly_counts = anomalies["anomaly_type"].value_counts()
    type_text = "、".join(f"{name} {count:,} 单" for name, count in anomaly_counts.items()) if not anomaly_counts.empty else "无"
    hourly = hourly_delivery(delivered)
    city_stats = city_delivery(delivered)
    merchant_stats = merchant_delivery(delivered)
    eligible = merchant_stats.loc[merchant_stats["deliveries"] >= 50]
    worst_city = city_stats.iloc[0]
    worst_merchant = eligible.sort_values(["late_rate_pct", "deliveries"], ascending=[False, False]).iloc[0] if not eligible.empty else None
    rush = hourly.loc[hourly["order_hour"].isin([17, 18, 19, 20])]
    rush_rate = rush["late_orders"].sum() / rush["deliveries"].sum() if len(rush) else np.nan
    peak_volume = hourly.loc[hourly["deliveries"].idxmax()]
    peak_late = hourly.loc[hourly["late_rate_pct"].idxmax()]
    rows = [
        f'时段：单量峰值在 {int(peak_volume["order_hour"]):02d}:00 时段（{int(peak_volume["deliveries"]):,} 单）；'
        f'超时率最高时段为 {int(peak_late["order_hour"]):02d}:00（{peak_late["late_rate_pct"]:.1f}%）；17–20 点合计超时率 {rush_rate:.1%}。',
        f'地区：超时率最高城市为 {city(worst_city["city"])}（{worst_city["late_rate_pct"]:.1f}% · {int(worst_city["deliveries"]):,} 单）；地区差异需结合距离、时段与商家结构进一步下钻。',
    ]
    if worst_merchant is not None:
        rows.append(
            f'商家：配送量 ≥50 单的商家中，超时率最高为 {worst_merchant["merchant_name"]} · {city(worst_merchant["city"])}'
            f'（{worst_merchant["late_rate_pct"]:.1f}% · {int(worst_merchant["deliveries"]):,} 单），建议优先核查出餐耗时与承诺时长设置。'
        )
    rows.append(f'异常清单共 {len(anomalies):,} 单：{type_text}。该清单是运营排查规则，不等于欺诈、责任认定或财务损失。')
    insight("履约解读", rows)

    section("分时段履约画像", "柱：配送单量（左轴） · 线：超时率（右轴） · 按订单下单小时归属")
    show_chart(charts.delivery_hourly_chart(hourly))
    note("超时率按每个下单小时内的“实际 > 承诺”订单数 ÷ 配送单量计算；柱线使用独立纵轴，仅用于同时观察单量与超时率。")

    st.markdown('<div style="height:6px"></div>', unsafe_allow_html=True)
    left, right = st.columns([0.88, 1.12], gap="large")
    with left:
        st.markdown('<div class="mini-title">地区履约差异 · 各城市超时率</div>', unsafe_allow_html=True)
        show_chart(charts.city_late_rate_chart(city_stats))
        note("按超时率降序；悬停查看配送量、超时单量、平均配送时长。")
    with right:
        st.markdown('<div class="mini-title">商家履约差异 · 高延误商家</div>', unsafe_allow_html=True)
        merchant_chart = charts.merchant_late_rate_chart(merchant_stats, min_deliveries=50, top_n=8)
        if merchant_chart is None:
            st.info("当前筛选下没有配送量 ≥50 单的商家，暂不排名以避免小样本误读。")
        else:
            show_chart(merchant_chart)
            note("仅统计所选范围内配送量 ≥50 单的商家，按超时率降序取前 8 家；配送量门槛用于降低小样本波动带来的误判。")

    section("异常订单关注清单", "规则命中后按跟进优先级、延误分钟、订单号排序")
    priority = anomalies["follow_up_priority"].value_counts()
    priority_text = " / ".join(f"{name}优先级 {count:,} 单" for name, count in priority.items()) if not priority.empty else "无命中"
    note(f"异常关注规则：已退款；或实际配送 ≥ 承诺 × 1.5；或超时且延误 ≥20 分钟。命中 {len(anomalies):,} 单（{priority_text}）。")
    if anomalies.empty:
        st.info("当前筛选范围没有命中异常关注规则的订单。")
    else:
        top_anomalies = anomalies.head(15).copy()
        anomaly_view = pd.DataFrame({
            "订单号": top_anomalies["order_id"],
            "下单日期": pd.to_datetime(top_anomalies["order_date"]).dt.strftime("%Y-%m-%d"),
            "小时": top_anomalies["order_hour"].map(lambda value: f"{int(value):02d}:00"),
            "商家": top_anomalies["merchant_name"],
            "城市": top_anomalies["city"].map(city),
            "承诺时长（分）": top_anomalies["promised_minutes"].map(lambda value: f"{value:.0f}"),
            "实际时长（分）": top_anomalies["actual_minutes"].map(lambda value: f"{value:.1f}"),
            "延误（分）": top_anomalies["delay_minutes"].map(lambda value: f"{value:+.1f}"),
            "异常类型": top_anomalies["anomaly_type"],
            "跟进优先级": top_anomalies["follow_up_priority"],
        })
        st.dataframe(anomaly_view, hide_index=True, width="stretch", height=380)
        note("仅展示优先级排序前 15 条；完整清单随 SQL「delivery_analysis.sql」的异常订单查询导出，可按需下钻到商家/时段。")


# ---------------------------------------------------------------------------
# Page 5 · Marketing campaigns and A/B experiment
# ---------------------------------------------------------------------------
def _fmt_ab_value(unit: str, value: float, digits: int = 2) -> str:
    return f"{value * 100:.{digits}f}%" if unit == "%" else f"{value:.{digits}f}"


def _ab_test_rows(tests: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, str]] = []
    for _, row in tests.iterrows():
        unit = str(row["unit"])
        scale = 100.0 if unit == "%" else 1.0
        treatment_mean = float(row["treatment_mean"]) * scale
        control_mean = float(row["control_mean"]) * scale
        difference = float(row["absolute_diff"]) * scale
        ci_low = float(row["ci_low"]) * scale
        ci_high = float(row["ci_high"]) * scale
        if unit == "%":
            treatment_text = f"{treatment_mean:.2f}%"
            control_text = f"{control_mean:.2f}%"
            diff_text = f"{difference:+.2f} pp"
            ci_text = f"[{ci_low:.2f}, {ci_high:.2f}] pp"
        elif unit == "元/单":
            treatment_text = f"{treatment_mean:.2f} 元/单"
            control_text = f"{control_mean:.2f} 元/单"
            diff_text = f"{difference:+.2f} 元/单"
            ci_text = f"[{ci_low:.2f}, {ci_high:.2f}] 元/单"
        elif unit == "元/人":
            treatment_text = f"{treatment_mean:.2f} 元/人"
            control_text = f"{control_mean:.2f} 元/人"
            diff_text = f"{difference:+.2f} 元/人"
            ci_text = f"[{ci_low:.2f}, {ci_high:.2f}] 元/人"
        else:
            treatment_text = f"{treatment_mean:.2f}"
            control_text = f"{control_mean:.2f}"
            diff_text = f"{difference:+.2f}"
            ci_text = f"[{ci_low:.2f}, {ci_high:.2f}]"
        p_value = float(row["p_value"])
        rows.append({
            "指标（口径）": str(row["metric_label"]),
            "实验组": treatment_text,
            "对照组": control_text,
            "差值（实验 − 对照）": diff_text,
            "95% 置信区间": ci_text,
            "p 值": "< 0.001" if p_value < 0.001 else f"{p_value:.3f}",
            "Holm 校正后显著": "是" if bool(row["significant_after_holm"]) else "否",
        })
    return pd.DataFrame(rows)


def _ab_overview_cards(overview: pd.DataFrame, tests: pd.DataFrame) -> list[tuple[str, str, str]]:
    groups = overview.set_index("group_name")
    treatment = groups.loc["treatment"]
    control = groups.loc["control"]
    indexed = tests.set_index("metric")

    def test(name: str) -> pd.Series:
        return indexed.loc[name]

    conversion_test = test("conversion_rate")
    paid_test = test("paid_amount_per_invited_user")
    aov_test = test("order_level_aov")
    profit_test = test("contribution_profit_per_invited_user")
    return [
        (
            "实验组 · 下单转化率",
            fmt_pct(treatment["conversion_rate"]),
            f'对照 {control["conversion_rate"]:.2%} · '
            f'{conversion_test["absolute_diff"] * 100:+.2f}pp · {fmt_p(conversion_test["p_value"])}',
        ),
        (
            "实验组 · 受邀用户人均实付",
            fmt_yuan(treatment["paid_per_invited_user"]),
            f'对照 {control["paid_per_invited_user"]:.2f} 元 · '
            f'{paid_test["absolute_diff"]:+.2f} 元 · {fmt_p(paid_test["p_value"])}',
        ),
        (
            "实验组 · 订单级客单价",
            fmt_yuan(treatment["aov"]),
            f'对照 {control["aov"]:.2f} 元 · '
            f'{aov_test["absolute_diff"]:+.2f} 元 · {fmt_p(aov_test["p_value"])}',
        ),
        (
            "实验组 · 受邀用户人均贡献利润",
            fmt_yuan(treatment["profit_per_invited_user"]),
            f'对照 {control["profit_per_invited_user"]:.2f} 元 · '
            f'{profit_test["absolute_diff"]:+.2f} 元 · {fmt_p(profit_test["p_value"])}',
        ),
    ]


def render_marketing(
    orders_scope: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    selected_campaign_ids: list[str] | None,
) -> None:
    campaigns = tables["marketing_campaigns"]
    summary = campaign_summary_scoped(orders_scope, campaigns, campaign_ids=selected_campaign_ids)
    k = campaign_period_kpis(orders_scope, summary)
    section("活动参与与补贴效率", "当前日期、商家与用户筛选下，带 activity 标记的支付订单；参与用户跨活动去重")
    kpi_grid([
        ("活动参与人数", fmt_int(k["participating_users"]), "所选范围内带活动标记订单的去重用户"),
        ("活动支付订单量", f'{fmt_int(k["paid_orders"])} 单', f'活动总订单 {k["total_orders"]:,} 单（含取消）'),
        ("活动实付金额", fmt_wan(k["paid_amount"]), "活动支付订单实付合计 · 退款前"),
        ("平台补贴成本", fmt_wan(k["platform_subsidy"]), "仅活动支付订单 · 优惠中平台承担部分"),
        ("活动订单 GMV / 平台补贴", "—" if _missing(k["gmv_per_subsidy"]) else f'{k["gmv_per_subsidy"]:.2f}×', "每 1 元平台补贴对应的活动订单 GMV · 非增量 ROI"),
    ])
    if summary.empty:
        st.info("当前没有活动信息。")
    elif k["paid_orders"] == 0:
        st.info("当前筛选范围没有支付活动订单；补贴与活动效率为空。下方随机实验使用全部分组受邀用户，仍可正常查看。")
    else:
        insight("活动解读", [
            f'活动实付金额 {k["paid_amount"] / 10_000:,.2f} 万元、平台补贴 {k["platform_subsidy"]:,.2f} 元，'
            f'活动订单 GMV / 平台补贴为 {k["gmv_per_subsidy"]:.2f}×；该倍数只说明“每元补贴对应多少活动订单原价”，不是增量收益或利润。',
            '活动参与用户按所选范围内带活动标记订单去重，同一用户参加多个活动只计一次；活动订单量则为订单口径。',
            '历史活动的活动前/中/后窗口是描述性对比，存在用户增长、节假日、目标人群差异与自然波动，不能当作因果增量。因果评估看下方随机实验。',
        ])
        st.markdown('<div style="height:6px"></div>', unsafe_allow_html=True)
        left, right = st.columns([1.12, 0.98], gap="large")
        with left:
            st.markdown('<div class="mini-title">活动参与人数与支付订单量</div>', unsafe_allow_html=True)
            show_chart(charts.campaign_volume_chart(summary))
            note("两指标单位不同，仅并排观察活动规模；参与人数为去重用户，支付订单量为订单计数。")
        with right:
            st.markdown('<div class="mini-title">活动订单 GMV / 平台补贴</div>', unsafe_allow_html=True)
            if (summary["platform_subsidy"] > 0).any():
                show_chart(charts.campaign_efficiency_chart(summary))
                note("仅展示平台补贴 >0 的活动；每 1 元平台补贴对应的活动订单 GMV 是描述性倍数，不是增量 ROI，更不是利润。")
            else:
                st.info("当前筛选下没有正平台补贴，无法计算活动订单 GMV / 平台补贴。")
        campaign_view = pd.DataFrame({
            "活动": summary["campaign_name"],
            "参与用户": summary["participating_users"].map(fmt_int),
            "总订单": summary["total_orders"].map(fmt_int),
            "支付订单": summary["paid_orders"].map(fmt_int),
            "GMV（元）": summary["gmv"].map(lambda value: f"{value:,.2f}"),
            "实付金额（元）": summary["paid_amount"].map(lambda value: f"{value:,.2f}"),
            "平台补贴（元）": summary["platform_subsidy"].map(lambda value: f"{value:,.2f}"),
            "客单价（元）": summary["aov"].map(lambda value: "—" if _missing(value) else f"{value:,.2f}"),
            "GMV / 补贴（倍）": summary["gmv_per_subsidy_yuan"].map(lambda value: "—" if _missing(value) else f"{value:.2f}"),
            "预算使用率": summary["budget_utilization"].map(fmt_pct),
        })
        st.dataframe(campaign_view, hide_index=True, width="stretch")
        note("预算使用率 = 当前筛选范围内该活动支付订单平台补贴 ÷ 活动总预算；活动期被日期筛选截断或叠加用户/商家筛选时，它不是完整活动的最终核销率。")

    st.markdown(
        '<div class="ab-banner"><div><span class="pill">独立随机对照实验 · ITT</span>'
        '<strong>初夏满减优惠券实验：EXP-2025-05</strong><small>全部分组受邀用户 · 不受页面筛选影响</small></div>'
        '<span class="hero-tag" style="border-color:#BBDDDC;background:#E8F6F4;color:#0B686D">合成实验 · 仅供方法演示</span></div>',
        unsafe_allow_html=True,
    )
    ab = analyze_experiment({
        "assignments": tables["experiment_assignments"],
        "orders": tables["orders"],
        "merchants": tables["merchants"],
        "users": tables["users"],
    })
    overview = ab["overview"]
    tests = ab["tests"]
    srm = ab["srm"]
    power = ab["power"]
    kpi_grid(_ab_overview_cards(overview, tests))
    note(
        f'实验组在实验期内每笔支付订单享折后满 20 元减 15%（单笔封顶 8 元）优惠，对照组无券；两组均为实验前 60 天有付费行为且在 2025-04-30 前注册的合格受邀用户，按历史价值与活跃度分层后 1:1 随机分配。'
        f'实验组 {srm["counts"]["treatment"]:,} 人 / 对照组 {srm["counts"]["control"]:,} 人，SRM 卡方检验 p = {srm["p_value"]:.3f}，未发现分组比例失衡。'
    )
    insight("分组与统计口径", [
        f'样本量：按控制组转化率 {power["control_conversion"]:.2%}、双侧 α=0.05、80% 功效估算，每组约需 {power["n_per_arm"]:,} 人；近似最小可检测效应 {power["approx_mde_percentage_points"]:.2f}pp，实际观测提升 {float(tests.set_index("metric").loc["conversion_rate", "absolute_diff"]) * 100:.2f}pp。',
        '效应口径：转化率 = 组内至少 1 笔支付订单的受邀用户 ÷ 全部受邀用户；全部实验指标按 ITT 保留随机分组时的所有受邀用户（含未下单者），避免只分析下单用户的幸存者偏差。',
        '检验方法：转化率用双侧双比例 z 检验；连续指标用 Welch t 检验；订单级客单价按用户聚类 delta 方法处理同一用户多订单的相关性；9 项指标同时做 Holm 多重比较校正（双侧 α=0.05）。',
        '贡献毛利（非财务会计利润、非净利）= 净实收 × 商家佣金率 − 平台补贴 − 实验补贴 − 支付订单 × 2.0 元单均可变服务成本 − 实付 × 0.6% 支付手续费；不含固定成本、税费与长期复购价值。',
    ])

    left, right = st.columns(2, gap="large")
    with left:
        st.markdown('<div class="mini-title">下单转化率：实验组 vs 对照组</div>', unsafe_allow_html=True)
        show_chart(charts.experiment_conversion_chart(overview))
    with right:
        st.markdown('<div class="mini-title">受邀用户人均贡献利润：实验组 vs 对照组</div>', unsafe_allow_html=True)
        show_chart(charts.experiment_profit_chart(overview))
    note("图中为组均值；置信区间、p 值与 Holm 校正结果见下表。转化率提升与利润下降都需同时看，不能仅凭 GMV 或转化率决定扩量。")

    test_view = _ab_test_rows(tests)
    st.dataframe(test_view, hide_index=True, width="stretch")
    note("p 值为原始双侧 p 值；“Holm 校正后显著”是对同时检验的 9 项指标控制族错误率后的判断。相对提升 = 差值 ÷ 对照组均值，本表重点展示绝对差值与 95% 置信区间。")

    indexed_tests = tests.set_index("metric")
    conv = indexed_tests.loc["conversion_rate"]
    paid = indexed_tests.loc["paid_amount_per_invited_user"]
    aov = indexed_tests.loc["order_level_aov"]
    profit = indexed_tests.loc["contribution_profit_per_invited_user"]
    groups = overview.set_index("group_name")
    treatment_default = str(profit["treatment_mean"])
    recommendation_title = "业务判断：不建议按当前补贴力度全量扩量"
    if not (bool(profit["significant_after_holm"]) and float(profit["absolute_diff"]) < 0):
        recommendation_title = "业务判断：需结合利润与置信区间谨慎评估是否扩量"
    st.markdown(
        '<div class="reco"><h4>' + html.escape(recommendation_title) + '</h4>'
        f'<p>实验组转化率提升 <b>{float(conv["absolute_diff"]) * 100:+.2f}pp</b>、受邀用户人均实付提升 <b>{float(paid["absolute_diff"]):+.2f} 元</b>，'
        f'GMV 与支付订单量也更高；但订单级客单价下降 <b>{float(aov["absolute_diff"]):+.2f} 元</b>，'
        f'受邀用户人均贡献利润下降 <b>{float(profit["absolute_diff"]):+.2f} 元</b>（对照组 {float(profit["control_mean"]):.2f} 元 → 实验组 {float(profit["treatment_mean"]):.2f} 元，Holm 校正后仍显著）。</p>'
        '<p>补贴带来的新增订单与实付，未覆盖优惠成本与随之增加的可变服务成本，当前力度下规模增长没有转化为贡献利润。建议先暂停全量扩量，'
        '用更低券面额、更高使用门槛或更精准的人群/时段做下一轮小流量随机实验，并持续追踪复购、留存与长期贡献；是否上线应由真实业务数据复验。</p>'
        '<p class="caution">本实验由固定随机种子合成生成：优惠券命名为“初夏满减”，以上结果仅演示随机分组、假设检验、置信区间与商业判断，不代表美团、滴滴或其他真实平台的真实结论。</p></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Application entrypoint
# ---------------------------------------------------------------------------
def main() -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    if not DEFAULT_DB_PATH.exists():
        st.error("未找到本地经营数据库 data/local_life.duckdb。")
        st.code("python scripts/run_pipeline.py", language="bash")
        st.stop()
    try:
        tables = _cached_database(str(DEFAULT_DB_PATH), DEFAULT_DB_PATH.stat().st_mtime_ns)
    except Exception as exc:  # surface the concrete loader error in the UI
        st.error(f"读取数据库失败：{exc}")
        st.info("请先运行 `python scripts/run_pipeline.py` 重建数据与数据库，然后刷新页面。")
        st.stop()

    filters = render_sidebar(tables)
    selected_users = filter_users(
        tables["users"],
        user_cities=[filters["user_city"]] if filters["user_city"] != "__ALL__" else None,
        age_groups=[filters["age_group"]] if filters["age_group"] != "__ALL__" else None,
        income_bands=[filters["income_band"]] if filters["income_band"] != "__ALL__" else None,
    )
    orders_scope = select_orders(
        tables,
        start_date=filters["start_date"],
        end_date=filters["end_date"],
        merchant_ids=filters["merchant_ids"] or None,
        merchant_cities=[filters["merchant_city"]] if filters["merchant_city"] != "__ALL__" else None,
        categories=[filters["merchant_category"]] if filters["merchant_category"] != "__ALL__" else None,
        user_ids=selected_users["user_id"].tolist(),
    )

    with st.sidebar:
        st.markdown('<div class="side-kicker">03 / ANALYTICS MODULE</div>', unsafe_allow_html=True)
        page = st.radio("分析模块", PAGE_OPTIONS, index=0, label_visibility="collapsed", key="navigation")
        st.caption("切换模块时保留当前筛选条件。")

    render_hero(page, filters, len(orders_scope))
    if page == "经营总览":
        render_overview(orders_scope)
    elif page == "用户分析":
        render_user(orders_scope, tables, filters, selected_users)
    elif page == "商家分析":
        render_merchant(orders_scope, tables)
    elif page == "履约分析":
        render_delivery(orders_scope, tables)
    else:
        render_marketing(orders_scope, tables, filters["campaign_ids"] or None)


main()
