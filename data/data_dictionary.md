# 数据字典

> **数据性质声明**：本项目全部数据均为 `synthetic data`（合成数据），由 `scripts/generate_data.py` 使用固定种子 `20250630` 生成。数据中的用户、商家、商品、城市经营数字及活动均是模拟设定，不代表美团、滴滴、快手或任何真实企业的内部数据、用户或经营结果。

## 1. 数据分层与粒度

| 层 | 位置 | 生成方式 | 说明 |
|---|---|---|---|
| 原始层 | `data/raw/*.csv` | `scripts/generate_data.py` | 9 张表、UTF-8 CSV；金额保留 2 位小数；附 `SYNTHETIC_DATA_NOTICE.txt` 与 `_generation_manifest.json` |
| 质量与清洗层 | `data/processed/` | `scripts/clean_data.py` | 与原始层行数相同的规范化 CSV；`data_quality.csv/json` 记录 83 条质量规则 |
| 分析数据库 | `data/local_life.duckdb` | `scripts/build_database.py` | 由处理后 CSV 建表，主键/外键/业务约束经质量规则校验；含 2 个分析视图 |

**核心粒度**：`orders` 一行 = 一个订单；`order_items` 一行 = 订单内的一个商品行；`delivery` 一行 = 一个已支付订单的一次配送记录；`users` 一行 = 一个注册用户；`merchants` 一行 = 一个商家；`products` 一行 = 一个 SKU；`experiment_assignments` 一行 = 一个实验中的一个随机分组用户。

## 2. 表关系

```mermaid
erDiagram
    USERS ||--o{ ORDERS : places
    MERCHANTS ||--o{ ORDERS : receives
    MERCHANTS ||--o{ PRODUCTS : offers
    ORDERS ||--|{ ORDER_ITEMS : contains
    PRODUCTS ||--o{ ORDER_ITEMS : referenced_by
    ORDERS ||--o| DELIVERY : fulfilled_by
    MARKETING_CAMPAIGNS ||--o{ ORDERS : attributed_to
    EXPERIMENTS ||--o{ EXPERIMENT_ASSIGNMENTS : randomizes
    USERS ||--o{ EXPERIMENT_ASSIGNMENTS : assigned
```

- 除营销归因 `campaign_id` 可为空外，一张订单必须属于一个用户和一个商家；已支付订单必须且只能有 1 条 `delivery`；已取消订单没有配送与实付。
- `order_items.order_id` 对订单是 **N:1**。分析订单金额时必须直接用 `orders` 表金额，或先把商品明细聚合到 `order_id` 再 JOIN，禁止订单直接 JOIN 明细后 `SUM(orders.paid_amount)`（金额扇出）。
- `marketing_campaigns` 只记录 4 个历史活动。实验通过 `experiments`、`experiment_assignments` 两张表独立管理；实验发票金额在 `orders.experiment_subsidy_amount`，不能与历史活动 `campaign_id` 混为同一个归因。

## 3. 字段定义

类型以 DuckDB 为准：`VARCHAR` 为文本，`DATE` 为日期，`TIMESTAMP` 为日期时间，`DOUBLE` 为双精度数值，`INTEGER` 为整数。标识符均为文本编码。

### 3.1 `users`（12,000 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `user_id` | VARCHAR | PK，如 `U00001` | 用户唯一标识 |
| `signup_date` | DATE | 2025-01-01 至 2025-06-30 | 注册日期；用于新增用户、实验资格与 tenure |
| `city` | VARCHAR | 8 个城市 | 用户注册城市（用户画像口径，不等同于商家所在城市） |
| `age_group` | VARCHAR | `18-24`,`25-30`,`31-40`,`41-50`,`51+` | 年龄区间（模拟画像） |
| `income_band` | VARCHAR | `low`,`medium`,`high` | 收入分层代理变量，仅用于分群展示 |
| `acquisition_channel` | VARCHAR | 见下 | 注册获客渠道 |

**渠道编码**：`organic` 自然流量、`referral` 推荐、`search_ads` 搜索广告、`social_ads` 社交广告。渠道与复购的相关性不是渠道因果效果。

### 3.2 `merchants`（240 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `merchant_id` | VARCHAR | PK，如 `M0001` | 商家唯一标识 |
| `merchant_name` | VARCHAR | 非空 | 模拟商家名，如“山茶饭堂188” |
| `category` | VARCHAR | 6 个品类 | 商家主营品类，见品类编码 |
| `city` | VARCHAR | 8 个城市 | 商家所在城市，也是履约地区分析维度 |
| `district` | VARCHAR | 非空 | 模拟行政区/商圈文本 |
| `rating` | DOUBLE | 3.4–4.9 | 模拟评分，仅作为商家属性，不是经营因果变量 |
| `commission_rate` | DOUBLE | 0.12–0.22 | 商家佣金率（小数）；贡献利润模型使用 |
| `joined_date` | DATE | 不晚于观察期 | 入驻日期 |

### 3.3 `products`（1,200 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `product_id` | VARCHAR | PK，如 `P00001` | 商品 SKU 标识 |
| `merchant_id` | VARCHAR | FK → `merchants.merchant_id` | 所属商家 |
| `product_name` | VARCHAR | 非空 | 模拟商品名称 |
| `category` | VARCHAR | 与所属商家一致 | 商品品类 |
| `unit_price` | DOUBLE | > 0 | 商品标价（元） |

### 3.4 `orders`（54,688 行）——订单主表

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `order_id` | VARCHAR | PK，如 `O000001` | 订单唯一标识 |
| `user_id` | VARCHAR | FK → users | 下单用户 |
| `merchant_id` | VARCHAR | FK → merchants | 接单商家（一个订单只属于一个商家） |
| `order_time` | TIMESTAMP | 2025-01-01 至 2025-06-30 | 下单日期时间；用于时段、峰谷分析 |
| `order_date` | DATE | 与 order_time 同日 | 下单自然日；用于日/周/月趋势与日期筛选 |
| `status` | VARCHAR | `completed`,`refunded`,`cancelled` | 订单最终状态；`completed/refunded` 合称支付订单，`cancelled` 为取消 |
| `cancellation_reason` | VARCHAR | 已取消单必填，其余为空 | 取消原因码，见下 |
| `campaign_id` | VARCHAR | 可空，FK → marketing_campaigns | 历史营销活动归因；仅参与活动且达到门槛的支付订单有值 |
| `original_amount` | DOUBLE | > 0 | 商品原价合计（`SUM(order_items.line_amount)`）；GMV 使用此金额 |
| `merchant_discount_amount` | DOUBLE | ≥ 0 | 商家承担的优惠金额 |
| `platform_subsidy_amount` | DOUBLE | ≥ 0 | 平台承担的历史营销活动补贴 |
| `experiment_subsidy_amount` | DOUBLE | ≥ 0 | 随机 A/B 实验的额外优惠券金额（仅实验组活动期支付订单） |
| `discount_amount` | DOUBLE | ≥ 0 | 总优惠 = 商家优惠 + 平台活动补贴 + 实验补贴 |
| `payable_amount` | DOUBLE | ≥ 0 | 应付金额 = `max(0, original_amount - discount_amount)`；支付订单中等于 `paid_amount` |
| `paid_amount` | DOUBLE | ≥ 0 | 用户实际支付金额，退款前；取消订单为 0；退款订单保留原实付，用于 GMV/实付规模口径 |
| `refund_amount` | DOUBLE | ≥ 0 | 退款金额；当前模拟中退款订单全额退 `paid_amount`，其余为 0 |
| `net_paid_amount` | DOUBLE | ≥ 0 | 净实收 = `paid_amount - refund_amount`；用于利润模型而非 GMV |

**状态与金额守恒**

- 支付订单（paid order）：`status IN ('completed','refunded')`；支付订单量、GMV、实付、AOV 等均用它，不要在支付订单中排除退款订单；退款率单独定义。
- 已取消订单：优惠、实付、退款、净实收均为 0；`payable_amount` 为取消前应付展示值，**不参与实收汇总**。
- GMV **不等于**实付金额，也**不是**净实收；退款订单的 GMV 与 `paid_amount` 仍计入，退款单列。`discount_amount` 不另加到实付中。

**取消原因码**

| 编码 | 中文含义 | 解释 |
|---|---|---|
| `user_change_mind` | 用户主动取消 | 用户改变主意等 |
| `delivery_too_slow` | 配送太慢 | 取消时对配送时效的反馈 |
| `merchant_sold_out` | 商家售罄 | 供给不足 |
| `payment_timeout` | 支付超时 | 未在时限内完成支付 |
| `other` | 其他 | 其他原因 |

### 3.5 `order_items`（103,625 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `order_item_id` | VARCHAR | PK | 明细行标识 |
| `order_id` | VARCHAR | FK → orders | 所属订单 |
| `product_id` | VARCHAR | FK → products | 商品 SKU |
| `quantity` | INTEGER | ≥ 1 | 购买件数 |
| `unit_price` | DOUBLE | > 0 | 成交时商品单价（与 products 标价可因快照不同） |
| `line_amount` | DOUBLE | = quantity × unit_price | 行小计（元，原价口径）；按订单聚合后等于 `orders.original_amount` |

### 3.6 `delivery`（51,528 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `delivery_id` | VARCHAR | PK | 配送单标识 |
| `order_id` | VARCHAR | FK → orders，UNIQUE | 对应订单；仅已支付订单有配送记录 |
| `rider_id` | VARCHAR | 如 `R0001` | 模拟骑手编码；用于生成分配，非骑手维度正式分析表 |
| `distance_km` | DOUBLE | 0.4–9.0 | 模拟配送距离（km） |
| `promised_minutes` | INTEGER | > 0 | 承诺配送时长（分钟） |
| `actual_minutes` | INTEGER | > 0 | 实际配送时长（分钟）；与承诺比较定义超时：`actual_minutes > promised_minutes` |

衍生指标不存储：`is_late = actual_minutes > promised_minutes`；`delay_minutes = max(0, actual - promised)`。超时率分母为支付订单的配送记录数（该项目中即 51,528）。

### 3.7 `marketing_campaigns`（4 行）

| 字段 | 类型 | 约束/取值 | 含义 |
|---|---|---|---|
| `campaign_id` | VARCHAR | PK，如 `C001` | 历史活动标识 |
| `campaign_name` | VARCHAR | 非空 | 活动名称 |
| `campaign_type` | VARCHAR | `seasonal`,`new_user_acquisition`,`retention` | 活动类型 |
| `target_segment` | VARCHAR | `all_users`,`new_users`,`repeat_users` | 定向人群 |
| `start_time` / `end_time` | TIMESTAMP | 活动起止（含边界） | 活动窗口 |
| `discount_type` | VARCHAR | `fixed`,`percentage` | 固定金额或按比例优惠 |
| `discount_value` | DOUBLE | 如 0.1 表示 10%，或 6 元 | 优惠力度参数 |
| `min_spend` | DOUBLE | > 0 | 使用优惠的最低原价门槛 |
| `max_discount` | DOUBLE | > 0 | 单笔优惠上限 |
| `budget_amount` | DOUBLE | > 0 | 活动平台预算；预算使用率 = 活动平台补贴 ÷ 预算 |
| `channel` | VARCHAR | `in_app_banner`,`push`,`social_ads` | 触达渠道（描述性字段） |

**4 个历史活动（均为合成）**：`C001` 开年焕新周（01-08～01-21，10%，满25封顶5）；`C002` 新客首单礼（03-03～03-16，固定6元，满22封顶6）；`C003` 老友回馈周（04-07～04-20，12%，满30封顶6）；`C004` 初夏新客礼（06-12～06-25，固定5元，满25封顶5）。

### 3.8 `experiments`（1 行）与 `experiment_assignments`（4,976 行）

`experiments` 字段：`experiment_id`（PK）、`experiment_name`、`start_time`、`end_time`、`assignment_unit`（`user_id`）、`treatment_rule`、`control_rule`、`primary_metric`、`eligibility_rule`、`notes`。

`experiment_assignments` 字段：`experiment_id`（FK → experiments）、`user_id`（FK → users）、`group`（`treatment` 实验组 / `control` 对照组）、`assigned_at` 分组时间、`stratum` 分层变量（城市）。本次实验 `EXP-2025-05` 于 2025-05-12 至 2025-06-08 运行：实验组每笔支付订单折后满 20 元享 15% 优惠、单笔封顶 8 元，无平台其他补贴；对照组无实验券。随机分组单位为用户，按城市分层，随机种子固定，约 1:1；资格为 2025-04-30 前注册且 2025-03-13 至 2025-05-11 至少一笔支付订单，共邀请 4,976 人。

## 4. 分析视图

| 视图 | 定义/用途 |
|---|---|
| `vw_paid_orders` | `status IN ('completed','refunded')` 的订单并带支付口径辅助字段；支付订单分析统一入口 |
| `vw_order_delivery` | 支付订单与商家、配送连接后的履约宽表；城市/商家/时段履约分析入口 |

## 5. 维度编码对照

**商家/商品品类**：`casual_dining` 休闲正餐；`fast_food` 快餐简餐；`drinks_dessert` 饮品甜点；`snacks_late_night` 夜宵小吃；`fresh_fruit` 生鲜水果；`bakery` 烘焙甜点。

**城市**：`Beijing` 北京、`Shanghai` 上海、`Chengdu` 成都、`Hangzhou` 杭州、`Wuhan` 武汉、`Shenzhen` 深圳、`Nanjing` 南京、`Xian` 西安。

**年龄**：`18-24`、`25-30`、`31-40`、`41-50`、`51+`。**收入**：`low` 低、`medium` 中、`high` 高。

## 6. 质量与使用注意

- 质量规则共 83 条、全部 PASS；SQL 与 Pandas 交叉验证 72 项全部通过。规则明细见 `data/processed/data_quality.csv` 与 `reports/tables/cross_validation.csv`。
- 可空字段是业务上有意义的空：`orders.cancellation_reason`（仅取消单）、`orders.campaign_id`（仅活动归因订单）、实验表存在未邀请用户；不能把空值填 0 后当作活动参与或取消原因统计。
- 用户表中的 `city` 是用户注册城市，订单经营分析里按 `merchants.city` 划分地区；二者不是同一个口径。仪表盘侧栏明确区分“商家城市”和“用户所在城市”。
- 所有经营结论以合成数据为准；项目用于展示 SQL、Pandas、统计实验与 BI 能力，不应描述为真实企业项目或真实的商业收益。
