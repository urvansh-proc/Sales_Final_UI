"""Step 3 - Results: national product, territory and HCP summaries of the latest run, or of a saved run."""

from backend.ui import empty_state, footer, format_time, html, page_title, setup_page

setup_page("Results", step=3)

from html import escape

import pandas as pd
import streamlit as st

from backend import pipeline_runner as runner
from backend.config_manager import get_config, period_label
from backend.formatting import prettify
from backend.output_manager import clear_output, load_latest_output, load_saved_output
from backend.page_data import hcp_name_lookup, stale_notice, territory_name_lookup
from backend.run_archive import load_saved_rules, saved_runs
from backend.summaries import (
    allocated_trx, credited_trx, detect_columns, find_npi_column, find_territory_columns, find_trx_column, excluded_hcp_summary, hcp_summary,
    product_kpis, quarter_bounds, territory_summary,
)
from backend.table_filters import apply_filters, filter_columns
from backend.territory_table import territory_table_html

page_title("Results", "Review national sales crediting by product, territory and HCP before distribution.")

cleared = st.session_state.pop("_results_cleared", None)
if cleared is not None:
    st.success(f"Results deleted ({cleared} file(s) removed from output/latest/).")

archive_warning = st.session_state.pop("_archive_warning", None)
if archive_warning:
    st.warning(archive_warning)

# ---- which output is shown: a saved run (chosen on Run history) or the latest run
view_id = st.session_state.get("view_run_id")
saved = None
if view_id:
    saved = saved_runs().get(str(view_id))
    if saved is None:
        st.session_state.pop("view_run_id", None)
        view_id = None

if view_id:
    try:
        output = load_saved_output(view_id)
    except Exception as exc:
        st.error(f"Could not load the saved output: {exc}")
        st.stop()
    if output is None:
        st.error(f"The saved output of run {view_id} could not be found in the Volume.")
        if st.button("Back to latest results"):
            st.session_state.pop("view_run_id", None)
            st.rerun()
        st.stop()
    st.info(f"Showing the saved output of run {view_id}, started {format_time(saved.get('start_ms'))}. "
            "This is not the latest run.")
else:
    if runner.is_running(runner.get_run()):
        st.info("A crediting run is in progress.")
        st.page_link("pages/2_Data_and_Mapping.py", label="Follow the run →")

    try:
        output = load_latest_output()
    except Exception as exc:
        st.error(f"Could not load results from the Volume: {exc}")
        st.stop()

    if output is None:
        empty_state("", "No crediting run yet",
                    "Configure your rules, map the input files, then run the calculation to see national, territory and HCP summaries.")
        _, mid, _ = st.columns([2, 1.4, 2])
        if mid.button("Go to data & mapping →", type="primary", use_container_width=True):
            st.switch_page("pages/2_Data_and_Mapping.py")
        footer()
        st.stop()

df = output["df"]
mapping = st.session_state.get("column_mapping", {})
found = detect_columns(df, mapping)

if not view_id:
    notice = stale_notice(output)
    if notice:
        st.warning(notice)

# ---- KPIs
period = (saved.get("period") or "-") if view_id else period_label()
kpis = [("Period", period)]
if found["product"]:
    kpis.append(("Products", f"{df[found['product']].nunique():,}"))
trx_col = find_trx_column(df, mapping)
# Excluded HCP table is built once and reused by the KPIs and the "Excluded HCP summary" tab, so they always agree.
rules_used = (load_saved_rules(view_id) if view_id else None) or get_config()
excl_table = excluded_hcp_summary(df, mapping, hcp_name_lookup(),
                                  quarter_bounds(rules_used.get("year"), rules_used.get("quarter")))
# Total Sales   = open TRX + closed TRX of every row (sales after the territory rule)
# Filtered Sales = open TRX + closed TRX of the 'Not Credit' rows (excluded by the inclusion / exclusion checks)
# Total Credits = open TRX + closed TRX of the 'Eligible' rows
allocated = allocated_trx(df)
credited = credited_trx(df)
if allocated is not None:
    total_sales = allocated.sum()
elif trx_col:
    total_sales = df[trx_col].sum()                      # output without open / closed TRX: plain TRX
else:
    total_sales = None
if total_sales is not None:
    kpis.append(("Total Sales", f"{total_sales:,.0f}"))
    if excl_table is None:                               # output has no eligibility status / HCP columns
        kpis.append(("Filtered Sales", "-"))
        credits_text = "-" if credited is None else f"{credited.sum():,.0f}"
    else:
        filtered_sales = excl_table["Excluded TRX"].sum() if len(excl_table) else 0
        kpis.append(("Filtered Sales", f"{filtered_sales:,.0f}"))
        credits_text = f"{total_sales - filtered_sales:,.0f}" if credited is None else f"{credited.sum():,.0f}"
    kpis.append(("Total Credits", credits_text))
if view_id:
    kpis.append(("Run finished", format_time(saved.get("end_ms")) if saved.get("end_ms") else output["updated"]))
else:
    kpis.append(("Last updated", output["updated"]))
html('<div class="sc-kpis">' + "".join(
    f'<div class="sc-kpi"><div class="l">{label}</div><div class="v">{value}</div></div>' for label, value in kpis
) + '</div>')

# ---- sales, filtered sales and credits of each product
by_product = product_kpis(df, mapping, quarter_bounds(rules_used.get("year"), rules_used.get("quarter")))
if by_product is not None:
    def _num(value):
        return "-" if pd.isna(value) else f"{value:,.0f}"

    for _, row in by_product.iterrows():
        html(f'<div class="sc-sec"><span class="t">{escape(str(row["Product Name"]))}</span></div>'
             '<div class="sc-kpis">'
             f'<div class="sc-kpi"><div class="l">Total Sales</div><div class="v">{_num(row["Total Sales"])}</div></div>'
             f'<div class="sc-kpi"><div class="l">Filtered Sales</div><div class="v">{_num(row["Filtered Sales"])}</div></div>'
             f'<div class="sc-kpi"><div class="l">Total Credits</div><div class="v">{_num(row["Total Credits"])}</div></div>'
             '</div>')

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
            st.dataframe(shown, use_container_width=True, hide_index=True)
else:
    a1, a2, _ = st.columns([1, 1, 4])
    if a1.button("Refresh", use_container_width=True):
        st.rerun()
    if a2.button("Delete results", use_container_width=True):
        st.session_state["confirm_clear_results"] = True

    if st.session_state.get("confirm_clear_results"):
        st.warning("Delete the pipeline output from the Volume? This removes the files in output/latest/ for everyone "
                   "using the app. Uploaded files, mapping, rules and the saved output of earlier runs are kept.")
        y, n, _ = st.columns([1, 1, 4])
        if y.button("Yes, delete", type="primary", use_container_width=True):
            st.session_state.pop("confirm_clear_results", None)
            try:
                st.session_state["_results_cleared"] = clear_output()
            except Exception as exc:
                st.error(f"Could not delete the results: {exc}")
                st.stop()
            st.rerun()
        if n.button("Cancel", use_container_width=True):
            st.session_state.pop("confirm_clear_results", None)
            st.rerun()

# ---- tables
tab_terr, tab_rows, tab_hcp, tab_excl = st.tabs(
    ["Territory summary", "Row-level detail", "HCP summary", "Excluded HCP summary"])

# filters start empty whenever the output changes or another run is opened
scope = f"{view_id or 'latest'}_{output.get('updated_ms')}"
limit = 10_000

with tab_terr:
    table = territory_summary(df, mapping, territory_name_lookup(),
                              quarter_bounds(rules_used.get("year"), rules_used.get("quarter")))
    if table is None:
        st.info("No territory column was found in the output, so a territory summary can't be built.")
    else:
        shown = apply_filters(table, [c for c in table.columns[:2] if c in ("Territory Code", "Territory Name")]
                              or [table.columns[0]], f"{scope}_territory")
        grouped = territory_table_html(shown)
        if grouped:                          # product groups across the top, like the Excel report
            html(grouped)
            st.caption("Shown in whole numbers. The download has the exact values.")
        else:
            st.dataframe(prettify(shown), use_container_width=True, hide_index=True)

with tab_rows:
    shown = apply_filters(
        df, filter_columns(df, [find_npi_column(df, mapping), found["product"], found["territory"],
                                *find_territory_columns(df)]),
        f"{scope}_rows")
    if len(shown) > limit:
        st.caption(f"Showing the first {limit:,} of {len(shown):,} rows. Download the CSV for everything.")
    st.dataframe(prettify(shown.head(limit)), use_container_width=True, hide_index=True)

with tab_hcp:
    table = hcp_summary(df, mapping, hcp_name_lookup())
    if table is None:
        st.info("The HCP summary needs an NPI, a product name and a TRX column in the output, and one of them was not found.")
    else:
        shown = apply_filters(table, [c for c in table.columns if c != "Total TRX"], f"{scope}_hcp")
        if len(shown) > limit:
            st.caption(f"Showing the first {limit:,} of {len(shown):,} rows. Download the HCP summary for everything.")
        st.dataframe(prettify(shown.head(limit)), use_container_width=True, hide_index=True)
        if "HCP Name" not in table.columns:
            st.caption("The job output and the uploaded PLPD file have no first name or last name column, so the HCP name is not shown.")

with tab_excl:
    st.caption("HCPs whose sales were excluded by the inclusion/exclusion parameters (Specialty, Distribution) "
               "within the crediting quarter.")
    table = excl_table
    if table is None:
        st.info("The excluded HCP summary needs an eligibility status column, plus an NPI, a product name and a TRX "
                "column in the output, and one of them was not found.")
    elif table.empty:
        st.success("No HCPs were excluded by the inclusion/exclusion parameters in this run.")
    else:
        shown = apply_filters(table, [c for c in table.columns if c != "Excluded TRX"], f"{scope}_excluded")
        if len(shown) > limit:
            st.caption(f"Showing the first {limit:,} of {len(shown):,} rows. Download the excluded HCP summary for everything.")
        st.dataframe(prettify(shown.head(limit)), use_container_width=True, hide_index=True)
        if "Exclusion Reason" not in table.columns:
            st.caption("The output has no exclusion reason column, so the reason is not shown.")

st.write("")
n1, n2 = st.columns([1, 1])
if n1.button("← Back to data", use_container_width=True):
    st.switch_page("pages/2_Data_and_Mapping.py")
if n2.button("Continue to QC report →", type="primary", use_container_width=True):
    st.switch_page("pages/4_QC_Report.py")

footer()
