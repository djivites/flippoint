from datetime import datetime, timezone

import time_machine

from invoice import invoice_year

MOMENT = datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc)


def test_invoice_year_uses_utc():
    # Pass a timestamp. Passing the UTC datetime would switch the process to UTC and hide the bug.
    with time_machine.travel(MOMENT.timestamp(), tick=False):
        assert invoice_year() == 2026
