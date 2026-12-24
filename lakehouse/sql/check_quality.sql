-- How many rows did the last update of the pipeline drop? Its event log knows. The job reads the first row of the result.
-- One statement only, because the next task takes the result of this file.
WITH events AS (
  SELECT timestamp, event_type, origin.update_id AS update_id, details
  FROM IDENTIFIER(:events)
),
last_update AS (
  SELECT MAX_BY(update_id, timestamp) AS update_id
  FROM events
  WHERE event_type = 'create_update'
),
expectations AS (
  SELECT EXPLODE(
    FROM_JSON(
      details:flow_progress.data_quality.expectations,
      'ARRAY<STRUCT<name: STRING, dataset: STRING, passed_records: BIGINT, failed_records: BIGINT>>'
    )
  ) AS rule
  FROM events
  WHERE event_type = 'flow_progress' AND update_id = (SELECT update_id FROM last_update)
)
SELECT
  COALESCE(SUM(rule.failed_records), 0) AS broken_rows,
  ROUND(
    100 * COALESCE(SUM(rule.failed_records), 0) / GREATEST(COALESCE(SUM(rule.passed_records + rule.failed_records), 0), 1),
    2
  ) AS broken_percent
FROM expectations
