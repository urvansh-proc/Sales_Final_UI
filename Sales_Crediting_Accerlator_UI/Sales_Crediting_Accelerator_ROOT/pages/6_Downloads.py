"""Downloads: export the detail, summaries, QC review and run history."""

from backend.ui import footer, html, page_title, setup_page

setup_page("Downloads")

import streamlit as st

from backend.config_manager import get_config
from backend.page_data import csv_bytes, history_frame, qc_checks, qc_frame, safe_output, safe_runs, stale_notice
from backend.page_data import hcp_name_lookup, territory_name_lookup
from backend.summaries import excluded_hcp_summary, hcp_summary, product_summary, quarter_bounds, territory_summary

page_title("Downloads", "Export the detail, summaries, QC review and run history for your records.")

output = safe_output()
df = output["df"] if output else None
mapping = st.session_state.get("column_mapping", {})
runs = safe_runs(25)

notice = stale_notice(output)
if notice:
    st.warning(notice)

product = None if df is None else product_summary(df, mapping)
hcp = None if df is None else hcp_summary(df, mapping, hcp_name_lookup(), territory_name_lookup())
_cfg = get_config()
territory = None if df is None else territory_summary(
    df, mapping, territory_name_lookup(), quarter_bounds(_cfg.get("year"), _cfg.get("quarter")))
excluded = None if df is None else excluded_hcp_summary(
    df, mapping, hcp_name_lookup(), quarter_bounds(_cfg.get("year"), _cfg.get("quarter")))

items = [
    ("Row-level crediting detail", "Source columns, eligibility status and credit allocation.",
     output["csv_bytes"] if output else None, "crediting_detail.csv"),
    ("National product summary", "Totals by product.",
     None if product is None else csv_bytes(product), "national_product_summary.csv"),
    ("Territory summary", "Total sales, filtered sales and credits of every product, by territory name.",
     None if territory is None else csv_bytes(territory), "territory_summary.csv"),
    ("HCP summary", "Total TRX for each NPI and product, with the NPI first and last name.",
     None if hcp is None else csv_bytes(hcp), "hcp_summary.csv"),
    ("Excluded HCP summary", "HCPs excluded by the inclusion/exclusion parameters, with reason and excluded TRX.",
     None if excluded is None else csv_bytes(excluded), "excluded_hcp_summary.csv"),
    ("QC review report", "Pass and review items for the latest run.",
     csv_bytes(qc_frame(qc_checks(output))) if output else None, "qc_review_report.csv"),
    ("Run history", f"{len(runs)} recent job runs.",
     csv_bytes(history_frame(runs)) if runs else None, "run_history.csv"),
]

for i, (title, desc, data, name) in enumerate(items):
    c1, c2 = st.columns([5, 1.2])
    with c1:
        html(f'<div class="sc-dl"><div><div class="t">{title}</div>'
             f'<div class="d">{desc}</div></div></div>')
    with c2:
        st.write("")
        st.download_button("Download", data if data is not None else b"", name, "text/csv",
                           key=f"dl_{i}", disabled=data is None, use_container_width=True)
    html('<hr class="sc-divider" style="margin:.6rem 0 0">')

if output is None:
    st.info("Row-level detail and summaries are available after a crediting run.")
    if st.button("Start a crediting cycle →", type="primary"):
        st.switch_page("app.py")

footer()
