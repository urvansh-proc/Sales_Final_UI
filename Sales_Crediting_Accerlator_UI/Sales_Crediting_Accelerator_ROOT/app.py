"""Configure: period, input files and column mapping, territory handling, eligibility rules and levels, run."""

from backend.ui import footer, html, page_title, section, setup_page

setup_page("Configure")

import calendar
import re
from datetime import date
from html import escape

import streamlit as st

from backend import pipeline_runner as runner
from backend.app_state import clear_files, start_new_run
from backend.config_manager import (
    FILTERS, FILTER_LABELS, FILTER_LEVELS, LEGACY_RULES, QUARTERS, RULE_LABELS, SPLIT_CREDIT_RULE,
    TERRITORY_RULE_LABELS, clean_levels, default_config, get_config, logic_groups, logic_text, needed_file_ids,
    period_is_valid, required_columns_for, save_config, with_derived,
)
from backend.data_profile import get_profile, period_options, profile_problems
from backend.databricks_client import upload_json
from backend.output_manager import clear_output
from backend.run_archive import archive_run
from backend.sample_templates import sample_input_button
from backend.upload_manager import UploadProblem, save_upload, upload_id_of
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES
from config.settings import MAPPING_PATH

files = st.session_state.setdefault("uploaded_files", {})
mapping_state = st.session_state.setdefault("column_mapping", {})
versions = st.session_state.setdefault("upload_key_version", {})
FILES_BY_ID = {f["id"]: f for f in REQUIRED_FILES}
NAMES = {f["id"]: f["display_name"] for f in REQUIRED_FILES}

# The four input files, then the four rule files (one per eligibility rule).
CORE_FILES = [
    ("plpd", "PLPD", "Prescription data"),
    ("ztt", "ZTT", "ZIP to territory alignment"),
    ("open_demographics", "Open Demographics", "HCP demographics for the open territory"),
    ("closed_demographics", "Closed Demographics", "HCP demographics for the closed territory"),
]
RULE_FILE_NOTES = {
    "distribution": "Distribution file",
    "speciality": "App Speciality file",
    "customer_list": "Exclusion List file",
    "icd": "Approved ICD codes file",
}
RULE_FILES = [(f["file"], f["label"], RULE_FILE_NOTES[f["id"]]) for f in FILTERS]
RULE_OF_FILE = {f["file"]: f["id"] for f in FILTERS}

# ------------------------------------------------------------------ run in progress / finished
run = runner.get_run()
if runner.is_running(run):
    section("Crediting run", "The Databricks job is running. This page updates automatically.")
    box = st.empty()
    runner.follow(run, box)
    box.empty()
    st.rerun()

if run and not run.get("handled"):
    run["handled"] = True
    if run["result"] == "SUCCESS":
        st.session_state.pop("view_run_id", None)
        try:
            with st.spinner("Saving the output of this run..."):
                archive_run(run["run_id"], run.get("start_ms"), run.get("end_ms"))
        except Exception as exc:
            st.session_state["_archive_warning"] = (
                f"The run finished, but its output could not be saved for later: {exc}. "
                "Open Run history to try again.")
        st.switch_page("pages/3_Results.py")
    reason = run["result"] or run["state"]
    st.session_state["_run_failure"] = (f"The crediting run failed ({reason}). {run['message']}", run.get("url"))

# ------------------------------------------------------------------ title + start over
left, right = st.columns([3, 2])
with left:
    page_title("Configure", "Set the period, add the input files, choose the eligibility rules and run the calculation.")
with right:
    st.write("")
    b_files, b_new = st.columns(2)
    if b_files.button("Clear files", use_container_width=True):
        st.session_state["confirm_clear_files"] = True
    if b_new.button("Start new run", use_container_width=True):
        st.session_state["confirm_new_run"] = True

done = st.session_state.pop("_new_run_done", None)
if done:
    st.success(f"New run started. Removed {done['uploads']} uploaded file(s) and {done['output']} result file(s); "
               "rules, mapping and results are cleared.")

if st.session_state.get("confirm_clear_files"):
    st.warning("Delete all uploaded files and the column mapping from the Volume? Your rules and results are kept.")
    y, n, _ = st.columns([1.3, 1, 3])
    if y.button("Yes, delete files", type="primary", use_container_width=True):
        st.session_state.pop("confirm_clear_files", None)
        try:
            clear_files()
        except Exception as exc:
            st.error(f"Could not delete the files: {exc}")
            st.stop()
        st.rerun()
    if n.button("Cancel", use_container_width=True, key="cancel_clear_files"):
        st.session_state.pop("confirm_clear_files", None)
        st.rerun()

if st.session_state.get("confirm_new_run"):
    st.warning(
        "Start a new run? This permanently deletes the uploaded files, column mapping, saved rules and the "
        "results from the Volume, for everyone using the app. Past job runs stay in Run history."
    )
    y, n, _ = st.columns([1.3, 1, 3])
    if y.button("Yes, delete everything", type="primary", use_container_width=True):
        st.session_state.pop("confirm_new_run", None)
        try:
            st.session_state["_new_run_done"] = start_new_run()
        except Exception as exc:
            st.error(f"Could not clear the run: {exc}")
            st.stop()
        st.rerun()
    if n.button("Cancel", use_container_width=True):
        st.session_state.pop("confirm_new_run", None)
        st.rerun()

failure = st.session_state.get("_run_failure")
if failure:
    st.error(failure[0])
    if failure[1]:
        st.markdown(f"[Open the run in Databricks]({failure[1]})")

# ------------------------------------------------------------------ widget values
# Streamlit forgets a widget's value when you leave the page, so every visit (re)fills any
# missing field from the saved rules. Saved rules are reloaded from the Volume after a refresh.
profile = get_profile(files, mapping_state)
saved = get_config(profile)
periods = period_options(profile)
snapshot = {"mapping": {fid: dict(m) for fid, m in mapping_state.items()}}


def _ensure(key, value):
    if key not in st.session_state:
        st.session_state[key] = value


def _valid_or_drop(key, options):
    if key in st.session_state and st.session_state[key] not in options:
        del st.session_state[key]


if periods:
    years = sorted(periods)
    _valid_or_drop("cfg_year_sel", years)
    _ensure("cfg_year_sel", saved["year"] if saved["year"] in years else max(years))
    quarters_here = periods[st.session_state["cfg_year_sel"]]
    _valid_or_drop("cfg_quarter_sel", quarters_here)
    _ensure("cfg_quarter_sel", saved["quarter"] if saved["quarter"] in quarters_here else max(quarters_here))
else:
    _ensure("cfg_year_txt", saved["year"])
    _ensure("cfg_quarter_txt", saved["quarter"] if saved["quarter"] in QUARTERS else QUARTERS[0])

_ensure("cfg_spec_rule", saved["speciality_rule"])
_ensure("cfg_terr_rule", saved["territory_rule"])
_ensure("cfg_open", int(saved["open_split"]))
_ensure("cfg_closed", int(saved["closed_split"]))
for _n in FILTER_LEVELS:
    _ensure(f"cfg_lvl_{_n}", list(saved["levels"][str(_n)]))

# A rule sits in one level only: keep the first level it appears in.
_taken = set()
for _n in FILTER_LEVELS:
    st.session_state[f"cfg_lvl_{_n}"] = [r for r in st.session_state[f"cfg_lvl_{_n}"] if r not in _taken]
    _taken |= set(st.session_state[f"cfg_lvl_{_n}"])

# What the levels hold right now decides which files and columns are needed.
levels_now = clean_levels({str(n): st.session_state[f"cfg_lvl_{n}"] for n in FILTER_LEVELS})
cfg_now = with_derived({**saved, "levels": levels_now})
NEEDED = needed_file_ids(cfg_now)


def _dirty() -> None:
    """Runs only when the user changes a field (not when a field is re-filled)."""
    st.session_state["_cfg_dirty"] = True


def _reset_rules() -> None:
    """Back to the defaults."""
    fresh = default_config(profile=profile)
    for key in [k for k in st.session_state if k.startswith("cfg_")]:
        del st.session_state[key]
    st.session_state["_cfg_dirty"] = False
    st.session_state["config"] = fresh
    try:
        save_config(fresh)
    except Exception:
        pass


def _quarter_dates(year, quarter):
    """Start and end date of a calendar quarter, e.g. Q2 2025 -> 01 Apr 2025 and 30 Jun 2025."""
    try:
        y, q = int(year), QUARTERS.index(quarter) + 1
        first_month = 3 * (q - 1) + 1
        last_month = first_month + 2
        start = date(y, first_month, 1)
        end = date(y, last_month, calendar.monthrange(y, last_month)[1])
        return start.strftime("%d %b %Y"), end.strftime("%d %b %Y")
    except (ValueError, TypeError):
        return "-", "-"


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def _upload_card(fid: str, title: str, note: str) -> None:
    """One upload box: title, sample input, file picker and the saved-file status."""
    spec = FILES_BY_ID[fid]
    html(f'<div class="sc-card"><h4>{escape(title)}</h4><p>{escape(note)}</p></div>')
    sample_input_button(fid)
    picked = st.file_uploader(
        f"Browse {title}", type=spec["extensions"],
        key=f"{fid}_{versions.get(fid, 0)}", label_visibility="collapsed",
    )
    if picked is not None:
        previous = files.get(fid)
        if previous is None or previous.get("upload_id") != upload_id_of(picked):
            try:
                with st.spinner(f"Saving {picked.name} to the Volume..."):
                    save_upload(fid, picked, files, mapping_state)
            except UploadProblem as exc:
                st.error(f"{exc}")
            except Exception as exc:
                files.pop(fid, None)
                st.error(f"Could not save {picked.name}: {exc}")

    info = files.get(fid)
    if info and info.get("path"):
        html(f'<div class="sc-status ok">Saved: <b>{escape(str(info["filename"]))}</b> · '
             f'{int(info["rows"] or 0):,} rows · {info["columns"]} columns · {info["size"]} MB</div>')
        expected = {_norm(c) for c in REQUIRED_COLUMNS.get(fid, {}).get("required_columns", [])}
        have = {_norm(c) for c in info.get("column_names") or []}
        if expected and not (expected & have):
            st.warning(f"None of the expected {spec['display_name']} columns were found by name. "
                       "Check that this is the right file.")
        rule = RULE_OF_FILE.get(fid)
        if rule and fid not in NEEDED:
            st.caption(f"Not used yet: {FILTER_LABELS[rule]} is not in any level.")
    else:
        html('<div class="sc-status">Waiting for file</div>')


def _upload_grid(items) -> None:
    for i in range(0, len(items), 2):
        for col, item in zip(st.columns(2, gap="medium"), items[i:i + 2]):
            with col:
                _upload_card(*item)


def _persist_mapping() -> None:
    if mapping_state != snapshot["mapping"]:
        try:
            upload_json(MAPPING_PATH, mapping_state)
        except Exception as exc:
            st.warning(f"Could not save the mapping to the Volume: {exc}")
        snapshot["mapping"] = {fid: dict(m) for fid, m in mapping_state.items()}


def _mapping_block(file_ids) -> None:
    """Column mapping for the uploaded files of one group; columns with matching names are pre-selected."""
    shown = [fid for fid in file_ids if fid in NEEDED and files.get(fid, {}).get("path")]
    if not shown:
        return
    html('<div class="sc-sub2">Column mapping</div>')
    for fid in shown:
        info = files[fid]
        required = required_columns_for(fid, cfg_now)       # includes the PLPD ICD columns while ICD is in a level
        names = info.get("column_names") or []
        saved_map = mapping_state.get(fid, {})
        by_name = {_norm(n): n for n in names}
        suggestion = {c: saved_map.get(c) or by_name.get(_norm(c)) for c in required}
        done_n = sum(1 for c in required if suggestion.get(c) in names)

        with st.expander(f"{NAMES.get(fid, fid)}: {done_n} of {len(required)} columns mapped",
                         expanded=done_n < len(required)):
            grid = st.columns(2)
            chosen = {}
            for i, col in enumerate(required):
                options = ["Select column"] + names
                current_col = suggestion.get(col)
                idx = options.index(current_col) if current_col in options else 0
                pick = grid[i % 2].selectbox(
                    col, options, index=idx, key=f"map_{fid}_{col}_{info.get('upload_id') or info['filename']}",
                )
                if pick != options[0]:
                    chosen[col] = pick
            mapping_state[fid] = chosen

            reused = {v for v in chosen.values() if list(chosen.values()).count(v) > 1}
            if reused:
                st.warning("The same source column is used for more than one field: " + ", ".join(sorted(reused)))


main, side = st.columns([2.9, 1.25], gap="large")

with main:
    for note in profile_problems(profile):
        st.warning(note)

    # ---- sales crediting time period
    section("Sales crediting time period", "Choose the quarter included in this run.")
    c_quarter, c_year, c_start, c_end = st.columns(4)
    if periods:
        year = c_year.selectbox("Year", sorted(periods), key="cfg_year_sel", on_change=_dirty)
        quarter = c_quarter.selectbox("Quarter", periods[year], key="cfg_quarter_sel", on_change=_dirty)
        plpd = profile.get("plpd") or {}
        st.caption(f"Periods come from the PLPD data ({plpd.get('date_min')} to {plpd.get('date_max')}).")
    else:
        year = c_year.text_input("Year", key="cfg_year_txt", placeholder="e.g. 2026", on_change=_dirty).strip()
        quarter = c_quarter.selectbox("Quarter", QUARTERS, key="cfg_quarter_txt", on_change=_dirty)
        st.caption("Add the PLPD file below and map its Prescription Date to choose from the periods in your data.")
    start_text, end_text = _quarter_dates(year, quarter)
    c_start.text_input("Start Date", value=start_text, disabled=True)
    c_end.text_input("End Date", value=end_text, disabled=True)
    html('<hr class="sc-divider">')

    # ---- input files + their mapping
    section("Input files", "Add the PLPD, ZTT, open demographics and closed demographics files. "
                           "Each file is saved to the Volume as soon as you select it.")
    _upload_grid(CORE_FILES)
    _mapping_block([f[0] for f in CORE_FILES])
    _persist_mapping()

    # The period list is read from the PLPD file using its mapped columns. When the file or its mapping
    # just changed, read it again and redraw so the period selectors above show the new values.
    profile_after = get_profile(files, mapping_state)
    if (period_options(profile_after), profile_problems(profile_after)) != (periods, profile_problems(profile)):
        st.rerun()
    html('<hr class="sc-divider">')

    # ---- time period for the demographic selection
    section("Time period for demographic selection",
            "Which demographic file the Specialty rule reads the HCP specialty from.")
    spec_rule = st.selectbox("Time period", LEGACY_RULES, key="cfg_spec_rule", on_change=_dirty,
                             format_func=lambda v: RULE_LABELS.get(v, v))
    st.caption("AND: approved in both the open and the closed demographics. OR: approved in either. "
               "Frozen alignment: open demographics only. Latest alignment: closed demographics only.")
    html('<hr class="sc-divider">')

    # ---- crediting conflicts from in-quarter territory changes (+ split)
    section("Handling crediting conflicts", "Due to in-quarter territory changes.")
    terr_rule = st.selectbox("Time for which Territory to be considered", LEGACY_RULES,
                             key="cfg_terr_rule", on_change=_dirty,
                             format_func=lambda v: TERRITORY_RULE_LABELS.get(v, v))
    split_credit = terr_rule == SPLIT_CREDIT_RULE     # only splitting credit needs an open/closed proportion
    if split_credit:
        st.markdown("**Split proportion**")
        st.caption("Define how eligible sales are apportioned between open and closed credit.")
        c1, c2, c3 = st.columns(3)
        c1.text_input("Split Type", value="Custom", disabled=True)
        open_split = c2.number_input("Open credit (%)", 0, 100, step=1, key="cfg_open", on_change=_dirty)
        closed_split = c3.number_input("Closed credit (%)", 0, 100, step=1, key="cfg_closed", on_change=_dirty)
        total = int(open_split) + int(closed_split)
        (st.success if total == 100 else st.error)(
            f"Total allocation: {total}%" + ("" if total == 100 else " - must equal 100%"))
    else:
        open_split, closed_split = int(saved["open_split"]), int(saved["closed_split"])   # not used for this rule
        total = int(open_split) + int(closed_split)
    split_ok = (not split_credit) or total == 100
    html('<hr class="sc-divider">')

    # ---- rule files + their mapping
    section("Eligibility rule files", "Add the file for each rule you want to use. "
                                      "A file is needed only for a rule that is placed in a level below.")
    _upload_grid(RULE_FILES)
    _mapping_block([f[0] for f in RULE_FILES])
    _persist_mapping()
    html('<hr class="sc-divider">')

    # ---- levels
    section("Eligibility levels",
            "Place each rule in a level. A sale passes a level if it passes any rule in that level (OR). "
            "It is eligible only if it passes every level (AND). A rule can be in one level only.")
    for col, n in zip(st.columns(3, gap="medium"), FILTER_LEVELS):
        elsewhere = {r for m in FILTER_LEVELS if m != n for r in st.session_state[f"cfg_lvl_{m}"]}
        col.multiselect(
            f"Level {n}", [f["id"] for f in FILTERS if f["id"] not in elsewhere], key=f"cfg_lvl_{n}",
            format_func=FILTER_LABELS.get, placeholder="Select rules", on_change=_dirty,
        )
    levels_final = clean_levels({str(n): st.session_state[f"cfg_lvl_{n}"] for n in FILTER_LEVELS})
    st.info("Eligibility rule: " + logic_text({"levels": levels_final}))

    current = {
        "year": str(year).strip(), "quarter": quarter,
        "products": [], "territories": [], "filter_logic": "AND",   # no sales scope: everything is included
        "territory_rule": terr_rule, "speciality_rule": spec_rule,
        "levels": levels_final,
        "open_split": int(open_split), "closed_split": int(closed_split),
    }
    current = with_derived(current)
    period_ok = period_is_valid(current, profile_after)
    if current["year"] and not period_ok:
        st.error("This period is not valid" + (" for the uploaded data." if periods else ": use a 4-digit year."))

    # ---- autosave: a change you make is saved straight away
    if st.session_state.get("_cfg_dirty") and split_ok and (period_ok or not current["year"]):
        try:
            save_config(current)
            st.session_state["_cfg_dirty"] = False
            st.caption("Saved")
        except Exception as exc:
            st.warning(f"Could not save the rules to the Volume: {exc}")

    html('<hr class="sc-divider">')

    # ---- run
    section("Run crediting")
    NEEDED_NOW = needed_file_ids(current)
    uploaded_ids = [fid for fid in NEEDED_NOW if files.get(fid, {}).get("path")]
    missing_ids = [fid for fid in NEEDED_NOW if fid not in uploaded_ids]
    st.progress(len(uploaded_ids) / len(NEEDED_NOW), text=f"{len(uploaded_ids)} of {len(NEEDED_NOW)} required files uploaded")
    mapped_ok = all(
        all(mapping_state.get(fid, {}).get(c) for c in required_columns_for(fid, current))
        for fid in NEEDED_NOW
    )
    ready = not missing_ids and mapped_ok and period_ok and split_ok and runner.job_configured()

    if not runner.job_configured():
        st.error("JOB_ID is not configured. In Databricks add the job as an App resource with key `job`, then redeploy.")
    elif missing_ids:
        st.info("Add the remaining files to continue: " + ", ".join(NAMES[i] for i in missing_ids) + ".")
    elif not mapped_ok:
        st.info("Map every required column to continue.")
    elif not period_ok:
        st.warning("Choose a period that is in the uploaded data.")
    elif not split_ok:
        st.warning("The open and closed split must total 100%.")
    else:
        st.success(f"Ready to run for {current['quarter']} {current['year']}.")

    b1, _, b2 = st.columns([1, 2, 1])
    b1.button("Reset rules", on_click=_reset_rules, use_container_width=True)
    if b2.button("Run crediting", type="primary", disabled=not ready, use_container_width=True):
        try:
            save_config(current)
            st.session_state.pop("view_run_id", None)
            st.session_state.pop("_run_failure", None)
            clear_output()          # never show an earlier run's results next to a new run
            runner.start_run()
        except Exception as exc:
            st.error(f"Could not start the job: {exc}")
        else:
            st.rerun()

with side:
    plpd = profile_after.get("plpd") or {}
    rows = [
        ("Period", f"{quarter} {escape(str(year))}" if year else "Not set"),
        ("Demographic time period", escape(RULE_LABELS.get(spec_rule, spec_rule))),
        ("Territory rule", escape(TERRITORY_RULE_LABELS.get(terr_rule, terr_rule))),
    ]
    body = "".join(f'<div class="row"><span>{k}</span><span>{v}</span></div>' for k, v in rows)
    body += '<hr><div class="row"><span>Eligibility levels</span><span></span></div>'
    groups = logic_groups(current)
    if groups:
        body += "".join(
            f'<div class="row"><span>Level {n}</span><span>{escape(" or ".join(labels))}</span></div>'
            for n, labels in groups)
    body += f'<div class="note">{escape(logic_text(current))}</div>'
    data_rows = f'<div class="row"><span>Files uploaded</span><span>{len(uploaded_ids)}/{len(NEEDED_NOW)}</span></div>'
    if plpd.get("date_min"):
        data_rows += f'<div class="row"><span>Data range</span><span>{plpd["date_min"]} to {plpd["date_max"]}</span></div>'
    split_rows = (
        '<hr><div class="row"><span>Credit split</span><span></span></div>'
        f'<div class="row"><span><b>{open_split}%</b> open</span><span><b>{closed_split}%</b> closed</span></div>'
    ) if split_credit else ""
    html(
        '<div class="sc-snap"><h5>Rule snapshot</h5>'
        f'<div class="big">{quarter + " " + escape(str(year)) if year else "No period yet"}</div>{body}'
        f'{split_rows}<hr>{data_rows}'
        '<hr><div class="note">Verify plan-specific policy and source-field definitions with your '
        'incentive governance team before operational use.</div></div>'
    )

footer()
