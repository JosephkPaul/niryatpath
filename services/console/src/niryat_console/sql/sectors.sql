-- One row per sector with its share of the whole saving.
SELECT
  sector,
  SUM(products) AS products,
  SUM(india_eur) AS india_eur,
  SUM(yearly_saving_eur) AS yearly_saving_eur,
  SUM(yearly_saving_eur) / SUM(SUM(yearly_saving_eur)) OVER () AS share_of_saving
FROM chapter_summary
GROUP BY sector
ORDER BY yearly_saving_eur DESC
