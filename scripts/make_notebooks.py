"""Generate the five teaching-oriented analysis notebooks (deterministic source).

Run from the repository root:
    python scripts/make_notebooks.py
    python scripts/execute_notebooks.py
"""
from __future__ import annotations

from pathlib import Path

import nbformat as nbf

ROOT = Path(__file__).resolve().parents[1]
NB_DIR = ROOT / "notebooks"


def md(text: str):
    return nbf.v4.new_markdown_cell(text.strip())


def code(text: str):
    return nbf.v4.new_code_cell(text.strip())


SETUP = '''
from pathlib import Path
import sys
import json
import numpy as np
import pandas as pd
from IPython.display import display, Image

ROOT = Path.cwd().resolve()
if not (ROOT / "src").exists():
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
pd.set_option("display.max_columns", 30)
pd.set_option("display.width", 180)
print("Project root:", ROOT.name)
'''.strip()


def build_cleaning():
    cells = [
        md("""
# 01 数据清洗与质量检查

**分析目标**：在进入业务分析前，确认 7 张核心业务表和 2 张实验表的行数、主外键、状态口径、金额守恒、时间范围及可接受的空值，避免把合成数据伪造成真实数据，也避免“为了干净”误删高价值订单。

> 全部数据为 `synthetic data`，由固定种子 20250630 生成，只用于演示分析方法。
"""),
        code(SETUP),
        md("## 1. 读取原始数据与生成清单\n\n清单记录种子、日期范围、每表行数与 SHA-256，是复现实验的锚点。"),
        code('''
from scripts.clean_data import load_dataset, validate_dataset, clean_dataset

raw = load_dataset(ROOT / "data" / "raw")
manifest = json.loads((ROOT / "data" / "raw" / "_generation_manifest.json").read_text(encoding="utf-8"))
print({k: manifest[k] for k in ["seed", "period_start", "period_end"]})
display(pd.Series(manifest["row_counts"], name="rows").to_frame())
'''),
        md("## 2. 自动质量规则\n\n规则覆盖主键唯一、非空、枚举/范围、外键完整、明细小计守恒、订单实付守恒、已取消单无实付、配送仅对应支付订单、实验优惠规则和活动预算。"),
        code('''
quality = pd.DataFrame(validate_dataset(raw))
print("检查项:", len(quality), "| 结果:", quality["status"].value_counts().to_dict())
quality["table"] = quality["check"].str.split(":").str[0]
display(quality.groupby("table")["status"].value_counts().unstack(fill_value=0))
display(quality.head(12))
'''),
        md("## 3. 缺失值与重复值\n\n只允许业务上本来就不存在的字段为空（如取消单的 `cancel_reason` 以外、未归因活动的订单 `campaign_id`）。空值不能随意填 0，否则会把“未归因”误算成“活动订单”。"),
        code('''
null_counts = pd.concat({name: df.isna().sum() for name, df in raw.items()}, axis=1).fillna(0).astype(int)
display(null_counts.loc[null_counts.sum(axis=1) > 0])

duplicate_rows = pd.Series({name: int(df.duplicated().sum()) for name, df in raw.items()}, name="duplicates")
display(duplicate_rows.to_frame())
'''),
        md("## 4. 异常值：识别而不机械删除\n\n用 1.5×IQR 作为统计离群标记，检查订单原价/实付。高客单价可能是正常的商务宴请、多人订单；在数据质量规则已经验证金额字段非负、上限、守恒后，保留这些行。若真实生产中确认为录入错误，应先凭业务证据修正，而非直接删除。"),
        code('''
orders = raw["orders"]
rows = []
for col in ["original_amount", "paid_amount", "discount_amount"]:
    q1, q3 = orders[col].quantile([0.25, 0.75])
    upper = q3 + 1.5 * (q3 - q1)
    rows.append({
        "field": col, "q1": q1, "q3": q3, "upper_fence": upper,
        "iqr_outliers": int((orders[col] > upper).sum()),
        "negative_values": int((orders[col] < 0).sum()),
    })
outlier_check = pd.DataFrame(rows)
display(outlier_check.round(2))
print("保留统计离群订单：高额订单是合法消费，不删除。")
print("取消单｜实付唯一值：", orders.loc[orders.status == "cancelled", "paid_amount"].unique())
'''),
        md("## 5. 清洗动作与前后对账\n\n`clean_dataset` 只做字符串去首尾空格、统一空值 token、删除完全重复行，不改写金额、不填补状态、不删除离群值。"),
        code('''
cleaned = clean_dataset(raw)
reconciliation = pd.DataFrame({
    "rows_raw": {k: len(v) for k, v in raw.items()},
    "rows_cleaned": {k: len(v) for k, v in cleaned.items()},
})
reconciliation["changed"] = reconciliation["rows_raw"] - reconciliation["rows_cleaned"]
display(reconciliation)
assert int(reconciliation["changed"].sum()) == 0

processed = load_dataset(ROOT / "data" / "processed")
for name in ["users", "merchants", "products", "orders", "order_items", "delivery", "marketing_campaigns"]:
    assert len(processed[name]) == len(raw[name])
print("raw → cleaned → processed 行数一致；清洗结果为数据库和本项目的唯一分析输入。")
'''),
        md("""
## 结论与行动建议

- **质量结论**：质量规则全部通过；重复行、非法空值、金额不守恒均未发现。必需的未归因空值按业务含义保留。
- **业务行动**：分析时明确区分“未参与活动”和“活动值为空”；对高分位订单做单独业务复核而非自动剔除。
- **防错**：数据库保留干净的订单主表金额字段；需要订单商品维度时才 JOIN 明细，并且先把明细聚合到 `order_id`，避免金额扇出。
"""),
    ]
    return nbf.v4.new_notebook(cells=cells)


def build_business():
    cells = [
        md("""
# 02 平台整体经营分析

**分析目标**：从订单规模、GMV、实付、客单价、取消率和月度趋势评估 2025 H1 的经营状态，区分增长规模、收入质量与风险。

本 notebook 使用 **Pandas 独立计算**，并与 DuckDB 执行业务 SQL 的输出逐项对照。金额单位均为人民币元。
"""),
        code(SETUP),
        md("## 1. 指标口径\n\n- GMV = 支付订单（completed + refunded）的商品原价合计，优惠前、退款前。\n- 实付金额 = 支付订单 `paid_amount` 合计，已扣优惠、退款前。\n- AOV（客单价）= 实付金额 ÷ 支付订单量，**不是** GMV ÷ 订单量，也不是 ARPPU。\n- 取消率 = cancelled 订单 ÷ 总订单。支付订单包括后续退款的订单。"),
        code('''
from dashboard.data import load_database
from src.metrics.core import order_kpis

tables = load_database(ROOT / "data" / "local_life.duckdb")
orders = tables["orders"]
# These are analysis helpers, not stored columns: paid means completed + refunded.
orders = orders.assign(
    is_paid=orders["status"].isin(["completed", "refunded"]),
    gmv_amount=orders["original_amount"].where(orders["status"].isin(["completed", "refunded"]), 0.0),
)
assert len(orders) == len(tables["orders"].drop_duplicates("order_id"))
kpis = order_kpis(orders)
display(pd.Series(kpis, name="2025 H1").to_frame().T)
'''),
        md("## 2. 月度经营趋势\n\n按 `order_date` 的自然月聚合；月度 AOV 用当月实付 ÷ 当月支付单数，不取日客单价的简单平均。"),
        code('''
m = orders.assign(month=orders["order_date"].dt.to_period("M").astype(str))
monthly = (
    m.groupby("month", as_index=False)
    .agg(total_orders=("order_id", "size"), paid_orders=("is_paid", "sum"),
         gmv=("gmv_amount", "sum"), paid_amount=("paid_amount", "sum"), buyers=("user_id", "nunique"))
)
monthly = monthly.merge(
    m.groupby("month")["status"].apply(lambda s: (s == "cancelled").mean()).rename("cancel_rate").reset_index(),
    on="month",
)
monthly["aov"] = monthly["paid_amount"] / monthly["paid_orders"]
monthly["gmv_mom"] = monthly["gmv"].pct_change()
display(monthly.round(2))
'''),
        md("## 3. SQL × Pandas 交叉验证\n\nDuckDB 的结果由 `scripts/run_sql.py` 写入 CSV，这里不重新执行 SQL，而是逐指标与本次 Pandas 重算对比。"),
        code('''
sql_kpi = pd.read_csv(ROOT / "reports" / "sql_results" / "platform_kpi.csv").iloc[0]
checks = [
    ("total_orders", kpis["total_orders"]),
    ("paid_orders", kpis["paid_orders"]),
    ("gmv", kpis["gmv"]),
    ("paid_amount", kpis["paid_amount"]),
    ("aov", kpis["aov"]),
    ("cancel_rate", kpis["cancel_rate"]),
    ("active_merchants", kpis["active_merchants"]),
]
compare = pd.DataFrame(checks, columns=["metric", "pandas"])
compare["sql"] = [float(sql_kpi[c]) for c in compare["metric"]]
compare["abs_diff"] = (compare["pandas"] - compare["sql"]).abs()
display(compare)
print("说明：SQL 报表将比率/AOV 四舍五入到 2 或 4 位小数，比较使用该显示精度容差。")
np.testing.assert_allclose(compare["pandas"], compare["sql"], rtol=1e-3, atol=1e-4)
print("PASS：关键指标与 SQL 一致。")
'''),
        md("## 4. 趋势图与解读"),
        code('''
display(Image(filename=str(ROOT / "reports" / "figures" / "01_monthly_gmv_trend.png"), width=920))
'''),
        md("""
**关键发现**

- 观察期共 54,688 单，其中 51,528 单支付；GMV 337.20 万元，实付 307.22 万元，平均实付客单 59.62 元。补贴与优惠前 GMV 和实付之间差 29.98 万元，比较增长时不能混用两个口径。
- 月度 GMV 从 1 月 4.17 万元上升至 6 月 134.24 万元，用户规模和活跃显著爬坡，且随季节/节假日波动；这是描述性趋势，不能把增长全部归因于某个活动。
- 各月 AOV 在约 56.8～60.1 元之间较稳定，因此 H1 增长主要来自支付订单量（月 665→20,431），不是靠抬高客单价。6 月取消率 5.67%，低于 1 月 5.94%，但 5 月 5.90% 有小幅反弹，需要盯履约和供给。
- 商家平均实付 12,800.82 元是**活跃商家算术平均**；加权平台取消率 5.78% 与商家简单平均取消率 6.06% 的差异来自商家订单权重，汇报时不能替换口径。

**业务建议**

1. 复盘 4–6 月增长的留存质量，不只看 GMV；关注复购、退款率及履约超时是否随单量恶化。
2. 取消原因中用户主动取消与配送过慢合计约 64%，分别做取消前挽留和高峰运力调度试点。
3. 月度看板同时展示订单量、实付与取消率；GMV 作为规模指标，实付作为变现效率指标，ARPPU 用来和 AOV 区分。
"""),
    ]
    return nbf.v4.new_notebook(cells=cells)


def build_user():
    cells = [
        md("""
# 03 用户增长、留存与价值分层

**分析目标**：回答“新增用户是否活跃并复购”“老客贡献了多少”“哪些用户值得优先运营”。所有留存/RFM 只用支付订单（completed + refunded），取消单不代表消费。
"""),
        code(SETUP),
        md("## 1. 期间复购与整体贡献\n\n复购率 = 期间有 ≥2 笔支付订单的用户 ÷ 期间有 ≥1 笔支付订单的用户；分母是支付买家，不是全量注册用户。"),
        code('''
from dashboard.data import load_database
from src.metrics.core import repurchase_kpis, cohort_retention, rfm_scores, rfm_segment_summary

tables = load_database(ROOT / "data" / "local_life.duckdb")
users, orders = tables["users"], tables["orders"]
orders = orders.assign(is_paid=orders["status"].isin(["completed", "refunded"]))
rep = repurchase_kpis(orders)
display(pd.Series(rep, name="value").to_frame())
'''),
        md("## 2. 月度首购队列留存\n\n- 队列：用户观察期内**首次支付月份**，不按注册月。\n- `M+k`：队列中有 ≥1 笔支付订单的自然月；M0=100%。未观察月份留白，不视为 0。\n- 该指标是“当月是否活跃”的留存（rolling/any activity），不是连续月留存；高频复购下留存率可以回升。"),
        code('''
cohort = cohort_retention(orders)
cohort["cohort_month"] = cohort["cohort_month"].dt.strftime("%Y-%m")
pivot = cohort.pivot(index="cohort_month", columns="month_index", values="retention_rate")
display((pivot * 100).round(2))
m1 = cohort.loc[cohort.month_index == 1, ["cohort_month", "cohort_size", "retained_users", "retention_rate"]]
print("M1 可观察用户:", int((cohort.loc[cohort.month_index == 1, "retained_users"]).sum()), "| 加权 M1:", f"{m1.retained_users.sum()/m1.cohort_size.sum():.2%}")
'''),
        md("## 3. RFM 价值分层\n\nR=距观察日天数（越近越好）、F=支付次数、M=累计实付；每个维度按全量支付用户等频 NTILE(4) 记 1–4 分（4=更优）。总分 ≥10 高价值、≥8 潜力成长、≥6 稳定活跃，其余低活跃待唤醒。阈值是数据相对分位，换周期后要重算。"),
        code('''
scored = rfm_scores(users, orders, as_of="2025-06-30")
segments = rfm_segment_summary(scored)
view = segments.assign(
    user_share=lambda d: (d.user_share * 100).round(2),
    paid_amount_share=lambda d: (d.paid_amount_share * 100).round(2),
)
display(view[["value_segment", "users", "user_share", "paid_amount", "paid_amount_share", "avg_paid_orders", "avg_paid_amount"]].round(2))
assert len(scored) == rep["paying_users"] == 10102
print("各维度评分人数分布:", scored["r_score"].value_counts().sort_index().to_dict())
'''),
        md("## 4. 新增与月活趋势、渠道观察"),
        code('''
users = users.assign(signup_month=users["signup_date"].dt.to_period("M").astype(str))
monthly_new = users.groupby("signup_month", as_index=False)["user_id"].nunique().rename(columns={"user_id": "new_users"})
orders_month = orders.assign(month=orders["order_date"].dt.to_period("M").astype(str))
active = orders_month[orders_month.is_paid].groupby("month", as_index=False).agg(active_buyers=("user_id", "nunique"), paid_orders=("order_id", "nunique"))
display(monthly_new.merge(active, left_on="signup_month", right_on="month").drop(columns="month"))

by_channel = (
    orders.merge(users[["user_id", "acquisition_channel"]], on="user_id")
    .query("is_paid").groupby("acquisition_channel")
    .agg(buyers=("user_id", "nunique"), paid_orders=("order_id", "nunique"), paid_amount=("paid_amount", "sum"))
)
by_channel["avg_orders"] = by_channel["paid_orders"] / by_channel["buyers"]
display(by_channel.round(2))
'''),
        code('''
display(Image(filename=str(ROOT / "reports" / "figures" / "02_cohort_retention.png"), width=820))
display(Image(filename=str(ROOT / "reports" / "figures" / "03_rfm_value_segments.png"), width=900))
'''),
        md("""
**关键发现与业务建议**

- 支付买家 10,102 人，其中 8,273 人复购，复购率 81.89%，复购买家贡献实付约 96.5%。这是为演示用户增长而设计的**合成高频消费**，不能当作真实行业基准。
- 首购月队列的 M1 在 77%～85% 左右，月度活跃留存整体较稳定；模拟数据中用户消费频率高，后续月份可回升。看热力图时不能误读成连续留存，也不能直接外推到真实平台。
- 高价值用户占 26.47%，贡献实付 54.15%；稳定活跃用户占 25.35%，贡献 14.47%。运营资源应优先保护高价值用户的体验和复购，对潜力成长用户做升级引导，对低活跃用户用可控成本唤醒。
- 新注册由 1 月 822 增至 6 月 3,300，但新客支付占比由 100% 降至 34.98%，增长逐渐依赖老客。渠道间复购差异是观察性相关，不能解释为渠道的因果效果；需要像 A/B 实验那样随机化验证。

**行动**：按价值分层设置不同权益；高价值人群监控配送超时与异常订单；对低活跃人群仅做低补贴测试，不以全量发券换短期复购。
"""),
    ]
    return nbf.v4.new_notebook(cells=cells)


def build_delivery():
    cells = [
        md("""
# 04 订单履约与异常诊断

**分析目标**：定位配送超时的高发时段、城市、商家与异常订单，区分“平均时长”与“超时率”两种口径，输出可执行的运力与体验改进建议。
"""),
        code(SETUP),
        md("## 1. 指标定义与数据粒度\n\n配送表每笔支付订单一行。超时 = `actual_minutes > promised_minutes`（严格大于）；平均配送时长是实际分钟均值，超时率分子是超时订单数、分母是支付配送单量。异常清单是运营排查规则，不等于欺诈或经核实的损失。"),
        code('''
from dashboard.data import load_database
from src.metrics.core import delivery_kpis

tables = load_database(ROOT / "data" / "local_life.duckdb")
d = tables["delivery"].merge(
    tables["orders"][["order_id", "merchant_id", "order_date", "order_time", "status"]],
    on="order_id", how="left", validate="one_to_one",
).merge(tables["merchants"][["merchant_id", "merchant_name", "city", "category"]], on="merchant_id", how="left")
d["is_late"] = d["actual_minutes"] > d["promised_minutes"]
d["delay"] = (d["actual_minutes"] - d["promised_minutes"]).clip(lower=0)
d["hour"] = d["order_time"].dt.hour
kpi = delivery_kpis(d)
display(pd.Series(kpi, name="2025 H1").to_frame())
assert len(d) == int(tables["orders"]["status"].ne("cancelled").sum())
'''),
        md("## 2. 时段与地区履约差异\n\n按**下单小时**聚合，不能把每个订单的实际时长平均值当成超时率。"),
        code('''
hourly = d.groupby("hour").agg(deliveries=("order_id", "size"), avg_actual=("actual_minutes", "mean"), late_orders=("is_late", "sum"), late_rate=("is_late", "mean"))
display(hourly.round(3))
city = d.groupby("city").agg(deliveries=("order_id", "size"), avg_actual=("actual_minutes", "mean"), late_orders=("is_late", "sum"), late_rate=("is_late", "mean")).sort_values("late_rate", ascending=False)
display(city.round(3))
'''),
        md("## 3. 商家与异常订单\n\n商家超时率只对配送量 ≥50 的商家排名，防止小样本偶发延误被放大。"),
        code('''
merchant = d.groupby(["merchant_id", "merchant_name", "city"]).agg(deliveries=("order_id", "size"), avg_actual=("actual_minutes", "mean"), late_orders=("is_late", "sum"), late_rate=("is_late", "mean")).reset_index()
top_late = merchant[merchant.deliveries >= 50].sort_values(["late_rate", "late_orders"], ascending=False).head(10)
display(top_late.round(3))

d["is_refunded"] = d["status"] == "refunded"
d["is_severe_late"] = (d["actual_minutes"] - d["promised_minutes"]) >= 15
anomaly = pd.DataFrame({
    "rule": ["已退款", "退款且超时", "严重超时≥15分钟"],
    "orders": [int(d.is_refunded.sum()), int((d.is_refunded & d.is_late).sum()), int(d.is_severe_late.sum())],
})
anomaly["share_of_deliveries"] = anomaly["orders"] / len(d)
display(anomaly.round(5))
print("去重异常关注订单（SQL 规则并集）:", pd.read_csv(ROOT / "reports" / "sql_results" / "delivery_anomaly_summary.csv").to_dict("records"))
'''),
        md("## 4. 履约画像"),
        code('''
display(Image(filename=str(ROOT / "reports" / "figures" / "05_fulfillment_hourly.png"), width=920))
'''),
        md("""
**关键发现与业务建议**

- 51,528 笔配送平均 33.68 分钟，P90 为 43 分钟，整体超时率 22.92%，超时订单平均晚到 4.2 分钟。平均时长正常并不代表没有体验风险，应并列监控超时率。
- 11–13 点与 17–20 点是订单高峰，其中 17 点超时率最高约 24.44%，17–20 点订单加权超时率约 23.9%。建议按小时提前排班，在高峰前扩容骑手/预约出餐；不要用全天平均替代峰值诊断。
- 城市层面南京约 27.9%、西安约 26.0% 较高；但城市差异可能混合品类、商家、距离和订单结构，应该下钻到商家与时段再实验验证运力策略。
- 商家小样本排行仅作排查线索：如个别商家超时率明显高于平台均值，先检查出餐耗时、承诺时长设置与配送距离，而非直接处罚或下因果结论。退款单超时率约 39.6% 仅说明退款与履约差相关，不能认定超时导致退款。
- 规则去重后的异常关注订单约 621 单（含已退款、退款且超时、严重超时），建议进入人工复核队列，核实后分类处理并改进承诺时长模型。
"""),
    ]
    return nbf.v4.new_notebook(cells=cells)


def build_ab():
    cells = [
        md("""
# 05 A/B 实验：营销补贴的统计与商业判断

**研究问题**：在已有支付用户中，额外的“折后满 20 元减 15%，单笔封顶 8 元”优惠能否提升下单转化与经营价值？我们同时看转化、客单、GMV、补贴成本与贡献利润，避免只凭 GMV 或 p 值决策。

> 这是合成随机实验，结果只演示统计方法和商业判断，不代表任何真实企业的结论。
"""),
        code(SETUP),
        md("""
## 1. 实验设计

- **对象**：2025-04-30 前注册，且 2025-03-13 至 2025-05-11 有 ≥1 笔支付订单的用户，共 4,976；随机化单位为用户。
- **时间**：2025-05-12 至 2025-06-08。实验组每笔支付订单折后满 20 元享 15% 优惠、单笔封顶 8 元；对照组发券前无实验券。按城市分层 1:1 随机分配，并检查历史付费与注册时长平衡。
- **主指标**：下单转化率 = 至少 1 笔支付订单的受邀用户 ÷ 该组全部受邀用户（ITT）。
- **护栏/成本**：受邀用户人均贡献利润（主业务判断）、订单级客单价、实付、补贴成本。
- **检验**：转化率用双侧两比例 z 检验；连续指标用 Welch t；订单级客单价用用户聚类 delta 方法处理同一用户多笔订单；9 项指标做 Holm 多重比较校正，双侧 α=0.05。
"""),
        code('''
from src.analysis.ab_test import analyze_experiment

res = analyze_experiment()
overview = res["overview"].copy()
display(overview[["group_name", "invited_users", "converted_users", "paid_orders", "gmv", "paid_amount", "experiment_subsidy", "contribution_profit", "conversion_rate", "aov", "profit_per_invited_user"]].round(3))
print("SRM:", res["srm"])
print("Power:", res["power"])
'''),
        md("## 2. 随机化与平衡性检查\n\n先看样本比例是否异常（SRM），再检查随机化前特征是否平衡；统计显著不等于业务显著，但随机化质量是因果解释的前提。"),
        code('''
display(res["balance"].round(4))
print("实验组/对照组人数:", res["srm"]["counts"])
'''),
        md("## 3. 统计检验、置信区间与多重比较\n\n表中展示处理组、对照组、差值（处理−对照）、95% 置信区间、原始 p 值和 Holm 校正后 p 值。比例类差值单位为百分点 pp。"),
        code('''
cols = ["metric_label", "metric", "unit", "treatment_mean", "control_mean", "absolute_diff", "ci_low", "ci_high", "p_value", "p_value_holm", "significant_after_holm"]
tests = res["tests"][cols].copy()
num = tests.select_dtypes(include="number").columns
tests[num] = tests[num].round(6)
display(tests)
print("显著指标（Holm 校正后）:", tests.loc[tests.significant_after_holm, "metric"].tolist())
'''),
        md("## 4. 图表与业务判断"),
        code('''
display(Image(filename=str(ROOT / "reports" / "figures" / "07_ab_experiment_effect.png"), width=920))
'''),
        md("""
### 读结果

- 实验组转化率 85.13%，对照组 79.25%，差值 **+5.88 pp**，95% CI 约 [3.76, 8.00] pp，Holm 校正后仍显著；实验组支付订单也更多（每受邀用户 +0.44 单）。
- 但受邀用户人均贡献利润从 **15.82 元降至 1.75 元**，差值约 **−14.07 元**，95% CI 约 [−14.81, −13.33]，Holm 校正后显著。补贴带动的新增订单没有覆盖优惠和单均 2 元可变服务成本。
- 转化用户的人均实付 143.90 vs 142.67，差值 +1.23 元但 p≈0.716，不能证明提高；而**订单级客单价**从 61.56 降至 53.79（−7.77 元，约 −12.6%），Holm 后显著。受补贴订单以小额度为主，GMV 增长主要靠频次而不是更高客单。
- 转化提升、GMV 提升都是真的，但利润恶化也是真的。贡献利润按“净实收×商家佣金率 − 平台/实验补贴 − 实付×0.6% 支付手续费 − 支付订单×2 元可变服务成本”计算，**不是**财务会计利润，且未计入长期复购和品牌价值。

### 业务建议

1. **不建议按当前补贴力度全量扩量**：显著损失每名受邀用户约 14 元贡献利润，GMV 增量不是业务价值。
2. 做下一轮小流量实验：降低券面额、提高使用门槛、按历史价值/活跃度定向、限定时段或品类，以“每元补贴带来的增量贡献利润”为主指标。
3. 同步监控退款率、履约超时、复购与留存，评估长期收益；若长期 LTV 足以覆盖短期亏损，需要更长时间真实数据证明，不能编造。
4. 本实验 80% power 下约可检测 3.22 pp 的转化差异；每组约需 2,500 人。转化提升很大，统计功效不是这次得到显著结果的主要来源。结论为统计显著且业务上不划算；合成实验只用于演练。
"""),
    ]
    return nbf.v4.new_notebook(cells=cells)


def main():
    NB_DIR.mkdir(exist_ok=True)
    notebooks = {
        "01_data_cleaning.ipynb": build_cleaning(),
        "02_business_analysis.ipynb": build_business(),
        "03_user_analysis.ipynb": build_user(),
        "04_delivery_analysis.ipynb": build_delivery(),
        "05_ab_testing.ipynb": build_ab(),
    }
    for filename, notebook in notebooks.items():
        notebook["metadata"] = {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.13"},
        }
        nbf.write(notebook, NB_DIR / filename)
        print("wrote", filename, f"({len(notebook.cells)} cells)")


if __name__ == "__main__":
    main()
