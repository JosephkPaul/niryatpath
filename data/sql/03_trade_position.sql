-- Market share, rank and growth for each supplier of each product.
WITH world AS (
  SELECT hs6, year, value_eur AS eu_import_eur
  FROM eu_imports_hs6
  WHERE partner = 'EXT_EU27_2020'
),
suppliers AS (
  SELECT
    t.hs6,
    t.partner,
    t.year,
    t.value_eur,
    w.eu_import_eur,
    t.value_eur / NULLIF(w.eu_import_eur, 0) AS share,
    t.value_eur / NULLIF(t.quantity_100kg * 100, 0) AS eur_per_kg,
    ROW_NUMBER() OVER (PARTITION BY t.hs6, t.year ORDER BY t.value_eur DESC, t.partner) AS supplier_rank,
    MAX(t.year) OVER () AS latest_year,
    MIN(t.year) OVER () AS first_year
  FROM eu_imports_hs6 AS t
  INNER JOIN world AS w
    ON t.hs6 = w.hs6
    AND t.year = w.year
  WHERE t.partner <> 'EXT_EU27_2020'
)
SELECT
  hs6,
  partner,
  year,
  value_eur,
  -- Rounded as a DECIMAL, as in product_duty.
  CAST(ROUND(CAST(share AS DECIMAL(18, 9)), 5) AS DOUBLE) AS share,
  CAST(ROUND(CAST(eur_per_kg AS DECIMAL(24, 8)), 2) AS DOUBLE) AS eur_per_kg,
  supplier_rank,
  CAST(
    ROUND(CAST(share - LAG(share) OVER (PARTITION BY hs6, partner ORDER BY year) AS DECIMAL(18, 9)), 5) AS DOUBLE
  ) AS share_change,
  -- Compound yearly growth since the first year in the data.
  CAST(
    ROUND(
      CAST(
        POWER(
          value_eur / NULLIF(FIRST_VALUE(value_eur) OVER (PARTITION BY hs6, partner ORDER BY year), 0),
          1.0 / NULLIF(year - first_year, 0)
        ) - 1 AS DECIMAL(24, 8)
      ),
      4
    ) AS DOUBLE
  ) AS growth,
  CASE WHEN year = latest_year THEN 1 ELSE 0 END AS is_latest
FROM suppliers
