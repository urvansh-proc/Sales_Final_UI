"""
Shared application state.

Streamlit forgets everything in st.session_state when a browser session
ends (refresh, idle timeout, reconnect). The app already saves the upload
manifest, column mapping and configuration to the Volume, so a new session
reloads them from there. That keeps the Upload, Mapping, Configuration and
Dashboard pages in step with what the pipeline will actually use.
"""

import io
import itertools
import json

import pandas as pd
import streamlit as st

from backend.databricks_client import delete_file, download_bytes, get_client, list_directory
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES
from config.settings import (
    CONFIG_PATH, JOB_ID, MANIFEST_PATH, MAPPING_PATH, OUTPUT_PATH, PROFILE_PATH, UPLOAD_FOLDER,
)

_RESTORED_KEY = "_state_restored_from_volume"


# ==========================================================
# Restore from the Volume (once per browser session)
# ==========================================================

def _read_json(path):
    """Read a JSON file from the Volume; None if missing or unreadable."""
    try:
        return json.loads(download_bytes(path).decode("utf-8"))
    except Exception:
        return None


def _existing_uploads():
    """Paths currently in the uploads folder, or None if it can't be listed."""
    try:
        return {f.path for f in list_directory(UPLOAD_FOLDER) if not f.is_directory}
    except Exception:
        return None


def _restore_uploads(manifest: dict) -> dict:
    restored = {}
    existing = _existing_uploads()

    for file_id, entry in manifest.items():
        if not isinstance(entry, dict) or not entry.get("path"):
            continue
        # The manifest can outlive its file (deleted from the Volume by hand).
        if existing is not None and entry["path"] not in existing:
            continue

        info = {
            "display_name": entry.get("display_name", file_id),
            "filename": entry.get("filename") or entry["path"].rsplit("/", 1)[-1],
            "rows": entry.get("rows"),
            "columns": entry.get("columns"),
            "column_names": entry.get("column_names"),
            "size": entry.get("size"),
            "path": entry["path"],
        }

        # Manifests saved before this version had no row/column details,
        # so read the saved CSV once to fill them in.
        if info["column_names"] is None or info["rows"] is None:
            try:
                raw = download_bytes(info["path"])
                df = pd.read_csv(io.BytesIO(raw))
                info["rows"] = len(df)
                info["columns"] = len(df.columns)
                info["column_names"] = [str(c) for c in df.columns]
                info["size"] = round(len(raw) / (1024 * 1024), 2)
            except Exception:
                continue  # file no longer in the Volume: treat as not uploaded

        restored[file_id] = info

    return restored


def _restore_from_volume() -> None:
    manifest = _read_json(MANIFEST_PATH)
    if isinstance(manifest, dict) and "uploaded_files" not in st.session_state:
        restored = _restore_uploads(manifest)
        st.session_state["uploaded_files"] = restored
        st.session_state["submitted"] = all(f["id"] in restored for f in REQUIRED_FILES)

    mapping = _read_json(MAPPING_PATH)
    if isinstance(mapping, dict) and "column_mapping" not in st.session_state:
        st.session_state["column_mapping"] = mapping

    config = _read_json(CONFIG_PATH)
    if isinstance(config, dict) and config and "config" not in st.session_state:
        st.session_state["config"] = config


def initialize_state():
    """Set up session state; on a new session, reload saved work from the Volume."""

    if not st.session_state.get(_RESTORED_KEY):
        st.session_state[_RESTORED_KEY] = True
        _restore_from_volume()

    if "uploaded_files" not in st.session_state:
        st.session_state.uploaded_files = {}

    if "column_mapping" not in st.session_state:
        st.session_state.column_mapping = {}


# ==========================================================
# Counts used by the Dashboard
# ==========================================================

def get_uploaded_files():
    return st.session_state.uploaded_files


def get_uploaded_count():
    """Files saved to the Volume (selected but not submitted don't count)."""
    return sum(1 for info in st.session_state.uploaded_files.values() if info.get("path"))


def get_total_files():
    return len(REQUIRED_FILES)


def get_progress():
    total = get_total_files()

    if total == 0:
        return 0

    return get_uploaded_count() / total


def get_mapped_columns(file_id):
    """(mapped, required) column counts for one file."""
    required = REQUIRED_COLUMNS.get(file_id, {}).get("required_columns", [])
    mapping = st.session_state.get("column_mapping", {}).get(file_id, {})
    mapped = sum(1 for col in required if mapping.get(col))
    return mapped, len(required)


def get_mapped_file_count():
    """Number of files whose required columns are all mapped."""
    count = 0
    for file_id in REQUIRED_COLUMNS:
        mapped, required = get_mapped_columns(file_id)
        if required and mapped == required:
            count += 1
    return count


# ==========================================================
# Recent pipeline runs (from Databricks, shared by everyone)
# ==========================================================

_RESULT_LABELS = {
    "SUCCESS": "Succeeded",
    "FAILED": "Failed",
    "TIMEDOUT": "Timed out",
    "CANCELED": "Canceled",
    "MAXIMUM_CONCURRENT_RUNS_REACHED": "Skipped",
    "EXCLUDED": "Skipped",
    "UPSTREAM_FAILED": "Failed",
    "UPSTREAM_CANCELED": "Canceled",
}
_FINISHED = {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}


def _enum(value) -> str:
    if value is None:
        return ""
    return getattr(value, "value", str(value))


@st.cache_data(ttl=30, show_spinner=False)
def get_recent_runs(limit: int = 5):
    """
    Latest runs of the pipeline job, newest first. Each item:
    {"run_id", "status", "start_ms", "end_ms", "duration_s", "url", "running", "succeeded"}
    Raises if the job can't be read; callers show the error.
    """
    if not JOB_ID.isdigit():
        return []

    runs = []
    for run in itertools.islice(get_client().jobs.list_runs(job_id=int(JOB_ID)), limit):
        life = _enum(run.state.life_cycle_state) if run.state else ""
        result = _enum(run.state.result_state) if run.state else ""
        running = life not in _FINISHED

        if running:
            status = "Queued" if life in ("PENDING", "QUEUED", "BLOCKED") else "Running"
        else:
            status = _RESULT_LABELS.get(result, result.title() or life.title())

        duration = None
        if run.start_time and run.end_time:
            duration = int((run.end_time - run.start_time) / 1000)

        runs.append({
            "run_id": run.run_id,
            "status": status,
            "start_ms": run.start_time,
            "end_ms": run.end_time if not running else None,
            "duration_s": duration,
            "url": run.run_page_url,
            "running": running,
            "succeeded": (not running) and result == "SUCCESS",
        })

    return runs


# ==========================================================
# Clearing saved work
# ==========================================================

def _delete_files_in(folder: str) -> int:
    """Delete every file directly inside a Volume folder. Returns how many."""
    try:
        entries = list(list_directory(folder))
    except Exception:
        return 0  # folder doesn't exist yet
    deleted = 0
    for entry in entries:
        if not entry.is_directory:
            try:
                delete_file(entry.path)
                deleted += 1
            except Exception:
                pass
    return deleted


def _bump_uploaders() -> dict:
    """New keys for the file pickers so they start empty."""
    from config.required_files import REQUIRED_FILES
    old = st.session_state.get("upload_key_version", {})
    ids = set(old) | {f["id"] for f in REQUIRED_FILES}
    return {fid: old.get(fid, 0) + 1 for fid in ids}


def _forget_session(*, rules: bool, output: bool) -> None:
    versions = _bump_uploaders()
    drop = {"uploaded_files", "column_mapping", "submitted", "_upload_flash", "data_profile"}
    if rules:
        drop |= {"config"}
    if output:
        drop |= {"pipeline_run", "_pipeline_output_cache", "_results_cleared", "confirm_clear_results"}
    for key in list(st.session_state.keys()):
        if key in drop or key.startswith("map_") or (rules and key.startswith("cfg_")):
            st.session_state.pop(key, None)
    st.session_state["upload_key_version"] = versions
    st.session_state["uploaded_files"] = {}
    st.session_state["column_mapping"] = {}
    st.session_state["submitted"] = False


def clear_files() -> int:
    """Remove the uploaded files, their mapping and what was read from them."""
    deleted = _delete_files_in(UPLOAD_FOLDER)
    for path in (MANIFEST_PATH, MAPPING_PATH, PROFILE_PATH):
        try:
            delete_file(path)
        except Exception:
            pass
    _forget_session(rules=False, output=False)
    return deleted


def start_new_run() -> dict:
    """
    Wipe everything of the current run, in this session AND in the Volume:
    uploaded files, mapping, saved rules, data profile and the output.
    (Past job runs stay in Databricks: they are history, not run data.)
    """
    removed = {"uploads": _delete_files_in(UPLOAD_FOLDER), "output": _delete_files_in(OUTPUT_PATH)}
    for path in (MANIFEST_PATH, MAPPING_PATH, CONFIG_PATH, PROFILE_PATH):
        try:
            delete_file(path)
        except Exception:
            pass
    _forget_session(rules=True, output=True)
    return removed
