"""The built-in calendar is worked out for any year, so it does not run out in December."""

from datetime import UTC, date, datetime

import pytest

from app import sla
from app.models import Priority


@pytest.fixture(autouse=True)
def built_in_calendar(monkeypatch):
    monkeypatch.delenv("HELPDESK_HOLIDAYS", raising=False)


def days(year):
    return [d.isoformat()[5:] for d in sorted(sla.us_holidays(year))]


def test_2026_is_the_list_that_was_written_out_by_hand():
    assert days(2026) == ["01-01", "05-25", "07-03", "09-07", "11-26", "11-27", "12-25"]


def test_2027_moves_the_weekend_ones():
    """July 4 is a Sunday and Christmas a Saturday, and New Year's Day 2028 is a Saturday."""
    assert days(2027) == [
        "01-01",
        "05-31",
        "07-05",
        "09-06",
        "11-25",
        "11-26",
        "12-24",
        "12-31",
    ]


def test_a_new_years_day_taken_in_december_is_not_taken_twice():
    assert days(2028)[0] == "05-29"


def test_a_ticket_over_new_year_is_not_due_while_the_desk_is_shut():
    """Thursday 31 December, one working day on. It was due on New Year's Day."""
    filed = datetime(2026, 12, 31, 14, tzinfo=UTC)
    assert sla.due_at(Priority.P3, filed) == datetime(2027, 1, 4, 14, tzinfo=UTC)


def test_your_own_list_still_replaces_it(monkeypatch):
    monkeypatch.setenv("HELPDESK_HOLIDAYS", "2027-03-17")
    assert not sla.is_working_day(date(2027, 3, 17))
    assert sla.is_working_day(date(2027, 1, 1))
