"""Shared pytest fixtures for service-layer and Flask route tests."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from app import create_app
from banking_service import BankingService
from database import DatabaseManager


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    """Return an isolated temporary SQLite database path per test."""
    return tmp_path / "test_banking.db"


@pytest.fixture()
def db_manager(db_path: Path) -> DatabaseManager:
    """Initialize and return a DatabaseManager for service-layer tests."""
    manager = DatabaseManager(db_path)
    manager.init_db()
    return manager


@pytest.fixture()
def service(db_manager: DatabaseManager) -> BankingService:
    """Return a BankingService wired to the temporary test database."""
    return BankingService(db_manager)


@pytest.fixture()
def app(db_path: Path):
    """Create a Flask application instance configured for testing."""
    flask_app = create_app(
        {
            "TESTING": True,
            "DATABASE_PATH": str(db_path),
            "SECRET_KEY": "test-secret-key-for-pytest",
            "CSRF_ENABLED": True,
        }
    )
    return flask_app


@pytest.fixture()
def client(app):
    """Return a Flask test client."""
    return app.test_client()


def extract_csrf_token(html_bytes: bytes) -> str:
    """Extract the hidden CSRF token from a rendered HTML form."""
    html = html_bytes.decode("utf-8")
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match is not None, "CSRF token input was not found in rendered HTML."
    return match.group(1)


def register_and_login(
    client,
    full_name: str,
    email: str,
    password: str = "BankPass123",
) -> str:
    """Helper to register a customer via HTTP, log in, and return their account number."""
    reg_page = client.get("/register")
    csrf = extract_csrf_token(reg_page.data)
    reg_resp = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    assert reg_resp.status_code == 200
    body = reg_resp.data.decode("utf-8")
    ac_match = re.search(r"(AC\d{10})", body)
    assert ac_match is not None, "Generated account number missing from registration flash message."
    account_number = ac_match.group(1)

    login_csrf = extract_csrf_token(reg_resp.data)
    login_resp = client.post(
        "/login",
        data={
            "csrf_token": login_csrf,
            "email": email,
            "password": password,
        },
        follow_redirects=True,
    )
    assert login_resp.status_code == 200
    assert full_name in login_resp.data.decode("utf-8")
    return account_number
