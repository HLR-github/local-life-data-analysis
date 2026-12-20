-- ============================================================================
-- 业务模块：商家经营表现、排名、取消率与分层（DuckDB SQL）
-- 商家订单量/金额只从 orders 聚合，不 JOIN order_items，避免明细行放大 GMV。
-- 经营分层按全周期实付金额四等分（NTILE(4)，每组约60家）；仅为分析分层，
-- 不是平台官方商家等级，也不作为对外处罚依据。
-- ============================================================================

-- @query: merchant_ranking
WITH merchant_orders AS (
    SELECT
        merchant_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        COUNT(*) FILTER (WHERE status = 'refunded') AS refunded_orders,
        ROUND(SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS gmv,
        ROUND(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS paid_amount,
        ROUND(SUM(discount_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS discount_amount,
        ROUND(AVG(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS aov,
        CAST(DATE_TRUNC('month', MIN(order_date)) AS DATE) AS first_order_month,
        MAX(order_date) AS last_order_date
    FROM orders
    GROUP BY merchant_id
)
SELECT
    m.merchant_id,
    m.merchant_name,
    m.city,
    m.category,
    m.rating,
    m.commission_rate,
    o.total_orders,
    o.paid_orders,
    o.cancelled_orders,
    o.refunded_orders,
    o.gmv,
    o.paid_amount,
    o.discount_amount,
    o.aov,
    ROUND(o.cancelled_orders * 1.0 / NULLIF(o.total_orders, 0), 4) AS cancel_rate,
    ROUND(o.refunded_orders * 1.0 / NULLIF(o.paid_orders, 0), 4) AS refund_rate,
    o.first_order_month,
    o.last_order_date,
    ROW_NUMBER() OVER (ORDER BY o.paid_amount DESC, m.merchant_id) AS gmv_rank,
    RANK() OVER (ORDER BY o.paid_orders DESC) AS paid_order_rank,
    DENSE_RANK() OVER (ORDER BY o.gmv DESC) AS gmv_dense_rank,
    ROUND(o.paid_amount / NULLIF(SUM(o.paid_amount) OVER (), 0), 5) AS gmv_share,
    NTILE(4) OVER (ORDER BY o.paid_amount DESC, m.merchant_id) AS performance_quartile
FROM merchant_orders o
JOIN merchants m ON o.merchant_id = m.merchant_id
ORDER BY o.paid_amount DESC, m.merchant_id;

-- @query: merchant_overall_summary
WITH merchant_orders AS (
    SELECT
        merchant_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS gmv,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount
    FROM orders
    GROUP BY merchant_id
)
SELECT
    COUNT(*) AS active_merchants,
    SUM(total_orders) AS total_orders,
    SUM(paid_orders) AS paid_orders,
    ROUND(AVG(total_orders), 2) AS avg_orders_per_merchant,
    ROUND(AVG(paid_orders), 2) AS avg_paid_orders_per_merchant,
    ROUND(MEDIAN(paid_orders), 2) AS median_paid_orders_per_merchant,
    ROUND(MAX(paid_orders), 0) AS max_paid_orders_one_merchant,
    ROUND(MIN(paid_orders), 0) AS min_paid_orders_one_merchant,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(AVG(paid_amount), 2) AS avg_merchant_paid_amount,
    ROUND(MEDIAN(paid_amount), 2) AS median_merchant_paid_amount,
    ROUND(SUM(cancelled_orders) * 1.0 / NULLIF(SUM(total_orders), 0), 4) AS platform_cancel_rate,
    ROUND(AVG(cancelled_orders * 1.0 / NULLIF(total_orders, 0)), 4) AS avg_merchant_cancel_rate
FROM merchant_orders;

-- @query: merchant_tier_summary
WITH merchant_orders AS (
    SELECT
        merchant_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount,
        AVG(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS aov
    FROM orders
    GROUP BY merchant_id
),
scored AS (
    SELECT
        *,
        NTILE(4) OVER (ORDER BY paid_amount DESC, merchant_id) AS performance_quartile
    FROM merchant_orders
),
tiered AS (
    SELECT
        *,
        CASE performance_quartile
            WHEN 1 THEN 'T1 头部领跑'
            WHEN 2 THEN 'T2 成长主力'
            WHEN 3 THEN 'T3 平稳经营'
            ELSE 'T4 尾部待提升'
        END AS performance_tier
    FROM scored
)
SELECT
    performance_quartile AS tier_order,
    performance_tier,
    COUNT(*) AS merchants,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS merchant_share,
    SUM(total_orders) AS total_orders,
    SUM(paid_orders) AS paid_orders,
    ROUND(AVG(paid_orders), 2) AS avg_paid_orders_per_merchant,
    ROUND(AVG(paid_amount), 2) AS avg_paid_amount_per_merchant,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(paid_amount) / SUM(SUM(paid_amount)) OVER (), 4) AS paid_amount_share,
    ROUND(AVG(aov), 2) AS avg_merchant_aov,
    ROUND(SUM(cancelled_orders) * 1.0 / NULLIF(SUM(total_orders), 0), 4) AS cancel_rate
FROM tiered
GROUP BY performance_quartile, performance_tier
ORDER BY performance_quartile;

-- @query: merchant_city_profile
WITH merchant_orders AS (
    SELECT
        merchant_id,
        COUNT(*) AS total_orders,
        COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
        COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount,
        AVG(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS aov
    FROM orders
    GROUP BY merchant_id
)
SELECT
    m.city,
    COUNT(*) AS merchants,
    SUM(o.total_orders) AS total_orders,
    SUM(o.paid_orders) AS paid_orders,
    ROUND(SUM(o.paid_amount), 2) AS paid_amount,
    ROUND(SUM(o.paid_amount) / NULLIF(SUM(o.paid_orders), 0), 2) AS aov,
    ROUND(AVG(o.paid_orders), 1) AS avg_paid_orders_per_merchant,
    ROUND(SUM(o.cancelled_orders) * 1.0 / NULLIF(SUM(o.total_orders), 0), 4) AS cancel_rate,
    ROUND(AVG(o.aov), 2) AS avg_merchant_aov
FROM merchant_orders o
JOIN merchants m ON o.merchant_id = m.merchant_id
GROUP BY m.city
ORDER BY paid_amount DESC;

-- @query: merchant_pareto
-- 商家实付金额集中度：按金额降序累计，观察头部20%商家贡献多少实付金额。
WITH merchant_orders AS (
    SELECT
        merchant_id,
        SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_amount
    FROM orders
    GROUP BY merchant_id
),
cumulative AS (
    SELECT
        merchant_id,
        paid_amount,
        ROW_NUMBER() OVER (ORDER BY paid_amount DESC, merchant_id) AS gmv_rank,
        SUM(paid_amount) OVER (ORDER BY paid_amount DESC, merchant_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cumulative_paid_amount,
        SUM(paid_amount) OVER () AS total_paid_amount,
        COUNT(*) OVER () AS total_merchants
    FROM merchant_orders
)
SELECT
    gmv_rank,
    merchant_id,
    ROUND(paid_amount, 2) AS paid_amount,
    ROUND(cumulative_paid_amount, 2) AS cumulative_paid_amount,
    ROUND(cumulative_paid_amount / NULLIF(total_paid_amount, 0), 4) AS cumulative_paid_share,
    ROUND(gmv_rank * 1.0 / NULLIF(total_merchants, 0), 4) AS merchant_percentile
FROM cumulative
ORDER BY gmv_rank;
