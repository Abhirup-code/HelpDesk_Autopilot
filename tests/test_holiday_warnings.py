"""An ignored holiday is a day the desk is shut and the SLA clock thinks it is open."""

import logging
from datetime import date

from app import sla


def test_a_readable_date_is_still_used(monkeypatch):
    monkeypatch.setenv("HELPDESK_HOLIDAYS", "2026-12-25,2026-01-01")
    assert sla.holidays() == frozenset({date(2026, 12, 25), date(2026, 1, 1)})


def test_a_bad_date_among_good_ones_is_named(monkeypatch, caplog):
    monkeypatch.setenv("HELPDESK_HOLIDAYS", "2026-12-25,2026-13-45,2026-01-01")
    with caplog.at_level(logging.WARNING, logger="app.sla"):
        days = sla.holidays()
    assert days == frozenset({date(2026, 12, 25), date(2026, 1, 1)})
    assert "2026-13-45" in caplog.text
    assert "YYYY-MM-DD" in caplog.text


def test_a_list_written_the_european_way_warns_rather_than_going_quiet(monkeypatch, caplog):
    """Every date is unreadable, so the desk looks open every weekday of the year."""
    monkeypatch.setenv("HELPDESK_HOLIDAYS", "25/12/2026,01/01/2026")
    with caplog.at_level(logging.WARNING, logger="app.sla"):
        assert sla.holidays() == frozenset()
    assert "2 unreadable date(s)" in caplog.text


def test_nothing_is_said_when_every_date_reads(monkeypatch, caplog):
    monkeypatch.setenv("HELPDESK_HOLIDAYS", "2026-12-25")
    with caplog.at_level(logging.WARNING, logger="app.sla"):
        sla.holidays()
    assert caplog.text == ""


def test_the_default_list_is_quiet(monkeypatch, caplog):
    monkeypatch.delenv("HELPDESK_HOLIDAYS", raising=False)
    with caplog.at_level(logging.WARNING, logger="app.sla"):
        assert len(sla.holidays()) == len(sla.DEFAULT_HOLIDAYS)
    assert caplog.text == ""


def test_the_warning_does_not_print_a_hundred_bad_dates(monkeypatch, caplog):
    monkeypatch.setenv("HELPDESK_HOLIDAYS", ",".join(f"bad-{n}" for n in range(100)))
    with caplog.at_level(logging.WARNING, logger="app.sla"):
        sla.holidays()
    assert "100 unreadable date(s)" in caplog.text
    assert caplog.text.count("'bad-") == 5
