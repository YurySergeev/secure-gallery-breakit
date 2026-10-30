"""Command-line tools.

    docker compose exec web flask create-admin

Creates an admin account. The password is typed at a hidden prompt, so it never sits in .env,
in shell history or in Git, and there is no default account (SR-13).
"""
import click
import psycopg
from flask.cli import with_appcontext

from . import db
from .security import hash_password
from .validation import PASSWORD_MAX, PASSWORD_MIN, ValidationError, check_new_password, parse_username


def check_username(username: str) -> str:
    try:
        return parse_username(username)
    except ValidationError:
        raise click.BadParameter("use 3 to 32 letters, digits, '.', '_' or '-'", param_hint="username") from None


def check_password(password: str) -> str:
    try:
        return check_new_password(password)
    except ValidationError:
        raise click.BadParameter(f"must be {PASSWORD_MIN} to {PASSWORD_MAX} characters", param_hint="password") from None


@click.command("create-admin")
@click.option("--username", prompt="Admin username", help="3-32 characters: letters, digits, . _ -")
@with_appcontext
def create_admin(username: str) -> None:
    """Create an admin account. Prompts for the password."""
    username = check_username(username.strip())
    password = check_password(click.prompt("Password", hide_input=True, confirmation_prompt=True))
    password_hash = hash_password(password)

    try:
        with db.transaction():
            row = db.fetch_one(
                "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s) RETURNING id",
                (username, password_hash, "admin"),
            )
            db.execute(
                "INSERT INTO audit_logs (user_id, action, target, outcome) VALUES (%s, %s, %s, %s)",
                (row["id"], "create_admin", username, "success"),
            )
    except psycopg.errors.UniqueViolation:
        raise click.ClickException(f"The username '{username}' is already taken.")
    except psycopg.OperationalError:
        raise click.ClickException("Can't reach the database. Is 'docker compose up' running?")

    click.echo(f"Admin '{username}' created.")


def init_app(app) -> None:
    app.cli.add_command(create_admin)
