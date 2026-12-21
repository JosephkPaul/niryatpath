-- One row per EU tariff line and agreement year: what an Indian product pays.
--
-- staging_curve says which fraction of the duty is left in each year (from tradecore.staging).
-- The treaty rounds to one decimal with halves going up (Annex 2-A, Section A, paragraph 5). Floating point
-- gets this wrong: 5.7 % x 5/6 is exactly 4.75, which must become 4.8, but in binary it is 4.7499... and
-- becomes 4.7. So the staged duty is worked out in whole hundredths with integer division.
WITH staged AS (
  SELECT
    l.line_id,
    l.code,
    l.hs6,
    l.staging,
    c.agreement_year,
    l.mfn_pct,
    LEAST(l.mfn_pct, l.gsp_pct) AS today_pct,
    CASE
      WHEN c.remaining_num = c.remaining_den THEN l.mfn_pct
      ELSE
        ((2 * CAST(ROUND(l.mfn_pct * 100) AS BIGINT) * c.remaining_num + 10 * c.remaining_den)
          DIV (20 * c.remaining_den)) / 10.0
    END AS staged_pct,
    l.is_simple,
    l.treatment
  FROM tariff_lines_eu AS l
  INNER JOIN staging_curve AS c
    ON l.staging = c.staging
)
SELECT
  line_id,
  code,
  hs6,
  agreement_year,
  mfn_pct,
  today_pct,
  CASE
    WHEN staging = 'TR GSP' THEN today_pct
    -- GSP-B lines keep a lower GSP rate until the end of year 7 (Section C).
    WHEN staging LIKE 'GSP-%' AND agreement_year <= 7 THEN LEAST(staged_pct, today_pct)
    ELSE staged_pct
  END AS fta_pct,
  is_simple,
  treatment
FROM staged
