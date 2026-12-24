-- Where the agreement helps Indian exporters most.
-- Score = 35 % size of the duty cut, 25 % size of the EU market, 20 % proven Indian exports,
--         10 % market growth, 10 % room to grow against the strongest rival.
WITH market AS (
  SELECT
    hs6,
    year,
    value_eur,
    POWER(
      value_eur / NULLIF(FIRST_VALUE(value_eur) OVER (PARTITION BY hs6 ORDER BY year), 0),
      1.0 / NULLIF(year - MIN(year) OVER (), 0)
    ) - 1 AS growth
  FROM eu_imports_hs6
  WHERE partner = 'EXT_EU27_2020'
  QUALIFY year = MAX(year) OVER ()
),
india AS (
  SELECT hs6, value_eur, share, growth, eur_per_kg, supplier_rank
  FROM trade_position
  WHERE partner = 'IN' AND is_latest = 1
),
rival AS (
  -- The strongest competitor among Bangladesh, China, Pakistan, Türkiye and Viet Nam. Who sells nothing is no rival.
  SELECT hs6, partner, share, eur_per_kg
  FROM trade_position
  WHERE partner <> 'IN' AND is_latest = 1 AND value_eur > 0
  QUALIFY ROW_NUMBER() OVER (PARTITION BY hs6 ORDER BY value_eur DESC, partner) = 1
),
signals AS (
  SELECT
    d.hs6,
    d.chapter,
    m.year AS trade_year,
    m.value_eur AS eu_import_eur,
    m.growth AS market_growth,
    COALESCE(i.value_eur, 0) AS india_eur,
    COALESCE(i.share, 0) AS india_share,
    i.growth AS india_growth,
    i.eur_per_kg AS india_eur_per_kg,
    r.partner AS top_rival,
    COALESCE(r.share, 0) AS rival_share,
    r.eur_per_kg AS rival_eur_per_kg,
    d.mfn_pct,
    d.today_pct,
    d.fta_year1_pct,
    d.fta_year5_pct,
    d.cut_year1_pp,
    d.cut_year5_pp,
    d.quota_lines,
    d.is_simple,
    COALESCE(i.value_eur, 0) * d.cut_year1_pp / 100 AS yearly_saving_eur,
    PERCENT_RANK() OVER (ORDER BY m.value_eur) AS size_score,
    PERCENT_RANK() OVER (ORDER BY COALESCE(i.value_eur, 0)) AS presence_score,
    LEAST(GREATEST(d.cut_year1_pp, d.cut_year5_pp * 0.8, 0) / 12, 1) AS duty_score,
    LEAST(GREATEST((COALESCE(m.growth, 0) + 0.1) / 0.3, 0), 1) AS growth_score,
    LEAST(GREATEST(COALESCE(r.share, 0) - COALESCE(i.share, 0), 0) / 0.5, 1) AS headroom_score
  FROM product_duty AS d
  INNER JOIN market AS m
    ON d.hs6 = m.hs6
  LEFT JOIN india AS i
    ON d.hs6 = i.hs6
  LEFT JOIN rival AS r
    ON d.hs6 = r.hs6
),
scored AS (
  SELECT
    *,
    -- As in product_duty: rounded as a DECIMAL, so that every engine gives the same score and the same rank.
    CAST(
      ROUND(
        CAST(
          35 * duty_score + 25 * size_score + 20 * presence_score + 10 * growth_score + 10 * headroom_score
          AS DECIMAL(18, 9)
        ),
        1
      ) AS DOUBLE
    ) AS score
  FROM signals
)
SELECT
  hs6,
  chapter,
  trade_year,
  score,
  ROW_NUMBER() OVER (ORDER BY score DESC, india_eur DESC, hs6) AS overall_rank,
  ROW_NUMBER() OVER (PARTITION BY chapter ORDER BY score DESC, india_eur DESC, hs6) AS chapter_rank,
  ROUND(eu_import_eur) AS eu_import_eur,
  -- As a DECIMAL there is no "minus zero", which DuckDB writes and Databricks does not.
  CAST(ROUND(CAST(market_growth AS DECIMAL(24, 8)), 4) AS DOUBLE) AS market_growth,
  ROUND(india_eur) AS india_eur,
  india_share,
  india_growth,
  india_eur_per_kg,
  top_rival,
  rival_share,
  rival_eur_per_kg,
  mfn_pct,
  today_pct,
  fta_year1_pct,
  fta_year5_pct,
  cut_year1_pp,
  cut_year5_pp,
  CAST(ROUND(CAST(yearly_saving_eur AS DECIMAL(24, 6)), 0) AS DOUBLE) AS yearly_saving_eur,
  quota_lines,
  is_simple,
  CAST(ROUND(CAST(duty_score AS DECIMAL(18, 9)), 3) AS DOUBLE) AS duty_score,
  CAST(ROUND(CAST(size_score AS DECIMAL(18, 9)), 3) AS DOUBLE) AS size_score,
  CAST(ROUND(CAST(presence_score AS DECIMAL(18, 9)), 3) AS DOUBLE) AS presence_score,
  CAST(ROUND(CAST(growth_score AS DECIMAL(18, 9)), 3) AS DOUBLE) AS growth_score,
  CAST(ROUND(CAST(headroom_score AS DECIMAL(18, 9)), 3) AS DOUBLE) AS headroom_score
FROM scored
