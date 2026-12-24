-- A pipeline can mix Python and SQL. The names in ${...} come from the configuration of the pipeline.

CREATE OR REFRESH MATERIALIZED VIEW ${niryat.gold}.assistant_daily (
  event_date DATE COMMENT 'Day in UTC',
  answers BIGINT,
  answered_share DOUBLE COMMENT 'Answers that were neither refused nor a fallback, 0 to 1',
  helpful_share DOUBLE COMMENT 'Share of the ratings that say "helpful"',
  cost_usd DOUBLE,
  CONSTRAINT one_row_per_day EXPECT (event_date IS NOT NULL) ON VIOLATION FAIL UPDATE
)
COMMENT 'How the assistant did, per day.'
AS SELECT
  event_date,
  COUNT(*) AS answers,
  CAST(AVG(CASE WHEN outcome IN ('answered', 'approval', 'clarify') THEN 1 ELSE 0 END) AS DOUBLE) AS answered_share,
  CAST(AVG(CASE WHEN rating IS NOT NULL THEN CASE WHEN rating > 0 THEN 1 ELSE 0 END END) AS DOUBLE) AS helpful_share,
  SUM(cost_usd) AS cost_usd
FROM ${niryat.silver}.answers
GROUP BY event_date;

-- Which products do exporters ask about, by the state they lived in at that time? This needs the history of type 2.
CREATE OR REFRESH MATERIALIZED VIEW ${niryat.gold}.demand_by_state
COMMENT 'Questions per state and product. The state is the one that was valid at the time of the question.'
AS SELECT
  e.state,
  a.product_code AS hs6,
  o.chapter,
  COUNT(*) AS questions,
  COUNT(DISTINCT a.user_ref) AS exporters,
  RANK() OVER (PARTITION BY e.state ORDER BY COUNT(*) DESC) AS rank_in_state
FROM ${niryat.silver}.answers AS a
INNER JOIN ${niryat.silver}.exporters AS e
  ON a.user_ref = e.user_ref
  AND a.event_date >= e.__START_AT
  AND (a.event_date < e.__END_AT OR e.__END_AT IS NULL)
INNER JOIN ${niryat.gold}.opportunity AS o
  ON a.product_code = o.hs6
GROUP BY e.state, a.product_code, o.chapter;
