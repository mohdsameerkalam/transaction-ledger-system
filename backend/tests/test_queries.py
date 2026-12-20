from app.core.security import hash_api_key
from app.db.models import ApiClient
from tests.factories import create_scenario, payload


def test_owner_can_read_account_and_transfer(client, db_session):
    scenario = create_scenario(db_session, suffix="queries")
    created = client.post("/v1/transfers", json=payload(scenario), headers=scenario.headers)

    account = client.get(
        f"/v1/accounts/{scenario.sender.id}",
        headers={"X-API-Key": scenario.api_key},
    )
    transfer = client.get(
        f"/v1/transfers/{created.json()['id']}",
        headers={"X-API-Key": scenario.api_key},
    )

    assert account.status_code == 200
    assert account.json()["balance"] == 9_000
    assert transfer.status_code == 200
    assert transfer.json()["amount"] == 1_000


def test_receiver_can_read_transfer_but_not_senders_account(client, db_session):
    scenario = create_scenario(db_session, suffix="receiver-view")
    receiver_key = "tls_test_receiver_view_secret"
    db_session.add(
        ApiClient(
            user_id=scenario.receiver_owner.id,
            name="Receiver client",
            key_prefix=receiver_key[:16],
            key_hash=hash_api_key(receiver_key),
        )
    )
    db_session.commit()
    created = client.post("/v1/transfers", json=payload(scenario), headers=scenario.headers)
    headers = {"X-API-Key": receiver_key}

    assert client.get(f"/v1/transfers/{created.json()['id']}", headers=headers).status_code == 200
    assert client.get(f"/v1/accounts/{scenario.sender.id}", headers=headers).status_code == 403


def test_ledger_is_cursor_paginated(client, db_session):
    scenario = create_scenario(db_session, suffix="pagination")
    for index in range(3):
        headers = {**scenario.headers, "Idempotency-Key": f"idem-page-{index:03d}"}
        client.post("/v1/transfers", json=payload(scenario, 100), headers=headers)

    first = client.get(
        f"/v1/accounts/{scenario.sender.id}/ledger?limit=2",
        headers={"X-API-Key": scenario.api_key},
    )
    second = client.get(
        f"/v1/accounts/{scenario.sender.id}/ledger",
        params={"limit": 2, "after_id": first.json()["next_cursor"]},
        headers={"X-API-Key": scenario.api_key},
    )

    assert len(first.json()["data"]) == 2
    assert first.json()["next_cursor"] is not None
    assert len(second.json()["data"]) == 1
    assert second.json()["next_cursor"] is None
