-- Products by the duty they save. running_share answers: how few products make most of the saving?
WITH chosen AS (
  SELECT
    o.hs6,
    COALESCE(n.name, 'HS ' || o.hs6) AS name,
    s.sector,
    o.today_pct,
    o.fta_year1_pct,
    o.india_eur,
    o.india_share,
    o.yearly_saving_eur,
    o.score
  FROM opportunity AS o
  INNER JOIN chapter_summary AS s ON o.chapter = s.chapter
  LEFT JOIN product_names AS n ON o.hs6 = n.hs6
  WHERE o.yearly_saving_eur > 0 AND (:sector = 'All sectors' OR s.sector = :sector)
)
SELECT
  *,
  ROW_NUMBER() OVER (ORDER BY yearly_saving_eur DESC, hs6) AS position,
  SUM(yearly_saving_eur) OVER (ORDER BY yearly_saving_eur DESC, hs6 ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)
    / SUM(yearly_saving_eur) OVER () AS running_share
FROM chosen
ORDER BY position
