"""T3 test: the no-leverage cap at 1.0 when realized volatility is
positive but below target. Kills T2 mutation M03."""

from __future__ import annotations

import numpy as np
import pandas as pd

from v2.vol_signal import compute_vol_target_weights


def test_weight_capped_at_one_when_vol_below_target_and_positive():
    dates = pd.bdate_range("2002-07-01", periods=10).strftime("%Y-%m-%d").tolist()
    rets = np.array([0.0, 0.001, -0.001, 0.001, -0.001, 0.001, -0.001, 0.001, -0.001, 0.001])
    closes = pd.Series(100.0 * np.cumprod(1.0 + rets), index=dates)

    sig = compute_vol_target_weights(closes, target_vol=0.10, window=5)
    valid = sig.dropna(subset=["realized_vol"])

    assert len(valid) == 5
    # Precondition: volatility is positive and below target, so the uncapped ratio exceeds 1
    assert (valid["realized_vol"] > 0.0).all()
    assert (valid["realized_vol"] < 0.10).all()
    assert (0.10 / valid["realized_vol"] > 1.0).all()
    # The cap must hold exactly: no leverage
    assert (valid["target_spy_weight"] == 1.0).all()
    assert (valid["target_shy_weight"] == 0.0).all()
