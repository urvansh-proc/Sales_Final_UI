"""Step 1 - Configure: crediting period, inclusion/exclusion checks, conflicts, split."""

from backend.ui import footer, html, page_title, section, setup_page

setup_page("Configure", step=1)

import calendar
from datetime import date
from html import escape

import streamlit as st

from backend.app_state import start_new_run
from backend.config_manager import (
    CHECK_FILES, FILTERS, FILTER_LEVELS, SPLIT_CREDIT_RULE, LEGACY_RULES, QUARTERS, RULE_LABELS, TERRITORY_RULE_LABELS,
    default_config, get_config, logic_text, needed_file_ids, period_is_valid, save_config,
)
from backend.data_profile import (
    get_profile, period_options, profile_problems,
)
from backend.sample_templates import sample_input_button
from backend.upload_manager import UploadProblem, save_upload, upload_id_of
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES

files = st.session_state.get("uploaded_files", {})
mapping = st.session_state.get("column_mapping", {})
versions = st.session_state.setdefault("upload_key_version", {})
FILES_BY_ID = {f["id"]: f for f in REQUIRED_FILES}
profile = get_profile(files, mapping)

# ------------------------------------------------------------------ title + new run
left, right = st.columns([4, 1.2])
with left:
    page_title("Configure", "Set the crediting period, inclusion and exclusion checks, conflict handling and split.")
with right:
    st.write("")
    if st.button("Start new run", use_container_width=True):
        st.session_state["confirm_new_run"] = True

done = st.session_state.pop("_new_run_done", None)
if done:
    st.success(f"New run started. Removed {done['uploads']} uploaded file(s) and {done['output']} result file(s); "
               "rules, mapping and results are cleared.")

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

# ------------------------------------------------------------------ widget values
# Streamlit forgets a widget's value when you leave the page, so every visit
# (re)fills any missing field from the saved rules. Saved rules are reloaded
# from the Volume after a browser refresh.
saved = get_config(profile)
periods = period_options(profile)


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

_ensure("cfg_spec", saved["speciality_check"])
_ensure("cfg_cust", saved["customer_list"])
_ensure("cfg_dist", saved["distribution"])
_ensure("cfg_icd", saved["icd_check"])
for _f in FILTERS:                       # the level (1-3) each filter sits in
    _ensure(f"cfg_lvl_{_f['id']}", saved["filter_levels"][_f["id"]])
_ensure("cfg_terr_rule", saved["territory_rule"])
_ensure("cfg_spec_rule", saved["speciality_rule"])
_ensure("cfg_open", int(saved["open_split"]))
_ensure("cfg_closed", int(saved["closed_split"]))


def _dirty() -> None:
    """Runs only when the user changes a field (not when a field is re-filled)."""
    st.session_state["_cfg_dirty"] = True


def _reset_rules() -> None:
    """Back to the data-driven defaults."""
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


def _split_count(selected, options):
    return f"{len(selected)} selected" if selected else (f"All ({len(options)})" if options else "All")


def _file_picker(file_id: str) -> None:
    """Upload box shown under an eligibility check that is switched on."""
    spec_f = FILES_BY_ID[file_id]
    sample_input_button(file_id)
    picked = st.file_uploader(
        f"Upload the {spec_f['display_name']} file", type=spec_f["extensions"],
        key=f"{file_id}_{versions.get(file_id, 0)}",
    )
    needs = ", ".join(REQUIRED_COLUMNS.get(file_id, {}).get("required_columns", []))
    if needs:
        st.caption(f"Columns needed: {needs}. You map them on the Data & mapping page.")

    if picked is not None:
        previous = files.get(file_id)
        if previous is None or previous.get("upload_id") != upload_id_of(picked):
            try:
                with st.spinner(f"Saving {picked.name} to the Volume…"):
                    save_upload(file_id, picked, files, mapping)
            except UploadProblem as exc:
                st.error(f"{exc}")
            except Exception as exc:
                files.pop(file_id, None)
                st.error(f"Could not save {picked.name}: {exc}")

    info = files.get(file_id)
    if info and info.get("path"):
        html(f'<div class="sc-status ok">Saved: <b>{escape(str(info["filename"]))}</b> · '
             f'{int(info["rows"] or 0):,} rows · {info["columns"]} columns · {info["size"]} MB</div>')
    else:
        html('<div class="sc-status">Waiting for file</div>')


main, side = st.columns([2.9, 1.25], gap="large")

with main:
    for note in profile_problems(profile):
        st.warning(note)

    # 01 period
    section("01", "Sales Crediting Time period", "Choose the quarter included in this run.")
    c_quarter, c_year, c_start, c_end = st.columns(4)
    if periods:
        year = c_year.selectbox("Year", sorted(periods), key="cfg_year_sel", on_change=_dirty)
        quarter = c_quarter.selectbox("Quarter", periods[year], key="cfg_quarter_sel", on_change=_dirty)
        plpd = profile.get("plpd") or {}
        st.caption(f"Periods come from the PLPD data ({plpd.get('date_min')} to {plpd.get('date_max')}).")
    else:
        year = c_year.text_input("Year", key="cfg_year_txt", placeholder="e.g. 2026", on_change=_dirty).strip()
        quarter = c_quarter.selectbox("Quarter", QUARTERS, key="cfg_quarter_txt", on_change=_dirty)
        st.caption("Upload the PLPD file and map its Prescription Date to choose from the periods in your data.")
    start_text, end_text = _quarter_dates(year, quarter)
    c_start.text_input("Start Date", value=start_text, disabled=True)
    c_end.text_input("End Date", value=end_text, disabled=True)
    html('<hr class="sc-divider">')

    # 02 inclusion / exclusion
    section("02", "Inclusion/Exclusion Parameters",
            "Turn on the checks that apply to this plan. Each check asks for its file here.")

    def _check(label, key, file_id, help_text):
        value = st.toggle(label, key=key, help=help_text, on_change=_dirty)
        if value and FILES_BY_ID[file_id].get("upload_on") == "configure":
            _file_picker(file_id)            # the file is added right here
        elif value and not files.get(file_id, {}).get("path"):
            st.caption(f"Needs the {file_id.replace('_', ' ')} file: upload it on the Data & mapping page.")
        return value

    spec = _check("Specialty", "cfg_spec", CHECK_FILES["speciality_check"],
                  "Credit only approved specialties (App Speciality file).")
    cust = _check("Customer List", "cfg_cust", CHECK_FILES["customer_list"],
                  "Restrict credits using the Exclusion List file.")
    dist = _check("Distribution List (CoT)", "cfg_dist", CHECK_FILES["distribution"],
                  "Exclude sales outside the Distribution file.")
    icd = _check("ICD", "cfg_icd", CHECK_FILES["icd_check"],
                 "Credit only sales whose ICD code is on the Approved ICD file.")
    spec_rule = st.selectbox("Time Period", LEGACY_RULES, key="cfg_spec_rule", on_change=_dirty,
                             format_func=lambda v: RULE_LABELS.get(v, v),
                             help="The time period used for the specialty check.")

    # which level each filter sits in: OR inside a level, AND between levels
    st.markdown("**Filter levels**")
    st.caption("Put each filter in a level. A sale passes a level if it passes ANY filter in that level (OR). "
               "It is eligible only if it passes EVERY level (AND). Filters that are off are ignored.")
    on_by_id = {"distribution": dist, "speciality": spec, "customer_list": cust, "icd": icd}
    level_cells = st.columns(len(FILTERS))
    levels = {}
    for cell, f in zip(level_cells, FILTERS):
        levels[f["id"]] = cell.selectbox(
            f["label"], FILTER_LEVELS, key=f"cfg_lvl_{f['id']}", on_change=_dirty,
            format_func=lambda v: f"Level {v}", disabled=not on_by_id[f["id"]],
        )
    checks_now = {"distribution": bool(dist), "speciality_check": bool(spec), "customer_list": bool(cust),
                  "icd_check": bool(icd), "filter_levels": {k: int(v) for k, v in levels.items()}}
    st.info("Eligibility rule: " + logic_text(checks_now))
    html('<hr class="sc-divider">')

    # 03 conflicts from in-quarter territory changes
    section("03", "Handling Crediting Conflicts", "Due to in-quarter territory changes.")
    terr_rule = st.selectbox("Time for which Territory to be considered", LEGACY_RULES,
                             key="cfg_terr_rule", on_change=_dirty,
                             format_func=lambda v: TERRITORY_RULE_LABELS.get(v, v))
    # 04 split: only needed for split crediting, where the user chooses the open/closed proportion
    split_credit = terr_rule == SPLIT_CREDIT_RULE
    if split_credit:
        html('<hr class="sc-divider">')
        section("04", "Split Proportion", "Define how eligible sales are apportioned between open and closed credit.")
        c1, c2, c3 = st.columns(3)
        c1.text_input("Split Type", value="Custom", disabled=True)
        open_split = c2.number_input("Open credit (%)", 0, 100, step=1, key="cfg_open", on_change=_dirty)
        closed_split = c3.number_input("Closed credit (%)", 0, 100, step=1, key="cfg_closed", on_change=_dirty)
        total = int(open_split) + int(closed_split)
        (st.success if total == 100 else st.error)(
            f"Total allocation: {total}%" + ("" if total == 100 else " — must equal 100%"))
    else:
        open_split, closed_split = int(saved["open_split"]), int(saved["closed_split"])   # not used for this rule
        total = int(open_split) + int(closed_split)
    split_ok = (not split_credit) or total == 100

    current = {
        "year": str(year).strip(), "quarter": quarter,
        "products": [], "territories": [], "filter_logic": "AND",   # no sales scope: everything is included
        "territory_rule": terr_rule, "speciality_check": bool(spec), "speciality_rule": spec_rule,
        "customer_list": bool(cust), "distribution": bool(dist), "icd_check": bool(icd),
        "filter_levels": {k: int(v) for k, v in levels.items()},
        "open_split": int(open_split), "closed_split": int(closed_split),
    }
    period_ok = period_is_valid(current, profile)
    if current["year"] and not period_ok:
        st.error("This period is not valid" + (" for the uploaded data." if periods else ": use a 4-digit year."))

    html('<hr class="sc-divider">')
    b1, b2 = st.columns([1, 1])
    b1.button("Reset rules", on_click=_reset_rules)
    go = b2.button("Continue to data →", type="primary", disabled=not split_ok, use_container_width=True)

    # ---- autosave: a change you make is saved straight away -------------------
    if st.session_state.get("_cfg_dirty") and split_ok and (period_ok or not current["year"]):
        try:
            save_config(current)
            st.session_state["_cfg_dirty"] = False
            st.caption("Saved")
        except Exception as exc:
            st.warning(f"Could not save the rules to the Volume: {exc}")

with side:
    plpd = profile.get("plpd") or {}
    needed_ids = needed_file_ids({"speciality_check": spec, "customer_list": cust, "distribution": dist, "icd_check": icd})
    uploaded_n = sum(1 for fid in needed_ids if files.get(fid, {}).get("path"))
    rows = [
        ("Period", f"{quarter} {escape(str(year)) or '—'}" if year else "Not set"),
        ("Specialty", "Enabled" if spec else "Off"),
        ("Customer List", "Enabled" if cust else "Off"),
        ("Distribution List (CoT)", "Enabled" if dist else "Off"),
        ("ICD", "Enabled" if icd else "Off"),
        ("Territory rule", escape(TERRITORY_RULE_LABELS.get(terr_rule, terr_rule))),
    ]
    body = "".join(f'<div class="row"><span>{k}</span><span>{v}</span></div>' for k, v in rows)
    body += f'<hr><div class="row"><span>Eligibility rule</span><span></span></div><div class="note">{escape(logic_text(current))}</div>'
    data_rows = f'<div class="row"><span>Files uploaded</span><span>{uploaded_n}/{len(needed_ids)}</span></div>'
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

if go:
    try:
        save_config(current)
    except Exception as exc:
        st.error(f"Could not save the rules to the Volume: {exc}")
    else:
        st.switch_page("pages/2_Data_and_Mapping.py")

footer()
