-- ============================================================================
-- 业务模块：营销活动、实验组对照、优惠与订单金额关系（DuckDB SQL）
-- 两套机制分开：
--   1) 历史营销活动 C001-C004：orders.campaign_id 归属活动，补贴计入 platform_subsidy_amount；
--   2) 随机对照实验 EXP-2025-05：实验组补贴计入 experiment_subsidy_amount，通过
--      experiment_assignments 关联用户，并以实验起止日期限定观察窗口。
-- 优惠、补贴、实付均来自订单主表；活动指标不 JOIN order_items，防止金额重复。
-- 贡献毛利为模拟估算口径：净实收 * 商家佣金率 - 平台补贴 - 实验补贴
-- - 支付订单量 * 2.00 元可变服务成本 - 实付金额 * 0.6% 支付手续费；
-- 成本参数是分析假设，不是原始数据；不含固定成本与税费，不等同于财务报表利润。
-- ============================================================================

-- @query: campaign_summary
WITH campaign_orders AS (
    SELECT
        campaign_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(DISTINCT user_id) AS participating_users,
        ROUND(SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS gmv,
        ROUND(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS paid_amount,
        ROUND(SUM(net_paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS net_paid_amount,
        ROUND(SUM(discount_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS total_discount,
        ROUND(SUM(platform_subsidy_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS platform_subsidy
    FROM orders
    WHERE campaign_id IS NOT NULL
    GROUP BY campaign_id
)
SELECT
    c.campaign_id,
    c.campaign_name,
    c.campaign_type,
    c.target_segment,
    CAST(c.start_time AS DATE) AS start_date,
    CAST(c.end_time AS DATE) AS end_date,
    c.channel,
    c.discount_type,
    c.discount_value,
    c.min_spend,
    c.max_discount,
    c.budget_amount,
    COALESCE(o.participating_users, 0) AS participating_users,
    COALESCE(o.total_orders, 0) AS total_orders,
    COALESCE(o.paid_orders, 0) AS paid_orders,
    COALESCE(o.cancelled_orders, 0) AS cancelled_orders,
    COALESCE(o.gmv, 0) AS gmv,
    COALESCE(o.paid_amount, 0) AS paid_amount,
    COALESCE(o.net_paid_amount, 0) AS net_paid_amount,
    COALESCE(o.total_discount, 0) AS total_discount,
    COALESCE(o.platform_subsidy, 0) AS platform_subsidy,
    ROUND(COALESCE(o.paid_amount, 0) / NULLIF(o.paid_orders, 0), 2) AS aov,
    ROUND(COALESCE(o.paid_amount, 0) / NULLIF(o.participating_users, 0), 2) AS paid_amount_per_participant,
    ROUND(COALESCE(o.total_discount, 0) / NULLIF(o.gmv, 0), 4) AS discount_rate,
    ROUND(COALESCE(o.platform_subsidy, 0) / NULLIF(c.budget_amount, 0), 4) AS budget_utilization,
    ROUND(COALESCE(o.gmv, 0) / NULLIF(o.platform_subsidy, 0), 2) AS gmv_per_subsidy_yuan
FROM marketing_campaigns c
LEFT JOIN campaign_orders o ON c.campaign_id = o.campaign_id
ORDER BY c.start_time;

-- @query: campaign_participant_structure
WITH first_paid AS (
    SELECT user_id, MIN(order_date) AS first_paid_date
    FROM vw_paid_orders
    GROUP BY user_id
),
campaign_users AS (
    SELECT o.campaign_id, o.user_id, COUNT(*) AS campaign_paid_orders, SUM(o.paid_amount) AS campaign_paid_amount
    FROM vw_paid_orders o
    WHERE o.campaign_id IS NOT NULL
    GROUP BY o.campaign_id, o.user_id
)
SELECT
    c.campaign_id,
    c.campaign_name,
    c.target_segment,
    COUNT(*) AS participating_users,
    COUNT(*) FILTER (WHERE f.first_paid_date >= CAST(c.start_time AS DATE) AND f.first_paid_date <= CAST(c.end_time AS DATE)) AS first_time_buyers,
    COUNT(*) FILTER (WHERE f.first_paid_date < CAST(c.start_time AS DATE)) AS existing_buyers,
    ROUND(COUNT(*) FILTER (WHERE f.first_paid_date >= CAST(c.start_time AS DATE)
                              AND f.first_paid_date <= CAST(c.end_time AS DATE)) * 1.0 / NULLIF(COUNT(*), 0), 4) AS new_buyer_share,
    ROUND(AVG(cu.campaign_paid_orders), 2) AS avg_campaign_orders_per_user,
    ROUND(AVG(cu.campaign_paid_amount), 2) AS avg_campaign_paid_amount_per_user
FROM campaign_users cu
JOIN marketing_campaigns c ON cu.campaign_id = c.campaign_id
JOIN first_paid f ON cu.user_id = f.user_id
GROUP BY c.campaign_id, c.campaign_name, c.target_segment
ORDER BY c.campaign_id;

-- @query: campaign_window_comparison
-- 同一批活动参与用户的活动前14天 / 活动14天 / 活动后14天（截断到数据期末）。
-- 每个窗口输出 observed_days 与日均指标，避免不同窗口长度直接比较总量。
-- 该对比是描述性 before/during/after，不可解读为因果效应；因果判断使用随机实验。
WITH bounds AS (
    SELECT MIN(order_date) AS min_date, MAX(order_date) AS max_date FROM orders
),
camp AS (
    SELECT
        campaign_id, campaign_name, target_segment,
        CAST(start_time AS DATE) AS start_date,
        CAST(end_time AS DATE) AS end_date
    FROM marketing_campaigns
),
participants AS (
    SELECT DISTINCT campaign_id, user_id
    FROM vw_paid_orders
    WHERE campaign_id IS NOT NULL
),
windows AS (
    SELECT campaign_id, 1 AS period_order, '活动前' AS period,
           CAST(GREATEST(start_date - INTERVAL 14 DAY, (SELECT min_date FROM bounds)) AS DATE) AS window_start,
           CAST(start_date - INTERVAL 1 DAY AS DATE) AS window_end
    FROM camp
    UNION ALL
    SELECT campaign_id, 2, '活动中', start_date, end_date FROM camp
    UNION ALL
    SELECT campaign_id, 3, '活动后',
           CAST(end_date + INTERVAL 1 DAY AS DATE),
           CAST(LEAST(end_date + INTERVAL 14 DAY, (SELECT max_date FROM bounds)) AS DATE)
    FROM camp
)
SELECT
    w.campaign_id,
    c.campaign_name,
    w.period_order,
    w.period,
    w.window_start,
    w.window_end,
    DATEDIFF('day', w.window_start, w.window_end) + 1 AS observed_days,
    COUNT(DISTINCT o.user_id) AS active_buyers,
    COUNT(o.order_id) AS paid_orders,
    ROUND(COALESCE(SUM(o.original_amount), 0), 2) AS gmv,
    ROUND(COALESCE(SUM(o.paid_amount), 0), 2) AS paid_amount,
    ROUND(COALESCE(SUM(o.discount_amount), 0), 2) AS discount_amount,
    ROUND(COALESCE(SUM(o.platform_subsidy_amount), 0), 2) AS platform_subsidy,
    ROUND(COALESCE(SUM(o.paid_amount), 0) / NULLIF(COUNT(o.order_id), 0), 2) AS aov,
    ROUND(COALESCE(SUM(o.paid_amount), 0) / NULLIF(COUNT(DISTINCT o.user_id), 0), 2) AS paid_per_active_buyer,
    ROUND(COUNT(o.order_id) * 1.0 / NULLIF(DATEDIFF('day', w.window_start, w.window_end) + 1, 0), 2) AS paid_orders_per_day,
    ROUND(COALESCE(SUM(o.paid_amount), 0) / NULLIF(DATEDIFF('day', w.window_start, w.window_end) + 1, 0), 2) AS paid_amount_per_day
FROM windows w
JOIN camp c ON w.campaign_id = c.campaign_id
LEFT JOIN participants p ON w.campaign_id = p.campaign_id
LEFT JOIN vw_paid_orders o
    ON p.user_id = o.user_id AND o.order_date BETWEEN w.window_start AND w.window_end
GROUP BY w.campaign_id, c.campaign_name, w.period_order, w.period, w.window_start, w.window_end
ORDER BY w.campaign_id, w.period_order;

-- @query: discount_source_summary
WITH tagged AS (
    SELECT
        *,
        CASE
            WHEN campaign_id IS NOT NULL THEN '营销活动优惠'
            WHEN experiment_subsidy_amount > 0 THEN '实验优惠券'
            WHEN discount_amount > 0 THEN '常规商家优惠'
            ELSE '无优惠'
        END AS discount_source
    FROM vw_paid_orders
)
SELECT
    discount_source,
    COUNT(*) AS paid_orders,
    COUNT(DISTINCT user_id) AS buyers,
    ROUND(SUM(original_amount), 2) AS gmv,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(discount_amount), 2) AS discount_amount,
    ROUND(AVG(original_amount), 2) AS avg_original_amount,
    ROUND(AVG(discount_amount), 2) AS avg_discount_amount,
    ROUND(AVG(paid_amount), 2) AS aov,
    ROUND(SUM(discount_amount) / NULLIF(SUM(original_amount), 0), 4) AS discount_rate
FROM tagged
GROUP BY discount_source
ORDER BY paid_amount DESC;

-- @query: discount_by_order_value_band
WITH banded AS (
    SELECT
        *,
        CASE
            WHEN original_amount < 25 THEN '01 <25元'
            WHEN original_amount < 50 THEN '02 25-50元'
            WHEN original_amount < 100 THEN '03 50-100元'
            ELSE '04 >=100元'
        END AS order_value_band,
        CASE WHEN original_amount < 25 THEN 1 WHEN original_amount < 50 THEN 2 WHEN original_amount < 100 THEN 3 ELSE 4 END AS band_order
    FROM vw_paid_orders
)
SELECT
    band_order,
    order_value_band,
    COUNT(*) AS paid_orders,
    ROUND(SUM(original_amount), 2) AS gmv,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(discount_amount), 2) AS discount_amount,
    ROUND(AVG(original_amount), 2) AS avg_original_amount,
    ROUND(AVG(discount_amount), 2) AS avg_discount_amount,
    ROUND(AVG(paid_amount), 2) AS aov,
    ROUND(AVG(CASE WHEN original_amount > 0 THEN discount_amount / original_amount END), 4) AS avg_discount_rate,
    ROUND(SUM(discount_amount) / NULLIF(SUM(original_amount), 0), 4) AS weighted_discount_rate
FROM banded
GROUP BY band_order, order_value_band
ORDER BY band_order;

-- @query: discount_order_correlation
SELECT
    COUNT(*) AS paid_orders,
    COUNT(*) FILTER (WHERE discount_amount > 0) AS discounted_orders,
    ROUND(COUNT(*) FILTER (WHERE discount_amount > 0) * 1.0 / COUNT(*), 4) AS discounted_order_share,
    ROUND(AVG(discount_amount), 2) AS avg_discount_amount,
    ROUND(AVG(discount_amount) FILTER (WHERE discount_amount > 0), 2) AS avg_discount_amount_when_discounted,
    ROUND(AVG(original_amount), 2) AS avg_original_amount,
    ROUND(AVG(discount_amount) FILTER (WHERE discount_amount > 0)
          / NULLIF(AVG(original_amount) FILTER (WHERE discount_amount > 0), 0), 4) AS avg_effective_discount_rate_when_discounted,
    ROUND(CORR(discount_amount, original_amount), 4) AS corr_discount_vs_original_amount,
    ROUND(CORR(discount_amount / NULLIF(original_amount, 0), original_amount), 4) AS corr_discount_rate_vs_original_amount
FROM vw_paid_orders;

-- @query: experiment_overview
-- 分组用户级聚合：实验组/对照组各约2488名受邀用户；组内所有指标使用相同分母。
-- conversion_rate：实验窗口内至少1笔支付订单的受邀用户 / 该组全部受邀用户。
-- commission_revenue = 净实付 * 商家佣金率；contribution_margin = 佣金收入 - 平台补贴 - 实验补贴。
WITH exp AS (
    SELECT *
    FROM experiments
    WHERE experiment_id = 'EXP-2025-05'
),
assigned AS (
    SELECT a.user_id, a."group" AS group_name, a.stratum
    FROM experiment_assignments a
    WHERE a.experiment_id = 'EXP-2025-05'
),
user_orders AS (
    SELECT
        a.user_id,
        a.group_name,
        COUNT(o.order_id) AS paid_orders,
        COALESCE(SUM(o.original_amount), 0) AS gmv,
        COALESCE(SUM(o.paid_amount), 0) AS paid_amount,
        COALESCE(SUM(o.net_paid_amount), 0) AS net_paid_amount,
        COALESCE(SUM(o.experiment_subsidy_amount), 0) AS experiment_subsidy,
        COALESCE(SUM(o.platform_subsidy_amount), 0) AS platform_subsidy,
        COALESCE(SUM(o.net_paid_amount * m.commission_rate), 0) AS commission_revenue
    FROM assigned a
    CROSS JOIN exp e
    LEFT JOIN vw_paid_orders o
        ON a.user_id = o.user_id
        AND o.order_date BETWEEN CAST(e.start_time AS DATE) AND CAST(e.end_time AS DATE)
    LEFT JOIN merchants m ON o.merchant_id = m.merchant_id
    GROUP BY a.user_id, a.group_name
)
SELECT
    group_name,
    COUNT(*) AS invited_users,
    COUNT(*) FILTER (WHERE paid_orders > 0) AS converted_users,
    ROUND(COUNT(*) FILTER (WHERE paid_orders > 0) * 1.0 / COUNT(*), 4) AS conversion_rate,
    SUM(paid_orders) AS paid_orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(net_paid_amount), 2) AS net_paid_amount,
    ROUND(SUM(experiment_subsidy), 2) AS experiment_subsidy,
    ROUND(SUM(platform_subsidy), 2) AS platform_subsidy,
    ROUND(SUM(commission_revenue), 2) AS commission_revenue,
    ROUND(SUM(paid_orders) * 2.0, 2) AS variable_service_cost,
    ROUND(SUM(paid_amount) * 0.006, 2) AS payment_fee,
    ROUND(SUM(commission_revenue) - SUM(platform_subsidy) - SUM(experiment_subsidy)
          - SUM(paid_orders) * 2.0 - SUM(paid_amount) * 0.006, 2) AS contribution_profit,
    ROUND(SUM(paid_amount) / NULLIF(SUM(paid_orders), 0), 2) AS aov,
    ROUND(SUM(paid_amount) / COUNT(*), 2) AS arpu_paid_amount,
    ROUND(AVG(paid_orders) , 3) AS avg_paid_orders_per_invited_user,
    ROUND(AVG(CASE WHEN paid_orders > 0 THEN paid_orders END), 3) AS avg_paid_orders_per_converted_user,
    ROUND(AVG(CASE WHEN paid_orders > 0 THEN paid_amount END), 2) AS avg_paid_amount_per_converted_user,
    ROUND(SUM(experiment_subsidy) / COUNT(*), 2) AS subsidy_per_invited_user,
    ROUND(SUM(paid_amount) / NULLIF(SUM(net_paid_amount), 0), 4) AS paid_to_net_paid_ratio
FROM user_orders
GROUP BY group_name
ORDER BY group_name;

-- @query: experiment_by_stratum
WITH exp_dates AS (
    SELECT CAST(start_time AS DATE) AS start_date, CAST(end_time AS DATE) AS end_date
    FROM experiments WHERE experiment_id = 'EXP-2025-05'
)
SELECT
    a.stratum,
    a."group" AS group_name,
    COUNT(*) AS invited_users,
    COUNT(uo.paid_orders) FILTER (WHERE uo.paid_orders > 0) AS converted_users,
    ROUND(COUNT(uo.paid_orders) FILTER (WHERE uo.paid_orders > 0) * 1.0 / COUNT(*), 4) AS conversion_rate,
    ROUND(COALESCE(SUM(uo.paid_amount), 0), 2) AS paid_amount,
    ROUND(COALESCE(SUM(uo.experiment_subsidy), 0), 2) AS experiment_subsidy
FROM experiment_assignments a
LEFT JOIN (
    SELECT
        a2.user_id,
        COUNT(o.order_id) AS paid_orders,
        SUM(o.paid_amount) AS paid_amount,
        SUM(o.experiment_subsidy_amount) AS experiment_subsidy
    FROM experiment_assignments a2
    CROSS JOIN exp_dates
    LEFT JOIN vw_paid_orders o
        ON a2.user_id = o.user_id AND o.order_date BETWEEN exp_dates.start_date AND exp_dates.end_date
    WHERE a2.experiment_id = 'EXP-2025-05'
    GROUP BY a2.user_id
) uo ON a.user_id = uo.user_id
CROSS JOIN (
    SELECT CAST(start_time AS DATE) AS start_date, CAST(end_time AS DATE) AS end_date
    FROM experiments WHERE experiment_id = 'EXP-2025-05'
) exp_dates
WHERE a.experiment_id = 'EXP-2025-05'
GROUP BY a.stratum, a."group"
ORDER BY a.stratum, group_name;

-- @query: experiment_daily
WITH exp_dates AS (
    SELECT CAST(start_time AS DATE) AS start_date, CAST(end_time AS DATE) AS end_date
    FROM experiments WHERE experiment_id = 'EXP-2025-05'
)
SELECT
    o.order_date,
    a."group" AS group_name,
    COUNT(*) AS paid_orders,
    COUNT(DISTINCT o.user_id) AS active_buyers,
    ROUND(SUM(o.original_amount), 2) AS gmv,
    ROUND(SUM(o.paid_amount), 2) AS paid_amount,
    ROUND(SUM(o.net_paid_amount), 2) AS net_paid_amount,
    ROUND(SUM(o.experiment_subsidy_amount), 2) AS experiment_subsidy,
    ROUND(SUM(o.net_paid_amount * m.commission_rate), 2) AS commission_revenue,
    ROUND(COUNT(*) * 2.0, 2) AS variable_service_cost,
    ROUND(SUM(o.paid_amount) * 0.006, 2) AS payment_fee,
    ROUND(SUM(o.net_paid_amount * m.commission_rate) - SUM(o.experiment_subsidy_amount)
          - SUM(o.platform_subsidy_amount) - COUNT(*) * 2.0 - SUM(o.paid_amount) * 0.006, 2) AS contribution_profit
FROM experiment_assignments a
JOIN vw_paid_orders o ON a.user_id = o.user_id
JOIN merchants m ON o.merchant_id = m.merchant_id
CROSS JOIN exp_dates
WHERE a.experiment_id = 'EXP-2025-05'
  AND o.order_date BETWEEN exp_dates.start_date AND exp_dates.end_date
GROUP BY o.order_date, a."group"
ORDER BY o.order_date, group_name;
