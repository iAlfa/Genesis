"""Market data ingestion module utilizing alpaca-py with IEX feed fallback."""

from __future__ import annotations

import datetime
import logging
from typing import Dict, Optional

import pandas as pd
from alpaca.data.enums import DataFeed
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest, StockLatestQuoteRequest
from alpaca.data.timeframe import TimeFrame

from utils.retry import retry_with_backoff

logger = logging.getLogger("spy_bot.data_feed")


class DataFeedManager:
    """Encapsulates historical and real-time market data ingestion via alpaca-py."""

    def __init__(self, data_client: StockHistoricalDataClient, default_feed: DataFeed = DataFeed.IEX):
        self.data_client = data_client
        self.default_feed = default_feed

    @retry_with_backoff(max_retries=3, initial_delay=1.0, backoff_factor=2.0)
    def fetch_historical_bars(
        self,
        symbol: str = "SPY",
        timeframe: TimeFrame = TimeFrame.Hour,
        limit: int = 250,
        end_time: Optional[datetime.datetime] = None,
    ) -> pd.DataFrame:
        """Fetch historical bars ending at current or specified time using DataFeed.IEX.

        Args:
            symbol: Ticker symbol (e.g. 'SPY').
            timeframe: Alpaca TimeFrame (default: TimeFrame.Hour).
            limit: Number of bars to retrieve (minimum 250 recommended for SMA-200 warmup).
            end_time: End timestamp in UTC (defaults to current UTC time).

        Returns:
            pd.DataFrame: Cleaned OHLCV dataframe indexed by UTC timestamp.
        """
        if end_time is None:
            end_time = datetime.datetime.now(datetime.timezone.utc)

        # Approximate days to request enough bars
        # SPY trades ~7 hours/day, 250 bars is ~36 trading days; give ~60 calendar days buffer
        days_buffer = max(60, int((limit / 6.5) * 1.8))
        start_time = end_time - datetime.timedelta(days=days_buffer)

        # Try default feed (DataFeed.IEX) first, fallback to DataFeed.SIP if necessary
        feeds_to_try = [self.default_feed]
        if self.default_feed != DataFeed.SIP:
            feeds_to_try.append(DataFeed.SIP)

        last_error = None
        for feed in feeds_to_try:
            try:
                logger.debug("Requesting %s bars for %s from %s using feed %s", limit, symbol, start_time, feed)
                request_params = StockBarsRequest(
                    symbol_or_symbols=symbol,
                    timeframe=timeframe,
                    start=start_time,
                    end=end_time,
                    feed=feed,
                )
                bars_response = self.data_client.get_stock_bars(request_params)
                df = bars_response.df

                if df.empty:
                    logger.warning("Empty bars returned for %s with feed %s", symbol, feed)
                    continue

                # MultiIndex handling if returned with symbol level
                if isinstance(df.index, pd.MultiIndex):
                    if symbol in df.index.levels[0]:
                        df = df.xs(symbol, level=0)
                    else:
                        df = df.droplevel(0)

                df = df.sort_index()
                # Keep standard columns
                required_cols = ["open", "high", "low", "close", "volume"]
                available_cols = [c for c in required_cols if c in df.columns]
                df = df[available_cols].copy()

                # Ensure index is datetime with timezone
                if df.index.tz is None:
                    df.index = df.index.tz_localize("UTC")
                else:
                    df.index = df.index.tz_convert("UTC")

                # Slice to the requested limit if we got more
                if len(df) > limit:
                    df = df.iloc[-limit:].copy()

                logger.info("Successfully fetched %d %s bars for %s via feed %s", len(df), timeframe, symbol, feed)
                return df

            except Exception as exc:
                logger.warning("Data fetch attempt failed with feed %s: %s", feed, exc)
                last_error = exc

        raise RuntimeError(f"Failed to fetch historical bars for {symbol} after trying feeds: {last_error}")

    @retry_with_backoff(max_retries=3, initial_delay=0.5, backoff_factor=2.0)
    def fetch_latest_quote(self, symbol: str = "SPY") -> Dict[str, float]:
        """Fetch real-time top-of-book bid and ask quote.

        Args:
            symbol: Ticker symbol.

        Returns:
            Dict[str, float]: Dict with bid_price, ask_price, mid_price, spread, spread_pct.
        """
        request_params = StockLatestQuoteRequest(symbol_or_symbols=symbol, feed=self.default_feed)
        quotes = self.data_client.get_stock_latest_quote(request_params)

        if symbol not in quotes:
            raise ValueError(f"No quote returned for symbol {symbol}")

        quote = quotes[symbol]
        bid = float(quote.bid_price)
        ask = float(quote.ask_price)

        if ask <= 0.0 or bid <= 0.0:
            raise ValueError(f"Invalid non-positive quote received: bid={bid}, ask={ask}")

        spread = round(ask - bid, 4)
        mid = round((bid + ask) / 2.0, 4)
        spread_pct = round(spread / ask, 6)

        return {
            "bid_price": bid,
            "ask_price": ask,
            "mid_price": mid,
            "spread": spread,
            "spread_pct": spread_pct,
        }
