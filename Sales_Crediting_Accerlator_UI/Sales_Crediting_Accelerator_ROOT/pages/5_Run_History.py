"""Run history: recent runs of the Databricks crediting job and the saved output of each successful run."""

from backend.ui import empty_state, footer, format_time, page_title, setup_page

setup_page("Run history")

import streamlit as st

from backend.app_state import get_recent_runs
from backend.page_data import csv_bytes, history_frame
from backend.pipeline_runner import job_configured
from backend.run_archive import archive_missing, delete_saved_run, saved_runs

page_title("Run history", "See recent crediting runs and open the results from an earlier run.")

if not job_configured():
    st.error("The Databricks job is not connected, so run history is unavailable.")
    st.stop()

try:
    runs = get_recent_runs(25)
except Exception as exc:
    st.error(f"Could not read the job runs: {exc}")
    st.stop()

# A run that finished while nobody was watching has no saved copy yet; save it now if its output is still there.
try:
    with st.spinner("Checking the saved output of recent runs..."):
        archive_missing(runs)
except Exception as exc:
    st.warning(f"Could not save the output of the latest run: {exc}")

saved = saved_runs()
frame = history_frame(runs, saved)

a1, a2, _ = st.columns([1, 1, 4])
if a1.button("Refresh", use_container_width=True):
    get_recent_runs.clear()
    st.rerun()
a2.download_button("Export history", csv_bytes(frame), "run_history.csv", "text/csv",
                   use_container_width=True, disabled=frame.empty)

if frame.empty:
    empty_state("", "No runs yet", "Completed runs appear here with their status and duration.")
    _, mid, _ = st.columns([2, 1.4, 2])
    if mid.button("Start a crediting cycle", type="primary", use_container_width=True):
        st.switch_page("app.py")
else:
    # Click a row to pick that run in "Saved output" below.
    event = st.dataframe(
        frame.style.set_properties(**{"text-align": "center"}), key="run_history_table", hide_index=True, use_container_width=True,
        on_select="rerun", selection_mode="single-row",
        column_config={"Databricks run": st.column_config.LinkColumn("Databricks run", display_text="Open")},
    )
    clicked = None
    if event.selection.rows:
        clicked = str(frame.iloc[event.selection.rows[0]]["Run ID"])
    if clicked != st.session_state.get("_history_clicked"):      # a new click (or the click was cleared)
        st.session_state["_history_clicked"] = clicked
        if clicked in saved:
            st.session_state["history_run_choice"] = clicked
        elif clicked:
            st.caption(f"Run {clicked} has no saved output, so there is nothing to open for it.")

    st.subheader("Saved output")
    if not saved:
        st.caption("The output of each successful run is saved here once the run finishes. "
                   "Runs that finished before this feature was added have no saved output.")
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
                       "but its output can no longer be opened here.")
            y, n, _ = st.columns([1.3, 1, 3])
            if y.button("Yes, delete", type="primary", use_container_width=True):
                st.session_state.pop("confirm_delete_saved", None)
                try:
                    delete_saved_run(pending)
                    if str(st.session_state.get("view_run_id")) == str(pending):
                        st.session_state.pop("view_run_id", None)
                except Exception as exc:
                    st.error(f"Could not delete the saved output: {exc}")
                    st.stop()
                st.rerun()
            if n.button("Cancel", use_container_width=True):
                st.session_state.pop("confirm_delete_saved", None)
                st.rerun()

footer()
