"""Crediting rules: data-driven defaults, current values and saving to the Volume."""

import streamlit as st

from backend.databricks_client import upload_json
from backend.data_profile import period_options
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES
from config.settings import CONFIG_PATH

QUARTERS = ["Q1", "Q2", "Q3", "Q4"]   # calendar quarters (structure, not data)
LOGIC = ["AND", "OR"]
LEGACY_RULES = ["AND", "OR", "QTR_START", "QTR_END"]   # values saved for the Databricks notebook

# Names shown on the Configure page. The saved values above do not change.
# Frozen alignment (QTR_START) = open territory: the TRX goes in Open TRX.
# Latest alignment (QTR_END)   = closed territory: the TRX goes in Closed TRX.
RULE_LABELS = {"AND": "AND", "OR": "OR", "QTR_START": "Frozen alignment", "QTR_END": "Latest alignment"}
# Territory rule that splits the credit between open and closed. Only this rule lets the user choose the open/closed split.
SPLIT_CREDIT_RULE = "AND"
TERRITORY_RULE_LABELS = {**RULE_LABELS, "AND": "AND - Splitting Credit", "OR": "OR - Double Crediting"}

# Eligibility check -> the input file it relies on
CHECK_FILES = {
    "speciality_check": "app_speciality",
    "customer_list": "exclusion_list",
    "distribution": "distribution",
    "icd_check": "icd_approved",
}

# The four eligibility filters. `id` is the key saved in filter_levels (and read by the Databricks notebook),
# `check` is the on/off key in the saved rules.
FILTERS = [
    {"id": "distribution",  "check": "distribution",     "label": "Distribution List (CoT)"},
    {"id": "speciality",    "check": "speciality_check", "label": "Specialty"},
    {"id": "customer_list", "check": "customer_list",    "label": "Customer List"},
    {"id": "icd",           "check": "icd_check",        "label": "ICD"},
]
FILTER_LEVELS = [1, 2, 3]
# Levels used until the user changes them. Same logic as before: Distribution AND (Specialty OR Customer List).
DEFAULT_FILTER_LEVELS = {"distribution": 1, "speciality": 2, "customer_list": 2, "icd": 3}

# PLPD columns that are only needed while a check is on: {file id: {check key: required column}}
CONDITIONAL_COLUMNS = {"plpd": {"icd_check": ["Primary ICD", "Secondary ICD"]}}


def required_columns_for(file_id: str, cfg: dict | None = None) -> list:
    """Columns that must be mapped for a file: its fixed ones plus those of the checks that are switched on."""
    cfg = cfg if cfg is not None else get_config()
    base = list(REQUIRED_COLUMNS.get(file_id, {}).get("required_columns", []))
    extra = [col for check, cols in CONDITIONAL_COLUMNS.get(file_id, {}).items() if cfg.get(check) for col in cols]
    return base + [c for c in extra if c not in base]


def filter_levels_of(cfg: dict) -> dict:
    """{filter id: level 1-3} with the defaults filling anything missing (older saved rules have none)."""
    saved = cfg.get("filter_levels") or {}
    levels = dict(DEFAULT_FILTER_LEVELS)
    for fid in levels:
        try:
            if int(saved.get(fid)) in FILTER_LEVELS:
                levels[fid] = int(saved[fid])
        except (TypeError, ValueError):
            pass
    return levels


def logic_groups(cfg: dict) -> list:
    """[(level, [labels of the filters that are on in it])] for the levels that have at least one filter."""
    levels = filter_levels_of(cfg)
    groups = []
    for lvl in FILTER_LEVELS:
        labels = [f["label"] for f in FILTERS if cfg.get(f["check"]) and levels[f["id"]] == lvl]
        if labels:
            groups.append((lvl, labels))
    return groups


def logic_text(cfg: dict) -> str:
    """The eligibility rule in words: OR inside a level, AND between levels."""
    groups = logic_groups(cfg)
    if not groups:
        return "No eligibility filter is on: every sale is eligible."
    return " AND ".join("(" + " OR ".join(labels) + ")" for _, labels in groups)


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
        "icd_check": has(CHECK_FILES["icd_check"]),
        "filter_levels": dict(DEFAULT_FILTER_LEVELS),   # which level each filter sits in (OR inside a level, AND between levels)
        "open_split": 50,            # business parameter: the user's choice
        "closed_split": 50,
    }


def get_config(profile: dict | None = None) -> dict:
    """Saved rules (session / Volume) on top of the data-driven defaults."""
    cfg = default_config(profile=profile)
    cfg.update(st.session_state.get("config") or {})
    cfg["filter_levels"] = filter_levels_of(cfg)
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
