"""Downloads: export the detail, summaries, QC review and run history."""

from backend.ui import footer, html, page_title, setup_page

setup_page("Downloads")

import streamlit as st

from backend.config_manager import get_config
from backend.page_data import csv_bytes, history_frame, qc_checks, qc_frame, safe_output, safe_runs, stale_notice
from backend.page_data import hcp_name_lookup, memo, territory_name_lookup
from backend.summaries import excluded_hcp_summary, hcp_summary, product_summary, quarter_bounds, territory_summary

page_title("Downloads", "Download the detail, summaries, QC review and run history as CSV files.")

output = safe_output()
df = output["df"] if output else None
mapping = st.session_state.get("column_mapping", {})
runs = safe_runs(25)

notice = stale_notice(output)
if notice:
    st.warning(notice)

_cfg = get_config()
_quarter = quarter_bounds(_cfg.get("year"), _cfg.get("quarter"))


def _csv(name, build):
    """CSV bytes of one summary, built once per output (the Results pages share the same tables)."""
    if df is None:
        return None
    table = memo(name, output, build, extra=(str(_quarter),))
    return None if table is None else memo(f"{name}_csv", output, lambda: csv_bytes(table), extra=(str(_quarter),))


product = _csv("product_summary", lambda: product_summary(df, mapping))
hcp = _csv("hcp_table", lambda: hcp_summary(df, mapping, hcp_name_lookup(), territory_name_lookup()))
territory = _csv("terr_table", lambda: territory_summary(df, mapping, territory_name_lookup(), _quarter))
excluded = _csv("excluded_table", lambda: excluded_hcp_summary(df, mapping, hcp_name_lookup(), _quarter))

items = [
    ("Row-level crediting detail", "Every row with its source columns, eligibility status and credit allocation.",
     output["csv_bytes"] if output else None, "crediting_detail.csv"),
    ("National product summary", "Totals for each product.",
     product, "national_product_summary.csv"),
    ("Territory summary", "Total, filtered and credited sales for each product, by territory.",
     territory, "territory_summary.csv"),
    ("HCP summary", "Total TRX for each NPI and product, with the HCP's first and last name.",
     hcp, "hcp_summary.csv"),
    ("Excluded HCP summary", "HCPs excluded by the inclusion/exclusion rules, with the reason and excluded TRX.",
     excluded, "excluded_hcp_summary.csv"),
    ("QC review report", "Pass and review items from the latest run.",
     csv_bytes(qc_frame(qc_checks(output))) if output else None, "qc_review_report.csv"),
    ("Run history", f"The {len(runs)} most recent job runs.",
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
    st.info("The detail and summaries become available after a run.")
    if st.button("Open Business rule Configuration", type="primary"):
        st.switch_page("app.py")

footer()
