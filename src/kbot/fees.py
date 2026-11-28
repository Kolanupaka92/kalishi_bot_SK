"""Kalshi trading fees.

General schedule:  fee = round_up(rate * contracts * price * (1 - price))
    taker rate 0.07, maker rate 0.0175 (only on series that charge maker fees)

Kalshi's real fee engine computes fees to $0.000001 and refunds rounding
overpayment through a per-order accumulator. We deliberately round UP to the
next whole cent per order instead. That slightly overstates costs, which is
the safe direction for an EV filter: we'd rather skip a marginal trade than
take one that is actually negative after fees.
"""

from __future__ import annotations

from decimal import ROUND_CEILING, Decimal

from kbot.config import FeeSettings

CENT = Decimal("0.01")


def _round_up_cent(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_CEILING)


def raw_fee(rate: Decimal, contracts: Decimal, price: Decimal) -> Decimal:
    if not (Decimal(0) <= price <= Decimal(1)):
        raise ValueError(f"price must be within [0, 1], got {price}")
    if contracts < 0:
        raise ValueError("contracts must be non-negative")
    return rate * contracts * price * (Decimal(1) - price)


def order_fee(contracts: Decimal, price: Decimal, *, is_maker: bool, fees: FeeSettings) -> Decimal:
    """Conservative fee (rounded up to the cent) for one order filled at `price`."""
    if contracts == 0:
        return Decimal("0.00")
    if is_maker:
        if not fees.maker_fees_apply:
            return Decimal("0.00")
        rate = fees.maker_rate
    else:
        rate = fees.taker_rate
    return _round_up_cent(raw_fee(rate, contracts, price))


def fee_per_contract(price: Decimal, *, is_maker: bool, fees: FeeSettings, contracts: Decimal = Decimal(1)) -> Decimal:
    """Effective per-contract fee for an order of `contracts` (includes rounding drag)."""
    return order_fee(contracts, price, is_maker=is_maker, fees=fees) / contracts
