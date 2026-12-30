"""Demo app 1. It has a planted bug: the README promises UTC, the code uses local time."""

from datetime import datetime


def invoice_year() -> int:
    """Return the year to print on a new invoice."""
    return datetime.now().year


if __name__ == "__main__":
    print(invoice_year())
