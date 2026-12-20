-- ============================================================================
-- 业务模块：用户增长、留存、复购与价值分层（DuckDB SQL）
-- “活跃用户”在本项目中定义为所选期间内至少有一笔支付订单的用户（活跃购买用户）。
-- 留存口径：按【首笔支付订单所在自然月】分组，M+k 留存在之后第 k 个自然月
-- 至少再次有一笔支付订单；M0=100%，不是按注册日期计算的注册留存。
-- 所有分母都从用户粒度出发，避免订单明细或多次下单造成重复计数。
-- ============================================================================

-- @query: monthly_acquisition
SELECT
    CAST(DATE_TRUNC('month', signup_date) AS DATE) AS month_start,
    COUNT(*) AS new_users,
    COUNT(*) FILTER (WHERE acquisition_channel = 'organic') AS organic_users,
    COUNT(*) FILTER (WHERE acquisition_channel = 'referral') AS referral_users,
    COUNT(*) FILTER (WHERE acquisition_channel = 'search_ads') AS search_ads_users,
    COUNT(*) FILTER (WHERE acquisition_channel = 'social_ads') AS social_ads_users,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS user_share
FROM users
GROUP BY 1
ORDER BY 1;

-- @query: monthly_active_users
WITH first_paid AS (
    SELECT user_id, CAST(DATE_TRUNC('month', MIN(order_date)) AS DATE) AS cohort_month
    FROM vw_paid_orders
    GROUP BY user_id
),
monthly AS (
    SELECT
        CAST(DATE_TRUNC('month', order_date) AS DATE) AS month_start,
        COUNT(DISTINCT user_id) AS active_buyers,
        COUNT(*) AS paid_orders,
        SUM(original_amount) AS gmv,
        SUM(paid_amount) AS paid_amount
    FROM vw_paid_orders
    GROUP BY 1
),
new_buyers AS (
    SELECT cohort_month AS month_start, COUNT(*) AS new_buyers
    FROM first_paid
    GROUP BY 1
)
SELECT
    m.month_start,
    m.active_buyers,
    COALESCE(n.new_buyers, 0) AS new_buyers,
    m.paid_orders,
    ROUND(m.paid_orders * 1.0 / NULLIF(m.active_buyers, 0), 2) AS orders_per_buyer,
    ROUND(m.gmv, 2) AS gmv,
    ROUND(m.paid_amount, 2) AS paid_amount,
    ROUND(m.paid_amount / NULLIF(m.paid_orders, 0), 2) AS aov,
    ROUND(COALESCE(n.new_buyers, 0) * 1.0 / NULLIF(m.active_buyers, 0), 4) AS new_buyer_share
FROM monthly m
LEFT JOIN new_buyers n ON m.month_start = n.month_start
ORDER BY m.month_start;

-- @query: cohort_retention
WITH first_paid AS (
    SELECT
        user_id,
        CAST(DATE_TRUNC('month', MIN(order_date)) AS DATE) AS cohort_month
    FROM vw_paid_orders
    GROUP BY user_id
),
cohort_sizes AS (
    SELECT cohort_month, COUNT(*) AS cohort_size
    FROM first_paid
    GROUP BY cohort_month
),
monthly_activity AS (
    SELECT DISTINCT user_id, CAST(DATE_TRUNC('month', order_date) AS DATE) AS activity_month
    FROM vw_paid_orders
),
activity_with_cohort AS (
    SELECT
        f.cohort_month,
        a.user_id,
        DATEDIFF('month', f.cohort_month, a.activity_month) AS month_index
    FROM first_paid f
    JOIN monthly_activity a ON f.user_id = a.user_id
),
last_month AS (
    SELECT CAST(DATE_TRUNC('month', MAX(order_date)) AS DATE) AS max_month FROM orders
),
offsets AS (
    SELECT UNNEST([0, 1, 2, 3, 4, 5]) AS month_index
),
observed_cohort_months AS (
    SELECT c.cohort_month, c.cohort_size, o.month_index
    FROM cohort_sizes c
    CROSS JOIN offsets o
    CROSS JOIN last_month lm
    WHERE o.month_index <= DATEDIFF('month', c.cohort_month, lm.max_month)
),
retained AS (
    SELECT cohort_month, month_index, COUNT(DISTINCT user_id) AS retained_users
    FROM activity_with_cohort
    GROUP BY cohort_month, month_index
)
SELECT
    ocm.cohort_month,
    CAST(ocm.cohort_month + INTERVAL (ocm.month_index) MONTH AS DATE) AS activity_month,
    ocm.month_index,
    ocm.cohort_size,
    COALESCE(r.retained_users, 0) AS retained_users,
    ROUND(COALESCE(r.retained_users, 0) * 1.0 / NULLIF(ocm.cohort_size, 0), 4) AS retention_rate
FROM observed_cohort_months ocm
LEFT JOIN retained r
    ON ocm.cohort_month = r.cohort_month AND ocm.month_index = r.month_index
ORDER BY ocm.cohort_month, ocm.month_index;

-- @query: repurchase_summary
WITH buyer_orders AS (
    SELECT user_id, COUNT(*) AS paid_orders, SUM(paid_amount) AS paid_amount
    FROM vw_paid_orders
    GROUP BY user_id
)
SELECT
    COUNT(*) AS paying_users,
    COUNT(*) FILTER (WHERE paid_orders >= 2) AS repeat_buyers,
    ROUND(COUNT(*) FILTER (WHERE paid_orders >= 2) * 1.0 / NULLIF(COUNT(*), 0), 4) AS repurchase_rate,
    ROUND(AVG(paid_orders), 2) AS avg_paid_orders_per_buyer,
    ROUND(AVG(paid_amount), 2) AS avg_paid_amount_per_buyer,
    ROUND(AVG(paid_amount) FILTER (WHERE paid_orders >= 2), 2) AS repeat_buyer_avg_paid_amount,
    ROUND(SUM(paid_amount), 2) AS total_paid_amount,
    ROUND(SUM(paid_amount) FILTER (WHERE paid_orders >= 2) / NULLIF(SUM(paid_amount), 0), 4) AS repeat_buyer_paid_share
FROM buyer_orders;

-- @query: repurchase_by_channel
WITH buyer_orders AS (
    SELECT user_id, COUNT(*) AS paid_orders, SUM(paid_amount) AS paid_amount
    FROM vw_paid_orders
    GROUP BY user_id
)
SELECT
    u.acquisition_channel AS acquisition_channel,
    COUNT(*) AS paying_users,
    COUNT(*) FILTER (WHERE b.paid_orders >= 2) AS repeat_buyers,
    ROUND(COUNT(*) FILTER (WHERE b.paid_orders >= 2) * 1.0 / NULLIF(COUNT(*), 0), 4) AS repurchase_rate,
    ROUND(AVG(b.paid_orders), 2) AS avg_paid_orders_per_buyer,
    ROUND(SUM(b.paid_amount), 2) AS paid_amount,
    ROUND(SUM(b.paid_amount) / NULLIF(SUM(b.paid_orders), 0), 2) AS aov
FROM buyer_orders b
JOIN users u ON b.user_id = u.user_id
GROUP BY u.acquisition_channel
ORDER BY paid_amount DESC;

-- @query: rfm_scores
WITH user_metrics AS (
    SELECT
        user_id,
        COUNT(*) AS paid_orders,
        ROUND(SUM(paid_amount), 2) AS paid_amount,
        MAX(order_date) AS last_paid_date
    FROM vw_paid_orders
    GROUP BY user_id
),
scored AS (
    SELECT
        user_id,
        paid_orders,
        paid_amount,
        last_paid_date,
        NTILE(4) OVER (ORDER BY last_paid_date ASC, user_id ASC) AS r_score,
        NTILE(4) OVER (ORDER BY paid_orders ASC, user_id ASC) AS f_score,
        NTILE(4) OVER (ORDER BY paid_amount ASC, user_id ASC) AS m_score
    FROM user_metrics
),
segmented AS (
    SELECT
        *,
        r_score + f_score + m_score AS rfm_total,
        CASE
            WHEN r_score + f_score + m_score >= 10 THEN '高价值用户'
            WHEN r_score + f_score + m_score >= 8 THEN '潜力成长用户'
            WHEN r_score + f_score + m_score >= 6 THEN '稳定活跃用户'
            ELSE '低活跃待唤醒用户'
        END AS value_segment
    FROM scored
)
SELECT
    s.user_id, u.city, u.age_group, u.income_band, u.acquisition_channel,
    s.r_score, s.f_score, s.m_score, s.rfm_total, s.value_segment,
    s.paid_orders, s.paid_amount, s.last_paid_date,
    DATEDIFF('day', s.last_paid_date, DATE '2025-06-30') AS recency_days
FROM segmented s
JOIN users u ON s.user_id = u.user_id
ORDER BY s.paid_amount DESC;

-- @query: rfm_segment_summary
WITH user_metrics AS (
    SELECT user_id, COUNT(*) AS paid_orders, ROUND(SUM(paid_amount), 2) AS paid_amount, MAX(order_date) AS last_paid_date
    FROM vw_paid_orders
    GROUP BY user_id
),
scored AS (
    SELECT
        user_id, paid_orders, paid_amount, last_paid_date,
        NTILE(4) OVER (ORDER BY last_paid_date ASC, user_id ASC) AS r_score,
        NTILE(4) OVER (ORDER BY paid_orders ASC, user_id ASC) AS f_score,
        NTILE(4) OVER (ORDER BY paid_amount ASC, user_id ASC) AS m_score
    FROM user_metrics
),
segmented AS (
    SELECT *,
        CASE
            WHEN r_score + f_score + m_score >= 10 THEN '高价值用户'
            WHEN r_score + f_score + m_score >= 8 THEN '潜力成长用户'
            WHEN r_score + f_score + m_score >= 6 THEN '稳定活跃用户'
            ELSE '低活跃待唤醒用户'
        END AS value_segment
    FROM scored
)
SELECT
    value_segment,
    COUNT(*) AS users,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS user_share,
    ROUND(AVG(paid_orders), 2) AS avg_paid_orders,
    ROUND(AVG(paid_amount), 2) AS avg_paid_amount,
    ROUND(AVG(r_score), 2) AS avg_r_score,
    ROUND(AVG(f_score), 2) AS avg_f_score,
    ROUND(AVG(m_score), 2) AS avg_m_score,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(paid_amount) / SUM(SUM(paid_amount)) OVER (), 4) AS paid_amount_share
FROM segmented
GROUP BY value_segment
ORDER BY paid_amount DESC;

-- @query: user_lifecycle_summary
-- 以观察期末 2025-06-30 为截面，根据首购后购买次数与最近一次购买距今天数划分：
--   新客首购：近30天有购买且累计仅1笔
--   成熟高活：近14天有购买且累计>=4笔
--   稳定活跃：近30天有购买且不满足以上两类
--   流失预警：超过30天未购买
WITH user_stats AS (
    SELECT
        user_id,
        COUNT(*) AS paid_orders,
        SUM(paid_amount) AS paid_amount,
        MIN(order_date) AS first_paid_date,
        MAX(order_date) AS last_paid_date,
        DATEDIFF('day', MAX(order_date), DATE '2025-06-30') AS recency_days
    FROM vw_paid_orders
    GROUP BY user_id
),
classified AS (
    SELECT
        *,
        CASE
            WHEN recency_days >= 30 THEN '流失预警'
            WHEN paid_orders = 1 THEN '新客首购'
            WHEN recency_days <= 14 AND paid_orders >= 4 THEN '成熟高活'
            ELSE '稳定活跃'
        END AS lifecycle_stage
    FROM user_stats
)
SELECT
    lifecycle_stage,
    COUNT(*) AS users,
    ROUND(COUNT(*) * 1.0 / SUM(COUNT(*)) OVER (), 4) AS user_share,
    ROUND(AVG(paid_orders), 2) AS avg_paid_orders,
    ROUND(AVG(paid_amount), 2) AS avg_paid_amount,
    ROUND(AVG(recency_days), 1) AS avg_recency_days,
    ROUND(SUM(paid_amount), 2) AS paid_amount,
    ROUND(SUM(paid_amount) / SUM(SUM(paid_amount)) OVER (), 4) AS paid_amount_share
FROM classified
GROUP BY lifecycle_stage
ORDER BY paid_amount DESC;

-- @query: top_high_value_users
-- 高价值用户：RFM 总分 >= 10（三个维度各为1-4分）；输出前100名供运营定向触达。
WITH user_metrics AS (
    SELECT user_id, COUNT(*) AS paid_orders, ROUND(SUM(paid_amount), 2) AS paid_amount, MAX(order_date) AS last_paid_date
    FROM vw_paid_orders
    GROUP BY user_id
),
scored AS (
    SELECT
        user_id, paid_orders, paid_amount, last_paid_date,
        NTILE(4) OVER (ORDER BY last_paid_date ASC, user_id ASC) AS r_score,
        NTILE(4) OVER (ORDER BY paid_orders ASC, user_id ASC) AS f_score,
        NTILE(4) OVER (ORDER BY paid_amount ASC, user_id ASC) AS m_score
    FROM user_metrics
)
SELECT
    s.user_id, u.city, u.acquisition_channel,
    s.paid_orders, s.paid_amount, s.last_paid_date,
    s.r_score, s.f_score, s.m_score, s.r_score + s.f_score + s.m_score AS rfm_total
FROM scored s
JOIN users u ON s.user_id = u.user_id
WHERE s.r_score + s.f_score + s.m_score >= 10
ORDER BY s.paid_amount DESC, s.paid_orders DESC
LIMIT 100;
