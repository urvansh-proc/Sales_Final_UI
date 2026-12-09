"""
Saved output of every successful run.

output/latest/ is cleared at the start of each run, so on its own it only
ever holds the newest result. Each successful run is therefore also copied to
output/runs/<run id>/, together with the rules used for it, and listed in
output/runs/index.json. The Run history page opens these copies.

The copy is made by the app when it sees the run finish. If the browser was
closed before that, the Run history page catches up: it saves the output in
output/latest/ for the matching run when the file's time falls inside that
run's start and end time.
"""

import json
import time

import streamlit as st
from databricks.sdk.errors import NotFound

from backend.databricks_client import (
    delete_directory, delete_file, download_bytes, list_directory, upload_bytes, upload_json,
)
from backend.output_manager import _SAVED_CACHE_KEY, _csv_files, pick_output_files
from config.settings import CONFIG_PATH, OUTPUT_PATH, RUNS_INDEX_PATH, RUNS_OUTPUT_PATH

# The notebook may finish writing a little after the run's recorded end time.
GRACE_MS = 120_000


def _read_index() -> dict:
    """{run id: details}. Missing or unreadable file -> {}. Other errors are raised."""
    try:
        raw = download_bytes(RUNS_INDEX_PATH)
    except NotFound:
        return {}
    try:
        runs = json.loads(raw.decode("utf-8")).get("runs", {})
    except (ValueError, AttributeError):
        return {}
    return runs if isinstance(runs, dict) else {}


@st.cache_data(ttl=20, show_spinner=False)
def saved_runs() -> dict:
    """Saved runs as {run id (text): details}; empty if there are none or they can't be read."""
    try:
        return _read_index()
    except Exception:
        return {}


def _write_index(runs: dict) -> None:
    upload_json(RUNS_INDEX_PATH, {"runs": runs})
    saved_runs.clear()


def archive_run(run_id, start_ms=None, end_ms=None) -> bool:
    """
    Copy the current output (output/latest/) and the rules to output/runs/<run id>/.
    Returns True when the run's output is saved, False when output/latest/ is empty or
    was not written during this run (it belongs to another run).
    """
    key = str(run_id)
    try:
        files = _csv_files(OUTPUT_PATH)
    except NotFound:
        return False
    if not files:
        return False

    parts = pick_output_files(files)
    written_ms = max((f.last_modified or 0) for f in parts)
    if start_ms and written_ms < start_ms:
        return False
    if end_ms and written_ms > end_ms + GRACE_MS:
        return False

    if key in _read_index():
        return True

    folder = f"{RUNS_OUTPUT_PATH}/{key}"
    for f in parts:
        upload_bytes(f"{folder}/{f.name}", download_bytes(f.path))

    period = None
    try:
        rules = json.loads(download_bytes(CONFIG_PATH).decode("utf-8"))
        upload_bytes(f"{folder}/configuration.json", json.dumps(rules, indent=4).encode("utf-8"))
        if rules.get("quarter") and rules.get("year"):
            period = f"{rules['quarter']} {rules['year']}"
    except Exception:
        pass    # the output is still worth keeping without the rules

    details = {
        "run_id": key, "start_ms": start_ms, "end_ms": end_ms, "period": period,
        "saved_ms": int(time.time() * 1000), "files": [f.name for f in parts],
    }
    index = _read_index()           # read again: another session may have added a run meanwhile
    index[key] = details
    _write_index(index)
    return True


def archive_missing(runs: list) -> int:
    """
    Save the output of a finished, successful run that has no saved copy yet, if
    output/latest/ still holds it. Returns the number of runs saved (0 or 1).
    """
    try:
        index = _read_index()
        pending = [r for r in runs
                   if r.get("succeeded") and not r.get("running") and str(r["run_id"]) not in index]
        if not pending:
            return 0
        files = _csv_files(OUTPUT_PATH)
    except NotFound:
        return 0
    if not files:
        return 0

    written_ms = max((f.last_modified or 0) for f in pick_output_files(files))
    for r in pending:
        if r.get("start_ms") and r["start_ms"] <= written_ms <= (r.get("end_ms") or 0) + GRACE_MS:
            return 1 if archive_run(r["run_id"], r["start_ms"], r.get("end_ms")) else 0
    return 0


@st.cache_data(ttl=600, show_spinner=False)
def load_saved_rules(run_id) -> dict | None:
    """The rules that were used for a saved run, or None."""
    try:
        data = json.loads(download_bytes(f"{RUNS_OUTPUT_PATH}/{run_id}/configuration.json").decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def delete_saved_run(run_id) -> None:
    """Remove the saved output of one run. The run itself stays in Databricks."""
    key = str(run_id)
    folder = f"{RUNS_OUTPUT_PATH}/{key}"
    try:
        for entry in list(list_directory(folder)):
            if not entry.is_directory:
                delete_file(entry.path)
        delete_directory(folder)
    except NotFound:
        pass
    except Exception:
        pass    # an empty folder left behind does no harm
    index = _read_index()
    index.pop(key, None)
    _write_index(index)
    load_saved_rules.clear()
    st.session_state.pop(_SAVED_CACHE_KEY, None)
