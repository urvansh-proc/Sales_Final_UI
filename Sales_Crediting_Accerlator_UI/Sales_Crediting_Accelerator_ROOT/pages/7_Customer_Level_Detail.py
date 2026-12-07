"""Step 4 - Customer level detail: the row-level output and the HCPs whose sales were excluded.

The sidebar order is set in backend/ui.py, so this file's number does not decide where the page appears.
"""

from backend.ui import footer, page_title, setup_page

setup_page("Customer level detail", step=4)

import streamlit as st

from backend.config_manager import get_config
from backend.formatting import prettify, reorder_columns
from backend.page_data import hcp_name_lookup, stale_notice
from backend.results_source import load_output
from backend.run_archive import load_saved_rules
from backend.summaries import (
    detect_columns, excluded_hcp_summary, find_npi_column, find_territory_columns, quarter_bounds,
)
from backend.table_filters import apply_filters, filter_columns
from backend.tables import show_table

page_title("Customer level detail", "Row-level crediting output and the HCPs whose sales were excluded.")

output, view_id, saved = load_output(
    "Run the calculation first. The row-level detail and the excluded HCP summary appear here once a run has finished.")

df = output["df"]
mapping = st.session_state.get("column_mapping", {})
found = detect_columns(df, mapping)

if not view_id:
    notice = stale_notice(output)
    if notice:
        st.warning(notice)

rules_used = (load_saved_rules(view_id) if view_id else None) or get_config()
# filters start empty whenever the output changes or another run is opened
scope = f"{view_id or 'latest'}_{output.get('updated_ms')}"

tab_rows, tab_excl = st.tabs(["Row-level detail", "Excluded HCP summary"])

with tab_rows:
    shown = apply_filters(
        df, filter_columns(df, [find_npi_column(df, mapping), found["product"], found["territory"],
                                *find_territory_columns(df)]),
        f"{scope}_rows")
    show_table(prettify(reorder_columns(shown)), key=f"{scope}_rows_table", default_size=100)

with tab_excl:
    st.caption("HCPs whose sales were excluded by the inclusion/exclusion parameters (Specialty, Distribution) "
               "within the crediting quarter.")
    table = excluded_hcp_summary(df, mapping, hcp_name_lookup(),
                                 quarter_bounds(rules_used.get("year"), rules_used.get("quarter")))
    if table is None:
        st.info("The excluded HCP summary needs an eligibility status column, plus an NPI, a product name and a TRX "
                "column in the output, and one of them was not found.")
    elif table.empty:
        st.success("No HCPs were excluded by the inclusion/exclusion parameters in this run.")
    else:
        shown = apply_filters(table, [c for c in table.columns if c != "Excluded TRX"], f"{scope}_excluded")
        show_table(prettify(shown), key=f"{scope}_excluded_table")
        if "Exclusion Reason" not in table.columns:
            st.caption("The output has no exclusion reason column, so the reason is not shown.")

st.write("")
n1, n2 = st.columns([1, 1])
if n1.button("← Back to results", use_container_width=True):
    st.switch_page("pages/3_Results.py")
if n2.button("Continue to QC report →", type="primary", use_container_width=True):
    st.switch_page("pages/4_QC_Report.py")

footer()
