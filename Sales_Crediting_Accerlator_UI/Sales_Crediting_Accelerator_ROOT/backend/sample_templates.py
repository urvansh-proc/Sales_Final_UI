"""
Sample input for each upload box: a small Excel file that holds only the column
names the file should have, so people can see the structure before uploading.
"""

import io

import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config.required_files import REQUIRED_FILES
from config.sample_columns import SAMPLE_COLUMNS

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@st.cache_data(show_spinner=False)
def sample_xlsx(file_id: str) -> bytes:
    """An .xlsx with one header row of column names and no data rows."""
    columns = SAMPLE_COLUMNS[file_id]
    book = Workbook()
    sheet = book.active
    sheet.title = "Sample Input"
    sheet.append(columns)
    for index, name in enumerate(columns, start=1):
        cell = sheet.cell(row=1, column=index)
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="E3EFE9")
        cell.alignment = Alignment(vertical="center")
        sheet.column_dimensions[get_column_letter(index)].width = max(14, len(name) + 4)
    sheet.freeze_panes = "A2"

    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def sample_input_button(file_id: str) -> None:
    """'Sample Input' download button for one upload box."""
    if file_id not in SAMPLE_COLUMNS:
        return
    name = next((f["display_name"] for f in REQUIRED_FILES if f["id"] == file_id), file_id)
    st.download_button(
        "Sample Input",
        data=sample_xlsx(file_id),
        file_name=f"{name.replace(' ', '_')}_sample_input.xlsx",
        mime=XLSX_MIME,
        key=f"sample_{file_id}",
        help=f"A blank Excel file with the column headers expected in the {name} file.",
    )
