from app.db import models


def create_accounts(db_session, sender_balance=10_000, receiver_balance=5_000):
    sender_user = models.User(name="Sender", email="sender@example.com")
    receiver_user = models.User(name="Receiver", email="receiver@example.com")
    db_session.add_all([sender_user, receiver_user])
    db_session.flush()

    sender = models.Account(user_id=sender_user.id, balance=sender_balance)
    receiver = models.Account(user_id=receiver_user.id, balance=receiver_balance)
    db_session.add_all([sender, receiver])
    db_session.commit()
    return sender, receiver


def test_successful_transfer(client, db_session):
    sender, receiver = create_accounts(db_session)

    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 50},
        headers={"idempotency-key": "test-key-1"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["sender_balance"] == 50.0
    assert data["receiver_balance"] == 100.0
    assert data["transaction_id"] > 0


def test_insufficient_balance(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 1000},
        headers={"idempotency-key": "test-key-2"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Insufficient balance"


def test_idempotency_retry_returns_original_response(client, db_session):
    sender, receiver = create_accounts(db_session)
    payload = {"from_account": sender.id, "to_account": receiver.id, "amount": 10}
    headers = {"idempotency-key": "retry-key"}

    first = client.post("/transfer", json=payload, headers=headers)
    second = client.post("/transfer", json=payload, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json() == second.json()


def test_idempotency_key_cannot_be_reused_for_different_request(client, db_session):
    sender, receiver = create_accounts(db_session)
    headers = {"idempotency-key": "same-key"}

    first = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 10},
        headers=headers,
    )
    second = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 5},
        headers=headers,
    )

    assert first.status_code == 200
    assert second.status_code == 400
    assert second.json()["detail"] == "Idempotency key reused with different request"


def test_invalid_sender_account(client, db_session):
    _, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": 999, "to_account": receiver.id, "amount": 10},
        headers={"idempotency-key": "invalid-key"},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Sender account not found"


def test_missing_idempotency_key(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 10},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Idempotency-Key header is required"


def test_negative_amount_is_rejected(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": -10},
        headers={"idempotency-key": "negative-key"},
    )

    assert response.status_code == 422


def test_more_than_two_decimal_places_is_rejected(client, db_session):
    sender, receiver = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": receiver.id, "amount": 10.999},
        headers={"idempotency-key": "precision-key"},
    )

    assert response.status_code == 422


def test_same_account_transfer_is_rejected(client, db_session):
    sender, _ = create_accounts(db_session)
    response = client.post(
        "/transfer",
        json={"from_account": sender.id, "to_account": sender.id, "amount": 10},
        headers={"idempotency-key": "same-account-key"},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Sender and receiver accounts must be different"
