"""API tests for the Ledger-Based Backend Payment System (REST, JWT, idempotency, ledger)."""
import uuid

import pytest
import requests

from conftest import TIMEOUT, auth, create_account, fund_account, get_balance, register_user, url

# --------------------------------------------------------------------------- health


def test_service_is_up():
    resp = requests.get(url("/"), timeout=TIMEOUT)
    assert resp.status_code == 200
    assert "Ledger Service" in resp.text


# --------------------------------------------------------------------------- auth


def test_register_returns_201_token_and_no_password():
    user = register_user("reg")
    resp = requests.post(
        url("/api/auth/login"),
        json={"email": user["email"], "password": user["password"]},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token"]
    assert "password" not in body["user"]


def test_register_duplicate_email_returns_422():
    user = register_user("dup")
    resp = requests.post(
        url("/api/auth/register"),
        json={"email": user["email"], "password": "Test@1234", "name": "Dup"},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 422


def test_login_wrong_password_returns_401():
    user = register_user("wrongpw")
    resp = requests.post(
        url("/api/auth/login"),
        json={"email": user["email"], "password": "not-the-password"},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 401


def test_protected_route_without_token_returns_401():
    resp = requests.get(url("/api/accounts/"), timeout=TIMEOUT)
    assert resp.status_code == 401


def test_protected_route_with_invalid_token_returns_401():
    resp = requests.get(url("/api/accounts/"), headers=auth("this.is.not.a.jwt"), timeout=TIMEOUT)
    assert resp.status_code == 401


def test_logout_blacklists_token(user_a):
    before = requests.get(url("/api/accounts/"), headers=auth(user_a["token"]), timeout=TIMEOUT)
    assert before.status_code == 200

    logout = requests.post(url("/api/auth/logout"), headers=auth(user_a["token"]), timeout=TIMEOUT)
    assert logout.status_code == 200

    after = requests.get(url("/api/accounts/"), headers=auth(user_a["token"]), timeout=TIMEOUT)
    assert after.status_code == 401


# --------------------------------------------------------------------------- accounts


def test_create_account_defaults(user_a):
    resp = requests.post(url("/api/accounts/"), headers=auth(user_a["token"]), timeout=TIMEOUT)
    assert resp.status_code == 201
    account = resp.json()["account"]
    assert account["status"] == "ACTIVE"
    assert account["currency"] == "INR"


def test_new_account_balance_is_zero(user_a, account_a):
    assert get_balance(user_a["token"], account_a) == 0


def test_cannot_read_balance_of_someone_elses_account(user_b, account_a):
    resp = requests.get(url(f"/api/accounts/balance/{account_a}"), headers=auth(user_b["token"]), timeout=TIMEOUT)
    assert resp.status_code == 404


# --------------------------------------------------------------------------- transactions: validation


def test_transaction_missing_fields_returns_400(user_a):
    resp = requests.post(
        url("/api/transactions/"),
        headers=auth(user_a["token"]),
        json={"amount": 10},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 400


def test_transaction_with_unknown_account_returns_400(user_a, account_a):
    resp = requests.post(
        url("/api/transactions/"),
        headers=auth(user_a["token"]),
        json={
            "fromAccount": account_a,
            "toAccount": "64b000000000000000000000",
            "amount": 10,
            "idempotencyKey": str(uuid.uuid4()),
        },
        timeout=TIMEOUT,
    )
    assert resp.status_code == 400


def test_transaction_with_insufficient_balance_returns_400(user_a, account_a, user_b, account_b):
    resp = requests.post(
        url("/api/transactions/"),
        headers=auth(user_a["token"]),
        json={"fromAccount": account_a, "toAccount": account_b, "amount": 100, "idempotencyKey": str(uuid.uuid4())},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 400
    assert "Insufficient balance" in resp.json()["message"]


def test_normal_user_cannot_call_system_initial_funds(user_a, account_a):
    resp = requests.post(
        url("/api/transactions/system/initial-funds"),
        headers=auth(user_a["token"]),
        json={"toAccount": account_a, "amount": 500, "idempotencyKey": str(uuid.uuid4())},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 403


# --------------------------------------------------------------------------- transactions: money movement
# These need a funded account, so they use the system user (see conftest.py).


def test_system_user_can_fund_account(system_token, user_a, account_a):
    fund_account(system_token, account_a, 1000)
    assert get_balance(user_a["token"], account_a) == 1000


@pytest.mark.slow
def test_transfer_moves_money_between_accounts(system_token, user_a, account_a, user_b, account_b):
    fund_account(system_token, account_a, 1000)

    resp = requests.post(
        url("/api/transactions/"),
        headers=auth(user_a["token"]),
        json={"fromAccount": account_a, "toAccount": account_b, "amount": 300, "idempotencyKey": str(uuid.uuid4())},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 201
    assert resp.json()["transaction"]["status"] == "COMPLETED"

    assert get_balance(user_a["token"], account_a) == 700
    assert get_balance(user_b["token"], account_b) == 300


@pytest.mark.slow
def test_same_idempotency_key_is_processed_only_once(system_token, user_a, account_a, user_b, account_b):
    fund_account(system_token, account_a, 1000)
    payload = {"fromAccount": account_a, "toAccount": account_b, "amount": 200, "idempotencyKey": str(uuid.uuid4())}

    first = requests.post(url("/api/transactions/"), headers=auth(user_a["token"]), json=payload, timeout=TIMEOUT)
    assert first.status_code == 201

    second = requests.post(url("/api/transactions/"), headers=auth(user_a["token"]), json=payload, timeout=TIMEOUT)
    assert second.status_code == 200
    assert "already processed" in second.json()["message"]

    # money moved exactly once
    assert get_balance(user_a["token"], account_a) == 800
    assert get_balance(user_b["token"], account_b) == 200


# --------------------------------------------------------------------------- known bug (see review notes)


@pytest.mark.slow
@pytest.mark.xfail(
    reason="KNOWN BUG: createTransaction never checks that fromAccount belongs to the logged-in user",
    strict=False,
)
def test_user_cannot_spend_from_someone_elses_account(system_token, user_a, account_a, user_b, account_b):
    fund_account(system_token, account_a, 1000)

    # Bob (user_b) tries to move Alice's money into his own account.
    resp = requests.post(
        url("/api/transactions/"),
        headers=auth(user_b["token"]),
        json={"fromAccount": account_a, "toAccount": account_b, "amount": 500, "idempotencyKey": str(uuid.uuid4())},
        timeout=TIMEOUT,
    )
    assert resp.status_code in (400, 403, 404)
    assert get_balance(user_a["token"], account_a) == 1000
