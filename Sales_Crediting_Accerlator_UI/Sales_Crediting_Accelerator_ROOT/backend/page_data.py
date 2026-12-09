"""Data the QC / history / downloads pages share."""

import io
import json

import pandas as pd
import streamlit as st

from backend.app_state import get_recent_runs
from backend.config_manager import get_config, needed_file_ids, required_columns_for
from backend.databricks_client import download_bytes
from backend.data_profile import get_profile, territory_names
from backend.freshness import output_freshness
from backend.output_manager import load_latest_output
from backend.summaries import _find_name_column, find_npi_column, product_summary, run_checks, territory_summary
from backend.ui import format_time
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES


_MEMO = "_memo"


def memo(name: str, output, builder, extra=()):
    """
    Build something from the output once per session and reuse it on later reruns and pages.
    The key follows the output (which file, when it changed), the column mapping and the PLPD / ZTT files,
    so a new run or a new mapping builds it again. Results are shared, so callers must not change them.
    """
    files = st.session_state.get("uploaded_files", {})
    mapping = st.session_state.get("column_mapping", {})
    key = (
        name, output.get("source"), output.get("updated_ms"), output.get("rows"),
        json.dumps(mapping, sort_keys=True, default=str),
        tuple((fid, (files.get(fid) or {}).get("path"), (files.get(fid) or {}).get("rows")) for fid in ("plpd", "ztt")),
        extra,
    )
    store = st.session_state.setdefault(_MEMO, {})
    if key not in store:
        if len(store) >= 40:                 # keep the session small
            store.clear()
        store[key] = builder()
    return store[key]


def safe_output():
    try:
        return load_latest_output()
    except Exception:
        return None


def safe_runs(limit: int = 25):
    try:
        return get_recent_runs(limit)
    except Exception:
        return []


def qc_checks(output) -> list:
    files = st.session_state.get("uploaded_files", {})
    mapping = st.session_state.get("column_mapping", {})
    profile = get_profile(files, mapping)
    runs = safe_runs(1)
    config = get_config(profile)
    needed = set(needed_file_ids(config))     # skip files whose check is switched off
    return run_checks(
        output, config, files, mapping,
        [f for f in REQUIRED_FILES if f["id"] in needed],
        {k: {**v, "required_columns": required_columns_for(k, config)} for k, v in REQUIRED_COLUMNS.items() if k in needed},
        runs[0] if runs else None, profile=profile,
        freshness=output_freshness(output, files) if output else None,
    )


def stale_notice(output):
    """Warning text if the output is older than the inputs, else None."""
    if not output:
        return None
    result = output_freshness(output, st.session_state.get("uploaded_files", {}))
    return result["message"] if result["stale"] else None


def qc_frame(checks: list) -> pd.DataFrame:
    labels = {"pass": "Pass", "review": "Review", "fail": "Fail", "info": "Info"}
    return pd.DataFrame([{"Status": labels[c["status"]], "Check": c["title"], "Detail": c["detail"]} for c in checks])


def history_frame(runs: list, saved: dict | None = None) -> pd.DataFrame:
    """Run history table. When `saved` is given, an Output column shows which runs have saved output."""
    rows = []
    for r in runs:
        d = r["duration_s"]
        row = {
            "Started": format_time(r["start_ms"]),
            "Status": r["status"],
            "Duration": f"{d // 60}m {d % 60:02d}s" if d is not None else "-",
            "Run ID": str(r["run_id"]),
        }
        if saved is not None:
            if str(r["run_id"]) in saved:
                row["Output"] = "Saved"
            else:
                row["Output"] = "Not saved" if r.get("succeeded") else "-"
        row["Databricks run"] = r["url"] or ""
        rows.append(row)
    return pd.DataFrame(rows)


def csv_bytes(frame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")



def territory_name_lookup() -> dict:
    """{territory code: territory name} from the uploaded ZTT file; {} when it is not available."""
    try:
        files = st.session_state.get("uploaded_files", {})
        mapping = st.session_state.get("column_mapping", {})
        return territory_names(get_profile(files, mapping))
    except Exception:
        return {}


@st.cache_data(ttl=600, show_spinner=False)
def _plpd_names(path: str, rows, size, mapped_npi) -> dict:
    """{NPI: 'First Last'} read from the saved PLPD csv. rows/size only make the cache refresh when the file changes."""
    raw = download_bytes(path)
    header = pd.read_csv(io.BytesIO(raw), nrows=0)
    npi = mapped_npi if mapped_npi in header.columns else find_npi_column(header)
    parts = [c for c in (_find_name_column(header, "first"), _find_name_column(header, "last")) if c and c != npi]
    if not npi or not parts:
        return {}

    df = pd.read_csv(io.BytesIO(raw), usecols=[npi] + parts, dtype=str, low_memory=False)
    full = df[parts[0]].fillna("").str.strip()
    for extra in parts[1:]:
        full = full + " " + df[extra].fillna("").str.strip()
    full = full.str.replace(r"\s+", " ", regex=True).str.strip()
    key = df[npi].fillna("").astype(str).str.strip().str.replace(r"\.0$", "", regex=True)

    names = pd.Series(full.values, index=key.values)
    names = names[(names.index != "") & (names != "")]
    return names[~names.index.duplicated()].to_dict()


def hcp_name_lookup() -> dict:
    """
    {NPI: HCP name} from the uploaded PLPD file (its first / last name columns); {} when the file is not
    uploaded or has no name columns. Used only when the job output itself has no name columns.
    """
    try:
        info = st.session_state.get("uploaded_files", {}).get("plpd") or {}
        if not info.get("path"):
            return {}
        mapped_npi = (st.session_state.get("column_mapping", {}).get("plpd") or {}).get("NPI ID")
        return _plpd_names(info["path"], info.get("rows"), info.get("size"), mapped_npi)
    except Exception:
        return {}
