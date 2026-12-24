"""Compares evaluation runs and shows the answers that failed."""

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

FOLDER = Path(os.environ.get("NIRYAT_EVALS_DIR", "evals/reports"))

st.title("Evaluation")
runs = {
    path.stem: json.loads(path.read_text(encoding="utf-8"))
    for path in sorted(FOLDER.glob("*.json"), reverse=True)
}
if not runs:
    st.info("There are no results yet. Run: niryat evaluate --name my-run --out evals/reports")
    st.stop()

st.subheader("Measures")
numbers = pd.DataFrame({name: run["numbers"] for name, run in runs.items()})
numbers.index = [str(name).replace("_", " ") for name in numbers.index]
st.dataframe(numbers.round(3))

name = st.selectbox("Run", list(runs))
run = runs[name]
st.caption(f"Made {run['made']}. " + ", ".join(f"{key}: {value}" for key, value in run["setup"].items()))
failed = [row for row in run["results"] if not row["passed"]]
visible = [row for row in failed if row["split"] == "dev"]
st.subheader(f"{len(failed)} failed questions")
if len(failed) > len(visible):
    st.write(
        f"{len(failed) - len(visible)} of them are test questions. Their text stays hidden, so that nobody tunes the"
        " prompts for them."
    )
for row in visible:
    with st.expander(row["id"]):
        st.write(row["answer"])
        st.write({"missing": row["missing"], "forbidden": row["forbidden"], "topics": row["topics"]})
