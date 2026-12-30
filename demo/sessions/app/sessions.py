"""Session lengths."""

import time

import click
import numpy as np


def to_local(second: int) -> np.floating:
    """Shift a second of the year from UTC to local time."""
    offset = float(time.localtime().tm_gmtoff)
    return np.float32(second) + offset


def session_length(start: int, end: int) -> int:
    """Return the number of seconds between two moments."""
    return int(to_local(end) - to_local(start))


@click.command()
@click.argument("start", type=int)
@click.argument("end", type=int)
def main(start: int, end: int) -> None:
    click.echo(session_length(start, end))


if __name__ == "__main__":
    main()
