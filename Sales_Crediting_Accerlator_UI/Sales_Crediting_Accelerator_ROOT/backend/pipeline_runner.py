"""Start the Databricks job and follow it until it finishes."""

import time

import streamlit as st

from backend.databricks_client import get_client
from config.settings import JOB_ID

RUN_KEY = "pipeline_run"
FINISHED_STATES = {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}
WAITING_STATES = {"PENDING", "QUEUED", "BLOCKED", "WAITING_FOR_RETRY"}


def job_configured() -> bool:
    return JOB_ID.isdigit()


def _name(value) -> str:
    return "" if value is None else getattr(value, "value", str(value))


def get_run():
    return st.session_state.get(RUN_KEY)


def is_running(info) -> bool:
    return bool(info) and info["state"] not in FINISHED_STATES


def start_run() -> dict:
    run = get_client().jobs.run_now(job_id=int(JOB_ID))
    info = {
        "run_id": run.run_id, "state": "PENDING", "result": "", "message": "",
        "url": None, "started": time.time(), "finished": None, "handled": False,
        "start_ms": None, "end_ms": None,
    }
    st.session_state[RUN_KEY] = info
    return info


def clear_run() -> None:
    st.session_state.pop(RUN_KEY, None)


def elapsed(info: dict) -> str:
    seconds = int((info.get("finished") or time.time()) - info["started"])
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _refresh(info: dict) -> None:
    job = get_client().jobs.get_run(info["run_id"])
    info["state"] = _name(job.state.life_cycle_state)
    info["result"] = _name(job.state.result_state)
    info["message"] = job.state.state_message or ""
    info["url"] = job.run_page_url
    info["start_ms"] = job.start_time
    info["end_ms"] = job.end_time
    if job.start_time:
        info["started"] = job.start_time / 1000
    if not is_running(info):
        info["finished"] = job.end_time / 1000 if job.end_time else time.time()


def follow(info: dict, box) -> None:
    """Poll the job (updating `box`) until it is finished."""
    while True:
        try:
            _refresh(info)
        except Exception as exc:
            box.error(f"Couldn't check the job status: {exc}")
            st.stop()
        if not is_running(info):
            return
        if info["state"] in WAITING_STATES:
            label, pct = "Waiting for compute to start", 10
        elif info["state"] == "TERMINATING":
            label, pct = "Wrapping up the output", 90
        else:
            label, pct = "Calculating credits", 60
        with box.container():
            st.info(f"{label}  \nRun ID {info['run_id']} · elapsed {elapsed(info)}")
            st.progress(pct)
        time.sleep(3)
