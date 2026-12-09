"""Domain models, custom exceptions, and INR currency utilities."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Optional


class BankingError(Exception):
    """Base exception for all banking domain errors."""


class ValidationError(BankingError):
    """Raised when user input fails validation rules."""


class AuthenticationError(BankingError):
    """Raised when login credentials are invalid."""


class DuplicateEmailError(BankingError):
    """Raised when attempting to register with an email already in use."""


class AccountNotFoundError(BankingError):
    """Raised when a requested bank account does not exist."""


class InsufficientFundsError(BankingError):
    """Raised when an account has insufficient balance for a debit operation."""


class UnauthorizedAccessError(BankingError):
    """Raised when a user tries to access a resource they do not own."""


MAX_SINGLE_TRANSACTION_PAISE = 1_00_00_000 * 100  # ₹1,00,00,000.00 (1 Crore INR)


def rupees_to_paise(raw_amount: str | int | float | Decimal) -> int:
    """Convert a rupee amount string or number to integer paise using Decimal.

    Rejects negative, zero, non-numeric, NaN/Infinite, or >2 decimal place inputs.
    """
    if isinstance(raw_amount, bool):
        raise ValidationError("Please enter a valid numeric amount.")

    text = str(raw_amount).strip().replace(",", "")
    if not text:
        raise ValidationError("Amount is required.")

    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValidationError("Please enter a valid numeric amount.") from exc

    if not dec.is_finite():
        raise ValidationError("Please enter a finite numeric amount.")

    if dec <= Decimal("0"):
        raise ValidationError("Amount must be greater than zero.")

    # Ensure at most 2 decimal places (100 paise = 1 rupee)
    exponent = dec.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -2:
        raise ValidationError("Amount cannot have more than 2 decimal places.")

    paise = int((dec * 100).to_integral_exact())
    if paise <= 0:
        raise ValidationError("Amount must be at least ₹0.01.")

    if paise > MAX_SINGLE_TRANSACTION_PAISE:
        raise ValidationError("Amount exceeds the single-transaction limit of ₹1,00,00,000.00.")

    return paise


def _format_indian_integer(number: int) -> str:
    """Format a non-negative integer using the Indian numbering system (e.g., 1,23,456)."""
    s = str(number)
    if len(s) <= 3:
        return s
    last_three = s[-3:]
    rest = s[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    return ",".join(reversed(groups)) + "," + last_three


def format_inr(paise: int) -> str:
    """Format integer paise as an Indian Rupee string with the ₹ symbol."""
    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees_part = abs_paise // 100
    paise_part = abs_paise % 100
    return f"{sign}₹{_format_indian_integer(rupees_part)}.{paise_part:02d}"


def format_timestamp(iso_timestamp: str) -> str:
    """Format an ISO-8601 UTC timestamp into a readable date/time string."""
    try:
        dt = datetime.strptime(iso_timestamp, "%Y-%m-%dT%H:%M:%SZ")
        return dt.strftime("%d %b %Y, %I:%M %p UTC")
    except ValueError:
        return iso_timestamp


@dataclass(frozen=True)
class User:
    """Represents a registered banking customer."""

    id: int
    full_name: str
    email: str
    password_hash: str
    created_at: str

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        return cls(
            id=int(row["id"]),
            full_name=str(row["full_name"]),
            email=str(row["email"]),
            password_hash=str(row["password_hash"]),
            created_at=str(row["created_at"]),
        )


@dataclass(frozen=True)
class Account:
    """Represents a customer bank account storing balances in integer paise."""

    id: int
    user_id: int
    account_number: str
    balance_paise: int
    created_at: str
    updated_at: str

    @property
    def formatted_balance(self) -> str:
        return format_inr(self.balance_paise)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Account":
        return cls(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            account_number=str(row["account_number"]),
            balance_paise=int(row["balance_paise"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )


@dataclass(frozen=True)
class Transaction:
    """Represents a ledger entry for a deposit, withdrawal, or fund transfer."""

    id: int
    account_id: int
    transaction_type: str
    amount_paise: int
    balance_after_paise: int
    counterparty_account_number: Optional[str]
    description: str
    status: str
    created_at: str

    TYPE_LABELS = {
        "DEPOSIT": "Deposit",
        "WITHDRAWAL": "Withdrawal",
        "TRANSFER_OUT": "Transfer Sent",
        "TRANSFER_IN": "Transfer Received",
    }

    @property
    def reference_id(self) -> str:
        return f"TXN{self.id:06d}"

    @property
    def display_type(self) -> str:
        return self.TYPE_LABELS.get(self.transaction_type, self.transaction_type)

    @property
    def is_credit(self) -> bool:
        return self.transaction_type in ("DEPOSIT", "TRANSFER_IN")

    @property
    def formatted_amount(self) -> str:
        return format_inr(self.amount_paise)

    @property
    def formatted_balance_after(self) -> str:
        return format_inr(self.balance_after_paise)

    @property
    def formatted_date(self) -> str:
        return format_timestamp(self.created_at)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Transaction":
        return cls(
            id=int(row["id"]),
            account_id=int(row["account_id"]),
            transaction_type=str(row["transaction_type"]),
            amount_paise=int(row["amount_paise"]),
            balance_after_paise=int(row["balance_after_paise"]),
            counterparty_account_number=(
                str(row["counterparty_account_number"])
                if row["counterparty_account_number"] is not None
                else None
            ),
            description=str(row["description"]),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
        )


@dataclass(frozen=True)
class DashboardSummary:
    """Aggregated data shown on the authenticated user's dashboard."""

    user: User
    account: Account
    total_deposits_paise: int
    total_withdrawals_paise: int
    recent_transactions: list[Transaction]

    @property
    def formatted_total_deposits(self) -> str:
        return format_inr(self.total_deposits_paise)

    @property
    def formatted_total_withdrawals(self) -> str:
        return format_inr(self.total_withdrawals_paise)
