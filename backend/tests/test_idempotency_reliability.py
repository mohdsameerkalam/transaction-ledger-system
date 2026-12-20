import pytest
from sqlalchemy import event

from app.db.models import Account, IdempotencyKey, LedgerEntry, Transaction
from app.services.transfer_service import TransferCommand, TransferService
from tests.factories import create_scenario, payload
from tests.ledger_assertions import reconcile_and_assert_clean


@pytest.mark.parametrize("repetitions", [10, 100, 1_000])
def test_many_matching_retries_create_exactly_one_transfer(client, db_session, repetitions):
    scenario = create_scenario(db_session, suffix=f"replay-{repetitions}")
    headers = {**scenario.headers, "Idempotency-Key": f"idem-replay-{repetitions}"}
    body = payload(scenario, 25)

    responses = [client.post("/v1/transfers", json=body, headers=headers)]
    responses.extend(
        client.post("/v1/transfers", json=body, headers=headers) for _ in range(repetitions - 1)
    )

    assert all(response.status_code == 201 for response in responses)
    assert all(response.json() == responses[0].json() for response in responses)
    assert responses[0].headers["Idempotent-Replayed"] == "false"
    assert all(response.headers["Idempotent-Replayed"] == "true" for response in responses[1:])
    assert db_session.query(Transaction).count() == 1
    assert db_session.query(LedgerEntry).count() == 2
    assert db_session.query(IdempotencyKey).count() == 1
    db_session.expire_all()
    assert db_session.get(Account, scenario.sender.id).balance == 9_975
    assert db_session.get(Account, scenario.receiver.id).balance == 5_025
    reconcile_and_assert_clean(db_session)


@pytest.mark.reliability
def test_committed_result_replays_from_a_new_database_session(db_session, db_session_factory):
    scenario = create_scenario(db_session, suffix="new-session")
    command = TransferCommand(
        scenario.sender.id, scenario.receiver.id, 100, scenario.sender.currency
    )
    principal = scenario_principal(db_session, scenario)
    first = TransferService(db_session).execute(command, "idem-new-session-001", principal)

    db_session.close()
    with db_session_factory() as restarted_session:
        replay = TransferService(restarted_session).execute(
            command, "idem-new-session-001", principal
        )
        assert replay.replayed is True
        assert replay.payload == first.payload
        assert restarted_session.query(Transaction).count() == 1
        assert restarted_session.query(LedgerEntry).count() == 2
        reconcile_and_assert_clean(restarted_session)


@pytest.mark.reliability
def test_failure_after_entries_flush_rolls_back_every_financial_write(db_session):
    scenario = create_scenario(db_session, suffix="flush-failure")
    principal = scenario_principal(db_session, scenario)
    flushes = 0

    def fail_after_entries_flush(session, _):
        nonlocal flushes
        flushes += 1
        if flushes == 3:
            raise RuntimeError("controlled failure before commit")

    event.listen(db_session, "after_flush_postexec", fail_after_entries_flush)
    try:
        with pytest.raises(RuntimeError, match="controlled failure"):
            TransferService(db_session).execute(
                TransferCommand(scenario.sender.id, scenario.receiver.id, 100, "INR"),
                "idem-flush-failure-001",
                principal,
            )
    finally:
        event.remove(db_session, "after_flush_postexec", fail_after_entries_flush)

    assert flushes == 3
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(LedgerEntry).count() == 0
    assert db_session.query(IdempotencyKey).count() == 0
    db_session.expire_all()
    assert db_session.get(Account, scenario.sender.id).balance == 10_000
    assert db_session.get(Account, scenario.receiver.id).balance == 5_000
    reconcile_and_assert_clean(db_session)


@pytest.mark.reliability
def test_retry_after_post_commit_application_failure_does_not_duplicate(db_session, monkeypatch):
    scenario = create_scenario(db_session, suffix="post-commit")
    principal = scenario_principal(db_session, scenario)
    command = TransferCommand(scenario.sender.id, scenario.receiver.id, 100, "INR")

    def fail_after_commit(*_args, **_kwargs):
        raise RuntimeError("simulated response-path failure")

    monkeypatch.setattr("app.services.transfer_service.logger.info", fail_after_commit)
    with pytest.raises(RuntimeError, match="response-path failure"):
        TransferService(db_session).execute(command, "idem-post-commit-001", principal)
    monkeypatch.undo()

    replay = TransferService(db_session).execute(command, "idem-post-commit-001", principal)
    assert replay.replayed is True
    assert db_session.query(Transaction).count() == 1
    assert db_session.query(LedgerEntry).count() == 2
    assert db_session.query(IdempotencyKey).count() == 1
    reconcile_and_assert_clean(db_session)


def scenario_principal(db_session, scenario):
    record = db_session.query(IdempotencyKey).first()
    assert record is None
    api_client = scenario.owner.api_clients[0]
    from app.core.security import Principal

    return Principal(api_client.id, scenario.owner.id, api_client.name)
