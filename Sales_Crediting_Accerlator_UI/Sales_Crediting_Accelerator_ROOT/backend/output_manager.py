"""
Pipeline output: find and load the job's result CSV from the Volume.

The job's notebook writes its result into OUTPUT_PATH (output/latest/).
The Run Pipeline and Results pages read it from there, so results stay
visible after reruns, page switches and browser refreshes.
"""

import io

import pandas as pd
import streamlit as st
from databricks.sdk.errors import NotFound

from backend.databricks_client import delete_file, download_bytes, list_directory
from backend.ui import format_time
from config.settings import OUTPUT_PATH

# Rows shown in the on-screen table. The download always has every row.
PREVIEW_ROWS = 10_000

_CACHE_KEY = "_pipeline_output_cache"


def _csv_files():
    """CSV files in the output folder, newest first."""
    files = [
        f
        for f in list_directory(OUTPUT_PATH)
        if not f.is_directory and (f.name or "").lower().endswith(".csv")
    ]
    files.sort(key=lambda f: f.last_modified or 0, reverse=True)
    return files


def load_latest_output():
    """
    Return the latest pipeline output as a dict, or None if there is none yet.

    If the notebook wrote the result with Spark (several part-*.csv files),
    the parts are combined. Otherwise the newest .csv in the folder is used.
    The data is kept in session state and only downloaded again when the
    file in the Volume changes.
    """
    try:
        files = _csv_files()
    except NotFound:
        return None

    if not files:
        return None

    newest = files[0]
    if newest.name.startswith("part-"):
        chosen = sorted(
            (f for f in files if f.name.startswith("part-")),
            key=lambda f: f.name,
        )
    else:
        chosen = [newest]

    fingerprint = tuple((f.path, f.last_modified, f.file_size) for f in chosen)
    cached = st.session_state.get(_CACHE_KEY)
    if cached and cached["fingerprint"] == fingerprint:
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
        "source": OUTPUT_PATH if len(chosen) > 1 else newest.path,
    }
    st.session_state[_CACHE_KEY] = {"fingerprint": fingerprint, "output": output}
    return output


def clear_output() -> int:
    """
    Delete every file in the output folder (output/latest/) of the Volume.
    Uploaded files, mappings and configuration are not touched.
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

    # Forget the cached output and the last run shown on Run Pipeline.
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
        "⬇ Download output CSV",
        data=output["csv_bytes"],
        file_name="sales_crediting_output.csv",
        mime="text/csv",
        use_container_width=True,
        key=key,
    )
    st.caption(f"Source: {output['source']}")
