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

# The four eligibility rules. `id` is what is saved inside each level, `check` is the on/off key that is derived
# from the levels (a rule is ON when it sits in a level), `file` is the input file the rule relies on.
FILTERS = [
    {"id": "distribution",  "check": "distribution",     "label": "Distribution channel based filter", "file": "distribution"},
    {"id": "speciality",    "check": "speciality_check", "label": "HCP specialty based filtration", "file": "app_speciality"},
    {"id": "customer_list", "check": "customer_list",    "label": "Exception HCP's",       "file": "exclusion_list"},
    {"id": "icd",           "check": "icd_check",        "label": "Indication Code based filter", "file": "icd_approved"},
]
FILTER_LABELS = {f["id"]: f["label"] for f in FILTERS}
FILTER_LEVELS = [1, 2, 3, 4]      # one per rule, so all four can be combined with AND
# Only used to fill `filter_levels` for an older version of the Databricks notebook (see with_derived).
DEFAULT_FILTER_LEVELS = {"distribution": 1, "speciality": 2, "customer_list": 2, "icd": 3}

# PLPD columns that are only needed while a check is on: {file id: {check key: required column}}
CONDITIONAL_COLUMNS = {"plpd": {"icd_check": ["Primary ICD", "Secondary ICD"]}}


def required_columns_for(file_id: str, cfg: dict | None = None) -> list:
    """Columns that must be mapped for a file: its fixed ones plus those of the checks that are switched on."""
    cfg = cfg if cfg is not None else get_config()
    base = list(REQUIRED_COLUMNS.get(file_id, {}).get("required_columns", []))
    extra = [col for check, cols in CONDITIONAL_COLUMNS.get(file_id, {}).items() if cfg.get(check) for col in cols]
    return base + [c for c in extra if c not in base]


def clean_levels(levels) -> dict:
    """
    {"1": [rule ids], "2": [...], "3": [...]}: only known rules, each rule in one level only
    (the lowest level wins), and every level always present.
    """
    known = {f["id"] for f in FILTERS}
    out, seen = {str(n): [] for n in FILTER_LEVELS}, set()
    for n in FILTER_LEVELS:
        for fid in (levels or {}).get(str(n), []) or []:
            if fid in known and fid not in seen:
                out[str(n)].append(fid)
                seen.add(fid)
    return out


def _legacy_levels(cfg: dict) -> dict:
    """Levels of a rules file saved before the level picker existed (on/off checks + one level per filter)."""
    saved = cfg.get("filter_levels") or {}
    out = {str(n): [] for n in FILTER_LEVELS}
    for f in FILTERS:
        if cfg.get(f["check"]):
            try:
                lvl = int(saved.get(f["id"], DEFAULT_FILTER_LEVELS[f["id"]]))
            except (TypeError, ValueError):
                lvl = DEFAULT_FILTER_LEVELS[f["id"]]
            out[str(lvl if lvl in FILTER_LEVELS else DEFAULT_FILTER_LEVELS[f["id"]])].append(f["id"])
    return out


def with_derived(cfg: dict) -> dict:
    """
    Make the saved rules consistent with the levels: a rule is ON when it sits in a level.
    `levels` is the source of truth for the Databricks notebook; the on/off keys and `filter_levels`
    are written too, so an older notebook keeps working.
    """
    cfg["levels"] = clean_levels(cfg.get("levels"))
    placed = {fid: int(n) for n, ids in cfg["levels"].items() for fid in ids}
    for f in FILTERS:
        cfg[f["check"]] = f["id"] in placed
    cfg["filter_levels"] = {f["id"]: placed.get(f["id"], DEFAULT_FILTER_LEVELS[f["id"]]) for f in FILTERS}
    return cfg


def logic_groups(cfg: dict) -> list:
    """[(level, [labels of the rules in it])] for the levels that have at least one rule."""
    levels = clean_levels(cfg.get("levels"))
    return [(n, [FILTER_LABELS[fid] for fid in levels[str(n)]]) for n in FILTER_LEVELS if levels[str(n)]]


def logic_text(cfg: dict) -> str:
    """The eligibility rule in words: OR inside a level, AND between levels."""
    groups = logic_groups(cfg)
    if not groups:
        return "No rules selected, so every sale counts as eligible."
    return " AND ".join("(" + " OR ".join(labels) + ")" for _, labels in groups)


def needed_file_ids(cfg: dict | None = None) -> list:
    """
    Ids of the files the run needs. A rule file (Specialty, Customer List, Distribution, ICD)
    is needed only while its rule sits in one of the levels.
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

    return with_derived({
        "year": year,
        "quarter": quarter,
        "products": [],
        "territories": [],
        "filter_logic": "AND",
        "territory_rule": "AND",     # kept for the Databricks notebook
        "speciality_rule": "AND",    # demographic time period used by the Specialty rule
        "levels": {"1": [], "2": [], "3": []},   # rules in each level: OR inside a level, AND between levels
        "open_split": 50,            # business parameter: the user's choice
        "closed_split": 50,
    })


def get_config(profile: dict | None = None) -> dict:
    """Saved rules (session / Volume) on top of the data-driven defaults."""
    cfg = default_config(profile=profile)
    saved = st.session_state.get("config") or {}
    cfg.update(saved)
    if "levels" not in saved:                 # rules saved by an older version
        cfg["levels"] = _legacy_levels(cfg)
    return with_derived(cfg)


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
    cfg = with_derived(dict(cfg))
    upload_json(CONFIG_PATH, cfg)
    st.session_state["config"] = cfg
