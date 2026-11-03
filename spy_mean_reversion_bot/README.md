# SPY Mean Reversion Bot (Alpaca Paper Trading)

A production-grade, fault-tolerant, cash-only algorithmic trading system engineered in Python 3.11+ using the official `alpaca-py` SDK (`alpaca.trading` and `alpaca.data`).

---

## 1. System Architecture

```text
spy_mean_reversion_bot/
├── .env.example                 # Template for environment variables (NO real keys)
├── .gitignore                   # Ignore .env, *.log, state/, __pycache__/
├── requirements.txt             # Pinned dependencies: alpaca-py, pandas, numpy, python-dotenv, pytest, requests
├── README.md                    # Setup, verification, and operational runbook
├── config/
│   ├── __init__.py
│   └── settings.py              # Validated configuration loader & immutable dataclasses
├── core/
│   ├── __init__.py
│   ├── data_feed.py             # Historical & latest bar ingestion with IEX feed fallback
│   ├── indicators.py            # Vectorized Wilder's RSI, ATR, Z-Score, IBS, and Regime Filter
│   ├── strategy.py              # Statistical Mean-Reversion signal engine
│   ├── risk_engine.py           # Position sizing, ATR dynamic stops, Time Stop, and Circuit Breakers
│   ├── execution.py             # Idempotent order routing, limit-collar slippage control
│   └── state_manager.py         # Atomic JSON state persistence & CSV trade ledger
├── utils/
│   ├── __init__.py
│   ├── logger.py                # Rotating file logger + console handler
│   ├── retry.py                 # Exponential backoff decorator for network resilience
│   └── notifier.py              # Webhook alert dispatcher (Discord / Telegram)
├── backtest/
│   ├── __init__.py
│   └── walk_forward.py          # Out-of-sample backtester modeling spread & slippage
├── tests/
│   ├── __init__.py
│   ├── test_indicators.py       # Deterministic math verification for RSI, ATR, Z-score, IBS
│   └── test_risk_engine.py      # Kill-switch, daily drawdown, time-stop, and position size tests
└── main.py                      # Main event loop, graceful SIGINT/SIGTERM shutdown
```

---

## 2. Hard Security Guardrails & Cash-Only Constraints

1. **Stage 1 Paper Validation Lock**:
   - `TradingClient` is initialized strictly with `paper=True`.
   - `APCA_PAPER_MODE.lower() == "true"` is explicitly asserted at startup. If set to anything else, the system raises a `RuntimeError` and terminates immediately.
2. **Cash-Only Spot Rules**:
   - Trading asset: `SPY` (S&P 500 ETF).
   - Margin, short selling, options, and borrowing are strictly prohibited.
   - Purchasing power is calculated strictly as `min(account.cash, account.non_marginable_buying_power)`.
   - Sell orders are capped by the exact quantity held to prevent naked shorts.

---

## 3. Mathematical Models & Indicators

- **Wilder's RSI (14-period)**: Exact recursive exponential smoothing:
  $$\text{AvgGain}_t = \frac{\text{AvgGain}_{t-1} \times 13 + \text{Gain}_t}{14}, \quad \text{AvgLoss}_t = \frac{\text{AvgLoss}_{t-1} \times 13 + \text{Loss}_t}{14}$$
- **Average True Range (14-period)**: Wilder's smoothed True Range measuring dollar volatility.
- **Rolling Z-Score (20-period)**:
  $$Z_t = \frac{C_t - \mu_{20}}{\sigma_{20}}$$
- **Internal Bar Strength (IBS)**:
  $$\text{IBS}_t = \frac{C_t - L_t}{H_t - L_t} \quad (\text{if } H_t == L_t \implies 0.5)$$
- **Macro Regime Filter**:
  $$\text{close} \ge 0.98 \times \text{SMA}_{200} \quad \text{and} \quad \frac{\text{ATR}_{14}}{\text{close}} \le 0.015$$

### Deterministic Signal Hierarchy

1. **Priority 1 — Stop-Loss Exit (When Long)**:
   - Dynamic Volatility Stop: $\text{entry\_price} - (4.0 \times \text{entry\_ATR}_{14})$
   - Hard Catastrophe Floor: $\text{entry\_price} \times 0.98$ (max 2% drop)
   - Active Stop Price = $\max(\text{Dynamic Stop}, \text{Catastrophe Floor})$
   - Exit if $\text{current\_price} \le \text{Active Stop Price}$.
2. **Priority 2 — Time-Based Decay Stop (When Long)**:
   - Exit if $\text{bars\_held} \ge 35$ (5 full trading days of 7 hourly bars).
3. **Priority 3 — Mean-Reversion Profit Exit (When Long)**:
   - Exit if $\text{current\_price} \ge \text{entry\_price} + 1.5 \times \text{entry\_ATR}_{14}$ AND $(\text{RSI}_{14} \ge 55.0 \text{ OR } Z_{20} \ge 0.5)$.
4. **Priority 4 — Long Entry Signal (When Flat)**:
   - $\text{RSI}_{14} < 38.0$ AND $Z_{20} < -1.15$ AND $\text{IBS} \le 0.30$ AND $\text{close} \ge 0.98 \times \text{SMA}_{200}$ AND Regime Filter is True.

---

## 4. Risk Engine & Kill Switches

- **Volatility Sizing**:
  $$\text{max\_risk\_dollars} = \text{account\_equity} \times 0.01$$
  $$\text{risk\_per\_share} = \text{entry\_price} - \text{active\_stop\_price}$$
  $$\text{shares} = \min\left(\frac{\text{max\_risk\_dollars}}{\text{risk\_per\_share}}, \frac{0.95 \times \text{available\_cash}}{\text{entry\_price}}\right)$$
  Shares are rounded down to 4 decimal places (`floor(shares * 10000) / 10000.0`).
- **Daily Loss Circuit Breaker (3.0% Intraday)**:
  - If $(\text{last\_equity} - \text{current\_equity}) / \text{last\_equity} \ge 0.03$: cancels orders, liquidates positions, locks trading for the rest of the day.
- **Total Drawdown Kill Switch (10.0% High-Water Mark)**:
  - If $(\text{peak\_equity} - \text{current\_equity}) / \text{peak\_equity} \ge 0.10$: sets `"kill_switch_engaged": true` in `state/bot_state.json`, liquidates positions, sends alert, and exits with code 1.
  - Startup check refuses to run while `kill_switch_engaged` is active.

---

## 5. Quickstart & Installation

### Step 1: Environment Setup

```bash
cd /Users/jimmjaudian/.gemini/antigravity/scratch/spy_mean_reversion_bot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### Step 2: Configure Credentials

Copy `.env.example` to `.env` and fill in your Alpaca Paper Trading keys:

```bash
cp .env.example .env
```

Edit `.env`:
```ini
APCA_API_KEY_ID=PK********************
APCA_API_SECRET_KEY=****************************************
APCA_PAPER_MODE=true
ALERT_WEBHOOK_URL=https://discord.com/api/webhooks/...
```

### Step 3: Run the Verification Test Suite

```bash
pytest tests/ -v
```

### Step 4: Run the Walk-Forward Backtester

```bash
python3 -m backtest.walk_forward
```

### Step 5: Start the Bot

```bash
python3 main.py
```

To stop gracefully, send `Ctrl+C` (SIGINT) or `kill <pid>` (SIGTERM).
