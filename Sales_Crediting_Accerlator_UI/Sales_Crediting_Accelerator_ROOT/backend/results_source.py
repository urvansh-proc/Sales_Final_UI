"""Which job output the Results pages show: a saved run (chosen on Run history) or the latest run."""

import streamlit as st

from backend import pipeline_runner as runner
from backend.output_manager import load_latest_output, load_saved_output
from backend.run_archive import saved_runs
from backend.ui import empty_state, footer, format_time


def load_output(empty_text: str):
    """
    (output, view_id, saved) of the output to show. Shows the message and stops the page when there is
    nothing to show (no run yet, a saved run that cannot be read). `view_id` / `saved` are None for the latest run.
    """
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
        return output, view_id, saved

    if runner.is_running(runner.get_run()):
        st.info("A crediting run is in progress.")
        st.page_link("pages/2_Data_and_Mapping.py", label="Follow the run →")

    try:
        output = load_latest_output()
    except Exception as exc:
        st.error(f"Could not load results from the Volume: {exc}")
        st.stop()

    if output is None:
        empty_state("", "No crediting run yet", empty_text)
        _, mid, _ = st.columns([2, 1.4, 2])
        if mid.button("Go to data & mapping →", type="primary", use_container_width=True):
            st.switch_page("pages/2_Data_and_Mapping.py")
        footer()
        st.stop()
    return output, None, None
