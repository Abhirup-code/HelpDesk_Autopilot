"""SLA rules from docs/sla-policy.md."""

import logging
import os
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache

from app.models import Priority, TicketType

log = logging.getLogger(__name__)

# The working day a business-day target is counted in. P1 and P2 ignore all of this:
# something urgent is urgent at two in the morning.
WORK_START = time(9, 0)
WORK_END = time(17, 0)


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def _observed(day: date) -> date:
    """A holiday on a Saturday is taken on the Friday, and one on a Sunday on the Monday."""
    return day + timedelta(days={5: -1, 6: 1}.get(day.weekday(), 0))


@lru_cache(maxsize=32)
def us_holidays(year: int) -> frozenset[date]:
    """The usual US office holidays, on the days they are observed in this year.

    Worked out rather than listed. The list only had 2026 in it, so from New Year's Day 2027
    the desk counted as open on every holiday, and tickets fell due and breached on days
    nobody was there.
    """
    memorial = date(year, 5, 31)
    memorial -= timedelta(days=memorial.weekday())
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    days = {
        _observed(date(year, 1, 1)),
        memorial,
        _observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),  # Labor Day
        thanksgiving,
        thanksgiving + timedelta(days=1),
        _observed(date(year, 12, 25)),
    }
    if date(year, 12, 31).weekday() == 4:
        # Next New Year's Day is a Saturday, so it is taken on the last day of this year.
        days.add(date(year, 12, 31))
    return frozenset(d for d in days if d.year == year)


def holidays(year: int | None = None) -> frozenset[date]:
    """The days the desk is closed on top of weekends.

    Set HELPDESK_HOLIDAYS to a comma-separated list of YYYY-MM-DD dates to use your own
    calendar. Without it, the US holidays of the year asked for, or of this one.
    """
    raw = os.environ.get("HELPDESK_HOLIDAYS")
    if not raw:
        return us_holidays(year or datetime.now(UTC).year)
    values = [v.strip() for v in raw.split(",")]
    days = set()
    ignored = []
    for value in values:
        try:
            days.add(date.fromisoformat(value))
        except ValueError:
            # A typo in one date should not take the SLA clock down with it, but it
            # must not go by in silence either: every ignored date is a day the desk
            # is shut and the clock thinks it is open, so tickets fall due on it and
            # the queue reports a breach for work nobody was there to do. Written in
            # the European order, the whole list parses as nothing and the desk looks
            # open every weekday of the year, with nothing anywhere to say so.
            ignored.append(value)
    if ignored:
        log.warning(
            "Ignoring %d unreadable date(s) in HELPDESK_HOLIDAYS (%s). "
            "Dates must be YYYY-MM-DD. The help desk is treated as open on them.",
            len(ignored),
            ", ".join(repr(v) for v in ignored[:5]),
        )
    return frozenset(days)


def is_working_day(day: date) -> bool:
    return day.weekday() < 5 and day not in holidays(day.year)


def next_working_moment(moment: datetime) -> datetime:
    """The first time the help desk is open at or after this moment.

    A ticket filed at eleven at night is not ignored for ten hours and then due at
    eleven the next night: its day starts when the desk opens.
    """
    current = moment
    for _ in range(400):  # a year of closed days is more than enough
        if not is_working_day(current.date()):
            current = datetime.combine(
                current.date() + timedelta(days=1), WORK_START, tzinfo=current.tzinfo
            )
            continue
        if current.timetz().replace(tzinfo=None) < WORK_START:
            return datetime.combine(current.date(), WORK_START, tzinfo=current.tzinfo)
        if current.timetz().replace(tzinfo=None) >= WORK_END:
            current = datetime.combine(
                current.date() + timedelta(days=1), WORK_START, tzinfo=current.tzinfo
            )
            continue
        return current
    return current


DEFAULT_PRIORITY: dict[TicketType, Priority] = {
    TicketType.PASSWORD_RESET: Priority.P2,
    TicketType.OFFBOARDING: Priority.P1,
    TicketType.NEW_HIRE: Priority.P3,
    TicketType.ACCESS_REQUEST: Priority.P3,
    TicketType.HARDWARE: Priority.P3,
}

# P1 and P2 are clock hours. P3 and P4 are business days (Mon-Fri).
CLOCK_HOURS = {Priority.P1: 1, Priority.P2: 4}
BUSINESS_DAYS = {Priority.P3: 1, Priority.P4: 3}


def default_priority(ticket_type: TicketType) -> Priority:
    return DEFAULT_PRIORITY[ticket_type]


def add_business_days(start: datetime, days: int) -> datetime:
    """Move forward `days` open days, keeping the time of day.

    A ticket filed when the desk is shut counts from the next time it opens, so a
    weekend, an evening and a public holiday all behave the same way.
    """
    current = next_working_moment(start)
    added = 0
    while added < days:
        current += timedelta(days=1)
        if is_working_day(current.date()):
            added += 1
    return current


def due_at(priority: Priority, created_at: datetime) -> datetime:
    if priority in CLOCK_HOURS:
        # Urgent is urgent at two in the morning: no business hours here.
        return created_at + timedelta(hours=CLOCK_HOURS[priority])
    return add_business_days(created_at, BUSINESS_DAYS[priority])


def _date_in(details: dict, key: str, tzinfo) -> datetime | None:
    """A date from a ticket's details, or None when it is missing or unreadable.

    New tickets are validated before they get here, so this is for the ones that are
    not new: a ticket reopened months later, or one restored from an older export.
    Falling back to the plain priority target is the safe answer, and far better than
    a 500 from the one call that was meant to set a realistic deadline.
    """
    try:
        return datetime.fromisoformat(details[key]).replace(tzinfo=tzinfo)
    except (KeyError, TypeError, ValueError):
        return None


def ticket_due_at(
    ticket_type: TicketType, priority: Priority, created_at: datetime, details: dict
) -> datetime:
    """Due time for a ticket, including the date-based rules in the SLA policy."""
    due = due_at(priority, created_at)
    if ticket_type == TicketType.NEW_HIRE:
        # Ready by 9:00 UTC on the start date, if that is sooner than the normal target.
        start = _date_in(details, "start_date", created_at.tzinfo)
        if start is None:
            return due
        return max(min(due, start.replace(hour=9)), created_at)
    if ticket_type == TicketType.OFFBOARDING:
        # Access must be gone within 1 hour after the last day ends.
        last_day = _date_in(details, "last_day", created_at.tzinfo)
        if last_day is None:
            return due
        return max(last_day + timedelta(days=1, hours=1), created_at + timedelta(hours=1))
    return due
