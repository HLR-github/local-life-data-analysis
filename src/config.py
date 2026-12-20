"""Project-wide paths and business definitions.

All timestamps are local synthetic operating time (Asia/Shanghai); no timezone
conversion is applied. The dataset is 100% synthetic and is not company data.
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
DB_PATH = DATA_DIR / "local_life.duckdb"
SQL_DIR = ROOT / "sql"
REPORTS_DIR = ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
TABLES_DIR = REPORTS_DIR / "tables"
SQL_RESULTS_DIR = REPORTS_DIR / "sql_results"
NOTEBOOKS_DIR = ROOT / "notebooks"

# ---------------------------------------------------------------------------
# Simulation design
# ---------------------------------------------------------------------------
SEED = 20250630
N_USERS = 12_000
N_MERCHANTS = 240
PRODUCTS_PER_MERCHANT = 5
N_RIDERS = 480

START_DATE = date(2025, 1, 1)
END_DATE = date(2025, 6, 30)
AS_OF_DATE = date(2025, 6, 30)

EXPERIMENT_ID = "EXP-2025-05"
EXPERIMENT_START = datetime(2025, 5, 12, 0, 0, 0)
EXPERIMENT_END = datetime(2025, 6, 8, 23, 59, 59)
ASSIGNMENT_DATE = datetime(2025, 5, 12, 0, 0, 0)
ELIGIBILITY_LOOKBACK_START = date(2025, 3, 13)  # 60-day active-buyer window
ELIGIBILITY_SIGNUP_CUTOFF = date(2025, 4, 30)

EXPERIMENT = {
    "experiment_id": EXPERIMENT_ID,
    "experiment_name": "初夏满减优惠券随机对照实验（合成）",
    "start_time": "2025-05-12 00:00:00",
    "end_time": "2025-06-08 23:59:59",
    "assignment_unit": "user_id（按城市分层，1:1）",
    "treatment_rule": "实验期内每笔支付订单：折后满20元享15%优惠，单笔封顶8元",
    "control_rule": "维持原价，不享受实验优惠券",
    "primary_metric": "实验期支付转化率（至少1笔支付订单的受邀用户占比）",
    "eligibility_rule": "2025-04-30 前注册，且 2025-03-13 至 2025-05-11 至少1笔支付订单",
    "notes": "合成数据随机对照实验，仅用于演示统计与业务判断方法，不代表任何真实平台。",
}

# A/B experiment offer parameters used by both the generator and metric layer.
EXPERIMENT_DISCOUNT_RATE = 0.15
EXPERIMENT_MAX_DISCOUNT = 8.0
EXPERIMENT_MIN_SPEND = 20.0
EXPERIMENT_ORDER_PROBABILITY_LIFT = 1.25  # simulated causal lift for treated group
EXPERIMENT_UNIT_SERVICE_COST = 2.0  # assumed variable service cost per paid order (CNY)
EXPERIMENT_PAYMENT_FEE_RATE = 0.006  # assumed payment fee rate on paid amount

# ---------------------------------------------------------------------------
# Metric definitions (single source of truth for documentation)
# ---------------------------------------------------------------------------
PAID_STATUSES = ("completed", "refunded")
ASSUMPTIONS = {
    "gmv": "支付订单（completed + refunded）的商品原价金额之和，优惠前、退款前；取消订单不计入。",
    "paid_amount": "支付订单的实付金额之和（原价 - 商家优惠 - 平台补贴 - 实验补贴），退款前。",
    "net_paid_amount": "实付金额 - 退款金额；退款订单净实收为 0。",
    "aov": "实付金额（退款前） / 支付订单量。",
    "cancel_rate": "cancelled 订单量 / 全部创建订单量；退款订单不计入取消率。",
    "refund_rate": "refunded 支付订单量 / 支付订单量。",
    "active_buyer": "所选范围内至少有一笔支付订单的去重用户。",
    "period_repurchase_rate": "所选范围内至少2笔支付订单的用户 / 至少1笔支付订单的用户。",
    "new_user_purchase_retention": "按首笔支付订单所在月分组；M+k 留存 = 首购月后第 k 个自然月内再次有支付订单的 cohort 用户 / cohort 用户数。",
    "fulfillment_late": "actual_minutes > promised_minutes；仅统计有配送记录的支付订单。",
    "severe_late": "actual_minutes - promised_minutes >= 15 分钟。",
    "variable_service_cost": f"每笔支付订单 {EXPERIMENT_UNIT_SERVICE_COST:.2f} 元（分析假设，不是原始数据字段）。",
    "payment_fee": f"按实付金额（退款前）的 {EXPERIMENT_PAYMENT_FEE_RATE:.1%} 计（分析假设）。",
    "contribution_profit": "商家佣金收入（commission_rate × 净实收）- 平台补贴 - 实验补贴 - 单笔可变服务成本 - 支付手续费。",
}

# Display labels (data uses stable English codes; reports/UI use Chinese).
CITY_LABELS = {
    "Shanghai": "上海",
    "Beijing": "北京",
    "Hangzhou": "杭州",
    "Chengdu": "成都",
    "Wuhan": "武汉",
    "Nanjing": "南京",
    "Xian": "西安",
    "Shenzhen": "深圳",
}
CATEGORY_LABELS = {
    "fast_food": "快餐简餐",
    "casual_dining": "中式正餐",
    "drinks_dessert": "饮品甜点",
    "snacks_late_night": "小吃夜宵",
    "bakery": "面包烘焙",
    "fresh_fruit": "生鲜水果",
}
AGE_GROUP_LABELS = {
    "18-24": "18–24岁",
    "25-30": "25–30岁",
    "31-40": "31–40岁",
    "41-50": "41–50岁",
    "51+": "51岁以上",
}
INCOME_LABELS = {"low": "偏低", "medium": "中等", "high": "偏高"}
CHANNEL_LABELS = {
    "organic": "自然注册",
    "referral": "好友推荐",
    "search_ads": "搜索广告",
    "social_ads": "社交媒体",
}
STATUS_LABELS = {"completed": "已完成", "cancelled": "已取消", "refunded": "已退款"}
GROUP_LABELS = {"treatment": "实验组", "control": "对照组"}
CANCEL_REASON_LABELS = {
    "user_change_mind": "用户临时取消",
    "delivery_too_slow": "预计配送过久",
    "merchant_sold_out": "商家售罄/拒单",
    "payment_timeout": "支付超时",
    "other": "其他原因",
}
SEGMENT_LABELS = {
    "all_users": "全部用户",
    "new_users": "新用户",
    "repeat_users": "老用户",
}
CAMPAIGN_TYPE_LABELS = {
    "seasonal": "季节大促",
    "new_user_acquisition": "新客拉新",
    "retention": "老客召回",
}

# Convenience list for dashboard filters.
CITIES = list(CITY_LABELS)
CATEGORIES = list(CATEGORY_LABELS)
