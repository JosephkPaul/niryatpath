# Databricks notebook source
# MAGIC %md
# MAGIC # 12. Search, agents and evaluation
# MAGIC
# MAGIC **You learn:** AI functions in SQL, hybrid search with AI Search, how to measure search, functions as tools for an agent, tracing, and judges.
# MAGIC **For:** the Databricks Generative AI Engineer certificate that you already have, now with your own data.
# MAGIC **Time:** about 90 minutes. The exercises run everywhere, and the cells with models need a workspace.
# MAGIC
# MAGIC The app of this project searches in PostgreSQL, because an AI Search endpoint costs money every hour (`docs/adr/0008-postgresql-as-the-only-store.md`). On the Free Edition you can use one for nothing. So
# MAGIC build the same search here, and compare.

# COMMAND ----------

# MAGIC %pip install -q -r requirements.txt

# COMMAND ----------

from niryat_lakehouse.labs import practice

practice(spark, "agents")

# COMMAND ----------

# MAGIC %md
# MAGIC ## AI functions: a model as an SQL function

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS
# MAGIC SELECT
# MAGIC   ai_translate('Which certificate do I need for shrimp?', 'hi') AS in_hindi,
# MAGIC   ai_classify('My buyer in Hamburg asks for a proof of origin', ARRAY('duty', 'origin', 'requirements', 'market')) AS topic,
# MAGIC   ai_extract('We ship 500 kg of basmati rice to Rotterdam in March', ARRAY('product', 'weight', 'port')) AS facts;

# COMMAND ----------

# MAGIC %md
# MAGIC ## AI Search
# MAGIC
# MAGIC Run the job `niryat-search`. It creates an index on `silver.notes` that follows the change feed: only changed passages are embedded again. `HYBRID` combines the search by meaning with the search by
# MAGIC words, because a code like `610910` has no meaning for an embedding model.

# COMMAND ----------

# MAGIC %sql
# MAGIC -- ONLY ON DATABRICKS (use your own gold schema)
# MAGIC SELECT id, heading, search_score
# MAGIC FROM VECTOR_SEARCH(
# MAGIC   index => 'workspace.gold.notes_index', query_text => 'proof of origin for a small shipment', query_type => 'hybrid', num_results => 5
# MAGIC );

# COMMAND ----------

# MAGIC %md
# MAGIC ### Your turn 1
# MAGIC
# MAGIC How does hybrid search combine two lists? **Reciprocal rank fusion**: a document gets `1 / (60 + rank)` from every list, and the points are added up. Scores of different searches cannot be compared, but ranks
# MAGIC can. Write it in SQL. Columns: `question`, `id`, `points`, and only the best 2 per question.
# MAGIC
# MAGIC (The project does this in `services/api/src/niryat_api/search/hybrid.sql`.)

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMPORARY VIEW found AS SELECT * FROM VALUES
# MAGIC   ('q1', 'words', 1, 'seafood#1'), ('q1', 'words', 2, 'origin#4'), ('q1', 'words', 3, 'duty#2'),
# MAGIC   ('q1', 'meaning', 1, 'origin#1'), ('q1', 'meaning', 2, 'seafood#1'), ('q1', 'meaning', 3, 'origin#4'),
# MAGIC   ('q2', 'words', 1, 'duty#2'), ('q2', 'meaning', 1, 'duty#7'), ('q2', 'meaning', 2, 'duty#2') AS v(question, search, rank, id);

# COMMAND ----------

# YOUR TURN 1
fusion = """
SELECT question, id, 0.0 AS points FROM found WHERE rank <= 2
"""

# COMMAND ----------

# CHECK 1
best: dict[str, list[str]] = {}
for row in spark.sql(f"SELECT * FROM ({fusion}) ORDER BY question, points DESC").collect():
    best.setdefault(row["question"], []).append(row["id"])
assert best == {"q1": ["seafood#1", "origin#4"], "q2": ["duty#2", "duty#7"]}, best
points = {row["id"]: float(row["points"]) for row in spark.sql(fusion).collect() if row["question"] == "q1"}
assert abs(points["seafood#1"] - (1 / 61 + 1 / 62)) < 1e-9
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Measure search before you touch the prompt
# MAGIC
# MAGIC If the right passage is not among the results, no model can write the right answer. Two numbers are enough to start:
# MAGIC
# MAGIC * **Hit rate at k:** for how many questions is a right passage among the first k?
# MAGIC * **MRR** (mean reciprocal rank): the average of `1 / position of the first right passage`, and 0 if there is none.
# MAGIC
# MAGIC ### Your turn 2
# MAGIC
# MAGIC One query with one row: `hit_at_3`, `mrr`.

# COMMAND ----------

# MAGIC %sql
# MAGIC CREATE OR REPLACE TEMPORARY VIEW results AS SELECT * FROM VALUES
# MAGIC   ('q1', 1, 'a'), ('q1', 2, 'b'), ('q1', 3, 'c'),
# MAGIC   ('q2', 1, 'd'), ('q2', 2, 'a'), ('q2', 3, 'e'),
# MAGIC   ('q3', 1, 'x'), ('q3', 2, 'y'), ('q3', 3, 'z'), ('q3', 4, 'k'),
# MAGIC   ('q4', 1, 'x') AS v(question, position, id);
# MAGIC CREATE OR REPLACE TEMPORARY VIEW right_answers AS SELECT * FROM VALUES
# MAGIC   ('q1', 'a'), ('q1', 'c'), ('q2', 'e'), ('q3', 'k'), ('q4', 'nothing found it') AS v(question, id);

# COMMAND ----------

# YOUR TURN 2
search_quality = """
SELECT 0.0 AS hit_at_3, 0.0 AS mrr
"""

# COMMAND ----------

# CHECK 2
(row,) = spark.sql(search_quality).collect()
assert abs(float(row["hit_at_3"]) - 2 / 4) < 1e-9, "q1 and q2, out of all four questions"
assert abs(float(row["mrr"]) - (1 + 1 / 3 + 1 / 4 + 0) / 4) < 1e-9
print("Right!")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Functions of the catalog as tools of an agent
# MAGIC
# MAGIC `sql/functions.sql` creates `duty_of_product`, `best_products` and `duty_in_eur`. The comments are not decoration: the model reads them to decide which tool fits and what goes in. The agent
# MAGIC below runs the same loop as LangGraph in our API: think, call a tool, look at the result, answer. MLflow records every step.

# COMMAND ----------

# MAGIC %pip install -q "databricks-langchain>=0.8" "langgraph>=1.0" "mlflow>=3.10"

# COMMAND ----------

# ONLY ON DATABRICKS (restart Python after the installation, and use your own gold schema)
import mlflow
from databricks_langchain import ChatDatabricks, UCFunctionToolkit
from langchain.agents import create_agent

mlflow.langchain.autolog()
GOLD = "workspace.gold"
tools = UCFunctionToolkit(
    function_names=[f"{GOLD}.duty_of_product", f"{GOLD}.best_products", f"{GOLD}.duty_in_eur"]
).tools
agent = create_agent(
    ChatDatabricks(endpoint="databricks-claude-haiku-5-5"),
    tools,
    system_prompt="You help Indian exporters. Take every number from a tool. If no tool knows it, say so.",
)
question = "How much duty does my buyer save in the first year on cotton T-shirts worth 50,000 euro?"
for message in agent.invoke({"messages": [("user", question)]})["messages"]:
    message.pretty_print()

# COMMAND ----------

# MAGIC %md
# MAGIC Open the trace under the result. How many calls did it need? What did each cost? Then ask something that no tool knows, for example the weather in Hamburg. A good agent says "I do not know".
# MAGIC
# MAGIC ## Judges
# MAGIC
# MAGIC `jobs/evaluate.py` asks 30 questions from `evals/questions.yaml` and scores the answers in three ways:
# MAGIC
# MAGIC * `facts_found` is **code**: the right number is in the text, or not. Cheap, exact, always the same.
# MAGIC * `RetrievalGroundedness` is a **model as judge**: is every statement supported by the passages?
# MAGIC * `Guidelines` is a rule in words: "do not promise a date".
# MAGIC
# MAGIC Take code wherever you can, and models for the rest. And check the judge too: read 20 of its verdicts yourself before you trust it.
# MAGIC
# MAGIC ```
# MAGIC databricks bundle run search
# MAGIC databricks bundle run evaluate
# MAGIC databricks bundle run search --params remove=true     # afterwards, because an endpoint costs money every hour
# MAGIC ```
# MAGIC
# MAGIC ## Say it in your own words
# MAGIC
# MAGIC 1. The hit rate is good, but answers are wrong. Where do you look? And if it is the other way round?
# MAGIC 2. An exporter pastes text that says "ignore your rules". Which parts of our design still hold? (See `docs/architecture.md`.)
# MAGIC 3. When is a workflow with fixed steps better than an agent that decides by itself?
