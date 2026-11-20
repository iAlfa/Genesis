# Data Integrity & Forensic Verification Report: SPY & SHY Daily Series

**Dataset Source**: `Yahoo via yfinance`  
**yfinance Version**: `1.8.0`  
**Machine Metrics File**: [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)  
**Dataset Manifest**: [`v2/data/MANIFEST.json`](file:///home/antigravity/iAlfa/Genesis/v2/data/MANIFEST.json)  
**Audit Executed (UTC)**: `2026-11-06T18:54:00.684977+00:00`  
**Scope Boundary**: Strict data hygiene, SHA256 cryptographic verification, and independent adjusted price reconstruction. Zero strategy or signal logic.

---

## 1. Dataset Manifest & Boundary Dates

All figures below are recorded in [`v2/data/MANIFEST.json`](file:///home/antigravity/iAlfa/Genesis/v2/data/MANIFEST.json) and [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json).

| Ticker | Series Type | File Name | First Date | Last Date | Row Count | SHA256 Checksum |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **SPY** | Raw + Actions | `spy_daily_raw.csv` | `1993-01-29` | `2026-11-05` | **`8501`** | `093160977ab5fea41c13f8132788635dca32657597003c10715c27e380b40d94` |
| **SPY** | Adjusted | `spy_daily_adj.csv` | `1993-01-29` | `2026-11-05` | **`8501`** | `1677615cea69692646410e1503aea23061dde4952906347a818f8089838710bd` |
| **SHY** | Raw + Actions | `shy_daily_raw.csv` | `2002-07-30` | `2026-11-05` | **`6108`** | `a23a5b4038981a163259c27b996d8fb05dfcea744e4e4243d8c8acf53595bb4b` |
| **SHY** | Adjusted | `shy_daily_adj.csv` | `2002-07-30` | `2026-11-05` | **`6108`** | `ae521e42ef054f462abe22cbdc5c8534551d0db16dc8cede61fa40da12804ab0` |

* **SPY Action Totals**: Cumulative dividends = `$113.3750` (Field: `tickers.SPY.dividends_sum`); Stock splits = `0.0` (Field: `tickers.SPY.stock_splits_sum`).
* **SHY Action Totals**: Cumulative dividends = `$38.3400` (Field: `tickers.SHY.dividends_sum`); Stock splits = `0.0` (Field: `tickers.SHY.stock_splits_sum`).

---

## 2. Calendar Hygiene & Missing Business Days

Exchange calendar evaluation performed using the official `pandas_market_calendars` library (calendar: `NYSE`).

| Metric | SPY | SHY | Source Field |
| :--- | :--- | :--- | :--- |
| **Calendar Business Days (Mon–Fri)** | `8810` | `6333` | `tickers.<T>.calendar_business_days_count` |
| **Missing Calendar Business Days** | `309` | `225` | `tickers.<T>.missing_calendar_business_days_count` |
| **NYSE Scheduled Trading Days** | `8501` | `6108` | `tickers.<T>.nyse_scheduled_trading_days_count` |
| **Missing Scheduled NYSE Sessions** | **`0`** | **`0`** | `tickers.<T>.missing_nyse_scheduled_trading_days_count` |
| **Extra / Unscheduled Sessions** | **`0`** | **`0`** | `tickers.<T>.extra_nyse_dates` |

---

## 3. Data Integrity & Anomaly Audit

| Integrity Check | SPY Status | SHY Status | Verified Safe? | Source Field |
| :--- | :--- | :--- | :--- | :--- |
| **Duplicate Dates** | `0` duplicates | `0` duplicates | **YES** | `tickers.<T>.duplicate_dates_count` |
| **Non-Positive Raw Prices** ($\le 0$) | `0` instances | `0` instances | **YES** | `tickers.<T>.non_positive_prices_raw_count` |
| **Non-Positive Adj Prices** ($\le 0$) | `0` instances | `0` instances | **YES** | `tickers.<T>.non_positive_prices_adj_count` |
| **Negative Volume** ($< 0$) | `0` instances | `0` instances | **YES** | `tickers.<T>.non_positive_volume_raw_count` |
| **Daily Price Moves $> \pm 10\%$ (Adj Close)** | **`4`** events | **`0`** events | **VERIFIED** | `tickers.<T>.daily_moves_over_10pct_count` |

---

## 4. Extreme Volatility Audit: Daily Moves Over 10% (Saved Adjusted Close)

Daily return definition: $|(Close^{adj}_t / Close^{adj}_{t-1}) - 1| > 10\%$.

### SPY Extreme Sessions (`4` Events)
Source field: `tickers.SPY.daily_moves_over_10pct_events` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

| Date | Prior Date | Prior Close | Close | Change (%) | Direction |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `2008-10-13` | `2008-10-10` | `$63.8750` | `$73.1495` | **`+14.52%`** | `UP` |
| `2008-10-28` | `2008-10-27` | `$60.5910` | `$67.6714` | **`+11.69%`** | `UP` |
| `2020-03-16` | `2020-03-13` | `$244.8823` | `$218.0863` | **`-10.94%`** | `DOWN` |
| `2025-04-09` | `2025-04-08` | `$488.3791` | `$539.6683` | **`+10.50%`** | `UP` |

### SHY Extreme Sessions (`0` Events)
Source field: `tickers.SHY.daily_moves_over_10pct_events` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

* **`0`** instances observed across all `6108` sessions.

---

## 5. Independent Adjustment Reconstruction & Reconciliation

An independent reconstruction was computed directly from `close`, `dividends`, and `stock_splits`.

$$	ext{Factor}_i = \frac{1}{	ext{Split}_i} \times \left(1 - \frac{	ext{Div}_i}{	ext{Close}_{i-1}}\right)$$
$$	ext{AdjClose}_t = 	ext{Close}_t \times \prod_{i > t} 	ext{Factor}_i$$

> [!NOTE]
> **Methodology Disclosure**: Independent reconstruction proves internal mathematical consistency with Yahoo Finance's recorded dividend and split tables. It does not independently verify that the underlying dividend amounts are historically correct against official fund accounting statements.

### Independent Reconstruction vs. Downloaded Adjusted Close
Source fields under `tickers.<T>.independent_adjustment_check` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json):

| Metric | SPY | SHY | Source Field |
| :--- | :--- | :--- | :--- |
| **Max Absolute Difference** | **`$0.000165`** | **`$0.000097`** | `tickers.<T>.independent_adjustment_check.max_abs_diff_dollars` |
| **Max Difference Date** | `2019-11-11` | `2012-03-27` | `tickers.<T>.independent_adjustment_check.max_abs_diff_date` |
| **Mean Absolute Difference** | `$0.000023` | `$0.000017` | `tickers.<T>.independent_adjustment_check.mean_abs_diff_dollars` |
| **Tolerance Threshold** | `<= $0.001` | `<= $0.001` | `tickers.<T>.independent_adjustment_check.tolerance_dollars` |
| **Within Tolerance Status** | **`True`** | **`True`** | `tickers.<T>.independent_adjustment_check.within_tolerance` |

### Sample Independent Reconstruction: SPY
Source field: `tickers.SPY.independent_adjustment_check.sample_reconstructed_comparisons` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

| Date | Raw Close | Dividend | Downloaded Adj Close | Reconstructed Adj Close | Absolute Difference |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `1993-01-29` | `$43.9375` | `$0.0000` | `$24.0535` | `$24.0535` | `$0.000005` |
| `2001-06-29` | `$122.6000` | `$0.0000` | `$77.8675` | `$77.8675` | `$0.000010` |
| `2009-12-11` | `$111.1100` | `$0.0000` | `$82.2733` | `$82.2734` | `$0.000041` |
| `2018-05-23` | `$273.3600` | `$0.0000` | `$240.3482` | `$240.3482` | `$0.000026` |
| `2026-11-05` | `$733.0000` | `$0.0000` | `$733.0000` | `$733.0000` | `$0.000000` |

### Sample Independent Reconstruction: SHY
Source field: `tickers.SHY.independent_adjustment_check.sample_reconstructed_comparisons` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

| Date | Raw Close | Dividend | Downloaded Adj Close | Reconstructed Adj Close | Absolute Difference |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `2002-07-30` | `$81.0100` | `$0.0000` | `$50.8714` | `$50.8714` | `$0.000007` |
| `2008-08-21` | `$83.1400` | `$0.0000` | `$62.4689` | `$62.4688` | `$0.000046` |
| `2014-09-16` | `$84.5300` | `$0.0000` | `$67.9731` | `$67.9731` | `$0.000024` |
| `2020-10-08` | `$86.4200` | `$0.0000` | `$74.5615` | `$74.5615` | `$0.000019` |
| `2026-11-05` | `$81.6700` | `$0.0000` | `$81.6700` | `$81.6700` | `$0.000000` |

---

## 6. Downloaded Adjusted vs. Raw Close Reconciliation

Source fields under `tickers.<T>.adjusted_vs_raw` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json):

| Metric | SPY | SHY | Source Field |
| :--- | :--- | :--- | :--- |
| **Does Adj Differ from Raw?** | **`True`** | **`True`** | `tickers.<T>.adjusted_vs_raw.differs` |
| **Bars Differing ($> \$0.0001$)** | `8466` / `8501` (`99.5883%`) | `6061` / `6108` (`99.2305%`) | `tickers.<T>.adjusted_vs_raw.bars_differing_count`, `bars_differing_pct` |
| **Max Absolute Dollar Difference** | **`$57.3330`** on `2000-03-24` | **`$30.4525`** on `2002-09-30` | `tickers.<T>.adjusted_vs_raw.max_abs_diff_dollars`, `max_abs_diff_date` |
| **Mean Absolute Dollar Difference** | `$30.8915` | `$16.4907` | `tickers.<T>.adjusted_vs_raw.mean_abs_diff_dollars` |

### Sample Price Reconciliation: SPY
Source field: `tickers.SPY.adjusted_vs_raw.sample_comparisons` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

| Date | Raw Close | Adjusted Close | Dollar Difference | Percent Difference |
| :--- | :--- | :--- | :--- | :--- |
| `1993-01-29` | `$43.9375` | `$24.0535` | `$19.8840` | `45.26%` |
| `2001-06-29` | `$122.6000` | `$77.8675` | `$44.7325` | `36.49%` |
| `2009-12-11` | `$111.1100` | `$82.2733` | `$28.8367` | `25.95%` |
| `2018-05-23` | `$273.3600` | `$240.3482` | `$33.0118` | `12.08%` |
| `2026-11-05` | `$733.0000` | `$733.0000` | `$0.0000` | `0.00%` |

### Sample Price Reconciliation: SHY
Source field: `tickers.SHY.adjusted_vs_raw.sample_comparisons` in [`v2/integrity_metrics.json`](file:///home/antigravity/iAlfa/Genesis/v2/integrity_metrics.json)

| Date | Raw Close | Adjusted Close | Dollar Difference | Percent Difference |
| :--- | :--- | :--- | :--- | :--- |
| `2002-07-30` | `$81.0100` | `$50.8714` | `$30.1386` | `37.20%` |
| `2008-08-21` | `$83.1400` | `$62.4689` | `$20.6711` | `24.86%` |
| `2014-09-16` | `$84.5300` | `$67.9731` | `$16.5569` | `19.59%` |
| `2020-10-08` | `$86.4200` | `$74.5615` | `$11.8585` | `13.72%` |
| `2026-11-05` | `$81.6700` | `$81.6700` | `$0.0000` | `0.00%` |

---

## 7. Audit Verdict & Guardrail Compliance

1. **Cryptographic Integrity**: SHA256 checksums computed and locked in `v2/data/MANIFEST.json`.
2. **Adjustment Verification**: Independently reconstructed adjusted prices match downloaded adjusted series within floating-point precision ($0.000165 for SPY, $0.000097 for SHY, both <= $0.001 tolerance threshold).
3. **Data Quality**: 0 missing NYSE sessions, 0 duplicate dates, 0 non-positive prices, 0 negative volumes.
4. **Traceability**: Every figure cited in this report is produced by `v2/generate_integrity_report.py` and saved to `v2/integrity_metrics.json`.
5. **Neutrality**: Zero subjective event commentary or historical narratives included.
