"""Tests for deposits, withdrawals, transfers, validation, and data persistence."""

from __future__ import annotations

import pytest

from app import create_app
from banking_service import BankingService
from database import DatabaseManager
from models import (
    AccountNotFoundError,
    InsufficientFundsError,
    ValidationError,
    format_inr,
)


def test_inr_formatting_and_paise_precision(service):
    user, _ = service.register_user("Ananya Verma", "ananya@example.com", "Pass1234")

    tx1 = service.deposit(user.id, "100.10")
    tx2 = service.deposit(user.id, "200.20")
    account = service.get_account_by_user_id(user.id)

    assert tx1.amount_paise == 10010
    assert tx2.amount_paise == 20020
    assert account.balance_paise == 30030
    assert account.formatted_balance == "₹300.30"
    assert format_inr(12345678) == "₹1,23,456.78"


def test_successful_deposit_and_withdrawal(service):
    user, _ = service.register_user("Kabir Das", "kabir@example.com", "Pass1234")

    dep_tx = service.deposit(user.id, "5000.00", "Salary")
    assert dep_tx.transaction_type == "DEPOSIT"
    assert dep_tx.balance_after_paise == 500000

    wd_tx = service.withdraw(user.id, "1250.50", "ATM Cash")
    assert wd_tx.transaction_type == "WITHDRAWAL"
    assert wd_tx.balance_after_paise == 374950

    summary = service.get_dashboard_summary(user.id)
    assert summary.account.balance_paise == 374950
    assert summary.total_deposits_paise == 500000
    assert summary.total_withdrawals_paise == 125050
    assert len(summary.recent_transactions) == 2


def test_insufficient_balance_withdrawal_and_transfer(service):
    sender, _ = service.register_user("Sender User", "sender@example.com", "Pass1234")
    _, recipient_acc = service.register_user("Receiver User", "receiver@example.com", "Pass1234")
    service.deposit(sender.id, "500.00")

    with pytest.raises(InsufficientFundsError):
        service.withdraw(sender.id, "500.01")

    with pytest.raises(InsufficientFundsError):
        service.transfer(sender.id, recipient_acc.account_number, "600.00")

    assert service.get_account_by_user_id(sender.id).balance_paise == 50000
    assert service.get_account_by_user_id(recipient_acc.user_id).balance_paise == 0


@pytest.mark.parametrize("bad_amount", ["0", "-50", "-0.01", "abc", "", "12.345", "NaN", "Infinity"])
def test_invalid_and_negative_amounts(service, bad_amount):
    user, _ = service.register_user("Validator User", "val@example.com", "Pass1234")
    service.deposit(user.id, "1000")

    with pytest.raises(ValidationError):
        service.deposit(user.id, bad_amount)

    with pytest.raises(ValidationError):
        service.withdraw(user.id, bad_amount)

    assert service.get_account_by_user_id(user.id).balance_paise == 100000


def test_successful_fund_transfer_atomic_records(service):
    alice, alice_acc = service.register_user("Alice Sen", "alice@example.com", "Pass1234")
    bob, bob_acc = service.register_user("Bob Roy", "bob@example.com", "Pass1234")
    service.deposit(alice.id, "3000.00")

    out_tx, in_tx = service.transfer(alice.id, bob_acc.account_number, "1200.75", "Dinner split")

    assert out_tx.transaction_type == "TRANSFER_OUT"
    assert out_tx.amount_paise == 120075
    assert out_tx.balance_after_paise == 179925
    assert out_tx.counterparty_account_number == bob_acc.account_number

    assert in_tx.transaction_type == "TRANSFER_IN"
    assert in_tx.amount_paise == 120075
    assert in_tx.balance_after_paise == 120075
    assert in_tx.counterparty_account_number == alice_acc.account_number

    assert service.get_account_by_user_id(alice.id).balance_paise == 179925
    assert service.get_account_by_user_id(bob.id).balance_paise == 120075


def test_invalid_recipient_and_self_transfer(service):
    user, acc = service.register_user("Solo User", "solo@example.com", "Pass1234")
    service.deposit(user.id, "1000.00")

    with pytest.raises(AccountNotFoundError):
        service.transfer(user.id, "AC9999999999", "100.00")

    with pytest.raises(ValidationError):
        service.transfer(user.id, acc.account_number, "100.00")

    assert service.get_account_by_user_id(user.id).balance_paise == 100000


def test_transaction_history_ordering_and_filtering(service):
    alice, _ = service.register_user("History User", "hist@example.com", "Pass1234")
    _, bob_acc = service.register_user("Peer User", "peer@example.com", "Pass1234")

    tx1 = service.deposit(alice.id, "2000", "First deposit")
    tx2 = service.withdraw(alice.id, "300", "First withdrawal")
    tx3, _ = service.transfer(alice.id, bob_acc.account_number, "500", "Rent")

    all_txs = service.get_transactions(alice.id)
    assert [tx.id for tx in all_txs] == [tx3.id, tx2.id, tx1.id]
    assert all(tx.status == "COMPLETED" for tx in all_txs)

    deposits_only = service.get_transactions(alice.id, transaction_type="DEPOSIT")
    assert [tx.id for tx in deposits_only] == [tx1.id]

    withdrawals_only = service.get_transactions(alice.id, transaction_type="WITHDRAWAL")
    assert [tx.id for tx in withdrawals_only] == [tx2.id]

    transfers_out = service.get_transactions(alice.id, transaction_type="TRANSFER_OUT")
    assert [tx.id for tx in transfers_out] == [tx3.id]


def test_data_persistence_across_restart(db_path):
    db1 = DatabaseManager(db_path)
    db1.init_db()
    service1 = BankingService(db1)
    user, account = service1.register_user("Persist User", "persist@example.com", "Persist123")
    service1.deposit(user.id, "4500.25", "Initial savings")

    # Simulate restarting the application with a fresh DatabaseManager, Service, and Flask app
    db2 = DatabaseManager(db_path)
    db2.init_db()
    service2 = BankingService(db2)

    logged_in = service2.authenticate_user("persist@example.com", "Persist123")
    persisted_account = service2.get_account_by_user_id(logged_in.id)
    persisted_txs = service2.get_transactions(logged_in.id)

    assert persisted_account.account_number == account.account_number
    assert persisted_account.balance_paise == 450025
    assert len(persisted_txs) == 1
    assert persisted_txs[0].description == "Initial savings"

    restarted_app = create_app({"TESTING": True, "DATABASE_PATH": str(db_path)})
    assert restarted_app.extensions["banking_service"].get_account_by_user_id(logged_in.id).balance_paise == 450025
