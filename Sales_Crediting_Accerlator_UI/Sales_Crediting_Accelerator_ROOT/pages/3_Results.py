"""Results: national product, territory and HCP summaries of the latest run, or of a saved run."""

from backend.ui import empty_state, footer, format_time, html, page_title, setup_page

setup_page("Results")

from html import escape

import pandas as pd
import streamlit as st

from backend.config_manager import get_config, period_label
from backend.formatting import prettify
from backend.results_source import load_output
from backend.tables import show_table
from backend.page_data import hcp_name_lookup, memo, stale_notice, territory_name_lookup
from backend.run_archive import load_saved_rules
from backend.summaries import (
    allocated_trx, credited_trx, detect_columns, find_trx_column, excluded_hcp_summary, hcp_summary,
    measure_totals, metric_names, product_kpis, quarter_bounds, territory_summary,
)
from backend.table_filters import apply_filters
from backend.territory_table import territory_table_html

page_title("Results")

cleared = st.session_state.pop("_results_cleared", None)
if cleared is not None:
    st.success(f"Results cleared. {cleared} file(s) removed from output/latest/.")

archive_warning = st.session_state.pop("_archive_warning", None)
if archive_warning:
    st.warning(archive_warning)

# ---- which output is shown: a saved run (chosen on Run history) or the latest run
output, view_id, saved = load_output(
    "Once you've set the business rules and run the calculation, the national, territory and HCP summaries show up here.")

df = output["df"]
mapping = st.session_state.get("column_mapping", {})

rules_used = (load_saved_rules(view_id) if view_id else None) or get_config()
quarter = quarter_bounds(rules_used.get("year"), rules_used.get("quarter"))


def _figures() -> dict:
    """Everything the KPI cards need. Built once per output, then reused on every rerun."""
    found = detect_columns(df, mapping)
    trx_col = find_trx_column(df, mapping)
    # Excluded HCP table is built once and reused by the KPIs, so they always agree.
    excl = excluded_hcp_summary(df, mapping, hcp_name_lookup(), quarter)
    # Total TRX     = open TRX + closed TRX of every row (sales after the territory rule)
    # Filtered TRX  = open TRX + closed TRX of the 'Not Credit' rows (excluded by the inclusion / exclusion checks)
    # Total Credits = open TRX + closed TRX of the 'Eligible' rows
    # The NRX figures are the same three, taken from the open / closed NRX columns.
    allocated = allocated_trx(df)
    credited = credited_trx(df)
    if allocated is not None:
        total_sales = allocated.sum()
    elif trx_col:
        total_sales = df[trx_col].sum()                  # output without open / closed TRX: plain TRX
    else:
        total_sales = None

    trx = []
    if total_sales is not None:
        trx.append(("Total TRx", f"{total_sales:,.0f}"))
        if excl is None:                                 # output has no eligibility status / HCP columns
            trx.append(("Filtered TRx", "-"))
            credits_text = "-" if credited is None else f"{credited.sum():,.0f}"
        else:
            filtered_sales = excl["Excluded TRx"].sum() if len(excl) else 0
            trx.append(("Filtered TRx", f"{filtered_sales:,.0f}"))
            credits_text = f"{total_sales - filtered_sales:,.0f}" if credited is None else f"{credited.sum():,.0f}"
        trx.append(("Total Credits (TRx)", credits_text))

    nrx_kpis = []
    nrx = measure_totals(df, "nrx", quarter)
    if nrx is not None:
        nrx_kpis = [("Total NRx", f"{nrx['total']:,.0f}"),
                    ("Filtered NRx", "-" if nrx["filtered"] is None else f"{nrx['filtered']:,.0f}"),
                    ("Total Credits (NRx)", f"{nrx['credits']:,.0f}")]

    # the same figures as plain numbers (total, filtered, credits) for the summary and the detail table
    num = {}
    if total_sales is not None:
        if excl is None:
            f_trx = None
            c_trx = None if credited is None else float(credited.sum())
        else:
            f_trx = float(excl["Excluded TRx"].sum()) if len(excl) else 0.0
            c_trx = float(total_sales - f_trx) if credited is None else float(credited.sum())
        num["TRX"] = (float(total_sales), f_trx, c_trx)
    if nrx is not None:
        num["NRX"] = (float(nrx["total"]), None if nrx["filtered"] is None else float(nrx["filtered"]),
                      float(nrx["credits"]))

    return {
        "products": int(df[found["product"]].nunique()) if found["product"] else None,
        "trx": trx, "nrx": nrx_kpis, "num": num, "by_product": product_kpis(df, mapping, quarter),
    }


figures = memo("results_figures", output, _figures, extra=(str(quarter),))

by_product = figures["by_product"]
MEASURES = (("TRX", "TRx"), ("NRX", "NRx"))
SEG_COLORS = ["#0b1b3f", "#5bc0eb", "#2f6fd6", "#9fb8e8", "#7a8aa8", "#c9d6ee"]
FILTERED_COLOR, OTHER_COLOR = "#e0793a", "#b8c0cc"


def _n(value) -> str:
    return "-" if value is None or pd.isna(value) else f"{value:,.0f}"


def _product_values(row, measure: str):
    """(total, filtered, credits) of one product for TRX or NRX, or None when the output has no such figures."""
    names = metric_names(measure)
    if row is None or names[0] not in row.index:
        return None
    return tuple(row[n] for n in names)


def _split_block(measure: str, label: str) -> str:
    """Big credit total of one measure, a bar split by product and a legend with each product's share."""
    totals = figures["num"].get(measure)
    if totals is None or totals[2] is None:
        return ""
    parts = []
    if by_product is not None:
        for _, row in by_product.iterrows():
            vals = _product_values(row, measure)
            if vals is not None and not pd.isna(vals[2]) and vals[2] > 0:
                parts.append((str(row["Product Name"]), float(vals[2])))
    colors = [SEG_COLORS[i % len(SEG_COLORS)] for i in range(len(parts))]
    # the bar is the whole Total: credits of each product, then what the filters removed
    total, filtered, credits = totals
    if filtered is not None and filtered > 0:
        parts.append(("Filtered", filtered))
        colors.append(FILTERED_COLOR)
    rest = total - credits - (filtered or 0)
    if rest > 0.5:                                  # in the total, but neither credited nor filtered
        parts.append(("Not credited (other)", rest))
        colors.append(OTHER_COLOR)
    whole = sum(v for _, v in parts)
    bar = legend = ""
    if whole > 0:
        bar = '<div class="sc-bar">' + "".join(
            f'<span style="width:{v / whole * 100:.2f}%;background:{colors[i]}"></span>'
            for i, (_, v) in enumerate(parts)) + "</div>"
        legend = '<div class="sc-legend">' + "".join(
            f'<div><i style="background:{colors[i]}"></i>{escape(n)}'
            f'<b>{v:,.0f} · {v / whole * 100:.1f}%</b></div>' for i, (n, v) in enumerate(parts)) + "</div>"
    return (f'<div><div class="m">{label} credits</div><div class="big">{_n(totals[2])}</div>'
            f'<div class="m">out of {_n(totals[0])} total {label}</div>{bar}{legend}</div>')


blocks = "".join(_split_block(m, lab) for m, lab in MEASURES)
if blocks:
    html('<div class="sc-eyebrow">Total credits, all products</div><div class="sc-split">' + blocks + "</div>")


def _detail_table() -> str:
    groups = [("All products", {m: figures["num"].get(m) for m, _ in MEASURES})]
    if by_product is not None:
        for _, row in by_product.iterrows():
            groups.append((str(row["Product Name"]), {m: _product_values(row, m) for m, _ in MEASURES}))
    out = ['<table class="sc-dt"><thead><tr><th>Measure</th><th>Total</th><th>Filtered</th><th>Credits</th></tr></thead><tbody>']
    for name, vals in groups:
        out.append(f'<tr class="g"><td colspan="4">{escape(name)}</td></tr>')
        for m, lab in MEASURES:
            v = vals.get(m)
            if v is not None:
                out.append(f"<tr><td>{lab}</td><td>{_n(v[0])}</td><td>{_n(v[1])}</td><td>{_n(v[2])}</td></tr>")
    return "".join(out) + "</tbody></table>"


html('<div class="sc-eyebrow">Detail by product</div>' + _detail_table())

# ---- actions
if view_id:
    b1, b2, _ = st.columns([1.4, 1.4, 3.2])
    if b1.button("Back to latest results", type="primary", use_container_width=True):
        st.session_state.pop("view_run_id", None)
        st.rerun()
    if b2.button("Back to run history", use_container_width=True):
        st.switch_page("pages/5_Run_History.py")

    rules = load_saved_rules(view_id)
    if rules:
        with st.expander("Rules used for this run"):
            shown = pd.DataFrame(
                [{"Rule": str(k).replace("_", " ").capitalize(),
                  "Value": ", ".join(map(str, v)) if isinstance(v, list) else str(v)} for k, v in rules.items()]
            )
            show_table(shown, key="rules_used", sortable=False)

# filters start empty whenever the output changes or another run is opened
scope = f"{view_id or 'latest'}_{output.get('updated_ms')}"


# ---- tables (row-level detail and the excluded HCP summary are on the Customer level detail page).
# A fragment: picking a filter, a sort or a page only redraws the tables, not the whole page.
@st.fragment
def _tables() -> None:
    tab_terr, tab_hcp = st.tabs(["Territory summary", "HCP summary"])

    with tab_terr:
        table = memo("terr_table", output, lambda: territory_summary(df, mapping, territory_name_lookup(), quarter),
                     extra=(str(quarter),))
        if table is None:
            st.info("The output has no territory column, so there's no territory summary to show.")
        else:
            shown = apply_filters(table, [c for c in table.columns[:2] if c in ("Territory Code", "Territory Name")]
                                  or [table.columns[0]], f"{scope}_territory")
            grouped = territory_table_html(shown)
            if grouped:                      # product groups across the top, like the Excel report
                html(grouped)
                st.caption("Numbers are rounded to whole values here. The download has the exact figures.")
            else:
                show_table(prettify(shown), key=f"{scope}_territory_table")

    with tab_hcp:
        table = memo("hcp_table", output, lambda: hcp_summary(df, mapping, hcp_name_lookup(), territory_name_lookup()))
        if table is None:
            st.info("The HCP summary needs NPI, product name and TRx columns in the output, and at least one is missing.")
        else:
            shown = apply_filters(table, [c for c in table.columns if c not in ("Total TRx", "Total NRx")], f"{scope}_hcp")
            show_table(memo("hcp_pretty", output, lambda: prettify(table)) if shown is table else prettify(shown),
                       key=f"{scope}_hcp_table")
            if "HCP Name" not in table.columns:
                st.caption("HCP names aren't shown because neither the output nor the PLPD file has first and last name columns.")


_tables()

st.write("")
n1, n2 = st.columns([1, 1])
if n1.button("Back to Business rule Configuration", use_container_width=True):
    st.switch_page("app.py")
if n2.button("Continue to customer level detail", type="primary", use_container_width=True):
    st.switch_page("pages/7_Customer_Level_Detail.py")

footer()
