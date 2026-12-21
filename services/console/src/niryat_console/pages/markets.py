"""Which sectors and products gain most, and how concentrated the gain is."""

import altair as alt
import streamlit as st
from niryat_console.warehouse import query, sql_text

INK, ACCENT, GRID = "#1c2b27", "#0b6b57", "#e3e8e5"
SHOWN = 200

st.title("Where the agreement saves duty")
st.caption(
    "Duty that EU buyers would save in the first year of the agreement, if they buy the same Indian goods as in the"
    " latest trade data. An upper estimate: some goods, such as many medicine ingredients, are already free of duty."
)
sectors = query("sectors")
sector = st.selectbox("Sector", ["All sectors", *sectors["sector"]])
products = query("products", sector=sector)

# The whole sector, with the few products whose duty goes up: today's GSP rate is lower than the rate of the agreement.
chosen = sectors if sector == "All sectors" else sectors[sectors["sector"] == sector]
total, most = chosen["yearly_saving_eur"].sum(), int((products["running_share"] < 0.8).sum()) + 1
first, second, third = st.columns(3)
first.metric("Saving per year", f"€{total / 1e6:,.0f} million")
second.metric("Products with a saving", f"{len(products):,}")
third.metric("Products that make 80 % of it", f"{most:,}")

st.subheader("How few products make most of the saving")
line = (
    alt.Chart(products.head(SHOWN))
    .mark_line(color=ACCENT, strokeWidth=2)
    .encode(
        x=alt.X("position:Q", title="Products, largest saving first"),
        y=alt.Y(
            "running_share:Q",
            title="Share of the saving",
            axis=alt.Axis(format="%"),
            scale=alt.Scale(domain=[0, 1]),
        ),
        tooltip=[
            alt.Tooltip("position:Q", title="Products"),
            alt.Tooltip("running_share:Q", title="Share together", format=".0%"),
            alt.Tooltip("name:N", title="Last product added"),
        ],
    )
)
st.altair_chart(
    line.properties(height=260)
    .configure_axis(labelColor=INK, titleColor=INK, gridColor=GRID, domain=False, ticks=False)
    .configure_view(strokeWidth=0),
    width="stretch",
)

st.subheader("Products")
st.dataframe(
    products[
        [
            "position",
            "hs6",
            "name",
            "today_pct",
            "fta_year1_pct",
            "india_eur",
            "yearly_saving_eur",
            "running_share",
        ]
    ],
    hide_index=True,
    column_config={
        "position": "Rank",
        "hs6": "HS code",
        "name": "Product",
        "today_pct": st.column_config.NumberColumn("Duty today", format="%.1f %%"),
        "fta_year1_pct": st.column_config.NumberColumn("Duty in year 1", format="%.1f %%"),
        "india_eur": st.column_config.NumberColumn("EU imports from India", format="euro"),
        "yearly_saving_eur": st.column_config.NumberColumn("Saving per year", format="euro"),
        "running_share": st.column_config.NumberColumn("Share together", format="percent"),
    },
)
with st.expander("SQL of this page"):
    st.code(sql_text("products"), language="sql")
