"""Core banking business logic, validation, and transaction workflows."""

from __future__ import annotations

import re
import secrets
import sqlite3
from typing import Optional

from werkzeug.security import check_password_hash, generate_password_hash

from database import DatabaseManager
from models import (
    Account,
    AccountNotFoundError,
    AuthenticationError,
    DashboardSummary,
    DuplicateEmailError,
    InsufficientFundsError,
    Transaction,
    UnauthorizedAccessError,
    User,
    ValidationError,
    rupees_to_paise,
)


EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
VALID_TRANSACTION_TYPES = {"DEPOSIT", "WITHDRAWAL", "TRANSFER_OUT", "TRANSFER_IN"}


class BankingService:
    """Encapsulates all banking operations with strict validation and atomic SQLite writes."""

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager

    @staticmethod
    def _validate_full_name(full_name: str) -> str:
        cleaned = " ".join((full_name or "").strip().split())
        if len(cleaned) < 2 or len(cleaned) > 100:
            raise ValidationError("Full name must be between 2 and 100 characters.")
        return cleaned

    @staticmethod
    def _validate_email(email: str) -> str:
        cleaned = (email or "").strip().lower()
        if not cleaned or len(cleaned) > 254 or not EMAIL_REGEX.match(cleaned):
            raise ValidationError("Please enter a valid email address.")
        return cleaned

    @staticmethod
    def _validate_password(password: str) -> str:
        if not password or len(password) < 8:
            raise ValidationError("Password must be at least 8 characters long.")
        has_letter = any(ch.isalpha() for ch in password)
        has_digit = any(ch.isdigit() for ch in password)
        if not (has_letter and has_digit):
            raise ValidationError("Password must contain at least one letter and one number.")
        return password

    @staticmethod
    def _clean_description(description: str, default_text: str) -> str:
        cleaned = " ".join((description or "").strip().split())
        if not cleaned:
            return default_text
        if len(cleaned) > 200:
            raise ValidationError("Description cannot exceed 200 characters.")
        return cleaned

    @staticmethod
    def _generate_unique_account_number(conn: sqlite3.Connection) -> str:
        """Generate a unique 12-character bank account number (AC + 10 digits)."""
        for _ in range(25):
            digits = "".join(str(secrets.randbelow(10)) for _ in range(10))
            candidate = f"AC{digits}"
            existing = conn.execute(
                "SELECT 1 FROM accounts WHERE account_number = ?;",
                (candidate,),
            ).fetchone()
            if existing is None:
                return candidate
        raise RuntimeError("Unable to generate a unique account number. Please try again.")

    def register_user(self, full_name: str, email: str, password: str) -> tuple[User, Account]:
        """Register a new customer and automatically open a zero-balance bank account."""
        clean_name = self._validate_full_name(full_name)
        clean_email = self._validate_email(email)
        valid_password = self._validate_password(password)
        password_hash = generate_password_hash(valid_password)

        with self.db.transaction() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?;",
                (clean_email,),
            ).fetchone()
            if existing is not None:
                raise DuplicateEmailError("An account with this email already exists.")

            try:
                user_cursor = conn.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash)
                    VALUES (?, ?, ?);
                    """,
                    (clean_name, clean_email, password_hash),
                )
            except sqlite3.IntegrityError as exc:
                raise DuplicateEmailError("An account with this email already exists.") from exc

            user_id = int(user_cursor.lastrowid)
            account_number = self._generate_unique_account_number(conn)

            account_cursor = conn.execute(
                """
                INSERT INTO accounts (user_id, account_number, balance_paise)
                VALUES (?, ?, 0);
                """,
                (user_id, account_number),
            )
            account_id = int(account_cursor.lastrowid)

            user_row = conn.execute(
                "SELECT * FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
            account_row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?;",
                (account_id,),
            ).fetchone()

        return User.from_row(user_row), Account.from_row(account_row)

    def authenticate_user(self, email: str, password: str) -> User:
        """Verify email and password and return the matching User."""
        clean_email = (email or "").strip().lower()
        if not clean_email or not password:
            raise AuthenticationError("Email and password are required.")

        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?;",
                (clean_email,),
            ).fetchone()

        if row is None:
            raise AuthenticationError("Invalid email or password.")

        user = User.from_row(row)
        if not check_password_hash(user.password_hash, password):
            raise AuthenticationError("Invalid email or password.")

        return user

    def get_user_by_id(self, user_id: int) -> User:
        """Fetch a user record by primary key."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
        if row is None:
            raise AccountNotFoundError("User account not found.")
        return User.from_row(row)

    def get_account_by_user_id(self, user_id: int) -> Account:
        """Fetch the bank account owned by the specified user."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?;",
                (user_id,),
            ).fetchone()
        if row is None:
            raise AccountNotFoundError("Bank account not found.")
        return Account.from_row(row)

    def get_account_for_user(self, user_id: int, account_id: int) -> Account:
        """Fetch a specific account ID only if it belongs to the given user."""
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM accounts WHERE id = ?;",
                (account_id,),
            ).fetchone()
        if row is None:
            raise AccountNotFoundError("Bank account not found.")
        account = Account.from_row(row)
        if account.user_id != user_id:
            raise UnauthorizedAccessError("You are not authorized to access this account.")
        return account

    def get_dashboard_summary(self, user_id: int, recent_limit: int = 5) -> DashboardSummary:
        """Load customer profile, account balance, totals, and recent transactions."""
        with self.db.connection() as conn:
            user_row = conn.execute(
                "SELECT * FROM users WHERE id = ?;",
                (user_id,),
            ).fetchone()
            if user_row is None:
                raise AccountNotFoundError("User account not found.")

            account_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?;",
                (user_id,),
            ).fetchone()
            if account_row is None:
                raise AccountNotFoundError("Bank account not found.")

            account = Account.from_row(account_row)

            totals_row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN transaction_type = 'DEPOSIT' THEN amount_paise ELSE 0 END), 0) AS total_deposits,
                    COALESCE(SUM(CASE WHEN transaction_type = 'WITHDRAWAL' THEN amount_paise ELSE 0 END), 0) AS total_withdrawals
                FROM transactions
                WHERE account_id = ? AND status = 'COMPLETED';
                """,
                (account.id,),
            ).fetchone()

            recent_rows = conn.execute(
                """
                SELECT *
                FROM transactions
                WHERE account_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?;
                """,
                (account.id, recent_limit),
            ).fetchall()

        return DashboardSummary(
            user=User.from_row(user_row),
            account=account,
            total_deposits_paise=int(totals_row["total_deposits"]),
            total_withdrawals_paise=int(totals_row["total_withdrawals"]),
            recent_transactions=[Transaction.from_row(row) for row in recent_rows],
        )

    def deposit(
        self,
        user_id: int,
        raw_amount: str | int | float,
        description: str = "",
    ) -> Transaction:
        """Credit a positive rupee amount to the user's account and log a DEPOSIT transaction."""
        amount_paise = rupees_to_paise(raw_amount)
        clean_desc = self._clean_description(description, "Cash Deposit")

        with self.db.transaction() as conn:
            account_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?;",
                (user_id,),
            ).fetchone()
            if account_row is None:
                raise AccountNotFoundError("Bank account not found.")

            account = Account.from_row(account_row)
            new_balance = account.balance_paise + amount_paise

            conn.execute(
                """
                UPDATE accounts
                SET balance_paise = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE id = ?;
                """,
                (new_balance, account.id),
            )

            tx_cursor = conn.execute(
                """
                INSERT INTO transactions (
                    account_id,
                    transaction_type,
                    amount_paise,
                    balance_after_paise,
                    counterparty_account_number,
                    description,
                    status
                )
                VALUES (?, 'DEPOSIT', ?, ?, NULL, ?, 'COMPLETED');
                """,
                (account.id, amount_paise, new_balance, clean_desc),
            )
            tx_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(tx_cursor.lastrowid),),
            ).fetchone()

        return Transaction.from_row(tx_row)

    def withdraw(
        self,
        user_id: int,
        raw_amount: str | int | float,
        description: str = "",
    ) -> Transaction:
        """Debit a positive rupee amount from the user's account if sufficient funds exist."""
        amount_paise = rupees_to_paise(raw_amount)
        clean_desc = self._clean_description(description, "Cash Withdrawal")

        with self.db.transaction() as conn:
            account_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?;",
                (user_id,),
            ).fetchone()
            if account_row is None:
                raise AccountNotFoundError("Bank account not found.")

            account = Account.from_row(account_row)
            if account.balance_paise < amount_paise:
                raise InsufficientFundsError(
                    f"Insufficient balance. Available balance is {account.formatted_balance}."
                )

            new_balance = account.balance_paise - amount_paise

            conn.execute(
                """
                UPDATE accounts
                SET balance_paise = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE id = ?;
                """,
                (new_balance, account.id),
            )

            tx_cursor = conn.execute(
                """
                INSERT INTO transactions (
                    account_id,
                    transaction_type,
                    amount_paise,
                    balance_after_paise,
                    counterparty_account_number,
                    description,
                    status
                )
                VALUES (?, 'WITHDRAWAL', ?, ?, NULL, ?, 'COMPLETED');
                """,
                (account.id, amount_paise, new_balance, clean_desc),
            )
            tx_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(tx_cursor.lastrowid),),
            ).fetchone()

        return Transaction.from_row(tx_row)

    def transfer(
        self,
        sender_user_id: int,
        recipient_account_number: str,
        raw_amount: str | int | float,
        description: str = "",
    ) -> tuple[Transaction, Transaction]:
        """Atomically transfer funds from the sender's account to a recipient account."""
        normalized_recipient = (recipient_account_number or "").strip().upper()
        if not normalized_recipient:
            raise ValidationError("Recipient account number is required.")

        amount_paise = rupees_to_paise(raw_amount)
        clean_desc = self._clean_description(description, "Fund Transfer")

        with self.db.transaction() as conn:
            sender_row = conn.execute(
                "SELECT * FROM accounts WHERE user_id = ?;",
                (sender_user_id,),
            ).fetchone()
            if sender_row is None:
                raise AccountNotFoundError("Sender bank account not found.")
            sender_account = Account.from_row(sender_row)

            if sender_account.account_number == normalized_recipient:
                raise ValidationError("You cannot transfer funds to your own account.")

            recipient_row = conn.execute(
                "SELECT * FROM accounts WHERE account_number = ?;",
                (normalized_recipient,),
            ).fetchone()
            if recipient_row is None:
                raise AccountNotFoundError(
                    f"Recipient account '{normalized_recipient}' does not exist."
                )
            recipient_account = Account.from_row(recipient_row)

            if sender_account.balance_paise < amount_paise:
                raise InsufficientFundsError(
                    f"Insufficient balance. Available balance is {sender_account.formatted_balance}."
                )

            sender_new_balance = sender_account.balance_paise - amount_paise
            recipient_new_balance = recipient_account.balance_paise + amount_paise

            conn.execute(
                """
                UPDATE accounts
                SET balance_paise = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE id = ?;
                """,
                (sender_new_balance, sender_account.id),
            )
            conn.execute(
                """
                UPDATE accounts
                SET balance_paise = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')
                WHERE id = ?;
                """,
                (recipient_new_balance, recipient_account.id),
            )

            out_cursor = conn.execute(
                """
                INSERT INTO transactions (
                    account_id,
                    transaction_type,
                    amount_paise,
                    balance_after_paise,
                    counterparty_account_number,
                    description,
                    status
                )
                VALUES (?, 'TRANSFER_OUT', ?, ?, ?, ?, 'COMPLETED');
                """,
                (
                    sender_account.id,
                    amount_paise,
                    sender_new_balance,
                    recipient_account.account_number,
                    clean_desc,
                ),
            )

            in_cursor = conn.execute(
                """
                INSERT INTO transactions (
                    account_id,
                    transaction_type,
                    amount_paise,
                    balance_after_paise,
                    counterparty_account_number,
                    description,
                    status
                )
                VALUES (?, 'TRANSFER_IN', ?, ?, ?, ?, 'COMPLETED');
                """,
                (
                    recipient_account.id,
                    amount_paise,
                    recipient_new_balance,
                    sender_account.account_number,
                    clean_desc,
                ),
            )

            out_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(out_cursor.lastrowid),),
            ).fetchone()
            in_row = conn.execute(
                "SELECT * FROM transactions WHERE id = ?;",
                (int(in_cursor.lastrowid),),
            ).fetchone()

        return Transaction.from_row(out_row), Transaction.from_row(in_row)

    def get_transactions(
        self,
        user_id: int,
        transaction_type: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[Transaction]:
        """Return the user's transactions ordered newest-first, optionally filtered by type."""
        account = self.get_account_by_user_id(user_id)

        filter_type = (transaction_type or "").strip().upper()
        if filter_type in ("", "ALL"):
            filter_type = ""
        elif filter_type not in VALID_TRANSACTION_TYPES:
            raise ValidationError("Invalid transaction type filter.")

        query = "SELECT * FROM transactions WHERE account_id = ?"
        params: list[object] = [account.id]

        if filter_type:
            query += " AND transaction_type = ?"
            params.append(filter_type)

        query += " ORDER BY created_at DESC, id DESC"
        if limit is not None:
            query += " LIMIT ?"
            params.append(limit)
        query += ";"

        with self.db.connection() as conn:
            rows = conn.execute(query, tuple(params)).fetchall()

        return [Transaction.from_row(row) for row in rows]

    def get_transaction_by_id(self, user_id: int, transaction_id: int) -> Transaction:
        """Fetch a single transaction by ID while enforcing account ownership."""
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT t.*, a.user_id AS owner_user_id
                FROM transactions t
                JOIN accounts a ON t.account_id = a.id
                WHERE t.id = ?;
                """,
                (transaction_id,),
            ).fetchone()

        if row is None:
            raise AccountNotFoundError("Transaction not found.")

        if int(row["owner_user_id"]) != user_id:
            raise UnauthorizedAccessError("You are not authorized to view this transaction.")

        return Transaction.from_row(row)
