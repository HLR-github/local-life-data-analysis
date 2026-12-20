"""Generate a reproducible, synthetic local-life platform dataset.

Run from any directory:
    python scripts/generate_data.py

The generator runs a lightweight agent simulation rather than drawing every
column independently. Users have signup dates and latent activity; merchants
have city, category, quality, rating and popularity; basket choice depends on
merchant, category, daypart and user income band; cancellations, delivery
delays and refunds share merchant/user latent risks; historical campaigns
target specific segments; and the A/B experiment randomises eligible users by
city and applies a treatment probability lift during the experiment window.

All outputs are SYNTHETIC. A fixed seed controls every stochastic step.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import (  # noqa: E402
    ASSIGNMENT_DATE,
    CITIES,
    ELIGIBILITY_LOOKBACK_START,
    ELIGIBILITY_SIGNUP_CUTOFF,
    END_DATE,
    EXPERIMENT,
    EXPERIMENT_DISCOUNT_RATE,
    EXPERIMENT_END,
    EXPERIMENT_ID,
    EXPERIMENT_MAX_DISCOUNT,
    EXPERIMENT_MIN_SPEND,
    EXPERIMENT_ORDER_PROBABILITY_LIFT,
    EXPERIMENT_START,
    N_MERCHANTS,
    N_RIDERS,
    N_USERS,
    PRODUCTS_PER_MERCHANT,
    RAW_DIR,
    SEED,
    START_DATE,
)

# ---------------------------------------------------------------------------
# Business construction tables
# ---------------------------------------------------------------------------
CITY_WEIGHTS = np.array([0.22, 0.20, 0.125, 0.115, 0.10, 0.085, 0.07, 0.085])
CITY_MERCHANT_COUNTS = [53, 48, 30, 28, 24, 20, 17, 20]  # sums to 240

DISTRICTS = {
    "Shanghai": ["静安商圈", "徐汇商圈", "浦东商圈", "杨浦大学城"],
    "Beijing": ["朝阳商圈", "海淀商圈", "西城商圈", "丰台商圈"],
    "Hangzhou": ["武林商圈", "滨江商圈", "西湖商圈", "下沙大学城"],
    "Chengdu": ["春熙路商圈", "高新区商圈", "金牛商圈", "温江大学城"],
    "Wuhan": ["江汉路商圈", "光谷商圈", "武昌商圈", "洪山大学城"],
    "Nanjing": ["新街口商圈", "河西商圈", "江宁商圈", "仙林大学城"],
    "Xian": ["钟楼商圈", "高新商圈", "曲江商圈", "长安大学城"],
    "Shenzhen": ["福田商圈", "南山商圈", "罗湖商圈", "龙岗商圈"],
}

AGE_GROUPS = ["18-24", "25-30", "31-40", "41-50", "51+"]
AGE_PROBS = np.array([0.27, 0.31, 0.23, 0.12, 0.07])
INCOME_BANDS = ["low", "medium", "high"]
INCOME_BY_AGE = {
    "18-24": [0.38, 0.50, 0.12],
    "25-30": [0.20, 0.55, 0.25],
    "31-40": [0.15, 0.50, 0.35],
    "41-50": [0.22, 0.52, 0.26],
    "51+": [0.32, 0.52, 0.16],
}
CHANNELS = ["organic", "referral", "search_ads", "social_ads"]
CHANNEL_BY_AGE = {
    "18-24": [0.28, 0.22, 0.22, 0.28],
    "25-30": [0.36, 0.22, 0.28, 0.14],
    "31-40": [0.45, 0.20, 0.25, 0.10],
    "41-50": [0.52, 0.20, 0.20, 0.08],
    "51+": [0.58, 0.18, 0.18, 0.06],
}
CHANNEL_ACTIVITY_EFFECT = {"organic": 0.0, "referral": 0.13, "search_ads": -0.09, "social_ads": 0.04}
AGE_ACTIVITY_EFFECT = {"18-24": 0.07, "25-30": 0.05, "31-40": 0.0, "41-50": -0.08, "51+": -0.20}
INCOME_ACTIVITY_EFFECT = {"low": -0.12, "medium": 0.0, "high": 0.12}

CATEGORIES = ["fast_food", "casual_dining", "drinks_dessert", "snacks_late_night", "bakery", "fresh_fruit"]
CATEGORY_PROBS = np.array([0.22, 0.20, 0.18, 0.14, 0.13, 0.13])
CATEGORY_BASE_PRICE = {
    "fast_food": 27.0,
    "casual_dining": 46.0,
    "drinks_dessert": 20.0,
    "snacks_late_night": 25.0,
    "bakery": 20.0,
    "fresh_fruit": 32.0,
}
CATEGORY_COMMISSION = {
    "fast_food": 0.17,
    "casual_dining": 0.18,
    "drinks_dessert": 0.20,
    "snacks_late_night": 0.19,
    "bakery": 0.18,
    "fresh_fruit": 0.14,
}
PRODUCT_TEMPLATES = {
    "fast_food": [("招牌牛肉饭", 29), ("香辣鸡腿饭", 26), ("番茄鸡蛋面", 22), ("时蔬菌菇饭", 19), ("酸汤肥牛面", 31)],
    "casual_dining": [("农家小炒肉", 38), ("酸菜鱼", 58), ("宫保鸡丁", 32), ("干锅花菜", 28), ("番茄牛腩", 48)],
    "drinks_dessert": [("生椰拿铁", 22), ("杨枝甘露", 24), ("手打柠檬茶", 16), ("芋泥波波奶茶", 20), ("鲜榨橙汁", 18)],
    "snacks_late_night": [("香辣烤串", 24), ("炸鸡小食", 28), ("麻辣烫", 30), ("关东煮", 22), ("烤冷面", 16)],
    "bakery": [("原味可颂", 16), ("海盐面包", 14), ("巴斯克蛋糕", 28), ("肉松小贝", 18), ("全麦吐司", 20)],
    "fresh_fruit": [("时令水果盒", 32), ("阳光玫瑰葡萄", 38), ("蓝莓盒", 30), ("鲜切西瓜", 22), ("混合坚果", 28)],
}
NAME_ADJECTIVES = ["巷口", "青禾", "小满", "南山", "拾光", "一勺", "朝夕", "邻里", "禾木", "暖禾", "云朵", "木槿", "山茶", "麦田", "鹿鸣"]
NAME_NOUNS = {
    "fast_food": ["便当", "小厨", "饭堂"],
    "casual_dining": ["小馆", "菜馆", "家宴"],
    "drinks_dessert": ["茶铺", "甜铺", "饮社"],
    "snacks_late_night": ["夜宵", "小吃铺", "串场"],
    "bakery": ["面包房", "烘焙所", "麦坊"],
    "fresh_fruit": ["果铺", "鲜果", "果园"],
}

# Age-group x category affinity. Rows follow AGE_GROUPS; columns follow CATEGORIES.
AGE_CATEGORY_AFFINITY = np.array(
    [
        [1.20, 0.75, 1.35, 1.25, 0.95, 0.70],
        [1.15, 1.05, 1.10, 0.95, 1.10, 0.95],
        [1.00, 1.25, 0.80, 0.80, 1.00, 1.20],
        [0.90, 1.35, 0.65, 0.70, 0.95, 1.30],
        [0.85, 1.40, 0.55, 0.60, 0.90, 1.30],
    ]
)
# Daypart x category multipliers. Rows: breakfast/morning, lunch, afternoon, dinner, late night.
DAYPART_CATEGORY_FACTORS = np.array(
    [
        [0.95, 0.45, 0.85, 0.45, 1.50, 0.60],
        [1.35, 1.10, 0.80, 0.70, 0.70, 0.85],
        [0.70, 0.65, 1.50, 1.00, 0.85, 1.05],
        [0.95, 1.40, 0.60, 1.10, 0.60, 0.80],
        [1.00, 0.75, 1.15, 1.60, 0.55, 0.55],
    ]
)
HOURS = np.array([8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23])
HOUR_WEIGHTS = np.array([1, 2, 4, 12, 18, 7, 6, 6, 5, 12, 17, 9, 6, 5, 3, 1], dtype=float)
HOUR_WEIGHTS = HOUR_WEIGHTS / HOUR_WEIGHTS.sum()
HOUR_DAYPART = {8: 0, 9: 0, 10: 0, 11: 1, 12: 1, 13: 1, 14: 2, 15: 2, 16: 2,
                17: 3, 18: 3, 19: 3, 20: 3, 21: 4, 22: 4, 23: 4}

WEEKDAY_FACTORS = np.array([0.94, 0.91, 0.96, 1.00, 1.10, 1.20, 1.13])  # Mon..Sun
MONTH_FACTORS = {1: 0.94, 2: 0.88, 3: 0.98, 4: 1.02, 5: 1.05, 6: 1.08}
BASE_DAILY_ORDER_PROB = 0.052

# Historical campaigns. No campaign overlaps the experiment window.
CAMPAIGNS = [
    {
        "campaign_id": "C001", "campaign_name": "开年焕新周", "campaign_type": "seasonal",
        "target_segment": "all_users", "start_time": "2025-01-08 00:00:00", "end_time": "2025-01-21 23:59:59",
        "discount_type": "percentage", "discount_value": 0.10, "min_spend": 25.0, "max_discount": 5.0,
        "budget_amount": 30000.0, "channel": "in_app_banner", "order_probability_lift": 1.06,
    },
    {
        "campaign_id": "C002", "campaign_name": "新客首单礼", "campaign_type": "new_user_acquisition",
        "target_segment": "new_users", "start_time": "2025-03-03 00:00:00", "end_time": "2025-03-16 23:59:59",
        "discount_type": "fixed", "discount_value": 6.0, "min_spend": 22.0, "max_discount": 6.0,
        "budget_amount": 30000.0, "channel": "push", "order_probability_lift": 1.10,
    },
    {
        "campaign_id": "C003", "campaign_name": "老友回馈周", "campaign_type": "retention",
        "target_segment": "repeat_users", "start_time": "2025-04-07 00:00:00", "end_time": "2025-04-20 23:59:59",
        "discount_type": "percentage", "discount_value": 0.12, "min_spend": 30.0, "max_discount": 6.0,
        "budget_amount": 35000.0, "channel": "push", "order_probability_lift": 1.10,
    },
    {
        "campaign_id": "C004", "campaign_name": "初夏新客礼", "campaign_type": "new_user_acquisition",
        "target_segment": "new_users", "start_time": "2025-06-12 00:00:00", "end_time": "2025-06-25 23:59:59",
        "discount_type": "fixed", "discount_value": 5.0, "min_spend": 25.0, "max_discount": 5.0,
        "budget_amount": 25000.0, "channel": "social_ads", "order_probability_lift": 1.10,
    },
]


def _r2(x: float | np.floating) -> float:
    return round(float(x), 2)


def _campaign_discount(original: float, c: dict) -> float:
    if original < c["min_spend"]:
        return 0.0
    if c["discount_type"] == "fixed":
        return float(min(c["discount_value"], c["max_discount"], original))
    return _r2(min(original * c["discount_value"], c["max_discount"]))


def _merchant_discount(original: float) -> float:
    """Store-level full-reduction offer: 30->3, 60->6, 90->9 (capped at 9)."""
    if original >= 90:
        return 9.0
    if original >= 60:
        return 6.0
    if original >= 30:
        return 3.0
    return 0.0


def build_users(rng: np.random.Generator) -> tuple[pd.DataFrame, dict[str, np.ndarray]]:
    n = N_USERS
    n_days = (END_DATE - START_DATE).days + 1
    offsets = np.arange(n_days)
    day_weights = 0.35 + 1.65 * (offsets / (n_days - 1)) ** 1.15
    weekend_boost = np.array([1.08 if (START_DATE + timedelta(days=int(i))).weekday() >= 5 else 1.0 for i in offsets])
    day_weights = day_weights * weekend_boost
    signup_offsets = rng.choice(offsets, size=n, p=day_weights / day_weights.sum())
    signup_dates = np.array([START_DATE + timedelta(days=int(i)) for i in signup_offsets], dtype="datetime64[D]")

    city_idx = rng.choice(len(CITIES), size=n, p=CITY_WEIGHTS / CITY_WEIGHTS.sum())
    city = np.array(CITIES)[city_idx]
    age_idx = rng.choice(len(AGE_GROUPS), size=n, p=AGE_PROBS / AGE_PROBS.sum())
    age_group = np.array(AGE_GROUPS)[age_idx]

    income_band = np.empty(n, dtype=object)
    for i, ag in enumerate(AGE_GROUPS):
        mask = age_group == ag
        probs = np.array(INCOME_BY_AGE[ag], dtype=float)
        income_band[mask] = rng.choice(INCOME_BANDS, size=int(mask.sum()), p=probs / probs.sum())

    channel = np.empty(n, dtype=object)
    for ag in AGE_GROUPS:
        mask = age_group == ag
        probs = np.array(CHANNEL_BY_AGE[ag], dtype=float)
        channel[mask] = rng.choice(CHANNELS, size=int(mask.sum()), p=probs / probs.sum())

    # Latent behavioural drivers are kept in memory for simulation only.
    activity_z = rng.normal(0, 1, n)
    cancel_z = rng.normal(0, 1, n)
    refund_z = rng.normal(0, 1, n)
    log_activity = 0.46 * activity_z
    log_activity += np.array([CHANNEL_ACTIVITY_EFFECT[c] for c in channel])
    log_activity += np.array([AGE_ACTIVITY_EFFECT[a] for a in age_group])
    log_activity += np.array([INCOME_ACTIVITY_EFFECT[b] for b in income_band])
    base_daily_p = np.clip(BASE_DAILY_ORDER_PROB * np.exp(log_activity), 0.004, 0.38)

    users = pd.DataFrame(
        {
            "user_id": [f"U{i:06d}" for i in range(1, n + 1)],
            "signup_date": [str(d) for d in signup_dates],
            "city": city,
            "age_group": age_group,
            "income_band": income_band,
            "acquisition_channel": channel,
        }
    )
    latent = {
        "signup_dates": signup_dates,
        "city_idx": city_idx,
        "age_idx": age_idx,
        "income_idx": np.array([INCOME_BANDS.index(x) for x in income_band]),
        "base_daily_p": base_daily_p,
        "cancel_z": cancel_z,
        "refund_z": refund_z,
    }
    return users, latent


def build_merchants_and_products(rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, np.ndarray]]:
    m = N_MERCHANTS
    assert sum(CITY_MERCHANT_COUNTS) == m
    merchant_city = np.repeat(np.array(CITIES), CITY_MERCHANT_COUNTS)
    rng.shuffle(merchant_city)
    merchant_category = rng.choice(CATEGORIES, size=m, p=CATEGORY_PROBS / CATEGORY_PROBS.sum())
    district = np.array([DISTRICTS[c][int(rng.integers(0, 4))] for c in merchant_city])

    quality_z = rng.normal(0, 1, m)
    rating = np.clip(4.18 + 0.28 * quality_z + rng.normal(0, 0.12, m), 3.2, 4.95)
    rating = np.round(rating, 1)
    commission = np.array([CATEGORY_COMMISSION[c] for c in merchant_category]) + 0.008 * quality_z + rng.normal(0, 0.006, m)
    commission = np.round(np.clip(commission, 0.10, 0.25), 3)
    price_tier = np.exp(0.18 * quality_z + rng.normal(0, 0.07, m))
    price_tier = np.clip(price_tier, 0.80, 1.35)
    popularity = np.exp(0.55 * quality_z + rng.normal(0, 0.28, m))
    # Extra latent operational risks (not exposed as raw columns).
    cancel_risk = -0.30 * quality_z + rng.normal(0, 0.42, m)
    delay_z = -0.28 * quality_z + rng.normal(0, 0.65, m)
    refund_risk = -0.28 * quality_z + rng.normal(0, 0.45, m)

    merchants = pd.DataFrame(
        {
            "merchant_id": [f"M{i:04d}" for i in range(1, m + 1)],
            "merchant_name": _merchant_names(rng, m, merchant_category),
            "category": merchant_category,
            "city": merchant_city,
            "district": district,
            "rating": rating,
            "commission_rate": commission,
            "joined_date": [str(date(2023 + int(rng.integers(0, 2)), int(rng.integers(1, 13)), int(rng.integers(1, 28)))) for _ in range(m)],
        }
    )

    product_rows: list[dict] = []
    product_prices = np.zeros((m, PRODUCTS_PER_MERCHANT), dtype=float)
    for mi in range(m):
        cat = merchant_category[mi]
        templates = PRODUCT_TEMPLATES[cat]
        for pj, (pname, base_price) in enumerate(templates):
            product_id = f"P{mi * PRODUCTS_PER_MERCHANT + pj + 1:05d}"
            price = max(8.0, round(base_price * price_tier[mi] * float(np.exp(rng.normal(0, 0.035))), 2))
            product_prices[mi, pj] = price
            product_rows.append(
                {
                    "product_id": product_id,
                    "merchant_id": f"M{mi + 1:04d}",
                    "product_name": pname,
                    "category": cat,
                    "unit_price": price,
                }
            )
    products = pd.DataFrame(product_rows)
    m_latent = {
        "city_idx": np.array([CITIES.index(c) for c in merchant_city]),
        "category_idx": np.array([CATEGORIES.index(c) for c in merchant_category]),
        "popularity": popularity,
        "cancel_risk": cancel_risk,
        "delay_z": delay_z,
        "refund_risk": refund_risk,
        "product_prices": product_prices,
    }
    return merchants, products, m_latent


def _merchant_names(rng: np.random.Generator, m: int, categories: np.ndarray) -> list[str]:
    names = []
    for i, cat in enumerate(categories):
        adj = NAME_ADJECTIVES[int(rng.integers(0, len(NAME_ADJECTIVES)))]
        noun = NAME_NOUNS[cat][int(rng.integers(0, len(NAME_NOUNS[cat])))]
        names.append(f"{adj}{noun}{i + 1:03d}")
    return names


def campaigns_dataframe() -> pd.DataFrame:
    cols = [
        "campaign_id", "campaign_name", "campaign_type", "target_segment", "start_time", "end_time",
        "discount_type", "discount_value", "min_spend", "max_discount", "budget_amount", "channel",
    ]
    return pd.DataFrame([{k: c[k] for k in cols} for c in CAMPAIGNS])


def _campaign_new_user_mask(signup_dates: np.ndarray, campaign: dict) -> np.ndarray:
    start = date.fromisoformat(campaign["start_time"][:10])
    end = date.fromisoformat(campaign["end_time"][:10])
    low = np.datetime64(start - timedelta(days=14))
    high = np.datetime64(end)
    return (signup_dates >= low) & (signup_dates <= high)


def _hour_to_daypart(hour: int) -> int:
    return HOUR_DAYPART[hour]


def simulate_orders(
    rng: np.random.Generator,
    users: pd.DataFrame,
    u_latent: dict[str, np.ndarray],
    m_latent: dict[str, np.ndarray],
    split_day: date | None = None,
    group_codes: np.ndarray | None = None,
    paid_users_so_far: set[int] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, np.ndarray]]:
    """Simulate orders over the whole window.

    If `split_day` is given, orders on/after that day use `group_codes` for the
    A/B probability lift; callers normally run the simulation once and use
    assignment results from a pre-experiment partial simulation.  For clarity,
    the main pipeline calls this function twice: first through 2025-05-11,
    then for the full period with the final treatment code array.  Only the
    second run's outputs are saved.
    """
    n_users = len(users)
    signup_dates = u_latent["signup_dates"]
    base_p = u_latent["base_daily_p"]
    city_idx = u_latent["city_idx"]
    age_idx = u_latent["age_idx"]
    income_idx = u_latent["income_idx"]
    cancel_z = u_latent["cancel_z"]
    refund_z = u_latent["refund_z"]
    m = len(m_latent["popularity"])
    m_city_idx = m_latent["city_idx"]
    cats = m_latent["category_idx"]
    popularity = m_latent["popularity"]
    cancel_risk = m_latent["cancel_risk"]
    delay_z = m_latent["delay_z"]
    refund_risk = m_latent["refund_risk"]
    product_prices = m_latent["product_prices"]

    # Precompute merchant attractiveness within each city and the product
    # choice distribution for each (merchant, income band).
    city_merchants = {ci: np.where(m_city_idx == ci)[0] for ci in range(len(CITIES))}
    city_base_weights = {}
    for ci, mids in city_merchants.items():
        # popularity * mild quality/rating signal; normalized within city
        w = popularity[mids].copy()
        city_base_weights[ci] = w / w.sum()

    product_choice_probs = np.zeros((m, 3, PRODUCTS_PER_MERCHANT), dtype=float)
    for mi in range(m):
        lp = np.log(product_prices[mi] / np.exp(np.mean(np.log(product_prices[mi]))))
        for ii, slope in enumerate([-0.35, 0.0, 0.35]):
            w = np.exp(slope * lp) * np.exp(rng.normal(0, 0.03, PRODUCTS_PER_MERCHANT))
            product_choice_probs[mi, ii] = w / w.sum()

    n_days = (END_DATE - START_DATE).days + 1
    daily_noise = np.clip(np.exp(rng.normal(0, 0.065, n_days)), 0.82, 1.20)
    # Spring Festival travel period dampens local-life orders.
    cny_start, cny_end = date(2025, 1, 27), date(2025, 2, 4)

    # Static campaign eligibility/lift arrays; repeat-user eligibility is set at
    # the campaign's first day from paid_users_so_far.
    camp_starts = {c["campaign_id"]: date.fromisoformat(c["start_time"][:10]) for c in CAMPAIGNS}
    camp_ends = {c["campaign_id"]: date.fromisoformat(c["end_time"][:10]) for c in CAMPAIGNS}
    camp_elig: dict[str, np.ndarray | None] = {}
    for c in CAMPAIGNS:
        if c["target_segment"] == "all_users":
            camp_elig[c["campaign_id"]] = np.ones(n_users, dtype=bool)
        elif c["target_segment"] == "new_users":
            camp_elig[c["campaign_id"]] = _campaign_new_user_mask(signup_dates, c)
        else:
            camp_elig[c["campaign_id"]] = None  # filled on campaign start
    camp_by_day: dict[int, list[dict]] = {i: [] for i in range(n_days)}
    for c in CAMPAIGNS:
        sd = (date.fromisoformat(c["start_time"][:10]) - START_DATE).days
        ed = (date.fromisoformat(c["end_time"][:10]) - START_DATE).days
        for di in range(max(0, sd), min(n_days - 1, ed) + 1):
            camp_by_day[di].append(c)

    # Data rows
    order_rows: list[dict] = []
    item_rows: list[dict] = []
    delivery_rows: list[dict] = []
    paid_users_so_far = set() if paid_users_so_far is None else paid_users_so_far
    # Track counts for transparent, deterministic output logs.
    split_idx = None
    if split_day is not None:
        split_idx = (split_day - START_DATE).days

    # Product selection preferences by income band and count of distinct items.
    count_probs = {
        0: [0.38, 0.48, 0.14],  # low: mostly 1-2 lines, rarely 3
        1: [0.32, 0.48, 0.20],  # medium
        2: [0.24, 0.48, 0.28],  # high: higher basket breadth
    }
    quantity_probs = {
        0: [0.90, 0.09, 0.01],
        1: [0.87, 0.12, 0.01],
        2: [0.82, 0.15, 0.03],
    }
    campaign_by_id = {c["campaign_id"]: c for c in CAMPAIGNS}
    delivery_seq = 0
    last_day = split_idx if split_idx is not None else n_days - 1

    for di in range(last_day + 1):
        day = START_DATE + timedelta(days=di)
        active = signup_dates <= np.datetime64(day)
        if not active.any():
            continue
        month_factor = MONTH_FACTORS[day.month]
        day_factor = month_factor * WEEKDAY_FACTORS[day.weekday()] * daily_noise[di]
        if cny_start <= day <= cny_end:
            day_factor *= 0.86

        # Build campaign eligibility for repeat campaigns on their first day.
        for c in CAMPAIGNS:
            if camp_starts[c["campaign_id"]] == day and c["target_segment"] == "repeat_users":
                camp_elig[c["campaign_id"]] = np.array(
                    [i in paid_users_so_far for i in range(n_users)], dtype=bool
                )

        p = base_p * day_factor
        for c in camp_by_day[di]:
            elig = camp_elig[c["campaign_id"]]
            if elig is not None:
                p = np.where(elig, p * c["order_probability_lift"], p)
        in_exp_period = (EXPERIMENT_START.date() <= day <= EXPERIMENT_END.date())
        if in_exp_period and group_codes is not None:
            p = np.where(group_codes == 2, p * EXPERIMENT_ORDER_PROBABILITY_LIFT, p)
        p = np.clip(p * active, 0.0, 0.45)
        event_users = np.where(rng.random(n_users) < p)[0]
        if len(event_users) == 0 and active.any():
            # Deterministic coverage floor: an operating platform with active
            # users still records at least one order on a very quiet day.
            candidates = np.where(active & (p > 0))[0]
            if len(candidates) > 0:
                event_users = np.array([int(candidates[int(np.argmax(p[candidates]))])])

        for ui in event_users:
            hour = int(rng.choice(HOURS, p=HOUR_WEIGHTS))
            minute = int(rng.integers(0, 60))
            second = int(rng.integers(0, 60))
            order_dt = datetime(day.year, day.month, day.day, hour, minute, second)
            daypart = _hour_to_daypart(hour)

            # ---- merchant choice: city x age/category affinity x daypart ----
            mids = city_merchants[int(city_idx[ui])]
            base_w = city_base_weights[int(city_idx[ui])]
            aff = AGE_CATEGORY_AFFINITY[int(age_idx[ui]), cats[mids]]
            dpf = DAYPART_CATEGORY_FACTORS[daypart, cats[mids]]
            mw = base_w * aff * dpf
            mi = int(rng.choice(mids, p=mw / mw.sum()))

            # ---- basket: income affects item count, price level and quantity ----
            ii = int(income_idx[ui])
            n_lines = int(rng.choice([1, 2, 3], p=count_probs[ii]))
            chosen = rng.choice(PRODUCTS_PER_MERCHANT, size=n_lines, replace=False, p=product_choice_probs[mi, ii])
            original = 0.0
            lines: list[tuple[int, int, float]] = []
            for pj in chosen:
                qty = int(rng.choice([1, 2, 3], p=quantity_probs[ii]))
                price = float(product_prices[mi, pj])
                line_amt = _r2(price * qty)
                original += line_amt
                lines.append((int(pj), qty, line_amt))
            original = _r2(original)

            # ---- cancellation probability ----
            logit_cancel = -2.85 + 0.32 * cancel_z[ui] + 0.38 * cancel_risk[mi]
            if hour >= 21:
                logit_cancel += 0.22
            if day.weekday() >= 5:
                logit_cancel += 0.08
            p_cancel = 1.0 / (1.0 + np.exp(-logit_cancel))
            cancelled = rng.random() < p_cancel

            order_id = f"O{len(order_rows) + 1:06d}"
            # item rows for every order (also cancelled baskets, as created demand)
            for pj, qty, line_amt in lines:
                prod_idx = mi * PRODUCTS_PER_MERCHANT + pj
                item_rows.append(
                    {
                        "order_item_id": f"OI{len(item_rows) + 1:07d}",
                        "order_id": order_id,
                        "product_id": f"P{prod_idx + 1:05d}",
                        "quantity": qty,
                        "unit_price": float(product_prices[mi, pj]),
                        "line_amount": line_amt,
                    }
                )

            base_row = {
                "order_id": order_id,
                "user_id": f"U{ui + 1:06d}",
                "merchant_id": f"M{mi + 1:04d}",
                "order_time": order_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "order_date": day.isoformat(),
                "original_amount": original,
            }
            if cancelled:
                reason_weights = (
                    np.array([0.36, 0.24, 0.18, 0.14, 0.08]) if hour >= 21
                    else np.array([0.40, 0.26, 0.14, 0.14, 0.06])
                )
                reason = str(rng.choice(
                    ["user_change_mind", "delivery_too_slow", "merchant_sold_out", "payment_timeout", "other"],
                    p=reason_weights / reason_weights.sum(),
                ))
                order_rows.append({
                    **base_row, "status": "cancelled", "cancellation_reason": reason,
                    "campaign_id": None,
                    "merchant_discount_amount": 0.0, "platform_subsidy_amount": 0.0,
                    "experiment_subsidy_amount": 0.0, "discount_amount": 0.0,
                    "payable_amount": original, "paid_amount": 0.0,
                    "refund_amount": 0.0, "net_paid_amount": 0.0,
                })
                continue

            # ---- paid order: discounts ----
            merchant_disc = _merchant_discount(original)
            platform_disc = 0.0
            exp_disc = 0.0
            campaign_id = None
            for c in camp_by_day[di]:
                elig = camp_elig[c["campaign_id"]]
                if elig is not None and bool(elig[ui]) and original >= c["min_spend"]:
                    d = _campaign_discount(original, c)
                    if d > 0:
                        campaign_id = c["campaign_id"]
                        platform_disc = d
                        break

            if (
                in_exp_period and group_codes is not None and group_codes[ui] == 2
                and original - merchant_disc - platform_disc >= EXPERIMENT_MIN_SPEND
            ):
                spend_after = original - merchant_disc - platform_disc
                exp_disc = _r2(min(spend_after * EXPERIMENT_DISCOUNT_RATE, EXPERIMENT_MAX_DISCOUNT))

            discount_total = _r2(merchant_disc + platform_disc + exp_disc)
            payable = _r2(max(0.0, original - discount_total))
            if payable == 0:
                exp_disc = _r2(max(0.0, exp_disc - 0.0))  # original already > 20 whenever exp applies

            # ---- delivery simulation ----
            distance = float(np.clip(rng.lognormal(mean=np.log(1.9), sigma=0.5), 0.4, 9.0))
            distance = _r2(distance)
            promised = int(5 * np.ceil((30.0 + 2.6 * distance) / 5.0))
            peak = 1.0 if daypart in (1, 3) else 0.0
            actual_noise = -4.8 + 2.0 * delay_z[mi] + 0.7 * peak + 0.4 * float(day.weekday() >= 5)
            actual = int(np.clip(round(promised + actual_noise + rng.normal(0, 6.2)), 16, 130))
            late = actual > promised
            delay = actual - promised

            # ---- post-delivery full refund: tied to late delivery / merchant ----
            logit_refund = -4.75 + 0.95 * float(late) + 1.3 * float(delay >= 15) + 0.45 * refund_z[ui] + 0.35 * refund_risk[mi]
            refunded = rng.random() < 1.0 / (1.0 + np.exp(-logit_refund))
            status = "refunded" if refunded else "completed"
            refund_amt = payable if refunded else 0.0
            net_paid = _r2(payable - refund_amt)

            order_rows.append({
                **base_row, "status": status,
                "cancellation_reason": None if status != "cancelled" else "other",
                "campaign_id": campaign_id,
                "merchant_discount_amount": merchant_disc,
                "platform_subsidy_amount": platform_disc,
                "experiment_subsidy_amount": exp_disc,
                "discount_amount": discount_total,
                "payable_amount": payable,
                "paid_amount": payable,
                "refund_amount": refund_amt,
                "net_paid_amount": net_paid,
            })
            delivery_seq += 1
            delivery_rows.append({
                "delivery_id": f"D{delivery_seq:06d}",
                "order_id": order_id,
                "rider_id": f"R{int(rng.integers(1, N_RIDERS + 1)):04d}",
                "distance_km": distance,
                "promised_minutes": promised,
                "actual_minutes": actual,
            })
            paid_users_so_far.add(int(ui))

    orders = pd.DataFrame(order_rows)
    items = pd.DataFrame(item_rows)
    delivery = pd.DataFrame(delivery_rows)
    debug = {
        "paid_users_so_far": paid_users_so_far,
        "camp_elig": camp_elig,
    }
    return orders, items, delivery, debug


def assign_experiment(
    rng: np.random.Generator,
    users: pd.DataFrame,
    pre_orders: pd.DataFrame,
) -> tuple[pd.DataFrame, np.ndarray, dict]:
    """Stratified 1:1 user-level randomisation by city after eligibility check."""
    paid_pre = pre_orders[pre_orders["status"].isin(["completed", "refunded"])].copy()
    paid_pre["order_date"] = paid_pre["order_date"].astype(str)
    active_ids = set(paid_pre.loc[paid_pre["order_date"] >= ELIGIBILITY_LOOKBACK_START.isoformat(), "user_id"])
    signup_ok = users["signup_date"].astype(str) <= ELIGIBILITY_SIGNUP_CUTOFF.isoformat()
    eligible_mask = signup_ok & users["user_id"].isin(active_ids)

    eligible = users.loc[eligible_mask, ["user_id", "city"]].sort_values(["city", "user_id"]).reset_index(drop=True)
    assignment_rows: list[dict] = []
    group_codes = np.zeros(len(users), dtype=np.int8)  # 0=not assigned, 1=control, 2=treatment
    uid_to_idx = {u: i for i, u in enumerate(users["user_id"])}
    for city in CITIES:
        ids = eligible.loc[eligible["city"] == city, "user_id"].tolist()
        n = len(ids)
        if n == 0:
            continue
        perm = rng.permutation(ids)
        n_treat = n // 2
        if n % 2 == 1 and rng.random() < 0.5:
            n_treat += 1
        treat_ids = set(perm[:n_treat].tolist())
        for uid in ids:
            grp = "treatment" if uid in treat_ids else "control"
            assignment_rows.append(
                {
                    "experiment_id": EXPERIMENT_ID,
                    "user_id": uid,
                    "group": grp,
                    "assigned_at": ASSIGNMENT_DATE.strftime("%Y-%m-%d %H:%M:%S"),
                    "stratum": city,
                }
            )
            group_codes[uid_to_idx[uid]] = 2 if grp == "treatment" else 1
    assignments = pd.DataFrame(assignment_rows).sort_values(["stratum", "user_id"]).reset_index(drop=True)
    summary = {
        "eligible_users": int(len(eligible)),
        "treatment_users": int((assignments["group"] == "treatment").sum()),
        "control_users": int((assignments["group"] == "control").sum()),
        "strata": int(assignments["stratum"].nunique()),
        "eligible_rule": EXPERIMENT["eligibility_rule"],
    }
    return assignments, group_codes, summary


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    users, u_latent = build_users(rng)
    merchants, products, m_latent = build_merchants_and_products(rng)
    campaigns = campaigns_dataframe()
    experiments = pd.DataFrame([EXPERIMENT])

    # Phase 1 of order simulation: everything before the experiment.
    split_day = (ASSIGNMENT_DATE.date() - timedelta(days=1))
    # Snapshot the RNG state before the simulation's own setup draws (product
    # preference noise). Restoring this exact state makes the pre-experiment
    # replay identical, while assign_experiment has already used the original
    # RNG stream for stratified randomisation.
    simulation_start_state = rng.bit_generator.state
    pre_orders, _, _, _ = simulate_orders(
        rng, users, u_latent, m_latent, split_day=split_day
    )
    assignments, group_codes, exp_summary = assign_experiment(rng, users, pre_orders)

    # Phase 2: replay the full period from the SAME initial RNG state. Until the
    # experiment starts, the replay is bit-for-bit identical to phase 1, so the
    # eligibility computed on phase 1 remains valid. From 2025-05-12 onward the
    # treatment group gets a probability lift and the experiment coupon.
    rng.bit_generator.state = simulation_start_state
    orders, items, delivery, _ = simulate_orders(
        rng, users, u_latent, m_latent, group_codes=group_codes, paid_users_so_far=set(),
    )

    outputs = {
        "users.csv": users,
        "merchants.csv": merchants,
        "products.csv": products,
        "orders.csv": orders,
        "order_items.csv": items,
        "delivery.csv": delivery,
        "marketing_campaigns.csv": campaigns,
        "experiments.csv": experiments,
        "experiment_assignments.csv": assignments,
    }
    for filename, df in outputs.items():
        df.to_csv(RAW_DIR / filename, index=False, encoding="utf-8", float_format="%.2f")

    # Save a plain-text notice beside the generated CSVs.
    (RAW_DIR / "SYNTHETIC_DATA_NOTICE.txt").write_text(
        "SYNTHETIC DATA — generated by scripts/generate_data.py. Not real company data.\n"
        f"Fixed seed: {SEED}; business window: {START_DATE} to {END_DATE}.\n",
        encoding="utf-8",
    )

    paid_mask = orders["status"].isin(["completed", "refunded"])
    raw_manifest = {
        "dataset": "Local Life Order Analytics & User Growth Analysis — SYNTHETIC DATA",
        "seed": SEED,
        "period_start": START_DATE.isoformat(),
        "period_end": END_DATE.isoformat(),
        "row_counts": {k.removesuffix(".csv"): int(len(v)) for k, v in outputs.items()},
        "experiment": exp_summary,
        "sha256": {k: _sha256(RAW_DIR / k) for k in outputs},
        "generation_note": "Data are synthetic. Re-run scripts/generate_data.py with the same seed and dependency versions to reproduce.",
    }
    (RAW_DIR / "_generation_manifest.json").write_text(
        json.dumps(raw_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print("Synthetic data generated successfully.")
    print("Row counts:", json.dumps(raw_manifest["row_counts"], ensure_ascii=False))
    print("Experiment eligible:", exp_summary)
    print(
        "Orders:", len(orders),
        "| paid:", int(paid_mask.sum()),
        "| completed:", int((orders["status"] == "completed").sum()),
        "| cancelled:", int((orders["status"] == "cancelled").sum()),
        "| refunded:", int((orders["status"] == "refunded").sum()),
    )
    print("GMV (paid, pre-discount):", round(float(orders.loc[paid_mask, "original_amount"].sum()), 2))
    print("Paid amount:", round(float(orders.loc[paid_mask, "paid_amount"].sum()), 2))
    print("Delivery rows:", len(delivery), "| avg actual minutes:", round(float(delivery["actual_minutes"].mean()), 2))


if __name__ == "__main__":
    main()
