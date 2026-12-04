"""Crediting rules: data-driven defaults, current values and saving to the Volume."""

import streamlit as st

from backend.databricks_client import upload_json
from backend.data_profile import period_options
from config.required_files import REQUIRED_FILES
from config.settings import CONFIG_PATH

QUARTERS = ["Q1", "Q2", "Q3", "Q4"]   # calendar quarters (structure, not data)
LOGIC = ["AND", "OR"]
LEGACY_RULES = ["AND", "OR", "QTR_END", "QTR_START"]   # values saved for the Databricks notebook (order = order in the dropdown)

# Names shown on the Configure page. The saved values above do not change.
# The notebook credits QTR_START to the OPEN demographics/territory only and QTR_END to the CLOSED one only.
# Reported by comparing with the reference result file (labels were the wrong way round): Frozen alignment = the CLOSED side, Latest alignment = the OPEN side.
RULE_LABELS = {"AND": "AND", "OR": "OR", "QTR_END": "Frozen alignment", "QTR_START": "Latest alignment"}
# Territory rule that splits the credit between open and closed. Only this rule lets the user choose the open/closed split.
SPLIT_CREDIT_RULE = "AND"
TERRITORY_RULE_LABELS = {**RULE_LABELS, "AND": "AND - Splitting Credit", "OR": "OR - Double Crediting"}

# Eligibility check -> the input file it relies on
CHECK_FILES = {
    "speciality_check": "app_speciality",
    "customer_list": "exclusion_list",
    "distribution": "distribution",
}


def needed_file_ids(cfg: dict | None = None) -> list:
    """
    Ids of the files the run needs. Files tied to an eligibility check
    (App Speciality, Customer List) are needed only while that check is on.
    """
    cfg = cfg if cfg is not None else get_config()
    return [f["id"] for f in REQUIRED_FILES if not f.get("enabled_by") or cfg.get(f["enabled_by"])]


def default_config(files: dict | None = None, profile: dict | None = None) -> dict:
    """Defaults that come from what has been uploaded (nothing typed into the code)."""
    files = files if files is not None else st.session_state.get("uploaded_files", {})
    periods = period_options(profile or {})

    year = quarter = ""
    if periods:
        year = max(periods)
        quarter = max(periods[year])

    def has(fid: str) -> bool:
        return bool(files.get(fid, {}).get("path"))

    return {
        "year": year,
        "quarter": quarter,
        "products": [],
        "territories": [],
        "filter_logic": "AND",
        "territory_rule": "AND",     # kept for the Databricks notebook
        "speciality_check": has(CHECK_FILES["speciality_check"]),
        "speciality_rule": "AND",    # kept for the Databricks notebook
        "customer_list": has(CHECK_FILES["customer_list"]),
        "distribution": has(CHECK_FILES["distribution"]),
        "open_split": 50,            # business parameter: the user's choice
        "closed_split": 50,
    }


def get_config(profile: dict | None = None) -> dict:
    """Saved rules (session / Volume) on top of the data-driven defaults."""
    cfg = default_config(profile=profile)
    cfg.update(st.session_state.get("config") or {})
    return cfg


def has_saved_config() -> bool:
    return bool(st.session_state.get("config"))


def period_label() -> str:
    cfg = get_config()
    return f"{cfg['quarter']} {cfg['year']}" if cfg["year"] and cfg["quarter"] else "Period not set"


def period_is_valid(cfg: dict, profile: dict) -> bool:
    """Year + quarter chosen, and present in the data once the data is known."""
    year, quarter = str(cfg.get("year", "")), cfg.get("quarter", "")
    if not (year.isdigit() and len(year) == 4 and quarter in QUARTERS):
        return False
    periods = period_options(profile)
    return not periods or quarter in periods.get(year, [])


def save_config(cfg: dict) -> None:
    """Save to the Volume first; the session copy is updated only if that works."""
    upload_json(CONFIG_PATH, cfg)
    st.session_state["config"] = cfg
