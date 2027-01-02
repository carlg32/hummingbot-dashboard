#!/usr/bin/env python3
"""Private dashboard for Hummingbot containers, venue accounts, notes and tasks.

Listens on 127.0.0.1 only. Reads the API password and the bridge's client password in
memory and never writes either.
Pages are read-only except Notes and Tasks, which save through JSON writes on /api/notes,
/api/tags and /api/tasks into data/notes.db. No start, stop, or trade actions.
"""

from __future__ import annotations

import base64
import html
import ipaddress
import json
import logging
import math
import os
import re
import signal
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

HOST = "127.0.0.1"
PORT = 8091
DATA_DIR = Path(__file__).resolve().parent / "data"
# Notes and tasks live in one SQLite file beside server.py; tests override this path.
DEFAULT_NOTES_DB_PATH = DATA_DIR / "notes.db"
NOTES_DB_PATH = DEFAULT_NOTES_DB_PATH
NOTES_BACKUP_KEEP = 14
API_BASE = "http://127.0.0.1:8000"
DOCKER = "/usr/bin/docker"
LABELS_PATH = Path("/var/lib/openbot/bot-labels.yml")
# Account labels are a separate schema-1 file maintained by labelctl.py; the page only reads it.
ACCOUNT_LABELS_PATH = Path("/var/lib/openbot/account-labels/labels.yml")
WALLET_BALANCES_PATH = ACCOUNT_LABELS_PATH.with_name("wallet-balances.json")
# BTC Spot Directional cards read the controller's state file and daily candles, both
# read-only. Candles are cached for the same ten-minute window as balances.
BTC_CANDLES_TTL = 600.0
BTC_BINANCE_KLINES_URL = (
    "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d&limit=370"
)
BTC_RANGES = (("30d", "30D", 30), ("90d", "90D", 90), ("1y", "1Y", 365))
BTC_CANDLES_CACHE: dict = {}
BTC_CANDLES_LOCK = threading.Lock()
# Start capital is the starting BTC at the price of the second the bot first started. A past
# second never changes, so a price once read is kept for as long as the page service runs.
BTC_START_PRICE_URL = (
    "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1s&limit=1&startTime="
)
BTC_START_PRICE_RETRY = 60.0
BTC_START_PRICES: dict = {}
BTC_START_LOCK = threading.Lock()
BTC_TRANSACTIONS_SHOWN = 50  # rows in the BTC card's Transactions table
# Dry Runs: paper runs inside the practice box, an Incus instance with its own Docker. The
# page only pulls files out of it and asks its Docker for container state; it never runs a
# strategy, starts or stops a container, or writes a file there.
DRY_RUN_INSTANCE = "openrig-sandbox"
INCUS = "/usr/bin/incus"
DRY_RUN_TIMEOUT = 20
DRY_RUN_MAX_BYTES = 1024 * 1024
DRY_RUN_EVENTS_KEPT = 2000
# v1 runs trade SOL alone. A later version's run follows the scanner's signals, so its coin
# changes from trade to trade and is read from its own records (dry_run_card_pair).
DRY_RUN_PAIR = "SOL-USDT"
DRY_RUN_PAIR_RE = re.compile(r"^([A-Z0-9]{1,20})-USDT$")
DRY_RUN_VENUE = "Binance perps"
# USD-M perps, the market the paper runner prices against; public, so no key is sent. The
# symbol is a checked pair's coin plus USDT (dry_run_symbol), so nothing else reaches the URL.
DRY_RUN_KLINES_URL = (
    "https://fapi.binance.com/fapi/v1/klines?symbol={symbol}&interval={interval}&limit={limit}"
)
DRY_RUN_DAILY_LIMIT = 370
# The Open Trades chart's 1H and 4H candles, by Binance interval: how many to ask for, 31 days
# of each, so the longest range (30D) is covered with the candle still forming to spare.
DRY_RUN_INTRADAY_LIMITS = {"1h": 744, "4h": 186}
# One entry per (symbol, interval): {"candles": [...], "attempt_at": monotonic seconds,
# "fetched_at": monotonic seconds}.
DRY_RUN_CANDLES_CACHE: dict = {}
DRY_RUN_CANDLES_LOCK = threading.Lock()
DRY_RUN_KIND_RE = re.compile(r"^[a-z0-9_]{1,40}$")


# Each strategy keeps one records folder per version (v1, v2, ...) under this folder, the way
# the scanner keeps its own. The page lists it on every snapshot, so a later version shows up
# with no change here.
DRY_RUN_ROOT = "/home/team/hummingbot/{slug}/data/dry_run/{slug}"


def paper_run(slug: str, name: str, version: str = "v1") -> dict:
    """One paper run, laid out the way every runner in the practice box lays out its own.

    A run has not started until its state.json exists, so a folder that is not there yet is
    pulled like any other and the card picks the run up once the runner writes the file.

    v1 runs in the container hb-<slug>; a later version is expected in hb-<slug>-<version> beside
    it, though a runner may live in any running container. Its runner is found by its records
    folder on the command line; every runner in the box is started from <folder>/code.
    """
    first = version == "v1"
    folder = f"{DRY_RUN_ROOT.format(slug=slug)}/{version}"
    return {
        "slug": slug,
        "name": name,
        "version": version,
        "container": f"hb-{slug}" if first else f"hb-{slug}-{version}",
        "folder": folder,
        "script": "run_dry.py" if first else None,
        "process": f"/dry_run/{slug}/{version}/",
        "settings": f"config_{slug}_{version}.yml",
        "pair": DRY_RUN_PAIR if first else None,
    }


# One table for every Dry Runs page: the Scanner tab first, then the five paper strategies in tab
# order. Each row carries its display rules: the name on its tab and run card, the name the
# scanner's grid, progress bars, signals and links use, the short name the grid uses on phones,
# its column in the scanner's coin grid (None for the Scanner itself), and the version folders
# retired for good. A retired version's folder and container are never read, kept in a snapshot
# or shown, even while either is still in the practice box or no newer run is read; every
# strategy's v1 is retired, including AMD Po3's and Adaptive Volatility Trend's SOL-only v1 once
# their followers ran. Every strategy tab shows its own Paper run card alone; the Scanner paper
# book is the separate research page at the Scanner tab.
SCANNER_SLUG = "scanner"
DRY_RUN_TABLE = (
    {
        "slug": SCANNER_SLUG,
        "name": "Scanner",
        "scanner_name": "Scanner",
        "short": "",
        "paper_run": False,
        "grid_order": None,
        "retired_versions": frozenset({"v1"}),
    },
    {
        "slug": "session-breakout",
        "name": "Session Breakout",
        "scanner_name": "Session Breakout",
        "short": "Session",
        "paper_run": True,
        "grid_order": 3,
        "retired_versions": frozenset({"v1"}),
    },
    {
        "slug": "squeeze-breakout",
        "name": "Squeeze Breakout",
        "scanner_name": "Squeeze Breakout",
        "short": "Squeeze",
        "paper_run": True,
        "grid_order": 0,
        "retired_versions": frozenset({"v1"}),
    },
    {
        "slug": "amd-po3",
        "name": "AMD Po3",
        "scanner_name": "AMD Po3",
        "short": "AMD Po3",
        "paper_run": True,
        "grid_order": 2,
        "retired_versions": frozenset({"v1"}),
    },
    {
        "slug": "adaptive-volatility-trend",
        "name": "Adaptive Volatility Trend",
        "scanner_name": "Adaptive Volatility Trend",
        "short": "Adaptive Vol",
        "paper_run": True,
        "grid_order": 4,
        "retired_versions": frozenset({"v1"}),
    },
    {
        "slug": "kalman-supertrend",
        "name": "Kalman SuperTrend Sentinel",
        "scanner_name": "Kalman SuperTrend",
        "short": "Kalman",
        "paper_run": True,
        "grid_order": 1,
        "retired_versions": frozenset({"v1"}),
    },
)
STRATEGY_BY_SLUG = {row["slug"]: row for row in DRY_RUN_TABLE}
DRY_RUNS = tuple(paper_run(row["slug"], row["name"]) for row in DRY_RUN_TABLE if row["paper_run"])
DRY_RUN_BY_SLUG = {run["slug"]: run for run in DRY_RUNS}
DRY_RUN_PATHS = {f"/dry-runs/{run['slug']}": run["slug"] for run in DRY_RUNS}


def retired_versions(slug: str) -> frozenset[str]:
    """The version folders retired for one Dry Runs slug, read from the strategy table."""
    return STRATEGY_BY_SLUG[slug]["retired_versions"]


# Strategy Lab paper pilots: standalone single-pair runners, not the scanner's followers.
# Each is one row of this table, in the order the Strategy Lab tab and the Dashboard list them,
# and the table is the only place that names them: the strategies repo that decides which
# pilots exist is private, so the page holds no copy of it and no credential for it. Slug, name
# and pair mirror each strategy's merged 05-paper stage (its install script's folder name, its
# run config and its controller's trading pair); adding a pilot is one line here, and it shows
# Not started until a version folder holds its state.json. A slug is a folder name in the practice box and a
# --strategy value on its runner's command line, so it stays lowercase letters, digits and dashes.
STRATEGY_LAB_SLUG = "strategy-lab"
STRATEGY_LAB_NAME = "Strategy Lab"
STRATEGY_LAB_PATH = f"/dry-runs/{STRATEGY_LAB_SLUG}"
STRATEGY_LAB_PILOTS = (
    {"slug": "force-led-cross", "name": "Force-Led Cross", "pair": "SOL-USDT"},
    {"slug": "sanshinsei-three-judges", "name": "Sanshinsei Three Judges", "pair": "XRP-USDT"},
    {"slug": "vob-volumetric-order-block", "name": "VOB Volumetric Order Blocks", "pair": "SOL-USDT"},
    {"slug": "multitimescale-zloop", "name": "Multi-Timescale Z-Loop", "pair": "SOL-USDT"},
    {"slug": "flow-led-flip", "name": "Flow-Led Flip", "pair": "ETH-USDT"},
    {"slug": "precision-sniper", "name": "Precision Sniper", "pair": "BNB-USDT"},
    {"slug": "widening-break", "name": "Widening Break", "pair": "BTC-USDT"},
    {"slug": "signed-crowd", "name": "Signed Crowd", "pair": "SOL-USDT"},
    {"slug": "apex-941-failed-breakdown", "name": "Apex 941 Failed Breakdown", "pair": "SOL-USDT"},
    {"slug": "nnfx-indicator-stack", "name": "NNFX Indicator Stack", "pair": "XRP-USDT"},
    {"slug": "value-area-80rule", "name": "Value-Area 80% Rule", "pair": "SOL-USDT"},
    {"slug": "obv-led-macd-cross", "name": "OBV-Led MACD Cross (variant)", "pair": "SOL-USDT"},
    {"slug": "aroon-extreme-eom", "name": "Aroon Extreme + EMV Lead", "pair": "SOL-USDT"},
    {"slug": "cci-led-mfi-cross", "name": "CCI-Led MFI Cross", "pair": "ETH-USDT"},
    {
        "slug": "ichimoku-tenkan-kijun-chikou",
        "name": "Ichimoku Tenkan/Kijun + Chikou Span Cross",
        "pair": "SOL-USDT",
    },
    {"slug": "stochastic-ultimate-osc", "name": "Stochastic + Ultimate Oscillator Cross", "pair": "BNB-USDT"},
    {"slug": "vortex-williams-r", "name": "Vortex + Williams %R Cross", "pair": "XRP-USDT"},
    {"slug": "inside-trail-pullback", "name": "Inside-Trail Pullback", "pair": "ETH-USDT"},
    {"slug": "htf-sweep-cisd", "name": "HTF Sweep CISD", "pair": "XRP-USDT"},
    {"slug": "directed-release", "name": "Directed Release", "pair": "BNB-USDT"},
    {"slug": "zeiierman-vwap-structure", "name": "Zeiierman VWAP Structure", "pair": "SOL-USDT"},
    {"slug": "reaction-level-matrix", "name": "Reaction Level Matrix", "pair": "XRP-USDT"},
    {"slug": "adaptive-momentum-classifier", "name": "Adaptive Momentum Classifier", "pair": "SOL-USDT"},
    {"slug": "adaptive-spectral-forecast", "name": "Adaptive Spectral Forecast", "pair": "SOL-USDT"},
    {"slug": "trix-chande", "name": "TRIX + Chande Momentum", "pair": "BNB-USDT"},
    {"slug": "breakout-pattern-setup", "name": "Breakout Pattern Setup", "pair": "XRP-USDT"},
    {"slug": "coppock-bop", "name": "Coppock Curve Signal-Line Cross + Balance of Power Lead", "pair": "BTC-USDT"},
    {"slug": "nexus-fusion-engine-ml", "name": "Nexus Fusion Engine ML", "pair": "ETH-USDT"},
    {"slug": "adaptive-fibonacci-trailing-system", "name": "Adaptive Fibonacci Trailing System", "pair": "ETH-USDT"},
    {"slug": "adaptive-ichimoku-nexus", "name": "Adaptive Ichimoku Nexus", "pair": "SOL-USDT"},
    {"slug": "auto-sr-channels", "name": "Auto S/R Channels", "pair": "XRP-USDT"},
    {"slug": "daily-volume-profile-pro", "name": "Daily Volume Profile Pro", "pair": "XRP-USDT"},
    {"slug": "ict-session-zones", "name": "ICT Session Zones & Sweep Signals", "pair": "XRP-USDT"},
    {"slug": "liquidity-trail-matrix", "name": "Liquidity Trail Matrix", "pair": "BTC-USDT"},
    {"slug": "meridian-flow", "name": "Meridian Flow", "pair": "XRP-USDT"},
    {"slug": "mirage-liquidity-sweep-pro", "name": "Mirage Liquidity Sweep Pro", "pair": "BNB-USDT"},
    {"slug": "phantom-trend-cloud", "name": "Phantom Trend Cloud", "pair": "ETH-USDT"},
    {"slug": "pulse-trend-radar", "name": "Pulse Trend Radar", "pair": "XRP-USDT"},
    {"slug": "self-aware-trend", "name": "Self-Aware Trend System", "pair": "XRP-USDT"},
    {"slug": "tg-session-map", "name": "T&G Session Map opening-range breakout", "pair": "SOL-USDT"},
    {"slug": "volume-weighted-sr-zones", "name": "Volume-Weighted S/R Zones", "pair": "XRP-USDT"},
    # Staged and not launched until about Jan 10, 2027: it reads Not started until its state.json appears.
    {"slug": "residual-halt", "name": "Residual Halt", "pair": "ETH-USDT"},
)
# A pilot's runner (run_dry.py) writes state.json, events.jsonl and trades.jsonl under its
# STATE_ROOT, /home/hummingbot/data/dry_run, in <slug>/v<N>: state.json and events.jsonl were seen
# there live with Apex 941 Failed Breakdown on Dec 31, 2026. A pilot restarted on a corrected
# version starts a new folder and leaves the old one on disk, frozen (Signed Crowd and Force-Led
# Cross run in v2 beside their v1), so the page lists the version folders and reads the newest
# one that holds a state.json, as it does for the scanner. Its staged code sits under
# DRY_RUN_ROOT, where the old strategies keep their records, but for a pilot that folder holds
# only code. Both roots are still listed and the newest version with a state.json in either is
# the run, the state root first on a tie, so a pilot staged some other way is found.
DRY_RUN_PILOT_STATE_ROOT = "/home/hummingbot/data/dry_run/{slug}"
DRY_RUN_PILOT_PROCESS = "run_dry.py"


def pilot_run(row: dict) -> dict:
    """One Strategy Lab pilot laid out as a run the Paper run card and the Dashboard row read.

    It has no container: its runner is a plain process in the practice box, so the card shows
    no container, script, settings or records folder, only what the run itself says. Its version
    is the newest one found on each snapshot; v1 stands in until a version folder says otherwise.
    """
    slug = row["slug"]
    return {
        "slug": slug,
        "name": row["name"],
        "version": "v1",
        "pair": row["pair"],
        "standalone": True,
        "roots": (DRY_RUN_PILOT_STATE_ROOT.format(slug=slug), DRY_RUN_ROOT.format(slug=slug)),
        "container": None,
        "folder": "",
        "script": None,
        "settings": None,
        "process": DRY_RUN_PILOT_PROCESS,
    }


STRATEGY_LAB_RUNS = tuple(pilot_run(row) for row in STRATEGY_LAB_PILOTS)
STRATEGY_LAB_BY_SLUG = {run["slug"]: run for run in STRATEGY_LAB_RUNS}
STRATEGY_LAB_PATHS = {f"/dry-runs/{run['slug']}": run["slug"] for run in STRATEGY_LAB_RUNS}

# The Scanner tab: one paper-only program that watches Binance perps coins and checks every
# strategy's rules. Its folder, file names and every field and value the page reads are kept
# here alone, so an agreed format changes in one place; README's Scanner section lists them.
SCANNER_NAME = STRATEGY_BY_SLUG[SCANNER_SLUG]["name"]
SCANNER_PATH = f"/dry-runs/{SCANNER_SLUG}"
# The scanner keeps one records folder per version (v1, v2, ...) under this folder. The page
# lists it on every snapshot, so a new version shows up with no change here.
SCANNER_ROOT = "/home/team/hummingbot/scanner/data/dry_run/scanner"
VERSION_FOLDER_RE = re.compile(r"^v([0-9]{1,4})$")
SCANNER_STATUS_FILE = "status.json"
SCANNER_SIGNALS_FILE = "signals.jsonl"
SCANNER_STATE_FILE = "state.json"
SCANNER_TRADES_FILE = "trades.jsonl"
# Optional trade-quality feed the Strategy Lab writes beside the scanner's records.
SCANNER_METRICS_FILE = "metrics.jsonl"
# The run's own settings, copied into the records folder at the start: the paper balance each
# strategy starts with is read from here, never assumed.
SCANNER_CONFIG_FILE = "code/config_scanner_{version}.yml"
SCANNER_START_RE = re.compile(r"^\s*virtual_balance_start_usdt\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(?:#.*)?$", re.M)
SCANNER_SCHEMA = 1
SCANNER_STATE_SCHEMA = 1
# A strategy id as the scanner's files write it; ids the page has no name for are still shown.
SCANNER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
SCANNER_FIELDS = {
    # status.json: one object, rewritten after every check.
    "schema": "schema",
    "state": "state",
    "checked_at": "checked_at",
    "check_interval": "check_interval_s",
    "coins": "coins",
    "coin": "coin",
    "cells": "cells",
    "strategies": "strategies",
    "enabled": "enabled",
    "closed_trades": "closed_trades",
    # signals.jsonl: one object per line, appended for every signal, skipped ones included.
    "signal_time": "ts",
    "signal_coin": "coin",
    "signal_strategy": "strategy",
    "signal_side": "side",
    "signal_action": "action",
    "signal_reason": "reason",
    # state.json: the run's saved state. "pairs" is keyed "<strategy id>:<coin>", each the v1
    # paper class's own state for that coin; "results" is worked out from the closed trades.
    "state_schema": "state_schema",
    "pairs": "pairs",
    "open_position": "open_position",
    "position_side": "side",
    "position_entry": "entry_price",
    "position_qty": "qty",
    "position_time": "entry_ts",
    "position_levels": "levels",
    "level_stop": "stop",
    "controller": "controller",
    "controller_trade": "trade",
    "trade_stop": "stop",
    "trade_at_entry": "breakeven",
    "controller_position": "position",
    "position_stop": "stop_level",
    "last_quote": "last_quote",
    "last_tick": "last_tick_ts",
    "results": "results",
    "result_closed": "closed_trades",
    "result_net": "net_pnl_usdt",
    "result_balance": "virtual_balance_usdt",
    # trades.jsonl: one object per closed paper trade, appended when it closes.
    "closed_trade_id": "trade_id",
    "closed_pair": "pair",
    "closed_strategy": "strategy",
    "closed_coin": "coin",
    "closed_side": "side",
    "closed_entry": "entry_price",
    "closed_exit": "exit_price",
    "closed_qty": "quantity",
    "closed_notional": "notional_usdt",
    "closed_net": "net_pnl_usdt",
    "closed_fees": "fees_usdt",
    "closed_value": "virtual_balance_after_usdt",
    "closed_opened": "entry_ts_utc",
    "closed_closed": "exit_ts_utc",
    "closed_reason": "close_reason",
    # metrics.jsonl: one object per line, optional trade-quality feed (missing is normal).
    "metrics_trade_id": "trade_id",
    "metrics_strategy": "strategy",
    "metrics_run": "run",
    "metrics_pair": "pair",
    "metrics_side": "side",
    "metrics_status": "status",
    "metrics_close_reason": "close_reason",
    "metrics_already_open": "already_open_at_start",
    "metrics_quote_source": "quote_source",
    "metrics_entry_ts": "entry_ts_utc",
    "metrics_exit_ts": "exit_ts_utc",
    "metrics_holding": "holding_minutes",
    "metrics_net": "net_pnl_usdt",
    "metrics_direction": "market_direction_at_entry",
    "metrics_alignment": "trend_alignment",
    "metrics_trend_rule": "trend_rule",
    "metrics_trend_price": "trend_price",
    "metrics_trend_sma50": "trend_sma50",
    "metrics_trend_sma_distance": "trend_sma_distance_pct",
    "metrics_trend_change_24h": "trend_change_24h_pct",
    "metrics_mae": "mae_pct",
    "metrics_mfe": "mfe_pct",
    "metrics_underwater": "underwater_minutes",
    "metrics_recovery": "recovery_minutes",
    "metrics_post_15": "post_exit_move_15m_pct",
    "metrics_post_60": "post_exit_move_60m_pct",
    "metrics_last_sample": "last_sample_ts_utc",
    "metrics_updated": "updated_at",
}
# Why a closed trade closed, from the v1 controllers and paper classes the scanner runs and from the
# Strategy Lab pilots that have a reason worth spelling (Force-Led Cross); others show the code, spaced.
SCANNER_CLOSE_REASONS = {
    "stop": "Stop-loss",
    "breakeven": "Stop at entry",
    "tp3": "Final target",
    "reversal": "Opposite signal",
    "backstop": "Safety stop",
    "7day_autostop": "7-day end",
    "sar_flip": "SAR flip",
    "time_72h": "72-hour limit",
}
SCANNER_RUN_STATES = {"running": "Running", "stopped": "Stopped"}
SCANNER_CELL_STATES = {
    "off": "Off",
    "quiet": "Quiet",
    "forming": "Forming",
    "long_open": "Long open",
    "short_open": "Short open",
    "skipped": "Skipped",
}
SCANNER_SIDES = {"long": "Long", "short": "Short"}
SCANNER_ACTIONS = {"opened": "Opened", "skipped": "Skipped"}
# Metrics feed words, accepting the display words and the underscore forms.
SCANNER_DIRECTIONS = {"up": "Up", "down": "Down", "sideways": "Sideways"}
SCANNER_TREND_ALIGNMENTS = {
    "with trend": "With trend",
    "against trend": "Against trend",
    "neutral": "Neutral",
    "unknown": "Unknown",
}
SCANNER_FEED_SIDES = {"long": "BUY", "buy": "BUY", "short": "SELL", "sell": "SELL"}
SCANNER_FEED_STATUSES = {"open", "closed"}
# Grid columns, Squeeze Breakout first and Kalman SuperTrend second as they were switched on;
# each row of the Dry Runs table that has a grid place, in that order, as its id, its name and
# the short name the grid uses on phones.
SCANNER_STRATEGIES = tuple(
    (row["slug"], row["scanner_name"], row["short"])
    for row in sorted(
        (row for row in DRY_RUN_TABLE if row["grid_order"] is not None),
        key=lambda row: row["grid_order"],
    )
)
SCANNER_STRATEGY_NAMES = {row["slug"]: row["scanner_name"] for row in DRY_RUN_TABLE if row["grid_order"] is not None}
SCANNER_TRADES_TARGET = 30
# Data is too old when the last check is this far behind the moment the page read the file.
# 30 minutes leaves room for a scanner that checks on each 15-minute candle; one that names a
# longer check_interval_s gets three of its intervals instead.
SCANNER_STALE_AFTER_S = 30 * 60
SCANNER_TEXT_MAX = 300  # longest reason kept; coin and strategy names are cut at 40
# The Scanner tab's Latest signals, paged server-side: 10 rows by default, 50 and 100 on ask.
SCANNER_SIGNAL_PAGE_SIZES = (10, 50, 100)
SCANNER_SIGNAL_PAGE_DEFAULT = 10
SCANNER_CLOSED_SHOWN = 50

# The Dashboard's Dry Runs row. Each run's closed trades count toward the same 30 as the
# Scanner's progress bars, and each run lasts 7 days. Runners write state.json every
# 15-second tick, so a running runner whose newest tick is 10 minutes behind the moment the
# file was read has stopped writing: Data too old.
DRY_RUN_TRADES_TARGET = SCANNER_TRADES_TARGET
DRY_RUN_DAYS = 7
DRY_RUN_STALE_AFTER_S = 10 * 60

# The Dashboard's server row. The limits that make a reading OK, Watch or Act sit here alone,
# so a limit changes in one place; README's Server stats section lists them.
SERVER_STATS_LIMITS = {
    # GB of memory available (Linux MemAvailable). The server has no swap, so running out
    # would kill programs.
    "memory_available_gb": {"watch_under": 10, "act_under": 5},
    # 15-minute load average, on 12 cores.
    "load_15m": {"watch_over": 12, "act_over": 18},
    # Share of the drive free, for the main server's and the practice box's own drive.
    "disk_free_pct": {"watch_under": 20, "act_under": 10},
    # Share of the practice box's memory limit in use.
    "box_memory_pct": {"watch_over": 80, "act_over": 90},
    # Containers unhealthy or restarting, counted together.
    "containers_failing": {"act_over": 0},
}
SERVER_STATS_INTERVAL_S = 60
SERVER_STATS_STALE_S = 180  # readings older than this show not available, never an old number
SERVER_STATS_TIMEOUT = 15  # seconds for each docker or incus call
# A container Docker restarted on its own this recently keeps restarting: a crash loop backs
# off up to a minute between tries, so a once-a-minute look can land between two of them.
SERVER_RESTART_WINDOW_S = 15 * 60
SERVER_STATS_PATH = "/dashboard/server-stats"
PROC_ROOT = Path("/proc")
REBOOT_REQUIRED_PATH = Path("/var/run/reboot-required")
GIB = 1024 ** 3  # the GB the row shows is the unit free -h and df -h show

HIDE = {"hummingbot-api", "hummingbot-postgres", "hummingbot-broker"}
ORDER = ["hb1", "hb2", "hb3", "hb4", "hb5", "hb6", "hummingbot"]
PHASES = {"Initial Connector Test", "Live Run Test", "Production Run", "Unlabeled"}
STYLE_CANONICAL = {
    "market making": "Market making",
    "xemm": "XEMM",
    "spot xemm": "Spot XEMM",
    "perps xemm": "Perps XEMM",
    "arbitrage": "Arbitrage",
    "directional": "Directional",
    "perps directional": "Perps Directional",
    "btc spot directional": "BTC Spot Directional",
    "unlabeled": "Unlabeled",
}
STYLES = set(STYLE_CANONICAL.values())
# Bot types in the dashboard's order; every other style is untyped.
BOT_TYPES = (
    ("perps-xemm", "Perps XEMM"),
    ("spot-xemm", "Spot XEMM"),
    ("arbitrage", "Arbitrage"),
    ("market-making", "Market Making"),
    ("perps-directional", "Perps Directional"),
    ("btc-spot-directional", "BTC Spot Directional"),
)
BOT_TYPE_NAMES = dict(BOT_TYPES)
UNLABELED_SLUG = "unlabeled"
UNLABELED_NAME = "Unlabeled"
TYPE_STYLE_MATCH = {
    "perps xemm": "perps-xemm",
    "spot xemm": "spot-xemm",
    "arbitrage": "arbitrage",
    "market making": "market-making",
    "perps directional": "perps-directional",
    "btc spot directional": "btc-spot-directional",
    # The labels file's older Directional name reads as Perps Directional.
    "directional": "perps-directional",
}
VENUE_NAMES = {
    "grvt": "GRVT",
    "lighter": "Lighter",
    "binance": "Binance",
    "kucoin": "KuCoin",
    "hyperliquid": "Hyperliquid",
    "dydx": "dYdX",
    "evedex": "Evedex",
    "derive": "Derive",
}
# Accounts leaves these venues' connectors (kucoin, kucoin_perpetual, kucoin_vault) off.
HIDDEN_ACCOUNT_VENUES = {"kucoin"}
NETWORK_SHORT = {"ethereum": "eth", "solana": "sol", "avalanche": "avax", "evm": "multi-chain"}
# labelctl.py accepts only these; a blank fund type means not known yet and shows no chip.
FUND_TYPES = ("test", "prod")
ADDRESS_RE = re.compile(r"^(?:0x[0-9a-fA-F]{40}|[1-9A-HJ-NP-Za-km-z]{32,44})$")
PAIR_RE = re.compile(r"^[A-Z0-9]{2,15}-[A-Z0-9]{2,15}$")
# A second login on one venue is named <connector>.<account>, such as okx.hbot2.
CONNECTOR_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}(?:\.[a-z0-9-]{1,40})?$")
SECRET_WORDS = ("password", "secret", "api_key", "private", "token", "credential", "passphrase")
SCALE = Decimal(1_000_000)  # TradeFill price, amount and trade_fee_in_quote are stored x 10^6
PAR_QUOTES = {"USDT", "USDC", "USD", "FDUSD", "USDE", "DAI"}
BASE_ALIASES = {"USOL": "SOL", "UBTC": "BTC", "UETH": "ETH"}  # Hyperliquid spot names
# Pie and legend hide slices under this USDT equivalent; the card total still counts them.
DUST_USDT = Decimal("1")
# Decimal places a shown amount keeps. Near $45,000 a BTC, two places showed 0.0064 BTC
# (about $290) as 0.01 (about $455); five keep the shown amount within about $0.25.
# Rounding is for display only: USDT values are always worked out from the exact amount.
AMOUNT_PLACES = {"BTC": 5}
DEFAULT_AMOUNT_PLACES = 2
PIE_COLORS = (
    "#3fb8ae", "#8d9cf2", "#e3a04a", "#ec7a90", "#4cc38a",
    "#c084fc", "#38bdf8", "#f472b6", "#a3e635", "#fb923c",
)
SQLITE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.sqlite$")
# Trade files of one-off connector tests (conf_spot_binance_once.sqlite and the like). Their
# test orders are not a strategy run, so a live run never counts them.
ONE_OFF_TRADE_FILE_RE = re.compile(r"_once\.sqlite$")
MANILA = timezone(timedelta(hours=8))
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TRADING_CACHE: dict[str, tuple[int, int, dict]] = {}
# One run-summary.json per reviewed run, written by the run review. Read only, never written.
RUNS_ROOT = Path("/var/lib/openbot/hummingbot-strategies/runs")
RUN_SUMMARY_GLOB = "*/06-review/run-summary.json"
RUN_SUMMARY_MAX_BYTES = 64 * 1024
RUN_SUMMARY_CACHE: dict[str, tuple[int, int, dict | None]] = {}
# Spot XEMM's leftover-coin tracker writes both files after each cycle. Read only, never written.
INVENTORY_PNL_PATH = Path("/var/lib/openbot/hummingbot-strategies/_factory/inventory-pnl.json")
INVENTORY_HISTORY_PATH = Path("/var/lib/openbot/hummingbot-strategies/_factory/inventory-pnl-history.csv")
INVENTORY_MAX_BYTES = 256 * 1024  # the history is read from its end, so it may grow past this
INVENTORY_HISTORY_POINTS = 400
INVENTORY_STALE_SECONDS = 45 * 60  # three missed cycles
# Same limit as MAX_LEFTOVER_USDT in the strategy's seed_check.py: no starter buys above it.
LEFTOVER_CAP_USD = Decimal("60")
LEFTOVERS_PATH = "/spot-xemm/leftovers"
RUNS_PATH = "/spot-xemm/runs"
# The Spot XEMM scanner rewrites corridors.json after each check, about every 2 minutes; its
# README in the same folder explains each value. Read only, never written. It is a different
# scanner from the Dry Runs one (SCANNER_*), with its own file, functions and styles.
SPOT_SCANNER_PATH = "/spot-xemm/scanner"
SPOT_SCANNER_NAME = "Spot XEMM Scanner"
SPOT_SCANNER_FILE = Path("/home/hummingbot/carlito/openbot/OpenBot/Shared/spot-scanner-v3/corridors.json")
SPOT_SCANNER_MAX_BYTES = 2 * 1024 * 1024  # the file is about 60 KB
SPOT_SCANNER_STALE_S = 10 * 60
SPOT_SCANNER_REFRESH_S = 120  # the page reloads as often as the scanner writes
# The Perps XEMM scanner rewrites its own corridors.json after each scan, about every 2 minutes; the
# README in its folder explains each value. Read only, never written, and never its csv or sqlite.
PERP_SCANNER_PATH = "/perps-xemm/scanner"
PERP_SCANNER_NAME = "Perps XEMM Scanner"
PERP_SCANNER_FILE = Path("/home/hummingbot/carlito/openbot/OpenBot/Shared/perp-scanner-v3/corridors.json")
PERP_SCANNER_MAX_BYTES = 4 * 1024 * 1024  # the file is about 350 KB
PERP_SCANNER_STALE_S = 10 * 60
PERP_SCANNER_REFRESH_S = 120
# Profit and positions reads the perp runs' summaries and the bots' own trade files, read only.
PERP_POSITIONS_PATH = "/perps-xemm/positions"
PERP_POSITIONS_NAME = "Profit and positions"
LEFTOVERS_NAME = "Leftovers"
SPOT_XEMM_CHIPS = (("Scanner", SPOT_SCANNER_PATH), (LEFTOVERS_NAME, LEFTOVERS_PATH), ("Runs", RUNS_PATH))
PERP_XEMM_CHIPS = (("Scanner", PERP_SCANNER_PATH), (PERP_POSITIONS_NAME, PERP_POSITIONS_PATH))
# Each of these type pages leads with chips to its own pages, and its header keeps no bot count,
# P&L or wallet line; the owner asked for both on Spot XEMM and Perps XEMM alone.
CHIP_PAGES = {"spot-xemm": SPOT_XEMM_CHIPS, "perps-xemm": PERP_XEMM_CHIPS}
# A leftover is often closed by a separate close script, which keeps its own trade file named
# conf_perp_close_<...>.sqlite in the same container's data folder.
PERP_CLOSE_FILE_RE = re.compile(r"^conf_perp_close_[A-Za-z0-9_.-]*\.sqlite$")
# A position closed outside the bots (owner by hand on the exchange) has no fill in any trade
# file. Each such close is recorded beside its run summary; the page reads it read-only.
PERP_MANUAL_CLOSE_FILE = "manual-close.json"
PERP_MANUAL_CLOSE_MAX_BYTES = 64 * 1024
PERP_MANUAL_CLOSE_CACHE: dict[str, tuple[int, int, list[dict]]] = {}
PERP_TRADE_CACHE: dict[str, tuple[int, int, dict]] = {}
LEFTOVER_VENUE_NAMES = {"okx": "OKX", "mexc": "MEXC"}
SETTINGS_STEM_RE = re.compile(r"^[A-Za-z0-9_.-]{1,120}$")
QUOTE_NOTE = "USDT and USDC counted as $1"
BRIDGE_PASSWORD = Path("/etc/hummingbot-bridge/password")
BRIDGE_SCRIPT = "/home/hummingbot/hb_bridge.py"  # mounted into every bot container
# One balances run decrypts every connector and asks every exchange. On the live host that
# often needs 16-22s; a 20s inner kill left every card blank after a restart (HUD-38).
# Main's login step alone now takes ~40s (one decrypt per connector file), so the run needs
# about 50s there; the page refreshes in the background, so a long limit blocks nobody.
# Keep the client timeout a few seconds above the kill so docker exec is reaped cleanly.
BRIDGE_TIMEOUT = 150
BRIDGE_KILL_AFTER = 140  # ends the bridge inside the container before the client gives up
BALANCE_TTL = 600.0
# After a bridge failure, skip that container until this elapses (and keep last good data).
BRIDGE_FAIL_BACKOFF = 600.0
# Page snapshots refresh in the background; requests never wait on bridge/SQLite/Docker.
PAGE_REFRESH_TTL = 30.0
API_CREDS_TTL = 60.0
CONTAINER_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
AMOUNT_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
BALANCE_CACHE: dict[str, tuple[float, dict]] = {}
BALANCE_LOCKS: dict[str, threading.Lock] = {}
BALANCE_GUARD = threading.Lock()
BRIDGE_FAIL_UNTIL: dict[str, float] = {}
# Balance sweeps decrypt every connector and call every exchange. One at a time across
# five containers made a cold Accounts build wait about 2.5 minutes; running all five at
# once on a busy host ran them past BRIDGE_KILL_AFTER and lost every balance. Three at a
# time cuts the wait while keeping each sweep inside its ceiling. Only background
# rebuilds wait here, never a page request.
BRIDGE_CONCURRENCY = 3
BRIDGE_SLOT = threading.Semaphore(BRIDGE_CONCURRENCY)
# The password-free connectors listing starts no exchange calls, so it must not queue
# behind multi-second balance sweeps; it gets its own bound.
CONNECTOR_CONCURRENCY = 4
CONNECTOR_SLOT = threading.Semaphore(CONNECTOR_CONCURRENCY)
API_CREDS_CACHE: tuple[float, str, str] | None = None
API_CREDS_LOCK = threading.Lock()
PAGE_CACHE_LOCK = threading.Lock()
PAGE_STATE: dict[str, dict] = {
    "dashboard": {"rows": None, "problem": "", "built_at": None, "building": False},
    "accounts": {"accounts": None, "problem": "", "built_at": None, "building": False},
    "dryruns": {"runs": None, "problem": "", "built_at": None, "building": False},
}
logger = logging.getLogger("bot-page")


def secretish(text: str) -> bool:
    lowered = text.lower()
    if any(word in lowered for word in SECRET_WORDS):
        return True
    compact = text.strip()
    if len(compact) > 80:
        return True
    return False


def clean_value(value: str) -> str:
    return value.strip().strip("'\"").strip()


def api_credentials() -> tuple[str, str]:
    """Username and password from the API container env, reused for API_CREDS_TTL."""
    global API_CREDS_CACHE
    now = time.monotonic()
    cached = API_CREDS_CACHE
    if cached is not None and now - cached[0] < API_CREDS_TTL:
        return cached[1], cached[2]
    with API_CREDS_LOCK:
        cached = API_CREDS_CACHE
        if cached is not None and time.monotonic() - cached[0] < API_CREDS_TTL:
            return cached[1], cached[2]
        result = subprocess.run(
            [
                DOCKER,
                "inspect",
                "hummingbot-api",
                "--format",
                "{{range .Config.Env}}{{println .}}{{end}}",
            ],
            text=True,
            capture_output=True,
            timeout=15,
            check=True,
        )
        found = {}
        for line in result.stdout.splitlines():
            if "=" not in line:
                continue
            name, value = line.split("=", 1)
            if name in {"USERNAME", "PASSWORD"}:
                found[name] = value
        if "USERNAME" not in found or "PASSWORD" not in found:
            raise RuntimeError("API login is not available from the container environment.")
        API_CREDS_CACHE = (time.monotonic(), found["USERNAME"], found["PASSWORD"])
        return found["USERNAME"], found["PASSWORD"]


def api_get(path: str) -> tuple[int, object]:
    username, password = api_credentials()
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    request = urllib.request.Request(
        API_BASE + path,
        headers={"Authorization": "Basic " + token, "Accept": "application/json"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            raw = response.read(200_000)
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read(20_000)
        status = exc.code
    try:
        body = json.loads(raw.decode(errors="replace") or "null")
    except json.JSONDecodeError:
        body = None
    return status, body


def api_post(path: str, payload: dict) -> tuple[int, object]:
    """JSON POST to the local Hummingbot API with the same basic auth as api_get."""
    username, password = api_credentials()
    token = base64.b64encode(f"{username}:{password}".encode()).decode()
    body_bytes = json.dumps(payload).encode()
    request = urllib.request.Request(
        API_BASE + path,
        data=body_bytes,
        headers={
            "Authorization": "Basic " + token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            raw = response.read(200_000)
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read(20_000)
        status = exc.code
    try:
        body = json.loads(raw.decode(errors="replace") or "null")
    except json.JSONDecodeError:
        body = None
    return status, body


def load_labels() -> dict[str, dict[str, str]]:
    labels: dict[str, dict[str, str]] = {}
    if not LABELS_PATH.exists():
        return labels
    current = None
    for raw in LABELS_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        if not line.startswith(" ") and line.endswith(":"):
            current = line[:-1].strip()
            labels[current] = {"phase": "Unlabeled", "style": "Unlabeled"}
            continue
        if current is None or ":" not in line:
            continue
        key, value = line.strip().split(":", 1)
        value = clean_value(value)
        if key == "phase" and value in PHASES:
            labels[current]["phase"] = value
        elif key == "style":
            canonical = STYLE_CANONICAL.get(" ".join(value.lower().split()))
            if canonical:
                labels[current]["style"] = canonical
    return labels


SPOT_XEMM_SLUG = "spot-xemm"


def label_for(name: str, labels: dict[str, dict[str, str]]) -> tuple[str, str]:
    item = labels.get(name) or {}
    phase = item.get("phase") if item.get("phase") in PHASES else "Unlabeled"
    style = item.get("style") if item.get("style") in STYLES else "Unlabeled"
    return phase or "Unlabeled", style or "Unlabeled"


def bot_type(style: object) -> str:
    """One of BOT_TYPES' slugs, or unlabeled for anything outside them."""
    key = " ".join(str(style or "").strip().lower().split())
    return TYPE_STYLE_MATCH.get(key, UNLABELED_SLUG)


def rows_for_type(rows: list[dict], slug: str) -> list[dict]:
    return [row for row in rows if bot_type(row.get("style")) == slug]


def pnl_sum(
    rows: list[dict], market_prices: dict[str, Decimal] | None = None
) -> tuple[Decimal, int]:
    """Latest-run P&L for these bots, plus how many runs had no P&L read.

    A bot with no run and no fills adds nothing; a run whose review left P&L null,
    or whose trading numbers could not be read, is skipped and counted. A BTC Spot
    Directional bot counts with its card's P&L: balances now minus Start capital.
    When market_prices holds the account snapshot's prices, the BTC bot uses that same
    price so P&L and balances stay in step.
    """
    total = Decimal(0)
    skipped = 0
    for row in rows:
        if isinstance(row.get("btc"), dict) and not on_standby(row):
            # This bot sells BTC it already held, so its fills alone give no profit.
            btc_price = (market_prices or {}).get("BTC")
            pnl = btc_result(row, market_price=btc_price)["pnl"]
            if pnl is None:
                skipped += 1
            else:
                total += pnl
            continue
        trading = row.get("trading") or {}
        state = trading.get("state")
        if state == "unavailable":
            skipped += 1
            continue
        if state not in {"summary", "live", "ok"}:
            continue
        pnl = trading.get("pnl")
        if pnl is None:
            skipped += 1
        else:
            total += Decimal(pnl)
    return total, skipped


def bot_count_text(count: int) -> str:
    return f"{count} bot" + ("" if count == 1 else "s")


def skipped_note(skipped: int) -> str:
    if not skipped:
        return ""
    return f"{skipped} run{'s' if skipped != 1 else ''} not read, left out"


ACCOUNT_LABEL_KEYS = {
    "id", "name", "connector", "email", "acct_type", "sub_name", "purpose", "fund_type",
    "wallet", "address", "network", "note", "secret_file", "bots", "default", "updated_utc",
}


def yaml_scalar(raw: str) -> object:
    text = raw.strip()
    if text in {"", "''", '\"\"'}:
        return ""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {"'", '\"'}:
        if text[0] == '"':
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text[1:-1]
        return text[1:-1].replace("''", "'")
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in {"null", "~"}:
        return None
    try:
        return int(text)
    except ValueError:
        return text


def parse_account_labels_yaml(text: str) -> dict:
    """The flat schema-1 label file: top-level keys and an accounts list of scalar maps.

    The page runs with Python only, so this reads the shape labelctl.py writes instead of
    importing a YAML library. Nested lists (bots) and unknown keys are ignored.
    """
    data: dict = {"schema": None, "accounts": []}
    current: dict | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        line = raw.rstrip()
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0 and not stripped.startswith("- "):
            if ":" not in stripped:
                continue
            key, _, value = stripped.partition(":")
            key = key.strip()
            if key == "accounts":
                data["accounts"] = []
                current = None
            else:
                data[key] = yaml_scalar(value)
            continue
        if stripped.startswith("- "):
            item = stripped[2:]
            if ":" not in item:
                continue
            key = item.split(":", 1)[0].strip()
            if key not in ACCOUNT_LABEL_KEYS:
                continue
            current = {}
            data["accounts"].append(current)
            k, _, v = item.partition(":")
            current[k.strip()] = yaml_scalar(v)
            continue
        if current is not None and ":" in stripped:
            key, _, value = stripped.partition(":")
            key = key.strip()
            if key in ACCOUNT_LABEL_KEYS:
                current[key] = yaml_scalar(value)
    return data


def load_account_labels() -> list[dict]:
    """Account label rows from labels.yml, or none when the file is missing or unusable."""
    try:
        if not ACCOUNT_LABELS_PATH.exists():
            return []
        parsed = parse_account_labels_yaml(ACCOUNT_LABELS_PATH.read_text(encoding="utf-8"))
    except OSError:
        return []
    if not isinstance(parsed, dict) or parsed.get("schema") != 1:
        return []
    rows = parsed.get("accounts")
    if not isinstance(rows, list):
        return []
    clean: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        connector = str(row.get("connector") or "").strip()
        if not connector:
            continue
        acct_type = str(row.get("acct_type") or "main").strip().lower()
        purpose = str(row.get("purpose") or "bot").strip().lower()
        if acct_type not in {"main", "sub"}:
            acct_type = "main"
        if purpose not in {"bot", "vault"}:
            purpose = "bot"
        default = row.get("default") is True and purpose != "vault"
        fund_type = str(row.get("fund_type") or "").strip().lower()
        if fund_type not in FUND_TYPES:
            fund_type = ""
        address = str(row.get("address") or "").strip()
        if not ADDRESS_RE.fullmatch(address):
            address = ""
        clean.append(
            {
                "id": str(row.get("id") or "").strip(),
                "name": str(row.get("name") or "").strip(),
                "connector": connector,
                "email": str(row.get("email") or "").strip(),
                "acct_type": acct_type,
                "sub_name": str(row.get("sub_name") or "").strip(),
                "purpose": purpose,
                "fund_type": fund_type,
                "wallet": str(row.get("wallet") or "").strip(),
                "address": address,
                "network": str(row.get("network") or "").strip().lower(),
                "note": str(row.get("note") or "").strip(),
                "secret_file": str(row.get("secret_file") or "").strip(),
                "default": default,
            }
        )
    return clean


def load_wallet_balances() -> dict:
    """Last public balances written by walletbal.py, keyed by label id. Missing file is empty."""
    try:
        parsed = json.loads(WALLET_BALANCES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = parsed.get("balances") if isinstance(parsed, dict) else None
    if not isinstance(rows, dict):
        return {}
    return {key: row for key, row in rows.items() if isinstance(key, str) and isinstance(row, dict)}


WALLET_REFRESH_LOCK = threading.Lock()
WALLET_REFRESH_STATE = {"last": 0.0}
WALLET_REFRESH_TIMEOUT = 90


def _run_wallet_command(argv: list[str], timeout: int) -> tuple[int, str]:
    """Run a wallet helper in its own process group so a timeout kills walletbal.py too.

    runuser starts the script as another user; killing only runuser would leave the
    script running and the next refresh queued behind it.
    """
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        _out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except ProcessLookupError:
            pass
        try:
            proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
        raise
    return proc.returncode, err or ""


def _log_wallet_failure(message: str, rc: int, err: str) -> None:
    detail = " ".join((err or "").split())[:300]
    logger.warning("%s: rc=%s%s", message, rc, f" ({detail})" if detail else "")


def refresh_wallet_balances() -> None:
    """Re-read the Vault wallets' public balances, at most once per BALANCE_TTL.

    It runs in a background thread during Accounts builds, so a slow chain call never
    holds up the page. walletbal.py runs as the file owner, keeps the last good read when
    a chain call fails, and writes atomically. The ACL mask is restored as the file owner
    too, never as root on a path other users can replace. Skipped when the script or
    labels are missing. Never raises: a failed refresh keeps the old file.
    """
    script = ACCOUNT_LABELS_PATH.with_name("walletbal.py")
    if not script.is_file() or not ACCOUNT_LABELS_PATH.is_file():
        return
    if not WALLET_REFRESH_LOCK.acquire(blocking=False):
        return
    try:
        now = time.monotonic()
        last = WALLET_REFRESH_STATE["last"]
        if last and now - last < BALANCE_TTL:
            return
        WALLET_REFRESH_STATE["last"] = now
        try:
            rc, err = _run_wallet_command(
                ["runuser", "-u", "hummingbot", "--", "/usr/bin/python3", str(script),
                 "--labels", str(ACCOUNT_LABELS_PATH), "--out", str(WALLET_BALANCES_PATH)],
                WALLET_REFRESH_TIMEOUT,
            )
        except Exception as exc:  # timeout or missing tool: keep the last file
            logger.warning("wallet balances refresh failed: %s", type(exc).__name__)
            return
        if rc != 0:
            _log_wallet_failure("wallet balances refresh failed", rc, err)
            return
        try:
            # A rewrite zeroes the ACL mask; restore it as the file owner, never as root.
            rc, err = _run_wallet_command(
                ["runuser", "-u", "hummingbot", "--", "setfacl", "-m", "m::rw",
                 str(WALLET_BALANCES_PATH)],
                10,
            )
        except Exception as exc:
            logger.warning("wallet balances ACL restore failed: %s", type(exc).__name__)
            return
        if rc != 0:
            _log_wallet_failure("wallet balances ACL restore failed", rc, err)
    finally:
        WALLET_REFRESH_LOCK.release()


def same_public_address(left: str, right: str) -> bool:
    if left.startswith("0x") and right.startswith("0x"):
        return left.lower() == right.lower()
    return left == right


def chain_assets(label: dict, balances: dict) -> tuple[list[tuple[str, str]], object, bool]:
    """Assets from the balance file for one Vault wallet. True means the read is missing or failed."""
    address = str(label.get("address") or "").strip()
    network = str(label.get("network") or "").strip().lower()
    if not address or not network:
        return [], None, False
    snap = balances.get(label.get("id") or "")
    if not isinstance(snap, dict) or not same_public_address(str(snap.get("address") or ""), address):
        return [], None, True
    fetched = snap.get("fetched_unix")
    if snap.get("ok") is not True:
        return [], fetched, True
    assets: list[tuple[str, str]] = []
    for item in snap.get("assets") or []:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("symbol") or "").strip()
        amount = str(item.get("amount") or "").strip()
        if symbol and amount:
            assets.append((symbol, amount))
    return assets, fetched, False


def match_account_label(connector: str, labels: list[dict]) -> dict | None:
    """The default row for a connector, else its single non-default row; never a guess."""
    if not connector:
        return None
    candidates = [row for row in labels if row.get("connector") == connector]
    defaults = [row for row in candidates if row.get("default")]
    if len(defaults) == 1:
        return defaults[0]
    if not defaults and len(candidates) == 1:
        return candidates[0]
    return None


def short_network(network: str) -> str:
    value = (network or "").strip().lower()
    if not value:
        return ""
    return NETWORK_SHORT.get(value, value)


def account_market(connector: str) -> str:
    """spot or perps from the connector id; a dotted alias keeps its base connector's market."""
    base = (connector or "").split(".", 1)[0]
    return "perps" if base.endswith("_perpetual") else "spot"


def account_chip_parts(connector: str, label: dict) -> list[tuple[str, str]]:
    """(css class, text) for the market, main/sub, fund type and network chips of one label."""
    market = account_market(connector)
    acct_type = str(label.get("acct_type") or "main").strip().lower()
    parts = [("chip chip-market", market), ("chip", "sub" if acct_type == "sub" else "main")]
    fund_type = str(label.get("fund_type") or "").strip().lower()
    if fund_type in FUND_TYPES:
        parts.append((f"chip chip-fund-{fund_type}", fund_type))
    network = short_network(str(label.get("network") or ""))
    if network:
        parts.append(("chip", network))
    return parts


def account_chips(connector: str, label: dict) -> list[str]:
    return [text for _css, text in account_chip_parts(connector, label)]


def short_address(address: object) -> str:
    value = str(address or "").strip()
    if not ADDRESS_RE.fullmatch(value):
        return ""
    return f"{value[:4]}...{value[-4:]}"


def sub_account_name(label: dict) -> str:
    """A sub account's own name, else its label name; blank for a main account.

    labelctl.py allows sub_name only on sub rows and may leave it blank, so name is the fallback.
    """
    if str(label.get("acct_type") or "").strip().lower() != "sub":
        return ""
    return str(label.get("sub_name") or "").strip() or str(label.get("name") or "").strip()


def identity_entries(label: dict, sub_name_line: bool = False) -> list[tuple[str, str, str]]:
    """Sub-account name, email then wallet, each an identity line; wallet carries its valid full address.

    With sub_name_line, a sub account shows its sub_name above the email. When sub_name is
    blank the label name stands in, and an email equal to the sub name is shown once.
    """
    entries: list[tuple[str, str, str]] = []
    email = str(label.get("email") or "").strip()
    if sub_name_line and (name := sub_account_name(label)) and name != email:
        entries.append(("name", name, ""))
    if email:
        entries.append(("email", email, ""))
    wallet = str(label.get("wallet") or "").strip()
    if wallet:
        address = str(label.get("address") or "").strip()
        entries.append(("wallet", wallet, address if short_address(address) else ""))
    return entries


def identity_text(label: dict) -> str:
    lines = []
    for kind, value, address in identity_entries(label):
        if kind == "wallet" and address:
            lines.append(f"{short_address(address)} {value}")
        else:
            lines.append(value)
    return "\n".join(lines)


def chips_markup(connector: str, label: dict) -> str:
    pieces = [
        f'<span class="{css}">{html.escape(text)}</span>'
        for css, text in account_chip_parts(connector, label)
    ]
    return f'<span class="chips">{"".join(pieces)}</span>'


def identity_markup(label: dict, sub_name_line: bool = False) -> str:
    parts = []
    for kind, value, address in identity_entries(label, sub_name_line=sub_name_line):
        if kind == "wallet" and address:
            content = (
                f'<span class="addr" title="{html.escape(address)}">'
                f"{html.escape(short_address(address))}</span> {html.escape(value)}"
            )
        else:
            content = html.escape(value)
        parts.append(f'<p class="identity">{content}</p>')
    return "".join(parts)


def account_purpose(row: dict) -> str:
    label = row.get("label") or {}
    return "vault" if str(label.get("purpose") or "bot").lower() == "vault" else "bot"


def instance_root(name: str) -> Path | None:
    preferred = Path("/var/lib/openbot/hb-instances") / name
    if (preferred / "conf" / "scripts").is_dir():
        return preferred
    result = subprocess.run(
        [DOCKER, "inspect", name, "--format", "{{json .Mounts}}"],
        text=True,
        capture_output=True,
        timeout=15,
    )
    if result.returncode != 0:
        return None
    try:
        mounts = json.loads(result.stdout or "[]")
    except json.JSONDecodeError:
        return None
    for mount in mounts:
        if mount.get("Destination") == "/home/hummingbot/conf" and mount.get("Source"):
            return Path(mount["Source"]).parent
    return None


def simple_yaml(path: Path) -> tuple[dict[str, str], dict[str, list[str]]]:
    scalars: dict[str, str] = {}
    lists: dict[str, list[str]] = {}
    current_list = None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("  - ") or raw.startswith("- "):
            if current_list:
                item = clean_value(raw.split("-", 1)[1])
                if item and not secretish(item) and ".." not in item and not item.startswith("/"):
                    lists.setdefault(current_list, []).append(item)
            continue
        if raw.startswith(" "):
            continue
        current_list = None
        if ":" not in raw:
            continue
        key, value = raw.split(":", 1)
        key = key.strip()
        if secretish(key):
            continue
        value = clean_value(value)
        if value in {"", "[]", "{}", "null", "~"}:
            current_list = key
            continue
        if secretish(value):
            continue
        scalars[key] = value
    return scalars, lists


def venue_name(connector: str) -> str:
    token = connector.split(".", 1)[0].split("_", 1)[0]
    return VENUE_NAMES.get(token, token.capitalize())


def leg_prefix(key: str, bare: str, suffix: str) -> str | None:
    if key == bare:
        return ""
    if key.endswith(suffix):
        return key[: -len(suffix)]
    return None


def collect_markets(conf: Path, script_path: Path, seen: set[Path] | None = None) -> tuple[list[tuple[str, str]], str]:
    """A connector and a pair form one leg when their keys share a prefix:
    maker_connector with maker_trading_pair, connector_name with trading_pair.
    Legs keep file order, which is the order the card lists them in.
    """
    seen = seen or set()
    if script_path in seen or not script_path.is_file():
        return [], ""
    seen.add(script_path)
    scalars, lists = simple_yaml(script_path)
    by_prefix: dict[str, list[str]] = {}
    for key, value in scalars.items():
        prefix = leg_prefix(key, "connector_name", "_connector")
        # candles_connector is a public price feed, not a login the bot trades with.
        if prefix is not None and prefix != "candles" and CONNECTOR_RE.fullmatch(value):
            by_prefix.setdefault(prefix, ["", ""])[0] = value
        prefix = leg_prefix(key, "trading_pair", "_trading_pair")
        if prefix is not None and PAIR_RE.fullmatch(value):
            by_prefix.setdefault(prefix, ["", ""])[1] = value
    legs = [(connector, pair) for connector, pair in by_prefix.values()]
    script_name = scalars.get("script_file_name", "")
    if script_name and (secretish(script_name) or "/" in script_name or ".." in script_name):
        script_name = ""
    for item in lists.get("controllers_config", []):
        if not item.endswith((".yml", ".yaml")):
            continue
        child = conf / "controllers" / Path(item).name
        child_legs, _child_script = collect_markets(conf, child, seen)
        legs.extend(child_legs)
    return legs, script_name


def traded_venue(legs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """A BTC Spot Directional bot trades one pair on one venue. Its controller also names a
    candles_connector, a price feed with no pair, which is neither a venue nor a balance to ask."""
    return [leg for leg in legs if leg[1]][:1]


def unique(items: list) -> list:
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def one_off(settings: Path) -> bool:
    scalars, _lists = simple_yaml(settings)
    return scalars.get("script_file_name", "").endswith("_once.py")


def perp_one_off(settings: Path) -> bool:
    """A one-off script of the perps strategy, such as a position read or a close-out."""
    scalars, _lists = simple_yaml(settings)
    return scalars.get("script_file_name", "").startswith("perp")


def strategy_kind(settings: str, script: str = "") -> str:
    """The XEMM type a settings file belongs to, or "" when its names do not say."""
    if "spot_xemm" in settings:
        return "spot-xemm"
    if "perp_xemm" in settings or script.startswith("perp_xemm"):
        return "perps-xemm"
    return ""


def settings_kind(settings: Path) -> str:
    scalars, _lists = simple_yaml(settings)
    return strategy_kind(settings.name, scalars.get("script_file_name", ""))


def settings_by_log(root: Path | None) -> list[Path]:
    """The settings files this bot has run, most recent log first."""
    if root is None:
        return []
    scripts = root / "conf" / "scripts"
    logs = root / "logs"
    if not scripts.is_dir() or not logs.is_dir():
        return []
    files = {path.name: path for path in scripts.glob("*.yml") if ".bak" not in path.name}
    ordered = sorted(logs.glob("logs_*.log"), key=lambda path: path.stat().st_mtime, reverse=True)
    names = [log.name[len("logs_") : -len(".log")] + ".yml" for log in ordered]
    return [files[name] for name in names if name in files]


def running_kind(root: Path | None) -> str:
    """The XEMM type a running bot is on now, or "" for a one-off or an unknown type."""
    newest = next(iter(settings_by_log(root)), None)
    return "" if newest is None or one_off(newest) else settings_kind(newest)


def active_script(root: Path | None, slug: str = UNLABELED_SLUG) -> tuple[str, list[tuple[str, str]]]:
    """The bot's newest strategy and its legs. A typed card passes its type as `slug`, and
    a run of the other XEMM type is then passed over: a container can change type, and
    its earlier runs stay in its folder."""
    if root is None:
        return "", []
    # One-off checks (scripts named *_once.py, such as a position read or a close)
    # run between strategy runs on the same bot. The card describes the bot's
    # strategy, so they are passed over unless no strategy of any type has run.
    ran = settings_by_log(root)
    strategies = [settings for settings in ran if not one_off(settings)]
    if slug == UNLABELED_SLUG:
        matching = strategies
    else:
        matching = [settings for settings in strategies if settings_kind(settings) in {"", slug}]
    chosen = next(iter(matching if strategies else ran), None)
    if chosen is None:
        return "", []
    legs, script_name = collect_markets(root / "conf", chosen)
    shown = script_name or chosen.name
    if script_name and script_name != chosen.name:
        shown = f"{script_name} ({chosen.name})"
    return shown, unique(legs)


def settings_name(shown_script: str) -> str:
    """The settings file behind the card's script line, which names its SQLite file."""
    shown, settings = script_parts(shown_script)
    if settings:
        return settings
    if shown.endswith((".yml", ".yaml")):
        return shown
    return ""


def sqlite_path(root: Path, settings: str) -> Path | None:
    """The data file Hummingbot keeps for one settings file. Only a plain file name can
    name it, so a value from a page request never reaches a path."""
    name = Path(settings).name
    for suffix in (".yml", ".yaml"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    file_name = name + ".sqlite"
    if not SQLITE_NAME_RE.fullmatch(file_name):
        return None
    return root / "data" / file_name


def read_trade_file(path: Path) -> dict:
    """One strategy file's fills, funding rows and first order.

    The connection is read-only, refuses writes and closes in finally. A writing bot
    waits up to 1 s for the read, and this page never opens a file it did not find.
    """
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
    try:
        connection.execute("PRAGMA query_only = 1")
        rows = connection.execute(
            "SELECT timestamp, market, base_asset, quote_asset, trade_type, price, amount,"
            " COALESCE(trade_fee_in_quote, 0), order_id FROM TradeFill ORDER BY timestamp"
        ).fetchall()
        funding = connection.execute("SELECT timestamp, amount FROM FundingPayment").fetchall()
        orders = [
            row[0]
            for row in connection.execute(
                'SELECT creation_timestamp FROM "Order" WHERE creation_timestamp IS NOT NULL'
                " ORDER BY creation_timestamp"
            )
        ]
    finally:
        connection.close()
    return {
        "fills": [row[:8] for row in rows],
        "fill_orders": [row[8] for row in rows],  # one order id per fill, in the same order
        "funding": funding,
        "first_order": orders[0] if orders else None,
        "orders": orders,
    }


def cached_trade_file(path: Path) -> dict | None:
    """A file's reading, reused until its size or modified time changes."""
    if not path.is_file():
        return None
    stat = path.stat()
    cached = TRADING_CACHE.get(str(path))
    if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
        return cached[2]
    data = read_trade_file(path)
    TRADING_CACHE[str(path)] = (stat.st_size, stat.st_mtime_ns, data)
    return data


def one_off_settings_files(root: Path) -> list[Path]:
    """Settings files on the bot whose script is a one-off run, such as a close-out."""
    folder = root / "conf" / "scripts"
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.glob("*.yml")):
        if ".bak" in path.name:
            continue
        try:
            if one_off(path):
                found.append(path)
        except OSError:
            continue
    return found


def funding_time_ms(value) -> float | None:
    """FundingPayment timestamp in milliseconds for the trading window check.

    TradeFill and Order store milliseconds. Some connectors write FundingPayment as
    milliseconds / 1e6 (hb1 records 1797138 next to fills near 1797138e6 ms). Whole
    seconds also appear. Magnitude picks the unit so millisecond rows stay as written
    instead of rescaling every funding row the same way.
    """
    if value is None:
        return None
    moment = float(value)
    if moment >= 1e11:
        return moment  # already milliseconds (year ~1973+)
    if moment >= 1e8:
        return moment * 1000.0  # seconds
    return moment * 1_000_000.0  # milliseconds / 1e6


def summarize_trades(readings: list[dict], start: int | None) -> dict:
    """P&L, volume and fills from the counted TradeFill rows.

    A fill counts when its quote is treated as $1 and it happened at or after the
    strategy's first order. Holdings are netted per asset across venues and marked at
    that asset's last fill price; funding payments are added to P&L.
    """
    cash = fees = funding = volume = Decimal(0)
    held: dict[str, Decimal] = {}
    last_price: dict[str, tuple[int, Decimal]] = {}
    count = excluded = 0
    last_fill = None
    for reading in readings:
        for timestamp, amount in reading["funding"]:
            moment = funding_time_ms(timestamp)
            if start is not None and moment is not None and moment < start:
                continue
            funding += Decimal(str(amount or 0))
        for row in reading["fills"]:
            timestamp, _market, base, quote, side, price, quantity, fee = row
            if start is not None and timestamp is not None and timestamp < start:
                continue
            if (quote or "").upper() not in PAR_QUOTES:
                excluded += 1
                continue
            side = (side or "").upper()
            if side not in {"BUY", "SELL"}:
                continue
            price_decimal = Decimal(str(price)) / SCALE
            amount_decimal = Decimal(str(quantity)) / SCALE
            fee_decimal = Decimal(str(fee)) / SCALE
            asset = BASE_ALIASES.get((base or "").upper(), (base or "").upper())
            notional = price_decimal * amount_decimal
            volume += notional
            fees += fee_decimal
            if side == "SELL":
                cash += notional
                held[asset] = held.get(asset, Decimal(0)) - amount_decimal
            else:
                cash -= notional
                held[asset] = held.get(asset, Decimal(0)) + amount_decimal
            moment = int(timestamp) if timestamp is not None else 0
            known = last_price.get(asset)
            if known is None or moment >= known[0]:
                last_price[asset] = (moment, price_decimal)
            count += 1
            last_fill = moment if last_fill is None else max(last_fill, moment)
    marked = sum(
        (quantity * last_price[asset][1] for asset, quantity in held.items() if asset in last_price),
        Decimal(0),
    )
    return {
        "pnl": cash - fees + funding + marked,
        "volume": volume,
        "fills": count,
        "excluded": excluded,
        "last_fill": last_fill,
    }


def trading_summary(root: Path | None, settings: str, extra_files: list[Path] | None = None) -> dict:
    """The numbers for one card, or a state that keeps the rest of the page loading.

    extra_files are one-off trade files the card owns (the BTC card's manual orders on its
    own account and pair); the fills among them before the strategy's first order are
    left out like any other.
    """
    empty = {"state": "empty", "excluded": 0}
    if root is None or not settings:
        return empty
    try:
        strategy_file = sqlite_path(root, settings)
        if strategy_file is None:
            return empty
        strategy = cached_trade_file(strategy_file)
        if strategy is None:
            return empty
        start = strategy["first_order"]
        if start is None:
            fill_times = [int(row[0]) for row in strategy["fills"] if row[0] is not None]
            start = min(fill_times) if fill_times else None
        readings = [strategy]
        for settings_file in one_off_settings_files(root):
            # Perps close-outs (perp_*_once.py) belong to the run they close. Spot one-offs
            # (spot_market_once.py seeds and leftover sells) are inventory moves, not a run:
            # the card ignores them, so seeds, sells and tests of other assets never count.
            if not perp_one_off(settings_file):
                continue
            one_off_file = sqlite_path(root, settings_file.name)
            if one_off_file is None or one_off_file == strategy_file:
                continue
            reading = cached_trade_file(one_off_file)
            if reading is not None:
                readings.append(reading)
        for extra in extra_files or []:
            if extra == strategy_file:
                continue
            reading = cached_trade_file(extra)
            if reading is not None:
                readings.append(reading)
        summary = summarize_trades(readings, start)
    except Exception as exc:  # a locked or damaged file costs this strip, not the page
        logger.warning("trading numbers unavailable: %s", type(exc).__name__)
        return {"state": "unavailable", "excluded": 0}
    if not summary["fills"]:
        return {"state": "empty", "excluded": summary["excluded"]}
    return {"state": "ok", "start": start, **summary}


def settings_stem(settings: str) -> str:
    """A settings file's name without folder or .yml, the form run summaries name it by."""
    name = Path(settings or "").name
    for suffix in (".yml", ".yaml"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name if SETTINGS_STEM_RE.fullmatch(name) else ""


def utc_milliseconds(value: object, field: str) -> int | None:
    """An ISO UTC time from a run summary in milliseconds, or None when it was not read."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} is not a time")
    text = value.strip()
    # fromisoformat before Python 3.11 refuses the Z suffix.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{field} is not a time") from None
    if moment.tzinfo is None:
        raise ValueError(f"{field} has no time zone")
    try:
        return round(moment.timestamp() * 1000)
    except (OverflowError, OSError):
        raise ValueError(f"{field} is out of range") from None


def summary_number(body: dict, field: str) -> Decimal | None:
    value = body.get(field)
    if value is None:
        return None
    # bool is an int in Python, and a JSON true is not an amount.
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise ValueError(f"{field} is not a number")
    number = Decimal(value)
    if not number.is_finite():
        raise ValueError(f"{field} is not a number")
    return number


def summary_text(body: dict, field: str) -> str | None:
    value = body.get(field)
    if not isinstance(value, str):
        return None
    return short(value) or None


def parse_run_summary(raw: bytes) -> dict:
    """One schema 1 run-summary.json as a card uses it.

    A null value stays None, so the card says "not read" instead of estimating it, and
    numbers are kept exactly as written, corrected files included. A file the card
    cannot place or trust raises ValueError with a short reason for the log.
    """
    try:
        body = json.loads(raw.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ValueError("bad JSON") from None
    if not isinstance(body, dict):
        raise ValueError("bad JSON")
    schema = body.get("schema")
    if type(schema) is not int or schema != 1:
        raise ValueError("unknown schema")
    run = body.get("run_number")
    if type(run) is not int or run < 1:
        raise ValueError("run_number is not a run number")
    container = body.get("container")
    if not isinstance(container, str) or not CONTAINER_RE.fullmatch(container):
        raise ValueError("container is not a container name")
    settings = body.get("settings")
    stem = settings_stem(settings) if isinstance(settings, str) else ""
    if not stem:
        raise ValueError("settings is not a settings file name")
    fills = body.get("fills")
    if fills is not None and (type(fills) is not int or fills < 0):
        raise ValueError("fills is not a count")
    pair = body.get("pair")
    if pair is not None and not isinstance(pair, str):
        raise ValueError("pair is not text")
    venues = body.get("venues")
    if venues is not None and (
        not isinstance(venues, list) or not all(isinstance(venue, str) for venue in venues)
    ):
        raise ValueError("venues is not a list of names")
    # Duration is the review's own text ("13 min"); null or missing stays blank, never estimated.
    return {
        "run": run,
        "container": container,
        "settings": stem,
        "start": utc_milliseconds(body.get("start_utc"), "start_utc"),
        "end": utc_milliseconds(body.get("end_utc"), "end_utc"),
        "duration": summary_text(body, "duration"),
        "pnl": summary_number(body, "net_pnl_usd"),
        "volume": summary_number(body, "volume_usd"),
        "fills": fills,
        "result": summary_text(body, "result"),
        "quote_note": summary_text(body, "quote_note"),
        "pair": pair.strip() if pair else None,
        "venues": [venue.strip() for venue in venues or [] if venue.strip()],
    }


def cached_run_summary(path: Path) -> tuple[dict | None, int]:
    """A summary file's reading and modified time, reused until its size or modified
    time changes, so a skipped file is logged once per version, not on every refresh."""
    label = path.parent.parent.name[:80]
    try:
        stat = path.stat()
        cached = RUN_SUMMARY_CACHE.get(str(path))
        if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
            return cached[2], stat.st_mtime_ns
        raw = b"" if stat.st_size > RUN_SUMMARY_MAX_BYTES else path.read_bytes()
    except OSError as exc:
        logger.warning("run summary skipped (%s): %s", label, type(exc).__name__)
        return None, 0
    summary = None
    try:
        if stat.st_size > RUN_SUMMARY_MAX_BYTES:
            raise ValueError("file is too large")
        summary = parse_run_summary(raw)
    except ValueError as exc:
        logger.warning("run summary skipped (%s): %s", label, exc)
    except Exception as exc:  # one odd file costs its own run, never the page build
        logger.warning("run summary skipped (%s): %s", label, type(exc).__name__)
    RUN_SUMMARY_CACHE[str(path)] = (stat.st_size, stat.st_mtime_ns, summary)
    return summary, stat.st_mtime_ns


def load_run_summaries() -> dict[tuple[str, str], list[dict]]:
    """Reviewed runs grouped by container and settings file, newest run first.

    Runs that share a settings file also share its trade file, so each run's numbers
    come from its own summary rather than from recounting that file.
    """
    try:
        paths = sorted(RUNS_ROOT.glob(RUN_SUMMARY_GLOB)) if RUNS_ROOT.is_dir() else []
    except OSError as exc:
        logger.warning("run summaries unavailable: %s", type(exc).__name__)
        return {}
    newest: dict[tuple[str, str, int], tuple[int, dict]] = {}
    for path in paths:
        summary, modified = cached_run_summary(path)
        if summary is None:
            continue
        key = (summary["container"], summary["settings"], summary["run"])
        kept = newest.get(key)
        # Two files for one run (a rewritten copy) keep the later one, so a run never
        # shows twice.
        if kept is None or modified > kept[0]:
            newest[key] = (modified, summary)
    groups: dict[tuple[str, str], list[dict]] = {}
    for (container, stem, _run), (_modified, summary) in newest.items():
        groups.setdefault((container, stem), []).append(summary)
    for runs in groups.values():
        runs.sort(key=lambda item: item["run"], reverse=True)
    return groups


def live_run(root: Path, end_ms: int, kind: str = "") -> dict | None:
    """Fills recorded after the newest reviewed run ended, or None when there are none.

    Every trade file in the container's data folder counts, close-outs included, chosen
    by time and not by whether its settings file is still in conf/scripts. end_utc is
    written to the second, so a fill inside that second belongs to the reviewed run.
    One-off connector-test files (*_once.sqlite) are left out: a test order is not a run.
    So are files of the other XEMM type when `kind` names the card's own.
    """
    data = root / "data"
    if not data.is_dir():
        return None
    boundary = (end_ms // 1000 + 1) * 1000
    readings = []
    for path in sorted(data.glob("*.sqlite")):
        if not SQLITE_NAME_RE.fullmatch(path.name):
            continue
        if ONE_OFF_TRADE_FILE_RE.search(path.name):
            continue
        if kind and strategy_kind(path.name) not in {"", kind}:
            continue
        reading = cached_trade_file(path)
        if reading is not None:
            readings.append(reading)
    summary = summarize_trades(readings, boundary)
    if not summary["fills"] and not summary["excluded"]:
        return None
    orders = [moment for reading in readings for moment in reading.get("orders", []) if moment >= boundary]
    fill_times = [
        int(row[0]) for reading in readings for row in reading["fills"] if row[0] is not None and row[0] >= boundary
    ]
    start = min(orders) if orders else min(fill_times, default=None)
    return {"start": start, **summary}


def run_trading(root: Path | None, container: str, settings: str, groups: dict) -> dict | None:
    """The strip's numbers from the card's reviewed runs, or None when it has none."""
    stem = settings_stem(settings)
    runs = groups.get((container, stem)) if stem else None
    if not runs:
        return None
    latest = runs[0]
    if root is not None and latest["end"] is not None:
        try:
            live = live_run(root, latest["end"], strategy_kind(stem))
        except Exception as exc:  # a locked or damaged file costs the live count, not the strip
            logger.warning("live run fills unavailable for %s: %s", container, type(exc).__name__)
            return {**latest, "state": "summary", "previous": runs, "live_unavailable": True}
        if live is not None:
            # Live length is unknown until its summary appears; All Runs lists finished only.
            return {
                **live,
                "state": "live",
                "run": latest["run"] + 1,
                "duration": None,
                "previous": runs,
            }
    # All Runs includes the run on the strip, newest first.
    return {**latest, "state": "summary", "previous": runs}


def manila_time(milliseconds: int) -> str:
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=MANILA)
    hour = moment.hour % 12 or 12
    half = "AM" if moment.hour < 12 else "PM"
    return f"{MONTHS[moment.month - 1]} {moment.day}, {hour}:{moment.minute:02d} {half}"


def manila_date(milliseconds: int) -> str:
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=MANILA)
    return f"{MONTHS[moment.month - 1]} {moment.day}"


def money(value: Decimal, signed: bool = False) -> str:
    """Under $1 keeps four decimals, under $10,000 two, and larger sums whole dollars."""
    magnitude = abs(value)
    if magnitude < 1:
        digits = f"{magnitude:,.4f}"
    elif magnitude < 10_000:
        digits = f"{magnitude:,.2f}"
    else:
        digits = f"{magnitude:,.0f}"
    if value < 0:
        return "\u2212$" + digits
    if signed and value > 0:
        return "+$" + digits
    return "$" + digits


def normalize_asset(symbol: str) -> str:
    """Uppercase symbol with Hyperliquid spot aliases folded to the underlying name."""
    key = (symbol or "").strip().upper()
    return BASE_ALIASES.get(key, key)


def unit_price_usdt(symbol: str, prices: dict[str, Decimal]) -> Decimal | None:
    """USDT price of one unit: stables at $1, otherwise a price from the given map.

    The map is filled from current market quotes first, with the latest bot fill price
    only as fallback when no market quote exists. An asset with no entry has no price
    here and is left out of USDT totals and the pie so the card says so instead of
    guessing.
    """
    key = normalize_asset(symbol)
    if not key:
        return None
    if key in PAR_QUOTES:
        return Decimal(1)
    return prices.get(key)


def collect_fill_prices(container_names: list[str]) -> dict[str, Decimal]:
    """Latest fill price per base asset across every bot's strategy SQLite files.

    Only fills whose quote is treated as $1 (PAR_QUOTES) count, matching the Trading
    strip. The newest timestamp wins when several bots traded the same asset.
    """
    latest: dict[str, tuple[int, Decimal]] = {}
    for name in container_names:
        root = instance_root(name)
        if root is None:
            continue
        data = root / "data"
        if not data.is_dir():
            continue
        for path in sorted(data.glob("*.sqlite")):
            if not SQLITE_NAME_RE.fullmatch(path.name):
                continue
            try:
                reading = cached_trade_file(path)
            except Exception as exc:  # one damaged file never blanks the Accounts page
                logger.warning("fill prices unavailable in %s: %s", path.name, type(exc).__name__)
                continue
            if reading is None:
                continue
            for row in reading["fills"]:
                timestamp, _market, base, quote, _side, price, _quantity, _fee = row
                if (quote or "").upper() not in PAR_QUOTES:
                    continue
                asset = normalize_asset(base or "")
                if not asset or asset in PAR_QUOTES:
                    continue
                try:
                    price_decimal = Decimal(str(price)) / SCALE
                except Exception:
                    continue
                if price_decimal <= 0:
                    continue
                moment = int(timestamp) if timestamp is not None else 0
                known = latest.get(asset)
                if known is None or moment >= known[0]:
                    latest[asset] = (moment, price_decimal)
    return {asset: pair[1] for asset, pair in latest.items()}


def _take_usdt_prices(price_map: object, assets: set[str], found: dict[str, Decimal]) -> None:
    """Copy positive ASSET-USDT/USDC/USD prices from a pair->price map into found."""
    if not isinstance(price_map, dict):
        return
    for asset in assets:
        if asset in found:
            continue
        for quote in ("USDT", "USDC", "USD"):
            raw = price_map.get(f"{asset}-{quote}")
            if raw is None:
                continue
            try:
                price = Decimal(str(raw))
            except Exception:
                continue
            if price > 0:
                found[asset] = price
                break


def collect_market_prices(assets: set[str]) -> dict[str, Decimal]:
    """USDT unit prices from the local Hummingbot API for the requested assets.

    Uses the shared ticker pool when it already has a pair, then asks Binance public
    prices for any still missing. Failures leave the asset unpriced so the card notes
    the missing source rather than inventing a value.
    """
    wanted = {asset for asset in assets if asset and asset not in PAR_QUOTES}
    if not wanted:
        return {}
    found: dict[str, Decimal] = {}
    try:
        status, body = api_get("/market-data/pool-prices")
    except Exception as exc:
        logger.warning("market pool prices unavailable: %s", type(exc).__name__)
        status, body = 0, None
    if status == 200 and isinstance(body, dict):
        _take_usdt_prices(body.get("prices"), wanted, found)
    missing = sorted(asset for asset in wanted if asset not in found)
    if missing:
        # Warm the public ticker pool so rates and pool-prices can resolve common pairs.
        try:
            api_get("/market-data/tickers?connectors=binance")
        except Exception as exc:
            logger.warning("market tickers unavailable: %s", type(exc).__name__)
        try:
            status, body = api_post(
                "/market-data/rates",
                {"trading_pairs": [f"{asset}-USDT" for asset in missing]},
            )
        except Exception as exc:
            logger.warning("market rates unavailable: %s", type(exc).__name__)
            status, body = 0, None
        if status == 200 and isinstance(body, dict):
            rates = body.get("rates") or {}
            if isinstance(rates, dict):
                for asset in list(missing):
                    raw = rates.get(f"{asset}-USDT")
                    if raw is None:
                        continue
                    try:
                        price = Decimal(str(raw))
                    except Exception:
                        continue
                    if price > 0:
                        found[asset] = price
        missing = sorted(asset for asset in wanted if asset not in found)
    if missing:
        try:
            status, body = api_post(
                "/market-data/prices",
                {
                    "connector_name": "binance",
                    "trading_pairs": [f"{asset}-USDT" for asset in missing],
                },
            )
        except Exception as exc:
            logger.warning("market connector prices unavailable: %s", type(exc).__name__)
            status, body = 0, None
        if status == 200 and isinstance(body, dict):
            _take_usdt_prices(body.get("prices"), set(missing), found)
    return found


PRICE_SOURCE_MARKET = "market"
PRICE_SOURCE_FILL = "fill"
PRICE_SOURCE_STABLE = "stable"


def value_account_assets(
    assets: list[tuple[str, str]],
    prices: dict[str, Decimal],
    price_sources: dict[str, str] | None = None,
) -> dict:
    """USDT values for one account's non-zero balances.

    The card total sums every priced asset, including those under $1. The pie and legend
    keep only slices of at least DUST_USDT. Unpriced assets are listed but left out of
    both the total and the chart. Each priced asset carries the source of its price so
    the card can show whether a market quote or the last-fill fallback was used.
    """
    priced: list[dict] = []
    unpriced: list[tuple[str, str]] = []
    for symbol, amount_text in assets:
        try:
            amount = Decimal(amount_text)
        except Exception:
            unpriced.append((symbol, amount_text))
            continue
        unit = unit_price_usdt(symbol, prices)
        if unit is None:
            unpriced.append((symbol, amount_text))
            continue
        key = normalize_asset(symbol)
        if key in PAR_QUOTES:
            source = PRICE_SOURCE_STABLE
        else:
            source = (price_sources or {}).get(key)
        usdt = amount * unit
        priced.append(
            {
                "symbol": symbol,
                "amount": amount_text,
                "usdt": usdt,
                "unit": unit,
                "source": source,
            }
        )
    priced.sort(key=lambda item: (-item["usdt"], item["symbol"].upper()))
    slices = [item for item in priced if item["usdt"] >= DUST_USDT]
    dust = [item for item in priced if item["usdt"] < DUST_USDT]
    total = sum((item["usdt"] for item in priced), Decimal(0))
    return {
        "total": total,
        "slices": slices,
        "dust": dust,
        "unpriced": unpriced,
        "priced_count": len(priced),
    }


def btc_candle_price() -> Decimal | None:
    """The latest daily candle's close, the BTC price shown on the BTC card, or None."""
    try:
        market = load_btc_candles()
    except Exception as exc:
        logger.warning("BTC candles unavailable: %s", type(exc).__name__)
        return None
    return btc_market_price({"btc_market": market})


def account_price_snapshot(
    assets: set[str], container_names: list[str]
) -> tuple[dict[str, Decimal], dict[str, str]]:
    """Prices and their sources for every non-stable asset Accounts holds.

    Current market quotes are fetched for every held asset, whether or not a bot fill
    exists, so a fill price can only fill a gap when no market quote is available. BTC
    falls back to the BTC card's daily-close market price before any fill price, keeping
    Accounts in step with the BTC card and its P&L.
    """
    wanted = {
        normalize_asset(asset)
        for asset in assets
        if normalize_asset(asset) and normalize_asset(asset) not in PAR_QUOTES
    }
    prices: dict[str, Decimal] = {}
    sources: dict[str, str] = {}
    if not wanted:
        return prices, sources
    market_prices = dict(collect_market_prices(wanted))
    if "BTC" in wanted and "BTC" not in market_prices:
        candle_price = btc_candle_price()
        if candle_price is not None:
            market_prices["BTC"] = candle_price
    missing = [
        asset for asset in sorted(wanted)
        if not (market_prices.get(asset) is not None and market_prices[asset] > 0)
    ]
    fill_prices = collect_fill_prices(container_names) if missing else {}
    for asset in sorted(wanted):
        market_price = market_prices.get(asset)
        if market_price is not None and market_price > 0:
            prices[asset] = market_price
            sources[asset] = PRICE_SOURCE_MARKET
            continue
        fill_price = fill_prices.get(asset)
        if fill_price is not None and fill_price > 0:
            prices[asset] = fill_price
            sources[asset] = PRICE_SOURCE_FILL
    return prices, sources


def pie_svg(slices: list[dict]) -> str:
    """Inline SVG pie for slices already filtered to at least DUST_USDT. No JavaScript."""
    if not slices:
        return ""
    total = sum((item["usdt"] for item in slices), Decimal(0))
    if total <= 0:
        return ""
    cx = cy = 60.0
    radius = 48.0
    # One full slice cannot use an arc of 360 degrees (SVG treats that as zero), so draw a circle.
    if len(slices) == 1:
        color = PIE_COLORS[0]
        label = html.escape(slices[0]["symbol"])
        return (
            f'<svg class="pie" viewBox="0 0 120 120" width="120" height="120" '
            f'role="img" aria-label="Balance share for {label}">'
            f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{color}"/>'
            f"</svg>"
        )
    parts = [
        '<svg class="pie" viewBox="0 0 120 120" width="120" height="120" '
        'role="img" aria-label="Balance shares by asset">'
    ]
    angle = -math.pi / 2  # start at 12 o'clock
    for index, item in enumerate(slices):
        share = float(item["usdt"] / total)
        sweep = share * 2 * math.pi
        # Keep a tiny residual slice drawable instead of collapsing to a point.
        if sweep < 0.0001:
            angle += sweep
            continue
        x1 = cx + radius * math.cos(angle)
        y1 = cy + radius * math.sin(angle)
        angle += sweep
        x2 = cx + radius * math.cos(angle)
        y2 = cy + radius * math.sin(angle)
        large = 1 if sweep > math.pi else 0
        color = PIE_COLORS[index % len(PIE_COLORS)]
        parts.append(
            f'<path d="M {cx:.3f} {cy:.3f} L {x1:.3f} {y1:.3f} '
            f'A {radius:.3f} {radius:.3f} 0 {large} 1 {x2:.3f} {y2:.3f} Z" '
            f'fill="{color}"/>'
        )
    parts.append("</svg>")
    return "".join(parts)


def pie_legend(slices: list[dict]) -> str:
    """Color key for the pie: symbol, amount, and USDT equivalent."""
    if not slices:
        return ""
    rows = []
    for index, item in enumerate(slices):
        color = PIE_COLORS[index % len(PIE_COLORS)]
        symbol = html.escape(item["symbol"])
        # Chain wallet amounts skip the bridge's hide-when-zero filter, so a slice worth $1
        # or more can round to zero here; it then shows as saved rather than blank.
        amount = html.escape(shown_amount(item["symbol"], item["amount"]) or item["amount"])
        usdt = html.escape(money(item["usdt"]))
        rows.append(
            "<li>"
            f'<span class="swatch" style="background:{color}" aria-hidden="true"></span>'
            f'<span class="leg-sym">{symbol}</span>'
            f'<span class="leg-amt">{amount}</span>'
            f'<span class="leg-usd">{usdt}</span>'
            "</li>"
        )
    return '<ul class="pie-legend">' + "".join(rows) + "</ul>"


class BridgeError(Exception):
    """A bridge call that did not give usable per-asset totals."""


def pair_assets(pairs: list[str] | tuple[str, ...]) -> frozenset[str]:
    """Base and quote symbols named by the strategy's market pairs."""
    assets: set[str] = set()
    for pair in pairs:
        text = (pair or "").strip().upper()
        if not text or "-" not in text:
            continue
        base, _, quote = text.partition("-")
        if base:
            assets.add(base)
        if quote:
            assets.add(quote)
    return frozenset(assets)


def shown_amount(symbol: str, value: object) -> str:
    """An amount rounded to its asset's places (AMOUNT_PLACES), or nothing when it shows as zero
    or is not a number. The bridge prints Decimals as strings, which can arrive in exponent form."""
    text = str(value).strip()
    if not AMOUNT_RE.fullmatch(text):
        return ""
    places = AMOUNT_PLACES.get(normalize_asset(symbol), DEFAULT_AMOUNT_PLACES)
    rounded = Decimal(text).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return ""
    return format(rounded, "f")


def exact_amount(symbol: str, value: object) -> str:
    """A bridge amount unrounded, in plain notation, or nothing when it would show as zero.

    Cards price this text, so it must never be the rounded one. A balance too small to show
    at its asset's places is left out, as the cards have always hidden it.
    """
    if not shown_amount(symbol, value):
        return ""
    return format(Decimal(str(value).strip()), "f")


def bridge_password() -> str:
    """The client password, read for each fetch and handed to the bridge on stdin only."""
    return BRIDGE_PASSWORD.read_text(encoding="utf-8").strip("\r\n")


def bridge_balances(container: str) -> dict:
    """Every connector's asset totals the bridge reports for one container.

    The bridge decrypts every connector with keys and asks every exchange whichever
    command it is given, so one `balances` run serves every card for that container.
    The password reaches the bridge through the process's stdin and nowhere else:
    argv would be readable by every process on the host. The inner timeout ends the
    bridge itself, because killing the docker client leaves it running with decrypted
    keys and open exchange calls.
    """
    if not CONTAINER_RE.fullmatch(container):
        raise BridgeError("name refused")
    password = bridge_password()
    started = time.monotonic()
    try:
        with BRIDGE_SLOT:
            result = subprocess.run(
                [
                    DOCKER, "exec", "-i", container,
                    "timeout", "-s", "KILL", str(BRIDGE_KILL_AFTER),
                    "python3", BRIDGE_SCRIPT, "balances",
                ],
                input=password + "\n",
                text=True,
                capture_output=True,
                timeout=BRIDGE_TIMEOUT,
            )
    except subprocess.TimeoutExpired:
        # Client-side ceiling; the inner kill should normally fire first.
        logger.warning(
            "bridge client timeout for %s after %.1fs",
            container,
            time.monotonic() - started,
        )
        raise BridgeError("bridge timeout")
    elapsed = time.monotonic() - started
    if result.returncode != 0:
        # rc 137 = SIGKILL from the inner timeout; never log stdout/stderr (may hold amounts).
        logger.warning(
            "bridge failed for %s: rc=%s after %.1fs",
            container,
            result.returncode,
            elapsed,
        )
        raise BridgeError("bridge failed")
    try:
        body = json.loads(result.stdout or "")
    except json.JSONDecodeError:
        logger.warning(
            "bridge gave no JSON for %s after %.1fs (stdout %s bytes)",
            container,
            elapsed,
            len(result.stdout or ""),
        )
        raise BridgeError("bridge gave no JSON")
    if not isinstance(body, dict) or body.get("ok") is not True or not isinstance(body.get("balances"), dict):
        logger.warning("bridge reported an error for %s after %.1fs", container, elapsed)
        raise BridgeError("bridge reported an error")
    return body["balances"]


def bridge_connectors(container: str) -> list[str]:
    """The connector key files the bridge lists with its password-free connectors command."""
    if not CONTAINER_RE.fullmatch(container):
        raise BridgeError("name refused")
    started = time.monotonic()
    try:
        with CONNECTOR_SLOT:
            result = subprocess.run(
                [
                    DOCKER, "exec", "-i", container,
                    "timeout", "-s", "KILL", str(BRIDGE_KILL_AFTER),
                    "python3", BRIDGE_SCRIPT, "connectors",
                ],
                input="",
                text=True,
                capture_output=True,
                timeout=BRIDGE_TIMEOUT,
            )
    except subprocess.TimeoutExpired:
        logger.warning(
            "bridge connectors timeout for %s after %.1fs",
            container,
            time.monotonic() - started,
        )
        raise BridgeError("bridge timeout")
    elapsed = time.monotonic() - started
    if result.returncode != 0:
        logger.warning(
            "bridge connectors failed for %s: rc=%s after %.1fs",
            container,
            result.returncode,
            elapsed,
        )
        raise BridgeError("bridge failed")
    try:
        body = json.loads(result.stdout or "")
    except json.JSONDecodeError:
        logger.warning(
            "bridge connectors gave no JSON for %s after %.1fs (stdout %s bytes)",
            container,
            elapsed,
            len(result.stdout or ""),
        )
        raise BridgeError("bridge gave no JSON")
    connectors = body.get("connectors") if isinstance(body, dict) else None
    if not isinstance(body, dict) or body.get("ok") is not True or not isinstance(connectors, list):
        logger.warning("bridge connectors reported an error for %s after %.1fs", container, elapsed)
        raise BridgeError("bridge reported an error")
    return [item for item in connectors if isinstance(item, str)]


def connector_assets(assets: object) -> tuple[list[tuple[str, str]], bool]:
    """Non-zero asset totals from one bridge connector map, or unavailable when missing."""
    if not isinstance(assets, dict):
        return [], True
    clean = []
    for symbol, value in assets.items():
        if not isinstance(symbol, str) or not symbol.strip():
            continue
        amount = exact_amount(symbol, value)
        if not amount:
            continue
        clean.append((symbol.strip(), amount))
    clean.sort(key=lambda item: item[0].upper())
    return clean, False


def fetch_balances(
    container: str, connectors: tuple[str, ...], pairs: tuple[str, ...] = ()
) -> dict:
    """The strategy venues' traded-asset totals from that container's one bridge answer.

    Only base and quote assets named by the strategy pairs are kept, so leftover wallet
    dust (other coins the account holds) never reaches the card. A strategy connector
    with no key file on the host reads as keyless, and one whose key file exists but is
    missing from the answer reads as unavailable instead of as an empty wallet.
    """
    reported = cached_bridge_balances(container)
    fetched_at = (BALANCE_CACHE.get(container) or (None, None))[0]
    traded = pair_assets(pairs)
    # Only a missing connector needs the password-free key-file list to tell a keyless
    # venue from an exchange refusal; otherwise balances stays the one bridge call.
    key_files = None
    if any(connector not in reported for connector in connectors):
        try:
            key_files = set(bridge_connectors(container))
        except Exception as exc:
            logger.warning("connector key files unavailable for %s: %s", container, type(exc).__name__)
    venues = []
    for connector in connectors:
        if connector not in reported and key_files is not None and connector not in key_files:
            venues.append(
                {
                    "venue": venue_name(connector), "account": connector, "assets": [],
                    "unavailable": True, "no_keys": True,
                }
            )
            continue
        clean, unavailable = connector_assets(reported.get(connector))
        if unavailable:
            venues.append(
                {"venue": venue_name(connector), "account": connector, "assets": [], "unavailable": True}
            )
            continue
        if traded:
            clean = [(symbol, amount) for symbol, amount in clean if symbol.upper() in traded]
        venues.append({"venue": venue_name(connector), "account": connector, "assets": clean})
    return {"state": "ok", "venues": venues, "fetched_at": fetched_at}


def accounts_from_reported(
    reported: dict,
    bot: str,
    fetched_at: float | None = None,
    key_files: list[str] | None = None,
) -> list[dict]:
    """Every connector key file for one container, with all non-zero assets.

    The Accounts page lists connected Hummingbot venue accounts, so dust is kept and the
    pair filter used on bot cards is not applied here. Key files the balances answer
    leaves out are listed as unavailable.
    """
    connectors: list[str] = []
    for connector in list(key_files or []) + list(reported):
        if not isinstance(connector, str) or not CONNECTOR_RE.fullmatch(connector):
            continue
        if connector not in connectors:
            connectors.append(connector)
    rows = []
    for connector in connectors:
        if connector in reported:
            clean, unavailable = connector_assets(reported[connector])
        else:
            clean, unavailable = [], True
        rows.append(
            {
                "venue": venue_name(connector),
                "account": connector,
                "assets": clean,
                "unavailable": unavailable,
                "bots": [bot],
                "fetched_at": fetched_at,
            }
        )
    return rows


def container_sort_key(name: str) -> tuple:
    return (0, ORDER.index(name)) if name in ORDER else (1, name)


def connectors_running_in(container_names: list[str]) -> dict[str, list[str]]:
    """Map each strategy connector to the containers whose bot program is live on it.

    A container counts only when its bot program is running (not sleep infinity).
    Accounts uses this so a Bot card can show a green mark with the container name
    only when that venue is in a live strategy, not merely because keys exist there.
    """
    names = [name for name in container_names if name and name not in HIDE]
    if not names:
        return {}

    def one(name: str) -> list[str]:
        if strategy_note(name):
            return []
        _script, legs = active_script(instance_root(name))
        return [connector for connector, _pair in legs if connector]

    by_connector: dict[str, list[str]] = {}
    workers = min(8, max(1, len(names)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for name, connectors in zip(names, pool.map(one, names)):
            for connector in connectors:
                bucket = by_connector.setdefault(connector, [])
                if name not in bucket:
                    bucket.append(name)
    for bots in by_connector.values():
        bots.sort(key=container_sort_key)
    return by_connector


def merge_account_rows(rows: list[dict]) -> list[dict]:
    """One row per connector name across containers, keeping a usable balance when any bot has it."""
    by_key: dict[str, dict] = {}
    for row in rows:
        key = row["account"]
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = {
                "venue": row["venue"],
                "account": row["account"],
                "assets": list(row["assets"]),
                "unavailable": bool(row.get("unavailable")),
                "bots": list(row.get("bots") or []),
                "running_in": list(row.get("running_in") or []),
                "fetched_at": row.get("fetched_at"),
            }
            continue
        for bot in row.get("bots") or []:
            if bot not in existing["bots"]:
                existing["bots"].append(bot)
        for bot in row.get("running_in") or []:
            if bot not in existing["running_in"]:
                existing["running_in"].append(bot)
        if existing.get("unavailable") and not row.get("unavailable"):
            existing["assets"] = list(row["assets"])
            existing["unavailable"] = False
            if row.get("fetched_at") is not None:
                existing["fetched_at"] = row.get("fetched_at")
        elif not existing.get("unavailable") and not row.get("unavailable") and not existing["assets"] and row["assets"]:
            existing["assets"] = list(row["assets"])
            if row.get("fetched_at") is not None:
                existing["fetched_at"] = row.get("fetched_at")
        if row.get("fetched_at") is not None and existing.get("fetched_at") is None:
            existing["fetched_at"] = row.get("fetched_at")
    return sorted(by_key.values(), key=lambda item: (item["venue"].lower(), item["account"]))


def cached_bridge_balances(container: str) -> dict:
    """The container's whole bridge answer, reused for BALANCE_TTL, one fetch in flight.

    A second page build waits for that fetch and reuses it, so a refresh never
    multiplies the exchanges the bridge calls. After a failure, the container is
    skipped until BRIDGE_FAIL_BACKOFF elapses; any last good answer is kept so a
    standby that keeps erroring does not blank the strip or block every rebuild.
    """
    now = time.monotonic()
    cached = BALANCE_CACHE.get(container)
    if cached is not None and now - cached[0] < BALANCE_TTL:
        return cached[1]
    with BALANCE_GUARD:
        lock = BALANCE_LOCKS.setdefault(container, threading.Lock())
    with lock:
        now = time.monotonic()
        cached = BALANCE_CACHE.get(container)
        if cached is not None and now - cached[0] < BALANCE_TTL:
            return cached[1]
        if now < BRIDGE_FAIL_UNTIL.get(container, 0.0):
            if cached is not None:
                return cached[1]
            raise BridgeError("bridge failing")
        try:
            balances = bridge_balances(container)
        except Exception:
            BRIDGE_FAIL_UNTIL[container] = time.monotonic() + BRIDGE_FAIL_BACKOFF
            if cached is not None:
                return cached[1]
            raise
        BRIDGE_FAIL_UNTIL.pop(container, None)
        BALANCE_CACHE[container] = (time.monotonic(), balances)
        return balances


def idle_spot_balances(container: str) -> dict:
    """USDT and USDC on every spot account an idle Spot XEMM container can trade from.

    It has no strategy to name its venues, so its own connector key files do.
    """
    try:
        connectors = [
            name for name in bridge_connectors(container)
            if account_market(name) == "spot" and name.split("_", 1)[0] not in HIDDEN_ACCOUNT_VENUES
        ]
    except Exception as exc:  # one strip, not the page
        logger.warning("connector key files unavailable for %s: %s", container, type(exc).__name__)
        return {"state": "unavailable"}
    return balances_for(container, connectors, ["USDC-USDT"])


def balances_for(container: str, connectors: list[str], pairs: list[str] | None = None) -> dict:
    """The strip's state for one bot. A failure costs this strip, never the page, and
    neither the password nor the bridge's own message reaches the page or the log."""
    wanted = unique(connectors)
    if not wanted:
        return {"state": "empty"}
    try:
        return fetch_balances(container, tuple(wanted), tuple(pairs or ()))
    except Exception as exc:  # bridge, exchange, password or timeout: one strip, not the page
        logger.warning("balances unavailable for %s: %s", container, type(exc).__name__)
        return {"state": "unavailable"}


def format_age(seconds: float) -> str:
    """A short age label for captions, never a clock time."""
    age = max(0, int(seconds))
    if age < 5:
        return "just now"
    if age < 60:
        return f"{age}s ago"
    minutes = age // 60
    if minutes < 60:
        return "1 min ago" if minutes == 1 else f"{minutes} min ago"
    hours = minutes // 60
    return "1h ago" if hours == 1 else f"{hours}h ago"


def cache_caption(fetched_at: float | None = None) -> str:
    if fetched_at is not None:
        return f"as of {format_age(time.monotonic() - fetched_at)}"
    minutes = int(BALANCE_TTL // 60)
    return f"cached up to {minutes} minutes" if minutes else "not cached"


def chain_age(fetched_unix: object) -> str:
    """Age of a balance file. That clock is wall time, not this process's monotonic clock."""
    try:
        moment = float(fetched_unix)
    except (TypeError, ValueError):
        return "not read yet"
    if moment <= 0:
        return "not read yet"
    return f"as of {format_age(time.time() - moment)}"


def data_age_caption(built_at: float | None) -> str:
    if built_at is None:
        return ""
    return f"Updated {format_age(time.monotonic() - built_at)}"


def snapshot_age_caption(built_at: float | None) -> str:
    if built_at is None:
        return ""
    return f"Snapshot updated {format_age(time.monotonic() - built_at)}"


def balances_strip(balances: dict | None) -> str:
    """The card's account balances: exchange-reported totals and nothing secret."""
    if not balances:
        return ""
    state = balances.get("state")
    if state == "on-standby":
        return ""
    opening = '<section class="balances" aria-label="Account balances">'
    if state == "empty":
        return opening + '<h3>Balances</h3><p class="bal-asof">No strategy venue to ask</p></section>'
    if state == "unavailable":
        return opening + '<h3>Balances</h3><p class="bal-unavailable">Balances unavailable right now</p></section>'
    venues = list(balances.get("venues") or [])
    if not venues:
        return opening + '<h3>Balances</h3><p class="bal-asof">No non-zero balances reported</p></section>'
    rows = []
    for venue in venues:
        label = html.escape(venue.get("venue") or "Venue")
        if venue.get("no_keys"):
            rows.append(
                f'<div class="bal-row"><dt>{label}</dt><dd class="bal-none">No keys on this host</dd></div>'
            )
            continue
        if venue.get("unavailable"):
            rows.append(f'<div class="bal-row"><dt>{label}</dt><dd class="bal-none">Unavailable</dd></div>')
            continue
        if not venue.get("assets"):
            rows.append(f'<div class="bal-row"><dt>{label}</dt><dd class="bal-none">no balance</dd></div>')
            continue
        assets = " &middot; ".join(
            f"{html.escape(shown_amount(symbol, amount))} {html.escape(symbol)}"
            for symbol, amount in venue["assets"]
        )
        rows.append(f'<div class="bal-row"><dt>{label}</dt><dd>{assets}</dd></div>')
    age = cache_caption(balances.get("fetched_at"))
    return (
        opening
        + f'<h3>Balances</h3><dl class="bal-nums">{"".join(rows)}</dl>'
        + f'<p class="bal-asof">Reported by the exchanges &middot; {age}</p></section>'
    )


NOT_READ = "not read"


def trade_tiles(
    pnl: Decimal | None,
    volume: Decimal | None,
    fills: int | None,
    duration: str | None = None,
) -> str:
    """P&L, Volume, Fills and Duration tiles. A null P&L/volume/fills says not read;
    duration is the summary's own text, and None keeps it blank on a live run whose
    summary does not exist yet."""
    unread = f'<dd class="none unread">{NOT_READ}</dd>'
    if pnl is None:
        pnl_cell = unread
    else:
        tone = "pos" if pnl > 0 else "neg" if pnl < 0 else "none"
        pnl_cell = f'<dd class="{tone}">{money(pnl, signed=True)}</dd>'
    volume_cell = unread if volume is None else f"<dd>{money(volume)}</dd>"
    fills_cell = unread if fills is None else f"<dd>{fills}</dd>"
    if duration is None:
        duration_cell = "<dd></dd>"
    elif duration == NOT_READ:
        duration_cell = unread
    else:
        duration_cell = f"<dd>{html.escape(duration)}</dd>"
    return (
        '<dl class="trade-nums">'
        f"<div><dt>P&amp;L</dt>{pnl_cell}</div>"
        f"<div><dt>Volume</dt>{volume_cell}</div>"
        f"<div><dt>Fills</dt>{fills_cell}</div>"
        f"<div><dt>Duration</dt>{duration_cell}</div></dl>"
    )


def run_label(trading: dict) -> str:
    """The run the strip shows, such as "Run 2 · since Dec 13, 9:32 PM". A card whose
    settings file no run summary names says Run # not set, so a number is never guessed."""
    state = trading.get("state")
    start = trading.get("start")
    since = f" &middot; since {manila_time(start)}" if start else ""
    if state == "summary":
        if start is None:
            since = f" &middot; start {NOT_READ}"
        return f'<p class="run-label"><b>Run {trading["run"]}</b>{since}</p>'
    if state == "live":
        return (
            f'<p class="run-label run-live"><b>Run {trading["run"]}</b>'
            f" (live, not reviewed){since}</p>"
        )
    return f'<p class="run-label run-unset">Run # not set{since}</p>'


def run_cell(value: str | None, tone: str = "") -> str:
    if value is None:
        return f'<td class="unread">{NOT_READ}</td>'
    return f'<td class="{tone}">{value}</td>' if tone else f"<td>{value}</td>"


def all_runs(runs: list[dict]) -> str:
    """Every finished run for the card, newest first, including the run on the strip.
    Opens without scripts. Hidden only when the card has no summary files."""
    if not runs:
        return ""
    rows = []
    for run in runs:
        when = run.get("start") if run.get("start") is not None else run.get("end")
        date = manila_date(when) if when is not None else f"date {NOT_READ}"
        result = run.get("result")
        result_cell = f"<td>{html.escape(result)}</td>" if result else f'<td class="unread">{NOT_READ}</td>'
        pnl = run.get("pnl")
        tone = "" if pnl is None else "pos" if pnl > 0 else "neg" if pnl < 0 else ""
        # A run the review did not time says not read, never an estimate from its start
        # and end times.
        duration = run.get("duration") or NOT_READ
        duration_cell = run_cell(duration, "unread" if duration == NOT_READ else "")
        rows.append(
            f'<tr><th scope="row">Run {run["run"]}<small>{date} '
            f'<span class="dur-note">&middot; {html.escape(duration)}</span></small></th>'
            + result_cell
            + run_cell(None if pnl is None else money(pnl, signed=True), tone)
            + run_cell(None if run.get("volume") is None else money(run["volume"]))
            + run_cell(None if run.get("fills") is None else str(run["fills"]))
            + duration_cell
            + "</tr>"
        )
    return (
        '<details class="all-runs"><summary>All Runs</summary>'
        '<table><thead><tr><th scope="col">Run</th><th scope="col">Result</th>'
        '<th scope="col">P&amp;L</th><th scope="col">Vol</th><th scope="col">Fills</th>'
        '<th scope="col">Duration</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></details>'
    )


def idle_trading_strip() -> str:
    """The strip of a Spot XEMM container that has not run a bot of that type yet."""
    return (
        '<section class="trading" aria-label="Trading numbers"><h3>Trading</h3>'
        '<p class="run-label run-unset">No run yet</p>'
        '<dl class="trade-nums">'
        + "".join(
            f'<div><dt>{name}</dt><dd class="none">&mdash;</dd></div>'
            for name in ("P&amp;L", "Volume", "Fills", "Duration")
        )
        + '</dl><p class="trade-asof">No Spot XEMM run found on this container</p></section>'
    )


def trading_strip(trading: dict | None, list_runs: bool = True) -> str:
    """The run on the card and, with list_runs, the All Runs table under it."""
    trading = trading or {}
    state = trading.get("state") or "empty"
    previous = all_runs(trading.get("previous") or []) if list_runs else ""
    opening = (
        '<section class="trading" aria-label="Trading numbers"><h3>Trading</h3>'
        + run_label(trading)
    )
    if state == "unavailable":
        return (
            opening
            + '<p class="trade-asof trade-unavailable">'
            "Trading numbers unavailable right now</p></section>"
        )
    excluded = trading.get("excluded") or 0
    excluded_note = ""
    if excluded:
        plural = "s" if excluded != 1 else ""
        excluded_note = f" &middot; {excluded} fill{plural} in another quote left out"
    if state == "summary":
        end = trading.get("end")
        ended = f"ended {manila_time(end)}" if end is not None else f"end {NOT_READ}"
        result = html.escape(trading["result"]) if trading.get("result") else NOT_READ
        quote = html.escape(trading.get("quote_note") or QUOTE_NOTE)
        note = f"Reviewed &middot; {ended} &middot; Result {result} &middot; {quote}"
        if trading.get("live_unavailable"):
            note += " &middot; Newer fills could not be read right now"
        return (
            opening
            + trade_tiles(
                trading.get("pnl"),
                trading.get("volume"),
                trading.get("fills"),
                trading.get("duration") or NOT_READ,
            )
            + f'<p class="trade-asof">{note}</p>'
            + previous
            + "</section>"
        )
    if state not in {"ok", "live"}:
        return (
            opening
            + '<dl class="trade-nums"><div><dt>P&amp;L</dt><dd class="none">&mdash;</dd></div>'
            '<div><dt>Volume</dt><dd class="none">&mdash;</dd></div>'
            '<div><dt>Fills</dt><dd class="none">0</dd></div>'
            '<div><dt>Duration</dt><dd></dd></div></dl>'
            f'<p class="trade-asof">No fills recorded since this strategy started{excluded_note}</p>'
            "</section>"
        )
    last_fill = trading.get("last_fill")
    as_of = f"Last fill {manila_time(last_fill)}" if last_fill else "No fill recorded"
    as_of += f" &middot; {QUOTE_NOTE}"
    return (
        opening
        + trade_tiles(trading["pnl"], trading["volume"], trading["fills"], trading.get("duration"))
        + f'<p class="trade-asof">{as_of}{excluded_note}</p>'
        + previous
        + "</section>"
    )


BOT_STATE_UNKNOWN = "Bot state unknown"
# Every `hbot start` ends in this engine process. The `hbot` command itself (status, logs, stop and
# so on) runs for a moment in idle containers too, so it never counts as a bot.
BOT_PROCESS = re.compile(
    r"^\s*\d+\s+(?:\S*/)?python[\d.]*\s+(?:-\S+\s+)*?(?:-m\s+hummingbot\.cli\.engine|\S*hummingbot_quickstart\.py)(?:\s|$)"
)


def container_state(name: str) -> dict:
    """The container's own state from Docker, apart from the bot program inside it.

    Any failed or odd read gives "unknown", never a guess.
    """
    try:
        result = subprocess.run(
            [DOCKER, "inspect", "--type", "container", name, "--format", "{{json .State}}"],
            text=True,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return {"status": "unknown", "since_ms": None}
    return parse_container_state(result.returncode, result.stdout)


def parse_container_state(returncode: int, stdout: str) -> dict:
    """Status and running-since from `docker inspect --format '{{json .State}}'` output."""
    unknown = {"status": "unknown", "since_ms": None}
    try:
        state = json.loads(stdout or "null") if returncode == 0 else None
    except ValueError:
        return unknown
    status = state.get("Status") if isinstance(state, dict) else None
    if status not in {"created", "running", "paused", "restarting", "removing", "exited", "dead"}:
        return unknown
    since_ms = None
    if status == "running":
        try:
            started = datetime.fromisoformat(str(state.get("StartedAt"))[:19]).replace(tzinfo=timezone.utc)
            since_ms = int(started.timestamp() * 1000)
        except ValueError:
            pass
    return {"status": status, "since_ms": since_ms}


def strategy_note(name: str) -> str:
    """"" only when the bot program is seen running; an unreadable list says so."""
    try:
        result = subprocess.run(
            [DOCKER, "top", name, "-eo", "pid,cmd"],
            text=True,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return BOT_STATE_UNKNOWN
    if result.returncode != 0:
        return BOT_STATE_UNKNOWN
    commands = result.stdout.lower()
    if any(BOT_PROCESS.search(line) for line in commands.splitlines()):
        return ""
    if "sleep infinity" in commands:
        return "bot program not started"
    return BOT_STATE_UNKNOWN


def short(value: object) -> str:
    text = str(value or "").strip()
    if not text or secretish(text) or len(text) > 80:
        return ""
    return text


def extra_bot_runs(existing: set[str]) -> list[dict]:
    try:
        status, body = api_get("/bot-orchestration/bot-runs")
    except Exception:
        return []
    if status != 200 or not isinstance(body, dict):
        return []
    data = body.get("data")
    if not isinstance(data, list):
        return []
    rows = []
    for item in data:
        if not isinstance(item, dict):
            continue
        name = short(item.get("bot_name") or item.get("name") or item.get("id"))
        if not name or name in existing or name in HIDE:
            continue
        rows.append(
            {
                "bot": name,
                "running": short(item.get("status") or item.get("state")) or "reported",
                "phase": "Unlabeled",
                "style": "Unlabeled",
                "legs": [],
                "wallet": "",
                "script": "",
                "note": "from bot runs",
            }
        )
    return rows


def btc_yaml_values(path: Path) -> dict[str, str]:
    """Flat top-level scalar text from a controller YAML, comments stripped.

    The controller file holds plain scalars and inline lists only; values stay text here
    and each reader parses just the fields it needs, so an odd value never raises.
    """
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return values
    for raw in lines:
        line = raw.split("#", 1)[0].rstrip()
        if not line or line[0].isspace() or line.startswith("-") or ":" not in line:
            continue
        key, _sep, value = line.partition(":")
        key = key.strip()
        if key and not secretish(key):
            values[key] = clean_value(value)
    return values


def btc_bool(value: object, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value or "").strip().lower()
    if text in {"true", "yes", "on", "1"}:
        return True
    if text in {"false", "no", "off", "0"}:
        return False
    return default


def btc_float(value: object) -> float | None:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def btc_float_list(value: object) -> list[float]:
    text = str(value or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1]
    found: list[float] = []
    for part in text.split(","):
        number = btc_float(part)
        if number is not None:
            found.append(number)
    return found


def btc_controller_config(root: Path | None, shown_script: str) -> dict | None:
    """The BTC controller's settings from the bot's own conf folder, read only."""
    if root is None:
        return None
    settings = settings_name(shown_script)
    if not settings:
        return None
    settings_path = root / "conf" / "scripts" / Path(settings).name
    if not settings_path.is_file():
        return None
    try:
        _scalars, lists = simple_yaml(settings_path)
    except OSError:
        return None
    names = [
        Path(name).name
        for name in lists.get("controllers_config", [])
        if name.endswith((".yml", ".yaml")) and "/" not in name and ".." not in name
    ]
    if not names:
        return None
    controller_path = root / "conf" / "controllers" / names[0]
    raw = btc_yaml_values(controller_path)
    if not raw:
        return None
    return {
        "name": names[0],
        "dry_run": btc_bool(raw.get("dry_run"), False),
        "starting_btc": btc_float(raw.get("starting_btc")),
        "slices": btc_float_list(raw.get("slices")),
        "round_enabled": btc_bool(raw.get("round_enabled"), False),
        "round_step": btc_float(raw.get("round_step")) or 0.0,
        "round_sell_below": btc_float_list(raw.get("round_sell_below")),
        "round_buy_below": btc_float_list(raw.get("round_buy_below")),
        "round_stop_pct": btc_float(raw.get("round_stop_pct")),
        "run_stop_pct": btc_float(raw.get("run_stop_pct")),
        "candle_sell": btc_bool(raw.get("candle_sell"), False),
        "candle_buy_back": btc_bool(raw.get("candle_buy_back"), False),
        "rally_enabled": btc_bool(raw.get("rally_enabled"), False),
        "dump_enabled": btc_bool(raw.get("dump_enabled"), False),
        "state_file": raw.get("state_file") or "",
        "connector_name": raw.get("connector_name") or "",
        "trading_pair": raw.get("trading_pair") or "",
    }


def btc_state_path(root: Path, config: dict | None) -> Path | None:
    """The controller's state file inside its own instance folder, or None."""
    raw = (config or {}).get("state_file") or "/home/hummingbot/data/btc_manager_state.json"
    text = str(raw).strip()
    prefix = "/home/hummingbot/"
    if text.startswith(prefix):
        relative = text[len(prefix) :]
    elif text.startswith("/"):
        relative = "data/btc_manager_state.json"
    else:
        relative = text or "data/btc_manager_state.json"
    parts = [part for part in relative.split("/") if part]
    if not parts or any(part in {".", ".."} for part in parts):
        return None
    candidate = root.joinpath(*parts)
    try:
        resolved_root = root.resolve()
        resolved = candidate.resolve()
    except OSError:
        return None
    if resolved_root not in resolved.parents:
        return None
    return candidate


def read_btc_state(root: Path | None, config: dict | None) -> dict | None:
    """The controller's saved state, or None when missing, unreadable or not an object."""
    if root is None:
        return None
    path = btc_state_path(root, config)
    if path is None or not path.is_file():
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(parsed, dict):
        return None
    raw_lots = parsed.get("lots")
    raw_trades = parsed.get("trades")
    lots = [lot for lot in raw_lots if isinstance(lot, dict)] if isinstance(raw_lots, list) else []
    trades = [row for row in raw_trades if isinstance(row, dict)] if isinstance(raw_trades, list) else []
    round_off = parsed.get("round_off") if isinstance(parsed.get("round_off"), dict) else {}
    return {
        "lots": lots,
        "trades": trades,
        "loss_btc": btc_float(parsed.get("loss_btc")) or 0.0,
        "halted": btc_bool(parsed.get("halted"), False),
        "halt_reason": str(parsed.get("halt_reason") or "")[:120],
        "round_off": round_off,
        "btc": btc_float(parsed.get("btc")),
        "usdt": btc_float(parsed.get("usdt")),
    }


def btc_one_off_files(root: Path | None, config: dict | None) -> list[Path]:
    """Trade files of the one-off runs (such as a manual market buy or a resting limit buy)
    that traded the controller's own account and pair.

    The controller's file never holds them: Hummingbot keeps each settings file's orders in
    a file of its own. The account must match the controller's (a dotted connector such as
    binance.test03), because the file's market column says only "binance".
    """
    if root is None or not config:
        return []
    connector, pair = config.get("connector_name"), config.get("trading_pair")
    if not connector or not pair:
        return []
    found = []
    for settings in one_off_settings_files(root):
        try:
            scalars, _lists = simple_yaml(settings)
        except OSError:
            continue
        if scalars.get("connector_name") != connector or scalars.get("trading_pair") != pair:
            continue
        path = sqlite_path(root, settings.name)
        if path is not None and path.is_file():
            found.append(path)
    return found


def read_btc_transactions(
    root: Path | None,
    settings: str,
    starting_btc: float | None = None,
    extra_files: list[Path] | None = None,
    since: int | None = None,
) -> dict:
    """The bot's BTC buys and sells from its own trade file, newest first.

    extra_files are the trade files of its one-off runs on the same account and pair. Their
    fills count only from `since` (the controller's first start, in milliseconds), so a seed
    bought before the controller began never enters the held amounts; without a start
    they are left out.

    An exchange can fill one order in many small parts, so the parts of an order make one
    row: amounts, totals and fees added up, the price averaged by amount, the last part's time.

    "value" is the bot's BTC and USDT after the order, the BTC at that order's own price. It
    follows the controller's bookkeeping: starting_btc and no USDT at the start, a buy's fee
    taken from the BTC bought and a sell's fee from the USDT received.
    """
    try:
        path = sqlite_path(root, settings) if root is not None and settings else None
        reading = cached_trade_file(path) if path is not None else None
        sources = []
        if reading is not None:
            sources.extend(zip(reading["fills"], reading["fill_orders"]))
        if since is not None:
            for extra in extra_files or []:
                extra_reading = cached_trade_file(extra)
                if extra_reading is not None:
                    sources.extend(
                        (fill, order_id)
                        for fill, order_id in zip(extra_reading["fills"], extra_reading["fill_orders"])
                        if fill[0] is not None and int(fill[0]) >= since
                    )
    except Exception as exc:  # a locked or damaged file costs this table, not the page
        logger.warning("BTC transactions unavailable: %s", type(exc).__name__)
        return {"state": "unavailable", "rows": []}
    if not sources:
        return {"state": "ok", "rows": []}
    sources.sort(key=lambda source: source[0][0] if source[0][0] is not None else 0)
    orders: dict[tuple, dict] = {}
    held_btc = Decimal(str(starting_btc)) if starting_btc else None
    held_usdt = Decimal(0)
    for index, (fill, order_id) in enumerate(sources):
        timestamp, _market, base, quote, side, price, quantity, fee = fill
        side = (side or "").upper()
        if normalize_asset(base) != "BTC" or (quote or "").upper() not in PAR_QUOTES:
            continue
        if side not in {"BUY", "SELL"} or timestamp is None:
            continue
        amount = Decimal(str(quantity)) / SCALE
        unit = Decimal(str(price)) / SCALE
        cost = Decimal(str(fee)) / SCALE
        if amount <= 0 or unit <= 0:
            continue
        key = (side, order_id) if order_id else (side, None, index)
        row = orders.setdefault(
            key, {"side": side, "time": 0, "btc": Decimal(0), "total": Decimal(0), "fee": Decimal(0)}
        )
        row["time"] = max(row["time"], int(timestamp))
        row["btc"] += amount
        row["total"] += amount * unit
        row["fee"] += cost
        if held_btc is not None:
            if side == "SELL":
                held_btc -= amount
                held_usdt += amount * unit - cost
            else:
                held_btc += amount - cost / unit
                held_usdt -= amount * unit
        row["held"] = (held_btc, held_usdt)
    rows = []
    for row in orders.values():
        average = row["total"] / row["btc"]
        after_btc, after_usdt = row.pop("held")
        value = None if after_btc is None else after_btc * average + after_usdt
        rows.append({**row, "price": average, "value": value})
    rows.sort(key=lambda row: row["time"], reverse=True)
    return {"state": "ok", "rows": rows}


# An order's last status stays "created" until its completion, cancel or failure is recorded.
BTC_OPEN_ORDER_SIDES = {"BuyOrderCreated": "BUY", "SellOrderCreated": "SELL"}


def read_btc_open_orders(
    root: Path | None,
    settings: str,
    pair: str,
    extra_files: list[Path] | None = None,
    since: int | None = None,
) -> dict:
    """BTC orders the bot's trade files still show as resting, as {"state", "rows"}.

    This is what the files last recorded, not an exchange read: an order cancelled outside
    the bot would stay in them. Each row has side, price, the amount still unfilled (both
    Decimal, a part-filled order counting what is left) and its creation time in
    milliseconds. extra_files are one-off runs, counted only for orders created from
    `since`, like their fills.
    """
    if root is None or not settings or not pair:
        return {"state": "unavailable", "rows": []}
    path = sqlite_path(root, settings)
    files = [(path, False)] if path is not None and path.is_file() else []
    if since is not None:
        files.extend((extra, True) for extra in extra_files or [])
    rows = []
    try:
        for file, one_off_run in files:
            connection = sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
            try:
                connection.execute("PRAGMA query_only = 1")
                marks = ",".join("?" * len(BTC_OPEN_ORDER_SIDES))
                resting = connection.execute(
                    'SELECT id, creation_timestamp, amount, price, last_status FROM "Order"'
                    f" WHERE symbol = ? AND last_status IN ({marks})",
                    (pair, *BTC_OPEN_ORDER_SIDES),
                ).fetchall()
                filled = dict(
                    connection.execute("SELECT order_id, SUM(amount) FROM TradeFill GROUP BY order_id")
                )
            finally:
                connection.close()
            for order_id, created, amount, price, status in resting:
                if one_off_run and (created is None or int(created) < since):
                    continue
                left = Decimal(str(amount or 0)) - Decimal(str(filled.get(order_id) or 0))
                if left <= 0 or not price:
                    continue
                rows.append(
                    {
                        "side": BTC_OPEN_ORDER_SIDES[status],
                        "price": Decimal(str(price)) / SCALE,
                        "amount": left / SCALE,
                        "time": int(created) if created is not None else None,
                    }
                )
    except (OSError, sqlite3.Error, ArithmeticError) as exc:  # costs the chart's order lines, not the page
        logger.warning("BTC open orders unavailable: %s", type(exc).__name__)
        return {"state": "unavailable", "rows": []}
    rows.sort(key=lambda row: (row["side"], row["price"]))
    return {"state": "ok", "rows": rows}


def controller_running(name: str, stem: str) -> bool | None:
    """Whether the container's bot program runs the settings file `stem`; None when unreadable.

    A stopped controller keeps its settings and state files, so those alone cannot say
    whether it is still placing the orders they describe. The program's command line names
    the settings file it was started with.
    """
    if not stem:
        return None
    try:
        result = subprocess.run(
            [DOCKER, "top", name, "-eo", "pid,cmd"],
            text=True,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not isinstance(result.stdout, str):
        return None
    lines = result.stdout.lower().splitlines()
    engines = [line for line in lines if BOT_PROCESS.search(line)]
    if not engines:
        return False if any("sleep infinity" in line for line in lines) else None
    named = re.compile(rf"(?<![\w.-]){re.escape(stem.lower())}(?:\.ya?ml)?(?![\w-])")
    if any(named.search(line) for line in engines):
        return True
    # A program that names no settings file at all could still be this controller.
    return False if any(re.search(r"\.ya?ml\b|--name\b", line) for line in engines) else None


def read_btc_started(root: Path | None, settings: str) -> int | None:
    """When the bot first started, in milliseconds, or None when its file does not say.

    Hummingbot adds one Controllers row at every start, so the earliest one is the first
    start and a later restart does not move it.
    """
    path = sqlite_path(root, settings) if root is not None and settings else None
    if path is None or not path.is_file():
        return None
    try:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
        try:
            connection.execute("PRAGMA query_only = 1")
            row = connection.execute("SELECT MIN(timestamp) FROM Controllers").fetchone()
        finally:
            connection.close()
    except (OSError, sqlite3.Error) as exc:
        logger.warning("BTC start time unavailable: %s", type(exc).__name__)
        return None
    return btc_timestamp_ms(row[0]) if row and row[0] else None


def fetch_btc_price_at(second_ms: int) -> Decimal | None:
    """BTC-USDT's opening price for one past second, from Binance's public klines."""
    request = urllib.request.Request(
        f"{BTC_START_PRICE_URL}{second_ms}", headers={"Accept": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        rows = json.loads(response.read(10_000).decode(errors="replace") or "null")
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list) or len(rows[0]) < 2:
        return None
    # Any other second would freeze the wrong price.
    if rows[0][0] != second_ms:
        return None
    price = Decimal(str(rows[0][1]))
    return price if price.is_finite() and price > 0 else None


def btc_start_price(started_ms: int | None) -> Decimal | None:
    """The BTC price when the bot first started, read once and then kept."""
    if started_ms is None:
        return None
    second_ms = started_ms // 1000 * 1000
    now = time.monotonic()
    with BTC_START_LOCK:
        known = BTC_START_PRICES.get(second_ms)
        if known is not None and (known["price"] is not None or now - known["at"] < BTC_START_PRICE_RETRY):
            return known["price"]
    try:
        price = fetch_btc_price_at(second_ms)
    except Exception as exc:  # costs Start capital and P&L, not the page
        logger.warning("BTC start price unavailable: %s", type(exc).__name__)
        price = None
    with BTC_START_LOCK:
        BTC_START_PRICES[second_ms] = {"price": price, "at": time.monotonic()}
    return price


def reset_btc_start_prices() -> None:
    with BTC_START_LOCK:
        BTC_START_PRICES.clear()


def read_btc_bot(root: Path | None, shown_script: str) -> dict:
    """Controller settings, state, first start, transactions and resting orders for one BTC Spot Directional bot."""
    config = btc_controller_config(root, shown_script)
    settings = settings_name(shown_script)
    started = read_btc_started(root, settings)
    one_offs = btc_one_off_files(root, config)
    open_orders = read_btc_open_orders(
        root, settings, (config or {}).get("trading_pair") or "", one_offs, started
    )
    return {
        "config": config,
        "started": started,
        "start_price": btc_start_price(started),
        "state": read_btc_state(root, config),
        "transactions": read_btc_transactions(
            root, settings, (config or {}).get("starting_btc"), one_offs, started
        ),
        "orders": open_orders["rows"] if open_orders["state"] == "ok" else None,
    }


def btc_timestamp_ms(value: object) -> int | None:
    """Milliseconds from a candle, state or trade timestamp (seconds or milliseconds)."""
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            number = float(text)
        except ValueError:
            try:
                moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                return None
            return int(moment.timestamp() * 1000)
    else:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
    if not math.isfinite(number) or number <= 0:
        return None
    if number < 1e11:
        number *= 1000  # Hummingbot state timestamps are seconds; Binance klines are ms.
    return int(number)


def normalize_btc_candles(payload: object, keep: int = 370) -> list[dict]:
    """The newest `keep` candles, oldest first, from the local API's records or Binance's kline rows."""
    items = payload
    if isinstance(payload, dict):
        items = next(
            (payload[key] for key in ("candles", "data", "result", "records") if isinstance(payload.get(key), list)),
            [],
        )
    if not isinstance(items, list):
        return []
    by_time: dict[int, dict] = {}
    for item in items:
        if isinstance(item, dict):
            moment = btc_timestamp_ms(
                item.get("timestamp", item.get("time", item.get("open_time", item.get("openTime", item.get("ts")))))
            )
            values = (
                item.get("open", item.get("o")),
                item.get("high", item.get("h")),
                item.get("low", item.get("l")),
                item.get("close", item.get("c")),
            )
        elif isinstance(item, (list, tuple)) and len(item) >= 5:
            moment = btc_timestamp_ms(item[0])
            values = item[1:5]
        else:
            continue
        if moment is None:
            continue
        numbers = []
        for value in values:
            try:
                number = float(value)
            except (TypeError, ValueError):
                break
            if not math.isfinite(number) or number <= 0:
                break
            numbers.append(number)
        if len(numbers) != 4:
            continue
        open_, high, low, close = numbers
        if high < low:
            continue
        by_time[moment] = {"ts": moment, "open": open_, "high": high, "low": low, "close": close}
    return [by_time[key] for key in sorted(by_time)][-keep:]


def _api_btc_candles(start: int, end: int) -> list[dict]:
    try:
        status, body = api_post(
            "/market-data/historical-candles",
            {
                "connector_name": "binance",
                "trading_pair": "BTC-USDT",
                "interval": "1d",
                "start_time": start,
                "end_time": end,
            },
        )
    except Exception as exc:
        logger.warning("BTC candles API unavailable: %s", type(exc).__name__)
        return []
    if status != 200:
        return []
    return normalize_btc_candles(body)


def fetch_btc_candles() -> list[dict]:
    """Daily BTC-USDT candles from the local API, else Binance's public klines."""
    now_ms = int(time.time() * 1000)
    start_ms = now_ms - 370 * 86_400_000
    candles = _api_btc_candles(start_ms, now_ms)
    if not candles:
        # Hummingbot API versions differ on whether historical-candles takes seconds or ms.
        candles = _api_btc_candles(start_ms // 1000, now_ms // 1000)
    if candles:
        return candles
    try:
        request = urllib.request.Request(
            BTC_BINANCE_KLINES_URL, headers={"Accept": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=12) as response:
            raw = response.read(500_000)
        return normalize_btc_candles(json.loads(raw.decode(errors="replace") or "null"))
    except Exception as exc:
        logger.warning("BTC candles fallback unavailable: %s", type(exc).__name__)
        return []


def load_btc_candles() -> dict:
    """Cached daily candles, fetched at most once per ten minutes; last good kept on failure."""
    now = time.monotonic()
    with BTC_CANDLES_LOCK:
        candles = BTC_CANDLES_CACHE.get("candles")
        fetched_at = BTC_CANDLES_CACHE.get("fetched_at")
        if candles and fetched_at is not None and now - fetched_at < BTC_CANDLES_TTL:
            return {"state": "ok", "candles": candles}
        attempted = BTC_CANDLES_CACHE.get("attempt_at")
        if attempted is not None and now - attempted < BTC_CANDLES_TTL:
            return {"state": "ok", "candles": candles} if candles else {"state": "unavailable"}
        BTC_CANDLES_CACHE["attempt_at"] = now
    try:
        fresh = fetch_btc_candles()
    except Exception as exc:
        logger.warning("BTC candles unavailable: %s", type(exc).__name__)
        fresh = []
    with BTC_CANDLES_LOCK:
        if fresh:
            BTC_CANDLES_CACHE["candles"] = fresh
            BTC_CANDLES_CACHE["fetched_at"] = time.monotonic()
            return {"state": "ok", "candles": fresh}
        last = BTC_CANDLES_CACHE.get("candles")
        return {"state": "ok", "candles": last} if last else {"state": "unavailable"}


def reset_btc_candles_cache() -> None:
    with BTC_CANDLES_LOCK:
        BTC_CANDLES_CACHE.clear()


def incus_argv(*args: str) -> list[str]:
    """The page service runs as root; anyone else needs the same password-free sudo the host gives."""
    base = [INCUS] if getattr(os, "geteuid", lambda: -1)() == 0 else ["sudo", "-n", INCUS]
    return base + list(args)


def dry_run_pull(path: str, keep_tail: bool = False) -> tuple[str, bytes]:
    """("ok", bytes), ("missing", b"") or ("failed", b"") for one file inside the practice box.

    A file over DRY_RUN_MAX_BYTES fails, unless keep_tail asks for its newest whole lines.
    """
    try:
        result = subprocess.run(
            incus_argv("file", "pull", f"{DRY_RUN_INSTANCE}{path}", "-"),
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("dry-run file not read: %s", type(exc).__name__)
        return "failed", b""
    if result.returncode != 0:
        # Incus answers a missing path with "Error: Not Found".
        if b"not found" in (result.stderr or b"").lower():
            return "missing", b""
        return "failed", b""
    if len(result.stdout) > DRY_RUN_MAX_BYTES:
        if not keep_tail:
            return "failed", b""
        tail = result.stdout[-DRY_RUN_MAX_BYTES:]
        # The cut lands mid-line; that partial first line is dropped, never parsed.
        return "ok", tail[tail.find(b"\n") + 1:]
    return "ok", result.stdout


def dry_run_decimal(value: object) -> Decimal | None:
    if isinstance(value, dict) and "__dec__" in value:
        value = value["__dec__"]
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip())
    except Exception:
        return None
    return number if number.is_finite() else None


def dry_run_pair_text(value: object) -> str | None:
    """A pair as the page writes it (1000PEPE-USDT) from a record's pair or coin, or None.

    Runners write a pair as SOL-USDT and a coin as SOL; SOLUSDT and SOL/USDT read the same.
    """
    if not isinstance(value, str):
        return None
    text = value.strip().upper().replace("/", "-")
    if text in {"", "USDT", "-USDT"}:
        return None
    if not text.endswith("-USDT"):
        text = text[: -len("USDT")] + "-USDT" if text.endswith("USDT") and len(text) > 4 else f"{text}-USDT"
    return text if DRY_RUN_PAIR_RE.match(text) else None


def dry_run_record_pair(record: dict) -> str | None:
    """The pair one record names: its pair, trading_pair or coin field, in that order."""
    for field in ("pair", "trading_pair", "coin"):
        pair = dry_run_pair_text(record.get(field))
        if pair:
            return pair
    return None


def dry_run_metric_word(value: object, known: dict) -> str | None:
    """A follower record's optional metric word, or None when the record does not carry it."""
    word = scanner_word(value, known)
    return word or None


def dry_run_side(value: object) -> str:
    text = str(value or "").strip().upper()
    if text.startswith("TRADETYPE."):
        text = text.split(".", 1)[1]
    return text if text in {"BUY", "SELL"} else ""


def parse_dry_run_state(raw: bytes) -> dict | None:
    """The schema 1 state.json fields the card shows, each checked; None when it is not schema 1."""
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict) or body.get("state_schema") != 1:
        return None
    controller = body.get("controller") if isinstance(body.get("controller"), dict) else {}
    controller_trade = controller.get("trade") if isinstance(controller.get("trade"), dict) else {}
    controller_position = controller.get("position") if isinstance(controller.get("position"), dict) else {}
    position = None
    open_position = body.get("open_position")
    if isinstance(open_position, dict):
        funding = open_position.get("funding")
        levels = open_position.get("levels") if isinstance(open_position.get("levels"), dict) else {}
        stop = None
        for candidate in (
            controller_trade.get("stop"),
            controller_position.get("stop_level"),
            levels.get("stop"),
            open_position.get("stop"),
            open_position.get("stop_price"),
            open_position.get("stop_level"),
        ):
            value = dry_run_decimal(candidate)
            if value is not None and value > 0:
                stop = value
                break
        position = {
            "side": dry_run_side(open_position.get("side")),
            "entry_price": dry_run_decimal(open_position.get("entry_price")),
            "entry_bid": dry_run_decimal(open_position.get("entry_bid")),
            "entry_ask": dry_run_decimal(open_position.get("entry_ask")),
            "entry_ms": btc_timestamp_ms(open_position.get("entry_ts")),
            "qty": dry_run_decimal(open_position.get("qty")),
            "funding_count": len(funding) if isinstance(funding, list) else 0,
            "open_funding": dry_run_decimal(open_position.get("open_funding_usdt")),
            "pair": dry_run_record_pair(open_position),
            "stop": stop,
            "at_entry": stop is not None and controller_trade.get("breakeven") is True,
            "direction": dry_run_metric_word(
                open_position.get("market_direction", open_position.get("market_direction_at_entry")),
                SCANNER_DIRECTIONS,
            ),
            "alignment": dry_run_metric_word(open_position.get("trend_alignment"), SCANNER_TREND_ALIGNMENTS),
            "trend_rule": open_position.get("trend_rule") if isinstance(open_position.get("trend_rule"), str) else "",
        }
    executor = None
    info = body.get("executors_info")
    if not isinstance(info, dict):
        # Runners built on dry_run_sim.Paper, such as Squeeze Breakout's, save it as "executor".
        info = body.get("executor")
    if isinstance(info, dict):
        custom = info.get("custom_info") if isinstance(info.get("custom_info"), dict) else {}
        executor = {
            "filled_quote": dry_run_decimal(info.get("filled_amount_quote")),
            "is_active": info.get("is_active") is True,
            "is_done": info.get("is_done") is True,
            "is_trading": info.get("is_trading") is True,
            "side": dry_run_side(info.get("side")),
            "close_price": dry_run_decimal(custom.get("close_price")),
            "average_price": dry_run_decimal(custom.get("current_position_average_price")),
        }
    # Session Breakout's runner names its newest tick last_processed_ts; the others last_tick_ts.
    tick = body.get("last_tick_ts")
    if tick is None:
        tick = body.get("last_processed_ts")
    return {
        "start": dry_run_decimal(body.get("balance_start_usdt")),
        "balance": dry_run_decimal(body.get("virtual_balance_usdt")),
        "deadline_ms": btc_timestamp_ms(body.get("deadline")),
        "tick_ms": btc_timestamp_ms(tick),
        "position": position,
        "executor": executor,
        "pair": dry_run_record_pair(body),
    }


def parse_dry_run_events(raw: bytes) -> list[dict]:
    """Each readable events.jsonl line's kind, time, side and price; other lines are skipped."""
    events = []
    text = raw.decode("utf-8", errors="replace")
    for line in text.splitlines()[-DRY_RUN_EVENTS_KEPT:]:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "").strip().lower()
        if not DRY_RUN_KIND_RE.match(kind):
            continue
        events.append(
            {
                "kind": kind,
                "ms": btc_timestamp_ms(item.get("bar_ts")),
                "side": dry_run_side(item.get("side")),
                "price": dry_run_decimal(item.get("price")),
                "qty": dry_run_decimal(item.get("qty")),
                "pair": dry_run_record_pair(item),
            }
        )
    return events


def parse_dry_run_trades(raw: bytes) -> dict:
    """The closed paper trades in trades.jsonl: how many, their summed net P&L, the newest exit,
    and each trade's own row.

    The sum is None when any row has no readable net_pnl_usdt, so it is never a partial total.
    fees_usdt is the whole trade's fees, entry and exit together: the runners record no split.
    """
    count, net, last_exit, rows = 0, Decimal(0), None, []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        count += 1
        pnl = dry_run_decimal(row.get("net_pnl_usdt"))
        net = net + pnl if net is not None and pnl is not None else None
        last_exit = dry_run_decimal(row.get("exit_price"))
        rows.append(
            {
                "trade_id": scanner_text(row.get("trade_id"), 80),
                "side": dry_run_side(row.get("side")),
                "entry_ms": btc_timestamp_ms(row.get("entry_ts_utc")),
                "exit_ms": btc_timestamp_ms(row.get("exit_ts_utc")),
                "entry_price": dry_run_decimal(row.get("entry_price")),
                "exit_price": last_exit,
                "qty": dry_run_decimal(row.get("quantity")),
                "notional": dry_run_decimal(row.get("notional_usdt")),
                "fees": dry_run_decimal(row.get("fees_usdt")),
                "net": pnl,
                "balance_after": dry_run_decimal(row.get("virtual_balance_after_usdt")),
                "pair": dry_run_record_pair(row),
                "reason": row.get("close_reason").strip().lower()
                if isinstance(row.get("close_reason"), str) else "",
                "direction": dry_run_metric_word(
                    row.get("market_direction", row.get("market_direction_at_entry")), SCANNER_DIRECTIONS
                ),
                "alignment": dry_run_metric_word(row.get("trend_alignment"), SCANNER_TREND_ALIGNMENTS),
                "trend_rule": row.get("trend_rule") if isinstance(row.get("trend_rule"), str) else "",
            }
        )
    return {"count": count, "net": net, "last_exit": last_exit, "rows": rows}


NO_DRY_RUN_TRADES = {"count": 0, "net": Decimal(0), "last_exit": None, "rows": ()}


def read_dry_run_files(folder: str) -> dict:
    """state.json, events.jsonl and trades.jsonl from one paper run's folder, read only.

    The runner writes state.json on its first tick, so until it exists the run has not started;
    a missing folder reads the same. trades.jsonl appears only once a paper trade closes, so a
    missing one means none closed.
    """
    status, raw = dry_run_pull(f"{folder}/state.json")
    if status == "missing":
        return {"read": False, "started": False}
    state = parse_dry_run_state(raw) if status == "ok" else None
    if state is None:
        return {"read": False, "started": True}
    status, raw = dry_run_pull(f"{folder}/events.jsonl")
    events = parse_dry_run_events(raw) if status == "ok" else None
    status, raw = dry_run_pull(f"{folder}/trades.jsonl")
    if status == "ok":
        trades = parse_dry_run_trades(raw)
    elif status == "missing":
        trades = NO_DRY_RUN_TRADES
    else:
        trades = None
    return {
        "read": True,
        "started": True,
        "state": state,
        "events": events,
        "closed": trades["count"] if trades else None,
        "trades": trades,
    }


def pilot_version_folders(run: dict) -> tuple[list[tuple[str, str]], bool]:
    """(version, folder) for every version folder of one pilot, newest version first, and whether
    every root could be listed.

    Both roots are listed and merged, the state root ahead of the staged one for the same version.
    """
    found = []
    listed = True
    for root in run["roots"]:
        listing, names = version_folders(root)
        listed = listed and listing != "failed"
        found += [(name, f"{root}/{name}") for name in names]
    found.sort(key=lambda item: int(item[0][1:]), reverse=True)
    return found, listed


def read_pilot_files(run: dict) -> tuple[str, dict]:
    """One Strategy Lab pilot's newest started version and that version's files, read only.

    The version folders are tried newest first and the walk stops at the first that holds a
    state.json, so an older version's records (a v1 left frozen by a restart on v2) are never
    pulled once a newer one runs, and a newer folder holding only its code does not hide the
    version still running. A pilot with no state.json in any folder has not started, and shows the
    newest folder's version, else v1. A root that could not be listed says nothing, so a pilot
    with no started version in the others is unread, never Not started.
    """
    folders, listed = pilot_version_folders(run)
    versions = {folder: version for version, folder in folders}
    folder, paper, started = newest_started_version(
        [path for _version, path in folders], frozenset(), read_dry_run_files,
    )
    if started:
        return versions[folder], paper
    if not listed:
        return run["version"], {"read": False}
    return (versions[folder] if folder else run["version"]), {"read": False, "started": False}


def parse_pilot_processes(text: str) -> set[str]:
    """The --strategy values of the run_dry.py command lines in a process listing."""
    found = set()
    for line in text.splitlines():
        words = line.split()
        if not any(word.rsplit("/", 1)[-1] == DRY_RUN_PILOT_PROCESS for word in words):
            continue
        for index, word in enumerate(words):
            if word == "--strategy" and index + 1 < len(words):
                found.add(words[index + 1])
            elif word.startswith("--strategy="):
                found.add(word.split("=", 1)[1])
    return found


def dry_run_pilot_processes() -> set[str] | None:
    """The strategies whose run_dry.py is running in the practice box, or None when the box's
    process list could not be read. One listing serves every pilot."""
    try:
        listing = subprocess.run(
            incus_argv("exec", DRY_RUN_INSTANCE, "--mode", "non-interactive", "--", "ps", "-eo", "args"),
            text=True,
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("practice box processes not listed: %s", type(exc).__name__)
        return None
    if listing.returncode != 0:
        return None
    return parse_pilot_processes(listing.stdout)


def dry_run_pilot_bot(running: set[str] | None, slug: str, paper: dict, read_ms: int) -> str:
    """running, stopped or unknown for one pilot's runner.

    A runner seen in the process list is running. One missing from it is stopped only when its
    newest tick is also too old (or unreadable): a pilot started some way the listing does not
    see, such as in its own namespace, keeps writing state.json every tick, and that tick is
    the better evidence. An unreadable listing says nothing.
    """
    if running is None:
        return "unknown"
    if slug in running:
        return "running"
    state = paper.get("state") if paper.get("read") is True else None
    tick_ms = state.get("tick_ms") if isinstance(state, dict) else None
    if tick_ms is not None and read_ms - tick_ms <= DRY_RUN_STALE_AFTER_S * 1000:
        return "unknown"
    return "stopped"


def dry_run_pilot_entry(run: dict, version: str, paper: dict, read_ms: int, running: set[str] | None) -> dict:
    """One pilot's snapshot entry from its newest version's files, read at read_ms, and the box's
    process list."""
    started = paper.get("started") is not False
    return {
        "slug": run["slug"],
        "version": version,
        "read_ms": read_ms,
        "paper": paper,
        "bot": dry_run_pilot_bot(running, run["slug"], paper, read_ms) if started else "unknown",
        # A pilot has no metrics feed, so its tables say nothing about one.
        "feed": {"file": "standalone", "rows": [], "unread": 0, "read_ms": read_ms, "run": None},
    }


def build_strategy_lab() -> dict:
    """Every Strategy Lab pilot's entry by slug, for the Dry Runs snapshot.

    A pilot with no state.json is passed over after its folders are looked at, and the box's
    process list is asked for only once some pilot has started.
    """
    readings = {}
    for run in STRATEGY_LAB_RUNS:
        try:
            version, paper = read_pilot_files(run)
        except Exception as exc:
            logger.warning("dry-run pilot file read failed: %s", type(exc).__name__)
            version, paper = run["version"], {"read": False}
        readings[run["slug"]] = (version, paper, int(time.time() * 1000))
    running = None
    if any(paper.get("started") is not False for _version, paper, _read_ms in readings.values()):
        running = dry_run_pilot_processes()
    return {
        run["slug"]: dry_run_pilot_entry(run, *readings[run["slug"]], running)
        for run in STRATEGY_LAB_RUNS
    }


DRY_RUN_NO_COIN = "No coin yet"


def dry_run_card_pair(run: dict, paper: dict) -> str | None:
    """The pair a run's card shows, from its records: the open position's, else the one its
    state names, else its newest closed trade's, else its newest entry event's.

    A later version trades whichever coin the scanner signals, so it has none until a record
    names one; a v1 run trades SOL alone, so its pair is SOL-USDT when no record names it.
    Other event lines are passed over: a follower writes a coin on each signal it skips, and
    on an error, while its state still names no coin.
    """
    if paper.get("read") is True and isinstance(paper.get("state"), dict):
        state = paper["state"]
        position = dry_run_open_position(state)
        if position and position.get("pair"):
            return position["pair"]
        if state.get("pair"):
            return state["pair"]
        trades = paper.get("trades") if isinstance(paper.get("trades"), dict) else {}
        for row in reversed(trades.get("rows") or ()):
            if row.get("pair"):
                return row["pair"]
        for event in reversed(paper.get("events") or ()):
            if event.get("kind") == "entry" and event.get("pair"):
                return event["pair"]
    return run.get("pair")


def dry_run_inspect_container(container: str) -> dict:
    """One container's own state from the practice box's Docker, or missing or unknown."""
    try:
        inspected = subprocess.run(
            incus_argv(
                "exec", DRY_RUN_INSTANCE, "--mode", "non-interactive", "--",
                "docker", "inspect", "--type", "container", container, "--format", "{{json .State}}",
            ),
            text=True,
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return {"status": "unknown", "since_ms": None}
    if inspected.returncode != 0 and "no such container" in (inspected.stderr or "").lower():
        # A strategy listed before its container is built: not a failed read.
        return {"status": "missing", "since_ms": None}
    return parse_container_state(inspected.returncode, inspected.stdout)


def dry_run_container_holds(container: str, process: str) -> bool | None:
    """Whether a command line in the container holds process; None when its list could not be read."""
    try:
        top = subprocess.run(
            incus_argv(
                "exec", DRY_RUN_INSTANCE, "--mode", "non-interactive", "--",
                "docker", "top", container, "-eo", "pid,cmd",
            ),
            text=True,
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if top.returncode != 0:
        return None
    return any(process in line for line in top.stdout.splitlines())


def dry_run_running_containers() -> list[str] | None:
    """The practice box's running container names, or None when Docker could not list them."""
    try:
        listing = subprocess.run(
            incus_argv(
                "exec", DRY_RUN_INSTANCE, "--mode", "non-interactive", "--",
                "docker", "ps", "--format", "{{.Names}}",
            ),
            text=True,
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if listing.returncode != 0:
        return None
    return [name.strip() for name in listing.stdout.splitlines() if name.strip()]


def dry_run_tick_is_fresh(paper: dict | None, read_ms: int | None) -> bool:
    """Whether state.json's newest tick is within the stale limit of the file read, as pilots use it."""
    if not isinstance(paper, dict) or paper.get("read") is not True:
        return False
    state = paper.get("state")
    tick_ms = state.get("tick_ms") if isinstance(state, dict) else None
    return (
        tick_ms is not None
        and isinstance(read_ms, int)
        and read_ms - tick_ms <= DRY_RUN_STALE_AFTER_S * 1000
    )


def dry_run_docker(
    container: str, process: str = "run_dry.py", paper: dict | None = None, read_ms: int | None = None,
) -> dict:
    """The hosting container's state and whether its paper runner is running, from the box's Docker.

    The expected container is tried first; when it is missing or no command line there holds
    process, every running container is tried for it, so a follower started inside an older
    container is still found. A runner not seen anywhere is stopped only when state.json's newest
    tick is old or missing; a fresh tick is the better evidence, as for the Strategy Lab pilots.
    """
    container_state_now = dry_run_inspect_container(container)
    status = container_state_now["status"]
    if status == "unknown":
        return {"container_state": container_state_now, "bot": "unknown", "container": container}
    primary_unread = False
    if status == "running":
        holds = dry_run_container_holds(container, process)
        if holds is True:
            return {"container_state": container_state_now, "bot": "running", "container": container}
        primary_unread = holds is None
    names = dry_run_running_containers()
    if names is not None:
        for name in names:
            if name == container:
                continue
            if dry_run_container_holds(name, process) is True:
                host_state = dry_run_inspect_container(name)
                if host_state["status"] == "unknown":
                    host_state = {"status": "running", "since_ms": None}
                return {"container_state": host_state, "bot": "running", "container": name}
    if primary_unread:
        return {"container_state": container_state_now, "bot": "unknown", "container": container}
    fresh = dry_run_tick_is_fresh(paper, read_ms)
    if status == "missing":
        if fresh:
            return {
                "container_state": {"status": "unknown", "since_ms": None},
                "bot": "running",
                "container": container,
            }
        return {"container_state": container_state_now, "bot": "not-running", "container": container}
    if status == "running":
        return {
            "container_state": container_state_now,
            "bot": "unknown" if fresh else "stopped",
            "container": container,
        }
    return {
        "container_state": container_state_now,
        "bot": "not-running",
        "container": container,
    }


def dry_run_symbol(pair: str | None) -> str | None:
    """Binance's symbol for a checked pair (1000PEPE-USDT is 1000PEPEUSDT), or None."""
    match = DRY_RUN_PAIR_RE.match(pair or "")
    return f"{match.group(1)}USDT" if match else None


def fetch_dry_run_candles(symbol: str, interval: str = "1d") -> list[dict]:
    """Perps candles of one interval for one symbol from Binance's public klines; no key, nothing sent back."""
    limit = DRY_RUN_INTRADAY_LIMITS.get(interval, DRY_RUN_DAILY_LIMIT)
    try:
        request = urllib.request.Request(
            DRY_RUN_KLINES_URL.format(symbol=symbol, interval=interval, limit=limit),
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=12) as response:
            raw = response.read(500_000)
        return normalize_btc_candles(json.loads(raw.decode(errors="replace") or "null"), keep=limit)
    except Exception as exc:
        logger.warning("%s %s candles unavailable: %s", symbol, interval, type(exc).__name__)
        return []


# A 1H or 4H chart keeps its last good candles through failed fetches for two of its own candles'
# length, then goes unavailable: hours-old hourly candles would pass for the present. Daily
# candles keep the older rule and stay until a fetch succeeds.
DRY_RUN_INTRADAY_STALE = {"1h": 2 * 3600.0, "4h": 2 * 4 * 3600.0}


def dry_run_cached_candles(cached: dict, interval: str, now: float) -> list[dict] | None:
    """The candles a cache entry may still show, or None when it has none or they are too old."""
    candles = cached.get("candles")
    limit = DRY_RUN_INTRADAY_STALE.get(interval)
    if candles and limit is not None and now - cached.get("fetched_at", float("-inf")) > limit:
        return None
    return candles or None


def load_dry_run_candles(pair: str = DRY_RUN_PAIR, interval: str = "1d") -> dict:
    """Cached candles of one interval for one pair, fetched at most once per ten minutes; the
    last good ones kept on failure (a 1H or 4H set only for DRY_RUN_INTRADAY_STALE)."""
    symbol = dry_run_symbol(pair)
    if symbol is None:
        return {"state": "unavailable"}
    now = time.monotonic()
    with DRY_RUN_CANDLES_LOCK:
        cached = DRY_RUN_CANDLES_CACHE.setdefault((symbol, interval), {})
        attempted = cached.get("attempt_at")
        if attempted is not None and now - attempted < BTC_CANDLES_TTL:
            candles = dry_run_cached_candles(cached, interval, now)
            return {"state": "ok", "candles": candles} if candles else {"state": "unavailable"}
        cached["attempt_at"] = now
    fresh = fetch_dry_run_candles(symbol, interval)
    with DRY_RUN_CANDLES_LOCK:
        cached = DRY_RUN_CANDLES_CACHE.setdefault((symbol, interval), {})
        if fresh:
            cached["candles"] = fresh
            cached["fetched_at"] = time.monotonic()
            return {"state": "ok", "candles": fresh}
        last = dry_run_cached_candles(cached, interval, time.monotonic())
        return {"state": "ok", "candles": last} if last else {"state": "unavailable"}


def load_dry_run_market(pair: str = DRY_RUN_PAIR) -> dict:
    """A strategy pair's daily candles with its 1H and 4H candles under "frames", all from the same
    ten-minute caches, so the Open Trades chart draws every timeframe without a fetch of its own."""
    market = load_dry_run_candles(pair)
    market["frames"] = {interval: load_dry_run_candles(pair, interval) for interval in DRY_RUN_INTRADAY_LIMITS}
    return market


def reset_dry_run_candles_cache() -> None:
    with DRY_RUN_CANDLES_LOCK:
        DRY_RUN_CANDLES_CACHE.clear()


def scanner_text(value: object, limit: int = 40) -> str:
    """One line of text from a scanner file: a string, trimmed and cut; anything else is blank."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def scanner_key(value: object, known: dict) -> str:
    """A lower-case value the page knows, such as long_open; anything else is blank."""
    text = value.strip().lower() if isinstance(value, str) else ""
    return text if text in known else ""


def parse_scanner_status(raw: bytes) -> dict | None:
    """The status.json fields the Scanner page shows, each checked; None unless it is the schema.

    A field that is missing or of the wrong kind is None (a list or table) or blank (a word),
    so each part of the page can say what it lacks while the rest still shows.
    """
    fields = SCANNER_FIELDS
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict) or body.get(fields["schema"]) != SCANNER_SCHEMA:
        return None
    interval = dry_run_decimal(body.get(fields["check_interval"]))
    # The strategies come from the file: the five the page names, then any other id it lists.
    listed = body.get(fields["strategies"]) if isinstance(body.get(fields["strategies"]), dict) else {}
    extra = [slug for slug in listed if isinstance(slug, str) and SCANNER_ID_RE.match(slug)
             and slug not in SCANNER_STRATEGY_NAMES]
    ids = [slug for slug, _name, _short in SCANNER_STRATEGIES] + extra
    coins = None
    if isinstance(body.get(fields["coins"]), list):
        coins = []
        for item in body[fields["coins"]]:
            if not isinstance(item, dict) or not scanner_text(item.get(fields["coin"])):
                continue
            raw_cells = item.get(fields["cells"]) if isinstance(item.get(fields["cells"]), dict) else {}
            coins.append(
                {
                    "coin": scanner_text(item.get(fields["coin"])),
                    # None: no cell for that strategy; "": a state the page does not know.
                    "cells": {
                        slug: scanner_key(raw_cells[slug], SCANNER_CELL_STATES) if slug in raw_cells else None
                        for slug in ids
                    },
                }
            )
    strategies = None
    if isinstance(body.get(fields["strategies"]), dict):
        strategies = {}
        for slug in ids:
            item = body[fields["strategies"]].get(slug)
            if not isinstance(item, dict):
                continue
            closed = item.get(fields["closed_trades"])
            enabled = item.get(fields["enabled"])
            strategies[slug] = {
                "enabled": enabled if isinstance(enabled, bool) else None,
                "closed": closed if isinstance(closed, int) and not isinstance(closed, bool) and closed >= 0 else None,
            }
    return {
        "state": scanner_key(body.get(fields["state"]), SCANNER_RUN_STATES),
        "checked_ms": btc_timestamp_ms(body.get(fields["checked_at"])),
        "interval_s": float(interval) if interval is not None and interval > 0 else None,
        "coins": coins,
        "strategies": strategies,
        "extra_ids": extra,
    }


def scanner_columns(status: dict) -> list[tuple[str, str, str]]:
    """The grid's strategies: the five the page names, then any other id the status file lists."""
    extra = status.get("extra_ids") if status.get("file") == "ok" else None
    return list(SCANNER_STRATEGIES) + [(slug, slug, slug) for slug in extra or ()]


def parse_scanner_signals(raw: bytes) -> dict:
    """Every readable signals.jsonl line, newest first, and how many lines could not be read.

    Lines are in the order the scanner appended them, so of two signals at the same time the
    later line is the newer; a line with no readable time sorts after every timed one.
    """
    fields = SCANNER_FIELDS
    rows, unread = [], 0
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            item = None
        if not isinstance(item, dict):
            unread += 1
            continue
        rows.append(
            {
                "ms": btc_timestamp_ms(item.get(fields["signal_time"])),
                "coin": scanner_text(item.get(fields["signal_coin"])),
                "strategy": scanner_text(item.get(fields["signal_strategy"])).lower(),
                "side": scanner_key(item.get(fields["signal_side"]), SCANNER_SIDES),
                "action": scanner_key(item.get(fields["signal_action"]), SCANNER_ACTIONS),
                "reason": scanner_text(item.get(fields["signal_reason"]), SCANNER_TEXT_MAX),
            }
        )
    order = sorted(range(len(rows)), key=lambda i: (rows[i]["ms"] is not None, rows[i]["ms"] or 0, i), reverse=True)
    return {"rows": [rows[i] for i in order], "unread": unread}


def version_folders(root: str) -> tuple[str, list[str]]:
    """("ok", the version folders under root newest first), ("missing", []) or ("failed", []).

    Incus answers a GET of a folder's files path with the JSON list of the names in it, and
    "Error: Not Found" when the folder is not there.
    """
    try:
        result = subprocess.run(
            incus_argv("query", f"/1.0/instances/{DRY_RUN_INSTANCE}/files?path={root}"),
            capture_output=True,
            timeout=DRY_RUN_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("version folders not listed: %s", type(exc).__name__)
        return "failed", []
    if result.returncode != 0:
        if b"not found" in (result.stderr or b"").lower():
            return "missing", []
        return "failed", []
    try:
        names = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "failed", []
    if not isinstance(names, list):
        return "failed", []
    versions = [name for name in names if isinstance(name, str) and VERSION_FOLDER_RE.match(name)]
    return "ok", sorted(versions, key=lambda name: int(name[1:]), reverse=True)


def newest_started_version(
    versions: list[str], retired: frozenset[str], read,
) -> tuple[str | None, dict | None, bool]:
    """The newest version that has started, skipping retired version folders.

    versions are version folder names newest first, and read(name) returns that version's
    reading (a dict carrying "started") or None when its files could not be read. Folders are
    tried newest first and the walk stops at the first started one, so no older version's files
    or container is read. When none has started, the newest readable unstarted version and its
    reading stand in, or (None, None, False) when every folder is retired or unreadable.
    """
    fallback: tuple[str | None, dict | None, bool] = (None, None, False)
    for name in versions:
        if name in retired:
            continue
        reading = read(name)
        if reading is None:
            continue
        if reading.get("started") is not False:
            return name, reading, True
        if fallback[0] is None:
            fallback = (name, reading, False)
    return fallback


def scanner_positive(value: Decimal | None) -> Decimal | None:
    return value if value is not None and value > 0 else None


def parse_scanner_state(raw: bytes) -> dict | None:
    """The open paper trades and each strategy's results in state.json; None unless its schema.

    A trade's stop-loss is the controller's stop now, which the strategy moves to the entry price
    once the trade reaches its first target (its "breakeven" flag); Session Breakout's controller
    holds it in its position's stop_level instead. The level saved at entry is used only when the
    controller has neither in the file.
    """
    fields = SCANNER_FIELDS
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict) or body.get(fields["state_schema"]) != SCANNER_STATE_SCHEMA:
        return None

    def table(holder: object, name: str) -> dict:
        value = holder.get(fields[name]) if isinstance(holder, dict) else None
        return value if isinstance(value, dict) else {}

    positions = []
    for key, pair in table(body, "pairs").items():
        strategy, _sep, coin = str(key).partition(":")
        held = table(pair, "open_position")
        if not SCANNER_ID_RE.match(strategy) or not scanner_text(coin) or not held:
            continue
        trade = table(table(pair, "controller"), "controller_trade")
        stop = scanner_positive(dry_run_decimal(trade.get(fields["trade_stop"])))
        at_entry = stop is not None and trade.get(fields["trade_at_entry"]) is True
        if stop is None:
            controller_position = table(table(pair, "controller"), "controller_position")
            stop = scanner_positive(dry_run_decimal(controller_position.get(fields["position_stop"])))
        if stop is None:
            stop = scanner_positive(dry_run_decimal(table(held, "position_levels").get(fields["level_stop"])))
        quote = pair.get(fields["last_quote"])
        bid = ask = None
        if isinstance(quote, list) and len(quote) == 2:
            bid, ask = scanner_positive(dry_run_decimal(quote[0])), scanner_positive(dry_run_decimal(quote[1]))
        positions.append(
            {
                "strategy": strategy,
                "coin": scanner_text(coin),
                "side": dry_run_side(held.get(fields["position_side"])),
                "entry": scanner_positive(dry_run_decimal(held.get(fields["position_entry"]))),
                "qty": scanner_positive(dry_run_decimal(held.get(fields["position_qty"]))),
                "opened_ms": btc_timestamp_ms(held.get(fields["position_time"])),
                "trade_id": scanner_text(held.get(fields["metrics_trade_id"]), 80),
                "stop": stop,
                "at_entry": at_entry,
                "bid": bid,
                "ask": ask,
                "quote_ms": btc_timestamp_ms(pair.get(fields["last_tick"])),
            }
        )
    results = {}
    for strategy, item in table(body, "results").items():
        if not isinstance(strategy, str) or not SCANNER_ID_RE.match(strategy) or not isinstance(item, dict):
            continue
        closed = item.get(fields["result_closed"])
        results[strategy] = {
            "closed": closed if isinstance(closed, int) and not isinstance(closed, bool) and closed >= 0 else None,
            "net": dry_run_decimal(item.get(fields["result_net"])),
            "balance": dry_run_decimal(item.get(fields["result_balance"])),
        }
    return {"positions": positions, "results": results}


def parse_scanner_trades(raw: bytes) -> dict:
    """Every readable trades.jsonl row, newest close first, and how many lines could not be read."""
    fields = SCANNER_FIELDS
    rows, unread = [], 0
    for line in raw.decode("utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            item = None
        if not isinstance(item, dict):
            unread += 1
            continue
        entry = scanner_positive(dry_run_decimal(item.get(fields["closed_entry"])))
        qty = scanner_positive(dry_run_decimal(item.get(fields["closed_qty"])))
        size = scanner_positive(dry_run_decimal(item.get(fields["closed_notional"])))
        if size is None and entry is not None and qty is not None:
            size = entry * qty
        rows.append(
            {
                "trade_id": scanner_text(item.get(fields["closed_trade_id"]), 80),
                "pair": dry_run_record_pair(item) or "",
                "strategy": scanner_text(item.get(fields["closed_strategy"])).lower(),
                "coin": scanner_text(item.get(fields["closed_coin"])),
                "side": dry_run_side(item.get(fields["closed_side"])),
                "entry": entry,
                "exit": scanner_positive(dry_run_decimal(item.get(fields["closed_exit"]))),
                "size": size,
                "net": dry_run_decimal(item.get(fields["closed_net"])),
                "fees": dry_run_decimal(item.get(fields["closed_fees"])),
                "value": dry_run_decimal(item.get(fields["closed_value"])),
                "opened_ms": btc_timestamp_ms(item.get(fields["closed_opened"])),
                "closed_ms": btc_timestamp_ms(item.get(fields["closed_closed"])),
                "reason": scanner_text(item.get(fields["closed_reason"])).lower(),
            }
        )
    order = sorted(
        range(len(rows)), key=lambda i: (rows[i]["closed_ms"] is not None, rows[i]["closed_ms"] or 0, i), reverse=True
    )
    return {"rows": [rows[i] for i in order], "unread": unread}


def scanner_word(value: object, known: dict) -> str:
    """A feed word matched against its table, accepting display words and underscore forms."""
    if not isinstance(value, str):
        return ""
    text = " ".join(value.replace("_", " ").strip().lower().split())
    return known.get(text, "")


def scanner_feed_text(value: object, limit: int = 40) -> str | None:
    """A feed text value: a trimmed string, else None (never empty text or a guess)."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())[:limit]
    return text or None


def scanner_feed_time(value: object) -> int | None:
    """A feed timestamp in milliseconds; true/false and invalid values are missing."""
    if isinstance(value, bool):
        return None
    return btc_timestamp_ms(value)


def scanner_feed_number(value: object) -> Decimal | None:
    """A finite feed number; text, true/false, NaN and infinity read as missing."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = dry_run_decimal(value)
    if number is None or abs(number) >= Decimal("1e15"):
        return None
    return number


def parse_scanner_metrics(raw: bytes) -> dict:
    """Readable metrics.jsonl rows, one per trade, and how many lines could not be read.

    A repeated trade_id keeps the row with the newest valid updated_at, and the later line on a
    tie. Every field is type-checked; a missing or invalid field stays None, never zero or text.
    """
    fields = SCANNER_FIELDS
    rows, unread = [], 0
    for line_no, line in enumerate(raw.decode("utf-8", errors="replace").splitlines()):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError:
            item = None
        if not isinstance(item, dict):
            unread += 1
            continue
        raw_pair = scanner_feed_text(item.get(fields["metrics_pair"]), 80)
        pair = dry_run_pair_text(raw_pair) or raw_pair if raw_pair is not None else None
        status = scanner_feed_text(item.get(fields["metrics_status"]), 20)
        status = status.lower() if status and status.lower() in SCANNER_FEED_STATUSES else None
        strategy = scanner_feed_text(item.get(fields["metrics_strategy"]), 40)
        rows.append(
            {
                "line": line_no,
                "trade_id": scanner_feed_text(item.get(fields["metrics_trade_id"]), 80),
                "strategy": strategy.lower() if strategy else None,
                "run": scanner_feed_text(item.get(fields["metrics_run"]), 80),
                "pair": pair,
                "side": SCANNER_FEED_SIDES.get((scanner_feed_text(item.get(fields["metrics_side"]), 20) or "").lower()),
                "status": status,
                "close_reason": scanner_feed_text(item.get(fields["metrics_close_reason"]), 80),
                "already_open": item.get(fields["metrics_already_open"])
                if isinstance(item.get(fields["metrics_already_open"]), bool) else None,
                "quote_source": scanner_feed_text(item.get(fields["metrics_quote_source"]), 120),
                "entry_ms": scanner_feed_time(item.get(fields["metrics_entry_ts"])),
                "exit_ms": scanner_feed_time(item.get(fields["metrics_exit_ts"])),
                "holding_minutes": scanner_feed_number(item.get(fields["metrics_holding"])),
                "net_pnl": scanner_feed_number(item.get(fields["metrics_net"])),
                "direction": scanner_word(item.get(fields["metrics_direction"]), SCANNER_DIRECTIONS) or None,
                "alignment": scanner_word(item.get(fields["metrics_alignment"]), SCANNER_TREND_ALIGNMENTS) or None,
                "trend_rule": scanner_feed_text(item.get(fields["metrics_trend_rule"]), 200),
                "trend_price": scanner_feed_number(item.get(fields["metrics_trend_price"])),
                "trend_sma50": scanner_feed_number(item.get(fields["metrics_trend_sma50"])),
                "trend_sma_distance": scanner_feed_number(item.get(fields["metrics_trend_sma_distance"])),
                "trend_change_24h": scanner_feed_number(item.get(fields["metrics_trend_change_24h"])),
                "mae_pct": scanner_feed_number(item.get(fields["metrics_mae"])),
                "mfe_pct": scanner_feed_number(item.get(fields["metrics_mfe"])),
                "underwater_minutes": scanner_feed_number(item.get(fields["metrics_underwater"])),
                "recovery_minutes": scanner_feed_number(item.get(fields["metrics_recovery"])),
                "post_15": scanner_feed_number(item.get(fields["metrics_post_15"])),
                "post_60": scanner_feed_number(item.get(fields["metrics_post_60"])),
                "last_sample_ms": scanner_feed_time(item.get(fields["metrics_last_sample"])),
                "updated_ms": scanner_feed_time(item.get(fields["metrics_updated"])),
            }
        )
    newest_by_id = {}
    for row in rows:
        trade_id = row["trade_id"]
        if not trade_id:
            continue
        key = (row["updated_ms"] is not None, row["updated_ms"] or 0, row["line"])
        previous = newest_by_id.get(trade_id)
        if previous is None or key >= (previous["updated_ms"] is not None, previous["updated_ms"] or 0, previous["line"]):
            newest_by_id[trade_id] = row
    kept_ids = {id(row) for row in newest_by_id.values()}
    kept = [row for row in rows if not row["trade_id"] or id(row) in kept_ids]
    return {"rows": kept, "unread": unread}


def scanner_run_key(version: object) -> str | None:
    """The feed run key of one active scanner folder: scanner-v3 for folder v3."""
    return f"scanner-{version}" if isinstance(version, str) and version else None


def follower_run_key(slug: object, version: object) -> str | None:
    """The feed run key of one active follower folder: amd-po3-v6 for slug and folder v6."""
    if not isinstance(slug, str) or not slug or not isinstance(version, str) or not version:
        return None
    return f"{slug}-{version}"


def scanner_feed_signature(row: dict) -> tuple:
    """The normalized signature one feed row matches open or closed trades on."""
    entry_ms = row.get("entry_ms")
    exit_ms = row.get("exit_ms")
    return (
        (row.get("strategy") or "").lower(),
        dry_run_pair_text(row.get("pair")) or "",
        row.get("side") or "",
        None if entry_ms is None else entry_ms // 1000,
        None if row.get("status") != "closed" or exit_ms is None else exit_ms // 1000,
    )


def scanner_feed_index(rows: list[dict]) -> tuple[dict, dict]:
    """Feed rows by trade_id and by normalized (strategy, pair, side, entry s, exit s).

    Rows with an invalid status never enter the index, so they cannot match a trade.
    """
    by_id, by_sig = {}, {}
    for row in rows:
        if row.get("status") not in SCANNER_FEED_STATUSES:
            continue
        trade_id = row.get("trade_id")
        if trade_id:
            by_id.setdefault(trade_id, []).append(row)
        by_sig.setdefault(scanner_feed_signature(row), []).append(row)
    return by_id, by_sig


def scanner_feed_match(
    record_id: str,
    strategy: str,
    pair: str,
    side: str,
    entry_ms: int | None,
    exit_ms: int | None,
    closed: bool,
    index: tuple[dict, dict],
) -> dict | None:
    """The one feed row for a trade: by trade_id when the record has one, else by its signature.

    The row's status must agree with the trade (open or closed), and one unambiguous match is
    required; two matches or none leave the trade without metrics.
    """
    by_id, by_sig = index
    expected = "closed" if closed else "open"
    if record_id:
        matches = [row for row in by_id.get(record_id, ()) if row.get("status") == expected]
        return matches[0] if len(matches) == 1 else None
    signature = (
        (strategy or "").lower(),
        dry_run_pair_text(pair) or "",
        side or "",
        None if entry_ms is None else entry_ms // 1000,
        (None if exit_ms is None else exit_ms // 1000) if closed else None,
    )
    matches = [row for row in by_sig.get(signature) or () if row.get("status") == expected]
    return matches[0] if len(matches) == 1 else None


def scanner_metrics_fields(matched: dict | None) -> dict:
    """The feed-only fields of one matched row, each missing when not recorded."""
    if matched is None:
        matched = {}
    return {
        "direction": matched.get("direction"),
        "alignment": matched.get("alignment"),
        "trend_rule": matched.get("trend_rule"),
        "trend_price": matched.get("trend_price"),
        "trend_sma50": matched.get("trend_sma50"),
        "trend_sma_distance": matched.get("trend_sma_distance"),
        "trend_change_24h": matched.get("trend_change_24h"),
        "quote_source": matched.get("quote_source"),
        "last_sample_ms": matched.get("last_sample_ms"),
        "already_open": matched.get("already_open"),
        "holding_minutes": matched.get("holding_minutes"),
        "mae_pct": matched.get("mae_pct"),
        "mfe_pct": matched.get("mfe_pct"),
        "underwater_minutes": matched.get("underwater_minutes"),
        "recovery_minutes": matched.get("recovery_minutes"),
        "post_15": matched.get("post_15"),
        "post_60": matched.get("post_60"),
        "close_reason": matched.get("close_reason"),
        "net_pnl": matched.get("net_pnl"),
        "updated_ms": matched.get("updated_ms"),
        "feed_matched": matched is not None,
    }


def scanner_feed_rows(version: dict, run: str | None = None) -> list[dict]:
    """The feed rows for one scanner run, only from a readable metrics.jsonl."""
    metrics = version.get("metrics") if isinstance(version.get("metrics"), dict) else {}
    if metrics.get("file") != "ok":
        return []
    if run is None:
        run = scanner_run_key(version.get("version"))
    if not run:
        return []
    return [row for row in metrics.get("rows") or () if row.get("run") == run]


def parse_scanner_start(raw: bytes) -> Decimal | None:
    """The paper balance each strategy starts with, from the run's config file."""
    match = SCANNER_START_RE.search(raw.decode("utf-8", errors="replace"))
    return Decimal(match.group(1)) if match else None


def read_scanner_version(version: str, read_ms: int) -> dict:
    """One version's records, read only: status.json, state.json, signals.jsonl, trades.jsonl
    and the start balance from its config.

    A version has started once status.json or state.json exists; until then nothing else is
    pulled. A missing signals.jsonl means no signal yet, and a missing trades.jsonl no closed
    trade, because the scanner writes each with its first row.
    """
    folder = f"{SCANNER_ROOT}/{version}"
    result = {"version": version, "folder": folder, "read_ms": read_ms}
    status, raw = dry_run_pull(f"{folder}/{SCANNER_STATUS_FILE}")
    if status == "missing":
        result["status"] = {"file": "missing"}
    else:
        parsed = parse_scanner_status(raw) if status == "ok" else None
        result["status"] = {"file": "ok", **parsed} if parsed is not None else {"file": "unreadable"}
    status, raw = dry_run_pull(f"{folder}/{SCANNER_STATE_FILE}")
    if status == "missing":
        result["state"] = {"file": "missing"}
    else:
        parsed = parse_scanner_state(raw) if status == "ok" else None
        result["state"] = {"file": "ok", **parsed} if parsed is not None else {"file": "unreadable"}
    result["started"] = result["status"]["file"] != "missing" or result["state"]["file"] != "missing"
    if not result["started"]:
        result.update(signals={"file": "missing"}, trades={"file": "missing"}, metrics={"file": "missing"}, start=None)
        return result
    # signals.jsonl and trades.jsonl only grow, so a long one is read from its newest whole lines.
    status, raw = dry_run_pull(f"{folder}/{SCANNER_SIGNALS_FILE}", keep_tail=True)
    result["signals"] = {"file": "ok", **parse_scanner_signals(raw)} if status == "ok" else {"file": status}
    status, raw = dry_run_pull(f"{folder}/{SCANNER_TRADES_FILE}", keep_tail=True)
    if status == "ok":
        result["trades"] = {"file": "ok", **parse_scanner_trades(raw)}
    elif status == "missing":
        result["trades"] = {"file": "ok", "rows": [], "unread": 0}
    else:
        result["trades"] = {"file": "failed"}
    status, raw = dry_run_pull(f"{folder}/{SCANNER_METRICS_FILE}", keep_tail=True)
    if status == "ok":
        result["metrics"] = {"file": "ok", **parse_scanner_metrics(raw)}
    elif status == "missing":
        result["metrics"] = {"file": "missing", "rows": [], "unread": 0}
    else:
        result["metrics"] = {"file": "failed"}
    status, raw = dry_run_pull(f"{folder}/{SCANNER_CONFIG_FILE.format(version=version)}")
    result["start"] = parse_scanner_start(raw) if status == "ok" else None
    return result


def read_scanner_files() -> dict:
    """The newest scanner version that has started, with the read time.

    Only the latest version is shown, so the folders are tried newest first and the walk stops
    at the first started one: an older version's records are never pulled once a newer one runs,
    and a newer folder holding only its code does not hide the version still running. When none
    has started, the newest folder alone stands for the scanner, so its page says it has not
    started.
    """
    read_ms = int(time.time() * 1000)
    listing, names = version_folders(SCANNER_ROOT)
    _version, reading, _started = newest_started_version(
        names, retired_versions(SCANNER_SLUG),
        lambda version: read_scanner_version(version, read_ms),
    )
    return {"read_ms": read_ms, "folders": listing, "versions": [reading] if reading else []}


def dry_run_entry(run: dict, paper: dict | None = None) -> dict:
    """One run's Docker state and files, read now; paper when its files are already read."""
    entry = {"slug": run["slug"], "version": run["version"]}
    if paper is None:
        try:
            paper = read_dry_run_files(run["folder"])
        except Exception as exc:
            logger.warning("dry-run file read failed: %s", type(exc).__name__)
            paper = {"read": False}
    read_ms = int(time.time() * 1000)
    try:
        entry.update(dry_run_docker(run["container"], run["process"], paper, read_ms))
    except Exception as exc:
        logger.warning("dry-run container state failed: %s", type(exc).__name__)
        entry.update({
            "container_state": {"status": "unknown", "since_ms": None},
            "bot": "unknown",
            "container": run["container"],
        })
    entry["read_ms"] = read_ms
    entry["paper"] = paper
    return entry


def dry_run_newest_entry(run: dict) -> dict | None:
    """The newest started version of one strategy that is not retired, alone; none when the
    strategy has no such run.

    Only the latest started version is shown, so the folders are tried newest first and the walk
    stops at the first started one, leaving every older version's files and container unread. A
    version folder with no state.json yet (its code copied in, its runner not started) is passed
    over, so the tab keeps the version still running until the newer run writes its first state.
    When no listed version has started and v1 is still shown, its own run card stands in so the
    tab can say it has not started.
    """
    _listing, names = version_folders(DRY_RUN_ROOT.format(slug=run["slug"]))
    retired = retired_versions(run["slug"])

    def read(version: str) -> dict | None:
        later = paper_run(run["slug"], run["name"], version)
        try:
            return read_dry_run_files(later["folder"])
        except Exception as exc:
            logger.warning("dry-run file read failed: %s", type(exc).__name__)
            return None

    version, paper, started = newest_started_version(names, retired, read)
    if started:
        return dry_run_entry(paper_run(run["slug"], run["name"], version), paper)
    if "v1" in retired:
        return None
    if version == "v1" and paper is not None:
        return dry_run_entry(run, paper)
    return dry_run_entry(run)


def build_dry_runs() -> dict:
    """One snapshot for every Dry Runs page: each strategy's newest started run, its files and
    Docker state, the candles of every coin they show, the Scanner's files, and the Strategy
    Lab pilots' files and runner state.

    The newest version selector skips every retired version folder before any of its files is
    read, so a retired run's folder or container is never read.
    """
    runs = {}
    later = {run["slug"]: [] for run in DRY_RUNS}
    markets = {}
    for run in DRY_RUNS:
        slug = run["slug"]
        try:
            entry = dry_run_newest_entry(run)
        except Exception as exc:
            logger.warning("dry-run versions not read: %s", type(exc).__name__)
            entry = None
        if entry is None:
            # No non-retired run has started: the row and tab both show Not started with dashes.
            entry = dry_run_placeholder_entry(run)
        if entry["version"] == "v1":
            runs[slug] = entry
            continue
        later[slug] = [entry]
        pair = None
        if entry["version"]:
            pair = dry_run_card_pair(paper_run(slug, run["name"], entry["version"]), entry["paper"])
        if pair and pair != DRY_RUN_PAIR and pair not in markets:
            markets[pair] = load_dry_run_market(pair)
    try:
        scanner = read_scanner_files()
    except Exception as exc:
        logger.warning("scanner file read failed: %s", type(exc).__name__)
        scanner = {"read_ms": int(time.time() * 1000), "folders": "failed", "versions": []}
    # The scanner's open trades open accordion charts on the Scanner tab and each strategy tab,
    # so their pairs' daily candles join the same cached fetches the runs' own pairs already use.
    # The Scanner tab's charts stay daily, so a pair only it shows gets no 1H or 4H fetch.
    for version in scanner.get("versions") or ():
        state = version.get("state") if isinstance(version.get("state"), dict) else {}
        if state.get("file") != "ok":
            continue
        for position in state.get("positions") or ():
            pair = f"{position.get('coin')}-USDT" if position.get("coin") else None
            if pair and pair != DRY_RUN_PAIR and pair not in markets:
                markets[pair] = load_dry_run_candles(pair)
    # One feed read serves every follower card: each gets only its own run's rows, scoped by
    # its active folder version, plus the feed file state, read time and unread count.
    scanner_versions = [v for v in scanner.get("versions") or () if isinstance(v, dict)]
    active = scanner_versions[0] if scanner_versions else None
    active_metrics = active.get("metrics") if active and isinstance(active.get("metrics"), dict) else None
    if active_metrics is not None:
        feed_file = active_metrics.get("file") or "missing"
        feed_rows = list(active_metrics.get("rows") or ()) if feed_file == "ok" else []
        feed_unread = active_metrics.get("unread") or 0
    elif scanner.get("folders") == "failed":
        feed_file, feed_rows, feed_unread = "failed", [], 0
    else:
        feed_file, feed_rows, feed_unread = "missing", [], 0
    feed_read_ms = active.get("read_ms") if active else scanner.get("read_ms")
    for run in DRY_RUNS:
        slug = run["slug"]
        entries = list(later.get(slug) or [])
        if isinstance(runs.get(slug), dict):
            entries.append(runs[slug])
        for entry in entries:
            run_key = follower_run_key(slug, entry.get("version"))
            entry["feed"] = {
                "file": feed_file,
                "rows": [row for row in feed_rows if run_key and row.get("run") == run_key],
                "unread": feed_unread,
                "read_ms": feed_read_ms,
                "run": run_key,
            }
    pilots = build_strategy_lab()
    # A started pilot's chart and unrealised result use its own pair's candles; a pilot that has
    # not started fetches none.
    for run in STRATEGY_LAB_RUNS:
        paper = pilots[run["slug"]]["paper"]
        pair = dry_run_card_pair(run, paper)
        if paper.get("started") is not False and pair and pair != DRY_RUN_PAIR and pair not in markets:
            markets[pair] = load_dry_run_market(pair)
    return {
        "runs": runs,
        "later": later,
        "pilots": pilots,
        "market": load_dry_run_market(),
        "markets": markets,
        "scanner": scanner,
    }


def parse_meminfo(text: str) -> dict:
    """MemTotal and MemAvailable from /proc/meminfo, in bytes (its kB is 1024 bytes).

    Available, not free: memory used only as cache counts as available, as free -h shows it.
    """
    values = {}
    for line in text.splitlines():
        name, _sep, rest = line.partition(":")
        parts = rest.split()
        if name in {"MemTotal", "MemAvailable"} and parts and parts[0].isdigit():
            values[name] = int(parts[0]) * 1024
    if values.get("MemTotal", 0) <= 0 or "MemAvailable" not in values:
        raise ValueError("meminfo has no MemTotal or MemAvailable")
    return {"total": values["MemTotal"], "available": values["MemAvailable"]}


def parse_cpu_times(text: str) -> tuple[int, int]:
    """(busy, total) CPU time from /proc/stat's first line.

    Only the first eight fields count: guest and guest_nice are already inside user and nice.
    Idle and iowait are time with nothing to run.
    """
    first = text.splitlines()[0].split() if text else []
    if len(first) < 6 or first[0] != "cpu":
        raise ValueError("no cpu line in /proc/stat")
    fields = [int(value) for value in first[1:9]]
    total = sum(fields)
    return total - fields[3] - fields[4], total


def cpu_busy_pct(before: tuple[int, int], after: tuple[int, int]) -> float | None:
    busy, total = after[0] - before[0], after[1] - before[1]
    if total <= 0 or busy < 0:
        return None
    return 100.0 * busy / total


def parse_loadavg(text: str) -> tuple[float, float, float]:
    parts = text.split()
    loads = tuple(float(value) for value in parts[:3])
    if len(loads) != 3 or not all(math.isfinite(value) and value >= 0 for value in loads):
        raise ValueError("no load averages in /proc/loadavg")
    return loads


def disk_space(block: int, blocks: int, blocks_free: int, blocks_available: int) -> dict:
    """Free bytes and free share as df counts them: Available over Used plus Available.

    Blocks only root may use are left out of both, so the share is 100 minus df's Use%.
    """
    free = blocks_available * block
    used = (blocks - blocks_free) * block
    if free < 0 or used < 0 or used + free <= 0:
        raise ValueError("no disk size")
    return {"free": free, "free_pct": 100.0 * free / (used + free)}


def read_main_disk() -> dict:
    found = os.statvfs("/")
    return disk_space(found.f_frsize, found.f_blocks, found.f_bfree, found.f_bavail)


def parse_df(text: str) -> dict:
    """The / line of `df -P -B1 /`. Used and Available are counted from the right, since only
    the device name could hold a space."""
    lines = [line for line in text.splitlines() if line.strip()]
    parts = lines[-1].split() if len(lines) >= 2 else []
    if len(parts) < 6 or parts[-1] != "/":
        raise ValueError("no / line in df")
    used, available = int(parts[-4]), int(parts[-3])
    return disk_space(1, used + available, available, available)


def parse_uptime(text: str) -> float:
    seconds = float(text.split()[0])
    if not math.isfinite(seconds) or seconds < 0:
        raise ValueError("no uptime")
    return seconds


def read_restart_needed() -> dict:
    """Ubuntu writes /var/run/reboot-required when an update needs a restart; its time is when."""
    try:
        since = REBOOT_REQUIRED_PATH.stat().st_mtime
    except FileNotFoundError:
        return {"needed": False, "since_ms": None}
    return {"needed": True, "since_ms": int(since * 1000)}


def server_command(argv: list[str]) -> str:
    result = subprocess.run(argv, text=True, capture_output=True, timeout=SERVER_STATS_TIMEOUT)
    if result.returncode != 0:
        raise RuntimeError(f"{argv[0].rsplit('/', 1)[-1]} answered {result.returncode}")
    return result.stdout


def parse_box_memory(text: str) -> dict:
    """Memory in use and its limit from the practice box's Incus state, in bytes.

    Incus gives the instance's memory limit as its total; usage is what `incus info` shows as
    Memory (current).
    """
    body = json.loads(text)
    memory = body.get("memory") if isinstance(body, dict) else None
    used = memory.get("usage") if isinstance(memory, dict) else None
    limit = memory.get("total") if isinstance(memory, dict) else None
    numbers = all(isinstance(value, int) and not isinstance(value, bool) for value in (used, limit))
    if not numbers or used < 0 or limit <= 0:
        raise ValueError("no memory usage or limit")
    return {"used": used, "limit": limit}


# One line per container; health is blank for a container without a health check.
DOCKER_STATS_FORMAT = (
    "{{.Name}}\t{{.State.Status}}\t{{.RestartCount}}\t{{.State.StartedAt}}\t"
    "{{if .State.Health}}{{.State.Health.Status}}{{end}}"
)


def parse_containers(text: str, now_s: float) -> dict:
    """How many containers there are and run, and which are unhealthy or keep restarting.

    A container keeps restarting while Docker shows it restarting, or when Docker restarted it on
    its own (RestartCount above 0) and that start is within SERVER_RESTART_WINDOW_S.
    """
    total = running = 0
    unhealthy, restarting = [], []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.rstrip("\r").split("\t")
        if len(parts) != 5:
            raise ValueError("unexpected docker inspect line")
        name, status, restarts, started, health = (part.strip() for part in parts)
        name = name.lstrip("/")
        total += 1
        if status == "running":
            running += 1
        if health == "unhealthy":
            unhealthy.append(name)
        try:
            started_s = datetime.fromisoformat(started[:19]).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            started_s = None
        recent = started_s is not None and 0 <= now_s - started_s <= SERVER_RESTART_WINDOW_S
        if status == "restarting" or (int(restarts) > 0 and recent):
            restarting.append(name)
    return {"total": total, "running": running, "unhealthy": unhealthy, "restarting": restarting}


def read_containers(docker: list[str], now_s: float) -> dict:
    ids = server_command(docker + ["ps", "-aq", "--no-trunc"]).split()
    if not ids:
        return {"total": 0, "running": 0, "unhealthy": [], "restarting": []}
    return parse_containers(server_command(docker + ["inspect", "--format", DOCKER_STATS_FORMAT, *ids]), now_s)


def box_argv(*args: str) -> list[str]:
    return incus_argv("exec", DRY_RUN_INSTANCE, "--mode", "non-interactive", "--", *args)


SERVER_STATS_LOCK = threading.Lock()
SERVER_STATS: dict = {"read_ms": None, "readings": None}
# The busy share needs two samples. The first reading uses this short window instead of
# leaving CPU unread for a whole interval after the page service starts.
SERVER_CPU_FIRST_WINDOW_S = 2.0


def read_cpu_sample() -> tuple[float, tuple[int, int]]:
    return time.monotonic(), parse_cpu_times((PROC_ROOT / "stat").read_text())


def collect_server_stats(cpu_before: tuple | None) -> tuple[dict, tuple | None]:
    """Everything the server row shows, read once. Each reading that fails is None, alone.

    Returns the readings and this CPU sample, which the next reading's busy share starts from.
    """
    now_s = time.time()
    readings: dict = {}

    def take(key: str, read) -> None:
        try:
            readings[key] = read()
        except Exception as exc:
            logger.warning("server reading %s not taken: %s", key, type(exc).__name__)
            readings[key] = None

    take("memory", lambda: parse_meminfo((PROC_ROOT / "meminfo").read_text()))
    cpu_now = None
    try:
        cpu_now = read_cpu_sample()
    except Exception as exc:
        logger.warning("server reading cpu not taken: %s", type(exc).__name__)
    busy = cpu_busy_pct(cpu_before[1], cpu_now[1]) if cpu_before and cpu_now else None
    readings["cpu"] = {"busy_pct": busy, "window_s": cpu_now[0] - cpu_before[0]} if busy is not None else None
    take("load", lambda: {"loads": parse_loadavg((PROC_ROOT / "loadavg").read_text()), "cores": os.cpu_count()})
    take("disk", read_main_disk)
    take("uptime", lambda: parse_uptime((PROC_ROOT / "uptime").read_text()))
    take("restart", read_restart_needed)
    take("containers", lambda: read_containers([DOCKER], now_s))
    take(
        "box_memory",
        lambda: parse_box_memory(server_command(incus_argv("query", f"/1.0/instances/{DRY_RUN_INSTANCE}/state"))),
    )
    take("box_disk", lambda: parse_df(server_command(box_argv("df", "-P", "-B1", "/"))))
    take("box_containers", lambda: read_containers(box_argv("docker"), now_s))
    return readings, cpu_now


def refresh_server_stats(cpu_before: tuple | None) -> tuple | None:
    """Take one reading and keep it with the moment it began; returns the CPU sample."""
    read_ms = int(time.time() * 1000)
    readings, cpu_now = collect_server_stats(cpu_before)
    with SERVER_STATS_LOCK:
        SERVER_STATS["read_ms"] = read_ms
        SERVER_STATS["readings"] = readings
    return cpu_now


def server_stats_loop(interval_s: float) -> None:
    cpu_before = None
    try:
        cpu_before = read_cpu_sample()
    except Exception as exc:
        logger.warning("server reading cpu not taken: %s", type(exc).__name__)
    time.sleep(SERVER_CPU_FIRST_WINDOW_S)
    while True:
        try:
            cpu_before = refresh_server_stats(cpu_before)
        except Exception as exc:
            # The loop must outlive any one bad reading; the row shows not available meanwhile.
            logger.warning("server stats reading failed: %s", type(exc).__name__)
        time.sleep(interval_s)


def start_server_stats_thread(interval_s: float = SERVER_STATS_INTERVAL_S) -> threading.Thread:
    thread = threading.Thread(target=server_stats_loop, args=(interval_s,), daemon=True, name="server-stats")
    thread.start()
    return thread


def reset_server_stats() -> None:
    with SERVER_STATS_LOCK:
        SERVER_STATS["read_ms"] = None
        SERVER_STATS["readings"] = None


def wallet_text() -> str:
    try:
        account_status, accounts = api_get("/accounts/")
    except Exception:
        return "Account unavailable. Wallet not connected."
    names = []
    if account_status == 200 and isinstance(accounts, list):
        names = [short(item) for item in accounts if short(item)]
    account_line = ", ".join(names) if names else "No account"
    try:
        wallet_status, wallets = api_get("/accounts/gateway/wallets")
    except Exception:
        return f"{account_line}. Wallet not connected."
    addresses = []
    if wallet_status == 200:
        if isinstance(wallets, list):
            for item in wallets:
                if isinstance(item, str):
                    addresses.append(short(item))
                elif isinstance(item, dict):
                    addresses.append(short(item.get("address") or item.get("wallet")))
        elif isinstance(wallets, dict):
            for key in ("address", "wallet"):
                addresses.append(short(wallets.get(key)))
    addresses = [item for item in addresses if item]
    if wallet_status == 503 or not addresses:
        return f"{account_line}. Wallet not connected."
    return f"{account_line}. {', '.join(unique(addresses))}"


def build_rows() -> tuple[list[dict], str]:
    status, containers = api_get("/docker/active-containers")
    if status != 200 or not isinstance(containers, list):
        raise RuntimeError("The bot list is not available from the API.")
    labels = load_labels()
    account_labels = load_account_labels()
    wallet = wallet_text()
    summaries = load_run_summaries()
    visible = []
    for item in containers:
        if not isinstance(item, dict):
            continue
        name = short(item.get("name"))
        if not name or name in HIDE:
            continue
        visible.append(item)
    visible.sort(key=lambda item: (0, ORDER.index(item["name"])) if item.get("name") in ORDER else (1, item.get("name") or ""))

    def one_row(item: dict) -> dict:
        name = short(item.get("name"))
        phase, style = label_for(name, labels)
        root = instance_root(name)
        note = strategy_note(name)
        # A running bot is listed by what it runs, so an outdated label never hides it.
        now_running = "" if note else running_kind(root)
        if now_running and bot_type(style) != UNLABELED_SLUG:
            style = BOT_TYPE_NAMES[now_running]
        script, legs = active_script(root, bot_type(style))
        is_btc = bot_type(style) == "btc-spot-directional"
        if is_btc:
            legs = traded_venue(legs)
        settings = settings_name(script)
        btc = read_btc_bot(root, script) if is_btc else None
        trading = run_trading(root, name, settings, summaries) or trading_summary(
            root, settings, btc_one_off_files(root, btc["config"]) if btc else None
        )
        row = {
            "bot": name,
            "running": short(item.get("status")) or "unknown",
            "container_state": container_state(name),
            "phase": phase,
            "style": style,
            "legs": [
                {
                    "venue": venue_name(connector) if connector else "",
                    "account": connector,
                    "pair": pair,
                    "label": match_account_label(connector, account_labels),
                }
                for connector, pair in legs
            ],
            "wallet": wallet,
            "script": script,
            "note": note,
            "trading": trading,
        }
        if btc is not None:
            btc["controller_running"] = controller_running(name, settings_stem(settings))
            row["btc"] = btc
        return row

    workers = min(8, max(1, len(visible)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(one_row, visible))
    rows.extend(extra_bot_runs({row["bot"] for row in rows}))
    btc_rows = [row for row in rows if bot_type(row.get("style")) == "btc-spot-directional"]
    if btc_rows:
        try:
            market = load_btc_candles()
        except Exception as exc:  # candles cost only the BTC card's chart and values
            logger.warning("BTC candles unavailable: %s", type(exc).__name__)
            market = {"state": "unavailable"}
        btc_live_price = None
        try:
            btc_live_price = collect_market_prices({"BTC"}).get("BTC")
        except Exception as exc:  # a missing quote falls back to the daily close on the card
            logger.warning("BTC market quote unavailable: %s", type(exc).__name__)
        for row in btc_rows:
            row["btc_market"] = market
            if btc_live_price is not None and btc_live_price > 0:
                row["btc_live_price"] = btc_live_price

    def attach_balances(row: dict) -> dict:
        if not row["wallet"]:
            row["wallet"] = wallet
        if on_standby(row) and bot_type(row.get("style")) == SPOT_XEMM_SLUG:
            row["balances"] = idle_spot_balances(row["bot"])
            return row
        legs = row["legs"]
        row["balances"] = (
            {"state": "on-standby"}
            if on_standby(row)
            else balances_for(
                row["bot"],
                [leg["account"] for leg in legs if leg["account"]],
                [leg["pair"] for leg in legs if leg.get("pair")],
            )
        )
        return row

    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(attach_balances, rows))
    return rows, ""


def build_accounts() -> tuple[list[dict], str]:
    """Connected venue accounts from every bot container's bridge answer.

    The bridge decrypts each connector that has keys, so the Accounts page lists those
    venues (Binance, Hyperliquid, GRVT, and the rest) rather than only strategy legs.
    Each row also carries a USDT valuation from stables at $1, current market quotes for
    every held asset, and the latest bot fill price only as a fallback when no market
    quote exists (so vault holdings like BTC join the card and page totals when priced
    above dust). Containers are read in parallel;
    their balance sweeps share BRIDGE_SLOT up to BRIDGE_CONCURRENCY at a time, and the
    password-free connectors listings run on their own CONNECTOR_SLOT so they never
    queue behind a sweep. Each container still makes one balance call and shares
    BALANCE_CACHE with the Dashboard path.
    """
    status, containers = api_get("/docker/active-containers")
    if status != 200 or not isinstance(containers, list):
        raise RuntimeError("The bot list is not available from the API.")
    names: list[str] = []
    for item in containers:
        if not isinstance(item, dict):
            continue
        name = short(item.get("name"))
        if not name or name in HIDE:
            continue
        names.append(name)

    def one_container(name: str) -> list[dict]:
        try:
            reported = cached_bridge_balances(name)
            fetched_at = (BALANCE_CACHE.get(name) or (None, None))[0]
        except Exception as exc:  # one container's bridge failure never blanks the whole page
            logger.warning("accounts balances unavailable for %s: %s", name, type(exc).__name__)
            reported = None
            fetched_at = None
        try:
            key_files = bridge_connectors(name)
        except Exception as exc:
            logger.warning("accounts connector key files unavailable for %s: %s", name, type(exc).__name__)
            key_files = None
        if reported is None and not key_files:
            return []
        return accounts_from_reported(
            reported or {}, name, fetched_at=fetched_at, key_files=key_files
        )

    collected: list[dict] = []
    threading.Thread(target=refresh_wallet_balances, name="wallet-refresh", daemon=True).start()
    workers = min(8, max(1, len(names)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        running_future = pool.submit(connectors_running_in, names)
        for part in pool.map(one_container, names):
            collected.extend(part)
        running_in = running_future.result()
    rows = merge_account_rows(collected)
    rows = apply_account_labels(rows, load_account_labels())
    # Dropped here, after labels add label-only Vault cards, so the Total Balance, the
    # Connected count and the Dashboard tiles that read these rows leave them out too.
    rows = [
        row for row in rows
        if (row.get("account") or "").split("_", 1)[0] not in HIDDEN_ACCOUNT_VENUES
    ]
    for row in rows:
        row["running_in"] = list(running_in.get(row.get("account") or "", []))
    held: set[str] = set()
    for row in rows:
        for symbol, _amount in row.get("assets") or []:
            held.add(symbol)
    # Market quotes always win; bot fills only stand in where no market quote exists.
    prices, price_sources = account_price_snapshot(held, names)
    for row in rows:
        row["valuation"] = value_account_assets(
            row.get("assets") or [], prices, price_sources
        )
    return rows, ""


def apply_account_labels(rows: list[dict], labels: list[dict]) -> list[dict]:
    """Attach matching labels to key-backed cards and add label-only Vault cards.

    A Vault row with a public address takes its assets from wallet-balances.json.
    The page never calls a chain itself; a background refresh runs walletbal.py.
    Exchange vaults with no address stay empty.
    """
    matched_ids: set[str] = set()
    wallet_balances = load_wallet_balances()
    for row in rows:
        label = match_account_label(row.get("account") or "", labels)
        row["label"] = label
        if label:
            matched_ids.add(label.get("id") or "")
    for label in labels:
        if label.get("purpose") != "vault":
            continue
        if (label.get("id") or "") in matched_ids:
            continue
        connector = label.get("connector") or ""
        if not connector:
            continue
        assets, fetched_unix, unavailable = chain_assets(label, wallet_balances)
        name = str(label.get("name") or "").strip()
        venue = name if connector == "wallet" and name else venue_name(connector)
        has_chain = bool(str(label.get("address") or "").strip() and str(label.get("network") or "").strip())
        rows.append(
            {
                "venue": venue,
                "account": connector,
                "assets": assets,
                "unavailable": unavailable,
                "bots": [],
                "fetched_at": None,
                "fetched_unix": fetched_unix,
                "balance_source": "chain" if has_chain else None,
                "label": label,
                "label_only": True,
            }
        )
    return rows


STYLE_CLASS = {
    "XEMM": "xemm", "Spot XEMM": "xemm", "Perps XEMM": "xemm",
    "Market making": "mm", "Arbitrage": "arb", "Directional": "dir",
}
PHASE_STEP = {"Initial Connector Test": 1, "Live Run Test": 2, "Production Run": 3}
PAGE_STYLE = """
:root {
  --bg: #121417; --card: #1b1e23; --line: #2c3139; --ink: #ece9e2;
  --muted: #9d978d; --soft: #b9b3a8; --ok: #4cc38a; --ok-bg: #173327;
  --wait: #e8ae4a; --wait-bg: #3a2c12; --idle: #6f6a63; --bad: #ec7a90;
  --xemm: #3fb8ae; --mm: #8d9cf2; --arb: #e3a04a; --dir: #ec7a90; --unl: #8f8a82;
  --shadow: 0 1px 2px rgba(0,0,0,.4), 0 8px 24px rgba(0,0,0,.22);
}
* { box-sizing: border-box; }
/* The browser's own hidden rule loses to any display set here, such as the rail's links or a
   phone table row, so the hidden attribute is made to win everywhere. */
[hidden] { display: none !important; }
html { background: var(--bg); }
body {
  margin: 0; font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: var(--ink); background: var(--bg);
}
body.shell { display: flex; min-height: 100vh; align-items: stretch; }
.rail {
  flex: 0 0 76px; display: flex; flex-direction: column; gap: 10px; align-items: center;
  padding: 24px 12px; border-right: 1px solid var(--line);
  background: color-mix(in srgb, var(--card) 82%, var(--bg));
  position: sticky; top: 0; align-self: flex-start; min-height: 100vh;
}
.rail a {
  display: flex; align-items: center; justify-content: center;
  width: 52px; height: 52px; padding: 0; border-radius: 14px; color: var(--soft);
  text-decoration: none; border: 1px solid transparent;
}
.rail a svg {
  width: 26px; height: 26px; fill: none; stroke: currentColor; stroke-width: 1.85;
  stroke-linecap: round; stroke-linejoin: round;
}
.rail a:hover { color: var(--ink); background: color-mix(in srgb, var(--card) 70%, transparent); }
.rail-divider { flex: none; width: 28px; height: 1px; background: var(--line); margin: 2px 0; }
.rail a[aria-current="page"] {
  color: var(--ink); background: var(--card); border-color: var(--line); box-shadow: var(--shadow);
}
.main { flex: 1; min-width: 0; width: 100%; margin: 0 auto; padding: 32px 28px 44px; max-width: 1180px; }
h1 { font: 30px/1.1 Georgia, "Times New Roman", serif; margin: 0 0 8px; }
p { margin: 0; color: var(--soft); font-size: 14px; }
.problem { color: #ec7a90; margin-bottom: 18px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 18px; margin-bottom: 24px; }
.acct-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); gap: 16px; align-items: stretch; }
/* Total Balance takes the first account column; Spot, Perps and Vault blocks below span every column. */
.acct-grid > .total-balance { grid-column: 1; margin-bottom: 6px; }
.acct-group { grid-column: 1 / -1; display: flex; flex-direction: column; gap: 10px; }
.acct-group-title {
  margin: 0; font: 600 12px/1.2 system-ui, sans-serif; letter-spacing: .08em;
  text-transform: uppercase; color: var(--muted);
}
.acct-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(280px, 100%), 1fr)); gap: 16px; align-items: stretch; }
.acct-card {
  display: flex; flex-direction: column; gap: 12px; min-height: 180px;
  padding: 16px 16px 14px; background: var(--card); border: 1px solid var(--line);
  border-radius: 14px; box-shadow: var(--shadow);
}
.acct-card h2 { margin: 0; font: 24px/1.1 Georgia, serif; overflow-wrap: anywhere; }
.acct-head {
  display: flex; align-items: flex-start; justify-content: space-between; gap: 10px;
}
.acct-head h2 { flex: 1 1 auto; min-width: 0; }
.acct-head .tags { flex: 0 0 auto; margin-top: 3px; }
.acct-id { margin-top: 6px; }
.acct-id code { font: 12px/1.4 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--muted); }
.chips { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 5px; }
.chip {
  display: inline-flex; align-items: center; padding: 2px 9px; border-radius: 999px;
  border: 1px solid var(--line); background: var(--bg); color: var(--ink);
  font: 600 11.5px/1.35 system-ui, sans-serif; white-space: nowrap;
}
.chip-market {
  background: color-mix(in srgb, var(--xemm) 16%, var(--card));
  border-color: color-mix(in srgb, var(--xemm) 55%, var(--line));
}
/* Test is practice money and prod is real money, so the two never share a color. */
.chip-fund-test {
  background: color-mix(in srgb, var(--mm) 16%, var(--card));
  border-color: color-mix(in srgb, var(--mm) 55%, var(--line));
}
.chip-fund-prod {
  background: color-mix(in srgb, var(--wait) 18%, var(--card));
  border-color: color-mix(in srgb, var(--wait) 60%, var(--line));
}
.identity { margin-top: 4px; font-size: 12.5px; color: var(--soft); overflow-wrap: anywhere; }
.identity .addr { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; }
.acct { margin-top: 7px; color: var(--muted); font-size: 13px; }
.total-balance {
  margin: 0; padding: 16px 20px 18px; background: var(--card);
  border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow);
}
.total-balance .tb-label {
  margin: 0; font: 600 12px/1.2 system-ui, sans-serif; letter-spacing: .08em;
  text-transform: uppercase; color: var(--muted);
}
.total-balance .tb-value {
  margin: 6px 0 0; font: 600 34px/1.1 system-ui, sans-serif; font-variant-numeric: tabular-nums;
  color: var(--ink); letter-spacing: -0.02em;
}
.total-balance .tb-note { margin: 8px 0 0; font-size: 12.5px; color: var(--muted); }
.acct-total {
  margin: 0; font: 600 28px/1.1 system-ui, sans-serif; font-variant-numeric: tabular-nums;
  color: var(--ink); letter-spacing: -0.02em;
}
.acct-total span { display: block; margin-top: 4px; font: 600 11px/1.2 system-ui, sans-serif;
  letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.pie-wrap { display: flex; flex-wrap: wrap; align-items: center; gap: 14px 18px; margin-top: 4px; }
.pie { flex: 0 0 auto; display: block; }
.pie-legend {
  list-style: none; margin: 0; padding: 0; display: grid; gap: 7px; min-width: min(180px, 100%);
}
.pie-legend li {
  display: grid; grid-template-columns: 12px minmax(0, 1fr) auto auto; gap: 8px; align-items: center;
  font-size: 13px; color: var(--ink);
}
.pie-legend .swatch {
  width: 12px; height: 12px; border-radius: 3px; display: inline-block;
}
.pie-legend .leg-sym { font-weight: 650; overflow-wrap: anywhere; }
.pie-legend .leg-amt, .pie-legend .leg-usd {
  font: 600 12.5px/1.3 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--soft);
  font-variant-numeric: tabular-nums; white-space: nowrap;
}
.pie-legend .leg-usd { color: var(--ink); }
.pie-empty { margin: 0; font-size: 13px; color: var(--muted); }
.stats { display: flex; flex-wrap: wrap; gap: 10px; margin: 0; }
.stats div { background: var(--card); border: 1px solid var(--line); border-radius: 12px; padding: 9px 16px 10px; min-width: 96px; box-shadow: var(--shadow); }
.stats dt { font: 11px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.stats dd { margin: 3px 0 0; font: 600 30px/1.1 system-ui, sans-serif; font-variant-numeric: tabular-nums; }
.stats .s-ok dd { color: var(--ok); }
.stats .s-idle dd { color: var(--muted); }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr)); gap: 16px; align-items: stretch; }
.card {
  --acc: var(--unl); position: relative; display: flex; flex-direction: column; gap: 14px;
  min-height: 430px; padding: 16px 16px 14px; background: var(--card);
  border: 1px solid var(--line); border-top: 5px solid var(--acc); border-radius: 14px;
  box-shadow: var(--shadow); transition: transform .15s ease;
}
@media (hover: hover) and (pointer: fine) { .card:hover { transform: translateY(-2px); } }
.card[data-style="xemm"] { --acc: var(--xemm); }
.card[data-style="mm"] { --acc: var(--mm); }
.card[data-style="arb"] { --acc: var(--arb); }
.card[data-style="dir"] { --acc: var(--dir); }
.top { display: flex; flex-direction: column; gap: 9px; }
.card h2 { margin: 0; font: 26px/1.1 Georgia, serif; overflow-wrap: anywhere; }
.tags { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.pill, .ctr-state { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.pill::before, .ctr-state::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.pill.ok, .ctr-state.ok { color: var(--ok); background: var(--ok-bg); }
.pill.wait, .ctr-state.wait { color: var(--wait); background: var(--wait-bg); }
.pill.other, .ctr-state.other { color: var(--muted); background: var(--line); }
.card h2.unl-title { color: var(--muted); font-style: italic; }
h3 { margin: 0 0 7px; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.track { position: relative; display: grid; grid-template-columns: repeat(3, 1fr); margin: 0; padding: 0; list-style: none; }
.track::before { content: ""; position: absolute; left: 16.6%; right: 16.6%; top: 6px; height: 2px; background: var(--line); }
.track li { position: relative; padding-top: 20px; text-align: center; font-size: 11.5px; line-height: 1.2; color: var(--muted); }
.track li::before { content: ""; position: absolute; top: 0; left: 50%; margin-left: -7px; width: 14px; height: 14px; border: 2px solid var(--line); border-radius: 50%; background: var(--card); }
.track[data-at="1"] li:nth-child(-n+1)::before, .track[data-at="2"] li:nth-child(-n+2)::before, .track[data-at="3"] li::before { background: var(--acc); border-color: var(--acc); }
.track[data-at="1"] li:nth-child(1), .track[data-at="2"] li:nth-child(2), .track[data-at="3"] li:nth-child(3) { color: var(--ink); font-weight: 700; }
.track::after { content: ""; position: absolute; left: 16.6%; top: 6px; width: 0; height: 2px; background: var(--acc); }
.track[data-at="2"]::after { width: 33.4%; }
.track[data-at="3"]::after { width: 66.8%; }
.track[data-at="0"]::before { height: 0; background: none; border-top: 2px dashed var(--line); }
.track[data-at="0"] li::before { border-style: dashed; }
/* Two rows of two: a card can be 300px wide, and four in a row cut the figures off. */
.trade-nums { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; margin: 0; }
.trade-nums div { background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 7px 9px 8px; min-width: 0; }
.trade-nums dt { font: 600 10.5px/1.2 system-ui, sans-serif; letter-spacing: .05em; text-transform: uppercase; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trade-nums dd { margin: 3px 0 0; font: 600 17px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); overflow-wrap: anywhere; }
.trade-nums div:last-child dd { font-size: 15px; line-height: 1.25; min-height: 1.25em; }
.trade-nums dd.pos { color: var(--ok); }
.trade-nums dd.neg { color: var(--bad); }
.trade-nums dd.none { color: var(--muted); }
.trade-nums dd.unread { font-size: 13px; line-height: 22px; }
.trade-asof { margin-top: 7px; font-size: 12px; color: var(--muted); }
.trade-unavailable { border: 1px dashed var(--line); border-radius: 10px; padding: 9px 10px; }
.run-label { margin: 0 0 8px; font-size: 13.5px; color: var(--soft); }
.run-label b { color: var(--ink); font-weight: 650; }
.run-label.run-live b { color: var(--wait); }
.run-label.run-unset { color: var(--muted); font-style: italic; }
.all-runs { margin-top: 8px; overflow-x: auto; -webkit-overflow-scrolling: touch; }
.all-runs summary {
  cursor: pointer; width: max-content; font-size: 12.5px; font-weight: 600; color: var(--acc);
  text-decoration: underline; text-underline-offset: 3px;
}
.all-runs table { width: 100%; min-width: max-content; margin-top: 6px; border-collapse: collapse; font-size: 12px; font-variant-numeric: tabular-nums; }
.all-runs th, .all-runs td { padding: 5px 0 5px 6px; text-align: right; border-top: 1px solid var(--line); white-space: nowrap; color: var(--ink); }
.all-runs th:first-child { padding-left: 0; text-align: left; }
.all-runs thead th { border-top: none; font: 600 10.5px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.all-runs tbody th { font-weight: 650; }
.all-runs small { display: block; font-size: 11px; font-weight: 500; color: var(--muted); }
/* Duration also rides the run label, but only where its column is folded away below. */
.all-runs .dur-note { display: none; }
.all-runs td.pos { color: var(--ok); }
.all-runs td.neg { color: var(--bad); }
.all-runs td.unread { color: var(--muted); }
.bal-nums { display: grid; gap: 8px; margin: 0; }
.bal-row { background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 7px 9px 8px; }
.bal-row dt { font: 600 10.5px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.bal-row dd { margin: 3px 0 0; font: 600 14px/1.35 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--ink); overflow-wrap: anywhere; }
.bal-row dd.bal-none { font: 500 12.5px/1.4 system-ui, sans-serif; color: var(--muted); }
.bal-asof { margin-top: 7px; font-size: 12px; color: var(--muted); }
.acct-fresh { margin: -5px 0 0; }
.bal-unavailable { border: 1px dashed var(--line); border-radius: 10px; padding: 9px 10px; }
.unl { margin-top: 7px; text-align: center; font-size: 12px; color: var(--muted); }
.markets table { width: 100%; border-collapse: separate; border-spacing: 0 8px; margin: -8px 0; }
.markets th { padding: 8px 11px 0 0; text-align: left; vertical-align: bottom; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.markets th + th { padding-left: 12px; }
.markets td { --edge: color-mix(in srgb, var(--acc) 35%, var(--line)); padding: 8px 11px; vertical-align: middle; background: color-mix(in srgb, var(--acc) 7%, var(--card)); border-top: 1px solid var(--edge); border-bottom: 1px solid var(--edge); }
.markets td:first-child { border-left: 1px solid var(--edge); border-radius: 10px 0 0 10px; overflow-wrap: anywhere; }
.markets td:last-child { width: 1%; padding-left: 12px; border-right: 1px solid var(--edge); border-radius: 0 10px 10px 0; white-space: nowrap; }
.markets b { display: block; font-size: 15.5px; font-weight: 650; color: var(--ink); }
.markets code, .foot code { display: block; font: 11.5px/1.45 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--soft); overflow-wrap: anywhere; }
/* Tighter than Accounts so market, main/sub, fund type and network fit one line beside the pair. */
.markets .chips { margin-top: 4px; gap: 4px; }
.markets .chip { padding: 2px 7px; }
.markets .identity { margin-top: 3px; }
.pair { display: inline-block; padding: 4px 9px; border: 1px solid var(--line); border-radius: 999px; background: var(--bg); color: var(--ink); font: 600 13px/1 ui-monospace, "Cascadia Mono", Consolas, monospace; }
.foot { display: flex; flex-direction: column; gap: 12px; margin-top: auto; padding-top: 12px; border-top: 1px solid var(--line); }
.foot .ctr code { font-size: 13.5px; font-weight: 600; color: var(--ink); }
.type-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 22px; }
.type-tabs a {
  padding: 6px 14px; border: 1px solid var(--line); border-radius: 999px;
  color: var(--soft); text-decoration: none; font-size: 13px; font-weight: 600;
}
.type-tabs a:hover { color: var(--ink); border-color: var(--muted); }
.type-tabs a[aria-current="page"] {
  color: var(--ink); background: var(--card); border-color: var(--xemm); box-shadow: var(--shadow);
}
.dash-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr)); gap: 16px; margin: 22px 0 24px; }
.dash-tile {
  padding: 16px 20px 18px; background: var(--card); border: 1px solid var(--line);
  border-radius: 14px; box-shadow: var(--shadow);
}
.dash-tile .tb-label {
  margin: 0; font: 600 12px/1.2 system-ui, sans-serif; letter-spacing: .08em;
  text-transform: uppercase; color: var(--muted);
}
.dash-tile .tb-value {
  margin: 6px 0 0; font: 600 32px/1.1 system-ui, sans-serif; font-variant-numeric: tabular-nums;
  color: var(--ink); letter-spacing: -0.02em;
}
.dash-tile .tb-value.pos { color: var(--ok); }
.dash-tile .tb-value.neg { color: var(--bad); }
.meter { height: 6px; margin-top: 10px; background: var(--line); border-radius: 3px; overflow: hidden; }
.meter i { display: block; height: 100%; background: var(--ok); }
.meter.over i { background: var(--bad); }
.dash-tile .tb-split { margin: 8px 0 0; font-size: 12.5px; color: var(--soft); }
.pnl-heading {
  margin: 0 0 10px; font: 600 12px/1.2 system-ui, sans-serif; letter-spacing: .08em;
  text-transform: uppercase; color: var(--muted);
}
.pnl-value { font: 600 17px/1.15 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.pnl-value.pos { color: var(--ok); }
.pnl-value.neg { color: var(--bad); }
.pnl-value.none { color: var(--muted); }
.pnl-note { font-size: 12px; color: var(--muted); }
.unlabeled-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  margin-top: 18px; padding: 12px 16px; border: 1px dashed var(--line);
  border-radius: 12px; color: var(--soft); text-decoration: none; font-size: 13.5px;
}
/* Filled squared buttons with an arrow, so they never read as the outlined pill tabs above them. */
.page-chips { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 16px; }
.page-chip {
  display: inline-flex; align-items: center; gap: 8px; padding: 9px 14px 9px 16px;
  border: 1px solid color-mix(in srgb, var(--xemm) 55%, var(--line)); border-radius: 10px;
  background: color-mix(in srgb, var(--xemm) 14%, var(--card)); box-shadow: var(--shadow);
  color: var(--ink); text-decoration: none; font-size: 14px; font-weight: 650;
}
.page-chip span { color: var(--xemm); }
.page-chip:hover { background: color-mix(in srgb, var(--xemm) 26%, var(--card)); border-color: var(--xemm); }
.page-chip:focus-visible { outline: 2px solid var(--xemm); outline-offset: 2px; }
.page-chips + .dash-cards { margin-top: 0; }
.unlabeled-strip:hover { color: var(--ink); border-color: var(--muted); }
.unlabeled-strip .open { white-space: nowrap; color: var(--muted); }
.type-summary { margin-top: 4px; font-size: 14px; color: var(--soft); }
.type-skip { margin-top: 4px; font-size: 12.5px; color: var(--muted); }
.empty-type {
  margin-top: 8px; padding: 16px 18px; border: 1px dashed var(--line);
  border-radius: 12px; color: var(--soft); font-size: 14px; overflow-wrap: anywhere;
}
.standby { margin-top: 16px; padding: 18px 20px 20px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
.sb-head { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }
.sb-head h2 { margin: 0; font: 20px/1.15 Georgia, serif; }
.count { display: inline-flex; align-items: center; justify-content: center; min-width: 28px; height: 24px; padding: 0 8px; border-radius: 999px; background: var(--line); color: var(--ink); font: 600 13px/1 system-ui, sans-serif; }
.standby p { margin-bottom: 14px; }
.standby ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px 18px; margin: 0; padding: 0; list-style: none; }
.standby li { padding: 6px 0; border-bottom: 1px dashed var(--line); color: var(--ink); font-size: 14px; overflow-wrap: anywhere; }
@media (max-width: 720px) {
  body.shell { flex-direction: column; }
  .rail {
    flex: none; flex-direction: row; flex-wrap: nowrap; gap: 10px; align-items: center;
    width: 100%; min-height: 0; position: sticky; top: 0; z-index: 2;
    padding: 10px 12px; border-right: none; border-bottom: 1px solid var(--line);
    overflow-x: auto; -webkit-overflow-scrolling: touch;
  }
  .rail a { flex: 0 0 auto; }
  .rail-divider { width: 1px; height: 28px; margin: 0 2px; }
  .main { padding: 20px 16px 32px; max-width: none; }
  .total-balance { max-width: none; }
}
@media (max-width: 520px) {
  h1 { font-size: 25px; }
  .head { margin-bottom: 18px; }
  .stats div { min-width: 84px; padding: 8px 12px 9px; }
  .stats dd { font-size: 25px; }
  .total-balance .tb-value { font-size: 30px; }
  .lo-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .lo-tiles .dash-tile { padding: 12px 14px 14px; }
  .lo-tiles .tb-label { font-size: 11px; letter-spacing: .04em; }
  .lo-tiles .tb-value { font-size: 24px; }
  .acct-total { font-size: 24px; }
  .card, .acct-card { min-height: 0; }
  .standby { padding: 16px; }
  .all-runs table { min-width: max-content; width: 100%; font-size: 11.5px; }
  .all-runs th, .all-runs td { padding: 5px 0 5px 6px; }
  .all-runs small { font-size: 10.5px; }
  /* Duration stays under the run label; its column needs more width than a phone card. */
  .all-runs th:nth-child(6), .all-runs td:nth-child(6) { display: none; }
  .all-runs .dur-note { display: inline; }
}

/* BTC Spot Directional card: one full-width card with a daily chart and state tiles. */
.btc-grid { display: grid; grid-template-columns: 1fr; gap: 16px; }
.card[data-style="btc"] { --acc: #f7931a; min-height: 0; gap: 16px; padding: 18px 20px 16px; }
.btc-halt { display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-radius: 10px; background: color-mix(in srgb, var(--bad) 16%, var(--card)); border: 1px solid color-mix(in srgb, var(--bad) 55%, var(--line)); color: var(--bad); font-size: 13px; }
.btc-halt b { font: 700 11.5px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; }
.btc-stopped { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; padding: 8px 12px; border-radius: 10px; background: color-mix(in srgb, var(--wait) 12%, var(--card)); border: 1px solid color-mix(in srgb, var(--wait) 45%, var(--line)); color: var(--soft); font-size: 13px; }
.btc-stopped b { font: 700 11.5px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--wait); }
.btc-head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 14px 24px; }
.btc-id { display: flex; flex-direction: column; gap: 8px; min-width: 0; }
.chip-real { color: var(--wait); background: var(--wait-bg); border-color: color-mix(in srgb, var(--wait) 45%, var(--line)); }
.chip-dry { color: var(--soft); background: var(--bg); }
.btc-venue { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 10px; font-size: 14px; }
.btc-venue b { font-size: 15px; font-weight: 650; }
.btc-venue .chips { margin-top: 0; gap: 4px; }
.btc-venue .chip { padding: 2px 7px; }
.btc-venue .pair { padding: 3px 8px; font-size: 12px; }
.acct-name { color: var(--soft); font-size: 13px; }
.btc-price { display: flex; flex-direction: column; align-items: flex-end; gap: 3px; text-align: right; }
.btc-now-label { font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.btc-now-price { font: 650 34px/1.05 system-ui, sans-serif; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; color: var(--ink); }
.btc-now-price.none { color: var(--muted); }
.btc-now-change { font-size: 13px; font-weight: 600; }
.btc-now-change.neg, .t-mid.neg { color: var(--bad); }
.btc-now-change.pos, .t-mid.pos { color: var(--ok); }
.btc-now-change.zero, .t-mid.zero { color: var(--muted); }
.btc-main { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px; align-items: stretch; }
.btc-chart-panel, .btc-card .tile, .btc-card .st { background: var(--bg); border: 1px solid var(--line); border-radius: 12px; }
.btc-chart-panel { padding: 12px 12px 10px; min-width: 0; }
.chart-top { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.chart-top h3 { margin: 0; }
.range { display: inline-flex; gap: 2px; padding: 2px; border: 1px solid var(--line); border-radius: 999px; background: var(--card); }
.range button { border: 0; background: none; color: var(--soft); font: 600 12px/1 system-ui, sans-serif; padding: 5px 10px; border-radius: 999px; cursor: pointer; }
.range button[aria-pressed="true"] { background: color-mix(in srgb, var(--acc) 22%, var(--card)); color: var(--ink); }
.btc-chart-empty { margin-top: 8px; padding: 64px 12px; text-align: center; border: 1px dashed var(--line); border-radius: 10px; color: var(--soft); font-size: 14px; }
.readout { margin: 6px 0 2px; font: 12px/1.3 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--muted); }
.readout b { color: var(--ink); font-weight: 600; }
.readout .ro-d { color: var(--soft); margin-right: 6px; }
.btc-range-panel[hidden] { display: none !important; }
.btc-chart { display: block; }
.btc-chart-narrow { display: none; }
.btc-chart .grid-l { stroke: var(--line); stroke-width: 1; }
.btc-chart .grid-v { stroke: var(--line); stroke-width: 1; stroke-dasharray: 2 4; }
.btc-chart .ax { fill: var(--muted); font: 11px ui-monospace, "Cascadia Mono", Consolas, monospace; }
.btc-chart .wick { stroke-width: 1; }
.btc-chart .wick.up { stroke: var(--ok); }
.btc-chart .wick.dn { stroke: var(--bad); }
.btc-chart .body.up { fill: var(--ok); }
.btc-chart .body.dn { fill: var(--bad); }
.btc-chart .sell-band { fill: color-mix(in srgb, var(--bad) 22%, transparent); stroke: color-mix(in srgb, var(--bad) 70%, transparent); stroke-dasharray: 4 3; }
.btc-chart .buyback { stroke: var(--ok); stroke-width: 1.4; stroke-dasharray: 6 4; }
.btc-chart .open-buy { stroke-width: 1.1; stroke-dasharray: 2 3; }
.btc-chart .whole { stroke: var(--soft); stroke-width: 1; stroke-dasharray: 1 4; }
.btc-chart .now-l { stroke: var(--acc); stroke-width: 1; stroke-dasharray: 2 3; opacity: .8; }
.btc-chart .now-tag { fill: var(--acc); }
.btc-chart .now-t { fill: #1b1308; font: 700 11px ui-monospace, "Cascadia Mono", Consolas, monospace; }
.btc-chart .lvl { font: 600 11px system-ui, sans-serif; paint-order: stroke; stroke: var(--bg); stroke-width: 3px; }
.btc-chart .sell-t { fill: var(--bad); }
.btc-chart .buy-t { fill: var(--ok); }
.btc-chart .mark { stroke: var(--bg); stroke-width: 1; }
.btc-chart .mark-sell { fill: var(--bad); }
.btc-chart .mark-buy { fill: var(--ok); }
.chart-legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin-top: 6px; font-size: 11.5px; color: var(--muted); }
.chart-legend i { display: inline-block; width: 16px; height: 8px; margin-right: 6px; vertical-align: 1px; font-style: normal; }
.chart-legend .k-sell { background: color-mix(in srgb, var(--bad) 30%, transparent); border: 1px dashed var(--bad); }
.chart-legend .k-buy { height: 0; border-top: 2px dashed var(--ok); }
.chart-legend .k-whole { height: 0; border-top: 2px dotted var(--soft); }
.chart-legend .k-mark { width: auto; height: auto; color: var(--soft); font-size: 9px; letter-spacing: 1px; }
.btc-side { display: grid; grid-template-columns: 1fr; gap: 10px; align-content: start; }
.btc-card .tile { padding: 11px 14px 12px; }
.btc-card .tile h3 { margin-bottom: 4px; }
.t-big { margin: 0; font: 650 32px/1.1 system-ui, sans-serif; font-variant-numeric: tabular-nums; letter-spacing: -0.02em; color: var(--ink); }
.t-mid { margin: 0; font: 650 20px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.t-mid.zero { color: var(--soft); }
.t-mid .pct { display: inline-block; margin-left: 6px; padding: 1px 8px; border-radius: 999px; font-size: 13px; background: var(--line); vertical-align: 2px; }
.t-sub { margin: 4px 0 0; font-size: 12px; color: var(--muted); }
.tile-start { border-color: color-mix(in srgb, var(--acc) 45%, var(--line)); background: color-mix(in srgb, var(--acc) 6%, var(--bg)); }
.tile-pnl { padding: 9px 14px 10px; }
.bal2 { display: grid; gap: 6px; margin: 2px 0 0; }
.bal2 div { display: grid; grid-template-columns: 70px 1fr auto; align-items: baseline; gap: 8px; }
.bal2 dt { font-weight: 650; font-size: 13.5px; color: var(--ink); }
.bal2 dd { margin: 0; font: 600 14px/1.3 ui-monospace, "Cascadia Mono", Consolas, monospace; font-variant-numeric: tabular-nums; }
.bal2 dd.qty { color: var(--soft); }
.bal2 dd.val { color: var(--ink); text-align: right; }
.dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 7px; }
.dot.btc, .a-btc { background: #f7931a; }
.dot.usdt, .a-usdt { background: #3fb8ae; }
.alloc { display: flex; height: 8px; margin-top: 10px; border-radius: 999px; overflow: hidden; background: var(--line); }
.alloc-t { display: flex; justify-content: space-between; margin-top: 4px; font-size: 11.5px; color: var(--muted); }
.t-total { display: flex; justify-content: space-between; align-items: baseline; margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--line); font-size: 13px; color: var(--soft); }
.t-total b { font: 650 16px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.btc-status { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
.btc-card .st { padding: 10px 12px 11px; }
.btc-card .st h3 { margin-bottom: 5px; }
.st-v { margin: 0; font: 600 14.5px/1.3 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.st-s { margin: 3px 0 0; font-size: 11.5px; color: var(--muted); }
.meter { height: 5px; margin-top: 7px; border-radius: 999px; background: var(--line); overflow: hidden; }
.meter span { display: block; height: 100%; background: var(--wait); }
.modes { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: -4px; }
.modes .m-lbl { font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); margin-right: 4px; }
.mode { padding: 2px 9px; border-radius: 999px; font: 600 11.5px/1.35 system-ui, sans-serif; border: 1px solid var(--line); }
.mode.on { color: var(--ink); background: color-mix(in srgb, var(--acc) 14%, var(--card)); border-color: color-mix(in srgb, var(--acc) 45%, var(--line)); }
.mode.off { color: var(--muted); background: transparent; border-style: dashed; }
.btc-tx { padding: 12px 14px 6px; background: var(--bg); border: 1px solid var(--line); border-radius: 12px; }
.tx-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 16px; margin-bottom: 6px; }
.tx-top h3 { margin: 0; }
.tx-note { margin: 0; font-size: 11.5px; color: var(--muted); }
.tx-help { padding: 8px 0 6px; border-top: 1px solid var(--line); }
.btc-tx .tx-value { font-weight: 650; }
.tx-empty { margin: 0 0 8px; font-size: 14px; color: var(--soft); }
.btc-tx table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.btc-tx th, .btc-tx td { padding: 8px 0 8px 12px; text-align: left; border-top: 1px solid var(--line); color: var(--ink); }
.btc-tx th:first-child, .btc-tx td:first-child { padding-left: 0; }
.btc-tx thead th { border-top: none; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.btc-tx .num { text-align: right; white-space: nowrap; }
.tx-time span { white-space: nowrap; }
.tx-side { font-weight: 650; }
.tx-side.buy { color: var(--ok); }
.tx-side.sell { color: var(--bad); }
.btc-foot { flex-direction: row; gap: 48px; }
@media (max-width: 900px) {
  .btc-main { grid-template-columns: 1fr; }
  .btc-side { grid-template-columns: 1fr 1fr; }
  .btc-side .tile-bal { grid-column: 1 / -1; }
  .btc-status { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .btc-chart-wide { display: none; }
  .btc-chart-narrow { display: block; }
  .btc-chart-narrow .ax { font-size: 10px; }
  .btc-chart-narrow .lvl { font-size: 10px; }
  .btc-chart-narrow .now-t { font-size: 10px; }
}
@media (max-width: 520px) {
  .btc-price { align-items: flex-start; text-align: left; }
  .btc-now-price { font-size: 28px; }
  .t-big { font-size: 26px; }
  .btc-foot { flex-direction: column; gap: 12px; }
  .btc-tx { padding: 12px 6px 6px; overflow-x: auto; contain: inline-size; }
  .btc-tx table { font-size: 10.5px; }
  .btc-tx th, .btc-tx td { padding-left: 2px; }
  .btc-tx thead th { font-size: 10px; letter-spacing: 0; }
  .btc-tx .tx-fee { display: none; }
  .btc-tx thead .num { white-space: normal; }
}
"""


def on_standby(row: dict) -> bool:
    """A running bot is on standby when its own settings gave no script and no venue or pair.

    Phase, style, the running text and the wallet line are shared or labeled
    elsewhere, so they never decide it.
    """
    return not (row.get("script") or "").strip() and not row.get("legs")


def script_parts(value: str) -> tuple[str, str]:
    """Split the stored "script.py (settings.yml)" into its two file names."""
    text = (value or "").strip()
    if text.endswith(")") and " (" in text:
        head, _, tail = text.partition(" (")
        return head, tail[:-1]
    return text, ""


def status_pill(row: dict) -> tuple[str, str]:
    note = (row.get("note") or "").strip()
    running = (row.get("running") or "").strip()
    if note == "bot program not started":
        return "wait", "Bot has stopped"
    if note:
        return "other", note
    if not running or running.lower() in {"running", "up", "started", "healthy"}:
        return "ok", "Bot running"
    return "other", running


def container_badge(row: dict) -> str:
    """The container's state beside the bot's pill, so an idle container never reads as a stopped one."""
    state = row.get("container_state")
    if not isinstance(state, dict):
        return ""  # a row that is not a container on this server
    status = state.get("status") or "unknown"
    if status == "unknown":
        tone, text = "other", "Container state unknown"
    else:
        tone, text = ("ok" if status == "running" else "wait"), f"Container {status}"
        if status == "running" and state.get("since_ms"):
            text += f" since {manila_time(state['since_ms'])}"
    return f'<span class="ctr-state {tone}">{html.escape(text)}</span>'


def card_title(style: str) -> tuple[str, str]:
    """A card with no style label says so instead of falling back to the container
    name, which every card already shows in its footer, so the title never means two things."""
    if not style or style == "Unlabeled":
        return "unl-title", "Trade style not labeled"
    return "", style


def btc_usd(value: Decimal, signed: bool = False) -> str:
    """Dollar amount on the BTC card, with two places and a true minus sign."""
    value = Decimal(str(value))
    if value < 0:
        return "\u2212$" + f"{abs(value):,.2f}"
    if signed and value > 0:
        return "+$" + f"{value:,.2f}"
    return "$" + f"{value:,.2f}"


def btc_signed_pct(value: Decimal | None) -> str:
    if value is None:
        return "\u2014"
    if abs(value) < Decimal("0.005"):
        return "0.00%"
    sign = "+" if value > 0 else "\u2212"
    return f"{sign}{abs(value):,.2f}%"


def btc_qty(symbol: str, amount: Decimal) -> str:
    places = 5 if symbol.upper() == "BTC" else 2
    rounded = Decimal(str(amount)).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(rounded, "f")


def btc_percent_label(fraction: float | None) -> str:
    if fraction is None:
        return "\u2014"
    text = f"{fraction * 100:.2f}".rstrip("0").rstrip(".")
    return f"{text}%"


def btc_round_info(config: dict | None, price: Decimal | None, state: dict | None) -> dict | None:
    """Mirror the controller's next whole-number level and its round-mode levels."""
    if not config or price is None or price <= 0:
        return None
    step = config.get("round_step") or 0.0
    if step <= 0:
        return None
    level = int((float(price) // step + 1) * step)
    sells = [level - below for below in (config.get("round_sell_below") or [])]
    buys = config.get("round_buy_below") or []
    buy_back = level - buys[0] if buys else None
    stop_pct = config.get("round_stop_pct") or 0.0
    out_above = level * (1 + stop_pct)
    off = False
    if state:
        round_off = state.get("round_off") or {}
        off = str(level) in {str(key) for key in round_off}
    return {
        "level": level,
        "sells": sells,
        "buy_back": buy_back,
        "out_above": out_above,
        "off": off,
        "enabled": bool(config.get("round_enabled")),
    }


def btc_chart_svg(
    candles: list[dict],
    config: dict | None,
    state: dict | None,
    price: Decimal | None,
    compact: bool,
    range_label: str,
    orders: list[dict] | None = None,
    controller_stopped: bool = False,
) -> str:
    """One daily candle chart; compact draws the phone version with fewer labels.

    `orders` are the resting orders the bot's files show. A stopped controller places no
    orders, so its settings' round levels and its saved lots are left off and only `orders` are drawn.
    """
    if not candles:
        return ""
    if compact:
        width, height = 360.0, 232.0
        pad_left, pad_right, pad_top, pad_bottom = 6.0, 52.0, 10.0, 24.0
        max_ticks = 3
    else:
        width, height = 744.0, 318.0
        pad_left, pad_right, pad_top, pad_bottom = 8.0, 66.0, 14.0, 26.0
        max_ticks = 4
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    count = len(candles)
    slot = plot_w / max(1, count)
    first_center = pad_left + (slot / 2 if count > 1 else plot_w / 2)
    last_center = pad_left + plot_w - (slot / 2 if count > 1 else plot_w / 2)
    t0 = candles[0]["ts"]
    t1 = candles[-1]["ts"]

    def x_for_time(moment: int) -> float:
        if count <= 1 or t1 <= t0:
            return pad_left + plot_w / 2
        ratio = (moment - t0) / (t1 - t0)
        return first_center + ratio * (last_center - first_center)

    round_info = None if controller_stopped else btc_round_info(config, price, state)
    resting = [order for order in orders or [] if order.get("side") in {"BUY", "SELL"}]
    order_sells = sorted({float(order["price"]) for order in resting if order["side"] == "SELL"})
    order_buys = sorted({float(order["price"]) for order in resting if order["side"] == "BUY"})
    order_amounts: dict[tuple[str, float], Decimal] = {}
    for order in resting:
        key = (order["side"], float(order["price"]))
        order_amounts[key] = order_amounts.get(key, Decimal(0)) + Decimal(str(order["amount"]))

    def order_title(side: str, level: float) -> str:
        amount = order_amounts.get((side, level))
        text = f"Resting {'sell' if side == 'SELL' else 'buy'} order at {level:,.2f}"
        return text if amount is None else f"{text} · {amount:.8f} BTC left"
    overlay_prices = [c["high"] for c in candles] + [c["low"] for c in candles]
    overlay_prices.extend(order_sells + order_buys)
    if round_info and round_info["enabled"]:
        overlay_prices.extend(round_info["sells"])
        if round_info["buy_back"] is not None:
            overlay_prices.append(round_info["buy_back"])
        overlay_prices.append(round_info["level"])
    lots = [] if controller_stopped else (state or {}).get("lots") or []
    open_buy_prices: list[float] = []
    for lot in lots:
        try:
            buy_px = float(lot.get("buy_px"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(buy_px) and buy_px > 0 and buy_px not in open_buy_prices:
            open_buy_prices.append(buy_px)
            overlay_prices.append(buy_px)
    for buy_px in order_buys:
        if buy_px not in open_buy_prices:
            open_buy_prices.append(buy_px)
    trades = (state or {}).get("trades") or []
    visible_trades: list[tuple[dict, int | None, float | None, int | None, float | None]] = []
    for trade in trades:
        sold_ts = btc_timestamp_ms(trade.get("sold_ts"))
        back_ts = btc_timestamp_ms(trade.get("back_ts"))
        try:
            sell_px = float(trade.get("sell_px"))
            if not (math.isfinite(sell_px) and sell_px > 0):
                sell_px = None
        except (TypeError, ValueError):
            sell_px = None
        try:
            buy_px = float(trade.get("buy_px"))
            if not (math.isfinite(buy_px) and buy_px > 0):
                buy_px = None
        except (TypeError, ValueError):
            buy_px = None
        in_range = any(
            moment is not None and t0 <= moment <= t1 + 86_400_000
            for moment in (sold_ts, back_ts)
        )
        if not in_range:
            continue
        visible_trades.append((trade, sold_ts, sell_px, back_ts, buy_px))
        if sold_ts is not None and sell_px is not None:
            overlay_prices.append(sell_px)
        if back_ts is not None and buy_px is not None:
            overlay_prices.append(buy_px)

    low = min(overlay_prices)
    high = max(overlay_prices)
    span = high - low or max(high * 0.1, 1.0)
    low -= span * 0.06
    high += span * 0.06

    def y_for(value: float) -> float:
        return pad_top + (high - value) / (high - low) * plot_h

    chart_class = "btc-chart-narrow" if compact else "btc-chart-wide"
    out = [
        f'<svg class="btc-chart {chart_class}" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="100%" role="img" aria-label="BTC-USDT daily candles, {range_label}">'
    ]
    grid_parts: list[str] = []
    grid_value = int(math.floor(low / 10_000) + 1) * 10_000
    while grid_value < high:
        gy = y_for(grid_value)
        grid_parts.append(
            f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{gy:.1f}" y2="{gy:.1f}" class="grid-l"/>'
            f'<text x="{width - 3:.1f}" y="{gy + 4:.1f}" class="ax" text-anchor="end">{grid_value // 1000}k</text>'
        )
        grid_value += 10_000
    if not grid_parts:
        for grid_value in (low, high):
            gy = y_for(grid_value)
            grid_parts.append(
                f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{gy:.1f}" y2="{gy:.1f}" class="grid-l"/>'
                f'<text x="{width - 3:.1f}" y="{gy + 4:.1f}" class="ax" text-anchor="end">{grid_value / 1000:.1f}k</text>'
            )
    out.extend(grid_parts)

    tick_indices = [0] if count <= 1 else sorted(
        {round(k * (count - 1) / (max_ticks - 1)) for k in range(max_ticks)}
    )
    for index in tick_indices:
        moment = candles[index]["ts"]
        tx = x_for_time(moment)
        day = datetime.fromtimestamp(moment / 1000, tz=timezone.utc)
        label = f"{MONTHS[day.month - 1]} {day.day}"
        label_x, anchor = tx, "middle"
        if count > 1 and index == tick_indices[0]:
            # The first tick's centred label would run past the chart's left edge on a phone.
            label_x, anchor = pad_left, "start"
        out.append(
            f'<line x1="{tx:.1f}" x2="{tx:.1f}" y1="{pad_top:.1f}" y2="{pad_top + plot_h:.1f}" class="grid-v"/>'
            f'<text x="{label_x:.1f}" y="{height - 7:.1f}" class="ax" text-anchor="{anchor}">{label}</text>'
        )

    # Level labels are drawn after the candles so a candle never covers a price.
    level_labels: list[str] = []

    def sell_band(sells: list[float], titled: bool) -> None:
        band_top = y_for(max(sells))
        band_bottom = y_for(min(sells))
        title = (
            "<title>" + html.escape(" · ".join(order_title("SELL", level) for level in sells)) + "</title>"
            if titled
            else ""
        )
        out.append(
            f'<rect x="{pad_left:.1f}" y="{band_top - 2:.1f}" width="{plot_w:.1f}" '
            f'height="{max(2.0, band_bottom - band_top + 4):.1f}" class="sell-band">{title}</rect>'
        )
        label = (
            f"Sells {min(sells):,.0f}\u2013{max(sells):,.0f}"
            if compact
            else f"Sell orders {min(sells):,.0f} \u2013 {max(sells):,.0f}"
        )
        level_labels.append(
            f'<text x="{pad_left + 6:.1f}" y="{max(pad_top + 11, band_top - 5):.1f}" class="lvl sell-t">'
            f"{html.escape(label)}</text>"
        )

    plan_buy_back = round_info["buy_back"] if round_info and round_info["enabled"] else None
    if round_info and round_info["enabled"] and round_info["sells"]:
        if not order_sells:
            sell_band(round_info["sells"], False)
        out.append(
            f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{y_for(round_info["level"]):.1f}" '
            f'y2="{y_for(round_info["level"]):.1f}" class="whole"/>'
        )
        if plan_buy_back is not None and not any(
            abs(round(level, 2) - round(plan_buy_back, 2)) < 0.01 for level in order_buys
        ):
            buy_y = y_for(plan_buy_back)
            out.append(
                f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{buy_y:.1f}" '
                f'y2="{buy_y:.1f}" class="buyback"/>'
            )
            level_labels.append(
                f'<text x="{pad_left + 6:.1f}" y="{min(pad_top + plot_h - 3, buy_y + 13):.1f}" class="lvl buy-t">'
                f"Buy back {plan_buy_back:,.0f}</text>"
            )
    if order_sells:
        sell_band(order_sells, True)
    for buy_px in open_buy_prices:
        rounded_buy = round(buy_px, 2)
        if plan_buy_back is not None and buy_px not in order_buys:
            if abs(rounded_buy - round(plan_buy_back, 2)) < 0.01:
                continue
        line_y = y_for(buy_px)
        title = (
            f"<title>{html.escape(order_title('BUY', buy_px))}</title>" if buy_px in order_buys else ""
        )
        out.append(
            f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{line_y:.1f}" '
            f'y2="{line_y:.1f}" class="buyback open-buy">{title}</line>'
        )
        level_labels.append(
            f'<text x="{pad_left + 6:.1f}" y="{min(pad_top + plot_h - 2, line_y - 4):.1f}" class="lvl buy-t">'
            f"Open buy {buy_px:,.0f}</text>"
        )

    body_width = max(1.2, slot * 0.62)
    for candle in candles:
        cx = x_for_time(candle["ts"])
        open_p, high_p, low_p, close_p = (
            candle["open"], candle["high"], candle["low"], candle["close"],
        )
        up = close_p >= open_p
        tone = "up" if up else "dn"
        top = y_for(max(open_p, close_p))
        bottom = y_for(min(open_p, close_p))
        day = datetime.fromtimestamp(candle["ts"] / 1000, tz=timezone.utc)
        date_label = f"{MONTHS[day.month - 1]} {day.day}"
        tooltip = (
            f"{date_label} \u00b7 O {open_p:,.2f} H {high_p:,.2f} "
            f"L {low_p:,.2f} C {close_p:,.2f}"
        )
        out.append(
            f'<g class="candle"><title>{html.escape(tooltip)}</title>'
            f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y_for(high_p):.1f}" y2="{y_for(low_p):.1f}" class="wick {tone}"/>'
            f'<rect x="{cx - body_width / 2:.1f}" y="{top:.1f}" width="{body_width:.1f}" '
            f'height="{max(1.2, bottom - top):.1f}" class="body {tone}"/></g>'
        )

    out.extend(level_labels)

    for trade, sold_ts, sell_px, back_ts, buy_px in visible_trades:
        if sold_ts is not None and sell_px is not None:
            mx = min(pad_left + plot_w, max(pad_left, x_for_time(sold_ts)))
            my = y_for(sell_px)
            label = f"Sold at {sell_px:,.2f}"
            out.append(
                f'<polygon points="{mx:.1f},{my + 5:.1f} {mx - 4.5:.1f},{my - 4:.1f} '
                f'{mx + 4.5:.1f},{my - 4:.1f}" class="mark mark-sell">'
                f"<title>{html.escape(label)}</title></polygon>"
            )
        if back_ts is not None and buy_px is not None:
            mx = min(pad_left + plot_w, max(pad_left, x_for_time(back_ts)))
            my = y_for(buy_px)
            label = f"Bought back at {buy_px:,.2f}"
            out.append(
                f'<polygon points="{mx:.1f},{my - 5:.1f} {mx - 4.5:.1f},{my + 4:.1f} '
                f'{mx + 4.5:.1f},{my + 4:.1f}" class="mark mark-buy">'
                f"<title>{html.escape(label)}</title></polygon>"
            )

    if price is not None:
        price_f = float(price)
        if low <= price_f <= high:
            py = y_for(price_f)
            tag_x = pad_left + plot_w + 3
            tag_w = pad_right - 6
            out.append(
                f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{py:.1f}" y2="{py:.1f}" class="now-l"/>'
                f'<rect x="{tag_x:.1f}" y="{py - 9:.1f}" width="{tag_w:.1f}" height="18" rx="4" class="now-tag"/>'
                f'<text x="{tag_x + tag_w / 2:.1f}" y="{py + 4:.1f}" class="now-t" text-anchor="middle">'
                f"{price_f:,.0f}</text>"
            )
    out.append("</svg>")
    return "".join(out)


def btc_balance_view(row: dict, price: Decimal | None) -> dict:
    """The exchange-reported BTC and USDT amounts and their age for one card."""
    legs = row.get("legs") or []
    venue_label = "Venue"
    if legs and isinstance(legs[0], dict):
        venue_label = str(legs[0].get("venue") or "").strip() or "Venue"
    result = {
        "available": False,
        "note": "",
        "venue": venue_label,
        "btc": None,
        "usdt": None,
        "age": "",
    }
    balances = row.get("balances")
    if not isinstance(balances, dict) or not balances:
        result["note"] = "Balances unavailable right now"
        return result
    state = balances.get("state")
    if state == "empty":
        result["note"] = "No strategy venue to ask"
        return result
    if state in {"unavailable", "on-standby"}:
        result["note"] = "Balances unavailable right now"
        return result
    venues = balances.get("venues") or []
    if not venues or not isinstance(venues[0], dict):
        result["note"] = "No non-zero balances reported"
        return result
    venue = venues[0]
    result["venue"] = str(venue.get("venue") or result["venue"])
    if venue.get("no_keys"):
        result["note"] = "No keys on this host"
        return result
    if venue.get("unavailable"):
        result["note"] = "Unavailable"
        return result
    assets: dict[str, Decimal] = {}
    for item in venue.get("assets") or []:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        symbol = str(item[0]).strip().upper()
        try:
            amount = Decimal(str(item[1]))
        except Exception:
            continue
        if symbol and amount.is_finite():
            assets[symbol] = amount
    result["available"] = True
    result["btc"] = assets.get("BTC", Decimal(0))
    result["usdt"] = assets.get("USDT", Decimal(0))
    result["age"] = cache_caption(balances.get("fetched_at"))
    result["note"] = f"Reported by the exchange \u00b7 {result['age']}"
    return result


def btc_market_price(row: dict) -> Decimal | None:
    """The current market BTC price, the latest daily close as fallback, or None."""
    live = row.get("btc_live_price")
    if live is not None:
        try:
            quote = Decimal(str(live))
        except Exception:
            quote = None
        if quote is not None and quote.is_finite() and quote > 0:
            return quote
    market = row.get("btc_market") if isinstance(row.get("btc_market"), dict) else {}
    candles = market.get("candles") if market.get("state") == "ok" else None
    try:
        price = Decimal(str([c for c in candles if isinstance(c, dict)][-1]["close"]))
    except Exception:
        return None
    return price if price.is_finite() and price > 0 else None


def btc_result(row: dict, market_price: Decimal | None = None) -> dict:
    """Start capital, fixed at the bot's first start, and P&L: balances now minus it."""
    btc = row.get("btc") if isinstance(row.get("btc"), dict) else {}
    config = btc.get("config") if isinstance(btc.get("config"), dict) else {}
    starting_btc = config.get("starting_btc")
    start_price = btc.get("start_price")
    price = market_price if market_price is not None else btc_market_price(row)
    balance = btc_balance_view(row, price)
    start_capital = pnl = None
    if starting_btc is not None and start_price is not None:
        start_capital = Decimal(str(starting_btc)) * start_price
        if price is not None and balance["available"]:
            pnl = balance["btc"] * price + balance["usdt"] - start_capital
    return {"start_capital": start_capital, "pnl": pnl}


def tx_time(milliseconds: int) -> str:
    """Manila date and time that break only between the two on a narrow screen."""
    day, _, clock = manila_time(milliseconds).partition(", ")
    return f"<span>{day},</span> <span>{clock}</span>"


def btc_transactions_table(transactions: object) -> str:
    """The card's Transactions table: one row per filled buy or sell order, newest first."""
    data = transactions if isinstance(transactions, dict) else {"state": "unavailable"}
    rows = data.get("rows") or []
    note = ""
    if data.get("state") != "ok":
        body = '<p class="tx-empty">Transactions unavailable right now</p>'
    elif not rows:
        body = '<p class="tx-empty">No buys or sells yet</p>'
    else:
        sells = sum(1 for row in rows if row["side"] == "SELL")
        buys = len(rows) - sells
        note = (
            f'{buys} {"buy" if buys == 1 else "buys"} \u00b7 {sells} {"sell" if sells == 1 else "sells"}'
            " \u00b7 newest first, Manila time"
        )
        if len(rows) > BTC_TRANSACTIONS_SHOWN:
            note += f" \u00b7 latest {BTC_TRANSACTIONS_SHOWN} shown"
        lines = "".join(
            f'<tr><td class="tx-time">{tx_time(row["time"])}</td>'
            f'<td><span class="tx-side {row["side"].lower()}">{row["side"]}</span></td>'
            f'<td class="num">{btc_usd(row["price"])}</td>'
            f'<td class="num">{btc_qty("BTC", row["btc"])}</td>'
            f'<td class="num">{btc_usd(row["total"])}</td>'
            f'<td class="num tx-fee">{btc_usd(row["fee"])}</td>'
            f'<td class="num tx-value">{"&mdash;" if row["value"] is None else btc_usd(row["value"])}</td></tr>'
            for row in rows[:BTC_TRANSACTIONS_SHOWN]
        )
        body = (
            '<table><thead><tr><th scope="col">Time</th><th scope="col">Side</th>'
            '<th scope="col" class="num">Price</th><th scope="col" class="num">BTC</th>'
            '<th scope="col" class="num">USDT</th><th scope="col" class="num tx-fee">Fee</th>'
            '<th scope="col" class="num">Total value</th></tr></thead>'
            f"<tbody>{lines}</tbody></table>"
            '<p class="tx-note tx-help">Total value is the BTC and USDT held after the trade, in USDT, '
            "with the BTC at that trade&#x27;s price.</p>"
        )
    note_html = f'<p class="tx-note">{note}</p>' if note else ""
    return (
        '<section class="btc-tx" aria-label="Transactions">'
        f'<div class="tx-top"><h3>Transactions</h3>{note_html}</div>{body}</section>'
    )


def btc_bot_card(row: dict) -> str:
    """Full-width redesigned card for a BTC Spot Directional bot."""
    name = html.escape(row.get("bot") or "Unknown bot")
    style = row.get("style") or "BTC Spot Directional"
    title_class, title = card_title(style)
    title_attr = f' class="{title_class}"' if title_class else ""
    pill_class, pill_text = status_pill(row)
    btc = row.get("btc") if isinstance(row.get("btc"), dict) else {}
    config = btc.get("config") if isinstance(btc.get("config"), dict) else None
    state = btc.get("state") if isinstance(btc.get("state"), dict) else None
    market = row.get("btc_market") if isinstance(row.get("btc_market"), dict) else {}
    candles = market.get("candles") if market.get("state") == "ok" else []
    candles = [c for c in candles if isinstance(c, dict)] if isinstance(candles, list) else []
    latest = candles[-1] if candles else None
    price = btc_market_price(row)
    orders = btc.get("orders") if isinstance(btc.get("orders"), list) else None
    # None (unreadable) never reads as stopped: the settings' levels then stay on the chart.
    stopped = btc.get("controller_running") is False

    parts = [
        f'<article class="card btc-card" data-style="btc">',
    ]
    if stopped:
        parts.append(
            '<div class="btc-stopped" role="status"><b>Controller stopped</b>'
            "<span>It places no orders and runs no loss stop; a bot program shown as running is "
            "not the controller. The chart shows the orders the bot's files list as still open.</span></div>"
        )
    if state and state.get("halted"):
        reason = html.escape(str(state.get("halt_reason") or "").strip())
        parts.append(
            '<div class="btc-halt" role="status"><b>Halted</b>'
            f"<span>{reason or 'Trading is halted'}</span></div>"
        )

    legs = row.get("legs") or []
    leg = legs[0] if legs and isinstance(legs[0], dict) else {}
    venue = str(leg.get("venue") or "").strip()
    account = str(leg.get("account") or "").strip()
    pair = str(leg.get("pair") or "").strip()
    leg_label = leg.get("label") if isinstance(leg.get("label"), dict) else None
    venue_bits = []
    if venue:
        venue_bits.append(f"<b>{html.escape(venue)}</b>")
    if leg_label:
        venue_bits.append(chips_markup(account, leg_label))
        for kind, value, address in identity_entries(leg_label):
            if kind == "wallet" and address:
                text = f"{short_address(address)} {value}"
            else:
                text = value
            venue_bits.append(f'<span class="acct-name">{html.escape(text)}</span>')
    elif account:
        venue_bits.append(f'<code class="acct-name">{html.escape(account)}</code>')
    if pair:
        venue_bits.append(f'<span class="pair">{html.escape(pair)}</span>')

    orders_chip = ""
    if config is not None:
        if config.get("dry_run"):
            orders_chip = '<span class="chip chip-dry">Dry run</span>'
        else:
            orders_chip = '<span class="chip chip-real">Real orders</span>'

    price_block = ['<div class="btc-price">', '<span class="btc-now-label">BTC price now</span>']
    if latest is not None and price is not None:
        price_block.append(f'<strong class="btc-now-price">{btc_usd(price)}</strong>')
        try:
            open_p = Decimal(str(latest.get("open")))
        except Exception:
            open_p = Decimal(0)
        if open_p > 0:
            change_pct = (price - open_p) / open_p * 100
            if change_pct < 0:
                arrow, tone = "\u25bc", "neg"
            elif change_pct > 0:
                arrow, tone = "\u25b2", "pos"
            else:
                arrow, tone = "\u2022", "zero"
            price_block.append(
                f'<span class="btc-now-change {tone}">{arrow} {abs(change_pct):.2f}% '
                "since the 8:00 AM daily open</span>"
            )
        else:
            price_block.append(
                '<span class="btc-now-change zero">Daily open unavailable</span>'
            )
    else:
        price_block.append('<strong class="btc-now-price none">&mdash;</strong>')
        price_block.append(
            '<span class="btc-now-change zero">Price unavailable right now</span>'
        )
    price_block.append("</div>")

    parts.append(
        '<header class="btc-head"><div class="btc-id">'
        f'<h2{title_attr}>{html.escape(title)}</h2>'
        f'<div class="tags">{container_badge(row)}<span class="pill {pill_class}">{html.escape(pill_text)}</span>{orders_chip}</div>'
        + (f'<div class="btc-venue">{"".join(venue_bits)}</div>' if venue_bits else "")
        + "</div>" + "".join(price_block) + "</header>"
    )

    range_buttons = []
    range_panels = []
    if candles:
        for key, label, days in BTC_RANGES:
            subset = candles[-days:]
            if not subset:
                continue
            active = key == "30d"
            pressed = "true" if active else "false"
            range_buttons.append(
                f'<button type="button" data-range="{key}" aria-pressed="{pressed}">{label}</button>'
            )
            wide_svg = btc_chart_svg(subset, config, state, price, False, label, orders, stopped)
            narrow_svg = btc_chart_svg(subset, config, state, price, True, label, orders, stopped)
            hidden = "" if active else " hidden"
            range_panels.append(
                f'<div class="btc-range-panel" data-range="{key}"{hidden}>'
                f"{wide_svg}{narrow_svg}</div>"
            )
        pivot = candles[-1]
        pivot_day = datetime.fromtimestamp(pivot["ts"] / 1000, tz=timezone.utc)
        readout = (
            f'<p class="readout"><span class="ro-d">{MONTHS[pivot_day.month - 1]} {pivot_day.day}</span>'
            f" O <b>{pivot['open']:,.0f}</b> H <b>{pivot['high']:,.0f}</b>"
            f" L <b>{pivot['low']:,.0f}</b> C <b>{pivot['close']:,.0f}</b></p>"
        )
        chart_body = (
            f'<div class="range" role="group" aria-label="Chart range">{"".join(range_buttons)}</div>'
            "</div>"
            f"{readout}"
            f'<div class="btc-charts">{"".join(range_panels)}</div>'
            '<p class="chart-legend">'
            '<span><i class="k-sell"></i>Resting sell orders</span>'
            + (
                '<span><i class="k-buy"></i>Resting buy orders</span>'
                if stopped
                else '<span><i class="k-buy"></i>Buy-back price</span>'
                '<span><i class="k-whole"></i>Next whole 10,000</span>'
            )
            + '<span><i class="k-mark">\u25bc\u25b2</i>Bot sells and buys appear here</span></p>'
        )
        chart_top = '<div class="chart-top"><h3>BTC-USDT &middot; Daily</h3>'
        chart_panel = (
            '<section class="btc-chart-panel" aria-label="BTC daily chart">'
            + chart_top
            + chart_body
            + "</section>"
        )
    else:
        chart_panel = (
            '<section class="btc-chart-panel" aria-label="BTC daily chart">'
            '<div class="chart-top"><h3>BTC-USDT &middot; Daily</h3></div>'
            '<div class="btc-chart-empty">Chart unavailable right now</div>'
            "</section>"
        )

    result = btc_result(row)
    start_capital = result["start_capital"]
    starting_btc = config.get("starting_btc") if config else None
    if start_capital is not None:
        start_value = btc_usd(start_capital)
        start_note = (
            f"{starting_btc:.8f} BTC at {btc_usd(btc['start_price'])}, "
            f"the price at the start, {manila_time(btc['started'])}"
        )
    else:
        start_value = "&mdash;"
        if config is None:
            start_note = "Controller settings unavailable"
        elif starting_btc is None:
            start_note = "Starting BTC not read from controller settings"
        elif btc.get("started") is None:
            start_note = "Start time not read from the bot's file"
        else:
            start_note = "Start price unavailable right now"

    balance = btc_balance_view(row, price)
    if result["pnl"] is not None:
        btc_value = balance["btc"] * price
        usdt_value = balance["usdt"]
        total_value = btc_value + usdt_value
        pnl = result["pnl"]
        pnl_pct = pnl / start_capital * 100 if start_capital else None
        if abs(pnl) < Decimal("0.005"):
            pnl_tone = "zero"
        elif pnl > 0:
            pnl_tone = "pos"
        else:
            pnl_tone = "neg"
        pnl_value = (
            f'<p class="t-mid {pnl_tone}">{btc_usd(pnl, signed=True)}'
            f'<span class="pct">{btc_signed_pct(pnl_pct)}</span></p>'
        )
        pnl_note = "Balances now minus start capital"
    else:
        btc_value = usdt_value = total_value = None
        pnl_value = '<p class="t-mid zero">&mdash;</p>'
        if price is None:
            pnl_note = "Price unavailable right now"
        elif start_capital is None:
            pnl_note = "Start capital unavailable"
        elif not balance["available"]:
            pnl_note = balance["note"]
        else:
            pnl_note = "P&L unavailable right now"

    parts.append('<div class="btc-main">')
    parts.append(chart_panel)
    parts.append('<aside class="btc-side">')
    parts.append(
        '<section class="tile tile-start" aria-label="Start capital">'
        f'<h3>Start capital</h3><p class="t-big">{start_value}</p>'
        f'<p class="t-sub">{html.escape(start_note)}</p></section>'
    )
    parts.append(
        '<section class="tile tile-pnl" aria-label="P&amp;L">'
        f'<h3>P&amp;L</h3>{pnl_value}'
        f'<p class="t-sub">{html.escape(pnl_note)}</p></section>'
    )

    parts.append(
        f'<section class="tile tile-bal" aria-label="Balances"><h3>Balances &middot; {html.escape(balance["venue"])}</h3>'
    )
    if balance["available"]:
        btc_amount = balance["btc"]
        usdt_amount = balance["usdt"]
        if price is not None:
            btc_value = btc_amount * price
            usdt_value = usdt_amount
            total_value = btc_value + usdt_value
            btc_share = (btc_value / total_value * 100) if total_value > 0 else Decimal(0)
            usdt_share = Decimal(100) - btc_share if total_value > 0 else Decimal(0)
            btc_val_text = btc_usd(btc_value)
            usdt_val_text = btc_usd(usdt_value)
            total_text = btc_usd(total_value)
            alloc_label = f"BTC {btc_share:.0f} percent, USDT {usdt_share:.0f} percent"
            alloc_lines = (
                f'<div class="alloc" role="img" aria-label="{html.escape(alloc_label)}">'
                f'<span class="a-btc" style="width:{float(btc_share):.1f}%"></span>'
                f'<span class="a-usdt" style="width:{float(usdt_share):.1f}%"></span></div>'
                f'<p class="alloc-t"><span>BTC {btc_share:.0f}%</span>'
                f"<span>USDT {usdt_share:.0f}%</span></p>"
            )
            bal_note = f"Reported by the exchange \u00b7 {balance['age']}"
        else:
            btc_val_text = usdt_val_text = total_text = "&mdash;"
            alloc_lines = (
                '<div class="alloc" role="img" aria-label="Allocation unavailable without a price">'
                '<span class="a-btc" style="width:0%"></span>'
                '<span class="a-usdt" style="width:0%"></span></div>'
                '<p class="alloc-t"><span>BTC &mdash;</span><span>USDT &mdash;</span></p>'
            )
            bal_note = f"Price unavailable right now \u00b7 Reported by the exchange \u00b7 {balance['age']}"
        parts.append(
            '<dl class="bal2">'
            f'<div><dt><i class="dot btc"></i>BTC</dt><dd class="qty">{btc_qty("BTC", btc_amount)}</dd>'
            f'<dd class="val">{btc_val_text}</dd></div>'
            f'<div><dt><i class="dot usdt"></i>USDT</dt><dd class="qty">{btc_qty("USDT", usdt_amount)}</dd>'
            f'<dd class="val">{usdt_val_text}</dd></div></dl>'
            f"{alloc_lines}"
            f'<p class="t-total"><span>Total</span><b>{total_text}</b></p>'
            f'<p class="t-sub">{html.escape(bal_note)}</p>'
        )
    else:
        parts.append(f'<p class="bal-unavailable">{html.escape(balance["note"])}</p>')
    parts.append("</section></aside></div>")

    round_cell = "&mdash;"
    round_sub = "State unavailable right now"
    if stopped:
        round_cell = "Stopped"
        round_sub = "No round-mode orders are placed while the controller is stopped"
    elif state is None:
        round_sub = "State file not read"
    elif config is None:
        round_cell = "Not read"
        round_sub = "Controller settings unavailable"
    else:
        round_info = btc_round_info(config, price, state)
        if not config.get("round_enabled"):
            round_cell = "Off"
            round_sub = "Round mode is disabled"
        elif round_info is None:
            round_cell = "On"
            round_sub = "Price unavailable right now"
        elif round_info["off"]:
            round_cell = "Off until a pullback"
            round_sub = (
                f"Next whole {round_info['level']:,.0f} \u00b7 buy back {round_info['buy_back']:,.0f} "
                f"\u00b7 exits above {round_info['out_above']:,.0f}"
                if round_info["buy_back"] is not None
                else f"Next whole {round_info['level']:,.0f}"
            )
        else:
            sells = round_info["sells"]
            round_cell = "Sells " + " \u00b7 ".join(f"{value:,.0f}" for value in sells) if sells else "On"
            round_sub = (
                f"Buy back {round_info['buy_back']:,.0f} \u00b7 exits above {round_info['out_above']:,.0f}"
                if round_info["buy_back"] is not None
                else f"Exits above {round_info['out_above']:,.0f}"
            )

    if stopped:
        sold_cell = "Not tracked"
        sold_sub = "The controller is stopped, so its saved slices are not in force"
    elif state is None:
        sold_cell = "&mdash;"
        sold_sub = "State file not read"
    else:
        open_lots = state.get("lots") or []
        slice_count = len(config.get("slices") or []) if config else 3
        sold_cell = f"{len(open_lots)} of {slice_count} slices"
        if config and config.get("slices"):
            shares = " \u00b7 ".join(btc_percent_label(value) for value in config["slices"])
            sold_sub = f"Slices are {shares} of the starting BTC"
        else:
            sold_sub = "Controller settings unavailable"

    if stopped:
        loss_cell = "Off"
        loss_sub = "The controller is stopped, so no bot-managed loss stop is running"
        loss_meter = 0.0
    elif state is None:
        loss_cell = "&mdash;"
        loss_sub = "State file not read"
        loss_meter = 0.0
    elif config is None or not config.get("starting_btc") or config.get("starting_btc") <= 0 or config.get("run_stop_pct") is None:
        loss_cell = "&mdash;"
        loss_sub = "Controller settings unavailable"
        loss_meter = 0.0
    else:
        starting = Decimal(str(config["starting_btc"]))
        loss_btc = Decimal(str(state.get("loss_btc") or 0))
        used_fraction = loss_btc / starting if starting else Decimal(0)
        stop_fraction = Decimal(str(config["run_stop_pct"]))
        used_pct = used_fraction * 100
        stop_label = btc_percent_label(float(stop_fraction))
        loss_cell = f"{used_pct:.2f}% used of {stop_label}"
        loss_sub = f"Halts and buys back at a {stop_label} BTC loss"
        loss_meter = (
            min(100.0, float(used_fraction / stop_fraction * 100))
            if stop_fraction > 0
            else 0.0
        )

    trading = row.get("trading") if isinstance(row.get("trading"), dict) else {}
    trade_state = trading.get("state")
    if trade_state == "unavailable":
        fills = None
        volume = None
    elif trade_state in {"ok", "live", "summary"}:
        fills = trading.get("fills")
        volume = trading.get("volume")
    else:
        fills = 0
        volume = None
    if fills is None:
        activity_cell = "Trading numbers unavailable"
    else:
        try:
            volume_text = btc_usd(Decimal(str(volume))) if volume is not None else "&mdash;"
        except Exception:
            volume_text = "&mdash;"
        activity_cell = f"{fills} fills \u00b7 Volume {volume_text}"
    if state is None:
        activity_sub = "Closed trades unavailable"
    else:
        closed = state.get("trades") or []
        closed_total = Decimal(0)
        for trade in closed:
            try:
                amount = Decimal(str(trade.get("pnl_btc")))
            except Exception:
                continue
            if amount.is_finite():
                closed_total += amount
        sign_text = f"{closed_total:+.5f}".replace("-", "\u2212")
        noun = "trade" if len(closed) == 1 else "trades"
        activity_sub = f"{len(closed)} closed {noun} · {sign_text} BTC"

    parts.append(
        '<section class="btc-status" aria-label="Bot state">'
        '<div class="st"><h3>Round mode</h3>'
        f'<p class="st-v">{round_cell}</p><p class="st-s">{html.escape(round_sub)}</p></div>'
        '<div class="st"><h3>Sold, waiting to buy back</h3>'
        f'<p class="st-v">{sold_cell}</p><p class="st-s">{html.escape(sold_sub)}</p></div>'
        '<div class="st"><h3>Loss stop</h3>'
        f'<p class="st-v">{loss_cell}</p>'
        f'<div class="meter" aria-hidden="true"><span style="width:{loss_meter:.1f}%"></span></div>'
        f'<p class="st-s">{html.escape(loss_sub)}</p></div>'
        '<div class="st"><h3>Activity</h3>'
        f'<p class="st-v">{activity_cell}</p><p class="st-s">{html.escape(activity_sub)}</p></div>'
        "</section>"
    )

    if config is None:
        modes_html = (
            '<p class="modes"><span class="m-lbl">Modes</span>'
            '<span class="mode off">Modes unavailable</span></p>'
        )
    else:
        mode_chips = []
        for active, label in (
            (config.get("round_enabled"), "Round number"),
            (config.get("candle_sell"), "Daily candle sell"),
            (config.get("candle_buy_back"), "Wick buy-back"),
            (config.get("rally_enabled"), "Rally"),
            (config.get("dump_enabled"), "Dump"),
        ):
            css = "mode on" if active else "mode off"
            text = label if active else f"{label} off"
            mode_chips.append(f'<span class="{css}">{html.escape(text)}</span>')
        modes_html = f'<p class="modes"><span class="m-lbl">Modes</span>{"".join(mode_chips)}</p>'
    parts.append(modes_html)
    parts.append(btc_transactions_table(btc.get("transactions")))

    script, settings = script_parts(row.get("script") or "")
    parts.append('<footer class="foot btc-foot">')
    if script:
        parts.append("<section><h3>Script</h3>")
        parts.append(f"<code>{html.escape(script)}</code>")
        if settings:
            parts.append(f"<code>{html.escape(settings)}</code>")
        parts.append("</section>")
    parts.append(f'<section class="ctr"><h3>Container</h3><code>{name}</code></section>')
    parts.append("</footer></article>")
    return "".join(parts)


BTC_RANGE_SCRIPT = """<script>
(function () {
  var key = "btcChartRange";
  var valid = ["30d", "90d", "1y"];
  var saved = "30d";
  try { saved = localStorage.getItem(key) || "30d"; } catch (e) {}
  if (valid.indexOf(saved) < 0) { saved = "30d"; }
  document.querySelectorAll(".btc-card").forEach(function (card) {
    function show(range) {
      if (valid.indexOf(range) < 0) { return; }
      card.querySelectorAll(".range button").forEach(function (button) {
        button.setAttribute("aria-pressed", String(button.getAttribute("data-range") === range));
      });
      card.querySelectorAll(".btc-range-panel").forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-range") !== range;
      });
    }
    card.querySelectorAll(".range button").forEach(function (button) {
      button.addEventListener("click", function () {
        var range = button.getAttribute("data-range");
        show(range);
        try { localStorage.setItem(key, range); } catch (e) {}
      });
    });
    show(saved);
  });
})();
</script>"""


def bot_card(row: dict) -> str:
    name = html.escape(row.get("bot") or "Unknown bot")
    style = row.get("style") or "Unlabeled"
    title_class, title = card_title(style)
    title_attr = f' class="{title_class}"' if title_class else ""
    phase = row.get("phase") or "Unlabeled"
    step = PHASE_STEP.get(phase, 0)
    pill_class, pill_text = status_pill(row)
    parts = [
        f'<article class="card" data-style="{STYLE_CLASS.get(style, "unl")}">',
        f'<div class="top"><h2{title_attr}>{html.escape(title)}</h2><div class="tags">',
        f'{container_badge(row)}<span class="pill {pill_class}">{html.escape(pill_text)}</span></div></div>',
        '<section class="phase"><h3>Phase</h3>',
        f'<ol class="track" data-at="{step}"><li>Connector test</li><li>Live run</li><li>Production</li></ol>',
    ]
    if step == 0:
        parts.append('<p class="unl">Phase not labeled</p>')
    parts.append("</section>")
    # Every Spot XEMM run is on the Runs page, so its cards show only the current or last one.
    is_spot = bot_type(style) == SPOT_XEMM_SLUG
    idle = is_spot and on_standby(row)
    parts.append(idle_trading_strip() if idle else trading_strip(row.get("trading"), list_runs=not is_spot))
    legs = row.get("legs") or []
    if idle:
        parts.append(
            '<section class="markets"><table>'
            '<thead><tr><th scope="col">Venues</th><th scope="col">Pairs</th></tr></thead>'
            "<tbody><tr><td>Not set yet</td><td>&mdash;</td></tr></tbody></table></section>"
        )
    if legs:
        parts.append(
            '<section class="markets"><table>'
            '<thead><tr><th scope="col">Venues</th><th scope="col">Pairs</th></tr></thead><tbody>'
        )
        for leg in legs:
            venue = html.escape(leg.get("venue") or "")
            account = leg.get("account") or ""
            pair = leg.get("pair") or ""
            leg_label = leg.get("label")
            parts.append(f"<tr><td><b>{venue}</b>")
            if leg_label:
                parts.append(chips_markup(account, leg_label))
                parts.append(identity_markup(leg_label))
            elif account:
                parts.append(f"<code>{html.escape(account)}</code>")
            parts.append("</td><td>")
            if pair:
                parts.append(f'<span class="pair">{html.escape(pair)}</span>')
            parts.append("</td></tr>")
        parts.append("</tbody></table></section>")
    parts.append(balances_strip(row.get("balances")))
    script, settings = script_parts(row.get("script") or "")
    parts.append('<footer class="foot">')
    if script:
        parts.append('<section><h3>Script</h3>')
        parts.append(f"<code>{html.escape(script)}</code>")
        if settings:
            parts.append(f"<code>{html.escape(settings)}</code>")
        parts.append("</section>")
    parts.append(f'<section class="ctr"><h3>Container</h3><code>{name}</code></section>')
    parts.append("</footer></article>")
    return "".join(parts)


def standby_card(rows: list[dict]) -> str:
    names = "".join(f"<li>{html.escape(row.get('bot') or 'Unknown bot')}</li>" for row in rows)
    return (
        '<section class="standby" aria-label="Bots on Standby">'
        f'<div class="sb-head"><h2>Bots on Standby</h2><span class="count">{len(rows)}</span></div>'
        "<p>The container is up, but no strategy of this type was found on it.</p>"
        f"<ul>{names}</ul></section>"
    )


def rail_icon(kind: str) -> str:
    """Inline SVG for the left rail. Labels stay on the link via aria-label and title."""
    if kind == "dashboard":
        # Four-tile grid: the usual dashboard mark.
        return (
            '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/>'
            '<rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/>'
            '<rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/>'
            '<rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>'
            "</svg>"
        )
    if kind == "bots":
        # Bot head with antenna and two eyes for the Bots section (type pages).
        return (
            '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<rect x="4" y="8" width="16" height="11" rx="3"/>'
            '<path d="M12 8V5"/>'
            '<circle cx="12" cy="4.2" r="1.3" fill="currentColor" stroke="none"/>'
            '<circle cx="9" cy="13.5" r="1.3" fill="currentColor" stroke="none"/>'
            '<circle cx="15" cy="13.5" r="1.3" fill="currentColor" stroke="none"/>'
            '<path d="M9.5 16.5h5"/>'
            "</svg>"
        )
    if kind == "dryruns":
        # Lab flask: a trial run with paper money, kept apart from the Bots head.
        return (
            '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<path d="M9 3.5h6"/>'
            '<path d="M10.25 3.5v5.75L5.4 17.6a2 2 0 0 0 1.73 2.9h9.74a2 2 0 0 0 1.73-2.9L13.75 9.25V3.5"/>'
            '<path d="M7.6 14.5h8.8"/>'
            "</svg>"
        )
    if kind == "notes":
        # The same folded-page mark cg-dashboard uses for Notes.
        return (
            '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<path d="M6 3h9l4 4v14H6z"/>'
            '<path d="M15 3v4h4"/>'
            '<path d="M9 12h7M9 16h5"/>'
            "</svg>"
        )
    if kind == "tasks":
        # The same checklist mark cg-dashboard uses for Tasks.
        return (
            '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
            '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/>'
            '<path d="M7.5 10l1.5 1.5L12 8.5"/>'
            '<path d="M14 10h3.5"/>'
            '<path d="M7.5 16h10"/>'
            "</svg>"
        )
    # Wallet mark for Accounts.
    return (
        '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
        '<rect x="3" y="6.5" width="18" height="12" rx="2.5"/>'
        '<path d="M3 10h18"/>'
        '<circle cx="16.5" cy="14.5" r="1.2" fill="currentColor" stroke="none"/>'
        "</svg>"
    )


# Bots, Dry Runs and Accounts show in the rail only while one of their own pages is open, all three
# together so each is one click from the others; the Dashboard, Notes and Tasks rail leaves them out.
RAIL_SECTION_KEYS = frozenset({"bots", "dryruns", "accounts"})


def rail_nav(current: str) -> str:
    """Left rail (top bar on a phone): Dashboard, Bots, Dry Runs, Accounts, then Notes and Tasks."""
    items = (
        ("dashboard", "/", "Dashboard"),
        ("bots", "/perps-xemm", "Bots"),
        ("dryruns", SCANNER_PATH, "Dry Runs"),
        ("accounts", "/accounts", "Accounts"),
        ("notes", "/notes", "Notes"),
        ("tasks", "/tasks", "Tasks"),
    )
    links = []
    for key, href, label in items:
        if key == "notes":
            links.append('<span class="rail-divider" aria-hidden="true"></span>')
        current_attr = ' aria-current="page"' if key == current else ""
        safe = html.escape(label)
        hidden = " hidden" if key in RAIL_SECTION_KEYS and current not in RAIL_SECTION_KEYS else ""
        links.append(
            f'<a href="{href}"{hidden} aria-label="{safe}" title="{safe}"{current_attr}>'
            f"{rail_icon(key)}</a>"
        )
    return f'<nav class="rail" aria-label="Main">{"".join(links)}</nav>'


def type_tabs(current_slug: str) -> str:
    """Named tabs for the bot types, shown above every Bots page."""
    links = []
    for slug, name in BOT_TYPES:
        current_attr = ' aria-current="page"' if slug == current_slug else ""
        safe = html.escape(name)
        links.append(
            f'<a href="/{slug}" aria-label="{safe}"{current_attr}>{safe}</a>'
        )
    return f'<nav class="type-tabs" aria-label="Bot types">{"".join(links)}</nav>'


def dry_run_tabs(current_slug: str) -> str:
    """Named tabs shown above every Dry Runs page: Scanner first, then each paper run, then
    Strategy Lab, which stays current on each of its pilots' own pages."""
    links = []
    for slug, name in ((SCANNER_SLUG, SCANNER_NAME), *((run["slug"], run["name"]) for run in DRY_RUNS)):
        current_attr = ' aria-current="page"' if slug == current_slug else ""
        safe = html.escape(name)
        links.append(
            f'<a href="/dry-runs/{slug}" aria-label="{safe}"{current_attr}>{safe}</a>'
        )
    on_lab = current_slug == STRATEGY_LAB_SLUG or current_slug in STRATEGY_LAB_BY_SLUG
    lab_attr = ' aria-current="page"' if on_lab else ""
    links.append(
        f'<a href="{STRATEGY_LAB_PATH}" aria-label="{STRATEGY_LAB_NAME}"{lab_attr}>{STRATEGY_LAB_NAME}</a>'
    )
    return f'<nav class="type-tabs" aria-label="Dry runs">{"".join(links)}</nav>'


def document(
    title: str,
    current: str,
    main: str,
    tabs: str = "",
    refresh: bool = True,
    extra_css: str = "",
    extra_body: str = "",
    refresh_s: int = 600,
) -> bytes:
    meta_refresh = f'<meta http-equiv="refresh" content="{refresh_s}">\n' if refresh else ""
    tail = ("\n" + extra_body) if extra_body else ""
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
{meta_refresh}<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{PAGE_STYLE}{extra_css}</style>
</head>
<body class="shell">
{rail_nav(current)}
<main class="main">
{tabs}
{main}
</main>{tail}
</body>
</html>
"""
    return page.encode()


def account_market_prices(accounts: list[dict]) -> dict[str, Decimal]:
    """Market prices used in the account valuations, keyed by normalized asset.

    The Dashboard's BTC P&L reads the same price as the account snapshot, so a price
    move changes Current Balances and Current P&L by the same amount and Start Balance
    stays fixed between refreshes.
    """
    prices: dict[str, Decimal] = {}
    for row in accounts:
        if row.get("unavailable"):
            continue
        valuation = account_valuation(row)
        for item in list(valuation.get("slices") or []) + list(valuation.get("dust") or []):
            if item.get("source") != PRICE_SOURCE_MARKET:
                continue
            key = normalize_asset(item.get("symbol") or "")
            unit = item.get("unit")
            if not key or key in prices:
                continue
            try:
                price = unit if isinstance(unit, Decimal) else Decimal(str(unit))
            except Exception:
                continue
            if price.is_finite() and price > 0:
                prices[key] = price
    return prices


def account_totals(accounts: list[dict]) -> tuple[Decimal, dict, dict]:
    """Total Balance, account counts and USDT totals split Spot, Perps and Vault.

    The same classification as the Accounts page, so Dashboard's figures always agree
    with the Accounts page's Total Balance and Connected count.
    """
    groups: dict[str, list[dict]] = {"spot": [], "perps": [], "vault": []}
    for row in accounts:
        if account_purpose(row) == "vault":
            groups["vault"].append(row)
        elif account_market(row.get("account") or "") == "perps":
            groups["perps"].append(row)
        else:
            groups["spot"].append(row)
    counts = {key: len(rows) for key, rows in groups.items()}
    totals = {
        key: sum(
            (account_valuation(row).get("total") or Decimal(0)
             for row in rows if not row.get("unavailable")),
            Decimal(0),
        )
        for key, rows in groups.items()
    }
    return totals["spot"] + totals["perps"] + totals["vault"], counts, totals


def dry_run_time_left(deadline_ms: int | None, now_ms: int) -> str:
    """Time left of a paper run's 7 days, or "" when its deadline cannot be read as one.

    A deadline more than 7 days and an hour away does not belong to a 7-day run (the hour covers
    the runner's start-up), so it is left out rather than shown.
    """
    if deadline_ms is None:
        return ""
    left_s = (deadline_ms - now_ms) / 1000
    if left_s > DRY_RUN_DAYS * 86400 + 3600:
        return ""
    if left_s <= 0:
        return f"{DRY_RUN_DAYS} days ended"
    minutes = int(left_s // 60)
    days, hours, minutes = minutes // 1440, minutes % 1440 // 60, minutes % 60
    if days:
        left = f"{days}d {hours}h"
    elif hours:
        left = f"{hours}h {minutes}m"
    else:
        left = f"{minutes}m" if minutes else "Under a minute"
    return f"{left} left of {DRY_RUN_DAYS} days"


def dry_run_tile(run: dict, entry: dict, now_ms: int, price: Decimal | None = None) -> dict:
    """What one paper run says, from the Dry Runs snapshot entry; the home row and the Paper run
    card both read this one helper so their figures and rounding cannot drift apart.

    State: Not started until state.json exists; Stopped when the practice box's Docker shows the
    paper runner not running; Data too old when the newest tick in state.json is
    DRY_RUN_STALE_AFTER_S behind the moment the file was read; otherwise Running. The tile also
    carries the figures both places show: Paper P&L, Start capital, Paper balance, Closed trades
    and the open position's unrealised result at the market price given, when there is one.
    """
    paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False}
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    state = paper.get("state") if read else None
    bot = entry.get("bot")
    tick_ms = state.get("tick_ms") if state else None
    read_ms = entry.get("read_ms")
    ticking = tick_ms is not None and isinstance(read_ms, int)
    if not started:
        status = ("other", "Not started")
    elif bot in {"stopped", "not-running"}:
        status = ("wait", "Stopped")
    elif ticking and read_ms - tick_ms > DRY_RUN_STALE_AFTER_S * 1000:
        status = ("bad", "Data too old")
    elif bot == "running" or ticking:
        status = ("ok", "Running")
    else:
        status = ("other", "State unknown")

    tile = {
        "slug": run["slug"],
        "name": run["name"],
        "version": entry.get("version") or run.get("version"),
        "state_class": status[0],
        "state": status[1],
        "started": started,
        "read": read,
        "value": "—",
        "tone": "none",
        "realized": None,
        "pct": None,
        "start": None,
        "balance": None,
        "closed": None,
        "unrealised": None,
        "open": False,
        "trades": "—",
        "position": "Position: none",
        "time_left": "",
    }
    if not started:
        return tile
    if state is None:
        tile.update(trades="—", position="Position not read")
        return tile
    result = dry_run_result(paper)
    tile["start"], tile["balance"] = result["start"], result["balance"]
    if result["has_closed"] and result["realized"] is not None:
        realized = result["realized"]
        tile["realized"] = realized
        tile["value"] = btc_usd(realized, signed=True)
        tile["tone"] = scanner_tone(realized) if abs(realized) >= Decimal("0.005") else ""
        if result["start"] is not None and result["start"] != 0:
            tile["pct"] = realized / result["start"] * 100
    elif not result["has_closed"]:
        tile.update(value="No closed trade yet", tone="quiet")
    closed = result["closed"]
    tile["closed"] = closed
    if closed is None:
        tile["trades"] = "Trades not read"
    else:
        # The 30-trade target is the scanner's progress goal; a pilot has none.
        tile["trades"] = str(closed) if run.get("standalone") else f"{closed} of {DRY_RUN_TRADES_TARGET}"
    position = dry_run_open_position(state)
    if position:
        tile["open"] = True
        tile["position"] = "Position: long" if position["side"] == "BUY" else "Position: short"
        if price is not None and position["qty"] is not None and position["entry_price"] is not None:
            sign = 1 if position["side"] == "BUY" else -1
            tile["unrealised"] = (price - position["entry_price"]) * position["qty"] * sign
    tile["time_left"] = dry_run_time_left(state.get("deadline_ms"), now_ms)
    return tile


DRY_ROW_NOTE = (
    "Paper money in the practice box. Not counted in Start Balance, Current Balances, "
    "Current P&L, Accounts or Bots."
)


def dry_runs_market_price(snapshot: dict, pair: str | None) -> Decimal | None:
    """The last candle close the Dry Runs snapshot already holds for one pair, or None.

    The Dashboard adds no fetch of its own: the price comes from the snapshot's cached candles.
    """
    if not isinstance(snapshot, dict) or not pair:
        return None
    market = snapshot.get("market") if pair == DRY_RUN_PAIR else (snapshot.get("markets") or {}).get(pair)
    if not isinstance(market, dict) or market.get("state") != "ok":
        return None
    candles = [c for c in market.get("candles") or [] if isinstance(c, dict)]
    return dry_run_decimal(candles[-1].get("close")) if candles else None


def dry_run_pct_line(pct: Decimal | None) -> str:
    if pct is None:
        return ""
    sign = "+" if pct > 0 else "\u2212" if pct < 0 else ""
    return f"{sign}{abs(pct.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))}% of start"


def dry_run_two_places(value: Decimal) -> Decimal:
    """A dollar figure as the page prints it (two places), so row sums can be compared with the
    exact record totals and a rounding note shown only when they differ."""
    return Decimal(f"{value:.2f}")


def dry_run_position_figure(tile: dict) -> tuple[str, str]:
    """The Open position value HTML and its note, shared by the home row and the Paper run card."""
    if not tile["started"]:
        return "&mdash;", "Not started"
    if tile["position"] == "Position not read":
        return "&mdash;", "Not read"
    if tile["open"]:
        word = "Long" if tile["position"].endswith("long") else "Short"
        if tile["unrealised"] is not None:
            tone = scanner_tone(tile["unrealised"])
            return (
                f'{word} <b class="{tone}">{btc_usd(tile["unrealised"], signed=True)}</b>',
                "unrealised, before fees and funding",
            )
        return f"<span>{word}</span>", "Unrealised not read"
    if tile["read"]:
        return "None", "No open position"
    return "&mdash;", "Dry-run file not read"


def dry_run_figures(tile: dict) -> list[tuple[str, str, str]]:
    """The five Paper run figures, with the same labels, values and rounding as the home row."""
    if not tile["started"]:
        note = "Not started"
    elif not tile["read"]:
        note = "Dry-run file not read"
    elif tile["closed"] is None:
        note = "Trades not read"
    else:
        note = "Paper balance minus Start capital"
    pnl_sub = dry_run_pct_line(tile["pct"])
    if tile["value"] == "No closed trade yet":
        pnl_sub = "No closed trade yet"
    elif not pnl_sub:
        pnl_sub = note
    start_text = btc_usd(tile["start"]) if tile["start"] is not None else "&mdash;"
    balance_text = btc_usd(tile["balance"]) if tile["balance"] is not None else "&mdash;"
    if tile["closed"] is None:
        trades_text = "&mdash;"
        trades_sub = "Not started" if not tile["started"] else (
            "Dry-run file not read" if not tile["read"] else "Trades not read"
        )
    else:
        trades_text = html.escape(tile["trades"])
        trades_sub = "Closed paper trades so far"
    position_text, position_sub = dry_run_position_figure(tile)
    return [
        ("Paper P&amp;L", html.escape(tile["value"]), html.escape(pnl_sub)),
        ("Start capital", start_text, "Paper money the run started with"),
        ("Paper balance", balance_text, "Start capital plus closed paper trades"),
        ("Closed trades", trades_text, trades_sub),
        ("Open position", position_text, position_sub),
    ]


def dry_run_placeholder_entry(run: dict) -> dict:
    """An unstarted follower stand-in: no record or container is read, so both the home row and
    the tab say Not started with dashes instead of a zero."""
    return {
        "slug": run["slug"],
        "version": None,
        "paper": {"read": False, "started": False},
        "bot": "unknown",
        "container_state": {"status": "unknown", "since_ms": None},
        "read_ms": None,
    }


def dry_run_table_head(
    first: str = "Paper run &middot; strategy &middot; state", open_label: str = "Open position",
    pilots: bool = False,
) -> str:
    """The opening of a Dry Runs table: its column heads, shared by every table of paper runs.

    pilots marks the Strategy Lab pilots' table, which keeps the strategy table's look and adds
    its own class, so a reader can tell the two tables apart."""
    extra_table = " lab-table" if pilots else ""
    return (
        f'<div class="bots-card dry-card-table"><table class="bots-table dry-table{extra_table}"><thead><tr>'
        f'<th scope="col" class="bt-kind">{first}</th>'
        '<th scope="col" class="num">Paper P&amp;L</th>'
        '<th scope="col" class="num">Start capital</th>'
        '<th scope="col" class="num">Paper balance</th>'
        '<th scope="col" class="num">Closed trades</th>'
        f'<th scope="col" class="num">{open_label}</th>'
        '<th scope="col" class="num">Time left</th>'
        "</tr></thead><tbody>"
    )


def dry_run_loading_row_html(slug: str, name: str, open_label: str = "Open position") -> str:
    """A table row for a paper run before the Dry Runs snapshot exists."""
    slug, name = html.escape(slug), html.escape(name)
    return (
        f'<tr><td class="bt-kind" data-label="Paper run"><a class="bt-name" href="/dry-runs/{slug}">{name}</a>'
        '<span class="bt-meta">Loading the paper run…</span></td>'
        '<td class="num" data-label="Paper P&amp;L">&mdash;</td><td class="num" data-label="Start capital">&mdash;</td>'
        '<td class="num" data-label="Paper balance">&mdash;</td><td class="num" data-label="Closed trades">&mdash;</td>'
        f'<td class="num" data-label="{open_label}">&mdash;</td><td class="num" data-label="Time left">&mdash;</td></tr>'
    )


def dry_run_row_html(
    slug: str, name: str, tile: dict, version_line: str, open_label: str = "Open position",
) -> str:
    """One table row for one paper run, from dry_run_tile's figures: its name linking to its page,
    its state, and Paper P&L, Start capital, Paper balance, Closed trades, Open position and Time
    left. A figure that was not read is a dash, never a zero."""
    safe_slug, safe_name = html.escape(slug), html.escape(name)
    tone = f" {tile['tone']}" if tile["tone"] else ""
    pnl_cell = f'<span class="pnl-value{tone}">{html.escape(tile["value"])}</span>'
    pct_line = dry_run_pct_line(tile["pct"])
    if pct_line:
        pnl_cell += f'<span class="bt-meta">{pct_line}</span>'
    start_cell = btc_usd(tile["start"]) if tile["start"] is not None else "&mdash;"
    balance_cell = btc_usd(tile["balance"]) if tile["balance"] is not None else "&mdash;"
    if not tile["started"]:
        trades_cell = "&mdash;"
    elif not tile["read"]:
        trades_cell = '<span>&mdash;</span><span class="bt-meta">Dry-run file not read</span>'
    elif tile["closed"] is None:
        trades_cell = '<span>&mdash;</span><span class="bt-meta">Trades not read</span>'
    else:
        trades_cell = html.escape(tile["trades"])
    if not tile["started"]:
        position_cell = "&mdash;"
    elif tile["position"] == "Position not read":
        position_cell = '<span>&mdash;</span><span class="bt-meta">Not read</span>'
    elif not tile["read"]:
        position_cell = '<span>&mdash;</span><span class="bt-meta">Dry-run file not read</span>'
    elif tile["open"]:
        position_value, position_sub = dry_run_position_figure(tile)
        position_cell = f'{position_value}<span class="bt-meta">{html.escape(position_sub)}</span>'
    else:
        position_cell = '<span class="bt-meta">None</span>'
    time_cell = html.escape(tile["time_left"]) if tile["time_left"] else "&mdash;"
    return (
        f'<tr><td class="bt-kind" data-label="Paper run">'
        f'<a class="bt-name" href="/dry-runs/{safe_slug}">{safe_name}</a>'
        f'<span class="pill {tile["state_class"]} dry-state">{html.escape(tile["state"])}</span>'
        + (f'<span class="bt-meta">{version_line}</span>' if version_line else "")
        + '</td>'
        f'<td class="num" data-label="Paper P&amp;L">{pnl_cell}</td>'
        f'<td class="num" data-label="Start capital">{start_cell}</td>'
        f'<td class="num" data-label="Paper balance">{balance_cell}</td>'
        f'<td class="num" data-label="Closed trades">{trades_cell}</td>'
        f'<td class="num" data-label="{open_label}">{position_cell}</td>'
        f'<td class="num" data-label="Time left">{time_cell}</td></tr>'
    )


def dry_run_totals(tiles: list[dict], with_target: bool = True) -> tuple[list[str], list[tuple[str, str]]]:
    """The totals words over the paper runs that were read, and the rounding differences between
    the exact record sums and the rounded rows.

    with_target counts closed trades against the scanner's 30 each; a Strategy Lab pilot has no
    such target and its count stands alone.
    """
    totals = []
    rounding = []
    balances = [tile["balance"] for tile in tiles if tile["read"] and tile["balance"] is not None]
    realized = [tile["realized"] for tile in tiles if tile["read"] and tile["realized"] is not None]
    closed_tiles = [tile for tile in tiles if tile["read"] and tile["closed"] is not None]
    if balances:
        raw_balance = sum(balances, Decimal(0))
        totals.append(f"Paper balance {money(raw_balance)}")
        row_balance = sum((dry_run_two_places(value) for value in balances), Decimal(0))
        if money(raw_balance) != money(row_balance):
            rounding.append(("balance", money(row_balance)))
    if realized or any(tile["realized"] is not None for tile in tiles):
        raw_pnl = sum(realized, Decimal(0))
        totals.append(f"Paper P&amp;L {cents(raw_pnl, signed=True)}")
        row_pnl = sum((dry_run_two_places(value) for value in realized), Decimal(0))
        if cents(raw_pnl, signed=True) != cents(row_pnl, signed=True):
            rounding.append(("pnl", cents(row_pnl, signed=True)))
    if closed_tiles:
        closed_sum = sum(tile["closed"] for tile in closed_tiles)
        if with_target:
            totals.append(f"{closed_sum} of {len(closed_tiles) * DRY_RUN_TRADES_TARGET} closed trades")
        else:
            totals.append(f"{closed_sum} closed {'trade' if closed_sum == 1 else 'trades'}")
    open_count = sum(1 for tile in tiles if tile["open"])
    if open_count:
        totals.append(f"{open_count} open {'position' if open_count == 1 else 'positions'}")
    return totals, rounding


def dry_run_rounding_words(rounding: list[tuple[str, str]]) -> str:
    row_pnl_text = next((value for kind, value in rounding if kind == "pnl"), None)
    row_balance_text = next((value for kind, value in rounding if kind == "balance"), None)
    if row_balance_text is not None and row_pnl_text is not None:
        return f"Rounded rows add to {row_balance_text} and {row_pnl_text}; totals are the exact record sums."
    if row_balance_text is not None:
        return f"Rounded rows add to {row_balance_text}; totals are the exact record sums."
    return f"Rounded rows add to {row_pnl_text}; totals are the exact record sums."


def dry_runs_row(snapshot: dict | None, problem: str = "", built_at: float | None = None, now_ms: int | None = None) -> str:
    """The Dashboard's enlarged Dry Runs card: one row per strategy, in the Dry Runs tab order.

    Each row shows the strategy's own paper run (never the separate Scanner paper book), newest
    version first, and the totals line adds only what the rows read. Exact record totals are
    shown; when the displayed rounded rows add differently, a short rounding note says so.
    """
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    runs = snapshot.get("runs") if isinstance(snapshot, dict) and isinstance(snapshot.get("runs"), dict) else {}
    later = snapshot.get("later") if isinstance(snapshot, dict) and isinstance(snapshot.get("later"), dict) else {}
    note = DRY_ROW_NOTE
    age = data_age_caption(built_at)
    if age:
        note += f" {age}."
    parts = [
        '<section class="dry-row" aria-label="Dry runs">'
        f'<div class="row-head"><h2 class="pnl-heading"><a href="{SCANNER_PATH}">Dry runs &middot; paper money</a></h2>'
        f'<p class="row-note">{html.escape(note)}</p>'
        '<p class="row-note dry-scope">Paper runs: each row is that strategy&#x27;s own paper run. '
        "The Scanner paper book is a separate paper account, shown on the Scanner tab and on each "
        "strategy tab, never added to these rows.</p></div>"
    ]
    if problem:
        parts.append(f"<p class='problem'>{html.escape(problem)}</p>")
    parts.append(dry_run_table_head())
    tiles = []
    for run in DRY_RUNS:
        slug, name = html.escape(run["slug"]), html.escape(run["name"])
        if snapshot is None and not problem:
            parts.append(dry_run_loading_row_html(slug, name))
            continue
        modern = [item for item in later.get(run["slug"]) or () if isinstance(item, dict)]
        entry = modern[0] if modern else (runs.get(run["slug"]) if isinstance(runs.get(run["slug"]), dict) else {})
        if not entry:
            entry = dry_run_placeholder_entry(run)
        paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False, "started": False}
        version = entry.get("version")
        strategy = STRATEGY_BY_SLUG[run["slug"]]
        shown = run
        if version and version != "v1":
            shown = paper_run(run["slug"], run["name"], version)
            pair = dry_run_card_pair(shown, paper)
            version_line = f"Paper run &middot; Run {version} &middot; {pair or DRY_RUN_NO_COIN}"
        elif version == "v1" and "v1" not in strategy["retired_versions"]:
            pair = dry_run_card_pair(run, paper)
            version_line = f"Paper run &middot; Run v1 &middot; {pair or DRY_RUN_NO_COIN}" if pair else "Paper run &middot; Run v1"
        else:
            pair = None
            version_line = ""
        tile = dry_run_tile(shown, entry, now_ms, dry_runs_market_price(snapshot or {}, pair))
        tiles.append(tile)
        parts.append(dry_run_row_html(slug, name, tile, version_line))
    parts.append("</tbody></table></div>")
    totals, rounding = dry_run_totals(tiles)
    read_count = sum(1 for tile in tiles if tile["read"])
    if read_count < len(DRY_RUNS):
        totals.append(f"{read_count} of {len(DRY_RUNS)} paper runs read")
    if rounding:
        totals.append(dry_run_rounding_words(rounding))
    if totals:
        parts.append(
            f'<p class="row-note dry-totals"><strong>Paper runs total</strong> &middot; {" &middot; ".join(totals)}</p>'
        )
    parts.append(strategy_lab_section(snapshot, problem, now_ms, heading_level=3))
    parts.append("</section>")
    return "".join(parts)


STRATEGY_LAB_NOTE = (
    "Standalone single-pair paper runs from the Strategy Lab. Each row is that pilot&#x27;s own run, "
    "read from its own records and its own pair, and is never added to the strategy rows, the "
    "Scanner paper book or any other Dashboard figure. A pilot reads Not started until its "
    "state.json exists."
)


def dry_run_unread_pilot_entry(run: dict) -> dict:
    """A pilot the snapshot holds no reading of: its files were not read, which is not the same as
    not started, so the row says so rather than naming a state."""
    return {"slug": run["slug"], "version": run["version"], "paper": {"read": False}, "bot": "unknown", "read_ms": None}


def strategy_lab_section(
    snapshot: dict | None, problem: str, now_ms: int, heading_level: int = 2,
) -> str:
    """The Strategy Lab pilots' table, a note and a totals line, shared by the Dashboard's Dry
    runs card and the Strategy Lab tab so one figure reads the same in both.

    Each row is one pilot's own run: its balance, closed and open trades and state, never added
    to another run's. A pilot with no state.json is Not started with dashes, and the totals line
    adds only the pilots that were read.
    """
    pilots = snapshot.get("pilots") if isinstance(snapshot, dict) and isinstance(snapshot.get("pilots"), dict) else {}
    loading = snapshot is None and not problem
    tag = f"h{heading_level}"
    parts = [
        f'<div class="lab-section"><{tag} class="lab-heading"><a href="{STRATEGY_LAB_PATH}">Strategy Lab paper pilots</a></{tag}>'
        f'<p class="row-note">{STRATEGY_LAB_NOTE}</p>',
        dry_run_table_head("Paper pilot &middot; pair &middot; state", "Open trades", pilots=True),
    ]
    tiles = []
    for run in STRATEGY_LAB_RUNS:
        if loading:
            parts.append(dry_run_loading_row_html(run["slug"], run["name"], "Open trades"))
            continue
        entry = pilots.get(run["slug"]) if isinstance(pilots.get(run["slug"]), dict) else None
        if entry is None:
            entry = dry_run_unread_pilot_entry(run)
        paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False}
        pair = dry_run_card_pair(run, paper)
        price = dry_runs_market_price(snapshot or {}, pair) if paper.get("started") is not False else None
        tile = dry_run_tile(run, entry, now_ms, price)
        tiles.append(tile)
        parts.append(
            dry_run_row_html(
                run["slug"], run["name"], tile,
                "Strategy Lab pilot"
                + (f" &middot; Run {html.escape(tile['version'])}" if tile["started"] else "")
                + f" &middot; {html.escape(pair or DRY_RUN_NO_COIN)}",
                "Open trades",
            )
        )
    parts.append("</tbody></table></div>")
    if tiles:
        started = sum(1 for tile in tiles if tile["started"])
        totals = [f"{started} of {len(tiles)} pilots started"]
        figures, rounding = dry_run_totals(tiles, with_target=False)
        totals += figures
        unread = sum(1 for tile in tiles if tile["started"] and not tile["read"])
        if unread:
            totals.append(f"{unread} started but not read")
        if rounding:
            totals.append(dry_run_rounding_words(rounding))
        parts.append(
            f'<p class="row-note dry-totals"><strong>Strategy Lab pilots total</strong> &middot; '
            f'{" &middot; ".join(totals)}</p>'
        )
    parts.append("</div>")
    return "".join(parts)


SERVER_LEVEL_WORDS = {"ok": "OK", "watch": "Watch", "act": "Act"}
NOT_AVAILABLE = "not available"


def server_level(kind: str, value: float | None) -> str | None:
    """OK, Watch or Act for one reading against its SERVER_STATS_LIMITS row; None when unread."""
    if value is None:
        return None
    limits = SERVER_STATS_LIMITS[kind]
    if "act_under" in limits:
        if value < limits["act_under"]:
            return "act"
        return "watch" if value < limits["watch_under"] else "ok"
    if value > limits["act_over"]:
        return "act"
    return "watch" if "watch_over" in limits and value > limits["watch_over"] else "ok"


def gb(value: float) -> str:
    return f"{value / GIB:,.1f}"


def manila_clock(milliseconds: int) -> str:
    moment = datetime.fromtimestamp(milliseconds / 1000, tz=MANILA)
    hour = moment.hour % 12 or 12
    return f"{hour}:{moment.minute:02d}:{moment.second:02d} {'AM' if moment.hour < 12 else 'PM'}"


def server_uptime(seconds: float) -> str:
    minutes = int(seconds // 60)
    days, hours = minutes // 1440, minutes % 1440 // 60
    if days:
        return f"{days} {'day' if days == 1 else 'days'}, {hours} h"
    return f"{hours} h {minutes % 60} min"


def server_tile(key: str, label: str, value: str | None, subs: list[str], level: str | None = None) -> str:
    """One reading. An unread one says not available, with no colour, word or older number."""
    if value is None:
        value_html = f'<p class="srv-value na" data-ss-value>{NOT_AVAILABLE}</p>'
        subs, level = [], None
    else:
        value_html = f'<p class="srv-value" data-ss-value>{html.escape(value)}</p>'
    badge = f'<span class="srv-level {level}">{SERVER_LEVEL_WORDS[level]}</span>' if level else ""
    return (
        f'<div class="srv-tile" data-reading="{key}" data-level="{level or "none"}">'
        f'<div class="srv-top"><p class="srv-label">{html.escape(label)}</p>{badge}</div>{value_html}'
        + "".join(f'<p class="srv-sub">{html.escape(sub)}</p>' for sub in subs)
        + "</div>"
    )


def container_tile(key: str, found: dict | None) -> str:
    if found is None:
        return server_tile(key, "Bots", None, [])
    unhealthy, restarting = found["unhealthy"], found["restarting"]
    subs = [f"{len(unhealthy)} unhealthy · {len(restarting)} restarting"]
    if unhealthy:
        subs.append("Unhealthy: " + ", ".join(unhealthy))
    if restarting:
        subs.append("Restarting: " + ", ".join(restarting))
    failing = len(set(unhealthy) | set(restarting))
    value = f"{found['running']} of {found['total']} running"
    return server_tile(key, "Bots", value, subs, server_level("containers_failing", failing))


def server_stats_row(stats: dict | None, now_ms: int | None = None) -> str:
    """The Dashboard's server row from the last background reading, which the page swaps in
    each minute from SERVER_STATS_PATH."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    read_ms = stats.get("read_ms") if isinstance(stats, dict) else None
    readings = stats.get("readings") if isinstance(stats, dict) else None
    if read_ms is None or not isinstance(readings, dict):
        read_line = "Not read yet. The first reading starts with the page service."
        readings = {}
    elif now_ms - read_ms > SERVER_STATS_STALE_S * 1000:
        read_line = f"Last read {manila_clock(read_ms)}, Manila time, too long ago to show."
        readings = {}
    else:
        read_line = f"Last read {manila_clock(read_ms)}, Manila time · refreshes every minute"

    memory = readings.get("memory")
    if memory:
        available = memory["available"]
        memory_tile = server_tile(
            "memory", "Memory available", f"{gb(available)} GB",
            [f"{100 * available / memory['total']:.0f}% of {gb(memory['total'])} GB total"],
            server_level("memory_available_gb", available / GIB),
        )
    else:
        memory_tile = server_tile("memory", "Memory available", None, [])

    cpu, load = readings.get("cpu"), readings.get("load")
    if cpu or load:
        subs, level = [], None
        if load:
            one, five, fifteen = load["loads"]
            cores = f" of {load['cores']}" if load.get("cores") else ""
            subs += [f"Load {five:.2f}{cores}, 5-min average", f"15-min average {fifteen:.2f}"]
            level = server_level("load_15m", fifteen)
        else:
            subs.append(f"Load {NOT_AVAILABLE}")
        value = f"{cpu['busy_pct']:.0f}% busy" if cpu else f"Busy {NOT_AVAILABLE}"
        if cpu:
            subs.insert(0, "Over the last minute" if cpu["window_s"] >= 45 else "Over the last few seconds")
        cpu_tile = server_tile("cpu", "CPU", value, subs, level)
    else:
        cpu_tile = server_tile("cpu", "CPU", None, [])

    def disk_tile(key: str, found: dict | None, where: str) -> str:
        if not found:
            return server_tile(key, "Disk free", None, [])
        return server_tile(
            key, "Disk free", f"{gb(found['free'])} GB",
            [f"{found['free_pct']:.0f}% free on {where}"],
            server_level("disk_free_pct", found["free_pct"]),
        )

    uptime, restart = readings.get("uptime"), readings.get("restart")
    if uptime is not None:
        subs = []
        if restart is None:
            subs.append(f"Restart check {NOT_AVAILABLE}")
        elif restart["needed"]:
            # A no-break space keeps "Dec 10" on one line in the narrow tile.
            since = f" since {manila_date(restart['since_ms']).replace(' ', chr(0xA0))}" if restart.get("since_ms") else ""
            subs.append(f"Restart needed{since}")
        uptime_tile = server_tile("uptime", "Uptime", server_uptime(uptime), subs)
    else:
        uptime_tile = server_tile("uptime", "Uptime", None, [])

    box_memory = readings.get("box_memory")
    if box_memory:
        used_pct = 100 * box_memory["used"] / box_memory["limit"]
        box_memory_tile = server_tile(
            "box_memory", "Memory used", f"{gb(box_memory['used'])} of {gb(box_memory['limit'])} GB",
            [f"{used_pct:.0f}% of its limit"],
            server_level("box_memory_pct", used_pct),
        )
    else:
        box_memory_tile = server_tile("box_memory", "Memory used", None, [])

    return (
        f'<section class="srv-row" id="server-stats" aria-label="Server stats">'
        f'<div class="row-head"><h2 class="pnl-heading">Server stats</h2>'
        f'<p class="row-note srv-read">{html.escape(read_line)}</p></div>'
        '<h3 class="srv-group">Main server</h3><div class="srv-grid">'
        + memory_tile + cpu_tile + disk_tile("disk", readings.get("disk"), "the main drive")
        + container_tile("containers", readings.get("containers")) + uptime_tile
        + f'</div><h3 class="srv-group">Practice box &middot; {html.escape(DRY_RUN_INSTANCE)}</h3><div class="srv-grid">'
        + box_memory_tile + disk_tile("box_disk", readings.get("box_disk"), "its own drive")
        + container_tile("box_containers", readings.get("box_containers"))
        + "</div></section>"
    )


DASHBOARD_ROWS_CSS = """
.dry-row, .srv-row { margin-top: 26px; }
.row-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; margin-bottom: 10px; }
.row-head .pnl-heading { margin: 0; }
.row-head .pnl-heading a { color: inherit; text-decoration: none; }
.row-head .pnl-heading a:hover { color: var(--ink); }
.row-head .pnl-heading a::after { content: " \\203A"; }
.row-note { font-size: 12.5px; color: var(--muted); }
.dash-tile .tb-label .tb-go { color: var(--xemm); }
.bots-card { padding: 4px 16px 10px; background: var(--card); border: 1px solid var(--line); border-radius: 12px; box-shadow: var(--shadow); }
.bots-table { width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums; }
.bots-table thead th { border-top: none; padding: 10px 0 8px 14px; text-align: left; vertical-align: bottom; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.bots-table th:first-child, .bots-table td:first-child { padding-left: 0; }
.bots-table th.num, .bots-table td.num { text-align: right; white-space: nowrap; }
.bots-table tbody td { padding: 11px 0 11px 14px; border-top: 1px solid var(--line); vertical-align: top; }
.bots-table td.num span { display: block; }
.bt-kind { min-width: 220px; }
.bt-kind .bt-name { display: inline-block; margin-right: 8px; font: 650 14px/1.3 system-ui, sans-serif; color: var(--ink); text-decoration: none; }
.bt-kind .bt-name:hover { text-decoration: underline; }
.bt-kind .pnl-note { display: block; margin-top: 3px; }
.bt-meta { display: block; margin-top: 2px; font-size: 12px; color: var(--muted); }
.bt-links { display: flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 5px; }
.bt-link { font-size: 12px; font-weight: 650; color: var(--xemm); text-decoration: none; }
.bt-link:hover { text-decoration: underline; }
.bots-table .pnl-value { font-size: 17px; line-height: 1.25; }
.bots-table .pnl-value.quiet { font-size: 13.5px; color: var(--muted); }
.dry-state { margin-left: 8px; }
.dry-table td.num b.pos { color: var(--ok); }
.dry-table td.num b.neg { color: var(--bad); }
.dry-table td.num b.zero { color: var(--ink); }
.dry-totals { margin-top: 10px; }
.lab-section { margin-top: 22px; }
.lab-heading { margin: 0 0 4px; font: 650 15px/1.3 system-ui, sans-serif; color: var(--ink); }
.lab-heading a { color: inherit; text-decoration: none; }
.lab-heading a:hover { text-decoration: underline; }
.lab-heading a::after { content: " \\203A"; color: var(--muted); }
.lab-section .row-note { margin-bottom: 10px; }
.srv-group { margin: 14px 0 8px; font: 600 13px/1.2 system-ui, sans-serif; color: var(--soft); }
.srv-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(176px, 100%), 1fr)); gap: 12px; }
.srv-tile {
  --lvl: var(--line); display: flex; flex-direction: column; gap: 4px; min-width: 0;
  padding: 12px 14px; background: var(--card); border: 1px solid var(--line);
  border-left: 4px solid var(--lvl); border-radius: 12px; box-shadow: var(--shadow);
}
.srv-tile[data-level="ok"] { --lvl: var(--ok); }
.srv-tile[data-level="watch"] { --lvl: var(--wait); }
.srv-tile[data-level="act"] { --lvl: var(--bad); }
.srv-top { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.srv-label { font-size: 13px; font-weight: 650; color: var(--ink); }
.srv-level { flex: none; padding: 1px 8px; border-radius: 999px; font: 700 11.5px/1.5 system-ui, sans-serif; }
.srv-level.ok { color: var(--ok); background: var(--ok-bg); }
.srv-level.watch { color: var(--wait); background: var(--wait-bg); }
.srv-level.act { color: var(--bad); background: color-mix(in srgb, var(--bad) 16%, var(--card)); }
.srv-value { font: 600 20px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); overflow-wrap: anywhere; }
.srv-value.na { font-size: 15px; font-weight: 500; color: var(--muted); }
.srv-sub { font-size: 12.5px; color: var(--soft); overflow-wrap: anywhere; }
@media (max-width: 520px) {
  .srv-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .srv-tile { padding: 10px 12px; }
  .srv-value { font-size: 18px; }
}
@media (max-width: 720px) {
  .bots-table thead { display: none; }
  .bots-table, .bots-table tbody { display: block; }
  .bots-table tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 10px; padding: 12px 0; border-top: 1px solid var(--line); }
  .bots-table tr:first-child { border-top: none; }
  .bots-table td { padding: 0; border: 0; white-space: normal; }
  /* Named apart: the wide layout's td.num nowrap outranks the plain td rule above. */
  .bots-table td.num { white-space: normal; }
  /* Browsers may break a line between a minus sign and a dollar sign, splitting -$0.09. */
  .bots-table td.num b { white-space: nowrap; }
  .bots-table td.bt-kind { grid-column: 1 / -1; }
  .bots-table td:not(.bt-kind)::before {
    content: attr(data-label); display: block; margin-bottom: 2px;
    font: 600 10px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted);
  }
}
"""

# Swaps in the server row each minute without reloading the page. When the page stops
# answering for longer than SERVER_STATS_STALE_S, the row's numbers give way to not available,
# timed by the browser's own clock so a clock that differs from the server's cannot hide it.
SERVER_STATS_SCRIPT = """<script>
(function () {
  var path = %(path)s, every = %(every)d, stale = %(stale)d, lastOk = Date.now();
  function blank() {
    var row = document.getElementById("server-stats");
    if (!row || row.hasAttribute("data-blank")) return;
    row.setAttribute("data-blank", "");
    row.querySelectorAll("[data-ss-value]").forEach(function (el) {
      el.textContent = "not available"; el.className = "srv-value na";
    });
    row.querySelectorAll(".srv-level, .srv-sub").forEach(function (el) { el.remove(); });
    row.querySelectorAll(".srv-tile").forEach(function (el) { el.setAttribute("data-level", "none"); });
    var line = row.querySelector(".srv-read");
    if (line) line.textContent = "The page did not answer, so these readings are not shown.";
  }
  setInterval(function () {
    fetch(path, { cache: "no-store" }).then(function (answer) {
      if (!answer.ok) throw new Error("status " + answer.status);
      return answer.text();
    }).then(function (markup) {
      var row = document.getElementById("server-stats");
      if (row) row.outerHTML = markup;
      lastOk = Date.now();
    }).catch(function () {
      if (Date.now() - lastOk > stale) blank();
    });
  }, every);
})();
</script>""" % {
    "path": json.dumps(SERVER_STATS_PATH),
    "every": SERVER_STATS_INTERVAL_S * 1000,
    "stale": SERVER_STATS_STALE_S * 1000,
}


def spot_tile_figures(inventory: dict | None, now: datetime) -> tuple[Decimal | None, list[str]]:
    """The Dashboard's Spot XEMM total and notes, from the same tracker file as the Spot XEMM page.

    Latest-run P&L would drop earlier runs and every leftover coin, so it is never a fallback.
    """
    if inventory is None:
        return None, ["Leftover tracker numbers not available"]
    sums = inventory["sums"]
    notes = [
        f"All runs: trading {cents(sums['trading'], signed=True)}"
        f" \u00b7 leftover {cents(sums['leftover'], signed=True)}"
    ]
    if inventory_warning(inventory, now):
        age = format_age((now - inventory["updated"]).total_seconds())
        notes.append(f"Old numbers: tracker last ran {age}")
    return sums["total"], notes


# Each connected type's row on the Dashboard's Bots card repeats the links its type page carries.
BOT_ROW_LINKS = {
    "spot-xemm": (("Scanner", SPOT_SCANNER_PATH), ("Leftovers", LEFTOVERS_PATH), ("Runs", RUNS_PATH)),
    "perps-xemm": (("Scanner", PERP_SCANNER_PATH), ("Profit and positions", PERP_POSITIONS_PATH)),
}
BTC_SPOT_SLUG = "btc-spot-directional"


def signed_pct_text(pct: Decimal | None) -> str:
    """A percent with its sign and two places, or an em dash when there is none to show."""
    if pct is None:
        return "&mdash;"
    sign = "+" if pct > 0 else "\u2212" if pct < 0 else ""
    return f"{sign}{abs(pct.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))}%"


def type_balance_total(type_rows: list[dict], accounts: list[dict]) -> Decimal:
    """The full account valuations of the connectors one bot type's bots use, each account once.

    Card Balances are never summed: they keep only traded-pair assets and repeat a venue two
    bots share. This reads the same valuations the Accounts page totals, so the two agree.
    """
    ids = {
        leg.get("account")
        for row in type_rows
        for leg in row.get("legs") or ()
        if isinstance(leg, dict) and leg.get("account")
    }
    seen: set[str] = set()
    total = Decimal(0)
    for row in accounts:
        account = row.get("account") or ""
        if account not in ids or account in seen or row.get("unavailable"):
            continue
        seen.add(account)
        total += account_valuation(row).get("total") or Decimal(0)
    return total


def balance_cards_section(
    accounts_ready: bool,
    grand: Decimal | None,
    counts: dict | None,
    totals: dict | None,
    count_value: str,
    btc_pnl: Decimal | None,
    btc_skipped: int,
    spot_total: Decimal | None,
) -> str:
    """1a-1d: Start Balance, the clickable Current Balances and Current P&L.

    Start Balance is what the two profit-making strategies started with: current balances less
    BTC Spot Directional's and Spot XEMM's profits, so Current P&L is the two together. Perps
    XEMM's own P&L stays on its Bots row and never enters these cards. Both sides use the same
    market prices, so a price move moves Current Balances and Current P&L together and leaves
    Start Balance fixed.
    """
    placeholder = count_value
    pnl = btc_pnl + spot_total if btc_pnl is not None and spot_total is not None else None
    notes = []
    if spot_total is None:
        notes.append("Spot XEMM tracker not available")
    if btc_skipped:
        notes.append(f"BTC Spot P&L not read for {btc_skipped} bot{'s' if btc_skipped != 1 else ''}")
    start = grand - pnl if grand is not None and pnl is not None else None
    if accounts_ready:
        start_value = money(start) if start is not None else "&mdash;"
        current_value = money(grand)
        pnl_value = cents(pnl, signed=True) if pnl is not None else "&mdash;"
        pnl_tone = "" if pnl is None or abs(pnl) < Decimal("0.005") else ("pos" if pnl > 0 else "neg")
        pnl_pct = pnl / start * 100 if pnl is not None and start is not None and start > 0 else None
        current_splits = []
        if counts is not None:
            current_splits = [
                f'Spot {html.escape(money(totals["spot"]))} \u00b7 Perps {html.escape(money(totals["perps"]))}',
                f'Vault {html.escape(money(totals["vault"]))} \u00b7 {count_value} accounts',
            ]
    else:
        start_value = current_value = pnl_value = placeholder
        pnl_tone = ""
        pnl_pct = None
        current_splits = []
    note_html = "".join(f'<p class="tb-split">{html.escape(note)}</p>' for note in notes)
    return (
        '<div class="dash-cards">'
        '<section class="dash-tile" aria-label="Start balance">'
        '<p class="tb-label">Start Balance</p>'
        f'<p class="tb-value">{start_value}</p>'
        + note_html
        + '</section>'
        '<a class="dash-tile" href="/accounts" aria-label="Current balances">'
        '<p class="tb-label">Current Balances <span class="tb-go">Accounts &rsaquo;</span></p>'
        f'<p class="tb-value">{current_value}</p>'
        + "".join(f'<p class="tb-split">{split}</p>' for split in current_splits)
        + "</a>"
        '<section class="dash-tile" aria-label="Current P&amp;L">'
        '<p class="tb-label">Current P&amp;L</p>'
        f'<p class="tb-value {pnl_tone}">{pnl_value}</p>'
        f'<p class="tb-split">{signed_pct_text(pnl_pct)} of Start Balance</p>'
        '<p class="tb-split">BTC Spot + Spot XEMM</p>'
        "</section></div>"
    )


def bots_section(
    rows: list[dict],
    accounts: list[dict] | None,
    accounts_ready: bool,
    inventory: dict | None,
    now: datetime,
    market_prices: dict[str, Decimal] | None = None,
) -> str:
    """1g-1j: Bots, one row per connected type, each with its own balances and P&L.

    A type with no bots is left out entirely. Each row's Current Balances sums the full account
    valuations of the connectors its bots use (each account once), Start Balance is that less
    the type's own P&L, and Current P&L is the same figure the type's page header shows.
    market_prices holds the same account-snapshot prices the balance totals use.
    """
    parts = [
        '<section class="pnl-section bots-section" aria-label="Bots">',
        '<h2 class="pnl-heading"><a href="/perps-xemm">Bots</a></h2>',
    ]
    connected = [(slug, name, rows_for_type(rows, slug)) for slug, name in BOT_TYPES]
    connected = [item for item in connected if item[2]]
    if not connected:
        parts.append('<p class="row-note">No bot type has a connected bot right now.</p></section>')
        return "".join(parts)
    parts.append(
        '<div class="bots-card"><table class="bots-table"><thead><tr>'
        '<th scope="col" class="bt-kind">Type and links</th>'
        '<th scope="col" class="num">Start Balance</th>'
        '<th scope="col" class="num">Current Balances</th>'
        '<th scope="col" class="num">Current P&amp;L</th>'
        "</tr></thead><tbody>"
    )
    for slug, name, type_rows in connected:
        if slug == SPOT_XEMM_SLUG:
            pnl, notes = spot_tile_figures(inventory, now)
        else:
            pnl, skipped = pnl_sum(type_rows, market_prices=market_prices)
            notes = [skipped_note(skipped)] if skipped else []
        balances = type_balance_total(type_rows, accounts or []) if accounts_ready else None
        if balances is not None and pnl is not None:
            start = balances - pnl
            pct = pnl / start * 100 if start > 0 else None
        else:
            start = pct = None
        if accounts_ready:
            start_cell = money(start) if start is not None else "&mdash;"
            balances_cell = money(balances) if balances is not None else "&mdash;"
        else:
            start_cell = balances_cell = "Loading"
        if pnl is None:
            pnl_cell = '<span class="pnl-value none">&mdash;</span>'
        else:
            tone = tone_of(pnl) or "none"
            pnl_cell = f'<span class="pnl-value {tone}">{html.escape(cents(pnl, signed=True))}</span>'
            if pct is not None:
                pnl_cell += f'<span class="bt-meta">{signed_pct_text(pct)} of Start Balance</span>'
        links = BOT_ROW_LINKS.get(slug) or ()
        links_html = "".join(
            f'<a class="bt-link" href="{path}">{html.escape(label)} &rsaquo;</a>' for label, path in links
        )
        notes_html = "".join(f'<span class="pnl-note">{html.escape(note)}</span>' for note in notes)
        parts.append(
            f'<tr><td class="bt-kind" data-label="Type and links">'
            f'<a class="bt-name" href="/{slug}">{html.escape(name)}</a>'
            f'<span class="bt-meta">{bot_count_text(len(type_rows))}</span>'
            f'<span class="bt-links">{links_html}</span>{notes_html}</td>'
            f'<td class="num" data-label="Start Balance">{start_cell}</td>'
            f'<td class="num" data-label="Current Balances">{balances_cell}</td>'
            f'<td class="num" data-label="Current P&amp;L">{pnl_cell}</td></tr>'
        )
    parts.append("</tbody></table></div></section>")
    return "".join(parts)


def dashboard_body(
    rows: list[dict],
    accounts: list[dict] | None,
    problem: str = "",
    accounts_problem: str = "",
    built_at: float | None = None,
    dry_runs: dict | None = None,
    dry_problem: str = "",
    dry_built_at: float | None = None,
    server_stats: dict | None = None,
    inventory: dict | None = None,
    now: datetime | None = None,
) -> str:
    """Stats only: Start Balance, the clickable Current Balances and Current P&L above the
    Bots card, then the paper Dry Runs card and the server row, which none of the figures above
    count."""
    untyped = rows_for_type(rows, UNLABELED_SLUG)
    body = ['<header class="head"><div><h1>Dashboard</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    if not rows and not problem:
        body.append("<p>No bot containers are running.</p>")

    accounts_ready = accounts is not None and not accounts_problem
    if accounts_ready:
        grand, counts, totals = account_totals(accounts or [])
        count_value = str(len(accounts or []))
        market_prices = account_market_prices(accounts or [])
    else:
        grand, counts, totals = None, None, None
        count_value = "Unavailable" if accounts_problem else "Loading"
        market_prices = {}
    if accounts_problem:
        body.append(f"<p class='problem'>{html.escape(accounts_problem)}</p>")
    now = now or datetime.now(timezone.utc)
    btc_pnl, btc_skipped = pnl_sum(
        rows_for_type(rows, BTC_SPOT_SLUG), market_prices=market_prices
    )
    spot_total, _spot_notes = spot_tile_figures(inventory, now)
    body.append(
        balance_cards_section(
            accounts_ready, grand, counts, totals, count_value, btc_pnl, btc_skipped,
            spot_total,
        )
    )
    body.append(
        bots_section(
            rows, accounts, accounts_ready, inventory, now, market_prices=market_prices
        )
    )

    if untyped:
        untyped_standby = [row.get("bot") or "Unknown bot" for row in untyped if on_standby(row)]
        if untyped_standby:
            detail = (
                f"Unlabeled &middot; {bot_count_text(len(untyped))} on standby: "
                + ", ".join(html.escape(str(name)) for name in untyped_standby)
            )
        else:
            detail = f"Unlabeled &middot; {bot_count_text(len(untyped))}"
        body.append(
            f'<a class="unlabeled-strip" href="/unlabeled">'
            f"<span>{detail}</span>"
            '<span class="open">Open list &rsaquo;</span></a>'
        )
    body.append(dry_runs_row(dry_runs, problem=dry_problem, built_at=dry_built_at))
    body.append(server_stats_row(server_stats))
    return "".join(body)


def page(
    rows: list[dict],
    accounts: list[dict] | None,
    problem: str = "",
    accounts_problem: str = "",
    built_at: float | None = None,
    dry_runs: dict | None = None,
    dry_problem: str = "",
    dry_built_at: float | None = None,
    server_stats: dict | None = None,
    inventory: dict | None = None,
    now: datetime | None = None,
) -> bytes:
    """Dashboard (default): stat tiles only, inside the shared shell and left rail."""
    return document(
        "Dashboard · Hummingbot",
        "dashboard",
        dashboard_body(
            rows,
            accounts,
            problem=problem,
            accounts_problem=accounts_problem,
            built_at=built_at,
            dry_runs=dry_runs,
            dry_problem=dry_problem,
            dry_built_at=dry_built_at,
            server_stats=server_stats,
            inventory=inventory,
            now=now,
        ),
        extra_css=DASHBOARD_ROWS_CSS,
        extra_body=SERVER_STATS_SCRIPT,
    )


def finite_decimal(value: object) -> Decimal | None:
    """A JSON number as Decimal; None for text, true/false, NaN, infinity or an absurd size."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = Decimal(str(value))
    return number if number.is_finite() and abs(number) < Decimal("1e15") else None


def tracker_time(value: object) -> datetime:
    return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def parse_inventory(raw: object) -> dict | None:
    """The tracker's JSON with every number checked, or None.

    One bad row rejects the whole file: the sums cover all rows, so a dropped row would leave
    a page that does not add up. Cost, gain and buy time may be null; those read "not known".
    "frozen_at" is when a withdrawn coin's price was locked; older tracker files leave it out.
    """
    def need(value: object) -> Decimal:
        number = finite_decimal(value)
        if number is None:
            raise ValueError("not a number")
        return number

    def optional(value: object) -> Decimal | None:
        return None if value is None else need(value)

    try:
        sums = {key: need(raw["sums"][key]) for key in ("trading", "leftover", "total", "held_live_usd")}
        coins, holdings = [], []
        for row in raw["rows"]:
            coin = row["coin"]
            if not isinstance(coin, str) or not coin:
                raise ValueError("no coin name")
            coins.append({"coin": coin, **{key: need(row[key]) for key in ("trading", "leftover", "total")}})
            for lot in row["holdings"]:
                if not isinstance(lot["venue"], str) or not isinstance(lot["withdrawn"], bool):
                    raise ValueError("bad holding")
                qty, cost = need(lot["qty"]), optional(lot["cost"])
                holdings.append({
                    "coin": coin, "venue": lot["venue"], "withdrawn": lot["withdrawn"],
                    "qty": qty, "cost": cost, "bid": need(lot["bid"]), "value": need(lot["value_usd"]),
                    "open": optional(lot["open_usd"]), "since": optional(lot["since"]),
                    "frozen": optional(lot.get("frozen_at")) if lot["withdrawn"] else None,
                    "paid": None if cost is None else qty * cost,
                })
        return {"updated": tracker_time(raw["updated_utc"]), "sums": sums, "coins": coins, "holdings": holdings}
    except (KeyError, TypeError, ValueError):
        return None


def parse_inventory_history(text: str) -> list[tuple]:
    """(time, trading, leftover, total) per complete line; damaged lines are skipped."""
    points = []
    for line in text[: text.rfind("\n") + 1].splitlines():
        cells = line.split(",")
        if len(cells) != 6:
            continue
        try:
            moment = tracker_time(cells[0])
            values = [finite_decimal(float(cell)) for cell in cells[1:4]]
        except ValueError:
            continue
        if None not in values:
            points.append((moment, *values))
    points.sort(key=lambda point: point[0])
    step = max(1, math.ceil(len(points) / INVENTORY_HISTORY_POINTS))
    return points[::-1][::step][::-1]  # counted from the end, so the newest point always stays


def load_inventory() -> dict | None:
    """The leftover tracker's latest numbers and their history; None when missing or unreadable."""
    try:
        with open(INVENTORY_PNL_PATH, "rb") as handle:
            data = handle.read(INVENTORY_MAX_BYTES + 1)
        if len(data) > INVENTORY_MAX_BYTES:
            return None
        inventory = parse_inventory(json.loads(data))
    except (OSError, ValueError, RecursionError):
        return None
    if inventory is None:
        return None
    try:
        with open(INVENTORY_HISTORY_PATH, "rb") as handle:
            size = handle.seek(0, os.SEEK_END)
            start = max(0, size - INVENTORY_MAX_BYTES)
            handle.seek(start)
            text = handle.read(INVENTORY_MAX_BYTES).decode("utf-8", "replace")
        # A read that starts mid-file most likely starts mid-line; that line is dropped.
        inventory["history"] = parse_inventory_history(text.split("\n", 1)[-1] if start else text)
    except OSError:
        inventory["history"] = []
    return inventory


def cents(value: Decimal, signed: bool = False) -> str:
    """Dollars with two decimals, so a column of small gains and losses lines up."""
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "\u2212" if rounded < 0 else "+" if signed and rounded > 0 else ""
    return f"{sign}${abs(rounded):,.2f}"


def coin_price(value: Decimal) -> str:
    """Four significant digits and never an exponent: 0.00003652, 1.945, 87,250.00."""
    return f"{value:,.{max(2, 3 - value.adjusted()) if value else 2}f}"


def tone_of(value: Decimal | None) -> str:
    return "" if not value else "pos" if value > 0 else "neg"


def held_time(since: Decimal | None, now: datetime, frozen: Decimal | None = None) -> str:
    """How long a coin was held, up to the moment its price was locked if it was withdrawn."""
    if since is None:
        return "not known"
    end = now.timestamp() if frozen is None else float(frozen)
    hours = max(0, int((end - float(since)) // 3600))
    return f"{hours} h" if hours < 72 else f"{hours // 24} d"


def inventory_warning(inventory: dict, now: datetime) -> str:
    """A warning once the tracker has missed three cycles, else nothing."""
    seconds = (now - inventory["updated"]).total_seconds()
    if seconds <= INVENTORY_STALE_SECONDS:
        return ""
    age = html.escape(format_age(seconds))
    return f'<p class="problem">Old numbers: the leftover tracker last ran {age}. Prices may have moved since.</p>'


def inventory_age(inventory: dict, now: datetime) -> str:
    """When the tracker last ran, as a warning once it has missed three cycles."""
    age = html.escape(format_age((now - inventory["updated"]).total_seconds()))
    return inventory_warning(inventory, now) or f'<p class="acct">Leftover tracker updated {age}</p>'


def leftover_split(inventory: dict) -> tuple[Decimal, Decimal] | None:
    """The leftover result as (sold, still held); None when a buy price is unknown, so no honest split."""
    holdings = inventory["holdings"]
    if any(lot["open"] is None for lot in holdings):
        return None
    held = sum((lot["open"] for lot in holdings if not lot["withdrawn"]), Decimal(0))
    return inventory["sums"]["leftover"] - held, held


def leftover_tiles(inventory: dict) -> str:
    """Trading profit, leftover result, their sum, and coins held against the buying limit."""
    sums = inventory["sums"]
    split = leftover_split(inventory)
    leftover_note = "Coins already sold and coins still held" if split is None else (
        f"Sold {cents(split[0], signed=True)} \u00b7 Still held {cents(split[1], signed=True)}"
    )
    tiles = []
    for label, key, note in (
        ("Trading profit", "trading", "Matched buys and sells, after fees"),
        ("Leftover coins", "leftover", leftover_note),
        ("Real total", "total", "The number to judge by"),
    ):
        tone = tone_of(sums[key])
        tiles.append(
            f'<section class="dash-tile" aria-label="{label}"><p class="tb-label">{label}</p>'
            f'<p class="tb-value{" " + tone if tone else ""}">{html.escape(cents(sums[key], signed=True))}</p>'
            f'<p class="tb-split">{note}</p></section>'
        )
    held = sums["held_live_usd"]
    over = held > LEFTOVER_CAP_USD
    share = min(Decimal(100), max(Decimal(0), held / LEFTOVER_CAP_USD * 100))
    note = f"Over the {cents(LEFTOVER_CAP_USD)} limit" if over else f"Of the {cents(LEFTOVER_CAP_USD)} limit"
    tiles.append(
        '<section class="dash-tile" aria-label="Coins held now"><p class="tb-label">Coins held now</p>'
        f'<p class="tb-value">{html.escape(cents(held))}</p>'
        f'<p class="tb-split">{html.escape(note)}, sold coins not counted</p>'
        f'<div class="meter{" over" if over else ""}"><i style="width:{share:.0f}%"></i></div></section>'
    )
    return f'<div class="dash-cards lo-tiles">{"".join(tiles)}</div>'


def pair_label(pair: str | None) -> str:
    """A pair as the summary writes it, with two identical halves shown once."""
    text = (pair or "").strip()
    halves = [part.strip() for part in text.split("/")]
    if len(halves) == 2 and halves[0] and halves[0] == halves[1]:
        return halves[0]
    return text


def run_venue_name(venue: str) -> str:
    """A summary venue as the table shows it, using the page's venue names."""
    name = venue.strip()
    if name.lower().endswith(" spot"):
        name = name[:-5].strip()
    key = name.lower()
    if key in LEFTOVER_VENUE_NAMES:
        return LEFTOVER_VENUE_NAMES[key]
    if key in {"gate_io", "gate"}:
        return "Gate"
    return venue_name(key)


def load_spot_xemm_runs() -> list[dict]:
    """Every Spot XEMM run summary, newest first. Other strategies never reach the table."""
    try:
        paths = sorted(RUNS_ROOT.glob(RUN_SUMMARY_GLOB)) if RUNS_ROOT.is_dir() else []
    except OSError as exc:
        logger.warning("run summaries unavailable: %s", type(exc).__name__)
        return []
    newest: dict[int, tuple[int, dict]] = {}
    for path in paths:
        summary, modified = cached_run_summary(path)
        if summary is None or strategy_kind(summary["settings"]) != "spot-xemm":
            continue
        kept = newest.get(summary["run"])
        if kept is None or modified > kept[0]:
            newest[summary["run"]] = (modified, summary)

    def when_of(run: dict) -> int | None:
        return run["start"] if run["start"] is not None else run["end"]

    runs = [summary for _modified, summary in newest.values()]
    runs.sort(key=lambda run: (when_of(run) is not None, when_of(run) or 0, run["run"]), reverse=True)
    return runs


def runs_body(runs: list[dict], inventory: dict | None = None, now: datetime | None = None) -> str:
    """The leftovers page's four tiles, then one table of Spot XEMM runs, newest first."""
    if inventory is None:
        age, tiles = "", '<p class="empty-type">Leftover coin numbers are not available right now.</p>'
    else:
        age = inventory_age(inventory, now or datetime.now(timezone.utc))
        tiles = leftover_tiles(inventory)
    count = len(runs)
    noun = "run" if count == 1 else "runs"
    lines = []
    for run in runs:
        when = run["start"] if run["start"] is not None else run["end"]
        date = manila_date(when) if when is not None else NOT_READ
        pnl = run.get("pnl")
        pnl_class = " ".join(filter(None, ("num", tone_of(pnl) if pnl is not None else "unread")))
        pnl_text = NOT_READ if pnl is None else money(pnl, signed=True)
        volume = run.get("volume")
        volume_class = "num" if volume is not None else "num unread"
        volume_text = NOT_READ if volume is None else money(volume)
        venues = ", ".join(run_venue_name(venue) for venue in run.get("venues") or [])
        lines.append(
            f'<tr><th scope="row">{html.escape("Run %s" % run["run"])}</th>'
            f'<td>{html.escape(date)}</td>'
            f'<td class="{pnl_class}">{html.escape(pnl_text)}</td>'
            f'<td>{html.escape(pair_label(run.get("pair")))}</td>'
            f'<td>{html.escape(venues)}</td>'
            f'<td class="{volume_class}">{html.escape(volume_text)}</td></tr>'
        )
    head = "".join(
        f'<th scope="col"{num}>{label}</th>'
        for label, num in (
            ("Run", ""),
            ("Date", ""),
            ("Net P&amp;L", ' class="num"'),
            ("Pair", ""),
            ("Venues", ""),
            ("Volume", ' class="num"'),
        )
    )
    return (
        '<header class="head"><div><h1>Runs</h1>'
        "<p>Read only. Every reviewed Spot XEMM run, newest first. It refreshes every 10 minutes.</p>"
        '<p class="acct"><a href="/spot-xemm">&lsaquo; Back to Spot XEMM</a></p>'
        f"{age}</div></header>{tiles}"
        f'<section class="runs-card"><h2>{count} {noun}</h2>'
        "<p>Net P&amp;L and volume as each run's review gives them, USDT and USDC counted as $1. Dates in Manila.</p>"
        '<div class="runs-scroll" tabindex="0" role="region" aria-label="Spot XEMM runs">'
        f'<table class="runs-table"><thead><tr>{head}</tr></thead><tbody>{"".join(lines)}</tbody></table>'
        "</div></section>"
    )


def runs_page(runs: list[dict], inventory: dict | None = None, now: datetime | None = None) -> bytes:
    """Spot XEMM's reviewed runs in one table, under the same four tiles as the leftovers page."""
    return document(
        "Runs · Hummingbot",
        "bots",
        runs_body(runs, inventory, now),
        tabs=type_tabs("spot-xemm"),
        extra_css=RUNS_CSS,
    )


def page_chips(slug: str) -> str:
    """The row of links to a bot type's own pages, set directly above its top cards."""
    links = "".join(
        f'<a class="page-chip" href="{path}">{html.escape(name)}<span aria-hidden="true">&rarr;</span></a>'
        for name, path in CHIP_PAGES[slug]
    )
    label = html.escape(f"{BOT_TYPE_NAMES[slug]} pages")
    return f'<nav class="page-chips" aria-label="{label}">{links}</nav>'


def leftover_summary(inventory: dict | None, now: datetime | None = None) -> str:
    """The block above the Spot XEMM cards: a warning when the tracker's numbers are old or
    missing, then the page chips, then the four tiles."""
    chips = page_chips(SPOT_XEMM_SLUG)
    if inventory is None:
        return f'<p class="problem">Leftover coin numbers are not available right now.</p>{chips}'
    warning = inventory_warning(inventory, now or datetime.now(timezone.utc))
    return f"{warning}{chips}{leftover_tiles(inventory)}"


RUNS_CSS = """
.acct a { color: var(--soft); text-underline-offset: 3px; }
.runs-card { margin: 0 0 16px; padding: 18px 20px 20px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
.runs-card h2 { margin: 0 0 4px; font: 20px/1.15 Georgia, serif; }
.runs-card > p { margin: 0 0 14px; font-size: 13px; color: var(--muted); }
.runs-scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.runs-table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.runs-table th, .runs-table td { padding: 11px 8px; text-align: left; border-bottom: 1px solid var(--line); color: var(--ink); }
.runs-table th:first-child, .runs-table td:first-child { padding-left: 0; }
.runs-table th:last-child, .runs-table td:last-child { padding-right: 0; }
.runs-table thead th { font-size: 12px; font-weight: 500; color: var(--muted); }
.runs-table .num { text-align: right; }
.runs-table tbody th { font-weight: 650; }
.runs-table .pos { color: var(--ok); }
.runs-table .neg { color: var(--bad); }
.runs-table .unread { color: var(--muted); }
"""


LEFTOVERS_CSS = """
.acct a { color: var(--soft); text-underline-offset: 3px; }
.lo-card { margin: 0 0 16px; padding: 18px 20px 20px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
.lo-card h2 { margin: 0 0 4px; font: 20px/1.15 Georgia, serif; }
.lo-card > p { margin: 0 0 14px; font-size: 13px; color: var(--muted); }
.lo-two { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(380px, 100%), 1fr)); gap: 0 16px; align-items: start; }
.lo-scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.lo-table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.lo-table th, .lo-table td { padding: 9px 8px; text-align: right; border-bottom: 1px solid var(--line); color: var(--ink); }
.lo-table th:first-child { position: sticky; left: 0; padding-left: 0; text-align: left; background: var(--card); }
.lo-table thead th { font-size: 12px; font-weight: 500; color: var(--muted); }
.lo-table small { display: block; font-size: 12px; font-weight: 500; color: var(--muted); }
.lo-table .lo-sum th, .lo-table .lo-sum td { font-weight: 650; }
.lo-table .pos, .lo-val.pos { color: var(--ok); }
.lo-table .neg, .lo-val.neg { color: var(--bad); }
.lo-bar { display: grid; grid-template-columns: 112px minmax(0, 1fr) 68px; gap: 10px; align-items: center; padding: 5px 0; font-size: 13px; }
.lo-sub { grid-column: 1 / -1; margin: -7px 0 6px; font-size: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.lo-more { margin-top: 10px; font-size: 13px; }
.lo-more summary { cursor: pointer; padding: 6px 0; color: var(--soft); }
.lo-val { text-align: right; font-weight: 650; font-variant-numeric: tabular-nums; }
.lo-track { position: relative; height: 22px; }
.lo-track i { position: absolute; min-width: 2px; border-radius: 2px; }
.lo-track .zero { top: -5px; bottom: -5px; width: 1px; min-width: 1px; background: var(--muted); }
.c-pos { background: var(--ok); } .c-neg { background: var(--bad); } .c-all { background: var(--soft); }
.c-trading { background: var(--xemm); } .c-leftover { background: var(--arb); }
.lo-key { display: flex; flex-wrap: wrap; gap: 6px 18px; margin: 0 0 12px; font-size: 13px; color: var(--soft); }
.lo-key i { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 2px; }
.lo-plot { position: relative; height: 230px; margin-left: 46px; }
.lo-plot svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.lo-plot polyline { fill: none; stroke-width: 2.5; vector-effect: non-scaling-stroke; }
.lo-plot .s-trading { stroke: var(--xemm); } .lo-plot .s-leftover { stroke: var(--arb); } .lo-plot .s-total { stroke: var(--ink); }
.lo-tick { position: absolute; left: 0; right: 0; border-top: 1px solid var(--line); }
.lo-tick.zero { border-color: var(--muted); }
.lo-tick span { position: absolute; white-space: nowrap; right: 100%; top: -8px; padding-right: 8px; font-size: 12px; line-height: 16px; color: var(--muted); }
.lo-times { display: flex; justify-content: space-between; margin: 8px 0 0 46px; font-size: 12px; color: var(--muted); }
"""


def signed_percent(share: Decimal) -> str:
    return f"{share:+.1f}%".replace("-", "\u2212")


def lot_venue(lot: dict) -> str:
    return LEFTOVER_VENUE_NAMES.get(lot["venue"], venue_name(lot["venue"]))


def total_of(lots: list[dict], key: str) -> Decimal | None:
    values = [lot[key] for lot in lots]
    return None if None in values else sum(values, Decimal(0))


def holdings_table(lots: list[dict], now: datetime, sold: bool = False, extra: tuple = ()) -> str:
    """Every number for the coins held, or for the coins sold. extra adds (label, small, gain) total rows."""
    def cell(value: Decimal | None, text: str = "", tone: str = "") -> str:
        shown = html.escape(text) if value is not None else "not known"
        return f'<td class="{tone}">{shown}</td>' if tone else f"<td>{shown}</td>"

    def gain_cells(gain: Decimal | None, paid: Decimal | None) -> str:
        share = gain / paid * 100 if gain is not None and paid else None
        percent = "" if share is None else signed_percent(share)
        dollars = "" if gain is None else cents(gain, signed=True)
        return cell(gain, dollars, tone_of(gain)) + cell(share, percent, tone_of(share))

    lines = []
    for lot in sorted(lots, key=lambda lot: lot["value"], reverse=True):
        paid = lot["paid"]
        lines.append(
            f'<tr><th scope="row">{html.escape(lot["coin"])}<small>{html.escape(lot_venue(lot))}</small></th>'
            f'<td>{lot["qty"]:,.{0 if abs(lot["qty"]) >= 1000 else 2}f}</td>'
            + cell(lot["cost"], "" if lot["cost"] is None else "$" + coin_price(lot["cost"]))
            + f'<td>${coin_price(lot["bid"])}</td>'
            + cell(paid, "" if paid is None else cents(paid))
            + f'<td>{html.escape(cents(lot["value"]))}</td>'
            + gain_cells(lot["open"], paid)
            + f'<td>{held_time(lot["since"], now, lot["frozen"])}</td></tr>'
        )
    paid, gain = total_of(lots, "paid"), total_of(lots, "open")
    name = ("Listed here" if extra else "Sold") if sold else "All held"
    lines.append(
        f'<tr class="lo-sum"><th scope="row">{name}</th><td></td><td></td><td></td>'
        + cell(paid, "" if paid is None else cents(paid))
        + f'<td>{html.escape(cents(total_of(lots, "value")))}</td>{gain_cells(gain, paid)}<td></td></tr>'
    )
    for label, small, change in extra:
        under = f"<small>{html.escape(small)}</small>" if small else ""
        lines.append(
            f'<tr class="lo-sum"><th scope="row">{html.escape(label)}{under}</th>' + "<td></td>" * 5
            + cell(change, cents(change, signed=True), tone_of(change)) + "<td></td><td></td></tr>"
        )
    columns = (
        "Coin", "Amount", "Bought at", "Last price" if sold else "Price now", "Paid", "Worth" if sold else "Worth now",
        "P&amp;L $", "P&amp;L %", "Held for",
    )
    head = "".join(f'<th scope="col">{column}</th>' for column in columns)
    region = "Sold coins" if sold else "Coins still held, all numbers"
    return (
        f'<div class="lo-scroll" tabindex="0" role="region" aria-label="{region}">'
        f'<table class="lo-table"><thead><tr>{head}</tr></thead><tbody>{"".join(lines)}</tbody></table></div>'
    )


def held_bars(lots: list[dict], now: datetime) -> str:
    """One bar per coin still held: what selling it now would make or lose, best first."""
    ranked = sorted(lots, key=lambda lot: (lot["open"] is not None, lot["open"] or Decimal(0)), reverse=True)
    rows, under = [], []
    for lot in ranked:
        gain, paid = lot["open"], lot["paid"]
        spans = [] if gain is None else [(Decimal(0), gain, "c-pos" if gain >= 0 else "c-neg")]
        rows.append((f'{lot["coin"]} \u00b7 {lot_venue(lot)}', spans, gain))
        facts = [signed_percent(gain / paid * 100)] if gain is not None and paid else []
        facts += [
            "bought " + ("not known" if lot["cost"] is None else "$" + coin_price(lot["cost"])),
            f'now ${coin_price(lot["bid"])}',
            f'worth {cents(lot["value"])}',
            "held time not known" if lot["since"] is None else f'held {held_time(lot["since"], now, None)}',
        ]
        under.append(" \u00b7 ".join(facts))
    return bar_rows(rows, amount=lambda value: "not known" if value is None else cents(value, signed=True), under=under)


def held_card(lots: list[dict], now: datetime) -> str:
    opening = '<section class="lo-card"><h2>Coins still held</h2>'
    if not lots:
        return f'{opening}<p class="empty-type">No coins held.</p></section>'
    paid, gain = total_of(lots, "paid"), total_of(lots, "open")
    together = ""
    if paid and gain is not None:
        together = (
            f" Together {cents(gain, signed=True)} ({signed_percent(gain / paid * 100)}): "
            f'paid {cents(paid)}, worth {cents(total_of(lots, "value"))} now.'
        )
    return (
        f"{opening}<p>What selling each one now would make or lose, after the sale fee. Best first."
        f'{html.escape(together)}</p>{holdings_table(lots, now)}</section>'
    )


def sold_card(inventory: dict, now: datetime) -> str:
    """Coins shown as Sold, one row each, then how they add up to the Sold figure on the top card."""
    lots = [lot for lot in inventory["holdings"] if lot["withdrawn"]]
    if not lots:
        return ""
    if all(lot["frozen"] is not None for lot in lots):
        note = "Sold coins show the last price on file, so they no longer move; their real sale prices are not on file."
    else:
        note = "Sold coins are valued at today's price; their real sale prices are not on file."
    split, extra = leftover_split(inventory), ()
    if split is not None:
        sold = split[0]
        extra = (("Other sales", "on our exchanges", sold - total_of(lots, "open")), ("All sold", "", sold))
        note += " All sold is the Sold figure on the Leftover coins card."
    return (
        f'<section class="lo-card"><h2>Sold coins</h2><p>{note}</p>'
        f"{holdings_table(lots, now, sold=True, extra=extra)}</section>"
    )


def bar_rows(rows: list[tuple], amount=lambda value: cents(value, signed=True), under: list[str] | None = None) -> str:
    """Rows of (label, [(from, to, colour)], result) drawn on one shared dollar scale.

    under gives each row one line of small print below it."""
    ends = [end for _label, spans, _result in rows for start, stop, _colour in spans for end in (start, stop)]
    low, high = min([Decimal(0), *ends]), max([Decimal(0), *ends])
    width = (high - low) or Decimal(1)
    zero = f'<i class="zero" style="left:{-low / width * 100:.2f}%"></i>'
    parts = []
    for row, (label, spans, result) in enumerate(rows):
        height = 100 // max(1, len(spans))
        small = f'<small class="lo-sub">{html.escape(under[row])}</small>' if under else ""
        bars = "".join(
            f'<i class="{colour}" style="left:{(min(start, stop) - low) / width * 100:.2f}%;'
            f'width:{abs(stop - start) / width * 100:.2f}%;top:{index * height}%;height:{height - 8}%"></i>'
            for index, (start, stop, colour) in enumerate(spans)
        )
        parts.append(
            f'<div class="lo-bar"><span>{html.escape(label)}</span><div class="lo-track">{zero}{bars}</div>'
            f'<span class="lo-val {tone_of(result)}">{html.escape(amount(result))}</span>{small}</div>'
        )
    return "".join(parts)


def money_steps(inventory: dict) -> str:
    """Trading profit, then what each group of leftover coins added or took, then the real total."""
    sums = inventory["sums"]
    steps = [("Trading profit", sums["trading"])]
    split = leftover_split(inventory)
    if split is None:
        steps.append(("Leftover coins", sums["leftover"]))  # no buy price, so no honest split
    else:
        steps += [("Sold", split[0]), ("Still held", split[1])]
    rows, running = [], Decimal(0)
    for label, change in steps:
        rows.append((label, [(running, running + change, "c-pos" if change >= 0 else "c-neg")], change))
        running += change
    rows.append(("Real total", [(Decimal(0), sums["total"], "c-all")], sums["total"]))
    return bar_rows(rows)


def chart_ticks(low: Decimal, high: Decimal) -> list[Decimal]:
    """Round dollar steps covering low to high, five or so lines at most."""
    span = max(high - low, Decimal("0.04"))
    unit = Decimal(10) ** (span / 4).adjusted()
    step = next(unit * size for size in (1, 2, 5, 10) if unit * size * 4 >= span)
    first, last = math.floor(low / step), math.ceil(high / step)
    return [step * index for index in range(first, max(last, first + 1) + 1)]


def history_chart(history: list[tuple]) -> str:
    if len(history) < 2 or history[0][0] == history[-1][0]:
        return '<p class="empty-type">Not enough history yet. The tracker adds one point per cycle.</p>'
    values = [value for point in history for value in point[1:]]
    ticks = chart_ticks(min([Decimal(0), *values]), max([Decimal(0), *values]))
    low, high = ticks[0], ticks[-1]
    start, end = history[0][0], history[-1][0]
    lines, key = [], []
    for column, (name, label) in enumerate(
        (("trading", "Trading"), ("leftover", "Leftover"), ("total", "Real total")), start=1
    ):
        points = " ".join(
            f"{(point[0] - start) / (end - start) * 1000:.1f},{(high - point[column]) / (high - low) * 1000:.1f}"
            for point in history
        )
        lines.append(f'<polyline class="s-{name}" points="{points}"/>')
        colour = "background:var(--ink)" if name == "total" else ""
        key.append(
            f'<span><i class="c-{name}" style="{colour}"></i>{label} '
            f"{html.escape(cents(history[-1][column], signed=True))}</span>"
        )
    grid = "".join(
        f'<div class="lo-tick{" zero" if not tick else ""}" style="top:{(high - tick) / (high - low) * 100:.2f}%">'
        f"<span>{html.escape(axis_dollars(tick))}</span></div>"
        for tick in ticks
    )
    times = "".join(
        f"<span>{html.escape(manila_time(int(moment.timestamp() * 1000)))}</span>" for moment in (start, end)
    )
    return (
        f'<div class="lo-key">{"".join(key)}</div><div class="lo-plot" role="img" '
        f'aria-label="Trading, leftover and real total in dollars over time">{grid}'
        f'<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">{"".join(lines)}</svg></div>'
        f'<div class="lo-times">{times}</div>'
    )


def axis_dollars(value: Decimal) -> str:
    sign = "\u2212" if value < 0 else ""
    return f"{sign}${abs(value):,.{0 if value == value.to_integral_value() else 2}f}"


def leftovers_body(inventory: dict | None, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    head = (
        f'<header class="head"><div><h1>{LEFTOVERS_NAME}</h1>'
        "<p>Read only. All Spot XEMM runs on file. It refreshes every 10 minutes.</p>"
        '<p class="acct"><a href="/spot-xemm">&lsaquo; Back to Spot XEMM</a></p>'
    )
    if inventory is None:
        return (
            f"{head}</div></header>"
            '<p class="empty-type">The leftover tracker\'s file is missing or could not be read, '
            "so no numbers are shown. They return after its next good run.</p>"
        )
    coins = sorted(inventory["coins"], key=lambda row: row["total"], reverse=True)
    small = Decimal("0.05")
    shown = [row for row in coins if max(abs(row["trading"]), abs(row["leftover"])) >= small]
    hidden = len(coins) - len(shown)
    left_out = f" {hidden} with under 5 cents either way left out." if hidden else ""
    by_coin = bar_rows([
        (row["coin"], [(Decimal(0), row["trading"], "c-trading"), (Decimal(0), row["leftover"], "c-leftover")], row["total"])
        for row in shown
    ])
    held = [lot for lot in inventory["holdings"] if not lot["withdrawn"]]
    return (
        f"{head}{inventory_age(inventory, now)}</div></header>{leftover_tiles(inventory)}"
        f"{held_card(held, now)}{sold_card(inventory, now)}"
        '<div class="lo-two"><section class="lo-card"><h2>Where the money went</h2>'
        f"<p>From trading profit down to the real total.</p>{money_steps(inventory)}</section>"
        f'<section class="lo-card"><h2>Result by coin</h2><p>Best first.{left_out}</p>'
        '<div class="lo-key"><span><i class="c-trading"></i>Trading</span>'
        f'<span><i class="c-leftover"></i>Leftover</span></div>{by_coin}</section></div>'
        '<section class="lo-card"><h2>Over time</h2><p>One point per tracker run, times in Manila.</p>'
        f'{history_chart(inventory["history"])}</section>'
    )


def leftovers_page(inventory: dict | None, now: datetime | None = None) -> bytes:
    """Spot XEMM's trading profit next to what its leftover coins earned or lost."""
    return document(
        f"{LEFTOVERS_NAME} · Hummingbot",
        "bots",
        leftovers_body(inventory, now),
        tabs=type_tabs("spot-xemm"),
        extra_css=LEFTOVERS_CSS,
    )


SPOT_SCANNER_PROBLEMS = {
    "missing": "The scanner's file is not there, so there is nothing to show yet.",
    "failed": "The page could not open the scanner's file.",
    "partial": (
        "The scanner's file was half-written or damaged when the page read it. The scanner writes "
        "a new one about every 2 minutes, and this page reloads by itself."
    ),
    "too-large": (
        f"The scanner's file is larger than the {SPOT_SCANNER_MAX_BYTES // 2**20} MB this page reads, "
        "so it was not read."
    ),
    "shape": "The scanner's file has no check time, required edge or list of routes, so nothing is shown.",
}
SPOT_SCANNER_LINE = "These are price gaps after fees at the time of the check, not trades or profit."
SPOT_SCANNER_SIDES = {"buy": "Buy", "sell": "Sell"}
# volume_check value: words and colour class.
SPOT_SCANNER_VOLUME_CHECKS = {
    "ok": ("OK", "ok"),
    "suspect": ("Suspect", "bad"),
    "no_prints": ("No trades in the sample", "none"),
    "not_checked": ("Not checked", "none"),
    "n/a": ("Not available", "none"),
}
# A blocker such as net<5bp or hedge_top<24usd names what fell short and the scanner's own limit,
# so the limit is read from the blocker, never typed here.
SPOT_SCANNER_LIMIT_RE = re.compile(r"^([a-z_]+)<([0-9]+(?:\.[0-9]+)?)(bp|usd)$")
SPOT_SCANNER_LIMITS = {
    "net": "Edge after fees under {}",
    "maker_top": "Maker exchange has under {} at its best price",
    "hedge_top": "Hedge exchange has under {} at its best price",
}
SPOT_SCANNER_FLAGS = {
    "wide_gap": "Prices on the two exchanges are too far apart to trust",
    "stale_book": "An order book was too old when measured",
    "suspect_volume": "Under half of recent trading on the maker exchange was at its best prices",
}
SPOT_SCANNER_COLUMNS = (
    ("Coin", ""),
    ("Side", "sx-side"),
    ("Maker → hedge", "sx-route"),
    ("Edge after fees", "num"),
    ("Vs required edge", "sx-gap"),
    ("Largest order", "num"),
    ("Maker spread", "num"),
    ("24 h volume", "num"),
    ("Hours in profit", "num"),
    ("Volume check", "sx-vc"),
)
SPOT_SCANNER_FAILED_COLUMNS = (
    ("Coin", ""),
    ("Side", "sx-side"),
    ("Maker → hedge", "sx-route"),
    ("Edge after fees", "num"),
    ("Why it did not pass", "sx-wide"),
)


def spot_scanner_clock() -> datetime:
    """The moment a check's age is judged against; tests set it to a fixed time."""
    return datetime.now(timezone.utc)


def spot_scanner_text(value: object, limit: int = 40) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def spot_scanner_number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) else None


def spot_scanner_count(value: object) -> int | None:
    number = spot_scanner_number(value)
    if number is None or number < 0 or number != int(number):
        return None
    return int(number)


def spot_scanner_time(value: object) -> datetime | None:
    """asof, ISO 8601 such as 2026-12-25T04:32:59Z; a time without a zone is not trusted."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def spot_scanner_venue(connector: str) -> str:
    """binance_spot reads Binance, okx_spot OKX and gate_io_spot Gate, as on the Runs page."""
    name = connector[:-5] if connector.endswith("_spot") else connector
    return run_venue_name(name)


def spot_scanner_route(item: object) -> dict | None:
    """One corridor as the page shows it; None when it lacks its coin or either exchange."""
    if not isinstance(item, dict):
        return None
    coin = spot_scanner_text(item.get("base"))
    maker = spot_scanner_text(item.get("maker"))
    hedge = spot_scanner_text(item.get("taker"))
    if not (coin and maker and hedge):
        return None
    persist = item.get("persist") if isinstance(item.get("persist"), dict) else {}
    blockers = item.get("blockers") if isinstance(item.get("blockers"), list) else []
    side = spot_scanner_text(item.get("side")).lower()
    return {
        "coin": coin,
        "side": side if side in SPOT_SCANNER_SIDES else "",
        "maker": spot_scanner_venue(maker),
        "hedge": spot_scanner_venue(hedge),
        "maker_quote": spot_scanner_text(item.get("maker_quote")),
        "hedge_quote": spot_scanner_text(item.get("taker_quote")),
        "edge": spot_scanner_number(item.get("net_at_clip_bps")),
        "capacity": spot_scanner_number(item.get("capacity_usd")),
        "capacity_open": item.get("capacity_open") is True,
        "spread": spot_scanner_number(item.get("maker_spread_bps")),
        "spread_cap": spot_scanner_number(item.get("spread_cap_bps")),
        "volume": spot_scanner_number(item.get("maker_vol_usd")),
        "hours_profit": spot_scanner_count(persist.get("hours_in_profit")),
        "hours_covered": spot_scanner_count(persist.get("coverage_hours")),
        "volume_check": spot_scanner_text(item.get("volume_check")).lower(),
        "lead": item.get("lead") is True,
        "clears": item.get("strategy_ready") is True,
        "blockers": [text for text in (spot_scanner_text(value, 80) for value in blockers) if text],
    }


def corridor_scan_fields(body: object, parse_route) -> tuple[dict, dict] | None:
    """The fields both corridor scanners share from corridors.json, plus the raw stats;
    None without the scan time, the required edge or the list of routes."""
    if not isinstance(body, dict):
        return None
    settings = body.get("settings") if isinstance(body.get("settings"), dict) else {}
    stats = body.get("stats") if isinstance(body.get("stats"), dict) else {}
    asof = spot_scanner_time(body.get("asof"))
    required = spot_scanner_number(settings.get("required_edge_bps"))
    corridors = body.get("corridors")
    if asof is None or required is None or not isinstance(corridors, list):
        return None
    return {
        "state": "ok",
        "asof": asof,
        "required": required,
        "clip": spot_scanner_number(settings.get("clip_usd")),
        "coins": spot_scanner_count(stats.get("assets_on_2plus_venues")),
        "screened": spot_scanner_count(stats.get("corridors_screened")),
        "measured": spot_scanner_count(stats.get("measured")),
        "routes": [route for route in map(parse_route, corridors) if route is not None],
    }, stats


def parse_spot_scanner(body: object) -> dict | None:
    """corridors.json's check time, required edge, counts and routes; None without the check
    time, the required edge or the list of routes."""
    fields = corridor_scan_fields(body, spot_scanner_route)
    return fields[0] if fields is not None else None


def read_corridors(path: Path, limit: int, name: str) -> dict:
    """A scanner's corridors.json as {"state": "read", "body": ...}, or {"state": <why not>}."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(limit + 1)
    except FileNotFoundError:
        return {"state": "missing"}
    except OSError as exc:
        logger.warning("%s file not read: %s", name, type(exc).__name__)
        return {"state": "failed"}
    if len(raw) > limit:
        return {"state": "too-large"}
    try:
        body = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        # Most likely read while the scanner was rewriting it; the next read gets the whole file.
        return {"state": "partial"}
    return {"state": "read", "body": body}


def load_corridor_scanner(path: Path, limit: int, name: str, parse) -> dict:
    """A scanner's latest corridors.json parsed, or {"state": <why not>} for the page to say in words."""
    read = read_corridors(path, limit, name)
    if read["state"] != "read":
        return read
    return parse(read["body"]) or {"state": "shape"}


def load_spot_scanner() -> dict:
    """The scanner's latest corridors.json, or {"state": <why not>} for the page to say in words."""
    return load_corridor_scanner(SPOT_SCANNER_FILE, SPOT_SCANNER_MAX_BYTES, "spot scanner", parse_spot_scanner)


def corridor_summary(scan: dict, now: datetime, stale_s: int) -> dict:
    age = (now - scan["asof"]).total_seconds()
    leads = [route for route in scan["routes"] if route["lead"]]
    return {
        "late": age > stale_s,
        "age": format_age(age),
        "when": manila_time(int(scan["asof"].timestamp() * 1000)),
        "leads": leads,
        "clearing": sum(1 for route in leads if route["clears"]),
    }


def spot_bp(value: float | None) -> str:
    if value is None:
        return "—"
    rounded = round(value, 1)
    sign = "−" if rounded < 0 else ""
    return f"{sign}{abs(rounded):,.1f} bp"


def spot_required(value: float) -> str:
    """The required edge with its percent, such as 120 bp (1.2%)."""
    return f"{value:g} bp ({value / 100:g}%)"


def spot_usd(value: float | None) -> str:
    """Short dollars for a volume: $6.3M, $806K, $28.5K, $940."""
    if value is None:
        return "—"
    if value >= 999_500_000:
        return f"${value / 1e9:,.1f}B"
    if value >= 999_500:
        return f"${value / 1e6:,.1f}M"
    if value >= 99_950:
        return f"${value / 1e3:,.0f}K"
    if value >= 1_000:
        return f"${value / 1e3:,.1f}K"
    return f"${value:,.0f}"


def spot_count(value: int | None) -> str:
    return "—" if value is None else f"{value:,}"


def spot_scanner_words(text: str) -> str:
    return text.replace("_", " ").strip().capitalize()


def spot_scanner_reason(blocker: str, route: dict) -> str:
    """One blocker in plain words, with its limit as the scanner wrote it."""
    if blocker.startswith("flag:"):
        flag = blocker[5:]
        if flag == "cross_quote":
            if route["maker_quote"] and route["hedge_quote"]:
                return (
                    f"Priced in {route['maker_quote']} on {route['maker']} "
                    f"and {route['hedge_quote']} on {route['hedge']}"
                )
            return "Priced in different coins on the two exchanges"
        if flag == "spread_too_wide":
            if route["spread"] is not None and route["spread_cap"] is not None:
                return (
                    f"Maker spread {spot_bp(route['spread'])} is wider than the "
                    f"{spot_bp(route['spread_cap'])} the spread rule allows"
                )
            return "Maker spread is wider than the spread rule allows"
        return SPOT_SCANNER_FLAGS.get(flag) or f"Flag: {spot_scanner_words(flag).lower()}"
    match = SPOT_SCANNER_LIMIT_RE.match(blocker)
    if not match:
        return spot_scanner_words(blocker)
    name, value, unit = match.groups()
    limit = scanner_limit(value, unit)
    template = SPOT_SCANNER_LIMITS.get(name)
    return template.format(limit) if template else f"{spot_scanner_words(name)} under {limit}"


def scanner_limit(value: str, unit: str) -> str:
    """A limit as a blocker writes it, such as 24 and usd, in words: $24 or 5 bp."""
    number = float(value)
    amount = f"{number:,.0f}" if number == int(number) else value
    return f"${amount}" if unit == "usd" else f"{amount} bp"


def corridor_status(
    summary: dict, state_bad: str, time_label: str, tiles: tuple, message: str, key: str,
) -> str:
    """The scanner status section: state and last check, the scanner's own tiles, its stale
    message when late, and its key paragraph."""
    state = f'<dd class="bad">{state_bad}</dd>' if summary["late"] else '<dd class="ok">Running</dd>'
    day, _sep, clock = summary["when"].partition(", ")
    last = f"<dd>{html.escape(clock)}<small>{html.escape(day)}, {html.escape(summary['age'])}</small></dd>"
    cells = (
        ("State", state),
        (time_label, last),
        *tiles,
        ("Pass every rule", f"<dd>{len(summary['leads'])}</dd>"),
        ("Clear the required edge", f"<dd>{summary['clearing']}<small>and pass every rule</small></dd>"),
    )
    stats = "".join(f"<div><dt>{label}</dt>{value}</div>" for label, value in cells)
    notice = f'<p class="sx-msg">{message}</p>' if message else ""
    return (
        '<section class="sx-part" aria-label="Scanner status"><h2>Status</h2>'
        f'<dl class="sx-stats">{stats}</dl>{notice}'
        f'<p class="sx-key">{key}</p></section>'
    )


def scanner_head(columns: tuple) -> str:
    cells = []
    for label, css in columns:
        numeric = ' class="num"' if "num" in css.split() else ""
        cells.append(f'<th scope="col"{numeric}>{html.escape(label)}</th>')
    return "".join(cells)


def corridor_clears(route: dict, required: float) -> str:
    """A route's clears mark beside how far its edge sits above or below the required edge."""
    mark = '<span class="sx-mark yes">Clears</span>' if route["clears"] else '<span class="sx-mark no">Does not clear</span>'
    gap = "—"
    if route["edge"] is not None:
        distance = route["edge"] - required
        gap = f"{abs(distance):,.1f} bp {'above' if distance >= 0 else 'below'}"
    return f"{mark} <span>{html.escape(gap)}</span>"


def corridor_lead_row(route: dict, columns: tuple, cells: tuple[str, ...], volume_tone: str = "") -> str:
    """A route row that passes every rule: its coin, then one cell per column after the coin."""
    clears = "yes" if route["clears"] else "no"
    out = [f'<tr data-clears="{clears}"><th scope="row" class="sx-coin">{html.escape(route["coin"])}</th>']
    for (label, css), body in zip(columns[1:], cells):
        if css == "sx-vc":
            css = f"sx-vc {volume_tone}"
        out.append(f'<td class="{css}" data-label="{html.escape(label)}">{body}</td>')
    return "".join(out) + "</tr>"


def corridor_failed_row(route: dict, columns: tuple, reasons: list[str]) -> str:
    """A failed route's row: its coin, side, route and edge, then its plain-word reasons."""
    reasons = list(dict.fromkeys(reasons)) or ["The scanner's file gives no reason"]
    cells = (
        html.escape(SPOT_SCANNER_SIDES.get(route["side"], "—")),
        html.escape(f"{route['maker']} → {route['hedge']}"),
        html.escape(spot_bp(route["edge"])),
        '<ul class="sx-why">' + "".join(f"<li>{html.escape(reason)}</li>" for reason in reasons) + "</ul>",
    )
    out = [f'<tr><th scope="row" class="sx-coin">{html.escape(route["coin"])}</th>']
    for (label, css), body in zip(columns[1:], cells):
        out.append(f'<td class="{css}" data-label="{html.escape(label)}">{body}</td>')
    return "".join(out) + "</tr>"


def spot_scanner_status(scan: dict, summary: dict) -> str:
    tiles = (
        ("Coins compared", f"<dd>{spot_count(scan['coins'])}<small>on two or more exchanges</small></dd>"),
        ("Routes screened", f"<dd>{spot_count(scan['screened'])}<small>on price alone</small></dd>"),
        ("Routes measured", f"<dd>{spot_count(scan['measured'])}<small>against the order books</small></dd>"),
    )
    message = ""
    if summary["late"]:
        message = (
            f'Data too old: the last check was {html.escape(summary["age"])}, more than '
            f"{SPOT_SCANNER_STALE_S // 60} minutes. The scanner writes about every 2 minutes, so it may "
            "have stopped. Everything below is from that check."
        )
    clip = f" for a {money(Decimal(str(scan['clip'])))} order" if scan["clip"] else ""
    key = (
        'Edges are in bp (basis points): 100 bp = 1%. The required edge, '
        f"{html.escape(spot_required(scan['required']))}, comes from the scanner's own settings. "
        "A route is one coin bought or sold on a maker exchange and hedged on another; edge after "
        f"fees is the price gap left after both exchanges' fees{html.escape(clip)}. Clearing the required edge "
        "is only the first test: before a bot starts, Spot XEMM also needs at least a 25% chance that the price "
        "swings back so the coins return, which this page does not check."
    )
    return corridor_status(summary, "Data too old", "Last check", tiles, message, key)


def spot_scanner_lead_row(route: dict, required: float) -> str:
    capacity = "—"
    if route["capacity"] is not None:
        capacity = f"${route['capacity']:,.0f}{'+' if route['capacity_open'] else ''}"
    hours = "—"
    if route["hours_profit"] is not None and route["hours_covered"]:
        hours = f"{route['hours_profit']} of {route['hours_covered']}"
    check, tone = SPOT_SCANNER_VOLUME_CHECKS.get(
        route["volume_check"], (spot_scanner_words(route["volume_check"]) or "—", "none")
    )
    cells = (
        html.escape(SPOT_SCANNER_SIDES.get(route["side"], "—")),
        html.escape(f"{route['maker']} → {route['hedge']}"),
        html.escape(spot_bp(route["edge"])),
        corridor_clears(route, required),
        html.escape(capacity),
        html.escape(spot_bp(route["spread"])),
        html.escape(spot_usd(route["volume"])),
        html.escape(hours),
        html.escape(check),
    )
    return corridor_lead_row(route, SPOT_SCANNER_COLUMNS, cells, tone)


def spot_scanner_failed_row(route: dict, _clip: float | None = None) -> str:
    reasons = [spot_scanner_reason(blocker, route) for blocker in route["blockers"]]
    return corridor_failed_row(route, SPOT_SCANNER_FAILED_COLUMNS, reasons)


def spot_scanner_by_edge(routes: list[dict]) -> list[dict]:
    """Best edge after fees first; a route whose edge is not in the file goes last."""
    return sorted(routes, key=lambda route: (route["edge"] is not None, route["edge"] or 0), reverse=True)


SPOT_SCANNER_NOTES = (
    "Side is the order resting on the maker exchange; when it fills, the opposite order goes to the "
    "hedge exchange.",
    "Largest order: the biggest order that still keeps an edge of 0 bp or more; + means the order "
    "book the scanner fetched ran out first.",
    "Maker spread: the gap between the best buy and sell prices on the maker exchange. 24 h volume: "
    "traded on the maker exchange.",
    "Hours in profit: of the last 24 hours the scanner ran, the hours in which the route was positive "
    "in at least half the checks.",
    "Volume check: whether recent trades on the maker exchange were at its best prices (OK) or mostly "
    "elsewhere (Suspect).",
)


def corridor_scanner_body(scan: dict, now: datetime | None, page: dict) -> str:
    """Status, the routes that pass every rule, the measured routes that did not, and why."""
    head = (
        f'<header class="head"><div><h1>{page["name"]}</h1>'
        f"{page['description']}"
        f'<p class="acct"><a href="{page["back_path"]}">&lsaquo; Back to {page["back_label"]}</a></p></div></header>'
    )
    if scan.get("state") != "ok":
        return head + f'<p class="empty-type">{html.escape(page["problems"][scan["state"]])}</p>'
    summary = corridor_summary(scan, now or spot_scanner_clock(), page["stale_s"])
    leads = spot_scanner_by_edge(summary["leads"])
    failed = spot_scanner_by_edge([route for route in scan["routes"] if not route["lead"]])
    if leads:
        rows = "".join(page["lead_row"](route, scan["required"]) for route in leads)
        notes = (
            page["lead_note"].format(spot_required(scan["required"])),
            *page["notes"],
        )
        table = (
            '<div class="sx-scroll" tabindex="0" role="region" aria-label="Table of routes that pass every rule">'
            f'<table class="sx-table sx-leads"><thead><tr>{scanner_head(page["columns"])}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
            '<ul class="sx-notes">' + "".join(f"<li>{html.escape(note)}</li>" for note in notes) + "</ul>"
        )
    else:
        table = f'<p class="sx-key">{page["empty"]}</p>'
    noun = "route" if len(leads) == 1 else "routes"
    lead_part = (
        '<section class="sx-part" aria-label="Routes that pass every rule">'
        '<div class="sx-top"><h2>Routes that pass every rule</h2>'
        f"<p>{len(leads)} {noun}, best edge after fees first</p></div>{table}</section>"
    )
    failed_part = ""
    if failed:
        rows = "".join(page["failed_row"](route, scan["clip"]) for route in failed)
        failed_part = (
            f'<section class="sx-part" aria-label="{page["failed_aria"]}"><details class="sx-failed">'
            f'<summary>{page["failed_title"]}: {len(failed)}</summary>'
            '<p class="sx-key">The scanner measured these routes against the order books, and each failed '
            "at least one rule.</p>"
            f'<table class="sx-table sx-fails"><thead><tr>{scanner_head(SPOT_SCANNER_FAILED_COLUMNS)}</tr>'
            f"</thead><tbody>{rows}</tbody></table></details></section>"
        )
    return (
        head + page["status"](scan, summary) + lead_part + failed_part
        + f'<p class="sx-foot">{html.escape(page["line"])}</p>'
    )


def corridor_scanner_page(scan: dict, now: datetime | None, page: dict) -> bytes:
    return document(
        f'{page["name"]} · Hummingbot',
        "bots",
        corridor_scanner_body(scan, now, page),
        tabs=type_tabs(page["tab"]),
        extra_css=page["css"],
        refresh_s=page["refresh_s"],
    )


SPOT_SCANNER_CSS = """
.acct a { color: var(--soft); text-underline-offset: 3px; }
.sx-part { margin: 0 0 16px; padding: 18px 20px 20px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); min-width: 0; }
.sx-part h2, .sx-failed summary { margin: 0; font: 20px/1.15 Georgia, serif; color: var(--ink); }
.sx-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 16px; margin-bottom: 10px; }
.sx-top p { font-size: 13px; color: var(--muted); }
.sx-stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr)); gap: 10px; margin: 12px 0 0; }
/* The subgrid keeps the values of one row level when a label wraps to two lines. */
.sx-stats div { display: grid; grid-row: span 2; grid-template-rows: subgrid; row-gap: 5px; align-content: start; padding: 9px 12px 10px; border: 1px solid var(--line); border-radius: 10px; background: var(--bg); min-width: 0; }
.sx-stats dt { font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.sx-stats dd { margin: 0; font: 650 18px/1.25 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.sx-stats dd.ok { color: var(--ok); }
.sx-stats dd.bad { color: var(--bad); }
.sx-stats small { display: block; margin-top: 2px; font: 500 12px/1.3 system-ui, sans-serif; color: var(--muted); }
.sx-key { margin: 12px 0 0; font-size: 13px; color: var(--muted); }
.sx-msg { margin: 12px 0 0; padding: 8px 12px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--bad) 45%, var(--line)); color: var(--ink); font-size: 13.5px; }
.sx-scroll { overflow-x: auto; -webkit-overflow-scrolling: touch; }
.sx-table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.sx-table th, .sx-table td { padding: 8px 0 8px 14px; text-align: left; vertical-align: top; border-top: 1px solid var(--line); color: var(--ink); white-space: nowrap; }
.sx-table th:first-child, .sx-table td:first-child { padding-left: 0; }
.sx-table thead th { border-top: none; vertical-align: bottom; white-space: normal; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
.sx-table .num { text-align: right; }
.sx-coin { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-weight: 650; }
.sx-mark { display: inline-block; margin-right: 6px; padding: 1px 8px; border: 1px solid var(--line); border-radius: 999px; font: 600 11.5px/1.4 system-ui, sans-serif; }
.sx-mark.yes { color: var(--ok); background: var(--ok-bg); border-color: color-mix(in srgb, var(--ok) 55%, var(--line)); }
.sx-mark.no { color: var(--muted); border-style: dashed; }
tr[data-clears="yes"] .sx-gap span:last-child { color: var(--ok); font-weight: 650; }
tr[data-clears="no"] .sx-gap span:last-child { color: var(--soft); }
.sx-vc.ok { color: var(--ok); }
.sx-vc.bad { color: var(--bad); font-weight: 650; }
.sx-vc.none { color: var(--muted); }
.sx-notes { margin: 12px 0 0; padding-left: 18px; font-size: 12.5px; color: var(--muted); }
.sx-notes li + li { margin-top: 3px; }
.sx-failed summary { cursor: pointer; }
.sx-failed .sx-table { margin-top: 10px; }
.sx-why { margin: 0; padding-left: 16px; color: var(--soft); }
.sx-fails td.sx-wide { white-space: normal; }
.sx-foot { margin: 4px 0 0; font-size: 13.5px; color: var(--soft); }
@media (max-width: 720px) {
  .sx-part { padding: 14px 12px 16px; }
  .sx-table thead { display: none; }
  .sx-table, .sx-table tbody { display: block; }
  .sx-table tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px 10px; padding: 12px 0; border-top: 1px solid var(--line); }
  .sx-table th, .sx-table td { padding: 0; border: 0; white-space: normal; text-align: left; }
  .sx-table .num { text-align: left; }
  .sx-table th[scope="row"] { grid-column: 1 / -1; font-size: 15px; }
  .sx-table td::before { content: attr(data-label); display: block; margin-bottom: 2px; font: 600 10.5px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
  .sx-table td.sx-route, .sx-table td.sx-gap, .sx-table td.sx-vc { grid-column: span 2; }
  .sx-table td.sx-wide { grid-column: 1 / -1; }
}
"""


PERP_SCANNER_PROBLEMS = {
    **SPOT_SCANNER_PROBLEMS,
    "too-large": (
        f"The scanner's file is larger than the {PERP_SCANNER_MAX_BYTES // 2**20} MB this page reads, "
        "so it was not read."
    ),
    "shape": "The scanner's file has no scan time, required edge or list of routes, so nothing is shown.",
}
PERP_SCANNER_LATE = "Scanner stopped or late"
PERP_SCANNER_FUNDING = "Funding is shown but not subtracted from the edge."
PERP_SCANNER_LINE = f"These are price gaps after fees at the time of the scan, not trades or profit. {PERP_SCANNER_FUNDING}"
# Hyperliquid has no public feed of recent trades, so its volume check reads na.
PERP_SCANNER_VOLUME_CHECKS = {**SPOT_SCANNER_VOLUME_CHECKS, "na": ("Not available", "none")}
PERP_SCANNER_LIMITS = {**SPOT_SCANNER_LIMITS, "maker_vol": "Maker exchange traded under {} in 24 h"}
PERP_SCANNER_FLAGS = {
    "volume_unknown": "The maker exchange gives no 24 h volume",
    "thin_hedge_book": "The hedge exchange's order book is too thin for the order",
}
PERP_SCANNER_WORDS = {
    "maker_vol_unknown": "The maker exchange gives no 24 h volume",
    "thin_hedge_book": "The hedge exchange's order book is too thin for the order",
    "not_measured": "Not measured against the order books",
}
PERP_SCANNER_COLUMNS = (
    ("Coin", ""),
    ("Side", "sx-side"),
    ("Maker → hedge", "sx-route"),
    ("Edge after fees", "num"),
    ("Above the required edge", "sx-gap"),
    ("Largest order", "num"),
    ("Maker spread", "num"),
    ("24 h volume, maker and hedge", "num"),
    ("Funding per 8\u00a0h", "sx-fund"),  # keeps 8 h on one line
    ("Hours in profit, of 24", "num"),
    ("Volume check", "sx-vc"),
)


def perp_scanner_venue(connector: str) -> str:
    """binance_perp reads Binance, gate_io_perp Gate and okx_perpetual OKX, as on the Runs page."""
    name = connector
    for suffix in ("_perpetual", "_perp"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return run_venue_name(name)


def perp_scanner_route(item: object) -> dict | None:
    """One corridor as the page shows it: the Spot reading plus the hedge volume and funding."""
    route = spot_scanner_route(item)
    if route is None:
        return None
    route["maker"] = perp_scanner_venue(spot_scanner_text(item.get("maker")))
    route["hedge"] = perp_scanner_venue(spot_scanner_text(item.get("taker")))
    route["hedge_volume"] = spot_scanner_number(item.get("taker_vol_usd"))
    # Positive carry is what holding the hedged pair through one 8 h of funding costs.
    route["carry"] = spot_scanner_number(item.get("funding_carry_bps_8h"))
    route["top_only"] = item.get("top_only_book") is True
    return route


def scanner_names(value: object) -> set[str]:
    items = value if isinstance(value, (list, dict)) else []
    return {text for text in (spot_scanner_text(item) for item in items) if text}


def parse_perp_scanner(body: object) -> dict | None:
    """corridors.json's scan time, required edge, counts and routes; None without the scan
    time, the required edge or the list of routes."""
    fields = corridor_scan_fields(body, perp_scanner_route)
    if fields is None:
        return None
    scan, stats = fields
    for route in scan["routes"]:
        # The file's own strategy_ready uses the same rule; the page applies the settings value
        # it shows, so the table and the stated requirement always agree.
        route["clears"] = route["edge"] is not None and route["edge"] >= scan["required"]
    # venues_ok also lists exchanges whose quote feed refused anonymous reads (auth_blocked).
    answered = scanner_names(stats.get("venues_ok"))
    blocked = scanner_names(stats.get("venues_auth_blocked"))
    listed = answered | scanner_names(stats.get("venues_failed"))
    scan["exchanges"] = len(answered - blocked) if answered else None
    scan["listed"] = len(listed) if listed else None
    return scan


def load_perp_scanner() -> dict:
    """The perp scanner's latest corridors.json, or {"state": <why not>} for the page to say in words."""
    return load_corridor_scanner(PERP_SCANNER_FILE, PERP_SCANNER_MAX_BYTES, "perp scanner", parse_perp_scanner)


def perp_scanner_status(scan: dict, summary: dict) -> str:
    listed = f"of {scan['listed']} gave prices" if scan["listed"] else "gave prices"
    tiles = (
        ("Coins", f"<dd>{spot_count(scan['coins'])}<small>on two or more exchanges</small></dd>"),
        ("Exchanges", f"<dd>{spot_count(scan['exchanges'])}<small>{html.escape(listed)}</small></dd>"),
        ("Routes screened", f"<dd>{spot_count(scan['screened'])}<small>on price alone</small></dd>"),
    )
    message = ""
    if summary["late"]:
        message = (
            f'{PERP_SCANNER_LATE}: the last scan was at {html.escape(summary["when"])} Manila '
            f"time, {html.escape(summary['age'])}, more than {PERP_SCANNER_STALE_S // 60} minutes. The scanner "
            "writes about every 2 minutes. Everything below is from that scan."
        )
    clip = f" for a {money(Decimal(str(scan['clip'])))} order" if scan["clip"] else ""
    key = (
        "Edges are in bp (basis points): 100 bp = 1%. The required edge, "
        f"{html.escape(spot_required(scan['required']))}, comes from the scanner's own settings. A route is "
        "one coin's perpetual contract sold or bought on a maker exchange and hedged on another; edge after "
        f"fees is the price gap left after both exchanges' fees{html.escape(clip)}. "
        f"{PERP_SCANNER_FUNDING}"
    )
    return corridor_status(summary, PERP_SCANNER_LATE, "Last scan", tiles, message, key)


def perp_funding_cell(carry: float | None) -> str:
    """Funding carry per 8 h: positive means the hedged pair pays, negative that it receives."""
    if carry is None:
        return "Not in the feed"
    if carry == 0:
        return "0 bp<small>nothing either way</small>"
    places = 2 if abs(carry) < 1 else 1
    return f"{abs(carry):,.{places}f} bp<small>{'you pay' if carry > 0 else 'you receive'}</small>"


def perp_scanner_lead_row(route: dict, required: float) -> str:
    capacity = "—"
    if route["capacity"] is not None:
        capacity = (
            f"${route['capacity']:,.0f}{'+' if route['capacity_open'] else ''}{'^' if route['top_only'] else ''}"
        )
    hours = "—"
    if route["hours_profit"] is not None:
        hours = html.escape(f"{route['hours_profit']} of 24")
        covered = route["hours_covered"]
        if covered is not None and covered < 24:
            hours += f"<small>{24 - covered} h not scanned</small>"
    check, tone = PERP_SCANNER_VOLUME_CHECKS.get(
        route["volume_check"], (spot_scanner_words(route["volume_check"]) or "—", "none")
    )
    cells = (
        html.escape(SPOT_SCANNER_SIDES.get(route["side"], "—")),
        html.escape(f"{route['maker']} → {route['hedge']}"),
        html.escape(spot_bp(route["edge"])),
        corridor_clears(route, required),
        html.escape(capacity),
        html.escape(spot_bp(route["spread"])),
        f"{html.escape(spot_usd(route['volume']))}<small>hedge {html.escape(spot_usd(route['hedge_volume']))}</small>",
        perp_funding_cell(route["carry"]),
        hours,
        html.escape(check),
    )
    return corridor_lead_row(route, PERP_SCANNER_COLUMNS, cells, tone)


def perp_scanner_reason(blocker: str, route: dict, clip: float | None) -> str:
    """One blocker in plain words; the scanner's own limits come from the blocker or its settings."""
    if blocker == "flag:below_min":
        size = f" the {money(Decimal(str(clip)))}" if clip else " the"
        return f"An exchange's smallest order is larger than{size} order the scanner tests"
    if blocker.startswith("flag:") and blocker[5:] in PERP_SCANNER_FLAGS:
        return PERP_SCANNER_FLAGS[blocker[5:]]
    if blocker in PERP_SCANNER_WORDS:
        return PERP_SCANNER_WORDS[blocker]
    if blocker == "spread_too_wide":
        return spot_scanner_reason("flag:spread_too_wide", route)
    match = SPOT_SCANNER_LIMIT_RE.match(blocker)
    if match and match.group(1) in PERP_SCANNER_LIMITS:
        name, value, unit = match.groups()
        return PERP_SCANNER_LIMITS[name].format(scanner_limit(value, unit))
    return spot_scanner_reason(blocker, route)


def perp_scanner_failed_row(route: dict, clip: float | None) -> str:
    reasons = [perp_scanner_reason(blocker, route, clip) for blocker in route["blockers"]]
    return corridor_failed_row(route, SPOT_SCANNER_FAILED_COLUMNS, reasons)


PERP_SCANNER_NOTES = (
    "Side is the order resting on the maker exchange; when it fills, the opposite order goes to the "
    "hedge exchange.",
    "Largest order: the biggest order that still keeps an edge of 0 bp or more; + means the order "
    "book the scanner fetched ran out first, ^ that the exchange gave only its best price level.",
    "Maker spread: the gap between the best buy and sell prices on the maker exchange.",
    "24 h volume: traded on the maker exchange, then on the hedge exchange.",
    "Funding per 8 h: what holding both sides through funding would cost (you pay) or earn (you "
    f"receive). {PERP_SCANNER_FUNDING} Not in the feed: an exchange's bulk prices carry no funding rate.",
    "Hours in profit: of the last 24 hours, the hours in which the route was positive in at least half "
    "the scans. Hours the scanner did not run are named.",
    "Volume check: whether recent trades on the maker exchange were at its best prices (OK) or mostly "
    "elsewhere (Suspect).",
)


PERP_SCANNER_CSS = """
.sx-table td small { display: block; margin-top: 2px; font-size: 12px; color: var(--muted); }
.sx-leads td.sx-vc { white-space: normal; min-width: 84px; }
@media (max-width: 720px) {
  .sx-table td.sx-fund { grid-column: span 2; }
}
"""
# Each corridor scanner's page differs only in its fields, columns, wording and styles; the page
# shell reads everything else from these two rows.
SPOT_SCANNER_PAGE = {
    "name": SPOT_SCANNER_NAME,
    "description": (
        "<p>Read only. The Spot XEMM scanner's latest check of price gaps for the same coin on two "
        f"exchanges. This page cannot trade. It refreshes every {SPOT_SCANNER_REFRESH_S // 60} minutes.</p>"
    ),
    "back_path": "/spot-xemm",
    "back_label": "Spot XEMM",
    "tab": "spot-xemm",
    "css": SPOT_SCANNER_CSS,
    "refresh_s": SPOT_SCANNER_REFRESH_S,
    "stale_s": SPOT_SCANNER_STALE_S,
    "problems": SPOT_SCANNER_PROBLEMS,
    "status": spot_scanner_status,
    "columns": SPOT_SCANNER_COLUMNS,
    "lead_row": spot_scanner_lead_row,
    "lead_note": "Vs required edge: Clears means the edge after fees reaches {}.",
    "notes": SPOT_SCANNER_NOTES,
    "empty": "No route passes every rule at this check.",
    "failed_aria": "Measured but did not pass",
    "failed_title": "Measured but did not pass",
    "failed_row": spot_scanner_failed_row,
    "line": SPOT_SCANNER_LINE,
}
PERP_SCANNER_PAGE = {
    "name": PERP_SCANNER_NAME,
    "description": (
        "<p>Read only. The Perps XEMM scanner's latest scan of price gaps for the same coin's perpetual "
        f"contract on two exchanges. This page cannot trade. It refreshes every {PERP_SCANNER_REFRESH_S // 60} "
        "minutes.</p>"
    ),
    "back_path": "/perps-xemm",
    "back_label": "Perps XEMM",
    "tab": "perps-xemm",
    "css": SPOT_SCANNER_CSS + PERP_SCANNER_CSS,
    "refresh_s": PERP_SCANNER_REFRESH_S,
    "stale_s": PERP_SCANNER_STALE_S,
    "problems": PERP_SCANNER_PROBLEMS,
    "status": perp_scanner_status,
    "columns": PERP_SCANNER_COLUMNS,
    "lead_row": perp_scanner_lead_row,
    "lead_note": (
        "Above the required edge: Clears means the edge after fees reaches {}, the scanner's own setting."
    ),
    "notes": PERP_SCANNER_NOTES,
    "empty": "No route passes every rule at this scan.",
    "failed_aria": "Routes that failed",
    "failed_title": "Routes that failed",
    "failed_row": perp_scanner_failed_row,
    "line": PERP_SCANNER_LINE,
}


def spot_scanner_body(scan: dict, now: datetime | None = None) -> str:
    return corridor_scanner_body(scan, now, SPOT_SCANNER_PAGE)


def spot_scanner_page(scan: dict, now: datetime | None = None) -> bytes:
    return corridor_scanner_page(scan, now, SPOT_SCANNER_PAGE)


def perp_scanner_body(scan: dict, now: datetime | None = None) -> str:
    return corridor_scanner_body(scan, now, PERP_SCANNER_PAGE)


def perp_scanner_page(scan: dict, now: datetime | None = None) -> bytes:
    return corridor_scanner_page(scan, now, PERP_SCANNER_PAGE)


# Profit and positions: every recorded perp run's trades, judged with whatever they left open.
PERP_NOT_AVAILABLE = "not available"
PERP_ON_RECORD = "From trade records, not confirmed on the exchange"
PERP_LIVE_FIELDS = "Price now, Leverage, Distance to liquidation and Last checked on exchange"
PERP_OPEN_COLUMNS = (
    ("Coin", ""),
    ("Run", "pp-keep"),
    ("Exchange", ""),
    ("Long/Short", ""),
    ("Size", "num"),
    ("Entry price", "num"),
    ("Price now", "num pp-na"),
    ("Value $", "num"),
    ("P&L $", "num pp-na"),
    ("P&L %", "num pp-na"),
    ("Funding so far", "num"),
    ("Leverage", "num pp-na"),
    ("Distance to liquidation", "num pp-na"),
    ("Open for", "num pp-keep"),
    ("Hedge status", "pp-wide"),
    ("Last checked on exchange", "pp-na pp-wide"),
)
PERP_TRADE_COLUMNS = (
    ("Time", ""),
    ("Run", ""),
    ("Coin", "sx-coin"),
    ("Maker → hedge", ""),
    ("Maker filled", "num"),
    ("Hedge filled", "num"),
    ("Seconds to hedge", "num"),
    ("Left over", "pp-wide pp-left"),
    ("Trading P&L", "num"),
    ("Fees", "num"),
    ("Funding", "num"),
    ("Leftover P&L", "num"),
    ("Real total", "num pp-total"),
    ("Status", "pp-status"),
)


def read_perp_trade_file(path: Path) -> dict:
    """One perp trade file's fills with their order ids and its funding rows with their pair.

    Read-only like read_trade_file: query_only, a 1 s wait for a writing bot, closed in finally.
    """
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1.0)
    try:
        connection.execute("PRAGMA query_only = 1")
        fills = connection.execute(
            "SELECT timestamp, market, symbol, base_asset, quote_asset, trade_type, order_type, price,"
            " amount, COALESCE(trade_fee_in_quote, 0), order_id, exchange_trade_id FROM TradeFill"
            " ORDER BY timestamp"
        ).fetchall()
        funding = connection.execute("SELECT timestamp, market, symbol, amount FROM FundingPayment").fetchall()
    finally:
        connection.close()
    return {"fills": fills, "funding": funding}


def cached_perp_trade_file(path: Path) -> dict | None:
    """A file's reading, reused until its size or modified time changes."""
    if not path.is_file():
        return None
    stat = path.stat()
    cached = PERP_TRADE_CACHE.get(str(path))
    if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
        return cached[2]
    data = read_perp_trade_file(path)
    PERP_TRADE_CACHE[str(path)] = (stat.st_size, stat.st_mtime_ns, data)
    return data


def perp_fill(row: tuple) -> dict | None:
    """One TradeFill row in coins and dollars, or None for a row with no side, time or size."""
    timestamp, market, symbol, base, quote, side, order_type, price, amount, fee, order_id, trade_id = row
    side = (side or "").upper()
    if timestamp is None or not market or side not in {"BUY", "SELL"} or price is None or amount is None:
        return None
    size = Decimal(str(amount)) / SCALE
    if size <= 0:
        return None
    base = normalize_asset(base or "")
    quote = (quote or "").strip().upper()
    # A fill keeps its exchange trade id, so the same fill read from two files counts once.
    key = (market, str(order_id or ""), str(trade_id)) if trade_id else (market, timestamp, side, price, amount)
    return {
        "ts": int(timestamp),
        "connector": str(market),
        "pair": str(symbol or f"{base}-{quote}"),
        "coin": base,
        "quote": quote,
        "sign": 1 if side == "BUY" else -1,
        "maker": "LIMIT" in (order_type or "").upper(),
        "price": Decimal(str(price)) / SCALE,
        "size": size,
        "fee": Decimal(str(fee or 0)) / SCALE,
        "key": key,
    }


def perp_apply(leg: dict, fill: dict, size: Decimal) -> Decimal:
    """Moves one leg by `size` of a fill and returns the price result it realized, before fees.

    The entry is the size-weighted average of what opened the position. Reducing it realizes
    (price - entry) x size for a long and the reverse for a short; a fill larger than the position
    opens the rest the other way at the fill's price.
    """
    held, signed = leg["qty"], fill["sign"] * size
    if held == 0 or (held > 0) == (signed > 0):
        amount = abs(held)
        leg["entry"] = (amount * (leg["entry"] or 0) + size * fill["price"]) / (amount + size)
        if held == 0:
            leg["since"], leg["funding"], leg["funding_rows"] = fill["ts"], Decimal(0), 0
        leg["qty"] = held + signed
        return Decimal(0)
    closing = min(abs(held), size)
    realized = closing * (fill["price"] - leg["entry"]) * (1 if held > 0 else -1)
    leg["qty"] = held + signed
    if leg["qty"] == 0:
        leg["entry"], leg["since"] = None, None
    elif (leg["qty"] > 0) != (held > 0):
        leg["entry"], leg["since"] = fill["price"], fill["ts"]
        leg["funding"], leg["funding_rows"] = Decimal(0), 0
    return realized


def perp_run_bounds(run: dict) -> tuple[int, float] | None:
    """A run's fills fall from start_utc up to the end of end_utc's second, which the review
    writes to the second; a run with no start cannot be placed."""
    if run["start"] is None:
        return None
    return run["start"], math.inf if run["end"] is None else (run["end"] // 1000 + 1) * 1000


def cached_perp_manual_closes(path: Path) -> list[dict]:
    """Manual close records beside one run summary, read only and cached until the file changes."""
    try:
        stat = path.stat()
    except OSError:
        return []
    cached = PERP_MANUAL_CLOSE_CACHE.get(str(path))
    if cached is not None and cached[0] == stat.st_size and cached[1] == stat.st_mtime_ns:
        return cached[2]
    records: list[dict] = []
    try:
        if stat.st_size > PERP_MANUAL_CLOSE_MAX_BYTES:
            raise ValueError("file too large")
        body = json.loads(path.read_bytes().decode("utf-8"), parse_float=Decimal)
        if not isinstance(body, dict) or body.get("schema") != 1 or not isinstance(body.get("closes"), list):
            raise ValueError("bad manual close file")
        for item in body["closes"]:
            if not isinstance(item, dict):
                raise ValueError("bad close record")
            names = [item.get(key) for key in ("connector", "pair", "coin", "close_side")]
            if not all(isinstance(value, str) and value.strip() for value in names):
                raise ValueError("close record missing names")
            connector, pair, coin, side = (value.strip() for value in names)
            side = side.upper()
            if side not in {"BUY", "SELL"}:
                raise ValueError("close side is not BUY or SELL")
            moment = utc_milliseconds(item.get("verified_flat_utc"), "verified_flat_utc")
            if moment is None:
                raise ValueError("close record has no verified flat time")
            price = summary_number(item, "price")
            fee = summary_number(item, "fee")
            size = summary_number(item, "size")
            if price is not None and price <= 0:
                raise ValueError("close price must be positive")
            if fee is not None and fee < 0:
                raise ValueError("close fee cannot be negative")
            if size is not None and size <= 0:
                raise ValueError("close size must be positive")
            records.append(
                {
                    "connector": connector,
                    "pair": pair.upper(),
                    "coin": coin.upper(),
                    "sign": 1 if side == "BUY" else -1,
                    "size": size,
                    "moment": moment,
                    "price": price,
                    "fee": fee,
                    "source": item.get("source") if isinstance(item.get("source"), str) else "",
                }
            )
    except Exception as exc:
        logger.warning("perp manual close skipped (%s): %s", path.parent.parent.name[:80], type(exc).__name__)
        records = []
    PERP_MANUAL_CLOSE_CACHE[str(path)] = (stat.st_size, stat.st_mtime_ns, records)
    return records


def perp_apply_manual_closes(records: list[dict], still: dict, book: dict) -> None:
    """Close matching open legs from exchange-verified manual closes, keeping missing values unknown."""
    for record in records:
        coin = record["coin"]
        trade = still["trades"].get(coin)
        key = (record["connector"], record["pair"])
        leg = still["legs"].get(key)
        if (
            trade is None
            or leg is None
            or leg["coin"] != coin
            or leg["qty"] == 0
            or (leg["qty"] > 0) == (record["sign"] > 0)
        ):
            book["manual_unmatched"] += 1
            continue
        held = leg["qty"]
        size = record["size"] if record["size"] is not None else abs(held)
        used = min(abs(held), size)
        if used <= 0:
            book["manual_unmatched"] += 1
            continue
        trade["closed_later"] = True
        trade["closed_manually"] = True
        trade["manual_close_unknown"] = bool(trade.get("manual_close_unknown", False))
        if record["price"] is not None:
            trade["leftover_pnl"] += used * (record["price"] - leg["entry"]) * (1 if held > 0 else -1)
        else:
            trade["manual_close_unknown"] = True
        if record["fee"] is not None:
            trade["close_fees"] += record["fee"] * used / size
        else:
            trade["manual_close_unknown"] = True
        leg["qty"] = held + record["sign"] * used
        if leg["qty"] == 0:
            leg["entry"], leg["since"] = None, None
            still["legs"].pop(key, None)
        if all(other["qty"] == 0 for other in still["legs"].values() if other["coin"] == coin):
            trade["end"] = record["moment"]
            still["trades"].pop(coin, None)


def perp_events(runs: list[dict], readings: dict[str, dict], closes: list[dict], book: dict) -> list[tuple]:
    """The container's run fills, close fills and funding rows in time order.

    Run fills count only inside a recorded run. Close-script fills keep every time, and a fill or
    funding row already read from another file is passed over.
    """
    seen, events = set(), []
    funding_seen = set()

    def add_funding(reading: dict) -> None:
        for timestamp, market, symbol, amount in reading["funding"]:
            moment = funding_time_ms(timestamp)
            if moment is None or not market or amount is None:
                continue
            key = (market, symbol, moment, str(amount))
            if key in funding_seen:
                continue
            funding_seen.add(key)
            row = {"connector": str(market), "pair": str(symbol or ""), "amount": Decimal(str(amount))}
            events.append((int(moment), 2, len(events), "funding", row, None))

    for settings in sorted(readings):
        windows = [(run, perp_run_bounds(run)) for run in runs if run["settings"] == settings]
        for row in readings[settings]["fills"]:
            fill = perp_fill(row)
            if fill is None or fill["key"] in seen:
                continue
            seen.add(fill["key"])
            if fill["quote"] not in PAR_QUOTES:
                book["excluded"] += 1
                continue
            run = next((run for run, bounds in windows if bounds and bounds[0] <= fill["ts"] < bounds[1]), None)
            if run is None:
                book["outside"] += 1
                continue
            events.append((fill["ts"], 0, len(events), "run", fill, run))
        add_funding(readings[settings])
    for reading in closes:
        for row in reading["fills"]:
            fill = perp_fill(row)
            if fill is None or fill["key"] in seen:
                continue
            seen.add(fill["key"])
            if fill["quote"] not in PAR_QUOTES:
                book["excluded"] += 1
                continue
            events.append((fill["ts"], 1, len(events), "close", fill, None))
        add_funding(reading)
    events.sort(key=lambda event: event[:3])
    return events


def perp_container_trades(container: str, events: list[tuple], book: dict) -> tuple[list[dict], dict]:
    """Nets the container's fills by exchange and pair, in time order, into trades.

    A trade starts with a run fill while every leg of its coin is flat and ends when they are all
    flat again. Close-script fills only reduce a position a trade left open, never open one, and
    funding goes to the trade holding that exchange and pair at the time.
    """
    legs: dict[tuple[str, str], dict] = {}
    open_trades: dict[str, dict] = {}
    trades: list[dict] = []

    def coin_legs(coin: str) -> list[dict]:
        return [leg for leg in legs.values() if leg["coin"] == coin]

    def flat(coin: str) -> bool:
        return all(leg["qty"] == 0 for leg in coin_legs(coin))

    for moment, _rank, _seq, kind, item, run in events:
        if kind == "funding":
            leg = legs.get((item["connector"], item["pair"]))
            trade = open_trades.get(leg["coin"]) if leg is not None and leg["qty"] != 0 else None
            if trade is None:
                book["unassigned_funding"] += 1
                continue
            trade["funding"] += item["amount"]
            trade["funding_rows"] += 1
            leg["funding"] += item["amount"]
            leg["funding_rows"] += 1
            continue
        key = (item["connector"], item["pair"])
        leg = legs.get(key)
        if kind == "close":
            trade = open_trades.get(item["coin"])
            if trade is None or leg is None or leg["qty"] == 0 or (leg["qty"] > 0) == (item["sign"] > 0):
                book["unmatched"] += 1
                continue
            used = min(abs(leg["qty"]), item["size"])
            if used < item["size"]:
                book["unmatched"] += 1
            trade["leftover_pnl"] += perp_apply(leg, item, used)
            trade["close_fees"] += item["fee"] * used / item["size"]
            trade["closed_later"] = True
        else:
            if leg is None:
                leg = {"connector": item["connector"], "pair": item["pair"], "coin": item["coin"],
                       "qty": Decimal(0), "entry": None, "since": None,
                       "funding": Decimal(0), "funding_rows": 0}
                legs[key] = leg
            trade = open_trades.get(item["coin"])
            if trade is None:
                trade = {
                    "container": container, "coin": item["coin"], "runs": [], "start": moment, "end": None,
                    "own": [], "trading": Decimal(0), "trade_fees": Decimal(0), "leftover_pnl": Decimal(0),
                    "close_fees": Decimal(0), "funding": Decimal(0), "funding_rows": 0,
                    "closed_later": False, "left": [], "bound": perp_run_bounds(run)[1],
                }
                open_trades[item["coin"]] = trade
                trades.append(trade)
            if run not in trade["runs"]:
                trade["runs"].append(run)
                trade["bound"] = max(trade["bound"], perp_run_bounds(run)[1])
            trade["trading"] += perp_apply(leg, item, item["size"])
            trade["trade_fees"] += item["fee"]
            trade["own"].append(item)
            # What this trade's own fills left open, as each later close-script fill will see it.
            trade["left"] = [
                {"connector": other["connector"], "qty": other["qty"], "entry": other["entry"]}
                for other in coin_legs(item["coin"]) if other["qty"] != 0
            ]
            if len(trade["runs"]) > 1:
                trade["closed_later"] = True
        if flat(item["coin"]):
            trade["end"] = moment
            open_trades.pop(item["coin"], None)
    held = {key: leg for key, leg in legs.items() if leg["qty"] != 0}
    return trades, {"legs": held, "trades": open_trades}


def perp_trade_numbers(trade: dict, now_ms: int) -> dict:
    """The table's numbers for one trade. Real total is None while any of its legs is open."""
    own = trade["own"]
    maker = next((fill for fill in own if fill["maker"]), own[0])
    hedge = next((fill for fill in own if fill["connector"] != maker["connector"]), None)
    maker_filled = sum(
        (fill["size"] for fill in own if fill["connector"] == maker["connector"] and fill["sign"] == maker["sign"]),
        Decimal(0),
    )
    hedge_filled = None
    if hedge is not None:
        hedge_filled = sum(
            (fill["size"] for fill in own if fill["connector"] == hedge["connector"] and fill["sign"] == hedge["sign"]),
            Decimal(0),
        )
    trading = trade["trading"] - trade["trade_fees"]
    closed = trade["end"] is not None
    unknown_manual = bool(trade.get("manual_close_unknown"))
    leftover = None if unknown_manual else trade["leftover_pnl"] - trade["close_fees"]
    fees = None if unknown_manual else trade["trade_fees"] + trade["close_fees"]
    total = trading + leftover + trade["funding"] if closed and leftover is not None else None
    if not closed:
        status = "Still open"
    elif trade.get("closed_manually"):
        status = "Closed manually"
    elif trade["closed_later"]:
        status = "Closed later"
    else:
        status = "Closed"
    return {
        "maker": maker,
        "hedge": hedge,
        "maker_filled": maker_filled,
        "hedge_filled": hedge_filled,
        "closed": closed,
        "manual_unknown": unknown_manual,
        "fees": fees,
        "trading_after_fees": trading,
        "leftover_after_fees": leftover,
        "total": total,
        # The bot records funding only while its run is going, so a leftover kept open past the
        # run's end may have paid or received funding that no trade file holds.
        "funding_gap": (trade["end"] if closed else now_ms) > trade["bound"],
        "status": status,
    }


def load_perp_book(now: datetime | None = None) -> dict:
    """Every recorded Perps XEMM run's trades and what is still open, from the runs' summaries and
    the bots' own trade files, opened read only. Runs without a summary are not tracked."""
    now_ms = int((now or datetime.now(timezone.utc)).timestamp() * 1000)
    try:
        paths = sorted(RUNS_ROOT.glob(RUN_SUMMARY_GLOB)) if RUNS_ROOT.is_dir() else []
    except OSError as exc:
        logger.warning("run summaries unavailable: %s", type(exc).__name__)
        return {"state": "failed"}
    newest: dict[tuple, tuple[int, dict]] = {}
    manual_by_run: dict[tuple, list[dict]] = {}
    for path in paths:
        summary, modified = cached_run_summary(path)
        if summary is None or strategy_kind(summary["settings"]) != "perps-xemm":
            continue
        key = (summary["container"], summary["settings"], summary["run"])
        if key not in newest or modified > newest[key][0]:
            newest[key] = (modified, summary)
            manual_by_run[key] = cached_perp_manual_closes(path.parent / PERP_MANUAL_CLOSE_FILE)
    by_container: dict[str, list[dict]] = {}
    for _modified, summary in newest.values():
        by_container.setdefault(summary["container"], []).append(summary)
    book = {
        "state": "ok", "now": now_ms, "runs": len(newest), "trades": [], "open": [], "unread": [],
        "idle": [], "undated": 0, "outside": 0, "unmatched": 0, "unassigned_funding": 0, "excluded": 0,
        "manual_unmatched": 0,
    }
    for container in sorted(by_container):
        runs = sorted(by_container[container], key=lambda run: (run["settings"], run["run"]))
        book["undated"] += sum(1 for run in runs if perp_run_bounds(run) is None)
        counts = {key: book[key] for key in ("outside", "unmatched", "unassigned_funding", "excluded")}
        try:
            root = instance_root(container)
            data = root / "data" if root is not None else None
            if data is None or not data.is_dir():
                raise FileNotFoundError("data folder")
            readings = {}
            for settings in sorted({run["settings"] for run in runs}):
                path = sqlite_path(root, settings)
                reading = cached_perp_trade_file(path) if path is not None else None
                if reading is not None:
                    readings[settings] = reading
            closes = [
                cached_perp_trade_file(path)
                for path in sorted(data.glob("conf_perp_close_*.sqlite"))
                if PERP_CLOSE_FILE_RE.fullmatch(path.name)
            ]
            events = perp_events(runs, readings, [reading for reading in closes if reading], book)
            trades, still = perp_container_trades(container, events, book)
            manual_closes = [
                record
                for run in runs
                for record in manual_by_run.get((container, run["settings"], run["run"]), [])
            ]
            perp_apply_manual_closes(manual_closes, still, book)
        except Exception as exc:  # one bot's unreadable files cost its own runs, never the page
            logger.warning("perp trade files not read for %s: %s", container, type(exc).__name__)
            book.update(counts)
            book["unread"].append(container)
            continue
        traded = {id(run) for trade in trades for run in trade["runs"]}
        book["idle"] += [run for run in runs if id(run) not in traded]
        for trade in trades:
            trade.update(perp_trade_numbers(trade, now_ms))
        book["trades"] += trades
        for coin, trade in sorted(still["trades"].items()):
            legs = [leg for leg in still["legs"].values() if leg["coin"] == coin]
            book["open"].append({"container": container, "coin": coin, "trade": trade, "legs": legs})
    book["trades"].sort(key=lambda trade: trade["start"], reverse=True)
    return book


def perp_size(value: Decimal) -> str:
    """A coin amount as the exchange filled it: 720, 0.04, 1,250.5."""
    return f"{abs(value).normalize():,f}"


def perp_venue(connector: str) -> str:
    return perp_scanner_venue(connector.split(".", 1)[0])


def perp_run_numbers(trade: dict) -> str:
    numbers = sorted(run["run"] for run in trade["runs"])
    return f"Run {numbers[0]}" if len(numbers) == 1 else "Runs " + ", ".join(str(number) for number in numbers)


def perp_runs_label(trade: dict) -> str:
    return f"{perp_run_numbers(trade)} · {trade['container']}"


def perp_duration(milliseconds: float) -> str:
    minutes = max(0, int(milliseconds // 60000))
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 48:
        return f"{hours} h {minutes} min" if minutes else f"{hours} h"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h" if hours else f"{days} d"


def perp_hedge_status(legs: list[dict]) -> str:
    longs = sum((leg["qty"] for leg in legs if leg["qty"] > 0), Decimal(0))
    shorts = sum((-leg["qty"] for leg in legs if leg["qty"] < 0), Decimal(0))
    if longs and shorts:
        return "Hedged" if longs == shorts else "Part hedged"
    return "Unhedged"


def perp_unhedged(legs: list[dict]) -> Decimal:
    """The size no other leg covers, valued at the entry price of the side it is on."""
    net = sum((leg["qty"] for leg in legs), Decimal(0))
    side = [leg for leg in legs if leg["qty"] and (leg["qty"] > 0) == (net > 0)]
    held = sum((abs(leg["qty"]) for leg in side), Decimal(0))
    if not net or not held:
        return Decimal(0)
    return abs(net) * sum((abs(leg["qty"]) * leg["entry"] for leg in side), Decimal(0)) / held


def perp_cell(label: str, css: str, body: str) -> str:
    classes = f' class="{css}"' if css else ""
    return f'<td{classes} data-label="{html.escape(label)}">{body}</td>'


def perp_money_cell(value: Decimal | None, missing: str = PERP_NOT_AVAILABLE) -> str:
    if value is None:
        return f'<span class="pp-none">{html.escape(missing)}</span>'
    tone = tone_of(value)
    return f'<span class="{tone}">{html.escape(money(value, signed=True))}</span>' if tone else html.escape(
        money(value, signed=True)
    )


def perp_leg_funding(leg: dict, trade: dict, now_ms: int) -> str:
    text = perp_money_cell(leg["funding"]) if leg["funding_rows"] else '<span class="pp-none">None recorded</span>'
    if now_ms > trade["bound"]:
        text += "<small>none on file after the run ended</small>"
    return text


def perp_open_table(groups: list[dict], now_ms: int) -> str:
    bodies = []
    for group in groups:
        trade, legs = group["trade"], sorted(group["legs"], key=lambda leg: leg["connector"])
        status = perp_hedge_status(legs)
        run = perp_run_cell(trade)
        rows = []
        for leg in legs:
            value = abs(leg["qty"]) * leg["entry"]
            cells = (
                run,
                html.escape(perp_venue(leg["connector"])),
                "Long" if leg["qty"] > 0 else "Short",
                html.escape(perp_size(leg["qty"])),
                html.escape("$" + coin_price(leg["entry"])),
                PERP_NOT_AVAILABLE,
                html.escape(money(value)) + "<small>at entry price</small>",
                PERP_NOT_AVAILABLE,
                PERP_NOT_AVAILABLE,
                perp_leg_funding(leg, trade, now_ms),
                PERP_NOT_AVAILABLE,
                PERP_NOT_AVAILABLE,
                html.escape(perp_duration(now_ms - leg["since"])),
                html.escape(status),
                PERP_NOT_AVAILABLE,
            )
            rows.append(
                f'<tr><th scope="row" class="sx-coin">{html.escape(group["coin"])}</th>'
                + "".join(perp_cell(label, css, body) for (label, css), body in zip(PERP_OPEN_COLUMNS[1:], cells))
                + "</tr>"
            )
        net = sum((leg["qty"] for leg in legs), Decimal(0))
        side = "Flat" if not net else "Long" if net > 0 else "Short"
        unhedged = perp_unhedged(legs)
        net_cells = {
            "Run": run,
            "Long/Short": side,
            "Size": html.escape(perp_size(net)),
            "Value $": html.escape(money(unhedged)) + "<small>not hedged, at entry price</small>",
            "Hedge status": html.escape(status),
        }
        rows.append(
            f'<tr class="pp-net"><th scope="row" class="sx-coin">{html.escape(group["coin"])} net</th>'
            + "".join(
                perp_cell(label, css, net_cells.get(label, ""))
                for label, css in PERP_OPEN_COLUMNS[1:]
            )
            + "</tr>"
        )
        bodies.append(f'<tbody class="pp-pair">{"".join(rows)}</tbody>')
    return (
        '<div class="sx-scroll" tabindex="0" role="region" aria-label="Open positions">'
        f'<table class="sx-table pp-open"><thead><tr>{scanner_head(PERP_OPEN_COLUMNS)}</tr></thead>'
        f'{"".join(bodies)}</table></div>'
    )


def perp_left_text(trade: dict) -> str:
    left = trade["left"]
    if not left:
        return '<span class="pp-none">Nothing</span>'
    parts = []
    for leg in sorted(left, key=lambda leg: leg["connector"]):
        side = "long" if leg["qty"] > 0 else "short"
        value = abs(leg["qty"]) * leg["entry"]
        parts.append(
            f"<li>{html.escape(perp_size(leg['qty']))} {side} on {html.escape(perp_venue(leg['connector']))}, "
            f"{html.escape(money(value))}</li>"
        )
    hedge = perp_hedge_status([{"qty": leg["qty"]} for leg in left])
    return f'<ul class="pp-left">{"".join(parts)}</ul><small>{html.escape(hedge)}</small>'


def perp_run_cell(trade: dict) -> str:
    """Run 3 over hb4, so both tables stay narrow enough for a laptop screen."""
    return f"{html.escape(perp_run_numbers(trade))}<small>{html.escape(trade['container'])}</small>"


def perp_trade_row(trade: dict) -> str:
    day, _sep, clock = manila_time(trade["start"]).partition(", ")
    maker, hedge = trade["maker"], trade["hedge"]
    route = perp_venue(maker["connector"]) + " → " + (perp_venue(hedge["connector"]) if hedge else "no hedge fill")
    seconds = "—"
    if hedge is not None:
        gap = max(0, hedge["ts"] - maker["ts"]) // 1000
        seconds = "under 1 s" if gap == 0 else f"{gap} s"
    if trade["funding_rows"]:
        funding = perp_money_cell(trade["funding"])
    else:
        funding = '<span class="pp-none">None recorded</span>'
    if trade["funding_gap"]:
        funding += "<small>none on file after the run ended</small>"
    if trade["left"] and trade["closed_later"]:
        if trade["leftover_after_fees"] is None:
            leftover = '<span class="pp-none">not recorded</span>'
        else:
            leftover = perp_money_cell(trade["leftover_pnl"])
    elif trade["left"]:
        leftover = '<span class="pp-none">still open</span>'
    else:
        leftover = '<span class="pp-none">None</span>'
    if trade["fees"] is not None:
        fees = perp_money_cell(-trade["fees"])
    elif trade.get("manual_unknown"):
        fees = perp_money_cell(-trade["trade_fees"]) + "<small>closing fee not recorded</small>"
    else:
        fees = perp_money_cell(None, "not recorded")
    total = perp_money_cell(trade["total"])
    if trade["total"] is None:
        total += "<small>until it closes</small>" if not trade["closed"] else "<small>close price not recorded</small>"
    tone = {"Closed": "ok", "Closed later": "late", "Closed manually": "late", "Still open": "bad"}[trade["status"]]
    cells = (
        perp_run_cell(trade),
        html.escape(trade["coin"]),
        html.escape(route),
        html.escape(perp_size(trade["maker_filled"])),
        html.escape(perp_size(trade["hedge_filled"])) if trade["hedge_filled"] is not None else "—",
        html.escape(seconds),
        perp_left_text(trade),
        perp_money_cell(trade["trading"]),
        fees,
        funding,
        leftover,
        total,
        f'<span class="pp-mark {tone}">{html.escape(trade["status"])}</span>',
    )
    return (
        f'<tr><th scope="row">{html.escape(day)}<small>{html.escape(clock)}</small></th>'
        + "".join(perp_cell(label, css, body) for (label, css), body in zip(PERP_TRADE_COLUMNS[1:], cells))
        + "</tr>"
    )


def perp_tiles(closed: list[dict], unhedged: Decimal, open_count: int) -> str:
    trading = sum((trade["trading_after_fees"] for trade in closed), Decimal(0))
    funding = sum((trade["funding"] for trade in closed), Decimal(0))
    leftover = sum((trade["leftover_after_fees"] for trade in closed), Decimal(0))
    tiles = []
    for label, value, note in (
        ("Trading profit after fees", trading, "Maker and hedge fills, after their fees"),
        ("Funding", funding, "Recorded by the bots while their runs were going"),
        ("Leftover positions P&amp;L", leftover, "Closing what was left open, after its fees"),
        ("Real total", trading + funding + leftover, "The number to judge by"),
    ):
        tone = tone_of(value)
        tiles.append(
            f'<section class="dash-tile" aria-label="{label}"><p class="tb-label">{label}</p>'
            f'<p class="tb-value{" " + tone if tone else ""}">{html.escape(money(value, signed=True))}</p>'
            f'<p class="tb-split">{note}</p></section>'
        )
    note = PERP_ON_RECORD if open_count else "Nothing open in the trade records; not confirmed on the exchange"
    tiles.append(
        '<section class="dash-tile" aria-label="Unhedged now $"><p class="tb-label">Unhedged now $</p>'
        f'<p class="tb-value">{html.escape(money(unhedged))}</p><p class="tb-split">{html.escape(note)}</p></section>'
    )
    return f'<div class="dash-cards lo-tiles pp-tiles">{"".join(tiles)}</div>'


def perp_total_chart(closed: list[dict]) -> str:
    """Real total added up trade by trade, one step at each trade's close, times in Manila."""
    closed = sorted(closed, key=lambda trade: trade["end"])
    if len(closed) < 2:
        return '<p class="empty-type">The chart needs two closed trades.</p>'
    points, running = [], Decimal(0)
    for trade in closed:
        running += trade["total"]
        points.append((trade["end"], running, trade))
    ticks = chart_ticks(min([Decimal(0), *(point[1] for point in points)]), max([Decimal(0), *(point[1] for point in points)]))
    low, high = ticks[0], ticks[-1]
    start, end = closed[0]["start"], points[-1][0]
    span = (end - start) or 1

    def x(moment: int) -> float:
        return (moment - start) / span * 1000

    def y(value: Decimal) -> float:
        return float((high - value) / (high - low) * 1000)

    line, previous = [f"{x(start):.1f},{y(Decimal(0)):.1f}"], Decimal(0)
    dots = []
    for moment, value, trade in points:
        line += [f"{x(moment):.1f},{y(previous):.1f}", f"{x(moment):.1f},{y(value):.1f}"]
        previous = value
        label = (
            f"{manila_time(moment)} · {trade['coin']} {perp_runs_label(trade)} · "
            f"{money(trade['total'], signed=True)}, total {money(value, signed=True)}"
        )
        dots.append(
            f'<i class="pp-dot" style="left:{x(moment) / 10:.2f}%;top:{y(value) / 10:.2f}%" '
            f'title="{html.escape(label)}"></i>'
        )
    grid = "".join(
        f'<div class="lo-tick{" zero" if not tick else ""}" style="top:{(high - tick) / (high - low) * 100:.2f}%">'
        f"<span>{html.escape(axis_dollars(tick))}</span></div>"
        for tick in ticks
    )
    times = "".join(f"<span>{html.escape(manila_time(moment))}</span>" for moment in (start, end))
    return (
        f'<div class="lo-key"><span>Now {html.escape(money(running, signed=True))} after '
        f"{len(points)} closed trades</span></div>"
        '<div class="lo-plot" role="img" aria-label="Real total in dollars after each closed trade">'
        f'{grid}<svg viewBox="0 0 1000 1000" preserveAspectRatio="none" aria-hidden="true">'
        f'<polyline class="s-total" points="{" ".join(line)}"/></svg>{"".join(dots)}</div>'
        f'<div class="lo-times">{times}</div>'
    )


def perp_by_coin(closed: list[dict]) -> str:
    coins: dict[str, list[Decimal]] = {}
    for trade in closed:
        sums = coins.setdefault(trade["coin"], [Decimal(0), Decimal(0), Decimal(0)])
        sums[0] += trade["trading_after_fees"]
        sums[1] += trade["leftover_after_fees"]
        sums[2] += trade["total"]
    if not coins:
        return '<p class="empty-type">No closed trade yet.</p>'
    rows = [
        (coin, [(Decimal(0), sums[0], "c-trading"), (Decimal(0), sums[1], "c-leftover")], sums[2])
        for coin, sums in sorted(coins.items(), key=lambda item: item[1][2], reverse=True)
    ]
    return (
        '<div class="lo-key"><span><i class="c-trading"></i>Trading after fees</span>'
        '<span><i class="c-leftover"></i>Leftover after fees</span></div>'
        + bar_rows(rows, amount=lambda value: money(value, signed=True))
    )


def perp_run_name(run: dict) -> str:
    return f"{run['container']} run {run['run']}" + (f" ({pair_label(run['pair'])})" if run.get("pair") else "")


def perp_positions_body(book: dict, now: datetime | None = None) -> str:
    head = (
        f'<header class="head"><div><h1>{PERP_POSITIONS_NAME}</h1>'
        "<p>Read only. Each Perps XEMM trade judged by its real total, including whatever position was "
        "left open after it. This page cannot trade, close, start or stop anything. It refreshes every "
        "10 minutes.</p>"
        '<p class="acct"><a href="/perps-xemm">&lsaquo; Back to Perps XEMM</a></p>'
        '<p class="acct">Tracking covers recorded perp runs only: trade files with no run summary, such as '
        "early tests, are left out.</p>"
    )
    if book.get("state") != "ok":
        return (
            f"{head}</div></header>"
            '<p class="empty-type">The run summaries could not be read, so no numbers are shown.</p>'
        )
    now_ms = book["now"] if now is None else int(now.timestamp() * 1000)
    trades = book["trades"]
    closed = [trade for trade in trades if trade["closed"]]
    valued = [trade for trade in closed if trade["total"] is not None]
    open_count = len(trades) - len(closed)
    unvalued = len(closed) - len(valued)
    unhedged = sum((perp_unhedged(group["legs"]) for group in book["open"]), Decimal(0))
    tiles = perp_tiles(valued, unhedged, open_count)
    counted = f"The tiles count {len(valued)} closed trades from {book['runs']} recorded runs."
    if unvalued:
        counted += (
            f" {unvalued} closed manually without a close fill on file "
            f"{'is' if unvalued == 1 else 'are'} left out until the close price is recorded."
        )
    if open_count:
        counted += f" {open_count} still open {'is' if open_count == 1 else 'are'} left out until it closes."
    if book["open"]:
        positions = (
            f'<p class="pp-flag">{PERP_ON_RECORD}. {PERP_LIVE_FIELDS} show not available until the page has '
            "a live reading from the exchange.</p>" + perp_open_table(book["open"], now_ms)
        )
    else:
        positions = (
            '<p class="pp-plain">Nothing is open. Every position from the recorded perp runs is closed in the '
            "trade records; this is not confirmed on the exchange.</p>"
        )
    if trades:
        rows = "".join(perp_trade_row(trade) for trade in trades)
        after = (
            '<div class="sx-scroll" tabindex="0" role="region" aria-label="After each trade">'
            f'<table class="sx-table pp-trades"><thead><tr>{scanner_head(PERP_TRADE_COLUMNS)}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>"
        )
    else:
        after = '<p class="empty-type">No recorded perp run has a fill yet.</p>'
    notes = [
        "A trade runs from its first fill until every position it opened is closed again. Left over is "
        "what its own fills left open; a separate close script often closes it later.",
        "Trading P&L and Leftover P&L are price results before fees. Fees are every fee of the trade, "
        "closing the leftover included. Real total = Trading P&L + Fees + Funding + Leftover P&L.",
        "Closed: the run closed everything itself. Closed later: something stayed open and the close "
        "script closed it afterwards. Closed manually: closed outside the bot; a missing close price or "
        "fee stays not available. Still open: the trade records show a position open now.",
        "Funding is recorded by the bot only while its run is going. A leftover kept open after the run "
        "ended may have paid or received funding that no file holds; such trades are marked.",
    ]
    if book["idle"]:
        names = ", ".join(perp_run_name(run) for run in book["idle"])
        notes.append(f"Recorded runs with no fills: {names}.")
    for key, text in (
        ("outside", "fills in these trade files fall outside every recorded run and are left out"),
        ("unmatched", "close-script fills match nothing a recorded run left open and are left out"),
        ("unassigned_funding", "funding rows fall while nothing was open and are left out"),
        ("excluded", "fills priced in a coin other than a dollar coin are left out"),
        ("undated", "recorded runs have no start time and are left out"),
    ):
        if book[key]:
            notes.append(f"{book[key]} {text}.")
    if book["unread"]:
        notes.append(
            "The trade files of " + ", ".join(book["unread"]) + " could not be read, so their runs are left out."
        )
    return (
        f"{head}</div></header>{tiles}<p class=\"pp-count\">{html.escape(counted)}</p>"
        f'<section class="lo-card" aria-label="Open positions"><h2>Open positions</h2>{positions}</section>'
        '<section class="lo-card" aria-label="After each trade"><h2>After each trade</h2>'
        f"<p>Newest first. Times in Manila, dollar coins counted as $1.</p>{after}"
        '<ul class="sx-notes">' + "".join(f"<li>{html.escape(note)}</li>" for note in notes) + "</ul></section>"
        '<div class="lo-two"><section class="lo-card" aria-label="Result by coin"><h2>Result by coin</h2>'
        f"<p>Closed trades, best first. The result includes funding.</p>{perp_by_coin(valued)}</section>"
        '<section class="lo-card" aria-label="Real total over time"><h2>Real total over time</h2>'
        f"<p>Added up at each trade's close. Hover a dot for the trade.</p>{perp_total_chart(valued)}</section></div>"
        f'<p class="sx-foot">{html.escape(PERP_LIVE_FIELDS)} need a live reading from the exchange, which this '
        "page does not have yet, so they show not available rather than a guess.</p>"
    )


def perp_positions_page(book: dict, now: datetime | None = None) -> bytes:
    """Perps XEMM's trades with their leftovers, and what the trade records show open now."""
    return document(
        f"{PERP_POSITIONS_NAME} · Hummingbot",
        "bots",
        perp_positions_body(book, now),
        tabs=type_tabs("perps-xemm"),
        extra_css=SPOT_SCANNER_CSS + LEFTOVERS_CSS + PERP_SCANNER_CSS + PERP_POSITIONS_CSS,
    )


PERP_POSITIONS_CSS = """
.pp-tiles { grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr)); margin-bottom: 8px; }
/* The subgrid keeps the values of one row level when a label wraps to two lines. */
.pp-tiles .dash-tile { display: grid; grid-row: span 3; grid-template-rows: subgrid; row-gap: 0; align-content: start; }
.pp-trades th small { display: block; margin-top: 2px; font-size: 12px; font-weight: 500; color: var(--muted); }
.sx-table td small, .pp-trades td.pp-left { white-space: normal; }
/* Sixteen columns fit a laptop only when cells may wrap; the notes keep a width so they do not stack word by word. */
@media (min-width: 721px) {
  .pp-trades th, .pp-trades td { padding-left: 10px; }
  .pp-trades td.pp-left { min-width: 150px; }
  .pp-open th, .pp-open td { padding-left: 8px; white-space: normal; }
  .pp-open td.num small { min-width: 6.5em; }
  .pp-open .pp-keep { white-space: nowrap; }
}
.pp-count { margin: 0 0 18px; font-size: 13px; color: var(--muted); }
.pp-plain { margin: 6px 0 0; font-size: 14.5px; color: var(--ink); }
.pp-flag { margin: 4px 0 12px; padding: 8px 12px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--bad) 45%, var(--line)); font-size: 13.5px; color: var(--ink); }
.sx-table .pos { color: var(--ok); }
.sx-table .neg { color: var(--bad); }
.pp-none, td.pp-na { color: var(--muted); }
.pp-left { margin: 0; padding: 0; list-style: none; }
.pp-pair { border-top: 2px solid var(--line); }
.pp-net th, .pp-net td { font-weight: 650; }
.pp-mark { display: inline-block; padding: 1px 8px; border: 1px solid var(--line); border-radius: 999px; font: 600 11.5px/1.4 system-ui, sans-serif; }
.pp-mark.ok { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 55%, var(--line)); }
.pp-mark.late { color: var(--soft); }
.pp-mark.bad { color: var(--bad); border-color: color-mix(in srgb, var(--bad) 55%, var(--line)); }
.pp-dot { position: absolute; width: 18px; height: 18px; margin: -9px 0 0 -9px; border-radius: 50%; background: radial-gradient(circle, var(--ink) 0 4px, var(--card) 4.5px 6px, transparent 6.5px); cursor: default; }
@media (max-width: 720px) {
  .sx-table tbody.pp-pair { border-top: 2px solid var(--line); }
  .sx-table td.pp-wide { grid-column: span 2; }
  .pp-open .pp-net td:empty { display: none; }
}
@media (max-width: 520px) {
  .pp-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
"""


def type_body(
    slug: str, rows: list[dict], problem: str = "", built_at: float | None = None, top: str = ""
) -> str:
    name = BOT_TYPE_NAMES.get(slug, UNLABELED_NAME)
    type_rows = rows_for_type(rows, slug)
    # Every Spot XEMM container gets a card, also before its first run of that type.
    standby = [] if slug == SPOT_XEMM_SLUG else [row for row in type_rows if on_standby(row)]
    cards = [row for row in type_rows if row not in standby]
    total, skipped = pnl_sum(type_rows)
    wallet = next((row.get("wallet") or "" for row in rows if row.get("wallet")), "")
    if type_rows:
        summary = f"{bot_count_text(len(type_rows))} &middot; P&amp;L {html.escape(money(total, signed=True))}"
    else:
        summary = "0 bots &middot; P&amp;L &mdash;"
    chips_page = slug in CHIP_PAGES
    body = [f'<header class="head"><div><h1>{html.escape(name)}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    if not chips_page:
        body.append(f'<p class="type-summary">{summary}</p>')
    if skipped:
        body.append(f'<p class="type-skip">{html.escape(skipped_note(skipped))}</p>')
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    if rows and wallet and not chips_page:
        body.append(f'<p class="acct">{html.escape(wallet)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    body.append(top)
    if not type_rows and not problem:
        labels_file = LABELS_PATH.as_posix()
        if slug == UNLABELED_SLUG:
            message = f"No bot is untyped. Set a container's style in {labels_file}."
        else:
            message = f"No bot carries this type. Set a container's style in {labels_file}."
        body.append(f'<p class="empty-type">{html.escape(message)}</p>')
    if cards:
        if slug == "btc-spot-directional":
            body.append(
                '<div class="grid btc-grid">'
                + "".join(btc_bot_card(row) for row in cards)
                + "</div>"
            )
            body.append(BTC_RANGE_SCRIPT)
        else:
            body.append('<div class="grid">' + "".join(bot_card(row) for row in cards) + "</div>")
    if standby:
        body.append(standby_card(standby))
    return "".join(body)


def type_page(
    slug: str, rows: list[dict], problem: str = "", built_at: float | None = None, top: str = ""
) -> bytes:
    """One bot type's page (or the Unlabeled list); `top` is ready HTML shown above the bot cards."""
    name = BOT_TYPE_NAMES.get(slug, UNLABELED_NAME)
    return document(
        f"{name} · Hummingbot",
        "bots",
        type_body(slug, rows, problem=problem, built_at=built_at, top=top),
        tabs=type_tabs(slug),
    )


DRY_RUN_NOT_READ = "The dry-run file was not read"
DRY_RUN_NOT_STARTED = "Dry run has not started"
# A strategy whose v1 is retired has no card to fall back on while none of its later runs was read.
DRY_RUN_BOT_PILLS = {
    "running": ("ok", "Bot running"),
    "stopped": ("wait", "Bot has stopped"),
    "not-running": ("wait", "Bot not running"),
}


def run_price(value: Decimal | float) -> str:
    """A coin's price with two places, or up to four when the file holds them (60.36, 59.7564);
    under 1, five significant figures (0.0039583), which four places would cut to 0.004."""
    if abs(Decimal(str(value))) < 1:
        return scanner_price(Decimal(str(value)))
    number = Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    text = f"{number:,.4f}"
    whole, _, places = text.partition(".")
    places = places.rstrip("0")
    return f"{whole}.{places.ljust(2, '0')}"


def chart_price(value: float) -> str:
    """A candle price on a Dry Runs chart: two places, or a run_price under 1."""
    return f"{value:,.2f}" if abs(value) >= 1 else run_price(value)


def run_usd(value: Decimal) -> str:
    """A coin's price in dollars, as btc_usd writes it, with run_price's places under 1."""
    return btc_usd(value) if abs(value) >= 1 else "$" + run_price(value)


def chart_step(span: float, target: int) -> float:
    raw = span / max(1, target)
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiple in (1, 2, 2.5, 5, 10):
        if raw <= multiple * magnitude:
            return multiple * magnitude
    return 10 * magnitude


def axis_label(value: float, step: float) -> str:
    places = 0 if step >= 1 and float(step).is_integer() else len(f"{step:.6f}".rstrip("0").split(".")[1])
    return f"{value:,.{places}f}"


# The Open Trades chart's timeframes in the order of their pills: key, pill label, candle length.
DRY_RUN_FRAMES = (("1h", "1H", 3_600_000), ("4h", "4H", 14_400_000), ("1d", "Daily", 86_400_000))
DRY_RUN_FRAME_BY_KEY = {key: (label, length) for key, label, length in DRY_RUN_FRAMES}
DRY_RUN_FRAME_DEFAULT = "1h"
# Its ranges: key, pill label and the days of candles shown, ending at the newest candle. A range
# is a span of time, so the 1D pill holds 24 hourly, 6 four-hour or 1 daily candle.
DRY_RUN_RANGES = (("1d", "1D", 1), ("3d", "3D", 3), ("7d", "7D", 7), ("30d", "30D", 30))
DRY_RUN_RANGE_DEFAULT = "30d"
# A framed chart with few candles (Daily on 1D holds one) keeps each body this wide at most, so it
# stays a candle instead of a slab as wide as the plot.
DRY_RUN_BODY_MAX = 28.0


def chart_hour_label(moment_ms: int) -> str:
    """An intraday candle's open in Manila time for the chart's axis: Dec 24 5 PM."""
    moment = datetime.fromtimestamp(moment_ms / 1000, tz=MANILA)
    return f"{MONTHS[moment.month - 1]} {moment.day} {moment.hour % 12 or 12} {'AM' if moment.hour < 12 else 'PM'}"


def dry_run_range_candles(candles: list[dict], days: int) -> list[dict]:
    """The candles opened within `days` days before the newest candle's open, the newest included."""
    if not candles:
        return []
    cutoff = candles[-1]["ts"] - days * 86_400_000
    return [candle for candle in candles if candle["ts"] > cutoff]


def dry_run_chart_svg(
    candles: list[dict],
    entry: dict | None,
    price: Decimal | None,
    compact: bool,
    range_label: str,
    pair: str = DRY_RUN_PAIR,
    frame: str | None = None,
    marks: list[dict] | None = None,
) -> str:
    """Candles of the run's pair with the paper entry, if any; the same drawing as the BTC card's.

    With no frame the candles are daily, as the Scanner tab draws them. A frame (1h, 4h or 1d)
    names the timeframe in the drawing's label, puts a 1H or 4H candle's Manila time on the axis
    and the candle tooltips, and sets the candle length the entry marker snaps to. `marks` are a
    run's closed trades' fills, each {"ms", "price", "buy", "label"}: a triangle on the candle that
    holds it, up for a paper buy and down for a paper sell, as the BTC card marks its own fills.
    """
    if not candles:
        return ""
    frame_name, interval_ms = DRY_RUN_FRAME_BY_KEY.get(frame, ("daily", None))
    intraday = interval_ms is not None and interval_ms < 86_400_000
    if compact:
        width, height = 360.0, 232.0
        pad_left, pad_right, pad_top, pad_bottom = 6.0, 52.0, 10.0, 24.0
        max_ticks = 3
    else:
        width, height = 744.0, 318.0
        pad_left, pad_right, pad_top, pad_bottom = 8.0, 66.0, 14.0, 26.0
        max_ticks = 4
    # SVG text is sized in the drawing's own units, and a monospace glyph is about 0.62 of its
    # font size wide (11 units, 10 on the narrow chart). A coin under 1 USDT writes a longer
    # price than SOL's, so the right-hand column widens until the price tag holds its text.
    font = 10.0 if compact else 11.0
    if price is not None:
        pad_right = max(pad_right, len(chart_price(float(price))) * font * 0.62 + 12)
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom
    count = len(candles)
    slot = plot_w / max(1, count)
    first_center = pad_left + (slot / 2 if count > 1 else plot_w / 2)
    last_center = pad_left + plot_w - (slot / 2 if count > 1 else plot_w / 2)
    t0 = candles[0]["ts"]
    t1 = candles[-1]["ts"]
    window_ms = interval_ms or 86_400_000

    def x_for_time(moment: int) -> float:
        if count <= 1 or t1 <= t0:
            return pad_left + plot_w / 2
        ratio = (moment - t0) / (t1 - t0)
        return first_center + ratio * (last_center - first_center)

    prices = [c["high"] for c in candles] + [c["low"] for c in candles]
    entry_price = float(entry["price"]) if entry else None
    if entry_price is not None:
        prices.append(entry_price)
    shown_marks = [
        mark for mark in marks or ()
        if mark.get("ms") is not None and t0 <= mark["ms"] <= t1 + window_ms
    ]
    prices.extend(float(mark["price"]) for mark in shown_marks)
    low = min(prices)
    high = max(prices)
    span = high - low or max(high * 0.1, 1.0)
    low -= span * 0.06
    high += span * 0.06

    def y_for(value: float) -> float:
        return pad_top + (high - value) / (high - low) * plot_h

    chart_class = "btc-chart-narrow" if compact else "btc-chart-wide"
    out = [
        f'<svg class="btc-chart {chart_class}" viewBox="0 0 {width:.0f} {height:.0f}" '
        f'width="100%" role="img" aria-label="{html.escape(pair)} {frame_name} candles, {range_label}'
        f'{", Manila time" if intraday else ""}">'
    ]
    step = chart_step(high - low, 6)
    grid_value = math.floor(low / step + 1) * step
    price_y = y_for(float(price)) if price is not None and low <= float(price) <= high else None
    while grid_value < high:
        gy = y_for(grid_value)
        out.append(
            f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{gy:.1f}" y2="{gy:.1f}" class="grid-l"/>'
        )
        # The price tag (18 units tall, centred on the price) shares the right-hand column;
        # a label whose 8-unit glyphs come within 4 units of it would touch or hide under it.
        if price_y is None or abs(gy - price_y) >= 18:
            out.append(
                f'<text x="{width - 3:.1f}" y="{gy + 4:.1f}" class="ax" text-anchor="end">'
                f"{axis_label(grid_value, step)}</text>"
            )
        grid_value += step

    tick_indices = [0] if count <= 1 else sorted(
        {round(k * (count - 1) / (max_ticks - 1)) for k in range(max_ticks)}
    )
    for index in tick_indices:
        moment = candles[index]["ts"]
        tx = x_for_time(moment)
        day = datetime.fromtimestamp(moment / 1000, tz=timezone.utc)
        tick_text = chart_hour_label(moment) if intraday else f"{MONTHS[day.month - 1]} {day.day}"
        label_x, anchor = tx, "middle"
        if count > 1 and index == tick_indices[0]:
            label_x, anchor = pad_left, "start"
        out.append(
            f'<line x1="{tx:.1f}" x2="{tx:.1f}" y1="{pad_top:.1f}" y2="{pad_top + plot_h:.1f}" class="grid-v"/>'
            f'<text x="{label_x:.1f}" y="{height - 7:.1f}" class="ax" text-anchor="{anchor}">'
            f"{tick_text}</text>"
        )

    if entry_price is not None:
        buy = entry["side"] != "SELL"
        line_y = y_for(entry_price)
        word = "buy" if buy else "sell"
        out.append(
            f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{line_y:.1f}" '
            f'y2="{line_y:.1f}" class="entry-l {"up" if buy else "dn"}"/>'
            f'<text x="{pad_left + 6:.1f}" y="{max(pad_top + 11, line_y - 5):.1f}" '
            f'class="lvl {"buy-t" if buy else "sell-t"}">Paper {word} {html.escape(run_price(entry_price))}</text>'
        )

    body_width = max(1.2, slot * 0.62)
    if interval_ms:
        body_width = min(body_width, DRY_RUN_BODY_MAX)
    for candle in candles:
        cx = x_for_time(candle["ts"])
        open_p, high_p, low_p, close_p = candle["open"], candle["high"], candle["low"], candle["close"]
        tone = "up" if close_p >= open_p else "dn"
        top = y_for(max(open_p, close_p))
        bottom = y_for(min(open_p, close_p))
        day = datetime.fromtimestamp(candle["ts"] / 1000, tz=timezone.utc)
        when = f"{manila_time(candle['ts'])} Manila" if intraday else f"{MONTHS[day.month - 1]} {day.day}"
        tooltip = (
            f"{when} · O {chart_price(open_p)} H {chart_price(high_p)} "
            f"L {chart_price(low_p)} C {chart_price(close_p)}"
        )
        out.append(
            f'<g class="candle"><title>{html.escape(tooltip)}</title>'
            f'<line x1="{cx:.1f}" x2="{cx:.1f}" y1="{y_for(high_p):.1f}" y2="{y_for(low_p):.1f}" class="wick {tone}"/>'
            f'<rect x="{cx - body_width / 2:.1f}" y="{top:.1f}" width="{body_width:.1f}" '
            f'height="{max(1.2, bottom - top):.1f}" class="body {tone}"/></g>'
        )

    def marker(moment: int, level: float, buy: bool, label: str) -> None:
        # Candles sit at their open time, so a framed chart puts the marker on the candle that
        # holds the fill instead of between it and the next one.
        at = moment - moment % interval_ms if interval_ms else moment
        mx = min(pad_left + plot_w, max(pad_left, x_for_time(at)))
        my = y_for(level)
        if buy:
            points = f"{mx:.1f},{my - 5:.1f} {mx - 4.5:.1f},{my + 4:.1f} {mx + 4.5:.1f},{my + 4:.1f}"
        else:
            points = f"{mx:.1f},{my + 5:.1f} {mx - 4.5:.1f},{my - 4:.1f} {mx + 4.5:.1f},{my - 4:.1f}"
        out.append(
            f'<polygon points="{points}" class="mark {"mark-buy" if buy else "mark-sell"}">'
            f"<title>{html.escape(label)}</title></polygon>"
        )

    for mark in shown_marks:
        marker(mark["ms"], float(mark["price"]), mark["buy"], mark["label"])
    if entry_price is not None and entry.get("ms") is not None and t0 <= entry["ms"] <= t1 + window_ms:
        buy = entry["side"] != "SELL"
        marker(
            entry["ms"], entry_price, buy,
            f"Paper {'buy' if buy else 'sell'} at {run_price(entry_price)}, {manila_time(entry['ms'])}",
        )

    if price is not None:
        price_f = float(price)
        if low <= price_f <= high:
            py = y_for(price_f)
            tag_x = pad_left + plot_w + 3
            tag_w = pad_right - 6
            out.append(
                f'<line x1="{pad_left:.1f}" x2="{pad_left + plot_w:.1f}" y1="{py:.1f}" y2="{py:.1f}" class="now-l"/>'
                f'<rect x="{tag_x:.1f}" y="{py - 9:.1f}" width="{tag_w:.1f}" height="18" rx="4" class="now-tag"/>'
                f'<text x="{tag_x + tag_w / 2:.1f}" y="{py + 4:.1f}" class="now-t" text-anchor="middle">'
                f"{chart_price(price_f)}</text>"
            )
    out.append("</svg>")
    return "".join(out)


def dry_run_price_block(latest: dict | None, price: Decimal | None, coin: str | None = "SOL") -> str:
    label = f"{html.escape(coin)} price now" if coin else "Price now"
    parts = ['<div class="btc-price">', f'<span class="btc-now-label">{label}</span>']
    if latest is None or price is None:
        note = "Price unavailable right now" if coin else "No price until the run names a coin"
        parts.append('<strong class="btc-now-price none">&mdash;</strong>')
        parts.append(f'<span class="btc-now-change zero">{note}</span>')
        parts.append("</div>")
        return "".join(parts)
    parts.append(f'<strong class="btc-now-price">{run_usd(price)}</strong>')
    open_p = dry_run_decimal(latest.get("open"))
    if open_p is not None and open_p > 0:
        change_pct = (price - open_p) / open_p * 100
        if change_pct < 0:
            arrow, tone = "▼", "neg"
        elif change_pct > 0:
            arrow, tone = "▲", "pos"
        else:
            arrow, tone = "•", "zero"
        # Binance's daily candle opens at 00:00 UTC, which is 8:00 AM in Manila.
        parts.append(
            f'<span class="btc-now-change {tone}">{arrow} {abs(change_pct):.2f}% '
            "since the 8:00 AM Manila daily open</span>"
        )
    else:
        parts.append('<span class="btc-now-change zero">Daily open unavailable</span>')
    parts.append("</div>")
    return "".join(parts)


def dry_run_event_summary(events: list[dict]) -> tuple[str, str]:
    if not events:
        return "No events yet", "The events file is empty"
    counts: dict[str, int] = {}
    for event in events:
        counts[event["kind"]] = counts.get(event["kind"], 0) + 1
    words = " · ".join(f"{count} {kind.replace('_', ' ')}" for kind, count in counts.items())
    last = events[-1]
    sub = f"Last: {last['kind'].replace('_', ' ')}"
    if last["ms"] is not None:
        sub += f", {manila_time(last['ms'])}"
    return words, sub


PAPER_OPEN_NOTE = (
    "Unrealised is before fees and funding: the price move since entry at the latest daily candle close."
)
PAPER_CLOSED_TEXT = (
    "Paper trades, simulated by the dry run; no real order reached an exchange. "
    "Fee is the trade&#x27;s whole fees, entry and exit together. The run records funding separately "
    "from fees, and Result is the net P&amp;L after fees and funding, as it books the trade when it "
    "closes. Total value is the paper balance after the close. Prices are in USDT."
)
PAPER_CLOSED_NOTE = f'<p class="sc-note">{PAPER_CLOSED_TEXT}</p>'


def dry_run_feed_rows(feed: dict | None) -> list[dict]:
    """The readable feed rows scoped to one follower run; none when the feed is absent."""
    if not isinstance(feed, dict) or feed.get("file") != "ok":
        return []
    run_key = feed.get("run")
    if not run_key:
        return []
    return [
        row for row in feed.get("rows") or ()
        if isinstance(row, dict) and row.get("run") == run_key
    ]


def dry_run_feed_note(feed: dict | None) -> str:
    """The note under a strategy tab's trade tables naming this run's feed rows or why they are absent."""
    feed = feed if isinstance(feed, dict) else {"file": "missing", "rows": [], "unread": 0}
    state = feed.get("file") or "missing"
    if state == "standalone":
        return ""
    when = html.escape(manila_time(feed["read_ms"])) if feed.get("read_ms") is not None else "&mdash;"
    if state == "ok":
        if feed.get("rows"):
            note = (
                f'<p class="sc-note">Market direction, trend alignment and holding come from this run&#x27;s rows in '
                f'<code>{SCANNER_METRICS_FILE}</code>; snapshot read {when}. Missing fields show a dash.'
            )
            if feed.get("unread"):
                note += f' {feed["unread"]} unreadable metrics lines left out.'
            return note + "</p>"
        return (
            f'<p class="sc-note">No rows for this run in <code>{SCANNER_METRICS_FILE}</code> yet, so market '
            "direction, trend alignment and holding show a dash.</p>"
        )
    if state == "missing":
        return (
            f'<p class="sc-note">The metrics feed (<code>{SCANNER_METRICS_FILE}</code>) is not there yet, so '
            "those fields show a dash.</p>"
        )
    return (
        f'<p class="sc-note">The metrics feed (<code>{SCANNER_METRICS_FILE}</code>) was not read, so those '
        "fields show a dash.</p>"
    )


def dry_run_open_trades(
    state: dict | None, pair: str | None, price: Decimal | None,
    read_ms: int | None, now_ms: int, slug: str | None = None, feed: dict | None = None,
) -> list[dict]:
    """The Paper run's single open position, in the Scanner open-trade row shape.

    Size is the position's USDT notional (the executor's filled quote, else entry price times
    quantity); price now and unrealised use the same daily close as the Paper run P&L tile.
    Metrics come only from this run's own matched feed row; missing fields stay None, never zero,
    timestamp-derived or borrowed from another run.
    """
    if not isinstance(state, dict):
        return []
    position = dry_run_open_position(state)
    if not position:
        return []
    pair_text = pair or position.get("pair") or ""
    coin = pair_text.split("-")[0] if pair_text else ""
    entry, qty, side = position["entry_price"], position["qty"], position["side"]
    executor = state.get("executor") if isinstance(state.get("executor"), dict) else None
    size = None
    if executor is not None and executor.get("filled_quote") is not None:
        size = executor["filled_quote"]
    elif entry is not None and qty is not None:
        size = entry * qty
    unrealised = pct = None
    if price is not None and entry is not None and qty is not None and side in {"BUY", "SELL"}:
        unrealised = (price - entry) * qty * (1 if side == "BUY" else -1)
        if size:
            pct = unrealised / size * 100
    opened_ms = position.get("entry_ms")
    index = scanner_feed_index(dry_run_feed_rows(feed))
    matched = scanner_feed_match(
        position.get("trade_id") or "", slug or "", pair_text, side,
        opened_ms, None, False, index,
    )
    return [{
        "coin": coin,
        "side": side,
        "size": size,
        "entry": entry,
        "price": price,
        "unrealised": unrealised,
        "pct": pct,
        "stop": position.get("stop"),
        "at_entry": position.get("at_entry") is True,
        "opened_ms": opened_ms,
        "quote_ms": None,
        **scanner_metrics_fields(matched),
    }]


def dry_run_closed_rows(
    paper: dict, pair: str | None, slug: str | None = None, feed: dict | None = None,
) -> list[dict] | None:
    """The Paper run's closed trades in the Scanner closed-table row shape, newest close first;
    None when its trades file was not read."""
    trades = paper.get("trades")
    if not isinstance(trades, dict):
        return None
    index = scanner_feed_index(dry_run_feed_rows(feed))
    rows = []
    for position_index, trade in enumerate(trades.get("rows") or ()):
        pair_text = trade.get("pair") or pair or ""
        coin = pair_text.split("-")[0] if pair_text else ""
        entry_ms, exit_ms = trade.get("entry_ms"), trade.get("exit_ms")
        matched = scanner_feed_match(
            trade.get("trade_id") or "", slug or "", pair_text, trade.get("side") or "",
            entry_ms, exit_ms, True, index,
        )
        rows.append({
            "closed_ms": exit_ms,
            "coin": coin,
            "side": trade.get("side") or "",
            "size": trade.get("notional"),
            "entry": trade.get("entry_price"),
            "exit": trade.get("exit_price"),
            "fees": trade.get("fees"),
            "value": trade.get("balance_after"),
            "net": trade.get("net"),
            "reason": trade.get("reason") or "",
            "_index": position_index,
            **scanner_metrics_fields(matched),
        })
    rows.sort(key=lambda row: (row["closed_ms"] is not None, row["closed_ms"] or 0, row["_index"]), reverse=True)
    return rows


def dry_run_open_section(
    slug: str, paper: dict, state: dict | None, pair: str | None, price: Decimal | None,
    market: dict | None, version: str | None, read_ms: int | None, now_ms: int,
    feed: dict | None = None,
) -> str:
    """The Paper run's Open trades section: its own one position or a plain empty message."""
    opening = (
        '<section class="sc-part sc-trades" aria-label="Paper run open trades">'
        '<div class="sc-top"><h3>Open trades</h3>'
    )
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    if not started:
        return f'{opening}</div><p class="sc-line">Dry run has not started</p></section>'
    if not read:
        return f'{opening}</div><p class="sc-line">The dry-run file was not read</p></section>'
    trades = dry_run_open_trades(state, pair, price, read_ms, now_ms, slug=slug, feed=feed)
    if not trades:
        return f'{opening}</div><p class="sc-line">No open trades</p></section>'
    note = f"{len(trades)} open &middot; newest first, Manila time"
    markets = {f"{trades[0]['coin']}-USDT": market} if trades[0]["coin"] and isinstance(market, dict) else {}
    table = scanner_open_table(
        trades, version, False, markets, read_ms=read_ms,
        unrealised_note=PAPER_OPEN_NOTE, feed_html=dry_run_feed_note(feed),
        dom_prefix=f"otc-paper-{slug}", framed=True,
    )
    return f'{opening}<p class="sc-note">{note}</p></div>{table}</section>'


def dry_run_closed_section(
    paper: dict, pair: str | None, read_ms: int | None, slug: str | None = None,
    feed: dict | None = None,
) -> str:
    """The Paper run's Closed trades section from its own trades.jsonl rows, newest first."""
    opening = (
        '<section class="sc-part sc-trades" aria-label="Paper run closed trades">'
        '<div class="sc-top"><h3>Closed trades</h3>'
    )
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    if not started:
        return f'{opening}</div><p class="sc-line">Dry run has not started</p></section>'
    if not read:
        return f'{opening}</div><p class="sc-line">The dry-run file was not read</p></section>'
    rows = dry_run_closed_rows(paper, pair, slug=slug, feed=feed)
    if rows is None:
        return f'{opening}</div><p class="sc-line">Paper trades unavailable right now</p></section>'
    if not rows:
        return f'{opening}</div><p class="sc-line">No closed trades yet</p></section>'
    note = f"{len(rows)} closed &middot; newest first, Manila time"
    if len(rows) > SCANNER_CLOSED_SHOWN:
        note += f" &middot; latest {SCANNER_CLOSED_SHOWN} shown"
    table = scanner_closed_table(
        rows, read_ms=read_ms, note_html=PAPER_CLOSED_NOTE, feed_html=dry_run_feed_note(feed),
    )
    return f'{opening}<p class="sc-note">{note}</p></div>{table}</section>'


def dry_run_open_position(state: dict | None) -> dict | None:
    """The paper position state.json holds open, or None; one without a side or entry is none."""
    position = state.get("position") if isinstance(state, dict) else None
    if not position or position["entry_price"] is None or position["side"] == "":
        return None
    return position


def dry_run_result(paper: dict) -> dict:
    """Start capital, paper balance, closed trades and realized paper P&L of one read run.

    The P&L is the paper balance minus Start capital, so it is after costs: each closed trade
    moves the balance by its net P&L, fees and funding included. Runners that save no
    balance_start_usdt move the balance only that way, so the balance less those P&Ls is where
    it began. has_closed is False while no trade has closed, when there is no P&L to show.
    """
    state = paper["state"]
    trades = paper.get("trades") if isinstance(paper.get("trades"), dict) else None
    start, balance = state.get("start"), state.get("balance")
    derived = start is None and balance is not None and trades is not None and trades["net"] is not None
    if derived:
        start = balance - trades["net"]
    closed = paper.get("closed")
    realized = balance - start if balance is not None and start is not None else None
    return {
        "start": start,
        "start_derived": derived,
        "balance": balance,
        "closed": closed,
        "realized": realized,
        "has_closed": bool(closed) or (closed is None and realized is not None and realized != 0),
    }


def dry_run_side_tiles(paper: dict, price: Decimal | None, coin: str | None) -> str:
    """The Start capital, P&L and Position tiles of one paper run, from its own records.

    The strategy tabs' Paper run card and a Strategy Lab pilot's page both draw them, so a run's
    figures read the same wherever it is shown. price is the market price the open position is
    marked at, None when it is not known.
    """
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    state = paper.get("state") if read else None
    position = dry_run_open_position(state)
    executor = state.get("executor") if state else None
    trades = paper.get("trades") if read and isinstance(paper.get("trades"), dict) else None
    if not started:
        missing = DRY_RUN_NOT_STARTED
    elif not read:
        missing = "Dry-run file not read"
    else:
        missing = ""

    result = dry_run_result(paper) if state else None
    start = result["start"] if result else None
    if start is not None and not result["start_derived"]:
        start_value, start_note = btc_usd(start), "Paper money the run started with"
    elif start is not None:
        start_value = btc_usd(start)
        start_note = (
            "Paper balance less the closed trades' net P&L"
            if trades["count"]
            else "Paper balance; no trade has closed yet"
        )
    else:
        start_value, start_note = "&mdash;", missing or "Start capital not in the dry-run file"

    pnl_html = []
    if missing:
        pnl_html.append('<p class="t-mid zero">&mdash;</p>')
        pnl_html.append(f'<p class="t-sub">{html.escape(missing)}</p>')
    else:
        balance, closed = result["balance"], result["closed"]
        realized, has_closed = result["realized"], result["has_closed"]
        if has_closed and realized is not None:
            tone = "zero" if abs(realized) < Decimal("0.005") else ("pos" if realized > 0 else "neg")
            pnl_html.append(f'<p class="t-mid {tone}">{btc_usd(realized, signed=True)}</p>')
            count = f"{closed} closed {'trade' if closed == 1 else 'trades'} · " if closed else ""
            pnl_html.append(f'<p class="t-sub">{count}Paper balance minus Start capital</p>')
        elif has_closed:
            absent = "Paper balance" if balance is None else "Start capital"
            pnl_html.append('<p class="t-mid zero">&mdash;</p>')
            pnl_html.append(f'<p class="t-sub">{absent} not in the dry-run file</p>')
        else:
            pnl_html.append('<p class="t-mid zero">No closed trade yet</p>')
        if position and position["qty"] is not None and price is not None:
            sign = 1 if position["side"] == "BUY" else -1
            unrealized = (price - position["entry_price"]) * position["qty"] * sign
            tone = "zero" if abs(unrealized) < Decimal("0.005") else ("pos" if unrealized > 0 else "neg")
            pnl_html.append(
                f'<p class="t-unreal">Unrealised <b class="{tone}">{btc_usd(unrealized, signed=True)}</b></p>'
                f'<p class="t-sub">Entry {run_price(position["entry_price"])} · price used '
                f"{run_price(price)} · before fees and funding</p>"
            )

    pos_html = []
    if missing:
        pos_html.append(f'<p class="t-mid zero">{"No position" if not started else "&mdash;"}</p>')
        pos_html.append(f'<p class="t-sub">{html.escape(missing)}</p>')
    elif position:
        side_word = "Buy (long)" if position["side"] == "BUY" else "Sell (short)"
        size = []
        if position["qty"] is not None:
            qty = position["qty"].quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            size.append(f"{qty} {coin}" if coin else str(qty))
        if executor and executor["filled_quote"] is not None:
            size.append(btc_usd(executor["filled_quote"]))
        rows = [("Side", side_word), ("Size", " · ".join(size) or "—")]
        quote = run_price(position["entry_price"])
        if position["entry_bid"] is not None and position["entry_ask"] is not None:
            quote += f" · bid {run_price(position['entry_bid'])} ask {run_price(position['entry_ask'])}"
        rows.append(("Entry", quote))
        if position["entry_ms"] is not None:
            rows.append(("Opened", manila_time(position["entry_ms"])))
        funding = btc_usd(position["open_funding"]) if position["open_funding"] is not None else "—"
        payments = position["funding_count"]
        rows.append(("Funding", f"{funding} · {payments} {'payment' if payments == 1 else 'payments'}"))
        pos_html.append(
            '<dl class="dry-pos">'
            + "".join(f"<div><dt>{html.escape(k)}</dt><dd>{html.escape(v)}</dd></div>" for k, v in rows)
            + "</dl>"
        )
    else:
        pos_html.append('<p class="t-mid zero">No open position</p>')
        last_close = executor["close_price"] if executor and executor["is_done"] else None
        if last_close is None and trades and trades["count"]:
            # Paper-based runners drop the executor once it is booked; the trade row keeps the exit.
            last_close = trades["last_exit"]
        if last_close is not None:
            pos_html.append(f'<p class="t-sub">Last paper trade closed at {run_price(last_close)}</p>')
    return (
        '<section class="tile tile-start" aria-label="Start capital">'
        f'<h3>Start capital</h3><p class="t-big">{start_value}</p>'
        f'<p class="t-sub">{html.escape(start_note)}</p></section>'
        f'<section class="tile tile-pnl" aria-label="P&amp;L"><h3>P&amp;L</h3>{"".join(pnl_html)}</section>'
        '<section class="tile tile-pos" aria-label="Position"><h3>Position &middot; paper</h3>'
        f'{"".join(pos_html)}</section>'
    )


def dry_run_card(
    run: dict, entry: dict, market: dict, now_ms: int | None = None,
) -> str:
    """Full-width card for one paper run, in the BTC Spot Directional card's layout.

    market is the candles of the pair dry_run_card_pair finds in the run's records. The Paper run
    figures block comes first and reads dry_run_tile, the same helper as the home row, so both
    show the same labels, values and rounding.
    """
    candles = market.get("candles") if market.get("state") == "ok" else []
    candles = [c for c in candles if isinstance(c, dict)] if isinstance(candles, list) else []
    latest = candles[-1] if candles else None
    price = dry_run_decimal(latest.get("close")) if latest else None
    if price is not None and price <= 0:
        price = None

    paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False}
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    state = paper.get("state") if read else None
    pair = dry_run_card_pair(run, paper)
    coin = pair.split("-")[0] if pair else None
    version = run.get("version")
    if pair is None:
        candles, latest, price = [], None, None
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    tile = dry_run_tile(run, entry, now_ms, price if pair is not None else None)

    pill_class, pill_text = DRY_RUN_BOT_PILLS.get(entry.get("bot"), ("other", BOT_STATE_UNKNOWN))
    container_state_now = entry.get("container_state") or {"status": "unknown"}
    if version is None and not started:
        tags = '<span class="pill other dry-state">Not started</span><span class="chip chip-paper">Paper</span>'
    else:
        if isinstance(container_state_now, dict) and container_state_now.get("status") == "missing":
            badge = '<span class="ctr-state wait">No container yet</span>'
        else:
            badge = container_badge({"container_state": container_state_now})
        tags = (
            f'{badge}<span class="pill {pill_class}">{html.escape(pill_text)}</span>'
            '<span class="chip chip-paper">Paper</span>'
        )
    if version and started:
        tags += f'<span class="chip">Run {html.escape(version)}</span>'

    later = f' data-version="{html.escape(version)}"' if version and version != "v1" else ""
    parts = [
        f'<article class="card btc-card dry-card" data-style="dry" data-run="{html.escape(run["slug"])}"{later}>'
    ]
    if not started:
        parts.append(f'<div class="dry-note" role="status">{DRY_RUN_NOT_STARTED}</div>')
    elif not read:
        parts.append(f'<div class="dry-note" role="status">{DRY_RUN_NOT_READ}</div>')
    parts.append(
        '<header class="btc-head"><div class="btc-id">'
        f'<h2>Paper run &middot; {html.escape(run["name"])}</h2>'
        f'<div class="tags">{tags}</div>'
        f'<div class="btc-venue"><b>{html.escape(DRY_RUN_VENUE)}</b>'
        f'<span class="pair">{html.escape(pair or DRY_RUN_NO_COIN)}</span></div>'
        "</div>" + dry_run_price_block(latest, price, coin) + "</header>"
    )
    figures = dry_run_figures(tile)
    parts.append(
        '<section class="sc-part dry-figs" aria-label="Paper run figures">'
        f'<div class="sc-top"><h3>Paper run figures &middot; {html.escape(run["name"])}</h3></div>'
        '<dl class="sc-stats sc-own">'
        + "".join(
            f'<div><dt>{label_}</dt><dd>{value}</dd><p class="sc-sub">{html.escape(sub)}</p></div>'
            for label_, value, sub in figures
        )
        + "</dl></section>"
    )

    parts.append('<div class="btc-main dry-main"><aside class="btc-side">')
    parts.append(dry_run_side_tiles(paper, price if pair is not None else None, coin))
    parts.append("</aside></div>")

    read_ms = entry.get("read_ms")
    feed = entry.get("feed") if isinstance(entry.get("feed"), dict) else None
    if not started:
        parts.append(
            '<p class="dry-config">This card picks up the paper run by itself once its state.json appears.</p>'
        )
    parts.append(
        dry_run_open_section(
            run["slug"], paper, state, pair, price if pair is not None else None,
            market if pair is not None else {}, version, read_ms, now_ms, feed=feed,
        )
    )
    parts.append(dry_run_closed_section(paper, pair, read_ms, slug=run["slug"], feed=feed))

    if started and read:
        balance = state.get("balance")
        balance_cell = btc_usd(balance) if balance is not None else "&mdash;"
        if state.get("deadline_ms") is not None:
            ends_cell = html.escape(manila_time(state["deadline_ms"]))
            ends_sub = "Deadline in the dry-run file, Manila time"
        else:
            ends_cell, ends_sub = "&mdash;", "Deadline not in the dry-run file"
        events = paper.get("events")
        if events is None:
            events_cell, events_sub = "&mdash;", "Events file not read"
        else:
            events_cell, events_sub = dry_run_event_summary(events)
            events_cell = html.escape(events_cell)
        parts.append(
            '<section class="btc-status dry-status" aria-label="Paper run">'
            '<div class="st"><h3>Paper balance</h3>'
            f'<p class="st-v">{balance_cell}</p><p class="st-s">Start capital plus closed paper trades</p></div>'
            '<div class="st"><h3>Ends</h3>'
            f'<p class="st-v">{ends_cell}</p><p class="st-s">{html.escape(ends_sub)}</p></div>'
            '<div class="st"><h3>Events</h3>'
            f'<p class="st-v">{events_cell}</p><p class="st-s">{html.escape(events_sub)}</p></div>'
            "</section>"
        )

    if version:
        parts.append('<footer class="foot btc-foot">')
        if run.get("script"):
            parts.append(
                f'<section><h3>Script</h3><code>{html.escape(run["script"])}</code>'
                f'<code>{html.escape(run["settings"])}</code></section>'
            )
        else:
            parts.append(f'<section><h3>Records</h3><code>{html.escape(run["folder"])}</code></section>')
        container_name = entry.get("container") or run["container"]
        parts.append(f'<section class="ctr"><h3>Container</h3><code>{html.escape(container_name)}</code></section>')
        parts.append("</footer>")
    parts.append("</article>")
    return "".join(parts)


# The strategy tabs' Open Trades charts: choosing a timeframe or a range only shows the panel the
# server already drew for it. Nothing is read from the browser's storage, so an open chart is
# always on the timeframe and range the page names as its default; a chart goes back to them
# whenever its row is opened or closed. Earlier versions saved 30d, 90d or 1y under
# dryRunChartRange and nothing reads it now, so the script clears it.
OT_CHART_SCRIPT = """<script>
(function () {
  try { localStorage.removeItem("dryRunChartRange"); } catch (e) {}
  function show(chart, frame, range) {
    var name = "";
    chart.setAttribute("data-frame", frame);
    chart.setAttribute("data-range", range);
    chart.querySelectorAll(".ot-frames button").forEach(function (button) {
      var on = button.getAttribute("data-frame") === frame;
      button.setAttribute("aria-pressed", String(on));
      if (on) { name = button.textContent; }
    });
    chart.querySelectorAll(".ot-ranges button").forEach(function (button) {
      button.setAttribute("aria-pressed", String(button.getAttribute("data-range") === range));
    });
    chart.querySelectorAll(".ot-title").forEach(function (title) {
      title.hidden = title.getAttribute("data-frame") !== frame;
    });
    chart.querySelectorAll(".btc-range-panel").forEach(function (panel) {
      var own = panel.getAttribute("data-range");
      panel.hidden = panel.getAttribute("data-frame") !== frame || (own !== null && own !== range);
    });
    chart.setAttribute("aria-label", chart.getAttribute("data-pair") + " " + name + " chart");
    var row = chart.closest(".ot-chart-row");
    var toggle = row ? document.querySelector('.ot-toggle[data-target="' + row.id + '"]') : null;
    if (toggle) { toggle.setAttribute("title", name + " chart"); }
  }
  function reset(chart) {
    show(chart, chart.getAttribute("data-default-frame"), chart.getAttribute("data-default-range"));
  }
  document.addEventListener("click", function (event) {
    var target = event.target && event.target.closest
      ? event.target.closest(".ot-toggle, .ot-frames button, .ot-ranges button") : null;
    if (!target) return;
    if (target.classList.contains("ot-toggle")) {
      var row = document.getElementById(target.getAttribute("data-target") || "");
      var shut = row ? row.querySelector(".ot-chart") : null;
      if (shut) { reset(shut); }
      return;
    }
    var chart = target.closest(".ot-chart");
    if (!chart) return;
    var frame = chart.getAttribute("data-frame");
    var range = chart.getAttribute("data-range");
    if (target.hasAttribute("data-frame")) { frame = target.getAttribute("data-frame"); }
    else { range = target.getAttribute("data-range"); }
    show(chart, frame, range);
  });
})();
</script>"""

# The Scanner cards' own chart scripts: the range switcher for every accordion chart, and the
# toggle that opens one row's chart and closes it again. Both work on server-rendered markup.
SCANNER_RANGE_SCRIPT = BTC_RANGE_SCRIPT.replace('"btcChartRange"', '"scannerChartRange"').replace(
    '".btc-card"', '".sc-card"'
)
OT_TOGGLE_SCRIPT = """<script>
(function () {
  document.addEventListener("click", function (event) {
    var button = event.target && event.target.closest ? event.target.closest(".ot-toggle") : null;
    if (!button) return;
    var row = document.getElementById(button.getAttribute("data-target") || "");
    if (!row) return;
    var opening = row.hasAttribute("hidden");
    if (opening) row.removeAttribute("hidden"); else row.setAttribute("hidden", "");
    button.setAttribute("aria-expanded", String(opening));
  });
})();
</script>"""
SCANNER_CHART_SCRIPTS = SCANNER_RANGE_SCRIPT + "\n" + OT_TOGGLE_SCRIPT

DRY_RUN_CSS = """
.card[data-style="dry"] { --acc: var(--mm); min-height: 0; min-width: 0; gap: 16px; padding: 18px 20px 16px; }
.chip-paper {
  background: color-mix(in srgb, var(--mm) 16%, var(--card));
  border-color: color-mix(in srgb, var(--mm) 55%, var(--line));
}
.dry-note { padding: 8px 12px; border-radius: 10px; background: var(--bg); border: 1px dashed var(--line); color: var(--soft); font-size: 13.5px; font-weight: 600; }
.btc-chart .entry-l { stroke-width: 1.3; stroke-dasharray: 6 4; }
.btc-chart .entry-l.up { stroke: var(--ok); }
.btc-chart .entry-l.dn { stroke: var(--bad); }
.chart-legend .k-entry { height: 0; border-top: 2px dashed var(--ok); }
.chart-legend .k-entry.dn { border-top-color: var(--bad); }
.t-unreal { margin: 8px 0 0; font-size: 13px; color: var(--soft); }
.t-unreal b { font: 650 16px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; margin-left: 4px; color: var(--ink); }
.t-unreal b.pos { color: var(--ok); }
.t-unreal b.neg { color: var(--bad); }
.dry-pos { display: grid; gap: 5px; margin: 2px 0 0; }
.dry-pos div { display: grid; grid-template-columns: 64px 1fr; gap: 8px; align-items: baseline; }
.dry-pos dt { font-size: 12.5px; color: var(--muted); }
.dry-pos dd { margin: 0; font: 600 13px/1.35 ui-monospace, "Cascadia Mono", Consolas, monospace; font-variant-numeric: tabular-nums; color: var(--ink); overflow-wrap: anywhere; }
.dry-status { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.dry-config { font-size: 13px; color: var(--muted); }
.dry-main { grid-template-columns: minmax(0, 1fr); }
.dry-main .btc-side { grid-template-columns: repeat(3, minmax(0, 1fr)); }
.btc-status .st-v b { font-weight: 650; }
.btc-status .st-v b.pos, .btc-tx td.pos { color: var(--ok); }
.btc-status .st-v b.neg, .btc-tx td.neg { color: var(--bad); }
.btc-tx .tx-pct { margin-left: 4px; font-size: 11.5px; color: var(--muted); }
.btc-tx td.tx-why { white-space: normal; color: var(--soft); }
@media (max-width: 900px) {
  .dry-main .btc-side { grid-template-columns: 1fr 1fr; }
  .btc-side .tile-pos { grid-column: 1 / -1; }
  .dry-status { grid-template-columns: 1fr; }
}
@media (max-width: 520px) {
  .btc-tx .tx-size { display: none; }
  .dry-card .btc-tx th, .dry-card .btc-tx td { padding-left: 6px; }
  .dry-card .btc-tx th:first-child, .dry-card .btc-tx td:first-child { padding-left: 0; }
  .btc-tx .tx-pct { display: block; margin-left: 0; }
}
"""


# A pilot's chart marks the fills of this many of its newest closed trades, the same count its
# Closed trades table shows, so a long run does not draw every fill on every range's chart.
PILOT_MARKS_SHOWN = SCANNER_CLOSED_SHOWN


def pilot_chart_marks(paper: dict, pair: str | None) -> list[dict]:
    """A pilot's closed paper trades as chart marks: each trade's entry fill and its exit fill.

    A long (BUY) opens with a paper buy and closes with a paper sell; a short is the other way
    round. A fill with no time or price is left off, and so is a trade on another pair.
    """
    trades = paper.get("trades") if isinstance(paper.get("trades"), dict) else {}
    rows = [row for row in trades.get("rows") or () if not row.get("pair") or row["pair"] == pair]
    marks = []
    for row in rows[-PILOT_MARKS_SHOWN:]:
        if row["side"] not in {"BUY", "SELL"}:
            continue
        long = row["side"] == "BUY"
        fills = (
            (row["entry_ms"], row["entry_price"], long, "opens a long" if long else "opens a short"),
            (row["exit_ms"], row["exit_price"], not long, "closes the long" if long else "closes the short"),
        )
        for moment, level, buy, what in fills:
            if moment is None or level is None:
                continue
            word = "buy" if buy else "sell"
            marks.append({
                "ms": moment,
                "price": level,
                "buy": buy,
                "label": f"Paper {word} at {run_price(level)} · {what} · {manila_time(moment)}",
            })
    return marks


def pilot_chart_panel(
    pair: str | None, market: dict, price: Decimal | None, position: dict | None, marks: list[dict],
) -> str:
    """The pilot page's daily chart of its own pair: the BTC card's panel, with the open paper
    entry drawn as a dashed line and the closed trades' fills as triangles.

    Candles are the snapshot's own cached daily candles, so the panel fetches nothing; each range
    is drawn here and the page script only shows the one chosen.
    """
    title = html.escape(pair or DRY_RUN_NO_COIN)
    label = f"{title} daily chart"
    candles = market.get("candles") if market.get("state") == "ok" else []
    candles = [c for c in candles if isinstance(c, dict)] if isinstance(candles, list) else []
    if not candles or not pair:
        return (
            f'<section class="btc-chart-panel" aria-label="{label}">'
            f'<div class="chart-top"><h3>{title} &middot; Daily</h3></div>'
            '<div class="btc-chart-empty">Chart unavailable right now</div></section>'
        )
    entry = None
    if position and position["entry_price"] is not None:
        entry = {"price": position["entry_price"], "side": position["side"], "ms": position["entry_ms"]}
    buttons, panels = [], []
    for key, range_label, days in BTC_RANGES:
        subset = candles[-days:]
        active = key == "30d"
        buttons.append(
            f'<button type="button" data-range="{key}" aria-pressed="{"true" if active else "false"}">'
            f"{range_label}</button>"
        )
        wide = dry_run_chart_svg(subset, entry, price, False, range_label, pair, "1d", marks)
        narrow = dry_run_chart_svg(subset, entry, price, True, range_label, pair, "1d", marks)
        panels.append(
            f'<div class="btc-range-panel" data-range="{key}"{"" if active else " hidden"}>{wide}{narrow}</div>'
        )
    pivot = candles[-1]
    pivot_day = datetime.fromtimestamp(pivot["ts"] / 1000, tz=timezone.utc)
    readout = (
        f'<p class="readout"><span class="ro-d">{MONTHS[pivot_day.month - 1]} {pivot_day.day}</span>'
        f' O <b>{chart_price(pivot["open"])}</b> H <b>{chart_price(pivot["high"])}</b>'
        f' L <b>{chart_price(pivot["low"])}</b> C <b>{chart_price(pivot["close"])}</b></p>'
    )
    open_key = ""
    if entry:
        tone = " dn" if entry["side"] == "SELL" else ""
        open_key = f'<span><i class="k-entry{tone}"></i>Open paper entry</span>'
    return (
        f'<section class="btc-chart-panel" aria-label="{label}">'
        f'<div class="chart-top"><h3>{title} &middot; Daily</h3>'
        f'<div class="range" role="group" aria-label="Chart range">{"".join(buttons)}</div></div>'
        f"{readout}"
        f'<div class="btc-charts">{"".join(panels)}</div>'
        f'<p class="chart-legend">{open_key}'
        '<span><i class="k-mark">▼▲</i>Paper sells and buys appear here</span></p></section>'
    )


def pilot_status_strip(tile: dict, paper: dict, now_ms: int) -> str:
    """The pilot page's four-stat strip: paper balance, open position, closed trades, and the
    run's events and deadline. The first three are dry_run_figures' own values, so they read the
    same as the Dashboard row and the strategy tabs."""
    figures = {label: (value, sub) for label, value, sub in dry_run_figures(tile)}
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    ends_sub = ""
    if not started:
        events_value, events_sub = "&mdash;", "Not started"
    elif not read:
        events_value, events_sub = "&mdash;", "Dry-run file not read"
    else:
        events = paper.get("events")
        if events is None:
            events_value, events_sub = "&mdash;", "Events file not read"
        else:
            events_value, events_sub = dry_run_event_summary(events)
            events_value = html.escape(events_value)
        deadline_ms = paper["state"].get("deadline_ms")
        if deadline_ms is None:
            ends_sub = "Deadline not in the dry-run file"
        else:
            left = dry_run_time_left(deadline_ms, now_ms)
            ends_sub = f"Ends {manila_time(deadline_ms)}" + (f" · {left}" if left else "")
    stats = [
        ("Paper balance", *figures["Paper balance"]),
        ("Open position", *figures["Open position"]),
        ("Closed trades", *figures["Closed trades"]),
    ]
    cells = "".join(
        f'<div class="st"><h3>{label}</h3><p class="st-v">{value}</p><p class="st-s">{html.escape(sub)}</p></div>'
        for label, value, sub in stats
    )
    ends_line = f'<p class="st-s">{html.escape(ends_sub)}</p>' if ends_sub else ""
    return (
        '<section class="btc-status" aria-label="Paper run">'
        f"{cells}"
        '<div class="st"><h3>Events &middot; deadline</h3>'
        f'<p class="st-v">{events_value}</p><p class="st-s">{html.escape(events_sub)}</p>{ends_line}</div>'
        "</section>"
    )


def pilot_tx_panel(heading: str, label: str, note: str, body: str) -> str:
    """One trades panel in the BTC card's Transactions style: a title with its count, then a
    table or one plain line."""
    note_html = f'<p class="tx-note">{note}</p>' if note else ""
    return (
        f'<section class="btc-tx" aria-label="{label}">'
        f'<div class="tx-top"><h3>{heading}</h3>{note_html}</div>{body}</section>'
    )


def pilot_trade_panels(
    paper: dict, state: dict | None, pair: str | None, price: Decimal | None, read_ms: int | None, now_ms: int,
) -> str:
    """The pilot's open and closed paper trades, each a table in the Transactions style.

    Both come from the pilot's own files and pair alone: one open position at most, and the rows
    of its own trades.jsonl, newest close first. A pilot that has not started, a file that was
    not read and an empty table each say so in a plain line, never a zero.
    """
    dash = "&mdash;"
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    open_label, closed_label = "Paper run open trades", "Paper run closed trades"

    def plain(heading: str, label: str, line: str) -> str:
        return pilot_tx_panel(heading, label, "", f'<p class="tx-empty">{line}</p>')

    if not started or not read:
        line = DRY_RUN_NOT_STARTED if not started else DRY_RUN_NOT_READ
        return plain("Open trades", open_label, line) + plain("Closed trades", closed_label, line)

    def side_cell(side: str) -> str:
        if side not in {"BUY", "SELL"}:
            return f"<td>{dash}</td>"
        word, tone = ("Long", "buy") if side == "BUY" else ("Short", "sell")
        return f'<td><span class="tx-side {tone}">{word}</span></td>'

    def when_cell(moment: int | None) -> str:
        return f'<td class="tx-time">{tx_time(moment) if moment is not None else dash}</td>'

    def number(value: Decimal | None, text) -> str:
        return text(value) if value is not None else dash

    opened = dry_run_open_trades(state, pair, price, read_ms, now_ms)
    if not opened:
        open_panel = plain("Open trades", open_label, "No open trades")
    else:
        lines = []
        for trade in opened:
            if trade["unrealised"] is None:
                unrealised = f'<td class="num">{dash}</td>'
            else:
                unrealised = (
                    f'<td class="num {scanner_tone(trade["unrealised"])}">'
                    f'{btc_usd(trade["unrealised"], signed=True)} '
                    f'<span class="tx-pct">{btc_signed_pct(trade["pct"])}</span></td>'
                )
            stop = number(trade["stop"], scanner_price)
            if trade["stop"] is not None and trade["at_entry"]:
                stop += ' <span class="tx-pct">at entry</span>'
            lines.append(
                "<tr>" + when_cell(trade["opened_ms"]) + side_cell(trade["side"])
                + f'<td class="num tx-size">{number(trade["size"], btc_usd)}</td>'
                f'<td class="num">{number(trade["entry"], scanner_price)}</td>'
                f'<td class="num">{number(trade["price"], scanner_price)}</td>'
                + unrealised + f'<td class="num">{stop}</td></tr>'
            )
        body = (
            '<table><thead><tr><th scope="col">Opened</th><th scope="col">Side</th>'
            '<th scope="col" class="num tx-size">Size</th><th scope="col" class="num">Entry price</th>'
            '<th scope="col" class="num">Price now</th><th scope="col" class="num">Unrealised</th>'
            '<th scope="col" class="num">Stop-loss</th></tr></thead>'
            f'<tbody>{"".join(lines)}</tbody></table>'
            f'<p class="tx-note tx-help">{PAPER_OPEN_NOTE} Prices are in USDT.</p>'
        )
        open_panel = pilot_tx_panel("Open trades", open_label, f"{len(opened)} open &middot; Manila time", body)

    rows = dry_run_closed_rows(paper, pair)
    if rows is None:
        return open_panel + plain("Closed trades", closed_label, "Paper trades unavailable right now")
    if not rows:
        return open_panel + plain("Closed trades", closed_label, "No closed trades yet")
    lines = []
    for row in rows[:SCANNER_CLOSED_SHOWN]:
        if row["net"] is None:
            result = f'<td class="num">{dash}</td>'
        else:
            result = f'<td class="num {scanner_tone(row["net"])}">{btc_usd(row["net"], signed=True)}</td>'
        reason = scanner_close_reason(row["reason"]) if row.get("reason") else ""
        lines.append(
            "<tr>" + when_cell(row["closed_ms"]) + side_cell(row["side"])
            + f'<td class="num">{number(row["entry"], scanner_price)}</td>'
            f'<td class="num">{number(row["exit"], scanner_price)}</td>'
            f'<td class="num tx-size">{number(row["size"], btc_usd)}</td>'
            f'<td class="num tx-fee">{number(row["fees"], btc_usd)}</td>'
            + result
            + f'<td class="num tx-value">{number(row["value"], btc_usd)}</td>'
            f'<td class="tx-why">{html.escape(reason) or dash}</td></tr>'
        )
    note = f"{len(rows)} closed &middot; newest first, Manila time"
    if len(rows) > SCANNER_CLOSED_SHOWN:
        note += f" &middot; latest {SCANNER_CLOSED_SHOWN} shown"
    body = (
        '<table><thead><tr><th scope="col">Closed</th><th scope="col">Side</th>'
        '<th scope="col" class="num">Entry price</th><th scope="col" class="num">Exit price</th>'
        '<th scope="col" class="num tx-size">Size</th><th scope="col" class="num tx-fee">Fee</th>'
        '<th scope="col" class="num">Result</th><th scope="col" class="num">Total value</th>'
        '<th scope="col">Why it closed</th></tr></thead>'
        f'<tbody>{"".join(lines)}</tbody></table>'
        f'<p class="tx-note tx-help">{PAPER_CLOSED_TEXT}</p>'
    )
    return open_panel + pilot_tx_panel("Closed trades", closed_label, note, body)


def pilot_card(run: dict, entry: dict, market: dict, now_ms: int | None = None) -> str:
    """One Strategy Lab pilot's card, in the BTC Spot Directional card's layout and order: the
    header (name, state, Paper chip, venue and pair, price now), the pair's daily chart beside the
    Start capital, P&L and Position tiles, a four-stat strip, then the open and closed paper
    trades as tables in the Transactions style.

    Every figure comes from the pilot's own records and its own pair's candles in the Dry Runs
    snapshot; the tiles and strip read dry_run_tile and dry_run_side_tiles, the same helpers as
    the Dashboard row and the strategy tabs.
    """
    candles = market.get("candles") if market.get("state") == "ok" else []
    candles = [c for c in candles if isinstance(c, dict)] if isinstance(candles, list) else []
    latest = candles[-1] if candles else None
    price = dry_run_decimal(latest.get("close")) if latest else None
    if price is not None and price <= 0:
        price = None
    paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False}
    started = paper.get("started") is not False
    read = started and paper.get("read") is True
    state = paper.get("state") if read else None
    position = dry_run_open_position(state)
    pair = dry_run_card_pair(run, paper)
    coin = pair.split("-")[0] if pair else None
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    tile = dry_run_tile(run, entry, now_ms, price)

    parts = [
        f'<article class="card btc-card dry-card" data-style="dry" data-run="{html.escape(run["slug"])}">'
    ]
    if not started:
        parts.append(f'<div class="dry-note" role="status">{DRY_RUN_NOT_STARTED}</div>')
    elif not read:
        parts.append(f'<div class="dry-note" role="status">{DRY_RUN_NOT_READ}</div>')
    parts.append(
        '<header class="btc-head"><div class="btc-id">'
        f'<h2>{html.escape(run["name"])}</h2>'
        f'<div class="tags"><span class="pill {tile["state_class"]} dry-state">{html.escape(tile["state"])}</span>'
        f'<span class="chip chip-paper">Paper</span>'
        + (f'<span class="chip">Run {html.escape(tile["version"])}</span>' if tile["started"] else "")
        + '</div>'
        f'<div class="btc-venue"><b>{html.escape(DRY_RUN_VENUE)}</b>'
        f'<span class="pair">{html.escape(pair or DRY_RUN_NO_COIN)}</span></div>'
        "</div>" + dry_run_price_block(latest, price, coin) + "</header>"
    )
    parts.append(
        '<div class="btc-main">'
        + pilot_chart_panel(pair, market, price, position, pilot_chart_marks(paper, pair))
        + '<aside class="btc-side">'
        + dry_run_side_tiles(paper, price, coin)
        + "</aside></div>"
    )
    if not started:
        parts.append(
            '<p class="dry-config">This card picks up the paper run by itself once its state.json appears.</p>'
        )
    parts.append(pilot_status_strip(tile, paper, now_ms))
    parts.append(pilot_trade_panels(paper, state, pair, price, entry.get("read_ms"), now_ms))
    parts.append("</article>")
    return "".join(parts)


def strategy_lab_pilot_body(
    slug: str, snapshot: dict, problem: str = "", built_at: float | None = None,
) -> str:
    """One Strategy Lab pilot's page: its own card alone, read from its own run, in the BTC Spot
    Directional page's layout."""
    run = STRATEGY_LAB_BY_SLUG[slug]
    pilots = snapshot.get("pilots") if isinstance(snapshot.get("pilots"), dict) else {}
    entry = pilots.get(slug) if isinstance(pilots.get(slug), dict) else dry_run_unread_pilot_entry(run)
    paper = entry.get("paper") if isinstance(entry.get("paper"), dict) else {"read": False}
    pair = dry_run_card_pair(run, paper)
    market = snapshot.get("market") if isinstance(snapshot.get("market"), dict) else {}
    markets = snapshot.get("markets") if isinstance(snapshot.get("markets"), dict) else {}
    pair_market = market if pair == DRY_RUN_PAIR else markets.get(pair)
    body = [f'<header class="head"><div><h1>{html.escape(run["name"])}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    body.append(
        '<p class="acct">A Strategy Lab paper pilot: one standalone '
        f"run on {html.escape(pair or DRY_RUN_NO_COIN)}, not part of the scanner.</p>"
    )
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    now_ms = int(time.time() * 1000)
    card = pilot_card(run, entry, pair_market if isinstance(pair_market, dict) else {}, now_ms)
    body.append(f'<div class="grid btc-grid">{card}</div>')
    body.append(BTC_RANGE_SCRIPT)
    return "".join(body)


def dry_run_body(
    slug: str, snapshot: dict, problem: str = "", built_at: float | None = None,
) -> str:
    if slug in STRATEGY_LAB_BY_SLUG:
        return strategy_lab_pilot_body(slug, snapshot, problem=problem, built_at=built_at)
    run = DRY_RUN_BY_SLUG[slug]
    strategy = STRATEGY_BY_SLUG[slug]
    runs = snapshot.get("runs") if isinstance(snapshot.get("runs"), dict) else {}
    entry = runs.get(slug) if isinstance(runs.get(slug), dict) else {}
    market = snapshot.get("market") if isinstance(snapshot.get("market"), dict) else {}
    body = [f'<header class="head"><div><h1>{html.escape(run["name"])}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    later = snapshot.get("later") if isinstance(snapshot.get("later"), dict) else {}
    later = [item for item in later.get(slug) or () if isinstance(item, dict)]
    markets = snapshot.get("markets") if isinstance(snapshot.get("markets"), dict) else {}
    now_ms = int(time.time() * 1000)
    cards = []
    if later:
        newest = later[0]
        if newest.get("version"):
            later_run = paper_run(slug, run["name"], newest["version"])
            pair = dry_run_card_pair(
                later_run, newest.get("paper") if isinstance(newest.get("paper"), dict) else {}
            )
            later_market = market if pair == DRY_RUN_PAIR else markets.get(pair) or {}
            cards.append(
                dry_run_card(later_run, newest, later_market if isinstance(later_market, dict) else {}, now_ms)
            )
        else:
            placeholder_run = {**run, "version": None, "pair": None, "script": None, "folder": "", "container": ""}
            cards.append(dry_run_card(placeholder_run, newest, {}, now_ms))
    elif "v1" not in strategy["retired_versions"]:
        cards.append(dry_run_card(run, entry, market, now_ms))
    else:
        placeholder_run = {**run, "version": None, "pair": None, "script": None, "folder": "", "container": ""}
        cards.append(dry_run_card(placeholder_run, dry_run_placeholder_entry(run), {}, now_ms))
    body.append(f'<div class="grid btc-grid">{"".join(cards)}</div>')
    body.append(OT_CHART_SCRIPT)
    return "".join(body)


def dry_run_page(
    slug: str, snapshot: dict, problem: str = "", built_at: float | None = None,
) -> bytes:
    """One paper run's page under the Dry Runs rail icon, with its own named tabs."""
    return document(
        f"{dry_run_page_name(slug)} · Hummingbot",
        "dryruns",
        dry_run_body(slug, snapshot, problem=problem, built_at=built_at),
        tabs=dry_run_tabs(slug),
        extra_css=DRY_RUN_CSS + SCANNER_CSS,
        # A pilot's page has no row charts to open, only the BTC range script its body carries.
        extra_body="" if slug in STRATEGY_LAB_BY_SLUG else OT_TOGGLE_SCRIPT,
    )


def dry_run_page_name(slug: str) -> str:
    """The name on a Dry Runs strategy or Strategy Lab pilot page."""
    run = DRY_RUN_BY_SLUG.get(slug) or STRATEGY_LAB_BY_SLUG[slug]
    return run["name"]


def strategy_lab_page(snapshot: dict, problem: str = "", built_at: float | None = None) -> bytes:
    """The Strategy Lab tab: every paper pilot in one table, each row opening that pilot's page."""
    body = [f'<header class="head"><div><h1>{html.escape(STRATEGY_LAB_NAME)}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    body.append(strategy_lab_section(snapshot, problem, int(time.time() * 1000)))
    return document(
        f"{STRATEGY_LAB_NAME} · Hummingbot",
        "dryruns",
        "".join(body),
        tabs=dry_run_tabs(STRATEGY_LAB_SLUG),
        extra_css=DASHBOARD_ROWS_CSS,
    )


SCANNER_NOT_STARTED = "Scanner not started yet"
SCANNER_STATUS_NOT_READ = "The scanner's status file was not read"
# What each part will show, the one line each part carries before the scanner's files exist.
SCANNER_PART_LINES = {
    "status": (
        "Will show whether the scanner is running, stopped or its data is too old, the time of its "
        "last check, how many coins it watches, its open trades, and how many are long and short."
    ),
    "open": (
        "Will list every open paper trade: its strategy, coin, side, size, entry price, price now, "
        "unrealised result before fees and funding, stop-loss and opening time."
    ),
    "grid": "Will show one row per coin and one column per strategy, each cell one state in words and colour.",
    "progress": (
        f"Will show one bar per switched-on strategy, counting its closed paper trades up to "
        f"{SCANNER_TRADES_TARGET}."
    ),
    "analytics": (
        "Will show closed paper trades by outcome, side, exit reason and pair: trade counts with "
        "averages and medians, worst dip and best gain, time underwater and to recovery, and "
        "movement after exit."
    ),
    "signals": (
        "Will list every signal, newest first: its time, coin, strategy, side, whether a trade "
        "opened or was skipped, and the reason in plain words."
    ),
}
SCANNER_STATE_MEANINGS = {
    "off": "strategy switched off",
    "quiet": "nothing setting up",
    "forming": "a setup is building",
    "long_open": "paper long open",
    "short_open": "paper short open",
    "skipped": "a signal came but no trade opened",
}
SCANNER_SIGNAL_COLUMNS = ("Time", "Coin", "Strategy", "Side", "Result", "Reason")
SCANNER_FILES_HTML = " &middot; ".join(
    f"<code>{name}</code>"
    for name in (
        SCANNER_STATUS_FILE, SCANNER_SIGNALS_FILE, SCANNER_STATE_FILE, SCANNER_TRADES_FILE,
        SCANNER_METRICS_FILE,
    )
)

SCANNER_CSS = """
.card[data-style="scanner"] { --acc: var(--mm); min-height: 0; min-width: 0; gap: 16px; padding: 18px 20px 16px; }
.sc-card h2 { margin: 0; font: 28px/1.1 Georgia, serif; }
.sc-intro { font-size: 13.5px; color: var(--soft); }
.sc-part { padding: 12px 14px; background: var(--bg); border: 1px solid var(--line); border-radius: 12px; min-width: 0; }
.sc-top { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 4px 16px; margin-bottom: 8px; }
.sc-top h3 { margin: 0; }
.sc-line { margin: 0; font-size: 13.5px; color: var(--soft); }
.sc-msg { margin: 10px 0 0; padding: 8px 12px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--bad) 45%, var(--line)); color: var(--ink); font-size: 13px; }
.sc-note { margin: 8px 0 0; font-size: 11.5px; color: var(--muted); }
.pill.bad { color: var(--bad); background: color-mix(in srgb, var(--bad) 16%, var(--card)); }
.sc-stats { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 10px; margin: 0; }
.sc-stats div { padding: 9px 12px 10px; border: 1px solid var(--line); border-radius: 10px; background: var(--card); min-width: 0; }
.sc-stats dt { font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.sc-stats dd { margin: 5px 0 0; font: 650 16px/1.25 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.sc-stats dd.none { color: var(--muted); font-weight: 600; font-size: 14px; }
.sc-grid-wrap { overflow-x: auto; }
.sc-grid { width: 100%; border-collapse: separate; border-spacing: 4px; table-layout: fixed; }
.sc-grid thead th { padding: 2px 2px 4px; text-align: center; vertical-align: bottom; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .05em; text-transform: uppercase; color: var(--muted); }
.sc-grid thead th.sc-coin-h { width: 112px; text-align: left; }
.sc-grid tbody th { padding: 0 4px 0 2px; text-align: left; font: 650 13.5px/1.2 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--ink); overflow-wrap: anywhere; }
.sc-cell { padding: 0; }
.sc-cell span, .sc-chip {
  display: block; padding: 6px 4px; border: 1px solid var(--line); border-radius: 8px; text-align: center;
  font: 600 12.5px/1.25 system-ui, sans-serif; white-space: nowrap; color: var(--soft); background: var(--card);
}
.sc-chip { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; }
[data-state="off"] > span, .sc-chip[data-state="off"] { color: var(--muted); background: transparent; border-style: dashed; }
[data-state="quiet"] > span, .sc-chip[data-state="quiet"] { color: var(--soft); background: var(--card); }
[data-state="forming"] > span, .sc-chip[data-state="forming"] {
  color: var(--wait); background: var(--wait-bg); border-color: color-mix(in srgb, var(--wait) 45%, var(--line));
}
[data-state="long_open"] > span, .sc-chip[data-state="long_open"] {
  color: var(--ok); background: var(--ok-bg); border-color: color-mix(in srgb, var(--ok) 55%, var(--line)); font-weight: 700;
}
[data-state="short_open"] > span, .sc-chip[data-state="short_open"] {
  color: var(--bad); background: color-mix(in srgb, var(--bad) 16%, var(--card));
  border-color: color-mix(in srgb, var(--bad) 55%, var(--line)); font-weight: 700;
}
[data-state="skipped"] > span, .sc-chip[data-state="skipped"] {
  color: var(--mm); background: color-mix(in srgb, var(--mm) 14%, var(--card)); border-color: color-mix(in srgb, var(--mm) 45%, var(--line));
}
[data-state="none"] > span { color: var(--muted); background: transparent; border-color: transparent; }
.sc-short { display: none; }
.sc-legend { display: flex; flex-wrap: wrap; gap: 6px 14px; margin: 10px 0 0; padding: 0; list-style: none; font-size: 12px; color: var(--muted); }
.sc-legend li { display: inline-flex; align-items: center; gap: 6px; }
.sc-progress { display: grid; gap: 10px; margin: 0; padding: 0; list-style: none; }
.sc-progress li { display: grid; grid-template-columns: minmax(0, 220px) minmax(0, 1fr) auto; align-items: center; gap: 12px; font-size: 13.5px; }
.sc-pname { font-weight: 650; color: var(--ink); }
.sc-pcount { font: 600 13px/1.2 ui-monospace, "Cascadia Mono", Consolas, monospace; font-variant-numeric: tabular-nums; color: var(--soft); white-space: nowrap; }
.sc-bar { height: 8px; border-radius: 999px; background: var(--line); overflow: hidden; }
.sc-bar span { display: block; height: 100%; background: var(--acc); }
.sc-signals table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.sc-signals th, .sc-signals td { padding: 8px 0 8px 12px; text-align: left; vertical-align: top; border-top: 1px solid var(--line); color: var(--ink); }
.sc-signals th:first-child, .sc-signals td:first-child { padding-left: 0; }
.sc-signals thead th { border-top: none; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.sg-time { white-space: nowrap; }
.sg-coin { font-family: ui-monospace, "Cascadia Mono", Consolas, monospace; font-weight: 650; }
.sg-side.long { color: var(--ok); font-weight: 650; }
.sg-side.short { color: var(--bad); font-weight: 650; }
.sg-result.opened { font-weight: 700; }
.sg-result.skipped { color: var(--mm); }
.sg-reason { color: var(--soft); overflow-wrap: anywhere; }
.sc-foot { display: flex; flex-wrap: wrap; gap: 12px 48px; padding-top: 12px; border-top: 1px solid var(--line); }
.sc-foot code { font: 600 12.5px/1.4 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--ink); overflow-wrap: anywhere; }
.sc-stats.sc-own { grid-template-columns: repeat(4, minmax(0, 1fr)); }
.sc-stats .pos { color: var(--ok); }
.sc-stats .neg { color: var(--bad); }
.sc-sub { margin: 4px 0 0; font-size: 12px; color: var(--muted); }
.sc-table-wrap { overflow-x: auto; }
.sc-table { width: 100%; border-collapse: collapse; font-size: 13.5px; font-variant-numeric: tabular-nums; }
.sc-table th, .sc-table td { padding: 8px 0 8px 14px; text-align: left; vertical-align: top; border-top: 1px solid var(--line); color: var(--ink); white-space: nowrap; }
.sc-table th:first-child, .sc-table td:first-child { padding-left: 0; }
.sc-table thead th { border-top: none; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); white-space: normal; }
.sc-table .num { text-align: right; }
.sc-table td.pos { color: var(--ok); }
.sc-table td.neg { color: var(--bad); }
.sc-table .sc-why { white-space: normal; color: var(--soft); min-width: 160px; }
.ot-pct { font-size: 12px; opacity: .85; }
.ot-sub { font-size: 11.5px; color: var(--muted); }
.ot-row { position: relative; }
.ot-row:hover td { background: color-mix(in srgb, var(--mm) 8%, transparent); }
.ot-link { color: var(--ink); font-weight: 650; text-decoration: underline; text-decoration-color: color-mix(in srgb, var(--mm) 60%, transparent); text-underline-offset: 3px; }
.ot-link::after { content: ""; position: absolute; inset: 0; }
/* The coin button sits above the strategy link's row-wide overlay, so it stays clickable. */
.ot-toggle {
  display: inline-flex; align-items: center; gap: 3px; padding: 0; border: 0; background: none;
  color: inherit; font: inherit; font-weight: 650; cursor: pointer; text-decoration: underline dotted;
  text-underline-offset: 3px; position: relative; z-index: 1;
}
.ot-toggle::after { content: " \\25BE"; color: var(--muted); }
.ot-toggle[aria-expanded="true"]::after { content: " \\25B8"; }
.ot-toggle:focus-visible { outline: 2px solid var(--mm); outline-offset: 2px; }
.ot-chart-row > td { padding: 10px 0 2px; border-top: none; }
.ot-chart {
  padding: 10px 12px 12px; background: var(--bg);
  border: 1px solid color-mix(in srgb, var(--mm) 45%, var(--line)); border-radius: 10px; min-width: 0;
}
.ot-chart .chart-top h3 { margin: 0; }
.ot-framed .chart-top { flex-wrap: wrap; }
.ot-controls { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 6px 8px; }
.ot-framed .range button[aria-pressed="true"] { font-weight: 700; box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--mm) 60%, var(--line)); }
.ot-framed .range button:focus-visible { outline: 2px solid var(--mm); outline-offset: 1px; }
.ot-chart .btc-charts { margin-top: 8px; }
.sc-stats.sc-money { grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: 10px; }
.sc-stats dd span.pos { color: var(--ok); }
.sc-stats dd span.neg { color: var(--bad); }
.sg-pager {
  display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; margin: 10px 0 0;
  font-size: 12.5px; color: var(--muted);
}
.sg-pager a { font-weight: 650; color: var(--soft); text-decoration: none; }
.sg-pager a:hover { color: var(--ink); }
.sg-pager .sg-cur {
  color: var(--ink); background: color-mix(in srgb, var(--mm) 22%, var(--card));
  padding: 1px 8px; border-radius: 999px;
}
.sg-pager .sg-off { color: var(--idle); }
.sg-pager .sg-pages { margin-left: auto; white-space: nowrap; }
@media (max-width: 900px) {
  .sc-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .sc-stats.sc-own { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .sc-stats.sc-money { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 600px) {
  .card[data-style="scanner"] { padding: 16px 12px 14px; }
  .sc-part { padding: 10px 8px; }
  .sc-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .sc-full { display: none; }
  .sc-short { display: inline; }
  .sc-grid { border-spacing: 2px; }
  .sc-grid thead th { font-size: 9.5px; letter-spacing: 0; padding: 0 1px 4px; }
  .sc-grid thead th.sc-coin-h { width: 64px; }
  .sc-grid tbody th { font-size: 11.5px; padding-right: 2px; }
  .sc-cell span { padding: 5px 1px; font-size: 10.5px; line-height: 1.15; white-space: normal; border-radius: 6px; }
  .sc-progress li { grid-template-columns: minmax(0, 1fr) auto; gap: 4px 10px; }
  .sc-progress .sc-bar { grid-column: 1 / -1; grid-row: 2; }
  .sc-signals thead { display: none; }
  .sc-signals table, .sc-signals tbody { display: block; }
  .sc-signals tr { display: flex; flex-wrap: wrap; gap: 2px 10px; padding: 8px 0; border-top: 1px solid var(--line); }
  .sc-signals td { padding: 0; border: 0; font-size: 13px; }
  .sc-signals td.sg-reason { flex-basis: 100%; }
  .sc-stats.sc-own { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .sc-table-wrap { overflow-x: visible; }
  .sc-table thead { display: none; }
  .sc-table, .sc-table tbody { display: block; }
  .sc-table tr { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px 10px; padding: 10px 0; border-top: 1px solid var(--line); }
  .sc-table tr.ot-chart-row { display: block; padding: 8px 0 0; }
  .sc-table tr.ot-chart-row > td { display: block; padding: 0; }
  .sc-table td { padding: 0; border: 0; white-space: normal; font-size: 13px; }
  .sc-table .num { text-align: left; }
  .sc-table td::before { content: attr(data-label); display: block; margin-bottom: 2px; font: 600 10px/1.2 system-ui, sans-serif; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); }
  .sc-table td.sc-why { grid-column: 1 / -1; min-width: 0; }
}
@media (max-width: 360px) {
  .sc-grid thead th.sc-coin-h { width: 50px; }
  .sc-grid thead th { text-transform: none; }
  .sc-grid tbody th { font-size: 10.5px; }
  .sc-cell span { font-size: 10px; }
}
.an-filters { display: flex; flex-direction: column; gap: 6px; margin-top: 10px; }
.an-filter { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 8px; font-size: 12.5px; color: var(--muted); }
.an-filter > span:first-child { font-weight: 650; color: var(--soft); }
.an-filter a, .an-filter .an-cur {
  padding: 1px 8px; border-radius: 999px; border: 1px solid var(--line); text-decoration: none; white-space: nowrap;
}
.an-filter a { color: var(--soft); background: var(--card); }
.an-filter a:hover { color: var(--ink); }
.an-filter .an-cur {
  color: var(--ink); background: color-mix(in srgb, var(--mm) 22%, var(--card));
  border-color: color-mix(in srgb, var(--mm) 45%, var(--line));
}
.an-open { margin-top: 8px; }
.an-summary { margin-top: 4px; color: var(--soft); }
.an-feed { margin-top: 4px; color: var(--soft); }
.an-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-top: 10px; }
.an-block { padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--bg); min-width: 0; }
.an-block h4 { margin: 0 0 6px; font-size: 13.5px; }
.an-block .sc-note { margin: 0; }
.an-table th, .an-table td { padding: 6px 0 6px 10px; }
.an-table td.an-none { color: var(--muted); white-space: normal; }
.an-pair-block { margin-top: 10px; }
.an-sel td { background: color-mix(in srgb, var(--mm) 10%, transparent); }
@media (max-width: 900px) {
  .an-grid { grid-template-columns: 1fr; }
}
@media (max-width: 600px) {
  .sc-table.an-table tr { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .an-block { padding: 8px; }
}
"""


def scanner_state_pill(status: dict, read_ms: int | None) -> tuple[str, bool, float | None]:
    """The scanner's state as a pill (Stopped, Data too old, Running), whether its last check is
    too old, and that check's age in seconds when the page read the file."""
    checked = status.get("checked_ms")
    interval = status.get("interval_s")
    stale_after = max(SCANNER_STALE_AFTER_S, 3 * interval) if interval else SCANNER_STALE_AFTER_S
    age_s = (read_ms - checked) / 1000 if checked is not None and read_ms is not None else None
    stale = age_s is not None and age_s > stale_after
    if status.get("state") == "stopped":
        pill = '<span class="pill wait">Stopped</span>'
    elif stale:
        pill = '<span class="pill bad">Data too old</span>'
    elif status.get("state") == "running":
        pill = '<span class="pill ok">Running</span>'
    else:
        pill = '<span class="pill other">Not in the status file</span>'
    return pill, stale, age_s


def scanner_financial_stats(version: dict) -> list[tuple[str, str | None]] | None:
    """The Scanner card's money stats from one version's own records: the open trades' total
    unrealised, the switched-on strategies' realised result, their paper balance and the return
    of the start balance. None when the status file was not read or no strategy is on; a value
    the records do not carry shows as an em dash rather than a guess."""
    status = version.get("status") if isinstance(version.get("status"), dict) else {}
    strategies = status.get("strategies") if status.get("file") == "ok" else None
    if strategies is None:
        return None
    enabled = [slug for slug, item in strategies.items() if isinstance(item, dict) and item.get("enabled") is True]
    if not enabled:
        return None
    state = version.get("state") if isinstance(version.get("state"), dict) else {}
    results = state.get("results") if state.get("file") == "ok" else None
    start = version.get("start")
    trades = scanner_open_trades(version)
    unrealised = None if trades is None else sum(
        (trade["unrealised"] for trade in trades if trade["unrealised"] is not None), Decimal(0)
    )
    realised = balance = None
    if results is not None:
        realised = sum(((results.get(slug) or {}).get("net") or Decimal(0) for slug in enabled), Decimal(0))
        # Before its first close a strategy has no results row, so its balance is the config's start.
        if all((results.get(slug) or {}).get("balance") is not None or start is not None for slug in enabled):
            balance = sum(
                ((results.get(slug) or {}).get("balance") if (results.get(slug) or {}).get("balance") is not None else start)
                for slug in enabled
            )
    pct = None
    if realised is not None and start is not None and start > 0:
        pct = realised / (start * len(enabled)) * 100

    def money(value: Decimal | None) -> str | None:
        if value is None:
            return None
        return f'<span class="{scanner_tone(value)}">{btc_usd(value, signed=True)}</span>'

    return [
        ("Total unrealised", money(unrealised)),
        ("Realised P&L", money(realised)),
        ("Paper balance", None if balance is None else btc_usd(balance)),
        ("Return of start balance", None if pct is None else f'<span class="{scanner_tone(pct)}">{signed_pct_text(pct)}</span>'),
    ]


def scanner_status_part(status: dict, read_ms: int | None, version: dict | None = None) -> str:
    """The status line: running, stopped or data too old, last check, coins, open trades, then
    the version's money stats when its records carry them."""
    opening = '<section class="sc-part" aria-label="Status"><div class="sc-top"><h3>Status</h3></div>'
    if status.get("file") == "missing":
        return f'{opening}<p class="sc-line">{SCANNER_PART_LINES["status"]}</p></section>'
    if status.get("file") != "ok":
        return f'{opening}<p class="sc-line">Status file not read</p></section>'
    checked = status.get("checked_ms")
    pill, stale, age_s = scanner_state_pill(status, read_ms)
    coins = status.get("coins")

    def stat(label: str, value: str | None) -> str:
        if value is None:
            return f'<div><dt>{label}</dt><dd class="none">&mdash;</dd></div>'
        return f"<div><dt>{label}</dt><dd>{value}</dd></div>"

    if coins is None:
        watched = open_count = sides = None
    else:
        cells = [state for coin in coins for state in coin["cells"].values()]
        longs, shorts = cells.count("long_open"), cells.count("short_open")
        watched, open_count = str(len(coins)), str(longs + shorts)
        sides = f"{longs} long &middot; {shorts} short"
    parts = [
        opening,
        '<dl class="sc-stats">',
        stat("State", pill),
        stat("Last check", html.escape(manila_time(checked)) if checked is not None else None),
        stat("Coins watched", watched),
        stat("Open trades", open_count),
        stat("Long vs short", sides),
        "</dl>",
    ]
    money = scanner_financial_stats(version) if version is not None and version.get("started") else None
    if money:
        parts.append('<dl class="sc-stats sc-money">')
        parts.extend(stat(label, value) for label, value in money)
        parts.append("</dl>")
    if stale and status.get("state") != "stopped":
        old = format_age(age_s).removesuffix(" ago")
        parts.append(
            f'<p class="sc-msg" role="status">Data too old: the last check was {html.escape(old)} old '
            "when the page read the file, so the states below may have changed.</p>"
        )
    if checked is None:
        parts.append('<p class="sc-note">The status file gives no time of last check.</p>')
    parts.append("</section>")
    return "".join(parts)


def scanner_grid_part(status: dict) -> str:
    """Coins as rows and the five strategies as columns, each cell one state in words and colour."""
    columns = scanner_columns(status)
    heads = "".join(
        f'<th scope="col" title="{html.escape(name)}"><span class="sc-full">{html.escape(name)}</span>'
        f'<span class="sc-short">{html.escape(short)}</span></th>'
        for _slug, name, short in columns
    )
    head = f'<thead><tr><th scope="col" class="sc-coin-h">Coin</th>{heads}</tr></thead>'
    legend = (
        '<ul class="sc-legend" aria-label="Cell states">'
        + "".join(
            f'<li><span class="sc-chip" data-state="{key}">{label}</span>{SCANNER_STATE_MEANINGS[key]}</li>'
            for key, label in SCANNER_CELL_STATES.items()
        )
        + "</ul>"
    )
    opening = '<section class="sc-part" aria-label="Coins and strategies"><div class="sc-top"><h3>Coins and strategies</h3></div>'
    coins = status.get("coins") if status.get("file") == "ok" else None
    if not coins:
        if status.get("file") == "missing":
            line = SCANNER_PART_LINES["grid"]
        elif status.get("file") != "ok":
            line = "Status file not read"
        elif coins is None:
            line = "Coins not in the status file"
        else:
            line = "No coins in the status file"
        table = f'<div class="sc-grid-wrap"><table class="sc-grid">{head}</table></div>'
        return f'{opening}{table}<p class="sc-line">{line}</p>{legend}</section>'
    rows = []
    for coin in coins:
        cells = []
        for slug, _name, _short in columns:
            state = coin["cells"].get(slug)
            if state:
                cells.append(f'<td class="sc-cell" data-state="{state}"><span>{SCANNER_CELL_STATES[state]}</span></td>')
            else:
                why = "Not in the status file" if state is None else "State not known to this page"
                cells.append(f'<td class="sc-cell" data-state="none"><span title="{why}">&mdash;</span></td>')
        rows.append(f'<tr><th scope="row">{html.escape(coin["coin"])}</th>{"".join(cells)}</tr>')
    table = f'<div class="sc-grid-wrap"><table class="sc-grid">{head}<tbody>{"".join(rows)}</tbody></table></div>'
    return f"{opening}{table}{legend}</section>"


def scanner_progress_part(status: dict) -> str:
    """One bar per switched-on strategy, counting its closed paper trades to the target."""
    title = f"Progress to {SCANNER_TRADES_TARGET} closed trades"
    opening = f'<section class="sc-part" aria-label="{title}"><div class="sc-top"><h3>{title}</h3></div>'
    if status.get("file") == "missing":
        return f'{opening}<p class="sc-line">{SCANNER_PART_LINES["progress"]}</p></section>'
    if status.get("file") != "ok":
        return f'{opening}<p class="sc-line">Status file not read</p></section>'
    strategies = status.get("strategies")
    if strategies is None:
        return f'{opening}<p class="sc-line">Strategies not in the status file</p></section>'
    rows = []
    for slug, name, _short in scanner_columns(status):
        item = strategies.get(slug)
        if not item or item["enabled"] is not True:
            continue
        closed = item["closed"]
        safe = html.escape(name)
        if closed is None:
            count, width = "&mdash; closed trades not in the status file", 0
            aria = f'aria-label="{safe}: closed trades not read"'
        else:
            count = f"{closed} of {SCANNER_TRADES_TARGET}"
            width = min(100, closed * 100 // SCANNER_TRADES_TARGET)
            aria = (
                f'aria-label="{safe}: {closed} of {SCANNER_TRADES_TARGET} closed trades" '
                f'aria-valuenow="{min(closed, SCANNER_TRADES_TARGET)}"'
            )
        rows.append(
            f'<li><span class="sc-pname">{safe}</span>'
            f'<span class="sc-bar" role="progressbar" aria-valuemin="0" aria-valuemax="{SCANNER_TRADES_TARGET}" {aria}>'
            f'<span style="width: {width}%"></span></span>'
            f'<span class="sc-pcount">{count}</span></li>'
        )
    if not rows:
        return f'{opening}<p class="sc-line">No strategy is switched on yet</p></section>'
    return f'{opening}<ul class="sc-progress">{"".join(rows)}</ul></section>'


def scanner_signals_part(
    signals: dict,
    started: bool,
    size: int = SCANNER_SIGNAL_PAGE_DEFAULT,
    page: int = 1,
    base: str = SCANNER_PATH,
    filter_params: list[tuple[str, str]] | None = None,
) -> str:
    """The latest signals, newest first, paged by the server: 10 rows by default, 50 and 100 on
    ask, with Prev and Next links that carry the chosen page size through the query string."""
    head = "<thead><tr>" + "".join(f'<th scope="col">{name}</th>' for name in SCANNER_SIGNAL_COLUMNS) + "</tr></thead>"
    opening = '<section class="sc-part sc-signals" aria-label="Latest signals"><div class="sc-top"><h3>Latest signals</h3>'
    rows = signals.get("rows") if signals.get("file") == "ok" else None
    if not rows:
        if signals.get("file") not in {"ok", "missing"}:
            line = "The signals file was not read"
        elif not started:
            line = SCANNER_PART_LINES["signals"]
        else:
            line = "No signals yet"
        table = f"<table>{head}</table>" if not started else ""
        note = ""
        if signals.get("unread"):
            note = f'<p class="sc-note">{signals["unread"]} unreadable lines left out.</p>'
        return f'{opening}</div>{table}<p class="sc-line">{line}</p>{note}</section>'
    total = len(rows)
    size = size if size in SCANNER_SIGNAL_PAGE_SIZES else SCANNER_SIGNAL_PAGE_DEFAULT
    pages = max(1, -(-total // size))
    page = min(max(1, page), pages)
    count = f"{total} signal{'' if total == 1 else 's'} &middot; newest first, Manila time"
    body = []
    dash = "&mdash;"
    for row in rows[(page - 1) * size: page * size]:
        strategy = SCANNER_STRATEGY_NAMES.get(row["strategy"]) or row["strategy"]
        side = SCANNER_SIDES.get(row["side"])
        action = SCANNER_ACTIONS.get(row["action"])
        body.append(
            "<tr>"
            f'<td class="sg-time">{html.escape(manila_time(row["ms"])) if row["ms"] is not None else dash}</td>'
            f'<td class="sg-coin">{html.escape(row["coin"]) or dash}</td>'
            f'<td class="sg-strategy">{html.escape(strategy) or dash}</td>'
            f'<td class="sg-side {row["side"]}">{side or dash}</td>'
            f'<td class="sg-result {row["action"]}">{action or dash}</td>'
            f'<td class="sg-reason">{html.escape(row["reason"]) or dash}</td>'
            "</tr>"
        )
    extras = [(key, value) for key, value in (filter_params or []) if value]

    def pager_link(page_size: int, page_number: int, label: str, cls: str) -> str:
        params = [("signals", str(page_size)), ("page", str(page_number))] + extras
        href = html.escape(f"{base}?{urlencode(params)}", quote=True)
        return f'<a class="{cls}" href="{href}">{label}</a>'

    sizes = []
    for option in SCANNER_SIGNAL_PAGE_SIZES:
        if option == size:
            sizes.append(f'<span class="sg-size sg-cur" aria-current="true">{option}</span>')
        else:
            sizes.append(pager_link(option, 1, str(option), "sg-size"))
    prev = (
        '<span class="sg-prev sg-off">&lsaquo; Prev</span>' if page <= 1
        else pager_link(size, page - 1, "&lsaquo; Prev", "sg-prev")
    )
    nxt = (
        '<span class="sg-next sg-off">Next &rsaquo;</span>' if page >= pages
        else pager_link(size, page + 1, "Next &rsaquo;", "sg-next")
    )
    pager = (
        '<div class="sg-pager" aria-label="Signal pages"><span>Rows per page</span>'
        + "".join(sizes)
        + f'<span class="sg-pages">Page {page} of {pages}</span>'
        + prev + nxt + "</div>"
    )
    note = ""
    if signals.get("unread"):
        note = f'<p class="sc-note">{signals["unread"]} unreadable lines left out.</p>'
    return (
        f'{opening}<p class="sc-note">{count}</p></div>'
        f'<table>{head}<tbody>{"".join(body)}</tbody></table>{pager}{note}</section>'
    )


SCANNER_UNREALISED_NOTE = (
    "Unrealised is before fees and funding: the price move since entry, at the scanner's last "
    "quote on the side a close would fill (the bid for a long, the ask for a short)."
)


def scanner_price(value: Decimal) -> str:
    """A coin's price in USDT to five significant figures, never under two places:
    1,612.13, 62.33, 0.07321, 0.0039583."""
    value = Decimal(str(value))
    if value == 0:
        return "0.00"
    places = max(2, 4 - math.floor(math.log10(abs(value))))
    text = f"{value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP):,.{places}f}"
    whole, _sep, fraction = text.partition(".")
    return f"{whole}.{fraction.rstrip('0').ljust(2, '0')}"


def scanner_open_trade(position: dict) -> dict:
    """One open paper trade with its size, price now and unrealised result in USDT and percent.

    The scanner's paper class closes a long at the bid and a short at the ask, so price now is
    that side of its last quote. The result leaves out fees and funding.
    """
    entry, qty, side = position.get("entry"), position.get("qty"), position.get("side")
    size = entry * qty if entry is not None and qty is not None else None
    price = position.get("bid") if side == "BUY" else position.get("ask") if side == "SELL" else None
    unrealised = pct = None
    if price is not None and size:
        unrealised = (price - entry) * qty * (1 if side == "BUY" else -1)
        pct = unrealised / size * 100
    return {**position, "size": size, "price": price, "unrealised": unrealised, "pct": pct}


def scanner_strategy_name(slug: str) -> str:
    return SCANNER_STRATEGY_NAMES.get(slug) or slug


def scanner_side_cell(side: str, label: str) -> str:
    word = {"BUY": "long", "SELL": "short"}.get(side)
    if not word:
        return f'<td data-label="{label}">&mdash;</td>'
    return f'<td class="sg-side {word}" data-label="{label}">{SCANNER_SIDES[word]}</td>'


def scanner_tone(value: Decimal) -> str:
    return "zero" if abs(value) < Decimal("0.005") else ("pos" if value > 0 else "neg")


def scanner_trade_chart(trade: dict, market: dict | None, dom_id: str, columns: int) -> str:
    """The accordion row under one open trade: that coin's daily chart, hidden until the row opens.

    Candles come from the snapshot's ten-minute cache, fetched in the same snapshot build as the
    runs' own pairs, so opening a row draws no new data. The trade's entry draws its price line,
    side and day marker; its price now draws the tag on the right.
    """
    pair = f"{trade['coin']}-USDT" if trade.get("coin") else None
    safe_pair = html.escape(pair or "Coin")
    title = f"{safe_pair} &middot; Daily"
    market = market if isinstance(market, dict) else {}
    candles = market.get("candles") if market.get("state") == "ok" else []
    candles = [c for c in candles if isinstance(c, dict)] if isinstance(candles, list) else []
    marker = None
    if trade.get("entry") is not None:
        marker = {"price": trade["entry"], "side": trade["side"] or "BUY", "ms": trade.get("opened_ms")}
    opening = (
        f'<tr class="ot-chart-row" id="{dom_id}" hidden><td colspan="{columns}">'
        f'<div class="ot-chart" aria-label="{safe_pair} daily chart">'
    )
    if not candles:
        return (
            f"{opening}<div class=\"chart-top\"><h3>{title}</h3></div>"
            '<div class="btc-chart-empty">Chart unavailable right now</div></div></td></tr>'
        )
    buttons, panels = [], []
    for key, label, days in BTC_RANGES:
        subset = candles[-days:]
        active = key == "30d"
        buttons.append(
            f'<button type="button" data-range="{key}" aria-pressed="{"true" if active else "false"}">{label}</button>'
        )
        panels.append(
            f'<div class="btc-range-panel" data-range="{key}"{"" if active else " hidden"}>'
            f"{dry_run_chart_svg(subset, marker, trade.get('price'), False, label, pair)}"
            f"{dry_run_chart_svg(subset, marker, trade.get('price'), True, label, pair)}</div>"
        )
    return (
        f'{opening}<div class="chart-top"><h3>{title}</h3>'
        f'<div class="range" role="group" aria-label="Chart range">{"".join(buttons)}</div></div>'
        f'<div class="btc-charts">{"".join(panels)}</div></div></td></tr>'
    )


def dry_run_trade_chart(trade: dict, market: dict | None, dom_id: str, columns: int) -> str:
    """The accordion row under one open trade on a strategy tab: that coin's chart in 1H, 4H or
    Daily candles over a 1D, 3D, 7D or 30D range, hidden until the row opens.

    Every timeframe and range is drawn here from the snapshot's cached candles, so choosing one
    in the browser only shows a panel and fetches nothing. It always opens on the default
    timeframe and range; the page script puts it back there each time the row is opened or closed.
    """
    pair = f"{trade['coin']}-USDT" if trade.get("coin") else None
    safe_pair = html.escape(pair or "Coin")
    market = market if isinstance(market, dict) else {}
    frames = market.get("frames") if isinstance(market.get("frames"), dict) else {}
    sources = {"1d": market, **frames}
    candles_by_frame = {}
    for key, _label, _length in DRY_RUN_FRAMES:
        source = sources.get(key)
        found = source.get("candles") if isinstance(source, dict) and source.get("state") == "ok" else []
        candles_by_frame[key] = [c for c in found if isinstance(c, dict)] if isinstance(found, list) else []
    marker = None
    if trade.get("entry") is not None:
        marker = {"price": trade["entry"], "side": trade["side"] or "BUY", "ms": trade.get("opened_ms")}
    names = {key: label for key, label, _length in DRY_RUN_FRAMES}
    shown = names[DRY_RUN_FRAME_DEFAULT]
    opening = (
        f'<tr class="ot-chart-row" id="{dom_id}" hidden><td colspan="{columns}">'
        f'<div class="ot-chart ot-framed" role="group" data-pair="{safe_pair}" data-frame="{DRY_RUN_FRAME_DEFAULT}" '
        f'data-range="{DRY_RUN_RANGE_DEFAULT}" data-default-frame="{DRY_RUN_FRAME_DEFAULT}" '
        f'data-default-range="{DRY_RUN_RANGE_DEFAULT}" aria-label="{safe_pair} {shown} chart">'
    )
    if not any(candles_by_frame.values()):
        return (
            f'{opening}<div class="chart-top"><h3 class="ot-title" data-frame="{DRY_RUN_FRAME_DEFAULT}">'
            f'{safe_pair} &middot; {shown}</h3></div>'
            '<div class="btc-chart-empty">Chart unavailable right now</div></div></td></tr>'
        )
    titles, frame_buttons, range_buttons, panels = [], [], [], []
    for key, label, _length in DRY_RUN_FRAMES:
        on_frame = key == DRY_RUN_FRAME_DEFAULT
        titles.append(
            f'<h3 class="ot-title" data-frame="{key}"{"" if on_frame else " hidden"}>'
            f"{safe_pair} &middot; {label}</h3>"
        )
        frame_buttons.append(
            f'<button type="button" data-frame="{key}" aria-pressed="{"true" if on_frame else "false"}">{label}</button>'
        )
        candles = candles_by_frame[key]
        if not candles:
            panels.append(
                f'<div class="btc-range-panel" data-frame="{key}"{"" if on_frame else " hidden"}>'
                '<div class="btc-chart-empty">Chart unavailable right now</div></div>'
            )
            continue
        for range_key, range_label, days in DRY_RUN_RANGES:
            active = on_frame and range_key == DRY_RUN_RANGE_DEFAULT
            subset = dry_run_range_candles(candles, days)
            panels.append(
                f'<div class="btc-range-panel" data-frame="{key}" data-range="{range_key}"{"" if active else " hidden"}>'
                f"{dry_run_chart_svg(subset, marker, trade.get('price'), False, range_label, pair, key)}"
                f"{dry_run_chart_svg(subset, marker, trade.get('price'), True, range_label, pair, key)}</div>"
            )
    for range_key, range_label, _days in DRY_RUN_RANGES:
        active = range_key == DRY_RUN_RANGE_DEFAULT
        range_buttons.append(
            f'<button type="button" data-range="{range_key}" aria-pressed="{"true" if active else "false"}">'
            f"{range_label}</button>"
        )
    return (
        f'{opening}<div class="chart-top">{"".join(titles)}<div class="ot-controls">'
        f'<div class="range ot-frames" role="group" aria-label="Chart timeframe">{"".join(frame_buttons)}</div>'
        f'<div class="range ot-ranges" role="group" aria-label="Chart range">{"".join(range_buttons)}</div></div></div>'
        f'<div class="btc-charts">{"".join(panels)}</div></div></td></tr>'
    )


def scanner_feed_note(version: dict | None) -> str:
    """One short note under a trade table naming the feed source and snapshot read time."""
    read_ms = version.get("read_ms") if isinstance(version, dict) else None
    when = html.escape(manila_time(read_ms)) if read_ms is not None else "&mdash;"
    return (
        f'<p class="sc-note">Market direction, trend alignment and holding fields come from '
        f'<code>{SCANNER_METRICS_FILE}</code>; snapshot read {when}. Missing fields show a dash.</p>'
    )


def scanner_whole_minutes(value: Decimal | None) -> str:
    if value is None:
        return "&mdash;"
    return f"{int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP)):,} min"


def scanner_text_cell(value: str | None, label: str, title: str = "") -> str:
    if not value:
        return f'<td data-label="{html.escape(label, quote=True)}" title="Not recorded yet">&mdash;</td>'
    attrs = f' title="{html.escape(title, quote=True)}"' if title else ""
    return f'<td data-label="{html.escape(label, quote=True)}"{attrs}>{html.escape(value)}</td>'


def scanner_feed_tooltip(trade: dict) -> str:
    """The alignment cell's tooltip: every recorded trend and provenance field, dash for null."""
    dash = "\u2014"
    rule = trade.get("trend_rule") or dash
    price = scanner_price(trade["trend_price"]) if trade.get("trend_price") is not None else dash
    sma = scanner_price(trade["trend_sma50"]) if trade.get("trend_sma50") is not None else dash
    distance = btc_signed_pct(trade.get("trend_sma_distance"))
    change = btc_signed_pct(trade.get("trend_change_24h"))
    source = trade.get("quote_source") or dash
    sample = manila_time(trade["last_sample_ms"]) if trade.get("last_sample_ms") is not None else dash
    already = trade.get("already_open")
    already_text = ("Yes" if already else "No") if isinstance(already, bool) else dash
    return (
        f"Trend rule: {rule} \u00b7 Trend price: {price} \u00b7 SMA50: {sma} \u00b7 "
        f"SMA50 distance: {distance} \u00b7 24h change: {change} \u00b7 Quote source: {source} \u00b7 "
        f"Last sample: {sample} \u00b7 Already open at start: {already_text}"
    )


def scanner_alignment_cell(trade: dict, label: str = "Trend alignment") -> str:
    """The alignment cell, with the full feed tooltip when a feed row matched this trade."""
    alignment = trade.get("alignment")
    if trade.get("feed_matched"):
        tooltip = scanner_feed_tooltip(trade)
        if not alignment:
            tooltip = f"Not recorded yet \u00b7 {tooltip}"
        title = html.escape(tooltip, quote=True)
        value = html.escape(alignment) if alignment else "&mdash;"
        return f'<td data-label="{html.escape(label, quote=True)}" title="{title}">{value}</td>'
    return scanner_text_cell(alignment, label)


FRAMED_CHART_NOTE = (
    "Click a coin to open its chart, first in 1H candles, then 4H or Daily. "
    "1H and 4H times are Manila time; Daily candles are UTC days."
)


def scanner_open_table(
    trades: list[dict], version: str | None, with_strategy: bool, markets: dict | None = None,
    read_ms: int | None = None, pair_filter: str = "",
    *, unrealised_note: str = SCANNER_UNREALISED_NOTE, feed_html: str | None = None,
    dom_prefix: str = "otc", framed: bool = False,
) -> str:
    """Open paper trades, newest first: coin, side, market direction, trend alignment, size in
    USDT, entry, price now, unrealised result, stop-loss, opening time and running holding
    minutes, with each one's strategy on the Scanner tab. Each row's coin opens an accordion with
    that coin's chart from the snapshot's candles: daily on the Scanner tab, and with 1H, 4H and
    Daily timeframes on a strategy tab, which passes framed."""
    dash = "&mdash;"
    heads = (["Strategy"] if with_strategy else []) + [
        "Coin", "Side", "Market direction", "Trend alignment", "Size", "Entry price", "Price now",
        "Unrealised", "Stop-loss", "Opened", "Holding (running)",
    ]
    numeric = {"Size", "Entry price", "Price now", "Unrealised", "Stop-loss", "Holding (running)"}
    num = ' class="num"'
    head = "".join(f'<th scope="col"{num if name in numeric else ""}>{name}</th>' for name in heads)
    rows = []
    safe_version = html.escape(version or "x")
    for index, trade in enumerate(trades):
        dom_id = f"{dom_prefix}-{safe_version}-{index}"
        cells = []
        if with_strategy:
            name = html.escape(scanner_strategy_name(trade["strategy"]))
            if trade["strategy"] in DRY_RUN_BY_SLUG:
                name = f'<a class="ot-link" href="/dry-runs/{trade["strategy"]}">{name}</a>'
            cells.append(f'<td class="ot-strategy" data-label="Strategy">{name}</td>')
        cells.append(
            f'<td class="sg-coin" data-label="Coin">'
            f'<button type="button" class="ot-toggle" data-target="{dom_id}" aria-expanded="false" '
            f'aria-controls="{dom_id}" title="{DRY_RUN_FRAME_BY_KEY[DRY_RUN_FRAME_DEFAULT][0] if framed else "Daily"} chart">'
            f'{html.escape(trade["coin"])}</button></td>'
        )
        cells.append(scanner_side_cell(trade["side"], "Side"))
        cells.append(scanner_text_cell(trade.get("direction"), "Market direction"))
        cells.append(scanner_alignment_cell(trade))
        size = btc_usd(trade["size"]) if trade["size"] is not None else dash
        cells.append(f'<td class="num" data-label="Size">{size}</td>')
        entry = scanner_price(trade["entry"]) if trade["entry"] is not None else dash
        cells.append(f'<td class="num" data-label="Entry price">{entry}</td>')
        price = scanner_price(trade["price"]) if trade["price"] is not None else dash
        cells.append(f'<td class="num" data-label="Price now">{price}</td>')
        if trade["unrealised"] is None:
            cells.append(f'<td class="num" data-label="Unrealised">{dash}</td>')
        else:
            tone = scanner_tone(trade["unrealised"])
            cells.append(
                f'<td class="num {tone}" data-label="Unrealised">{btc_usd(trade["unrealised"], signed=True)}'
                f' <span class="ot-pct">{btc_signed_pct(trade["pct"])}</span></td>'
            )
        if trade["stop"] is None:
            stop = dash
        else:
            stop = scanner_price(trade["stop"])
            if trade["at_entry"]:
                stop += ' <span class="ot-sub">at entry</span>'
        cells.append(f'<td class="num" data-label="Stop-loss">{stop}</td>')
        opened = html.escape(manila_time(trade["opened_ms"])) if trade["opened_ms"] is not None else dash
        cells.append(f'<td class="ot-time" data-label="Opened">{opened}</td>')
        holding = scanner_whole_minutes(trade.get("holding_minutes"))
        if trade.get("holding_minutes") is None:
            cells.append(f'<td class="num" data-label="Holding (running)" title="Not recorded yet">{dash}</td>')
        else:
            cells.append(f'<td class="num" data-label="Holding (running)">{holding}</td>')
        row_class = ' class="ot-row"' if with_strategy and trade["strategy"] in DRY_RUN_BY_SLUG else ""
        rows.append(f"<tr{row_class}>{''.join(cells)}</tr>")
        pair = f"{trade['coin']}-USDT" if trade.get("coin") else None
        chart = dry_run_trade_chart if framed else scanner_trade_chart
        rows.append(chart(trade, (markets or {}).get(pair), dom_id, len(heads)))
    quoted = [trade["quote_ms"] for trade in trades if trade.get("quote_ms") is not None]
    when = f" Prices are from its check at {html.escape(manila_time(max(quoted)))}." if quoted else ""
    feed_note = feed_html if feed_html is not None else scanner_feed_note({"read_ms": read_ms})
    return (
        f'<div class="sc-table-wrap"><table class="sc-table sc-open"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
        f'<p class="sc-note">{unrealised_note}{when} Prices are in USDT. '
        f'{FRAMED_CHART_NOTE if framed else "Click a coin to open its daily chart."}</p>{feed_note}'
    )


def scanner_closed_rows(version: dict, strategy: str | None = None) -> list[dict] | None:
    """Closed paper trades with feed matches and holding minutes; None when trades.jsonl failed."""
    trades_file = version.get("trades") if isinstance(version.get("trades"), dict) else {"file": "failed"}
    if trades_file.get("file") != "ok":
        return None
    index = scanner_feed_index(scanner_feed_rows(version))
    rows = []
    for row in trades_file.get("rows") or ():
        if strategy is not None and row["strategy"] != strategy:
            continue
        pair = row.get("pair") or dry_run_pair_text(row.get("coin")) or ""
        matched = scanner_feed_match(
            row.get("trade_id") or "", row["strategy"], pair, row["side"],
            row["opened_ms"], row["closed_ms"], True, index,
        )
        fields = scanner_metrics_fields(matched)
        rows.append({**row, "pair": pair, **fields})
    return rows


def scanner_open_trades(version: dict, strategy: str | None = None) -> list[dict] | None:
    """The version's open paper trades, newest first, of one strategy or all, with feed matches
    and running holding minutes; None when its state file was not read."""
    state = version.get("state") if isinstance(version.get("state"), dict) else {}
    if state.get("file") != "ok":
        return None
    index = scanner_feed_index(scanner_feed_rows(version))
    trades = []
    for position in state.get("positions") or ():
        if strategy is not None and position["strategy"] != strategy:
            continue
        trade = scanner_open_trade(position)
        pair = dry_run_pair_text(trade["coin"]) or ""
        matched = scanner_feed_match(
            position.get("trade_id") or "", trade["strategy"], pair, trade["side"],
            trade["opened_ms"], None, False, index,
        )
        trades.append({**trade, "pair": pair, **scanner_metrics_fields(matched)})
    order = {slug: index for index, slug in enumerate(SCANNER_STRATEGY_NAMES)}
    trades.sort(key=lambda trade: (order.get(trade["strategy"], len(order)), trade["coin"]))
    trades.sort(key=lambda trade: trade["opened_ms"] or 0, reverse=True)
    return trades


def scanner_open_part(version: dict, markets: dict | None = None, pair_filter: str = "") -> str:
    """The Scanner tab's Open trades: every open paper trade, each linked to its strategy's tab."""
    opening = '<section class="sc-part sc-trades" aria-label="Open trades"><div class="sc-top"><h3>Open trades</h3>'
    state = version.get("state") if isinstance(version.get("state"), dict) else {"file": "missing"}
    trades = scanner_open_trades(version)
    if not version.get("started"):
        return f'{opening}</div><p class="sc-line">{SCANNER_PART_LINES["open"]}</p></section>'
    if trades is None:
        line = "The scanner's state file is not there yet" if state.get("file") == "missing" else (
            "The scanner's state file was not read"
        )
        return f'{opening}</div><p class="sc-line">{line}</p></section>'
    if not trades:
        return f'{opening}</div><p class="sc-line">No open trades</p></section>'
    count = f"{len(trades)} open &middot; newest first, Manila time"
    table = scanner_open_table(
        trades, version.get("version"), True, markets, read_ms=version.get("read_ms"), pair_filter=pair_filter,
    )
    return f'{opening}<p class="sc-note">{count}</p></div>{table}</section>'


def scanner_avg_median(values: list[Decimal]) -> tuple[Decimal | None, Decimal | None]:
    """Mean and usual middle value; the two middle values are averaged for an even count."""
    if not values:
        return None, None
    average = sum(values, Decimal(0)) / Decimal(len(values))
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        median = ordered[middle]
    else:
        median = (ordered[middle - 1] + ordered[middle]) / Decimal(2)
    return average, median


def scanner_minutes_dec(value: Decimal | None) -> str:
    if value is None:
        return "&mdash;"
    rounded = value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{rounded} min"


def scanner_close_reason(reason: str) -> str:
    if reason in SCANNER_CLOSE_REASONS:
        return SCANNER_CLOSE_REASONS[reason]
    if reason:
        return reason.replace("_", " ").capitalize()
    return "Unknown"


def scanner_outcome(row: dict) -> str | None:
    net = row.get("net")
    if net is None:
        return None
    if net > 0:
        return "win"
    if net < 0:
        return "loss"
    return "even"


def scanner_feed_state(version: dict) -> str:
    metrics = version.get("metrics") if isinstance(version.get("metrics"), dict) else {}
    return metrics.get("file") or "missing"


def scanner_valid_filters(
    version: dict, strategy_slug: str | None, strategy_filter: str, pair_filter: str,
) -> tuple[str, str]:
    """The requested strategy and pair when they exist in this version's closed trades, else all."""
    closed = scanner_closed_rows(version, strategy_slug) or []
    if strategy_slug is None:
        strategies = {row["strategy"] for row in closed}
        strategy = strategy_filter if strategy_filter in strategies else ""
        scope = [row for row in closed if not strategy or row["strategy"] == strategy]
    else:
        strategy = ""
        scope = closed
    pairs = {row["pair"] for row in scope if row["pair"]}
    pair = pair_filter if pair_filter in pairs else ""
    return strategy, pair


def scanner_link(base: str, params: list[tuple[str, str]]) -> str:
    pairs = [(key, value) for key, value in params if value not in (None, "")]
    return base + ("?" + urlencode(pairs) if pairs else "")


def scanner_analytics_table(css: str, headers: list[tuple[str, bool]], rows: list[str]) -> str:
    heads = []
    for label, numeric in headers:
        cls = ' class="num"' if numeric else ""
        heads.append(f'<th scope="col"{cls}>{label}</th>')
    head = "".join(heads)
    return (
        f'<div class="sc-table-wrap"><table class="sc-table an-table {css}"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def scanner_feed_provenance_line(rows: list[dict]) -> str:
    """Feed update time, quote source and trades already open at start, dash for anything null."""
    dash = "\u2014"
    updated = [row["updated_ms"] for row in rows if row.get("updated_ms") is not None]
    when = manila_time(max(updated)) if updated else dash
    sources = sorted({row["quote_source"] for row in rows if row.get("quote_source")})
    source_text = ", ".join(sources) if sources else dash
    recorded = [row["already_open"] for row in rows if isinstance(row.get("already_open"), bool)]
    already_text = f"{sum(1 for value in recorded if value)} of {len(recorded)}" if recorded else dash
    return (
        f'<p class="sc-note an-provenance">Feed updated {html.escape(when)} &middot; '
        f'Quote source {html.escape(source_text)} &middot; Already open at start {html.escape(already_text)}</p>'
    )


def scanner_open_line(open_scope: list[dict] | None) -> str:
    if open_scope is None:
        return (
            '<p class="sc-note an-open">Open trades &mdash; &middot; median running &mdash; &middot; '
            'direction recorded &mdash; &middot; alignment recorded &mdash;</p>'
        )
    count = len(open_scope)
    if count == 0:
        return (
            '<p class="sc-note an-open">Open trades 0 &middot; median running &mdash; &middot; '
            'direction recorded 0 of 0 &middot; alignment recorded 0 of 0</p>'
        )
    running = [trade["holding_minutes"] for trade in open_scope if trade.get("holding_minutes") is not None]
    _average, median = scanner_avg_median(running)
    directions = sum(1 for trade in open_scope if trade.get("direction"))
    alignments = sum(1 for trade in open_scope if trade.get("alignment"))
    return (
        f'<p class="sc-note an-open">Open trades {count} &middot; median running {scanner_minutes_dec(median)} '
        f'&middot; direction recorded {directions} of {count} &middot; alignment recorded {alignments} of {count}</p>'
    )


def scanner_analytics_part(
    version: dict,
    strategy_slug: str | None = None,
    strategy_filter: str = "",
    pair_filter: str = "",
) -> str:
    """Read-only Trade analytics for closed paper trades, plus one open-trades line.

    Strategy and pair filters are plain page links; unknown values fall back to all. Every
    average sits beside its trade count and median, and feed-only metrics say Not recorded yet
    when none were recorded, never zero.
    """
    scope = scanner_strategy_name(strategy_slug) if strategy_slug else "All strategies"
    opening = (
        '<section class="sc-part sc-analytics" aria-label="Trade analytics">'
        f'<div class="sc-top"><h3>Trade analytics &middot; {html.escape(scope)}</h3></div>'
    )
    if not version.get("started"):
        return f'{opening}<p class="sc-line">{SCANNER_PART_LINES["analytics"]}</p></section>'
    closed_all = scanner_closed_rows(version, strategy_slug)
    open_all = scanner_open_trades(version, strategy_slug)
    metrics = version.get("metrics") if isinstance(version.get("metrics"), dict) else {"file": "missing"}
    if closed_all is None:
        body = [opening, scanner_open_line(open_all)]
        body.append(
            '<p class="sc-msg" role="status">The scanner&#x27;s trades file was not read, so closed-trade '
            "analytics are not shown.</p></section>"
        )
        return "".join(body)

    seen = {row["strategy"] for row in closed_all}
    known_order = [slug for slug, _name, _short in SCANNER_STRATEGIES if slug in seen]
    available_strategies = known_order + sorted(slug for slug in seen if slug not in SCANNER_STRATEGY_NAMES)
    valid_strategy = strategy_filter if strategy_slug is None and strategy_filter in seen else ""
    strategy_rows = [
        row for row in closed_all
        if strategy_slug is not None or not valid_strategy or row["strategy"] == valid_strategy
    ]
    if valid_strategy and strategy_slug is None:
        opening = (
            '<section class="sc-part sc-analytics" aria-label="Trade analytics">'
            f'<div class="sc-top"><h3>Trade analytics &middot; '
            f'{html.escape(scanner_strategy_name(valid_strategy))}</h3></div>'
        )
    available_pairs = sorted({row["pair"] for row in strategy_rows if row["pair"]})
    valid_pair = pair_filter if pair_filter in available_pairs else ""
    closed_rows = [row for row in strategy_rows if not valid_pair or row["pair"] == valid_pair]
    if open_all is None:
        open_scope = None
    else:
        open_scope = [
            trade for trade in open_all
            if (strategy_slug is not None or not valid_strategy or trade["strategy"] == valid_strategy)
            and (not valid_pair or trade["pair"] == valid_pair)
        ]

    parts = [opening]

    filters = []
    if strategy_slug is None and available_strategies:
        bits = ['<div class="an-filter" role="group" aria-label="Strategy filter"><span>Strategy</span>']
        options = [("", "All strategies")] + [
            (slug, scanner_strategy_name(slug)) for slug in available_strategies
        ]
        for value, label in options:
            href = scanner_link(SCANNER_PATH, [("strategy", value), ("pair", valid_pair)])
            if value == valid_strategy:
                bits.append(f'<span class="an-cur" aria-current="true">{html.escape(label)}</span>')
            else:
                bits.append(f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>')
        bits.append("</div>")
        filters.append("".join(bits))
    if available_pairs:
        base = SCANNER_PATH if strategy_slug is None else f"/dry-runs/{strategy_slug}"
        bits = ['<div class="an-filter" role="group" aria-label="Pair filter"><span>Pair</span>']
        options = [("", "All pairs")] + [(pair, pair) for pair in available_pairs]
        for value, label in options:
            params = []
            if strategy_slug is None:
                params.append(("strategy", valid_strategy))
            params.append(("pair", value))
            href = scanner_link(base, params)
            if value == valid_pair:
                bits.append(f'<span class="an-cur" aria-current="true">{html.escape(label)}</span>')
            else:
                bits.append(f'<a href="{html.escape(href, quote=True)}">{html.escape(label)}</a>')
        bits.append("</div>")
        filters.append("".join(bits))
    if filters:
        parts.append(f'<div class="an-filters">{"".join(filters)}</div>')

    parts.append(scanner_open_line(open_scope))

    wins_rows = [row for row in closed_rows if scanner_outcome(row) == "win"]
    loss_rows = [row for row in closed_rows if scanner_outcome(row) == "loss"]
    even_rows = [row for row in closed_rows if scanner_outcome(row) == "even"]
    unknown_rows = [row for row in closed_rows if scanner_outcome(row) is None]
    parts.append(
        f'<p class="sc-note an-summary">Closed trades {len(closed_rows)} &middot; Winners {len(wins_rows)} '
        f'&middot; Losers {len(loss_rows)} &middot; Break-even {len(even_rows)} '
        f'&middot; Outcome not recorded {len(unknown_rows)}</p>'
    )
    feed_state = metrics.get("file") or "missing"
    if feed_state == "missing":
        parts.append(
            f'<p class="sc-note an-feed">The metrics feed ({SCANNER_METRICS_FILE}) is not there yet, so market '
            "direction, trend alignment and trade-quality metrics show a dash or Not recorded yet.</p>"
        )
    elif feed_state != "ok":
        parts.append(
            f'<p class="sc-note an-feed">The metrics feed ({SCANNER_METRICS_FILE}) was not read, so market '
            "direction, trend alignment and trade-quality metrics show a dash or Not recorded yet.</p>"
        )
    elif metrics.get("unread"):
        parts.append(f'<p class="sc-note an-feed">{metrics["unread"]} unreadable metrics lines left out.</p>')
    parts.append(scanner_feed_provenance_line(closed_rows))

    def cell(label: str, text: str, numeric: bool = False, cls: str = "", colspan: int = 0) -> str:
        classes = [name for name in (("num" if numeric else ""), cls) if name]
        attrs = f' class="{" ".join(classes)}"' if classes else ""
        if colspan:
            attrs += f' colspan="{colspan}"'
        return f'<td{attrs} data-label="{html.escape(label, quote=True)}">{text}</td>'

    # 1. Holding minutes by outcome: winners and losers apart, with trade count beside each value.
    block1_rows = []
    for label, group in (("Winners", wins_rows), ("Losers", loss_rows)):
        values = [row["holding_minutes"] for row in group if row.get("holding_minutes") is not None]
        average, median = scanner_avg_median(values)
        block1_rows.append(
            "<tr>" + cell("Outcome", label) + cell("Trades", str(len(group)), True)
            + cell("Average", scanner_minutes_dec(average), True)
            + cell("Median", scanner_minutes_dec(median), True) + "</tr>"
        )
    block1 = scanner_analytics_table(
        "an-holding", [("Outcome", False), ("Trades", True), ("Average", True), ("Median", True)], block1_rows,
    )

    # 2. Long vs short scorecard.
    block2_rows = []
    for label, side in (("Long", "BUY"), ("Short", "SELL")):
        group = [row for row in closed_rows if row["side"] == side]
        known = [row["net"] for row in group if row.get("net") is not None]
        wins = sum(1 for net in known if net > 0)
        if known:
            pct = (Decimal(wins) / Decimal(len(known)) * Decimal(100)).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            win_rate = f"{pct}% ({wins} of {len(known)})"
        else:
            win_rate = "&mdash;"
        if known:
            average_net = sum(known, Decimal(0)) / Decimal(len(known))
            net_text = btc_usd(average_net, signed=True)
        else:
            net_text = "&mdash;"
        holdings = [row["holding_minutes"] for row in group if row.get("holding_minutes") is not None]
        h_avg, h_med = scanner_avg_median(holdings)
        block2_rows.append(
            "<tr>" + cell("Side", label) + cell("Trades", str(len(group)), True)
            + cell("Win rate", win_rate, True) + cell("Average net result", net_text, True)
            + cell("Average holding", scanner_minutes_dec(h_avg), True)
            + cell("Median holding", scanner_minutes_dec(h_med), True) + "</tr>"
        )
    block2 = scanner_analytics_table(
        "an-score",
        [("Side", False), ("Trades", True), ("Win rate", True), ("Average net result", True),
         ("Average holding", True), ("Median holding", True)],
        block2_rows,
    )

    # 3. Holding time by exit reason.
    reason_groups = {}
    for row in closed_rows:
        label = scanner_close_reason(row.get("reason") or "")
        reason_groups.setdefault(label, []).append(row)
    if not reason_groups:
        block3 = '<p class="sc-note">No closed trades yet.</p>'
    else:
        block3_rows = []
        for label, group in sorted(reason_groups.items(), key=lambda item: (-len(item[1]), item[0])):
            values = [row["holding_minutes"] for row in group if row.get("holding_minutes") is not None]
            average, median = scanner_avg_median(values)
            block3_rows.append(
                "<tr>" + cell("Why it closed", html.escape(label)) + cell("Trades", str(len(group)), True)
                + cell("Average", scanner_minutes_dec(average), True)
                + cell("Median", scanner_minutes_dec(median), True) + "</tr>"
            )
        block3 = scanner_analytics_table(
            "an-reasons", [("Why it closed", False), ("Trades", True), ("Average", True), ("Median", True)],
            block3_rows,
        )

    # 4. MAE and MFE % for winners and losers separately.
    block4_rows = []
    for outcome, group in (("Winners", wins_rows), ("Losers", loss_rows)):
        for field_name, metric_label in (("mae_pct", "MAE %"), ("mfe_pct", "MFE %")):
            values = [row[field_name] for row in group if row.get(field_name) is not None]
            if not values:
                block4_rows.append(
                    "<tr>" + cell("Outcome", outcome) + cell("Metric", metric_label)
                    + cell("Recorded trades", "0", True)
                    + cell("Average / median", "Not recorded yet", cls="an-none", colspan=2) + "</tr>"
                )
            else:
                average, median = scanner_avg_median(values)
                block4_rows.append(
                    "<tr>" + cell("Outcome", outcome) + cell("Metric", metric_label)
                    + cell("Recorded trades", str(len(values)), True)
                    + cell("Average", btc_signed_pct(average), True)
                    + cell("Median", btc_signed_pct(median), True) + "</tr>"
                )
    block4 = scanner_analytics_table(
        "an-mae-mfe",
        [("Outcome", False), ("Metric", False), ("Recorded trades", True), ("Average", True), ("Median", True)],
        block4_rows,
    )

    # 5. Time underwater and time to recovery, winners only.
    block5_rows = []
    for field_name, label in (("underwater_minutes", "Time underwater"), ("recovery_minutes", "Time to recovery")):
        values = [row[field_name] for row in wins_rows if row.get(field_name) is not None]
        if not values:
            block5_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", "0", True)
                + cell("Average / median", "Not recorded yet", cls="an-none", colspan=2) + "</tr>"
            )
        else:
            average, median = scanner_avg_median(values)
            block5_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", str(len(values)), True)
                + cell("Average", scanner_minutes_dec(average), True)
                + cell("Median", scanner_minutes_dec(median), True) + "</tr>"
            )
    block5 = scanner_analytics_table(
        "an-underwater", [("Metric", False), ("Recorded trades", True), ("Average", True), ("Median", True)],
        block5_rows,
    )

    # 6. Post-exit movement at +15 and +60 minutes.
    block6_rows = []
    for field_name, label in (("post_15", "+15 min"), ("post_60", "+60 min")):
        values = [row[field_name] for row in closed_rows if row.get(field_name) is not None]
        if not values:
            block6_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", "0", True)
                + cell("Average / median", "Not recorded yet", cls="an-none", colspan=2) + "</tr>"
            )
        else:
            average, median = scanner_avg_median(values)
            block6_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", str(len(values)), True)
                + cell("Average", btc_signed_pct(average), True)
                + cell("Median", btc_signed_pct(median), True) + "</tr>"
            )
    block6 = scanner_analytics_table(
        "an-post", [("Metric", False), ("Recorded trades", True), ("Average", True), ("Median", True)],
        block6_rows,
    )

    # 7. Trend at entry, percentages only: prices and SMA50 differ by coin and are not averaged.
    block7_rows = []
    for field_name, label in (("trend_sma_distance", "SMA50 distance %"), ("trend_change_24h", "24h change %")):
        values = [row[field_name] for row in closed_rows if row.get(field_name) is not None]
        if not values:
            block7_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", "0", True)
                + cell("Average / median", "Not recorded yet", cls="an-none", colspan=2) + "</tr>"
            )
        else:
            average, median = scanner_avg_median(values)
            block7_rows.append(
                "<tr>" + cell("Metric", label) + cell("Recorded trades", str(len(values)), True)
                + cell("Average", btc_signed_pct(average), True)
                + cell("Median", btc_signed_pct(median), True) + "</tr>"
            )
    block7 = scanner_analytics_table(
        "an-trend-entry", [("Metric", False), ("Recorded trades", True), ("Average", True), ("Median", True)],
        block7_rows,
    )

    blocks = [
        ("Holding minutes by outcome", block1),
        ("Long vs short scorecard", block2),
        ("Holding time by exit reason", block3),
        ("MAE and MFE %", block4),
        ("Underwater and recovery &mdash; winners", block5),
        ("Post-exit movement &mdash; +15 and +60 min", block6),
        ("Trend at entry", block7),
    ]
    parts.append(
        '<div class="an-grid">'
        + "".join(f'<div class="an-block"><h4>{title}</h4>{body}</div>' for title, body in blocks)
        + "</div>"
    )

    # By-pair table: every pair in the strategy scope, with counts, averages and medians.
    pair_groups = {}
    for row in strategy_rows:
        pair_groups.setdefault(row["pair"], []).append(row)
    if not pair_groups:
        pair_block = '<p class="sc-note">No closed trades yet.</p>'
    else:
        pair_rows = []
        for pair in sorted(pair_groups):
            group = pair_groups[pair]
            wins = sum(1 for row in group if scanner_outcome(row) == "win")
            losses = sum(1 for row in group if scanner_outcome(row) == "loss")
            holdings = [row["holding_minutes"] for row in group if row.get("holding_minutes") is not None]
            h_avg, h_med = scanner_avg_median(holdings)
            nets = [row["net"] for row in group if row.get("net") is not None]
            net_text = btc_usd(sum(nets, Decimal(0)) / Decimal(len(nets)), signed=True) if nets else "&mdash;"
            row_cls = ' class="an-sel"' if valid_pair and pair == valid_pair else ""
            pair_rows.append(
                f"<tr{row_cls}>" + cell("Pair", html.escape(pair) or "&mdash;")
                + cell("Trades", str(len(group)), True) + cell("Winners", str(wins), True)
                + cell("Losers", str(losses), True)
                + cell("Average holding", scanner_minutes_dec(h_avg), True)
                + cell("Median holding", scanner_minutes_dec(h_med), True)
                + cell("Average net result", net_text, True) + "</tr>"
            )
        pair_block = scanner_analytics_table(
            "an-pairs",
            [("Pair", False), ("Trades", True), ("Winners", True), ("Losers", True),
             ("Average holding", True), ("Median holding", True), ("Average net result", True)],
            pair_rows,
        )
    parts.append(f'<div class="an-block an-pair-block"><h4>By pair</h4>{pair_block}</div>')
    parts.append("</section>")
    return "".join(parts)


def scanner_card(
    scanner: dict,
    markets: dict | None = None,
    signals_size: int = SCANNER_SIGNAL_PAGE_DEFAULT,
    signals_page: int = 1,
    strategy_filter: str = "",
    pair_filter: str = "",
) -> str:
    """The Scanner tab's one card: status line with its money stats, open trades with row charts,
    coin grid, progress, Trade analytics and the paged latest signals."""
    status = scanner.get("status") if isinstance(scanner.get("status"), dict) else {"file": "unreadable"}
    signals = scanner.get("signals") if isinstance(scanner.get("signals"), dict) else {"file": "failed"}
    started = bool(scanner.get("started")) or status.get("file") != "missing"
    version = scanner.get("version")
    chip = f'<span class="chip">Scanner {html.escape(version)}</span>' if version else ""
    valid_strategy, valid_pair = scanner_valid_filters(scanner, None, strategy_filter, pair_filter) if started else ("", "")
    parts = ['<article class="card sc-card" data-style="scanner">']
    if not started:
        parts.append(f'<div class="dry-note" role="status">{SCANNER_NOT_STARTED}</div>')
    elif status.get("file") != "ok":
        parts.append(f'<div class="dry-note" role="status">{SCANNER_STATUS_NOT_READ}</div>')
    parts.append(
        '<header class="btc-head"><div class="btc-id">'
        "<h2>Scanner paper book</h2>"
        f'<div class="tags"><span class="chip chip-paper">Paper</span>{chip}</div>'
        f'<div class="btc-venue"><b>{html.escape(DRY_RUN_VENUE)}</b></div>'
        "</div></header>"
    )
    if not started:
        parts.append(
            '<p class="sc-intro">A paper-only program that will watch Binance perps coins and check the '
            "rules of all five strategies. Until its files exist this page shows no coins, signals or "
            f"numbers, and it picks the scanner up by itself once its {SCANNER_STATUS_FILE} appears.</p>"
        )
    parts.append(scanner_status_part(status, scanner.get("read_ms"), scanner))
    parts.append(scanner_open_part(scanner, markets, valid_pair))
    parts.append(scanner_grid_part(status))
    parts.append(scanner_progress_part(status))
    parts.append(scanner_analytics_part(scanner, None, valid_strategy, valid_pair))
    parts.append(
        scanner_signals_part(
            signals, started, signals_size, signals_page,
            filter_params=[("strategy", valid_strategy), ("pair", valid_pair)],
        )
    )
    parts.append(
        '<footer class="sc-foot">'
        f"<div><h3>Files</h3>{SCANNER_FILES_HTML}</div>"
        f'<div><h3>Folder in the practice box</h3><code>{html.escape(scanner.get("folder") or SCANNER_ROOT)}/</code></div>'
        "</footer></article>"
    )
    return "".join(parts)


def scanner_closed_table(
    rows: list[dict], read_ms: int | None = None, *, note_html: str | None = None,
    feed_html: str | None = None,
) -> str:
    """Closed paper trades, newest close first, with their holding minutes, fees, the paper
    balance after each close, and their result after fees and funding."""
    dash = "&mdash;"
    heads = (
        "Closed", "Holding (minutes)", "Coin", "Side", "Market direction", "Trend alignment",
        "Size", "Entry price", "Exit price", "Fee", "Total value", "Result", "Why it closed",
    )
    numeric = {"Holding (minutes)", "Size", "Entry price", "Exit price", "Fee", "Total value", "Result"}
    num = ' class="num"'
    head = "".join(f'<th scope="col"{num if name in numeric else ""}>{name}</th>' for name in heads)
    lines = []
    for row in rows[:SCANNER_CLOSED_SHOWN]:
        closed = html.escape(manila_time(row["closed_ms"])) if row["closed_ms"] is not None else dash
        if row.get("holding_minutes") is None:
            holding = f'<td class="num" data-label="Holding (minutes)" title="Not recorded yet">{dash}</td>'
        else:
            holding = f'<td class="num" data-label="Holding (minutes)">{scanner_whole_minutes(row["holding_minutes"])}</td>'
        if row["net"] is None:
            result = f'<td class="num" data-label="Result">{dash}</td>'
        else:
            result = f'<td class="num {scanner_tone(row["net"])}" data-label="Result">{btc_usd(row["net"], signed=True)}</td>'
        raw_reason = row.get("reason") or ""
        reason = scanner_close_reason(raw_reason) if raw_reason else ""
        lines.append(
            "<tr>"
            f'<td class="ot-time" data-label="Closed">{closed}</td>'
            + holding
            + f'<td class="sg-coin" data-label="Coin">{html.escape(row["coin"]) or dash}</td>'
            + scanner_side_cell(row["side"], "Side")
            + scanner_text_cell(row.get("direction"), "Market direction")
            + scanner_alignment_cell(row)
            + f'<td class="num" data-label="Size">{btc_usd(row["size"]) if row["size"] is not None else dash}</td>'
            f'<td class="num" data-label="Entry price">{scanner_price(row["entry"]) if row["entry"] is not None else dash}</td>'
            f'<td class="num" data-label="Exit price">{scanner_price(row["exit"]) if row["exit"] is not None else dash}</td>'
            f'<td class="num" data-label="Fee">{btc_usd(row["fees"]) if row["fees"] is not None else dash}</td>'
            f'<td class="num" data-label="Total value">{btc_usd(row["value"]) if row["value"] is not None else dash}</td>'
            + result
            + f'<td class="sc-why" data-label="Why it closed">{html.escape(reason) or dash}</td>'
            "</tr>"
        )
    feed_note = feed_html if feed_html is not None else scanner_feed_note({"read_ms": read_ms})
    note = note_html if note_html is not None else (
        '<p class="sc-note">Fee is the trade\'s whole fees, entry and exit together. Total value is the '
        "paper balance after the close. Result is after fees and funding, as the scanner books each "
        f"trade when it closes. Prices are in USDT.</p>"
    )
    return (
        f'<div class="sc-table-wrap"><table class="sc-table sc-closed"><thead><tr>{head}</tr></thead>'
        f'<tbody>{"".join(lines)}</tbody></table></div>'
        + note + feed_note
    )


def scanner_versions(snapshot: dict) -> list[dict]:
    """The scanner versions a snapshot read, newest first. With none, one stand-in says whether
    the folder is not there yet (not started) or could not be read."""
    scanner = snapshot.get("scanner") if isinstance(snapshot.get("scanner"), dict) else {}
    versions = [version for version in scanner.get("versions") or () if isinstance(version, dict)]
    if versions:
        return versions
    stand_in = {"version": None, "folder": SCANNER_ROOT, "read_ms": scanner.get("read_ms"), "start": None}
    if scanner.get("folders") == "failed":
        files = {"file": "unreadable"}
        return [{**stand_in, "started": True, "status": files, "state": files, "signals": {"file": "failed"},
                 "trades": {"file": "failed"}, "metrics": {"file": "failed"}}]
    files = {"file": "missing"}
    return [{**stand_in, "started": False, "status": files, "state": files, "signals": files, "trades": files,
             "metrics": files}]


def scanner_body(
    snapshot: dict,
    problem: str = "",
    built_at: float | None = None,
    signals_size: int = SCANNER_SIGNAL_PAGE_DEFAULT,
    signals_page: int = 1,
    strategy_filter: str = "",
    pair_filter: str = "",
) -> str:
    body = [f'<header class="head"><div><h1>{SCANNER_NAME}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    markets = snapshot.get("markets") if isinstance(snapshot.get("markets"), dict) else {}
    cards = "".join(
        scanner_card(version, markets, signals_size, signals_page, strategy_filter, pair_filter)
        for version in scanner_versions(snapshot)
    )
    body.append(f'<div class="grid btc-grid">{cards}</div>')
    return "".join(body)


def scanner_page(
    snapshot: dict,
    problem: str = "",
    built_at: float | None = None,
    signals_size: int = SCANNER_SIGNAL_PAGE_DEFAULT,
    signals_page: int = 1,
    strategy_filter: str = "",
    pair_filter: str = "",
) -> bytes:
    """The Scanner tab, first under the Dry Runs rail icon; it only displays the scanner's files."""
    return document(
        f"{SCANNER_NAME} · Hummingbot",
        "dryruns",
        scanner_body(
            snapshot, problem=problem, built_at=built_at, signals_size=signals_size,
            signals_page=signals_page, strategy_filter=strategy_filter, pair_filter=pair_filter,
        ),
        tabs=dry_run_tabs(SCANNER_SLUG),
        extra_css=DRY_RUN_CSS + SCANNER_CSS,
        extra_body=SCANNER_CHART_SCRIPTS,
    )


def account_valuation(row: dict) -> dict:
    """Valuation already attached by build_accounts, or stables-only when fixtures omit prices."""
    existing = row.get("valuation")
    if isinstance(existing, dict) and "total" in existing:
        return existing
    return value_account_assets(row.get("assets") or [], {})


def valuation_price_source_text(valuation: dict) -> str:
    """Plain words naming the price source used for each non-stable holding."""
    items = list(valuation.get("slices") or []) + list(valuation.get("dust") or [])
    non_stable = [
        item for item in items
        if normalize_asset(item.get("symbol") or "") not in PAR_QUOTES
    ]
    if not non_stable:
        return "Prices: stablecoins at $1" if items else ""
    market = sorted(
        {str(item.get("symbol") or "") for item in non_stable
         if item.get("source") == PRICE_SOURCE_MARKET}, key=str.upper
    )
    fill = sorted(
        {str(item.get("symbol") or "") for item in non_stable
         if item.get("source") == PRICE_SOURCE_FILL}, key=str.upper
    )
    unknown = sorted(
        {str(item.get("symbol") or "") for item in non_stable
         if item.get("source") not in {PRICE_SOURCE_MARKET, PRICE_SOURCE_FILL}}, key=str.upper
    )
    parts = []
    if market:
        parts.append(
            f"market quote for {', '.join(market)}" if fill or unknown else "market quotes"
        )
    if fill:
        parts.append(f"last fill fallback for {', '.join(fill)}")
    if unknown:
        parts.append(f"source not recorded for {', '.join(unknown)}")
    return "Prices: " + "; ".join(parts)


def account_freshness_text(row: dict, valuation: dict) -> str:
    """The real exchange or chain read age and the price source used by one card."""
    if row.get("balance_source") == "chain":
        when = f"Read from the chain &middot; {html.escape(chain_age(row.get('fetched_unix')))}"
    elif row.get("fetched_at") is not None:
        when = (
            "Reported by the exchanges &middot; "
            + html.escape(cache_caption(row.get("fetched_at")))
        )
    else:
        when = "Reported by the exchanges &middot; fetch time not recorded"
    source = valuation_price_source_text(valuation)
    return when + (f" &middot; {html.escape(source)}" if source else "")


def account_card(row: dict) -> str:
    venue = html.escape(row.get("venue") or "Venue")
    account = html.escape(row.get("account") or "")
    running_in = [
        name for name in (row.get("running_in") or [])
        if isinstance(name, str) and name.strip()
    ]
    parts = [
        f'<article class="acct-card" data-account="{account}">',
        '<div class="top"><div class="acct-head">',
        f'<h2>{venue}</h2>',
    ]
    # Bot section only: a live strategy venue gets a green dot and its container name
    # at the top right (for example hb2 on Bitget and Bybit while Spot XEMM runs).
    if running_in and account_purpose(row) == "bot":
        parts.append('<div class="tags" aria-label="Running in container">')
        for name in running_in:
            parts.append(f'<span class="pill ok">{html.escape(name.strip())}</span>')
        parts.append("</div>")
    parts.append("</div>")
    row_label = row.get("label")
    if row_label:
        parts.append(chips_markup(row.get("account") or "", row_label))
        parts.append(identity_markup(row_label, sub_name_line=True))
    elif account:
        parts.append(f'<p class="acct-id"><code>{account}</code></p>')
    parts.append("</div>")
    if row.get("unavailable"):
        parts.append('<p class="bal-unavailable">Balances unavailable right now</p>')
    elif not row.get("assets"):
        if row.get("balance_source") == "chain":
            parts.append(
                f'<p class="bal-asof">No non-zero balances reported &middot; {chain_age(row.get("fetched_unix"))}</p>'
            )
        elif row.get("fetched_at") is not None:
            parts.append(
                '<p class="bal-asof">No non-zero balances reported &middot; '
                f'{html.escape(cache_caption(row.get("fetched_at")))}</p>'
            )
        else:
            parts.append('<p class="bal-asof">No non-zero balances reported</p>')
    else:
        valuation = account_valuation(row)
        total = valuation.get("total") or Decimal(0)
        slices = valuation.get("slices") or []
        parts.append(
            f'<p class="acct-total">{html.escape(money(total))}'
            "<span>USDT equivalent</span></p>"
        )
        parts.append(
            f'<p class="bal-asof acct-fresh">{account_freshness_text(row, valuation)}</p>'
        )
        parts.append('<section class="balances" aria-label="Account balances">')
        if slices:
            parts.append('<div class="pie-wrap">')
            parts.append(pie_svg(slices))
            parts.append(pie_legend(slices))
            parts.append("</div>")
        elif valuation.get("priced_count"):
            parts.append(
                '<p class="pie-empty">Priced balances are under $1 each, so the chart is empty.</p>'
            )
        else:
            parts.append(
                '<p class="pie-empty">No balances with a known USDT price to chart.</p>'
            )
        parts.append("</section>")
    parts.append("</article>")
    return "".join(parts)


def accounts_body(accounts: list[dict], problem: str, built_at: float | None = None) -> str:
    body = [
        '<header class="head"><div><h1>Accounts</h1>',
        "<p>Read only. Connected Hummingbot venue accounts and the balances each exchange reports.</p>",
    ]
    age = snapshot_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    body.append("</div>")
    if accounts:
        body.append(
            f'<dl class="stats"><div class="s-ok"><dt>Connected</dt><dd>{len(accounts)}</dd></div></dl>'
        )
    body.append("</header>")
    if accounts:
        grand = sum(
            (
                account_valuation(row).get("total") or Decimal(0)
                for row in accounts
                if not row.get("unavailable")
            ),
            Decimal(0),
        )
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    if not accounts and not problem:
        body.append("<p>No connected accounts were reported right now.</p>")
    if accounts:
        # Bot keys split by market (connector `_perpetual` → perps); Vault stays its own group.
        spot_rows = [
            row for row in accounts
            if account_purpose(row) == "bot" and account_market(row.get("account") or "") == "spot"
        ]
        perps_rows = [
            row for row in accounts
            if account_purpose(row) == "bot" and account_market(row.get("account") or "") == "perps"
        ]
        vault_rows = [row for row in accounts if account_purpose(row) == "vault"]
        groups = []
        for purpose, title, rows in (
            ("spot", "Spot", spot_rows),
            ("perps", "Perps", perps_rows),
            ("vault", "Vault", vault_rows),
        ):
            if not rows:
                continue
            groups.append(
                f'<section class="acct-group" data-purpose="{purpose}" aria-label="{title} accounts">'
                f'<h2 class="acct-group-title">{title}</h2>'
                '<div class="acct-cards">'
                + "".join(account_card(row) for row in rows)
                + "</div></section>"
            )
        body.append(
            '<div class="acct-grid">'
            '<section class="total-balance" aria-label="Total balance">'
            '<p class="tb-label">Total Balance</p>'
            f'<p class="tb-value">{html.escape(money(grand))}</p>'
            '<p class="tb-note">USDT equivalent across connected accounts.</p>'
            "</section>"
            + "".join(groups)
            + "</div>"
        )
    return "".join(body)


def accounts_page(accounts: list[dict], problem: str, built_at: float | None = None) -> bytes:
    return document("Accounts · Hummingbot", "accounts", accounts_body(accounts, problem, built_at=built_at))


# --- Notes and Tasks storage (HUD-87) ---
#
# One SQLite file beside server.py holds notes, tags, note_tags and tasks. The
# tables mirror cg-dashboard's personal.db columns, with categories hummingbot
# and duma instead of personal and work. Foreign keys stay off in sqlite by
# default, so deletes clear note_tags rows in code. Due dates are Philippine
# days as typed, never converted. A daily copy named by Manila date is kept,
# newest 14 only.

NOTES_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS note_tags (
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (note_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_note_tags_tag ON note_tags (tag_id);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    due_date TEXT,
    done INTEGER NOT NULL DEFAULT 0 CHECK (done IN (0, 1)),
    done_at TEXT,
    wip INTEGER NOT NULL DEFAULT 0 CHECK (wip IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_category_done ON tasks (category, done);
"""

NOTES_BACKUP_RE = re.compile(r"^notes-\d{4}-\d{2}-\d{2}\.db$")
_NOTES_LOCK = threading.Lock()
_NOTES_DB_READY: set[str] = set()

MAX_NOTE_TITLE = 200
MAX_NOTE_BODY = 100_000
MAX_TAGS_PER_NOTE = 10
NOTE_TAG_RE = re.compile(r"^[\w-]{1,32}$", re.UNICODE)
TASK_CATEGORIES = ("hummingbot", "duma")
TASK_CATEGORY_LABELS = {"hummingbot": "Hummingbot", "duma": "Duma"}
MAX_TASK_TITLE = 200


def notes_db_file() -> Path:
    return Path(NOTES_DB_PATH)


def notes_backup_dir(path: Path | None = None) -> Path:
    return Path(path if path is not None else NOTES_DB_PATH).parent / "backups"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def manila_today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(MANILA).strftime("%Y-%m-%d")


def notes_db_connect(path: Path | None = None) -> sqlite3.Connection:
    """Open notes.db, creating its folder, tables and owner-only mode on first use."""
    db_file = Path(path) if path is not None else notes_db_file()
    db_file.parent.mkdir(parents=True, exist_ok=True)
    fresh = not db_file.exists()
    if fresh:
        try:
            fd = os.open(str(db_file), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            fresh = False
    conn = sqlite3.connect(str(db_file), timeout=15)
    conn.row_factory = sqlite3.Row
    key = str(db_file)
    if fresh or key not in _NOTES_DB_READY:
        conn.executescript(NOTES_SCHEMA)
        conn.commit()
        _NOTES_DB_READY.add(key)
    try:
        os.chmod(str(db_file), 0o600)
    except OSError:
        pass
    return conn


def notes_backup_daily(now: datetime | None = None, path: Path | None = None) -> Path | None:
    """Copy notes.db to backups/notes-<Manila date>.db once a day, keeping 14.

    Uses sqlite's online backup so a write in progress cannot tear the copy, and
    writes under a temporary name then renames. Returns None when there is no
    database yet or today's copy already exists.
    """
    db_file = Path(path) if path is not None else notes_db_file()
    folder = notes_backup_dir(db_file)
    target = folder / ("notes-%s.db" % manila_today(now))
    if not db_file.exists() or target.exists():
        return None
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / (target.name + ".part")
    partial.unlink(missing_ok=True)
    src = sqlite3.connect(str(db_file), timeout=15)
    try:
        dst = sqlite3.connect(str(partial))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    os.replace(partial, target)
    try:
        os.chmod(str(target), 0o600)
    except OSError:
        pass
    copies = sorted(p for p in folder.iterdir() if NOTES_BACKUP_RE.match(p.name))
    for old in copies[:-NOTES_BACKUP_KEEP]:
        old.unlink()
    return target


def start_notes_backup_thread(interval_s: float = 3600.0) -> threading.Thread:
    """Hourly check rather than a 24-hour sleep, so a restart still makes today's copy."""
    def loop() -> None:
        wait = threading.Event().wait
        while True:
            try:
                made = notes_backup_daily()
                if made:
                    logger.info("Backed up notes.db to %s", made)
            except Exception:
                logger.exception("notes.db backup failed")
            wait(interval_s)

    thread = threading.Thread(target=loop, name="notes-backup", daemon=True)
    thread.start()
    return thread


def _normalize_tag(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    name = raw.strip().lstrip("#").lower()
    name = re.sub(r"\s+", "-", name)
    return name or None


def _parse_tag_names(value: object) -> tuple[list[str] | None, str | None]:
    if not isinstance(value, list):
        return None, "tags must be a list of text"
    if len(value) > MAX_TAGS_PER_NOTE:
        return None, "a note can have up to %d tags" % MAX_TAGS_PER_NOTE
    names: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            return None, "tags must be a list of text"
        name = _normalize_tag(item)
        if name is None or not NOTE_TAG_RE.match(name):
            return None, "a tag is one word of up to 32 letters, numbers, - or _"
        if name not in seen:
            seen.add(name)
            names.append(name)
    names.sort()
    return names, None


def _parse_single_tag_name(body: object) -> tuple[str | None, str | None]:
    if not isinstance(body, dict) or "name" not in body:
        return None, "send a JSON object with name"
    if not isinstance(body["name"], str):
        return None, "name must be text"
    name = _normalize_tag(body["name"])
    if name is None or not NOTE_TAG_RE.match(name):
        return None, "a tag is one word of up to 32 letters, numbers, - or _"
    return name, None


def _note_tags(conn: sqlite3.Connection, note_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT t.name FROM note_tags nt JOIN tags t ON t.id = nt.tag_id "
        "WHERE nt.note_id = ? ORDER BY t.name",
        (note_id,),
    ).fetchall()
    return [r["name"] for r in rows]


def _note_row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "body": row["body"],
        "pinned": bool(row["pinned"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "tags": _note_tags(conn, row["id"]),
    }


def _list_tag_rows(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT t.id, t.name, COUNT(nt.note_id) AS count "
        "FROM tags t LEFT JOIN note_tags nt ON nt.tag_id = t.id "
        "GROUP BY t.id ORDER BY t.name"
    ).fetchall()
    return [{"id": r["id"], "name": r["name"], "count": int(r["count"])} for r in rows]


def _ensure_tag_ids(conn: sqlite3.Connection, names: list[str]) -> list[int]:
    ids: list[int] = []
    now = utc_now()
    for name in names:
        row = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
        if row is None:
            cur = conn.execute(
                "INSERT INTO tags (name, created_at) VALUES (?, ?)", (name, now)
            )
            ids.append(cur.lastrowid)
        else:
            ids.append(row["id"])
    return ids


def _set_note_tags(conn: sqlite3.Connection, note_id: int, names: list[str]) -> None:
    conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
    if not names:
        return
    ids = _ensure_tag_ids(conn, names)
    conn.executemany(
        "INSERT OR IGNORE INTO note_tags (note_id, tag_id) VALUES (?, ?)",
        [(note_id, tag_id) for tag_id in ids],
    )


def _clean_note(body: object, require_content: bool) -> tuple[dict | None, str | None]:
    if not isinstance(body, dict):
        return None, "send a JSON object"
    out: dict = {}
    for key, limit in (("title", MAX_NOTE_TITLE), ("body", MAX_NOTE_BODY)):
        if key in body:
            if not isinstance(body[key], str):
                return None, "%s must be text" % key
            if len(body[key]) > limit:
                return None, "%s is too long" % key
            out[key] = body[key]
    if "pinned" in body:
        if not isinstance(body["pinned"], bool):
            return None, "pinned must be true or false"
        out["pinned"] = 1 if body["pinned"] else 0
    if "tags" in body:
        names, err = _parse_tag_names(body["tags"])
        if err:
            return None, err
        out["tags"] = names
    if require_content and not (
        out.get("title", "").strip() or out.get("body", "").strip()
    ):
        return None, "a note needs a title or text"
    return out, None


def _notes_listing() -> tuple[list[dict], list[dict]]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            rows = conn.execute(
                "SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC, id DESC"
            ).fetchall()
            return [_note_row(conn, row) for row in rows], _list_tag_rows(conn)
        finally:
            conn.close()


def list_notes() -> list[dict]:
    notes, _tags = _notes_listing()
    return notes


def list_tags() -> list[dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            return _list_tag_rows(conn)
        finally:
            conn.close()


def create_note(body: object) -> tuple[int, dict]:
    data, err = _clean_note(body, True)
    if err:
        return 400, {"error": err}
    now = utc_now()
    tags = data.get("tags", [])
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            cur = conn.execute(
                "INSERT INTO notes (title, body, pinned, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (data.get("title", ""), data.get("body", ""), data.get("pinned", 0), now, now),
            )
            note_id = cur.lastrowid
            _set_note_tags(conn, note_id, tags)
            conn.commit()
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            return 201, _note_row(conn, row)
        finally:
            conn.close()


def update_note(note_id: int, body: object) -> tuple[int, dict]:
    data, err = _clean_note(body, False)
    if err:
        return 400, {"error": err}
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            current = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            if current is None:
                return 404, {"error": "note not found"}
            merged = {
                "title": current["title"],
                "body": current["body"],
                "pinned": current["pinned"],
            }
            if "title" in data:
                merged["title"] = data["title"]
            if "body" in data:
                merged["body"] = data["body"]
            if "pinned" in data:
                merged["pinned"] = data["pinned"]
            if not (merged["title"].strip() or merged["body"].strip()):
                return 400, {"error": "a note needs a title or text"}
            old_tags = _note_tags(conn, note_id)
            new_tags = data["tags"] if "tags" in data else old_tags
            content_changed = (
                merged["title"] != current["title"]
                or merged["body"] != current["body"]
                or new_tags != old_tags
            )
            updated_at = utc_now() if content_changed else current["updated_at"]
            conn.execute(
                "UPDATE notes SET title = ?, body = ?, pinned = ?, updated_at = ? WHERE id = ?",
                (merged["title"], merged["body"], merged["pinned"], updated_at, note_id),
            )
            if "tags" in data:
                _set_note_tags(conn, note_id, new_tags)
            conn.commit()
            row = conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
            return 200, _note_row(conn, row)
        finally:
            conn.close()


def delete_note(note_id: int) -> tuple[int, dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            conn.execute("DELETE FROM note_tags WHERE note_id = ?", (note_id,))
            cur = conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
            conn.commit()
        finally:
            conn.close()
    return (200, {"deleted": note_id}) if cur.rowcount else (404, {"error": "note not found"})


def create_tag(body: object) -> tuple[int, dict]:
    name, err = _parse_single_tag_name(body)
    if err:
        return 400, {"error": err}
    now = utc_now()
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            existing = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
            if existing is not None:
                return 409, {"error": "tag already exists"}
            cur = conn.execute(
                "INSERT INTO tags (name, created_at) VALUES (?, ?)", (name, now)
            )
            conn.commit()
            return 201, {"tag": {"id": cur.lastrowid, "name": name, "count": 0}}
        finally:
            conn.close()


def rename_tag(tag_id: int, body: object) -> tuple[int, dict]:
    name, err = _parse_single_tag_name(body)
    if err:
        return 400, {"error": err}
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            row = conn.execute("SELECT id, name FROM tags WHERE id = ?", (tag_id,)).fetchone()
            if row is None:
                return 404, {"error": "tag not found"}
            if row["name"] == name:
                count = conn.execute(
                    "SELECT COUNT(*) AS c FROM note_tags WHERE tag_id = ?", (tag_id,)
                ).fetchone()["c"]
                return 200, {"tag": {"id": tag_id, "name": name, "count": int(count)}, "merged": False}
            other = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
            if other is None:
                conn.execute("UPDATE tags SET name = ? WHERE id = ?", (name, tag_id))
                conn.commit()
                count = conn.execute(
                    "SELECT COUNT(*) AS c FROM note_tags WHERE tag_id = ?", (tag_id,)
                ).fetchone()["c"]
                return 200, {"tag": {"id": tag_id, "name": name, "count": int(count)}, "merged": False}
            target_id = other["id"]
            conn.execute(
                "INSERT OR IGNORE INTO note_tags (note_id, tag_id) "
                "SELECT note_id, ? FROM note_tags WHERE tag_id = ?",
                (target_id, tag_id),
            )
            conn.execute("DELETE FROM note_tags WHERE tag_id = ?", (tag_id,))
            conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            conn.commit()
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM note_tags WHERE tag_id = ?", (target_id,)
            ).fetchone()["c"]
            return 200, {
                "tag": {"id": target_id, "name": name, "count": int(count)},
                "merged": True,
            }
        finally:
            conn.close()


def delete_tag(tag_id: int) -> tuple[int, dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            row = conn.execute("SELECT id FROM tags WHERE id = ?", (tag_id,)).fetchone()
            if row is None:
                return 404, {"error": "tag not found"}
            count = conn.execute(
                "SELECT COUNT(*) AS c FROM note_tags WHERE tag_id = ?", (tag_id,)
            ).fetchone()["c"]
            conn.execute("DELETE FROM note_tags WHERE tag_id = ?", (tag_id,))
            conn.execute("DELETE FROM tags WHERE id = ?", (tag_id,))
            conn.commit()
            return 200, {"deleted": tag_id, "notes": int(count)}
        finally:
            conn.close()


def notes_handle(method: str, path: str, body: object = None) -> tuple[int, dict]:
    parts = [p for p in path.split("/") if p]
    if parts[:2] != ["api", "notes"]:
        return 404, {"error": "not found"}
    if len(parts) == 2:
        if method == "GET":
            notes, tags = _notes_listing()
            return 200, {"notes": notes, "tags": tags}
        if method == "POST":
            return create_note(body)
        return 405, {"error": "method not allowed"}
    if len(parts) == 3 and parts[2].isdigit():
        note_id = int(parts[2])
        if method == "PUT":
            return update_note(note_id, body)
        if method == "DELETE":
            return delete_note(note_id)
        return 405, {"error": "method not allowed"}
    return 404, {"error": "not found"}


def tags_handle(method: str, path: str, body: object = None) -> tuple[int, dict]:
    parts = [p for p in path.split("/") if p]
    if parts[:2] != ["api", "tags"]:
        return 404, {"error": "not found"}
    if len(parts) == 2:
        if method == "GET":
            return 200, {"tags": list_tags()}
        if method == "POST":
            return create_tag(body)
        return 405, {"error": "method not allowed"}
    if len(parts) == 3 and parts[2].isdigit():
        tag_id = int(parts[2])
        if method == "PUT":
            return rename_tag(tag_id, body)
        if method == "DELETE":
            return delete_tag(tag_id)
        return 405, {"error": "method not allowed"}
    return 404, {"error": "not found"}


def _task_title(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("title must be text")
    title = value.strip()
    if not title:
        raise ValueError("a task needs a title")
    if len(title) > MAX_TASK_TITLE:
        raise ValueError("title is longer than %d characters" % MAX_TASK_TITLE)
    return title


def _task_category(value: object) -> str:
    if not isinstance(value, str) or value not in TASK_CATEGORIES:
        raise ValueError("category must be hummingbot or duma")
    return value


def _task_due(value: object) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ValueError("due_date must be a date as YYYY-MM-DD")
    raw = value.strip()
    try:
        if len(raw) != 10:  # fromisoformat also takes 20261202
            raise ValueError(raw)
        return date.fromisoformat(raw).isoformat()
    except ValueError:
        raise ValueError("due_date must be a real date as YYYY-MM-DD")


def _task_row(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "due_date": row["due_date"],
        "done": bool(row["done"]),
        "done_at": row["done_at"],
        "wip": bool(row["wip"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _get_task(conn: sqlite3.Connection, task_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _task_row(row) if row else None


def _ordered_tasks(tasks: list[dict]) -> list[dict]:
    """Open tasks by due date earliest first, then undated newest first, then done newest first."""
    open_tasks = [t for t in tasks if not t["done"]]
    dated = sorted(
        (t for t in open_tasks if t["due_date"]),
        key=lambda t: (t["due_date"], t["created_at"], t["id"]),
    )
    undated = sorted(
        (t for t in open_tasks if not t["due_date"]),
        key=lambda t: (t["created_at"], t["id"]),
        reverse=True,
    )
    done = sorted(
        (t for t in tasks if t["done"]),
        key=lambda t: (t["done_at"] or t["created_at"], t["id"]),
        reverse=True,
    )
    return dated + undated + done


def list_tasks() -> list[dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            rows = conn.execute("SELECT * FROM tasks").fetchall()
        finally:
            conn.close()
    return _ordered_tasks([_task_row(row) for row in rows])


def create_task(body: object) -> tuple[int, dict]:
    if not isinstance(body, dict):
        return 400, {"error": "send a JSON object"}
    try:
        title = _task_title(body.get("title"))
        category = _task_category(body.get("category"))
        due = _task_due(body.get("due_date"))
    except ValueError as exc:
        return 400, {"error": str(exc)}
    now = utc_now()
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            cur = conn.execute(
                "INSERT INTO tasks (title, category, due_date, done, done_at, wip, "
                "created_at, updated_at) VALUES (?, ?, ?, 0, NULL, 0, ?, ?)",
                (title, category, due, now, now),
            )
            conn.commit()
            return 201, {"task": _get_task(conn, cur.lastrowid)}
        finally:
            conn.close()


def update_task(task_id: int, body: object) -> tuple[int, dict]:
    if not isinstance(body, dict):
        return 400, {"error": "send a JSON object"}
    try:
        wanted: dict = {}
        if "title" in body:
            wanted["title"] = _task_title(body["title"])
        if "category" in body:
            wanted["category"] = _task_category(body["category"])
        if "due_date" in body:
            wanted["due_date"] = _task_due(body["due_date"])
        if "done" in body:
            if not isinstance(body["done"], bool):
                raise ValueError("done must be true or false")
            wanted["done"] = body["done"]
        if "wip" in body:
            if not isinstance(body["wip"], bool):
                raise ValueError("wip must be true or false")
            wanted["wip"] = body["wip"]
    except ValueError as exc:
        return 400, {"error": str(exc)}
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            current = _get_task(conn, task_id)
            if current is None:
                return 404, {"error": "task not found"}
            after = {
                "title": current["title"],
                "category": current["category"],
                "due_date": current["due_date"],
                "done": current["done"],
                "wip": current["wip"],
            }
            after.update(wanted)
            if all(current[key] == value for key, value in after.items()):
                return 200, {"task": current}
            now = utc_now()
            done_at = current["done_at"]
            if after["done"] != current["done"]:
                done_at = now if after["done"] else None
            conn.execute(
                "UPDATE tasks SET title = ?, category = ?, due_date = ?, done = ?, "
                "done_at = ?, wip = ?, updated_at = ? WHERE id = ?",
                (
                    after["title"],
                    after["category"],
                    after["due_date"],
                    1 if after["done"] else 0,
                    done_at,
                    1 if after["wip"] else 0,
                    now,
                    task_id,
                ),
            )
            conn.commit()
            return 200, {"task": _get_task(conn, task_id)}
        finally:
            conn.close()


def delete_task(task_id: int) -> tuple[int, dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            conn.commit()
        finally:
            conn.close()
    return (200, {"deleted": task_id}) if cur.rowcount else (404, {"error": "task not found"})


def clear_done_tasks(category: str) -> tuple[int, dict]:
    with _NOTES_LOCK:
        conn = notes_db_connect()
        try:
            cur = conn.execute(
                "DELETE FROM tasks WHERE category = ? AND done = 1", (category,)
            )
            conn.commit()
        finally:
            conn.close()
    return 200, {"cleared": cur.rowcount}


def tasks_handle(
    method: str,
    path: str,
    query: dict[str, list[str]] | None = None,
    body: object = None,
) -> tuple[int, dict]:
    parts = [p for p in path.split("/") if p]
    if parts[:2] != ["api", "tasks"]:
        return 404, {"error": "not found"}
    query = query or {}
    rest = parts[2:]
    if rest == ["done"]:
        if method != "DELETE":
            return 405, {"error": "method not allowed"}
        category = (query.get("category") or [""])[0]
        if category not in TASK_CATEGORIES:
            return 400, {"error": "name a category: hummingbot or duma"}
        return clear_done_tasks(category)
    if not rest:
        if method == "GET":
            return 200, {"tasks": list_tasks(), "categories": list(TASK_CATEGORIES)}
        if method == "POST":
            return create_task(body)
        return 405, {"error": "method not allowed"}
    if len(rest) == 1 and rest[0].isdigit():
        task_id = int(rest[0])
        if method == "PUT":
            return update_task(task_id, body)
        if method == "DELETE":
            return delete_task(task_id)
        return 405, {"error": "method not allowed"}
    return 404, {"error": "not found"}


NOTES_CSS = r"""
#notesRoot {
  --notes-strong: var(--xemm);
  --notes-on: #0b1413;
  --notes-mark: rgba(224, 184, 74, 0.38);
  --notes-scrim: rgba(0, 0, 0, 0.55);
  --notes-sh: var(--shadow);
  --notes-sh2: var(--shadow);
  --card-bg: var(--card);
  --border: var(--line);
  --text: var(--ink);
  --text-dim: var(--muted);
  --gold: var(--wait);
  --red: var(--bad);
  --accent: var(--xemm);
  --look-radius: 14px;
  container-type: inline-size;
  position: relative;
  text-align: left;
  color: var(--text);
  font-size: 13.5px;
  line-height: 1.45;
}
#notesRoot .notes-page { padding: 4px 2px 8px; }
#notesRoot .notes-tools { display: flex; align-items: center; gap: 10px; margin: 0 0 12px; }
#notesRoot .notes-search {
  flex: 1 1 auto; max-width: 520px; margin-right: auto; display: flex; align-items: center;
  gap: 8px; height: 38px; padding: 0 6px 0 12px; border: 1px solid var(--border);
  border-radius: 999px; background: var(--card-bg); box-shadow: var(--notes-sh); color: var(--text-dim);
}
#notesRoot .notes-search:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent);
}
#notesRoot .notes-search input {
  flex: 1; min-width: 0; height: 100%; border: 0; padding: 0; background: none;
  outline: 0; font: inherit; color: var(--text);
}
#notesRoot .notes-search input::placeholder { color: var(--text-dim); }
#notesRoot .notes-search kbd {
  font: 11px ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--text-dim);
  border: 1px solid var(--border); border-radius: 5px; padding: 1px 6px; margin-right: 6px; background: none;
}
#notesRoot .notes-search:focus-within kbd,
#notesRoot .notes-search:has(.notes-x:not([hidden])) kbd { display: none; }
#notesRoot .notes-x {
  border: 0; background: none; color: var(--text-dim); width: 28px; height: 28px;
  border-radius: 50%; cursor: pointer; font-size: 16px; line-height: 1;
}
#notesRoot .notes-x:hover { background: color-mix(in srgb, var(--text-dim) 16%, transparent); }
#notesRoot .notes-cols {
  display: inline-flex; gap: 2px; padding: 2px; border: 1px solid var(--border);
  border-radius: 10px; background: var(--card-bg);
}
#notesRoot .notes-cols button {
  display: grid; place-items: center; width: 34px; height: 30px; border: 0;
  border-radius: 8px; background: none; color: var(--text-dim); cursor: pointer;
}
#notesRoot .notes-cols button[aria-pressed="true"] {
  background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--accent);
}
#notesRoot .notes-new {
  display: inline-flex; align-items: center; gap: 6px; height: 38px; padding: 0 14px;
  border: 0; border-radius: 10px; background: var(--notes-strong); color: var(--notes-on);
  font: inherit; font-weight: 650; cursor: pointer; white-space: nowrap;
}
#notesRoot .notes-tags { display: flex; flex-wrap: wrap; gap: 6px; margin: 0 0 10px; }
#notesRoot .notes-chip {
  display: inline-flex; align-items: center; gap: 6px; height: 28px; padding: 0 11px;
  border: 1px solid var(--border); border-radius: 999px; background: var(--card-bg);
  color: var(--text); font: inherit; font-size: 12.5px; font-weight: 550; cursor: pointer;
}
#notesRoot .notes-chip span { font-size: 11.5px; color: var(--text-dim); font-variant-numeric: tabular-nums; }
#notesRoot .notes-chip[aria-pressed="true"] { background: var(--notes-strong); border-color: var(--notes-strong); color: var(--notes-on); }
#notesRoot .notes-chip[aria-pressed="true"] span { color: inherit; opacity: 0.85; }
#notesRoot .notes-chip-manage { gap: 5px; color: var(--text-dim); font-weight: 600; }
#notesRoot .notes-chip-manage svg { width: 12px; height: 12px; }
#notesRoot .notes-count {
  display: flex; align-items: center; gap: 8px; margin: 0 2px 12px;
  font-size: 12.5px; color: var(--text-dim);
}
#notesRoot .notes-link {
  border: 0; padding: 0; background: none; color: var(--accent);
  font: inherit; font-weight: 600; cursor: pointer;
}
#notesRoot .notes-sec {
  display: flex; align-items: center; gap: 6px; margin: 0 2px 8px; font-size: 11px;
  font-weight: 700; letter-spacing: 0.08em; text-transform: uppercase; color: var(--text-dim);
}
#notesRoot .notes-sec svg { width: 12px; height: 12px; color: var(--gold); }
#notesRoot .notes-grid {
  --cols: 4; display: grid; grid-template-columns: repeat(var(--cols), minmax(0, 1fr));
  gap: 16px; margin: 0 0 20px;
}
#notesRoot .notes-page[data-cols="2"] .notes-grid { --cols: 2; }
@container (max-width: 879px) {
  #notesRoot .notes-grid { --cols: 2; }
  #notesRoot .notes-cols { display: none; }
}
@container (max-width: 479px) {
  #notesRoot .notes-grid { --cols: 1; }
  #notesRoot .notes-new b { display: none; }
  #notesRoot .notes-search kbd { display: none; }
  #notesRoot .notes-tags {
    flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none;
    margin-right: -8px; padding-right: 8px;
  }
  #notesRoot .notes-chip { flex: none; }
}
#notesRoot .notes-card {
  position: relative; display: flex; flex-direction: column; gap: 6px; min-width: 0;
  padding: 14px 16px 12px; background: var(--card-bg); border: 1px solid var(--border);
  border-radius: var(--look-radius); box-shadow: var(--notes-sh);
}
#notesRoot .notes-card:hover { border-color: color-mix(in srgb, var(--accent) 40%, var(--border)); }
#notesRoot .notes-open {
  position: absolute; inset: 0; z-index: 0; border: 0; border-radius: inherit;
  background: none; cursor: pointer;
}
#notesRoot .notes-open:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
#notesRoot .notes-card h3 {
  position: relative; margin: 0; padding-right: 26px; font: 600 17px/1.3 Georgia, "Times New Roman", serif;
  text-transform: none; letter-spacing: normal; color: var(--text); overflow-wrap: anywhere; pointer-events: none;
}
#notesRoot .notes-card h3.untitled { color: var(--text-dim); font-weight: 550; }
#notesRoot .notes-body {
  position: relative; margin: 0; white-space: pre-wrap; overflow-wrap: anywhere;
  display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 7; overflow: hidden;
  pointer-events: none; color: var(--text); font-size: 14px;
}
#notesRoot .notes-foot {
  position: relative; z-index: 1; display: flex; flex-wrap: wrap; align-items: center;
  gap: 6px; margin-top: auto; padding-top: 6px; pointer-events: none;
}
#notesRoot .notes-tag {
  display: inline-flex; align-items: center; gap: 2px; padding: 2px 8px; border: 0;
  border-radius: 999px; background: color-mix(in srgb, var(--accent) 13%, transparent);
  color: var(--text); font: inherit; font-size: 11.5px; font-weight: 600;
  cursor: pointer; pointer-events: auto;
}
#notesRoot .notes-tag:hover { background: color-mix(in srgb, var(--accent) 22%, transparent); }
#notesRoot .notes-when { margin-left: auto; font-size: 11.5px; color: var(--text-dim); white-space: nowrap; pointer-events: auto; }
#notesRoot .notes-pin {
  position: absolute; top: 9px; right: 9px; z-index: 1; display: grid; place-items: center;
  width: 28px; height: 28px; border: 0; border-radius: 8px; background: none;
  color: var(--text-dim); cursor: pointer; opacity: 0;
}
#notesRoot .notes-pin:hover { background: color-mix(in srgb, var(--text-dim) 14%, transparent); }
#notesRoot .notes-card:hover .notes-pin,
#notesRoot .notes-pin:focus-visible,
#notesRoot .notes-pin[aria-pressed="true"] { opacity: 1; }
#notesRoot .notes-pin[aria-pressed="true"] { color: var(--gold); }
@media (hover: none) { #notesRoot .notes-pin { opacity: 1; } }
#notesRoot mark { background: var(--notes-mark); color: inherit; border-radius: 3px; padding: 0 1px; }
#notesRoot .notes-empty {
  padding: 36px 16px; margin: 0 0 20px; text-align: center; color: var(--text-dim);
  border: 1px dashed var(--border); border-radius: 16px; line-height: 2; font-size: 14px;
}
#notesRoot .notes-error { color: var(--red); margin: 0 0 10px; font-size: 12.5px; }
#notesRoot .notes-scrim {
  position: fixed; inset: 0; z-index: 40; display: flex; align-items: flex-start;
  justify-content: center; padding: 56px 16px; background: var(--notes-scrim); overflow: auto;
}
#notesRoot .notes-scrim[hidden] { display: none; }
#notesRoot .notes-dlg {
  display: flex; flex-direction: column; gap: 10px; width: min(600px, 100%);
  margin: auto; padding: 18px 20px 14px; background: var(--card-bg); color: var(--text);
  border: 1px solid var(--border); border-radius: 18px;
  box-shadow: 0 24px 60px -20px rgba(0, 0, 0, 0.5);
}
#notesRoot .notes-dlg .notes-t {
  padding: 2px 0; border: 0; background: none; outline: 0; font: inherit;
  font-size: 18px; font-weight: 650; color: var(--text);
}
#notesRoot .notes-dlg textarea {
  min-height: 150px; padding: 2px 0; border: 0; background: none; outline: 0;
  resize: vertical; font: inherit; font-size: 14px; line-height: 1.5; color: var(--text);
}
#notesRoot .notes-dlg ::placeholder { color: var(--text-dim); }
#notesRoot .notes-tagbox {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 7px 10px;
  border: 1px solid var(--border); border-radius: 12px; background: var(--bg);
}
#notesRoot .notes-tagbox:focus-within { border-color: var(--accent); }
#notesRoot .notes-tagbox input {
  flex: 1; min-width: 120px; border: 0; background: none; outline: 0;
  font: inherit; font-size: 13px; color: var(--text);
}
#notesRoot .notes-tagbox .notes-tag { cursor: default; }
#notesRoot .notes-tagbox .notes-tag button {
  border: 0; background: none; color: var(--text-dim); font: inherit; font-size: 14px;
  line-height: 1; padding: 0 0 0 4px; cursor: pointer;
}
#notesRoot .notes-sugg {
  display: flex; flex-wrap: wrap; align-items: center; gap: 6px;
  font-size: 12px; color: var(--text-dim);
}
#notesRoot .notes-dlg-foot {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px;
  padding-top: 12px; border-top: 1px solid var(--border);
}
#notesRoot .notes-grow { flex: 1; }
#notesRoot .notes-btn {
  height: 34px; padding: 0 14px; border: 1px solid var(--border); border-radius: 10px;
  background: var(--card-bg); color: var(--text); font: inherit; font-weight: 600; cursor: pointer;
}
#notesRoot .notes-btn.primary { background: var(--notes-strong); border-color: var(--notes-strong); color: var(--notes-on); }
#notesRoot .notes-btn.danger { color: var(--red); }
#notesRoot .notes-hint { margin: 0; font-size: 12.5px; color: var(--text-dim); }
#notesRoot .notes-err { color: var(--red); }
#notesRoot .notes-sw { display: inline-flex; align-items: center; gap: 8px; font-size: 13px; color: var(--text); cursor: pointer; }
#notesRoot .notes-sw input {
  appearance: none; position: relative; width: 34px; height: 20px; margin: 0;
  border-radius: 999px; background: color-mix(in srgb, var(--text-dim) 40%, transparent); cursor: pointer;
}
#notesRoot .notes-sw input::before {
  content: ""; position: absolute; top: 2px; left: 2px; width: 16px; height: 16px;
  border-radius: 50%; background: #fff;
}
#notesRoot .notes-sw input:checked { background: var(--gold); }
#notesRoot .notes-sw input:checked::before { transform: translateX(14px); }
#notesRoot .notes-mgr { width: min(480px, 100%); }
#notesRoot .notes-mgr h2 { margin: 0; font: 600 20px/1.2 Georgia, "Times New Roman", serif; color: var(--text); }
#notesRoot .notes-mgr-new { display: flex; gap: 8px; align-items: center; }
#notesRoot .notes-mgr-new input {
  flex: 1; min-width: 0; height: 34px; padding: 0 10px; border: 1px solid var(--border);
  border-radius: 10px; background: var(--bg); color: var(--text); font: inherit;
}
#notesRoot .notes-mgr-new input:focus { outline: 0; border-color: var(--accent); }
#notesRoot .notes-mgr-list {
  display: flex; flex-direction: column; gap: 6px; max-height: min(50vh, 360px);
  overflow: auto; margin: 4px 0;
}
#notesRoot .notes-mgr-row {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 10px;
  border: 1px solid var(--border); border-radius: 12px; background: var(--bg);
}
#notesRoot .notes-mgr-row .name { font-weight: 600; color: var(--text); }
#notesRoot .notes-mgr-row .count { margin-right: auto; font-size: 12px; color: var(--text-dim); }
#notesRoot .notes-mgr-row input {
  flex: 1; min-width: 100px; height: 30px; padding: 0 8px; border: 1px solid var(--border);
  border-radius: 8px; background: var(--card-bg); color: var(--text); font: inherit;
}
#notesRoot .notes-mgr-empty { padding: 18px 8px; text-align: center; color: var(--text-dim); font-size: 13px; }
#notesRoot .notes-mgr-foot-note { font-size: 12px; color: var(--text-dim); line-height: 1.4; margin: 0; }
#notesRoot .notes-btn:focus-visible,
#notesRoot .notes-chip:focus-visible,
#notesRoot .notes-tag:focus-visible,
#notesRoot .notes-pin:focus-visible,
#notesRoot .notes-new:focus-visible,
#notesRoot .notes-cols button:focus-visible,
#notesRoot .notes-sw input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
"""

TASKS_CSS = r"""
#tasksRoot {
  --text: var(--ink);
  --text-dim: var(--muted);
  --card-bg: var(--card);
  --border: var(--line);
  --accent: var(--xemm);
  --green: var(--ok);
  --red: var(--bad);
  --amber: var(--wait);
  --gray: var(--muted);
  container-type: inline-size;
  text-align: left;
  color: var(--text);
  font-size: 13.5px;
  line-height: 1.45;
}
#tasksRoot .tasks-wrap {
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px; align-items: start;
}
@container (max-width: 759px) { #tasksRoot .tasks-wrap { grid-template-columns: minmax(0, 1fr); } }
#tasksRoot .tasks-card {
  padding: 16px 18px 14px; background: var(--card-bg); border: 1px solid var(--border);
  border-radius: 14px; box-shadow: var(--shadow);
}
#tasksRoot .card-head { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
#tasksRoot .card-title { font: 600 21px/1.15 Georgia, "Times New Roman", serif; color: var(--text); }
#tasksRoot .card-sub { font-size: 12px; color: var(--text-dim); font-variant-numeric: tabular-nums; }
#tasksRoot .tasks-add { display: flex; gap: 8px; margin: 10px 0 12px; }
#tasksRoot .tasks-new {
  flex: 1; min-width: 0; font: inherit; padding: 8px 10px; border-radius: 9px;
  border: 1px solid var(--border); background: var(--bg); color: var(--text);
}
#tasksRoot .tasks-new::placeholder { color: var(--gray); }
#tasksRoot .tasks-new:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
#tasksRoot .tasks-list { list-style: none; margin: 0; padding: 0; display: grid; }
#tasksRoot .tasks-item {
  display: flex; align-items: center; gap: 8px; padding: 7px 0;
  border-top: 1px solid var(--border);
}
#tasksRoot .tasks-item:first-child { border-top: 0; }
#tasksRoot .tasks-check { display: flex; align-items: center; gap: 9px; flex: 1; min-width: 0; cursor: pointer; }
#tasksRoot .tasks-check input {
  flex: none; width: 16px; height: 16px; margin: 0; accent-color: var(--accent); cursor: pointer;
}
#tasksRoot .tasks-title { overflow-wrap: anywhere; }
#tasksRoot .tasks-item.done .tasks-title { color: var(--text-dim); text-decoration: line-through; }
#tasksRoot .tasks-acts { display: flex; gap: 2px; flex: none; }
#tasksRoot .tasks-icon {
  display: inline-flex; align-items: center; justify-content: center; flex: none;
  width: 32px; height: 32px; padding: 0; margin: 0; border-radius: 9px;
  border: 1px solid transparent; background: none; cursor: pointer;
  color: var(--text-dim); line-height: 0;
}
#tasksRoot .tasks-icon:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
#tasksRoot .tasks-icon.add { color: #0b1413; background: var(--green); border-color: var(--green); }
#tasksRoot .tasks-icon.edit { color: var(--accent); }
#tasksRoot .tasks-icon.del { color: var(--red); }
@media (hover: hover) and (pointer: fine) {
  #tasksRoot .tasks-icon.add:hover { filter: brightness(1.08); }
  #tasksRoot .tasks-icon.edit:hover { background: color-mix(in srgb, var(--accent) 14%, transparent); }
  #tasksRoot .tasks-icon.del:hover { background: color-mix(in srgb, var(--red) 12%, transparent); }
  #tasksRoot .tasks-item:hover { background: color-mix(in srgb, var(--accent) 6%, transparent); }
  #tasksRoot .tasks-check:hover .tasks-title { color: var(--text); }
  #tasksRoot .tasks-wip:hover { color: var(--text); background: color-mix(in srgb, var(--gray) 20%, transparent); }
  #tasksRoot .tasks-wip.on:hover { color: var(--amber); background: color-mix(in srgb, var(--amber) 22%, transparent); }
}
#tasksRoot .tasks-chip {
  flex: none; font-size: 11.5px; font-weight: 650; padding: 2px 8px; border-radius: 999px;
  font-variant-numeric: tabular-nums; color: var(--text-dim);
  background: color-mix(in srgb, var(--gray) 16%, transparent);
}
#tasksRoot .tasks-chip.od { color: var(--red); background: color-mix(in srgb, var(--red) 12%, transparent); }
#tasksRoot .tasks-chip.due { color: var(--accent); background: color-mix(in srgb, var(--accent) 14%, transparent); }
#tasksRoot .tasks-wip {
  flex: none; font: inherit; font-size: 11.5px; font-weight: 650; letter-spacing: 0.02em;
  padding: 2px 8px; border-radius: 999px; border: 1px solid transparent; cursor: pointer;
  color: var(--text-dim); background: color-mix(in srgb, var(--gray) 12%, transparent);
}
#tasksRoot .tasks-wip.on {
  color: var(--amber); background: color-mix(in srgb, var(--amber) 16%, transparent);
  border-color: color-mix(in srgb, var(--amber) 35%, transparent);
}
#tasksRoot .tasks-wip:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
#tasksRoot .tasks-empty { margin: 0; padding: 4px 0; font-size: 13px; color: var(--gray); }
#tasksRoot .tasks-done { margin-top: 10px; padding-top: 8px; border-top: 1px solid var(--border); }
#tasksRoot .tasks-done > summary { font-size: 12.5px; font-weight: 650; color: var(--text-dim); cursor: pointer; }
#tasksRoot .tasks-done > summary:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
#tasksRoot .tasks-clear {
  margin-top: 6px; border: 0; padding: 0; background: none; color: var(--accent);
  font: inherit; font-size: 12.5px; font-weight: 600; cursor: pointer;
}
#tasksRoot .tasks-edit {
  display: flex; flex-wrap: wrap; align-items: flex-end; gap: 10px; flex: 1; margin: 0;
}
#tasksRoot .tasks-edit label {
  display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--text-dim); min-width: 0;
}
#tasksRoot .tasks-edit label.wide { flex: 1 1 100%; }
#tasksRoot .tasks-edit input,
#tasksRoot .tasks-edit select {
  font: inherit; padding: 7px 9px; border-radius: 9px; border: 1px solid var(--border);
  background: var(--bg); color: var(--text); min-width: 0;
}
#tasksRoot .tasks-edit .actions { display: flex; gap: 8px; flex: 1 1 100%; }
#tasksRoot .tasks-btn {
  height: 32px; padding: 0 12px; border: 1px solid var(--border); border-radius: 9px;
  background: var(--card-bg); color: var(--text); font: inherit; font-weight: 600; cursor: pointer;
}
#tasksRoot .tasks-btn.primary { background: var(--accent); border-color: var(--accent); color: #0b1413; }
#tasksRoot .tasks-msg { margin: 0 0 8px; font-size: 12.5px; color: var(--text-dim); }
#tasksRoot .tasks-msg:empty { display: none; }
#tasksRoot .tasks-msg.err { color: var(--red); }
#tasksRoot .tasks-msg.ok { color: var(--ok); }
"""

NOTES_JS = r"""
// Notes: grid of cards with tags, live search and Manage tags. Stored through
// /api/notes and /api/tags in data/notes.db.
(function () {
  "use strict";
  var root = document.getElementById("notesRoot");
  if (!root) return;

  var COLS_KEY = "notes-cols";
  var DEFAULT_COLS = 4;
  var TAG_OK = /^[\p{L}\p{N}_-]{1,32}$/u;
  var PIN_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" fill="currentColor" aria-hidden="true"><path d="M15.6 2.6a1 1 0 0 1 1.4 0l4.4 4.4a1 1 0 0 1 0 1.4l-1.7 1.7a1 1 0 0 1-1 .25l-3 3 .3 3.4a1 1 0 0 1-.3.8l-1 1a1 1 0 0 1-1.4 0L9.6 15.8 4.7 20.7a1 1 0 0 1-1.4-1.4l4.9-4.9L4.5 10.7a1 1 0 0 1 0-1.4l1-1a1 1 0 0 1 .8-.3l3.4.3 3-3a1 1 0 0 1 .25-1z"/></svg>';
  var PENCIL_SVG = '<svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/></svg>';
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function readCols() {
    try {
      var v = Number(localStorage.getItem(COLS_KEY));
      if (v === 2 || v === 4) return v;
    } catch (e) { /* private mode */ }
    return DEFAULT_COLS;
  }
  function writeCols(n) {
    try { localStorage.setItem(COLS_KEY, String(n)); } catch (e) { /* private mode */ }
  }

  var S = {
    notes: null, tags: [], q: "", tag: "", cols: readCols(), ed: null, del: false,
    mgr: false, mgrErr: "", mgrNew: "", renameId: null, renameVal: "",
    mergeAsk: null, delAsk: null, err: "", loadErr: "", busy: false,
  };

  function esc(s) { return escapeHtml(String(s == null ? "" : s)); }
  function fold(s) {
    try { return s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
    catch (e) { return String(s).toLowerCase(); }
  }
  function cleanTag(s) {
    return String(s || "").trim().replace(/^#+/, "").toLowerCase().replace(/\s+/g, "-");
  }
  function words() { return S.q.trim().split(/\s+/).filter(Boolean); }
  function textWords() {
    return words().filter(function (w) { return w.charAt(0) !== "#"; }).map(fold);
  }
  function matches(n) {
    if (S.tag && (n.tags || []).indexOf(S.tag) < 0) return false;
    var tags = n.tags || [];
    var hay = fold((n.title || "") + "\n" + (n.body || "") + "\n" + tags.join(" "));
    return words().every(function (w) {
      return w.charAt(0) === "#" ? tags.indexOf(cleanTag(w)) >= 0 : hay.indexOf(fold(w)) >= 0;
    });
  }
  function hl(text, ws) {
    if (!ws.length) return esc(text);
    var f = "", map = [];
    for (var i = 0; i < text.length; i++) {
      var c = fold(text[i]);
      for (var k = 0; k < c.length; k++) { f += c[k]; map.push(i); }
    }
    var on = [];
    for (var z = 0; z <= text.length; z++) on[z] = false;
    ws.forEach(function (w) {
      var at = f.indexOf(w);
      while (w && at >= 0) {
        for (var j = at; j < at + w.length; j++) on[map[j]] = true;
        at = f.indexOf(w, at + w.length);
      }
    });
    var out = "", open = false;
    for (var p = 0; p < text.length; p++) {
      if (on[p] && !open) { out += "<mark>"; open = true; }
      if (!on[p] && open) { out += "</mark>"; open = false; }
      out += esc(text[p]);
    }
    return out + (open ? "</mark>" : "");
  }
  function snippet(body, ws) {
    if (!ws.length) return body;
    var lines = body.split("\n");
    for (var i = 0; i < lines.length; i++) {
      var f = fold(lines[i]);
      if (ws.some(function (w) { return f.indexOf(w) >= 0; })) {
        return i > 2 ? "… " + lines.slice(i).join("\n") : body;
      }
    }
    return body;
  }
  function isoOf(s) {
    if (!s) return "";
    return s.indexOf("T") >= 0 ? s : s.replace(" ", "T") + (s.charAt(s.length - 1) === "Z" ? "" : "Z");
  }
  function pht(iso) { return new Date(Date.parse(isoOf(iso)) + 8 * 3600000); }
  function fullWhen(iso) {
    var d = pht(iso), h = d.getUTCHours(), m = d.getUTCMinutes();
    return MON[d.getUTCMonth()] + " " + d.getUTCDate() + ", " + d.getUTCFullYear() + ", " +
      ((h % 12) || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? " AM" : " PM") + " PHT";
  }
  function when(iso) {
    var mins = Math.floor((Date.now() - Date.parse(isoOf(iso))) / 60000);
    var d = pht(iso), t = pht(new Date().toISOString());
    var days = Math.round(
      (Date.UTC(t.getUTCFullYear(), t.getUTCMonth(), t.getUTCDate()) -
        Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())) / 86400000
    );
    if (mins < 1) return "Edited just now";
    if (mins < 60) return "Edited " + mins + " min ago";
    if (days === 0) return "Edited " + Math.floor(mins / 60) + " h ago";
    if (days === 1) return "Edited yesterday";
    if (days < 7) return "Edited " + days + " days ago";
    return "Edited " + MON[d.getUTCMonth()] + " " + d.getUTCDate() +
      (d.getUTCFullYear() !== t.getUTCFullYear() ? ", " + d.getUTCFullYear() : "");
  }

  async function call(method, url, body) {
    var res = await fetch(url, {
      method: method,
      headers: method === "GET" ? {} : { "Content-Type": "application/json" },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    var data = await res.json().catch(function () { return {}; });
    if (!res.ok) throw new Error(data.error || "Request failed (" + res.status + ")");
    return data;
  }

  async function load() {
    try {
      var data = await call("GET", "/api/notes");
      S.notes = data.notes || [];
      S.tags = data.tags || [];
      S.loadErr = "";
      if (S.tag && !S.tags.some(function (t) { return t.name === S.tag; })) S.tag = "";
    } catch (e) {
      S.loadErr = "Notes could not be loaded.";
      if (S.notes == null) S.notes = [];
    }
    render();
  }

  function sorted(list) {
    return list.slice().sort(function (a, b) {
      if (b.updated_at !== a.updated_at) return b.updated_at < a.updated_at ? -1 : 1;
      return b.id - a.id;
    });
  }
  function card(n, ws) {
    var tags = n.tags || [];
    var t = n.title
      ? "<h3>" + hl(n.title, ws) + "</h3>"
      : '<h3 class="untitled">Untitled</h3>';
    return '<article class="notes-card' + (n.pinned ? " pinned" : "") + '" data-id="' + n.id + '">' +
      '<button type="button" class="notes-open" data-act="open" aria-label="Open note: ' + esc(n.title || "Untitled") + '"></button>' +
      '<button type="button" class="notes-pin" data-act="pin" aria-pressed="' + !!n.pinned + '" title="' +
      (n.pinned ? "Unpin" : "Pin") + '">' + PIN_SVG + "</button>" + t +
      (n.body ? '<p class="notes-body">' + hl(snippet(n.body, ws), ws) + "</p>" : "") +
      '<div class="notes-foot">' + tags.map(function (g) {
        return '<button type="button" class="notes-tag" data-act="tag" data-tag="' + esc(g) + '">#' + hl(g, ws) + "</button>";
      }).join("") +
      '<span class="notes-when" title="' + esc(fullWhen(n.updated_at)) + '">' + when(n.updated_at) + "</span></div></article>";
  }
  function resultsHtml() {
    if (S.notes == null) {
      return S.loadErr
        ? '<p class="notes-error" role="alert">' + esc(S.loadErr) + "</p>"
        : '<div class="section-subtitle">Loading notes…</div>';
    }
    var html = "";
    if (S.loadErr) html += '<p class="notes-error" role="alert">' + esc(S.loadErr) + "</p>";
    html += '<div class="notes-tags" role="toolbar" aria-label="Filter by tag">' +
      '<button type="button" class="notes-chip" data-act="chip" data-tag="" aria-pressed="' + !S.tag + '">All <span>' +
      S.notes.length + "</span></button>" +
      S.tags.map(function (t) {
        return '<button type="button" class="notes-chip" data-act="chip" data-tag="' + esc(t.name) +
          '" aria-pressed="' + (S.tag === t.name) + '">#' + esc(t.name) + " <span>" + t.count + "</span></button>";
      }).join("") +
      '<button type="button" class="notes-chip notes-chip-manage" data-act="manage" title="Manage tags">' +
      PENCIL_SVG + " Manage tags</button></div>";

    var ws = textWords();
    var shown = sorted(S.notes.filter(matches));
    var filtered = !!(S.q.trim() || S.tag);
    html += '<p class="notes-count" aria-live="polite">' +
      (filtered
        ? shown.length + " of " + S.notes.length + ' notes <button type="button" class="notes-link" data-act="clear">Clear</button>'
        : S.notes.length + " notes") +
      "</p>";
    if (!S.notes.length) {
      return html + '<div class="notes-empty">No notes yet. Press <b>New note</b> to write one.</div>';
    }
    if (!shown.length) {
      return html + '<div class="notes-empty">No notes match' +
        (S.q.trim() ? " “" + esc(S.q.trim()) + "”" : "") +
        (S.tag ? " in #" + esc(S.tag) : "") +
        '.<br><button type="button" class="notes-btn" data-act="clear">Clear search and tag</button></div>';
    }
    var pinned = shown.filter(function (n) { return n.pinned; });
    var rest = shown.filter(function (n) { return !n.pinned; });
    function grid(list) {
      return '<div class="notes-grid">' + list.map(function (n) { return card(n, ws); }).join("") + "</div>";
    }
    if (pinned.length) html += '<h2 class="notes-sec">' + PIN_SVG + "Pinned</h2>" + grid(pinned);
    if (pinned.length && rest.length) html += '<h2 class="notes-sec">Others</h2>';
    if (rest.length) html += grid(rest);
    return html;
  }
  function editorHtml() {
    var d = S.ed;
    if (!d) return "";
    var typed = cleanTag(d.typing || "");
    var sugg = S.tags.map(function (t) { return t.name; })
      .filter(function (g) { return d.tags.indexOf(g) < 0 && (!typed || g.indexOf(typed) === 0); })
      .slice(0, 6);
    var rows = Math.min(14, Math.max(6, (d.body || "").split("\n").length + 1));
    return '<div class="notes-dlg" role="dialog" aria-modal="true" aria-label="' +
      (d.id ? "Edit note" : "New note") + '">' +
      '<input class="notes-t" data-f="title" maxlength="200" placeholder="Title" value="' + esc(d.title) + '">' +
      '<textarea data-f="body" rows="' + rows + '" placeholder="Write a note…">' + esc(d.body) + "</textarea>" +
      '<div class="notes-tagbox">' + d.tags.map(function (g) {
        return '<span class="notes-tag">#' + esc(g) +
          '<button type="button" data-act="untag" data-tag="' + esc(g) + '" aria-label="Remove tag ' + esc(g) + '">×</button></span>';
      }).join("") +
      '<input data-f="tag" placeholder="' + (d.tags.length ? "Add another tag" : "Add a tag, then Enter") +
      '" value="' + esc(d.typing || "") + '" aria-label="Add a tag"></div>' +
      (sugg.length
        ? '<div class="notes-sugg"><span>Your tags:</span>' +
          sugg.map(function (g) {
            return '<button type="button" class="notes-tag" data-act="addtag" data-tag="' + esc(g) + '">#' + esc(g) + "</button>";
          }).join("") + "</div>"
        : "") +
      (S.err ? '<p class="notes-hint notes-err" role="alert">' + esc(S.err) + "</p>" : "") +
      '<div class="notes-dlg-foot">' +
      (S.del
        ? '<span class="notes-hint">Delete for good? It stays only in the daily backups.</span>' +
          '<button type="button" class="notes-btn danger" data-act="del-yes">Delete</button>' +
          '<button type="button" class="notes-btn" data-act="del-no">Keep</button>'
        : (d.id ? '<button type="button" class="notes-btn danger" data-act="del">Delete</button>' : "") +
          '<label class="notes-sw"><input type="checkbox" data-f="pinned"' + (d.pinned ? " checked" : "") +
          "> Pin</label>" +
          '<span class="notes-grow"></span>' +
          '<button type="button" class="notes-btn" data-act="cancel">Cancel</button>' +
          '<button type="button" class="notes-btn primary" data-act="save" title="Ctrl+Enter">' +
          (d.id ? "Save" : "Add note") + "</button>") +
      "</div></div>";
  }
  function managerHtml() {
    if (!S.mgr) return "";
    var rows = S.tags.map(function (t) {
      if (S.mergeAsk && S.mergeAsk.id === t.id) {
        return '<div class="notes-mgr-row" data-id="' + t.id + '">' +
          '<span class="notes-hint">#' + esc(S.mergeAsk.from) + " joins #" + esc(S.mergeAsk.to) +
          ", which already exists. " + S.mergeAsk.notes + " notes move.</span>" +
          '<span class="notes-grow"></span>' +
          '<button type="button" class="notes-btn primary" data-act="merge-yes" data-id="' + t.id + '">Merge</button>' +
          '<button type="button" class="notes-btn" data-act="merge-no">Cancel</button></div>';
      }
      if (S.delAsk && S.delAsk.id === t.id) {
        return '<div class="notes-mgr-row" data-id="' + t.id + '">' +
          '<span class="notes-hint">Delete #' + esc(t.name) + "? It comes off " + t.count +
          " notes; the notes stay.</span>" +
          '<span class="notes-grow"></span>' +
          '<button type="button" class="notes-btn danger" data-act="tag-del-yes" data-id="' + t.id + '">Delete</button>' +
          '<button type="button" class="notes-btn" data-act="tag-del-no">Keep</button></div>';
      }
      if (S.renameId === t.id) {
        return '<div class="notes-mgr-row" data-id="' + t.id + '">' +
          '<input data-f="rename" data-id="' + t.id + '" value="' + esc(S.renameVal) +
          '" aria-label="Rename tag" maxlength="32">' +
          '<button type="button" class="notes-btn primary" data-act="rename-save" data-id="' + t.id + '">Save</button>' +
          '<button type="button" class="notes-btn" data-act="rename-cancel">Cancel</button></div>';
      }
      return '<div class="notes-mgr-row" data-id="' + t.id + '">' +
        '<span class="name">#' + esc(t.name) + "</span>" +
        '<span class="count">' + t.count + (t.count === 1 ? " note" : " notes") + "</span>" +
        '<button type="button" class="notes-btn" data-act="rename" data-id="' + t.id +
        '" data-name="' + esc(t.name) + '">Rename</button>' +
        '<button type="button" class="notes-btn danger" data-act="tag-del" data-id="' + t.id +
        '" data-name="' + esc(t.name) + '" data-count="' + t.count + '">Delete</button></div>';
    }).join("");
    return '<div class="notes-dlg notes-mgr" role="dialog" aria-modal="true" aria-label="Manage tags">' +
      "<h2>Manage tags</h2>" +
      '<div class="notes-mgr-new">' +
      '<input data-f="mgr-new" placeholder="New tag" value="' + esc(S.mgrNew) +
      '" maxlength="32" aria-label="New tag name">' +
      '<button type="button" class="notes-btn primary" data-act="tag-add">Add tag</button></div>' +
      (S.mgrErr ? '<p class="notes-hint notes-err" role="alert">' + esc(S.mgrErr) + "</p>" : "") +
      '<div class="notes-mgr-list">' +
      (rows || '<div class="notes-mgr-empty">No tags yet. Add one above.</div>') +
      "</div>" +
      '<p class="notes-mgr-foot-note">Renaming or deleting a tag changes every note that has it. Notes are never deleted here.</p>' +
      '<div class="notes-dlg-foot"><span class="notes-grow"></span>' +
      '<button type="button" class="notes-btn primary" data-act="mgr-done">Done</button></div></div>';
  }
  function shellHtml() {
    return '<div class="notes-page" data-cols="' + S.cols + '">' +
      '<div class="notes-tools">' +
      '<div class="notes-search">' +
      '<input type="text" placeholder="Search notes" value="' + esc(S.q) +
      '" aria-label="Search notes" autocomplete="off">' +
      "<kbd>/</kbd>" +
      '<button type="button" class="notes-x" data-act="x" aria-label="Clear search"' +
      (S.q ? "" : " hidden") + ">×</button></div>" +
      '<div class="notes-cols" role="group" aria-label="Cards per row">' +
      '<button type="button" data-setcols="2" aria-pressed="' + (S.cols === 2) +
      '" title="2 per row" aria-label="2 per row">' +
      '<svg width="16" height="12" viewBox="0 0 16 12" fill="currentColor" aria-hidden="true"><rect x="0" y="0" width="7" height="12" rx="1.5"/><rect x="9" y="0" width="7" height="12" rx="1.5"/></svg></button>' +
      '<button type="button" data-setcols="4" aria-pressed="' + (S.cols === 4) +
      '" title="4 per row" aria-label="4 per row">' +
      '<svg width="16" height="12" viewBox="0 0 16 12" fill="currentColor" aria-hidden="true"><rect x="0" y="0" width="3" height="12" rx="1"/><rect x="4.3" y="0" width="3" height="12" rx="1"/><rect x="8.7" y="0" width="3" height="12" rx="1"/><rect x="13" y="0" width="3" height="12" rx="1"/></svg></button>' +
      "</div>" +
      '<button type="button" class="notes-new" data-act="new"><span aria-hidden="true">+</span> <b>New note</b></button>' +
      "</div>" +
      '<div class="notes-dyn">' + resultsHtml() + "</div></div>" +
      '<div class="notes-scrim" data-scrim="ed"' + (S.ed ? "" : " hidden") + ">" + editorHtml() + "</div>" +
      '<div class="notes-scrim" data-scrim="mgr"' + (S.mgr ? "" : " hidden") + ">" + managerHtml() + "</div>";
  }
  function focusSel(sel) {
    if (!sel) return;
    var f = root.querySelector(sel);
    if (f) {
      f.focus();
      if (f.setSelectionRange && typeof f.value === "string") {
        try { f.setSelectionRange(f.value.length, f.value.length); } catch (e) { /* type=search */ }
      }
    }
  }
  function render(focus) {
    var a = document.activeElement;
    var keepChip = a && root.contains(a) && a.dataset && a.dataset.act === "chip" ? a.dataset.tag : null;
    var keepSearch = a && a.matches && a.matches(".notes-search input");
    var keepSearchPos = keepSearch ? a.selectionStart : null;
    root.innerHTML = shellHtml();
    if (keepSearch) {
      var inp = root.querySelector(".notes-search input");
      if (inp) {
        inp.focus();
        try { if (keepSearchPos != null) inp.setSelectionRange(keepSearchPos, keepSearchPos); } catch (e) {}
      }
    } else if (keepChip !== null) {
      var b = root.querySelector('.notes-chip[data-tag="' + keepChip + '"]');
      if (b) b.focus();
    }
    if (focus) focusSel(focus);
  }
  function openEd(n) {
    S.ed = n
      ? { id: n.id, title: n.title || "", body: n.body || "", tags: (n.tags || []).slice(), pinned: !!n.pinned, typing: "" }
      : { id: 0, title: "", body: "", tags: S.tag ? [S.tag] : [], pinned: false, typing: "" };
    S.del = false;
    S.err = "";
    S.mgr = false;
    render(n ? '[data-f="body"]' : '[data-f="title"]');
  }
  function closeEd() {
    S.ed = null;
    S.del = false;
    S.err = "";
    render();
  }
  function openMgr() {
    S.mgr = true;
    S.mgrErr = "";
    S.mgrNew = "";
    S.renameId = null;
    S.renameVal = "";
    S.mergeAsk = null;
    S.delAsk = null;
    S.ed = null;
    render('[data-f="mgr-new"]');
  }
  function closeMgr() {
    S.mgr = false;
    S.mgrErr = "";
    S.renameId = null;
    S.mergeAsk = null;
    S.delAsk = null;
    render();
  }
  function addTag(raw) {
    var g = cleanTag(raw || "");
    if (!g) return true;
    if (!TAG_OK.test(g)) {
      S.err = "A tag is one word of up to 32 letters, numbers, - or _.";
      return false;
    }
    if (S.ed.tags.indexOf(g) < 0) {
      if (S.ed.tags.length >= 10) {
        S.err = "A note can have up to 10 tags.";
        return false;
      }
      S.ed.tags.push(g);
      S.ed.tags.sort();
    }
    S.ed.typing = "";
    S.err = "";
    return true;
  }
  function dirty() {
    if (!S.ed) return false;
    if (!S.ed.id) return !!(S.ed.title.trim() || S.ed.body.trim() || S.ed.tags.length || S.ed.typing);
    var n = (S.notes || []).filter(function (x) { return x.id === S.ed.id; })[0];
    if (!n) return true;
    return n.title !== S.ed.title || n.body !== S.ed.body ||
      (n.tags || []).join() !== S.ed.tags.join() || !!n.pinned !== !!S.ed.pinned || !!S.ed.typing;
  }
  function tryCloseEd() {
    if (dirty() && !window.confirm("Discard unsaved changes?")) return;
    closeEd();
  }
  async function save() {
    if (S.busy) return;
    var d = S.ed;
    if (!d) return;
    if (d.typing && !addTag(d.typing)) { render('[data-f="tag"]'); return; }
    if (!d.title.trim() && !d.body.trim()) {
      S.err = "A note needs a title or text.";
      render('[data-f="title"]');
      return;
    }
    S.busy = true;
    S.err = "";
    try {
      var body = { title: d.title, body: d.body, pinned: !!d.pinned, tags: d.tags };
      if (d.id) await call("PUT", "/api/notes/" + d.id, body);
      else await call("POST", "/api/notes", body);
      S.ed = null;
      S.del = false;
      await load();
    } catch (e) {
      S.err = e.message;
      render('[data-f="title"]');
    } finally {
      S.busy = false;
    }
  }
  async function pinToggle(id) {
    if (S.busy) return;
    var n = (S.notes || []).filter(function (x) { return x.id === id; })[0];
    if (!n) return;
    S.busy = true;
    try {
      await call("PUT", "/api/notes/" + id, { pinned: !n.pinned });
      await load();
    } catch (e) {
      S.loadErr = e.message;
      render();
    } finally {
      S.busy = false;
    }
  }
  async function delNote() {
    if (S.busy || !S.ed || !S.ed.id) return;
    S.busy = true;
    try {
      await call("DELETE", "/api/notes/" + S.ed.id);
      S.ed = null;
      S.del = false;
      await load();
    } catch (e) {
      S.err = e.message;
      S.del = false;
      render();
    } finally {
      S.busy = false;
    }
  }
  async function addStandaloneTag() {
    if (S.busy) return;
    var name = cleanTag(S.mgrNew);
    if (!name) {
      S.mgrErr = "Type a tag name.";
      render('[data-f="mgr-new"]');
      return;
    }
    if (!TAG_OK.test(name)) {
      S.mgrErr = "A tag is one word of up to 32 letters, numbers, - or _.";
      render('[data-f="mgr-new"]');
      return;
    }
    S.busy = true;
    S.mgrErr = "";
    try {
      await call("POST", "/api/tags", { name: name });
      S.mgrNew = "";
      await load();
      if (S.mgr) render('[data-f="mgr-new"]');
    } catch (e) {
      S.mgrErr = e.message;
      render('[data-f="mgr-new"]');
    } finally {
      S.busy = false;
    }
  }
  async function saveRename(id) {
    if (S.busy) return;
    var name = cleanTag(S.renameVal);
    if (!name || !TAG_OK.test(name)) {
      S.mgrErr = "A tag is one word of up to 32 letters, numbers, - or _.";
      render('[data-f="rename"]');
      return;
    }
    var current = S.tags.filter(function (t) { return t.id === id; })[0];
    var other = S.tags.filter(function (t) { return t.name === name && t.id !== id; })[0];
    if (other) {
      S.mergeAsk = { id: id, from: current ? current.name : "", to: name, notes: current ? current.count : 0 };
      S.mgrErr = "";
      render();
      return;
    }
    await doRename(id, name);
  }
  async function doRename(id, name) {
    if (S.busy) return;
    S.busy = true;
    S.mgrErr = "";
    var oldName = (S.tags.filter(function (t) { return t.id === id; })[0] || {}).name;
    try {
      var res = await call("PUT", "/api/tags/" + id, { name: name });
      if (S.tag && (S.tag === oldName || S.tag === name)) S.tag = res.tag.name;
      S.renameId = null;
      S.renameVal = "";
      S.mergeAsk = null;
      await load();
      if (S.mgr) render();
    } catch (e) {
      S.mgrErr = e.message;
      render();
    } finally {
      S.busy = false;
    }
  }
  async function doDeleteTag(id) {
    if (S.busy) return;
    S.busy = true;
    S.mgrErr = "";
    var old = S.tags.filter(function (t) { return t.id === id; })[0];
    try {
      await call("DELETE", "/api/tags/" + id);
      if (old && S.tag === old.name) S.tag = "";
      S.delAsk = null;
      await load();
      if (S.mgr) render();
    } catch (e) {
      S.mgrErr = e.message;
      render();
    } finally {
      S.busy = false;
    }
  }

  root.addEventListener("click", function (ev) {
    var b = ev.target.closest("[data-act],[data-setcols]");
    if (!b || !root.contains(b)) {
      if (ev.target.matches && ev.target.matches(".notes-scrim")) {
        if (ev.target.dataset.scrim === "ed") tryCloseEd();
        else if (ev.target.dataset.scrim === "mgr") closeMgr();
      }
      return;
    }
    if (b.dataset.setcols) {
      S.cols = Number(b.dataset.setcols);
      writeCols(S.cols);
      render();
      return;
    }
    var a = b.dataset.act;
    var el = b.closest(".notes-card");
    var id = el ? Number(el.dataset.id) : null;
    var n = id != null ? (S.notes || []).filter(function (x) { return x.id === id; })[0] : null;
    if (a === "open") openEd(n);
    else if (a === "pin") pinToggle(id);
    else if (a === "tag" || a === "chip") {
      var tg = b.dataset.tag || "";
      S.tag = a === "chip" || S.tag !== tg ? tg : "";
      render();
    } else if (a === "clear") {
      S.q = "";
      S.tag = "";
      render(".notes-search input");
    } else if (a === "x") {
      S.q = "";
      render(".notes-search input");
    } else if (a === "new") openEd(null);
    else if (a === "cancel") tryCloseEd();
    else if (a === "save") save();
    else if (a === "untag") {
      S.ed.tags = S.ed.tags.filter(function (g) { return g !== b.dataset.tag; });
      S.err = "";
      render('[data-f="tag"]');
    } else if (a === "addtag") {
      addTag(b.dataset.tag);
      render('[data-f="tag"]');
    } else if (a === "del") {
      S.del = true;
      render('[data-act="del-no"]');
    } else if (a === "del-no") {
      S.del = false;
      render();
    } else if (a === "del-yes") delNote();
    else if (a === "manage") openMgr();
    else if (a === "mgr-done") closeMgr();
    else if (a === "tag-add") addStandaloneTag();
    else if (a === "rename") {
      S.renameId = Number(b.dataset.id);
      S.renameVal = b.dataset.name || "";
      S.mergeAsk = null;
      S.delAsk = null;
      S.mgrErr = "";
      render('[data-f="rename"]');
    } else if (a === "rename-cancel") {
      S.renameId = null;
      S.renameVal = "";
      S.mergeAsk = null;
      render();
    } else if (a === "rename-save") saveRename(Number(b.dataset.id));
    else if (a === "merge-yes") {
      var mid = Number(b.dataset.id);
      var ask = S.mergeAsk;
      if (ask && ask.id === mid) doRename(mid, ask.to);
    } else if (a === "merge-no") {
      S.mergeAsk = null;
      render('[data-f="rename"]');
    } else if (a === "tag-del") {
      S.delAsk = { id: Number(b.dataset.id), name: b.dataset.name, count: Number(b.dataset.count) || 0 };
      S.renameId = null;
      S.mergeAsk = null;
      render();
    } else if (a === "tag-del-no") {
      S.delAsk = null;
      render();
    } else if (a === "tag-del-yes") doDeleteTag(Number(b.dataset.id));
  });

  root.addEventListener("input", function (ev) {
    var t = ev.target;
    if (t.matches && t.matches(".notes-search input")) {
      S.q = t.value;
      var dyn = root.querySelector(".notes-dyn");
      var x = root.querySelector(".notes-x");
      if (dyn) dyn.innerHTML = resultsHtml();
      if (x) x.hidden = !S.q;
      return;
    }
    if (t.dataset && t.dataset.f === "mgr-new") { S.mgrNew = t.value; return; }
    if (t.dataset && t.dataset.f === "rename") { S.renameVal = t.value; return; }
    if (!S.ed || !t.dataset || !t.dataset.f) return;
    if (t.dataset.f === "pinned") S.ed.pinned = t.checked;
    else if (t.dataset.f === "tag") {
      if (/[,\s]$/.test(t.value) && t.value.trim()) {
        addTag(t.value.replace(/[,\s]+$/, ""));
        render('[data-f="tag"]');
      } else {
        S.ed.typing = t.value;
        var box = root.querySelector(".notes-tagbox");
        var old = root.querySelector(".notes-sugg");
        var tmp = document.createElement("div");
        tmp.innerHTML = editorHtml();
        var ns = tmp.querySelector(".notes-sugg");
        if (old && ns) old.replaceWith(ns);
        else if (old) old.remove();
        else if (ns && box) box.after(ns);
      }
    } else {
      S.ed[t.dataset.f] = t.value;
    }
  });

  root.addEventListener("change", function (ev) {
    if (S.ed && ev.target.dataset && ev.target.dataset.f === "pinned") {
      S.ed.pinned = ev.target.checked;
    }
  });

  document.addEventListener("keydown", function (ev) {
    var t = ev.target;
    var typing = t && /^(INPUT|TEXTAREA)$/.test(t.tagName);
    if (S.mgr) {
      if (ev.key === "Escape") {
        ev.preventDefault();
        if (S.mergeAsk) { S.mergeAsk = null; render(); }
        else if (S.delAsk) { S.delAsk = null; render(); }
        else if (S.renameId != null) { S.renameId = null; render(); }
        else closeMgr();
      } else if (t.dataset && t.dataset.f === "rename" && ev.key === "Enter") {
        ev.preventDefault();
        saveRename(Number(t.dataset.id));
      } else if (t.dataset && t.dataset.f === "mgr-new" && ev.key === "Enter") {
        ev.preventDefault();
        addStandaloneTag();
      }
      return;
    }
    if (S.ed) {
      if (ev.key === "Escape") { ev.preventDefault(); tryCloseEd(); }
      else if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); save(); }
      else if (t.dataset && t.dataset.f === "tag" && ev.key === "Enter") {
        ev.preventDefault();
        addTag(t.value);
        render('[data-f="tag"]');
      } else if (t.dataset && t.dataset.f === "tag" && ev.key === "Backspace" && !t.value && S.ed.tags.length) {
        S.ed.tags.pop();
        render('[data-f="tag"]');
      }
      return;
    }
    if (t && t.matches && t.matches(".notes-search input") && ev.key === "Escape") {
      S.q = "";
      render(".notes-search input");
      return;
    }
    if (typing || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    if (ev.key === "/") {
      ev.preventDefault();
      focusSel(".notes-search input");
    } else if (ev.key === "n" || ev.key === "N") {
      ev.preventDefault();
      openEd(null);
    } else if (ev.key === "Escape" && (S.q || S.tag)) {
      S.q = "";
      S.tag = "";
      render();
    }
  });

  window.addEventListener("pageshow", function (ev) { if (ev.persisted) load(); });
  render();
  load();
})();
"""

TASKS_JS = r"""
// Tasks: the Hummingbot and Duma lists, each with its own add row, a Done
// section, an optional due date and a WIP mark. Stored through /api/tasks in
// data/notes.db. Days are Philippine Time as typed, so the browser's zone
// cannot move a due date.
(function () {
  "use strict";
  var root = document.getElementById("tasksRoot");
  if (!root) return;
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  var esc = escapeHtml;
  var MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var LISTS = [{ key: "hummingbot", label: "Hummingbot" }, { key: "duma", label: "Duma" }];
  var ICO = ' viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">';
  var PLUS = '<svg' + ICO + '<path d="M12 5v14M5 12h14"/></svg>';
  var PENCIL = '<svg' + ICO + '<path d="M14.5 5.5l4 4L8 20H4v-4L14.5 5.5z"/><path d="M13 7l4 4"/></svg>';
  var TRASH = '<svg' + ICO + '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg>';
  var S = { tasks: null, editing: null, drafts: {}, openDone: {}, msg: "", msgKind: "" };

  function todayPht() {
    var parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Manila", year: "numeric", month: "2-digit", day: "2-digit",
    }).formatToParts(new Date());
    var o = {};
    parts.forEach(function (p) { o[p.type] = p.value; });
    return o.year + "-" + o.month + "-" + o.day;
  }
  function say(text, kind) { S.msg = text; S.msgKind = kind || ""; }
  function shortDate(day) {
    var p = day.split("-");
    return (+p[2]) + " " + MON[+p[1] - 1] + (p[0] !== todayPht().slice(0, 4) ? " " + p[0] : "");
  }
  function dueChip(task) {
    if (!task.due_date) return "";
    if (task.done) return '<span class="tasks-chip">' + esc(shortDate(task.due_date)) + "</span>";
    var today = todayPht();
    if (task.due_date < today) return '<span class="tasks-chip od">Overdue</span>';
    if (task.due_date === today) return '<span class="tasks-chip due">Today</span>';
    return '<span class="tasks-chip">' + esc(shortDate(task.due_date)) + "</span>";
  }
  async function api(method, path, body) {
    var res = await fetch(path, {
      method: method,
      headers: method === "GET" ? {} : { "Content-Type": "application/json" },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
    var data = null;
    try { data = await res.json(); } catch (e) { /* no body */ }
    if (!res.ok) throw new Error((data && data.error) || "Request failed (" + res.status + ")");
    return data;
  }
  async function load() {
    try {
      var data = await api("GET", "/api/tasks");
      S.tasks = data.tasks;
    } catch (e) {
      S.tasks = false;
    }
    render();
  }
  function of(list, done) {
    return S.tasks.filter(function (t) { return t.category === list && t.done === done; });
  }
  function editRow(task) {
    return '<li class="tasks-item"><form class="tasks-edit" data-id="' + task.id + '">' +
      '<label class="wide">Task<input class="te-title" maxlength="200" required value="' + esc(task.title) + '"></label>' +
      '<label>Due date<input class="te-due" type="date" value="' + esc(task.due_date || "") + '"></label>' +
      '<label>List<select class="te-cat">' + LISTS.map(function (l) {
        return '<option value="' + l.key + '"' + (l.key === task.category ? " selected" : "") + ">" + l.label + "</option>";
      }).join("") + "</select></label>" +
      '<div class="actions"><button class="tasks-btn primary" type="submit">Save task</button>' +
      '<button class="tasks-btn" type="button" data-act="cancel">Cancel</button></div></form></li>';
  }
  function wipMark(task) {
    var on = !!task.wip;
    var label = on ? "Clear WIP" : "Mark as WIP";
    return '<button type="button" class="tasks-wip' + (on ? " on" : "") +
      '" data-act="wip" data-id="' + task.id + '" aria-pressed="' + on +
      '" aria-label="' + label + '" title="' + label + '">WIP</button>';
  }
  function openRow(task) {
    if (S.editing === task.id) return editRow(task);
    return '<li class="tasks-item" data-id="' + task.id + '">' +
      '<label class="tasks-check"><input type="checkbox" data-act="tick" data-id="' + task.id + '"' +
      (task.done ? " checked" : "") + '><span class="tasks-title">' + esc(task.title) + "</span></label>" +
      dueChip(task) + wipMark(task) +
      '<span class="tasks-acts">' +
      '<button type="button" class="tasks-icon edit" data-act="edit" data-id="' + task.id +
      '" aria-label="Edit" title="Edit">' + PENCIL + '</button>' +
      '<button type="button" class="tasks-icon del" data-act="del" data-id="' + task.id +
      '" aria-label="Delete" title="Delete">' + TRASH + '</button></span></li>';
  }
  function doneRow(task) {
    return '<li class="tasks-item done">' +
      '<label class="tasks-check"><input type="checkbox" data-act="tick" data-id="' + task.id + '" checked>' +
      '<span class="tasks-title">' + esc(task.title) + "</span></label>" + dueChip(task) +
      '<span class="tasks-acts">' +
      '<button type="button" class="tasks-icon del" data-act="del" data-id="' + task.id +
      '" aria-label="Delete" title="Delete">' + TRASH + '</button></span></li>';
  }
  function listCard(list) {
    var open = of(list.key, false);
    var done = of(list.key, true);
    var head = '<div class="card-head"><div class="card-title">' + list.label + "</div>" +
      '<div class="card-sub">' + open.length + " open</div></div>";
    var add = '<form class="tasks-add" data-cat="' + list.key + '">' +
      '<input class="tasks-new" maxlength="200" autocomplete="off" aria-label="Add a ' + list.label +
      ' task" placeholder="Add a ' + list.label + ' task" value="' + esc(S.drafts[list.key] || "") + '">' +
      '<button class="tasks-icon add" type="submit" aria-label="Add" title="Add">' + PLUS + '</button></form>';
    var openHtml = open.length
      ? '<ul class="tasks-list">' + open.map(openRow).join("") + "</ul>"
      : '<p class="tasks-empty">Nothing open.</p>';
    var doneHtml = done.length
      ? '<details class="tasks-done"' + (S.openDone[list.key] ? " open" : "") + ' data-cat="' + list.key + '">' +
        "<summary>Done (" + done.length + ")</summary>" +
        '<ul class="tasks-list">' + done.map(doneRow).join("") + "</ul>" +
        '<button type="button" class="tasks-clear" data-act="clear" data-cat="' + list.key +
        '">Clear done</button></details>'
      : "";
    return '<div class="tasks-card" data-cat="' + list.key + '">' + head + add + openHtml + doneHtml + "</div>";
  }
  function render() {
    var body;
    if (S.tasks === null) body = '<div class="tasks-card"><p class="tasks-empty">Loading tasks…</p></div>';
    else if (S.tasks === false) body = '<div class="tasks-card"><p class="tasks-empty">Tasks are unavailable right now.</p></div>';
    else body = '<div class="tasks-wrap">' + LISTS.map(listCard).join("") + "</div>";
    root.innerHTML = '<div id="tasksMsg" class="tasks-msg' + (S.msgKind ? " " + S.msgKind : "") +
      '" role="status">' + esc(S.msg) + "</div>" + body;
  }
  function showMessage() {
    var el = document.getElementById("tasksMsg");
    if (el) el.className = "tasks-msg" + (S.msgKind ? " " + S.msgKind : "");
    if (el) el.textContent = S.msg;
  }
  async function write(method, path, body) {
    try {
      await api(method, path, body);
      say("");
      await load();
      return true;
    } catch (e) {
      say(e.message, "err");
      showMessage();
      return false;
    }
  }
  async function submitAdd(form) {
    var cat = form.dataset.cat;
    var input = form.querySelector(".tasks-new");
    var title = input.value.trim();
    if (!title) { say("Type a task first.", "err"); showMessage(); input.focus(); return; }
    S.drafts[cat] = "";
    var ok = await write("POST", "/api/tasks", { title: title, category: cat });
    if (!ok) S.drafts[cat] = input.value;
  }
  async function submitEdit(form) {
    var id = form.dataset.id;
    var due = form.querySelector(".te-due").value || null;
    var ok = await write("PUT", "/api/tasks/" + id, {
      title: form.querySelector(".te-title").value,
      due_date: due,
      category: form.querySelector(".te-cat").value,
    });
    if (!ok) return;
    S.editing = null;
    say("Task saved.", "ok");
    render();
  }
  root.addEventListener("submit", function (e) {
    e.preventDefault();
    var form = e.target;
    if (form.classList.contains("tasks-add")) submitAdd(form);
    else if (form.classList.contains("tasks-edit")) submitEdit(form);
  });
  root.addEventListener("toggle", function (e) {
    var details = e.target;
    if (details.classList && details.classList.contains("tasks-done")) {
      S.openDone[details.dataset.cat] = details.open;
    }
  }, true);
  root.addEventListener("click", async function (e) {
    var btn = e.target.closest("[data-act]");
    if (!btn) return;
    var act = btn.dataset.act;
    var id = btn.dataset.id;
    say("");
    showMessage();
    if (act === "tick") {
      await write("PUT", "/api/tasks/" + id, { done: btn.checked });
    } else if (act === "wip") {
      var next = btn.getAttribute("aria-pressed") !== "true";
      await write("PUT", "/api/tasks/" + id, { wip: next });
    } else if (act === "edit") {
      S.editing = Number(id);
      render();
      var field = root.querySelector(".tasks-edit .te-title");
      if (field) field.focus();
    } else if (act === "cancel") {
      S.editing = null;
      render();
    } else if (act === "del") {
      if (!window.confirm("Delete this task?")) return;
      S.editing = null;
      await write("DELETE", "/api/tasks/" + id);
    } else if (act === "clear") {
      var cat = btn.dataset.cat;
      if (!window.confirm("Delete the done tasks in this list?")) return;
      await write("DELETE", "/api/tasks/done?category=" + encodeURIComponent(cat));
    }
  });
  window.addEventListener("pageshow", function (ev) { if (ev.persisted) load(); });
  render();
  load();
})();
"""


def notes_page() -> bytes:
    main = (
        '<header class="head"><div><h1>Notes</h1>'
        "<p>Searchable notes saved on this server. This page cannot place, cancel, start or stop a trade.</p>"
        '</div></header><div id="notesRoot"><p class="notes-empty">Loading notes…</p></div>'
    )
    return document(
        "Notes · Hummingbot",
        "notes",
        main,
        refresh=False,
        extra_css=NOTES_CSS,
        extra_body="<script>" + NOTES_JS + "</script>",
    )


def tasks_page() -> bytes:
    main = (
        '<header class="head"><div><h1>Tasks</h1>'
        "<p>Hummingbot and Duma tasks saved on this server. This page cannot place, cancel, start or stop a trade.</p>"
        '</div></header><div id="tasksRoot"><p class="tasks-empty">Loading tasks…</p></div>'
    )
    return document(
        "Tasks · Hummingbot",
        "tasks",
        main,
        refresh=False,
        extra_css=TASKS_CSS,
        extra_body="<script>" + TASKS_JS + "</script>",
    )


def host_is_ours(host_header: object) -> bool:
    """IP addresses and localhost pass; any other host name is refused (DNS rebinding)."""
    host = str(host_header or "").strip().lower()
    if not host:
        return False
    if host.startswith("["):
        name, bracket, port = host[1:].partition("]")
        if not bracket or (port and not port.startswith(":")):
            return False
    else:
        try:
            ipaddress.ip_address(host)
            return True
        except ValueError:
            pass
        name = host.partition(":")[0]
    if not name:
        return False
    if name == "localhost":
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _api_family(path: str) -> str | None:
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and parts[0] == "api" and parts[1] in {"notes", "tags", "tasks"}:
        return parts[1]
    return None


def _api_call(method: str, path: str, query: dict, body: object) -> tuple[int, dict]:
    family = _api_family(path)
    if family == "notes":
        return notes_handle(method, path, body)
    if family == "tags":
        return tags_handle(method, path, body)
    return tasks_handle(method, path, query, body)


def reset_page_cache() -> None:
    """Clear page snapshots and in-flight flags (tests)."""
    with PAGE_CACHE_LOCK:
        for kind in PAGE_STATE:
            PAGE_STATE[kind] = {
                "rows": None,
                "accounts": None,
                "runs": None,
                "problem": "",
                "built_at": None,
                "building": False,
            }


def _run_page_refresh(kind: str) -> None:
    """Rebuild one page snapshot off the request path."""
    try:
        if kind == "dryruns":
            try:
                runs = build_dry_runs()
                problem = ""
            except Exception as exc:
                logger.warning("dry runs refresh failed: %s", type(exc).__name__)
                with PAGE_CACHE_LOCK:
                    if PAGE_STATE["dryruns"]["runs"] is not None:
                        return
                runs, problem = {}, "The dry runs could not be loaded."
            with PAGE_CACHE_LOCK:
                PAGE_STATE["dryruns"]["runs"] = runs
                PAGE_STATE["dryruns"]["problem"] = problem
                PAGE_STATE["dryruns"]["built_at"] = time.monotonic()
            return
        if kind == "dashboard":
            try:
                rows, _note = build_rows()
                problem = ""
            except Exception as exc:
                logger.warning("dashboard refresh failed: %s", type(exc).__name__)
                with PAGE_CACHE_LOCK:
                    if PAGE_STATE["dashboard"]["rows"] is not None:
                        return
                rows, problem = [], "The list could not be loaded."
            with PAGE_CACHE_LOCK:
                PAGE_STATE["dashboard"]["rows"] = rows
                PAGE_STATE["dashboard"]["problem"] = problem
                PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
            return
        try:
            accounts, _note = build_accounts()
            problem = ""
        except Exception as exc:
            logger.warning("accounts refresh failed: %s", type(exc).__name__)
            with PAGE_CACHE_LOCK:
                if PAGE_STATE["accounts"]["accounts"] is not None:
                    return
            accounts, problem = [], "The accounts list could not be loaded."
        with PAGE_CACHE_LOCK:
            PAGE_STATE["accounts"]["accounts"] = accounts
            PAGE_STATE["accounts"]["problem"] = problem
            PAGE_STATE["accounts"]["built_at"] = time.monotonic()
    finally:
        with PAGE_CACHE_LOCK:
            PAGE_STATE[kind]["building"] = False


def schedule_page_refresh(kind: str, force: bool = False) -> None:
    """Start a background rebuild when the snapshot is missing or older than PAGE_REFRESH_TTL."""
    with PAGE_CACHE_LOCK:
        state = PAGE_STATE[kind]
        if state["building"]:
            return
        built_at = state["built_at"]
        if (
            not force
            and built_at is not None
            and time.monotonic() - built_at < PAGE_REFRESH_TTL
        ):
            return
        state["building"] = True
    threading.Thread(
        target=_run_page_refresh,
        args=(kind,),
        daemon=True,
        name=f"page-refresh-{kind}",
    ).start()


def loading_page(current: str, title: str, heading: str, message: str, tabs: str = "") -> bytes:
    """Immediate shell while the first background snapshot is still building."""
    main = (
        f'<header class="head"><div><h1>{html.escape(heading)}</h1>'
        f"<p>{html.escape(message)}</p></div></header>"
    )
    # Short refresh so the first visit picks up the snapshot without a full wait.
    body = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="2">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{PAGE_STYLE}</style>
</head>
<body class="shell">
{rail_nav(current)}
<main class="main">
{tabs}
{main}
</main>
</body>
</html>
"""
    return body.encode()


def server_stats_snapshot() -> dict:
    with SERVER_STATS_LOCK:
        return {"read_ms": SERVER_STATS["read_ms"], "readings": SERVER_STATS["readings"]}


def serve_server_stats() -> bytes:
    """The server row alone, from the last background reading; the page swaps it in each minute."""
    return server_stats_row(server_stats_snapshot()).encode()


def serve_dashboard() -> bytes:
    """Last known Dashboard HTML at once; a visit schedules the Dashboard, Accounts and Dry Runs
    snapshots' refreshes, and the server row shows the background thread's last reading."""
    schedule_page_refresh("dashboard")
    schedule_page_refresh("accounts")
    schedule_page_refresh("dryruns")
    with PAGE_CACHE_LOCK:
        rows = PAGE_STATE["dashboard"]["rows"]
        problem = PAGE_STATE["dashboard"]["problem"]
        built_at = PAGE_STATE["dashboard"]["built_at"]
        accounts = PAGE_STATE["accounts"]["accounts"]
        accounts_problem = PAGE_STATE["accounts"]["problem"]
        dry_runs = PAGE_STATE["dryruns"]["runs"]
        dry_problem = PAGE_STATE["dryruns"]["problem"]
        dry_built_at = PAGE_STATE["dryruns"]["built_at"]
    if rows is None and not problem:
        return loading_page(
            "dashboard",
            "Dashboard · Hummingbot",
            "Dashboard",
            "Loading bot data…",
        )
    return page(
        rows or [],
        accounts,
        problem=problem,
        accounts_problem=accounts_problem,
        built_at=built_at,
        dry_runs=dry_runs,
        dry_problem=dry_problem,
        dry_built_at=dry_built_at,
        server_stats=server_stats_snapshot(),
        inventory=load_inventory(),
    )


def serve_type(slug: str) -> bytes:
    """Last known bot type page HTML at once, from the Dashboard snapshot."""
    schedule_page_refresh("dashboard")
    with PAGE_CACHE_LOCK:
        rows = PAGE_STATE["dashboard"]["rows"]
        problem = PAGE_STATE["dashboard"]["problem"]
        built_at = PAGE_STATE["dashboard"]["built_at"]
    name = BOT_TYPE_NAMES.get(slug, UNLABELED_NAME)
    if rows is None and not problem:
        return loading_page(
            "bots",
            f"{name} · Hummingbot",
            name,
            "Loading bot data…",
            tabs=type_tabs(slug),
        )
    top = ""
    if slug == SPOT_XEMM_SLUG:
        top = leftover_summary(load_inventory())
    elif slug in CHIP_PAGES:
        top = page_chips(slug)
    return type_page(slug, rows or [], problem, built_at=built_at, top=top)


def serve_accounts() -> bytes:
    """Last known Accounts HTML at once; bridge work stays in the background."""
    schedule_page_refresh("accounts")
    with PAGE_CACHE_LOCK:
        accounts = PAGE_STATE["accounts"]["accounts"]
        problem = PAGE_STATE["accounts"]["problem"]
        built_at = PAGE_STATE["accounts"]["built_at"]
    if accounts is None and not problem:
        return loading_page(
            "accounts",
            "Accounts · Hummingbot",
            "Accounts",
            "Loading account balances…",
        )
    return accounts_page(accounts or [], problem, built_at=built_at)


def serve_dry_run(slug: str) -> bytes:
    """Last known Dry Runs snapshot at once; the practice box and candle reads stay in the background."""
    schedule_page_refresh("dryruns")
    with PAGE_CACHE_LOCK:
        runs = PAGE_STATE["dryruns"]["runs"]
        problem = PAGE_STATE["dryruns"]["problem"]
        built_at = PAGE_STATE["dryruns"]["built_at"]
    name = STRATEGY_LAB_NAME if slug == STRATEGY_LAB_SLUG else dry_run_page_name(slug)
    if runs is None and not problem:
        return loading_page(
            "dryruns",
            f"{name} · Hummingbot",
            name,
            "Loading the dry run…",
            tabs=dry_run_tabs(slug),
        )
    if slug == STRATEGY_LAB_SLUG:
        return strategy_lab_page(runs or {}, problem=problem, built_at=built_at)
    return dry_run_page(slug, runs or {}, problem=problem, built_at=built_at)


def scanner_signal_size(query: dict) -> int:
    """The asked signals page size, or the default when the query names none of the three."""
    try:
        asked = int((query.get("signals") or [""])[0])
    except ValueError:
        asked = 0
    return asked if asked in SCANNER_SIGNAL_PAGE_SIZES else SCANNER_SIGNAL_PAGE_DEFAULT


def scanner_signal_page(query: dict) -> int:
    """The asked signals page number, at least 1; the signals part clamps it to the last page."""
    try:
        page = int((query.get("page") or ["1"])[0])
    except ValueError:
        page = 1
    return max(1, page)


def scanner_strategy_query(query: dict) -> str:
    value = (query.get("strategy") or [""])[0]
    text = value.strip().lower() if isinstance(value, str) else ""
    return text if SCANNER_ID_RE.match(text) else ""


def scanner_pair_query(query: dict) -> str:
    value = (query.get("pair") or [""])[0]
    return (dry_run_pair_text(value) or "") if isinstance(value, str) else ""


def serve_scanner(
    signals_size: int | None = None,
    signals_page: int | None = None,
    strategy_filter: str = "",
    pair_filter: str = "",
) -> bytes:
    """Last known Dry Runs snapshot's Scanner part at once; the file reads stay in the
    background. The query string picks the signals page size and page, as links the page itself
    carries, so paging works without a script and survives the page's refresh."""
    schedule_page_refresh("dryruns")
    with PAGE_CACHE_LOCK:
        runs = PAGE_STATE["dryruns"]["runs"]
        problem = PAGE_STATE["dryruns"]["problem"]
        built_at = PAGE_STATE["dryruns"]["built_at"]
    if runs is None and not problem:
        return loading_page(
            "dryruns",
            f"{SCANNER_NAME} · Hummingbot",
            SCANNER_NAME,
            "Loading the scanner…",
            tabs=dry_run_tabs(SCANNER_SLUG),
        )
    return scanner_page(
        runs or {},
        problem=problem,
        built_at=built_at,
        signals_size=signals_size or SCANNER_SIGNAL_PAGE_DEFAULT,
        signals_page=signals_page or 1,
        strategy_filter=strategy_filter,
        pair_filter=pair_filter,
    )


TYPE_PATHS = {"/" + slug: slug for slug, _name in BOT_TYPES}
TYPE_PATHS["/" + UNLABELED_SLUG] = UNLABELED_SLUG


class Handler(BaseHTTPRequestHandler):
    def _check_host(self) -> bool:
        """Refuse a host name that is not an IP address or localhost on every route."""
        if host_is_ours(self.headers.get("Host")):
            return True
        self._read_body()
        self._send_json(
            {"error": "unknown host name: open the page by its address or localhost"},
            status=403,
        )
        return False

    def _declares_json(self) -> bool:
        raw = self.headers.get("Content-Type") or ""
        ctype = raw.split(";")[0].strip().lower()
        return ctype == "application/json"

    def _read_body(self) -> bytes:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            return b""
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, payload: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_api_get(self, path: str) -> bool:
        if _api_family(path) is None:
            return False
        query = parse_qs(urlsplit(self.path).query)
        status, payload = _api_call("GET", path, query, None)
        self._send_json(payload, status=status)
        return True

    def do_GET(self):
        if not self._check_host():
            return
        path = url_path(self.path)
        if path in {"/", "/index.html", "/dashboard"}:
            self._send_html(serve_dashboard())
            return
        if path == SERVER_STATS_PATH:
            self._send_html(serve_server_stats())
            return
        if path == "/accounts":
            self._send_html(serve_accounts())
            return
        if path == "/notes":
            self._send_html(notes_page())
            return
        if path == "/tasks":
            self._send_html(tasks_page())
            return
        if path == LEFTOVERS_PATH:
            self._send_html(leftovers_page(load_inventory()))
            return
        if path == RUNS_PATH:
            self._send_html(runs_page(load_spot_xemm_runs(), load_inventory()))
            return
        if path == SPOT_SCANNER_PATH:
            self._send_html(spot_scanner_page(load_spot_scanner()))
            return
        if path == PERP_SCANNER_PATH:
            self._send_html(perp_scanner_page(load_perp_scanner()))
            return
        if path == PERP_POSITIONS_PATH:
            self._send_html(perp_positions_page(load_perp_book()))
            return
        if path in TYPE_PATHS:
            self._send_html(serve_type(TYPE_PATHS[path]))
            return
        if path == SCANNER_PATH:
            query = parse_qs(urlsplit(self.path).query)
            self._send_html(
                serve_scanner(
                    signals_size=scanner_signal_size(query),
                    signals_page=scanner_signal_page(query),
                    strategy_filter=scanner_strategy_query(query),
                    pair_filter=scanner_pair_query(query),
                )
            )
            return
        if path in DRY_RUN_PATHS:
            self._send_html(serve_dry_run(DRY_RUN_PATHS[path]))
            return
        if path == STRATEGY_LAB_PATH:
            self._send_html(serve_dry_run(STRATEGY_LAB_SLUG))
            return
        if path in STRATEGY_LAB_PATHS:
            self._send_html(serve_dry_run(STRATEGY_LAB_PATHS[path]))
            return
        if self._serve_api_get(path):
            return
        self.send_error(404)

    def _handle_write(self, method: str) -> None:
        if not self._check_host():
            return
        path = url_path(self.path)
        family = _api_family(path)
        if family is None:
            self._read_body()
            self._send_json({"error": "method not allowed"}, status=405)
            return
        if not self._declares_json():
            self._read_body()
            self._send_json({"error": "send Content-Type: application/json"}, status=415)
            return
        raw = self._read_body()
        body = None
        if method != "DELETE" and raw:
            try:
                body = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json({"error": "body is not valid JSON"}, status=400)
                return
        query = parse_qs(urlsplit(self.path).query)
        try:
            status, payload = _api_call(method, path, query, body)
        except Exception:
            logger.exception("%s request failed: %s %s", family, method, path)
            status, payload = 500, {"error": "%s unavailable" % family}
        self._send_json(payload, status=status)

    def do_POST(self):
        self._handle_write("POST")

    def do_PUT(self):
        self._handle_write("PUT")

    def do_DELETE(self):
        self._handle_write("DELETE")

    def do_HEAD(self):
        if not self._check_host():
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def log_message(self, fmt, *args):
        message = fmt % args
        if any(word in message.lower() for word in SECRET_WORDS):
            return
        super().log_message("%s", message[:200])


def url_path(target: str) -> str:
    return target.split("?", 1)[0]


def main() -> None:
    if HOST != "127.0.0.1":
        raise SystemExit("This page must stay on localhost.")
    # Warm the Dashboard's snapshots so the first browser hit is already served from memory.
    schedule_page_refresh("dashboard", force=True)
    schedule_page_refresh("accounts", force=True)
    schedule_page_refresh("dryruns", force=True)
    start_server_stats_thread()
    start_notes_backup_thread()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"listening http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
