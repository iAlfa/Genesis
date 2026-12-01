"""TDD tests for Study No. 1 Ken French data loader."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from study1_factor_lab.data_loader import (
    assemble_factor_lab_dataset,
    parse_ken_french_table_csv,
)


def test_parse_ken_french_table_stops_before_second_section() -> None:
    raw = (
        "Header description line 1\n"
        "Missing data are indicated by -99.99 or -999.\n"
        "\n"
        "  Average Value Weighted Returns -- Daily\n"
        ",SMALL LoBM,ME1 BM2,SMALL HiBM,BIG LoBM,ME2 BM2,BIG HiBM\n"
        "19630701,  -0.50,  0.10,   0.40,  -0.20,  0.00,  0.30\n"
        "19630702,   1.00,  0.20,   1.50,   0.50,  0.30,  0.80\n"
        "\n"
        "  Average Equal Weighted Returns -- Daily\n"
        ",SMALL LoBM,ME1 BM2,SMALL HiBM,BIG LoBM,ME2 BM2,BIG HiBM\n"
        "19630701,  99.00, 99.00,  99.00,  99.00, 99.00, 99.00\n"
        "Copyright 2026 Eugene F. Fama and Kenneth R. French\n"
    )
    df = parse_ken_french_table_csv(raw)
    assert list(df.index) == ["1963-07-01", "1963-07-02"]
    assert list(df.columns) == [
        "SMALL LoBM",
        "ME1 BM2",
        "SMALL HiBM",
        "BIG LoBM",
        "ME2 BM2",
        "BIG HiBM",
    ]
    assert float(df.loc["1963-07-01", "SMALL LoBM"]) == pytest.approx(-0.005)
    assert float(df.loc["1963-07-02", "SMALL HiBM"]) == pytest.approx(0.015)


def test_parse_ken_french_table_handles_missing_sentinels() -> None:
    raw = (
        "Intro\n"
        ",Mkt-RF,SMB,HML,RMW,CMA,RF\n"
        "19630701, -0.67, -99.99, -0.33, -999, 0.16, 0.01\n"
        "19630702,  0.79,  -0.26,  0.26, -0.07, -999.0, 0.01\n"
    )
    df = parse_ken_french_table_csv(raw)
    assert math.isnan(float(df.loc["1963-07-01", "SMB"]))
    assert math.isnan(float(df.loc["1963-07-01", "RMW"]))
    assert math.isnan(float(df.loc["1963-07-02", "CMA"]))
    assert float(df.loc["1963-07-01", "Mkt-RF"]) == pytest.approx(-0.0067)


def test_parse_ken_french_table_rejects_empty_payload() -> None:
    with pytest.raises(ValueError):
        parse_ken_french_table_csv("No numeric rows here\n,A,B\n")


def test_assemble_factor_lab_dataset_aligns_and_computes_legs() -> None:
    dates_ff5 = ["1963-07-01", "1963-07-02"]
    dates_mom = ["1963-06-28", "1963-07-01", "1963-07-02"]

    ff5 = pd.DataFrame(
        {
            "Mkt-RF": [0.01, -0.005],
            "SMB": [0.002, -0.001],
            "HML": [0.004, -0.002],
            "RMW": [0.003, 0.001],
            "CMA": [0.002, 0.003],
            "RF": [0.0001, 0.0001],
        },
        index=dates_ff5,
    )
    mom = pd.DataFrame({"Mom": [0.99, 0.006, -0.004]}, index=dates_mom)
    bm = pd.DataFrame(
        {
            "SMALL LoBM": [0.006, 0.002],
            "ME1 BM2": [0.008, 0.0],
            "SMALL HiBM": [0.010, 0.000],
            "BIG LoBM": [0.006, 0.002],
            "ME2 BM2": [0.008, 0.0],
            "BIG HiBM": [0.010, 0.000],
        },
        index=dates_ff5,
    )
    op = pd.DataFrame(
        {
            "SMALL LoOP": [0.007, 0.000],
            "ME1 OP2": [0.008, 0.0],
            "SMALL HiOP": [0.010, 0.001],
            "BIG LoOP": [0.007, 0.000],
            "ME2 OP2": [0.008, 0.0],
            "BIG HiOP": [0.010, 0.001],
        },
        index=dates_ff5,
    )
    # Note: CMA is Conservative (LoINV) minus Aggressive (HiINV)!
    inv = pd.DataFrame(
        {
            "SMALL LoINV": [0.010, 0.003],
            "ME1 INV2": [0.009, 0.0],
            "SMALL HiINV": [0.008, 0.000],
            "BIG LoINV": [0.010, 0.003],
            "ME2 INV2": [0.009, 0.0],
            "BIG HiINV": [0.008, 0.000],
        },
        index=dates_ff5,
    )
    prior = pd.DataFrame(
        {
            "SMALL LoPRIOR": [0.50, 0.004, 0.004],
            "ME1 PRIOR2": [0.50, 0.007, 0.0],
            "SMALL HiPRIOR": [0.50, 0.010, 0.000],
            "BIG LoPRIOR": [0.50, 0.004, 0.004],
            "ME2 PRIOR2": [0.50, 0.007, 0.0],
            "BIG HiPRIOR": [0.50, 0.010, 0.000],
        },
        index=dates_mom,
    )

    ds = assemble_factor_lab_dataset(ff5=ff5, mom=mom, bm=bm, op=op, inv=inv, prior=prior)
    assert list(ds.index) == ["1963-07-01", "1963-07-02"]
    assert float(ds.loc["1963-07-01", "mkt_total"]) == pytest.approx(0.0101)
    assert float(ds.loc["1963-07-01", "lo_val"]) == pytest.approx(0.010)
    assert float(ds.loc["1963-07-01", "short_val"]) == pytest.approx(0.006)
    assert float(ds.loc["1963-07-01", "lo_val"] - ds.loc["1963-07-01", "short_val"]) == pytest.approx(
        float(ds.loc["1963-07-01", "hml"])
    )
    assert float(ds.loc["1963-07-01", "lo_inv"]) == pytest.approx(0.010)
    assert float(ds.loc["1963-07-01", "short_inv"]) == pytest.approx(0.008)
    assert float(ds.loc["1963-07-01", "lo_inv"] - ds.loc["1963-07-01", "short_inv"]) == pytest.approx(
        float(ds.loc["1963-07-01", "cma"])
    )
    assert float(ds.loc["1963-07-01", "big_mom"]) == pytest.approx(0.010)
