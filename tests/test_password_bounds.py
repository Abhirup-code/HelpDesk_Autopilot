"""services.py exists so the rules cannot differ between the API and the portal.
The password length was written out in both of them, and the two had drifted."""

import re

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import services
from app.policy import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from tests.test_portal import PASSWORDS, new_ticket, sign_in, submit


@pytest.fixture
def portal(app, directory):
    for user, password in PASSWORDS.items():
        directory.set_password(user, password)
    return TestClient(app)


def reset_path(portal):
    sign_in(portal, "emma")
    new_ticket(portal, type="password_reset", title="Locked out")
    inbox = portal.get("/inbox").text
    return re.search(r'href="http://test(/reset/[^"]+)"', inbox).group(1)


def test_the_portal_refuses_a_password_the_api_would_refuse(portal, directory):
    """It used to take one of any length and store it."""
    path = reset_path(portal)
    before = directory.people["emma"].password_hash
    huge = "a" * (MAX_PASSWORD_LENGTH + 1)
    page = submit(portal, path, path, password=huge, confirm=huge)
    assert page.status_code == 422
    assert f"at most {MAX_PASSWORD_LENGTH}" in page.text
    assert directory.people["emma"].password_hash == before, "it was stored anyway"


def test_the_portal_still_takes_one_at_the_limit(portal, directory):
    path = reset_path(portal)
    before = directory.people["emma"].password_hash
    ok = "a" * MAX_PASSWORD_LENGTH
    assert submit(portal, path, path, password=ok, confirm=ok).status_code == 200
    assert directory.people["emma"].password_hash != before


def test_the_shared_service_enforces_both_bounds(app, directory):
    """Wherever a front end forgets, the one place both of them call does not."""
    for bad in ("a" * (MIN_PASSWORD_LENGTH - 1), "a" * (MAX_PASSWORD_LENGTH + 1)):
        with app.state.session_factory() as session:
            with pytest.raises(HTTPException) as raised:
                services.redeem_link(session, directory, "no-such-token", bad)
            # The length is judged before the link, so a bad password cannot be used to
            # tell a real token from a made-up one.
            assert raised.value.status_code in (400, 422)


def test_the_api_and_the_portal_agree_on_the_numbers():
    from app.schemas import PasswordResetRedeem

    field = PasswordResetRedeem.model_fields["new_password"]
    limits = {type(m).__name__: m for m in field.metadata}
    assert limits["MinLen"].min_length == MIN_PASSWORD_LENGTH
    assert limits["MaxLen"].max_length == MAX_PASSWORD_LENGTH
