"""Kenneth French Data Library loader and 2x3 leg assembler for Study No. 1.

Zero API keys required. Strictly an empirical factor research module
(burns ZERO strategy trials in v3/TRIAL_LEDGER.json).
"""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

KEN_FRENCH_BASE_URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"

KEN_FRENCH_FILES: dict[str, str] = {
    "ff5": "F-F_Research_Data_5_Factors_2x3_daily_CSV.zip",
    "mom": "F-F_Momentum_Factor_daily_CSV.zip",
    "bm_2x3": "6_Portfolios_2x3_daily_CSV.zip",
    "op_2x3": "6_Portfolios_ME_OP_2x3_daily_CSV.zip",
    "inv_2x3": "6_Portfolios_ME_INV_2x3_daily_CSV.zip",
    "prior_2x3": "6_Portfolios_ME_Prior_12_2_daily_CSV.zip",
}

MISSING_SENTINELS = {-99.99, -999.0}


def _is_missing_sentinel(val: float) -> bool:
    return any(abs(val - s) < 1e-6 for s in MISSING_SENTINELS)


def parse_ken_french_table_csv(csv_text: str) -> pd.DataFrame:
    """Parse the FIRST (value-weighted) daily table from a Ken French CSV payload.

    Stops cleanly at the end of the first numeric date block so subsequent sections
    (Equal-Weighted Returns, Number of Firms, Firm Size, Copyright) are never mixed in.
    Converts percentages to decimal returns and Ken French missing sentinels to NaN.
    """
    lines = csv_text.splitlines()
    header_idx: int | None = None
    for i in range(len(lines) - 1):
        line = lines[i]
        next_stripped = lines[i + 1].strip()
        if (
            line.lstrip().startswith(",")
            and len(next_stripped) >= 8
            and next_stripped[:8].isdigit()
        ):
            header_idx = i
            break

    if header_idx is None:
        raise ValueError("Could not locate header and daily YYYYMMDD data block in Ken French CSV")

    cols = [c.strip() for c in lines[header_idx].split(",")[1:]]
    if not cols or any(not c for c in cols):
        raise ValueError(f"Malformed header columns in Ken French CSV: {lines[header_idx]!r}")

    dates: list[str] = []
    data_rows: list[list[float]] = []

    for raw_line in lines[header_idx + 1 :]:
        s = raw_line.strip()
        if not s or len(s) < 8 or not s[:8].isdigit():
            break
        parts = [p.strip() for p in s.split(",")]
        if len(parts) < 1 + len(cols):
            continue
        d_raw = parts[0]
        date_iso = f"{d_raw[:4]}-{d_raw[4:6]}-{d_raw[6:8]}"
        parsed_vals: list[float] = []
        for token in parts[1 : 1 + len(cols)]:
            v = float(token)
            parsed_vals.append(float("nan") if _is_missing_sentinel(v) else v / 100.0)
        dates.append(date_iso)
        data_rows.append(parsed_vals)

    if not dates:
        raise ValueError("No valid daily rows parsed from Ken French CSV")

    df = pd.DataFrame(data_rows, index=dates, columns=cols, dtype=float)
    df = df[~df.index.duplicated(keep="first")].sort_index()
    df.index.name = "date"
    return df


def _read_first_csv_from_zip(raw_zip: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        names = zf.namelist()
        if not names:
            raise ValueError("Empty ZIP archive")
        return zf.read(names[0]).decode("utf-8", errors="replace")


def load_or_fetch_ken_french_tables(
    cache_dir: Path,
    force_refresh: bool = False,
    timeout: int = 30,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict[str, Any]]]:
    """Load cached Ken French ZIPs from `cache_dir` or fetch them from Dartmouth."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    tables: dict[str, pd.DataFrame] = {}
    provenance: dict[str, dict[str, Any]] = {}

    session = requests.Session()
    for key, filename in KEN_FRENCH_FILES.items():
        zip_path = cache_dir / filename
        url = KEN_FRENCH_BASE_URL + filename
        if zip_path.exists() and not force_refresh:
            raw_bytes = zip_path.read_bytes()
        else:
            resp = session.get(url, timeout=timeout)
            resp.raise_for_status()
            raw_bytes = resp.content
            zip_path.write_bytes(raw_bytes)

        df = parse_ken_french_table_csv(_read_first_csv_from_zip(raw_bytes))
        tables[key] = df
        provenance[key] = {
            "filename": filename,
            "url": url,
            "sha256": hashlib.sha256(raw_bytes).hexdigest(),
            "rows": int(len(df)),
            "first_date": str(df.index[0]),
            "last_date": str(df.index[-1]),
            "columns": list(df.columns),
        }

    return tables, provenance


def assemble_factor_lab_dataset(
    ff5: pd.DataFrame,
    mom: pd.DataFrame,
    bm: pd.DataFrame,
    op: pd.DataFrame,
    inv: pd.DataFrame,
    prior: pd.DataFrame,
) -> pd.DataFrame:
    """Align FF5, Mom, and the four 2x3 bivariate sort tables on common dates.

    Returns a DataFrame containing:
    - Published L/S factors + market + RF: `mkt_rf`, `mkt_total`, `smb`, `hml`, `rmw`, `cma`, `mom`, `rf`
    - Long-only 50/50 Size-neutral factor legs (total returns): `lo_val`, `lo_prof`, `lo_inv`, `lo_mom`
    - Large-cap-only long corners: `big_val`, `big_prof`, `big_inv`, `big_mom`
    - Short legs (50/50 Size-neutral): `short_val`, `short_prof`, `short_inv`, `short_mom`
    """
    common_idx = (
        ff5.index.intersection(mom.index)
        .intersection(bm.index)
        .intersection(op.index)
        .intersection(inv.index)
        .intersection(prior.index)
        .sort_values()
    )
    if len(common_idx) == 0:
        raise ValueError("No overlapping dates across Ken French factor and 2x3 portfolio tables")

    ff5_a = ff5.loc[common_idx]
    mom_a = mom.loc[common_idx]
    bm_a = bm.loc[common_idx]
    op_a = op.loc[common_idx]
    inv_a = inv.loc[common_idx]
    pr_a = prior.loc[common_idx]

    out = pd.DataFrame(index=common_idx)
    out.index.name = "date"

    out["mkt_rf"] = ff5_a["Mkt-RF"].astype(float)
    out["rf"] = ff5_a["RF"].astype(float)
    out["mkt_total"] = out["mkt_rf"] + out["rf"]
    out["smb"] = ff5_a["SMB"].astype(float)
    out["hml"] = ff5_a["HML"].astype(float)
    out["rmw"] = ff5_a["RMW"].astype(float)
    out["cma"] = ff5_a["CMA"].astype(float)
    out["mom"] = mom_a["Mom"].astype(float)

    # Long-only 50/50 Small + Big factor corners (exact long legs of the 2x3 factors)
    out["lo_val"] = 0.5 * (bm_a["SMALL HiBM"] + bm_a["BIG HiBM"])
    out["short_val"] = 0.5 * (bm_a["SMALL LoBM"] + bm_a["BIG LoBM"])
    out["big_val"] = bm_a["BIG HiBM"].astype(float)

    out["lo_prof"] = 0.5 * (op_a["SMALL HiOP"] + op_a["BIG HiOP"])
    out["short_prof"] = 0.5 * (op_a["SMALL LoOP"] + op_a["BIG LoOP"])
    out["big_prof"] = op_a["BIG HiOP"].astype(float)

    # CMA = Conservative (LoINV) minus Aggressive (HiINV)
    out["lo_inv"] = 0.5 * (inv_a["SMALL LoINV"] + inv_a["BIG LoINV"])
    out["short_inv"] = 0.5 * (inv_a["SMALL HiINV"] + inv_a["BIG HiINV"])
    out["big_inv"] = inv_a["BIG LoINV"].astype(float)

    out["lo_mom"] = 0.5 * (pr_a["SMALL HiPRIOR"] + pr_a["BIG HiPRIOR"])
    out["short_mom"] = 0.5 * (pr_a["SMALL LoPRIOR"] + pr_a["BIG LoPRIOR"])
    out["big_mom"] = pr_a["BIG HiPRIOR"].astype(float)

    if out.isna().any().any():
        bad_cols = out.columns[out.isna().any()].tolist()
        raise ValueError(f"Aligned factor dataset contains NaNs in columns: {bad_cols}")

    return out
