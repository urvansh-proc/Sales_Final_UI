"""Read uploaded files, validate them and save them to the Volume as CSV."""

import io
import os
import re

import pandas as pd

from backend.databricks_client import upload_bytes
from config.settings import UPLOAD_FOLDER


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
