"""Single-admin authentication backed by Streamlit deployment secrets."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time

import streamlit as st

_HASH_NAME = "pbkdf2_sha256"
_DEFAULT_ITERATIONS = 600_000
_SESSION_KEY = "admin_authenticated_at"
_USER_KEY = "admin_authenticated_user"


def hash_password(password: str, *, iterations: int = _DEFAULT_ITERATIONS) -> str:
    """Create a salted PBKDF2 hash suitable for ADMIN_PASSWORD_HASH."""
    if len(password) < 14:
        raise ValueError("Admin password must contain at least 14 characters.")
    if iterations < 100_000:
        raise ValueError("PBKDF2 iterations must be at least 100,000.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "$".join((_HASH_NAME, str(iterations), salt.hex(), digest.hex()))


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify the encoded PBKDF2 hash using a constant-time comparison."""
    try:
        name, iterations_text, salt_hex, digest_hex = encoded_hash.split("$", 3)
        iterations = int(iterations_text)
        if name != _HASH_NAME or not 100_000 <= iterations <= 2_000_000:
            return False
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError):
        return False


def _read_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name, default)
        return str(value) if value is not None else default
    except Exception:
        return os.environ.get(name, default)


def require_admin() -> None:
    """Fail closed unless a valid admin credential is configured and authenticated."""
    username = _read_secret("ADMIN_USERNAME")
    password_hash = _read_secret("ADMIN_PASSWORD_HASH")
    ttl_raw = _read_secret("AUTH_SESSION_TTL_SECONDS", "43200")

    if not username or not password_hash:
        st.error("管理员认证尚未配置。请在 Streamlit App Settings → Secrets 中配置 ADMIN_USERNAME 和 ADMIN_PASSWORD_HASH。")
        st.code(
            'ADMIN_USERNAME = "admin"\n'
            'ADMIN_PASSWORD_HASH = "粘贴本地生成的 PBKDF2 哈希"\n'
            'AUTH_SESSION_TTL_SECONDS = "43200"',
            language="toml",
        )
        st.info("请勿把明文密码或哈希提交到 GitHub。配置完成后重新加载应用。")
        st.stop()

    try:
        ttl = max(300, min(int(ttl_raw), 604800))
    except (TypeError, ValueError):
        ttl = 43200

    authenticated_at = st.session_state.get(_SESSION_KEY)
    authenticated_user = st.session_state.get(_USER_KEY)
    now = time.time()
    if authenticated_user == username and isinstance(authenticated_at, (int, float)) and 0 <= now - authenticated_at < ttl:
        with st.sidebar:
            st.caption(f"管理员：{username}")
            if st.button("退出登录", use_container_width=True):
                st.session_state.pop(_SESSION_KEY, None)
                st.session_state.pop(_USER_KEY, None)
                st.rerun()
        return

    st.session_state.pop(_SESSION_KEY, None)
    st.session_state.pop(_USER_KEY, None)
    st.title("🔐 管理员登录")
    st.caption("本应用为私人研究与模拟交易工作区。")
    with st.form("admin_login"):
        submitted_user = st.text_input("管理员账号")
        submitted_password = st.text_input("管理员密码", type="password")
        submitted = st.form_submit_button("登录", use_container_width=True)
    if submitted:
        valid_user = hmac.compare_digest(submitted_user, username)
        valid_password = verify_password(submitted_password, password_hash)
        if valid_user and valid_password:
            st.session_state[_USER_KEY] = username
            st.session_state[_SESSION_KEY] = now
            st.rerun()
        st.error("账号或密码不正确。")
    st.stop()
