#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Trade Visualizer for Quantum Terminal Pro.

Generates market context charts that can be used by a bot, a scheduled report,
or a dashboard integration:

0. BTC trend direction with EMA + RSI
1. BTC dominance
2. Total crypto market cap
3. Fear & Greed index
4. Funding rate, when an exchange object is provided
5. Order book imbalance, when an exchange object is provided

The module is intentionally optional. Importing it does not start network calls
or Telegram delivery.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from queue import Queue
from typing import Any, Optional

from dotenv import load_dotenv

load_dotenv()

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import requests

logger = logging.getLogger("quantum_terminal.trade_visualizer")

TELEGRAM_TOKEN = os.getenv("SNIPER_TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("SNIPER_TELEGRAM_CHAT_ID", "")
TELEGRAM_TOKEN_EN = os.getenv("SNIPER_TELEGRAM_TOKEN_EN", "")
TELEGRAM_CHAT_ID_EN = os.getenv("SNIPER_TELEGRAM_CHAT_ID_EN", "")

plt.style.use("dark_background")

COLORS = {
    "btc_dom": "#f7931a",
    "total_mcap": "#2ecc71",
    "fear_greed": "#ff6b6b",
    "funding": "#ff6b6b",
    "imbalance": "#4ecdc4",
}


class TradeVisualizer:
    """Generate market context charts and optionally queue Telegram delivery."""

    def __init__(self, output_dir: str | Path = "./trade_charts"):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._telegram_queue: Queue[tuple[str, str, str]] = Queue()
        self._start_telegram_worker()

    def _start_telegram_worker(self) -> None:
        def worker() -> None:
            while True:
                try:
                    chart_path, caption_tr, caption_en = self._telegram_queue.get(timeout=1)
                    self._send_to_telegram(chart_path, caption_tr, caption_en)
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def _send_to_telegram(self, chart_path: str, caption_tr: str, caption_en: str) -> None:
        self._send_photo(TELEGRAM_TOKEN, TELEGRAM_CHAT_ID, chart_path, caption_tr)
        self._send_photo(TELEGRAM_TOKEN_EN, TELEGRAM_CHAT_ID_EN, chart_path, caption_en)

    @staticmethod
    def _send_photo(token: str, chat_id: str, chart_path: str, caption: str) -> None:
        if not token or not chat_id:
            return
        try:
            url = f"https://api.telegram.org/bot{token}/sendPhoto"
            with open(chart_path, "rb") as f:
                response = requests.post(
                    url,
                    data={"chat_id": chat_id, "caption": caption[:1024]},
                    files={"photo": f},
                    timeout=30,
                )
            response.raise_for_status()
        except Exception as exc:
            logger.error("Telegram send error: %s", exc)

    def _chart_path(self, prefix: str) -> str:
        return str(self.output_dir / f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")

    @staticmethod
    def _style_axes(*axes: Any) -> None:
        for ax in axes:
            ax.set_facecolor("#0d1117")
            ax.tick_params(colors="white")
            ax.grid(True, alpha=0.15)

    def fetch_btc_price_history(self, days: int = 60) -> pd.DataFrame:
        url = f"https://api.coingecko.com/api/v3/coins/bitcoin/market_chart?vs_currency=usd&days={days}"
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        prices = response.json().get("prices", [])
        df = pd.DataFrame(
            {
                "timestamp": [datetime.fromtimestamp(item[0] / 1000) for item in prices],
                "close": [float(item[1]) for item in prices],
            }
        )
        if df.empty:
            return df

        df["ema_9"] = df["close"].ewm(span=9, adjust=False).mean()
        df["ema_21"] = df["close"].ewm(span=21, adjust=False).mean()
        df["ema_50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["ema_200"] = df["close"].ewm(span=200, adjust=False).mean()

        delta = df["close"].diff()
        gain = delta.clip(lower=0).rolling(14).mean()
        loss = (-delta.clip(upper=0)).rolling(14).mean()
        rs = gain / (loss + 1e-10)
        df["rsi"] = 100 - 100 / (1 + rs)
        return df

    def plot_btc_trend(self) -> Optional[str]:
        try:
            df = self.fetch_btc_price_history(60)
            if len(df) < 10:
                return None

            filename = self._chart_path("btc_trend")
            fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10), gridspec_kw={"height_ratios": [3, 1]})
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax1, ax2)

            ts = df["timestamp"]
            ax1.plot(ts, df["close"], color="white", linewidth=2, label="BTC Price")
            ax1.plot(ts, df["ema_9"], color="#00bfff", linewidth=1.5, linestyle="--", label="EMA 9")
            ax1.plot(ts, df["ema_21"], color="#ffaa00", linewidth=1.5, linestyle="--", label="EMA 21")
            ax1.plot(ts, df["ema_50"], color="#ff6600", linewidth=1.5, linestyle="--", label="EMA 50")
            ax1.plot(ts, df["ema_200"], color="#ff00ff", linewidth=1.5, linestyle="--", label="EMA 200")

            current_price = float(df["close"].iloc[-1])
            ema9, ema21, ema50, ema200 = (float(df[c].iloc[-1]) for c in ("ema_9", "ema_21", "ema_50", "ema_200"))
            if ema9 > ema21 > ema50 > ema200:
                trend, trend_color, action = "STRONG BULLISH", "#2ecc71", "LONG"
            elif ema9 > ema21 > ema50:
                trend, trend_color, action = "BULLISH", "#2ecc71", "LONG"
            elif ema9 < ema21 < ema50 < ema200:
                trend, trend_color, action = "STRONG BEARISH", "#e74c3c", "SHORT"
            elif ema9 < ema21 < ema50:
                trend, trend_color, action = "BEARISH", "#e74c3c", "SHORT"
            else:
                trend, trend_color, action = "NEUTRAL", "#95a5a6", "WAIT"

            ax1.scatter(ts.iloc[-1], current_price, color="white", s=80, zorder=5, edgecolor="#f7931a", linewidth=2)
            ax1.set_title(f"BTC Trend Direction - ${current_price:,.0f} | {trend}", color="white", fontsize=14, fontweight="bold")
            ax1.set_ylabel("Price (USD)", color="white", fontsize=11)
            ax1.legend(loc="upper left", fontsize=9, facecolor="#0d1117", edgecolor="gray")
            ax1.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
            ax1.xaxis.set_major_locator(mdates.DayLocator(interval=5))
            ax1.tick_params(axis="x", rotation=45)
            ax1.text(0.96, 0.93, action, transform=ax1.transAxes, fontsize=18, color=trend_color, ha="right", va="top", fontweight="bold")

            ax2.plot(ts, df["rsi"], color="#9b59b6", linewidth=2, label="RSI")
            ax2.axhline(y=70, color="#e74c3c", linestyle="--", linewidth=1, alpha=0.7, label="Overbought")
            ax2.axhline(y=30, color="#2ecc71", linestyle="--", linewidth=1, alpha=0.7, label="Oversold")
            ax2.axhline(y=50, color="gray", linestyle=":", linewidth=0.8, alpha=0.5)
            current_rsi = float(df["rsi"].iloc[-1])
            ax2.set_title(f"RSI - {current_rsi:.1f}", color="white", fontsize=12)
            ax2.set_ylabel("RSI", color="white", fontsize=11)
            ax2.set_ylim(0, 100)
            ax2.legend(loc="upper left", fontsize=8, facecolor="#0d1117", edgecolor="gray")
            ax2.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
            ax2.xaxis.set_major_locator(mdates.DayLocator(interval=5))
            ax2.tick_params(axis="x", rotation=45)

            plt.tight_layout()
            plt.savefig(filename, dpi=150, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_btc_trend: %s", exc)
            return None

    def _dominance_file(self) -> Path:
        return self.output_dir / "btc_dominance_history.json"

    def _load_dominance_history(self) -> tuple[list[float], list[datetime]]:
        path = self._dominance_file()
        if not path.exists():
            return [], []
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
            return saved.get("history", []), [datetime.fromisoformat(ts) for ts in saved.get("timestamps", [])]
        except Exception:
            return [], []

    def _save_dominance_history(self, history: list[float], timestamps: list[datetime]) -> None:
        self._dominance_file().write_text(
            json.dumps({"history": history, "timestamps": [ts.isoformat() for ts in timestamps]}),
            encoding="utf-8",
        )

    def fetch_btc_dominance(self) -> Optional[tuple[float, list[float], list[datetime]]]:
        try:
            response = requests.get("https://api.coingecko.com/api/v3/global", timeout=10)
            response.raise_for_status()
            current_dom = float(response.json()["data"]["market_cap_percentage"]["btc"])
            now = datetime.now()
            history, timestamps = self._load_dominance_history()
            last_time = timestamps[-1] if timestamps else None
            if not last_time or (now - last_time).total_seconds() >= 900:
                history.append(current_dom)
                timestamps.append(now)
                history, timestamps = history[-168:], timestamps[-168:]
                self._save_dominance_history(history, timestamps)
            return current_dom, history, timestamps
        except Exception as exc:
            logger.error("fetch_btc_dominance: %s", exc)
            return None

    def plot_btc_dominance(self) -> Optional[str]:
        try:
            result = self.fetch_btc_dominance()
            if result is None:
                return None
            current_dom, history, timestamps = result
            if len(history) < 2:
                return None

            filename = self._chart_path("btc_dominance")
            fig, ax = plt.subplots(figsize=(14, 7))
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax)

            ax.plot(timestamps, history, color=COLORS["btc_dom"], linewidth=2.5, label="BTC Dominance")
            ax.scatter(timestamps[-1], current_dom, color="white", s=60, zorder=5, edgecolor=COLORS["btc_dom"], linewidth=1.5)
            for level, color, label in ((60, "#d62728", "BTC Dominant"), (55, "#ff7f0e", "BTC Strong"), (50, "#2ca02c", "Neutral"), (45, "#1f77b4", "Altcoin Zone")):
                ax.axhline(y=level, color=color, linestyle="--", linewidth=1.2, alpha=0.8, label=f"{label} ({level}%)")
            ax.set_title(f"BTC Dominance - {current_dom:.1f}%", color="white", fontsize=14, fontweight="bold")
            ax.set_xlabel("Time", color="white", fontsize=11)
            ax.set_ylabel("Dominance (%)", color="white", fontsize=11)
            ax.set_ylim(40, 70)
            ax.legend(loc="upper left", fontsize=9, facecolor="#0d1117", edgecolor="gray")
            plt.tight_layout()
            plt.savefig(filename, dpi=200, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_btc_dominance: %s", exc)
            return None

    @staticmethod
    def fetch_total_market_cap_data() -> tuple[float, float]:
        try:
            response = requests.get("https://api.coingecko.com/api/v3/global", timeout=10)
            response.raise_for_status()
            data = response.json()["data"]
            total_mcap = float(data["total_market_cap"]["usd"]) / 1e12
            btc_dom = float(data["market_cap_percentage"]["btc"])
            alt_mcap = total_mcap * (1 - btc_dom / 100)
            return total_mcap, alt_mcap
        except Exception as exc:
            logger.error("fetch_total_market_cap_data: %s", exc)
            return 0.0, 0.0

    def plot_total_market_cap(self) -> Optional[str]:
        try:
            total_mcap, alt_mcap = self.fetch_total_market_cap_data()
            if total_mcap <= 0:
                return None
            filename = self._chart_path("total_mcap")
            fig, ax = plt.subplots(figsize=(14, 7))
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax)
            bars = ax.bar(["Total Market Cap", "Altcoin Cap"], [total_mcap, alt_mcap], color=["#2ecc71", "#3498db"], alpha=0.7, edgecolor="white", linewidth=1)
            for bar, value in zip(bars, [total_mcap, alt_mcap]):
                ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.05, f"${value:.2f}T", ha="center", va="bottom", color="white", fontsize=12, fontweight="bold")
            btc_dom = (total_mcap - alt_mcap) / total_mcap * 100
            ax.set_title(f"Total Market Cap - BTC Dominance: {btc_dom:.1f}%", color="white", fontsize=14, fontweight="bold")
            ax.set_ylabel("Trillion USD", color="white", fontsize=11)
            plt.tight_layout()
            plt.savefig(filename, dpi=150, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_total_market_cap: %s", exc)
            return None

    @staticmethod
    def fetch_fear_greed_index() -> tuple[int, str, list[int], list[datetime]]:
        try:
            response = requests.get("https://api.alternative.me/fng/?limit=30", timeout=10)
            response.raise_for_status()
            items = response.json().get("data", [])
            values = [int(item["value"]) for item in items]
            timestamps = [datetime.fromtimestamp(int(item["timestamp"])) for item in items]
            current_value = values[-1] if values else 50
            if current_value <= 25:
                classification = "Extreme Fear"
            elif current_value <= 45:
                classification = "Fear"
            elif current_value <= 55:
                classification = "Neutral"
            elif current_value <= 75:
                classification = "Greed"
            else:
                classification = "Extreme Greed"
            return current_value, classification, values, timestamps
        except Exception as exc:
            logger.error("fetch_fear_greed_index: %s", exc)
            return 50, "Neutral", [], []

    def plot_fear_greed_index(self) -> Optional[str]:
        try:
            current_value, classification, values, timestamps = self.fetch_fear_greed_index()
            if not values:
                return None
            filename = self._chart_path("fear_greed")
            fig, ax = plt.subplots(figsize=(14, 7))
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax)

            spans = [(0, 25, "#e74c3c", "Extreme Fear"), (25, 45, "#ff7f0e", "Fear"), (45, 55, "#95a5a6", "Neutral"), (55, 75, "#2ecc71", "Greed"), (75, 100, "#27ae60", "Extreme Greed")]
            for low, high, color, label in spans:
                ax.axhspan(low, high, alpha=0.2, color=color, label=label)
            ax.plot(timestamps, values, color=COLORS["fear_greed"], linewidth=2.5, marker="o", markersize=4, label="Fear & Greed")
            ax.scatter(timestamps[-1], current_value, color="white", s=100, zorder=5, edgecolor=COLORS["fear_greed"], linewidth=2)
            ax.set_title(f"Fear & Greed Index - {current_value} ({classification})", color="white", fontsize=14, fontweight="bold")
            ax.set_ylim(0, 100)
            ax.legend(loc="upper left", fontsize=9, facecolor="#0d1117", edgecolor="gray")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m"))
            plt.xticks(rotation=45, ha="right")
            plt.tight_layout()
            plt.savefig(filename, dpi=150, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_fear_greed_index: %s", exc)
            return None

    @staticmethod
    def fetch_funding_rates(symbol: str, exchange_obj: Any = None) -> Optional[pd.DataFrame]:
        if exchange_obj is None:
            return None
        try:
            rates = exchange_obj.fetch_funding_rate_history(symbol, limit=24)
            if not rates:
                return None
            df = pd.DataFrame(rates)
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms")
            df.set_index("timestamp", inplace=True)
            return df[["fundingRate"]]
        except Exception as exc:
            logger.error("fetch_funding_rates: %s", exc)
            return None

    def plot_funding_rates(self, symbol: str, exchange_obj: Any = None) -> Optional[str]:
        try:
            df = self.fetch_funding_rates(symbol, exchange_obj)
            if df is None or df.empty:
                return None
            filename = self._chart_path("funding")
            fig, ax = plt.subplots(figsize=(12, 6))
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax)
            colors = ["#2ecc71" if x >= 0 else "#e74c3c" for x in df["fundingRate"]]
            ax.bar(df.index, df["fundingRate"] * 100, color=colors, alpha=0.7)
            ax.axhline(y=0, color="white", linewidth=0.8)
            ax.set_title(f"Funding Rate - {symbol}", color="white", fontsize=14)
            ax.set_ylabel("Funding Rate (%)", color="white")
            plt.tight_layout()
            plt.savefig(filename, dpi=150, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_funding_rates: %s", exc)
            return None

    def plot_orderbook_imbalance(self, symbol: str, exchange_obj: Any = None) -> Optional[str]:
        if exchange_obj is None:
            return None
        try:
            order_book = exchange_obj.fetch_order_book(symbol, 20)
            bids = order_book["bids"][:10]
            asks = order_book["asks"][:10]
            total_bid = sum(row[1] for row in bids)
            total_ask = sum(row[1] for row in asks)
            imbalance_ratio = total_bid / total_ask if total_ask > 0 else 1
            imbalance_pct = (imbalance_ratio - 1) * 100

            filename = self._chart_path("orderbook")
            fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
            fig.patch.set_facecolor("#0d1117")
            self._style_axes(ax1, ax2)
            ax1.fill_between([b[0] for b in order_book["bids"][:20]], 0, [b[1] for b in order_book["bids"][:20]], color="#2ecc71", alpha=0.5, label="Bids")
            ax1.fill_between([a[0] for a in order_book["asks"][:20]], 0, [a[1] for a in order_book["asks"][:20]], color="#e74c3c", alpha=0.5, label="Asks")
            ax1.set_title(f"Order Book Depth - {symbol}", color="white")
            ax1.legend(loc="upper left", facecolor="#0d1117", edgecolor="gray")

            ax2.bar(["Bid/Ask Ratio"], [imbalance_ratio], color=["#2ecc71" if imbalance_ratio > 1 else "#e74c3c"], alpha=0.7, edgecolor="white", linewidth=1)
            ax2.axhline(y=1, color="white", linestyle="--", linewidth=1.5)
            ax2.set_title(f"Order Book Imbalance: {imbalance_pct:+.1f}%", color="white")
            ax2.set_ylabel("Ratio (Bid/Ask)", color="white")
            plt.tight_layout()
            plt.savefig(filename, dpi=150, bbox_inches="tight", facecolor="#0d1117")
            plt.close()
            return filename
        except Exception as exc:
            logger.error("plot_orderbook_imbalance: %s", exc)
            return None

    def generate_comprehensive_report(self, exchange_obj: Any = None, symbol: str = "BTC/USDT:USDT") -> list[str]:
        charts: list[str] = []
        for maker in (
            self.plot_btc_trend,
            self.plot_btc_dominance,
            self.plot_total_market_cap,
            self.plot_fear_greed_index,
            lambda: self.plot_funding_rates(symbol, exchange_obj),
            lambda: self.plot_orderbook_imbalance(symbol, exchange_obj),
        ):
            chart = maker()
            if chart:
                charts.append(chart)
        return charts

    def send_comprehensive_report(self, exchange_obj: Any = None, symbol: str = "BTC/USDT:USDT") -> int:
        charts = self.generate_comprehensive_report(exchange_obj=exchange_obj, symbol=symbol)
        captions_tr = [
            "0/6 BTC TREND YÖNÜ\nTrend durumu: LONG mu SHORT mu?",
            "1/6 BTC DOMİNANS\nMakro yön: BTC vs Altcoin'ler",
            "2/6 TOPLAM PİYASA DEĞERİ\nSektörün büyüklüğü",
            "3/6 KORKU & AÇGÖZLÜLÜK\nPiyasa psikolojisi",
            "4/6 FONLAMA ORANI\nLong/Short maliyeti",
            "5/6 EMİR DEFTERİ DENGESİ\nAlım/Satım baskısı",
        ]
        captions_en = [
            "0/6 BTC TREND DIRECTION\nTrend status: LONG or SHORT?",
            "1/6 BTC DOMINANCE\nMacro direction: BTC vs Altcoins",
            "2/6 TOTAL MARKET CAP\nSector size",
            "3/6 FEAR & GREED\nMarket psychology",
            "4/6 FUNDING RATE\nLong/Short cost",
            "5/6 ORDER BOOK IMBALANCE\nBuy/Sell pressure",
        ]
        for index, chart in enumerate(charts):
            self._telegram_queue.put((chart, captions_tr[index], captions_en[index]))
            time.sleep(0.5)
        logger.info("Comprehensive report queued: %s/6 charts", len(charts))
        return len(charts)


def send_comprehensive_market_report(exchange_obj: Any = None, symbol: str = "BTC/USDT:USDT") -> int:
    """Compatibility wrapper for bot-side imports."""
    return TradeVisualizer().send_comprehensive_report(exchange_obj=exchange_obj, symbol=symbol)

