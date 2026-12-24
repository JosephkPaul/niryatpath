-- Functions in Unity Catalog. An agent can use them as tools, because the comments say what they do and what goes in.
-- Every caller sees only what they may see: the functions run with the rights of the caller's group on "gold".
USE CATALOG IDENTIFIER(:catalog);
USE SCHEMA IDENTIFIER(:gold);

CREATE OR REPLACE FUNCTION duty_of_product(
  code STRING COMMENT 'HS code with 6 digits, for example 610910 for cotton T-shirts'
)
RETURNS TABLE (
  hs6 STRING COMMENT 'HS code',
  today_pct DOUBLE COMMENT 'Average EU duty today, in percent',
  first_year_pct DOUBLE COMMENT 'Average duty in the first year of the agreement',
  fifth_year_pct DOUBLE COMMENT 'Average duty in the fifth year',
  has_quota BOOLEAN COMMENT 'True if a part of the product is limited by a quota'
)
COMMENT 'EU import duty for a product from India: today and under the India-EU agreement.'
RETURN
  SELECT hs6, today_pct, fta_year1_pct, fta_year5_pct, quota_lines > 0
  FROM product_duty
  WHERE hs6 = REGEXP_REPLACE(code, '[^0-9]', '');

CREATE OR REPLACE FUNCTION best_products(
  chapter_code STRING COMMENT 'HS chapter with 2 digits, for example 61 for knitted clothes',
  how_many INT DEFAULT 5 COMMENT 'Number of products, 20 at most'
)
RETURNS TABLE (hs6 STRING, score DOUBLE, yearly_saving_eur DOUBLE, india_share DOUBLE, top_rival STRING)
COMMENT 'The products of a chapter that gain most from the agreement, best first.'
RETURN
  -- QUALIFY would be shorter, but it does not know the parameters of a function.
  SELECT hs6, score, yearly_saving_eur, india_share, top_rival
  FROM (
    SELECT o.*, ROW_NUMBER() OVER (ORDER BY o.score DESC, o.hs6) AS best
    FROM opportunity AS o
    WHERE o.chapter = chapter_code
  )
  WHERE best <= LEAST(how_many, 20);

-- A small duty calculator. Percent of the customs value, rounded to cents.
CREATE OR REPLACE FUNCTION duty_in_eur(
  customs_value_eur DOUBLE COMMENT 'Value of the goods with freight and insurance, in euro',
  duty_pct DOUBLE COMMENT 'Duty in percent'
)
RETURNS DECIMAL(18, 2)
COMMENT 'The duty in euro for a value and a rate.'
RETURN ROUND(CAST(customs_value_eur AS DECIMAL(24, 6)) * CAST(duty_pct AS DECIMAL(9, 4)) / 100, 2);
