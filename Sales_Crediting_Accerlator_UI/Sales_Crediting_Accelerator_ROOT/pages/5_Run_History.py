"""Run history: recent runs of the Databricks crediting job and the saved output of each successful run."""

from backend.ui import empty_state, footer, format_time, page_title, section, setup_page

setup_page("Run history")

import time

import streamlit as st

from backend.app_state import get_recent_runs
from backend.page_data import csv_bytes, history_frame
from backend.pipeline_runner import job_configured
from backend.run_archive import archive_missing, delete_saved_run, saved_runs
from backend.tables import show_table

page_title("Run history", "Recent runs of the Databricks job, plus the saved output of earlier runs.")

if not job_configured():
    st.error("The Databricks job isn't linked yet, so there's no run history to read.")
    st.stop()

try:
    runs = get_recent_runs(25)
except Exception as exc:
    st.error(f"Couldn't read the job runs: {exc}")
    st.stop()

# A run that finished while nobody was watching has no saved copy yet; save it now if its output is still there.
# (checked at most once a minute: it reads the Volume, so doing it on every click would slow the page down)
if time.time() - st.session_state.get("_archive_checked", 0) > 60:
    try:
        with st.spinner("Checking saved output..."):
            archive_missing(runs)
        st.session_state["_archive_checked"] = time.time()
    except Exception as exc:
        st.warning(f"Couldn't save the output of the latest run: {exc}")

saved = saved_runs()
frame = history_frame(runs, saved)

a1, a2, _ = st.columns([1, 1, 4])
if a1.button("Refresh", use_container_width=True):
    get_recent_runs.clear()
    saved_runs.clear()
    st.session_state["_archive_checked"] = 0
    st.rerun()
a2.download_button("Export history", csv_bytes(frame), "run_history.csv", "text/csv",
                   use_container_width=True, disabled=frame.empty)

if frame.empty:
    empty_state("", "No runs yet", "Finished runs show up here with their status and how long they took.")
    _, mid, _ = st.columns([2, 1.4, 2])
    if mid.button("Open Business rule Configuration", type="primary", use_container_width=True):
        st.switch_page("app.py")
else:
    show_table(frame, key="run_history", links={"Databricks run": "Open"}, sortable=False)

    section("Saved output")
    if not saved:
        st.caption("Each successful run's output is saved here when the run finishes. "
                   "Runs from before this was added won't have one.")
    else:
        ordered = sorted(saved.items(), key=lambda kv: kv[1].get("start_ms") or 0, reverse=True)
        labels = {rid: f"{format_time(d.get('start_ms'))}  |  run {rid}" + (f"  |  {d['period']}" if d.get("period") else "")
                  for rid, d in ordered}
        if st.session_state.get("history_run_choice") not in labels:      # first visit, or that output was deleted
            st.session_state["history_run_choice"] = ordered[0][0]
        choice = st.selectbox("Choose a run", [rid for rid, _ in ordered], format_func=labels.get,
                              key="history_run_choice")

        v1, v2, _ = st.columns([1, 1.3, 3])
        if v1.button("View output", type="primary", use_container_width=True):
            st.session_state["view_run_id"] = choice
            st.switch_page("pages/3_Results.py")
        if v2.button("Delete saved output", use_container_width=True):
            st.session_state["confirm_delete_saved"] = choice

        pending = st.session_state.get("confirm_delete_saved")
        if pending:
            st.warning(f"Delete the saved output of run {pending}? The run stays in Databricks, "
                       "but you won't be able to open its output here anymore.")
            y, n, _ = st.columns([1.3, 1, 3])
            if y.button("Yes, delete", type="primary", use_container_width=True):
                st.session_state.pop("confirm_delete_saved", None)
                try:
                    delete_saved_run(pending)
                    if str(st.session_state.get("view_run_id")) == str(pending):
                        st.session_state.pop("view_run_id", None)
                except Exception as exc:
                    st.error(f"Couldn't delete the saved output: {exc}")
                    st.stop()
                st.rerun()
            if n.button("Cancel", use_container_width=True):
                st.session_state.pop("confirm_delete_saved", None)
                st.rerun()

footer()
