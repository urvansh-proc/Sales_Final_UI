"""
Pipeline Orchestrator

Controls the complete Sales Crediting pipeline.
"""

from backend.pipeline.validator import validate_pipeline
from backend.pipeline.loader import load_uploaded_files
from backend.pipeline.mapper import apply_column_mapping


def run_pipeline():

    # ----------------------------------------
    # STEP 1 : Validate
    # ----------------------------------------

    status, message = validate_pipeline()

    if not status:
        return False, message

    # ----------------------------------------
    # STEP 2 : Load Files
    # ----------------------------------------

    files = load_uploaded_files()

    # ----------------------------------------
    # STEP 3 : Apply Column Mapping
    # ----------------------------------------

    files = apply_column_mapping(files)

    # ----------------------------------------
    # STEP 4 : Sales Crediting
    # (Will build next)
    # ----------------------------------------

    return True, files