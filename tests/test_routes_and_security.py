"""End-to-end Flask route tests, CSRF checks, and unauthorized access prevention."""

from __future__ import annotations

import pytest

from models import UnauthorizedAccessError
from tests.conftest import extract_csrf_token, register_and_login


def test_unauthenticated_access_redirects_to_login(client):
    protected_routes = [
        "/dashboard",
        "/deposit",
        "/withdraw",
        "/transfer",
        "/transactions",
        "/transactions/1",
        "/accounts/1",
    ]
    for route in protected_routes:
        resp = client.get(route, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["Location"]


def test_full_web_banking_workflow(client, app):
    # Register and login recipient in a separate test client so cookies stay isolated
    recipient_client = app.test_client()
    recipient_ac = register_and_login(recipient_client, "Neha Kapoor", "neha@example.com")

    # Register and login primary user
    sender_ac = register_and_login(client, "Vikram Joshi", "vikram@example.com")
    assert sender_ac != recipient_ac

    # Deposit via web form
    dep_page = client.get("/deposit")
    dep_csrf = extract_csrf_token(dep_page.data)
    dep_resp = client.post(
        "/deposit",
        data={"csrf_token": dep_csrf, "amount": "2500.00", "description": "Bonus"},
        follow_redirects=True,
    )
    assert dep_resp.status_code == 200
    assert "₹2,500.00" in dep_resp.data.decode("utf-8")

    # Withdraw via web form
    wd_page = client.get("/withdraw")
    wd_csrf = extract_csrf_token(wd_page.data)
    wd_resp = client.post(
        "/withdraw",
        data={"csrf_token": wd_csrf, "amount": "500.00", "description": "Groceries"},
        follow_redirects=True,
    )
    assert wd_resp.status_code == 200
    assert "₹2,000.00" in wd_resp.data.decode("utf-8")

    # Transfer via web form
    tr_page = client.get("/transfer")
    tr_csrf = extract_csrf_token(tr_page.data)
    tr_resp = client.post(
        "/transfer",
        data={
            "csrf_token": tr_csrf,
            "recipient_account_number": recipient_ac,
            "amount": "750.50",
            "description": "Shared bill",
        },
        follow_redirects=True,
    )
    assert tr_resp.status_code == 200
    assert "₹1,249.50" in tr_resp.data.decode("utf-8")

    # Transaction history filtering
    hist_all = client.get("/transactions")
    assert hist_all.status_code == 200
    html_all = hist_all.data.decode("utf-8")
    assert "Bonus" in html_all
    assert "Groceries" in html_all
    assert "Shared bill" in html_all

    hist_deposits = client.get("/transactions?type=DEPOSIT")
    html_dep = hist_deposits.data.decode("utf-8")
    assert "Bonus" in html_dep
    assert "Groceries" not in html_dep

    # Recipient sees incoming transfer
    rec_dash = recipient_client.get("/dashboard")
    assert "₹750.50" in rec_dash.data.decode("utf-8")


def test_unauthorized_account_and_transaction_access(app):
    service = app.extensions["banking_service"]
    user_a, acc_a = service.register_user("User Alpha", "alpha@example.com", "Pass1234")
    user_b, acc_b = service.register_user("User Beta", "beta@example.com", "Pass1234")
    tx_b = service.deposit(user_b.id, "1000.00", "Beta private deposit")

    # Service-level authorization enforcement
    with pytest.raises(UnauthorizedAccessError):
        service.get_account_for_user(user_a.id, acc_b.id)

    with pytest.raises(UnauthorizedAccessError):
        service.get_transaction_by_id(user_a.id, tx_b.id)

    # HTTP-level authorization enforcement
    client_a = app.test_client()
    login_page = client_a.get("/login")
    csrf = extract_csrf_token(login_page.data)
    client_a.post(
        "/login",
        data={"csrf_token": csrf, "email": "alpha@example.com", "password": "Pass1234"},
    )

    resp_tx = client_a.get(f"/transactions/{tx_b.id}")
    assert resp_tx.status_code == 403
    assert "Access Denied" in resp_tx.data.decode("utf-8")

    resp_acc = client_a.get(f"/accounts/{acc_b.id}")
    assert resp_acc.status_code == 403
    assert "Access Denied" in resp_acc.data.decode("utf-8")

    # Own account works normally
    own_acc_resp = client_a.get(f"/accounts/{acc_a.id}", follow_redirects=False)
    assert own_acc_resp.status_code == 302


def test_csrf_protection_rejects_missing_or_invalid_token(client):
    register_and_login(client, "CSRF User", "csrf@example.com")

    missing_token_resp = client.post(
        "/deposit",
        data={"amount": "100.00"},
    )
    assert missing_token_resp.status_code == 403

    invalid_token_resp = client.post(
        "/deposit",
        data={"csrf_token": "tampered-token", "amount": "100.00"},
    )
    assert invalid_token_resp.status_code == 403
