"""Data the QC / history / downloads pages share."""

import pandas as pd
import streamlit as st

from backend.app_state import get_recent_runs
from backend.config_manager import get_config, needed_file_ids
from backend.data_profile import get_profile, territory_names
from backend.freshness import output_freshness
from backend.output_manager import load_latest_output
from backend.summaries import product_summary, run_checks, territory_summary
from backend.ui import format_time
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES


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
        {k: v for k, v in REQUIRED_COLUMNS.items() if k in needed},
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
