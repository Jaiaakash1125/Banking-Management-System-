# FinLedger — Banking Management System

> **Disclaimer:** FinLedger is an **educational banking simulation** built to demonstrate full-stack Python, Flask, and SQLite software engineering skills. It **does not process real money**, connect to real banks, or integrate with external payment gateways.

---

## Project Overview

FinLedger is a beginner-friendly, full-stack web application that simulates core personal banking operations. Users can register for an account, receive an automatically generated unique account number, sign in with session-based authentication, deposit and withdraw funds in INR (`₹`), transfer funds atomically to other registered accounts, and filter their transaction history.

All monetary values are converted with `decimal.Decimal` and stored as **integer paise** in SQLite (`1 INR = 100 paise`) to eliminate floating-point rounding bugs.

---

## Features

- **Customer Registration & Authentication**
  - Register with full name, email, and password.
  - Passwords hashed securely using `werkzeug.security.generate_password_hash` and verified with `check_password_hash`.
  - Automatic unique 12-character bank account number generation (`AC` + 10 random digits).
  - Session-based authentication with HTTP-only, `SameSite=Lax` cookies and secure POST logout.
- **Banking Dashboard**
  - Displays customer name, account number (with copy button), available balance in INR (`₹`), total deposits, total withdrawals, and the 5 most recent transactions.
- **Deposit Funds**
  - Validates positive amounts up to two decimal places, updates the account balance, and records a `DEPOSIT` ledger entry.
- **Withdraw Funds**
  - Verifies sufficient balance before debiting, rejects overdraft attempts cleanly, and logs a `WITHDRAWAL` entry.
- **Atomic Fund Transfers**
  - Validates recipient account existence, prevents self-transfers, verifies balance, and updates both sender (`TRANSFER_OUT`) and recipient (`TRANSFER_IN`) accounts inside a single SQLite `BEGIN IMMEDIATE` transaction.
- **Transaction History & Receipts**
  - Displays transaction reference ID (`TXN000001`), type, amount, balance after, timestamp, and status (`COMPLETED`) ordered newest-first.
  - Supports filtering by transaction type (`DEPOSIT`, `WITHDRAWAL`, `TRANSFER_OUT`, `TRANSFER_IN`).
  - Individual transaction receipt view (`/transactions/<id>`) with strict ownership checks.
- **Security & Validation**
  - Parameterized SQL queries across all database operations.
  - Session-bound CSRF token validation (`secrets` + `hmac.compare_digest`) on all state-changing `POST` requests.
  - Authorization checks preventing users from viewing other customers' accounts or transactions.

---

## Technology Stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3, Flask, Werkzeug |
| Database | SQLite 3 (via Python standard library `sqlite3`) |
| Templates | Jinja2, HTML5 |
| Frontend Styling & Scripting | CSS3, Vanilla JavaScript |
| Configuration | `python-dotenv` |
| Testing | Pytest |

---

## Python Concepts Applied

- **Object-Oriented Programming (OOP):** `DatabaseManager` (`database.py`), `BankingService` (`banking_service.py`), and `@dataclass` domain models (`User`, `Account`, `Transaction`, `DashboardSummary` in `models.py`).
- **Custom Exception Hierarchy:** `BankingError` base class with specific exceptions (`ValidationError`, `AuthenticationError`, `DuplicateEmailError`, `AccountNotFoundError`, `InsufficientFundsError`, `UnauthorizedAccessError`).
- **Context Managers:** `@contextmanager` methods in `DatabaseManager` for safe connection lifecycle and `BEGIN IMMEDIATE` / `COMMIT` / `ROLLBACK` transaction management.
- **Exact Monetary Arithmetic:** `decimal.Decimal` conversion from rupee inputs to integer paise plus Indian numbering system formatting (`₹1,23,456.78`).
- **Decorators & Closures:** `@login_required`, `@app.before_request`, `@app.context_processor`, and `@app.errorhandler` inside the Flask application factory `create_app()`.
- **Modules & Packages:** Clear separation of persistence, domain models, business logic, web routes, and `tests/` package.

---

## Project Architecture

```text
banking-management-system/
├── app.py                  # Flask application factory, routes, auth & CSRF middleware
├── banking_service.py      # Business logic, validation, and atomic banking operations
├── database.py             # SQLite connection factory, schema DDL, and transaction helper
├── models.py               # Domain dataclasses, custom exceptions, and INR/paise helpers
├── requirements.txt        # Pinned Python dependencies
├── .env.example            # Environment variable template
├── .gitignore              # Excludes venv, .env, *.db, instance/, and caches
├── README.md               # Project documentation
├── static/
│   ├── css/
│   │   └── style.css       # Responsive desktop and mobile fintech layout
│   └── js/
│       └── main.js         # Mobile drawer, alert dismissal, amount presets, copy button
├── templates/
│   ├── base.html           # Shared auth and authenticated sidebar layout
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── deposit.html
│   ├── withdraw.html
│   ├── transfer.html
│   ├── transactions.html
│   ├── transaction_detail.html
│   └── error.html
└── tests/
    ├── __init__.py
    ├── conftest.py         # Pytest fixtures and test client helpers
    ├── test_auth.py
    ├── test_banking_operations.py
    └── test_routes_and_security.py
```

---

## Database Structure

Foreign key enforcement (`PRAGMA foreign_keys = ON`) is enabled on every connection.

1. **`users`**
   - `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - `full_name` (`TEXT NOT NULL`)
   - `email` (`TEXT NOT NULL UNIQUE`)
   - `password_hash` (`TEXT NOT NULL`)
   - `created_at` (`TEXT NOT NULL`)
2. **`accounts`**
   - `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - `user_id` (`INTEGER NOT NULL UNIQUE`, FK -> `users.id`)
   - `account_number` (`TEXT NOT NULL UNIQUE`)
   - `balance_paise` (`INTEGER NOT NULL DEFAULT 0 CHECK (balance_paise >= 0)`)
   - `created_at` (`TEXT NOT NULL`)
   - `updated_at` (`TEXT NOT NULL`)
3. **`transactions`**
   - `id` (`INTEGER PRIMARY KEY AUTOINCREMENT`)
   - `account_id` (`INTEGER NOT NULL`, FK -> `accounts.id`)
   - `transaction_type` (`TEXT NOT NULL` in `'DEPOSIT'`, `'WITHDRAWAL'`, `'TRANSFER_OUT'`, `'TRANSFER_IN'`)
   - `amount_paise` (`INTEGER NOT NULL CHECK (amount_paise > 0)`)
   - `balance_after_paise` (`INTEGER NOT NULL CHECK (balance_after_paise >= 0)`)
   - `counterparty_account_number` (`TEXT`, nullable)
   - `description` (`TEXT NOT NULL`)
   - `status` (`TEXT NOT NULL DEFAULT 'COMPLETED'`)
   - `created_at` (`TEXT NOT NULL`)

---

## Installation Instructions (Windows PowerShell)

1. **Navigate to the project directory:**
   ```powershell
   cd banking-management-system
   ```

2. **Create and activate a virtual environment:**
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   *(If PowerShell blocks script execution for the current session, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first, or invoke `.\venv\Scripts\python.exe` directly.)*

3. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Open `.env` and set a strong `FLASK_SECRET_KEY`.

5. **Run the application:**
   ```powershell
   python app.py
   ```
   Open your browser at `http://127.0.0.1:5000`. The SQLite database (`instance/banking.db`) is created automatically on startup and persists across restarts.

---

## Testing Instructions

Run the complete Pytest suite in Windows PowerShell:

```powershell
.\venv\Scripts\python.exe -m pytest -v
```

The test suite verifies:
- User registration, login, and secure session logout
- Duplicate email prevention
- Successful deposits and withdrawals
- Insufficient balance protection on withdrawals and transfers
- Invalid, zero, negative, and >2 decimal place amounts
- Atomic fund transfers and invalid/self-transfer rejection
- Transaction history ordering (newest first) and type filtering
- Data persistence across application restarts
- Unauthorized account/transaction access (`302` redirects and `403 Forbidden`) and CSRF token validation

---

## Application Usage

1. Visit `/register` to create your customer profile and receive a unique `AC...` account number.
2. Sign in at `/login` to open your dashboard.
3. Use **Deposit Funds** to credit INR to your account.
4. Register a second customer (in another browser/incognito window) to test **Fund Transfer** between two `AC...` account numbers.
5. Check **Transaction History** to filter by transaction type or click any `TXN...` ID to inspect its receipt.

---

## Limitations

- **Educational Simulation Only:** Does not process real INR, connect to UPI/NEFT/RTGS rails, or verify KYC documents.
- **Single Account per User:** Each registered user receives one primary simulated savings account.
- **Local SQLite Concurrency:** SQLite with `BEGIN IMMEDIATE` works well for local development and single-server demos, but high-concurrency production banking systems require a client-server RDBMS (such as PostgreSQL) with distributed locking and audit trails.
- **No Email/OTP Recovery:** Password reset and two-factor authentication via email/SMS are omitted to keep the project self-contained without external APIs.
