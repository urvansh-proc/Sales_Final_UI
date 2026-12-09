"""Results: national product, territory and HCP summaries of the latest run, or of a saved run."""

from backend.ui import empty_state, footer, format_time, html, page_title, setup_page

setup_page("Results")

from html import escape

import pandas as pd
import streamlit as st

from backend.config_manager import get_config, period_label
from backend.formatting import prettify
from backend.output_manager import clear_output, refresh_output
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

page_title("Results", "Credit totals by product, territory and HCP. Look these over before distribution.")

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

if not view_id:
    notice = stale_notice(output)
    if notice:
        st.warning(notice)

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
        trx.append(("Total TRX", f"{total_sales:,.0f}"))
        if excl is None:                                 # output has no eligibility status / HCP columns
            trx.append(("Filtered TRX", "-"))
            credits_text = "-" if credited is None else f"{credited.sum():,.0f}"
        else:
            filtered_sales = excl["Excluded TRX"].sum() if len(excl) else 0
            trx.append(("Filtered TRX", f"{filtered_sales:,.0f}"))
            credits_text = f"{total_sales - filtered_sales:,.0f}" if credited is None else f"{credited.sum():,.0f}"
        trx.append(("Total Credits (TRX)", credits_text))

    nrx_kpis = []
    nrx = measure_totals(df, "nrx", quarter)
    if nrx is not None:
        nrx_kpis = [("Total NRX", f"{nrx['total']:,.0f}"),
                    ("Filtered NRX", "-" if nrx["filtered"] is None else f"{nrx['filtered']:,.0f}"),
                    ("Total Credits (NRX)", f"{nrx['credits']:,.0f}")]

    return {
        "products": int(df[found["product"]].nunique()) if found["product"] else None,
        "trx": trx, "nrx": nrx_kpis, "by_product": product_kpis(df, mapping, quarter),
    }


figures = memo("results_figures", output, _figures, extra=(str(quarter),))

# ---- KPIs
period = (saved.get("period") or "-") if view_id else period_label()
info = [("Period", period)]
if figures["products"] is not None:
    info.append(("Products", f"{figures['products']:,}"))
if view_id:
    info.append(("Run finished", format_time(saved.get("end_ms")) if saved.get("end_ms") else output["updated"]))
else:
    info.append(("Last updated", output["updated"]))

for group in (info, figures["trx"], figures["nrx"]):
    if group:
        html('<div class="sc-kpis">' + "".join(
            f'<div class="sc-kpi"><div class="l">{label}</div><div class="v">{value}</div></div>' for label, value in group
        ) + '</div>')

# ---- TRX and NRX figures of each product
by_product = figures["by_product"]
if by_product is not None:
    def _num(value):
        return "-" if pd.isna(value) else f"{value:,.0f}"

    def _cards(row, label):
        names = metric_names(label)
        if names[0] not in row.index:
            return ""
        return ('<div class="sc-kpis">' + "".join(
            f'<div class="sc-kpi"><div class="l">{n}</div><div class="v">{_num(row[n])}</div></div>' for n in names
        ) + '</div>')

    for _, row in by_product.iterrows():
        html(f'<div class="sc-sec"><span class="t">{escape(str(row["Product Name"]))}</span></div>'
             + _cards(row, "TRX") + _cards(row, "NRX"))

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
else:
    a1, a2, _ = st.columns([1, 1, 4])
    if a1.button("Refresh", use_container_width=True):
        refresh_output()
        st.rerun()
    if a2.button("Delete results", use_container_width=True):
        st.session_state["confirm_clear_results"] = True

    if st.session_state.get("confirm_clear_results"):
        st.warning("Delete the output from the Volume? This removes the files in output/latest/ for everyone "
                   "using the app. Uploaded files, mapping, rules and saved runs stay.")
        y, n, _ = st.columns([1, 1, 4])
        if y.button("Yes, delete", type="primary", use_container_width=True):
            st.session_state.pop("confirm_clear_results", None)
            try:
                st.session_state["_results_cleared"] = clear_output()
            except Exception as exc:
                st.error(f"Couldn't delete the results: {exc}")
                st.stop()
            st.rerun()
        if n.button("Cancel", use_container_width=True):
            st.session_state.pop("confirm_clear_results", None)
            st.rerun()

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
            st.info("The HCP summary needs NPI, product name and TRX columns in the output, and at least one is missing.")
        else:
            shown = apply_filters(table, [c for c in table.columns if c not in ("Total TRX", "Total NRX")], f"{scope}_hcp")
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
