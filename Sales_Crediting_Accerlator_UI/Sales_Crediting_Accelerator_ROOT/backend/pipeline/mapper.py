"""
Column Mapper

Applies the user-defined column mappings to all uploaded DataFrames.
"""

import streamlit as st


def apply_column_mapping(files):
    """
    Rename columns of all uploaded DataFrames using saved mappings.

    Parameters
    ----------
    files : dict
        Dictionary of uploaded DataFrames.

    Returns
    -------
    dict
        Dictionary of DataFrames with standardized column names.
    """

    column_mapping = st.session_state.get("column_mapping", {})

    mapped_files = {}

    for file_id, df in files.items():

        mapping = column_mapping.get(file_id, {})

        # Reverse mapping
        # Saved:
        # {
        #   "NPI ID": "NPI"
        # }
        #
        # Rename needs:
        # {
        #   "NPI": "NPI ID"
        # }

        rename_dict = {
            uploaded: required
            for required, uploaded in mapping.items()
        }

        mapped_df = df.rename(columns=rename_dict)

        mapped_files[file_id] = mapped_df

    return mapped_files