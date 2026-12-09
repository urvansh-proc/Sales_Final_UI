"""
Tables for the Results pages: HTML tables with centred headings and values, a sort control and paging.

st.dataframe cannot centre its cells, so the app draws its own table. `show_table` is the one call
the pages use; `table_html` builds the markup (no Streamlit needed).
"""

import math
import re
from html import escape

import pandas as pd
import streamlit as st

_MEASURE = re.compile(r"(trx|sales|credit|total|rows|excluded|count)", re.I)
_PLAIN = re.compile(r"(npi|(^|[^a-z])id($|[^a-z])|zip|code|week|year|quarter|flag|date|split)", re.I)
PAGE_SIZES = [25, 50, 100, 250, 500]


def _formatter(series: pd.Series, name: str):
    """Function that turns one value of the column into text."""
    if pd.api.types.is_bool_dtype(series):
        return lambda v: "-" if pd.isna(v) else ("Yes" if v else "No")
    if pd.api.types.is_numeric_dtype(series):
        grouped = bool(_MEASURE.search(str(name))) and not _PLAIN.search(str(name))   # 1,234 for TRX; 1851978522 for NPI

        def number(v):
            if pd.isna(v):
                return "-"
            v = float(v)
            if v.is_integer():
                return f"{int(v):,}" if grouped else str(int(v))
            text = f"{v:,.2f}" if grouped else f"{v:.2f}"
            return text.rstrip("0").rstrip(".")
        return number

    def text(v):
        value = "" if pd.isna(v) else str(v).strip()
        return value or "-"
    return text


def table_html(df: pd.DataFrame, links: dict | None = None) -> str:
    """HTML of `df`. `links` = {column: link text}: the column holds URLs, shown as a link with that text."""
    links = links or {}
    columns = list(df.columns)
    formats = {c: _formatter(df[c], c) for c in columns}
    numeric = {c for c in columns if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])}
    head = "".join(f"<th>{escape(str(c))}</th>" for c in columns)
    rows = []
    for record in df.itertuples(index=False, name=None):
        cells = []
        for c, value in zip(columns, record):
            if c in links:
                url = "" if pd.isna(value) else str(value).strip()
                cells.append(f'<td><a href="{escape(url, quote=True)}" target="_blank" rel="noopener">{escape(links[c])}</a></td>'
                             if url.lower().startswith(("http://", "https://")) else '<td class="dim">-</td>')
                continue
            shown = formats[c](value)
            css = " ".join(x for x in ("num" if c in numeric else "", "dim" if shown == "-" else "") if x)
            cells.append(f'<td class="{css}">{escape(shown)}</td>' if css else f"<td>{escape(shown)}</td>")
        rows.append(f"<tr>{''.join(cells)}</tr>")
    return f'<div class="sc-tbl"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _sorted(df: pd.DataFrame, column: str, ascending: bool) -> pd.DataFrame:
    try:
        return df.sort_values(column, ascending=ascending, kind="stable", na_position="last")
    except TypeError:                                   # mixed text and numbers
        return df.iloc[df[column].astype(str).sort_values(ascending=ascending, kind="stable").index.map(df.index.get_loc)]


def show_table(df: pd.DataFrame, key: str, links: dict | None = None, default_size: int = 50, sortable: bool = True) -> None:
    """
    Draw `df` as a centred table with "Sort by", "Rows per page" and "Page" controls
    (the controls that are not needed for a small table are left out). `key` keeps the controls of one table apart.
    """
    from backend.ui import html

    if df is None or df.empty:
        st.caption("Nothing to show here.")
        return
    n = len(df)
    paged = n > PAGE_SIZES[0]
    if sortable and n > 1 or paged:
        c_sort, c_order, c_size, c_page = st.columns([2.2, 1.3, 1.2, 1])
    if sortable and n > 1:
        choice = c_sort.selectbox("Sort by", ["Default order"] + [str(c) for c in df.columns], key=f"{key}_sort")
        order = c_order.selectbox("Order", ["Descending", "Ascending"], key=f"{key}_order", disabled=choice == "Default order")
        if choice != "Default order":
            df = _sorted(df, choice, order == "Ascending")

    size, page, pages = n, 1, 1
    if paged:
        size = c_size.selectbox("Rows per page", PAGE_SIZES, index=PAGE_SIZES.index(default_size), key=f"{key}_size")
        pages = max(1, math.ceil(n / size))
        page_key = f"{key}_page"
        if st.session_state.get(page_key, 1) > pages:   # a filter shrank the table below the page that was open
            st.session_state[page_key] = 1
        if pages > 1:
            page = int(c_page.number_input("Page", min_value=1, max_value=pages, step=1, key=page_key))

    first = (page - 1) * size
    html(table_html(df.iloc[first:first + size], links))
    if paged:
        st.caption(f"Showing rows {first + 1:,} to {min(first + size, n):,} of {n:,} (page {page} of {pages})")
