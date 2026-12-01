"""Read uploaded files, validate them and save them to the Volume as CSV."""

import io
import os
import re

import pandas as pd

from backend.databricks_client import delete_file, upload_bytes, upload_json
from config.required_files import REQUIRED_FILES
from config.settings import MANIFEST_PATH, MAPPING_PATH, UPLOAD_FOLDER


class UploadProblem(Exception):
    """A problem with the selected file that the user can fix (shown as-is)."""


def read_upload(uploaded_file) -> pd.DataFrame:
    """Read a CSV / XLSX upload once, clean the column names and check it."""
    name = uploaded_file.name
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    uploaded_file.seek(0)

    try:
        if extension == "csv":
            raw = uploaded_file.getvalue()
            for encoding in ("utf-8-sig", "cp1252", "latin-1"):
                try:
                    df = pd.read_csv(io.BytesIO(raw), encoding=encoding, low_memory=False)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                raise UploadProblem(f"{name} could not be read (unknown text encoding).")
        elif extension == "xlsx":
            df = pd.read_excel(uploaded_file, engine="openpyxl")
        else:
            raise UploadProblem(f"{name}: only .csv and .xlsx files are supported.")
    except UploadProblem:
        raise
    except pd.errors.EmptyDataError:
        raise UploadProblem(f"{name} is empty.")
    except Exception as exc:
        raise UploadProblem(f"{name} could not be read: {exc}")
    finally:
        uploaded_file.seek(0)

    df.columns = [str(c).strip() for c in df.columns]
    if len(df.columns) == 0 or len(df) == 0:
        raise UploadProblem(f"{name} has no data rows.")

    blank = [i for i, c in enumerate(df.columns) if not c or c.lower().startswith("unnamed:")]
    if len(blank) == len(df.columns):
        raise UploadProblem(f"{name} has no column headers in its first row.")
    if blank:
        df = df.drop(columns=[df.columns[i] for i in blank])
    return df


def volume_path_for(uploaded_file) -> str:
    """Volume path for an upload (always .csv; unsafe characters replaced)."""
    stem = os.path.splitext(uploaded_file.name)[0]
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", stem).strip() or "upload"
    return f"{UPLOAD_FOLDER}/{stem}.csv"


def save_dataframe(df: pd.DataFrame, path: str) -> str:
    upload_bytes(path, df.to_csv(index=False).encode("utf-8"))
    return path


def describe(df: pd.DataFrame, uploaded_file) -> dict:
    return {
        "rows": len(df),
        "columns": len(df.columns),
        "column_names": [str(c) for c in df.columns],
        "file_size_mb": round(len(uploaded_file.getvalue()) / (1024 * 1024), 2),
    }


def upload_id_of(picked) -> str:
    """Stable id of a selected file, so a rerun does not save it twice."""
    return getattr(picked, "file_id", None) or f"{picked.name}:{picked.size}"


def _manifest(files: dict) -> dict:
    keys = ("display_name", "filename", "path", "rows", "columns", "column_names", "size")
    return {fid: {k: info.get(k) for k in keys} for fid, info in files.items() if info.get("path")}


def save_upload(fid: str, picked, files: dict, mapping_state: dict) -> None:
    """
    Read, validate and save one selected file to the Volume, then update the
    upload manifest. `files` and `mapping_state` are the session dicts and are
    updated in place. Used by the Configure and the Data & mapping pages.
    """
    names = {f["id"]: f["display_name"] for f in REQUIRED_FILES}
    display_name = names.get(fid, fid)

    df = read_upload(picked)
    meta = describe(df, picked)
    path = volume_path_for(picked)

    clash = [names.get(o, o) for o, i in files.items() if o != fid and i.get("path") == path]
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

    files[fid] = {
        "display_name": display_name, "upload_id": upload_id_of(picked), "filename": picked.name,
        "rows": meta["rows"], "columns": meta["columns"], "column_names": meta["column_names"],
        "size": meta["file_size_mb"], "path": path,
    }

    # keep only mappings that still point at an existing column
    old_map = mapping_state.get(fid, {})
    new_map = {k: v for k, v in old_map.items() if v in meta["column_names"]}
    mapping_state[fid] = new_map

    upload_json(MANIFEST_PATH, _manifest(files))
    if new_map != old_map:
        try:
            upload_json(MAPPING_PATH, mapping_state)
        except Exception:
            pass
