"""
Shared Databricks clients + small helpers for Volume files.

Two identities are used:

* Files in the Unity Catalog Volume (upload, download, list) use the
  signed-in USER's identity ("user authorization"). Once the app has the
  `files.files` scope, Databricks forwards the user's token in the
  x-forwarded-access-token header, so the app gets the same volume access
  as the person using it - just like when the app ran locally.

* Starting and checking the Job uses the APP's service principal, which gets
  "Can manage run" through the Job resource (key "job").

If no user token is present (scope not added yet, or running locally),
file operations fall back to the app's own identity.
"""

import io
import json
import urllib.parse

import requests

import streamlit as st
from databricks.sdk import WorkspaceClient


@st.cache_resource(show_spinner=False)
def get_client() -> WorkspaceClient:
    """App identity: the service principal in Databricks Apps, your login locally."""
    return WorkspaceClient()


def _user_token():
    """The signed-in user's token forwarded by Databricks Apps (or None)."""
    try:
        return st.context.headers.get("x-forwarded-access-token")
    except Exception:
        return None


def get_user_client() -> WorkspaceClient:
    """Client that acts as the signed-in user; falls back to the app identity."""
    token = _user_token()
    if not token:
        return get_client()
    # auth_type="pat" makes the SDK use only this token and ignore the
    # service principal's DATABRICKS_CLIENT_ID / SECRET in the environment.
    return WorkspaceClient(
        host=get_client().config.host,
        token=token,
        auth_type="pat",
    )


def _is_scope_or_permission_error(exc: Exception) -> bool:
    """True for 401/403 style failures (token missing a scope, no permission)."""
    text = str(exc).lower()
    return any(k in text for k in ("403", "401", "scope", "permission", "forbidden", "denied"))


def _try_user_then_app(operation):
    """Run operation(client) as the user; if that is refused, retry as the app."""
    try:
        return operation(get_user_client())
    except Exception as exc:
        if _user_token() and _is_scope_or_permission_error(exc):
            return operation(get_client())
        raise


def _put_bytes(client: WorkspaceClient, path: str, data: bytes, overwrite: bool) -> None:
    url = (
        f"{client.config.host.rstrip('/')}/api/2.0/fs/files"
        f"{urllib.parse.quote(path)}"
    )
    headers = dict(client.config.authenticate())
    headers["Content-Type"] = "application/octet-stream"
    resp = requests.put(
        url,
        params={"overwrite": "true" if overwrite else "false"},
        data=bytes(data),
        headers=headers,
        timeout=300,
    )
    if resp.status_code >= 300:
        raise RuntimeError(
            f"Volume upload failed ({resp.status_code}) for {path}: {resp.text[:300]}"
        )


def upload_bytes(path: str, data: bytes, overwrite: bool = True) -> str:
    """Upload raw bytes to a Unity Catalog Volume path.

    Uses plain bytes over the Files REST API (avoids the SDK's BytesIO len()
    error). Tries the signed-in user's token first, then the app identity.
    """
    _try_user_then_app(lambda c: _put_bytes(c, path, data, overwrite))
    return path


def upload_json(path: str, payload: dict) -> str:
    """Upload a dict as pretty-printed JSON to a Volume path."""
    return upload_bytes(path, json.dumps(payload, indent=4).encode("utf-8"))


def download_bytes(path: str) -> bytes:
    """Download a file from a Volume path."""
    return _try_user_then_app(lambda c: c.files.download(path).contents.read())


def list_directory(path: str):
    """List files in a Volume directory."""
    return _try_user_then_app(lambda c: list(c.files.list_directory_contents(path)))


def delete_file(path: str) -> None:
    """Delete a file from a Volume path."""
    _try_user_then_app(lambda c: c.files.delete(path))


def delete_directory(path: str) -> None:
    """Delete an empty directory from a Volume path."""
    _try_user_then_app(lambda c: c.files.delete_directory(path))
