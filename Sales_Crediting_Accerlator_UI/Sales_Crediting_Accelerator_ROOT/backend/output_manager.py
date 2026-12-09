"""
Pipeline output: find and load the job's result CSV from the Volume.

The job's notebook writes its result into OUTPUT_PATH (output/latest/).
The Results and Downloads pages read it from there, so results stay
visible after reruns, page switches and browser refreshes.

The output of each successful run is also copied to output/runs/<run id>/
(see backend/run_archive.py). load_saved_output() reads one of those copies.
"""

import io
import time

import pandas as pd
import streamlit as st
from databricks.sdk.errors import NotFound

from backend.databricks_client import delete_file, download_bytes, list_directory
from backend.ui import format_time
from config.settings import OUTPUT_PATH, RUNS_OUTPUT_PATH

# Rows shown in the on-screen table. The download always has every row.
PREVIEW_ROWS = 10_000

# The Volume folder is checked again at most this often; in between the loaded output is reused.
CHECK_EVERY_S = 20

_CACHE_KEY = "_pipeline_output_cache"
_SAVED_CACHE_KEY = "_saved_output_cache"


def _csv_files(folder: str = OUTPUT_PATH):
    """CSV files in a Volume folder, newest first."""
    files = [
        f
        for f in list_directory(folder)
        if not f.is_directory and (f.name or "").lower().endswith(".csv")
    ]
    files.sort(key=lambda f: f.last_modified or 0, reverse=True)
    return files


def pick_output_files(files: list) -> list:
    """
    The files that make up the output. If the notebook wrote the result with
    Spark (several part-*.csv files) the parts are combined; otherwise the
    newest .csv is used.
    """
    newest = files[0]
    if newest.name.startswith("part-"):
        return sorted((f for f in files if f.name.startswith("part-")), key=lambda f: f.name)
    return [newest]


def refresh_output() -> None:
    """Make the next load look at the Volume again (used by the Refresh button)."""
    for key in (_CACHE_KEY, _SAVED_CACHE_KEY):
        cached = st.session_state.get(key)
        if cached:
            cached["checked"] = 0


def _load_folder(folder: str, cache_key: str):
    """Load the output stored in `folder`, or None if there is none."""
    recent = st.session_state.get(cache_key)
    if recent and recent.get("folder") == folder and time.time() - recent.get("checked", 0) < CHECK_EVERY_S:
        return recent["output"]

    try:
        files = _csv_files(folder)
    except NotFound:
        return None

    if not files:
        return None

    chosen = pick_output_files(files)
    newest = files[0]

    # The data is kept in session state and only downloaded again when the
    # file in the Volume changes.
    fingerprint = tuple((f.path, f.last_modified, f.file_size) for f in chosen)
    cached = st.session_state.get(cache_key)
    if cached and cached["fingerprint"] == fingerprint:
        cached["folder"], cached["checked"] = folder, time.time()
        return cached["output"]

    raw_parts = [download_bytes(f.path) for f in chosen]
    frames = [pd.read_csv(io.BytesIO(raw)) for raw in raw_parts]
    df = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]

    # Reuse the original bytes for the download when there is a single file.
    csv_bytes = raw_parts[0] if len(raw_parts) == 1 else df.to_csv(index=False).encode("utf-8")

    output = {
        "df": df,
        "csv_bytes": csv_bytes,
        "rows": len(df),
        "columns": len(df.columns),
        "updated": format_time(newest.last_modified),
        "updated_ms": newest.last_modified,
        "source": folder if len(chosen) > 1 else newest.path,
    }
    st.session_state[cache_key] = {"fingerprint": fingerprint, "output": output, "folder": folder, "checked": time.time()}
    return output


def load_latest_output():
    """The latest pipeline output as a dict, or None if there is none yet."""
    return _load_folder(OUTPUT_PATH, _CACHE_KEY)


def load_saved_output(run_id):
    """The saved output of one earlier run as a dict, or None if it is missing."""
    return _load_folder(f"{RUNS_OUTPUT_PATH}/{run_id}", _SAVED_CACHE_KEY)


def clear_output() -> int:
    """
    Delete every file in the output folder (output/latest/) of the Volume.
    Uploaded files, mappings, configuration and the saved output of earlier
    runs (output/runs/) are not touched.
    Returns the number of files deleted.
    """
    try:
        entries = list_directory(OUTPUT_PATH)
    except NotFound:
        entries = []

    deleted = 0
    for entry in entries:
        if not entry.is_directory:
            delete_file(entry.path)
            deleted += 1

    # Forget the cached output and the last run shown on Data & mapping.
    st.session_state.pop(_CACHE_KEY, None)
    st.session_state.pop("pipeline_run", None)
    return deleted


def render_output(output: dict, key: str) -> None:
    """Show summary numbers, a table preview and a download button."""
    c1, c2, c3 = st.columns(3)
    c1.metric("Rows", f"{output['rows']:,}")
    c2.metric("Columns", output["columns"])
    c3.metric("Last updated", output["updated"])

    df = output["df"]
    if len(df) > PREVIEW_ROWS:
        st.caption(
            f"Showing the first {PREVIEW_ROWS:,} of {len(df):,} rows. "
            "Download the CSV for the full result."
        )
        df = df.head(PREVIEW_ROWS)

    st.dataframe(df, use_container_width=True, hide_index=True)

    st.download_button(
        "Download output CSV",
        data=output["csv_bytes"],
        file_name="sales_crediting_output.csv",
        mime="text/csv",
        use_container_width=True,
        key=key,
    )
    st.caption(f"Source: {output['source']}")
