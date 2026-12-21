"""Navigation. Each page is a file, so one page can fail without the others."""

from pathlib import Path

import streamlit as st

PAGES = Path(__file__).parent / "pages"

st.set_page_config(page_title="NiryatPath console", layout="wide")
st.navigation(
    [
        st.Page(PAGES / "markets.py", title="Markets", default=True),
        st.Page(PAGES / "search.py", title="Search laboratory"),
        st.Page(PAGES / "evaluation.py", title="Evaluation"),
    ]
).run()
