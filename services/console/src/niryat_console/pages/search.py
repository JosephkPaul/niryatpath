"""Shows what each step of the search does with a question."""

from dataclasses import asdict

import pandas as pd
import streamlit as st
from niryat_console.laboratory import laboratory

st.title("Search laboratory")
st.write(
    "The assistant finds notes in three steps. **Words** (BM25) finds rare terms and codes. **Meaning** (vectors) finds"
    " other wordings. Both lists are joined by rank, and a small model then reads question and note together."
)
question = st.text_input("Question", "Do I need a certificate for wooden furniture?", max_chars=300)
if question.strip():
    result = laboratory().explain(question.strip())
    if result.corrected != question.strip():
        st.info(f"Searched for: {result.corrected}")
    st.dataframe(
        pd.DataFrame([asdict(row) for row in result.rows]),
        hide_index=True,
        column_order=["final", "note", "heading", "by_words", "by_meaning", "together", "relevance"],
        column_config={
            "final": "Final rank",
            "note": "Note",
            "heading": "Section",
            "by_words": "Rank by words",
            "by_meaning": "Rank by meaning",
            "together": "Rank of both",
            "relevance": st.column_config.NumberColumn("Score of the model", format="%.1f"),
        },
    )
    st.caption(" · ".join(f"{step}: {seconds * 1000:,.0f} ms" for step, seconds in result.seconds.items()))
    st.write(
        "An empty rank means that this search did not find the note. The assistant treats a score above 3.9 as a clear"
        " answer and a score below -9 as unrelated."
    )
