"""Flask web application entry point, routes, session auth, and CSRF protection."""

from __future__ import annotations

import hmac
import os
import secrets
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from banking_service import BankingService
from database import DatabaseManager
from models import (
    AccountNotFoundError,
    AuthenticationError,
    BankingError,
    DuplicateEmailError,
    InsufficientFundsError,
    UnauthorizedAccessError,
    ValidationError,
)


BASE_DIR = Path(__file__).resolve().parent


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Application factory for creating and configuring the Flask app."""
    load_dotenv(BASE_DIR / ".env")

    app = Flask(__name__, instance_relative_config=True)

    default_db_path = os.environ.get("DATABASE_PATH", str(BASE_DIR / "instance" / "banking.db"))
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32),
        DATABASE_PATH=default_db_path,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        CSRF_ENABLED=True,
    )

    if test_config:
        app.config.update(test_config)

    db_manager = DatabaseManager(app.config["DATABASE_PATH"])
    db_manager.init_db()
    service = BankingService(db_manager)

    app.extensions["db_manager"] = db_manager
    app.extensions["banking_service"] = service

    def get_service() -> BankingService:
        return app.extensions["banking_service"]

    def get_csrf_token() -> str:
        token = session.get("_csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    @app.context_processor
    def inject_template_globals() -> dict[str, Any]:
        return {
            "csrf_token": get_csrf_token,
            "current_user_name": session.get("user_name"),
            "current_account_number": session.get("account_number"),
        }

    @app.before_request
    def validate_csrf() -> None:
        if not app.config.get("CSRF_ENABLED", True):
            return
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            session_token = session.get("_csrf_token")
            submitted_token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not session_token or not submitted_token:
                abort(403, description="Missing CSRF token.")
            if not hmac.compare_digest(str(session_token), str(submitted_token)):
                abort(403, description="Invalid CSRF token.")

    def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
        @wraps(view)
        def wrapped_view(*args: Any, **kwargs: Any) -> Any:
            user_id = session.get("user_id")
            if user_id is None:
                flash("Please sign in to access your banking dashboard.", "error")
                return redirect(url_for("login"))
            try:
                get_service().get_user_by_id(int(user_id))
            except AccountNotFoundError:
                session.clear()
                flash("Your session has expired. Please sign in again.", "error")
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped_view

    @app.route("/")
    def index() -> Any:
        if session.get("user_id") is not None:
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    @app.route("/register", methods=["GET", "POST"])
    def register() -> Any:
        if session.get("user_id") is not None:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            full_name = request.form.get("full_name", "")
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            confirm_password = request.form.get("confirm_password", "")

            if password != confirm_password:
                flash("Passwords do not match.", "error")
                return (
                    render_template(
                        "register.html",
                        form_data={"full_name": full_name, "email": email},
                    ),
                    400,
                )

            try:
                _, account = get_service().register_user(full_name, email, password)
            except (ValidationError, DuplicateEmailError) as exc:
                flash(str(exc), "error")
                return (
                    render_template(
                        "register.html",
                        form_data={"full_name": full_name, "email": email},
                    ),
                    400,
                )

            flash(
                f"Account created successfully! Your new account number is {account.account_number}. Please sign in.",
                "success",
            )
            return redirect(url_for("login"))

        return render_template("register.html", form_data={})

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if session.get("user_id") is not None:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            email = request.form.get("email", "")
            password = request.form.get("password", "")

            try:
                user = get_service().authenticate_user(email, password)
                account = get_service().get_account_by_user_id(user.id)
            except (AuthenticationError, AccountNotFoundError) as exc:
                flash(str(exc), "error")
                return render_template("login.html", form_email=email), 401

            session.clear()
            session["user_id"] = user.id
            session["user_name"] = user.full_name
            session["account_number"] = account.account_number
            session["_csrf_token"] = secrets.token_urlsafe(32)

            flash(f"Welcome back, {user.full_name}!", "success")
            return redirect(url_for("dashboard"))

        return render_template("login.html", form_email="")

    @app.route("/logout", methods=["POST"])
    def logout() -> Any:
        session.clear()
        flash("You have been securely logged out.", "success")
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard() -> Any:
        user_id = int(session["user_id"])
        summary = get_service().get_dashboard_summary(user_id, recent_limit=5)
        return render_template("dashboard.html", summary=summary)

    @app.route("/deposit", methods=["GET", "POST"])
    @login_required
    def deposit() -> Any:
        user_id = int(session["user_id"])
        account = get_service().get_account_by_user_id(user_id)

        if request.method == "POST":
            amount = request.form.get("amount", "")
            description = request.form.get("description", "")
            try:
                tx = get_service().deposit(user_id, amount, description)
            except BankingError as exc:
                flash(str(exc), "error")
                return (
                    render_template(
                        "deposit.html",
                        account=account,
                        form_data={"amount": amount, "description": description},
                    ),
                    400,
                )

            flash(
                f"Deposited {tx.formatted_amount} successfully. Updated balance: {tx.formatted_balance_after}.",
                "success",
            )
            return redirect(url_for("dashboard"))

        return render_template("deposit.html", account=account, form_data={})

    @app.route("/withdraw", methods=["GET", "POST"])
    @login_required
    def withdraw() -> Any:
        user_id = int(session["user_id"])
        account = get_service().get_account_by_user_id(user_id)

        if request.method == "POST":
            amount = request.form.get("amount", "")
            description = request.form.get("description", "")
            try:
                tx = get_service().withdraw(user_id, amount, description)
            except (ValidationError, InsufficientFundsError, BankingError) as exc:
                flash(str(exc), "error")
                return (
                    render_template(
                        "withdraw.html",
                        account=account,
                        form_data={"amount": amount, "description": description},
                    ),
                    400,
                )

            flash(
                f"Withdrew {tx.formatted_amount} successfully. Remaining balance: {tx.formatted_balance_after}.",
                "success",
            )
            return redirect(url_for("dashboard"))

        return render_template("withdraw.html", account=account, form_data={})

    @app.route("/transfer", methods=["GET", "POST"])
    @login_required
    def transfer() -> Any:
        user_id = int(session["user_id"])
        account = get_service().get_account_by_user_id(user_id)

        if request.method == "POST":
            recipient_account = request.form.get("recipient_account_number", "")
            amount = request.form.get("amount", "")
            description = request.form.get("description", "")
            try:
                out_tx, _ = get_service().transfer(user_id, recipient_account, amount, description)
            except (
                ValidationError,
                AccountNotFoundError,
                InsufficientFundsError,
                BankingError,
            ) as exc:
                flash(str(exc), "error")
                return (
                    render_template(
                        "transfer.html",
                        account=account,
                        form_data={
                            "recipient_account_number": recipient_account,
                            "amount": amount,
                            "description": description,
                        },
                    ),
                    400,
                )

            flash(
                f"Transferred {out_tx.formatted_amount} to {out_tx.counterparty_account_number}. "
                f"Remaining balance: {out_tx.formatted_balance_after}.",
                "success",
            )
            return redirect(url_for("dashboard"))

        return render_template("transfer.html", account=account, form_data={})

    @app.route("/transactions")
    @login_required
    def transactions() -> Any:
        user_id = int(session["user_id"])
        account = get_service().get_account_by_user_id(user_id)
        selected_type = request.args.get("type", "ALL").strip().upper() or "ALL"

        try:
            tx_list = get_service().get_transactions(user_id, transaction_type=selected_type)
        except ValidationError as exc:
            flash(str(exc), "error")
            selected_type = "ALL"
            tx_list = get_service().get_transactions(user_id)

        return render_template(
            "transactions.html",
            account=account,
            transactions=tx_list,
            selected_type=selected_type,
        )

    @app.route("/transactions/<int:transaction_id>")
    @login_required
    def transaction_detail(transaction_id: int) -> Any:
        user_id = int(session["user_id"])
        try:
            tx = get_service().get_transaction_by_id(user_id, transaction_id)
        except UnauthorizedAccessError as exc:
            abort(403, description=str(exc))
        except AccountNotFoundError as exc:
            abort(404, description=str(exc))

        account = get_service().get_account_by_user_id(user_id)
        return render_template("transaction_detail.html", transaction=tx, account=account)

    @app.route("/accounts/<int:account_id>")
    @login_required
    def account_detail(account_id: int) -> Any:
        user_id = int(session["user_id"])
        try:
            get_service().get_account_for_user(user_id, account_id)
        except UnauthorizedAccessError as exc:
            abort(403, description=str(exc))
        except AccountNotFoundError as exc:
            abort(404, description=str(exc))
        return redirect(url_for("dashboard"))

    @app.errorhandler(403)
    def forbidden(error: Any) -> Any:
        return (
            render_template(
                "error.html",
                status_code=403,
                title="Access Denied",
                message=getattr(error, "description", "You do not have permission to access this resource."),
            ),
            403,
        )

    @app.errorhandler(404)
    def not_found(error: Any) -> Any:
        return (
            render_template(
                "error.html",
                status_code=404,
                title="Page Not Found",
                message=getattr(error, "description", "The requested page or record could not be found."),
            ),
            404,
        )

    @app.errorhandler(500)
    def server_error(error: Any) -> Any:
        return (
            render_template(
                "error.html",
                status_code=500,
                title="Internal Server Error",
                message="An unexpected error occurred. Please try again.",
            ),
            500,
        )

    return app


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "False").lower() == "true"
    app.run(host=host, port=port, debug=debug)
