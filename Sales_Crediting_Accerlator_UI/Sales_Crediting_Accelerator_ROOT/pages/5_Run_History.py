"""Run history: recent runs of the Databricks crediting job."""

from backend.ui import empty_state, footer, page_title, setup_page

setup_page("Run history")

import streamlit as st

from backend.app_state import get_recent_runs
from backend.page_data import csv_bytes, history_frame
from backend.pipeline_runner import job_configured

page_title("Run history", "Review recent crediting runs of the Databricks job.")

if not job_configured():
    st.error("JOB_ID is not configured, so run history can't be read.")
    st.stop()

try:
    runs = get_recent_runs(25)
except Exception as exc:
    st.error(f"❌ Could not read the job runs: {exc}")
    st.stop()

frame = history_frame(runs)
a1, a2, _ = st.columns([1, 1, 4])
if a1.button("🔄 Refresh", use_container_width=True):
    get_recent_runs.clear()
    st.rerun()
a2.download_button("Export history", csv_bytes(frame), "run_history.csv", "text/csv",
                   use_container_width=True, disabled=frame.empty)

if frame.empty:
    empty_state("🕘", "No runs yet", "Completed runs appear here with their status and duration.")
    _, mid, _ = st.columns([2, 1.4, 2])
    if mid.button("Start a crediting cycle →", type="primary", use_container_width=True):
        st.switch_page("app.py")
else:
    st.dataframe(
        frame, use_container_width=True, hide_index=True,
        column_config={"Databricks run": st.column_config.LinkColumn("Databricks run", display_text="Open")},
    )

footer()
