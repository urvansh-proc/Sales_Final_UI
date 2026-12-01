"""Step 2 - Data & mapping: upload the input files, confirm column mapping, run crediting."""

from backend.ui import footer, html, page_title, section, setup_page

setup_page("Data & mapping", step=2)

import re
from html import escape

import streamlit as st

from backend import pipeline_runner as runner
from backend.app_state import clear_files
from backend.config_manager import get_config, has_saved_config, period_is_valid
from backend.data_profile import get_profile, profile_problems
from backend.databricks_client import delete_file, upload_json
from backend.output_manager import clear_output
from backend.upload_manager import (
    UploadProblem, describe, read_upload, save_dataframe, volume_path_for,
)
from config.required_columns import REQUIRED_COLUMNS
from config.required_files import REQUIRED_FILES
from config.settings import MANIFEST_PATH, MAPPING_PATH

page_title("Data & mapping", "Add the input files and confirm how their columns map to the rules.")

files = st.session_state.setdefault("uploaded_files", {})
mapping_state = st.session_state.setdefault("column_mapping", {})
versions = st.session_state.setdefault("upload_key_version", {})
NAMES = {f["id"]: f["display_name"] for f in REQUIRED_FILES}

# ---------------------------------------------------------------- run in progress
run = runner.get_run()
if runner.is_running(run):
    section("03", "Crediting run", "The Databricks job is running. This page updates automatically.")
    box = st.empty()
    runner.follow(run, box)
    box.empty()
    st.rerun()

if run and not run.get("handled"):
    run["handled"] = True
    if run["result"] == "SUCCESS":
        st.switch_page("pages/3_Results.py")
    reason = run["result"] or run["state"]
    st.error(f"❌ The crediting run failed ({reason}). {run['message']}")
    if run.get("url"):
        st.markdown(f"[Open the run in Databricks]({run['url']})")


def _manifest() -> dict:
    keys = ("display_name", "filename", "path", "rows", "columns", "column_names", "size")
    return {fid: {k: info.get(k) for k in keys} for fid, info in files.items() if info.get("path")}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


# ---------------------------------------------------------------- 01 input files
left, right = st.columns([4, 1.2])
with left:
    section("01", "Input files", "Upload all seven files. Each file is saved to the Volume as soon as you select it.")
with right:
    st.write("")
    if st.button("Clear files & mapping", use_container_width=True):
        st.session_state["confirm_clear_files"] = True

if st.session_state.get("confirm_clear_files"):
    st.warning("Delete all uploaded files and the column mapping from the Volume? Your rules and results are kept.")
    y, n, _ = st.columns([1.3, 1, 3])
    if y.button("Yes, delete files", type="primary", use_container_width=True):
        st.session_state.pop("confirm_clear_files", None)
        try:
            clear_files()
        except Exception as exc:
            st.error(f"❌ Could not delete the files: {exc}")
            st.stop()
        st.rerun()
    if n.button("Cancel", use_container_width=True, key="cancel_clear_files"):
        st.session_state.pop("confirm_clear_files", None)
        st.rerun()


def _process_upload(fid: str, cfg: dict, picked) -> None:
    """Read, validate and save one selected file; update the manifest."""
    df = read_upload(picked)
    meta = describe(df, picked)
    path = volume_path_for(picked)

    clash = [NAMES[o] for o, i in files.items() if o != fid and i.get("path") == path]
    if clash:
        raise UploadProblem(
            f"{picked.name} has the same file name as the {clash[0]} file, so one would overwrite the other. "
            "Rename this file and select it again."
        )

    save_dataframe(df, path)

    previous = files.get(fid) or {}
    old_path = previous.get("path")
    if old_path and old_path != path and all(i.get("path") != old_path for o, i in files.items() if o != fid):
        try:
            delete_file(old_path)   # the file this one replaces
        except Exception:
            pass

    upload_id = getattr(picked, "file_id", None) or f"{picked.name}:{picked.size}"
    files[fid] = {
        "display_name": cfg["display_name"], "upload_id": upload_id, "filename": picked.name,
        "rows": meta["rows"], "columns": meta["columns"], "column_names": meta["column_names"],
        "size": meta["file_size_mb"], "path": path,
    }
    # keep only mappings that still point at an existing column
    mapping_state[fid] = {k: v for k, v in mapping_state.get(fid, {}).items() if v in meta["column_names"]}
    upload_json(MANIFEST_PATH, _manifest())


cols = st.columns(3, gap="medium")
for index, cfg in enumerate(REQUIRED_FILES):
    fid = cfg["id"]
    with cols[index % 3]:
        html(f'<div class="sc-card"><h4>{escape(cfg["display_name"])}</h4><p>{escape(cfg["description"])}</p></div>')
        picked = st.file_uploader(
            f"Browse {cfg['display_name']}", type=cfg["extensions"],
            key=f"{fid}_{versions.get(fid, 0)}", label_visibility="collapsed",
        )

        if picked is not None:
            upload_id = getattr(picked, "file_id", None) or f"{picked.name}:{picked.size}"
            previous = files.get(fid)
            if previous is None or previous.get("upload_id") != upload_id:
                try:
                    with st.spinner(f"Saving {picked.name} to the Volume…"):
                        _process_upload(fid, cfg, picked)
                except UploadProblem as exc:
                    st.error(f"❌ {exc}")
                except Exception as exc:
                    files.pop(fid, None)
                    st.error(f"❌ Could not save {picked.name}: {exc}")

        info = files.get(fid)
        if info and info.get("path"):
            html(f'<div class="sc-status ok">✓ <b>{escape(str(info["filename"]))}</b> · '
                 f'{int(info["rows"] or 0):,} rows · {info["columns"]} columns · {info["size"]} MB</div>')
            expected = {_norm(c) for c in REQUIRED_COLUMNS.get(fid, {}).get("required_columns", [])}
            have = {_norm(c) for c in info.get("column_names") or []}
            if expected and not (expected & have):
                st.warning(f"None of the expected {cfg['display_name']} columns were found by name. "
                           "Check that this is the right file.")
        else:
            html('<div class="sc-status">Waiting for file</div>')

uploaded_ids = [f["id"] for f in REQUIRED_FILES if files.get(f["id"], {}).get("path")]
st.progress(len(uploaded_ids) / len(REQUIRED_FILES), text=f"{len(uploaded_ids)} of {len(REQUIRED_FILES)} files uploaded")
html('<hr class="sc-divider">')

# ---------------------------------------------------------------- 02 column mapping
section("02", "Column mapping",
        "Columns with matching names are pre-selected. Check each file and fix anything that is not right.")

if not uploaded_ids:
    html('<div class="sc-card"><p>Upload the files above to see their columns and confirm the mapping.</p></div>')

before = {fid: dict(m) for fid, m in mapping_state.items()}
for fid, spec in REQUIRED_COLUMNS.items():
    info = files.get(fid)
    if not info or not info.get("path"):
        continue

    required = spec["required_columns"]
    names = info.get("column_names") or []
    saved_map = mapping_state.get(fid, {})
    by_name = {_norm(n): n for n in names}
    suggestion = {c: saved_map.get(c) or by_name.get(_norm(c)) for c in required}
    done = sum(1 for c in required if suggestion.get(c) in names)

    mark = "✓" if done == len(required) else "⚠"
    with st.expander(f"{mark}  {NAMES.get(fid, spec['display_name'])} — {done}/{len(required)} mapped",
                     expanded=done < len(required)):
        grid = st.columns(2)
        chosen = {}
        for i, col in enumerate(required):
            options = ["— Select column —"] + names
            current = suggestion.get(col)
            idx = options.index(current) if current in options else 0
            pick = grid[i % 2].selectbox(
                col, options, index=idx, key=f"map_{fid}_{col}_{info.get('upload_id') or info['filename']}",
            )
            if pick != options[0]:
                chosen[col] = pick
        mapping_state[fid] = chosen

        reused = {v for v in chosen.values() if list(chosen.values()).count(v) > 1}
        if reused:
            st.warning("The same source column is used for more than one field: " + ", ".join(sorted(reused)))

if mapping_state != before:
    try:
        upload_json(MAPPING_PATH, mapping_state)
    except Exception as exc:
        st.warning(f"Could not save the mapping to the Volume: {exc}")

# what the data contains (used by Configure and the QC report)
profile = get_profile(files, mapping_state)
for note in profile_problems(profile):
    st.warning(note)

mapped_ok = all(
    all(mapping_state.get(fid, {}).get(c) for c in spec["required_columns"])
    for fid, spec in REQUIRED_COLUMNS.items()
)
all_uploaded = len(uploaded_ids) == len(REQUIRED_FILES)
cfg_now = get_config(profile)
period_ok = period_is_valid(cfg_now, profile)
ready = all_uploaded and mapped_ok and has_saved_config() and period_ok and runner.job_configured()

html('<hr class="sc-divider">')
if not runner.job_configured():
    st.error("JOB_ID is not configured. In Databricks add the job as an App resource with key `job`, then redeploy.")
elif not all_uploaded:
    st.info("Upload all seven files to continue.")
elif not mapped_ok:
    st.info("Map every required column to continue.")
elif not has_saved_config():
    st.warning("Your rules are not saved yet. Open Configure, review them and click “Continue to data”.")
elif not period_ok:
    st.warning("The period set on Configure is missing or not in the uploaded data. Open Configure and choose one.")
else:
    st.success(f"Ready to run for {cfg_now['quarter']} {cfg_now['year']}.")

b1, _, b2 = st.columns([1, 2, 1])
if b1.button("← Back to rules", use_container_width=True):
    st.switch_page("app.py")
if b2.button("Run crediting", type="primary", disabled=not ready, use_container_width=True):
    try:
        clear_output()          # never show an earlier run's results next to a new run
        runner.start_run()
    except Exception as exc:
        st.error(f"❌ Could not start the job: {exc}")
    else:
        st.rerun()

footer()
