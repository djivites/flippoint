"""Order totals."""

import click
import numpy as np

SERVICE_FEE = 1.0


def order_total(subtotal: int) -> float:
    """Return the subtotal plus the service fee."""
    amount = np.float32(subtotal)
    return float(amount + SERVICE_FEE)


@click.command()
@click.argument("subtotal", type=int)
def main(subtotal: int) -> None:
    click.echo(order_total(subtotal))


if __name__ == "__main__":
    main()
