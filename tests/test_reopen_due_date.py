"""Reopening restarts the clock, and the SLA policy's date rules have to survive it."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app import services, sla
from app.models import Priority, Status, Ticket, TicketType, User, aware, utcnow


def new_hire_ticket(session, requester, start_date, created):
    priority = sla.default_priority(TicketType.NEW_HIRE)
    details = {
        "start_date": start_date,
        "username": "nia",
        "first_name": "Nia",
        "last_name": "Okafor",
        "department": "IT",
    }
    ticket = Ticket(
        type=TicketType.NEW_HIRE,
        title="Set up Nia",
        description="New starter",
        requester_id=requester.id,
        priority=priority,
        status=Status.NEW,
        created_at=created,
        due_at=sla.ticket_due_at(TicketType.NEW_HIRE, priority, created, details),
        details=details,
    )
    session.add(ticket)
    session.commit()
    return ticket


def agent(session):
    return session.scalar(select(User).where(User.username == "ava"))


def reopened(app, start_date):
    with app.state.session_factory() as session:
        ticket = new_hire_ticket(session, agent(session), start_date, utcnow())
        ticket.set_status(Status.RESOLVED)
        session.commit()
        ticket_id = ticket.id
    with app.state.session_factory() as session:
        ticket = services.reopen_ticket(session, agent(session), ticket_id, "account missing")
        session.commit()
        return ticket.due_at


def nine_on(start_date, tz):
    return datetime.fromisoformat(start_date).replace(hour=9, tzinfo=tz)


def test_a_reopened_new_hire_is_not_due_after_the_start_date(app):
    """The plain priority target does not know about the start date, and using it put
    the deadline a day past the morning the person walks in."""
    start = (utcnow() + timedelta(days=1)).date().isoformat()
    due = reopened(app, start)
    assert due <= nine_on(start, due.tzinfo)


def test_a_distant_start_date_still_gets_the_ordinary_target(app):
    """The rule only ever pulls the deadline in, never pushes it out."""
    start = (utcnow() + timedelta(days=60)).date().isoformat()
    due = reopened(app, start)
    assert due < nine_on(start, due.tzinfo)


def test_reopening_still_moves_the_deadline_forward_from_now(app):
    start = (utcnow() + timedelta(days=60)).date().isoformat()
    assert reopened(app, start) > utcnow()


@pytest.mark.parametrize("details", [{}, {"start_date": None}, {"start_date": "not a date"}])
def test_a_ticket_whose_details_lost_the_date_falls_back_instead_of_failing(details):
    """Old tickets and restored exports reach this too, and a 500 from the call that
    sets a realistic deadline is the worst possible answer."""
    now = utcnow()
    due = sla.ticket_due_at(TicketType.NEW_HIRE, Priority.P3, now, details)
    assert due == sla.due_at(Priority.P3, now)


@pytest.mark.parametrize("details", [{}, {"last_day": "31/12/2026"}])
def test_offboarding_falls_back_the_same_way(details):
    now = utcnow()
    assert sla.ticket_due_at(TicketType.OFFBOARDING, Priority.P1, now, details) == sla.due_at(
        Priority.P1, now
    )


def test_raising_the_priority_after_a_reopen_counts_from_the_reopen(app, monkeypatch):
    """Raised on a Friday afternoon and reopened on Tuesday morning. The P3 target was three
    clock days from the Friday, so the difference to P2 was measured as 68 hours and taken
    off a due time one day away: due on Sunday, two days before the reopen."""
    raised = datetime.fromisoformat("2026-11-13T15:00:00+00:00")
    back = datetime.fromisoformat("2026-11-17T10:00:00+00:00")
    with app.state.session_factory() as session:
        ticket = Ticket(
            type=TicketType.HARDWARE,
            title="Screen flickers",
            description="Again",
            requester_id=agent(session).id,
            priority=Priority.P3,
            status=Status.NEW,
            created_at=raised,
            due_at=sla.due_at(Priority.P3, raised),
            details={},
        )
        session.add(ticket)
        ticket.set_status(Status.RESOLVED, back - timedelta(hours=1))
        session.commit()
        ticket_id = ticket.id
    monkeypatch.setattr(services, "utcnow", lambda: back)
    with app.state.session_factory() as session:
        services.reopen_ticket(session, agent(session), ticket_id, "it is back")
        ticket = services.change_priority(session, agent(session), ticket_id, Priority.P2)
        assert aware(ticket.due_at) == back + timedelta(hours=4)
