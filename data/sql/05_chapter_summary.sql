-- One row per HS chapter, for the dashboard: money saved on today's trade and where it is concentrated.
WITH ranked AS (
  SELECT
    o.*,
    SUM(o.yearly_saving_eur) OVER (PARTITION BY o.chapter) AS chapter_saving,
    SUM(o.yearly_saving_eur) OVER (
      PARTITION BY o.chapter
      ORDER BY o.yearly_saving_eur DESC, o.hs6
      ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS running_saving
  FROM opportunity AS o
)
SELECT
  r.chapter,
  h.name AS chapter_name,
  h.sector,
  COUNT(*) AS products,
  ROUND(SUM(r.eu_import_eur)) AS eu_import_eur,
  ROUND(SUM(r.india_eur)) AS india_eur,
  ROUND(SUM(r.india_eur) / NULLIF(SUM(r.eu_import_eur), 0), 5) AS india_share,
  ROUND(SUM(r.yearly_saving_eur)) AS yearly_saving_eur,
  -- Trade-weighted duty: what Indian exports actually pay on average.
  ROUND(SUM(r.india_eur * r.today_pct) / NULLIF(SUM(r.india_eur), 0), 2) AS today_weighted_pct,
  ROUND(SUM(r.india_eur * r.fta_year1_pct) / NULLIF(SUM(r.india_eur), 0), 2) AS fta_year1_weighted_pct,
  -- How few products make up 80 % of the saving (a Pareto check).
  COUNT(CASE WHEN r.chapter_saving > 0 AND r.running_saving - r.yearly_saving_eur < 0.8 * r.chapter_saving THEN 1 END)
    AS products_for_80_pct
FROM ranked AS r
INNER JOIN hs_chapters AS h
  ON r.chapter = h.chapter
GROUP BY r.chapter, h.name, h.sector
