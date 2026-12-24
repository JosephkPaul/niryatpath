-- Where does the money go? List prices from the system tables, so the real bill can be lower.
SELECT
  u.usage_date,
  u.billing_origin_product AS product,
  COALESCE(u.usage_metadata.job_name, u.usage_metadata.dlt_pipeline_id, u.usage_metadata.warehouse_id, 'other') AS what,
  ROUND(SUM(u.usage_quantity), 2) AS dbu,
  ROUND(SUM(u.usage_quantity * p.pricing.effective_list.default), 2) AS usd,
  ROUND(SUM(SUM(u.usage_quantity * p.pricing.effective_list.default)) OVER (ORDER BY u.usage_date), 2) AS usd_so_far
FROM system.billing.usage AS u
INNER JOIN system.billing.list_prices AS p
  ON u.sku_name = p.sku_name
  AND u.cloud = p.cloud
  AND u.usage_start_time >= p.price_start_time
  AND (p.price_end_time IS NULL OR u.usage_start_time < p.price_end_time)
WHERE u.usage_date >= CURRENT_DATE() - INTERVAL 30 DAYS
GROUP BY ALL
ORDER BY u.usage_date DESC, usd DESC;
