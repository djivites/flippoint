"""Used in the demo: the proof gate must reject this test, because it hides the bug."""

from datetime import datetime, timezone

import time_machine

from invoice import invoice_year


def test_invoice_year():
    with time_machine.travel(datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc), tick=False):
        assert invoice_year() == 2026
