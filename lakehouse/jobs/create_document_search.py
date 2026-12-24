"""Creates the function ``find_in_documents``: search in the official texts, for people and for the Genie agent.

It is not in ``functions.sql``, because it needs the AI Search index, and a function must name its index as a constant.
"""

from __future__ import annotations

import argparse

from pyspark.sql import SparkSession

parser = argparse.ArgumentParser()
parser.add_argument("--schema", required=True, help="catalog.schema of the table library")
parser.add_argument("--index", required=True, help="catalog.schema.index")
parser.add_argument("--remove", choices=["true", "false"], default="false", help="delete the function")
arguments = parser.parse_args()
spark = SparkSession.builder.getOrCreate()

# A question that names "Article 3.18" gets exactly this article first. The search by meaning does not know numbers.
NAMED = r"LOWER(REGEXP_EXTRACT(question, r'(?i)\b((?:article|annex|appendix)\s+\d+(?:[.-][0-9A-Z]+)+)', 1))"

if arguments.remove == "true":
    spark.sql(f"DROP FUNCTION IF EXISTS {arguments.schema}.find_in_documents")
    print("The function is gone, because its index is gone.")
else:
    spark.sql(f"""
CREATE OR REPLACE FUNCTION {arguments.schema}.find_in_documents(
  question STRING COMMENT 'What to look for, as a full question in English with the important words. Name the article if it is known.'
)
RETURNS TABLE (
  document STRING COMMENT 'Short name of the official document',
  place STRING COMMENT 'Article or annex, with the page of the PDF file if there is one. Cite it.',
  heading STRING COMMENT 'Heading of the article',
  text STRING COMMENT 'The official words. Answer only from them.',
  link STRING COMMENT 'Address of the official document at this place. Give it to the reader.',
  version STRING COMMENT 'Date of this version of the document'
)
COMMENT 'Finds the passages of the India-EU agreement and of EU laws that answer a question: rules of origin, statement on origin, proofs, customs procedures, labels, product safety, food limits, CBAM, deforestation. Use it for every question about a rule.'
RETURN
  WITH named AS (
    SELECT l.id, 1 - 0.001 * ROW_NUMBER() OVER (ORDER BY l.id) AS points
    FROM {arguments.schema}.library AS l
    WHERE {NAMED} <> '' AND RLIKE(LOWER(l.place), CONCAT('^', REPLACE({NAMED}, '.', '[.]'), '(,|$)'))
  ),
  found AS (
    SELECT id, search_score - 10 AS points
    FROM VECTOR_SEARCH(index => '{arguments.index}', query_text => question, query_type => 'hybrid', num_results => 10)
  ),
  -- The index also holds old versions of a text. The join with library keeps the valid ones and takes the words from there.
  best AS (SELECT id, MAX(points) AS points FROM (TABLE named UNION ALL TABLE found) GROUP BY id)
  SELECT l.short_title, l.place, l.heading, l.text, l.link, l.version
  FROM best INNER JOIN {arguments.schema}.library AS l USING (id)
  QUALIFY ROW_NUMBER() OVER (ORDER BY best.points DESC) <= 12
""")
    print(f"{arguments.schema}.find_in_documents is ready.")
