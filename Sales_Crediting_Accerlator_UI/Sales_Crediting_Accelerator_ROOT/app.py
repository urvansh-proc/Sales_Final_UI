"""Business rule Configuration: IC quarter, input files and column mapping, territory handling, eligibility rules and levels, run."""

from backend.ui import footer, html, label_with_help, section, setup_page

setup_page("Business rule Configuration")

import base64
import calendar
import re
from datetime import date
from html import escape

import streamlit as st

from backend import pipeline_runner as runner
from backend.app_state import start_new_run
from backend.config_manager import (
    FILTERS, FILTER_LABELS, FILTER_LEVELS, LEGACY_RULES, QUARTERS, RULE_LABELS, SPLIT_CREDIT_RULE,
    TERRITORY_RULE_LABELS, clean_levels, get_config, logic_text, needed_file_ids,
    period_is_valid, required_columns_for, save_config, with_derived,
)
from backend.data_profile import get_profile, period_options, profile_problems
from backend.databricks_client import upload_json
from backend.output_manager import clear_output
from backend.run_archive import archive_run
from backend.sample_templates import XLSX_MIME, sample_xlsx
from config.sample_columns import SAMPLE_COLUMNS
from backend.upload_manager import UploadProblem, save_upload, upload_id_of
from config.required_files import REQUIRED_FILES
from config.settings import MAPPING_PATH

files = st.session_state.setdefault("uploaded_files", {})
mapping_state = st.session_state.setdefault("column_mapping", {})
versions = st.session_state.setdefault("upload_key_version", {})
FILES_BY_ID = {f["id"]: f for f in REQUIRED_FILES}
NAMES = {f["id"]: f["display_name"] for f in REQUIRED_FILES}
NAMES["plpd"] = "Prescription detail"

# The four input files, then the four rule files (one per eligibility rule).
CORE_FILES = [
    ("plpd", "Prescription detail", "Raw Prescriber/Patient level Dispense details"),
    ("ztt", "ZTT", "ZIP to territory alignment"),
]
# HCP demographic details: two files side by side in one row.
DEMOGRAPHICS = [
    ("open_demographics", "Frozen Alignment", "Open demographic"),
    ("closed_demographics", "Latest Alignment", "Closed demographic"),
]
# The four eligibility filters: (rule id, name, description). Two per row, each with a Yes / No switch.
RULE_CARDS = [
    ("speciality", "HCP specialty based filtration", "Filtration based on approved specialties by Product"),
    ("customer_list", "Exception HCP's", "HCP list treated as exception"),
    ("icd", "Indication Code based filter", "Filter the dispense based on ICD codes"),
    ("distribution", "Distribution channel based filter",
     "Filter prescription based on the distribution channel / Class of trade"),
]
FILE_OF_RULE = {f["id"]: f["file"] for f in FILTERS}
# Names as the person sees them on the page (used in the "can't run yet" messages).
UI_NAMES = {fid: title for fid, title, _ in CORE_FILES + DEMOGRAPHICS}
UI_NAMES.update({FILE_OF_RULE[rid]: title for rid, title, _ in RULE_CARDS})

# Text of the ? popups
TIME_PERIOD_HELP = [
    ("AND", "Specialty has to be approved in both Frozen and Latest alignment"),
    ("OR", "Specialty has to be approved in either Frozen or Latest alignment"),
    ("Frozen Alignment", "Specialty has to be approved in the Frozen alignment only"),
    ("Latest Alignment", "Specialty has to be approved in the Latest alignment only"),
]
CREDITING_RULE_HELP = [
    ("AND - Splitting Credit", "Credit is split between the territories using the splitting percentage"),
    ("OR - Double Crediting", "Credit goes to both territories"),
    ("Frozen Alignment", "Credit goes only to the Frozen alignment territory"),
    ("Latest Alignment", "Credit goes only to the Latest alignment territory"),
]

# ------------------------------------------------------------------ run in progress / finished
run = runner.get_run()
if runner.is_running(run):
    section("Crediting run", "The job is running. This page refreshes on its own.")
    box = st.empty()
    runner.follow(run, box)
    box.empty()
    st.rerun()

if run and not run.get("handled"):
    run["handled"] = True
    if run["result"] == "SUCCESS":
        st.session_state.pop("view_run_id", None)
        try:
            with st.spinner("Saving this run's output..."):
                archive_run(run["run_id"], run.get("start_ms"), run.get("end_ms"))
        except Exception as exc:
            st.session_state["_archive_warning"] = (
                f"The run finished, but its output couldn't be saved for later ({exc}). "
                "You can try again from Run history.")
        st.switch_page("pages/3_Results.py")
    reason = run["result"] or run["state"]
    st.session_state["_run_failure"] = (f"The run failed ({reason}). {run['message']}", run.get("url"))

done = st.session_state.pop("_new_run_done", None)
if done:
    st.success(f"Fresh start. Removed {done['uploads']} uploaded file(s) and {done['output']} result file(s), "
               "and cleared the rules and mapping.")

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

# Yes / No for each filter. Saved with the rules; an older save falls back to "is the rule in a level".
_placed = {r for _n in FILTER_LEVELS for r in saved["levels"][str(_n)]}
_applied = saved.get("apply_filters")
for _f in FILTERS:
    _on = (_f["id"] in _applied) if isinstance(_applied, list) else (_f["id"] in _placed)
    _ensure(f"cfg_use_{_f['id']}", "Yes" if _on else "No")

# A rule sits in one level only: keep the first level it appears in. A filter answered No is left out.
_taken = set()
for _n in FILTER_LEVELS:
    st.session_state[f"cfg_lvl_{_n}"] = [
        r for r in st.session_state[f"cfg_lvl_{_n}"]
        if r not in _taken and st.session_state[f"cfg_use_{r}"] == "Yes"
    ]
    _taken |= set(st.session_state[f"cfg_lvl_{_n}"])

# What the levels hold right now decides which files and columns are needed.
levels_now = clean_levels({str(n): st.session_state[f"cfg_lvl_{n}"] for n in FILTER_LEVELS})
cfg_now = with_derived({**saved, "levels": levels_now})
NEEDED = needed_file_ids(cfg_now)


def _dirty() -> None:
    """Runs only when the user changes a field (not when a field is re-filled)."""
    st.session_state["_cfg_dirty"] = True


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


def _required_for(fid: str) -> list:
    """Columns that must be mapped for a file (includes the PLPD ICD columns while ICD is in a level)."""
    return required_columns_for(fid, cfg_now)


def _auto_map(fid: str) -> None:
    """Keep earlier choices that still exist in the file and match the remaining columns by name."""
    info = files.get(fid) or {}
    names = info.get("column_names") or []
    if not names:
        return
    saved_map = mapping_state.get(fid, {})
    by_name = {_norm(n): n for n in names}
    found = {}
    for col in _required_for(fid):
        pick = saved_map.get(col) if saved_map.get(col) in names else by_name.get(_norm(col))
        if pick:
            found[col] = pick
    if found != saved_map:
        mapping_state[fid] = found


def _mapped_count(fid: str) -> tuple:
    names = (files.get(fid) or {}).get("column_names") or []
    required = _required_for(fid)
    mapping = mapping_state.get(fid, {})
    return sum(1 for c in required if mapping.get(c) in names), len(required)


@st.dialog("Column mapping", width="large")
def _mapping_dialog(fid: str) -> None:
    """Popup for one file. Picking columns only redraws this popup; the page updates when you press Save."""
    info = files[fid]
    names = info.get("column_names") or []
    required = _required_for(fid)
    current = mapping_state.get(fid, {})
    by_name = {_norm(n): n for n in names}
    token = info.get("upload_id") or info.get("filename")

    st.markdown(f"**{NAMES.get(fid, fid)}** · {info.get('filename')}")
    st.caption("Columns with the same name are already matched. Change the ones that aren't right, then press Save.")

    options = ["Select column"] + names
    grid = st.columns(2)
    chosen = {}
    for i, col in enumerate(required):
        start = current.get(col) if current.get(col) in names else by_name.get(_norm(col))
        pick = grid[i % 2].selectbox(
            col, options, index=options.index(start) if start in options else 0, key=f"map_{fid}_{col}_{token}",
        )
        if pick != options[0]:
            chosen[col] = pick

    reused = {v for v in chosen.values() if list(chosen.values()).count(v) > 1}
    if reused:
        st.warning("One source column is mapped to more than one field: " + ", ".join(sorted(reused)))
    missing = [c for c in required if c not in chosen]
    if missing:
        st.caption(f"Still to map: {', '.join(missing)}")

    if st.button("Save mapping", type="primary", use_container_width=True, key=f"map_save_{fid}"):
        mapping_state[fid] = chosen
        try:
            upload_json(MAPPING_PATH, mapping_state)
        except Exception as exc:
            st.error(f"Couldn't save the mapping to the Volume: {exc}")
            return
        st.rerun()        # closes the popup and refreshes the quarter list and the Run button


def _two_cols():
    """Two equal columns with a little extra room between them."""
    left, _gap, right = st.columns([1, 0.06, 1], gap="medium")
    return left, right


def _sample_link(fid: str) -> str:
    """Blue 'Sample Input' link that downloads the blank column-header Excel file (no server round trip)."""
    if fid not in SAMPLE_COLUMNS:
        return ""
    data = base64.b64encode(sample_xlsx(fid)).decode()
    name = NAMES.get(fid, fid).replace(" ", "_")
    return (f'<a class="sc-samp" href="data:{XLSX_MIME};base64,{data}" '
            f'download="{name}_sample_input.xlsx" title="Blank Excel file with the expected column headers">Sample Input</a>')


def _label_row(fid: str, title: str, note: str = "") -> None:
    """The file name with its Sample Input link right after it on the same line, then a one-line description."""
    html(f'<div class="sc-labelline"><span class="sc-ft">{escape(title)}</span>{_sample_link(fid)}</div>')
    if note:
        html(f'<div class="sc-fd">{escape(note)}</div>')


def _file_body(fid: str, title: str) -> None:
    """Upload field, then the Map columns button and the mapping / size status. No border or box."""
    spec = FILES_BY_ID[fid]
    picked = st.file_uploader(
        f"Browse {title}", type=spec["extensions"],
        key=f"{fid}_{versions.get(fid, 0)}", label_visibility="collapsed",
    )
    if picked is not None:
        previous = files.get(fid)
        if previous is None or previous.get("upload_id") != upload_id_of(picked):
            try:
                with st.spinner(f"Uploading {picked.name}..."):
                    save_upload(fid, picked, files, mapping_state)
            except UploadProblem as exc:
                st.error(f"{exc}")
            except Exception as exc:
                files.pop(fid, None)
                st.error(f"Couldn't save {picked.name}: {exc}")

    info = files.get(fid)
    has_file = bool(info and info.get("path"))
    if has_file:
        _auto_map(fid)

    map_col, status_col = st.columns([1.3, 3], vertical_alignment="center")
    with map_col:
        html('<span class="sc-map-mark"></span>')          # marker: the CSS makes the next button compact
        open_map = st.button("Map columns", key=f"map_open_{fid}", disabled=not has_file, use_container_width=True)
    if open_map:
        for key in [k for k in st.session_state if k.startswith(f"map_{fid}_")]:
            del st.session_state[key]          # start from what is saved, not from an older popup
        _mapping_dialog(fid)

    with status_col:
        if has_file:
            done, total = _mapped_count(fid)
            css = "ok" if done == total else "warn"
            mark = "✓" if done == total else "!"
            tail = "" if done == total else " (map the rest)"
            html(f'<div class="sc-status"><span class="sc-map {css}">{mark} {done} of {total} columns mapped{tail}</span>'
                 f' · {int(info["rows"] or 0):,} rows · {info["columns"]} columns · {info["size"]} MB</div>')
        else:
            html('<div class="sc-status">No file uploaded</div>')


def _upload_row(fid: str, title: str, note: str) -> None:
    """One file per row: name, sample button and description on the left, upload field on the right."""
    left, right = st.columns([1.5, 3], gap="large")
    with left:
        _label_row(fid, title, note)
    with right:
        _file_body(fid, title)


def _upload_rows(items) -> None:
    for item in items:
        _upload_row(*item)


def _demographic_pair() -> None:
    """Frozen (open) and Latest (closed) demographics side by side in one row."""
    for col, (fid, title, note) in zip(_two_cols(), DEMOGRAPHICS):
        with col:
            _label_row(fid, title, note)
            _file_body(fid, title)


def _rule_card(rid: str, title: str, note: str) -> None:
    """One filter: name + sample button, description, Yes / No, and the upload field only when Yes."""
    fid = FILE_OF_RULE[rid]
    _label_row(fid, title, note)
    st.radio("Apply this filter", ["Yes", "No"], key=f"cfg_use_{rid}", horizontal=True, on_change=_dirty)
    if st.session_state[f"cfg_use_{rid}"] == "Yes":
        _file_body(fid, title)
    else:
        html('<div class="sc-off">This filter is off, so no file is needed.</div>')


def _persist_mapping() -> None:
    if mapping_state != snapshot["mapping"]:
        try:
            upload_json(MAPPING_PATH, mapping_state)
        except Exception as exc:
            st.warning(f"Couldn't save the mapping to the Volume: {exc}")
        snapshot["mapping"] = {fid: dict(m) for fid, m in mapping_state.items()}


for note in profile_problems(profile):
    st.warning(note)

# ---- sales crediting time period
section("Sales crediting time period", "Choose the IC quarter included in this run.")
c_quarter, c_year, c_start, c_end = st.columns(4)
if periods:
    year = c_year.selectbox("Year", sorted(periods), key="cfg_year_sel", on_change=_dirty)
    quarter = c_quarter.selectbox("Quarter", periods[year], key="cfg_quarter_sel", on_change=_dirty)
    plpd = profile.get("plpd") or {}
    st.caption(f"Quarters are read from your PLPD data ({plpd.get('date_min')} to {plpd.get('date_max')}).")
else:
    year = c_year.text_input("Year", key="cfg_year_txt", placeholder="e.g. 2026", on_change=_dirty).strip()
    quarter = c_quarter.selectbox("Quarter", QUARTERS, key="cfg_quarter_txt", on_change=_dirty)
    st.caption("Upload the PLPD file below and map its Prescription Date column. The quarters in your data will show up here.")
start_text, end_text = _quarter_dates(year, quarter)
c_start.text_input("Start Date", value=start_text, disabled=True)
c_end.text_input("End Date", value=end_text, disabled=True)
html('<hr class="sc-divider">')

# ---- input files + their mapping
section("Input files")
_upload_row(*CORE_FILES[0])
html('<hr class="sc-divider sc-sep">')
_upload_row(*CORE_FILES[1])
_persist_mapping()
html('<hr class="sc-divider">')

# ---- HCP demographic details (open and closed side by side)
section("HCP Demographic Details")
_demographic_pair()
_persist_mapping()

# The period list is read from the PLPD file using its mapped columns. When the file or its mapping
# just changed, read it again and redraw so the period selectors above show the new values.
profile_after = get_profile(files, mapping_state)
if (period_options(profile_after), profile_problems(profile_after)) != (periods, profile_problems(profile)):
    st.rerun()
html('<hr class="sc-divider">')

# ---- time period for selection (left) and crediting conflicts (right), one row
col_time, col_credit = _two_cols()

with col_time:
    html('<div class="sc-sec"><span class="t">Time period for Selection</span></div>'
         '<div class="sc-secsub sc-fixh">Decides which period demographics are used for HCP\'s details like specialty / ZIP.</div>')
    label_with_help("Time period", TIME_PERIOD_HELP)
    spec_rule = st.selectbox("Time period", LEGACY_RULES, key="cfg_spec_rule", on_change=_dirty,
                             format_func=lambda v: RULE_LABELS.get(v, v), label_visibility="collapsed")

with col_credit:
    html('<div class="sc-sec"><span class="t">Handling Crediting Conflicts</span></div>'
         '<div class="sc-secsub sc-fixh">Decides the credit distribution among territories for the transferred HCP\'s.</div>')
    label_with_help("Crediting Rule", CREDITING_RULE_HELP)
    terr_rule = st.selectbox("Crediting Rule", LEGACY_RULES, key="cfg_terr_rule", on_change=_dirty,
                             format_func=lambda v: TERRITORY_RULE_LABELS.get(v, v), label_visibility="collapsed")
    split_credit = terr_rule == SPLIT_CREDIT_RULE     # only splitting credit needs an open/closed proportion
    if split_credit:
        st.markdown("**Split proportion**")
        st.caption("Set how credit is shared between the open and closed territories.")
        c1, c2, c3 = st.columns(3)
        c1.text_input("Split Type", value="Custom", disabled=True)
        open_split = c2.number_input("Open credit (%)", 0, 100, step=1, key="cfg_open", on_change=_dirty)
        closed_split = c3.number_input("Closed credit (%)", 0, 100, step=1, key="cfg_closed", on_change=_dirty)
        total = int(open_split) + int(closed_split)
        (st.success if total == 100 else st.error)(
                f"Open + closed = {total}%" + ("" if total == 100 else ". It needs to add up to 100%."))
    else:
        open_split, closed_split = int(saved["open_split"]), int(saved["closed_split"])   # not used for this rule
        total = int(open_split) + int(closed_split)
split_ok = (not split_credit) or total == 100
html('<hr class="sc-divider">')

# ---- rule files + their mapping
section("Eligibility rule files")
for _i, _pair in enumerate((RULE_CARDS[:2], RULE_CARDS[2:])):
    if _i:
        html('<div class="sc-rowgap"></div>')
    for _col, _card in zip(_two_cols(), _pair):
        with _col:
            _rule_card(*_card)
_persist_mapping()
html('<hr class="sc-divider">')

# ---- levels
section("Set Filtration Priority",
    "Put each rule in a level. A sale clears a level if it meets any rule in it (OR), and it's eligible "
    "only when it clears every level (AND). A rule can sit in one level only.")
for col, n in zip(st.columns(3, gap="medium"), FILTER_LEVELS):
    elsewhere = {r for m in FILTER_LEVELS if m != n for r in st.session_state[f"cfg_lvl_{m}"]}
    col.multiselect(
        f"Level {n}", [f["id"] for f in FILTERS
                       if f["id"] not in elsewhere and st.session_state[f"cfg_use_{f['id']}"] == "Yes"],
        key=f"cfg_lvl_{n}",
        format_func=FILTER_LABELS.get, placeholder="Choose rules", on_change=_dirty,
    )
levels_final = clean_levels({str(n): st.session_state[f"cfg_lvl_{n}"] for n in FILTER_LEVELS})
st.info("**Current logic:** " + logic_text({"levels": levels_final}))
_unplaced = [FILTER_LABELS[f["id"]] for f in FILTERS
             if st.session_state[f"cfg_use_{f['id']}"] == "Yes" and f["id"] not in {r for v in levels_final.values() for r in v}]
if _unplaced:
    st.caption("Not applied yet, because it isn't in a level: " + ", ".join(_unplaced) + ".")

current = {
    "year": str(year).strip(), "quarter": quarter,
    "products": [], "territories": [], "filter_logic": "AND",   # no sales scope: everything is included
    "territory_rule": terr_rule, "speciality_rule": spec_rule,
    "levels": levels_final,
    "open_split": int(open_split), "closed_split": int(closed_split),
    "apply_filters": [f["id"] for f in FILTERS if st.session_state[f"cfg_use_{f['id']}"] == "Yes"],
}
current = with_derived(current)
period_ok = period_is_valid(current, profile_after)
if current["year"] and not period_ok:
    st.error("That quarter doesn't work" + (" with the uploaded data." if periods else ": use a 4-digit year."))

# ---- autosave: a change you make is saved straight away
if st.session_state.get("_cfg_dirty") and split_ok and (period_ok or not current["year"]):
    try:
        save_config(current)
        st.session_state["_cfg_dirty"] = False
        st.caption("Changes saved")
    except Exception as exc:
        st.warning(f"Couldn't save the rules to the Volume: {exc}")

html('<hr class="sc-divider">')

# ---- run
section("Run crediting")
# Everything that would stop the run, collected in one place.
YES_RULES = [r for r in FILE_OF_RULE if st.session_state[f"cfg_use_{r}"] == "Yes"]
REQUIRED_IDS = list(dict.fromkeys(needed_file_ids(current) + [FILE_OF_RULE[r] for r in YES_RULES]))
problems = []
if not runner.job_configured():
    problems.append("The Databricks job isn't linked yet. Add it as an app resource with the key job, then redeploy.")
missing = [UI_NAMES.get(f, f) for f in REQUIRED_IDS if not files.get(f, {}).get("path")]
if missing:
    problems.append("Upload the missing file(s): " + ", ".join(missing) + ".")
unmapped = []
for fid in REQUIRED_IDS:
    info = files.get(fid) or {}
    if not info.get("path"):
        continue
    names = info.get("column_names") or []
    gaps = [c for c in required_columns_for(fid, current) if mapping_state.get(fid, {}).get(c) not in names]
    if gaps:
        unmapped.append(f"{UI_NAMES.get(fid, fid)} ({', '.join(gaps)})")
if unmapped:
    problems.append("Map the required columns: " + "; ".join(unmapped) + ".")
if not current["year"] or not current["quarter"]:
    problems.append("Choose the year and quarter for this run.")
elif not period_ok:
    problems.append(f"{current['quarter']} {current['year']} isn't in the uploaded data. Pick a quarter that exists in it.")
if not split_ok:
    problems.append("Open and closed credit need to add up to 100%.")
ready = not problems

if problems:
    items = "".join(f"<li>{escape(p)}</li>" for p in problems)
    html(f'<div class="sc-warnbox"><div class="sc-warnbox-t">Can\'t run yet. Please fix the following:</div><ul>{items}</ul></div>')
else:
    st.success(f"Ready to run {current['quarter']} {current['year']}.")

b1, _, b2 = st.columns([1, 2, 1])
if b1.button("Start new run", use_container_width=True):
    st.session_state["confirm_new_run"] = True
if b2.button("Run crediting", type="primary", disabled=not ready, use_container_width=True):
    try:
        save_config(current)
        st.session_state.pop("view_run_id", None)
        st.session_state.pop("_run_failure", None)
        clear_output()          # never show an earlier run's results next to a new run
        runner.start_run()
    except Exception as exc:
        st.error(f"Couldn't start the job: {exc}")
    else:
        st.rerun()

if st.session_state.get("confirm_new_run"):
    st.warning(
        "Start a new run? This permanently removes the uploaded files, column mapping, saved rules and results "
        "from the Volume for everyone using the app. Past runs stay in Run history."
    )
    y, n, _ = st.columns([1.3, 1, 3])
    if y.button("Yes, delete everything", type="primary", use_container_width=True):
        st.session_state.pop("confirm_new_run", None)
        try:
            st.session_state["_new_run_done"] = start_new_run()
        except Exception as exc:
            st.error(f"Couldn't clear the run: {exc}")
            st.stop()
        st.rerun()
    if n.button("Cancel", use_container_width=True, key="cancel_new_run"):
        st.session_state.pop("confirm_new_run", None)
        st.rerun()

footer()
