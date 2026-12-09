"""Tests for user registration, login, duplicate email prevention, and logout."""

from __future__ import annotations

import pytest

from models import AuthenticationError, DuplicateEmailError, ValidationError
from tests.conftest import extract_csrf_token, register_and_login


def test_user_registration_and_login_service(service):
    user, account = service.register_user("Aarav Sharma", "aarav@example.com", "SecurePass1")
    assert user.id > 0
    assert user.full_name == "Aarav Sharma"
    assert user.email == "aarav@example.com"
    assert user.password_hash != "SecurePass1"
    assert account.account_number.startswith("AC")
    assert len(account.account_number) == 12
    assert account.balance_paise == 0

    authenticated = service.authenticate_user("AARAV@example.com", "SecurePass1")
    assert authenticated.id == user.id


def test_duplicate_email_prevention(service, client):
    service.register_user("Priya Nair", "priya@example.com", "StrongPass9")

    with pytest.raises(DuplicateEmailError):
        service.register_user("Priya Duplicate", "PRIYA@example.com", "AnotherPass9")

    page = client.get("/register")
    csrf = extract_csrf_token(page.data)
    resp = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "full_name": "Priya Duplicate",
            "email": "priya@example.com",
            "password": "AnotherPass9",
            "confirm_password": "AnotherPass9",
        },
    )
    assert resp.status_code == 400
    assert "already exists" in resp.data.decode("utf-8")


def test_invalid_registration_and_bad_login(service, client):
    with pytest.raises(ValidationError):
        service.register_user("A", "bad-email", "short")

    service.register_user("Rohan Mehta", "rohan@example.com", "ValidPass1")
    with pytest.raises(AuthenticationError):
        service.authenticate_user("rohan@example.com", "WrongPass1")

    page = client.get("/login")
    csrf = extract_csrf_token(page.data)
    resp = client.post(
        "/login",
        data={
            "csrf_token": csrf,
            "email": "rohan@example.com",
            "password": "WrongPassword1",
        },
    )
    assert resp.status_code == 401
    assert "Invalid email or password" in resp.data.decode("utf-8")


def test_session_logout_clears_session(client):
    register_and_login(client, "Meera Iyer", "meera@example.com")

    dash_page = client.get("/dashboard")
    assert dash_page.status_code == 200
    csrf = extract_csrf_token(dash_page.data)

    logout_resp = client.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    assert logout_resp.status_code == 302
    assert "/login" in logout_resp.headers["Location"]

    after_logout = client.get("/dashboard", follow_redirects=False)
    assert after_logout.status_code == 302
    assert "/login" in after_logout.headers["Location"]
