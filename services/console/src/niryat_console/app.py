"""Navigation. Each page is a file, so one page can fail without the others."""

from importlib.util import find_spec
from pathlib import Path

import streamlit as st

PAGES = Path(__file__).parent / "pages"

st.set_page_config(page_title="NiryatPath console", layout="wide")
pages = [
    st.Page(PAGES / "markets.py", title="Markets", default=True),
    st.Page(PAGES / "evaluation.py", title="Evaluation"),
]
if find_spec("niryat_api"):  # the extra "search"
    pages.insert(1, st.Page(PAGES / "search.py", title="Search laboratory"))
st.navigation(pages).run()
