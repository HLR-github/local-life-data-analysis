-- ============================================================================
-- 业务模块：平台整体经营分析（DuckDB SQL）
-- 数据口径：
--   GMV = 支付订单（completed + refunded）original_amount 之和，优惠前、退款前
--   paid_amount = 支付订单的实付金额（退款前），不是 GMV，也不是平台收入
--   取消订单不进入 GMV / 支付金额；取消率分母是全部创建订单
--   订单明细 JOIN 会产生 fan-out，因此所有订单级指标只从 orders 聚合
-- ============================================================================

-- @query: platform_kpi
WITH base AS (
    SELECT
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'refunded') AS refunded_orders,
        COUNT(*) FILTER (WHERE status = 'completed') AS completed_orders,
        COUNT(DISTINCT user_id) FILTER (WHERE status IN ('completed', 'refunded')) AS paying_users,
        COUNT(DISTINCT merchant_id) FILTER (WHERE status IN ('completed', 'refunded')) AS active_merchants,
        COALESCE(SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS gmv,
        COALESCE(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS paid_amount,
        COALESCE(SUM(refund_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS refund_amount,
        COALESCE(SUM(net_paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS net_paid_amount,
        COALESCE(SUM(merchant_discount_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS merchant_discount,
        COALESCE(SUM(platform_subsidy_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS platform_subsidy,
        COALESCE(SUM(experiment_subsidy_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS experiment_subsidy
    FROM orders
)
SELECT
    total_orders,
    paid_orders,
    completed_orders,
    refunded_orders,
    cancelled_orders,
    ROUND(gmv, 2) AS gmv,
    ROUND(paid_amount, 2) AS paid_amount,
    ROUND(net_paid_amount, 2) AS net_paid_amount,
    ROUND(refund_amount, 2) AS refund_amount,
    ROUND(merchant_discount + platform_subsidy + experiment_subsidy, 2) AS total_discount,
    ROUND(paid_amount / NULLIF(paid_orders, 0), 2) AS aov,
    ROUND(paid_amount / NULLIF(paying_users, 0), 2) AS arppu,
    ROUND(cancelled_orders * 1.0 / NULLIF(total_orders, 0), 4) AS cancel_rate,
    ROUND(refunded_orders * 1.0 / NULLIF(paid_orders, 0), 4) AS refund_rate,
    ROUND(paid_orders * 1.0 / NULLIF(active_merchants, 0), 2) AS avg_paid_orders_per_active_merchant,
    paying_users,
    active_merchants
FROM base;

-- @query: daily_trend
WITH daily AS (
    SELECT
        order_date,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COALESCE(SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS gmv,
        COALESCE(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS paid_amount,
        COALESCE(SUM(net_paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 0) AS net_paid_amount,
        COUNT(DISTINCT user_id) FILTER (WHERE status IN ('completed', 'refunded')) AS active_buyers
    FROM orders
    GROUP BY order_date
)
SELECT
    order_date,
    total_orders,
    paid_orders,
    cancelled_orders,
    ROUND(gmv, 2) AS gmv,
    ROUND(paid_amount, 2) AS paid_amount,
    ROUND(net_paid_amount, 2) AS net_paid_amount,
    ROUND(paid_amount / NULLIF(paid_orders, 0), 2) AS aov,
    ROUND(cancelled_orders * 1.0 / NULLIF(total_orders, 0), 4) AS cancel_rate,
    active_buyers,
    ROUND(SUM(gmv) OVER (ORDER BY order_date), 2) AS cumulative_gmv,
    ROUND(AVG(gmv) OVER (ORDER BY order_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS gmv_7d_ma
FROM daily
ORDER BY order_date;

-- @query: weekly_trend
WITH weekly AS (
    SELECT
        CAST(DATE_TRUNC('week', order_date) AS DATE) AS week_start,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) AS total_orders,
        COUNT(DISTINCT user_id) FILTER (WHERE status IN ('completed', 'refunded')) AS active_buyers,
        SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS gmv,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders
    FROM orders
    GROUP BY 1
)
SELECT
    week_start,
    paid_orders,
    total_orders,
    cancelled_orders,
    active_buyers,
    ROUND(gmv, 2) AS gmv,
    ROUND(paid_amount, 2) AS paid_amount,
    ROUND(paid_amount / NULLIF(paid_orders, 0), 2) AS aov,
    ROUND(cancelled_orders * 1.0 / NULLIF(total_orders, 0), 4) AS cancel_rate,
    ROUND(gmv - LAG(gmv) OVER (ORDER BY week_start), 2) AS gmv_wow_abs,
    ROUND(gmv / NULLIF(LAG(gmv) OVER (ORDER BY week_start), 0) - 1, 4) AS gmv_wow_rate
FROM weekly
ORDER BY week_start;

-- @query: monthly_trend
WITH monthly AS (
    SELECT
        CAST(DATE_TRUNC('month', order_date) AS DATE) AS month_start,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(DISTINCT user_id) FILTER (WHERE status IN ('completed', 'refunded')) AS active_buyers,
        SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS gmv,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount,
        SUM(net_paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS net_paid_amount
    FROM orders
    GROUP BY 1
)
SELECT
    month_start,
    paid_orders,
    total_orders,
    cancelled_orders,
    active_buyers,
    ROUND(gmv, 2) AS gmv,
    ROUND(paid_amount, 2) AS paid_amount,
    ROUND(net_paid_amount, 2) AS net_paid_amount,
    ROUND(paid_amount / NULLIF(paid_orders, 0), 2) AS aov,
    ROUND(cancelled_orders * 1.0 / NULLIF(total_orders, 0), 4) AS cancel_rate,
    ROUND(gmv - LAG(gmv) OVER (ORDER BY month_start), 2) AS gmv_mom_abs,
    ROUND(gmv / NULLIF(LAG(gmv) OVER (ORDER BY month_start), 0) - 1, 4) AS gmv_mom_rate
FROM monthly
ORDER BY month_start;

-- @query: order_status_mix
SELECT
    status,
    COUNT(*) AS orders,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS order_share,
    ROUND(SUM(original_amount), 2) AS original_amount,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(refund_amount), 2) AS refund_amount
FROM orders
GROUP BY status
ORDER BY orders DESC;

-- @query: city_overview
SELECT
    m.city,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (WHERE o.status IN ('completed', 'refunded')) AS paid_orders,
    COUNT(*) FILTER (WHERE o.status = 'cancelled') AS cancelled_orders,
    COUNT(DISTINCT o.merchant_id) FILTER (WHERE o.status IN ('completed', 'refunded')) AS active_merchants,
    ROUND(SUM(o.original_amount) FILTER (WHERE o.status IN ('completed', 'refunded')), 2) AS gmv,
    ROUND(SUM(o.paid_amount) FILTER (WHERE o.status IN ('completed', 'refunded')), 2) AS paid_amount,
    ROUND(SUM(o.paid_amount) FILTER (WHERE o.status IN ('completed', 'refunded'))
          / NULLIF(COUNT(*) FILTER (WHERE o.status IN ('completed', 'refunded')), 0), 2) AS aov,
    ROUND(COUNT(*) FILTER (WHERE o.status = 'cancelled') * 1.0 / NULLIF(COUNT(*), 0), 4) AS cancel_rate
FROM orders o
JOIN merchants m ON o.merchant_id = m.merchant_id
GROUP BY m.city
ORDER BY gmv DESC;

-- @query: category_overview
SELECT
    m.category,
    COUNT(DISTINCT m.merchant_id) AS merchants,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (WHERE o.status IN ('completed', 'refunded')) AS paid_orders,
    ROUND(SUM(o.original_amount) FILTER (WHERE o.status IN ('completed', 'refunded')), 2) AS gmv,
    ROUND(SUM(o.paid_amount) FILTER (WHERE o.status IN ('completed', 'refunded')), 2) AS paid_amount,
    ROUND(SUM(o.paid_amount) FILTER (WHERE o.status IN ('completed', 'refunded'))
          / NULLIF(COUNT(*) FILTER (WHERE o.status IN ('completed', 'refunded')), 0), 2) AS aov,
    ROUND(COUNT(*) FILTER (WHERE o.status = 'cancelled') * 1.0 / NULLIF(COUNT(*), 0), 4) AS cancel_rate
FROM orders o
JOIN merchants m ON o.merchant_id = m.merchant_id
GROUP BY m.category
ORDER BY gmv DESC;
