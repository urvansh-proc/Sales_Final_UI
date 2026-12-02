"""Shared page shell: theme, sidebar, top bar, stepper and small HTML helpers."""

from datetime import datetime, timezone
from html import escape

import streamlit as st

from backend.app_state import initialize_state
from config.settings import ASSETS_DIR, DISPLAY_TIMEZONE

STEPS = ["Configure", "Data & mapping", "Results", "QC report"]

_PULSE = (
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="#0a2019" '
    'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">'
    '<path d="M3 12h4l3-8 4 16 3-8h4"/></svg>'
)


def format_time(epoch_ms, fmt: str = "%d %b %Y, %H:%M") -> str:
    """Databricks timestamp (ms since 1970, UTC) -> local time text."""
    if not epoch_ms:
        return "-"
    moment = datetime.fromtimestamp(epoch_ms / 1000, tz=timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return moment.astimezone(ZoneInfo(DISPLAY_TIMEZONE)).strftime(fmt)
    except Exception:
        return moment.strftime(fmt) + " UTC"


def load_css(filename: str, warn_if_missing: bool = False) -> None:
    css_path = ASSETS_DIR / filename
    if css_path.exists():
        st.markdown(f"<style>{css_path.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
    elif warn_if_missing:
        st.warning(f"{filename} not found.")


def html(markup: str) -> None:
    """Render HTML (whitespace-trimmed so Markdown never treats it as code)."""
    st.markdown("".join(line.strip() for line in markup.splitlines()), unsafe_allow_html=True)


def _sidebar() -> None:
    with st.sidebar:
        html(f'<div class="sc-brand"><div class="sc-logo">{_PULSE}</div>'
             '<div><div class="sc-brand-t">Sales Crediting</div><div class="sc-brand-s">Accelerator</div></div></div>')
        html('<div class="sc-side-label">CREDITING CYCLE</div>')
        st.page_link("app.py", label="Configure")
        st.page_link("pages/2_Data_and_Mapping.py", label="Data & mapping")
        st.page_link("pages/3_Results.py", label="Results")
        st.page_link("pages/4_QC_Report.py", label="QC report")
        html('<hr class="sc-side-rule"><div class="sc-side-label">WORKSPACE</div>')
        st.page_link("pages/5_Run_History.py", label="Run history")
        st.page_link("pages/6_Downloads.py", label="Downloads")
        html('<div class="sc-side-foot"><b>Files are saved to your Unity Catalog Volume.</b> '
             'Run history is read from the Databricks job.</div>')


def setup_page(title: str, step: int = 0) -> None:
    """Call first on every page. step = 1..4 shows the stepper; 0 hides it."""
    st.set_page_config(page_title=f"{title} · Sales Crediting Accelerator", layout="wide")
    load_css("theme.css")
    initialize_state()
    _sidebar()

    from config.settings import volume_configured
    if not volume_configured():
        st.error("VOLUME_ROOT is not configured. In Databricks add the Unity Catalog volume as an App resource "
                 "with key `volume`, then redeploy.")
        st.stop()

    from backend.config_manager import get_config, needed_file_ids, period_label
    files = st.session_state.get("uploaded_files", {})
    needed = needed_file_ids(get_config())
    uploaded = sum(1 for fid in needed if files.get(fid, {}).get("path"))
    html(f'<div class="sc-top"><div class="sc-crumb">Sales Crediting Accelerator'
         f'<b>{escape(title)}</b></div><div class="sc-chips">'
         f'<span class="sc-chip dot">{escape(period_label())}</span>'
         f'<span class="sc-chip">{uploaded}/{len(needed)} files</span></div></div><hr class="sc-hr">')

    if step:
        parts = []
        for i, name in enumerate(STEPS, start=1):
            state = "done" if i < step else "cur" if i == step else ""
            dot = "✓" if i < step else f"{i:02d}"
            parts.append(f'<div class="sc-step {state}"><span class="sc-dot">{dot}</span>{escape(name)}</div>')
            if i < len(STEPS):
                parts.append(f'<div class="sc-line {"done" if i < step else ""}"></div>')
        html(f'<div class="sc-stepper">{"".join(parts)}</div>')


def page_title(title: str, subtitle: str) -> None:
    html(f'<div class="sc-eyebrow">Sales Crediting Accelerator</div>'
         f'<div class="sc-title">{escape(title)}</div><div class="sc-sub">{escape(subtitle)}</div>')


def section(num: str, title: str, subtitle: str = "") -> None:
    html(f'<div class="sc-sec"><span class="n">{num}</span><span class="t">{escape(title)}</span></div>'
         + (f'<div class="sc-secsub">{escape(subtitle)}</div>' if subtitle else ""))


def empty_state(icon: str, title: str, text: str) -> None:
    """Centered message with no data. `icon` is optional plain text; leave it empty for none."""
    icon_html = f'<div class="ic">{escape(icon)}</div>' if icon else ""
    html(f'<div class="sc-empty">{icon_html}<h3>{escape(title)}</h3><p>{escape(text)}</p></div>')


def footer() -> None:
    from backend.config_manager import period_label
    html(f'<div class="sc-foot"><span>Sales Crediting Accelerator · Working session: {escape(period_label())}</span>'
         '<span>Source files are stored in your Unity Catalog Volume</span></div>')
