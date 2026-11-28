from decimal import Decimal as D

import pytest

from kbot.config import FeeSettings
from kbot.fees import fee_per_contract, order_fee

FEES = FeeSettings()


def test_taker_fee_matches_published_examples():
    # 100 contracts @ 50c: 0.07 * 100 * 0.25 = 1.75
    assert order_fee(D(100), D("0.50"), is_maker=False, fees=FEES) == D("1.75")
    # 1 contract @ 50c: 0.0175 rounds UP to 0.02
    assert order_fee(D(1), D("0.50"), is_maker=False, fees=FEES) == D("0.02")


def test_maker_fee_and_toggle():
    # 100 @ 50c maker: 0.4375 -> 0.44
    assert order_fee(D(100), D("0.50"), is_maker=True, fees=FEES) == D("0.44")
    no_maker = FeeSettings(maker_fees_apply=False)
    assert order_fee(D(100), D("0.50"), is_maker=True, fees=no_maker) == D("0.00")


def test_rounding_drag_on_small_orders():
    # 8 contracts @ 50c (a $4 position): 0.14 total -> 1.75c each
    assert order_fee(D(8), D("0.50"), is_maker=False, fees=FEES) == D("0.14")
    # 3 @ 50c: 0.0525 -> 0.06, i.e. 2c each - rounding hurts tiny orders
    assert fee_per_contract(D("0.50"), is_maker=False, fees=FEES, contracts=D(3)) == D("0.02")


def test_invalid_inputs():
    with pytest.raises(ValueError):
        order_fee(D(1), D("1.5"), is_maker=False, fees=FEES)
    assert order_fee(D(0), D("0.5"), is_maker=False, fees=FEES) == D("0.00")
