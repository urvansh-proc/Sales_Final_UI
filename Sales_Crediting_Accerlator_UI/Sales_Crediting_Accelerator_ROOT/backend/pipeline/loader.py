"""
Pipeline Loader

Loads all uploaded files into Pandas DataFrames.
"""

import io

import pandas as pd
import streamlit as st

from backend.databricks_client import download_bytes


def load_uploaded_files():
    """
    Load all uploaded files into pandas DataFrames.

    Returns
    -------
    dict
        {
            "plpd": DataFrame,
            "ztt": DataFrame,
            ...
        }
    """

    uploaded_files = st.session_state.get("uploaded_files", {})

    loaded_files = {}

    for file_id, info in uploaded_files.items():

        path = info.get("path")

        if not path:
            raise ValueError(
                f"{info.get('display_name', file_id)} has not been submitted "
                "to the Volume yet. Click 'Submit Uploads' on the Upload Files page."
            )

        # Databricks Apps can't open /Volumes paths directly,
        # so read through the Files API instead.
        data = io.BytesIO(download_bytes(path))

        if path.endswith(".csv"):

            df = pd.read_csv(data)

        else:

            df = pd.read_excel(data, engine="openpyxl")

        loaded_files[file_id] = df

    return loaded_files