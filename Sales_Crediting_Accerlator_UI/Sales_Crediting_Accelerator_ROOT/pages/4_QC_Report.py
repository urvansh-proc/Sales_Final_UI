"""Step 4 - QC report: confirm the data and allocation checks before sharing the run."""

from backend.ui import empty_state, footer, html, page_title, setup_page

setup_page("QC review")

from html import escape

import streamlit as st

from backend.page_data import qc_checks, safe_output

page_title("QC review", "Review the data checks and credit allocations before sharing the results.")

output = safe_output()
if output is None:
    empty_state("", "QC review will appear after a run",
                "Run the crediting calculation to see checks for data coverage, eligibility rules and credit allocation.")
    _, mid, _ = st.columns([2, 1.4, 2])
    if mid.button("Go to business rule Configuration", type="primary", use_container_width=True):
        st.switch_page("app.py")
    footer()
    st.stop()

checks = qc_checks(output)
passed = sum(c["status"] == "pass" for c in checks)
review = sum(c["status"] == "review" for c in checks)
failed = sum(c["status"] == "fail" for c in checks)

html('<div class="sc-kpis">'
     f'<div class="sc-kpi"><div class="l">Passed</div><div class="v">{passed}</div></div>'
     f'<div class="sc-kpi"><div class="l">Needs review</div><div class="v">{review}</div></div>'
     f'<div class="sc-kpi"><div class="l">Failed</div><div class="v">{failed}</div></div>'
     f'<div class="sc-kpi"><div class="l">Total checks</div><div class="v">{len(checks)}</div></div></div>')

tags = {"pass": "Pass", "review": "Review", "fail": "Fail", "info": "Info"}
html("".join(
    f'<div class="sc-qc {c["status"]}">'
    f'<div><div class="t">{escape(c["title"])}</div><div class="d">{escape(c["detail"])}</div></div>'
    f'<span class="tag">{tags[c["status"]]}</span></div>'
    for c in checks
))

st.write("")
b1, b2 = st.columns(2)
if b1.button("Back to customer level detail", use_container_width=True):
    st.switch_page("pages/7_Customer_Level_Detail.py")
if b2.button("Go to downloads", type="primary", use_container_width=True):
    st.switch_page("pages/6_Downloads.py")

footer()
