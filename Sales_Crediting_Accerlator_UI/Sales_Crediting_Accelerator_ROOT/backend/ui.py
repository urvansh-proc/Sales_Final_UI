"""Shared page shell: theme, sidebar, top bar, stepper and small HTML helpers."""

import base64
from datetime import datetime, timezone
from html import escape

import streamlit as st

from backend.app_state import initialize_state
from config.settings import ASSETS_DIR, DISPLAY_TIMEZONE

LOGO_FILE = "procdna_logo.png"


@st.cache_data(show_spinner=False)
def logo_uri() -> str:
    """The ProcDNA logo (assets/procdna_logo.png) as a data: URI, or '' when the file is missing."""
    path = ASSETS_DIR / LOGO_FILE
    if not path.exists():
        return ""
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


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


@st.cache_data(show_spinner=False)
def _css_text(path: str, modified: float) -> str:
    """The stylesheet text; read again only when the file changes."""
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def load_css(filename: str, warn_if_missing: bool = False) -> None:
    css_path = ASSETS_DIR / filename
    if css_path.exists():
        st.markdown(f"<style>{_css_text(str(css_path), css_path.stat().st_mtime)}</style>", unsafe_allow_html=True)
    elif warn_if_missing:
        st.warning(f"{filename} not found.")


def html(markup: str) -> None:
    """Render HTML (whitespace-trimmed so Markdown never treats it as code)."""
    st.markdown("".join(line.strip() for line in markup.splitlines()), unsafe_allow_html=True)


def _sidebar() -> None:
    with st.sidebar:
        logo = logo_uri()
        if logo:
            html(f'<div class="sc-logobox"><img src="{logo}" alt="ProcDNA"></div>')
        html('<div class="sc-brand"><div class="sc-brand-t">Sales Crediting</div><div class="sc-brand-s">Accelerator</div></div>')
        html('<div class="sc-side-label">CREDITING CYCLE</div>')
        st.page_link("app.py", label="Business rule Configuration")
        st.page_link("pages/3_Results.py", label="Results")
        st.page_link("pages/7_Customer_Level_Detail.py", label="Customer level detail")
        st.page_link("pages/4_QC_Report.py", label="QC report")
        html('<hr class="sc-side-rule"><div class="sc-side-label">WORKSPACE</div>')
        st.page_link("pages/5_Run_History.py", label="Run history")
        st.page_link("pages/6_Downloads.py", label="Downloads")
        html('<div class="sc-side-foot"><b>Your uploads live in the Unity Catalog Volume.</b> '
             'Run history comes from the Databricks job.</div>')


def setup_page(title: str) -> None:
    """Call first on every page."""
    st.set_page_config(page_title=f"{title} · Sales Crediting Accelerator", layout="wide")
    load_css("theme.css")
    initialize_state()
    _sidebar()

    from config.settings import volume_configured
    if not volume_configured():
        st.error("The Unity Catalog volume isn't linked yet. Add it as an app resource with the key `volume`, "
                 "then redeploy.")
        st.stop()

    html(f'<div class="sc-top"><div class="sc-topleft"><span class="sc-pagename">{escape(title)}</span>'
         '</div>'
                  '<div class="sc-apptitle">Sales Crediting Accelerator</div></div><hr class="sc-hr">')


def page_title(title: str, subtitle: str = "") -> None:
    """The page name now sits in the top bar (setup_page), so only the short description is drawn here."""
    if subtitle:
        html(f'<div class="sc-sub">{escape(subtitle)}</div>')


def section(title: str, subtitle: str = "") -> None:
    html(f'<div class="sc-sec"><span class="t">{escape(title)}</span></div>'
         + (f'<div class="sc-secsub">{escape(subtitle)}</div>' if subtitle else ""))


def label_with_help(label: str, rows) -> None:
    """A field label with a small ? icon. Hovering the icon opens a small table (one row per option),
    or a plain sentence when `rows` is a string."""
    if isinstance(rows, str):
        body = f"<div>{escape(rows)}</div>"
    else:
        body = "<table>" + "".join(f"<tr><td><b>{escape(k)}</b></td><td>{escape(v)}</td></tr>" for k, v in rows) + "</table>"
    html(f'<div class="sc-lbl">{escape(label)}<div class="sc-q" tabindex="0">?'
         f'<div class="sc-pop">{body}</div></div></div>')


def title_with_help(title: str, rows) -> None:
    """A field title (same look as a file name such as "Frozen Alignment") with the small ? popup right after it."""
    if isinstance(rows, str):
        body = f"<div>{escape(rows)}</div>"
    else:
        body = "<table>" + "".join(f"<tr><td><b>{escape(k)}</b></td><td>{escape(v)}</td></tr>" for k, v in rows) + "</table>"
    html(f'<div class="sc-labelline"><span class="sc-ft">{escape(title)}</span><div class="sc-q" tabindex="0">?'
         f'<div class="sc-pop">{body}</div></div></div>')


def empty_state(icon: str, title: str, text: str) -> None:
    """Centered message with no data. `icon` is optional plain text; leave it empty for none."""
    icon_html = f'<div class="ic">{escape(icon)}</div>' if icon else ""
    html(f'<div class="sc-empty">{icon_html}<h3>{escape(title)}</h3><p>{escape(text)}</p></div>')


def footer() -> None:
    html('<div class="sc-foot"><span>@ProcDNA</span>'
         '<span>Source files are kept in your Unity Catalog Volume</span></div>')
