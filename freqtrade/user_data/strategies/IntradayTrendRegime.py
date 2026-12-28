"""Simple deterministic intraday EMA strategy for Bybit Demo USDT perpetuals.

A deliberately small baseline: 15-minute EMA crossover with an RSI filter.
This is not an ML model and makes no profitability claim.
"""
from datetime import datetime
from typing import ClassVar

from pandas import DataFrame
import talib.abstract as ta

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy


class IntradayEma(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "15m"
    can_short = True
    startup_candle_count = 60
    process_only_new_candles = True
    position_adjustment_enable = False

    stoploss = -0.02
    minimal_roi: ClassVar[dict[str, float]] = {"0": 0.025}
    trailing_stop = False

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_slow"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        long_entry = (
            (dataframe["ema_fast"] > dataframe["ema_slow"])
            & (dataframe["ema_fast"].shift(1) <= dataframe["ema_slow"].shift(1))
            & (dataframe["rsi"] > 50)
            & (dataframe["volume"] > 0)
        )
        short_entry = (
            (dataframe["ema_fast"] < dataframe["ema_slow"])
            & (dataframe["ema_fast"].shift(1) >= dataframe["ema_slow"].shift(1))
            & (dataframe["rsi"] < 50)
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[long_entry, ["enter_long", "enter_tag"]] = (1, "ema_cross_long")
        dataframe.loc[short_entry, ["enter_short", "enter_tag"]] = (1, "ema_cross_short")
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        exit_long = (
            (dataframe["ema_fast"] < dataframe["ema_slow"])
            & (dataframe["ema_fast"].shift(1) >= dataframe["ema_slow"].shift(1))
            & (dataframe["volume"] > 0)
        )
        exit_short = (
            (dataframe["ema_fast"] > dataframe["ema_slow"])
            & (dataframe["ema_fast"].shift(1) <= dataframe["ema_slow"].shift(1))
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[exit_long, ["exit_long", "exit_tag"]] = (1, "ema_cross_exit")
        dataframe.loc[exit_short, ["exit_short", "exit_tag"]] = (1, "ema_cross_exit")
        return dataframe

    def leverage(
        self,
        pair: str,
        current_time: datetime,
        current_rate: float,
        proposed_leverage: float,
        max_leverage: float,
        entry_tag: str | None,
        side: str,
        **kwargs,
    ) -> float:
        return 1.0

    def custom_exit(
        self,
        pair: str,
        trade: Trade,
        current_time: datetime,
        current_rate: float,
        current_profit: float,
        **kwargs,
    ) -> str | None:
        # Keep trades intraday: close after four hours at most.
        if (current_time - trade.open_date_utc).total_seconds() >= 4 * 60 * 60:
            return "intraday_time_limit"
        return None
