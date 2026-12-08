# Shared helpers and fixtures for the Ledger API tests.
#
# Run the Ledger server first (npm run dev), then run: pytest -v
# Environment variables (all optional):
#   LEDGER_BASE_URL   default http://localhost:3000
#   SYSTEM_EMAIL and SYSTEM_PASSWORD: login of a user that has systemUser=true
#   AND at least one account (needed to fund accounts).
#   Tests that need funds are skipped if these are not set.
import os
import uuid

import pytest
import requests

BASE_URL = os.getenv("LEDGER_BASE_URL", "http://localhost:3000").rstrip("/")
# The transfer endpoint currently has a 15 s sleep inside it, so allow a long timeout.
TIMEOUT = 60


def url(path: str) -> str:
    return f"{BASE_URL}{path}"


def auth(token: str) -> dict:
    # Bearer header only. We use plain requests (no Session) so cookies are never reused.
    return {"Authorization": f"Bearer {token}"}


def register_user(prefix: str = "user") -> dict:
    email = f"{prefix}_{uuid.uuid4().hex[:10]}@example.com"
    password = "Test@1234"
    resp = requests.post(
        url("/api/auth/register"),
        json={"email": email, "password": password, "name": prefix.title()},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 201, f"register failed: {resp.status_code} {resp.text}"
    body = resp.json()
    return {"email": email, "password": password, "token": body["token"], "id": body["user"]["_id"]}


def create_account(token: str) -> str:
    resp = requests.post(url("/api/accounts/"), headers=auth(token), timeout=TIMEOUT)
    assert resp.status_code == 201, f"create account failed: {resp.status_code} {resp.text}"
    return resp.json()["account"]["_id"]


def get_balance(token: str, account_id: str) -> float:
    resp = requests.get(url(f"/api/accounts/balance/{account_id}"), headers=auth(token), timeout=TIMEOUT)
    assert resp.status_code == 200, f"balance failed: {resp.status_code} {resp.text}"
    return resp.json()["balance"]


@pytest.fixture()
def user_a():
    return register_user("alice")


@pytest.fixture()
def user_b():
    return register_user("bob")


@pytest.fixture()
def account_a(user_a):
    return create_account(user_a["token"])


@pytest.fixture()
def account_b(user_b):
    return create_account(user_b["token"])


@pytest.fixture(scope="session")
def system_token():
    email = os.getenv("SYSTEM_EMAIL")
    password = os.getenv("SYSTEM_PASSWORD")
    if not email or not password:
        pytest.skip("Set SYSTEM_EMAIL and SYSTEM_PASSWORD (a systemUser with an account) to run funded tests")
    resp = requests.post(url("/api/auth/login"), json={"email": email, "password": password}, timeout=TIMEOUT)
    assert resp.status_code == 200, f"system login failed: {resp.status_code} {resp.text}"
    return resp.json()["token"]


def fund_account(system_token: str, account_id: str, amount: int = 1000) -> None:
    resp = requests.post(
        url("/api/transactions/system/initial-funds"),
        headers=auth(system_token),
        json={"toAccount": account_id, "amount": amount, "idempotencyKey": f"fund-{uuid.uuid4()}"},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 201, f"funding failed: {resp.status_code} {resp.text}"