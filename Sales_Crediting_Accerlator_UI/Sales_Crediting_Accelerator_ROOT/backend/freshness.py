"""Is the output newer than the files and rules it was built from?"""

import streamlit as st

from backend.databricks_client import list_directory
from config.settings import CONFIG_PATH, MAPPING_PATH


@st.cache_data(ttl=15, show_spinner=False)
def _newest_input_ms(paths: tuple):
    wanted = set(paths)
    newest = 0
    for folder in {p.rsplit("/", 1)[0] for p in paths}:
        try:
            for entry in list_directory(folder):
                if entry.path in wanted and entry.last_modified:
                    newest = max(newest, entry.last_modified)
        except Exception:
            continue
    return newest or None


def output_freshness(output, files: dict) -> dict:
    """{"stale": True/False/None (unknown), "message": str}"""
    if not output or not output.get("updated_ms"):
        return {"stale": None, "message": "Output time unknown."}
    paths = tuple(sorted(
        [i["path"] for i in files.values() if i.get("path")] + [CONFIG_PATH, MAPPING_PATH]
    ))
    newest = _newest_input_ms(paths)
    if newest is None:
        return {"stale": None, "message": "Input times could not be read."}
    if output["updated_ms"] + 1000 < newest:
        return {"stale": True, "message": "The uploaded files, mapping or rules changed after this output was "
                                          "produced. Run crediting again to refresh it."}
    return {"stale": False, "message": "The output is newer than the current files, mapping and rules."}
