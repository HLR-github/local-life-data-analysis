-- ============================================================================
-- 业务模块：订单时段、取消原因、履约时效与异常订单（DuckDB SQL）
-- delivery 与支付订单一一对应（completed/refunded均有配送记录；取消订单不产生配送）。
-- 超时定义：actual_minutes > promised_minutes；delivery 只关联到订单主表，
-- 不做 order_items 明细连接，因此配送订单数、平均时长和超时率均不会被放大。
-- ============================================================================

-- @query: order_hour_distribution
SELECT
    EXTRACT('hour' FROM order_time) AS order_hour,
    COUNT(*) AS total_orders,
    COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')) AS paid_orders,
    COUNT(*) FILTER (WHERE status = 'cancelled') AS cancelled_orders,
    ROUND(SUM(original_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS gmv,
    ROUND(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded')), 2) AS paid_amount,
    ROUND(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded'))
          / NULLIF(COUNT(*) FILTER (WHERE status IN ('completed', 'refunded')), 0), 2) AS aov,
    ROUND(COUNT(*) FILTER (WHERE status = 'cancelled') * 1.0 / NULLIF(COUNT(*), 0), 4) AS cancel_rate,
    ROUND(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded'))
          / SUM(SUM(paid_amount) FILTER (WHERE status IN ('completed', 'refunded'))) OVER (), 4) AS paid_amount_share
FROM orders
GROUP BY 1
ORDER BY 1;

-- @query: cancel_reason_analysis
SELECT
    COALESCE(cancellation_reason, '未知原因') AS cancellation_reason,
    COUNT(*) AS cancelled_orders,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS reason_share,
    ROUND(AVG(original_amount), 2) AS avg_order_original_amount,
    ROUND(SUM(original_amount), 2) AS cancelled_original_amount,
    ROUND(AVG(discount_amount), 2) AS avg_discount_amount
FROM orders
WHERE status = 'cancelled'
GROUP BY 1
ORDER BY cancelled_orders DESC;

-- @query: cancel_reason_by_category
SELECT
    m.category,
    COALESCE(o.cancellation_reason, '未知原因') AS cancellation_reason,
    COUNT(*) AS cancelled_orders,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (PARTITION BY m.category), 4) AS share_within_category,
    ROUND(SUM(o.original_amount), 2) AS cancelled_original_amount
FROM orders o
JOIN merchants m ON o.merchant_id = m.merchant_id
WHERE o.status = 'cancelled'
GROUP BY m.category, COALESCE(o.cancellation_reason, '未知原因')
ORDER BY m.category, cancelled_orders DESC;

-- @query: delivery_kpis
SELECT
    COUNT(*) AS deliveries,
    ROUND(AVG(actual_minutes), 2) AS avg_actual_minutes,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_minutes,
    ROUND(AVG(distance_km), 2) AS avg_distance_km,
    ROUND(MEDIAN(actual_minutes), 1) AS median_actual_minutes,
    ROUND(QUANTILE_CONT(actual_minutes, 0.90), 1) AS p90_actual_minutes,
    ROUND(QUANTILE_CONT(actual_minutes, 0.95), 1) AS p95_actual_minutes,
    SUM(CASE WHEN actual_minutes > promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN actual_minutes > promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN actual_minutes > promised_minutes THEN actual_minutes - promised_minutes END), 1) AS avg_delay_minutes_when_late,
    ROUND(SUM(CASE WHEN actual_minutes > promised_minutes THEN actual_minutes - promised_minutes ELSE 0 END) * 1.0
          / NULLIF(COUNT(*), 0), 2) AS avg_delay_minutes_per_delivery
FROM delivery;

-- @query: delivery_by_hour
SELECT
    EXTRACT('hour' FROM o.order_time) AS order_hour,
    COUNT(*) AS deliveries,
    ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
    ROUND(AVG(d.promised_minutes), 1) AS avg_promised_minutes,
    SUM(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN d.actual_minutes - d.promised_minutes END), 1) AS avg_delay_minutes_when_late
FROM orders o
JOIN delivery d ON o.order_id = d.order_id
GROUP BY 1
ORDER BY 1;

-- @query: delivery_by_city
SELECT
    m.city,
    COUNT(*) AS deliveries,
    COUNT(DISTINCT d.rider_id) AS active_riders,
    COUNT(DISTINCT m.merchant_id) AS merchants,
    ROUND(AVG(d.distance_km), 2) AS avg_distance_km,
    ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
    ROUND(AVG(d.promised_minutes), 1) AS avg_promised_minutes,
    SUM(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN d.actual_minutes - d.promised_minutes END), 1) AS avg_delay_minutes_when_late,
    ROUND(QUANTILE_CONT(d.actual_minutes, 0.90), 1) AS p90_actual_minutes
FROM delivery d
JOIN orders o ON d.order_id = o.order_id
JOIN merchants m ON o.merchant_id = m.merchant_id
GROUP BY m.city
ORDER BY late_rate DESC;

-- @query: delivery_by_category
SELECT
    m.category,
    COUNT(*) AS deliveries,
    ROUND(AVG(d.distance_km), 2) AS avg_distance_km,
    ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
    SUM(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN d.actual_minutes - d.promised_minutes END), 1) AS avg_delay_minutes_when_late
FROM delivery d
JOIN orders o ON d.order_id = o.order_id
JOIN merchants m ON o.merchant_id = m.merchant_id
GROUP BY m.category
ORDER BY late_rate DESC;

-- @query: delivery_by_merchant
WITH merchant_delivery AS (
    SELECT
        o.merchant_id,
        COUNT(*) AS deliveries,
        ROUND(AVG(d.distance_km), 2) AS avg_distance_km,
        ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
        ROUND(AVG(d.promised_minutes), 1) AS avg_promised_minutes,
        SUM(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END) AS late_orders,
        ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate
    FROM delivery d
    JOIN orders o ON d.order_id = o.order_id
    GROUP BY o.merchant_id
    HAVING COUNT(*) >= 50
)
SELECT
    m.merchant_id,
    m.merchant_name,
    m.city,
    m.category,
    md.deliveries,
    md.avg_distance_km,
    md.avg_actual_minutes,
    md.avg_promised_minutes,
    md.late_orders,
    md.late_rate,
    ROW_NUMBER() OVER (ORDER BY md.late_rate DESC, md.avg_actual_minutes DESC, m.merchant_id) AS late_rate_rank,
    ROUND(md.late_rate - AVG(md.late_rate) OVER (), 4) AS late_rate_vs_avg
FROM merchant_delivery md
JOIN merchants m ON md.merchant_id = m.merchant_id
ORDER BY late_rate DESC, avg_actual_minutes DESC, m.merchant_id;

-- @query: delivery_by_distance_band
WITH banded AS (
    SELECT
        *,
        CASE
            WHEN distance_km < 2 THEN '0-2km'
            WHEN distance_km < 4 THEN '2-4km'
            WHEN distance_km < 6 THEN '4-6km'
            ELSE '6km以上'
        END AS distance_band,
        CASE
            WHEN distance_km < 2 THEN 1
            WHEN distance_km < 4 THEN 2
            WHEN distance_km < 6 THEN 3
            ELSE 4
        END AS band_order
    FROM delivery
)
SELECT
    band_order,
    distance_band,
    COUNT(*) AS deliveries,
    ROUND(AVG(actual_minutes), 1) AS avg_actual_minutes,
    ROUND(AVG(promised_minutes), 1) AS avg_promised_minutes,
    SUM(CASE WHEN actual_minutes > promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN actual_minutes > promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN actual_minutes > promised_minutes THEN actual_minutes - promised_minutes END), 1) AS avg_delay_minutes_when_late
FROM banded
GROUP BY band_order, distance_band
ORDER BY band_order;

-- @query: delivery_by_status
SELECT
    o.status,
    COUNT(*) AS deliveries,
    ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
    SUM(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1 ELSE 0 END) AS late_orders,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN 1.0 ELSE 0.0 END), 4) AS late_rate,
    ROUND(AVG(CASE WHEN d.actual_minutes > d.promised_minutes THEN d.actual_minutes - d.promised_minutes END), 1) AS avg_delay_minutes_when_late
FROM delivery d
JOIN orders o ON d.order_id = o.order_id
GROUP BY o.status
ORDER BY late_rate DESC;

-- @query: delivery_anomalies
-- 异常履约关注清单（按规则标记，不等同于欺诈或骑手责任认定）：
--   * 退款且超时：退款订单同时实际配送时长超过承诺；
--   * 严重超时：实际配送时长 >= 承诺时长 1.5 倍；
--   * 明显超时：超时且延误 >= 20 分钟；
--   * 已退款：退款但未超时（需结合售后原因进一步核查）。
SELECT
    d.order_id,
    o.order_date,
    EXTRACT('hour' FROM o.order_time) AS order_hour,
    o.user_id,
    o.merchant_id,
    m.merchant_name,
    m.city,
    m.category,
    o.status,
    d.delivery_id,
    d.rider_id,
    d.distance_km,
    d.promised_minutes,
    d.actual_minutes,
    d.actual_minutes - d.promised_minutes AS delay_minutes,
    CASE
        WHEN o.status = 'refunded' AND d.actual_minutes > d.promised_minutes THEN '退款且超时'
        WHEN d.actual_minutes >= d.promised_minutes * 1.5 THEN '严重超时'
        WHEN d.actual_minutes > d.promised_minutes AND d.actual_minutes - d.promised_minutes >= 20 THEN '明显超时'
        ELSE '已退款'
    END AS anomaly_type,
    CASE
        WHEN o.status = 'refunded' OR d.actual_minutes >= d.promised_minutes * 1.5 THEN '高'
        WHEN d.actual_minutes - d.promised_minutes >= 20 THEN '中'
        ELSE '低'
    END AS follow_up_priority
FROM delivery d
JOIN orders o ON d.order_id = o.order_id
JOIN merchants m ON o.merchant_id = m.merchant_id
WHERE o.status = 'refunded'
   OR d.actual_minutes >= d.promised_minutes * 1.5
   OR (d.actual_minutes > d.promised_minutes AND d.actual_minutes - d.promised_minutes >= 20)
ORDER BY delay_minutes DESC, d.actual_minutes DESC;

-- @query: delivery_anomaly_summary
SELECT
    CASE
        WHEN o.status = 'refunded' AND d.actual_minutes > d.promised_minutes THEN '退款且超时'
        WHEN d.actual_minutes >= d.promised_minutes * 1.5 THEN '严重超时'
        WHEN d.actual_minutes > d.promised_minutes AND d.actual_minutes - d.promised_minutes >= 20 THEN '明显超时'
        ELSE '已退款'
    END AS anomaly_type,
    COUNT(*) AS orders,
    ROUND(COUNT(*) * 1.0 / (SELECT COUNT(*) FROM delivery), 4) AS share_of_deliveries,
    ROUND(AVG(d.actual_minutes), 1) AS avg_actual_minutes,
    ROUND(AVG(d.actual_minutes - d.promised_minutes), 1) AS avg_delay_minutes
FROM delivery d
JOIN orders o ON d.order_id = o.order_id
WHERE o.status = 'refunded'
   OR d.actual_minutes >= d.promised_minutes * 1.5
   OR (d.actual_minutes > d.promised_minutes AND d.actual_minutes - d.promised_minutes >= 20)
GROUP BY 1
ORDER BY orders DESC;
