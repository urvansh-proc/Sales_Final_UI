"""
Excel-style filters for the Results tables.

Streamlit tables have no filter menu in their column headers, so each table
gets a row of dropdowns above it, one per column worth filtering (NPI, product
name, week ...). Pick one or more values to see only those rows. A column with
a very large number of different values gets a text box instead, where part of
a value, or several values separated by commas, can be typed.
"""

import pandas as pd
import streamlit as st

from backend.formatting import pretty_name

MAX_DROPDOWN = 20_000     # more different values than this: use a text box
FILTERS_PER_ROW = 4


def _labels(series: pd.Series) -> pd.Series:
    """Values as plain text, so 1851978522.0 and 1,851,978,522 do not appear."""
    if pd.api.types.is_numeric_dtype(series):
        try:
            series = series.astype("Int64")
        except (TypeError, ValueError):
            pass
    return series.astype("string").fillna("(blank)").astype(str)


def _sort_key(text: str):
    try:
        return (0, float(text), "")
    except ValueError:
        return (1, 0.0, text.lower())


def filter_columns(df: pd.DataFrame, first_choices: list, limit: int = 8) -> list:
    """
    The columns to filter: the ones given (NPI, product ...) first, then other
    text columns with a few different values (week, channel ...) and flag columns.
    """
    chosen = [c for c in first_choices if c and c in df.columns]
    for c in df.columns:
        if len(chosen) >= limit:
            break
        if c in chosen:
            continue
        s = df[c]
        n = s.nunique(dropna=True)
        if pd.api.types.is_bool_dtype(s) or pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s):
            wanted = 2 <= n <= 40
        elif pd.api.types.is_integer_dtype(s):
            wanted = 2 <= n <= 6
        else:
            wanted = False
        if wanted:
            chosen.append(c)
    return chosen


def apply_filters(df: pd.DataFrame, columns: list, scope: str) -> pd.DataFrame:
    """
    Show a filter for each column above the table and return the matching rows.
    `scope` keeps the filters of one table apart from another and starts them
    empty when the output changes.
    """
    columns = [c for c in columns if c in df.columns]
    if not columns:
        return df

    keep = pd.Series(True, index=df.index)
    for start in range(0, len(columns), FILTERS_PER_ROW):
        cells = st.columns(FILTERS_PER_ROW)
        for cell, col in zip(cells, columns[start:start + FILTERS_PER_ROW]):
            key = f"flt_{scope}_{col}"
            column = df[col]
            if column.nunique(dropna=True) <= MAX_DROPDOWN:
                options = sorted(_labels(pd.Series(column.dropna().unique())).tolist(), key=_sort_key)
                if column.isna().any():
                    options.append("(blank)")
                picked = cell.multiselect(pretty_name(col), options, key=key, placeholder="All")
                if picked:
                    keep &= _labels(column).isin(picked)
            else:
                typed = cell.text_input(pretty_name(col), key=key, placeholder="Type to filter, separate with commas")
                terms = [t.strip().lower() for t in typed.split(",") if t.strip()]
                if terms:
                    text = _labels(column).str.lower()
                    hit = pd.Series(False, index=df.index)
                    for term in terms:
                        hit |= text.str.contains(term, regex=False)
                    keep &= hit

    shown = df[keep]
    if len(shown) != len(df):
        st.caption(f"Showing {len(shown):,} of {len(df):,} rows.")
    return shown
