"""Deterministic Bybit USDT perpetual intraday strategy.

This strategy uses completed 15m candles for entries and completed 1h candles
for regime confirmation. It is a conservative baseline, not a profitability
claim and not an ML model.
"""
from datetime import datetime, timedelta

from pandas import DataFrame
import talib.abstract as ta

from freqtrade.persistence import Trade
from freqtrade.strategy import IStrategy, informative


class IntradayTrendRegime(IStrategy):
    INTERFACE_VERSION = 3

    timeframe = "15m"
    can_short = True
    startup_candle_count = 200
    process_only_new_candles = True
    position_adjustment_enable = False
    use_exit_signal = True
    exit_profit_only = False
    trailing_stop = False

    # Hard price-move stop; Freqtrade places the protective stop on Bybit.
    stoploss = -0.02
    minimal_roi = {"0": 0.025}

    @informative("1h")
    def populate_indicators_1h(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_slow"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        return dataframe

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["ema_fast"] = ta.EMA(dataframe, timeperiod=20)
        dataframe["ema_slow"] = ta.EMA(dataframe, timeperiod=50)
        dataframe["rsi"] = ta.RSI(dataframe, timeperiod=14)
        dataframe["adx"] = ta.ADX(dataframe, timeperiod=14)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        dataframe["atr_pct"] = dataframe["atr"] / dataframe["close"]
        dataframe["volume_mean"] = dataframe["volume"].rolling(20).mean()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        liquid_and_orderly = (
            (dataframe["volume"] > 0)
            & (dataframe["volume"] > dataframe["volume_mean"] * 1.2)
            & (dataframe["adx"] >= 18)
            & (dataframe["atr_pct"] > 0)
            & (dataframe["atr_pct"] <= 0.012)
        )

        long_condition = (
            liquid_and_orderly
            & (dataframe["ema_fast"] > dataframe["ema_slow"])
            & (dataframe["close"] > dataframe["ema_fast"])
            & (dataframe["close"].shift(1) <= dataframe["ema_fast"].shift(1))
            & (dataframe["rsi"] >= 50)
            & (dataframe["rsi"] <= 70)
            & (dataframe["ema_fast_1h"] > dataframe["ema_slow_1h"])
            & (dataframe["adx_1h"] >= 18)
        )
        dataframe.loc[long_condition, ["enter_long", "enter_tag"]] = (
            1,
            "intraday_trend_pullback_long",
        )

        short_condition = (
            liquid_and_orderly
            & (dataframe["ema_fast"] < dataframe["ema_slow"])
            & (dataframe["close"] < dataframe["ema_fast"])
            & (dataframe["close"].shift(1) >= dataframe["ema_fast"].shift(1))
            & (dataframe["rsi"] >= 30)
            & (dataframe["rsi"] <= 50)
            & (dataframe["ema_fast_1h"] < dataframe["ema_slow_1h"])
            & (dataframe["adx_1h"] >= 18)
        )
        dataframe.loc[short_condition, ["enter_short", "enter_tag"]] = (
            1,
            "intraday_trend_pullback_short",
        )
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        exit_long = (
            (dataframe["close"] < dataframe["ema_fast"])
            & (dataframe["rsi"] < 48)
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[exit_long, ["exit_long", "exit_tag"]] = (1, "intraday_trend_lost")

        exit_short = (
            (dataframe["close"] > dataframe["ema_fast"])
            & (dataframe["rsi"] > 52)
            & (dataframe["volume"] > 0)
        )
        dataframe.loc[exit_short, ["exit_short", "exit_tag"]] = (1, "intraday_trend_lost")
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
        # Keep the first Futures Demo deployment unleveraged.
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
        # 12 x 15m candles = a hard three-hour intraday holding horizon.
        if current_time - trade.open_date_utc >= timedelta(hours=3):
            return "intraday_time_stop"
        return None
