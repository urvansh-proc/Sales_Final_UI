import streamlit as st


def initialize_mapping():

    if "column_mapping" not in st.session_state:
        st.session_state.column_mapping = {}


def get_mapping(file_id):

    return st.session_state.column_mapping.get(file_id, {})


def save_mapping(file_id, mapping):

    st.session_state.column_mapping[file_id] = mapping


def get_all_mappings():

    return st.session_state.column_mapping


def mapping_completed(file_id, required_columns):

    mapping = get_mapping(file_id)

    for col in required_columns:
        if col not in mapping:
            return False

        if mapping[col] == "":
            return False

    return True