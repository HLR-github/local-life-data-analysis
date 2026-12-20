"""Chinese display labels for the encoded dimensions in synthetic data.

Raw, stable codes remain in DuckDB and analysis outputs; only presentation
layers translate them.  Unknown values fall back to the raw code.
"""
from __future__ import annotations

CITY_LABELS = {
    "Beijing": "北京",
    "Shanghai": "上海",
    "Hangzhou": "杭州",
    "Chengdu": "成都",
    "Wuhan": "武汉",
    "Nanjing": "南京",
    "Shenzhen": "深圳",
    "Xian": "西安",
}

CATEGORY_LABELS = {
    "bakery": "烘焙",
    "casual_dining": "休闲正餐",
    "drinks_dessert": "饮品甜点",
    "fast_food": "快餐简餐",
    "fresh_fruit": "生鲜水果",
    "snacks_late_night": "夜宵小吃",
}

INCOME_LABELS = {"low": "低收入", "medium": "中等收入", "high": "高收入"}

AGE_LABELS = {
    "18-24": "18–24 岁",
    "25-30": "25–30 岁",
    "31-40": "31–40 岁",
    "41-50": "41–50 岁",
    "51+": "51 岁及以上",
}

CHANNEL_LABELS = {
    "organic": "自然流量",
    "referral": "老客推荐",
    "search_ads": "搜索广告",
    "social_ads": "社交广告",
}


def city(value: object) -> str:
    return CITY_LABELS.get(str(value), str(value))


def category(value: object) -> str:
    return CATEGORY_LABELS.get(str(value), str(value))


def income(value: object) -> str:
    return INCOME_LABELS.get(str(value), str(value))


def age(value: object) -> str:
    return AGE_LABELS.get(str(value), str(value))


def channel(value: object) -> str:
    return CHANNEL_LABELS.get(str(value), str(value))
