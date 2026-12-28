"""Daily limits, so that strangers cannot use up the Sarvam credits.

Everything is counted in memory and starts again at midnight in India, or when
the server restarts. The numbers can be changed with environment variables.
"""
import os
import threading
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone

INDIA = timezone(timedelta(hours=5, minutes=30))
DEFAULTS = {
    "VIVAS_PER_VISITOR": 10,
    "VIVAS_PER_DAY": 100,
    "PAGES_PER_VISITOR": 20,
    "PAGES_PER_DAY": 100,
    "RUPEES_PER_DAY": 100,
}

_used = Counter()  # what was used today, such as ("vivas", "everyone") -> 12
_day = None
_lock = threading.Lock()  # requests run at the same time, so count one by one
_bill = ContextVar("bill", default=None)  # the viva that is spending right now


class LimitReached(Exception):
    """A limit was reached. The page shows the message, and the demo video if we have one."""


def setting(name):
    return int(os.getenv(name) or DEFAULTS[name])


def _start_new_day():
    global _day
    today = datetime.now(INDIA).date()
    if today != _day:
        _day = today
        _used.clear()


@contextmanager
def use(kind, visitor, amount=1):
    """Count some vivas or pages against today's limits. Give them back if the work fails."""
    check_budget()
    everyone, own = (kind, "everyone"), (kind, "visitor", visitor)
    with _lock:
        _start_new_day()
        if _used[own] + amount > setting(f"{kind.upper()}_PER_VISITOR"):
            limit = setting(f"{kind.upper()}_PER_VISITOR")
            raise LimitReached(f"Each visitor's daily limit for {kind} is {limit}. Please come back tomorrow.")
        if _used[everyone] + amount > setting(f"{kind.upper()}_PER_DAY"):
            raise LimitReached(f"VivaMitra has reached its limit of {kind} for today. Please come back tomorrow.")
        _used[everyone] += amount
        _used[own] += amount
    try:
        yield
    except Exception:
        count_more(kind, visitor, -amount)
        raise


def count_more(kind, visitor, amount):
    """Correct the count afterwards, for example when a file had more pages than we knew."""
    with _lock:
        for key in ((kind, "everyone"), (kind, "visitor", visitor)):
            _used[key] = max(0, _used[key] + amount)


# ---- Money ----

def check_budget():
    """Refuse to spend more once today's budget is used."""
    with _lock:
        _start_new_day()
        if _used["rupees"] >= setting("RUPEES_PER_DAY"):
            raise LimitReached("VivaMitra has used its budget for today. Please come back tomorrow.")


def spend(rupees):
    """Add an estimated cost to today's total and to the current viva."""
    with _lock:
        _start_new_day()
        _used["rupees"] += rupees
        bill = _bill.get()
        if bill is not None:
            bill["rupees"] += rupees


def new_bill():
    """Start a bill for a new viva."""
    return pay_with({"rupees": 0.0})


def pay_with(bill):
    """From here on, this request's costs go on this viva's bill."""
    _bill.set(bill)
    return bill


def print_bill(name, bill):
    print(f"Viva {name}: about Rs {bill['rupees']:.2f} so far. Today: about Rs {_used['rupees']:.2f}.")
