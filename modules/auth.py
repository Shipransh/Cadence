"""
Simple role-based session auth.

Personas:
  employee  — no password, accesses / and /portal
  manager   — password-protected, accesses /manager/*
  planner   — password-protected, accesses /planning/* (managers also have access)
  admin     — password-protected, accesses /admin (change passwords only)

Passwords stored as werkzeug pbkdf2 hashes in config sheet.
Default plain-text passwords on first run (set by set_default_passwords):
  manager  → manager123
  planner  → planner123
  admin    → admin123
"""

from werkzeug.security import generate_password_hash, check_password_hash
from flask import session, redirect, url_for, request

ROLE_CONFIG_KEY = {
    "manager": "password_manager",
    "planner": "password_planner",
    "admin":   "password_admin",
}

DEFAULT_PASSWORDS = {
    "manager": "manager123",
    "planner": "planner123",
    "admin":   "admin123",
}


def ensure_default_passwords(svc) -> None:
    """Hash and store default passwords if not yet set."""
    for role, plain in DEFAULT_PASSWORDS.items():
        key = ROLE_CONFIG_KEY[role]
        current = svc.get_config(key, "")
        if not current:
            svc.set_config(key, generate_password_hash(plain))


def verify_password(role: str, plain: str, svc) -> bool:
    key = ROLE_CONFIG_KEY.get(role)
    if not key:
        return False
    hashed = svc.get_config(key, "")
    if not hashed:
        return plain == DEFAULT_PASSWORDS.get(role, "")
    return check_password_hash(hashed, plain)


def set_password(role: str, new_plain: str, svc) -> None:
    key = ROLE_CONFIG_KEY[role]
    svc.set_config(key, generate_password_hash(new_plain))


def current_role() -> str:
    return session.get("role", "")


def is_manager() -> bool:
    return session.get("role") in ("manager", "admin")


def is_planner() -> bool:
    return session.get("role") in ("planner", "manager", "admin")


def is_admin() -> bool:
    return session.get("role") == "admin"


def require_manager():
    if not is_manager():
        return redirect(url_for("auth.login_page", role="manager", next=request.path))


def require_planner():
    if not is_planner():
        return redirect(url_for("auth.login_page", role="planner", next=request.path))


def require_admin():
    if not is_admin():
        return redirect(url_for("auth.login_page", role="admin", next=request.path))
