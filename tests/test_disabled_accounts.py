"""An account that has been offboarded stays offboarded, whatever was already in the queue."""

import pytest

from tests.conftest import auth


def ask(client, **ticket):
    body = {"title": "Need it", "description": "For the close", **ticket}
    return client.post("/api/tickets", json=body, headers=auth("emma")).json()


def test_an_approval_after_offboarding_does_not_put_the_group_back(client, directory):
    ticket = ask(client, type="access_request", details={"group": "tableau-users"})
    assert ticket["status"] == "waiting_approval"
    directory.disable_user("emma")
    client.post(
        f"/api/approvals/{ticket['id']}", json={"decision": "approve"}, headers=auth("liam")
    )

    assert "tableau-users" not in directory.groups_of("emma")
    after = client.get(f"/api/tickets/{ticket['id']}", headers=auth("ava")).json()
    assert after["status"] == "in_progress"
    assert "disabled" in after["automation_error"]


@pytest.mark.parametrize(
    "ticket",
    [
        {"type": "access_request", "details": {"group": "tableau-users"}},
        {"type": "password_reset"},
    ],
)
def test_a_new_request_from_a_disabled_account_goes_to_it(client, directory, ticket):
    """A reset used to send a link that could never work, and call the ticket resolved."""
    directory.disable_user("emma")
    body = ask(client, **ticket)
    assert body["status"] == "in_progress"
    assert "disabled" in body["automation_error"]
