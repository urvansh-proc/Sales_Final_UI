"""Step 3 - Results: national product and territory summaries of the latest run."""

from backend.ui import empty_state, footer, html, page_title, setup_page

setup_page("Results", step=3)

import streamlit as st

from backend import pipeline_runner as runner
from backend.config_manager import period_label
from backend.output_manager import clear_output, load_latest_output
from backend.page_data import stale_notice
from backend.summaries import detect_columns, product_summary, territory_summary

page_title("Results", "Review national sales crediting by product and territory before distribution.")

cleared = st.session_state.pop("_results_cleared", None)
if cleared is not None:
    st.success(f"✅ Results deleted ({cleared} file(s) removed from output/latest/).")

if runner.is_running(runner.get_run()):
    st.info("⏳ A crediting run is in progress.")
    st.page_link("pages/2_Data_and_Mapping.py", label="Follow the run →")

try:
    output = load_latest_output()
except Exception as exc:
    st.error(f"❌ Could not load results from the Volume: {exc}")
    st.stop()

if output is None:
    empty_state("〰", "No crediting run yet",
                "Configure your rules, map the input files, then run the calculation to see national and territory summaries.")
    _, mid, _ = st.columns([2, 1.4, 2])
    if mid.button("Go to data & mapping →", type="primary", use_container_width=True):
        st.switch_page("pages/2_Data_and_Mapping.py")
    footer()
    st.stop()

df = output["df"]
mapping = st.session_state.get("column_mapping", {})
found = detect_columns(df, mapping)
notice = stale_notice(output)
if notice:
    st.warning(f"⚠ {notice}")

# ---- KPIs
kpis = [("Period", period_label()), ("Output rows", f"{output['rows']:,}")]
if found["product"]:
    kpis.append(("Products", f"{df[found['product']].nunique():,}"))
if found["territory"]:
    kpis.append(("Territories", f"{df[found['territory']].nunique():,}"))
for m in found["measures"][:2]:
    kpis.append((f"Total {m}", f"{df[m].sum():,.0f}"))
kpis.append(("Last updated", output["updated"]))
html('<div class="sc-kpis">' + "".join(
    f'<div class="sc-kpi"><div class="l">{label}</div><div class="v">{value}</div></div>' for label, value in kpis
) + '</div>')

# ---- actions
a1, a2, _ = st.columns([1, 1, 4])
if a1.button("🔄 Refresh", use_container_width=True):
    st.rerun()
if a2.button("🗑 Delete results", use_container_width=True):
    st.session_state["confirm_clear_results"] = True

if st.session_state.get("confirm_clear_results"):
    st.warning("Delete the pipeline output from the Volume? This removes the files in output/latest/ for everyone "
               "using the app. Uploaded files, mapping and rules are kept.")
    y, n, _ = st.columns([1, 1, 4])
    if y.button("Yes, delete", type="primary", use_container_width=True):
        st.session_state.pop("confirm_clear_results", None)
        try:
            st.session_state["_results_cleared"] = clear_output()
        except Exception as exc:
            st.error(f"❌ Could not delete the results: {exc}")
            st.stop()
        st.rerun()
    if n.button("Cancel", use_container_width=True):
        st.session_state.pop("confirm_clear_results", None)
        st.rerun()

# ---- tables
tab_prod, tab_terr, tab_rows = st.tabs(["National product summary", "Territory summary", "Row-level detail"])

with tab_prod:
    table = product_summary(df, mapping)
    if table is None:
        st.info("No product column was found in the output, so a product summary can't be built.")
    else:
        st.dataframe(table, use_container_width=True, hide_index=True)

with tab_terr:
    table = territory_summary(df, mapping)
    if table is None:
        st.info("No territory column was found in the output, so a territory summary can't be built.")
    else:
        st.dataframe(table, use_container_width=True, hide_index=True)

with tab_rows:
    limit = 10_000
    if len(df) > limit:
        st.caption(f"Showing the first {limit:,} of {len(df):,} rows. Download the CSV for everything.")
    st.dataframe(df.head(limit), use_container_width=True, hide_index=True)

st.write("")
n1, n2 = st.columns([1, 1])
if n1.button("← Back to data", use_container_width=True):
    st.switch_page("pages/2_Data_and_Mapping.py")
if n2.button("Continue to QC report →", type="primary", use_container_width=True):
    st.switch_page("pages/4_QC_Report.py")

footer()
