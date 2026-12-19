import re
import sqlite3
from datetime import date

import pytest
from werkzeug.security import check_password_hash

from database import db


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    db.init_db()
    return db


def test_get_db_row_factory_and_fk(tmp_db):
    conn = tmp_db.get_db()
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        row = conn.execute("SELECT 1 AS one").fetchone()
        assert row["one"] == 1
    finally:
        conn.close()


def test_init_db_idempotent(tmp_db):
    tmp_db.init_db()
    tmp_db.init_db()
    conn = tmp_db.get_db()
    try:
        names = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
    finally:
        conn.close()
    assert {"users", "expenses"} <= names


def test_schema_columns(tmp_db):
    conn = tmp_db.get_db()
    try:
        users = {r["name"]: r for r in conn.execute("PRAGMA table_info(users)")}
        expenses = {r["name"]: r for r in conn.execute("PRAGMA table_info(expenses)")}
    finally:
        conn.close()
    assert set(users) == {"id", "name", "email", "password_hash", "created_at"}
    assert set(expenses) == {
        "id", "user_id", "amount", "category", "date", "description", "created_at",
    }
    for col in ("name", "email", "password_hash"):
        assert users[col]["notnull"] == 1
    for col in ("user_id", "amount", "category", "date"):
        assert expenses[col]["notnull"] == 1
    assert expenses["description"]["notnull"] == 0
    assert expenses["amount"]["type"] == "REAL"


def test_seed_creates_demo_user(tmp_db):
    tmp_db.seed_db()
    conn = tmp_db.get_db()
    try:
        user = conn.execute("SELECT * FROM users").fetchone()
    finally:
        conn.close()
    assert user["name"] == "Demo User"
    assert user["email"] == "demo@spendly.com"
    assert user["password_hash"] != "demo123"
    assert check_password_hash(user["password_hash"], "demo123")


def test_seed_expenses(tmp_db):
    tmp_db.seed_db()
    conn = tmp_db.get_db()
    try:
        rows = conn.execute("SELECT * FROM expenses").fetchall()
    finally:
        conn.close()
    assert len(rows) == 8
    assert {r["category"] for r in rows} == set(tmp_db.CATEGORIES)
    today = date.today()
    for r in rows:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"])
        assert r["date"].startswith(f"{today.year:04d}-{today.month:02d}-")
        assert isinstance(r["amount"], float)


def test_seed_idempotent(tmp_db):
    tmp_db.seed_db()
    tmp_db.seed_db()
    conn = tmp_db.get_db()
    try:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0] == 8
    finally:
        conn.close()


def test_unique_email(tmp_db):
    tmp_db.seed_db()
    conn = tmp_db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                ("Other", "demo@spendly.com", "x"),
            )
    finally:
        conn.close()


def test_fk_enforced(tmp_db):
    conn = tmp_db.get_db()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO expenses (user_id, amount, category, date) "
                "VALUES (?, ?, ?, ?)",
                (9999, 10.0, "Food", "2026-01-01"),
            )
    finally:
        conn.close()


def test_app_starts(tmp_db):
    import app as app_module

    client = app_module.app.test_client()
    assert client.get("/").status_code == 200
