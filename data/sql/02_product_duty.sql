-- Duty per HS6 product. HS6 is the level at which customs data and India's codes agree;
-- the EU splits it further, so we average its lines and keep the spread visible.
--
-- An average is a binary number: 2.465 is stored as 2.46499... One engine rounds that to 2.46 and another to 2.47.
-- As a DECIMAL it is exactly 2.465, and every engine rounds the half up.
WITH per_product AS (
  SELECT
    hs6,
    COUNT(DISTINCT line_id) AS eu_lines,
    COUNT(DISTINCT CASE WHEN treatment = 'duty_free' THEN line_id END) AS free_on_day_one,
    COUNT(DISTINCT CASE WHEN treatment = 'quota' THEN line_id END) AS quota_lines,
    CAST(ROUND(CAST(AVG(mfn_pct) AS DECIMAL(18, 6)), 2) AS DOUBLE) AS mfn_pct,
    CAST(ROUND(CAST(AVG(today_pct) AS DECIMAL(18, 6)), 2) AS DOUBLE) AS today_pct,
    CAST(ROUND(CAST(AVG(CASE WHEN agreement_year = 1 THEN fta_pct END) AS DECIMAL(18, 6)), 2) AS DOUBLE) AS fta_year1_pct,
    CAST(ROUND(CAST(AVG(CASE WHEN agreement_year = 5 THEN fta_pct END) AS DECIMAL(18, 6)), 2) AS DOUBLE) AS fta_year5_pct,
    CAST(ROUND(CAST(AVG(CASE WHEN agreement_year = 8 THEN fta_pct END) AS DECIMAL(18, 6)), 2) AS DOUBLE) AS fta_year8_pct,
    MAX(CASE WHEN agreement_year = 1 THEN fta_pct END) AS fta_year1_max_pct,
    MIN(is_simple) AS is_simple
  FROM duty_timeline
  GROUP BY hs6
)
SELECT
  p.*,
  SUBSTRING(p.hs6, 1, 2) AS chapter,
  ROUND(p.today_pct - p.fta_year1_pct, 2) AS cut_year1_pp,
  ROUND(p.today_pct - p.fta_year5_pct, 2) AS cut_year5_pp
FROM per_product AS p
