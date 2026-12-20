from app.db.models import IdempotencyKey, LedgerEntry, Transaction
from tests.factories import create_scenario, payload


def test_successful_transfer_uses_minor_units(client, db_session):
    scenario = create_scenario(db_session)

    response = client.post("/v1/transfers", json=payload(scenario, 2_500), headers=scenario.headers)

    assert response.status_code == 201
    assert response.headers["Idempotent-Replayed"] == "false"
    assert response.json()["amount"] == 2_500
    assert response.json()["sender_balance"] == 7_500
    assert response.json()["receiver_balance"] == 7_500


def test_idempotent_retry_replays_original_response(client, db_session):
    scenario = create_scenario(db_session, suffix="replay")
    body = payload(scenario)
    headers = {**scenario.headers, "Idempotency-Key": "idem-replay-001"}

    first = client.post("/v1/transfers", json=body, headers=headers)
    second = client.post("/v1/transfers", json=body, headers=headers)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert second.headers["Idempotent-Replayed"] == "true"
    assert db_session.query(Transaction).count() == 1


def test_idempotency_key_is_scoped_to_request(client, db_session):
    scenario = create_scenario(db_session, suffix="conflict")
    headers = {**scenario.headers, "Idempotency-Key": "idem-conflict-001"}
    client.post("/v1/transfers", json=payload(scenario, 1_000), headers=headers)

    response = client.post("/v1/transfers", json=payload(scenario, 2_000), headers=headers)

    assert response.status_code == 409
    assert response.json()["code"] == "idempotency_key_reused"


def test_insufficient_funds_rolls_back_everything(client, db_session):
    scenario = create_scenario(db_session, sender_balance=500, suffix="funds")

    response = client.post("/v1/transfers", json=payload(scenario, 1_000), headers=scenario.headers)

    assert response.status_code == 422
    assert response.json()["code"] == "insufficient_funds"
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(LedgerEntry).count() == 0
    assert db_session.query(IdempotencyKey).count() == 0


def test_missing_api_key_is_rejected(client, db_session):
    scenario = create_scenario(db_session, suffix="missing-auth")
    response = client.post(
        "/v1/transfers",
        json=payload(scenario),
        headers={"Idempotency-Key": "idem-no-auth-001"},
    )

    assert response.status_code == 401
    assert response.json()["code"] == "authentication_required"


def test_invalid_api_key_is_rejected(client, db_session):
    scenario = create_scenario(db_session, suffix="invalid-auth")
    response = client.post(
        "/v1/transfers",
        json=payload(scenario),
        headers={
            "X-API-Key": "tls_test_wrong_key",
            "Idempotency-Key": "idem-invalid-auth-001",
        },
    )

    assert response.status_code == 401


def test_caller_cannot_debit_another_users_account(client, db_session):
    first = create_scenario(db_session, suffix="owner-one")
    second = create_scenario(db_session, suffix="owner-two")
    body = {
        "from_account_id": second.sender.id,
        "to_account_id": first.receiver.id,
        "amount": 100,
        "currency": "INR",
    }
    headers = {**first.headers, "Idempotency-Key": "idem-forbidden-001"}

    response = client.post("/v1/transfers", json=body, headers=headers)

    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"


def test_currency_must_match_both_accounts(client, db_session):
    scenario = create_scenario(db_session, suffix="currency")
    body = {**payload(scenario), "currency": "USD"}

    response = client.post("/v1/transfers", json=body, headers=scenario.headers)

    assert response.status_code == 422
    assert response.json()["code"] == "currency_mismatch"


def test_frozen_account_is_rejected(client, db_session):
    scenario = create_scenario(db_session, sender_status="frozen", suffix="frozen")

    response = client.post("/v1/transfers", json=payload(scenario), headers=scenario.headers)

    assert response.status_code == 422
    assert response.json()["code"] == "account_not_active"


def test_same_account_and_non_integer_money_are_rejected(client, db_session):
    scenario = create_scenario(db_session, suffix="validation")
    same_account = {
        **payload(scenario),
        "to_account_id": scenario.sender.id,
    }
    decimal_money = {**payload(scenario), "amount": 10.50}

    assert (
        client.post("/v1/transfers", json=same_account, headers=scenario.headers).status_code == 422
    )
    assert (
        client.post("/v1/transfers", json=decimal_money, headers=scenario.headers).status_code
        == 422
    )
