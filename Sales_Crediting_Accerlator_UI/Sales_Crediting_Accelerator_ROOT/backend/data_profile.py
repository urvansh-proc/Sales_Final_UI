"""
What the uploaded data contains: periods, products, territories.

Everything the Configure page offers (periods, product and territory lists)
is read from the uploaded files, using the columns the user mapped. A
profile is built once per file + mapping and saved to the Volume, so a new
browser session can reuse it without reading the big files again.
"""

import io
import json

import pandas as pd
import streamlit as st

from backend.databricks_client import download_bytes, upload_json
from config.settings import PROFILE_PATH

# source file -> {what we read: required column key in the mapping}
SOURCES = {
    "plpd": {"product": "Product Name", "date": "Prescription Date"},
    "ztt": {"territory": "Territory Code"},
}

_KEY = "data_profile"


def _signature(fid: str, files: dict, mapping: dict):
    info = files.get(fid)
    if not info or not info.get("path"):
        return None
    cols = {role: mapping.get(fid, {}).get(req) for role, req in SOURCES[fid].items()}
    if not all(cols.values()):
        return None
    # "v" changes when the profile gains new content, so older saved profiles are rebuilt
    return {"path": info["path"], "rows": info.get("rows"), "size": info.get("size"), "cols": cols, "v": 3}


def _read_saved() -> dict:
    try:
        saved = json.loads(download_bytes(PROFILE_PATH).decode("utf-8"))
        return saved if isinstance(saved, dict) else {}
    except Exception:
        return {}


def _build(fid: str, sig: dict) -> dict:
    cols = sig["cols"]
    raw = download_bytes(sig["path"])
    use = list(cols.values())

    # The ZTT file may also hold a Territory Name column; it is not mapped, so it is found by its name.
    name_col = None
    if fid == "ztt":
        header = pd.read_csv(io.BytesIO(raw), nrows=0).columns
        name_col = next((c for c in header
                         if "".join(ch for ch in str(c).lower() if ch.isalnum()) == "territoryname"
                         and c not in use), None)
        if name_col:
            use.append(name_col)

    df = pd.read_csv(io.BytesIO(raw), usecols=use, dtype=str, low_memory=False)
    out = {}

    if "product" in cols:
        values = df[cols["product"]].dropna().astype(str).str.strip()
        out["products"] = sorted(v for v in values.unique() if v)

    if "territory" in cols:
        values = df[cols["territory"]].dropna().astype(str).str.strip()
        out["territories"] = sorted(v for v in values.unique() if v)
        if name_col:
            pairs = df[[cols["territory"], name_col]].dropna().astype(str)
            pairs[cols["territory"]] = pairs[cols["territory"]].str.strip()
            pairs = pairs[pairs[cols["territory"]] != ""].drop_duplicates(cols["territory"])
            out["territory_names"] = dict(pairs.itertuples(index=False, name=None))

    if "date" in cols:
        try:   # each value is parsed on its own, so mixed date styles still work
            dates = pd.to_datetime(df[cols["date"]], errors="coerce", format="mixed")
        except (TypeError, ValueError):
            dates = pd.to_datetime(df[cols["date"]], errors="coerce")
        parsed = int(dates.notna().sum())
        out["date_rows"] = int(len(dates))
        out["date_parsed"] = parsed
        if parsed:
            out["date_min"] = dates.min().strftime("%Y-%m-%d")
            out["date_max"] = dates.max().strftime("%Y-%m-%d")
            periods = sorted({f"{d.year}-Q{d.quarter}" for d in dates.dropna().dt.to_period("Q").unique()})
            out["periods"] = periods
    return out


def get_profile(files: dict, mapping: dict) -> dict:
    """
    {"plpd": {...} | None, "ztt": {...} | None}. A source is None until its
    file is uploaded and its profile columns are mapped.
    Built lazily; cached in the session and in the Volume.
    """
    cache = st.session_state.get(_KEY)
    if cache is None:
        cache = {"sources": _read_saved().get("sources", {})}
        st.session_state[_KEY] = cache
    sources = cache["sources"]

    changed = False
    result = {}
    for fid in SOURCES:
        sig = _signature(fid, files, mapping)
        if sig is None:
            if fid in sources:
                sources.pop(fid)
                changed = True
            result[fid] = None
            continue

        entry = sources.get(fid)
        if not entry or entry.get("sig") != sig:
            try:
                with st.spinner(f"Reading {files[fid]['display_name']} to find its values…"):
                    entry = {"sig": sig, "data": _build(fid, sig)}
            except Exception as exc:
                entry = {"sig": sig, "data": {"error": str(exc)}}
            sources[fid] = entry
            changed = True
        result[fid] = entry["data"]

    if changed:
        try:
            upload_json(PROFILE_PATH, {"sources": sources})
        except Exception:
            pass  # the session copy is still used
    return result


def forget_profile() -> None:
    st.session_state.pop(_KEY, None)


# ---- helpers the pages use -----------------------------------------------------

def period_options(profile: dict) -> dict:
    """{year: [quarters present in the data]} or {} when the data has no usable dates."""
    plpd = profile.get("plpd") or {}
    out = {}
    for label in plpd.get("periods", []):
        year, quarter = label.split("-")
        out.setdefault(year, []).append(quarter)
    return out


def product_options(profile: dict) -> list:
    return list((profile.get("plpd") or {}).get("products", []))


def territory_options(profile: dict) -> list:
    return list((profile.get("ztt") or {}).get("territories", []))


def territory_names(profile: dict) -> dict:
    """{territory code: territory name} from the ZTT file, or {} when it has no name column."""
    return dict((profile.get("ztt") or {}).get("territory_names", {}))


def profile_problems(profile: dict) -> list:
    """Human-readable problems found while reading the data."""
    problems = []
    plpd = profile.get("plpd") or {}
    ztt = profile.get("ztt") or {}
    if plpd.get("error"):
        problems.append(f"PLPD could not be read: {plpd['error']}")
    elif plpd.get("date_rows") and not plpd.get("date_parsed"):
        problems.append("None of the PLPD 'Prescription Date' values could be read as dates. Check the mapped column.")
    elif plpd.get("date_rows") and plpd["date_parsed"] < plpd["date_rows"]:
        bad = plpd["date_rows"] - plpd["date_parsed"]
        problems.append(f"{bad:,} PLPD rows have a 'Prescription Date' that is blank or not a valid date.")
    if ztt.get("error"):
        problems.append(f"ZTT could not be read: {ztt['error']}")
    return problems
