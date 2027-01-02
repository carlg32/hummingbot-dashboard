"""Tests for the bot page.

Intents:
- HUD-3 spec, built as HUD-4: each running bot with data gets one vertical card, and
  running bots with no data are listed by name in one Bots on Standby card.
- HUD-6: the style reads Spot XEMM or Perps XEMM, a stopped bot's pill reads
  "Bot has stopped", each venue sits on the same row as its pair, and hb1's card
  shows both XEMM venues (GRVT and Lighter) even after a one-off check ran later.
- Trade style as title: hb1 and hummingbot are container names and Perps XEMM and
  Spot XEMM are trade styles, so each card is titled by its trade style and shows its
  container name at the bottom, below Script. A card with no style label is titled
  "Trade style not labeled" rather than reusing the container name.
- HUD-12 plan, built as HUD-13: each card with a strategy shows P&L, volume and fills
  in a Trading strip under its title, worked out from the strategy's recorded fills
  (plus later one-off runs), since its first order, read-only and cached.
- HUD-17 plan, built as HUD-19: each card with a strategy shows its Balances under
  Trading, one row per strategy venue with every non-zero asset the host bridge reads
  from the exchange, cached for ten minutes per container, with the bridge's password
  on stdin only and never on the page.
- HUD-22: Phase sits above Trading, Balances sits below Venues, amounts show two
  decimals, and only pair base/quote assets are listed (Spot XEMM: USOL, USDC, USDT,
  SOL — not USD1 or WLFI).
- HUD-24: a left rail labels Dashboard and Accounts; `/` opens Dashboard with today's
  bot cards unchanged; Accounts lists every connector the bridge decrypted (Binance,
  Hyperliquid, GRVT, Lighter, and the rest) with all non-zero balances, not only pair
  assets; on a narrow viewport the rail is a top bar.
- HUD-26: Accounts drops each card's From section, charts balances as an inline SVG pie
  with a legend that hides under-$1 USDT equivalents, shows a prominent USDT total per
  card and a Total Balance at the top, prices stables at $1 and other assets at the
  latest bot fill in a stable quote, and turns the left rail's Dashboard and Accounts
  labels into larger icon links that keep accessible names.
- HUD-54: Vault (and other) account cards price non-stable holdings such as BTC from the
  local Hummingbot API market rate when no bot fill exists, include every asset worth more
  than $1 in the pie, legend, card total and page Total Balance, and name assets that still
  have no price source instead of guessing.
- HUD-27: page requests serve the last known Dashboard/Accounts snapshot at once with
  a background refresh and an age caption; a container whose bridge keeps failing is
  not retried until the backoff elapses, and last good balances are kept.
- HUD-29 / HUD-33: runs that share a settings file are no longer added together. Each
  card's Trading strip shows its newest run from the run review's run-summary.json
  files, grouped by container and settings, as "Run 2 · since Dec 13, 9:32 PM" with
  that file's P&L, volume, fills and duration text; every finished run sits in an All
  Runs disclosure (latest included), shown whenever the card has at least one summary;
  fills after the newest run ended show as "Run N+1 (live, not reviewed)" with blank
  duration, counted from every trade file in the container's data folder by time; a
  card with no summary keeps today's numbers and says "Run # not set" with no All Runs
  link; a null P&L/volume/fills reads "not read"; a null or missing duration is blank;
  a bad JSON or unknown schema file is skipped and logged.
- HUD-31: FundingPayment timestamps stored as milliseconds / 1e6 (hb1) still count
  inside the trading window, so a perps card with no run summary matches the review
  net P&L; millisecond rows stay as written, and payments before the first order stay
  out in each unit.
- HUD-45 fixes 2-4: Accounts lists every connector key file the bridge's password-free
  connectors command reports and marks key files missing from balances Unavailable;
  a strategy venue with no key file says No keys on this host, one whose exchange
  refused it still says Unavailable, and one with nothing non-zero says no balance.
- HUD-57 captain's ask (HUD-58 plan): label rows show a shortened wallet address
  beside the wallet app on Accounts cards and Dashboard venue cells, keep email above
  when both are set, and never show a malformed or key-shaped address.
- HUD-52 follow-up: a cold Accounts build waits on every container's bridge balances
  and connector files, so balance sweeps run with bounded concurrency across containers
  and the password-free connectors listing does not queue behind them.
- HUD-64 captain's ask: each label's fund type, test or prod as labelctl.py stores it in
  fund_type, shows as a chip on Accounts cards and Dashboard venue cells, test and prod
  in different colors; a blank fund type shows no chip, and Balances rows stay chip-free.
- HUD-67 captain's ask: BTC amounts show five decimals instead of two (a KuCoin vault's
  BTC under 0.01 read 0.01, nearly doubling its dollar value), and USDT values and totals
  come from the unrounded amount, not the shown one.
- HUD-71 captain's choice (port live edits 1 to 3): an `evm` label network shows the
  multi-chain chip; one-off `*_once.sqlite` trade files are not a live run; and an
  Accounts build refreshes wallet balances in a background thread at most once per
  window, runs walletbal.py in its own process group with a timeout that kills the
  group, restores the ACL mask as the file owner with `m::rw`, and logs failures.
- HUD-74 captain's ask: on Accounts, each Bot section card whose connector is in a live
  strategy (bot program running in its container) shows a green filled dot with that
  container's name at the top right, such as hb2 on Bitget and Bybit while Spot XEMM
  runs; a stopped bot, a standby container, keys without a live strategy, and Vault
  cards show no mark.
- Separate spot and perps bots on Accounts: bot-purpose cards split into Spot and Perps
  groups by connector market (`_perpetual` is perps, otherwise spot); Vault stays its
  own group; empty groups are omitted.
- HUD-80 captain's ask (approved on HUD-81): each of Perps XEMM, Spot XEMM, Arbitrage,
  Market Making and Perps Directional has its own page of today's bot cards unchanged,
  typed from the labels file's style ignoring case (Directional reads Perps Directional;
  anything else is untyped at /unlabeled). Dashboard is stats only: Total Balance and
  account count equal to Accounts with Spot, Perps and Vault splits, and five P&L tiles
  linking to their pages using each bot's latest run P&L, skipping and counting runs whose
  P&L was not read; an Unlabeled strip shows only when an untyped bot exists. Navigation is
  one Bots rail icon with named type tabs.
- Remove the KuCoin cards from Accounts: no KuCoin card in any section, and the Total
  Balance, Connected count and Dashboard account tiles leave KuCoin out and still agree.
- Port the live perps one-off rule: a card without a run summary still counts later
  perps one-off runs (perp_*_once.py close-outs), but no longer counts spot one-off runs
  (spot_market_once.py seeds and leftover sells), which move inventory, not the strategy.
- HUD-87 captain's ask (approved on HUD-88, no sign-in): the rail gains Notes (/notes)
  and Tasks (/tasks) after Accounts behind a thin divider, with cg-dashboard's icons, on
  every page and the phone top bar. Tasks has two fixed cards, Hummingbot then Duma, with
  open count, an add row that clears, dated tasks earliest first then undated newest
  first, Overdue/Today/date chips by Manila date, a WIP toggle, Edit, Delete confirm, and
  a Done section with Clear done. Notes is one grid with live word and #tag search, the
  / key, tag chips, Manage tags (add, rename, merge, delete), New note on n, title/body/
  tags/pin, Ctrl+Enter save, Escape asking before dropping edits, Pinned and Others, and
  a remembered 2/4 column switch. Notes, tags, note_tags and tasks live in data/notes.db
  beside server.py (path changeable in tests), mode 600, with a daily Manila-date backup
  keeping 14. Only /api/notes, /api/tags and /api/tasks take POST/PUT/DELETE with
  Content-Type: application/json (else 415); other writes stay 405; a host name other
  than an IP or localhost gets 403 on every route; JSON answers are no-store. Notes and
  Tasks do not meta-refresh, and no sign-in is added.
- HUD-92 captain's ask: Bots gains BTC Spot Directional the same way as the five types,
  after Perps Directional: its own tab and page at /btc-spot-directional, typed from the
  labels file's style ignoring case, and a Dashboard P&L tile like the others (bot count,
  P&L, link to its page).
- One venue on BTC Spot Directional cards: such a bot trades one pair on one venue, so its
  card drops the second venue and second Balance row that its controller's price-feed
  connector added, and its balance shows BTC and/or USDT. Other types keep every leg.
- BTC Spot Directional card plan: /btc-spot-directional renders one full-width card
  with daily BTC-USDT candles (30D default, 90D/1Y remembered in localStorage), round-mode
  sell band, buy-back line, whole-number line, open-lot and closed-trade markers, BTC price
  now with change since the daily open, Start capital = starting_btc x the price when the bot
  first started, which never moves, a P&L tile as balances now minus start capital (also in
  the page header and the Dashboard tile), BTC and USDT balances with values and allocation, state
  tiles (round mode, sold slices, loss stop, activity), mode chips, a Halted banner, a
  Real orders or Dry run chip, Script and Container; Phase, Run, All Runs, Duration and the
  Venues table leave this card only. Candles come from the local API with Binance public
  klines fallback, cached ten minutes; missing state or candles cost only their part.
- HUD-104 captain's ask (approved plan HUD-103): /spot-xemm shows a Runs strip below the
  leftovers strip even when leftover numbers are unavailable, and /spot-xemm/runs lists
  one table (Run, Date, Net P&L, Pair, Venues, Volume) newest first from schema 1
  Spot XEMM run summaries, with money format, not-read values, pair halves shown once,
  venue names, escaped values and bad files skipped and logged once.
- Dry Runs captain's ask: a Dry Runs rail icon right after Bots (current on both its pages,
  opening Session Breakout until the Scanner ask below), two named tabs at /dry-runs/session-breakout and
  /dry-runs/squeeze-breakout, and read-only full-width cards in the BTC Spot Directional
  layout: container and bot state, a Paper chip and never Real orders, Binance perps
  SOL-USDT, daily candles from Binance public klines only (30D default, 90D, 1Y remembered),
  Chart unavailable right now on failure, price now against the 8:00 AM Manila open, Start
  capital, P&L (No closed trade yet, plus a labelled unrealized figure with entry and price
  used) and position tiles, the deadline in Manila time, the entry marked with no sell bands
  or buy-back lines, and Script and Container. Session Breakout reads its schema 1 state.json
  and events.jsonl and says the dry-run file was not read when it cannot. The pages only pull
  files and ask Docker for state.
- Dry Runs second captain's ask: three more paper tabs shown the same way, AMD Po3 at
  /dry-runs/amd-po3, Adaptive Volatility Trend at /dry-runs/adaptive-volatility-trend and
  Kalman SuperTrend Sentinel at /dry-runs/kalman-supertrend, each reading state.json and
  events.jsonl under home/team/hummingbot/<name>/data/dry_run/<name>/v1/ in the practice box.
  A run says Dry run has not started until its state.json exists and then picks it up by
  itself, and a missing folder or field does not break the page. Squeeze Breakout, whose
  paper run in hb-squeeze-breakout started at 12:37 AM Manila on Dec 25, shows its real state.
- Scanner captain's ask: a Scanner tab first in Dry Runs at /dry-runs/scanner, which the Dry Runs
  icon opens instead of Session Breakout; the five strategy tabs and their addresses stay. The page
  only displays, top to bottom: a status line (running, stopped or data too old, last check, coins
  watched, open trades, long vs short), a coins by five strategies grid whose cells each read one
  state in words and colour (Off, Quiet, Forming, Long open, Short open, Skipped), progress to 30
  closed trades per switched-on strategy, and the latest signals newest first (time, coin,
  strategy, side, opened or skipped, reason). Until its status.json exists it says Scanner not
  started yet with the layout and one line per part, and never sample data; missing, partial or
  old files show a plain message. It reads status.json and signals.jsonl from
  home/team/hummingbot/scanner/data/dry_run/scanner/v1/ the same read-only way as the paper runs.
- Dashboard rows captain's ask: below P&L by bot type the Dashboard gains a Dry Runs row marked
  as paper money, one tile per paper run (state, paper P&L after costs, closed trades of 30,
  open position, time left of its 7 days when it reads safely) opening its tab, with the heading
  opening Dry Runs and none of it counted in Total Balance, Accounts or P&L by bot type; and a
  server stats row (memory available, CPU busy and load of 12 cores, disk free, the practice box's memory of its limit and disk free, containers running and unhealthy
  or restarting, uptime and a restart needed note) with OK, Watch and Act words at limits kept
  in one place, read in the background about once a minute, refreshed without reloading the
  page with its last read time, and not available for a failed or old reading.
- Bot-count cards captain's ask: the Dashboard at / loses its Running, With data and On standby
  cards and any wording about those counts, so Total Balance and Accounts sit right under the
  title with no gap; the rest of the page stays, and other pages keep their own small cards.
- Perps XEMM pages captain's ask: /perps-xemm gains a Scanner strip and, right under it, a Profit and
  positions strip in the Spot XEMM style. /perps-xemm/scanner reads only the perp scanner's
  corridors.json: last scan, coins, exchanges, routes screened and passing; Scanner stopped or late
  after 10 minutes with the last scan time; passing routes best first against the required edge from
  the file's settings; funding per 8 h as you pay or you receive, shown but not subtracted; failed
  routes in a closed section in plain words; no estimated $ per day. /perps-xemm/positions judges each
  recorded perp run's trade by its real total, netting the run's trade file with conf_perp_close_*
  files by container, exchange and pair in time order so a close counts once: JELLYJELLY on hb4 is
  Closed later near -$0.43, STRN on hb4 matches its -0.1626, the BNB runs on hb1 leave nothing open,
  and early SOL files with no run summary are left out. Price now, Leverage, Distance to liquidation
  and Last checked read not available, never 0, and open positions say they come from trade records,
  not confirmed on the exchange. Display only.
- Scanner v1 removal captain's ask (Dec 26): Dry Runs drops scanner v1 completely, its data and
  its functionality, so only v2 (the latest) shows: no v1 card on the Scanner tab, no v1 Scanner
  section on any strategy tab, no #scanner-v1 link, and nothing that reads or serves v1's records,
  while v2 still updates. Widened the same day: Session Breakout, Squeeze Breakout and Kalman
  SuperTrend drop their own v1 paper runs too, so only their v2 shows and nothing reads their v1
  records or containers; AMD Po3 and Adaptive Volatility Trend, which have no v2, keep their v1.
- Rail and Start Balance captain's asks (Dec 27): the rail hides the Bots, Dry Runs and Accounts
  icons on the Dashboard and shows them only on a Bots, Dry Runs or Accounts page, all three
  together there, in place of the remembered click-to-reveal; Notes and Tasks pages leave them out
  too. The Dashboard's Start Balance card shows its figure without the Current balance and
  BTC Spot / Spot XEMM lines under it.
- HUD-151 captain's ask: Accounts values every held asset at a current market price, with the
  latest bot fill only as a fallback when no market quote exists; P&L and balances use the same
  BTC market price so Start Balance stays fixed while P&L moves; and each account card shows its
  real exchange or chain read age and the price source used.
- Open Trades chart captain's ask (Dec 30): on each strategy tab the chart under an open trade's
  coin gains 1H and 4H timeframes beside Daily and always opens on 1H, with ranges 1D, 3D, 7D and
  30D in place of 30D, 90D and 1Y. Its header, axis labels, tooltips and aria-labels name the
  timeframe, every timeframe and range combination draws, the candles come from the snapshot's
  cached Binance public klines (a failed 1H or 4H fetch says Chart unavailable right now, never
  padded candles), a stale 90D or 1Y browser value cannot blank it, and the Scanner tab's chart
  stays daily.
"""

import copy
import html
import http.client
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import server

WALLET = "openbot. Wallet not connected."
_RUNS_FOLDER = tempfile.TemporaryDirectory()


def setUpModule():
    # On the dashboard host the real cabinet holds hb1's run summaries; tests that build
    # pages must never pick them up, so every test starts from an empty runs folder.
    patcher = mock.patch.object(server, "RUNS_ROOT", Path(_RUNS_FOLDER.name) / "none")
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)
    labels_patcher = mock.patch.object(
        server, "ACCOUNT_LABELS_PATH", Path(_RUNS_FOLDER.name) / "none-account-labels.yml"
    )
    labels_patcher.start()
    unittest.addModuleCleanup(labels_patcher.stop)
    # WALLET_BALANCES_PATH is fixed at import from the real labels path, so patching
    # ACCOUNT_LABELS_PATH alone would still read the host's wallet-balances.json.
    wallet_patcher = mock.patch.object(
        server, "WALLET_BALANCES_PATH", Path(_RUNS_FOLDER.name) / "none-wallet-balances.json"
    )
    wallet_patcher.start()
    unittest.addModuleCleanup(wallet_patcher.stop)
    # The host's real tracker files must never reach a test page either.
    for name in ("INVENTORY_PNL_PATH", "INVENTORY_HISTORY_PATH"):
        tracker_patcher = mock.patch.object(server, name, Path(_RUNS_FOLDER.name) / f"none-{name}")
        tracker_patcher.start()
        unittest.addModuleCleanup(tracker_patcher.stop)
    scanner_patcher = mock.patch.object(server, "SPOT_SCANNER_FILE", Path(_RUNS_FOLDER.name) / "none-corridors.json")
    scanner_patcher.start()
    unittest.addModuleCleanup(scanner_patcher.stop)
    perp_scanner_patcher = mock.patch.object(
        server, "PERP_SCANNER_FILE", Path(_RUNS_FOLDER.name) / "none-perp-corridors.json"
    )
    perp_scanner_patcher.start()
    unittest.addModuleCleanup(perp_scanner_patcher.stop)
    unittest.addModuleCleanup(_RUNS_FOLDER.cleanup)


def make_row(name, phase="Unlabeled", style="Unlabeled", legs=(), script="", note="", trading=None, balances=None):
    return {
        "bot": name,
        "running": "running",
        "phase": phase,
        "style": style,
        "legs": [{"venue": venue, "account": account, "pair": pair} for venue, account, pair in legs],
        "wallet": WALLET,
        "script": script,
        "note": note,
        "trading": trading,
        "balances": balances,
    }


def direct_handler(path, send_html):
    """Handler for a direct do_GET call, with the Host header a real request carries."""
    handler = server.Handler.__new__(server.Handler)
    handler.path = path
    handler.headers = {"Host": "127.0.0.1:8091"}
    handler.log_error = lambda *args: None
    handler._send_html = send_html
    return handler


class PageParser(HTMLParser):
    """Reads each card's title, container name, section headings in page order, status
    pill and venue/pair rows, and the standby names."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.standby_names = []
        self.stack = []
        self.text_target = None
        self.dt_text = ""
        self.dt_label = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        self.stack.append((tag, classes, attributes))
        if tag == "article" and "card" in classes:
            self.cards.append({
                "title": "", "container": "", "headings": [], "pill": "", "rows": [],
                "style": attributes.get("data-style"),
                "trade": {
                    "heading": "", "run": "", "nums": {}, "note": "",
                    "all_runs_link": "", "all_runs_columns": [], "all_runs": [],
                },
                "balances": {"heading": "", "rows": [], "note": ""},
            })
        card = self.cards[-1] if self.cards and self.inside("article") else None
        if card is not None and tag == "div" and "bal-row" in classes:
            card["balances"]["rows"].append(["", ""])
        if card is not None and tag == "tr" and self.inside("tbody") and self.inside_class("details", "all-runs"):
            card["trade"]["all_runs"].append({"run": "", "meta": "", "cells": []})
        if card is not None and tag == "td" and self.inside_class("details", "all-runs"):
            card["trade"]["all_runs"][-1]["cells"].append("")
        if card is not None and tag == "th" and self.inside("thead") and self.inside_class("details", "all-runs"):
            card["trade"]["all_runs_columns"].append("")
        if card is not None and tag == "h2":
            self.text_target = (card, "title")
        elif card is not None and tag == "h3":
            card["headings"].append("")
            self.text_target = (card, "headings")
        elif tag == "dt":
            self.dt_text = ""
        elif card is not None and tag == "code" and self.inside_class("section", "ctr"):
            self.text_target = (card, "container")
        elif card is not None and tag == "span" and "pill" in classes:
            self.text_target = (card, "pill")
        elif card is not None and tag == "tr" and self.inside("tbody") and self.inside_class("section", "markets"):
            card["rows"].append(["", ""])
        if tag == "li" and self.inside_standby():
            self.standby_names.append("")

    def handle_endtag(self, tag):
        while self.stack:
            open_tag = self.stack.pop()[0]
            if open_tag == tag:
                break
        if tag in {"h2", "h3", "code", "span"}:
            self.text_target = None
        if tag == "dt":
            self.dt_label = self.dt_text.strip()
        # A blank Duration (or other empty dd) still needs a key so tests can assert "".
        if (
            tag == "dd"
            and self.cards
            and self.inside("article")
            and self.inside_class("section", "trading")
            and self.dt_label
            and self.dt_label not in self.cards[-1]["trade"]["nums"]
        ):
            self.cards[-1]["trade"]["nums"][self.dt_label] = ""

    def handle_data(self, data):
        if self.text_target:
            card, key = self.text_target
            if key == "headings":
                card[key][-1] += data.strip()
            else:
                card[key] += data.strip()
        if self.cards and self.inside("article") and self.inside_class("section", "trading"):
            trade = self.cards[-1]["trade"]
            if self.inside("h3"):
                trade["heading"] += data.strip()
            elif self.inside_class("details", "all-runs"):
                if self.inside("summary"):
                    trade["all_runs_link"] += data.strip()
                elif self.inside("tbody") and self.inside("small"):
                    # The date and the duration note are separate spans; a browser draws
                    # the gap between them, so the parse keeps it too.
                    piece = data.strip()
                    if piece:
                        meta = trade["all_runs"][-1]["meta"]
                        trade["all_runs"][-1]["meta"] = f"{meta} {piece}" if meta else piece
                elif self.inside("tbody") and self.inside("th"):
                    trade["all_runs"][-1]["run"] += data.strip()
                elif self.inside("tbody") and self.inside("td"):
                    trade["all_runs"][-1]["cells"][-1] += data.strip()
                elif self.inside("thead") and self.inside("th"):
                    trade["all_runs_columns"][-1] += data.strip()
            elif self.inside("dt"):
                self.dt_text += data.strip()
            elif self.inside("dd"):
                trade["nums"][self.dt_label] = trade["nums"].get(self.dt_label, "") + data.strip()
            elif self.inside_class("p", "run-label"):
                trade["run"] = " ".join((trade["run"] + data).split())
            elif self.inside("p"):
                trade["note"] += data.strip()
        if self.cards and self.inside("article") and self.inside_class("section", "markets") and self.inside("tbody"):
            row = self.cards[-1]["rows"][-1]
            if self.inside("b"):
                row[0] += data.strip()
            elif self.inside("span"):
                row[1] += data.strip()
        if self.standby_names and self.inside_standby() and self.inside("li"):
            self.standby_names[-1] += data.strip()
        if self.cards and self.inside("article") and self.inside_class("section", "balances"):
            balances = self.cards[-1]["balances"]
            if self.inside("h3"):
                balances["heading"] += data.strip()
            elif self.inside("dt"):
                balances["rows"][-1][0] += data.strip()
            elif self.inside("dd"):
                balances["rows"][-1][1] += data.strip()
            elif self.inside("p"):
                balances["note"] += data.strip()

    def inside(self, tag):
        return any(item[0] == tag for item in self.stack)

    def inside_class(self, tag, name):
        return any(item[0] == tag and name in item[1] for item in self.stack)

    def inside_standby(self):
        return any(item[0] == "section" and item[2].get("aria-label") == "Bots on Standby" for item in self.stack)


# Dashboard tile and Bots tab order: HUD-80's five types, then HUD-92's BTC Spot Directional.
BOT_TYPE_ORDER = (
    ("perps-xemm", "Perps XEMM"),
    ("spot-xemm", "Spot XEMM"),
    ("arbitrage", "Arbitrage"),
    ("market-making", "Market Making"),
    ("perps-directional", "Perps Directional"),
    ("btc-spot-directional", "BTC Spot Directional"),
)
TYPE_SLUGS = tuple(slug for slug, _name in BOT_TYPE_ORDER) + ("unlabeled",)


def expected_tabs(current_slug):
    return [(f"/{slug}", name, slug == current_slug) for slug, name in BOT_TYPE_ORDER]


# The rail in order: HUD-87's Notes and Tasks behind the divider, the Dry Runs captain's ask
# placing Dry Runs right after Bots, and the Scanner captain's ask making its icon open Scanner.
# test_rail_has_six_items_behind_a_divider_on_every_page_and_phone_bar owns this order; the
# other rail checks read it from here.
RAIL = (
    ("/", "Dashboard"),
    ("/perps-xemm", "Bots"),
    ("/dry-runs/scanner", "Dry Runs"),
    ("/accounts", "Accounts"),
    ("/notes", "Notes"),
    ("/tasks", "Tasks"),
)


def expected_nav(current_label):
    return [(href, label, label == current_label, True) for href, label in RAIL]


def nav_current(shell, label):
    return next(item["current"] for item in shell.nav if item["label"] == label)


def parse(rows):
    """Parse the cards and standby names as rendered by the bot type pages (HUD-80).

    Each row belongs to exactly one type page, so feeding every type page collects
    every card and standby list once while still exercising the real page renderer.
    """
    parser = PageParser()
    for slug in TYPE_SLUGS:
        parser.feed(server.type_page(slug, rows, "").decode())
    return parser


def parse_type(slug, rows, problem=""):
    parser = PageParser()
    parser.feed(server.type_page(slug, rows, problem).decode())
    return parser


class RunsTableParser(HTMLParser):
    """Reads the Runs page table's column labels and rows."""

    def __init__(self):
        super().__init__()
        self.columns = []
        self.rows = []
        self.stack = []
        self.target = None
        self.in_thead = False

    def handle_starttag(self, tag, attrs):
        if tag == "thead":
            self.in_thead = True
        if tag == "th" and self.in_thead:
            self.columns.append("")
            self.target = ("column", len(self.columns) - 1)
        elif tag == "tr" and not self.in_thead and self.inside("tbody"):
            self.rows.append([])
            self.target = None
        elif tag in {"th", "td"} and self.inside("tbody"):
            self.rows[-1].append("")
            self.target = ("cell", len(self.rows[-1]) - 1)
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag == "thead":
            self.in_thead = False
        while self.stack:
            if self.stack.pop() == tag:
                break
        self.target = None

    def handle_data(self, data):
        if self.target:
            kind, index = self.target
            if kind == "column":
                self.columns[index] += data.strip()
            else:
                self.rows[-1][index] += data.strip()

    def inside(self, tag):
        return tag in self.stack


def parse_runs_table(page):
    parser = RunsTableParser()
    parser.feed(page)
    return parser


LIVE_ROWS = [
    make_row(
        "hb1", phase="Live Run Test", style="Perps XEMM",
        legs=[("GRVT", "grvt_perpetual", "BNB-USDT"), ("Lighter", "lighter_perpetual", "BNB-USDC")],
        script="perp_xemm_hl_binance.py (conf_perp_xemm_bnb_grvt_lighter.yml)",
        note="bot program not started",
        balances={
            "state": "ok",
            "venues": [
                {"venue": "GRVT", "account": "grvt_perpetual", "assets": [("BNB", "0.12"), ("USDT", "128.40")]},
                {"venue": "Lighter", "account": "lighter_perpetual", "assets": [("USDC", "96.15")]},
            ],
        },
    ),
    make_row("hb2", note="bot program not started"),
    make_row("hb3", note="bot program not started"),
    make_row("hb4", note="bot program not started"),
    make_row(
        "hummingbot", phase="Live Run Test", style="Spot XEMM",
        legs=[("Hyperliquid", "hyperliquid", "USOL-USDC"), ("Binance", "binance", "SOL-USDT")],
        script="v2_with_controllers.py (conf_v2_with_controllers_spot_xemm.yml)",
        note="bot program not started",
        balances={
            "state": "ok",
            "venues": [
                {"venue": "Hyperliquid", "account": "hyperliquid", "assets": [("USOL", "1.85"), ("USDC", "40.00")]},
                {"venue": "Binance", "account": "binance", "assets": [("SOL", "12.50"), ("USDT", "350.00")]},
            ],
        },
    ),
]

# Settings files as they stand in the bots' conf folders on the server (trimmed to
# the keys the page reads plus their neighbours; none of these files hold secrets).
HB1_PERP_XEMM = """\
#######################
###   perp xemm BNB: grvt_perpetual (maker) / lighter_perpetual (taker)
#######################

script_file_name: perp_xemm_hl_binance.py

controllers_config: []

maker_connector: grvt_perpetual

maker_trading_pair: BNB-USDT

taker_connector: lighter_perpetual

# Lighter perpetuals are quoted in USDC. BNB-USDT is not a Lighter pair.
taker_trading_pair: BNB-USDC

maker_side_str: SELL

total_amount: 0.04

leverage: 2
position_mode: ONEWAY
close_on_finish: true
"""

HB1_STATE_LIGHTER = """\
script_file_name: perp_state_once.py
controllers_config: []
connector_name: 'lighter_perpetual'
trading_pair: 'BNB-USDC'
"""

HB1_STATE_GRVT = """\
script_file_name: perp_state_once.py
controllers_config: []
connector_name: 'grvt_perpetual'
trading_pair: 'BNB-USDT'
"""

MAIN_SPOT_XEMM = """\
script_file_name: v2_with_controllers.py
controllers_config:
- conf_xemm_multiple_levels_sol.yml
max_global_drawdown_quote: null
max_controller_drawdown_quote: null
"""

MAIN_SPOT_XEMM_CONTROLLER = """\
id: spot_xemm_sol_2lvl

controller_name: xemm_multiple_levels

controller_type: generic

total_amount_quote: 24

maker_connector: hyperliquid
maker_trading_pair: USOL-USDC

taker_connector: binance
taker_trading_pair: SOL-USDT

buy_levels_targets_amount:
  - ["0.0025", "1"]
  - ["0.0027", "1"]

sell_levels_targets_amount:
  - ["0.0025", "1"]
  - ["0.0027", "1"]

min_profitability: 0.0001
"""

HB6_BTC_MANAGER = """\
script_file_name: v2_with_controllers.py
controllers_config:
- btc_manager.yml
max_global_drawdown_quote: null
max_controller_drawdown_quote: null
"""

HB6_BTC_MANAGER_CONTROLLER = """id: btc_manager
controller_name: btc_manager
controller_type: generic
connector_name: binance.test03
trading_pair: BTC-USDT
candles_connector: binance
total_amount_quote: 1400
dry_run: false         # REAL ORDERS
check_balance: true
state_file: /home/hummingbot/data/btc_manager_state.json
starting_btc: 0.02979235   # SysAdmin read of 23 Dec 2026; must match a fresh read before the start
slices: [0.4, 0.2, 0.2]
rally_enabled: false
dump_enabled: false    # failed its backtest kill number
rsi_arm: [60, 65]
rsi_cancel_drop: 5
level_lookback_4h: 120
level_spacing_atr: 1
support_spacing_atr: 0.5
min_gap_pct: 0.03
approach_atr_1h: 1
cancel_atr_4h: 1.5
stop_atr_4h: 1.5
time_stop_bars_4h: 84
cooldown_hours: 48
round_enabled: true     # sell under whole numbers, buy back on the pullback
round_step: 10000       # 40k, 50k, 60k ...
round_sell_below: [1200, 800, 400]   # 48,800 / 49,200 / 49,600 for 50,000
round_buy_below: [3500, 3500, 3500]  # all back at 46,500
round_stop_pct: 0.03    # 4h close above 51,500: buy back at market
round_time_stop_bars_4h: 84
round_skip_uptrend: false
candle_sell: true       # red day or top wick at a whole number: sell what is left
candle_buy_back: true   # long bottom wick: buy everything back
candle_near: 1500       # day's high must come this close to the whole number
candle_wick_share: 0.5  # wick is at least half of the day's range
candle_min_range_atr: 0.7
candle_min_gap_pct: 0.015
dump_low_days: 20
dump_step_atr_1d: 1
run_stop_pct: 0.03
fee_rate: 0.001
min_notional: 10
market_buffer: 0.002
"""

# Real hb6 state read on Dec 23, 2026: no open slices or closed trades yet.
HB6_BTC_STATE = """{"btc": 0.02979235, "usdt": 0.0, "lots": [], "cooldown": {"1": 0.0, "2": 0.0}, "round_off": {}, "dump": {"active": false, "steps": 0, "last_px": 0.0, "target": 0.0, "retry_ts": 0.0}, "loss_btc": 0.0, "halted": false, "halt_reason": "", "next_id": 4, "trades": [], "starting_btc": 0.02979235, "last_ts": {"3600": 1798041600, "14400": 1798041600, "86400": 1797984000}}
"""

# Real hb6 readings of Dec 31, 2026 (11:21 AM Manila), after the BTC manager was stopped and
# its sells were bought back by hand: the state file is the stopped controller's last write,
# the two one-off settings files are the manual market buy (10:44 AM) and the resting limit buy
# (10:48 AM), and each run keeps its orders in a trade file of its own.
HB6_BTC_STATE_AT_STOP = """{"btc": 0.005982349999999997, "usdt": 1167.898932, "lots": [{"slice": 1, "mode": "round", "btc": 0.01191, "usdt": 580.626792, "carry": 0.0, "back": 0.0, "px": 48799.99999999999, "atr": 927.9685460311086, "buy_px": 46500.0, "ts": 1798123805.4211113, "oid": 4, "retry_ts": 0.0, "level": 50000, "stop_px": 51500.0, "exit": ""}, {"slice": 2, "mode": "round", "btc": 0.00595, "usdt": 292.44726, "carry": 0.0, "back": 0.0, "px": 49200.0, "atr": 927.9685460311086, "buy_px": 46500.0, "ts": 1798124611.104887, "oid": 5, "retry_ts": 0.0, "level": 50000, "stop_px": 51500.0, "exit": ""}, {"slice": 3, "mode": "round", "btc": 0.00595, "usdt": 294.82488, "carry": 0.0, "back": 0.0, "px": 49600.0, "atr": 927.9685460311086, "buy_px": 46500.0, "ts": 1798125017.4847023, "oid": 6, "retry_ts": 0.0, "level": 50000, "stop_px": 51500.0, "exit": ""}], "cooldown": {"1": 0.0, "2": 0.0}, "round_off": {}, "dump": {"active": false, "steps": 0, "last_px": 0.0, "target": 0.0, "retry_ts": 0.0}, "loss_btc": 0.0, "halted": false, "halt_reason": "", "next_id": 7, "trades": [], "starting_btc": 0.02979235, "last_ts": {"3600": 1798682400, "14400": 1798675200, "86400": 1798675200}}
"""
HB6_BUYBACK_ONCE = """\
# BTC manager manual exit, approved 2026-12-31 02:32 UTC
# Market buy with 60% of 1167.898932 USDT released by stopping btc_manager.
script_file_name: spot_market_once.py
controllers_config: []
connector_name: binance.test03
trading_pair: BTC-USDT
side: buy
amount: '700.74|USDT'
amount_token: ''
confirm: false
max_slippage_pct: '1.0'
timeout_seconds: 60
ready_timeout_seconds: 40
"""
HB6_RETEST_ONCE = """\
# BTC manager manual exit, approved 2026-12-31 02:32 UTC
# Resting limit buy at 50,300 with the remainder (~467.16 USDT).
script_file_name: spot_limit_once.py
controllers_config: []
connector_name: binance.test03
trading_pair: BTC-USDT
side: buy
amount: '0.00928|BTC'
amount_token: ''
limit_price: '50300'
confirm: false
timeout_seconds: 0
ready_timeout_seconds: 40
"""
# TradeFill rows: (market, base, quote, time, side, price x 10^6, amount x 10^6, fee x 10^6, order id)
HB6_CONTROLLER_FILLS = [
    ("binance", "BTC", "USDT", 1798123803000, "SELL", 48800000000, 11910, 581208, "x-MG43PCSNSBCUT6634e584a21c17b25"),
    ("binance", "BTC", "USDT", 1798124610000, "SELL", 49200000000, 5950, 292740, "x-MG43PCSNSBCUT6634e584a25ea7b25"),
    ("binance", "BTC", "USDT", 1798125016000, "SELL", 49600000000, 5950, 295120, "x-MG43PCSNSBCUT6634e584a28d87b25"),
]
# Order rows: (id, symbol, created, amount x 10^6, price x 10^6, last status). The three buys at
# 46,500 were cancelled when the controller was stopped.
HB6_CONTROLLER_BOOK = [
    ("x-MG43PCSNSBCUT6634e584a21c17b25", "BTC-USDT", 1798038000000, 11910, 48800000000, "SellOrderCompleted"),
    ("x-MG43PCSNSBCUT6634e584a25ea7b25", "BTC-USDT", 1798038000000, 5950, 49200000000, "SellOrderCompleted"),
    ("x-MG43PCSNSBCUT6634e584a28d87b25", "BTC-USDT", 1798038000000, 5950, 49600000000, "SellOrderCompleted"),
    ("x-MG43PCSNBBCUT6636252b07c907b25", "BTC-USDT", 1798123805000, 12480, 46500000000, "OrderCancelled"),
    ("x-MG43PCSNBBCUT6636282b50cbe7b25", "BTC-USDT", 1798124611000, 6280, 46500000000, "OrderCancelled"),
    ("x-MG43PCSNBBCUT663629aee48e87b25", "BTC-USDT", 1798125017000, 6340, 46500000000, "OrderCancelled"),
]
HB6_BUYBACK_FILLS = [
    ("binance", "BTC", "USDT", 1798685055000, "BUY", 50916040000, 13760, 700604, "x-MG43PCSNBBCUT663e4ffc43a953df8"),
]
HB6_BUYBACK_BOOK = [
    ("x-MG43PCSNBBCUT663e4ffc43a953df8", "BTC-USDT", 1798685055000, 13760, 50916040000, "BuyOrderCompleted"),
]
HB6_RETEST_BOOK = [
    ("x-MG43PCSNBBCUT663e510931d6523f5", "BTC-USDT", 1798685337000, 9280, 50300000000, "BuyOrderCreated"),
]
HB6_AFTER_BUYBACK_BALANCES = {"BTC": "0.01972859", "USDT": "467.2942216"}
# `docker top hb6 -eo pid,cmd` at the same time: only the resting-order run is running.
HB6_DOCKER_TOP_AFTER_STOP = (
    "PID                 CMD\n"
    "343270              sleep infinity\n"
    "1303818             /home/hummingbot/.venv/bin/python -m hummingbot.cli.engine"
    " --name conf_btc_retest_buy_once --script-config conf_btc_retest_buy_once.yml\n"
)


# Real Binance daily klines (BTCUSDT, 1d, last 35 days ending Dec 23, 2026), captured once
# so tests read realistic OHLCV without calling the network.
BTC_KLINES = json.loads("""[[1795046400000,"63068.21000000","64080.80000000","61428.26000000","61986.73000000"],[1795132800000,"61986.73000000","62639.52000000","57778.35000000","58951.51000000"],[1795219200000,"58951.51000000","60996.00000000","55130.00000000","60215.77000000"],[1795305600000,"60215.78000000","61669.99000000","58768.51000000","61271.08000000"],[1795392000000,"61271.09000000","64603.12000000","60386.00000000","61270.93000000"],[1795478400000,"61270.92000000","61682.01000000","59260.00000000","59832.00000000"],[1795564800000,"59832.00000000","60568.01000000","57300.38000000","60458.01000000"],[1795651200000,"60458.00000000","61622.38000000","59915.00000000","60577.18000000"],[1795737600000,"60577.18000000","62248.91000000","58792.37000000","59923.10000000"],[1795824000000,"59923.10000000","60266.01000000","58934.56000000","59373.34000000"],[1795910400000,"59373.34000000","61000.00000000","58237.00000000","60013.02000000"],[1795996800000,"60013.02000000","60652.01000000","57873.00000000","59612.76000000"],[1796083200000,"59612.77000000","61500.00000000","59266.66000000","59696.32000000"],[1796169600000,"59696.32000000","60751.05000000","58800.00000000","58934.83000000"],[1796256000000,"58934.83000000","59639.82000000","50855.00000000","52853.16000000"],[1796342400000,"52853.16000000","53637.54000000","42000.00000000","45500.00000000"],[1796428800000,"45500.00000000","45937.50000000","40832.87000000","43078.71000000"],[1796515200000,"43077.93000000","47314.31000000","42938.99000000","46428.74000000"],[1796601600000,"46428.48000000","48766.96000000","45867.57000000","47428.06000000"],[1796688000000,"47427.88000000","48168.00000000","46191.05000000","47328.08000000"],[1796774400000,"47328.09000000","51100.24000000","46830.64000000","50433.05000000"],[1796860800000,"50431.94000000","50434.99000000","46693.00000000","46920.25000000"],[1796947200000,"46921.02000000","47441.16000000","45649.23000000","46962.88000000"],[1797033600000,"46962.88000000","48287.99000000","46941.81000000","47625.38000000"],[1797120000000,"47625.37000000","48745.12000000","47440.44000000","47601.21000000"],[1797206400000,"47601.21000000","48031.87000000","45055.00000000","45740.22000000"],[1797292800000,"45740.22000000","46185.45000000","43675.00000000","44306.35000000"],[1797379200000,"44306.36000000","45239.99000000","42507.00000000","44038.03000000"],[1797465600000,"44038.32000000","46493.32000000","43869.14000000","44843.37000000"],[1797552000000,"44843.36000000","46222.00000000","43817.80000000","45741.63000000"],[1797638400000,"45741.62000000","47478.00000000","45712.16000000","47076.66000000"],[1797724800000,"47076.65000000","47442.16000000","45738.00000000","46442.97000000"],[1797811200000,"46442.96000000","46472.66000000","44468.00000000","45047.52000000"],[1797897600000,"45047.52000000","49588.00000000","44640.09000000","48033.77000000"],[1797984000000,"48033.77000000","48146.68000000","46132.61000000","46950.40000000"]]
""")


BTC_CANDLES = [
    {"ts": int(row[0]), "open": float(row[1]), "high": float(row[2]), "low": float(row[3]), "close": float(row[4])}
    for row in BTC_KLINES
]


def write_instance(root, scripts, controllers, logs):
    """Lay out an instance folder; logs are (name, minutes ago) so the newest is known."""
    (root / "conf" / "scripts").mkdir(parents=True)
    (root / "conf" / "controllers").mkdir(parents=True)
    (root / "logs").mkdir()
    for name, text in scripts.items():
        (root / "conf" / "scripts" / name).write_text(text, encoding="utf-8")
    for name, text in controllers.items():
        (root / "conf" / "controllers" / name).write_text(text, encoding="utf-8")
    for name, minutes_ago in logs:
        path = root / "logs" / name
        path.write_text("", encoding="utf-8")
        stamp = 1_797_150_000 - minutes_ago * 60
        os.utime(path, (stamp, stamp))


class ContainerOrderTest(unittest.TestCase):
    """Numbered slots come first in order, then hummingbot, then any unknown container."""

    def test_hb5_and_hb6_sit_between_hb4_and_hummingbot(self):
        names = ["other", "hummingbot", "hb6", "hb4", "hb1", "hb5", "hb3", "hb2"]
        self.assertEqual(
            sorted(names, key=server.container_sort_key),
            ["hb1", "hb2", "hb3", "hb4", "hb5", "hb6", "hummingbot", "other"],
        )


class StandbyRuleTest(unittest.TestCase):
    def test_blank_settings_go_on_standby(self):
        self.assertTrue(server.on_standby(make_row("hb2", note="bot program not started")))

    def test_labels_wallet_and_running_text_do_not_count(self):
        row = make_row(
            "hb2", phase="Live Run Test", style="XEMM",
            note="bot program not started",
        )
        self.assertTrue(server.on_standby(row))

    def test_a_script_alone_keeps_a_card(self):
        row = make_row("hb5", script="only_script.py")
        self.assertFalse(server.on_standby(row))

    def test_live_shaped_page_shows_cards_and_standby_names(self):
        parser = parse(LIVE_ROWS)
        self.assertEqual([card["container"] for card in parser.cards], ["hb1", "hummingbot"])
        self.assertEqual(parser.standby_names, ["hb2", "hb3", "hb4"])


class CardTest(unittest.TestCase):
    def test_each_venue_sits_on_the_row_of_its_pair(self):
        parser = parse(LIVE_ROWS)
        rows = {card["container"]: card["rows"] for card in parser.cards}
        self.assertEqual(rows["hb1"], [["GRVT", "BNB-USDT"], ["Lighter", "BNB-USDC"]])
        self.assertEqual(rows["hummingbot"], [["Hyperliquid", "USOL-USDC"], ["Binance", "SOL-USDT"]])

    def test_stopped_bot_pill_reads_bot_has_stopped(self):
        parser = parse(LIVE_ROWS)
        self.assertEqual([card["pill"] for card in parser.cards], ["Bot has stopped", "Bot has stopped"])

    def test_spot_and_perps_xemm_labels_reach_the_card(self):
        with tempfile.TemporaryDirectory() as folder:
            labels = Path(folder) / "bot-labels.yml"
            labels.write_text(
                "hb1:\n  phase: Live Run Test\n  style: Perps XEMM\n"
                "hummingbot:\n  phase: Live Run Test\n  style: Spot XEMM\n"
                "hb2:\n  phase: Unlabeled\n  style: Unlabeled\n",
                encoding="utf-8",
            )
            with mock.patch.object(server, "LABELS_PATH", labels):
                loaded = server.load_labels()
        hb1 = make_row("hb1", *server.label_for("hb1", loaded), script="perp_xemm_hl_binance.py")
        main = make_row("hummingbot", *server.label_for("hummingbot", loaded), script="v2_with_controllers.py")
        parser = parse([hb1, main])
        self.assertEqual(
            [(card["container"], card["title"], card["style"]) for card in parser.cards],
            [("hb1", "Perps XEMM", "xemm"), ("hummingbot", "Spot XEMM", "xemm")],
        )


class TitleTest(unittest.TestCase):
    def test_trade_style_is_the_title_and_container_name_sits_below_script(self):
        parser = parse(LIVE_ROWS)
        self.assertEqual(
            [(card["title"], card["container"], card["headings"]) for card in parser.cards],
            [
                ("Perps XEMM", "hb1", ["Phase", "Trading", "Balances", "Script", "Container"]),
                ("Spot XEMM", "hummingbot", ["Phase", "Trading", "Balances", "Script", "Container"]),
            ],
        )

    def test_a_card_with_no_style_label_says_so_and_keeps_its_container_name(self):
        row = make_row(
            "hb1",
            legs=[("GRVT", "grvt_perpetual", "BNB-USDT"), ("Lighter", "lighter_perpetual", "BNB-USDC")],
            note="bot program not started",
        )
        card = parse([row]).cards[0]
        self.assertEqual(
            (card["title"], card["container"], card["headings"]),
            ("Trade style not labeled", "hb1", ["Phase", "Trading", "Container"]),
        )


class ActiveSettingsTest(unittest.TestCase):
    def test_hb1_keeps_its_xemm_venues_after_a_later_one_off_check(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hb1"
            write_instance(
                root,
                scripts={
                    "conf_perp_xemm_bnb_grvt_lighter.yml": HB1_PERP_XEMM,
                    "conf_perp_state_grvt.yml": HB1_STATE_GRVT,
                    "conf_perp_state_lighter.yml": HB1_STATE_LIGHTER,
                },
                controllers={},
                logs=[
                    ("logs_conf_perp_xemm_bnb_grvt_lighter.log", 150),
                    ("logs_conf_perp_close_both_grvt.log", 50),
                    ("logs_conf_perp_state_grvt.log", 1),
                    ("logs_conf_perp_state_lighter.log", 0),
                ],
            )
            shown, legs = server.active_script(root)
        self.assertEqual(shown, "perp_xemm_hl_binance.py (conf_perp_xemm_bnb_grvt_lighter.yml)")
        self.assertEqual(legs, [("grvt_perpetual", "BNB-USDT"), ("lighter_perpetual", "BNB-USDC")])

    def test_only_one_off_checks_still_show_the_newest(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hb1"
            write_instance(
                root,
                scripts={"conf_perp_state_lighter.yml": HB1_STATE_LIGHTER},
                controllers={},
                logs=[("logs_conf_perp_state_lighter.log", 0)],
            )
            shown, legs = server.active_script(root)
        self.assertEqual(shown, "perp_state_once.py (conf_perp_state_lighter.yml)")
        self.assertEqual(legs, [("lighter_perpetual", "BNB-USDC")])

    def mixed_bot(self, root: Path, logs: list[tuple[str, int]]) -> None:
        """A container that has run both XEMM types and one spot sale."""
        write_instance(
            root,
            scripts={
                "conf_perp_xemm_bnb_grvt_lighter.yml": HB1_PERP_XEMM,
                "conf_v2_with_controllers_spot_xemm.yml": MAIN_SPOT_XEMM,
                "conf_sell_once.yml": "script_file_name: spot_market_once.py\nconnector_name: okx\ntrading_pair: ETH-USDT\n",
            },
            controllers={"conf_xemm_multiple_levels_sol.yml": MAIN_SPOT_XEMM_CONTROLLER},
            logs=logs,
        )

    def test_a_typed_card_passes_over_a_newer_run_of_the_other_xemm_type(self):
        perp, spot = "conf_perp_xemm_bnb_grvt_lighter.yml", "conf_v2_with_controllers_spot_xemm.yml"
        for newest, older in ((perp, spot), (spot, perp)):
            with self.subTest(newest=newest), tempfile.TemporaryDirectory() as folder:
                root = Path(folder) / "hummingbot"
                self.mixed_bot(root, [(f"logs_{newest[:-4]}.log", 5), (f"logs_{older[:-4]}.log", 900)])
                self.assertIn(perp, server.active_script(root, "perps-xemm")[0])
                self.assertIn(spot, server.active_script(root, "spot-xemm")[0])
                self.assertIn(newest, server.active_script(root)[0])  # no type: newest run

    def test_a_typed_card_with_only_other_type_runs_stays_blank(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hb1"
            # The later spot sale is not a run either, so it must not fill the card.
            self.mixed_bot(root, [("logs_conf_sell_once.log", 1), ("logs_conf_perp_xemm_bnb_grvt_lighter.log", 900)])
            self.assertEqual(server.active_script(root, "spot-xemm"), ("", []))

    def test_running_kind_follows_the_newest_log_and_ignores_one_offs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hb1"
            self.mixed_bot(root, [("logs_conf_v2_with_controllers_spot_xemm.log", 5)])
            self.assertEqual(server.running_kind(root), "spot-xemm")
            (root / "logs" / "logs_conf_sell_once.log").write_text("", encoding="utf-8")
            self.assertEqual(server.running_kind(root), "")

    def test_rows_show_the_labeled_type_when_stopped_and_the_real_type_when_running(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hummingbot"
            self.mixed_bot(
                root,
                [("logs_conf_v2_with_controllers_spot_xemm.log", 5), ("logs_conf_perp_xemm_bnb_grvt_lighter.log", 900)],
            )
            for note, style, script in (
                ("bot program not started", "Perps XEMM", "conf_perp_xemm_bnb_grvt_lighter.yml"),
                ("", "Spot XEMM", "conf_v2_with_controllers_spot_xemm.yml"),
            ):
                with (
                    self.subTest(style=style),
                    mock.patch.object(server, "api_get", lambda path: (200, [{"name": "hummingbot", "status": "running"}])),
                    mock.patch.object(server, "load_labels", lambda: {"hummingbot": {"phase": "Live Run Test", "style": "Perps XEMM"}}),
                    mock.patch.object(server, "load_account_labels", list),
                    mock.patch.object(server, "load_run_summaries", dict),
                    mock.patch.object(server, "instance_root", lambda name: root),
                    mock.patch.object(server, "strategy_note", lambda name: note),
                    mock.patch.object(server, "balances_for", lambda *args: {}),
                ):
                    rows, _note = server.build_rows()
                self.assertEqual(rows[0]["style"], style)
                self.assertIn(script, rows[0]["script"])

    def test_controller_venues_pair_with_their_own_pairs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hummingbot"
            write_instance(
                root,
                scripts={"conf_v2_with_controllers_spot_xemm.yml": MAIN_SPOT_XEMM},
                controllers={"conf_xemm_multiple_levels_sol.yml": MAIN_SPOT_XEMM_CONTROLLER},
                logs=[("logs_conf_v2_with_controllers_spot_xemm.log", 0)],
            )
            shown, legs = server.active_script(root)
        self.assertEqual(shown, "v2_with_controllers.py (conf_v2_with_controllers_spot_xemm.yml)")
        self.assertEqual(legs, [("hyperliquid", "USOL-USDC"), ("binance", "SOL-USDT")])


TRADE_SCHEMA = (
    "CREATE TABLE TradeFill (config_file_path TEXT, strategy TEXT, market TEXT, symbol TEXT, base_asset TEXT,"
    " quote_asset TEXT, timestamp BIGINT, order_id TEXT, trade_type TEXT, order_type TEXT, price BIGINT,"
    " amount BIGINT, leverage INTEGER, trade_fee TEXT, trade_fee_in_quote BIGINT, exchange_trade_id TEXT, position TEXT)",
    "CREATE TABLE FundingPayment (timestamp BIGINT, config_file_path TEXT, market TEXT, rate FLOAT, symbol TEXT, amount FLOAT)",
    'CREATE TABLE "Order" (id TEXT, config_file_path TEXT, strategy TEXT, market TEXT, symbol TEXT,'
    " base_asset TEXT, quote_asset TEXT, creation_timestamp BIGINT, order_type TEXT, amount BIGINT,"
    " leverage INTEGER, price BIGINT, last_status TEXT, last_update_timestamp BIGINT,"
    " exchange_order_id TEXT, position TEXT)",
)

# hb1's rows as recorded from the server read the plan is built on. The Lighter buy
# price is derived from the executor's volume; the close-out files are the one-off runs
# that closed the hedge at 4 PM.
HB1_STRATEGY_FILLS = [
    ("grvt_perpetual", "BNB", "USDT", 1797136963000, "SELL", 453820000, 40000, -18),
    ("lighter_perpetual", "BNB", "USDC", 1797136963500, "BUY", 453760300, 40000, 0),
]
HB1_CLOSE_FILLS = {
    "conf_perp_close_both_grvt.sqlite": [
        ("grvt_perpetual", "BNB", "USDT", 1797148806000, "BUY", 456850000, 40000, 8223),
    ],
    "conf_perp_close_both_lighter.sqlite": [
        ("lighter_perpetual", "BNB", "USDC", 1797148874000, "SELL", 456273800, 40000, 0),
    ],
}


def make_trading_db(path, fills=(), orders=(), funding=(), book=()):
    """A fills tuple is (market, base, quote, time, side, price, amount, fee) and may end with
    the order id; a book row is (id, symbol, created, amount, price, last_status)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    for statement in TRADE_SCHEMA:
        connection.execute(statement)
    connection.executemany(
        "INSERT INTO TradeFill (market, base_asset, quote_asset, timestamp, trade_type, price, amount,"
        " trade_fee_in_quote, order_id) VALUES (?,?,?,?,?,?,?,?,?)",
        [tuple(fill) + (None,) * (9 - len(fill)) for fill in fills],
    )
    connection.executemany('INSERT INTO "Order" (id, creation_timestamp) VALUES (?,?)', orders)
    connection.executemany(
        'INSERT INTO "Order" (id, symbol, creation_timestamp, amount, price, last_status) VALUES (?,?,?,?,?,?)',
        book,
    )
    connection.executemany("INSERT INTO FundingPayment (timestamp, amount) VALUES (?,?)", funding)
    connection.commit()
    connection.close()
    return path


class TradingNumbersTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / "hb1"
        (self.root / "data").mkdir(parents=True)
        (self.root / "conf" / "scripts").mkdir(parents=True)
        server.TRADING_CACHE.clear()

    def settings_file(self, name, script):
        path = self.root / "conf" / "scripts" / name
        path.write_text(f"script_file_name: {script}\n", encoding="utf-8")
        return path

    def database(self, name, fills=(), orders=(), funding=()):
        return make_trading_db(self.root / "data" / name, fills, orders, funding)

    def write_hb1(self):
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        self.database(
            "conf_perp_xemm_bnb_grvt_lighter.sqlite", HB1_STRATEGY_FILLS, [("a", 1797135601000)]
        )
        for name, fills in HB1_CLOSE_FILLS.items():
            self.settings_file(name.replace(".sqlite", ".yml"), "perp_close_once.py")
            self.database(name, fills)

    def test_the_strategy_file_matches_hummingbots_own_figure(self):
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        self.database("conf_perp_xemm_bnb_grvt_lighter.sqlite", HB1_STRATEGY_FILLS, [("a", 1797135601000)])

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["state"], "ok")
        self.assertEqual(result["fills"], 2)
        self.assertEqual(result["volume"], Decimal("36.303212"))
        self.assertEqual(result["pnl"], Decimal("0.002406"))
        self.assertEqual(result["start"], 1797135601000)
        self.assertEqual(result["last_fill"], 1797136963500)

    def test_a_card_whose_own_script_is_a_one_off_counts_its_fills_once(self):
        self.settings_file("conf_perp_state_lighter.yml", "perp_state_once.py")
        self.database(
            "conf_perp_state_lighter.sqlite",
            [("lighter_perpetual", "BNB", "USDC", 1797000000000, "BUY", 10_000_000, 1_000_000, 0)],
        )

        result = server.trading_summary(self.root, "conf_perp_state_lighter.yml")

        self.assertEqual(result["fills"], 1)
        self.assertEqual(result["volume"], Decimal("10"))

    def test_later_one_off_runs_count_their_close_out_fills(self):
        self.write_hb1()

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["fills"], 4)
        self.assertEqual(result["volume"], Decimal("72.828164"))
        self.assertEqual(result["pnl"], Decimal("-0.028865"))
        self.assertEqual(result["last_fill"], 1797148874000)

    def test_spot_one_off_runs_leave_the_card_while_perps_close_outs_stay(self):
        # A seed buy and a leftover sell through spot_market_once.py move inventory
        # inside the strategy's window; counting them would change hb1's figures.
        self.write_hb1()
        self.settings_file("conf_spot_seed_binance.yml", "spot_market_once.py")
        self.database(
            "conf_spot_seed_binance.sqlite",
            [("binance", "BNB", "USDT", 1797140000000, "BUY", 455_000_000, 1_000_000, 455_000)],
        )
        self.settings_file("conf_spot_sell_binance.yml", "spot_market_once.py")
        self.database(
            "conf_spot_sell_binance.sqlite",
            [("binance", "SOL", "USDT", 1797150000000, "SELL", 180_000_000, 500_000, 90_000)],
        )

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["fills"], 4)
        self.assertEqual(result["volume"], Decimal("72.828164"))
        self.assertEqual(result["pnl"], Decimal("-0.028865"))
        self.assertEqual(result["last_fill"], 1797148874000)

    def test_a_funding_payment_moves_pnl(self):
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        self.database(
            "conf_perp_xemm_bnb_grvt_lighter.sqlite",
            HB1_STRATEGY_FILLS,
            [("a", 1797135601000)],
            [(1797138000000, -0.000218)],
        )

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["pnl"], Decimal("0.002406") + Decimal("-0.000218"))

    def test_funding_timestamps_stored_as_ms_over_1e6_still_count(self):
        # Intent: hb1 records FundingPayment.timestamp as milliseconds / 1e6
        # (1797138 next to fills near 1797138e6 ms). Those rows must enter P&L so a
        # perps card without a run summary matches the review's net figure.
        self.write_hb1()
        connection = sqlite3.connect(self.root / "data" / "conf_perp_xemm_bnb_grvt_lighter.sqlite")
        connection.executemany(
            "INSERT INTO FundingPayment (timestamp, amount) VALUES (?,?)",
            [(1797138, -0.000218), (1797141.6, -0.000218)],
        )
        connection.commit()
        connection.close()

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["fills"], 4)
        self.assertEqual(result["pnl"], Decimal("-0.029301"))

    def test_funding_before_the_window_stays_out_in_each_unit(self):
        # Intent: unit detection must not pull in funding from before the first order,
        # whether the row is milliseconds, seconds, or milliseconds / 1e6.
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        self.database(
            "conf_perp_xemm_bnb_grvt_lighter.sqlite",
            HB1_STRATEGY_FILLS,
            [("a", 1797135601000)],
            [
                (1797135600000, -0.01),  # 1 ms before start, milliseconds
                (1797135600, -0.01),  # 1 s before start, seconds
                (1797135.600999, -0.01),  # just before start, milliseconds / 1e6
                (1797138, -0.000218),  # inside the window, milliseconds / 1e6
            ],
        )

        result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual(result["pnl"], Decimal("0.002406") + Decimal("-0.000218"))

    def test_open_holdings_are_marked_at_the_last_fill_price(self):
        self.settings_file("conf_hold.yml", "hold.py")
        self.database(
            "conf_hold.sqlite",
            [
                ("binance", "SOL", "USDT", 1797000000000, "BUY", 100_000_000, 1_000_000, 0),
                ("binance", "SOL", "USDT", 1797000001000, "BUY", 120_000_000, 1_000_000, 0),
            ],
        )

        result = server.trading_summary(self.root, "conf_hold.yml")

        self.assertEqual(result["pnl"], Decimal("20"))
        self.assertEqual(result["volume"], Decimal("220"))

    def test_usol_and_sol_holdings_net_together(self):
        self.settings_file("conf_spot.yml", "spot.py")
        self.database(
            "conf_spot.sqlite",
            [
                ("binance", "SOL", "USDT", 1797000000000, "BUY", 10_000_000, 1_000_000, 0),
                ("hyperliquid", "USOL", "USDC", 1797000001000, "BUY", 20_000_000, 1_000_000, 0),
            ],
        )

        result = server.trading_summary(self.root, "conf_spot.yml")

        # Two SOL are held and marked at the later USOL price, not at each name's own price.
        self.assertEqual(result["pnl"], Decimal("10"))
        self.assertEqual(result["volume"], Decimal("30"))

    def test_a_fill_in_another_quote_stays_out_and_is_counted(self):
        self.settings_file("conf_quote.yml", "quote.py")
        self.database(
            "conf_quote.sqlite",
            [
                ("binance", "SOL", "USDT", 1797000000000, "BUY", 10_000_000, 1_000_000, 0),
                ("binance", "SOL", "BNB", 1797000001000, "BUY", 10_000_000, 1_000_000, 0),
            ],
        )

        result = server.trading_summary(self.root, "conf_quote.yml")

        self.assertEqual(result["fills"], 1)
        self.assertEqual(result["excluded"], 1)
        self.assertEqual(result["volume"], Decimal("10"))

    def test_a_read_leaves_the_file_unchanged(self):
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        path = self.database(
            "conf_perp_xemm_bnb_grvt_lighter.sqlite", HB1_STRATEGY_FILLS, [("a", 1797135601000)]
        )
        before = (path.read_bytes(), path.stat().st_mtime_ns)

        server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")

        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)

    def test_a_file_held_by_a_writer_reads_as_unavailable_within_a_second(self):
        self.settings_file("conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        path = self.database(
            "conf_perp_xemm_bnb_grvt_lighter.sqlite", HB1_STRATEGY_FILLS, [("a", 1797135601000)]
        )
        writer = sqlite3.connect(path)
        writer.execute("BEGIN EXCLUSIVE")
        try:
            started = time.monotonic()
            result = server.trading_summary(self.root, "conf_perp_xemm_bnb_grvt_lighter.yml")
            elapsed = time.monotonic() - started
        finally:
            writer.rollback()
            writer.close()

        self.assertEqual(result["state"], "unavailable")
        self.assertLess(elapsed, 5)


class TradingStripRenderTest(unittest.TestCase):
    def test_figures_sit_two_per_row_and_are_never_cut_off(self):
        rules = re.findall(r"^\s*\.trade-nums(?: dd| div:last-child dd)? \{[^}]*\}", server.PAGE_STYLE, re.M)
        self.assertEqual(len(rules), 3)  # one set for every width, no phone copy
        self.assertIn("repeat(2, minmax(0, 1fr))", rules[0])
        for rule in rules:
            self.assertNotIn("ellipsis", rule)
            self.assertNotIn("nowrap", rule)

    def test_the_card_shows_the_numbers_built_from_its_strategy_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "hb1"
            (root / "data").mkdir(parents=True)
            (root / "conf" / "scripts").mkdir(parents=True)
            (root / "logs").mkdir()
            (root / "conf" / "scripts" / "conf_perp_xemm_bnb_grvt_lighter.yml").write_text(
                "script_file_name: perp_xemm_hl_binance.py\n", encoding="utf-8"
            )
            (root / "logs" / "logs_conf_perp_xemm_bnb_grvt_lighter.log").write_text("", encoding="utf-8")
            make_trading_db(
                root / "data" / "conf_perp_xemm_bnb_grvt_lighter.sqlite",
                HB1_STRATEGY_FILLS,
                [("a", 1797135601000)],
            )
            for name, fills in HB1_CLOSE_FILLS.items():
                (root / "conf" / "scripts" / name.replace(".sqlite", ".yml")).write_text(
                    "script_file_name: perp_close_once.py\n", encoding="utf-8"
                )
                make_trading_db(root / "data" / name, fills)
            server.TRADING_CACHE.clear()

            def fake_api(path):
                return {
                    "/docker/active-containers": (200, [{"name": "hb1", "status": "running"}]),
                    "/accounts/": (200, []),
                    "/accounts/gateway/wallets": (503, None),
                    "/bot-orchestration/bot-runs": (200, {}),
                }.get(path, (404, None))

            with mock.patch.object(server, "api_get", fake_api), mock.patch.object(
                server, "instance_root", lambda name: root
            ), mock.patch.object(server, "strategy_note", lambda name: ""):
                rows, _note = server.build_rows()

        card = parse(rows).cards[0]
        self.assertEqual(card["trade"]["heading"], "Trading")
        self.assertEqual(card["trade"]["run"], "Run # not set \u00b7 since Dec 13, 12:20 PM")
        self.assertEqual(
            card["trade"]["nums"],
            {"P&L": "\u2212$0.0289", "Volume": "$72.83", "Fills": "4", "Duration": ""},
        )
        self.assertEqual(
            card["trade"]["note"],
            "Last fill Dec 13, 4:01 PM \u00b7 USDT and USDC counted as $1",
        )

    def test_a_card_with_no_fills_shows_dashes_and_zero(self):
        row = make_row("hb2", script="perp_state_once.py (conf_perp_state.yml)")

        card = parse([row]).cards[0]

        self.assertEqual(
            card["trade"]["nums"],
            {"P&L": "\u2014", "Volume": "\u2014", "Fills": "0", "Duration": ""},
        )
        self.assertEqual(card["trade"]["note"], "No fills recorded since this strategy started")

    def test_an_unreadable_file_keeps_the_rest_of_the_card(self):
        row = make_row("hb1", style="Perps XEMM", script="perp_xemm_hl_binance.py (conf_perp_xemm.yml)")
        row["trading"] = {"state": "unavailable", "excluded": 0}

        card = parse([row]).cards[0]

        self.assertEqual(card["trade"]["note"], "Trading numbers unavailable right now")
        self.assertEqual((card["title"], card["container"]), ("Perps XEMM", "hb1"))

    def test_fills_in_another_quote_are_named_on_the_muted_line(self):
        row = make_row("hb1", script="perp_xemm_hl_binance.py (conf_perp_xemm.yml)")
        row["trading"] = {
            "state": "ok",
            "start": 1797135601000,
            "last_fill": 1797136963500,
            "pnl": Decimal("0.002406"),
            "volume": Decimal("36.303212"),
            "fills": 2,
            "excluded": 1,
        }

        card = parse([row]).cards[0]

        self.assertTrue(card["trade"]["note"].endswith("\u00b7 1 fill in another quote left out"))
        self.assertEqual(card["trade"]["nums"]["Fills"], "2")


# hb1's run-summary.json files as the run review wrote them in the cabinet, by run folder.
HB1_RUN_SUMMARIES = {
    "perp-xemm-bnb-grvt-lighter": {
        "schema": 1, "run_number": 1, "run_folder": "perp-xemm-bnb-grvt-lighter", "container": "hb1",
        "settings": "conf_perp_xemm_bnb_grvt_lighter", "style": "Perps XEMM", "pair": "BNB",
        "venues": ["GRVT", "Lighter"], "start_utc": "2026-12-13T04:19:55Z", "end_utc": "2026-12-13T08:03:00Z",
        "duration": "3 h 43 min",
        "net_pnl_usd": -0.029301, "volume_usd": 72.83, "fills": 4, "funding_usd": -0.000436,
        "result": "Fail", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T15:37:40Z",
    },
    "perp-xemm-bnb-grvt-lighter-2": {
        "schema": 1, "run_number": 2, "run_folder": "perp-xemm-bnb-grvt-lighter-2", "container": "hb1",
        "settings": "conf_perp_xemm_bnb_grvt_lighter", "style": "Perps XEMM", "pair": "BNB",
        "venues": ["GRVT", "Lighter"], "start_utc": "2026-12-13T13:32:40Z", "end_utc": "2026-12-13T13:46:18Z",
        "duration": "13 min",
        "net_pnl_usd": -0.031279, "volume_usd": 72.11, "fills": 4, "funding_usd": 0,
        "result": "Fail", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T15:37:40Z",
    },
}
# Run 2's fills and orders as hb1's strategy file recorded them, after run 1's. The last
# two fills closed the hedge.
HB1_RUN2_FILLS = [
    ("grvt_perpetual", "BNB", "USDT", 1797168907000, "SELL", 450750000, 40000, -18),
    ("lighter_perpetual", "BNB", "USDC", 1797168909000, "BUY", 450680900, 40000, 0),
    ("grvt_perpetual", "BNB", "USDT", 1797168912000, "BUY", 450990000, 40000, 8117),
    ("lighter_perpetual", "BNB", "USDC", 1797168912000, "SELL", 450341400, 40000, 0),
]
HB1_RUN2_ORDERS = [
    (f"r2-{index}", moment)
    for index, moment in enumerate(
        (1797168801000, 1797168822000, 1797168840000, 1797168857000,
         1797168895000, 1797168907000, 1797168911000, 1797168911000)
    )
]
RUN2_ROW = {"run": "Run 2", "meta": "Dec 13 · 13 min", "cells": ["Fail", "−$0.0313", "$72.11", "4", "13 min"]}
RUN1_ROW = {"run": "Run 1", "meta": "Dec 13 · 3 h 43 min", "cells": ["Fail", "−$0.0293", "$72.83", "4", "3 h 43 min"]}

# The Spot XEMM card's run-summary.json files as the host holds them: run 3 recorded no
# fills and the review never read its start or its duration.
SPOT_RUN_SUMMARIES = {
    "spot-xemm-hl-binance-sol-1": {
        "schema": 1, "run_number": 1, "run_folder": "spot-xemm-hl-binance-sol-1", "container": "hummingbot",
        "settings": "conf_v2_with_controllers_spot_xemm", "style": "Spot XEMM", "pair": "SOL",
        "venues": ["Hyperliquid", "Binance"], "start_utc": "2026-12-12T15:05:03Z",
        "end_utc": "2026-12-12T15:18:37Z", "duration": "13 min",
        "net_pnl_usd": -0.02, "volume_usd": 35.875312, "fills": 3, "funding_usd": None,
        "result": "Fail", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T16:36:00Z",
    },
    "spot-xemm-hl-binance-sol-2": {
        "schema": 1, "run_number": 2, "run_folder": "spot-xemm-hl-binance-sol-2", "container": "hummingbot",
        "settings": "conf_v2_with_controllers_spot_xemm", "style": "Spot XEMM", "pair": "SOL",
        "venues": ["Hyperliquid", "Binance"], "start_utc": "2026-12-12T17:05:46Z",
        "end_utc": "2026-12-12T17:35:23Z", "duration": "29 min",
        "net_pnl_usd": -0.05, "volume_usd": 71.748477, "fills": 6, "funding_usd": None,
        "result": "Fail", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T16:36:00Z",
    },
    "spot-xemm-hl-binance-sol-3": {
        "schema": 1, "run_number": 3, "run_folder": "spot-xemm-hl-binance-sol-3", "container": "hummingbot",
        "settings": "conf_v2_with_controllers_spot_xemm", "style": "Spot XEMM", "pair": "SOL",
        "venues": ["Hyperliquid", "Binance"], "start_utc": None,
        "end_utc": "2026-12-13T04:33:51Z", "duration": None,
        "net_pnl_usd": 0, "volume_usd": 0, "fills": 0, "funding_usd": None,
        "result": "Fail", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T16:36:00Z",
    },
    "spot-xemm-hl-binance-sol-4": {
        "schema": 1, "run_number": 4, "run_folder": "spot-xemm-hl-binance-sol-4", "container": "hummingbot",
        "settings": "conf_v2_with_controllers_spot_xemm", "style": "Spot XEMM", "pair": "SOL",
        "venues": ["Hyperliquid", "Binance"], "start_utc": "2026-12-13T04:51:06Z",
        "end_utc": "2026-12-13T05:20:46Z", "duration": "29 min",
        "net_pnl_usd": 0, "volume_usd": 0, "fills": 0, "funding_usd": None,
        "result": "Untested", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-13T16:36:00Z",
    },
}
SPOT4_ROW = {"run": "Run 4", "meta": "Dec 13 · 29 min", "cells": ["Untested", "$0.0000", "$0.0000", "0", "29 min"]}
SPOT3_ROW = {"run": "Run 3", "meta": "Dec 13 · not read", "cells": ["Fail", "$0.0000", "$0.0000", "0", "not read"]}
SPOT2_ROW = {"run": "Run 2", "meta": "Dec 13 · 29 min", "cells": ["Fail", "−$0.0500", "$71.75", "6", "29 min"]}
SPOT1_ROW = {"run": "Run 1", "meta": "Dec 12 · 13 min", "cells": ["Fail", "−$0.0200", "$35.88", "3", "13 min"]}


class RunSummaryTest(unittest.TestCase):
    """The hb1 data folder as it stands on the host: one strategy file that both runs
    wrote to, and run 1's close-out files whose settings files are gone."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.runs = self.base / "runs"
        self.runs.mkdir()
        self.hb1 = self.base / "hb1"
        self.write_bot(self.hb1, "conf_perp_xemm_bnb_grvt_lighter.yml", "perp_xemm_hl_binance.py")
        self.hummingbot = self.base / "hummingbot"
        self.write_bot(self.hummingbot, "conf_v2_with_controllers_spot_xemm.yml", "v2_with_controllers.py")
        server.TRADING_CACHE.clear()
        server.RUN_SUMMARY_CACHE.clear()

    def write_bot(self, root, settings, script):
        (root / "data").mkdir(parents=True)
        (root / "conf" / "scripts").mkdir(parents=True)
        (root / "logs").mkdir()
        (root / "conf" / "scripts" / settings).write_text(f"script_file_name: {script}\n", encoding="utf-8")
        (root / "logs" / f"logs_{settings[:-4]}.log").write_text("", encoding="utf-8")

    def write_hb1_trades(self, run2_close_in_close_out_files=False):
        strategy_fills = HB1_STRATEGY_FILLS + HB1_RUN2_FILLS
        close_fills = {name: list(fills) for name, fills in HB1_CLOSE_FILLS.items()}
        if run2_close_in_close_out_files:
            strategy_fills = HB1_STRATEGY_FILLS + HB1_RUN2_FILLS[:2]
            close_fills["conf_perp_close_both_grvt.sqlite"].append(HB1_RUN2_FILLS[2])
            close_fills["conf_perp_close_both_lighter.sqlite"].append(HB1_RUN2_FILLS[3])
        make_trading_db(
            self.hb1 / "data" / "conf_perp_xemm_bnb_grvt_lighter.sqlite",
            strategy_fills,
            [("a", 1797135601000)] + HB1_RUN2_ORDERS,
        )
        for name, fills in close_fills.items():
            make_trading_db(self.hb1 / "data" / name, fills, [(f"c{i}", row[3]) for i, row in enumerate(fills)])

    def write_summary(self, folder, body):
        path = self.runs / folder / "06-review" / "run-summary.json"
        path.parent.mkdir(parents=True)
        path.write_text(body if isinstance(body, str) else json.dumps(body, indent=2), encoding="utf-8")

    # Labels as bot-labels.example.yml gives them. cards() patches load_labels with these so a
    # test never reads /var/lib/openbot/bot-labels.yml, which only some machines have.
    HOST_LABELS = {
        "hb1": {"phase": "Live Run Test", "style": "Perps XEMM"},
        "hummingbot": {"phase": "Live Run Test", "style": "Spot XEMM"},
    }

    def cards(self, labels=HOST_LABELS):
        roots = {"hb1": self.hb1, "hummingbot": self.hummingbot}

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200, [{"name": "hb1", "status": "running"}, {"name": "hummingbot", "status": "running"}]
                ),
                "/accounts/": (200, []),
                "/accounts/gateway/wallets": (503, None),
                "/bot-orchestration/bot-runs": (200, {}),
            }.get(path, (404, None))

        with mock.patch.object(server, "api_get", fake_api), mock.patch.object(
            server, "instance_root", roots.get
        ), mock.patch.object(server, "strategy_note", lambda name: ""), mock.patch.object(
            server, "RUNS_ROOT", self.runs
        ), mock.patch.object(server, "load_labels", lambda: labels):
            rows, _note = server.build_rows()
        return {card["container"]: card["trade"] for card in parse(rows).cards}

    def test_runs_are_grouped_per_card_and_the_strip_shows_the_newest_with_its_own_numbers(self):
        self.write_hb1_trades()
        for folder, body in HB1_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        # A run of another settings file on the same bot belongs to another group.
        self.write_summary(
            "perp-xemm-sol-grvt",
            {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"], "run_number": 4, "settings": "conf_perp_xemm_sol_grvt"},
        )

        cards = self.cards()

        hb1 = cards["hb1"]
        self.assertEqual(hb1["run"], "Run 2 \u00b7 since Dec 13, 9:32 PM")
        self.assertEqual(
            hb1["nums"],
            {"P&L": "\u2212$0.0313", "Volume": "$72.11", "Fills": "4", "Duration": "13 min"},
        )
        self.assertEqual(
            hb1["note"], "Reviewed \u00b7 ended Dec 13, 9:46 PM \u00b7 Result Fail \u00b7 USDT and USDC counted as $1"
        )
        self.assertEqual(hb1["all_runs_link"], "All Runs")
        self.assertEqual(hb1["all_runs_columns"], ["Run", "Result", "P&L", "Vol", "Fills", "Duration"])
        self.assertEqual(hb1["all_runs"], [RUN2_ROW, RUN1_ROW])
        self.assertEqual(cards["hummingbot"]["run"], "Run # not set")
        self.assertEqual(cards["hummingbot"]["all_runs"], [])

    def test_all_runs_lists_the_only_finished_run_when_the_card_has_one(self):
        # HUD-33: one finished run still gets the All Runs link with that one row.
        self.write_hb1_trades()
        self.write_summary("perp-xemm-bnb-grvt-lighter-2", HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"])

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["run"], "Run 2 \u00b7 since Dec 13, 9:32 PM")
        self.assertEqual(hb1["all_runs_link"], "All Runs")
        self.assertEqual(hb1["all_runs"], [RUN2_ROW])

    def test_fills_after_the_last_summary_count_as_a_live_run_from_every_trade_file(self):
        # Run 2 closed its hedge through the close-out files, which have no settings file
        # and also hold run 1's close from before run 1 ended.
        self.write_hb1_trades(run2_close_in_close_out_files=True)
        self.write_summary("perp-xemm-bnb-grvt-lighter", HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"])

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["run"], "Run 2 (live, not reviewed) \u00b7 since Dec 13, 9:33 PM")
        self.assertEqual(
            hb1["nums"],
            {"P&L": "\u2212$0.0313", "Volume": "$72.11", "Fills": "4", "Duration": ""},
        )
        self.assertEqual(hb1["note"], "Last fill Dec 13, 9:35 PM \u00b7 USDT and USDC counted as $1")
        self.assertEqual(hb1["all_runs_link"], "All Runs")
        self.assertEqual(hb1["all_runs"], [RUN1_ROW])

    def test_a_one_off_connector_test_file_is_not_a_live_run(self):
        # A test order placed after the last summary is not a run, so the card keeps the
        # reviewed run instead of showing the next run number as live.
        self.write_hb1_trades()
        for folder, body in HB1_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        make_trading_db(
            self.hb1 / "data" / "conf_spot_binance_once.sqlite",
            [("binance", "SOL", "USDT", 1797300000000, "BUY", 54_920_000, 600_000, 0)],
            [("t", 1797300000000)],
        )

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["run"], "Run 2 · since Dec 13, 9:32 PM")
        self.assertNotIn("live", hb1["run"])

    def test_a_later_run_of_the_other_xemm_type_is_not_a_live_run(self):
        self.write_hb1_trades()
        for folder, body in HB1_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        make_trading_db(
            self.hb1 / "data" / "conf_v2_with_controllers_spot_xemm_sol.sqlite",
            [("binance", "SOL", "USDT", 1797300000000, "BUY", 54_920_000, 600_000, 0)],
            [("t", 1797300000000)],
        )

        self.assertEqual(self.cards()["hb1"]["run"], "Run 2 · since Dec 13, 9:32 PM")

    def test_a_new_summary_replaces_the_live_count(self):
        self.write_hb1_trades(run2_close_in_close_out_files=True)
        self.write_summary("perp-xemm-bnb-grvt-lighter", HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"])
        self.cards()
        # Numbers unlike the live count (72.11 over 4 fills) show which one the card used.
        self.write_summary(
            "perp-xemm-bnb-grvt-lighter-2",
            {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"], "volume_usd": 72.12, "fills": 5},
        )

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["run"], "Run 2 \u00b7 since Dec 13, 9:32 PM")
        self.assertEqual(
            hb1["nums"],
            {"P&L": "\u2212$0.0313", "Volume": "$72.12", "Fills": "5", "Duration": "13 min"},
        )

    def test_a_card_with_no_summary_files_keeps_todays_count_and_says_run_not_set(self):
        self.write_hb1_trades()

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["run"], "Run # not set \u00b7 since Dec 13, 12:20 PM")
        # Both runs added together, as the live card showed them before run numbers.
        self.assertEqual(
            hb1["nums"],
            {"P&L": "\u2212$0.0289", "Volume": "$108.41", "Fills": "6", "Duration": ""},
        )
        self.assertEqual((hb1["all_runs_link"], hb1["all_runs"]), ("", []))

    def test_a_bad_json_or_unknown_schema_file_is_skipped_and_logged(self):
        self.write_hb1_trades()
        for folder, body in HB1_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        whole = json.dumps({**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"], "run_number": 3}, indent=2)
        self.write_summary("perp-xemm-bnb-grvt-lighter-3", whole[: len(whole) // 2])
        self.write_summary("perp-xemm-bnb-grvt-lighter-4", {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"], "schema": 2})

        with self.assertLogs("bot-page", "WARNING") as logged:
            cards = self.cards()

        self.assertIn("run summary skipped (perp-xemm-bnb-grvt-lighter-3): bad JSON", "\n".join(logged.output))
        self.assertIn("run summary skipped (perp-xemm-bnb-grvt-lighter-4): unknown schema", "\n".join(logged.output))
        self.assertEqual(cards["hb1"]["run"], "Run 2 \u00b7 since Dec 13, 9:32 PM")
        self.assertEqual(cards["hb1"]["all_runs"], [RUN2_ROW, RUN1_ROW])
        self.assertEqual(cards["hummingbot"]["run"], "Run # not set")

    def test_a_value_the_review_did_not_read_says_not_read(self):
        self.write_hb1_trades()
        self.write_summary(
            "perp-xemm-bnb-grvt-lighter-2",
            {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"], "net_pnl_usd": None, "fills": None},
        )

        hb1 = self.cards()["hb1"]

        self.assertEqual(
            hb1["nums"],
            {"P&L": "not read", "Volume": "$72.11", "Fills": "not read", "Duration": "13 min"},
        )

    def test_duration_text_is_printed_as_written_from_the_summary(self):
        # HUD-33: duration is the file's text, never worked out from start/end.
        self.write_hb1_trades()
        self.write_summary(
            "perp-xemm-bnb-grvt-lighter-2",
            {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"], "duration": "13 min"},
        )

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["nums"]["Duration"], "13 min")
        self.assertEqual(hb1["all_runs"][0]["cells"][4], "13 min")

    def test_a_missing_or_null_duration_says_not_read(self):
        # HUD-35: a duration the review did not write is printed as not read, never blank
        # and never worked out from start_utc and end_utc.
        self.write_hb1_trades()
        body = {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"]}
        del body["duration"]
        self.write_summary("perp-xemm-bnb-grvt-lighter-2", body)
        self.write_summary(
            "perp-xemm-bnb-grvt-lighter",
            {**HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"], "duration": None},
        )

        hb1 = self.cards()["hb1"]

        self.assertEqual(hb1["nums"]["Duration"], "not read")
        self.assertEqual(hb1["all_runs"][0]["cells"][4], "not read")
        self.assertEqual(hb1["all_runs"][1]["cells"][4], "not read")

    def test_a_spot_card_shows_only_its_last_run(self):
        # HUD-35: the last run prints its own file's result and duration, 0 fills included.
        # HUD-107: only that run stays on a Spot XEMM card, the Runs page lists every one, and
        # a bot running Spot XEMM under an outdated Perps XEMM label gets the same card.
        for folder, body in SPOT_RUN_SUMMARIES.items():
            self.write_summary(folder, body)

        for style in ("Spot XEMM", "Perps XEMM"):
            with self.subTest(label=style):
                labels = {**self.HOST_LABELS, "hummingbot": {"phase": "Live Run Test", "style": style}}
                spot = self.cards(labels)["hummingbot"]

                self.assertEqual(spot["run"], "Run 4 · since Dec 13, 12:51 PM")
                self.assertEqual(
                    spot["nums"],
                    {"P&L": "$0.0000", "Volume": "$0.0000", "Fills": "0", "Duration": "29 min"},
                )
                self.assertEqual(
                    spot["note"],
                    "Reviewed · ended Dec 13, 1:20 PM · Result Untested · USDT and USDC counted as $1",
                )
                self.assertEqual((spot["all_runs_link"], spot["all_runs"]), ("", []))




class MoneyFormatTest(unittest.TestCase):
    def test_money_follows_the_plans_decimals(self):
        self.assertEqual(server.money(Decimal("0.002406"), signed=True), "+$0.0024")
        self.assertEqual(server.money(Decimal("-0.028865"), signed=True), "\u2212$0.0289")
        self.assertEqual(server.money(Decimal("72.828164")), "$72.83")
        self.assertEqual(server.money(Decimal("12345.6")), "$12,346")


class FakeBridge:
    """Stands in for docker exec, answering the way hb_bridge.py does."""

    def __init__(self, totals=None, fail=None, delay=0.0, connectors=None):
        self.totals = BRIDGE_TOTALS if totals is None else totals
        self.fail = fail
        self.delay = delay
        self.connectors = connectors
        self.calls = []

    def __call__(self, argv, **kwargs):
        argv = list(argv)
        # Only stand in for hb_bridge.py docker exec; docker inspect for API creds and
        # other host commands must not be counted as bridge balance/connector calls.
        if not argv or argv[-1] not in {"balances", "balance", "connectors", "strategies", "status"}:
            return subprocess.CompletedProcess(argv, 1, "", "not bridge")
        self.calls.append({"argv": argv, "input": kwargs.get("input")})
        if self.delay:
            time.sleep(self.delay)
        if self.fail == "timeout":
            raise subprocess.TimeoutExpired(argv, server.BRIDGE_TIMEOUT)
        if self.fail == "exit":
            return subprocess.CompletedProcess(argv, 1, "", "")
        if self.fail == "json":
            return subprocess.CompletedProcess(argv, 0, "not json", "")
        if self.fail == "error":
            body = json.dumps({"ok": False, "error": "login failed: InvalidPasswordError"})
            return subprocess.CompletedProcess(argv, 0, body, "")
        container = argv[3]
        if argv[-1] == "connectors":
            if self.connectors is None:
                keys = sorted((self.totals.get(container) or {}).keys())
            elif isinstance(self.connectors, dict):
                keys = list(self.connectors.get(container, []))
            else:
                keys = list(self.connectors)
            body = json.dumps({"ok": True, "connectors": keys})
            return subprocess.CompletedProcess(argv, 0, body, "")
        body = json.dumps({"ok": True, "balances": self.totals.get(container, {})})
        return subprocess.CompletedProcess(argv, 0, body, "")


BRIDGE_TOTALS = {
    "hb1": {
        "grvt_perpetual": {"BNB": "0.1234", "USDT": "128.4", "USDC": "0", "USD1": "9.99"},
        "lighter_perpetual": {"USDC": "96.156", "WLFI": "100"},
        "binance_perpetual": {"USDT": "50.00"},
    },
    "hummingbot": {
        "hyperliquid": {"USOL": "1.85", "USDC": "40.1", "USD1": "9.99", "WLFI": "100"},
        "binance": {"SOL": "12.5", "USDT": "350", "BNB": "1.234"},
    },
}

HB1_LEGS = ("grvt_perpetual", "lighter_perpetual")
HB1_PAIRS = ("BNB-USDT", "BNB-USDC")
SPOT_LEGS = ("hyperliquid", "binance")
SPOT_PAIRS = ("USOL-USDC", "SOL-USDT")


class BalancesTest(unittest.TestCase):
    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")
        # Never the host's own labels file, whose types change with the real bots.
        no_labels = mock.patch.object(server, "LABELS_PATH", self.folder / "no-labels.yml")
        no_labels.start()
        self.addCleanup(no_labels.stop)

    def fetch(self, bridge, container="hb1", connectors=HB1_LEGS, pairs=HB1_PAIRS, password=None):
        with mock.patch.object(server, "BRIDGE_PASSWORD", password or self.password), mock.patch.object(
            server.subprocess, "run", bridge
        ):
            return server.balances_for(container, list(connectors), list(pairs))

    def build(self, bridge, containers, roots, notes=None):
        def fake_api(path):
            return {
                "/docker/active-containers": (200, containers),
                "/accounts/": (200, []),
                "/accounts/gateway/wallets": (503, None),
                "/bot-orchestration/bot-runs": (200, {}),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "instance_root", lambda name: roots.get(name)), mock.patch.object(
            server, "strategy_note", lambda name: (notes or {}).get(name, "")
        ), mock.patch.object(server.subprocess, "run", bridge):
            return server.build_rows()

    def hb1_root(self):
        root = self.folder / "hb1"
        write_instance(
            root,
            {"conf_perp_xemm_bnb_grvt_lighter.yml": HB1_PERP_XEMM},
            {},
            [("logs_conf_perp_xemm_bnb_grvt_lighter.log", 0)],
        )
        return root

    def test_each_strategy_venue_shows_traded_assets_to_two_decimals(self):
        # HUD-22: amounts trim to two decimals; only pair base/quote assets are kept.
        balances = self.fetch(FakeBridge())

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]

        self.assertEqual(card["balances"]["heading"], "Balances")
        self.assertEqual(
            card["balances"]["rows"],
            [["GRVT", "0.12 BNB · 128.40 USDT"], ["Lighter", "96.16 USDC"]],
        )
        self.assertTrue(
            card["balances"]["note"].startswith("Reported by the exchanges · as of "),
            card["balances"]["note"],
        )

    def test_spot_xemm_lists_only_pair_assets_not_wallet_dust(self):
        # HUD-22: Spot XEMM pairs USOL-USDC and SOL-USDT keep USOL, USDC, USDT, SOL only.
        balances = self.fetch(
            FakeBridge(), container="hummingbot", connectors=SPOT_LEGS, pairs=SPOT_PAIRS
        )

        card = parse([
            make_row(
                "hummingbot",
                style="Spot XEMM",
                script="spot.py",
                legs=[
                    ("Hyperliquid", "hyperliquid", "USOL-USDC"),
                    ("Binance", "binance", "SOL-USDT"),
                ],
                balances=balances,
            )
        ]).cards[0]

        self.assertEqual(
            card["balances"]["rows"],
            [["Hyperliquid", "40.10 USDC · 1.85 USOL"], ["Binance", "12.50 SOL · 350.00 USDT"]],
        )
        shown = " ".join(row[1] for row in card["balances"]["rows"])
        self.assertNotIn("USD1", shown)
        self.assertNotIn("WLFI", shown)
        self.assertNotIn("BNB", shown)

    def test_btc_balance_shows_five_places(self):
        # HUD-67: two places showed 0.00642318 BTC as 0.01, half again its value.
        totals = {"hummingbot": {"binance": {"BTC": "0.00642318", "USDT": "1250.40"}}}
        balances = self.fetch(
            FakeBridge(totals=totals), container="hummingbot", connectors=("binance",), pairs=("BTC-USDT",)
        )

        card = parse([make_row("hummingbot", style="Directional", script="btc.py", balances=balances)]).cards[0]

        self.assertEqual(card["balances"]["rows"], [["Binance", "0.00642 BTC · 1250.40 USDT"]])

    def test_a_traded_asset_with_zero_balance_is_left_out(self):
        # HUD-22: zero balances stay hidden even when the asset is on a pair.
        totals = {"hb1": {"grvt_perpetual": {"BNB": "0.000000", "USDT": "10"}}}
        balances = self.fetch(
            FakeBridge(totals=totals), connectors=("grvt_perpetual",), pairs=("BNB-USDT",)
        )

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]

        self.assertEqual(card["balances"]["rows"], [["GRVT", "10.00 USDT"]])

    def test_a_venue_whose_balances_are_all_zero_says_no_balance(self):
        totals = {"hb1": {"grvt_perpetual": {"USDC": "0.000000"}}}
        balances = self.fetch(
            FakeBridge(totals=totals), connectors=("grvt_perpetual",), pairs=("BNB-USDC",)
        )

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]

        self.assertEqual(card["balances"]["rows"], [["GRVT", "no balance"]])
        self.assertTrue(card["balances"]["note"].startswith("Reported by the exchanges · as of "))

    def test_a_venue_the_exchange_refused_says_unavailable(self):
        totals = {"hb1": {"grvt_perpetual": {"USDT": "128.40"}}}
        bridge = FakeBridge(totals=totals, connectors={"hb1": ["grvt_perpetual", "lighter_perpetual"]})

        balances = self.fetch(bridge)

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]
        self.assertEqual(
            card["balances"]["rows"],
            [["GRVT", "128.40 USDT"], ["Lighter", "Unavailable"]],
        )

    def test_a_venue_without_a_key_file_says_no_keys_on_this_host(self):
        # HUD-45 fix 3: a missing key file is not an exchange refusal.
        totals = {"hb1": {"grvt_perpetual": {"USDT": "128.40"}}}
        bridge = FakeBridge(totals=totals, connectors={"hb1": ["grvt_perpetual"]})

        balances = self.fetch(bridge)

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]
        self.assertEqual(
            card["balances"]["rows"],
            [["GRVT", "128.40 USDT"], ["Lighter", "No keys on this host"]],
        )
        self.assertTrue(balances["venues"][1]["no_keys"])

    def test_a_card_with_no_strategy_venue_asks_no_exchange(self):
        bridge = FakeBridge()

        balances = self.fetch(bridge, connectors=())

        card = parse([make_row("hb1", style="Perps XEMM", script="perp.py", balances=balances)]).cards[0]
        self.assertEqual(balances, {"state": "empty"})
        self.assertEqual(card["balances"]["note"], "No strategy venue to ask")
        self.assertEqual(bridge.calls, [])

    def test_a_second_page_build_inside_ten_minutes_reuses_the_fetch(self):
        bridge = FakeBridge()

        first = self.fetch(bridge)
        second = self.fetch(bridge)

        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(first, second)

    def test_a_build_after_the_window_fetches_again(self):
        bridge = FakeBridge()

        with mock.patch.object(server, "BALANCE_TTL", 0):
            self.fetch(bridge)
            self.fetch(bridge)

        self.assertEqual(len(bridge.calls), 2)

    def test_two_builds_at_once_share_one_fetch(self):
        bridge = FakeBridge(delay=0.15)
        results = []

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server.subprocess, "run", bridge
        ):
            workers = [
                threading.Thread(
                    target=lambda: results.append(
                        server.balances_for("hb1", list(HB1_LEGS), list(HB1_PAIRS))
                    )
                )
                for _ in range(2)
            ]
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join()

        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(results[0], results[1])

    def test_one_bridge_call_per_container_asks_every_connector(self):
        bridge = FakeBridge()

        self.fetch(bridge)

        argv = bridge.calls[0]["argv"]
        self.assertEqual(argv[-1], "balances")
        self.assertEqual(argv[3], "hb1")
        start = argv.index("timeout")
        self.assertEqual(argv[start : start + 4], ["timeout", "-s", "KILL", str(server.BRIDGE_KILL_AFTER)])
        self.assertLess(server.BRIDGE_KILL_AFTER, server.BRIDGE_TIMEOUT)

    def test_bridge_kill_window_leaves_headroom_for_a_full_exchange_sweep(self):
        # HUD-38: live host sweeps often need 16-22s; a 20s kill blanked balances after restart.
        self.assertGreaterEqual(server.BRIDGE_KILL_AFTER, 40)
        self.assertLess(server.BRIDGE_KILL_AFTER, server.BRIDGE_TIMEOUT)
        self.assertGreaterEqual(server.BRIDGE_TIMEOUT - server.BRIDGE_KILL_AFTER, 5)

    def test_a_nonzero_bridge_exit_logs_rc_without_stdout(self):
        # HUD-38: diagnose kills (rc 137) from the log without printing amounts or secrets.
        bridge = FakeBridge(fail="exit")
        with self.assertLogs("bot-page", level="WARNING") as logged:
            balances = self.fetch(bridge)
        self.assertEqual(balances, {"state": "unavailable"})
        joined = "\n".join(logged.output)
        self.assertIn("bridge failed for hb1: rc=1", joined)
        self.assertNotIn("hunter2", joined)
        self.assertNotIn("login failed", joined)

    def test_the_card_keeps_only_the_connectors_its_strategy_names(self):
        bridge = FakeBridge()

        rows, _note = self.build(
            bridge,
            [{"name": "hb1", "status": "running"}, {"name": "hb2", "status": "running"}],
            {"hb1": self.hb1_root()},
            {"hb1": "bot program not started", "hb2": "bot program not started"},
        )

        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(bridge.calls[0]["argv"][3], "hb1")
        self.assertEqual(
            [venue["account"] for venue in rows[0]["balances"]["venues"]],
            ["grvt_perpetual", "lighter_perpetual"],
        )
        card = parse(rows).cards[0]
        self.assertNotIn("Binance", [row[0] for row in card["balances"]["rows"]])
        self.assertEqual(rows[1]["balances"], {"state": "on-standby"})

    def test_a_bot_on_standby_gets_no_strip_and_no_bridge_call(self):
        bridge = FakeBridge()

        rows, _note = self.build(bridge, [{"name": "hb2", "status": "running"}], {}, {})
        parser = parse(rows)

        self.assertEqual(parser.cards, [])
        self.assertEqual(parser.standby_names, ["hb2"])
        self.assertEqual(bridge.calls, [])

    def idle_spot_rows(self, bridge):
        with mock.patch.object(
            server, "load_labels", return_value={"hb1": {"phase": "Live Run Test", "style": "Spot XEMM"}}
        ):
            rows, _note = self.build(
                bridge, [{"name": "hb1", "status": "running"}], {"hb1": self.hb1_root()},
                {"hb1": "bot program not started"},
            )
        return rows

    def test_a_spot_container_with_no_run_of_its_type_gets_a_card_like_the_others(self):
        # Its folder holds only a perps run, whose numbers and venues must not show here.
        bridge = FakeBridge(
            totals={"hb1": {
                "okx": {"USDT": "50", "GALA": "7"}, "hyperliquid": {"USDC": "20"},
                "okx_perpetual": {"USDT": "99"}, "kucoin": {"USDT": "5"},
            }},
            connectors=["bybit", "hyperliquid", "kucoin", "okx", "okx_perpetual"],
        )
        rows = self.idle_spot_rows(bridge)
        parser = parse_type("spot-xemm", rows)

        self.assertEqual(parser.standby_names, [])
        self.assertEqual(len(parser.cards), 1)
        card = parser.cards[0]
        self.assertEqual((card["title"], card["container"]), ("Spot XEMM", "hb1"))
        self.assertEqual(card["headings"], ["Phase", "Trading", "Balances", "Container"])
        self.assertEqual(card["trade"]["run"], "No run yet")
        self.assertEqual(set(card["trade"]["nums"].values()), {"\u2014"})
        self.assertEqual(card["trade"]["note"], "No Spot XEMM run found on this container")
        self.assertEqual(
            [tuple(row) for row in card["balances"]["rows"]],
            [("Bybit", "Unavailable"), ("Hyperliquid", "20.00 USDC"), ("Okx", "50.00 USDT")],
        )
        self.assertEqual(server.pnl_sum(rows), (Decimal(0), 0))

    def test_an_idle_spot_card_survives_a_failing_bridge(self):
        rows = self.idle_spot_rows(FakeBridge(fail="exit"))
        self.assertEqual(rows[0]["balances"], {"state": "unavailable"})
        self.assertEqual([card["container"] for card in parse_type("spot-xemm", rows).cards], ["hb1"])

    def test_a_stopped_bot_program_still_shows_its_balances(self):
        bridge = FakeBridge()

        rows, _note = self.build(
            bridge,
            [{"name": "hb1", "status": "running"}],
            {"hb1": self.hb1_root()},
            {"hb1": "bot program not started"},
        )
        card = parse(rows).cards[0]

        self.assertEqual(card["pill"], "Bot has stopped")
        self.assertEqual(card["balances"]["rows"][0][0], "GRVT")
        self.assertEqual(len(bridge.calls), 1)

    def test_a_failed_bridge_call_costs_only_that_strip(self):
        for failure in ("exit", "timeout", "json", "error"):
            with self.subTest(failure=failure):
                server.BALANCE_CACHE.clear()
                server.BRIDGE_FAIL_UNTIL.clear()
                balances = self.fetch(FakeBridge(fail=failure))
                row = make_row(
                    "hb1", style="Perps XEMM", script="perp.py", note="bot program not started",
                    trading={
                        "state": "ok", "start": 1797135601000, "last_fill": 1797136963500,
                        "pnl": Decimal("0.5"), "volume": Decimal("72"), "fills": 2, "excluded": 0,
                    },
                    balances=balances,
                )

                card = parse([row]).cards[0]

                self.assertEqual(card["balances"]["note"], "Balances unavailable right now")
                self.assertEqual(card["trade"]["nums"]["Fills"], "2")
                self.assertEqual((card["title"], card["container"]), ("Perps XEMM", "hb1"))

    def test_a_failing_container_is_not_retried_during_backoff(self):
        # HUD-27: repeated BridgeError (e.g. standby hb4) must not spend the timeout again
        # until BRIDGE_FAIL_BACKOFF elapses.
        bridge = FakeBridge(fail="exit")

        first = self.fetch(bridge)
        second = self.fetch(bridge)

        self.assertEqual(first, {"state": "unavailable"})
        self.assertEqual(second, {"state": "unavailable"})
        self.assertEqual(len(bridge.calls), 1)

    def test_last_good_balances_are_kept_when_a_later_refresh_fails(self):
        # HUD-27: serve the last known bridge answer when a refresh fails after TTL.
        good = FakeBridge()
        first = self.fetch(good)
        self.assertEqual(first["state"], "ok")

        with mock.patch.object(server, "BALANCE_TTL", 0):
            second = self.fetch(FakeBridge(fail="exit"))

        self.assertEqual(second["state"], "ok")
        self.assertEqual(second["venues"], first["venues"])
        self.assertEqual(len(good.calls), 1)

    def test_page_request_returns_last_snapshot_without_waiting_on_build(self):
        # HUD-27: GET / serves the cached snapshot immediately; build_rows stays off the path.
        server.PAGE_STATE["dashboard"]["rows"] = LIVE_ROWS
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        seen = []
        handler = direct_handler("/", lambda payload: seen.append(payload.decode()))

        with mock.patch.object(server, "build_rows", side_effect=AssertionError("sync build")):
            with mock.patch.object(server, "schedule_page_refresh"):
                handler.do_GET()

        self.assertEqual(len(seen), 1)
        # HUD-80: `/` is the stats-only Dashboard; cards live on the type pages.
        self.assertIn("Dashboard", seen[0])
        self.assertIn("Updated", seen[0])
        self.assertIn("Loading", seen[0])
        self.assertNotIn('<article class="card"', seen[0])
        self.assertNotIn("hb1", seen[0])

    def test_page_request_without_snapshot_returns_loading_shell(self):
        # HUD-27: first hit before the background build finishes is a short loading page.
        server.reset_page_cache()
        seen = []
        handler = direct_handler("/accounts", lambda payload: seen.append(payload.decode()))

        with mock.patch.object(server, "schedule_page_refresh"):
            handler.do_GET()

        self.assertIn("Loading account balances", seen[0])
        self.assertIn('content="2"', seen[0])
        shell = parse_shell(seen[0])
        self.assertTrue(nav_current(shell, "Accounts"))

    def test_a_missing_password_file_skips_the_call(self):
        bridge = FakeBridge()

        balances = self.fetch(bridge, password=self.folder / "not-there")

        self.assertEqual(balances, {"state": "unavailable"})
        self.assertEqual(bridge.calls, [])

    def test_the_password_travels_on_stdin_and_reaches_no_page_or_log(self):
        secret = "s3cret-value-42"
        self.password.write_text(secret + "\n", encoding="utf-8")
        failing = FakeBridge(fail="exit")
        working = FakeBridge()
        with self.assertLogs("bot-page", level="WARNING") as captured:
            unavailable = self.fetch(failing)
            unavailable_page = server.type_page(
                "perps-xemm",
                [make_row("hb1", style="Perps XEMM", script="perp.py", balances=unavailable)],
                "",
            ).decode()
        ok = self.fetch(working)
        live_page = server.type_page(
            "perps-xemm",
            [make_row("hb1", style="Perps XEMM", script="perp.py", balances=ok)],
            "",
        ).decode()

        self.assertEqual(unavailable, {"state": "unavailable"})
        for call in failing.calls + working.calls:
            self.assertEqual(call["input"], secret + "\n")
            self.assertNotIn(secret, " ".join(call["argv"]))
        for text in (unavailable_page, live_page, "\n".join(captured.output)):
            self.assertNotIn(secret, text)


class BtcCardParser(HTMLParser):
    """Records rendered elements with their ancestors so tests assert card structure and text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.elements = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        element = {
            "tag": tag,
            "attrs": attributes,
            "classes": classes,
            "ancestors": [entry["element"] for entry in self.stack],
            "text": "",
        }
        self.stack.append({"tag": tag, "element": element})
        self.elements.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        for entry in self.stack:
            entry["element"]["text"] += data


def parse_btc(html):
    parser = BtcCardParser()
    parser.feed(html.decode() if isinstance(html, bytes) else html)
    return parser


def btc_find(parser, tag=None, cls=None, anc_tag=None, anc_cls=None, anc_attrs=None):
    found = []
    for element in parser.elements:
        if tag is not None and element["tag"] != tag:
            continue
        if cls is not None and cls not in element["classes"]:
            continue
        if anc_tag is not None or anc_cls is not None or anc_attrs is not None:
            matched = False
            for ancestor in element["ancestors"]:
                if anc_tag is not None and ancestor["tag"] != anc_tag:
                    continue
                if anc_cls is not None and anc_cls not in ancestor["classes"]:
                    continue
                if anc_attrs is not None and any(
                    str(ancestor["attrs"].get(key)) != str(value)
                    for key, value in anc_attrs.items()
                ):
                    continue
                matched = True
                break
            if not matched:
                continue
        found.append(element)
    return found


def btc_text(parser, tag=None, cls=None, anc_tag=None, anc_cls=None, anc_attrs=None):
    return [
        clean(element["text"])
        for element in btc_find(parser, tag, cls, anc_tag, anc_cls, anc_attrs)
    ]


# A made-up first start and the made-up BTC price at that second.
BTC_STARTED = 1797998400500
BTC_START_PRICE = Decimal("40000")


def btc_expected_usd(value: Decimal, signed: bool = False) -> str:
    if value < 0:
        return "\u2212$" + f"{abs(value):,.2f}"
    if signed and value > 0:
        return "+$" + f"{value:,.2f}"
    return "$" + f"{value:,.2f}"


BTC_ACCOUNT_LABELS = """\
schema: 1
accounts:
  - id: binance-sub-test03
    name: Binance sub test 03
    connector: binance.test03
    email: binance-sub-test03
    acct_type: sub
    fund_type: test
    default: true
"""


class ContainerStateTest(unittest.TestCase):
    """The card shows the container's state and the bot's state as two separate facts."""

    ROW = {"bot": "hb4", "running": "running", "note": "bot program not started", "script": "a.py", "legs": []}

    def docker(self, code=0, out=""):
        return mock.patch.object(
            server.subprocess, "run", return_value=subprocess.CompletedProcess([], code, out, ""))

    def test_idle_container_shows_both_states(self):
        with self.docker(out='{"Status":"running","StartedAt":"2026-12-23T14:00:19.968502007Z"}'):
            state = server.container_state("hb4")
        card = server.bot_card({**self.ROW, "container_state": state})
        self.assertIn("Container running since Dec 23, 10:00 PM<", card)
        self.assertIn(">Bot has stopped<", card)
        self.assertNotIn("Bot running", card)

    def test_failed_reads_say_unknown(self):
        for run in (self.docker(1), self.docker(0, "not json"), self.docker(0, "[]"), mock.patch.object(
                server.subprocess, "run", side_effect=subprocess.TimeoutExpired("docker", 15))):
            with run:
                self.assertEqual(server.container_state("hb4")["status"], "unknown")
                self.assertEqual(server.strategy_note("hb4"), "Bot state unknown")
        card = server.bot_card({**self.ROW, "note": "Bot state unknown", "container_state": {"status": "unknown"}})
        self.assertIn("Container state unknown", card)
        self.assertIn("Bot state unknown", card)
        self.assertNotIn("Bot running", card)

    def test_bot_state_comes_from_the_process_list(self):
        for out, note in (("1 sleep infinity", "bot program not started"), ("1 bash", "Bot state unknown"),
                          ("1 sleep infinity\n2 python -m hummingbot.cli.engine --name x", "")):
            with self.docker(out=out):
                self.assertEqual(server.strategy_note("hb4"), note)

    def test_a_price_feed_is_not_a_login_the_bot_runs_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = Path(tmp)
            settings = conf / "btc.yml"
            settings.write_text(
                "connector_name: binance.sub1\ntrading_pair: BTC-USDT\ncandles_connector: binance\n"
            )
            legs, _script = server.collect_markets(conf, settings)
        self.assertEqual(legs, [("binance.sub1", "BTC-USDT")])

    def test_only_the_engine_counts_as_a_running_bot(self):
        idle = "447730 /sbin/docker-init -- /bin/bash -lc exec sleep infinity\n447745 sleep infinity\n"
        python = "/home/hummingbot/.venv/bin/python"
        engine = f"502064 {python} -m hummingbot.cli.engine --name btc_manager --script-config btc_manager.yml\n"
        stopped = "bot program not started"
        for command in ("status --json", "logs", "configs", "stop", "start --controller x.yml"):
            helper = f"9 {python} /home/hummingbot/bin/hbot {command}\n"
            with self.docker(out=idle + helper):
                self.assertEqual(server.strategy_note("hummingbot"), stopped, command)
            with self.docker(out=idle + engine + helper):
                self.assertEqual(server.strategy_note("hb6"), "", command)
            with self.docker(out=helper):
                self.assertEqual(server.strategy_note("hb6"), "Bot state unknown", command)
        for line, note in ((engine, ""), (f"9 {python} bin/hummingbot_quickstart.py -f a.yml\n", ""),
                           ("9 grep hummingbot.cli.engine\n", stopped)):
            with self.docker(out="PID CMD\n" + idle + line):
                self.assertEqual(server.strategy_note("hb6"), note, line)


class BtcCardTest(unittest.TestCase):
    """The redesigned BTC Spot Directional card on its type page."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.TRADING_CACHE.clear()
        server.reset_btc_candles_cache()
        server.reset_btc_start_prices()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.TRADING_CACHE.clear)
        self.addCleanup(server.reset_btc_candles_cache)
        self.addCleanup(server.reset_btc_start_prices)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")

    def hb6_root(self, state=HB6_BTC_STATE, controller=HB6_BTC_MANAGER_CONTROLLER):
        root = self.folder / "hb6"
        write_instance(
            root,
            {"btc_manager.yml": HB6_BTC_MANAGER},
            {"btc_manager.yml": controller},
            [("logs_btc_manager.log", 0)],
        )
        (root / "data").mkdir(parents=True, exist_ok=True)
        if state is not None:
            (root / "data" / "btc_manager_state.json").write_text(state, encoding="utf-8")
        return root

    def build_page(
        self,
        root,
        answer=None,
        fetch_candles=None,
        style="BTC Spot Directional",
        page_slug="btc-spot-directional",
        reset_candles=True,
        started=BTC_STARTED,
        start_price=BTC_START_PRICE,
        running=True,
    ):
        server.reset_btc_start_prices()
        if reset_candles:
            server.reset_btc_candles_cache()
            server.BALANCE_CACHE.clear()
            server.BALANCE_LOCKS.clear()
            server.BRIDGE_FAIL_UNTIL.clear()
        labels = self.folder / "bot-labels.yml"
        labels.write_text(
            f"hb6:\n  phase: Initial Connector Test\n  style: {style}\n", encoding="utf-8"
        )
        account_labels = self.folder / "account-labels.yml"
        account_labels.write_text(BTC_ACCOUNT_LABELS, encoding="utf-8")
        if answer is None:
            answer = {"BTC": "0.02979235", "USDT": "0"}
        bridge = FakeBridge(
            totals={"hb6": {"binance.test03": answer}},
            connectors={"hb6": ["binance.test03"]},
        )
        if fetch_candles is None:
            fetch_candles = lambda: list(BTC_CANDLES)

        def fake_api(path):
            return {
                "/docker/active-containers": (200, [{"name": "hb6", "status": "running"}]),
                "/accounts/": (200, []),
                "/accounts/gateway/wallets": (503, None),
                "/bot-orchestration/bot-runs": (200, {}),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "instance_root", lambda name: root), mock.patch.object(
            server, "strategy_note", lambda name: ""
        ), mock.patch.object(
            server, "controller_running", lambda name, stem: running
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "LABELS_PATH", labels
        ), mock.patch.object(
            server, "ACCOUNT_LABELS_PATH", account_labels
        ), mock.patch.object(
            server, "fetch_btc_candles", fetch_candles
        ), mock.patch.object(
            server, "read_btc_started", lambda root, settings: started
        ), mock.patch.object(
            server, "fetch_btc_price_at", lambda second_ms: start_price
        ):
            rows, note = server.build_rows()
        page = server.type_page(page_slug, rows, note).decode()
        return rows, page

    def state_tiles(self, parser):
        tiles = {}
        for div in btc_find(parser, "div", cls="st"):
            heading = clean(" ".join(
                child["text"] for child in btc_find(parser, "h3") if div in child["ancestors"]
            ))
            value = clean(" ".join(
                child["text"] for child in btc_find(parser, "p", cls="st-v") if div in child["ancestors"]
            ))
            sub = clean(" ".join(
                child["text"] for child in btc_find(parser, "p", cls="st-s") if div in child["ancestors"]
            ))
            tiles[heading] = {"value": value, "sub": sub}
        return tiles

    def test_card_values_and_sections_come_from_hb6_real_settings_state_and_candles(self):
        root = self.hb6_root()
        rows, page = self.build_page(root)
        self.assertEqual(len(rows), 1)
        parser = parse_btc(page)
        card = btc_find(parser, "article", cls="btc-card")
        self.assertEqual(len(card), 1)
        self.assertEqual(card[0]["attrs"].get("data-style"), "btc")
        grids = btc_find(parser, "div", cls="grid")
        self.assertTrue(grids)
        self.assertTrue(all("btc-grid" in grid["classes"] for grid in grids))

        latest = BTC_CANDLES[-1]
        price = Decimal(str(latest["close"]))
        starting_btc = Decimal("0.02979235")
        start_capital = starting_btc * BTC_START_PRICE
        worth_now = starting_btc * price
        change_pct = abs((price - Decimal(str(latest["open"]))) / Decimal(str(latest["open"])) * 100)

        self.assertEqual(btc_text(parser, "h2", anc_tag="article", anc_cls="btc-card"), ["BTC Spot Directional"])
        self.assertEqual(btc_text(parser, "span", cls="pill"), ["Bot running"])
        self.assertEqual(btc_text(parser, "span", cls="chip-real"), ["Real orders"])
        venue = btc_find(parser, "div", cls="btc-venue")
        self.assertEqual(len(venue), 1)
        self.assertIn("Binance", clean(venue[0]["text"]))
        self.assertIn("binance-sub-test03", clean(venue[0]["text"]))
        self.assertIn("BTC-USDT", clean(venue[0]["text"]))
        self.assertEqual(
            btc_text(parser, "span", cls="chip", anc_cls="btc-venue"),
            ["spot", "sub", "test"],
        )
        self.assertEqual(btc_text(parser, "span", cls="pair"), ["BTC-USDT"])
        self.assertEqual(btc_text(parser, "strong", cls="btc-now-price"), [btc_expected_usd(price)])
        change_text = btc_text(parser, "span", cls="btc-now-change")[0]
        self.assertIn("\u25bc", change_text)
        self.assertIn(f"{change_pct:.2f}%", change_text)
        self.assertIn("since the 8:00 AM daily open", change_text)

        headings = btc_text(parser, "h3", anc_tag="article", anc_cls="btc-card")
        for wanted in (
            "Start capital", "P&L", "Balances \u00b7 Binance", "Round mode",
            "Sold, waiting to buy back", "Loss stop", "Activity", "Script", "Container",
        ):
            self.assertIn(wanted, headings)
        for removed in ("Phase", "Trading", "Venues", "Pairs", "Duration", "All Runs"):
            self.assertNotIn(removed, headings)
        card_text = clean(card[0]["text"])
        self.assertNotIn("Run #", card_text)
        self.assertNotIn("Phase", card_text)

        self.assertEqual(btc_text(parser, "p", cls="t-big"), [btc_expected_usd(start_capital)])
        self.assertIn(
            f"0.02979235 BTC at $40,000.00, the price at the start, {server.manila_time(BTC_STARTED)}",
            btc_text(parser, "p", cls="t-sub", anc_cls="tile-start")[0],
        )
        pnl_tile = btc_find(parser, "section", cls="tile-pnl")[0]
        pnl_mid = clean(" ".join(
            child["text"] for child in btc_find(parser, "p", cls="t-mid") if pnl_tile in child["ancestors"]
        ))
        gain = worth_now - start_capital
        self.assertEqual(
            pnl_mid, f"{btc_expected_usd(gain, signed=True)}+{gain / start_capital * 100:.2f}%"
        )
        self.assertEqual(
            btc_text(parser, "p", cls="t-sub", anc_cls="tile-pnl"),
            ["Balances now minus start capital"],
        )

        balance_tile = btc_find(parser, "section", cls="tile-bal")[0]
        self.assertEqual(
            btc_text(parser, "h3", anc_tag="section", anc_cls="tile-bal"),
            ["Balances \u00b7 Binance"],
        )
        self.assertEqual(
            btc_text(parser, "dd", cls="qty", anc_cls="tile-bal"), ["0.02979", "0.00"]
        )
        self.assertEqual(
            btc_text(parser, "dd", cls="val", anc_cls="tile-bal"),
            [btc_expected_usd(worth_now), "$0.00"],
        )
        self.assertEqual(
            btc_text(parser, "p", cls="t-total", anc_cls="tile-bal"),
            [f"Total{btc_expected_usd(worth_now)}"],
        )
        self.assertEqual(
            btc_text(parser, "p", cls="alloc-t", anc_cls="tile-bal"),
            ["BTC 100%USDT 0%"],
        )
        self.assertTrue(
            btc_text(parser, "p", cls="t-sub", anc_cls="tile-bal")[-1].startswith(
                "Reported by the exchange \u00b7 "
            )
        )

        tiles = self.state_tiles(parser)
        self.assertEqual(
            tiles["Round mode"],
            {
                "value": "Sells 48,800 \u00b7 49,200 \u00b7 49,600",
                "sub": "Buy back 46,500 \u00b7 exits above 51,500",
            },
        )
        self.assertEqual(
            tiles["Sold, waiting to buy back"],
            {
                "value": "0 of 3 slices",
                "sub": "Slices are 40% \u00b7 20% \u00b7 20% of the starting BTC",
            },
        )
        self.assertEqual(
            tiles["Loss stop"],
            {
                "value": "0.00% used of 3%",
                "sub": "Halts and buys back at a 3% BTC loss",
            },
        )
        self.assertEqual(
            tiles["Activity"],
            {
                "value": "0 fills \u00b7 Volume \u2014",
                "sub": "0 closed trades \u00b7 +0.00000 BTC",
            },
        )
        self.assertEqual(
            [(mode["classes"], clean(mode["text"])) for mode in btc_find(parser, "span", cls="mode")],
            [
                (["mode", "on"], "Round number"),
                (["mode", "on"], "Daily candle sell"),
                (["mode", "on"], "Wick buy-back"),
                (["mode", "off"], "Rally off"),
                (["mode", "off"], "Dump off"),
            ],
        )
        self.assertEqual(
            btc_text(parser, "code", anc_tag="footer", anc_cls="btc-foot"),
            ["v2_with_controllers.py", "btc_manager.yml", "hb6"],
        )

    def test_pnl_is_balances_minus_start_capital_while_a_sold_slice_waits(self):
        state = json.loads(HB6_BTC_STATE)
        state["lots"] = [{
            "slice": 1, "mode": "round", "btc": 0.01191694, "usdt": 591.0, "carry": 0.0,
            "back": 0.0, "px": 49588.0, "buy_px": 46500.0, "level": 50000,
            "stop_px": 51500.0, "exit": "",
        }]
        root = self.hb6_root(state=json.dumps(state))
        answer = {"BTC": "0.01787541", "USDT": "554.62"}
        _, page = self.build_page(root, answer=answer)
        parser = parse_btc(page)
        price = Decimal(str(BTC_CANDLES[-1]["close"]))
        start_capital = Decimal("0.02979235") * BTC_START_PRICE
        total = Decimal("0.01787541") * price + Decimal("554.62")
        pnl = total - start_capital
        pnl_pct = pnl / start_capital * 100
        pct_sign = "+" if pnl_pct > 0 else "−" if pnl_pct < 0 else ""
        expected_text = (
            f"{btc_expected_usd(pnl, signed=True)}{pct_sign}{abs(pnl_pct):.2f}%"
        )
        self.assertEqual(
            clean(" ".join(btc_text(parser, "p", cls="t-mid", anc_cls="tile-pnl"))),
            clean(expected_text),
        )
        self.assertEqual(
            btc_text(parser, "dd", cls="val", anc_cls="tile-bal"),
            [
                btc_expected_usd(Decimal("0.01787541") * price),
                btc_expected_usd(Decimal("554.62")),
            ],
        )
        tiles = self.state_tiles(parser)
        self.assertEqual(tiles["Sold, waiting to buy back"]["value"], "1 of 3 slices")

    def test_start_capital_stays_put_when_the_btc_price_moves(self):
        root = self.hb6_root()
        for close in (45000.0, 52000.0):
            candles = [dict(c) for c in BTC_CANDLES]
            candles[-1].update(close=close, high=60000.0)
            rows, page = self.build_page(root, fetch_candles=lambda: candles)
            parser = parse_btc(page)
            self.assertEqual(btc_text(parser, "p", cls="t-big"), ["$1,191.69"])
            gain = btc_expected_usd(Decimal("0.02979235") * (Decimal(str(close)) - 40000), signed=True)
            self.assertIn(gain, btc_text(parser, "p", cls="t-mid", anc_cls="tile-pnl")[0])
            # The page header and the Dashboard tile use the card's P&L, not the fills'.
            self.assertIn(f"P&L {gain}", btc_text(parser, "p", cls="type-summary")[0])
            self.assertEqual(btc_expected_usd(server.pnl_sum(rows)[0], signed=True), gain)

    def test_unknown_start_time_or_price_leaves_start_capital_and_pnl_blank(self):
        root = self.hb6_root()
        for given, note in (
            ({"started": None}, "Start time not read from the bot's file"),
            ({"start_price": None}, "Start price unavailable right now"),
        ):
            rows, page = self.build_page(root, **given)
            parser = parse_btc(page)
            self.assertEqual(btc_text(parser, "p", cls="t-big"), ["\u2014"])
            self.assertEqual(btc_text(parser, "p", cls="t-sub", anc_cls="tile-start"), [note])
            self.assertEqual(btc_text(parser, "p", cls="t-sub", anc_cls="tile-pnl"), ["Start capital unavailable"])
            self.assertEqual(server.pnl_sum(rows), (Decimal(0), 1))
            self.assertTrue(btc_find(parser, "svg", cls="btc-chart-wide"))

    def test_first_start_is_the_earliest_controllers_row(self):
        root = self.hb6_root()
        self.assertIsNone(server.read_btc_started(root, "btc_manager.yml"))
        path = make_trading_db(root / "data" / "btc_manager.sqlite")
        self.assertIsNone(server.read_btc_started(root, "btc_manager.yml"))
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE Controllers (id TEXT, timestamp FLOAT)")
        connection.commit()
        self.assertIsNone(server.read_btc_started(root, "btc_manager.yml"))
        connection.executemany(
            "INSERT INTO Controllers VALUES ('btc_manager', ?)", [(1798100000.25,), (1797998400.5,)]
        )
        connection.commit()
        connection.close()
        self.assertEqual(server.read_btc_started(root, "btc_manager.yml"), 1797998400500)

    def test_start_price_is_that_second_and_is_read_only_once(self):
        answers = [b"[]", b'[[1797998401000,"41000.0"]]', b'[[1797998400000,"40000.5","1","1","1"]]']
        asked = []

        def urlopen(request, timeout):
            asked.append(request.full_url)
            return io.BytesIO(answers[len(asked) - 1])

        with mock.patch.object(server.urllib.request, "urlopen", urlopen):
            self.assertIsNone(server.btc_start_price(None))
            self.assertIsNone(server.btc_start_price(BTC_STARTED))
            self.assertIsNone(server.btc_start_price(BTC_STARTED))
            self.assertEqual(len(asked), 1)  # a failed read waits before it is tried again
            with mock.patch.object(server, "BTC_START_PRICE_RETRY", 0.0):
                self.assertIsNone(server.btc_start_price(BTC_STARTED))  # another second's price
                for _ in range(3):
                    self.assertEqual(server.btc_start_price(BTC_STARTED), Decimal("40000.5"))
        self.assertEqual(len(asked), 3)
        self.assertTrue(asked[0].endswith("interval=1s&limit=1&startTime=1797998400000"))

    def transaction_rows(self, parser):
        return [
            [clean(cell["text"]) for cell in btc_find(parser, "td", anc_cls="btc-tx") if line in cell["ancestors"]]
            for line in btc_find(parser, "tr", anc_cls="btc-tx")
        ][1:]

    def test_transactions_table_sits_under_modes_with_one_row_per_order(self):
        root = self.hb6_root()
        path = make_trading_db(
            root / "data" / "btc_manager.sqlite",
            [
                ("binance", "BTC", "USDT", 1798000200000, "SELL", 48800000000, 10000, 488000),
                ("binance", "BTC", "USDT", 1798003800000, "BUY", 46500000000, 4000, 186000),
                ("binance", "BTC", "USDT", 1798003860000, "BUY", 46400000000, 6000, 278400),
                ("binance", "SOL", "USDT", 1798003900000, "BUY", 100000000, 1000000, 100000),
            ],
            [("s1", 1798000000000)],
        )
        connection = sqlite3.connect(path)
        connection.execute("UPDATE TradeFill SET order_id = 'b1' WHERE trade_type = 'BUY'")
        connection.commit()
        connection.close()
        _, page = self.build_page(root)
        parser = parse_btc(page)
        self.assertEqual(
            btc_text(parser, "th", anc_cls="btc-tx"), ["Time", "Side", "Price", "BTC", "USDT", "Fee", "Total value"]
        )
        self.assertEqual(
            self.transaction_rows(parser),
            [
                [server.manila_time(1798003860000), "BUY", "$46,440.00", "0.01000", "$464.40", "$0.46", "$1,406.20"],
                [server.manila_time(1798000200000), "SELL", "$48,800.00", "0.01000", "$488.00", "$0.49", "$1,453.38"],
            ],
        )
        self.assertIn("1 buy \u00b7 1 sell", btc_text(parser, "p", cls="tx-note")[0])
        self.assertLess(page.index('class="modes"'), page.index('class="btc-tx"'))
        self.assertLess(page.index('class="btc-tx"'), page.index('class="foot btc-foot"'))

    def test_total_value_is_a_dash_without_a_starting_amount(self):
        controller = HB6_BTC_MANAGER_CONTROLLER.replace("starting_btc: 0.02979235", "starting_btc:")
        root = self.hb6_root(controller=controller)
        make_trading_db(
            root / "data" / "btc_manager.sqlite",
            [("binance", "BTC", "USDT", 1798000200000, "SELL", 48800000000, 10000, 488000)],
        )
        _, page = self.build_page(root)
        self.assertEqual(self.transaction_rows(parse_btc(page))[0][-1], "\u2014")

    def test_transactions_table_without_fills_or_with_a_damaged_file(self):
        root = self.hb6_root()
        _, page = self.build_page(root)
        self.assertEqual(btc_text(parse_btc(page), "p", cls="tx-empty"), ["No buys or sells yet"])
        (root / "data" / "btc_manager.sqlite").write_bytes(b"not a database" * 100)
        _, page = self.build_page(root)
        parser = parse_btc(page)
        self.assertEqual(btc_text(parser, "p", cls="tx-empty"), ["Transactions unavailable right now"])
        self.assertEqual(len(btc_find(parser, "article", cls="btc-card")), 1)

    def test_transactions_without_an_order_id_stay_apart_and_only_the_latest_show(self):
        root = self.hb6_root()
        count = server.BTC_TRANSACTIONS_SHOWN + 2
        make_trading_db(
            root / "data" / "btc_manager.sqlite",
            [("binance", "BTC", "USDT", 1798000200000 + n * 60000, "SELL", 48800000000, 1000, 0) for n in range(count)],
        )
        _, page = self.build_page(root)
        parser = parse_btc(page)
        rows = self.transaction_rows(parser)
        self.assertEqual(len(rows), server.BTC_TRANSACTIONS_SHOWN)
        self.assertEqual(rows[0][0], server.manila_time(1798000200000 + (count - 1) * 60000))
        note = btc_text(parser, "p", cls="tx-note")[0]
        self.assertIn(f"{count} sells", note)
        self.assertIn(f"latest {server.BTC_TRANSACTIONS_SHOWN} shown", note)

    def hb6_after_manual_orders(self):
        """hb6 as read on Dec 31, 2026: three sells bought back by hand, one buy still resting."""
        root = self.hb6_root(state=HB6_BTC_STATE_AT_STOP)
        scripts = root / "conf" / "scripts"
        (scripts / "conf_btc_buyback_now_once.yml").write_text(HB6_BUYBACK_ONCE, encoding="utf-8")
        (scripts / "conf_btc_retest_buy_once.yml").write_text(HB6_RETEST_ONCE, encoding="utf-8")
        data = root / "data"
        make_trading_db(data / "btc_manager.sqlite", HB6_CONTROLLER_FILLS, book=HB6_CONTROLLER_BOOK)
        make_trading_db(data / "conf_btc_buyback_now_once.sqlite", HB6_BUYBACK_FILLS, book=HB6_BUYBACK_BOOK)
        make_trading_db(data / "conf_btc_retest_buy_once.sqlite", book=HB6_RETEST_BOOK)
        return root

    def add_one_off(self, root, name, connector, pair, fills=(), book=()):
        (root / "conf" / "scripts" / f"{name}.yml").write_text(
            f"script_file_name: spot_limit_once.py\nconnector_name: {connector}\ntrading_pair: {pair}\n",
            encoding="utf-8",
        )
        make_trading_db(root / "data" / f"{name}.sqlite", fills, book=book)

    def chart_labels(self, page):
        """The price labels drawn on the wide chart, across its three ranges."""
        parser = parse_btc(page)
        return {
            clean(element["text"])
            for element in btc_find(parser, "text", cls="lvl", anc_cls="btc-chart-wide")
        }

    def test_transactions_show_the_manual_buy_back_above_the_sells_before_it(self):
        # Captain's ask on Dec 31: today's buyback (market buy, 10:44 AM Manila) was missing.
        root = self.hb6_after_manual_orders()
        _, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=False)
        parser = parse_btc(page)
        self.assertEqual(
            self.transaction_rows(parser),
            [
                ["Dec 31, 10:44 AM", "BUY", "$50,916.04", "0.01376", "$700.60", "$0.70", "$1,471.80"],
                ["Dec 24, 11:10 PM", "SELL", "$49,600.00", "0.00595", "$295.12", "$0.30", "$1,464.62"],
                ["Dec 24, 11:03 PM", "SELL", "$49,200.00", "0.00595", "$292.74", "$0.29", "$1,460.15"],
                ["Dec 24, 10:50 PM", "SELL", "$48,800.00", "0.01191", "$581.21", "$0.58", "$1,453.29"],
            ],
        )
        self.assertIn("1 buy · 3 sells", btc_text(parser, "p", cls="tx-note")[0])
        self.assertEqual(self.state_tiles(parser)["Activity"]["value"], "4 fills · Volume $1,869.67")

    def test_one_off_runs_on_another_account_or_pair_or_before_the_start_stay_out(self):
        # README: seeds and runs that are not the strategy's own never count as its trades.
        root = self.hb6_after_manual_orders()
        buy = lambda name, base, moment: [
            ("binance", base, "USDT", moment, "BUY", 50000000000, 10000, 0, name)
        ]
        book = lambda name, pair, moment: [(name, pair, moment, 10000, 50000000000, "BuyOrderCreated")]
        later = 1798685100000
        self.add_one_off(
            root, "conf_seed_once", "binance.test03", "BTC-USDT",
            buy("seed", "BTC", BTC_STARTED - 60000), book("seed", "BTC-USDT", BTC_STARTED - 60000),
        )
        self.add_one_off(
            root, "conf_other_account_once", "binance.test04", "BTC-USDT",
            buy("other", "BTC", later), book("other", "BTC-USDT", later),
        )
        self.add_one_off(
            root, "conf_eth_once", "binance.test03", "ETH-USDT",
            buy("eth", "ETH", later), book("eth", "ETH-USDT", later),
        )
        rows, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=False)
        parser = parse_btc(page)
        self.assertEqual(len(self.transaction_rows(parser)), 4)
        self.assertIn("1 buy · 3 sells", btc_text(parser, "p", cls="tx-note")[0])
        self.assertEqual(self.chart_labels(page), {"Open buy 50,300"})
        self.assertEqual(rows[0]["btc"]["orders"], [
            {"side": "BUY", "price": Decimal("50300"), "amount": Decimal("0.00928"), "time": 1798685337000}
        ])

    def test_open_orders_are_the_ones_still_resting_with_the_unfilled_amount(self):
        # Captain's ask: levels "up to date with the actual current orders". A cancelled or
        # completed order is not one, and a part-filled order rests with what is left.
        root = self.hb6_after_manual_orders()
        part = 1798685400000
        self.add_one_off(
            root, "conf_part_once", "binance.test03", "BTC-USDT",
            [("binance", "BTC", "USDT", part + 1000, "BUY", 50100000000, 2000, 0, "part")],
            [("part", "BTC-USDT", part, 6340, 50100000000, "BuyOrderCreated")],
        )
        found = server.read_btc_open_orders(
            root, "btc_manager.yml", "BTC-USDT", server.btc_one_off_files(
                root, server.btc_controller_config(root, "v2_with_controllers.py (btc_manager.yml)")
            ), BTC_STARTED,
        )
        self.assertEqual(found["state"], "ok")
        self.assertEqual(
            found["rows"],
            [
                {"side": "BUY", "price": Decimal("50100"), "amount": Decimal("0.00434"), "time": part},
                {"side": "BUY", "price": Decimal("50300"), "amount": Decimal("0.00928"), "time": 1798685337000},
            ],
        )

    def test_chart_draws_only_the_resting_order_while_the_controller_is_stopped(self):
        # Captain's ask: the chart showed old sell and buy-back levels (58,800-59,600, 56,500,
        # open buy 46,500) of a controller that no longer places them.
        root = self.hb6_after_manual_orders()
        _, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=False)
        parser = parse_btc(page)
        self.assertEqual(self.chart_labels(page), {"Open buy 50,300"})
        self.assertEqual(btc_find(parser, "rect", cls="sell-band"), [])
        self.assertEqual(btc_find(parser, "line", cls="whole"), [])
        resting = btc_find(parser, "line", cls="open-buy", anc_cls="btc-chart-wide")
        self.assertEqual(
            {clean(title["text"]) for line in resting for title in btc_find(parser, "title") if line in title["ancestors"]},
            {"Resting buy order at 50,300.00 · 0.00928000 BTC left"},
        )
        self.assertEqual(btc_text(parser, "span", anc_cls="chart-legend"), [
            "Resting sell orders", "Resting buy orders", "▼▲Bot sells and buys appear here",
        ])
        tiles = self.state_tiles(parser)
        self.assertEqual(tiles["Round mode"]["value"], "Stopped")
        self.assertEqual(tiles["Sold, waiting to buy back"]["value"], "Not tracked")
        self.assertEqual(tiles["Loss stop"]["value"], "Off")
        self.assertIn("no bot-managed loss stop", tiles["Loss stop"]["sub"])
        self.assertEqual(btc_text(parser, "b", anc_cls="btc-stopped"), ["Controller stopped"])

    def test_a_running_controller_keeps_its_round_levels_beside_the_resting_order(self):
        # What the chart drew before this change still holds while the controller runs: the
        # round-mode sells and buy back for the price's next 50,000 level.
        root = self.hb6_after_manual_orders()
        _, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=True)
        parser = parse_btc(page)
        self.assertEqual(
            self.chart_labels(page),
            {"Sell orders 48,800 – 49,600", "Buy back 46,500", "Open buy 50,300"},
        )
        self.assertTrue(btc_find(parser, "line", cls="whole"))
        self.assertEqual(btc_find(parser, "div", cls="btc-stopped"), [])
        self.assertEqual(self.state_tiles(parser)["Round mode"]["value"], "Sells 48,800 · 49,200 · 49,600")

    def test_an_unreadable_controller_state_keeps_the_levels_and_does_not_say_stopped(self):
        root = self.hb6_after_manual_orders()
        _, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=None)
        parser = parse_btc(page)
        self.assertIn("Buy back 46,500", self.chart_labels(page))
        self.assertEqual(btc_find(parser, "div", cls="btc-stopped"), [])
        self.assertEqual(self.state_tiles(parser)["Loss stop"]["value"], "0.00% used of 3%")

    def test_resting_sell_orders_make_the_sell_band_even_with_the_round_levels_hidden(self):
        root = self.hb6_after_manual_orders()
        moment = 1798685500000
        self.add_one_off(
            root, "conf_sell_once", "binance.test03", "BTC-USDT", (),
            [
                ("s1", "BTC-USDT", moment, 5000, 52000000000, "SellOrderCreated"),
                ("s2", "BTC-USDT", moment, 5000, 52400000000, "SellOrderCreated"),
            ],
        )
        _, page = self.build_page(root, answer=HB6_AFTER_BUYBACK_BALANCES, running=False)
        self.assertEqual(self.chart_labels(page), {"Sell orders 52,000 – 52,400", "Open buy 50,300"})
        self.assertTrue(btc_find(parse_btc(page), "rect", cls="sell-band"))

    def test_controller_running_reads_the_settings_file_the_bot_program_was_started_with(self):
        def top(output, code=0):
            return mock.patch.object(
                server.subprocess, "run",
                return_value=subprocess.CompletedProcess([], code, output, ""),
            )

        with top(HB6_DOCKER_TOP_AFTER_STOP):
            self.assertIs(server.controller_running("hb6", "btc_manager"), False)
            self.assertIs(server.controller_running("hb6", "conf_btc_retest_buy_once"), True)
        controller_top = HB6_DOCKER_TOP_AFTER_STOP.replace(
            "conf_btc_retest_buy_once --script-config conf_btc_retest_buy_once.yml",
            "btc_manager --script-config btc_manager.yml",
        )
        with top(controller_top):
            self.assertIs(server.controller_running("hb6", "btc_manager"), True)
        with top("PID                 CMD\n343270              sleep infinity\n"):
            self.assertIs(server.controller_running("hb6", "btc_manager"), False)
        with top("", code=1):
            self.assertIsNone(server.controller_running("hb6", "btc_manager"))
        with top(HB6_DOCKER_TOP_AFTER_STOP.split(" --name")[0] + "\n"):
            self.assertIsNone(server.controller_running("hb6", "btc_manager"))
        with mock.patch.object(server.subprocess, "run", side_effect=OSError):
            self.assertIsNone(server.controller_running("hb6", "btc_manager"))

    def test_halted_banner_round_off_loss_meter_trades_and_markers(self):
        state = json.loads(HB6_BTC_STATE)
        state.update(
            halted=True,
            halt_reason="run_stop",
            round_off={"50000": 48000.0},
            loss_btc=0.0002979235,
            lots=[
                {"slice": 1, "mode": "round", "btc": 0.01191694, "buy_px": 46500.0},
                {"slice": 2, "mode": "round", "btc": 0.00595847, "buy_px": 45800.0},
            ],
            trades=[
                {
                    "slice": 1, "mode": "round", "sold_ts": 1797897600, "sell_px": 49588.0,
                    "back_ts": 1797984000, "buy_px": 46132.61, "btc": 0.0119, "pnl_btc": 0.00100,
                    "why": "support",
                },
                {
                    "slice": 2, "mode": "round", "sold_ts": 1797811200, "sell_px": 46442.96,
                    "back_ts": 1797984000, "buy_px": 45000.0, "btc": 0.0059, "pnl_btc": -0.00050,
                    "why": "support",
                },
            ],
        )
        root = self.hb6_root(state=json.dumps(state))
        _, page = self.build_page(root)
        parser = parse_btc(page)
        banner = btc_find(parser, "div", cls="btc-halt")
        self.assertEqual(len(banner), 1)
        self.assertEqual(btc_text(parser, "b", anc_cls="btc-halt"), ["Halted"])
        self.assertEqual(btc_text(parser, "span", anc_cls="btc-halt"), ["run_stop"])
        tiles = self.state_tiles(parser)
        self.assertEqual(tiles["Round mode"]["value"], "Off until a pullback")
        self.assertIn("Next whole 50,000", tiles["Round mode"]["sub"])
        self.assertEqual(tiles["Sold, waiting to buy back"]["value"], "2 of 3 slices")
        self.assertEqual(tiles["Loss stop"]["value"], "1.00% used of 3%")
        meter = btc_find(parser, "div", cls="meter")[0]
        meter_fill = btc_find(parser, "span", anc_cls="meter")[0]
        self.assertIn("33.3%", meter_fill["attrs"].get("style", ""))
        self.assertEqual(
            tiles["Activity"]["sub"], "2 closed trades \u00b7 +0.00050 BTC"
        )
        self.assertTrue(btc_find(parser, "rect", cls="sell-band"))
        self.assertTrue(btc_find(parser, "line", cls="buyback"))
        self.assertTrue(btc_find(parser, "line", cls="whole"))
        self.assertEqual(len(btc_find(parser, "polygon", cls="mark-sell")), 12)
        self.assertEqual(len(btc_find(parser, "polygon", cls="mark-buy")), 12)
        self.assertIn(
            "Open buy 45,800",
            " ".join(btc_text(parser, "text", cls="lvl")),
        )
        self.assertIn(
            "Sold at 49,588.00",
            " ".join(btc_text(parser, "title", anc_cls="mark-sell")),
        )
        self.assertIn(
            "Bought back at 46,132.61",
            " ".join(btc_text(parser, "title", anc_cls="mark-buy")),
        )

    def test_chart_has_three_ranges_default_30d_memory_markup_and_candle_tooltips(self):
        root = self.hb6_root()
        _, page = self.build_page(root)
        parser = parse_btc(page)
        buttons = btc_find(parser, "button", anc_cls="range")
        self.assertEqual(
            [(button["attrs"].get("data-range"), clean(button["text"])) for button in buttons],
            [("30d", "30D"), ("90d", "90D"), ("1y", "1Y")],
        )
        self.assertEqual(
            [button["attrs"].get("aria-pressed") for button in buttons],
            ["true", "false", "false"],
        )
        panels = btc_find(parser, "div", cls="btc-range-panel")
        self.assertEqual(
            [(panel["attrs"].get("data-range"), "hidden" in panel["attrs"]) for panel in panels],
            [("30d", False), ("90d", True), ("1y", True)],
        )
        for range_key in ("30d", "90d", "1y"):
            self.assertTrue(
                btc_find(
                    parser, "svg", cls="btc-chart-wide",
                    anc_tag="div", anc_cls="btc-range-panel", anc_attrs={"data-range": range_key},
                )
            )
            self.assertTrue(
                btc_find(
                    parser, "svg", cls="btc-chart-narrow",
                    anc_tag="div", anc_cls="btc-range-panel", anc_attrs={"data-range": range_key},
                )
            )
        def chart_candles(range_key, chart_class):
            return [
                element for element in btc_find(parser, "g", cls="candle")
                if any(
                    ancestor["tag"] == "div" and ancestor["attrs"].get("data-range") == range_key
                    for ancestor in element["ancestors"]
                )
                and any(
                    ancestor["tag"] == "svg" and chart_class in ancestor["classes"]
                    for ancestor in element["ancestors"]
                )
            ]
        # The 30d drawings carry the last 30 daily candles; 90d and 1y carry all 35 available.
        self.assertEqual(len(chart_candles("30d", "btc-chart-wide")), 30)
        self.assertEqual(len(chart_candles("30d", "btc-chart-narrow")), 30)
        self.assertEqual(len(chart_candles("90d", "btc-chart-wide")), 35)
        self.assertEqual(len(chart_candles("90d", "btc-chart-narrow")), 35)
        self.assertEqual(len(chart_candles("1y", "btc-chart-wide")), 35)
        self.assertEqual(len(chart_candles("1y", "btc-chart-narrow")), 35)
        latest = BTC_CANDLES[-1]
        expected_tooltip = (
            f"Dec 23 \u00b7 O {latest['open']:,.2f} H {latest['high']:,.2f} "
            f"L {latest['low']:,.2f} C {latest['close']:,.2f}"
        )
        self.assertEqual(btc_text(parser, "title", anc_cls="candle")[-1], expected_tooltip)
        readout = btc_text(parser, "p", cls="readout")[0]
        self.assertIn("Dec 23", readout)
        self.assertIn(f"O {latest['open']:,.0f}", readout)
        self.assertIn(f"C {latest['close']:,.0f}", readout)
        self.assertIn("Sell orders 48,800 \u2013 49,600", " ".join(btc_text(parser, "text", cls="lvl")))
        self.assertIn("Buy back 46,500", " ".join(btc_text(parser, "text", cls="lvl")))
        self.assertIn("50k", btc_text(parser, "text", cls="ax"))
        first_ticks = [
            element for element in btc_find(parser, "text", cls="ax")
            if element["attrs"].get("text-anchor") == "start"
        ]
        self.assertEqual(len(first_ticks), 6)
        self.assertTrue(all(float(element["attrs"].get("x", "0")) >= 0 for element in first_ticks))
        self.assertEqual(
            btc_text(parser, "text", cls="now-t")[0], f"{latest['close']:,.0f}"
        )

    def test_no_candles_keeps_rest_of_card_and_blanks_values_with_a_note(self):
        root = self.hb6_root()
        _, page = self.build_page(root, fetch_candles=lambda: [])
        parser = parse_btc(page)
        self.assertEqual(
            btc_text(parser, "div", cls="btc-chart-empty"), ["Chart unavailable right now"]
        )
        self.assertFalse(btc_find(parser, "svg", cls="btc-chart-wide"))
        # Start capital is fixed, so it does not need today's price.
        self.assertEqual(btc_text(parser, "p", cls="t-big"), ["$1,191.69"])
        self.assertEqual(
            clean(" ".join(btc_text(parser, "p", cls="t-mid", anc_cls="tile-pnl"))), "\u2014"
        )
        self.assertEqual(
            btc_text(parser, "p", cls="t-sub", anc_cls="tile-pnl"),
            ["Price unavailable right now"],
        )
        self.assertEqual(btc_text(parser, "dd", cls="val", anc_cls="tile-bal"), ["\u2014", "\u2014"])
        total = btc_find(parser, "p", cls="t-total", anc_cls="tile-bal")[0]
        self.assertEqual(clean(total["text"]), "Total—")
        self.assertTrue(
            btc_text(parser, "p", cls="t-sub", anc_cls="tile-bal")[-1].startswith(
                "Price unavailable right now"
            )
        )
        self.assertEqual(
            btc_text(parser, "code", anc_tag="footer", anc_cls="btc-foot"),
            ["v2_with_controllers.py", "btc_manager.yml", "hb6"],
        )

    def test_missing_or_unreadable_state_file_says_state_is_unavailable(self):
        for state in (None, "{not json"):
            with self.subTest(state=state):
                if (self.folder / "hb6").exists():
                    import shutil
                    shutil.rmtree(self.folder / "hb6")
                root = self.hb6_root(state=state)
                _, page = self.build_page(root)
                parser = parse_btc(page)
                self.assertTrue(btc_find(parser, "svg", cls="btc-chart-wide"))
                tiles = self.state_tiles(parser)
                self.assertEqual(tiles["Round mode"]["sub"], "State file not read")
                self.assertEqual(tiles["Sold, waiting to buy back"]["sub"], "State file not read")
                self.assertEqual(tiles["Loss stop"]["sub"], "State file not read")
                self.assertEqual(tiles["Activity"]["sub"], "Closed trades unavailable")
                self.assertTrue(btc_find(parser, "footer", cls="btc-foot"))

    def test_candles_are_cached_ten_minutes_and_last_good_is_kept_on_failure(self):
        calls = []

        def fetch():
            calls.append(1)
            if len(calls) == 1:
                return list(BTC_CANDLES)
            raise RuntimeError("offline")

        with mock.patch.object(server, "fetch_btc_candles", fetch):
            first = server.load_btc_candles()
            second = server.load_btc_candles()
            self.assertEqual(len(calls), 1)
            self.assertEqual(first["state"], "ok")
            self.assertEqual(len(first["candles"]), len(BTC_CANDLES))
            self.assertEqual(second["candles"], first["candles"])
            with mock.patch.object(server, "BTC_CANDLES_TTL", 0.0):
                third = server.load_btc_candles()
        self.assertEqual(len(calls), 2)
        self.assertEqual(third["state"], "ok")
        self.assertEqual(len(third["candles"]), len(BTC_CANDLES))

    def test_build_rows_fetches_candles_for_a_btc_bot_but_not_for_other_types(self):
        root = self.hb6_root()
        rows, page = self.build_page(root)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["btc_market"]["state"], "ok")
        self.assertTrue(btc_find(parse_btc(page), "article", cls="btc-card"))

        with mock.patch.object(
            server, "load_btc_candles",
            side_effect=AssertionError("candles fetched without a BTC bot"),
        ):
            _, other_page = self.build_page(
                root, style="Perps XEMM", page_slug="perps-xemm",
            )
        self.assertFalse(btc_find(parse_btc(other_page), "article", cls="btc-card"))
        self.assertFalse(btc_find(parse_btc(other_page), "div", cls="btc-grid"))

    def test_fetch_uses_local_api_first_and_binance_public_klines_as_fallback(self):
        api_rows = [
            {
                "timestamp": candle["ts"], "open": candle["open"], "high": candle["high"],
                "low": candle["low"], "close": candle["close"], "volume": 1.0,
            }
            for candle in BTC_CANDLES[-5:]
        ]
        with mock.patch.object(server, "api_post", return_value=(200, api_rows)) as post, \
                mock.patch.object(
                    server.urllib.request, "urlopen",
                    side_effect=AssertionError("fallback called when API answered"),
                ):
            got = server.fetch_btc_candles()
        self.assertEqual([c["close"] for c in got], [c["close"] for c in BTC_CANDLES[-5:]])
        path, payload = post.call_args.args
        self.assertEqual(path, "/market-data/historical-candles")
        self.assertEqual(payload["connector_name"], "binance")
        self.assertEqual(payload["trading_pair"], "BTC-USDT")
        self.assertEqual(payload["interval"], "1d")
        self.assertIsInstance(payload["start_time"], int)
        self.assertIsInstance(payload["end_time"], int)

        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _limit=-1):
                return json.dumps(BTC_KLINES).encode()

        with mock.patch.object(server, "api_post", return_value=(500, None)), \
                mock.patch.object(
                    server.urllib.request, "urlopen", return_value=FakeResponse()
                ) as urlopen:
            got = server.fetch_btc_candles()
        self.assertEqual(len(got), len(BTC_KLINES))
        self.assertEqual(got[0]["ts"], int(BTC_KLINES[0][0]))
        self.assertEqual(got[-1]["close"], float(BTC_KLINES[-1][4]))
        self.assertIn("api.binance.com", urlopen.call_args.args[0].full_url)

    def test_only_btc_pages_use_the_new_card_and_other_type_cards_keep_bot_card(self):
        other_row = make_row(
            "hb1", phase="Live Run Test", style="Perps XEMM",
            legs=[("GRVT", "grvt_perpetual", "BNB-USDT")],
            script="perp.py", trading=summary_trading(Decimal("0.1000")),
        )
        other_card = server.bot_card(other_row)
        other_page = server.type_page("perps-xemm", [other_row], "").decode()
        self.assertIn(other_card, other_page)
        self.assertFalse(btc_find(parse_btc(other_page), "article", cls="btc-card"))
        self.assertFalse(btc_find(parse_btc(other_page), "div", cls="btc-grid"))
        other_parser = parse_btc(other_page)
        self.assertIn("Phase", btc_text(other_parser, "h3", anc_tag="article", anc_cls="card"))
        self.assertIn("Trading", btc_text(other_parser, "h3", anc_tag="article", anc_cls="card"))

        root = self.hb6_root()
        rows, btc_page = self.build_page(root)
        self.assertIn(server.btc_bot_card(rows[0]), btc_page)
        self.assertNotIn(server.bot_card(rows[0]), btc_page)


class ShellParser(HTMLParser):
    """Reads the left rail links, total balance, and account cards on the shared shell."""

    def __init__(self):
        super().__init__()
        self.nav = []
        self.rail_sequence = []
        self.tabs = []
        self.accounts = []
        self.title = ""
        self.heading = ""
        self.summary = ""
        self.type_skip = ""
        self.empty_type = ""
        self.total_label = ""
        self.total_value = ""
        self.stack = []
        self.text_target = None
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        self.stack.append((tag, classes, attributes))
        if tag == "title":
            self.in_title = True
        if self.inside_rail() and tag == "span" and "rail-divider" in classes:
            self.rail_sequence.append("divider")
        if tag == "a" and self.inside_rail():
            self.rail_sequence.append("a:" + (attributes.get("href") or ""))
            self.nav.append(
                {
                    "href": attributes.get("href") or "",
                    "label": attributes.get("aria-label") or attributes.get("title") or "",
                    "title": attributes.get("title") or "",
                    "current": attributes.get("aria-current") == "page",
                    "has_svg": False,
                    "hidden": "hidden" in attributes,
                }
            )
        if tag == "svg" and self.nav and self.inside_rail():
            self.nav[-1]["has_svg"] = True
        if tag == "a" and self.inside_type_tabs():
            self.tabs.append(
                {
                    "href": attributes.get("href") or "",
                    "label": attributes.get("aria-label") or "",
                    "current": attributes.get("aria-current") == "page",
                }
            )
        if tag == "h1" and not self.inside_class("article", "acct-card"):
            self.text_target = ("heading",)
        elif tag == "p" and "type-summary" in classes:
            self.text_target = ("summary",)
        elif tag == "p" and "type-skip" in classes:
            self.text_target = ("type-skip",)
        elif tag == "p" and "empty-type" in classes:
            self.text_target = ("empty-type",)
        if tag == "section" and "total-balance" in classes:
            self.text_target = None
        if tag == "article" and "acct-card" in classes:
            self.accounts.append(
                {
                    "title": "",
                    "account": attributes.get("data-account") or "",
                    "total": "",
                    "legend": [],
                    "has_pie": False,
                    "from": [],
                    "note": "",
                    "running": [],
                    "head_before_title": True,
                }
            )
        card = self.accounts[-1] if self.accounts and self.inside_class("article", "acct-card") else None
        if tag == "p" and "tb-label" in classes and self.inside_class("section", "total-balance"):
            self.text_target = ("total-label",)
        elif tag == "p" and "tb-value" in classes and self.inside_class("section", "total-balance"):
            self.text_target = ("total-value",)
        elif card is not None and tag == "h2" and self.inside_class("div", "acct-head"):
            self.text_target = ("account-title",)
            card["head_before_title"] = False
        elif card is not None and tag == "h2":
            self.text_target = ("account-title",)
        elif card is not None and tag == "span" and "pill" in classes and "ok" in classes:
            self.text_target = ("account-running",)
        elif card is not None and tag == "p" and "acct-total" in classes:
            self.text_target = ("account-total",)
        elif card is not None and tag == "svg" and "pie" in classes:
            card["has_pie"] = True
        elif card is not None and tag == "li" and self.inside_class("ul", "pie-legend"):
            card["legend"].append("")
            self.text_target = ("account-legend",)
        elif card is not None and tag == "h3":
            self.text_target = ("account-heading",)
        elif card is not None and tag == "p" and (
            "bal-asof" in classes or "bal-unavailable" in classes or "pie-empty" in classes
        ):
            self.text_target = ("account-note",)

    def handle_endtag(self, tag):
        while self.stack:
            open_tag = self.stack.pop()[0]
            if open_tag == tag:
                break
        # Span ends clear only the running-pill capture; legend swatches stay nested in li.
        if tag == "span" and self.text_target and self.text_target[0] == "account-running":
            self.text_target = None
        elif tag in {"a", "h1", "h2", "h3", "dd", "code", "p", "title", "li"}:
            self.text_target = None
            self.in_title = False

    def handle_data(self, data):
        text = data.strip()
        if self.in_title:
            self.title += data
        if self.text_target and self.text_target[0] in {
            "heading", "summary", "type-skip", "empty-type",
        }:
            kind = self.text_target[0]
            if kind == "heading":
                self.heading += data
            elif kind == "summary":
                self.summary += data
            elif kind == "type-skip":
                self.type_skip += data
            elif kind == "empty-type":
                self.empty_type += data
            return
        if not self.text_target or not text:
            return
        kind = self.text_target[0]
        if kind == "total-label":
            self.total_label += text
        elif kind == "total-value":
            self.total_value += text
        elif kind == "account-title":
            self.accounts[-1]["title"] += text
        elif kind == "account-running":
            self.accounts[-1]["running"].append(text)
        elif kind == "account-total":
            self.accounts[-1]["total"] += text
        elif kind == "account-legend":
            self.accounts[-1]["legend"][-1] += (" " + text if self.accounts[-1]["legend"][-1] else text)
        elif kind == "account-heading":
            if text == "From":
                self.accounts[-1]["from"].append("From")
        elif kind == "account-note":
            self.accounts[-1]["note"] += text

    def inside_rail(self):
        return any(item[0] == "nav" and "rail" in item[1] for item in self.stack)

    def inside_type_tabs(self):
        return any(item[0] == "nav" and "type-tabs" in item[1] for item in self.stack)

    def inside_class(self, tag, name):
        return any(item[0] == tag and name in item[1] for item in self.stack)


def parse_shell(html_bytes):
    parser = ShellParser()
    parser.feed(html_bytes.decode() if isinstance(html_bytes, bytes) else html_bytes)
    return parser


class RailAndAccountsTest(unittest.TestCase):
    """HUD-24 and HUD-26: icon rail, Accounts pies, USDT totals."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.TRADING_CACHE.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.TRADING_CACHE.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")

    def test_dashboard_default_is_stats_only_and_marks_dashboard_current(self):
        # HUD-24/26 kept the shell and icon rail; HUD-80 moves cards off `/` and adds Bots.
        html = server.page(LIVE_ROWS, []).decode()
        shell = parse_shell(html)
        cards = parse(LIVE_ROWS)

        self.assertEqual(
            [(item["href"], item["label"], item["current"], item["has_svg"]) for item in shell.nav],
            expected_nav("Dashboard"),
        )
        self.assertTrue(all(item["title"] for item in shell.nav))
        self.assertIn('class="shell"', html)
        self.assertIn("@media (max-width: 720px)", html)
        self.assertNotIn('<article class="card"', html)
        self.assertNotIn("Bots on Standby", html)
        # The same rows still render as today's cards on their type pages.
        self.assertEqual([card["container"] for card in cards.cards], ["hb1", "hummingbot"])
        self.assertEqual(cards.standby_names, ["hb2", "hb3", "hb4"])

    def test_accounts_page_marks_accounts_current(self):
        shell = parse_shell(server.accounts_page([], ""))

        self.assertEqual(
            [(item["href"], item["label"], item["current"], item["has_svg"]) for item in shell.nav],
            expected_nav("Accounts"),
        )
        self.assertIn("Accounts", shell.title)

    def test_accounts_lists_every_connected_venue_with_all_non_zero_balances(self):
        # HUD-24: Accounts keeps dust the Dashboard card filters out, and names each venue.
        bridge = FakeBridge()

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200,
                    [{"name": "hb1", "status": "running"}, {"name": "hummingbot", "status": "running"}],
                ),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ):
            accounts, _note = server.build_accounts()
        shell = parse_shell(server.accounts_page(accounts, ""))

        self.assertEqual(
            [(row["venue"], row["account"]) for row in accounts],
            [
                ("Binance", "binance"),
                ("Binance", "binance_perpetual"),
                ("GRVT", "grvt_perpetual"),
                ("Hyperliquid", "hyperliquid"),
                ("Lighter", "lighter_perpetual"),
            ],
        )
        by_account = {row["account"]: row for row in accounts}
        self.assertEqual(
            by_account["binance"]["assets"],
            [("BNB", "1.234"), ("SOL", "12.5"), ("USDT", "350")],
        )
        # Dust filtered on Dashboard bot cards still appears on Accounts.
        self.assertIn(("USD1", "9.99"), by_account["hyperliquid"]["assets"])
        self.assertIn(("WLFI", "100"), by_account["lighter_perpetual"]["assets"])
        # Page order is Spot then Perps (each group still venue-sorted), not one flat venue sort.
        self.assertEqual(
            [card["title"] for card in shell.accounts],
            ["Binance", "Hyperliquid", "Binance", "GRVT", "Lighter"],
        )
        self.assertEqual(
            [card["account"] for card in shell.accounts],
            ["binance", "hyperliquid", "binance_perpetual", "grvt_perpetual", "lighter_perpetual"],
        )
        self.assertEqual(len(bridge.calls), 4)
        self.assertEqual(
            sum(1 for call in bridge.calls if call["argv"][-1] == "connectors"), 2
        )

    def test_accounts_reuses_the_dashboard_bridge_cache(self):
        bridge = FakeBridge()

        def fake_api(path):
            return {
                "/docker/active-containers": (200, [{"name": "hb1", "status": "running"}]),
                "/accounts/": (200, []),
                "/accounts/gateway/wallets": (503, None),
                "/bot-orchestration/bot-runs": (200, {}),
            }.get(path, (404, None))

        root = self.folder / "hb1"
        write_instance(
            root,
            {"conf_perp_xemm_bnb_grvt_lighter.yml": HB1_PERP_XEMM},
            {},
            [("logs_conf_perp_xemm_bnb_grvt_lighter.log", 0)],
        )
        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "instance_root", lambda name: root if name == "hb1" else None), mock.patch.object(
            server, "strategy_note", lambda name: "bot program not started"
        ), mock.patch.object(server, "load_labels", return_value={}), mock.patch.object(
            server.subprocess, "run", bridge
        ):
            server.build_rows()
            server.build_accounts()

        self.assertEqual(
            [call["argv"][-1] for call in bridge.calls], ["balances", "connectors"]
        )

    def test_accounts_runs_balance_sweeps_in_bounded_parallel_across_containers(self):
        # HUD-52 follow-up: a cold Accounts build waited about 2.5 minutes for five
        # containers' bridges one at a time; five at once used to overrun the kill window.
        self.assertGreaterEqual(server.BRIDGE_CONCURRENCY, 2)
        self.assertLessEqual(server.BRIDGE_CONCURRENCY, 3)
        totals = {
            name: {f"binance_{name}": {"USDT": "10"}}
            for name in ("hb1", "hb2", "hb3", "hb4", "hummingbot")
        }
        running = {"now": 0, "most": 0}
        guard = threading.Lock()
        answer = FakeBridge(totals=totals)

        def bridge(argv, **kwargs):
            if argv[-1] != "balances":
                return answer(argv, **kwargs)
            with guard:
                running["now"] += 1
                running["most"] = max(running["most"], running["now"])
            try:
                time.sleep(0.15)
                return answer(argv, **kwargs)
            finally:
                with guard:
                    running["now"] -= 1

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200, [{"name": name, "status": "running"} for name in totals],
                ),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ):
            accounts, _note = server.build_accounts()

        self.assertEqual(running["most"], min(server.BRIDGE_CONCURRENCY, len(totals)))
        self.assertEqual(len(answer.calls), 10)
        self.assertEqual(
            sum(1 for call in answer.calls if call["argv"][-1] == "connectors"), 5
        )
        self.assertEqual(
            sorted(row["account"] for row in accounts),
            sorted(f"binance_{name}" for name in totals),
        )

    def test_accounts_lists_connector_files_in_parallel_across_containers(self):
        # HUD-52 follow-up: listing key files for each container one at a time added to
        # the cold Accounts wait even though the connectors command calls no exchange.
        self.assertGreaterEqual(server.CONNECTOR_CONCURRENCY, 2)
        totals = {
            name: {f"binance_{name}": {"USDT": "10"}}
            for name in ("hb1", "hb2", "hb3", "hb4", "hummingbot")
        }
        for name, reported in totals.items():
            server.BALANCE_CACHE[name] = (time.monotonic(), reported)
        running = {"now": 0, "most": 0}
        guard = threading.Lock()
        answer = FakeBridge(totals=totals)

        def bridge(argv, **kwargs):
            if argv[-1] != "connectors":
                return answer(argv, **kwargs)
            with guard:
                running["now"] += 1
                running["most"] = max(running["most"], running["now"])
            try:
                time.sleep(0.15)
                return answer(argv, **kwargs)
            finally:
                with guard:
                    running["now"] -= 1

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200, [{"name": name, "status": "running"} for name in totals],
                ),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ):
            accounts, _note = server.build_accounts()

        self.assertEqual(running["most"], min(server.CONNECTOR_CONCURRENCY, len(totals)))
        self.assertEqual(
            sum(1 for call in answer.calls if call["argv"][-1] == "connectors"), 5
        )
        self.assertEqual(
            sorted(row["account"] for row in accounts),
            sorted(f"binance_{name}" for name in totals),
        )

    def test_connectors_listing_does_not_wait_behind_balance_sweeps(self):
        # HUD-52 follow-up: connector key files cost no exchange calls, so Accounts must
        # not queue them behind multi-second balance sweeps on every container.
        started = threading.Event()
        release = threading.Event()
        active = {"count": 0}
        guard = threading.Lock()

        def bridge(argv, **kwargs):
            if argv[-1] == "balances":
                with guard:
                    active["count"] += 1
                    if active["count"] == server.BRIDGE_CONCURRENCY:
                        started.set()
                release.wait(2)
                body = json.dumps({"ok": True, "balances": {}})
            else:
                body = json.dumps({"ok": True, "connectors": ["binance"]})
            return subprocess.CompletedProcess(argv, 0, body, "")

        names = [f"b{index}" for index in range(server.BRIDGE_CONCURRENCY)]
        sweeps = {}
        probe = {}

        def sweep(name):
            sweeps[name] = server.cached_bridge_balances(name)

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server.subprocess, "run", bridge
        ):
            workers = [threading.Thread(target=sweep, args=(name,)) for name in names]
            for worker in workers:
                worker.start()
            prober = threading.Thread(
                target=lambda: probe.setdefault("keys", server.bridge_connectors("probe"))
            )
            try:
                self.assertTrue(started.wait(2))
                prober.start()
                prober.join(0.5)
                self.assertFalse(prober.is_alive(), "connectors listing waited on balance sweeps")
                self.assertEqual(probe.get("keys"), ["binance"])
            finally:
                release.set()
                if prober.is_alive() or prober.ident is not None:
                    prober.join(2)
                for worker in workers:
                    worker.join(2)
        self.assertEqual(set(sweeps), set(names))

    def test_accounts_lists_every_key_file_and_marks_missing_ones_unavailable(self):
        # HUD-45 fix 2: key files missing from balances still get a row, as unavailable.
        totals = {"hb1": {"grvt_perpetual": {"USDT": "10"}}}
        key_files = {"hb1": ["derive_perpetual", "dydx_v4_perpetual", "grvt_perpetual"]}
        bridge = FakeBridge(totals=totals, connectors=key_files)

        def fake_api(path):
            return {
                "/docker/active-containers": (200, [{"name": "hb1", "status": "running"}]),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ):
            accounts, _note = server.build_accounts()

        by_account = {row["account"]: row for row in accounts}
        self.assertEqual(sorted(by_account), sorted(key_files["hb1"]))
        self.assertTrue(by_account["derive_perpetual"]["unavailable"])
        self.assertEqual(by_account["derive_perpetual"]["assets"], [])
        self.assertTrue(by_account["dydx_v4_perpetual"]["unavailable"])
        self.assertFalse(by_account["grvt_perpetual"]["unavailable"])
        connectors_calls = [call for call in bridge.calls if call["argv"][-1] == "connectors"]
        self.assertEqual(len(connectors_calls), 1)
        self.assertEqual(connectors_calls[0]["input"], "")
        shell = parse_shell(server.accounts_page(accounts, ""))
        notes = {card["account"]: card["note"] for card in shell.accounts}
        self.assertEqual(notes["derive_perpetual"], "Balances unavailable right now")
        self.assertEqual(notes["dydx_v4_perpetual"], "Balances unavailable right now")
        totals = {card["account"]: card["total"] for card in shell.accounts}
        self.assertEqual(totals["grvt_perpetual"], "$10.00USDT equivalent")

    def test_handler_serves_dashboard_by_default_and_accounts_at_its_path(self):
        seen = []

        def fake_send(payload):
            seen.append(payload.decode())

        handler = direct_handler("/", fake_send)
        server.PAGE_STATE["dashboard"]["rows"] = LIVE_ROWS
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        with mock.patch.object(server, "schedule_page_refresh"):
            handler.do_GET()
        dash = parse_shell(seen[-1])
        self.assertTrue(dash.nav[0]["current"])
        self.assertFalse(dash.nav[1]["current"])

        handler.path = "/accounts"
        accounts = [
            {
                "venue": "Binance",
                "account": "binance",
                "assets": [("USDT", "10.00")],
                "unavailable": False,
                "bots": ["hummingbot"],
            }
        ]
        server.PAGE_STATE["accounts"]["accounts"] = accounts
        server.PAGE_STATE["accounts"]["problem"] = ""
        server.PAGE_STATE["accounts"]["built_at"] = time.monotonic()
        with mock.patch.object(server, "schedule_page_refresh"):
            handler.do_GET()
        shell = parse_shell(seen[-1])
        self.assertEqual([item["label"] for item in shell.nav if item["current"]], ["Accounts"])
        self.assertEqual(shell.accounts[0]["title"], "Binance")

    def test_accounts_page_shows_pie_totals_and_hides_from_and_dust(self):
        # HUD-26: pie + legend for slices >= $1, card and page USDT totals, no From section.
        prices = {"SOL": Decimal("100"), "BNB": Decimal("450")}
        accounts = [
            {
                "venue": "Binance",
                "account": "binance",
                "assets": [
                    ("USDT", "350.00"),
                    ("SOL", "12.50"),
                    ("BNB", "0.001"),  # $0.45 dust: in total, off pie
                    ("WLFI", "100.00"),  # no price: left out of total
                ],
                "unavailable": False,
                "bots": ["hummingbot"],
                "valuation": server.value_account_assets(
                    [("USDT", "350.00"), ("SOL", "12.50"), ("BNB", "0.001"), ("WLFI", "100.00")],
                    prices,
                    {"SOL": server.PRICE_SOURCE_MARKET, "BNB": server.PRICE_SOURCE_MARKET},
                ),
            },
            {
                "venue": "GRVT",
                "account": "grvt_perpetual",
                "assets": [("USDT", "50.00")],
                "unavailable": False,
                "bots": ["hb1"],
                "valuation": server.value_account_assets([("USDT", "50.00")], prices),
            },
        ]
        html = server.accounts_page(accounts, "").decode()
        shell = parse_shell(html)

        self.assertEqual(shell.total_label, "Total Balance")
        # 350 + 12.50*100 + 0.001*450 + 50 = 350 + 1250 + 0.45 + 50 = 1650.45
        self.assertEqual(shell.total_value, "$1,650.45")
        self.assertEqual(shell.accounts[0]["total"], "$1,600.45USDT equivalent")
        self.assertTrue(shell.accounts[0]["has_pie"])
        legend_text = " ".join(shell.accounts[0]["legend"])
        self.assertIn("SOL", legend_text)
        self.assertIn("USDT", legend_text)
        self.assertNotIn("BNB", legend_text)  # under $1 off the legend
        self.assertNotIn("WLFI", legend_text)  # unpriced off the legend
        # HUD-151: the card states the balance read age and the price source, without the
        # old dust and unpriced footer notes.
        self.assertEqual(
            shell.accounts[0]["note"],
            "Reported by the exchanges · fetch time not recorded · Prices: market quotes",
        )
        self.assertEqual(shell.accounts[0]["from"], [])
        self.assertNotIn(">From<", html)
        self.assertIn("<svg class=\"pie\"", html)
        self.assertTrue(shell.accounts[1]["has_pie"])
        self.assertEqual(shell.accounts[1]["total"], "$50.00USDT equivalent")

    def test_fill_prices_come_from_bot_sqlite_and_value_assets(self):
        # HUD-26: stables at $1; fill prices mark other bases; unpriced stay out of USDT total.
        root = self.folder / "hb1"
        (root / "data").mkdir(parents=True)
        make_trading_db(
            root / "data" / "conf_spot.sqlite",
            fills=[
                ("binance", "SOL", "USDT", 1797000000000, "BUY", 100_000_000, 1_000_000, 0),
                ("binance", "BNB", "USDT", 1797000001000, "BUY", 450_000_000, 1_000_000, 0),
            ],
        )
        with mock.patch.object(server, "instance_root", lambda name: root if name == "hb1" else None):
            prices = server.collect_fill_prices(["hb1"])
        self.assertEqual(prices["SOL"], Decimal("100"))
        self.assertEqual(prices["BNB"], Decimal("450"))

        valuation = server.value_account_assets(
            [("USOL", "2.00"), ("USDT", "10.00"), ("WLFI", "5.00"), ("BNB", "0.001")],
            prices,
        )
        # USOL aliases to SOL at $100 -> $200; USDT $10; BNB dust $0.45; WLFI unpriced.
        self.assertEqual(valuation["total"], Decimal("210.45"))
        self.assertEqual([item["symbol"] for item in valuation["slices"]], ["USOL", "USDT"])
        self.assertEqual([item["symbol"] for item in valuation["dust"]], ["BNB"])
        self.assertEqual(valuation["unpriced"], [("WLFI", "5.00")])

        # A pie with one slice is a full circle, not a 360-degree arc (SVG would draw nothing).
        single = server.pie_svg([{"symbol": "USDT", "amount": "10.00", "usdt": Decimal("10")}])
        self.assertIn("<circle ", single)
        multi = server.pie_svg(
            [
                {"symbol": "USDT", "amount": "10.00", "usdt": Decimal("10")},
                {"symbol": "SOL", "amount": "1.00", "usdt": Decimal("100")},
            ]
        )
        self.assertIn("<path ", multi)
        self.assertNotIn("<script", multi.lower())


class BalancePriceSyncTest(unittest.TestCase):
    """HUD-151 captain's ask: Accounts values every holding at market price with fills only as
    fallback, P&L and balances share one price snapshot so Start Balance stays fixed, and cards
    show the real exchange read age and the price source used."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")

    def build_accounts(self, totals, market=None, fills=None, connectors=None):
        bridge = FakeBridge(totals=totals, connectors=connectors)
        market_calls = []

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200, [{"name": name, "status": "running"} for name in totals]
                ),
            }.get(path, (404, None))

        def fake_market(assets):
            market_calls.append(set(assets))
            return dict(market or {})

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ), mock.patch.object(
            server, "strategy_note", lambda name: "bot program not started"
        ), mock.patch.object(
            server, "refresh_wallet_balances", lambda: None
        ), mock.patch.object(
            server, "collect_market_prices", fake_market
        ), mock.patch.object(
            server, "collect_fill_prices", lambda names: dict(fills or {})
        ), mock.patch.object(
            server, "load_account_labels", lambda: []
        ):
            accounts, _note = server.build_accounts()
        return accounts, market_calls

    def test_market_quote_wins_over_bot_fill_for_the_same_asset(self):
        accounts, market_calls = self.build_accounts(
            {"hb1": {"binance": {"BTC": "0.00598", "DYM": "10", "USDT": "100"}}},
            market={"BTC": Decimal("48808.13"), "DYM": Decimal("2.00")},
            fills={"BTC": Decimal("49618.73"), "DYM": Decimal("1.50")},
        )
        self.assertEqual(market_calls, [{"BTC", "DYM"}])
        valuation = accounts[0]["valuation"]
        items = {item["symbol"]: item for item in valuation["slices"] + valuation["dust"]}
        self.assertEqual(items["BTC"]["unit"], Decimal("48808.13"))
        self.assertEqual(items["BTC"]["usdt"], Decimal("0.00598") * Decimal("48808.13"))
        self.assertEqual(items["BTC"]["source"], server.PRICE_SOURCE_MARKET)
        row = {
            "btc_live_price": Decimal("48808.13"),
            "btc_market": {"state": "ok", "candles": [{"close": 49618.73}]},
        }
        self.assertEqual(server.btc_market_price(row), Decimal("48808.13"))
        self.assertEqual(items["DYM"]["unit"], Decimal("2.00"))
        self.assertEqual(items["DYM"]["usdt"], Decimal("20.00"))
        self.assertEqual(items["DYM"]["source"], server.PRICE_SOURCE_MARKET)
        self.assertEqual(
            valuation["total"],
            Decimal("100") + Decimal("0.00598") * Decimal("48808.13") + Decimal("20.00"),
        )

    def test_fill_price_is_used_only_when_no_market_quote_exists(self):
        accounts, _calls = self.build_accounts(
            {"hb1": {"binance": {"DYM": "10", "ETH": "2", "USDT": "50", "WLFI": "5"}}},
            market={"DYM": Decimal("2.00")},
            fills={"DYM": Decimal("1.50"), "ETH": Decimal("3000")},
        )
        valuation = accounts[0]["valuation"]
        items = {item["symbol"]: item for item in valuation["slices"] + valuation["dust"]}
        self.assertEqual(items["DYM"]["unit"], Decimal("2.00"))
        self.assertEqual(items["DYM"]["source"], server.PRICE_SOURCE_MARKET)
        self.assertEqual(items["ETH"]["unit"], Decimal("3000"))
        self.assertEqual(items["ETH"]["source"], server.PRICE_SOURCE_FILL)
        self.assertEqual(valuation["unpriced"], [("WLFI", "5")])
        self.assertEqual(valuation["total"], Decimal("50") + Decimal("20") + Decimal("6000"))
        card = parse_shell(server.accounts_page(accounts, "")).accounts[0]
        self.assertIn(
            "Prices: market quote for DYM; last fill fallback for ETH", card["note"]
        )

    def test_account_total_equals_sum_of_valued_holdings(self):
        accounts, _calls = self.build_accounts(
            {"hb1": {"binance": {"BTC": "0.00598", "USDT": "350.00"}}},
            market={"BTC": Decimal("48808.13")},
            fills={"BTC": Decimal("49618.73")},
        )
        valuation = accounts[0]["valuation"]
        btc = next(item for item in valuation["slices"] if item["symbol"] == "BTC")
        self.assertEqual(btc["usdt"], Decimal("0.00598") * Decimal("48808.13"))
        valued = sum(
            (item["usdt"] for item in valuation["slices"] + valuation["dust"]), Decimal(0)
        )
        self.assertEqual(valuation["total"], valued)
        self.assertEqual(
            valuation["total"], Decimal("350.00") + Decimal("0.00598") * Decimal("48808.13")
        )
        shell = parse_shell(server.accounts_page(accounts, ""))
        self.assertEqual(shell.total_value, "$641.87")
        self.assertEqual(shell.accounts[0]["total"], "$641.87USDT equivalent")
        self.assertIn("BTC 0.00598 $291.87", shell.accounts[0]["legend"])

    def test_start_balance_stays_fixed_when_btc_price_moves_and_pnl_moves(self):
        tracker = tracker_file()
        tracker["sums"] = {
            "trading": 0.0, "leftover": 0.0, "total": 0.0, "held_usd": 0.0,
            "held_live_usd": 0.0,
        }
        inventory = server.parse_inventory(tracker)
        self.assertIsNotNone(inventory)
        seen = []
        for price in (Decimal("48808.13"), Decimal("52000.00")):
            assets = [("BTC", "0.01787541"), ("USDT", "554.62")]
            valuation = server.value_account_assets(
                assets, {"BTC": price}, {"BTC": server.PRICE_SOURCE_MARKET}
            )
            accounts = [{
                "venue": "Binance", "account": "binance", "assets": assets,
                "unavailable": False, "bots": ["hb6"], "fetched_at": time.monotonic(),
                "valuation": valuation,
            }]
            row = make_row(
                "hb6", phase="Live Run Test", style="BTC Spot Directional",
                legs=[("Binance", "binance", "BTC-USDT")], script="btc_manager.yml",
            )
            row["balances"] = {
                "state": "ok",
                "venues": [{
                    "venue": "Binance", "account": "binance", "assets": assets,
                }],
                "fetched_at": time.monotonic(),
            }
            row["btc"] = {
                "config": {"starting_btc": 0.02979235},
                "started": BTC_STARTED,
                "start_price": BTC_START_PRICE,
                "state": None,
                "transactions": None,
            }
            # A stale candle close differs from the account snapshot's market quote;
            # Start Balance must still follow the same snapshot on both sides.
            row["btc_market"] = {
                "state": "ok",
                "candles": [{
                    "ts": 1797984000000, "open": 48033.77, "high": 52100.0,
                    "low": 46132.61, "close": 51000.0,
                }],
            }
            dash = parse_dashboard(server.page(
                [row], accounts, built_at=time.monotonic(),
                inventory=inventory, now=TRACKER_NOW,
            ))
            cards = {tile["aria"]: clean(tile["value"]) for tile in dash.dash_tiles}
            start = Decimal("0.02979235") * BTC_START_PRICE
            total = Decimal("0.01787541") * price + Decimal("554.62")
            self.assertEqual(cards["Start balance"], server.money(start))
            self.assertEqual(cards["Current balances"], server.money(total))
            self.assertEqual(cards["Current P&L"], server.money(total - start, signed=True))
            seen.append(cards)
        self.assertEqual(seen[0]["Start balance"], seen[1]["Start balance"])
        self.assertNotEqual(seen[0]["Current balances"], seen[1]["Current balances"])
        self.assertNotEqual(seen[0]["Current P&L"], seen[1]["Current P&L"])

    def test_account_cards_show_exchange_fetch_age_and_price_source(self):
        server.BALANCE_CACHE["hb1"] = (
            time.monotonic() - 125,
            {"binance": {"DYM": "10", "ETH": "2", "USDT": "50"}},
        )
        accounts, _calls = self.build_accounts(
            {"hb1": {"binance": {"DYM": "10", "ETH": "2", "USDT": "50"}}},
            market={"DYM": Decimal("2.00")},
            fills={"ETH": Decimal("3000")},
        )
        self.assertEqual(accounts[0]["fetched_at"], server.BALANCE_CACHE["hb1"][0])
        html = server.accounts_page(accounts, "", built_at=time.monotonic()).decode()
        self.assertIn("Snapshot updated just now", html)
        card = parse_shell(html).accounts[0]
        self.assertEqual(
            card["note"],
            "Reported by the exchanges · as of 2 min ago · "
            "Prices: market quote for DYM; last fill fallback for ETH",
        )
        self.assertNotIn("cached up to", html)
        missing_time = server.accounts_page([{
            "venue": "GRVT", "account": "grvt_perpetual", "assets": [("USDT", "50")],
            "unavailable": False, "bots": ["hb1"],
        }], "", built_at=time.monotonic()).decode()
        self.assertEqual(
            parse_shell(missing_time).accounts[0]["note"],
            "Reported by the exchanges · fetch time not recorded · Prices: stablecoins at $1",
        )


ACCOUNT_LABELS_FIXTURE = """\
schema: 1
updated_utc: '2026-12-15T13:55:00Z'
accounts:
- id: binance-spot-test04
  name: Binance-spot-test04
  connector: binance
  email: test04@hummingbot.org
  acct_type: sub
  sub_name: test04
  purpose: bot
  fund_type: test
  wallet: ''
  network: ''
  note: ''
  secret_file: binance.yml
  bots: all
  default: true
- id: binance-perps-test04
  name: Binance-perps-test04
  connector: binance_perpetual
  email: test04@hummingbot.org
  acct_type: sub
  sub_name: test04
  purpose: bot
  fund_type: test
  wallet: ''
  network: ''
  note: ''
  secret_file: binance_perpetual.yml
  bots: all
  default: true
- id: kucoin-test02
  name: kucoin-test02
  connector: kucoin
  email: test02@hummingbot.org
  acct_type: main
  sub_name: ''
  purpose: vault
  fund_type: prod
  wallet: ''
  network: ''
  note: ''
  secret_file: ''
  bots: all
  default: false
- id: lighter-perps-1
  name: lighter-perps-1
  connector: lighter_perpetual
  email: ''
  acct_type: main
  sub_name: ''
  purpose: bot
  fund_type: test
  wallet: metamask
  network: ethereum
  note: ''
  secret_file: lighter_perpetual.yml
  bots: all
  default: true
"""

WALLET_ADDRESS_FIXTURE = """\
schema: 1
updated_utc: '2026-12-16T05:55:00Z'
accounts:
- id: binance-spot-test04
  name: Binance-spot-test04
  connector: binance
  email: test04@hummingbot.org
  acct_type: sub
  sub_name: test04
  purpose: bot
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: binance.yml
  bots: all
  default: true
- id: lighter-perps-1
  name: lighter-perps-1
  connector: lighter_perpetual
  email: ''
  acct_type: main
  sub_name: ''
  purpose: bot
  wallet: metamask
  address: '0x32ab12345678901234567890123456789012ab42'
  network: ethereum
  note: ''
  secret_file: lighter_perpetual.yml
  bots: all
  default: true
- id: hyperliquid-spot
  name: hyperliquid-spot
  connector: hyperliquid
  email: ''
  acct_type: main
  sub_name: ''
  purpose: bot
  wallet: metamask
  address: ''
  network: arbitrum
  note: ''
  secret_file: hyperliquid.yml
  bots: all
  default: true
- id: grvt-perps
  name: grvt-perps
  connector: grvt_perpetual
  email: ops@grvt.io
  acct_type: main
  sub_name: ''
  purpose: bot
  wallet: metamask
  address: '0xabcdef1234567890abcdef1234567890abcdef12'
  network: arbitrum
  note: ''
  secret_file: grvt_perpetual.yml
  bots: all
  default: true
- id: derive-perps
  name: derive-perps
  connector: derive_perpetual
  email: ''
  acct_type: main
  sub_name: ''
  purpose: bot
  wallet: rabby
  address: '0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'
  network: arbitrum
  note: ''
  secret_file: derive_perpetual.yml
  bots: all
  default: true
"""

SUB_ACCOUNT_NAME_FIXTURE = """\
schema: 1
updated_utc: '2026-12-17T15:39:00Z'
accounts:
- id: binance-spot-test04
  name: Binance-spot-test04
  connector: binance
  email: test04@hummingbot.org
  acct_type: sub
  sub_name: test04
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: binance.yml
  bots: all
  default: true
- id: binance-perps-test04
  name: Binance-perps-test04
  connector: binance_perpetual
  email: ''
  acct_type: sub
  sub_name: test04
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: binance_perpetual.yml
  bots: all
  default: true
- id: kucoin-sub-hbfund1
  name: kucoin-sub-hbfund1
  connector: kucoin_spot_2
  email: ''
  acct_type: sub
  sub_name: ''
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: kucoin_spot_2.yml
  bots: all
  default: false
- id: kucoin-main
  name: KuCoin main
  connector: kucoin
  email: ''
  acct_type: main
  sub_name: ''
  purpose: vault
  fund_type: prod
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: ''
  bots: all
  default: false
"""

CHAIN_WALLET_FIXTURE = """\
schema: 1
updated_utc: '2026-12-16T07:00:00Z'
accounts:
- id: binance-spot-test04
  name: Binance-spot-test04
  connector: binance
  email: test04@hummingbot.org
  acct_type: sub
  sub_name: test04
  purpose: bot
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: binance.yml
  bots: all
  default: true
- id: kucoin-test02
  name: kucoin-test02
  connector: kucoin
  email: test02@hummingbot.org
  acct_type: main
  sub_name: ''
  purpose: vault
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: ''
  bots: all
  default: false
- id: cold-eth
  name: Cold wallet
  connector: wallet
  email: ''
  acct_type: main
  sub_name: ''
  purpose: vault
  wallet: metamask
  address: '0xabcdef1234567890abcdef1234567890abcdef12'
  network: ethereum
  note: ''
  secret_file: ''
  bots: all
  default: false
- id: arb-vault
  name: Arbitrum wallet
  connector: wallet
  email: ''
  acct_type: main
  sub_name: ''
  purpose: vault
  wallet: rabby
  address: '0x32ab12345678901234567890123456789012ab42'
  network: arbitrum
  note: ''
  secret_file: ''
  bots: all
  default: false
- id: sol-vault
  name: SOL wallet
  connector: wallet
  email: ''
  acct_type: main
  sub_name: ''
  purpose: vault
  wallet: phantom
  address: '7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU'
  network: solana
  note: ''
  secret_file: ''
  bots: all
  default: false
"""


class LabelParser(HTMLParser):
    """Reads account groups, label chips, identity lines and labelled venue cells.

    fund_chip is (text, tone) for the chip styled chip-fund-<tone>, so a test sees both the
    word and which of the two fund colors it was given.
    """

    def __init__(self):
        super().__init__()
        self.stack = []
        self.sections = []
        self.accounts = []
        self.venues = []
        self.balance_rows = []
        self._group = None
        self._account = None
        self._market = None
        self._bal = None
        self._capture = None
        self._identity_text = ""
        self._chip_target = None
        self._chip_text = ""
        self._chip_tone = ""

    def inside(self, tag):
        return any(item[0] == tag for item in self.stack)

    def inside_class(self, tag, name):
        return any(item[0] == tag and name in item[1] for item in self.stack)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        self.stack.append((tag, classes, attributes))
        if tag == "section" and "acct-group" in classes:
            self._group = {"purpose": attributes.get("data-purpose"), "title": "", "accounts": []}
            self.sections.append(self._group)
        elif tag == "h2" and "acct-group-title" in classes and self._group is not None:
            self._capture = ("section_title", self._group)
        elif tag == "article" and "acct-card" in classes:
            self._account = {
                "account": attributes.get("data-account") or "",
                "title": "",
                "chips": [],
                "fund_chip": None,
                "identity": "",
                "identity_lines": [],
                "addr_titles": [],
                "code": "",
                "section": self._group["purpose"] if self._group else "",
            }
            self.accounts.append(self._account)
            if self._group is not None:
                self._group["accounts"].append(self._account["account"])
        elif tag == "h2" and self._account is not None and self.inside_class("article", "acct-card"):
            self._capture = ("account_title", self._account)
        elif self._account is not None and tag == "code" and self.inside_class("p", "acct-id"):
            self._capture = ("account_code", self._account)
        elif tag == "tr" and self._market is None and self.inside("tbody") and self.inside_class("section", "markets"):
            self._market = {"venue": "", "chips": [], "fund_chip": None, "identity": "", "identity_lines": [], "addr_titles": [], "code": ""}
            self.venues.append(self._market)
        elif self._market is not None and tag == "b":
            self._capture = ("market_venue", self._market)
        elif self._market is not None and tag == "code":
            self._capture = ("market_code", self._market)
        elif tag == "p" and "identity" in classes:
            target = self._account if self._account is not None and self.inside_class("article", "acct-card") else self._market
            if target is not None:
                self._capture = ("identity", target)
                self._identity_text = ""
        elif tag == "span" and "addr" in classes and self._capture is not None and self._capture[0] == "identity":
            self._capture[1]["addr_titles"].append(attributes.get("title") or "")
        elif tag == "span" and "chip" in classes:
            if self._account is not None and self.inside_class("article", "acct-card"):
                self._chip_target = self._account
            elif self._market is not None:
                self._chip_target = self._market
            elif self._bal is not None:
                self._chip_target = self._bal
            self._chip_text = ""
            self._chip_tone = next((name[len("chip-fund-"):] for name in classes if name.startswith("chip-fund-")), "")
        elif tag == "div" and "bal-row" in classes:
            self._bal = {"dt": "", "chips": [], "fund_chip": None}
            self.balance_rows.append(self._bal)
        elif self._bal is not None and tag == "dt":
            self._capture = ("dt", self._bal)

    def handle_endtag(self, tag):
        if tag == "span" and self._chip_target is not None:
            chip = self._chip_text.strip()
            if chip:
                self._chip_target["chips"].append(chip)
                if self._chip_tone:
                    self._chip_target["fund_chip"] = (chip, self._chip_tone)
            self._chip_target = None
            self._chip_text = ""
        if self._capture is not None:
            kind, target = self._capture
            closing = {
                "section_title": "h2", "account_title": "h2", "account_code": "code",
                "market_venue": "b", "market_code": "code", "identity": "p", "dt": "dt",
            }[kind]
            if tag == closing:
                if kind == "identity":
                    line = self._identity_text.strip()
                    target["identity_lines"].append(line)
                    target["identity"] = "\n".join(target["identity_lines"])
                    self._identity_text = ""
                self._capture = None
        while self.stack:
            open_tag = self.stack.pop()[0]
            if open_tag == tag:
                break
        if tag == "article" and self._account is not None:
            self._account = None
        if tag == "tr" and self._market is not None:
            self._market = None
        if tag == "div" and self._bal is not None and not any(
            item[0] == "div" and "bal-row" in item[1] for item in self.stack
        ):
            self._bal = None
        if tag == "section" and self._group is not None and not self.inside_class("section", "acct-group"):
            self._group = None

    def handle_data(self, data):
        if self._chip_target is not None:
            self._chip_text += data
            return
        if self._capture is None:
            return
        if self._capture[0] == "identity":
            self._identity_text += data
            return
        text = data.strip()
        if not text:
            return
        kind, target = self._capture
        if kind in {"section_title", "account_title"}:
            target[{"section_title": "title", "account_title": "title"}[kind]] += text
        elif kind in {"market_venue", "market_code"}:
            target[{"market_venue": "venue", "market_code": "code"}[kind]] += text
        elif kind == "account_code":
            target["code"] += text
        elif kind == "dt":
            target["dt"] += text


def parse_labels(html_text):
    parser = LabelParser()
    parser.feed(html_text.decode() if isinstance(html_text, bytes) else html_text)
    return parser


def kucoin_shown():
    """The labels fixtures' only exchange Vault is a KuCoin account, which Accounts leaves
    off; tests about Vault cards in general show it again rather than lose that coverage."""
    return mock.patch.object(server, "HIDDEN_ACCOUNT_VENUES", set())


class AccountLabelsTest(unittest.TestCase):
    """HUD-50: label chips on Dashboard and Accounts, split Spot/Perps/Vault, label-only Vault cards."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.TRADING_CACHE.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.TRADING_CACHE.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")

    def write_labels(self, text=ACCOUNT_LABELS_FIXTURE):
        path = self.folder / "labels.yml"
        path.write_text(text, encoding="utf-8")
        return path

    def load_fixture(self):
        path = self.write_labels()
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", path):
            return server.load_account_labels()

    def test_load_account_labels_reads_schema_one_file_and_missing_or_wrong_schema_is_empty(self):
        rows = self.load_fixture()
        self.assertEqual(
            [row["id"] for row in rows],
            ["binance-spot-test04", "binance-perps-test04", "kucoin-test02", "lighter-perps-1"],
        )
        lighter = rows[3]
        self.assertEqual((lighter["wallet"], lighter["network"], lighter["default"]), ("metamask", "ethereum", True))
        self.assertEqual((rows[2]["purpose"], rows[2]["default"]), ("vault", False))
        self.assertEqual([row["fund_type"] for row in rows], ["test", "test", "prod", "test"])
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", self.folder / "missing.yml"):
            self.assertEqual(server.load_account_labels(), [])
        bad = self.folder / "bad.yml"
        bad.write_text("schema: 2\naccounts: []\n", encoding="utf-8")
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", bad):
            self.assertEqual(server.load_account_labels(), [])

    def test_label_matching_prefers_default_then_single_row_and_never_invents(self):
        default = {"id": "a", "connector": "binance", "default": True}
        other = {"id": "b", "connector": "binance", "default": False}
        lone = {"id": "c", "connector": "kucoin", "default": False}
        ambiguous = [{"id": "d", "connector": "grvt", "default": False}, {"id": "e", "connector": "grvt", "default": False}]
        labels = [default, other, lone] + ambiguous
        self.assertIs(server.match_account_label("binance", labels), default)
        self.assertIs(server.match_account_label("kucoin", labels), lone)
        self.assertIsNone(server.match_account_label("grvt", labels))
        self.assertIsNone(server.match_account_label("derive", labels))
        self.assertIsNone(server.match_account_label("", labels))

    def test_chips_and_identity_follow_label_fields(self):
        rows = {row["id"]: row for row in self.load_fixture()}
        self.assertEqual(server.account_chips("binance", rows["binance-spot-test04"]), ["spot", "sub", "test"])
        self.assertEqual(server.account_chips("binance_perpetual", rows["binance-perps-test04"]), ["perps", "sub", "test"])
        self.assertEqual(server.account_chips("lighter_perpetual", rows["lighter-perps-1"]), ["perps", "main", "test", "eth"])
        self.assertEqual(server.account_chips("kucoin", rows["kucoin-test02"]), ["spot", "main", "prod"])
        # labelctl.py writes a blank fund type for "not known yet".
        blank = self.write_labels("schema: 1\naccounts:\n- id: dydx-new\n  connector: dydx\n  fund_type: ''\n")
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", blank):
            self.assertEqual(server.account_chips("dydx", server.load_account_labels()[0]), ["spot", "main"])
        self.assertEqual(server.short_network("solana"), "sol")
        self.assertEqual(server.short_network("avalanche"), "avax")
        self.assertEqual(server.short_network("evm"), "multi-chain")
        evm_label = {**rows["lighter-perps-1"], "network": "evm"}
        self.assertEqual(
            server.account_chips("lighter_perpetual", evm_label), ["perps", "main", "test", "multi-chain"]
        )
        self.assertEqual(server.identity_text(rows["binance-spot-test04"]), "test04@hummingbot.org")
        self.assertEqual(server.identity_text(rows["lighter-perps-1"]), "metamask")
        self.assertEqual(
            server.identity_text({"wallet": "metamask", "address": "0x23456789012345678901234567890123456723fe"}),
            "0x23...23fe metamask",
        )
        self.assertEqual(
            server.identity_text({"wallet": "metamask", "address": "0x" + "aa" * 32}),
            "metamask",
        )

    def test_load_account_labels_keeps_only_valid_public_wallet_address(self):
        fixtures = [
            ("lighter_perpetual", "0x32ab12345678901234567890123456789012ab42"),
            ("hyperliquid", "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU"),
            ("derive_perpetual", "0x" + "ab" * 32),
            ("dydx", "0x12345678"),
            ("kucoin", "0x" + "a" * 39),
        ]
        lines = ["schema: 1", "accounts:"]
        for index, (connector, address) in enumerate(fixtures):
            lines += [
                f"- id: row-{index}",
                f"  connector: {connector}",
                "  wallet: metamask",
                f"  address: '{address}'",
                "  default: true",
            ]
        path = self.write_labels("\n".join(lines) + "\n")
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", path):
            rows = server.load_account_labels()
        self.assertEqual(
            [row["address"] for row in rows],
            [fixtures[0][1], fixtures[1][1], "", "", ""],
        )

    def test_wallet_address_display_on_accounts_and_dashboard(self):
        path = self.write_labels(WALLET_ADDRESS_FIXTURE)
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", path):
            labels = server.load_account_labels()
        by_id = {row["id"]: row for row in labels}
        lighter_address = "0x32ab12345678901234567890123456789012ab42"
        grvt_address = "0xabcdef1234567890abcdef1234567890abcdef12"
        key_address = "0x" + "aa" * 32
        self.assertEqual(by_id["lighter-perps-1"]["address"], lighter_address)
        self.assertEqual(by_id["grvt-perps"]["address"], grvt_address)
        self.assertEqual(by_id["derive-perps"]["address"], "")
        self.assertEqual(by_id["hyperliquid-spot"]["address"], "")
        self.assertEqual(by_id["binance-spot-test04"]["address"], "")

        expected = [
            ("lighter_perpetual", ["0x32...ab42 metamask"], [lighter_address]),
            ("hyperliquid", ["metamask"], []),
            ("grvt_perpetual", ["ops@grvt.io", "0xab...ef12 metamask"], [grvt_address]),
            ("derive_perpetual", ["rabby"], []),
            ("binance", ["test04", "test04@hummingbot.org"], []),
        ]
        legs = [
            ("Lighter", "lighter_perpetual", "BNB-USDC"),
            ("Hyperliquid", "hyperliquid", "ETH-USDT"),
            ("GRVT", "grvt_perpetual", "BNB-USDT"),
            ("Derive", "derive_perpetual", "ETH-USDT"),
            ("Binance", "binance", "SOL-USDT"),
        ]
        row = make_row("hb1", style="Perps XEMM", script="perp.py", legs=legs)
        row["legs"] = [dict(leg, label=server.match_account_label(leg["account"], labels)) for leg in row["legs"]]
        dashboard_html = server.type_page("perps-xemm", [row], "")
        dashboard = parse_labels(dashboard_html)
        self.assertEqual(
            [(venue["venue"], venue["identity_lines"], venue["addr_titles"]) for venue in dashboard.venues],
            [
                ("Lighter", ["0x32...ab42 metamask"], [lighter_address]),
                ("Hyperliquid", ["metamask"], []),
                ("GRVT", ["ops@grvt.io", "0xab...ef12 metamask"], [grvt_address]),
                ("Derive", ["rabby"], []),
                ("Binance", ["test04@hummingbot.org"], []),
            ],
        )

        account_rows = [
            {
                "venue": venue,
                "account": account,
                "assets": [],
                "unavailable": False,
                "bots": ["hb1"],
            }
            for venue, account, _pair in legs
        ]
        labelled = server.apply_account_labels(account_rows, labels)
        accounts_html = server.accounts_page(labelled, "")
        accounts = parse_labels(accounts_html)
        cards = {card["account"]: card for card in accounts.accounts}
        for account, lines, titles in expected:
            self.assertEqual(cards[account]["identity_lines"], lines)
            self.assertEqual(cards[account]["addr_titles"], titles)

        for html_text in (dashboard_html.decode(), accounts_html.decode()):
            self.assertNotIn(key_address, html_text)
            self.assertIn('.identity .addr { font-family: ui-monospace', html_text)

    def test_accounts_sub_account_shows_its_name_above_email_or_in_its_place_without_one(self):
        """On Accounts, a sub account's name sits above its email, and in the email line when none is set."""
        path = self.write_labels(SUB_ACCOUNT_NAME_FIXTURE)
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", path):
            labels = server.load_account_labels()
        rows = [
            {"venue": venue, "account": account, "assets": [], "unavailable": False, "bots": ["hb1"]}
            for venue, account in [
                ("Binance", "binance"),
                ("Binance", "binance_perpetual"),
                ("KuCoin", "kucoin_spot_2"),
                ("KuCoin", "kucoin"),
            ]
        ]
        parsed = parse_labels(server.accounts_page(server.apply_account_labels(rows, labels), ""))
        cards = {card["account"]: card for card in parsed.accounts}
        self.assertEqual(
            {account: (card["chips"], card["identity_lines"]) for account, card in cards.items()},
            {
                "binance": (["spot", "sub", "test"], ["test04", "test04@hummingbot.org"]),
                "binance_perpetual": (["perps", "sub", "test"], ["test04"]),
                "kucoin_spot_2": (["spot", "sub", "test"], ["kucoin-sub-hbfund1"]),
                "kucoin": (["spot", "main", "prod"], []),
            },
        )

    def test_accounts_show_okx_sub_names_above_email_and_dotted_perps_under_perps(self):
        labels_text = """\
schema: 1
updated_utc: '2026-12-29T13:00:00Z'
accounts:
- id: okx-sub-hbot1
  name: okx-sub-hbot1
  connector: okx
  email: operations@hummingbot.org
  acct_type: sub
  sub_name: okx-sub-hbot1
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: okx.yml
  bots: hb1,hb2,hb3
  default: true
- id: okx_sub_okxhbot03
  name: okx_sub_okxhbot03
  connector: okx.okxhbot03
  email: operations@hummingbot.org
  acct_type: sub
  sub_name: okx_sub_okxhbot03
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: okx.okxhbot03.yml
  bots: hb1,hb2,hb3
  default: false
- id: okx-sub-hbot2
  name: okx-sub-hbot2
  connector: okx_perpetual
  email: operations@hummingbot.org
  acct_type: sub
  sub_name: okx-sub-hbot2
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: okx_perpetual.yml
  bots: main,hb4,hb5
  default: true
- id: okx_sub_okxhbot04
  name: okx_sub_okxhbot04
  connector: okx_perpetual.okxhbot04
  email: operations@hummingbot.org
  acct_type: sub
  sub_name: okx_sub_okxhbot04
  purpose: bot
  fund_type: test
  wallet: ''
  address: ''
  network: ''
  note: ''
  secret_file: okx_perpetual.okxhbot04.yml
  bots: main,hb4,hb5
  default: false
"""
        path = self.write_labels(labels_text)
        with mock.patch.object(server, "ACCOUNT_LABELS_PATH", path):
            labels = server.load_account_labels()
        rows = [
            {
                "venue": "Okx",
                "account": account,
                "assets": [("USDT", "100")],
                "unavailable": False,
                "bots": ["hb1"],
            }
            for account in ("okx", "okx.okxhbot03", "okx_perpetual", "okx_perpetual.okxhbot04")
        ]
        parsed = parse_labels(server.accounts_page(server.apply_account_labels(rows, labels), ""))
        self.assertEqual(
            [(section["purpose"], section["title"], section["accounts"]) for section in parsed.sections],
            [
                ("spot", "Spot", ["okx", "okx.okxhbot03"]),
                ("perps", "Perps", ["okx_perpetual", "okx_perpetual.okxhbot04"]),
            ],
        )
        cards = {card["account"]: card for card in parsed.accounts}
        self.assertEqual(
            {account: (card["chips"], card["identity_lines"]) for account, card in cards.items()},
            {
                "okx": (["spot", "sub", "test"], ["okx-sub-hbot1", "operations@hummingbot.org"]),
                "okx.okxhbot03": (["spot", "sub", "test"], ["okx_sub_okxhbot03", "operations@hummingbot.org"]),
                "okx_perpetual": (["perps", "sub", "test"], ["okx-sub-hbot2", "operations@hummingbot.org"]),
                "okx_perpetual.okxhbot04": (["perps", "sub", "test"], ["okx_sub_okxhbot04", "operations@hummingbot.org"]),
            },
        )
        self.assertEqual(server.account_market("okx.okxhbot03"), "spot")
        self.assertEqual(server.account_market("okx_perpetual.okxhbot04"), "perps")

    def test_accounts_sub_name_fallback_dedupe_and_main_account(self):
        base = {
            "email": "ops@example.org",
            "acct_type": "sub",
            "purpose": "bot",
            "fund_type": "test",
        }
        self.assertEqual(
            server.identity_entries(dict(base, name="label-name", sub_name=""), sub_name_line=True),
            [("name", "label-name", ""), ("email", "ops@example.org", "")],
        )
        self.assertEqual(
            server.identity_entries(dict(base, name="same", sub_name="same", email="same"), sub_name_line=True),
            [("email", "same", "")],
        )
        self.assertEqual(
            server.identity_entries(dict(base, name="label-name", sub_name="ops@example.org"), sub_name_line=True),
            [("email", "ops@example.org", "")],
        )
        self.assertEqual(
            server.identity_entries(dict(base, name="main-name", acct_type="main", sub_name=""), sub_name_line=True),
            [("email", "ops@example.org", "")],
        )
        self.assertEqual(
            server.identity_entries(dict(base, name="label-name", sub_name="sub-name"), sub_name_line=False),
            [("email", "ops@example.org", "")],
        )

    def test_dashboard_labeled_venues_replace_raw_ids_with_chips_and_identity(self):
        labels = self.load_fixture()
        row = make_row(
            "hb1", style="Perps XEMM", script="perp.py",
            legs=[("Lighter", "lighter_perpetual", "BNB-USDC"), ("GRVT", "grvt_perpetual", "BNB-USDT"), ("Binance", "binance", "SOL-USDT")],
        )
        row["legs"] = [dict(leg, label=server.match_account_label(leg["account"], labels)) for leg in row["legs"]]
        parsed = parse_labels(server.type_page("perps-xemm", [row], ""))
        self.assertEqual(
            [(venue["venue"], venue["chips"], venue["fund_chip"], venue["identity"], venue["code"]) for venue in parsed.venues],
            [
                ("Lighter", ["perps", "main", "test", "eth"], ("test", "test"), "metamask", ""),
                ("GRVT", [], None, "", "grvt_perpetual"),
                ("Binance", ["spot", "sub", "test"], ("test", "test"), "test04@hummingbot.org", ""),
            ],
        )

    def test_dashboard_balance_rows_show_venue_name_without_account_chips(self):
        """Balances rows carry no chips: the Venues rows above already show them for the same account."""
        labels = self.load_fixture()
        root = self.folder / "hb1"
        write_instance(
            root,
            {"conf_perp_xemm_bnb_grvt_lighter.yml": HB1_PERP_XEMM},
            {},
            [("logs_conf_perp_xemm_bnb_grvt_lighter.log", 0)],
        )
        bridge = FakeBridge()

        def fake_api(path):
            return {
                "/docker/active-containers": (200, [{"name": "hb1", "status": "running"}]),
                "/accounts/": (200, []),
                "/accounts/gateway/wallets": (503, None),
                "/bot-orchestration/bot-runs": (200, {}),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "LABELS_PATH", self.folder / "no-labels.yml"  # never the host's own file
        ), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "instance_root", lambda name: root if name == "hb1" else None), mock.patch.object(
            server, "strategy_note", lambda name: "bot program not started"
        ), mock.patch.object(server, "load_account_labels", lambda: labels), mock.patch.object(
            server.subprocess, "run", bridge
        ):
            rows, note = server.build_rows()
        legs = {leg["account"]: leg["label"] for leg in rows[0]["legs"]}
        self.assertIsNone(legs["grvt_perpetual"])
        self.assertEqual(legs["lighter_perpetual"]["id"], "lighter-perps-1")
        parsed = parse_labels(
            b"".join(server.type_page(slug, rows, note) for slug in TYPE_SLUGS)
        )
        self.assertEqual(
            [(item["dt"].strip(), item["chips"]) for item in parsed.balance_rows],
            [("GRVT", []), ("Lighter", [])],
        )

    def test_accounts_split_spot_perps_and_vault_and_show_label_only_vault_cards(self):
        # Separate spot and perps bots on Accounts: bot keys by market, Vault its own group.
        labels = self.load_fixture()
        bridge = FakeBridge(
            connectors={
                "hb1": ["binance_perpetual", "grvt_perpetual", "lighter_perpetual", "derive_perpetual"],
                "hummingbot": ["binance"],
            }
        )

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200,
                    [{"name": "hb1", "status": "running"}, {"name": "hummingbot", "status": "running"}],
                ),
            }.get(path, (404, None))

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "load_account_labels", lambda: labels), mock.patch.object(
            server.subprocess, "run", bridge
        ), mock.patch.object(server, "instance_root", lambda name: None), kucoin_shown():
            accounts, _note = server.build_accounts()
        html = server.accounts_page(accounts, "")
        parsed = parse_labels(html)
        self.assertEqual(
            [(section["purpose"], section["title"]) for section in parsed.sections],
            [("spot", "Spot"), ("perps", "Perps"), ("vault", "Vault")],
        )
        self.assertEqual(parsed.sections[0]["accounts"], ["binance", "hyperliquid"])
        self.assertEqual(
            parsed.sections[1]["accounts"],
            ["binance_perpetual", "derive_perpetual", "grvt_perpetual", "lighter_perpetual"],
        )
        self.assertEqual(parsed.sections[2]["accounts"], ["kucoin"])
        cards = {card["account"]: card for card in parsed.accounts}
        self.assertEqual((cards["binance"]["title"], cards["binance"]["chips"], cards["binance"]["identity"]), ("Binance", ["spot", "sub", "test"], "test04\ntest04@hummingbot.org"))
        self.assertEqual(cards["binance"]["section"], "spot")
        self.assertEqual((cards["binance_perpetual"]["chips"], cards["binance_perpetual"]["identity"]), (["perps", "sub", "test"], "test04\ntest04@hummingbot.org"))
        self.assertEqual(cards["binance_perpetual"]["section"], "perps")
        self.assertEqual((cards["lighter_perpetual"]["title"], cards["lighter_perpetual"]["chips"], cards["lighter_perpetual"]["identity"]), ("Lighter", ["perps", "main", "test", "eth"], "metamask"))
        self.assertEqual((cards["grvt_perpetual"]["chips"], cards["grvt_perpetual"]["code"]), ([], "grvt_perpetual"))
        self.assertEqual((cards["derive_perpetual"]["chips"], cards["derive_perpetual"]["code"]), ([], "derive_perpetual"))
        self.assertEqual((cards["kucoin"]["title"], cards["kucoin"]["chips"], cards["kucoin"]["identity"], cards["kucoin"]["code"]), ("KuCoin", ["spot", "main", "prod"], "test02@hummingbot.org", ""))
        self.assertEqual(cards["kucoin"]["section"], "vault")
        self.assertEqual(
            {account: card["fund_chip"] for account, card in cards.items()},
            {
                "binance": ("test", "test"), "binance_perpetual": ("test", "test"),
                "lighter_perpetual": ("test", "test"), "kucoin": ("prod", "prod"),
                "grvt_perpetual": None, "derive_perpetual": None, "hyperliquid": None,
            },
        )
        shell = parse_shell(html)
        notes = {card["account"]: card["note"] for card in shell.accounts}
        self.assertEqual(notes["derive_perpetual"], "Balances unavailable right now")
        self.assertEqual(notes["kucoin"], "No non-zero balances reported")

    def test_accounts_and_dashboard_leave_kucoin_out(self):
        # Ask: remove the KuCoin cards from Accounts; Dashboard account tiles agree with it.
        # The fixture's kucoin-test02 Vault label has no key file here, so it is label-only.
        labels = self.load_fixture()
        bridge = FakeBridge(
            totals={
                "hb1": {"binance_perpetual": {"USDT": "99.63"}, "kucoin_perpetual": {}},
                "hummingbot": {"binance": {"USDT": "56.24"}, "kucoin_vault": {"USDT": "0.0051"}},
            },
        )

        def fake_api(path):
            if path == "/docker/active-containers":
                return 200, [{"name": "hb1", "status": "running"}, {"name": "hummingbot", "status": "running"}]
            return 404, None

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "load_account_labels", lambda: labels), mock.patch.object(
            server.subprocess, "run", bridge
        ), mock.patch.object(server, "instance_root", lambda name: None):
            accounts, _note = server.build_accounts()

        html = server.accounts_page(accounts, "")
        parsed = parse_labels(html)
        self.assertEqual(
            [(section["purpose"], section["accounts"]) for section in parsed.sections],
            [("spot", ["binance"]), ("perps", ["binance_perpetual"])],
        )
        self.assertNotIn("KuCoin", [card["title"] for card in parsed.accounts])
        shell = parse_shell(html)
        # 56.24 + 99.63; KuCoin's 0.0051 USDT would round it to $155.88.
        self.assertEqual(shell.total_value, "$155.87")
        self.assertEqual(parse_dashboard(html).stats, {"Connected": "2"})

        dash = parse_dashboard(server.page(DASHBOARD_ROWS, accounts))
        cards = {tile["aria"]: tile for tile in dash.dash_tiles}
        self.assertEqual(clean(cards["Current balances"]["value"]), "$155.87")
        self.assertEqual(
            [clean(part) for part in cards["Current balances"]["splits"]],
            ["Spot $56.24 \u00b7 Perps $99.63", "Vault $0.0000 \u00b7 2 accounts"],
        )
        # The Bots rows' balances read no legs' accounts here, and never KuCoin's.
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        self.assertNotIn("KuCoin", visible_text(server.page(DASHBOARD_ROWS, accounts).decode()))

    def test_accounts_omits_empty_spot_or_perps_group(self):
        # Separate spot and perps bots on Accounts: a market with no cards is left out.
        rows = [
            {
                "venue": "Binance",
                "account": "binance_perpetual",
                "assets": [("USDT", "1")],
                "unavailable": False,
                "bots": ["hb1"],
                "label": {
                    "id": "bn-perps",
                    "name": "Binance perps",
                    "connector": "binance_perpetual",
                    "purpose": "bot",
                    "acct_type": "main",
                    "fund_type": "test",
                },
            },
            {
                "venue": "KuCoin",
                "account": "kucoin",
                "assets": [],
                "unavailable": False,
                "bots": [],
                "label": {
                    "id": "kucoin-vault",
                    "name": "KuCoin vault",
                    "connector": "kucoin",
                    "purpose": "vault",
                    "acct_type": "main",
                    "fund_type": "prod",
                },
            },
        ]
        parsed = parse_labels(server.accounts_page(rows, ""))
        self.assertEqual(
            [(section["purpose"], section["title"], section["accounts"]) for section in parsed.sections],
            [("perps", "Perps", ["binance_perpetual"]), ("vault", "Vault", ["kucoin"])],
        )
        self.assertEqual(server.account_market("binance"), "spot")
        self.assertEqual(server.account_market("binance_perpetual"), "perps")
        self.assertEqual(server.account_market(""), "spot")

    def test_key_backed_vault_card_moves_to_vault_without_a_duplicate_label_only_card(self):
        labels = self.load_fixture()
        rows = [
            {"venue": "KuCoin", "account": "kucoin", "assets": [("USDT", "12.00")], "unavailable": False, "bots": ["hb1"]},
        ]
        labelled = server.apply_account_labels(rows, labels)
        self.assertEqual(len(labelled), 1)
        self.assertEqual(labelled[0]["label"]["id"], "kucoin-test02")
        self.assertEqual(server.account_purpose(labelled[0]), "vault")
        parsed = parse_labels(server.accounts_page(labelled, ""))
        self.assertEqual([(section["purpose"], section["accounts"]) for section in parsed.sections], [("vault", ["kucoin"])])

    def test_vault_card_includes_btc_over_one_dollar_from_market_rate(self):
        # HUD-54: vault non-stables use market USDT rates when bots never filled them.
        labels = self.load_fixture()
        bridge = FakeBridge(
            totals={
                "hummingbot": {
                    "kucoin": {"BTC": "0.05", "USDT": "100.00", "WLFI": "5.00"},
                }
            },
            connectors={"hummingbot": ["kucoin"]},
        )

        def fake_api(path):
            if path == "/docker/active-containers":
                return 200, [{"name": "hummingbot", "status": "running"}]
            if path == "/market-data/pool-prices":
                return 200, {"quote_token": "USDT", "prices_count": 1, "prices": {"BTC-USDT": "50000"}}
            if path.startswith("/market-data/"):
                return 200, {}
            return 404, None

        def fake_post(path, payload):
            # Pool already priced BTC; leftover symbols such as WLFI stay unpriced.
            if path in {"/market-data/rates", "/market-data/prices"}:
                return 200, {"rates": {}, "prices": {}}
            self.fail(f"unexpected market POST {path} {payload}")

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "api_post", fake_post), mock.patch.object(
            server, "load_account_labels", lambda: labels
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ), mock.patch.object(server, "collect_fill_prices", lambda names: {}), kucoin_shown():
            accounts, _note = server.build_accounts()
        self.assertEqual(len(accounts), 1)
        self.assertEqual(server.account_purpose(accounts[0]), "vault")
        valuation = accounts[0]["valuation"]
        # 0.05 BTC * 50000 + 100 USDT = 2600; WLFI stays unpriced with no source.
        self.assertEqual(valuation["total"], Decimal("2600.00"))
        self.assertEqual([item["symbol"] for item in valuation["slices"]], ["BTC", "USDT"])
        self.assertEqual(valuation["unpriced"], [("WLFI", "5.00")])

        html = server.accounts_page(accounts, "").decode()
        shell = parse_shell(html)
        self.assertEqual(shell.total_value, "$2,600.00")
        vault = next(card for card in shell.accounts if card["account"] == "kucoin")
        self.assertEqual(vault["total"], "$2,600.00USDT equivalent")
        legend = " ".join(vault["legend"])
        self.assertIn("BTC", legend)
        self.assertIn("USDT", legend)
        self.assertNotIn("WLFI", legend)

    def test_vault_btc_shows_five_places_and_is_priced_from_the_exact_amount(self):
        # HUD-67: two places showed a vault's 0.00642318 BTC as 0.01 and priced it at $455.
        labels = self.load_fixture()
        bridge = FakeBridge(
            totals={"hummingbot": {"kucoin": {"BTC": "0.00642318", "USDT": "1250.40"}}},
            connectors={"hummingbot": ["kucoin"]},
        )

        def fake_api(path):
            if path == "/docker/active-containers":
                return 200, [{"name": "hummingbot", "status": "running"}]
            if path == "/market-data/pool-prices":
                return 200, {"quote_token": "USDT", "prices_count": 1, "prices": {"BTC-USDT": "45500"}}
            if path.startswith("/market-data/"):
                return 200, {}
            return 404, None

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server, "api_post", lambda path, payload: self.fail(path)), mock.patch.object(
            server, "load_account_labels", lambda: labels
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ), mock.patch.object(server, "collect_fill_prices", lambda names: {}), kucoin_shown():
            accounts, _note = server.build_accounts()

        self.assertEqual(server.account_purpose(accounts[0]), "vault")
        valuation = accounts[0]["valuation"]
        btc = next(item for item in valuation["slices"] if item["symbol"] == "BTC")
        # 0.00642318 * 45500 = 292.25469; 0.01 * 45500 would be 455.
        self.assertEqual(btc["usdt"], Decimal("292.25469"))
        self.assertEqual(valuation["total"], Decimal("1542.65469"))

        shell = parse_shell(server.accounts_page(accounts, ""))
        vault = next(card for card in shell.accounts if card["account"] == "kucoin")
        self.assertIn("BTC 0.00642 $292.25", vault["legend"])
        self.assertIn("USDT 1250.40 $1,250.40", vault["legend"])
        self.assertEqual(vault["total"], "$1,542.65USDT equivalent")
        self.assertIn("Prices: market quotes", vault["note"])
        self.assertEqual(shell.total_value, "$1,542.65")

    def test_market_prices_fill_gaps_and_never_guess(self):
        # HUD-54: pool rates price missing bases; empty answers leave the asset unpriced.
        posts = []

        def fake_post(path, payload):
            posts.append((path, payload))
            return 200, {"rates": {}, "prices": {}}

        with mock.patch.object(
            server,
            "api_get",
            side_effect=lambda path: (
                (200, {"prices": {"ETH-USDT": "2000", "BTC-USDC": "45000"}})
                if path == "/market-data/pool-prices"
                else (200, {})
            ),
        ), mock.patch.object(server, "api_post", side_effect=fake_post):
            prices = server.collect_market_prices({"BTC", "ETH", "NOPE"})
        self.assertTrue(posts)  # NOPE still asks the market; BTC/ETH came from the pool
        self.assertEqual(prices["ETH"], Decimal("2000"))
        self.assertEqual(prices["BTC"], Decimal("45000"))
        self.assertNotIn("NOPE", prices)

        with mock.patch.object(server, "api_get", return_value=(500, None)), mock.patch.object(
            server, "api_post", return_value=(500, None)
        ):
            self.assertEqual(server.collect_market_prices({"BTC"}), {})


class ChainWalletBalancesTest(unittest.TestCase):
    """Vault wallets show the public balances walletbal.py saved in wallet-balances.json."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.TRADING_CACHE.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.TRADING_CACHE.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.password = self.folder / "password"
        self.password.write_text("hunter2\n", encoding="utf-8")
        self.balances_path = self.folder / "wallet-balances.json"
        patcher = mock.patch.object(server, "WALLET_BALANCES_PATH", self.balances_path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_balances(self, payload):
        text = payload if isinstance(payload, str) else json.dumps(payload)
        self.balances_path.write_text(text, encoding="utf-8")

    def snapshot(self, row_id, address, network, assets, fetched_unix, ok=True):
        return {
            "id": row_id,
            "address": address,
            "network": network,
            "assets": [{"symbol": symbol, "amount": amount} for symbol, amount in assets],
            "fetched_unix": fetched_unix,
            "ok": ok,
            "error": "" if ok else "no chain answer",
        }

    def test_load_wallet_balances_keeps_rows_and_treats_missing_or_malformed_files_as_empty(self):
        self.assertEqual(server.load_wallet_balances(), {})
        for broken in ("not json", "[]", json.dumps({"schema": 1, "balances": []})):
            self.write_balances(broken)
            self.assertEqual(server.load_wallet_balances(), {}, broken)
        good = self.snapshot("cold-eth", "0xabc", "ethereum", [("ETH", "0.5")], 1700000000)
        self.write_balances({"schema": 1, "balances": {"cold-eth": good, "junk": "not a row"}})
        self.assertEqual(server.load_wallet_balances(), {"cold-eth": good})

    def test_chain_assets_reads_only_a_good_snapshot_for_the_same_address(self):
        evm = {"id": "cold-eth", "address": "0xabcdef1234567890abcdef1234567890abcdef12", "network": "ethereum"}
        sol = {"id": "sol-vault", "address": "7xKXtg2CW87d97TXJSDpbD5jBkheTqA83TZRuJosgAsU", "network": "solana"}
        exchange_vault = {"id": "kucoin-test02", "address": "", "network": ""}
        good = self.snapshot(
            "cold-eth", evm["address"].upper().replace("0X", "0x"), "ethereum",
            [("ETH", "0.5"), ("", "3"), ("USDC", "")], 1700000000,
        )
        good["assets"].append("not an item")
        balances = {
            "cold-eth": good,
            "sol-vault": self.snapshot("sol-vault", sol["address"].lower(), "solana", [("SOL", "2")], 1700000000),
        }

        self.assertEqual(server.chain_assets(exchange_vault, balances), ([], None, False))
        self.assertEqual(server.chain_assets(evm, balances), ([("ETH", "0.5")], 1700000000, False))
        # Solana addresses are case-sensitive, so a lowercased copy is a different wallet.
        self.assertEqual(server.chain_assets(sol, balances), ([], None, True))
        self.assertEqual(server.chain_assets(evm, {}), ([], None, True))
        failed = self.snapshot("cold-eth", evm["address"], "ethereum", [("ETH", "9")], 1700000100, ok=False)
        self.assertEqual(server.chain_assets(evm, {"cold-eth": failed}), ([], 1700000100, True))

        self.assertEqual(server.chain_age(None), "not read yet")
        self.assertEqual(server.chain_age(0), "not read yet")
        self.assertEqual(server.chain_age("soon"), "not read yet")
        self.assertEqual(server.chain_age(time.time() - 7200), "as of 2h ago")

    def test_accounts_vault_wallet_cards_show_saved_chain_balances(self):
        labels_path = self.folder / "labels.yml"
        labels_path.write_text(CHAIN_WALLET_FIXTURE, encoding="utf-8")
        now = time.time()
        self.write_balances(
            {
                "schema": 1,
                "balances": {
                    "cold-eth": self.snapshot(
                        "cold-eth", "0xABCDEF1234567890abcdef1234567890ABCDEF12", "ethereum",
                        [("ETH", "0.5"), ("USDC", "250")], int(now - 7200),
                    ),
                    "arb-vault": self.snapshot(
                        "arb-vault", "0x32ab12345678901234567890123456789012ab42", "arbitrum",
                        [], int(now - 1500),
                    ),
                },
            }
        )
        bridge = FakeBridge(totals={"hummingbot": {"binance": {"USDT": "350"}}})

        def fake_api(path):
            if path == "/docker/active-containers":
                return 200, [{"name": "hummingbot", "status": "running"}]
            if path == "/market-data/pool-prices":
                return 200, {"quote_token": "USDT", "prices_count": 1, "prices": {"ETH-USDT": "2000"}}
            if path.startswith("/market-data/"):
                return 200, {}
            return 404, None

        with mock.patch.object(server, "BRIDGE_PASSWORD", self.password), mock.patch.object(
            server, "ACCOUNT_LABELS_PATH", labels_path
        ), mock.patch.object(server, "api_get", fake_api), mock.patch.object(
            server, "api_post", lambda path, payload: (200, {"rates": {}, "prices": {}})
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "instance_root", lambda name: None
        ), mock.patch.object(server, "collect_fill_prices", lambda names: {}), kucoin_shown():
            accounts, _note = server.build_accounts()

        # Wallet rows add no bridge call: only the one balances sweep and one key listing run.
        self.assertEqual(sorted(call["argv"][-1] for call in bridge.calls), ["balances", "connectors"])
        html = server.accounts_page(accounts, "")
        labelled = parse_labels(html)
        self.assertEqual(
            [(section["purpose"], [card["title"] for card in labelled.accounts if card["section"] == section["purpose"]])
             for section in labelled.sections],
            [("spot", ["Binance"]), ("vault", ["KuCoin", "Cold wallet", "Arbitrum wallet", "SOL wallet"])],
        )
        shell = parse_shell(html)
        cards = {card["title"]: card for card in shell.accounts}
        cold = cards["Cold wallet"]
        self.assertEqual(cold["total"], "$1,250.00USDT equivalent")
        self.assertTrue(cold["has_pie"])
        self.assertEqual([item.split()[0] for item in cold["legend"]], ["ETH", "USDC"])
        self.assertEqual(
            cold["note"], "Read from the chain · as of 2h ago · Prices: market quotes"
        )
        self.assertEqual(cards["Arbitrum wallet"]["note"], "No non-zero balances reported · as of 25 min ago")
        self.assertEqual(cards["SOL wallet"]["note"], "Balances unavailable right now")
        self.assertEqual(cards["KuCoin"]["note"], "No non-zero balances reported")
        self.assertEqual(shell.total_value, "$1,600.00")


class WalletRefreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.labels = root / "labels.yml"
        self.script = root / "walletbal.py"
        self.balances = root / "wallet-balances.json"
        self.labels.write_text("x", encoding="utf-8")
        self.script.write_text("", encoding="utf-8")
        self.balances.write_text("{}", encoding="utf-8")
        for patch in (
            mock.patch.object(server, "ACCOUNT_LABELS_PATH", self.labels),
            mock.patch.object(server, "WALLET_BALANCES_PATH", self.balances),
            mock.patch.dict(server.WALLET_REFRESH_STATE, {"last": 0.0}),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def fake_proc(self, returncode=0, err="", timeout=False):
        proc = mock.Mock()
        proc.pid = 4242
        proc.returncode = returncode
        if timeout:
            proc.communicate.side_effect = [
                subprocess.TimeoutExpired(["runuser"], server.WALLET_REFRESH_TIMEOUT),
                ("", err),
            ]
        else:
            proc.communicate.return_value = ("", err)
        return proc

    def test_the_wallet_read_runs_once_per_balance_ttl_as_the_file_owner(self):
        proc = self.fake_proc()
        with mock.patch.object(server.subprocess, "Popen", return_value=proc) as popen:
            server.refresh_wallet_balances()
            server.refresh_wallet_balances()
        commands = [call.args[0] for call in popen.call_args_list]
        self.assertEqual(len(commands), 2)
        wallet_argv = commands[0]
        self.assertEqual(wallet_argv[:5], ["runuser", "-u", "hummingbot", "--", "/usr/bin/python3"])
        self.assertEqual(wallet_argv[wallet_argv.index("--labels") + 1], str(self.labels))
        self.assertEqual(wallet_argv[wallet_argv.index("--out") + 1], str(self.balances))
        self.assertEqual(
            commands[1],
            ["runuser", "-u", "hummingbot", "--", "setfacl", "-m", "m::rw", str(self.balances)],
        )
        for call in popen.call_args_list:
            self.assertTrue(call.kwargs["start_new_session"])

    def test_a_timed_out_wallet_read_kills_its_process_group_and_logs(self):
        proc = self.fake_proc(timeout=True)
        with mock.patch.object(server.subprocess, "Popen", return_value=proc) as popen, \
                mock.patch.object(server.os, "killpg", create=True) as killpg, \
                self.assertLogs("bot-page", "WARNING") as logged:
            server.refresh_wallet_balances()
        self.assertEqual(killpg.call_args.args[0], proc.pid)
        self.assertIn("wallet balances refresh failed: TimeoutExpired", "\n".join(logged.output))
        self.assertEqual(popen.call_count, 1)

    def test_a_failed_wallet_read_logs_its_exit_and_never_raises(self):
        proc = self.fake_proc(returncode=2, err="rpc timeout\n")
        with mock.patch.object(server.subprocess, "Popen", return_value=proc) as popen, \
                self.assertLogs("bot-page", "WARNING") as logged:
            server.refresh_wallet_balances()
        text = "\n".join(logged.output)
        self.assertIn("wallet balances refresh failed: rc=2", text)
        self.assertIn("rpc timeout", text)
        self.assertEqual(popen.call_count, 1)

    def test_a_failed_acl_restore_logs_and_never_raises(self):
        procs = [self.fake_proc(), self.fake_proc(returncode=1, err="setfacl failed")]
        with mock.patch.object(server.subprocess, "Popen", side_effect=procs) as popen, \
                self.assertLogs("bot-page", "WARNING") as logged:
            server.refresh_wallet_balances()
        self.assertEqual(popen.call_count, 2)
        self.assertIn("wallet balances ACL restore failed: rc=1", "\n".join(logged.output))

    def test_nothing_runs_when_the_script_is_missing(self):
        self.script.unlink()
        with mock.patch.object(server.subprocess, "Popen") as popen:
            server.refresh_wallet_balances()
        popen.assert_not_called()

    def test_an_accounts_build_does_not_wait_for_the_wallet_refresh(self):
        started = threading.Event()
        release = threading.Event()

        def slow_refresh():
            started.set()
            release.wait(5)

        with mock.patch.object(server, "refresh_wallet_balances", slow_refresh), \
                mock.patch.object(server, "api_get", lambda path: (200, [])), \
                mock.patch.object(server, "collect_fill_prices", lambda names: {}), \
                mock.patch.object(server, "collect_market_prices", lambda needed: {}), \
                mock.patch.object(server, "load_account_labels", lambda: []):
            began = time.monotonic()
            accounts, note = server.build_accounts()
            elapsed = time.monotonic() - began
            self.assertLess(elapsed, 2)
            self.assertTrue(started.wait(2))
            self.assertFalse(release.is_set())
            release.set()
        self.assertEqual((accounts, note), ([], ""))
        for thread in threading.enumerate():
            if thread.name == "wallet-refresh":
                thread.join(timeout=2)


class AccountsRunningDotTest(unittest.TestCase):
    """HUD-74: green running dot and container name on live Bot account cards."""

    def setUp(self):
        server.BALANCE_CACHE.clear()
        server.BALANCE_LOCKS.clear()
        server.BRIDGE_FAIL_UNTIL.clear()
        server.reset_page_cache()
        self.addCleanup(server.BALANCE_CACHE.clear)
        self.addCleanup(server.BALANCE_LOCKS.clear)
        self.addCleanup(server.BRIDGE_FAIL_UNTIL.clear)
        self.addCleanup(server.reset_page_cache)

    def test_connectors_running_in_keeps_only_live_strategy_venues(self):
        # HUD-74: Bitget/Bybit on hb2 while Spot XEMM runs; stopped hummingbot and
        # standby hb3 mark nothing, even when keys exist on those containers.
        notes = {"hb2": "", "hummingbot": "bot program not started", "hb3": ""}
        legs = {
            "hb2": [("bitget", "LUNC-USDT"), ("bybit", "LUNC-USDT")],
            "hummingbot": [("binance", "RUNE-USDT"), ("gate_io", "RUNE-USDT")],
            "hb3": [],
        }

        with mock.patch.object(server, "strategy_note", lambda name: notes.get(name, "")), mock.patch.object(
            server, "instance_root", lambda name: Path(f"/tmp/{name}")
        ), mock.patch.object(
            server, "active_script", lambda root: ("script.yml", legs.get(root.name, []))
        ):
            running = server.connectors_running_in(["hb2", "hummingbot", "hb3"])

        self.assertEqual(running, {"bitget": ["hb2"], "bybit": ["hb2"]})

    def test_bot_cards_show_green_dot_and_container_at_top_right(self):
        # HUD-74: Accounts Bot cards for a live strategy venue show a green ok pill with
        # the container name at the top right of the title row; stopped venues and Vault
        # cards stay plain.
        rows = [
            {
                "venue": "Bitget",
                "account": "bitget",
                "assets": [("USDT", "64.99")],
                "unavailable": False,
                "bots": ["hb2"],
                "running_in": ["hb2"],
                "label": {
                    "purpose": "bot",
                    "connector": "bitget",
                    "account_type": "sub",
                    "fund_type": "test",
                    "email": "hbuser1@hummingbot.org",
                },
            },
            {
                "venue": "Bybit",
                "account": "bybit",
                "assets": [("USDT", "71.53")],
                "unavailable": False,
                "bots": ["hb2"],
                "running_in": ["hb2"],
            },
            {
                "venue": "Binance",
                "account": "binance",
                "assets": [("USDT", "29.74")],
                "unavailable": False,
                "bots": ["hummingbot"],
                "running_in": [],
            },
            {
                "venue": "KuCoin",
                "account": "kucoin_vault",
                "assets": [("USDT", "100")],
                "unavailable": False,
                "bots": [],
                "running_in": ["hb2"],
                "label": {"purpose": "vault", "connector": "kucoin_vault", "name": "kucoin-test02"},
                "label_only": True,
            },
        ]
        html = server.accounts_page(rows, "").decode()
        shell = parse_shell(html)
        by_account = {card["account"]: card for card in shell.accounts}

        self.assertEqual(by_account["bitget"]["running"], ["hb2"])
        self.assertEqual(by_account["bybit"]["running"], ["hb2"])
        self.assertEqual(by_account["binance"]["running"], [])
        self.assertEqual(by_account["kucoin_vault"]["running"], [])
        self.assertIn('class="acct-head"', html)
        self.assertRegex(
            html,
            r'data-account="bitget"[\s\S]*?class="acct-head"[\s\S]*?<h2>Bitget</h2>'
            r'[\s\S]*?aria-label="Running in container"[\s\S]*?class="pill ok">hb2</span>',
        )
        for account in ("binance", "kucoin_vault"):
            match = re.search(
                rf'<article class="acct-card" data-account="{account}">.*?</article>',
                html,
                re.S,
            )
            self.assertIsNotNone(match, account)
            self.assertNotIn("pill ok", match.group(0), account)

    def test_build_accounts_attaches_running_in_from_live_legs(self):
        # HUD-74: build_accounts copies live strategy connectors onto each row.
        bridge = FakeBridge(
            totals={
                "hb2": {"bitget": {"USDT": "10"}, "bybit": {"USDT": "11"}},
                "hummingbot": {"binance": {"USDT": "12"}},
            }
        )

        def fake_api(path):
            return {
                "/docker/active-containers": (
                    200,
                    [
                        {"name": "hb2", "status": "running"},
                        {"name": "hummingbot", "status": "running"},
                    ],
                ),
            }.get(path, (404, None))

        notes = {"hb2": "", "hummingbot": "bot program not started"}
        legs = {
            "hb2": [("bitget", "LUNC-USDT"), ("bybit", "LUNC-USDT")],
            "hummingbot": [("binance", "RUNE-USDT")],
        }
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        password = Path(folder.name) / "password"
        password.write_text("hunter2\n", encoding="utf-8")

        with mock.patch.object(server, "BRIDGE_PASSWORD", password), mock.patch.object(
            server, "api_get", fake_api
        ), mock.patch.object(server.subprocess, "run", bridge), mock.patch.object(
            server, "strategy_note", lambda name: notes.get(name, "")
        ), mock.patch.object(
            server, "instance_root", lambda name: Path(f"/tmp/{name}")
        ), mock.patch.object(
            server, "active_script", lambda root: ("script.yml", legs.get(root.name, []))
        ), mock.patch.object(
            server, "collect_fill_prices", lambda names: {}
        ), mock.patch.object(
            server, "collect_market_prices", lambda needed: {}
        ), mock.patch.object(
            server, "load_account_labels", lambda: []
        ):
            accounts, _note = server.build_accounts()

        by_account = {row["account"]: row for row in accounts}
        self.assertEqual(by_account["bitget"]["running_in"], ["hb2"])
        self.assertEqual(by_account["bybit"]["running_in"], ["hb2"])
        self.assertEqual(by_account["binance"]["running_in"], [])


def summary_trading(pnl, run=1):
    return {
        "state": "summary",
        "run": run,
        "start": 1797135601000,
        "end": 1797136963000,
        "duration": "13 min",
        "pnl": pnl,
        "volume": Decimal("10"),
        "fills": 1,
        "result": "ok",
        "quote_note": "",
        "previous": [],
    }


DASHBOARD_ROWS = [
    make_row(
        "hb1", phase="Live Run Test", style="Perps XEMM", script="perp.py",
        trading=summary_trading(Decimal("0.0000"), run=4),
    ),
    make_row(
        "hb2", phase="Live Run Test", style="Spot XEMM", script="spot2.py",
        trading=summary_trading(Decimal("0.0100")),
    ),
    make_row(
        "hb3", phase="Live Run Test", style="Spot XEMM", script="fund_once.py",
        trading=summary_trading(Decimal("-0.0152")),
    ),
    make_row(
        "hummingbot", phase="Live Run Test", style="Spot XEMM", script="spot.py",
        trading=summary_trading(Decimal("0.4898"), run=2),
    ),
    make_row("hb4", style="Unlabeled", note="bot program not started"),
]


def dashboard_accounts():
    return [
        {
            "venue": "Binance", "account": "binance",
            "assets": [("USDT", "847.60")], "unavailable": False,
            "bots": ["hummingbot"],
        },
        {
            "venue": "GRVT", "account": "grvt_perpetual",
            "assets": [("USDT", "711.04")], "unavailable": False,
            "bots": ["hb1"],
        },
        {
            "venue": "KuCoin", "account": "kucoin",
            "assets": [("USDT", "4763.53")], "unavailable": False,
            "bots": [],
            "label": {"purpose": "vault", "connector": "kucoin", "name": "kucoin vault"},
        },
    ]


class DashboardParser(HTMLParser):
    """Reads the Dashboard: balance cards, the Bots and Dry runs tables, strip and stat cards."""

    def __init__(self):
        super().__init__()
        self.title = ""
        self.cards = 0
        self.standby = False
        self.dash_tiles = []
        self.stats = {}
        self.tables = []
        self.strip = None
        self.stack = []
        self.text_target = None
        self._in_title = False
        self._stat_label = ""
        self._buf = ""
        self._dash = None
        self._strip = None
        self._table = None
        self._row = None
        self._link = None
        self._in_thead = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        self.stack.append((tag, classes, attributes))
        if tag == "title":
            self._in_title = True
        if tag == "article" and "card" in classes:
            self.cards += 1
        if tag == "section" and attributes.get("aria-label") == "Bots on Standby":
            self.standby = True
        if tag in ("section", "a") and "dash-tile" in classes:
            self._dash = {
                "aria": attributes.get("aria-label") or "",
                "href": attributes.get("href") or "",
                "label": "", "value": "", "splits": [],
            }
            self.dash_tiles.append(self._dash)
        if self._dash is not None and tag == "p":
            if "tb-label" in classes:
                self.text_target = ("dash-label",)
            elif "tb-value" in classes:
                self.text_target = ("dash-value",)
            elif "tb-split" in classes:
                self._dash["splits"].append("")
                self.text_target = ("dash-split",)
        if tag == "dt" and any(t == "dl" and "stats" in c for t, c, _ in self.stack):
            self._buf = ""
            self.text_target = ("stat-dt",)
        elif tag == "dd" and any(t == "dl" and "stats" in c for t, c, _ in self.stack):
            self._buf = ""
            self.text_target = ("stat-dd",)
        if tag == "table" and "bots-table" in classes:
            self._table = {"cls": classes, "head": [], "rows": []}
            self.tables.append(self._table)
        if self._table is not None:
            if tag == "thead":
                self._in_thead = True
            elif tag == "tbody":
                self._in_thead = False
            elif tag == "th" and self._in_thead:
                self._table["head"].append("")
                self.text_target = ("table-head",)
            elif tag == "tr" and not self._in_thead:
                self._row = {"name": "", "href": "", "pill": "", "meta": [], "links": [], "note": "", "cells": []}
                self._table["rows"].append(self._row)
            elif tag == "td" and self._row is not None:
                self._row["cells"].append({"label": attributes.get("data-label") or "", "text": ""})
                self.text_target = ("table-cell",)
            elif tag == "a" and self._row is not None:
                if "bt-name" in classes:
                    self._row["href"] = attributes.get("href") or ""
                    self.text_target = ("row-name",)
                elif "bt-link" in classes:
                    self._link = {"text": "", "href": attributes.get("href") or ""}
                    self._row["links"].append(self._link)
                    self.text_target = ("row-link",)
            elif tag == "span" and self._row is not None:
                if "pill" in classes:
                    self.text_target = ("row-pill",)
                elif "bt-meta" in classes:
                    self._row["meta"].append("")
                    self.text_target = ("row-meta",)
                elif "pnl-note" in classes:
                    self.text_target = ("row-note",)
        if tag == "a" and "unlabeled-strip" in classes:
            self._strip = {"href": attributes.get("href") or "", "text": ""}
            self.strip = self._strip
            self.text_target = ("strip",)

    def handle_endtag(self, tag):
        while self.stack:
            open_tag = self.stack.pop()[0]
            if open_tag == tag:
                break
        if tag == "title":
            self._in_title = False
        if self.text_target and self.text_target[0].startswith("dash-"):
            self.text_target = None
        if tag == "dt" and self.text_target == ("stat-dt",):
            self._stat_label = " ".join(self._buf.split())
            self.text_target = None
        if tag == "dd" and self.text_target == ("stat-dd",):
            self.stats[self._stat_label] = " ".join(self._buf.split())
            self.text_target = None
        if tag == "span" and self._row is not None and self.text_target == ("table-cell",):
            self._row["cells"][-1]["text"] += " "
        if tag in ("th", "td") and self.text_target and self.text_target[0].startswith("table-"):
            self.text_target = None
        if tag == "span" and self.text_target and self.text_target[0].startswith("row-"):
            self.text_target = None
        if tag == "a" and self.text_target and self.text_target[0].startswith("row-"):
            self.text_target = None
            self._link = None
        if tag == "tr" and self._row is not None:
            self._row = None
        if tag == "table" and self._table is not None:
            self._table = None
            self._in_thead = False
        if tag == "a" and self._strip is not None:
            self._strip = None
            self.text_target = None
        if tag in ("section", "a") and self._dash is not None:
            if not any(t in ("section", "a") and "dash-tile" in c for t, c, _ in self.stack):
                self._dash = None

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if not self.text_target:
            return
        kind = self.text_target[0]
        if kind in {"stat-dt", "stat-dd"}:
            self._buf += data
            return
        if kind == "dash-label":
            self._dash["label"] += data
        elif kind == "dash-value":
            self._dash["value"] += data
        elif kind == "dash-split":
            self._dash["splits"][-1] += data
        elif kind == "table-head":
            self._table["head"][-1] += data
        elif kind == "table-cell":
            self._row["cells"][-1]["text"] += data
        elif kind == "row-name":
            self._row["name"] += data
        elif kind == "row-link":
            self._link["text"] += data
        elif kind == "row-pill":
            self._row["pill"] += data
        elif kind == "row-meta":
            self._row["meta"][-1] += data
        elif kind == "row-note":
            self._row["note"] += data
        elif kind == "strip":
            self._strip["text"] += data


def parse_dashboard(html_bytes):
    parser = DashboardParser()
    parser.feed(html_bytes.decode() if isinstance(html_bytes, bytes) else html_bytes)
    return parser


def clean(text):
    return " ".join((text or "").split())


def dry_rows(markup):
    """The Dashboard Dry runs card's table rows, keyed by each strategy link's href."""
    dash = parse_dashboard(markup)
    (table,) = [item for item in dash.tables if "dry-table" in item["cls"] and "lab-table" not in item["cls"]]
    return {row["href"]: row for row in table["rows"]}


def lab_rows(markup):
    """The Dashboard Dry runs card's Strategy Lab pilots table rows, keyed by each pilot link's href."""
    dash = parse_dashboard(markup)
    (table,) = [item for item in dash.tables if "lab-table" in item["cls"]]
    return {row["href"]: row for row in table["rows"]}


TRACKER_NOW = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)


def tracker_file(**changes):
    """Made-up tracker output: one coin held, one withdrawn, one sold."""
    def lot(venue, qty, bid, value, cost, gain, withdrawn):
        return {"venue": venue, "qty": qty, "bid": bid, "value_usd": value, "cost": cost,
                "open_usd": gain, "since": TRACKER_NOW.timestamp() - 5 * 3600, "withdrawn": withdrawn}
    data = {
        "updated_utc": "2026-01-02T11:50:00Z",
        "sums": {"trading": 5.0, "leftover": -3.0, "total": 2.0, "held_usd": 38.0, "held_live_usd": 18.0},
        "rows": [
            {"coin": "AAA", "total": 0.0, "trading": 2.0, "leftover": -2.0, "held_usd": 18.0,
             "holdings": [lot("okx", 100000.0, 0.00018, 18.0, 0.0002, -2.0, False)]},
            {"coin": "BBB", "total": 0.0, "trading": 2.0, "leftover": -2.0, "held_usd": 20.0,
             "holdings": [lot("kucoin", 10.0, 2.0, 20.0, 2.2, -2.0, True)]},
            {"coin": "CCC", "total": 2.0, "trading": 1.0, "leftover": 1.0, "held_usd": 0.0, "holdings": []},
            {"coin": "DDD", "total": 0.0, "trading": 0.0, "leftover": 0.0, "held_usd": 0.0, "holdings": []},
        ],
    }
    data.update(changes)
    return data


HISTORY_TEXT = (
    "utc,trading,leftover,total,held_usd,held_live_usd\n"
    "2026-01-02T10:00:00Z,4.0,-1.0,3.0,30.0,10.0\n"
    "2026-01-02T11:50:00Z,5.0,-3.0,2.0,38.0,18.0\n"
)


class LeftoversTest(unittest.TestCase):
    """Spot XEMM's profit and leftovers page, and its four tiles on the Spot XEMM page."""

    def inventory(self, history=HISTORY_TEXT, **changes):
        parsed = server.parse_inventory(tracker_file(**changes))
        self.assertIsNotNone(parsed)
        parsed["history"] = server.parse_inventory_history(history)
        return parsed

    def body(self, inventory):
        return server.leftovers_body(inventory, TRACKER_NOW)

    def files(self, data, history=HISTORY_TEXT):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        paths = {"INVENTORY_PNL_PATH": data, "INVENTORY_HISTORY_PATH": history}
        for name, text in paths.items():
            path = Path(folder.name) / name
            if text is not None:
                path.write_text(text, encoding="utf-8")
            patcher = mock.patch.object(server, name, path)
            patcher.start()
            self.addCleanup(patcher.stop)

    def spot_row(self, markup):
        """The Dashboard Bots table's Spot XEMM row."""
        dash = parse_dashboard(markup)
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        return next(row for row in bots["rows"] if row["href"] == "/spot-xemm")

    def test_dashboard_spot_row_shows_the_tracker_total_not_the_latest_runs(self):
        self.files(json.dumps(tracker_file()))
        server.reset_page_cache()
        self.addCleanup(server.reset_page_cache)
        server.PAGE_STATE["dashboard"].update(
            rows=[make_row("hb2", style="Spot XEMM", script="a.py", trading=summary_trading(Decimal("0.1210")))],
            built_at=time.monotonic(),
        )
        with mock.patch.object(server, "schedule_page_refresh"):
            row = self.spot_row(server.serve_dashboard())
        self.assertEqual(clean(row["cells"][3]["text"]), "+$2.00")
        self.assertIn("All runs: trading +$5.00 \u00b7 leftover \u2212$3.00", clean(row["note"]))
        self.assertIn("Old numbers", clean(row["note"]))
        self.assertIn("+$2.00</p>", server.leftover_summary(server.load_inventory()))

    def test_dashboard_spot_total_has_no_old_note_while_the_tracker_is_current(self):
        markup = server.page([], [], inventory=self.inventory(), now=TRACKER_NOW)
        dash = parse_dashboard(markup)
        cards = {tile["aria"]: tile for tile in dash.dash_tiles}
        # With no bots at all, the tracker's Real total stands in the Current P&L card.
        self.assertEqual(clean(cards["Current P&L"]["value"]), "+$2.00")
        self.assertNotIn("Old numbers", visible_text(markup))
        self.assertIn("No bot type has a connected bot right now.", visible_text(markup))

    def test_dashboard_spot_row_without_a_tracker_shows_a_dash_not_the_latest_runs(self):
        rows = [make_row("hb2", style="Spot XEMM", script="a.py", trading=summary_trading(Decimal("0.1210")))]
        row = self.spot_row(server.page(rows, []))
        self.assertEqual(clean(row["cells"][3]["text"]), "\u2014")
        self.assertEqual(clean(row["note"]), "Leftover tracker numbers not available")

    def test_tiles_show_profit_leftovers_total_and_the_limit(self):
        tiles = server.leftover_tiles(self.inventory())
        self.assertIn('<p class="tb-value pos">+$5.00</p>', tiles)
        self.assertIn('<p class="tb-value neg">\u2212$3.00</p>', tiles)
        self.assertIn('<p class="tb-value pos">+$2.00</p>', tiles)
        self.assertIn('<p class="tb-value">$18.00</p>', tiles)
        self.assertIn("Of the $60.00 limit", tiles)
        self.assertIn('<div class="meter"><i style="width:30%">', tiles)

    def test_holdings_over_the_limit_say_so_and_fill_the_bar(self):
        sums = dict(tracker_file()["sums"], held_live_usd=75.0)
        tiles = server.leftover_tiles(self.inventory(sums=sums))
        self.assertIn("Over the $60.00 limit", tiles)
        self.assertIn('<div class="meter over"><i style="width:100%">', tiles)

    def test_table_shows_bought_at_price_now_and_gain_in_dollars_and_percent(self):
        body = self.body(self.inventory())
        self.assertIn(
            '<tr><th scope="row">AAA<small>OKX</small></th><td>100,000</td><td>$0.0002000</td>'
            '<td>$0.0001800</td><td>$20.00</td><td>$18.00</td><td class="neg">\u2212$2.00</td>'
            '<td class="neg">\u221210.0%</td><td>5 h</td></tr>',
            body,
        )
        self.assertIn("BBB<small>KuCoin</small>", body)
        self.assertIn("<h2>Sold coins</h2>", body)
        self.assertIn("Sold coins are valued at today's price", body)

    def test_coins_on_an_unused_exchange_read_sold_and_stop_moving(self):
        rows = tracker_file()["rows"]
        rows[0]["holdings"][0]["frozen_at"] = None
        rows[1]["holdings"][0]["frozen_at"] = TRACKER_NOW.timestamp() - 2 * 3600
        inventory = self.inventory(rows=rows)
        for later in (TRACKER_NOW, TRACKER_NOW + timedelta(days=30)):
            body = server.leftovers_body(inventory, later)
            self.assertIn("<td>3 h</td></tr>", body)
            self.assertIn('<tr class="lo-sum"><th scope="row">All sold</th>', body)
            self.assertIn("their real sale prices are not on file", body)
            self.assertNotRegex(body, "(?i)withdrawn|frozen")
            self.assertNotIn("today's price", body)
        self.assertIn("<td>30 d</td></tr>", body)

    def test_a_damaged_freeze_time_rejects_the_file(self):
        rows = tracker_file()["rows"]
        rows[1]["holdings"][0]["frozen_at"] = "yesterday"
        self.assertIsNone(server.parse_inventory(tracker_file(rows=rows)))

    def test_money_steps_add_up_to_the_real_total(self):
        steps = server.money_steps(self.inventory())
        shown = re.findall(r'<div class="lo-bar"><span>([^<]+)</span>.*?<span class="lo-val [a-z]*">([^<]+)</span>', steps)
        self.assertEqual(shown, [
            ("Trading profit", "+$5.00"), ("Sold", "\u2212$1.00"), ("Still held", "\u2212$2.00"),
            ("Real total", "+$2.00"),
        ])

    def test_leftover_card_splits_sold_from_still_held(self):
        tiles = server.leftover_tiles(self.inventory())
        self.assertIn("Sold \u2212$1.00 \u00b7 Still held \u2212$2.00", tiles)

    def test_held_coins_are_a_plain_table_and_sold_coins_sit_apart(self):
        """The owner's ask: the held card shows its numbers table directly, with no bars or accordion."""
        rows = tracker_file()["rows"]
        rows[2]["holdings"] = [dict(rows[0]["holdings"][0], venue="gate_io", value_usd=24.0, open_usd=4.0)]
        body = self.body(self.inventory(rows=rows))
        held = body[body.index("<h2>Coins still held</h2>"):body.index("<h2>Sold coins</h2>")]
        self.assertIn("What selling each one now would make or lose, after the sale fee. Best first.", held)
        self.assertNotIn('class="lo-bar"', held)
        self.assertNotIn("<details", held)
        self.assertNotIn("All numbers in a table", held)
        self.assertEqual(held.count('<table class="lo-table">'), 1)
        self.assertIn(
            '<th scope="col">Coin</th><th scope="col">Amount</th><th scope="col">Bought at</th>'
            '<th scope="col">Price now</th><th scope="col">Paid</th><th scope="col">Worth now</th>'
            '<th scope="col">P&amp;L $</th><th scope="col">P&amp;L %</th><th scope="col">Held for</th>',
            held,
        )
        labels = re.findall(r'<tr><th scope="row">([^<]+)<small>', held)
        self.assertEqual(labels, ["CCC", "AAA"])
        self.assertIn('<tr class="lo-sum"><th scope="row">All held</th>', held)
        self.assertNotIn("BBB", held)

    def test_sold_coins_add_up_to_the_sold_figure_on_the_card(self):
        body = self.body(self.inventory())
        sold = body[body.index("<h2>Sold coins</h2>"):body.index("<h2>Where the money went</h2>")]
        self.assertNotIn("AAA", sold)
        self.assertIn('Other sales<small>on our exchanges</small></th>' + "<td></td>" * 5 + '<td class="pos">+$1.00</td>', sold)
        self.assertIn('All sold</th>' + "<td></td>" * 5 + '<td class="neg">\u2212$1.00</td>', sold)

    def test_unknown_buy_price_reads_not_known_and_is_never_split(self):
        rows = tracker_file()["rows"]
        rows[0]["holdings"][0].update(cost=None, open_usd=None, since=None)
        inventory = self.inventory(rows=rows)
        self.assertIn("<td>not known</td>", self.body(inventory))
        self.assertIn("Coins already sold and coins still held", server.leftover_tiles(inventory))
        steps = server.money_steps(inventory)
        self.assertIn("Leftover coins", steps)
        self.assertNotIn("Still held", steps)

    def test_coins_with_almost_no_result_are_counted_not_drawn(self):
        body = self.body(self.inventory())
        self.assertIn("1 with under 5 cents either way left out.", body)
        self.assertNotIn("<span>DDD</span>", body)

    def test_names_from_the_file_are_escaped(self):
        rows = tracker_file()["rows"]
        rows[0]["coin"] = "<script>x"
        rows[0]["holdings"][0]["venue"] = "<b>venue"
        body = self.body(self.inventory(rows=rows))
        self.assertNotIn("<script>", body)
        self.assertNotIn("<b>", body.lower())

    def test_old_numbers_carry_a_warning(self):
        self.assertIn("Leftover tracker updated 10 min ago", self.body(self.inventory()))
        old = self.body(self.inventory(updated_utc="2026-01-02T09:00:00Z"))
        self.assertIn("Old numbers: the leftover tracker last ran 3h ago", old)

    def test_one_bad_number_rejects_the_whole_file(self):
        for bad in (float("nan"), float("inf"), "5", None, True):
            with self.subTest(bad=bad):
                rows = tracker_file()["rows"]
                rows[2]["total"] = bad
                self.assertIsNone(server.parse_inventory(tracker_file(rows=rows)))
        for broken in (None, [], {}, tracker_file(updated_utc="soon"), tracker_file(rows=None)):
            self.assertIsNone(server.parse_inventory(broken))

    def test_missing_or_broken_file_shows_no_numbers(self):
        for text in (None, "", "{", "[]", "[" * 100_000):
            with self.subTest(text=(text or "")[:5]):
                self.files(text)
                self.assertIsNone(server.load_inventory())
        self.assertIn("so no numbers are shown", self.body(None))
        self.assertIn("not available right now", server.leftover_summary(None))

    def test_missing_history_keeps_the_rest_of_the_page(self):
        self.files(json.dumps(tracker_file()), history=None)
        body = self.body(server.load_inventory())
        self.assertIn("Not enough history yet", body)
        self.assertIn("+$5.00", body)

    def test_history_skips_damaged_and_unfinished_lines(self):
        text = HISTORY_TEXT + "nonsense\n2026-01-02T12:00:00Z,nan,1,1,1,1\n2026-01-02T12:05:00Z,6.0,-3.0,3.0,38.0,1"
        self.assertEqual(len(server.parse_inventory_history(text)), 2)

    def test_long_history_is_read_from_its_end_and_keeps_the_newest_point(self):
        start = datetime(2025, 1, 1, tzinfo=timezone.utc)
        lines = [
            f"{start + timedelta(minutes=15 * n):%Y-%m-%dT%H:%M:%SZ},{n},-1.0,{n - 1},38.0,18.0\n" for n in range(9000)
        ]
        self.files(json.dumps(tracker_file()), history="".join(lines))
        history = server.load_inventory()["history"]
        self.assertLessEqual(len(history), server.INVENTORY_HISTORY_POINTS)
        self.assertEqual(history[-1][1], 8999)
        self.assertGreater(history[0][1], 0)

    def test_chart_draws_three_lines_inside_its_frame(self):
        chart = server.history_chart(self.inventory()["history"])
        lines = re.findall(r'<polyline class="s-(\w+)" points="([^"]+)"', chart)
        self.assertEqual([name for name, _points in lines], ["trading", "leftover", "total"])
        for _name, points in lines:
            for value in re.split("[ ,]", points):
                self.assertTrue(0 <= float(value) <= 1000)

    def test_route_serves_the_page_under_the_spot_xemm_tab(self):
        self.files(json.dumps(tracker_file()))
        sent = []
        direct_handler("/spot-xemm/leftovers", sent.append).do_GET()
        page = sent[0].decode()
        self.assertIn("<title>Leftovers · Hummingbot</title>", page)
        self.assertIn("<h1>Leftovers</h1>", page)
        self.assertIn('<a href="/spot-xemm" aria-label="Spot XEMM" aria-current="page">', page)

    def test_spot_xemm_warns_above_the_chips_only_when_tracker_numbers_are_old_or_missing(self):
        """The owner's ask: drop the Profit and leftovers heading and the tracker's age line from
        Spot XEMM, but keep the warning when its numbers are old or failed to load."""
        inventory = server.parse_inventory(tracker_file())
        fresh = server.leftover_summary(inventory, TRACKER_NOW)
        self.assertTrue(fresh.startswith('<nav class="page-chips"'))
        self.assertNotIn("Leftover tracker", fresh)
        old = server.leftover_summary(inventory, TRACKER_NOW + timedelta(hours=3))
        self.assertTrue(
            old.startswith(
                '<p class="problem">Old numbers: the leftover tracker last ran 3h ago. Prices may have moved since.</p>'
                '<nav class="page-chips"'
            )
        )
        self.assertEqual(
            server.leftover_summary(None),
            '<p class="problem">Leftover coin numbers are not available right now.</p>' + chip_row(fresh),
        )

    def test_tiles_and_link_appear_on_spot_xemm_only(self):
        self.files(json.dumps(tracker_file()))
        state = {"dashboard": {"rows": [make_row("hb1", style="Spot XEMM", script="run.yml")], "problem": "", "built_at": None}}
        with mock.patch.object(server, "PAGE_STATE", state), mock.patch.object(server, "schedule_page_refresh"):
            spot = server.serve_type("spot-xemm").decode()
            perps = server.serve_type("perps-xemm").decode()
        self.assertIn('href="/spot-xemm/leftovers"', spot)
        self.assertLess(spot.index("Real total"), spot.index('<div class="grid">'))
        self.assertNotIn("leftovers", perps)
        self.assertNotIn("Real total", perps)


class SpotXemmRunsTest(unittest.TestCase):
    """HUD-104: the Runs link on Spot XEMM and the /spot-xemm/runs table."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.runs = Path(folder.name) / "runs"
        self.runs.mkdir()
        patcher = mock.patch.object(server, "RUNS_ROOT", self.runs)
        patcher.start()
        self.addCleanup(patcher.stop)
        server.RUN_SUMMARY_CACHE.clear()

    def write_summary(self, folder, body):
        path = self.runs / folder / "06-review" / "run-summary.json"
        path.parent.mkdir(parents=True)
        path.write_text(body if isinstance(body, str) else json.dumps(body, indent=2), encoding="utf-8")

    def spot_summary(self, folder, number, **changes):
        body = {
            "schema": 1, "run_number": number, "run_folder": folder, "container": "hb3",
            "settings": "conf_v2_with_controllers_spot_xemm", "style": "Spot XEMM",
            "pair": "NES-USDT", "venues": ["okx", "gate_io"],
            "start_utc": "2026-12-24T05:47:59Z", "end_utc": "2026-12-24T06:20:46Z",
            "duration": "33 min", "net_pnl_usd": 0.155, "volume_usd": 24.71,
            "fills": 2, "funding_usd": None, "result": "Pass",
            "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-24T06:25:00Z",
        }
        body.update(changes)
        return body

    def test_table_has_the_six_columns_and_newest_spot_xemm_runs_only(self):
        for folder, body in SPOT_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        for folder, body in HB1_RUN_SUMMARIES.items():
            self.write_summary(folder, body)
        self.write_summary("spot-xemm-okx-gate_io-nes-21", self.spot_summary("spot-xemm-okx-gate_io-nes-21", 21))
        self.write_summary(
            "spot-xemm-hl-binance-sol-6",
            self.spot_summary(
                "spot-xemm-hl-binance-sol-6", 6, pair="RUNE-USDT / RUNE-USDT",
                venues=["Binance spot", "Bybit spot"], start_utc="2026-12-18T07:15:06Z",
                net_pnl_usd=0.46, volume_usd=60.33,
            ),
        )
        self.write_summary(
            "spot-xemm-hl-binance-sol",
            self.spot_summary(
                "spot-xemm-hl-binance-sol", 5, pair="USOL-USDC / SOL-USDT",
                venues=["Hyperliquid spot", "Binance spot"], start_utc="2026-12-16T09:18:57Z",
                net_pnl_usd=None, volume_usd=137.18,
            ),
        )
        self.write_summary(
            "other-strategy",
            {**self.spot_summary("other-strategy", 30), "settings": "conf_other_strategy"},
        )

        page = server.runs_body(server.load_spot_xemm_runs())
        table = parse_runs_table(page)

        self.assertEqual(table.columns, ["Run", "Date", "Net P&L", "Pair", "Venues", "Volume"])
        self.assertEqual(
            table.rows,
            [
                ["Run 21", "Dec 24", "+$0.1550", "NES-USDT", "OKX, Gate", "$24.71"],
                ["Run 6", "Dec 18", "+$0.4600", "RUNE-USDT", "Binance, Bybit", "$60.33"],
                ["Run 5", "Dec 16", "not read", "USOL-USDC / SOL-USDT", "Hyperliquid, Binance", "$137.18"],
                ["Run 4", "Dec 13", "$0.0000", "SOL", "Hyperliquid, Binance", "$0.0000"],
                ["Run 3", "Dec 13", "$0.0000", "SOL", "Hyperliquid, Binance", "$0.0000"],
                ["Run 2", "Dec 13", "\u2212$0.0500", "SOL", "Hyperliquid, Binance", "$71.75"],
                ["Run 1", "Dec 12", "\u2212$0.0200", "SOL", "Hyperliquid, Binance", "$35.88"],
            ],
        )
        self.assertIn("7 runs", page)
        self.assertIn('<td class="num pos">+$0.1550</td>', page)
        self.assertIn('<td class="num neg">\u2212$0.0200</td>', page)
        self.assertIn('<td class="num unread">not read</td>', page)

    def test_a_missing_volume_and_missing_time_read_not_read(self):
        self.write_summary(
            "missing",
            self.spot_summary(
                "missing", 1, net_pnl_usd=None, volume_usd=None, start_utc=None, end_utc=None
            ),
        )

        table = parse_runs_table(server.runs_body(server.load_spot_xemm_runs()))

        self.assertEqual(
            table.rows, [["Run 1", "not read", "not read", "NES-USDT", "OKX, Gate", "not read"]]
        )

    def test_venue_and_pair_names_follow_the_plan(self):
        self.assertEqual(
            [server.run_venue_name(name) for name in (
                "okx", "mexc", "gate_io", "Gate spot", "Binance spot", "kucoin", "Hyperliquid spot"
            )],
            ["OKX", "MEXC", "Gate", "Gate", "Binance", "KuCoin", "Hyperliquid"],
        )
        self.assertEqual(server.pair_label("RUNE-USDT / RUNE-USDT"), "RUNE-USDT")
        self.assertEqual(server.pair_label("USOL-USDC / SOL-USDT"), "USOL-USDC / SOL-USDT")

    def test_names_from_the_summary_are_escaped(self):
        self.write_summary(
            "escape",
            self.spot_summary(
                "escape", 21, pair="<script>alert(1)</script>", venues=["<b>venue"]
            ),
        )

        page = server.runs_body(server.load_spot_xemm_runs())

        self.assertNotIn("<script>", page)
        self.assertNotIn("<b>venue", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)
        self.assertIn("&lt;b&gt;venue", page)

    def test_a_bad_summary_file_is_skipped_and_logged_once(self):
        self.write_summary("good", self.spot_summary("good", 21))
        self.write_summary("bad-json", "{not json")
        self.write_summary(
            "bad-venues", {**self.spot_summary("bad-venues", 22), "venues": "okx"}
        )
        self.write_summary(
            "staged-attempt",
            {**self.spot_summary("staged-attempt", None), "start_utc": "2026-12-21T14:43:01Z"},
        )

        with self.assertLogs("bot-page", "WARNING") as logged:
            first = server.load_spot_xemm_runs()
            second = server.load_spot_xemm_runs()

        output = "\n".join(logged.output)
        self.assertEqual([run["run"] for run in first], [21])
        self.assertEqual([run["run"] for run in second], [21])
        self.assertIn("run summary skipped (bad-json): bad JSON", output)
        self.assertIn("run summary skipped (bad-venues): venues is not a list of names", output)
        self.assertIn("run summary skipped (staged-attempt): run_number is not a run number", output)
        self.assertEqual(output.count("run summary skipped (bad-json)"), 1)

    def test_route_serves_the_runs_page_under_the_spot_xemm_tab(self):
        self.write_summary("spot-xemm-okx-gate_io-nes-21", self.spot_summary("spot-xemm-okx-gate_io-nes-21", 21))
        sent = []

        direct_handler("/spot-xemm/runs", sent.append).do_GET()

        page = sent[0].decode()
        self.assertIn("<h1>Runs</h1>", page)
        self.assertIn('<a href="/spot-xemm" aria-label="Spot XEMM" aria-current="page">', page)
        self.assertIn('<a href="/spot-xemm">&lsaquo; Back to Spot XEMM</a>', page)
        self.assertIn("<title>Runs \u00b7 Hummingbot</title>", page)
        self.assertIn("1 run", page)

    def test_runs_page_shows_the_same_four_tiles_as_the_leftovers_page_above_the_table(self):
        self.write_summary("spot-xemm-okx-gate_io-nes-21", self.spot_summary("spot-xemm-okx-gate_io-nes-21", 21))
        inventory = server.parse_inventory(tracker_file())
        inventory["history"] = []
        tiles = server.leftover_tiles(inventory)
        sent = []

        with mock.patch.object(server, "load_inventory", return_value=inventory):
            direct_handler("/spot-xemm/runs", sent.append).do_GET()
            direct_handler("/spot-xemm/leftovers", sent.append).do_GET()

        runs, leftovers = (page.decode() for page in sent)
        self.assertEqual(tiles.count('<section class="dash-tile"'), 4)
        self.assertEqual(runs.count(tiles), 1)
        self.assertEqual(leftovers.count(tiles), 1)
        self.assertLess(runs.index("</header>"), runs.index(tiles))
        self.assertLess(runs.index(tiles), runs.index('<section class="runs-card">'))

    def test_runs_page_says_when_the_tracker_last_ran(self):
        inventory = server.parse_inventory(tracker_file())
        fresh = server.runs_body([], inventory, TRACKER_NOW)
        old = server.runs_body([], inventory, TRACKER_NOW + timedelta(days=1))
        self.assertIn("Leftover tracker updated 10 min ago", fresh)
        self.assertIn("Old numbers: the leftover tracker last ran", old)

    def test_runs_table_still_shows_without_the_tracker_file(self):
        self.write_summary("spot-xemm-okx-gate_io-nes-21", self.spot_summary("spot-xemm-okx-gate_io-nes-21", 21))
        page = server.runs_page(server.load_spot_xemm_runs(), None).decode()
        self.assertIn("Leftover coin numbers are not available right now.", page)
        self.assertNotIn('<section class="dash-tile"', page)
        self.assertEqual(len(parse_runs_table(page).rows), 1)

    def test_each_spot_xemm_chip_opens_its_page_and_the_runs_chip_is_on_spot_xemm_only(self):
        """The owner's ask: the Scanner, Leftovers and Runs chips lead to their pages."""
        state = {
            "dashboard": {
                "rows": [make_row("hb1", style="Spot XEMM", script="run.yml")],
                "problem": "", "built_at": None,
            }
        }
        inventory = server.parse_inventory(tracker_file())
        inventory["history"] = server.parse_inventory_history(HISTORY_TEXT)
        missing = self.runs.parent / "corridors.json"
        with mock.patch.object(server, "PAGE_STATE", state), mock.patch.object(
            server, "schedule_page_refresh"
        ), mock.patch.object(server, "load_inventory", return_value=inventory), mock.patch.object(
            server, "SPOT_SCANNER_FILE", missing
        ):
            spot = server.serve_type("spot-xemm").decode()
            perps = server.serve_type("perps-xemm").decode()
            opened = {}
            for _words, href in chip_links(chip_row(spot)):
                sent = []
                direct_handler(href, sent.append).do_GET()
                opened[href] = re.search(r"<h1>([^<]+)</h1>", sent[0].decode()).group(1)
        self.assertEqual(
            opened,
            {
                server.SPOT_SCANNER_PATH: server.SPOT_SCANNER_NAME,
                server.LEFTOVERS_PATH: server.LEFTOVERS_NAME,
                server.RUNS_PATH: "Runs",
            },
        )
        self.assertNotIn("/spot-xemm/runs", perps)


# Nine corridors copied unchanged from the scanner's corridors.json of Dec 25, 12:32 PM Manila, with
# its settings, fees and stats. The leads are not in edge order here, so sorting is tested.
SPOT_SCANNER_JSON = """\
{
 "asof": "2026-12-25T04:32:59Z",
 "settings": {"clip_usd": 12.0, "lead_min_net_bps": 5.0, "required_edge_bps": 120.0, "target_edge_bps": 140.0, "spread_rule": "max(5.0 bp, 0.5 x net at clip)", "capacity_floor_bps": 0.0, "cycle_seconds": 120.0, "volume_check": true},
 "fees": {"binance_spot": {"maker_bps": 10.0, "taker_bps": 10.0, "status": "MEASURED"}, "bybit_spot": {"maker_bps": 10.0, "taker_bps": 10.0, "status": "BASE_TIER"}, "okx_spot": {"maker_bps": 8.0, "taker_bps": 10.0, "status": "BASE_TIER"}, "gate_io_spot": {"maker_bps": 20.0, "taker_bps": 20.0, "status": "BASE_TIER"}, "kucoin_spot": {"maker_bps": 10.0, "taker_bps": 10.0, "status": "BASE_TIER"}, "bitget_spot": {"maker_bps": 10.0, "taker_bps": 10.0, "status": "BASE_TIER"}, "backpack_spot": {"maker_bps": 2.0, "taker_bps": 10.0, "status": "BASE_TIER"}, "hyperliquid_spot": {"maker_bps": 4.0, "taker_bps": 7.0, "status": "MEASURED"}},
 "stats": {"cycle": 52, "ts": 1798173179.1358805, "venues_ok": ["binance_spot", "bybit_spot", "okx_spot", "gate_io_spot", "bitget_spot", "backpack_spot", "hyperliquid_spot"], "venues_failed": {}, "usdc_usdt_mid": 1.000425, "assets_on_2plus_venues": 651, "corridors_screened": 8494, "corridors_net_above_min_at_top": 259, "candidates": 46, "books_needed": 48, "books_fetched": 48, "measured": 46, "leads": 16, "seconds_discovery": 0.5, "seconds_total": 8.8},
 "corridors": [
  {"key": "LUNC:gate_io_spot:bitget_spot:sell", "base": "LUNC", "side": "sell", "maker": "gate_io_spot", "taker": "bitget_spot", "maker_symbol": "LUNC_USDT", "taker_symbol": "LUNCUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 135.953, "net_top_bps": 141.215, "net_at_clip_bps": 141.215, "gross_top_bps": 171.215, "hedge_slip_bps": 0.0, "capacity_usd": 21876.523, "capacity_open": true, "maker_spread_bps": 32.154, "spread_cap_bps": 70.607, "maker_top_usd": 39.997, "hedge_top_usd": 898.785, "maker_vol_usd": 28469.492, "taker_vol_usd": 56695.0, "maker_fee_bps": 20.0, "taker_fee_bps": 10.0, "mid_gap_bps": 166.122, "est_daily_usd": 2.01, "volume_check": "no_prints", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 24, "hours_in_profit": 24, "hours_lead": 14, "share": 1.0, "lead_share": 0.5833333333333334, "avg_pos_net_bps": 115.89716681003841, "cycles": 701, "hit_rate": 0.019971469329529243, "dip_share": 0.0, "worst_net_bps": 80.81081081081021}, "measured_ts": 1798173187.674, "buffer_bps": 21.215, "strategy_ready": true},
  {"key": "ONE:okx_spot:gate_io_spot:sell", "base": "ONE", "side": "sell", "maker": "okx_spot", "taker": "gate_io_spot", "maker_symbol": "ONE-USDT", "taker_symbol": "ONE_USDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 82.988, "net_top_bps": 82.988, "net_at_clip_bps": 82.988, "gross_top_bps": 110.988, "hedge_slip_bps": 0.0, "capacity_usd": 565.674, "capacity_open": false, "maker_spread_bps": 22.222, "spread_cap_bps": 41.494, "maker_top_usd": 296.35, "hedge_top_usd": 27.225, "maker_vol_usd": 66669.682, "taker_vol_usd": 58488.998, "maker_fee_bps": 8.0, "taker_fee_bps": 20.0, "mid_gap_bps": 107.249, "est_daily_usd": 2.766, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 24, "hours_in_profit": 24, "hours_lead": 13, "share": 1.0, "lead_share": 0.5416666666666666, "avg_pos_net_bps": 106.99112274174703, "cycles": 701, "hit_rate": 0.03566333808844508, "dip_share": 0.0, "worst_net_bps": 48.8374164810691}, "measured_ts": 1798173187.674, "buffer_bps": -37.012, "strategy_ready": false},
  {"key": "GALA:binance_spot:bybit_spot:sell", "base": "GALA", "side": "sell", "maker": "binance_spot", "taker": "bybit_spot", "maker_symbol": "GALAUSDT", "taker_symbol": "GALAUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 151.674, "net_top_bps": 151.674, "net_at_clip_bps": 151.674, "gross_top_bps": 171.674, "hedge_slip_bps": 0.0, "capacity_usd": 7481.06, "capacity_open": true, "maker_spread_bps": 10.735, "spread_cap_bps": 75.837, "maker_top_usd": 809.567, "hedge_top_usd": 142.231, "maker_vol_usd": 6267415.718, "taker_vol_usd": 805770.556, "maker_fee_bps": 10.0, "taker_fee_bps": 10.0, "mid_gap_bps": 180.328, "est_daily_usd": 475.301, "volume_check": "ok", "volume_share_at_quote": 0.951, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 24, "hours_in_profit": 16, "hours_lead": 10, "share": 0.6666666666666666, "lead_share": 0.4166666666666667, "avg_pos_net_bps": 67.08116976773978, "cycles": 701, "hit_rate": 0.2810271041369472, "dip_share": 0.3195435092724679, "worst_net_bps": -8.165680473372495}, "measured_ts": 1798173187.673, "buffer_bps": 31.674, "strategy_ready": true},
  {"key": "LUNC:bybit_spot:bitget_spot:sell", "base": "LUNC", "side": "sell", "maker": "bybit_spot", "taker": "bitget_spot", "maker_symbol": "LUNCUSDT", "taker_symbol": "LUNCUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 103.656, "net_top_bps": 103.656, "net_at_clip_bps": 103.656, "gross_top_bps": 123.656, "hedge_slip_bps": 0.0, "capacity_usd": 21771.179, "capacity_open": true, "maker_spread_bps": 10.758, "spread_cap_bps": 51.828, "maker_top_usd": 680.091, "hedge_top_usd": 898.785, "maker_vol_usd": 34513.778, "taker_vol_usd": 56695.0, "maker_fee_bps": 10.0, "taker_fee_bps": 10.0, "mid_gap_bps": 125.272, "est_daily_usd": 1.789, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 24, "hours_in_profit": 24, "hours_lead": 4, "share": 1.0, "lead_share": 0.16666666666666666, "avg_pos_net_bps": 104.33821569415248, "cycles": 701, "hit_rate": 0.0, "dip_share": 0.0, "worst_net_bps": 75.49795361528014}, "measured_ts": 1798173187.674, "buffer_bps": -16.344, "strategy_ready": false},
  {"key": "SOL:backpack_spot:hyperliquid_spot:sell", "base": "SOL", "side": "sell", "maker": "backpack_spot", "taker": "hyperliquid_spot", "maker_symbol": "SOL_USDC", "taker_symbol": "@156", "maker_quote": "USDC", "taker_quote": "USDC", "screen_net_bps": -6.482, "net_top_bps": -6.563, "net_at_clip_bps": -6.563, "gross_top_bps": 2.437, "hedge_slip_bps": 0.0, "capacity_usd": 0.0, "capacity_open": false, "maker_spread_bps": 1.625, "spread_cap_bps": 5.0, "maker_top_usd": 26614.46, "hedge_top_usd": 45.932, "maker_vol_usd": 454632.345, "taker_vol_usd": 2712584.798, "maker_fee_bps": 2.0, "taker_fee_bps": 7.0, "mid_gap_bps": 2.519, "est_daily_usd": 0.0, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["net<5bp"], "lead": false, "persist": {"coverage_hours": 24, "hours_in_profit": 0, "hours_lead": 0, "share": 0.0, "lead_share": 0.0, "avg_pos_net_bps": 4.16586321240241, "cycles": 701, "hit_rate": 0.0, "dip_share": 0.9243937232524965, "worst_net_bps": -14.984150088953985}, "measured_ts": 1798173187.675, "buffer_bps": -126.563, "strategy_ready": false},
  {"key": "BASED:hyperliquid_spot:okx_spot:buy", "base": "BASED", "side": "buy", "maker": "hyperliquid_spot", "taker": "okx_spot", "maker_symbol": "@305", "taker_symbol": "BASED-USDT", "maker_quote": "USDC", "taker_quote": "USDT", "screen_net_bps": -4.285, "net_top_bps": 14.482, "net_at_clip_bps": 14.482, "gross_top_bps": 28.482, "hedge_slip_bps": 0.0, "capacity_usd": 2281.803, "capacity_open": false, "maker_spread_bps": 37.427, "spread_cap_bps": 7.241, "maker_top_usd": 32.631, "hedge_top_usd": 104.261, "maker_vol_usd": 25475.58, "taker_vol_usd": 182154.009, "maker_fee_bps": 4.0, "taker_fee_bps": 10.0, "mid_gap_bps": 14.106, "est_daily_usd": 0.184, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": ["cross_quote", "spread_too_wide"], "blockers": ["flag:cross_quote", "flag:spread_too_wide"], "lead": false, "persist": {"coverage_hours": 24, "hours_in_profit": 1, "hours_lead": 0, "share": 0.041666666666666664, "lead_share": 0.0, "avg_pos_net_bps": 3.169614773160896, "cycles": 701, "hit_rate": 0.0, "dip_share": 0.905848787446505, "worst_net_bps": -14.758400867489847}, "measured_ts": 1798173187.674, "buffer_bps": -105.518, "strategy_ready": false},
  {"key": "LUNC:gate_io_spot:binance_spot:sell", "base": "LUNC", "side": "sell", "maker": "gate_io_spot", "taker": "binance_spot", "maker_symbol": "LUNC_USDT", "taker_symbol": "LUNCUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 149.336, "net_top_bps": 154.591, "net_at_clip_bps": 153.267, "gross_top_bps": 184.591, "hedge_slip_bps": 1.349, "capacity_usd": 18596.393, "capacity_open": true, "maker_spread_bps": 32.154, "spread_cap_bps": 76.633, "maker_top_usd": 39.997, "hedge_top_usd": 5.95, "maker_vol_usd": 28469.492, "taker_vol_usd": 702131.423, "maker_fee_bps": 20.0, "taker_fee_bps": 10.0, "mid_gap_bps": 178.596, "est_daily_usd": 2.182, "volume_check": "no_prints", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["hedge_top<24usd"], "lead": false, "persist": {"coverage_hours": 24, "hours_in_profit": 24, "hours_lead": 7, "share": 1.0, "lead_share": 0.2916666666666667, "avg_pos_net_bps": 126.6368385000935, "cycles": 701, "hit_rate": 0.21825962910128388, "dip_share": 0.0014265335235378318, "worst_net_bps": 91.62162162162092}, "measured_ts": 1798173187.673, "buffer_bps": 33.267, "strategy_ready": true},
  {"key": "BNB:backpack_spot:bybit_spot:sell", "base": "BNB", "side": "sell", "maker": "backpack_spot", "taker": "bybit_spot", "maker_symbol": "BNB_USDC", "taker_symbol": "BNBUSDT", "maker_quote": "USDC", "taker_quote": "USDT", "screen_net_bps": -6.462, "net_top_bps": -7.537, "net_at_clip_bps": -7.694, "gross_top_bps": 4.463, "hedge_slip_bps": 0.157, "capacity_usd": 0.0, "capacity_open": false, "maker_spread_bps": 0.215, "spread_cap_bps": 5.0, "maker_top_usd": 6454.707, "hedge_top_usd": 9.068, "maker_vol_usd": 53358.552, "taker_vol_usd": 5289000.124, "maker_fee_bps": 2.0, "taker_fee_bps": 10.0, "mid_gap_bps": 5.648, "est_daily_usd": 0.0, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": ["cross_quote"], "blockers": ["flag:cross_quote", "net<5bp", "hedge_top<24usd"], "lead": false, "persist": {"coverage_hours": 24, "hours_in_profit": 0, "hours_lead": 0, "share": 0.0, "lead_share": 0.0, "avg_pos_net_bps": 4.941618733300545, "cycles": 701, "hit_rate": 0.0, "dip_share": 0.9771754636233951, "worst_net_bps": -14.99609046341462}, "measured_ts": 1798173187.675, "buffer_bps": -127.694, "strategy_ready": false},
  {"key": "CLEAR:bitget_spot:bybit_spot:sell", "base": "CLEAR", "side": "sell", "maker": "bitget_spot", "taker": "bybit_spot", "maker_symbol": "CLEARUSDT", "taker_symbol": "CLEARUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "screen_net_bps": 40.56, "net_top_bps": 48.079, "net_at_clip_bps": 48.079, "gross_top_bps": 68.079, "hedge_slip_bps": 0.0, "capacity_usd": 849.214, "capacity_open": false, "maker_spread_bps": 22.719, "spread_cap_bps": 24.039, "maker_top_usd": 21.605, "hedge_top_usd": 48.005, "maker_vol_usd": 31523.66, "taker_vol_usd": 80805.142, "maker_fee_bps": 10.0, "taker_fee_bps": 10.0, "mid_gap_bps": 57.143, "est_daily_usd": 0.758, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["maker_top<24usd"], "lead": false, "persist": {"coverage_hours": 24, "hours_in_profit": 13, "hours_lead": 0, "share": 0.5416666666666666, "lead_share": 0.0, "avg_pos_net_bps": 18.275331084881888, "cycles": 701, "hit_rate": 0.0, "dip_share": 0.5135520684736091, "worst_net_bps": -12.619926199262293}, "measured_ts": 1798173187.674, "buffer_bps": -71.921, "strategy_ready": false}
 ]
}
"""
SPOT_SCANNER_ASOF = datetime(2026, 12, 25, 4, 32, 59, tzinfo=timezone.utc)
SPOT_SCANNER_LEAD_ROWS = [
    ["GALA", "Sell", "Binance → Bybit", "151.7 bp", "Clears 31.7 bp above", "$7,481+", "10.7 bp",
     "$6.3M", "16 of 24", "OK"],
    ["LUNC", "Sell", "Gate → Bitget", "141.2 bp", "Clears 21.2 bp above", "$21,877+", "32.2 bp",
     "$28.5K", "24 of 24", "No trades in the sample"],
    ["LUNC", "Sell", "Bybit → Bitget", "103.7 bp", "Does not clear 16.3 bp below", "$21,771+", "10.8 bp",
     "$34.5K", "24 of 24", "Not checked"],
    ["ONE", "Sell", "OKX → Gate", "83.0 bp", "Does not clear 37.0 bp below", "$566", "22.2 bp",
     "$66.7K", "24 of 24", "Not checked"],
]


class SpotScannerTableParser(HTMLParser):
    """Each row's cell texts and data-clears of one table by class; list items join with " | "."""

    def __init__(self, table_class):
        super().__init__()
        self.table_class = table_class
        self.inside = False
        self.rows, self.marks = [], []
        self.cell = None
        self.items = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and self.table_class in (attrs.get("class") or "").split():
            self.inside = True
        elif self.inside and tag == "tr":
            self.rows.append([])
            self.marks.append(attrs.get("data-clears"))
        elif self.inside and tag in {"th", "td"}:
            self.cell, self.items = [], []
        elif self.cell is not None and tag == "li":
            self.items.append([])

    def handle_endtag(self, tag):
        if tag == "table":
            self.inside = False
        elif self.cell is not None and tag in {"th", "td"}:
            parts = self.items or [self.cell]
            self.rows[-1].append(" | ".join(clean("".join(part)) for part in parts))
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)
            if self.items:
                self.items[-1].append(data)


def spot_scanner_table(page, table_class):
    parser = SpotScannerTableParser(table_class)
    parser.feed(page.decode() if isinstance(page, bytes) else page)
    columns, *rows = parser.rows
    return columns, rows, parser.marks[1:]


class SpotXemmScannerTest(unittest.TestCase):
    """The owner's asks: a read-only /spot-xemm/scanner page built from the Spot XEMM scanner's
    corridors.json alone; and, later, Scanner, Leftovers and Runs as chips in one row directly
    above the top cards on Spot XEMM, with no description or status text beside them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "corridors.json"
        patcher = mock.patch.object(server, "SPOT_SCANNER_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.at(SPOT_SCANNER_ASOF + timedelta(minutes=2, seconds=1))

    def at(self, moment):
        patcher = mock.patch.object(server, "spot_scanner_clock", return_value=moment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, text=SPOT_SCANNER_JSON):
        self.path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def write_changed(self, change):
        body = json.loads(SPOT_SCANNER_JSON)
        change(body)
        self.write(json.dumps(body))

    def page(self):
        sent = []
        direct_handler(server.SPOT_SCANNER_PATH, sent.append).do_GET()
        return sent[0].decode()

    def spot_xemm(self, inventory=None):
        state = {"dashboard": {"rows": [make_row("hb1", style="Spot XEMM", script="run.yml")], "problem": "", "built_at": None}}
        with mock.patch.object(server, "PAGE_STATE", state), mock.patch.object(
            server, "schedule_page_refresh"
        ), mock.patch.object(server, "load_inventory", return_value=inventory):
            return server.serve_type("spot-xemm").decode(), server.serve_type("perps-xemm").decode()

    def test_chips_sit_in_one_row_directly_above_the_tiles(self):
        self.write()
        ran = datetime.now(timezone.utc) - timedelta(minutes=10)
        inventory = server.parse_inventory(tracker_file(updated_utc=f"{ran:%Y-%m-%dT%H:%M:%SZ}"))
        spot, perps = self.spot_xemm(inventory)
        row = chip_row(spot)
        self.assertEqual(
            chip_links(row),
            [("Scanner →", "/spot-xemm/scanner"), ("Leftovers →", "/spot-xemm/leftovers"), ("Runs →", "/spot-xemm/runs")],
        )
        self.assertIn(f"</header>{row}" + '<div class="dash-cards lo-tiles">', spot)
        self.assertEqual(spot.count('class="page-chip"'), 3)
        self.assertNotIn('href="/spot-xemm/', perps)

    def test_chips_carry_no_scanner_state_whatever_its_file_holds(self):
        cases = {
            "running": self.write,
            "too old": lambda: (self.write(), self.at(SPOT_SCANNER_ASOF + timedelta(minutes=11))),
            "missing": lambda: None,
            "half-written": lambda: self.write(SPOT_SCANNER_JSON.encode()[: len(SPOT_SCANNER_JSON) // 2]),
        }
        rows = []
        for name, make in cases.items():
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                make()
                spot, _perps = self.spot_xemm()
                rows.append(chip_row(spot))
                self.assertNotIn("Spot XEMM scanner", visible_text(spot))
        self.assertEqual(rows, [rows[0]] * len(cases))

    def test_a_check_older_than_10_minutes_reads_data_too_old(self):
        self.write()
        self.at(SPOT_SCANNER_ASOF + timedelta(minutes=10))
        self.assertIn('<dd class="ok">Running</dd>', self.page())

        self.at(SPOT_SCANNER_ASOF + timedelta(minutes=10, seconds=1))
        page = self.page()
        self.assertIn('<dd class="bad">Data too old</dd>', page)
        self.assertIn(
            "Data too old: the last check was 10 min ago, more than 10 minutes. The scanner writes about "
            "every 2 minutes, so it may have stopped. Everything below is from that check.",
            visible_text(page),
        )

    def test_status_line_has_state_check_time_and_the_scanner_counts(self):
        self.write()
        status = section_text(self.page(), "Scanner status")
        self.assertIn(
            "State Running Last check 12:32 PM Dec 25, 2 min ago Coins compared 651 on two or more exchanges "
            "Routes screened 8,494 on price alone Routes measured 46 against the order books "
            "Pass every rule 4 Clear the required edge 2 and pass every rule",
            status,
        )

    def test_routes_that_pass_every_rule_are_listed_best_edge_first(self):
        self.write()
        columns, rows, marks = spot_scanner_table(self.page(), "sx-leads")
        self.assertEqual(
            columns,
            ["Coin", "Side", "Maker → hedge", "Edge after fees", "Vs required edge", "Largest order",
             "Maker spread", "24 h volume", "Hours in profit", "Volume check"],
        )
        self.assertEqual(rows, SPOT_SCANNER_LEAD_ROWS)
        self.assertEqual(marks, ["yes", "yes", "no", "no"])
        page = self.page()
        self.assertEqual(page.count('<span class="sx-mark yes">Clears</span>'), 2)
        self.assertEqual(page.count('<span class="sx-mark no">Does not clear</span>'), 2)
        self.assertIn("4 routes, best edge after fees first", visible_text(page))

    def test_required_edge_comes_from_the_scanner_settings(self):
        self.write_changed(lambda body: body["settings"].update(required_edge_bps=140.0))
        page = self.page()
        _columns, rows, _marks = spot_scanner_table(page, "sx-leads")
        self.assertEqual(
            [row[4] for row in rows],
            ["Clears 11.7 bp above", "Clears 1.2 bp above", "Does not clear 36.3 bp below",
             "Does not clear 57.0 bp below"],
        )
        self.assertIn("The required edge, 140 bp (1.4%), comes from the scanner's own settings.", visible_text(page))

    def test_measured_routes_that_did_not_pass_sit_in_a_closed_section_with_plain_reasons(self):
        self.write()
        page = self.page()
        self.assertIn('<details class="sx-failed"><summary>Measured but did not pass: 5</summary>', page)
        columns, rows, _marks = spot_scanner_table(page, "sx-fails")
        self.assertEqual(columns, ["Coin", "Side", "Maker → hedge", "Edge after fees", "Why it did not pass"])
        self.assertEqual(
            rows,
            [
                ["LUNC", "Sell", "Gate → Binance", "153.3 bp", "Hedge exchange has under $24 at its best price"],
                ["CLEAR", "Sell", "Bitget → Bybit", "48.1 bp", "Maker exchange has under $24 at its best price"],
                ["BASED", "Buy", "Hyperliquid → OKX", "14.5 bp",
                 "Priced in USDC on Hyperliquid and USDT on OKX | "
                 "Maker spread 37.4 bp is wider than the 7.2 bp the spread rule allows"],
                ["SOL", "Sell", "Backpack → Hyperliquid", "−6.6 bp", "Edge after fees under 5 bp"],
                ["BNB", "Sell", "Backpack → Bybit", "−7.7 bp",
                 "Priced in USDC on Backpack and USDT on Bybit | Edge after fees under 5 bp | "
                 "Hedge exchange has under $24 at its best price"],
            ],
        )

    def test_page_explains_bp_once_ends_with_the_line_and_leaves_out_est_per_day_and_paths(self):
        self.write()
        page = self.page()
        text = visible_text(page)
        self.assertEqual(text.count("100 bp = 1%"), 1)
        self.assertTrue(text.endswith("These are price gaps after fees at the time of the check, not trades or profit."))
        # GALA's est_daily_usd in the fixture is 475.301.
        self.assertNotIn("475", page)
        self.assertNotIn("Est", text)
        self.assertNotIn(str(self.folder), page)
        self.assertNotIn("corridors.json", page)

    def test_page_says_in_plain_words_why_the_file_was_not_shown(self):
        cases = {
            "missing": (lambda: None, "The scanner's file is not there, so there is nothing to show yet."),
            "half-written": (
                lambda: self.write(SPOT_SCANNER_JSON.encode()[: len(SPOT_SCANNER_JSON) // 2]),
                "The scanner's file was half-written or damaged when the page read it. The scanner writes "
                "a new one about every 2 minutes, and this page reloads by itself.",
            ),
            "empty": (
                lambda: self.write(b""),
                "The scanner's file was half-written or damaged when the page read it.",
            ),
            "too large": (
                self.write,
                "The scanner's file is larger than the 2 MB this page reads, so it was not read.",
            ),
            "without check time": (
                lambda: self.write_changed(lambda body: body.pop("asof")),
                "The scanner's file has no check time, required edge or list of routes, so nothing is shown.",
            ),
            "not a file": (
                lambda: self.path.mkdir(),
                "The page could not open the scanner's file.",
            ),
        }
        for name, (make, message) in cases.items():
            with self.subTest(name):
                if self.path.is_dir():
                    self.path.rmdir()
                self.path.unlink(missing_ok=True)
                # The fixture is about 12 KB, so a 1 KB limit stands in for a file over 2 MB.
                limit = 1024 if name == "too large" else server.SPOT_SCANNER_MAX_BYTES
                make()
                with mock.patch.object(server, "SPOT_SCANNER_MAX_BYTES", limit):
                    if name == "not a file":
                        with self.assertLogs("bot-page", "WARNING") as logs:
                            page = self.page()
                        self.assertEqual(len(logs.output), 1)
                        self.assertIn("spot scanner file not read", logs.output[0])
                    else:
                        page = self.page()
                self.assertIn(message, visible_text(page))
                self.assertIn("<h1>Spot XEMM Scanner</h1>", page)
                self.assertNotIn("<table", page)
                self.assertNotIn(str(self.folder), page)

    def test_route_serves_the_page_under_the_spot_xemm_tab(self):
        self.write()
        page = self.page()
        self.assertIn("<title>Spot XEMM Scanner · Hummingbot</title>", page)
        self.assertIn("<h1>Spot XEMM Scanner</h1>", page)
        self.assertIn('<a href="/spot-xemm" aria-label="Spot XEMM" aria-current="page">', page)
        self.assertIn('<a href="/spot-xemm">&lsaquo; Back to Spot XEMM</a>', page)
        self.assertIn('<meta http-equiv="refresh" content="120">', page)


# The perp scanner's corridors.json as the host held it, cut to 12 of its 200 measured routes (seven
# that pass every rule, five that failed) and without its venue_stats and history.
PERP_SCANNER_JSON = """\
{
 "asof": "2026-12-25T05:01:00Z",
 "settings": {"clip_usd": 20.0, "lead_min_net_bps": 5.0, "required_edge_bps": 19.0, "target_edge_bps": 40.0, "spread_rule": "max(5.0 bp, 0.5 x net at clip)", "capacity_floor_bps": 0.0, "cycle_seconds": 120.0, "volume_check": true, "include_unknown_volume": false},
 "stats": {"cycle": 40, "ts": 1798174860.6890197, "venues_ok": ["binance_perp", "gate_io_perp", "grvt_perp", "lighter_perp", "okx_perp", "hyperliquid_perp", "bitget_perp", "bybit_perp", "derive_perp", "evedex_perp", "pacifica_perp", "decibel_perp", "architect_perp", "backpack_perp"], "venues_failed": {}, "venues_auth_blocked": ["decibel_perp", "architect_perp"], "usdc_usdt_mid": 1.000405, "assets_on_2plus_venues": 963, "corridors_screened": 31144, "corridors_net_above_min_at_top": 3749, "corridors_below_min_notional": 2084, "candidates": 200, "books_needed": 197, "books_fetched": 197, "measured": 200, "leads": 98, "seconds_discovery": 4.4, "seconds_total": 52.6},
 "corridors": [
  {"key": "SAMSUNG:okx_perp:grvt_perp:buy", "base": "SAMSUNG", "side": "buy", "maker": "okx_perp", "taker": "grvt_perp", "maker_symbol": "SAMSUNG-USDT-SWAP", "taker_symbol": "SAMSUNG_USDT_Perp", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 162.122, "net_top_bps": 162.122, "net_at_clip_bps": 162.122, "gross_top_bps": 168.622, "hedge_slip_bps": 0.0, "capacity_usd": 166633.06, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 0.733, "spread_cap_bps": 81.061, "maker_top_usd": 1282.16, "hedge_top_usd": 2995.92, "maker_vol_usd": 18113669.736, "taker_vol_usd": 91856.501, "maker_fee_bps": 2.0, "taker_fee_bps": 4.5, "maker_fee_status": "BASE_TIER", "taker_fee_status": "MEASURED", "maker_funding_bps_8h": null, "hedge_funding_bps_8h": 0.0, "funding_carry_bps_8h": null, "funding_flag": null, "maker_open_interest_usd": null, "hedge_open_interest_usd": 18903.325, "mid_gap_bps": 170.082, "est_daily_usd": 1468.309, "volume_check": "ok", "volume_share_at_quote": 1.0, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 22, "share": 1.0, "lead_share": 0.9565217391304348, "avg_pos_net_bps": 122.97016876350808, "cycles": 661, "hit_rate": 0.9213313161875946, "dip_share": 0.0, "worst_net_bps": 27.676852966840045}, "measured_ts": 1798174906.203, "buffer_bps": 143.122, "strategy_ready": true},
  {"key": "KORU:bitget_perp:bybit_perp:sell", "base": "KORU", "side": "sell", "maker": "bitget_perp", "taker": "bybit_perp", "maker_symbol": "KORUUSDT", "taker_symbol": "KORUUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 120.552, "net_top_bps": 120.552, "net_at_clip_bps": 120.552, "gross_top_bps": 128.052, "hedge_slip_bps": 0.0, "capacity_usd": 1279513.65, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 1.489, "spread_cap_bps": 60.276, "maker_top_usd": 801.286, "hedge_top_usd": 12116.259, "maker_vol_usd": 71807158.049, "taker_vol_usd": 13353641.51, "maker_fee_bps": 2.0, "taker_fee_bps": 5.5, "maker_fee_status": "VENUE_METADATA", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 0.0, "hedge_funding_bps_8h": 0.0, "funding_carry_bps_8h": 0.0, "funding_flag": null, "maker_open_interest_usd": null, "hedge_open_interest_usd": 8450991.64, "mid_gap_bps": 136.604, "est_daily_usd": 4328.263, "volume_check": "ok", "volume_share_at_quote": 1.0, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 9, "share": 1.0, "lead_share": 0.391304347826087, "avg_pos_net_bps": 56.94743428787082, "cycles": 661, "hit_rate": 0.6278366111951589, "dip_share": 0.0, "worst_net_bps": 6.035870055647978}, "measured_ts": 1798174906.203, "buffer_bps": 101.552, "strategy_ready": true},
  {"key": "SAMSUNG:grvt_perp:bybit_perp:sell", "base": "SAMSUNG", "side": "sell", "maker": "grvt_perp", "taker": "bybit_perp", "maker_symbol": "SAMSUNG_USDT_Perp", "taker_symbol": "SAMSUNGUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 114.87, "net_top_bps": 114.87, "net_at_clip_bps": 114.87, "gross_top_bps": 120.36, "hedge_slip_bps": 0.0, "capacity_usd": 75951.75, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 3.604, "spread_cap_bps": 57.435, "maker_top_usd": 1541.512, "hedge_top_usd": 1717.612, "maker_vol_usd": 91856.501, "taker_vol_usd": 10352641.803, "maker_fee_bps": -0.01, "taker_fee_bps": 5.5, "maker_fee_status": "MEASURED", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 0.0, "hedge_funding_bps_8h": -12.183, "funding_carry_bps_8h": -12.183, "funding_flag": null, "maker_open_interest_usd": 18903.325, "hedge_open_interest_usd": 11396949.73, "mid_gap_bps": 120.372, "est_daily_usd": 5.276, "volume_check": "no_prints", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 23, "share": 1.0, "lead_share": 1.0, "avg_pos_net_bps": 91.95170162510169, "cycles": 661, "hit_rate": 0.9909228441754917, "dip_share": 0.0, "worst_net_bps": 32.91848625154259}, "measured_ts": 1798174906.203, "buffer_bps": 95.87, "strategy_ready": true},
  {"key": "SAMSUNG:okx_perp:gate_io_perp:buy", "base": "SAMSUNG", "side": "buy", "maker": "okx_perp", "taker": "gate_io_perp", "maker_symbol": "SAMSUNG-USDT-SWAP", "taker_symbol": "SAMSUNG_USDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 91.673, "net_top_bps": 91.673, "net_at_clip_bps": 91.673, "gross_top_bps": 101.173, "hedge_slip_bps": 0.0, "capacity_usd": 478590.772, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 0.733, "spread_cap_bps": 45.837, "maker_top_usd": 1282.16, "hedge_top_usd": 1415.001, "maker_vol_usd": 18113669.736, "taker_vol_usd": 12048476.0, "maker_fee_bps": 2.0, "taker_fee_bps": 7.5, "maker_fee_status": "BASE_TIER", "taker_fee_status": "VENUE_METADATA", "maker_funding_bps_8h": null, "hedge_funding_bps_8h": 1.446, "funding_carry_bps_8h": null, "funding_flag": null, "maker_open_interest_usd": null, "hedge_open_interest_usd": null, "mid_gap_bps": 101.169, "est_daily_usd": 830.267, "volume_check": "ok", "volume_share_at_quote": 1.0, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 18, "hours_lead": 15, "share": 0.782608695652174, "lead_share": 0.6521739130434783, "avg_pos_net_bps": 78.66327703067776, "cycles": 661, "hit_rate": 0.6792738275340393, "dip_share": 0.23751891074130105, "worst_net_bps": -13.866812227074401}, "measured_ts": 1798174906.204, "buffer_bps": 72.673, "strategy_ready": true},
  {"key": "DRV:derive_perp:bybit_perp:buy", "base": "DRV", "side": "buy", "maker": "derive_perp", "taker": "bybit_perp", "maker_symbol": "DRV-PERP", "taker_symbol": "DRVUSDT", "maker_quote": "USDC", "taker_quote": "USDT", "cross_quote": true, "screen_net_bps": 28.323, "net_top_bps": 28.323, "net_at_clip_bps": 28.323, "gross_top_bps": 34.823, "hedge_slip_bps": 0.0, "capacity_usd": 7316.244, "capacity_open": false, "top_only_book": true, "maker_book_source": "ticker_top", "hedge_book_source": "rest", "maker_spread_bps": 5.981, "spread_cap_bps": 14.162, "maker_top_usd": 5247.291, "hedge_top_usd": 88.934, "maker_vol_usd": 356710.925, "taker_vol_usd": 1396726.956, "maker_fee_bps": 1.0, "taker_fee_bps": 5.5, "maker_fee_status": "VENUE_METADATA", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 1.0, "hedge_funding_bps_8h": -5.073, "funding_carry_bps_8h": 6.073, "funding_flag": null, "maker_open_interest_usd": 167198.616, "hedge_open_interest_usd": 2367290.86, "mid_gap_bps": 36.306, "est_daily_usd": 5.052, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 0, "share": 1.0, "lead_share": 0.0, "avg_pos_net_bps": 36.889188701723086, "cycles": 661, "hit_rate": 0.4568835098335855, "dip_share": 0.02874432677760963, "worst_net_bps": -8.415370117242723}, "measured_ts": 1798174906.208, "buffer_bps": 9.323, "strategy_ready": true},
  {"key": "SAMSUNG:grvt_perp:pacifica_perp:sell", "base": "SAMSUNG", "side": "sell", "maker": "grvt_perp", "taker": "pacifica_perp", "maker_symbol": "SAMSUNG_USDT_Perp", "taker_symbol": "SAMSUNG", "maker_quote": "USDT", "taker_quote": "USDC", "cross_quote": true, "screen_net_bps": 51.804, "net_top_bps": 16.474, "net_at_clip_bps": 16.474, "gross_top_bps": 20.464, "hedge_slip_bps": 0.0, "capacity_usd": 1906.939, "capacity_open": false, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 3.604, "spread_cap_bps": 8.237, "maker_top_usd": 1541.512, "hedge_top_usd": 263.086, "maker_vol_usd": 91856.501, "taker_vol_usd": 236315.133, "maker_fee_bps": -0.01, "taker_fee_bps": 4.0, "maker_fee_status": "MEASURED", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 0.0, "hedge_funding_bps_8h": 0.0, "funding_carry_bps_8h": 0.0, "funding_flag": null, "maker_open_interest_usd": 18903.325, "hedge_open_interest_usd": 282345.686, "mid_gap_bps": 54.295, "est_daily_usd": 0.757, "volume_check": "no_prints", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 20, "share": 1.0, "lead_share": 0.8695652173913043, "avg_pos_net_bps": 47.08309587982287, "cycles": 661, "hit_rate": 0.7322239031770046, "dip_share": 0.001512859304084735, "worst_net_bps": -3.3194545230493224}, "measured_ts": 1798174906.212, "buffer_bps": -2.526, "strategy_ready": false},
  {"key": "AERO:binance_perp:backpack_perp:sell", "base": "AERO", "side": "sell", "maker": "binance_perp", "taker": "backpack_perp", "maker_symbol": "AEROUSDT", "taker_symbol": "AERO_USDC_PERP", "maker_quote": "USDT", "taker_quote": "USDC", "cross_quote": true, "screen_net_bps": 59.36, "net_top_bps": 6.527, "net_at_clip_bps": 6.527, "gross_top_bps": 13.527, "hedge_slip_bps": 0.0, "capacity_usd": 34494.735, "capacity_open": false, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 2.441, "spread_cap_bps": 5.0, "maker_top_usd": 183.304, "hedge_top_usd": 6158.329, "maker_vol_usd": 12999221.962, "taker_vol_usd": 180070.424, "maker_fee_bps": 2.0, "taker_fee_bps": 5.0, "maker_fee_status": "BASE_TIER", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 0.5, "hedge_funding_bps_8h": null, "funding_carry_bps_8h": null, "funding_flag": null, "maker_open_interest_usd": null, "hedge_open_interest_usd": null, "mid_gap_bps": 65.573, "est_daily_usd": 42.421, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": [], "lead": true, "persist": {"coverage_hours": 23, "hours_in_profit": 10, "hours_lead": 0, "share": 0.43478260869565216, "lead_share": 0.0, "avg_pos_net_bps": 31.542542415960458, "cycles": 661, "hit_rate": 0.12859304084720122, "dip_share": 0.518910741301059, "worst_net_bps": -14.950000000001362}, "measured_ts": 1798174906.212, "buffer_bps": -12.473, "strategy_ready": false},
  {"key": "INIT:gate_io_perp:bybit_perp:buy", "base": "INIT", "side": "buy", "maker": "gate_io_perp", "taker": "bybit_perp", "maker_symbol": "INIT_USDT", "taker_symbol": "INITUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 180.575, "net_top_bps": 177.814, "net_at_clip_bps": 177.613, "gross_top_bps": 182.314, "hedge_slip_bps": 0.197, "capacity_usd": 2237.709, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 6.438, "spread_cap_bps": 88.807, "maker_top_usd": 16.148, "hedge_top_usd": 12.126, "maker_vol_usd": 11915537.0, "taker_vol_usd": 70545428.769, "maker_fee_bps": -1.0, "taker_fee_bps": 5.5, "maker_fee_status": "VENUE_METADATA", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": -48.95, "hedge_funding_bps_8h": 1.0, "funding_carry_bps_8h": -49.95, "funding_flag": "carry_receive", "maker_open_interest_usd": null, "hedge_open_interest_usd": 7689085.09, "mid_gap_bps": 182.783, "est_daily_usd": 1058.178, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["maker_top<40usd", "hedge_top<40usd"], "lead": false, "persist": {"coverage_hours": 23, "hours_in_profit": 9, "hours_lead": 0, "share": 0.391304347826087, "lead_share": 0.0, "avg_pos_net_bps": 125.74209964634267, "cycles": 661, "hit_rate": 0.8819969742813918, "dip_share": 0.6671709531013617, "worst_net_bps": -12.942590385379592}, "measured_ts": 1798174906.203, "buffer_bps": 158.613, "strategy_ready": true},
  {"key": "BTW:bybit_perp:bitget_perp:sell", "base": "BTW", "side": "sell", "maker": "bybit_perp", "taker": "bitget_perp", "maker_symbol": "BTWUSDT", "taker_symbol": "BTWUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 161.047, "net_top_bps": 152.018, "net_at_clip_bps": 152.018, "gross_top_bps": 160.018, "hedge_slip_bps": 0.0, "capacity_usd": 3200.362, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 4.599, "spread_cap_bps": 76.009, "maker_top_usd": 17.398, "hedge_top_usd": 183.18, "maker_vol_usd": 66933351.644, "taker_vol_usd": 18814213.986, "maker_fee_bps": 2.0, "taker_fee_bps": 6.0, "maker_fee_status": "BASE_TIER", "taker_fee_status": "VENUE_METADATA", "maker_funding_bps_8h": 1.0, "hedge_funding_bps_8h": -818.72, "funding_carry_bps_8h": -819.72, "funding_flag": "carry_receive", "maker_open_interest_usd": 5223909.76, "hedge_open_interest_usd": null, "mid_gap_bps": 171.825, "est_daily_usd": 5087.55, "volume_check": "suspect", "volume_share_at_quote": 0.124, "below_min": [], "flags": ["suspect_volume"], "blockers": ["flag:suspect_volume", "maker_top<40usd"], "lead": false, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 2, "share": 1.0, "lead_share": 0.08695652173913043, "avg_pos_net_bps": 92.13032470505001, "cycles": 661, "hit_rate": 0.9409984871406959, "dip_share": 0.0, "worst_net_bps": 5.063793267854213}, "measured_ts": 1798174906.203, "buffer_bps": 133.018, "strategy_ready": true},
  {"key": "SAMSUNG:pacifica_perp:okx_perp:sell", "base": "SAMSUNG", "side": "sell", "maker": "pacifica_perp", "taker": "okx_perp", "maker_symbol": "SAMSUNG", "taker_symbol": "SAMSUNG-USDT-SWAP", "maker_quote": "USDC", "taker_quote": "USDT", "cross_quote": true, "screen_net_bps": 106.988, "net_top_bps": 141.988, "net_at_clip_bps": 141.988, "gross_top_bps": 148.488, "hedge_slip_bps": 0.0, "capacity_usd": 42687.7, "capacity_open": true, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 71.056, "spread_cap_bps": 70.994, "maker_top_usd": 263.086, "hedge_top_usd": 2278.047, "maker_vol_usd": 236315.133, "taker_vol_usd": 18113669.736, "maker_fee_bps": 1.5, "taker_fee_bps": 5.0, "maker_fee_status": "BASE_TIER", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": 0.0, "hedge_funding_bps_8h": null, "funding_carry_bps_8h": null, "funding_flag": null, "maker_open_interest_usd": 282345.686, "hedge_open_interest_usd": null, "mid_gap_bps": 115.161, "est_daily_usd": 16.777, "volume_check": "no_prints", "volume_share_at_quote": 1.0, "below_min": [], "flags": ["spread_too_wide"], "blockers": ["flag:spread_too_wide"], "lead": false, "persist": {"coverage_hours": 23, "hours_in_profit": 23, "hours_lead": 7, "share": 1.0, "lead_share": 0.30434782608695654, "avg_pos_net_bps": 72.48746464840575, "cycles": 661, "hit_rate": 0.7095310136157338, "dip_share": 0.001512859304084735, "worst_net_bps": -5.39254003967017}, "measured_ts": 1798174906.211, "buffer_bps": 122.988, "strategy_ready": true},
  {"key": "UNITREE:lighter_perp:bybit_perp:buy", "base": "UNITREE", "side": "buy", "maker": "lighter_perp", "taker": "bybit_perp", "maker_symbol": "UNITREE", "taker_symbol": "UNITREEUSDT", "maker_quote": "USDC", "taker_quote": "USDT", "cross_quote": true, "screen_net_bps": 34.969, "net_top_bps": 4.031, "net_at_clip_bps": 4.031, "gross_top_bps": 9.531, "hedge_slip_bps": 0.0, "capacity_usd": 1482.04, "capacity_open": false, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 3.635, "spread_cap_bps": 5.0, "maker_top_usd": 154.764, "hedge_top_usd": 65.942, "maker_vol_usd": 240471.23, "taker_vol_usd": 2095725.656, "maker_fee_bps": 0.0, "taker_fee_bps": 5.5, "maker_fee_status": "VENUE_METADATA", "taker_fee_status": "BASE_TIER", "maker_funding_bps_8h": null, "hedge_funding_bps_8h": 0.0, "funding_carry_bps_8h": null, "funding_flag": null, "maker_open_interest_usd": 1204914.632, "hedge_open_interest_usd": 2491278.34, "mid_gap_bps": 43.348, "est_daily_usd": 0.485, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["net<5bp"], "lead": false, "persist": {"coverage_hours": 23, "hours_in_profit": 21, "hours_lead": 0, "share": 0.9130434782608695, "lead_share": 0.0, "avg_pos_net_bps": 7.101256520388446, "cycles": 661, "hit_rate": 0.0015128593040847202, "dip_share": 0.1316187594553706, "worst_net_bps": -14.663939871545452}, "measured_ts": 1798174906.214, "buffer_bps": -14.969, "strategy_ready": false},
  {"key": "CVXSTOCK:bybit_perp:bitget_perp:sell", "base": "CVXSTOCK", "side": "sell", "maker": "bybit_perp", "taker": "bitget_perp", "maker_symbol": "CVXSTOCKUSDT", "taker_symbol": "CVXSTOCKUSDT", "maker_quote": "USDT", "taker_quote": "USDT", "cross_quote": false, "screen_net_bps": 36.246, "net_top_bps": 17.215, "net_at_clip_bps": 1.462, "gross_top_bps": 25.215, "hedge_slip_bps": 15.793, "capacity_usd": 95.4, "capacity_open": false, "top_only_book": false, "maker_book_source": "rest", "hedge_book_source": "rest", "maker_spread_bps": 4.283, "spread_cap_bps": 5.0, "maker_top_usd": 243.82, "hedge_top_usd": 2.097, "maker_vol_usd": 120384.127, "taker_vol_usd": 24673.149, "maker_fee_bps": 2.0, "taker_fee_bps": 6.0, "maker_fee_status": "BASE_TIER", "taker_fee_status": "VENUE_METADATA", "maker_funding_bps_8h": 0.0, "hedge_funding_bps_8h": 0.0, "funding_carry_bps_8h": 0.0, "funding_flag": null, "maker_open_interest_usd": 153646.13, "hedge_open_interest_usd": null, "mid_gap_bps": 43.492, "est_daily_usd": 0.088, "volume_check": "not_checked", "volume_share_at_quote": null, "below_min": [], "flags": [], "blockers": ["net<5bp", "hedge_top<40usd"], "lead": false, "persist": {"coverage_hours": 23, "hours_in_profit": 11, "hours_lead": 0, "share": 0.4782608695652174, "lead_share": 0.0, "avg_pos_net_bps": 37.77644158813334, "cycles": 661, "hit_rate": 0.17397881996974282, "dip_share": 0.5582450832072617, "worst_net_bps": -7.999999999999999}, "measured_ts": 1798174906.206, "buffer_bps": -17.538, "strategy_ready": false}
 ]
}
"""
PERP_SCANNER_ASOF = datetime(2026, 12, 25, 5, 1, 0, tzinfo=timezone.utc)
# Typed by hand from the fixture: the edge minus the file's 19 bp required edge, the largest order
# with + where the fetched book ran out and ^ where the exchange gave only its best price, the
# maker's then the hedge's 24 h volume, and funding carry per 8 h by its sign.
PERP_SCANNER_LEAD_ROWS = [
    ["SAMSUNG", "Buy", "OKX → GRVT", "162.1 bp", "Clears 143.1 bp above", "$166,633+", "0.7 bp",
     "$18.1M | hedge $91.9K", "Not in the feed", "23 of 24 | 1 h not scanned", "OK"],
    ["KORU", "Sell", "Bitget → Bybit", "120.6 bp", "Clears 101.6 bp above", "$1,279,514+", "1.5 bp",
     "$71.8M | hedge $13.4M", "0 bp | nothing either way", "23 of 24 | 1 h not scanned", "OK"],
    ["SAMSUNG", "Sell", "GRVT → Bybit", "114.9 bp", "Clears 95.9 bp above", "$75,952+", "3.6 bp",
     "$91.9K | hedge $10.4M", "12.2 bp | you receive", "23 of 24 | 1 h not scanned", "No trades in the sample"],
    ["SAMSUNG", "Buy", "OKX → Gate", "91.7 bp", "Clears 72.7 bp above", "$478,591+", "0.7 bp",
     "$18.1M | hedge $12.0M", "Not in the feed", "18 of 24 | 1 h not scanned", "OK"],
    ["DRV", "Buy", "Derive → Bybit", "28.3 bp", "Clears 9.3 bp above", "$7,316^", "6.0 bp",
     "$357K | hedge $1.4M", "6.1 bp | you pay", "23 of 24 | 1 h not scanned", "Not checked"],
    ["SAMSUNG", "Sell", "GRVT → Pacifica", "16.5 bp", "Does not clear 2.5 bp below", "$1,907", "3.6 bp",
     "$91.9K | hedge $236K", "0 bp | nothing either way", "23 of 24 | 1 h not scanned", "No trades in the sample"],
    ["AERO", "Sell", "Binance → Backpack", "6.5 bp", "Does not clear 12.5 bp below", "$34,495", "2.4 bp",
     "$13.0M | hedge $180K", "Not in the feed", "10 of 24 | 1 h not scanned", "Not checked"],
]


class PerpTableParser(HTMLParser):
    """Each row's cell texts of one table by class. A <small> or <li> starts a new part of its
    cell, and the parts join with " | "."""

    def __init__(self, table_class):
        super().__init__()
        self.table_class = table_class
        self.inside = False
        self.rows = []
        self.parts = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and self.table_class in (attrs.get("class") or "").split():
            self.inside = True
        elif self.inside and tag == "tr":
            self.rows.append([])
        elif self.inside and tag in {"th", "td"}:
            self.parts = [[]]
        elif self.parts is not None and tag in {"small", "li"}:
            self.parts.append([])

    def handle_endtag(self, tag):
        if tag == "table":
            self.inside = False
        elif self.parts is not None and tag in {"th", "td"}:
            texts = [clean("".join(part)) for part in self.parts]
            self.rows[-1].append(" | ".join(text for text in texts if text))
            self.parts = None

    def handle_data(self, data):
        if self.parts is not None:
            self.parts[-1].append(data)


def perp_table(page, table_class):
    parser = PerpTableParser(table_class)
    parser.feed(page.decode() if isinstance(page, bytes) else page)
    columns, *rows = parser.rows
    return columns, rows


class PerpsXemmScannerTest(unittest.TestCase):
    """Captain's asks: /perps-xemm/scanner is a read-only page built from the perp scanner's
    corridors.json alone, which says Scanner stopped or late after 10 minutes; and, later,
    /perps-xemm leads with Scanner and Profit and positions chips where Spot XEMM has its chips,
    with no description or status text beside them."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "corridors.json"
        patcher = mock.patch.object(server, "PERP_SCANNER_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.at(PERP_SCANNER_ASOF + timedelta(minutes=2, seconds=1))

    def at(self, moment):
        patcher = mock.patch.object(server, "spot_scanner_clock", return_value=moment)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, text=PERP_SCANNER_JSON):
        self.path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def write_changed(self, change):
        body = json.loads(PERP_SCANNER_JSON)
        change(body)
        self.write(json.dumps(body))

    def page(self):
        sent = []
        direct_handler(server.PERP_SCANNER_PATH, sent.append).do_GET()
        return sent[0].decode()

    def perps_xemm(self):
        state = {
            "dashboard": {"rows": [make_row("hb1", style="Perps XEMM", script="run.yml")], "problem": "", "built_at": None}
        }
        with mock.patch.object(server, "PAGE_STATE", state), mock.patch.object(
            server, "schedule_page_refresh"
        ), mock.patch.object(server, "load_inventory", return_value=None):
            return server.serve_type("perps-xemm").decode(), server.serve_type("spot-xemm").decode()

    def test_scanner_and_profit_and_positions_chips_lead_the_page_above_the_bot_cards(self):
        self.write()
        perps, spot = self.perps_xemm()
        row = chip_row(perps)
        self.assertEqual(
            chip_links(row),
            [("Scanner →", "/perps-xemm/scanner"), ("Profit and positions →", "/perps-xemm/positions")],
        )
        self.assertIn(f"</header>{row}" + '<div class="grid">', perps)
        self.assertNotIn("/perps-xemm/scanner", spot)
        self.assertNotIn("/perps-xemm/positions", spot)

    def test_chips_carry_no_scanner_or_positions_state_whatever_the_scanner_file_holds(self):
        cases = {
            "running": self.write,
            "late": lambda: (self.write(), self.at(PERP_SCANNER_ASOF + timedelta(minutes=11))),
            "missing": lambda: None,
            "half-written": lambda: self.write(PERP_SCANNER_JSON.encode()[: len(PERP_SCANNER_JSON) // 2]),
        }
        rows = []
        for name, make in cases.items():
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                make()
                perps, _spot = self.perps_xemm()
                rows.append(chip_row(perps))
                text = visible_text(perps)
                self.assertNotIn("Perps XEMM scanner", text)
                self.assertNotIn("real total", text)
        self.assertEqual(rows, [rows[0]] * len(cases))

    def test_a_scan_older_than_10_minutes_reads_scanner_stopped_or_late_with_its_time(self):
        self.write()
        self.at(PERP_SCANNER_ASOF + timedelta(minutes=10))
        self.assertIn('<dd class="ok">Running</dd>', self.page())

        self.at(PERP_SCANNER_ASOF + timedelta(minutes=10, seconds=1))
        page = self.page()
        self.assertIn('<dd class="bad">Scanner stopped or late</dd>', page)
        self.assertIn(
            "Scanner stopped or late: the last scan was at Dec 25, 1:01 PM Manila time, 10 min ago, more than "
            "10 minutes. The scanner writes about every 2 minutes. Everything below is from that scan.",
            visible_text(page),
        )

    def test_status_line_has_the_last_scan_coins_exchanges_and_route_counts(self):
        self.write()
        status = section_text(self.page(), "Scanner status")
        # 14 exchanges answered; decibel_perp and architect_perp refused anonymous price reads.
        self.assertIn(
            "State Running Last scan 1:01 PM Dec 25, 2 min ago Coins 963 on two or more exchanges "
            "Exchanges 12 of 14 gave prices Routes screened 31,144 on price alone Pass every rule 7 "
            "Clear the required edge 5 and pass every rule",
            status,
        )

    def test_routes_that_pass_every_rule_are_listed_best_edge_first(self):
        self.write()
        columns, rows = perp_table(self.page(), "sx-leads")
        self.assertEqual(
            columns,
            ["Coin", "Side", "Maker → hedge", "Edge after fees", "Above the required edge", "Largest order",
             "Maker spread", "24 h volume, maker and hedge", "Funding per 8 h", "Hours in profit, of 24",
             "Volume check"],
        )
        self.assertEqual(rows, PERP_SCANNER_LEAD_ROWS)

    def test_required_edge_comes_from_the_scanner_settings(self):
        self.write_changed(lambda body: body["settings"].update(required_edge_bps=100.0))
        page = self.page()
        _columns, rows = perp_table(page, "sx-leads")
        self.assertEqual(
            [row[4] for row in rows],
            ["Clears 62.1 bp above", "Clears 20.6 bp above", "Clears 14.9 bp above", "Does not clear 8.3 bp below",
             "Does not clear 71.7 bp below", "Does not clear 83.5 bp below", "Does not clear 93.5 bp below"],
        )
        self.assertIn("The required edge, 100 bp (1%), comes from the scanner's own settings.", visible_text(page))

    def test_funding_is_shown_as_paid_or_received_and_not_subtracted_from_the_edge(self):
        self.write()
        page = self.page()
        text = visible_text(page)
        self.assertIn(
            "Funding per 8 h: what holding both sides through funding would cost (you pay) or earn (you "
            "receive). Funding is shown but not subtracted from the edge.",
            text,
        )
        self.assertTrue(
            text.endswith(
                "These are price gaps after fees at the time of the scan, not trades or profit. "
                "Funding is shown but not subtracted from the edge."
            )
        )

    def test_failed_routes_sit_in_a_closed_section_with_plain_reasons(self):
        self.write()
        page = self.page()
        self.assertIn('<details class="sx-failed"><summary>Routes that failed: 5</summary>', page)
        columns, rows = perp_table(page, "sx-fails")
        self.assertEqual(columns, ["Coin", "Side", "Maker → hedge", "Edge after fees", "Why it did not pass"])
        self.assertEqual(
            rows,
            [
                ["INIT", "Buy", "Gate → Bybit", "177.6 bp",
                 "Maker exchange has under $40 at its best price | Hedge exchange has under $40 at its best price"],
                ["BTW", "Sell", "Bybit → Bitget", "152.0 bp",
                 "Under half of recent trading on the maker exchange was at its best prices | "
                 "Maker exchange has under $40 at its best price"],
                ["SAMSUNG", "Sell", "Pacifica → OKX", "142.0 bp",
                 "Maker spread 71.1 bp is wider than the 71.0 bp the spread rule allows"],
                ["UNITREE", "Buy", "Lighter → Bybit", "4.0 bp", "Edge after fees under 5 bp"],
                ["CVXSTOCK", "Sell", "Bybit → Bitget", "1.5 bp",
                 "Edge after fees under 5 bp | Hedge exchange has under $40 at its best price"],
            ],
        )

    def test_page_leaves_out_estimated_dollars_per_day_and_the_file_path(self):
        self.write()
        page = self.page()
        # KORU's est_daily_usd in the fixture is 4328.263 and BTW's 5087.55.
        for figure in ("4328", "4,328", "5087", "5,087"):
            self.assertNotIn(figure, page)
        self.assertNotIn("per day", visible_text(page))
        self.assertNotIn(str(self.folder), page)
        self.assertNotIn("corridors.json", page)
        self.assertNotIn("perp-scanner-v3", page)

    def test_page_says_in_plain_words_why_the_file_was_not_shown(self):
        cases = {
            "missing": (lambda: None, "The scanner's file is not there, so there is nothing to show yet."),
            "half-written": (
                lambda: self.write(PERP_SCANNER_JSON.encode()[: len(PERP_SCANNER_JSON) // 2]),
                "The scanner's file was half-written or damaged when the page read it.",
            ),
            "too large": (
                self.write,
                "The scanner's file is larger than the 4 MB this page reads, so it was not read.",
            ),
            "without scan time": (
                lambda: self.write_changed(lambda body: body.pop("asof")),
                "The scanner's file has no scan time, required edge or list of routes, so nothing is shown.",
            ),
            "not a file": (lambda: self.path.mkdir(), "The page could not open the scanner's file."),
        }
        for name, (make, message) in cases.items():
            with self.subTest(name):
                if self.path.is_dir():
                    self.path.rmdir()
                self.path.unlink(missing_ok=True)
                # The fixture is about 19 KB, so a 1 KB limit stands in for a file over 4 MB.
                limit = 1024 if name == "too large" else server.PERP_SCANNER_MAX_BYTES
                make()
                with mock.patch.object(server, "PERP_SCANNER_MAX_BYTES", limit):
                    if name == "not a file":
                        with self.assertLogs("bot-page", "WARNING") as logs:
                            page = self.page()
                        self.assertEqual(len(logs.output), 1)
                        self.assertIn("perp scanner file not read", logs.output[0])
                    else:
                        page = self.page()
                self.assertIn(message, visible_text(page))
                self.assertIn("<h1>Perps XEMM Scanner</h1>", page)
                self.assertNotIn("<table", page)

    def test_route_serves_the_page_under_the_perps_xemm_tab(self):
        self.write()
        page = self.page()
        self.assertIn("<title>Perps XEMM Scanner · Hummingbot</title>", page)
        self.assertIn('<a href="/perps-xemm" aria-label="Perps XEMM" aria-current="page">', page)
        self.assertIn('<a href="/perps-xemm">&lsaquo; Back to Perps XEMM</a>', page)
        self.assertIn('<meta http-equiv="refresh" content="120">', page)


# The other perp runs' run-summary.json files as the review wrote them; hb1's runs 1 and 2 are in
# HB1_RUN_SUMMARIES. JELLYJELLY's summary says -0.067 and not final because the Binance short was
# still open when it was written.
PERP_RUN_SUMMARIES = {
    "perp-xemm-binance-okx-jellyjelly-1": {
        "schema": 1, "run_number": 2, "run_folder": "perp-xemm-binance-okx-jellyjelly-1", "container": "hb4",
        "settings": "conf_perp_xemm_jellyjelly_binance_okx", "style": "Perps XEMM", "pair": "JELLYJELLY",
        "venues": ["Binance", "OKX"], "start_utc": "2026-12-22T08:35:57Z", "end_utc": "2026-12-22T08:41:35Z",
        "duration": "5 min", "net_pnl_usd": -0.067, "volume_usd": 51.77, "fills": 4, "funding_usd": 0,
        "result": "Failed",
        "quote_note": "USDT and USDC counted as $1; net P&L not final because the Binance short is still open, "
        "fees and funding not read",
        "written_utc": "2026-12-22T08:55:00Z",
    },
    "perp-xemm-gate_io-okx-strn-1": {
        "schema": 1, "run_number": 3, "run_folder": "perp-xemm-gate_io-okx-strn-1", "container": "hb4",
        "settings": "conf_perp_xemm_strn_gate_io_okx", "style": "Perps XEMM", "pair": "STRN",
        "venues": ["Gate", "OKX"], "start_utc": "2026-12-22T16:50:23Z", "end_utc": "2026-12-22T16:52:08Z",
        "duration": "1 min", "net_pnl_usd": -0.1626, "volume_usd": 70.64, "fills": 4, "funding_usd": 0,
        "result": "Partial", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-22T16:58:00Z",
    },
    "perp-xemm-kucoin-okx-dos-1": {
        "schema": 1, "run_number": 1, "run_folder": "perp-xemm-kucoin-okx-dos-1", "container": "hb4",
        "settings": "conf_perp_xemm_dos_kucoin_okx", "style": "Perps XEMM", "pair": "DOS",
        "venues": ["KuCoin", "OKX"], "start_utc": "2026-12-22T08:06:52Z", "end_utc": "2026-12-22T08:16:09Z",
        "duration": "9 min", "net_pnl_usd": 0, "volume_usd": 0, "fills": 0, "funding_usd": 0,
        "result": "Failed", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-22T08:25:00Z",
    },
    "perp-xemm-bnb-grvt-lighter-3": {
        "schema": 1, "run_number": 3, "run_folder": "perp-xemm-bnb-grvt-lighter-3", "container": "hb1",
        "settings": "conf_perp_xemm_bnb_grvt_lighter", "style": "Perps XEMM", "pair": "BNB",
        "venues": ["GRVT", "Lighter"], "start_utc": "2026-12-14T04:58:38Z", "end_utc": "2026-12-14T06:03:40Z",
        "duration": "1 h 5 min", "net_pnl_usd": 0, "volume_usd": 0, "fills": 0, "funding_usd": 0,
        "result": "Untested", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-14T06:06:57Z",
    },
    "perp-xemm-bnb-grvt-lighter-4": {
        "schema": 1, "run_number": 4, "run_folder": "perp-xemm-bnb-grvt-lighter-4", "container": "hb1",
        "settings": "conf_perp_xemm_bnb_grvt_lighter", "style": "Perps XEMM", "pair": "BNB",
        "venues": ["GRVT", "Lighter"], "start_utc": "2026-12-16T05:34:21Z", "end_utc": "2026-12-16T08:50:01Z",
        "duration": "3 h 15 min", "net_pnl_usd": 0, "volume_usd": 0, "fills": 0, "funding_usd": 0,
        "result": "Untested", "quote_note": "USDT and USDC counted as $1", "written_utc": "2026-12-16T08:53:52Z",
    },
}
# The bots' perp trade files as the host holds them, by container and file name. Each fill is
# (timestamp ms, market, symbol, base, quote, side, order type, price, amount, fee in quote,
# order id, exchange trade id, position), price, amount and fee stored x 10^6 as Hummingbot does.
PERP_TRADE_FILES = {
    "hb4": {
        "conf_perp_xemm_jellyjelly_binance_okx.sqlite": [
            (1797928770000, "binance_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "SELL", "LIMIT_MAKER",
             24480, 720000000, 3525, "x-nbQe1H39SJYUT66334e9ad48bc3b07", "269234096", "OPEN"),
            (1797928770000, "okx_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "BUY", "MARKET",
             24400, 700000000, 8540, "93027a12dac34fBCBJYUT8f2021323db", "147308223", "OPEN"),
            (1797928773000, "okx_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "SELL", "MARKET",
             24380, 100000000, 1219, "93027a12dac34fBCSJYUT16ca9c4bb81", "147308225", "CLOSE"),
            (1797928773000, "okx_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "SELL", "MARKET",
             24370, 500000000, 6092, "93027a12dac34fBCSJYUT16ca9c4bb81", "147308226", "CLOSE"),
            (1797928784000, "okx_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "SELL", "MARKET",
             24350, 100000000, 1217, "93027a12dac34fBCSJYUTc0da2151ede", "147308246", "CLOSE"),
        ],
        # The close script that bought the Binance short back on Dec 22 at 10:29 UTC.
        "conf_perp_close_binance_jellyjelly_once.sqlite": [
            (1797935346000, "binance_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "BUY", "MARKET",
             25000, 7000000, 87, "x-nbQe1H39BJYUT6633671a0a6f2df47", "269280006", "CLOSE"),
            (1797935346000, "binance_perpetual", "JELLYJELLY-USDT", "JELLYJELLY", "USDT", "BUY", "MARKET",
             25010, 713000000, 8916, "x-nbQe1H39BJYUT6633671a0a6f2df47", "269280007", "CLOSE"),
        ],
        "conf_perp_close_binance_jellyjelly_plan_once.sqlite": [],
        "conf_perp_xemm_strn_gate_io_okx.sqlite": [
            (1797958308000, "gate_io_perpetual", "STRN-USDT", "STRN", "USDT", "BUY", "LIMIT_MAKER",
             45190, 390000000, 3524, "t-HBOTBSNUT6633bca4509a00f7bcb", "112235", "OPEN"),
            (1797958308000, "okx_perpetual", "STRN-USDT", "STRN", "USDT", "SELL", "MARKET",
             45390, 390000000, 8851, "93027a12dac34fBCSSNUT51ea3e76174", "6630595", "OPEN"),
            (1797958311000, "gate_io_perpetual", "STRN-USDT", "STRN", "USDT", "SELL", "MARKET",
             45000, 390000000, 8774, "t-HBOTSSNUT6633bca7343d60f7bcb", "112236", "CLOSE"),
            (1797958311000, "okx_perpetual", "STRN-USDT", "STRN", "USDT", "BUY", "MARKET",
             45540, 390000000, 8880, "93027a12dac34fBCBSNUTbf53f46891c", "6630623", "CLOSE"),
        ],
        "conf_perp_xemm_dos_kucoin_okx.sqlite": [],
    },
    "hb1": {
        "conf_perp_xemm_bnb_grvt_lighter.sqlite": [
            (1797136963000, "grvt_perpetual", "BNB-USDT", "BNB", "USDT", "SELL", "LIMIT_MAKER",
             453820000, 40000, -18, "10153029502571000240", "237001058-1", "OPEN"),
            (1797136964000, "lighter_perpetual", "BNB-USDC", "BNB", "USDC", "BUY", "MARKET",
             453760300, 40000, 0, "227092617655836", "43049564073", "OPEN"),
            (1797168907000, "grvt_perpetual", "BNB-USDT", "BNB", "USDT", "SELL", "LIMIT_MAKER",
             450750000, 40000, -18, "16379443022087476350", "237192568-1", "OPEN"),
            (1797168909000, "lighter_perpetual", "BNB-USDC", "BNB", "USDC", "BUY", "MARKET",
             450680900, 40000, 0, "132652317705572", "43050123561", "OPEN"),
            (1797168912000, "grvt_perpetual", "BNB-USDT", "BNB", "USDT", "BUY", "MARKET",
             450990000, 40000, 8117, "16379443022087492681", "237192593-1", "CLOSE"),
            (1797168912000, "lighter_perpetual", "BNB-USDC", "BNB", "USDC", "SELL", "MARKET",
             450341400, 40000, 0, "132652317709855", "43050123700", "CLOSE"),
        ],
        # Run 1's close-out files; the verify and read files beside them hold no fills.
        "conf_perp_close_both_grvt.sqlite": [
            (1797148806000, "grvt_perpetual", "BNB-USDT", "BNB", "USDT", "BUY", "MARKET",
             456850000, 40000, 8223, "14589606609328671604", "237072511-1", "CLOSE"),
        ],
        "conf_perp_close_both_lighter.sqlite": [
            (1797148874000, "lighter_perpetual", "BNB-USDC", "BNB", "USDC", "SELL", "MARKET",
             456273800, 40000, 0, "185477373523217", "43049770004", "CLOSE"),
        ],
        "conf_perp_close_verify_grvt.sqlite": [],
        "conf_perp_close_verify_lighter.sqlite": [],
    },
}
# Funding rows (timestamp, market, symbol, rate, amount); hb1 stores the time as milliseconds / 1e6.
PERP_FUNDING_ROWS = {
    ("hb1", "conf_perp_xemm_bnb_grvt_lighter.sqlite"): [
        (1797138, "lighter_perpetual", "BNB-USDC", 1.2e-05, -0.000218),
        (1797141.6, "lighter_perpetual", "BNB-USDC", 1.2e-05, -0.000218),
    ],
}
# Two of the main bot's early SOL test files from Dec 4 to 7, which no run summary names: the
# Evedex test sold 5.19 SOL on Hyperliquid against 1.7 bought on Evedex, and the GRVT test was
# never closed.
EARLY_SOL_FILES = {
    "conf_perp_xemm_sol_evedex.sqlite": [
        (1796615689000, "hyperliquid_perpetual", "SOL-USD", "SOL", "USD", "SELL", "LIMIT_MAKER",
         61380000, 1700000, 15025, "0x60f4c4366c598084a4966568ee625c5c", "925516720259331", "OPEN"),
        (1796624270000, "hyperliquid_perpetual", "SOL-USD", "SOL", "USD", "SELL", "LIMIT_MAKER",
         61971000, 1690000, 15081, "0x3375b2ebef08ead1fec0a30e0f80105d", "1053158299869540", "OPEN"),
        (1796624639000, "hyperliquid_perpetual", "SOL-USD", "SOL", "USD", "SELL", "LIMIT_MAKER",
         61771000, 1800000, 16011, "0x9a0161a4259f35f8b93c28b3a613d65b", "151759660427412", "OPEN"),
        (1796624640000, "evedex_perpetual", "SOL-USDT", "SOL", "USDT", "BUY", "MARKET",
         61790000, 1700000, 47269, "HBOTBSLUT66205456ccf884a9092bb8b",
         "00501:f12f7913810e4454a2047b24b1_2026-12-07T06:24:00.184Z_1.7_61.79", "OPEN"),
    ],
    "conf_perp_xemm_sol_grvt.sqlite": [
        (1796652336000, "hyperliquid_perpetual", "SOL-USD", "SOL", "USD", "SELL", "LIMIT_MAKER",
         60990000, 500000, 4391, "0x524af2789bcf4c20b6f203fcd37a1940", "221978787637563", "OPEN"),
        (1796652337000, "grvt_perpetual", "SOL-USDT", "SOL", "USDT", "BUY", "MARKET",
         61030000, 500000, 13731, "16967128604250981826", "233991714-1", "OPEN"),
    ],
}
PERP_BOOK_NOW = datetime(2026, 12, 25, 5, 5, tzinfo=timezone.utc)
# The owner bought the 720 JELLYJELLY short on Binance back by hand at 0.0250 on Dec 22 at 11:02 UTC,
# a fee of 0.009, instead of running the close script.
JELLYJELLY_MANUAL_CLOSE = {
    "connector": "binance_perpetual", "pair": "JELLYJELLY-USDT", "coin": "JELLYJELLY", "close_side": "BUY",
    "size": 720, "price": 0.025, "fee": 0.009, "verified_flat_utc": "2026-12-22T11:02:00Z",
    "source": "owner closed on Binance by hand",
}
PERP_TRADE_COLUMNS = [
    "Time", "Run", "Coin", "Maker → hedge", "Maker filled", "Hedge filled", "Seconds to hedge", "Left over",
    "Trading P&L", "Fees", "Funding", "Leftover P&L", "Real total", "Status",
]
PERP_OPEN_COLUMNS = [
    "Coin", "Run", "Exchange", "Long/Short", "Size", "Entry price", "Price now", "Value $", "P&L $", "P&L %",
    "Funding so far", "Leverage", "Distance to liquidation", "Open for", "Hedge status", "Last checked on exchange",
]


class PerpPositionsTest(unittest.TestCase):
    """Captain's ask: /perps-xemm/positions judges each recorded perp run's trade by its real total,
    netting each run's trade file with the close-script files by container, exchange and pair in time
    order, read only, and shows not available, never 0, for what only the exchange can tell."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.runs = self.base / "runs"
        self.roots = {}
        for container, files in PERP_TRADE_FILES.items():
            for name, fills in files.items():
                self.write_trades(container, name, fills, PERP_FUNDING_ROWS.get((container, name), ()))
        for folder_name, body in {**HB1_RUN_SUMMARIES, **PERP_RUN_SUMMARIES}.items():
            self.write_summary(folder_name, body)
        for name, value in (("RUNS_ROOT", self.runs), ("instance_root", self.roots.get)):
            patcher = mock.patch.object(server, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        server.RUN_SUMMARY_CACHE.clear()
        server.PERP_TRADE_CACHE.clear()
        server.PERP_MANUAL_CLOSE_CACHE.clear()

    def write_trades(self, container, name, fills, funding=()):
        path = self.roots.setdefault(container, self.base / container) / "data" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)
        connection = sqlite3.connect(path)
        for statement in TRADE_SCHEMA:
            connection.execute(statement)
        connection.executemany(
            "INSERT INTO TradeFill (timestamp, market, symbol, base_asset, quote_asset, trade_type, order_type,"
            " price, amount, trade_fee_in_quote, order_id, exchange_trade_id, position)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            fills,
        )
        connection.executemany(
            "INSERT INTO FundingPayment (timestamp, market, symbol, rate, amount) VALUES (?,?,?,?,?)", funding
        )
        connection.commit()
        connection.close()

    def write_summary(self, folder_name, body):
        path = self.runs / folder_name / "06-review" / "run-summary.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(body, indent=2), encoding="utf-8")

    def leave_jellyjelly_short_open(self):
        (self.roots["hb4"] / "data" / "conf_perp_close_binance_jellyjelly_once.sqlite").unlink()

    def write_manual_close(self, content):
        """The manual-close file beside the JELLYJELLY run's summary: a dict is written as JSON, bytes as given."""
        path = self.runs / "perp-xemm-binance-okx-jellyjelly-1" / "06-review" / "manual-close.json"
        path.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode("utf-8"))
        return path

    def book(self):
        return server.load_perp_book(PERP_BOOK_NOW)

    def page(self):
        return server.perp_positions_page(self.book()).decode()

    def trade(self, book, coin, run):
        return next(trade for trade in book["trades"] if trade["coin"] == coin and trade["runs"][0]["run"] == run)

    def test_jellyjelly_short_left_on_binance_is_closed_later_at_its_recomputed_real_total(self):
        # OKX bought 700 at 0.02440 and sold them at 0.02438 (100), 0.02437 (500) and 0.02435 (100):
        #   100 x -0.00002 + 500 x -0.00003 + 100 x -0.00005 = -0.022.
        # The close script bought Binance's 720 short from 0.02448 back at 0.02500 (7) and 0.02501 (713):
        #   7 x -0.00052 + 713 x -0.00053 = -0.00364 - 0.37789 = -0.38153.
        # Fees: run 0.003525 + 0.00854 + 0.001219 + 0.006092 + 0.001217 = 0.020593, close 0.000087 +
        # 0.008916 = 0.009003. Real total -0.022 - 0.38153 - 0.020593 - 0.009003 = -0.433126.
        jelly = self.trade(self.book(), "JELLYJELLY", 2)
        self.assertEqual(jelly["status"], "Closed later")
        self.assertEqual(jelly["trading"], Decimal("-0.022"))
        self.assertEqual(jelly["leftover_pnl"], Decimal("-0.38153"))
        self.assertEqual(jelly["fees"], Decimal("0.029596"))
        self.assertEqual(jelly["funding"], 0)
        self.assertEqual(jelly["total"], Decimal("-0.433126"))
        self.assertEqual(
            jelly["left"], [{"connector": "binance_perpetual", "qty": Decimal("-720"), "entry": Decimal("0.02448")}]
        )
        # The short stayed open after the run ended, when the bot no longer recorded funding.
        self.assertTrue(jelly["funding_gap"])
        self.assertEqual(self.book()["open"], [])

    def test_strn_nets_to_its_run_summary(self):
        # Gate bought 390 at 0.04519 and sold at 0.04500: -0.0741; OKX sold 390 at 0.04539 and bought
        # at 0.04554: -0.0585. Fees 0.003524 + 0.008851 + 0.008774 + 0.00888 = 0.030029.
        strn = self.trade(self.book(), "STRN", 3)
        self.assertEqual(strn["status"], "Closed")
        self.assertEqual(strn["trading"], Decimal("-0.1326"))
        self.assertEqual(strn["fees"], Decimal("0.030029"))
        self.assertEqual(strn["total"], Decimal("-0.162629"))
        summary = PERP_RUN_SUMMARIES["perp-xemm-gate_io-okx-strn-1"]["net_pnl_usd"]
        self.assertEqual(strn["total"].quantize(Decimal("0.0001")), Decimal(str(summary)))
        self.assertEqual(strn["left"], [])

    def test_bnb_runs_leave_nothing_open_and_each_close_counts_once(self):
        def bnb_runs():
            book = self.book()
            return book, self.trade(book, "BNB", 1), self.trade(book, "BNB", 2)

        for copied in (False, True):
            with self.subTest(close_fills_also_in_the_verify_files=copied):
                if copied:
                    for venue in ("grvt", "lighter"):
                        self.write_trades(
                            "hb1", f"conf_perp_close_verify_{venue}.sqlite",
                            PERP_TRADE_FILES["hb1"][f"conf_perp_close_both_{venue}.sqlite"],
                        )
                book, first, second = bnb_runs()
                self.assertEqual(book["open"], [])
                self.assertEqual(book["unmatched"], 0)
                # Run 1's hedge was closed by the close-out files at 4 PM Manila, run 2 by its own fills.
                self.assertEqual((first["status"], second["status"]), ("Closed later", "Closed"))
                self.assertEqual(first["total"], Decimal(str(HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"]["net_pnl_usd"])))
                self.assertEqual(
                    first["funding"], Decimal(str(HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter"]["funding_usd"]))
                )
                self.assertEqual(
                    second["total"], Decimal(str(HB1_RUN_SUMMARIES["perp-xemm-bnb-grvt-lighter-2"]["net_pnl_usd"]))
                )
                self.assertEqual([run["run"] for run in book["idle"] if run["container"] == "hb1"], [3, 4])

    def test_early_sol_files_without_a_run_summary_are_left_out(self):
        for name, fills in EARLY_SOL_FILES.items():
            self.write_trades("hummingbot", name, fills)
        # The main bot's own run summaries are Spot XEMM runs.
        for folder_name, body in SPOT_RUN_SUMMARIES.items():
            self.write_summary(folder_name, body)
        book = self.book()
        self.assertEqual(book["runs"], 7)
        self.assertEqual([trade["coin"] for trade in book["trades"]], ["STRN", "JELLYJELLY", "BNB", "BNB"])
        self.assertEqual(book["open"], [])
        text = visible_text(server.perp_positions_page(book))
        self.assertIn(
            "Tracking covers recorded perp runs only: trade files with no run summary, such as early tests, "
            "are left out.",
            text,
        )
        self.assertIn("Nothing is open.", text)

    def test_after_each_trade_lists_every_trade_newest_first(self):
        columns, rows = perp_table(self.page(), "pp-trades")
        self.assertEqual(columns, PERP_TRADE_COLUMNS)
        self.assertEqual(
            rows,
            [
                ["Dec 23 | 12:51 AM", "Run 3 | hb4", "STRN", "Gate → OKX", "390", "390", "under 1 s", "Nothing",
                 "−$0.1326", "−$0.0300", "None recorded", "None", "−$0.1626", "Closed"],
                ["Dec 22 | 4:39 PM", "Run 2 | hb4", "JELLYJELLY", "Binance → OKX", "720", "700", "under 1 s",
                 "720 short on Binance, $17.63 | Unhedged", "−$0.0220", "−$0.0296",
                 "None recorded | none on file after the run ended", "−$0.3815", "−$0.4331", "Closed later"],
                ["Dec 13 | 9:35 PM", "Run 2 | hb1", "BNB", "GRVT → Lighter", "0.04", "0.04", "2 s", "Nothing",
                 "−$0.0232", "−$0.0081", "None recorded", "None", "−$0.0313", "Closed"],
                ["Dec 13 | 12:42 PM", "Run 1 | hb1", "BNB", "GRVT → Lighter", "0.04", "0.04", "1 s",
                 "0.04 short on GRVT, $18.15 | 0.04 long on Lighter, $18.15 | Hedged", "$0.0000", "−$0.0082",
                 "−$0.0004", "−$0.0207", "−$0.0293", "Closed later"],
            ],
        )
        text = visible_text(self.page())
        self.assertIn("Recorded runs with no fills: hb1 run 3 (BNB), hb1 run 4 (BNB), hb4 run 1 (DOS).", text)
        # Only the tracking sentence says left out: no fill, close or funding row was set aside.
        self.assertEqual(text.count("left out"), 1)

    def test_tiles_result_by_coin_and_chart_add_up_the_closed_trades(self):
        page = self.page()
        # Trading after fees: STRN -0.162629, JELLYJELLY -0.042593, BNB run 2 -0.031279, run 1 +0.000018.
        # Leftover after fees: JELLYJELLY -0.390533, BNB run 1 -0.028883. Funding: BNB run 1 -0.000436.
        self.assertEqual(
            [section_text(page, label) for label in (
                "Trading profit after fees", "Funding", "Leftover positions P&amp;L", "Real total", "Unhedged now $"
            )],
            [
                "Trading profit after fees −$0.2365 Maker and hedge fills, after their fees",
                "Funding −$0.0004 Recorded by the bots while their runs were going",
                "Leftover positions P&L −$0.4194 Closing what was left open, after its fees",
                "Real total −$0.6563 The number to judge by",
                "Unhedged now $ $0.0000 Nothing open in the trade records; not confirmed on the exchange",
            ],
        )
        self.assertIn("The tiles count 4 closed trades from 7 recorded runs.", visible_text(page))
        self.assertEqual(
            section_text(page, "Open positions"),
            "Open positions Nothing is open. Every position from the recorded perp runs is closed in the trade "
            "records; this is not confirmed on the exchange.",
        )
        self.assertTrue(
            section_text(page, "Result by coin").endswith("BNB −$0.0606 STRN −$0.1626 JELLYJELLY −$0.4331")
        )
        chart = section_text(page, "Real total over time")
        self.assertIn("Now −$0.6563 after 4 closed trades", chart)
        dots = [html.unescape(title) for title in re.findall(r'class="pp-dot"[^>]*title="([^"]*)"', page)]
        self.assertEqual(
            dots,
            [
                "Dec 13, 4:01 PM · BNB Run 1 · hb1 · −$0.0293, total −$0.0293",
                "Dec 13, 9:35 PM · BNB Run 2 · hb1 · −$0.0313, total −$0.0606",
                "Dec 22, 6:29 PM · JELLYJELLY Run 2 · hb4 · −$0.4331, total −$0.4937",
                "Dec 23, 12:51 AM · STRN Run 3 · hb4 · −$0.1626, total −$0.6563",
            ],
        )

    def test_without_its_close_file_the_jellyjelly_short_shows_open_from_trade_records_only(self):
        (self.roots["hb4"] / "data" / "conf_perp_close_binance_jellyjelly_once.sqlite").unlink()
        page = self.page()
        columns, rows = perp_table(page, "pp-open")
        self.assertEqual(columns, PERP_OPEN_COLUMNS)
        # Open since the Binance fill on Dec 22 at 08:39:30 UTC, 68 h 25 min before PERP_BOOK_NOW.
        self.assertEqual(
            rows,
            [
                ["JELLYJELLY", "Run 2 | hb4", "Binance", "Short", "720", "$0.02448", "not available",
                 "$17.63 | at entry price", "not available", "not available",
                 "None recorded | none on file after the run ended", "not available", "not available", "2 d 20 h",
                 "Unhedged", "not available"],
                ["JELLYJELLY net", "Run 2 | hb4", "", "Short", "720", "", "", "$17.63 | not hedged, at entry price",
                 "", "", "", "", "", "", "Unhedged", ""],
            ],
        )
        text = visible_text(page)
        self.assertIn(
            "From trade records, not confirmed on the exchange. Price now, Leverage, Distance to liquidation and "
            "Last checked on exchange show not available until the page has a live reading from the exchange.",
            text,
        )
        _columns, trades = perp_table(page, "pp-trades")
        self.assertEqual(
            trades[1][7:],
            ["720 short on Binance, $17.63 | Unhedged", "−$0.0220", "−$0.0206",
             "None recorded | none on file after the run ended", "still open", "not available | until it closes",
             "Still open"],
        )
        self.assertEqual(
            section_text(page, "Unhedged now $"),
            "Unhedged now $ $17.63 From trade records, not confirmed on the exchange",
        )
        self.assertIn("The tiles count 3 closed trades from 7 recorded runs. 1 still open is left out until it closes.", text)

    def test_a_bot_whose_trade_file_cannot_be_read_is_named_and_left_out(self):
        (self.roots["hb1"] / "data" / "conf_perp_xemm_bnb_grvt_lighter.sqlite").write_bytes(b"not a database")
        with self.assertLogs("bot-page", "WARNING") as logs:
            book = self.book()
        self.assertEqual(logs.output, ["WARNING:bot-page:perp trade files not read for hb1: DatabaseError"])
        self.assertEqual([trade["coin"] for trade in book["trades"]], ["STRN", "JELLYJELLY"])
        text = visible_text(server.perp_positions_page(book))
        self.assertIn("The trade files of hb1 could not be read, so their runs are left out.", text)

    def test_a_manual_close_ends_the_open_jellyjelly_short_at_its_recomputed_real_total(self):
        # Intent (HUD-166): the owner's hand close of a position no trade file shows closing.
        # The 720 short was opened at 0.02448 and bought back at 0.02500: 720 x -0.00052 = -0.3744.
        # Fees: the run's 0.020593 (see the close-later test above) plus the close's 0.009 = 0.029593.
        # Real total: trading -0.022 - 0.020593 fees, leftover -0.3744 - 0.009, funding 0 = -0.425993.
        self.leave_jellyjelly_short_open()
        self.write_manual_close({"schema": 1, "closes": [JELLYJELLY_MANUAL_CLOSE]})
        book = self.book()
        jelly = self.trade(book, "JELLYJELLY", 2)
        self.assertEqual(jelly["status"], "Closed manually")
        self.assertEqual(jelly["leftover_pnl"], Decimal("-0.3744"))
        self.assertEqual(jelly["fees"], Decimal("0.029593"))
        self.assertEqual(jelly["total"], Decimal("-0.425993"))
        # Verified flat on Dec 22 at 11:02:00 UTC.
        self.assertEqual(jelly["end"], 1797937320000)
        self.assertEqual((book["open"], book["manual_unmatched"]), ([], 0))
        page = self.page()
        _columns, trades = perp_table(page, "pp-trades")
        self.assertEqual(
            trades[1],
            ["Dec 22 | 4:39 PM", "Run 2 | hb4", "JELLYJELLY", "Binance → OKX", "720", "700", "under 1 s",
             "720 short on Binance, $17.63 | Unhedged", "−$0.0220", "−$0.0296",
             "None recorded | none on file after the run ended", "−$0.3744", "−$0.4260", "Closed manually"],
        )
        text = visible_text(page)
        self.assertIn("The tiles count 4 closed trades from 7 recorded runs.", text)
        self.assertIn("Nothing is open.", text)
        self.assertIn("Closed manually: closed outside the bot; a missing close price or fee stays not available.", text)
        # The page shows the result, never the file's name or what its record says.
        for hidden in ("manual-close", "owner closed on Binance by hand"):
            self.assertNotIn(hidden, page)

    def test_a_manual_close_without_a_price_or_fee_keeps_its_result_not_available(self):
        # Intent (the project's standing rule): a value that cannot be read shows not available, never 0.
        self.leave_jellyjelly_short_open()
        counted = (
            "The tiles count 3 closed trades from 7 recorded runs. 1 closed manually without a close fill on "
            "file is left out until the close price is recorded."
        )
        for missing in ({"price": None}, {"fee": None}, {"price": None, "fee": None}):
            with self.subTest(missing=missing):
                self.write_manual_close({"schema": 1, "closes": [{**JELLYJELLY_MANUAL_CLOSE, **missing}]})
                book = self.book()
                jelly = self.trade(book, "JELLYJELLY", 2)
                self.assertEqual(jelly["status"], "Closed manually")
                self.assertIsNone(jelly["total"])
                self.assertIsNone(jelly["leftover_after_fees"])
                self.assertEqual(book["open"], [])
                page = self.page()
                _columns, trades = perp_table(page, "pp-trades")
                # Only the run's own fees of 0.020593 are known, so the row shows them and gives no total.
                self.assertEqual(
                    trades[1][8:],
                    ["−$0.0220", "−$0.0206 | closing fee not recorded",
                     "None recorded | none on file after the run ended", "not recorded",
                     "not available | close price not recorded", "Closed manually"],
                )
                self.assertIn(counted, visible_text(page))
                # STRN -0.162629, BNB run 2 -0.031279 and BNB run 1 -0.029301 add up to -0.223209.
                self.assertIn("Now −$0.2232 after 3 closed trades", section_text(page, "Real total over time"))

    def test_a_manual_close_of_part_of_the_short_leaves_the_rest_open(self):
        # 300 of the 720 bought back at 0.0250: 300 x -0.00052 = -0.156; 420 stay short at 0.02448.
        self.leave_jellyjelly_short_open()
        self.write_manual_close({"schema": 1, "closes": [{**JELLYJELLY_MANUAL_CLOSE, "size": 300, "fee": 0.004}]})
        book = self.book()
        jelly = self.trade(book, "JELLYJELLY", 2)
        self.assertEqual(jelly["status"], "Still open")
        self.assertEqual(jelly["leftover_pnl"], Decimal("-0.156"))
        self.assertEqual(jelly["close_fees"], Decimal("0.004"))
        self.assertIsNone(jelly["total"])
        (group,) = book["open"]
        (leg,) = group["legs"]
        self.assertEqual(
            (leg["connector"], leg["qty"], leg["entry"]),
            ("binance_perpetual", Decimal("-420"), Decimal("0.02448")),
        )
        _columns, rows = perp_table(self.page(), "pp-open")
        self.assertEqual(rows[0][:6], ["JELLYJELLY", "Run 2 | hb4", "Binance", "Short", "420", "$0.02448"])

    def test_a_manual_close_that_matches_no_open_leg_leaves_the_short_open(self):
        # A buy on OKX (which holds nothing), a SELL on Binance (the short's own side) and another coin.
        self.leave_jellyjelly_short_open()
        for wrong in ({"connector": "okx_perpetual"}, {"close_side": "SELL"}, {"coin": "STRN", "pair": "STRN-USDT"}):
            with self.subTest(wrong=wrong):
                self.write_manual_close({"schema": 1, "closes": [{**JELLYJELLY_MANUAL_CLOSE, **wrong}]})
                book = self.book()
                self.assertEqual(self.trade(book, "JELLYJELLY", 2)["status"], "Still open")
                self.assertEqual(
                    [(group["coin"], group["legs"][0]["qty"]) for group in book["open"]],
                    [("JELLYJELLY", Decimal("-720"))],
                )
                self.assertEqual(book["manual_unmatched"], 1)

    def test_a_manual_close_file_that_cannot_be_read_is_skipped_and_the_short_stays_open(self):
        # Intent (the project's standing rule): a missing, partial or bad file never breaks the page.
        self.leave_jellyjelly_short_open()
        good = JELLYJELLY_MANUAL_CLOSE
        bad_files = {
            "not json": b"not json",
            "another schema": {"schema": 2, "closes": [good]},
            "closes not a list": {"schema": 1, "closes": good},
            "record not an object": {"schema": 1, "closes": ["JELLYJELLY"]},
            "no verified flat time": {"schema": 1, "closes": [{**good, "verified_flat_utc": None}]},
            "time without a zone": {"schema": 1, "closes": [{**good, "verified_flat_utc": "2026-12-22T11:02:00"}]},
            "blank coin": {"schema": 1, "closes": [{**good, "coin": " "}]},
            "side neither buy nor sell": {"schema": 1, "closes": [{**good, "close_side": "HOLD"}]},
            "price of 0": {"schema": 1, "closes": [{**good, "price": 0}]},
            "negative fee": {"schema": 1, "closes": [{**good, "fee": -0.009}]},
            "size of 0": {"schema": 1, "closes": [{**good, "size": 0}]},
            "price as text": {"schema": 1, "closes": [{**good, "price": "0.025"}]},
            "one bad record spoils the good one": {"schema": 1, "closes": [good, {**good, "fee": True}]},
            "over 64 KB": {"schema": 1, "closes": [{**good, "source": "x" * 70_000}]},
        }
        for name, content in bad_files.items():
            with self.subTest(name):
                server.PERP_MANUAL_CLOSE_CACHE.clear()
                self.write_manual_close(content)
                with self.assertLogs("bot-page", "WARNING") as logs:
                    book = self.book()
                (line,) = logs.output
                self.assertTrue(
                    line.startswith("WARNING:bot-page:perp manual close skipped (perp-xemm-binance-okx-jellyjelly-1): "),
                    line,
                )
                self.assertNotIn("owner closed", line)
                self.assertEqual(self.trade(book, "JELLYJELLY", 2)["status"], "Still open")
                self.assertEqual([group["coin"] for group in book["open"]], ["JELLYJELLY"])
                self.assertIn("Open positions", visible_text(server.perp_positions_page(book)))

    def test_a_manual_close_file_is_read_again_when_it_changes(self):
        self.leave_jellyjelly_short_open()
        path = self.write_manual_close({"schema": 1, "closes": [{**JELLYJELLY_MANUAL_CLOSE, "close_side": "SELL"}]})
        self.assertEqual(self.trade(self.book(), "JELLYJELLY", 2)["status"], "Still open")
        # The same file with its mistake corrected, which changes its size, is read at the next load.
        path.write_text(json.dumps({"schema": 1, "closes": [JELLYJELLY_MANUAL_CLOSE]}, indent=2), encoding="utf-8")
        self.assertEqual(self.trade(self.book(), "JELLYJELLY", 2)["status"], "Closed manually")
        # Removing it puts the short back open.
        path.unlink()
        self.assertEqual(self.trade(self.book(), "JELLYJELLY", 2)["status"], "Still open")

    def test_page_is_display_only_and_names_no_folder_or_file(self):
        page = self.page()
        for marker in ("<button", "<form", "<input", 'method="post"'):
            self.assertNotIn(marker, page)
        for name in (str(self.base), ".sqlite", "conf_perp", "/var/lib", "run-summary", "06-review"):
            self.assertNotIn(name, page)

    def test_route_serves_the_page_under_the_perps_xemm_tab(self):
        sent = []
        direct_handler(server.PERP_POSITIONS_PATH, sent.append).do_GET()
        page = sent[0].decode()
        self.assertIn("<title>Profit and positions · Hummingbot</title>", page)
        self.assertIn("<h1>Profit and positions</h1>", page)
        self.assertIn('<a href="/perps-xemm" aria-label="Perps XEMM" aria-current="page">', page)
        self.assertIn('<a href="/perps-xemm">&lsaquo; Back to Perps XEMM</a>', page)
        self.assertIn('<meta http-equiv="refresh" content="600">', page)


class DashboardAndTypePagesTest(unittest.TestCase):
    """HUD-80: stats-only Dashboard and one page per bot type with named tabs."""

    def setUp(self):
        server.reset_page_cache()
        self.addCleanup(server.reset_page_cache)

    def test_dashboard_shows_the_balance_cards_and_the_bots_rows(self):
        accounts = dashboard_accounts()
        inventory = server.parse_inventory(tracker_file())
        rows = [
            make_row(
                "hb1", phase="Live Run Test", style="Perps XEMM", script="a.py",
                legs=(("Binance", "binance", "BTC-USDT"), ("GRVT", "grvt_perpetual", "BTC-USDT")),
                trading=summary_trading(Decimal("0.25")),
            ),
            make_row(
                "hb2", phase="Live Run Test", style="Spot XEMM", script="b.py",
                legs=(("Binance", "binance", "BTC-USDT"),),
                trading=summary_trading(Decimal("0.10")),
            ),
            make_row("hb4", style="Unlabeled", note="bot program not started"),
        ]
        dash = parse_dashboard(server.page(
            rows, accounts, built_at=time.monotonic(), inventory=inventory, now=TRACKER_NOW))

        self.assertEqual(dash.cards, 0)
        self.assertFalse(dash.standby)
        cards = {tile["aria"]: tile for tile in dash.dash_tiles}
        # Start Balance: $6,322.17 of current balances less Spot XEMM's $2.00 Real total.
        self.assertEqual(clean(cards["Start balance"]["label"]), "Start Balance")
        self.assertEqual(clean(cards["Start balance"]["value"]), "$6,320.17")
        # Start Balance card captain's ask (27 Dec): the card shows its figure alone, without the
        # Current balance and BTC Spot / Spot XEMM lines under it.
        self.assertEqual(cards["Start balance"]["splits"], [])
        # Current Balances opens the Accounts page.
        self.assertEqual(clean(cards["Current balances"]["label"]), "Current Balances Accounts \u203a")
        self.assertEqual(clean(cards["Current balances"]["value"]), "$6,322.17")
        self.assertEqual(cards["Current balances"]["href"], "/accounts")
        self.assertEqual(
            [clean(part) for part in cards["Current balances"]["splits"]],
            ["Spot $847.60 \u00b7 Perps $711.04", "Vault $4,763.53 \u00b7 3 accounts"],
        )
        # Current P&L: the two profit-making strategies together, in USDT and percent.
        self.assertEqual(clean(cards["Current P&L"]["label"]), "Current P&L")
        self.assertEqual(clean(cards["Current P&L"]["value"]), "+$2.00")
        self.assertEqual(
            [clean(part) for part in cards["Current P&L"]["splits"]],
            ["+0.03% of Start Balance", "BTC Spot + Spot XEMM"],
        )
        # The Accounts page reports the same total and count.
        accounts_shell = parse_shell(server.accounts_page(accounts, ""))
        self.assertEqual(accounts_shell.total_value, "$6,322.17")
        self.assertEqual(str(len(accounts_shell.accounts)), "3")

        # Bots: one row per connected type; the three empty types are left out.
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        self.assertEqual([clean(row["name"]) for row in bots["rows"]], ["Perps XEMM", "Spot XEMM"])
        self.assertEqual([row["href"] for row in bots["rows"]], ["/perps-xemm", "/spot-xemm"])
        perps, spot = bots["rows"]
        self.assertEqual(clean(perps["meta"][0]), "1 bot")
        self.assertEqual(
            [(clean(link["text"]), link["href"]) for link in perps["links"]],
            [("Scanner \u203a", "/perps-xemm/scanner"), ("Profit and positions \u203a", "/perps-xemm/positions")],
        )
        # 847.60 + 711.04 = $1,558.64; less the $0.25 P&L leaves $1,558.39, so +0.02%.
        self.assertEqual(
            [clean(cell["text"]) for cell in perps["cells"][1:]],
            ["$1,558.39", "$1,558.64", "+$0.25"],
        )
        self.assertEqual(clean(perps["meta"][1]), "+0.02% of Start Balance")
        self.assertEqual(
            [(clean(link["text"]), link["href"]) for link in spot["links"]],
            [
                ("Scanner \u203a", "/spot-xemm/scanner"),
                ("Leftovers \u203a", "/spot-xemm/leftovers"),
                ("Runs \u203a", "/spot-xemm/runs"),
            ],
        )
        self.assertEqual(clean(spot["note"]), "All runs: trading +$5.00 \u00b7 leftover \u2212$3.00")
        # The Spot XEMM row's balances are the tracker Real total's Binance account alone.
        self.assertEqual(
            [clean(cell["text"]) for cell in spot["cells"][1:]],
            ["$845.60", "$847.60", "+$2.00"],
        )
        self.assertEqual(clean(spot["meta"][1]), "+0.24% of Start Balance")
        # The strip keeps the standby bot, and no per-type P&L tiles remain.
        self.assertIn("Unlabeled \u00b7 1 bot on standby: hb4", clean(dash.strip["text"]))
        self.assertNotIn('class="pnl-tile"', server.page(rows, accounts).decode())

    def test_dashboard_shows_loading_until_accounts_snapshot_exists(self):
        dash = parse_dashboard(server.page(DASHBOARD_ROWS, None))
        cards = {tile["aria"]: tile for tile in dash.dash_tiles}
        self.assertEqual(clean(cards["Start balance"]["value"]), "Loading")
        self.assertEqual(clean(cards["Current balances"]["value"]), "Loading")
        self.assertEqual(clean(cards["Current P&L"]["value"]), "Loading")
        self.assertEqual(clean(cards["Start balance"]["splits"][0]), "Spot XEMM tracker not available")
        self.assertEqual(cards["Current balances"]["href"], "/accounts")
        # The Bots rows keep their types, bot counts and P&L while every balance loads.
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        self.assertEqual([clean(row["name"]) for row in bots["rows"]], ["Perps XEMM", "Spot XEMM"])
        self.assertEqual([clean(row["meta"][0]) for row in bots["rows"]], ["1 bot", "3 bots"])
        for row in bots["rows"]:
            with self.subTest(row=clean(row["name"])):
                self.assertEqual([clean(cell["text"]) for cell in row["cells"][1:3]], ["Loading", "Loading"])

    def test_unlabeled_strip_appears_only_when_an_untyped_bot_exists(self):
        typed = [row for row in DASHBOARD_ROWS if row["bot"] != "hb4"]
        dash = parse_dashboard(server.page(typed, []))
        self.assertIsNone(dash.strip)

    def test_each_type_page_shows_its_bots_header_pnl_and_standby_names(self):
        rows = DASHBOARD_ROWS
        perps_html = server.type_page("perps-xemm", rows, "")
        perps = parse_type("perps-xemm", rows)
        perps_shell = parse_shell(perps_html)
        self.assertEqual([card["container"] for card in perps.cards], ["hb1"])
        self.assertEqual(perps.standby_names, [])
        self.assertEqual(clean(perps_shell.heading), "Perps XEMM")
        self.assertEqual(
            [(item["href"], item["label"], item["current"], item["has_svg"]) for item in perps_shell.nav],
            expected_nav("Bots"),
        )

        spot = parse_type("spot-xemm", rows)
        spot_shell = parse_shell(server.type_page("spot-xemm", rows, ""))
        self.assertEqual(
            [card["container"] for card in spot.cards],
            ["hb2", "hb3", "hummingbot"],
        )
        self.assertEqual(clean(spot_shell.heading), "Spot XEMM")
        self.assertEqual(
            [(item["href"], item["label"], item["current"]) for item in spot_shell.tabs],
            expected_tabs("spot-xemm"),
        )

        for slug, name in (
            ("arbitrage", "Arbitrage"),
            ("market-making", "Market Making"),
            ("perps-directional", "Perps Directional"),
            ("btc-spot-directional", "BTC Spot Directional"),
        ):
            with self.subTest(slug=slug):
                parser = parse_type(slug, rows)
                markup = server.type_page(slug, rows, "")
                shell = parse_shell(markup)
                self.assertEqual(parser.cards, [])
                self.assertEqual(parser.standby_names, [])
                self.assertEqual(clean(shell.heading), name)
                self.assertEqual(clean(shell.summary), "0 bots \u00b7 P&L \u2014")
                self.assertIn(WALLET, markup.decode())
                self.assertIn("No bot carries this type", clean(shell.empty_type))
                self.assertIn(server.LABELS_PATH.as_posix(), shell.empty_type)
                self.assertTrue(any(tab["current"] and tab["href"] == f"/{slug}" for tab in shell.tabs))

        unlabeled = parse_type("unlabeled", rows)
        unlabeled_shell = parse_shell(server.type_page("unlabeled", rows, ""))
        self.assertEqual(unlabeled.cards, [])
        self.assertEqual(unlabeled.standby_names, ["hb4"])
        self.assertEqual(clean(unlabeled_shell.heading), "Unlabeled")
        self.assertTrue(unlabeled_shell.nav[1]["current"])
        self.assertFalse(any(tab["current"] for tab in unlabeled_shell.tabs))

    def test_spot_and_perps_xemm_headers_keep_no_bot_count_pnl_or_wallet_line(self):
        """The owner's ask: remove the bot count with P&L and the wallet line from Spot XEMM and
        Perps XEMM, keeping the page's age and any load warning."""
        problem = "Bot data could not be refreshed."
        for slug, name in (("spot-xemm", "Spot XEMM"), ("perps-xemm", "Perps XEMM")):
            with self.subTest(slug=slug):
                page = server.type_page(slug, DASHBOARD_ROWS, problem, built_at=time.monotonic() - 90).decode()
                header = page[page.index('<header class="head">'):page.index("</header>")]
                self.assertEqual(
                    visible_text(header),
                    f"{name} Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes. "
                    "Updated 1 min ago",
                )
                self.assertIn(f"</header><p class='problem'>{problem}</p>", page)
                self.assertNotIn(WALLET, page)

    def test_each_type_lists_only_its_own_standby_bots(self):
        rows = [
            make_row("hb1", style="Perps XEMM", script="perp.py"),
            make_row("hb2", style="Spot XEMM", note="bot program not started"),
            make_row("hb4", style="Unlabeled", note="bot program not started"),
        ]
        spot = parse_type("spot-xemm", rows)
        self.assertEqual(spot.standby_names, [])
        self.assertEqual([card["container"] for card in spot.cards], ["hb2"])
        self.assertEqual(parse_type("perps-xemm", rows).standby_names, [])
        self.assertEqual(parse_type("unlabeled", rows).standby_names, ["hb4"])

    def test_pnl_sums_latest_run_and_skips_counts_unread_runs(self):
        rows = [
            make_row("hb1", style="Perps XEMM", script="a.py", trading=summary_trading(Decimal("0.2500"))),
            make_row(
                "hb5", style="Perps XEMM", script="b.py",
                trading={"state": "summary", "run": 2, "pnl": None},
            ),
            make_row(
                "hb6", style="Perps XEMM", script="c.py",
                trading={"state": "unavailable", "excluded": 0},
            ),
            make_row(
                "hb7", style="Perps XEMM", script="d.py",
                trading={"state": "empty", "excluded": 0},
            ),
            make_row("hb2", style="Spot XEMM", script="e.py", trading=summary_trading(Decimal("-0.0152"))),
            make_row("hb3", style="Spot XEMM", script="f.py", trading=summary_trading(Decimal("0.4898"))),
            make_row("hb8", style="Spot XEMM", script="g.py", trading=summary_trading(Decimal("0.0100"))),
            make_row(
                "hb9", style="Spot XEMM", script="h.py",
                trading={"state": "summary", "run": 3, "pnl": None},
            ),
            make_row("hb10", style="Arbitrage", script="i.py", trading=summary_trading(Decimal("0.1000"))),
            make_row(
                "hb11", style="Arbitrage", script="j.py",
                trading={"state": "summary", "run": 4, "pnl": None},
            ),
        ]
        dash = parse_dashboard(server.page(rows, []))
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        perps, spot, arbitrage = bots["rows"]
        # Each row sums its own type's latest readable runs and names the ones left out.
        self.assertEqual(clean(perps["meta"][0]), "4 bots")
        self.assertEqual(clean(perps["note"]), "2 runs not read, left out")
        self.assertEqual([clean(cell["text"]) for cell in perps["cells"][1:]], [
            "\u2212$0.2500", "$0.0000", "+$0.25",
        ])
        self.assertEqual(perps["meta"][1:], [])
        self.assertEqual(clean(spot["meta"][0]), "4 bots")
        self.assertEqual(clean(spot["note"]), "Leftover tracker numbers not available")
        self.assertEqual([clean(cell["text"]) for cell in spot["cells"][1:]], ["\u2014", "$0.0000", "\u2014"])
        self.assertEqual(clean(arbitrage["meta"][0]), "2 bots")
        self.assertEqual(clean(arbitrage["note"]), "1 run not read, left out")
        self.assertEqual([clean(cell["text"]) for cell in arbitrage["cells"][1:]], [
            "\u2212$0.1000", "$0.0000", "+$0.10",
        ])
        self.assertEqual(server.pnl_sum(server.rows_for_type(rows, "spot-xemm")), (Decimal("0.4846"), 1))

        arbitrage_shell = parse_shell(server.type_page("arbitrage", rows, ""))
        self.assertEqual(clean(arbitrage_shell.summary), "2 bots \u00b7 P&L +$0.1000")
        self.assertEqual(clean(arbitrage_shell.type_skip), "1 run not read, left out")
        # Spot and Perps XEMM drop the P&L line but keep the warning that runs were not read.
        perps_shell = parse_shell(server.type_page("perps-xemm", rows, ""))
        self.assertEqual(clean(perps_shell.type_skip), "2 runs not read, left out")
        spot_shell = parse_shell(server.type_page("spot-xemm", rows, ""))
        self.assertEqual(clean(spot_shell.type_skip), "1 run not read, left out")

    def test_style_matching_ignores_case_and_directional_reads_perps_directional(self):
        cases = {
            "Perps XEMM": "perps-xemm",
            "perps xemm": "perps-xemm",
            "Spot XEMM": "spot-xemm",
            "spot xemm": "spot-xemm",
            "Arbitrage": "arbitrage",
            "Market making": "market-making",
            "MARKET MAKING": "market-making",
            "Directional": "perps-directional",
            "Perps Directional": "perps-directional",
            "BTC Spot Directional": "btc-spot-directional",
            "btc spot directional": "btc-spot-directional",
            "Spot Directional": "unlabeled",
            "XEMM": "unlabeled",
            "Unlabeled": "unlabeled",
            "": "unlabeled",
            "Something else": "unlabeled",
            None: "unlabeled",
        }
        for style, expected in cases.items():
            with self.subTest(style=style):
                self.assertEqual(server.bot_type(style), expected)

        with tempfile.TemporaryDirectory() as folder:
            labels = Path(folder) / "bot-labels.yml"
            labels.write_text(
                "hb1:\n  phase: Live Run Test\n  style: perps xemm\n"
                "hb2:\n  phase: Live Run Test\n  style: DIRECTIONAL\n"
                "hb3:\n  phase: Live Run Test\n  style: spot xemm\n"
                "hb5:\n  phase: Live Run Test\n  style: BTC  SPOT directional\n",
                encoding="utf-8",
            )
            with mock.patch.object(server, "LABELS_PATH", labels):
                loaded = server.load_labels()
        self.assertEqual(loaded["hb1"]["style"], "Perps XEMM")
        self.assertEqual(loaded["hb2"]["style"], "Directional")
        self.assertEqual(loaded["hb3"]["style"], "Spot XEMM")
        self.assertEqual(server.bot_type(server.label_for("hb1", loaded)[1]), "perps-xemm")
        self.assertEqual(server.bot_type(server.label_for("hb2", loaded)[1]), "perps-directional")
        self.assertEqual(server.bot_type(server.label_for("hb3", loaded)[1]), "spot-xemm")
        self.assertEqual(loaded["hb5"]["style"], "BTC Spot Directional")
        self.assertEqual(server.bot_type(server.label_for("hb5", loaded)[1]), "btc-spot-directional")

    def test_btc_spot_directional_bot_gets_its_page_and_dashboard_tile(self):
        # HUD-92: a BTC Spot Directional bot leaves Unlabeled for its own tab, page and row.
        btc = make_row(
            "hb5", phase="Live Run Test", style="BTC Spot Directional",
            legs=[("Binance", "binance", "BTC-USDT")], script="btc_spot_directional.py",
            trading=summary_trading(Decimal("1.2340"), run=2),
        )
        rows = DASHBOARD_ROWS + [btc]

        dash = parse_dashboard(server.page(rows, dashboard_accounts()))
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        row = bots["rows"][-1]
        self.assertEqual((row["href"], clean(row["name"])), ("/btc-spot-directional", "BTC Spot Directional"))
        self.assertEqual(clean(row["meta"][0]), "1 bot")
        self.assertEqual(clean(row["cells"][3]["text"]), "+$1.23")
        self.assertIn("Unlabeled \u00b7 1 bot on standby: hb4", clean(dash.strip["text"]))

        seen = []
        handler = direct_handler("/btc-spot-directional", lambda payload: seen.append(payload.decode()))
        server.PAGE_STATE["dashboard"]["rows"] = rows
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        with mock.patch.object(server, "schedule_page_refresh"), \
                mock.patch.object(server, "build_rows", side_effect=AssertionError("sync")):
            handler.do_GET()
        shell = parse_shell(seen[-1])
        self.assertEqual(clean(shell.heading), "BTC Spot Directional")
        self.assertEqual(clean(shell.summary), "1 bot \u00b7 P&L +$1.23")
        self.assertTrue(shell.nav[1]["current"])
        self.assertEqual(
            [(tab["href"], tab["label"], tab["current"]) for tab in shell.tabs],
            expected_tabs("btc-spot-directional"),
        )
        parser = PageParser()
        parser.feed(seen[-1])
        self.assertEqual([card["container"] for card in parser.cards], ["hb5"])
        self.assertEqual(clean(parser.cards[0]["title"]), "BTC Spot Directional")
        self.assertEqual(parse_type("unlabeled", rows).cards, [])

    def test_navigation_is_one_bots_rail_icon_with_named_tabs(self):
        page_html = server.type_page("spot-xemm", DASHBOARD_ROWS, "")
        shell = parse_shell(page_html)
        self.assertEqual(
            [(item["href"], item["label"], item["current"], item["has_svg"]) for item in shell.nav],
            expected_nav("Bots"),
        )
        self.assertEqual(
            [(item["href"], item["label"], item["current"]) for item in shell.tabs],
            expected_tabs("spot-xemm"),
        )
        dash_shell = parse_shell(server.page(DASHBOARD_ROWS, []))
        self.assertFalse(any(item["current"] for item in dash_shell.nav if item["label"] == "Bots"))
        self.assertEqual(dash_shell.tabs, [])
        unlabeled_shell = parse_shell(server.type_page("unlabeled", DASHBOARD_ROWS, ""))
        self.assertTrue(unlabeled_shell.nav[1]["current"])
        self.assertFalse(any(tab["current"] for tab in unlabeled_shell.tabs))

    def test_handler_serves_each_type_page_and_unlabeled_from_the_snapshot(self):
        seen = []
        handler = direct_handler("/", lambda payload: seen.append(payload.decode()))
        server.PAGE_STATE["dashboard"]["rows"] = DASHBOARD_ROWS
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        expected = [
            ("/perps-xemm", "Perps XEMM", ["hb1"]),
            ("/spot-xemm", "Spot XEMM", ["hb2", "hb3", "hummingbot"]),
            ("/arbitrage", "Arbitrage", []),
            ("/market-making", "Market Making", []),
            ("/perps-directional", "Perps Directional", []),
            ("/btc-spot-directional", "BTC Spot Directional", []),
            ("/unlabeled", "Unlabeled", []),
        ]
        for path, name, containers in expected:
            with self.subTest(path=path):
                seen.clear()
                handler.path = path
                with mock.patch.object(server, "schedule_page_refresh") as schedule, \
                        mock.patch.object(server, "build_rows", side_effect=AssertionError("sync")), \
                        mock.patch.object(server, "build_accounts", side_effect=AssertionError("sync")):
                    handler.do_GET()
                self.assertEqual([call.args[0] for call in schedule.call_args_list], ["dashboard"])
                shell = parse_shell(seen[-1])
                self.assertEqual(clean(shell.heading), name)
                parser = PageParser()
                parser.feed(seen[-1])
                self.assertEqual([card["container"] for card in parser.cards], containers)

    def test_type_page_first_visit_loads_with_rail_and_named_tabs(self):
        seen = []
        handler = direct_handler("/arbitrage", lambda payload: seen.append(payload.decode()))
        with mock.patch.object(server, "schedule_page_refresh") as schedule,                 mock.patch.object(server, "build_rows", side_effect=AssertionError("sync")),                 mock.patch.object(server, "build_accounts", side_effect=AssertionError("sync")):
            handler.do_GET()
        self.assertEqual([call.args[0] for call in schedule.call_args_list], ["dashboard"])
        shell = parse_shell(seen[-1])
        self.assertEqual(shell.heading, "Arbitrage")
        self.assertTrue(shell.nav[1]["current"])
        self.assertEqual(
            [(tab["href"], tab["label"], tab["current"]) for tab in shell.tabs],
            expected_tabs("arbitrage"),
        )

    def test_dashboard_visit_schedules_its_three_refreshes_and_shows_loading(self):
        seen = []
        handler = direct_handler("/", lambda payload: seen.append(payload.decode()))
        server.PAGE_STATE["dashboard"]["rows"] = DASHBOARD_ROWS
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        server.PAGE_STATE["accounts"]["accounts"] = None
        server.PAGE_STATE["accounts"]["problem"] = ""
        server.PAGE_STATE["accounts"]["built_at"] = None
        with mock.patch.object(server, "schedule_page_refresh") as schedule, \
                mock.patch.object(server, "build_rows", side_effect=AssertionError("sync")), \
                mock.patch.object(server, "build_accounts", side_effect=AssertionError("sync")), \
                mock.patch.object(server, "build_dry_runs", side_effect=AssertionError("sync")):
            handler.do_GET()
        # The Dashboard rows captain's ask reuses the Dry Runs snapshot for its paper row.
        self.assertEqual(
            sorted(call.args[0] for call in schedule.call_args_list),
            ["accounts", "dashboard", "dryruns"],
        )
        dash = parse_dashboard(seen[-1])
        self.assertEqual(dash.cards, 0)
        cards = {tile["aria"]: tile for tile in dash.dash_tiles}
        self.assertEqual(clean(cards["Start balance"]["value"]), "Loading")
        self.assertEqual(clean(cards["Current balances"]["value"]), "Loading")
        self.assertEqual(clean(cards["Current P&L"]["value"]), "Loading")
        (bots,) = [table for table in dash.tables if "dry-table" not in table["cls"]]
        self.assertEqual([clean(row["meta"][0]) for row in bots["rows"]], ["1 bot", "3 bots"])

class NotesTasksTest(unittest.TestCase):
    """HUD-87: Notes and Tasks pages, data/notes.db and its backup, and the write guard."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.db_path = self.folder / "data" / "notes.db"
        patcher = mock.patch.object(server, "NOTES_DB_PATH", self.db_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        server._NOTES_DB_READY.clear()
        self.addCleanup(server._NOTES_DB_READY.clear)

    def test_rail_has_six_items_behind_a_divider_on_every_page_and_phone_bar(self):
        pages = {
            "dashboard": (server.page([], []), "Dashboard"),
            "bots": (server.type_page("spot-xemm", [], ""), "Bots"),
            "scanner": (server.scanner_page({}), "Dry Runs"),
            "session breakout": (server.dry_run_page("session-breakout", {}), "Dry Runs"),
            "squeeze breakout": (server.dry_run_page("squeeze-breakout", {}), "Dry Runs"),
            "amd po3": (server.dry_run_page("amd-po3", {}), "Dry Runs"),
            "adaptive volatility trend": (server.dry_run_page("adaptive-volatility-trend", {}), "Dry Runs"),
            "kalman supertrend": (server.dry_run_page("kalman-supertrend", {}), "Dry Runs"),
            "accounts": (server.accounts_page([], ""), "Accounts"),
            "notes": (server.notes_page(), "Notes"),
            "tasks": (server.tasks_page(), "Tasks"),
        }
        for name, (payload, current_label) in pages.items():
            with self.subTest(page=name):
                html = payload.decode()
                shell = parse_shell(payload)
                self.assertEqual(
                    [(item["href"], item["label"], item["current"], item["has_svg"]) for item in shell.nav],
                    expected_nav(current_label),
                )
                self.assertTrue(all(item["title"] for item in shell.nav))
                # Dry Runs sits right after Bots, and the divider still comes before Notes.
                self.assertEqual(
                    shell.rail_sequence,
                    [
                        "a:/", "a:/perps-xemm", "a:/dry-runs/scanner", "a:/accounts",
                        "divider", "a:/notes", "a:/tasks",
                    ],
                )
                # The same rail is the phone top bar.
                self.assertIn("@media (max-width: 720px)", html)
                self.assertIn(".rail-divider", html)
        notes_html = server.notes_page().decode()
        tasks_html = server.tasks_page().decode()
        self.assertIn('M6 3h9l4 4v14H6z', notes_html)
        self.assertIn('M7.5 10l1.5 1.5L12 8.5', tasks_html)

    def test_notes_and_tasks_pages_do_not_meta_refresh_and_keep_sign_in_off(self):
        notes_html = server.notes_page().decode()
        tasks_html = server.tasks_page().decode()
        for html in (notes_html, tasks_html):
            self.assertNotIn('http-equiv="refresh"', html)
            self.assertIn("/notes", html)
            self.assertIn("/tasks", html)
        self.assertIn("Search notes", notes_html)
        self.assertIn("Hummingbot", tasks_html)
        self.assertIn('http-equiv="refresh" content="600"', server.page([], []).decode())
        self.assertNotIn("signin", notes_html.lower())
        self.assertNotIn("password", notes_html.lower())

    def test_default_db_path_is_beside_server_and_schema_matches_cg_dashboard(self):
        self.assertEqual(
            server.DEFAULT_NOTES_DB_PATH,
            Path(server.__file__).resolve().parent / "data" / "notes.db",
        )
        status, note = server.create_note({"title": "Schema", "body": "x", "tags": ["alpha"]})
        self.assertEqual(status, 201)
        status, _ = server.create_tag({"name": "standalone"})
        self.assertEqual(status, 201)
        status, _ = server.create_task({"title": "Task", "category": "hummingbot"})
        self.assertEqual(status, 201)
        conn = sqlite3.connect(str(self.db_path))
        try:
            def cols(table):
                return [row[1] for row in conn.execute("PRAGMA table_info(%s)" % table).fetchall()]

            self.assertEqual(cols("notes"), ["id", "title", "body", "pinned", "created_at", "updated_at"])
            self.assertEqual(cols("tags"), ["id", "name", "created_at"])
            self.assertEqual(cols("note_tags"), ["note_id", "tag_id"])
            self.assertEqual(
                cols("tasks"),
                ["id", "title", "category", "due_date", "done", "done_at", "wip",
                 "created_at", "updated_at"],
            )
        finally:
            conn.close()

    def test_db_file_is_mode_600(self):
        conn = server.notes_db_connect()
        conn.close()
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(os.stat(self.db_path).st_mode), 0o600)
        with mock.patch.object(server.os, "chmod") as chmod:
            conn = server.notes_db_connect()
            conn.close()
        chmod.assert_any_call(str(self.db_path), 0o600)

    def test_daily_backup_uses_manila_date_once_a_day_and_keeps_newest_14(self):
        status, note = server.create_note({"title": "Backed up", "body": "kept"})
        self.assertEqual(status, 201)
        first = server.notes_backup_daily(now=datetime(2026, 1, 1, 16, 30, tzinfo=timezone.utc))
        self.assertIsNotNone(first)
        self.assertEqual(first.name, "notes-2026-01-02.db")
        self.assertIsNone(
            server.notes_backup_daily(now=datetime(2026, 1, 1, 17, 0, tzinfo=timezone.utc))
        )
        for day in range(2, 19):
            now = datetime(2026, 1, day, 16, 30, tzinfo=timezone.utc)
            made = server.notes_backup_daily(now=now)
            self.assertIsNotNone(made)
            self.assertEqual(made.name, "notes-2026-01-%02d.db" % (day + 1))
        folder = self.db_path.parent / "backups"
        backups = sorted(p.name for p in folder.iterdir() if p.name.endswith(".db"))
        self.assertEqual(len(backups), 14)
        self.assertEqual(backups[0], "notes-2026-01-06.db")
        self.assertEqual(backups[-1], "notes-2026-01-19.db")
        self.assertFalse(any(p.name.endswith(".part") for p in folder.iterdir()))
        conn = sqlite3.connect(str(folder / backups[-1]))
        try:
            row = conn.execute("SELECT title, body FROM notes").fetchone()
        finally:
            conn.close()
        self.assertEqual(row, ("Backed up", "kept"))

    def test_notes_crud_tag_normalization_limits_and_merge(self):
        status, note = server.create_note(
            {"title": "First", "body": "Body", "tags": ["#Work", "alpha", "alpha"], "pinned": True}
        )
        self.assertEqual(status, 201)
        self.assertEqual(note["tags"], ["alpha", "work"])
        self.assertTrue(note["pinned"])
        status, second = server.create_note({"title": "Second", "body": "More"})
        self.assertEqual(status, 201)
        notes = server.list_notes()
        self.assertEqual([n["title"] for n in notes], ["First", "Second"])

        # Pinning alone does not rewrite updated_at.
        status, pinned = server.update_note(second["id"], {"pinned": True})
        self.assertEqual(status, 200)
        self.assertTrue(pinned["pinned"])
        self.assertEqual(pinned["updated_at"], second["updated_at"])

        bad_bodies = [
            {"title": "x" * 201},
            {"body": "x" * 100001},
            {"title": "x", "tags": ["a"] * 11},
            {"title": "x", "tags": ["bad!"]},
            {"title": "x", "tags": "not-a-list"},
            {"title": 5},
            {"pinned": "yes"},
            {},
            {"title": "   ", "body": "  "},
        ]
        for body in bad_bodies:
            with self.subTest(body=str(body)[:60]):
                self.assertEqual(server.create_note(body)[0], 400)
        self.assertEqual(server.update_note(note["id"], {"title": " ", "body": ""})[0], 400)
        self.assertEqual(server.update_note(99999, {"title": "x"})[0], 404)

        status, standalone = server.create_tag({"name": "#Beta"})
        self.assertEqual(status, 201)
        self.assertEqual(standalone["tag"]["name"], "beta")
        self.assertEqual(server.create_tag({"name": "beta"})[0], 409)
        self.assertEqual(server.create_tag({"name": "bad!"})[0], 400)
        beta_id = standalone["tag"]["id"]
        status, updated = server.update_note(note["id"], {"tags": ["alpha", "beta", "work"]})
        self.assertEqual(status, 200)
        self.assertEqual(updated["tags"], ["alpha", "beta", "work"])
        status, updated_second = server.update_note(second["id"], {"tags": ["beta"]})
        self.assertEqual(status, 200)
        self.assertEqual(updated_second["tags"], ["beta"])

        # Renaming onto an existing tag merges the links and removes the old tag.
        status, merged = server.rename_tag(beta_id, {"name": "alpha"})
        self.assertEqual(status, 200)
        self.assertTrue(merged["merged"])
        self.assertEqual(merged["tag"]["name"], "alpha")
        self.assertEqual(merged["tag"]["count"], 2)
        self.assertEqual([t["name"] for t in server.list_tags()], ["alpha", "work"])
        self.assertEqual(server.create_tag({"name": "gamma"})[0], 201)
        gamma = [t for t in server.list_tags() if t["name"] == "gamma"][0]
        status, renamed = server.rename_tag(gamma["id"], {"name": "delta"})
        self.assertEqual(status, 200)
        self.assertFalse(renamed["merged"])
        self.assertEqual(renamed["tag"]["name"], "delta")
        status, deleted_tag = server.delete_tag(gamma["id"])
        self.assertEqual(status, 200)
        self.assertEqual(server.delete_tag(gamma["id"])[0], 404)
        self.assertIn(note["id"], [n["id"] for n in server.list_notes()])
        self.assertEqual(server.rename_tag(99999, {"name": "nope"})[0], 404)

        status, deleted = server.delete_note(note["id"])
        self.assertEqual((status, deleted), (200, {"deleted": note["id"]}))
        self.assertEqual(server.delete_note(note["id"])[0], 404)
        self.assertNotIn(note["id"], [n["id"] for n in server.list_notes()])

    def test_tasks_ordering_wip_edit_done_and_clear_done(self):
        def add(title, category="hummingbot", due=None, created="2026-12-23 10:00:00"):
            body = {"title": title, "category": category}
            if due is not None:
                body["due_date"] = due
            with mock.patch.object(server, "utc_now", return_value=created):
                status, payload = server.create_task(body)
            self.assertEqual(status, 201, payload)
            return payload["task"]

        dated_late = add("Dated late", due="2026-12-25", created="2026-12-23 10:00:00")
        dated_early = add("Dated early", due="2026-12-24", created="2026-12-23 11:00:00")
        undated_old = add("Undated old", created="2026-12-23 09:00:00")
        undated_new = add("Undated new", created="2026-12-23 12:00:00")
        duma_task = add("Duma thing", category="duma", created="2026-12-23 13:00:00")
        self.assertEqual(dated_late["title"], "Dated late")
        self.assertEqual(duma_task["category"], "duma")
        self.assertEqual(
            [t["id"] for t in server.list_tasks()],
            [dated_early["id"], dated_late["id"], duma_task["id"], undated_new["id"], undated_old["id"]],
        )

        for body in (
            {"title": "x", "category": "personal"},
            {"title": "x", "category": "work"},
            {"title": "x", "category": "hummingbot", "due_date": "2026-02-30"},
            {"title": "x", "category": "hummingbot", "due_date": "20261224"},
            {"title": "   ", "category": "hummingbot"},
            {"title": "x" * 201, "category": "duma"},
            "not a dict",
        ):
            with self.subTest(body=str(body)[:60]):
                self.assertEqual(server.create_task(body)[0], 400)
        self.assertEqual(server.update_task(99999, {"title": "x"})[0], 404)
        self.assertEqual(server.update_task(dated_late["id"], {"done": "yes"})[0], 400)
        self.assertEqual(server.update_task(dated_late["id"], {"wip": 1})[0], 400)
        self.assertEqual(server.update_task(dated_late["id"], {"category": "work"})[0], 400)

        # Ticking sets done_at and moves a task into Done newest first.
        with mock.patch.object(server, "utc_now", return_value="2026-12-23 15:00:00"):
            status, done_early = server.update_task(dated_early["id"], {"done": True})
        self.assertEqual(status, 200)
        self.assertTrue(done_early["task"]["done"])
        self.assertEqual(done_early["task"]["done_at"], "2026-12-23 15:00:00")
        with mock.patch.object(server, "utc_now", return_value="2026-12-23 16:00:00"):
            status, done_duma = server.update_task(duma_task["id"], {"done": True})
        self.assertEqual(done_duma["task"]["done_at"], "2026-12-23 16:00:00")
        # A body that changes nothing keeps the row as it was.
        status, same = server.update_task(dated_late["id"], {"title": "Dated late"})
        self.assertEqual(status, 200)
        self.assertEqual(same["task"]["updated_at"], dated_late["updated_at"])
        self.assertEqual(
            [t["id"] for t in server.list_tasks()],
            [dated_late["id"], undated_new["id"], undated_old["id"], duma_task["id"], dated_early["id"]],
        )
        with mock.patch.object(server, "utc_now", return_value="2026-12-23 17:00:00"):
            status, reopened = server.update_task(duma_task["id"], {"done": False})
        self.assertIsNone(reopened["task"]["done_at"])
        self.assertFalse(reopened["task"]["done"])

        # WIP toggles on and off.
        with mock.patch.object(server, "utc_now", return_value="2026-12-23 18:00:00"):
            status, wip_on = server.update_task(dated_late["id"], {"wip": True})
        self.assertTrue(wip_on["task"]["wip"])
        with mock.patch.object(server, "utc_now", return_value="2026-12-23 18:05:00"):
            status, wip_off = server.update_task(dated_late["id"], {"wip": False})
        self.assertFalse(wip_off["task"]["wip"])

        # Edit title, due date and list together.
        status, edited = server.update_task(
            dated_late["id"],
            {"title": "Moved", "due_date": "2026-12-20", "category": "duma"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(edited["task"]["title"], "Moved")
        self.assertEqual(edited["task"]["due_date"], "2026-12-20")
        self.assertEqual(edited["task"]["category"], "duma")
        status, cleared_due = server.update_task(dated_late["id"], {"due_date": None})
        self.assertIsNone(cleared_due["task"]["due_date"])

        # Clear done is per list; other lists keep their done rows.
        status, cleared = server.clear_done_tasks("hummingbot")
        self.assertEqual((status, cleared), (200, {"cleared": 1}))
        self.assertNotIn(dated_early["id"], [t["id"] for t in server.list_tasks()])
        self.assertIn(duma_task["id"], [t["id"] for t in server.list_tasks()])
        status, deleted = server.delete_task(undated_old["id"])
        self.assertEqual((status, deleted), (200, {"deleted": undated_old["id"]}))
        self.assertEqual(server.delete_task(undated_old["id"])[0], 404)

    def test_host_guard_passes_ips_and_localhost_only(self):
        for host in ("127.0.0.1", "127.0.0.1:18092", "localhost", "LOCALHOST:8091",
                     "10.0.0.5:80", "[::1]:18092", "::1"):
            with self.subTest(host=host):
                self.assertTrue(server.host_is_ours(host))
        for host in ("evil.example", "example.com:8091", "", None, "[::1", "local host"):
            with self.subTest(host=host):
                self.assertFalse(server.host_is_ours(host))

    def test_http_guard_routes_and_no_store_json(self):
        server.PAGE_STATE["dashboard"]["rows"] = []
        server.PAGE_STATE["dashboard"]["problem"] = ""
        server.PAGE_STATE["dashboard"]["built_at"] = time.monotonic()
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        def stop():
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)

        def send(method, path, payload=None, content_type=None, host=None):
            headers = {"Host": host if host is not None else "127.0.0.1:%d" % port}
            data = None
            if payload is not None:
                if isinstance(payload, (bytes, bytearray)):
                    data = bytes(payload)
                elif isinstance(payload, str):
                    data = payload.encode("utf-8")
                else:
                    data = json.dumps(payload).encode("utf-8")
            if content_type is not None:
                headers["Content-Type"] = content_type
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request(method, path, body=data, headers=headers)
                res = conn.getresponse()
                body = res.read()
                return res.status, {k.lower(): v for k, v in res.getheaders()}, body
            finally:
                conn.close()

        with mock.patch.object(server, "schedule_page_refresh"):
            # Pages and API reads pass from loopback and localhost without sign-in.
            for path in ("/", "/notes", "/tasks"):
                status, headers, body = send("GET", path)
                self.assertEqual(status, 200, path)
                self.assertEqual(headers.get("content-type"), "text/html; charset=utf-8")
                self.assertEqual(headers.get("x-frame-options"), "DENY")
                self.assertEqual(headers.get("content-security-policy"), "frame-ancestors 'none'")
                if path in ("/notes", "/tasks"):
                    self.assertNotIn(b'http-equiv="refresh"', body)
            status, headers, body = send("GET", "/api/notes")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertTrue(headers.get("content-type", "").startswith("application/json"))
            self.assertEqual(json.loads(body), {"notes": [], "tags": []})
            status, headers, body = send("GET", "/api/tasks")
            self.assertEqual(status, 200)
            self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertEqual(json.loads(body), {"tasks": [], "categories": ["hummingbot", "duma"]})
            self.assertEqual(send("GET", "/notes", host="localhost:%d" % port)[0], 200)

            # A host name that is not an IP or localhost is refused on every route.
            for method, path, payload, ctype in (
                ("GET", "/", None, None),
                ("GET", "/notes", None, None),
                ("GET", "/tasks", None, None),
                ("GET", "/accounts", None, None),
                ("GET", "/api/notes", None, None),
                ("GET", "/api/tasks", None, None),
                ("GET", "/api/tags", None, None),
                ("GET", "/missing", None, None),
                ("HEAD", "/", None, None),
                ("POST", "/api/notes", {"title": "x"}, "application/json"),
                ("POST", "/api/tasks", {"title": "x", "category": "duma"}, "application/json"),
                ("POST", "/", {"x": 1}, "application/json"),
                ("DELETE", "/api/notes/1", None, "application/json"),
            ):
                with self.subTest(method=method, path=path):
                    status, headers, _ = send(method, path, payload, ctype, host="evil.example")
                    self.assertEqual(status, 403)
                    self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertEqual(server.list_notes(), [])
            self.assertEqual(server.list_tasks(), [])

            # API writes require Content-Type: application/json (else 415).
            for method, path, payload in (
                ("POST", "/api/notes", {"title": "x"}),
                ("POST", "/api/tags", {"name": "x"}),
                ("POST", "/api/tasks", {"title": "x", "category": "duma"}),
                ("PUT", "/api/notes/1", {"title": "x"}),
                ("PUT", "/api/tags/1", {"name": "x"}),
                ("PUT", "/api/tasks/1", {"title": "x"}),
                ("DELETE", "/api/notes/1", None),
                ("DELETE", "/api/tags/1", None),
                ("DELETE", "/api/tasks/1", None),
                ("DELETE", "/api/tasks/done?category=duma", None),
            ):
                for ctype in (None, "text/plain", "application/x-www-form-urlencoded"):
                    with self.subTest(method=method, path=path, ctype=ctype):
                        status, headers, _ = send(method, path, payload, ctype)
                        self.assertEqual(status, 415)
                        self.assertEqual(headers.get("cache-control"), "no-store")
            self.assertEqual(server.list_notes(), [])
            self.assertEqual(server.list_tasks(), [])
            self.assertEqual(server.list_tags(), [])

            # Writes outside the three API families stay 405.
            for method, path, ctype in (
                ("POST", "/", "application/json"),
                ("POST", "/accounts", "application/json"),
                ("POST", "/notes", "application/json"),
                ("PUT", "/tasks", "application/json"),
                ("DELETE", "/", "application/json"),
                ("POST", "/api/unknown", "application/json"),
                ("POST", "/api/notes/1", "application/json"),
                ("PUT", "/api/tasks/done", "application/json"),
                ("POST", "/accounts", "text/plain"),
            ):
                with self.subTest(method=method, path=path, ctype=ctype):
                    status, _, _ = send(method, path, {"x": 1}, ctype)
                    self.assertEqual(status, 405)

            # JSON writes work through their routes.
            status, headers, body = send(
                "POST", "/api/notes", {"title": "Via HTTP", "tags": ["#Tag"]}, "application/json"
            )
            self.assertEqual(status, 201)
            self.assertEqual(headers.get("cache-control"), "no-store")
            note = json.loads(body)
            self.assertEqual(note["title"], "Via HTTP")
            self.assertEqual(note["tags"], ["tag"])
            status, _, body = send(
                "PUT", "/api/notes/%d" % note["id"], {"pinned": True}, "application/json"
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["pinned"])
            status, _, _ = send("DELETE", "/api/notes/%d" % note["id"], None, "application/json")
            self.assertEqual(status, 200)

            status, _, body = send("POST", "/api/tags", {"name": "separate"}, "application/json")
            self.assertEqual(status, 201)
            tag_id = json.loads(body)["tag"]["id"]
            status, _, body = send("PUT", "/api/tags/%d" % tag_id, {"name": "renamed"}, "application/json")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["tag"]["name"], "renamed")
            status, _, _ = send("DELETE", "/api/tags/%d" % tag_id, None, "application/json")
            self.assertEqual(status, 200)

            status, _, body = send(
                "POST", "/api/tasks", {"title": "From HTTP", "category": "hummingbot"}, "application/json"
            )
            self.assertEqual(status, 201)
            task_id = json.loads(body)["task"]["id"]
            status, _, body = send(
                "PUT", "/api/tasks/%d" % task_id, {"done": True, "wip": False}, "application/json"
            )
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(body)["task"]["done"])
            status, _, body = send(
                "DELETE", "/api/tasks/done?category=hummingbot", None, "application/json"
            )
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {"cleared": 1})
            status, _, _ = send(
                "DELETE", "/api/tasks/done?category=personal", None, "application/json"
            )
            self.assertEqual(status, 400)

            # Malformed JSON with the right type is a 400.
            status, _, _ = send("POST", "/api/notes", b"{not json", "application/json")
            self.assertEqual(status, 400)


# Dry Runs captain's ask: real readings taken from the practice box on the day the section was
# built. The Session Breakout paper run's state.json and events.jsonl as `incus file pull` gave
# them, its container's `docker inspect` and `docker top`, and Binance's public SOLUSDT perps
# daily klines for that week.
DRY_RUN_STATE = (
    b'{"balance_start_usdt": "100", "controller": {"ambiguous_losses": [], "bucket_high": {"__dec__": "60.6550"}, '
    b'"bucket_low": {"__dec__": "60.4150"}, "bucket_start": 1798123500.0, "completed_processed_until": null, '
    b'"config_sha256": "095add83d501f4da1c1e7d4aa530448956f1646254bd3973e3a0e575e118abb3", '
    b'"controller_sha256": "639d4789e9b26b86a777c3e522288dcf715ceec95c2b41c202ade5ff21898f41", '
    b'"day": "2026-12-24", "day_outcome": "entered", "day_start": 1798070400.0, "guard_consumed": true, '
    b'"position": {"break_level": {"__dec__": "59.82"}, "close_reason": null, "close_ts": 1798142400.0, '
    b'"entry_candle_ts": 1798105500.0, "entry_price": {"__dec__": "60.3600"}, "entry_timestamp": 1798105632.833188, '
    b'"executor_id": "AbQAUUUpoQqz7mHDYAZaMUjBa9KyW5b4GQXSBKMQX6RP", "seen": true, "side": {"__trade__": "BUY"}, '
    b'"stop_level": {"__dec__": "59.756400"}, "stop_sent": false, "version_b_skip": false}, "range_candles": 28, '
    b'"range_high": {"__dec__": "59.82"}, "range_low": {"__dec__": "58.78"}, "range_warned_day": null, '
    b'"started_at": 1798105632.8326335, "state_schema": 1, "stops": [], "version_b_skips": []}, '
    b'"deadline": 1798709708.0, "executors_info": {"custom_info": {"close_price": null, '
    b'"current_position_average_price": "60.3600", "open_order_last_update": "1798105632.833188", "side": "BUY"}, '
    b'"filled_amount_quote": "20", "id": "AbQAUUUpoQqz7mHDYAZaMUjBa9KyW5b4GQXSBKMQX6RP", "is_active": true, '
    b'"is_done": false, "is_trading": true, "side": "BUY", "timestamp": 1798105632.833188}, '
    b'"last_processed_ts": 1798123593.4511242, "open_position": {"entry_ask": "60.3600", "entry_bid": "60.3500", '
    b'"entry_price": "60.3600", "entry_ts": 1798105632.833188, '
    b'"executor_id": "AbQAUUUpoQqz7mHDYAZaMUjBa9KyW5b4GQXSBKMQX6RP", "funding": [], "open_funding_usdt": "0", '
    b'"qty": "0.3313452617627567925778661365", "side": "BUY"}, "state_schema": 1, "virtual_balance_usdt": "100"}'
)
DRY_RUN_EVENTS = (
    b'{"bar_ts": 1798105632.832636, "day": null, "deadline": 1798709708.0, "first_started_at": null, "kind": "start"}\n'
    b'{"bar_ts": 1798105632.833188, "day": "2026-12-24", "kind": "entry", "price": "60.3600", "side": "BUY"}\n'
)
SESSION_INSPECT = '{"Status":"running","Running":true,"StartedAt":"2026-12-24T09:35:08.872475608Z"}'
SESSION_TOP = (
    "PID                 CMD\n"
    "48027               /sbin/docker-init -- /usr/local/bin/docker-entrypoint.sh /bin/bash -lc exec sleep infinity\n"
    "48076               sleep infinity\n"
    "52531               /opt/conda/envs/hummingbot/bin/python "
    "/home/hummingbot/data/dry_run/session-breakout/v1/code/run_dry.py --strategy session-breakout "
    "--version v1 --deadline 1798709708\n"
)
SOL_KLINES = json.dumps([
    [1797897600000, "58.0100", "62.5100", "56.4500", "60.3900", "23934094.21", 1797983999999,
     "1405826957.240200", 1960073, "11978843.99", "703376516.690900", "0"],
    [1797984000000, "60.4000", "60.5100", "57.9000", "59.1900", "18552798.67", 1798070399999,
     "1092873296.971900", 1699067, "9110090.05", "536606954.762800", "0"],
    [1798070400000, "59.1900", "60.8800", "58.7800", "60.6200", "8982009.68", 1798156799999,
     "538521474.320600", 769805, "4427323.31", "265468374.242900", "0"],
]).encode()
# Dry Runs second captain's ask: real readings from the practice box at 2:00 AM Manila on Dec 25.
# Squeeze Breakout's paper run, started at 12:37 AM, as `incus file pull` and its container's
# `docker inspect` and `docker top` gave them; its runner (dry_run_sim.Paper) saves no
# balance_start_usdt and keeps the simulated executor under "executor". The new runs' containers
# as `docker inspect` answered before they were built and, minutes later, once built and exited.
SQUEEZE_STATE = (
    b'{"controller": {"_last_bar_ts": 1798131600.0, "_started_at": 1798130341.8045084, '
    b'"executor_failed": false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", '
    b'"trade": null}, "deadline": 1798735065.0, "executor": null, "first_started_at": 1798130341.804133, '
    b'"hashes": {"conf_perp_dir_squeeze_breakout_sol.yml": '
    b'"ab59969b3146df3538dfd128ad654e99c2adf45d47099b044e3e4e46f56aecb5", '
    b'"config_squeeze-breakout_v1.yml": "9ebe95b0ffbba1a2e7d737164cf48dbe0ae2f166037ffe1f5313257cfa1d8e0e", '
    b'"dry_run_engine.py": "702a4919c765257d657be470a7148d531c6ebb1b51fb2f4af7db97f61ae4c290", '
    b'"dry_run_sim.py": "14c02c8162507ac5e07dfe732840d07c27077c0e33987fa7660d3a7f5166dbbc", '
    b'"perp_dir_squeeze_breakout.py": "36b333b5a616437d51cab732b737643038c3a41b9fc5a87f1a9e3f7126b332bd", '
    b'"run_dry.py": "a361a3db598b17ac5234d3992e586dbf610e00c43885bdcf8c7c73dac9b74e6b"}, '
    b'"last_tick_ts": 1798135295.9103968, "open_position": null, "state_schema": 1, '
    b'"virtual_balance_usdt": "100"}'
)
SQUEEZE_EVENTS = b'{"bar_ts": 1798130341.804133, "deadline": 1798735065.0, "kind": "start"}\n'
SQUEEZE_INSPECT = (
    '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,'
    '"Pid":212538,"ExitCode":0,"Error":"","StartedAt":"2026-12-24T16:37:45.757748302Z",'
    '"FinishedAt":"2026-12-24T16:08:46.816380495Z"}'
)
SQUEEZE_TOP = (
    "PID                 CMD\n"
    "212538              /sbin/docker-init -- /usr/local/bin/docker-entrypoint.sh /bin/bash -lc exec sleep infinity\n"
    "212588              sleep infinity\n"
    "213400              /opt/conda/envs/hummingbot/bin/python "
    "/home/hummingbot/data/dry_run/squeeze-breakout/v1/code/run_dry.py --strategy squeeze-breakout "
    "--version v1 --deadline 1798735065\n"
)
# Squeeze Breakout's v1 run after the paper buy above closes: the trades.jsonl row Paper._close
# appends, priced with dry_run_engine.trade_result at bid 60.12, ask 60.13, and its balance.
SQUEEZE_CLOSED_TRADE = {
    "entry_price": "60.80", "exit_price": "60.12", "quantity": "0.3289", "notional_usdt": "19.997120",
    "gross_pnl_usdt": "-0.223652", "fees_usdt": "0.01988529400",
    "slippage_usdt": "0.00009150148714741388316517850211", "funding_usdt": "0",
    "net_pnl_usdt": "-0.2436287954871474138831651785", "net_pnl_bps": "-121.8319415431559213942633632",
    "strategy": "squeeze-breakout", "version": "v1", "coin": "SOL", "pair": "SOL-USDT",
    "venue": "binance_perpetual_public", "side": "BUY", "leverage": 1,
    "entry_ts_utc": "2026-12-24T18:30:00+00:00", "exit_ts_utc": "2026-12-24T21:10:00+00:00",
    "ts_utc": "2026-12-24T21:10:00+00:00", "close_reason": "stop", "gap_close": False,
    "levels": {"entry": 60.8, "stop": 59.6, "tp1": 62.0, "tp3": 64.4, "width": 1.2},
    "stop_distance_pct": 1.9736842105263157,
    "funding_settlements": [], "funding_missing": False, "funding_rate_bps": "1.000000",
    "virtual_balance_after_usdt": "99.75637120451285258611683482",
}
SQUEEZE_CLOSED_FILES = {
    "state.json": json.dumps({**json.loads(SQUEEZE_STATE), "virtual_balance_usdt": "99.75637120451285258611683482"}).encode(),
    "events.jsonl": SQUEEZE_EVENTS,
    "trades.jsonl": (json.dumps(SQUEEZE_CLOSED_TRADE) + "\n").encode(),
}
NEW_RUN_INSPECT = (
    '{"Status":"exited","Running":false,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,'
    '"Pid":0,"ExitCode":143,"Error":"","StartedAt":"2026-12-24T18:05:54.086303984Z",'
    '"FinishedAt":"2026-12-24T18:05:57.174918857Z"}'
)
# Dry Runs third captain's ask: real readings from the practice box at 9:33 AM Manila on Dec 25,
# after Session Breakout's paper buy hit its stop: its state.json, events.jsonl and the one
# trades.jsonl row its runner (dry_run_sim._Sim._close_position) wrote, as `incus file pull` gave them.
SESSION_CLOSED_STATE = (
    b'{"balance_start_usdt": "100", "controller": {"ambiguous_losses": [], '
    b'"bucket_high": {"__dec__": "61.2350"}, "bucket_low": {"__dec__": "61.1850"}, '
    b'"bucket_start": 1798162200.0, "completed_processed_until": null, '
    b'"config_sha256": "095add83d501f4da1c1e7d4aa530448956f1646254bd3973e3a0e575e118abb3", '
    b'"controller_sha256": "639d4789e9b26b86a777c3e522288dcf715ceec95c2b41c202ade5ff21898f41", '
    b'"day": "2026-12-25", "day_outcome": null, "day_start": 1798156800.0, "guard_consumed": false, '
    b'"position": null, "range_candles": 0, "range_high": null, "range_low": null, '
    b'"range_warned_day": null, "started_at": 1798105632.8326335, "state_schema": 1, '
    b'"stops": [{"day": "2026-12-24", "entry_price": "60.3600", '
    b'"note": "price-level stop enforced by controller; close is a market order", "side": "long", '
    b'"stop_level": "59.756400", "timestamp": 1798140692.300918, "trigger_price": "59.7350", '
    b'"trigger_source": "tick_price"}], "version_b_skips": []}, "deadline": 1798709708.0, '
    b'"executors_info": {"custom_info": {"close_price": "59.7300", '
    b'"current_position_average_price": "60.3600", "open_order_last_update": "1798105632.833188", '
    b'"side": "BUY"}, "filled_amount_quote": "20", "id": "AbQAUUUpoQqz7mHDYAZaMUjBa9KyW5b4GQXSBKMQX6RP", '
    b'"is_active": false, "is_done": true, "is_trading": false, "side": "BUY", '
    b'"timestamp": 1798105632.833188}, "last_processed_ts": 1798162409.6970422, "open_position": null, '
    b'"state_schema": 1, "virtual_balance_usdt": "99.76925491905261130752196782"}'
)
SESSION_CLOSED_EVENTS = DRY_RUN_EVENTS + (
    b'{"bar_ts": 1798128000.0, "day": null, "funding_time_ms": 1798128000000, "kind": "funding_settlement", '
    b'"pnl_usdt": "-0.002033134526176275679257786614", "slot": 1798128000.0}\n'
)
SESSION_TRADES = (
    b'{"close_reason": "stop", "coin": "SOL", "entry_price": "60.3600", '
    b'"entry_ts_utc": "2026-12-24T09:47:12.833188+00:00", "exit_price": "59.7300", '
    b'"exit_ts_utc": "2026-12-24T19:31:32.300918+00:00", "fees_usdt": "0.01989562624254473161033797216", '
    b'"funding_missing": false, "funding_rate_bps": "1.0000", "funding_rate_missing": false, '
    b'"funding_settlements": [{"funding_time_ms": 1798128000000, '
    b'"pnl_usdt": "-0.002033134526176275679257786614", "rate": "0.00010000", "slot": 1798128000.0}], '
    b'"funding_usdt": "-0.002033134526176275679257786614", "gap_close": false, "gap_close_bar_ts": null, '
    b'"gross_pnl_usdt": "-0.2087475149105367793240556660", "holiday_flag": false, "leverage": 2, '
    b'"net_pnl_bps": "-115.3725404736943462390160902", "net_pnl_usdt": "-0.2307450809473886924780321805", '
    b'"notional_usdt": "20.00000000000000000000000000", "pair": "SOL-USDT", '
    b'"quantity": "0.3313452617627567925778661365", "range_regime": {"break_direction": "long", '
    b'"range_candles": 28, "range_high": "59.82", "range_low": "58.78", "range_width_bps": "176.9309"}, '
    b'"side": "BUY", "slippage_usdt": "0.00006880526813090586438075567490", '
    b'"strategy": "session-breakout", "time_of_day_utc": {"entry_hour_utc": 9}, '
    b'"trend_regime": {"ema20_slope_atr": "0.2183", "trend_label": "flat"}, '
    b'"ts_utc": "2026-12-24T19:31:32.300918+00:00", "venue": "binance_perpetual_public", "version": "v1", '
    b'"virtual_balance_after_usdt": "99.76925491905261130752196782", "volatility": {"atr14_bps": "42.15", '
    b'"realized_vol_20_bps": "17.48"}, "weekend_flag": false}\n'
)
NEW_RUNS = (
    ("amd-po3", "AMD Po3"),
    ("adaptive-volatility-trend", "Adaptive Volatility Trend"),
    ("kalman-supertrend", "Kalman SuperTrend Sentinel"),
)
DRY_RUN_TABS = (
    ("session-breakout", "Session Breakout"),
    ("squeeze-breakout", "Squeeze Breakout"),
) + NEW_RUNS
# The folders each paper run is read from: v1 as the captain named it, and a later version
# beside it in the same strategy folder, which the page finds by listing that folder.
DRY_RUN_PULL_RE = re.compile(
    r"openrig-sandbox/home/team/hummingbot/([a-z0-9-]+)/data/dry_run/\1/(v[0-9]+)/([a-z.]+)"
)
DRY_RUN_LIST_PATHS = {
    f"/1.0/instances/openrig-sandbox/files?path=/home/team/hummingbot/{slug}/data/dry_run/{slug}": slug
    for slug, _name in DRY_RUN_TABS
}
# Where a Strategy Lab pilot's own runner writes its records: its STATE_ROOT, <slug>/v<N>, one folder
# per version, and the folder the page lists to find them.
PILOT_STATE_PULL_RE = re.compile(r"openrig-sandbox/home/hummingbot/data/dry_run/([a-z0-9-]+)/(v[0-9]+)/([a-z.]+)")
PILOT_LIST_PATHS = {
    f"/1.0/instances/openrig-sandbox/files?path={root}" for run in server.STRATEGY_LAB_RUNS for root in run["roots"]
}
PILOT_STATE_LIST_RE = re.compile(r"/1\.0/instances/openrig-sandbox/files\?path=/home/hummingbot/data/dry_run/([a-z0-9-]+)")
PILOT_STAGED_LIST_RE = re.compile(
    r"/1\.0/instances/openrig-sandbox/files\?path=/home/team/hummingbot/([a-z0-9-]+)/data/dry_run/\1"
)

# Strategy Lab pilots' records at 9:33:40 AM Manila on Dec 25 (DRY_ROW_READ_AT), laid out as the pilots'
# own runner writes them (Paper.save, _open and _close) with the cost arithmetic of their dry_run_engine.
# Force-Led Cross (SOL-USDT): one long closed on a SAR flip, then a short open. Sanshinsei Three Judges
# (XRP-USDT): a short open, nothing closed. Widening Break (BTC-USDT): nothing open, last tick hours old.
# Flow-Led Flip (ETH-USDT): a state.json cut short. The other eight pilots have no files yet.
FORCE_LED_CROSS_STATE = (
    b'{"controller": {"_started_at": 1798128000.52, "executor_failed": false, "pending": null, "realiz'
    b'ed_quote": "0", "trade": {"closing": null, "executor_id": "pilot-1798158000", "stop_sent": false'
    b'}}, "deadline": 1798732800.52, "executor": {"close_type": null, "custom_info": {"current_positio'
    b'n_average_price": "60.55"}, "filled_amount_quote": "19.999999999999997215", "id": "pilot-1798158'
    b'000", "is_active": true, "is_done": false, "is_trading": true, "net_pnl_quote": "0", "side": "SE'
    b'LL", "timestamp": 1798158000.0}, "first_started_at": 1798128000.52, "hashes": {"config_force-led'
    b'-cross_v1.yml": "960287ef0040764c8e469c54a0cd4a0c539c3d3f4dc41e06831c8ca9438cf2fc", "dry_run_eng'
    b'ine.py": "47d34dced82811490a7c2ee40e4ee8e26cffacbdd13e29118912f78a3af7bce8", "dry_run_sim.py": "'
    b'c0ae116c958638d513c95b4d7ad8df4d341e265b3ac9d96c29a2bf127223a445", "run_dry.py": "a9cc340d76a58a'
    b'65bbba9ac3de6c757ea662699b4dd7a0328c8b8608bed64240"}, "last_tick_ts": 1798162409.6, "loss_record'
    b'ed": false, "open_position": {"entry_ask": "60.56", "entry_bid": "60.55", "entry_price": "60.55"'
    b', "entry_ts": 1798158000.0, "executor_id": "pilot-1798158000", "funding": [], "funding_rate_bps"'
    b': "1.0000", "levels": {"entry": "60.55", "entry_bar_close_ts": 1798161600.0, "time_exit_ts": 179'
    b'8417200.0}, "open_funding_usdt": "0", "qty": "0.3303055326176713", "side": "SELL"}, "state_schem'
    b'a": 1, "virtual_balance_usdt": "100.2040067310993137608234773"}'
)
SANSHINSEI_STATE = (
    b'{"controller": {"_started_at": 1798128000.31, "executor_failed": false, "pending": null, "realiz'
    b'ed_quote": "0", "trade": {"closing": null, "executor_id": "pilot-1798146010", "stop_sent": false'
    b'}}, "deadline": 1798732800.31, "executor": {"close_type": null, "custom_info": {"current_positio'
    b'n_average_price": "0.7996"}, "filled_amount_quote": "20.00000000000000001468", "id": "pilot-1798'
    b'146010", "is_active": true, "is_done": false, "is_trading": true, "net_pnl_quote": "0", "side": '
    b'"SELL", "timestamp": 1798146010.3}, "first_started_at": 1798128000.31, "hashes": {"config_sanshi'
    b'nsei-three-judges_v1.yml": "960287ef0040764c8e469c54a0cd4a0c539c3d3f4dc41e06831c8ca9438cf2fc", "'
    b'dry_run_engine.py": "47d34dced82811490a7c2ee40e4ee8e26cffacbdd13e29118912f78a3af7bce8", "dry_run'
    b'_sim.py": "c0ae116c958638d513c95b4d7ad8df4d341e265b3ac9d96c29a2bf127223a445", "run_dry.py": "a9c'
    b'c340d76a58a65bbba9ac3de6c757ea662699b4dd7a0328c8b8608bed64240"}, "last_tick_ts": 1798162411.2, "'
    b'loss_recorded": false, "open_position": {"entry_ask": "0.7997", "entry_bid": "0.7996", "entry_pr'
    b'ice": "0.7996", "entry_ts": 1798146010.3, "executor_id": "pilot-1798146010", "funding": [], "fun'
    b'ding_rate_bps": "-0.3500", "levels": {"entry": "0.7996", "entry_bar_close_ts": 1798149610.3, "ti'
    b'me_exit_ts": 1798405210.3}, "open_funding_usdt": "0", "qty": "25.0125062531265633", "side": "SEL'
    b'L"}, "state_schema": 1, "virtual_balance_usdt": "100"}'
)
WIDENING_BREAK_STATE = (
    b'{"controller": {"_started_at": 1798128000.77, "executor_failed": false, "pending": null, "realiz'
    b'ed_quote": "0", "trade": null}, "deadline": 1798732800.77, "executor": null, "first_started_at":'
    b' 1798128000.77, "hashes": {"config_widening-break_v1.yml": "960287ef0040764c8e469c54a0cd4a0c539c'
    b'3d3f4dc41e06831c8ca9438cf2fc", "dry_run_engine.py": "47d34dced82811490a7c2ee40e4ee8e26cffacbdd13'
    b'e29118912f78a3af7bce8", "dry_run_sim.py": "c0ae116c958638d513c95b4d7ad8df4d341e265b3ac9d96c29a2b'
    b'f127223a445", "run_dry.py": "a9cc340d76a58a65bbba9ac3de6c757ea662699b4dd7a0328c8b8608bed64240"},'
    b' "last_tick_ts": 1798140010.4, "loss_recorded": false, "open_position": null, "state_schema": 1,'
    b' "virtual_balance_usdt": "100"}'
)
FLOW_LED_FLIP_STATE_TORN = (
    b'{"controller": {"_started_at": 1798128000.9, "executor_failed": false, "pending": null, "realize'
    b'd_quote": "0", "trade": null}, "deadline": 1798732800.9, "executor": null, "first_started_at": 1'
    b'798128000.9, "hashes": {"config_flow-led-'
)
FORCE_LED_CROSS_EVENTS = (
    b'{"bar_ts": 1798128000.52, "deadline": 1798732800.52, "kind": "start"}\n'
    b'{"bar_ts": 1798131615.7, "kind": "entry", "price": "59.44", "qty": "0.3364737550471063", "side":'
    b' "BUY"}\n'
    b'{"bar_ts": 1798158000.0, "kind": "entry", "price": "60.55", "qty": "0.3303055326176713", "side":'
    b' "SELL"}\n'
)
FORCE_LED_CROSS_TRADES = (
    b'{"close_reason": "sar_flip", "coin": "SOL", "entry_price": "59.44", "entry_ts_utc": "2026-12-24T'
    b'17:00:15.700000+00:00", "exit_price": "60.12", "exit_ts_utc": "2026-12-24T22:20:15.200000+00:00"'
    b', "fees_usdt": "0.02011440107671601461400", "funding_missing": false, "funding_rate_bps": "1.000'
    b'0", "funding_settlements": [], "funding_usdt": "0", "gap_close": false, "gross_pnl_usdt": "0.228'
    b'802153432032284", "levels": {"entry": "59.44", "entry_bar_close_ts": 1798135215.7, "time_exit_ts'
    b'": 1798390815.7}, "leverage": 2, "net_pnl_bps": "102.0033655496568882047957609", "net_pnl_usdt":'
    b' "0.2040067310993137608234772659", "notional_usdt": "19.999999999999998472", "pair": "SOL-USDT",'
    b' "quantity": "0.3364737550471063", "side": "BUY", "slippage_usdt": "0.00468102125600250856252273'
    b'4124", "strategy": "force-led-cross", "ts_utc": "2026-12-24T22:20:15.200000+00:00", "venue": "bi'
    b'nance_perpetual_public", "version": "v1", "virtual_balance_after_usdt": "100.2040067310993137608'
    b'234773"}\n'
)
SANSHINSEI_EVENTS = (
    b'{"bar_ts": 1798128000.31, "deadline": 1798732800.31, "kind": "start"}\n'
    b'{"bar_ts": 1798146010.3, "kind": "entry", "price": "0.7996", "qty": "25.0125062531265633", "side'
    b'": "SELL"}\n'
)
WIDENING_BREAK_EVENTS = (
    b'{"bar_ts": 1798128000.77, "deadline": 1798732800.77, "kind": "start"}\n'
)

# The Scanner's two files in the format the Scanner captain's ask proposed. The scanner is not
# built yet, so this is sample data, kept to tests: 20 Binance USDT perps, Squeeze Breakout and
# Kalman SuperTrend switched on (in that order), the other three off, checked at 11:05 AM Manila.
SCANNER_COINS = (
    "BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "SUI",
    "LTC", "DOT", "TRX", "BCH", "NEAR", "APT", "ARB", "OP", "1000PEPE", "WIF",
)
SCANNER_LIVE_CELLS = {
    "BTC": ("forming", "long_open"),
    "ETH": ("long_open", "quiet"),
    "SOL": ("short_open", "forming"),
    "DOGE": ("skipped", "quiet"),
    "AVAX": ("skipped", "quiet"),
}


def scanner_status(**changes):
    body = {
        "schema": 1,
        "state": "running",
        "checked_at": "2026-12-25T03:05:00Z",
        "check_interval_s": 300,
        "coins": [
            {
                "coin": coin,
                "cells": {
                    "squeeze-breakout": SCANNER_LIVE_CELLS.get(coin, ("quiet", "quiet"))[0],
                    "kalman-supertrend": SCANNER_LIVE_CELLS.get(coin, ("quiet", "quiet"))[1],
                    "amd-po3": "off",
                    "session-breakout": "off",
                    "adaptive-volatility-trend": "off",
                },
            }
            for coin in SCANNER_COINS
        ],
        "strategies": {
            "squeeze-breakout": {"enabled": True, "closed_trades": 4},
            "kalman-supertrend": {"enabled": True, "closed_trades": 1},
            "amd-po3": {"enabled": False, "closed_trades": 0},
            "session-breakout": {"enabled": False, "closed_trades": 0},
            "adaptive-volatility-trend": {"enabled": False, "closed_trades": 0},
        },
    }
    body.update(changes)
    return json.dumps(body).encode()


SCANNER_STATUS = scanner_status()
# Oldest first, as the scanner appends them.
SCANNER_SIGNALS = b"".join(
    json.dumps(line).encode() + b"\n"
    for line in (
        {"ts": "2026-12-24T22:15:00Z", "coin": "ETH", "strategy": "squeeze-breakout", "side": "long",
         "action": "opened", "reason": "Bands were inside the Keltner channel for 22 bars, then a 15m close "
         "broke above the upper band on 1.9x average volume"},
        {"ts": "2026-12-25T00:45:00Z", "coin": "SOL", "strategy": "squeeze-breakout", "side": "short",
         "action": "opened", "reason": "15m close broke below the lower band after a 17-bar squeeze"},
        {"ts": "2026-12-25T01:30:00Z", "coin": "DOGE", "strategy": "squeeze-breakout", "side": "long",
         "action": "skipped", "reason": "Spread was 4.1 bps, above the 3 bps limit"},
        {"ts": "2026-12-25T02:00:00Z", "coin": "BTC", "strategy": "kalman-supertrend", "side": "long",
         "action": "opened", "reason": "Price closed above the Kalman SuperTrend line and the filter turned up"},
        {"ts": "2026-12-25T02:50:00Z", "coin": "AVAX", "strategy": "squeeze-breakout", "side": "short",
         "action": "skipped", "reason": "Already 3 open trades, the most allowed at once"},
    )
)
# The page read the files 95 seconds after that 11:05 AM check.
SCANNER_READ_AT = datetime(2026, 12, 25, 3, 6, 35, tzinfo=timezone.utc).timestamp()
# The scanner's records: one folder per version under this root, listed through incus.
SCANNER_ROOT_PULLED = "openrig-sandbox/home/team/hummingbot/scanner/data/dry_run/scanner"
SCANNER_LIST_PATH = "/1.0/instances/openrig-sandbox/files?path=/home/team/hummingbot/scanner/data/dry_run/scanner"
SCANNER_PULL_RE = re.compile(
    r"openrig-sandbox/home/team/hummingbot/scanner/data/dry_run/scanner/(v[0-9]+)/(code/config_scanner_\1\.yml|[a-z.]+)"
)

# The scanner v1's records as they stood after its 8:23 PM Manila check on Dec 25: status.json
# and signals.jsonl whole; state.json with its seven open trades and two pairs holding none (its
# other 31 pairs, code hashes and coin list are left out); and its config file.
SCANNER_LIVE_STATUS = (
    b'{"check_interval_s": 300, "checked_at": "2026-12-25T12:23:22Z", "coins": [{"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "BTC"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "long_open", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "ETH"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "ZEC"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "SOL"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "XRP"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "short_open"}, "coin": "SKYAI"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "HYPE"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "STRK"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "forming"}, "coin": "BTW"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "DOGE"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "HOME"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "long_open", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "BNB"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "ENA"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "forming"}, "coin": "NEAR"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "short_open", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "PUMP"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "skipped", '
    b'"session-breakout": "off", "squeeze-breakout": "forming"}, "coin": "INIT"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "short_open", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "ZIL"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "long_open", '
    b'"session-breakout": "off", "squeeze-breakout": "long_open"}, "coin": "1000PEPE"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "BIRB"}, {"cells": '
    b'{"adaptive-volatility-trend": "off", "amd-po3": "off", "kalman-supertrend": "quiet", '
    b'"session-breakout": "off", "squeeze-breakout": "quiet"}, "coin": "4"}], "schema": 1, "state": '
    b'"running", "strategies": {"adaptive-volatility-trend": {"closed_trades": 0, "enabled": false}, '
    b'"amd-po3": {"closed_trades": 0, "enabled": false}, "kalman-supertrend": {"closed_trades": 0, '
    b'"enabled": true}, "session-breakout": {"closed_trades": 0, "enabled": false}, "squeeze-breakout": '
    b'{"closed_trades": 0, "enabled": true}}}'
)
SCANNER_LIVE_SIGNALS = (
    b'{"action": "opened", "coin": "ZIL", "reason": "Kalman SuperTrend flip: the bar closed at 0.0010222, '
    b'below the lower band 0.0010567; entered at the public quote", "side": "short", "strategy": '
    b'"kalman-supertrend", "ts": "2026-12-25T07:00:00Z"}\n{"action": "opened", "coin": "SKYAI", "reason": '
    b'"squeeze box breakout: the bar closed at 0.07304, below the box low 0.07467; entered at the public '
    b'quote", "side": "short", "strategy": "squeeze-breakout", "ts": "2026-12-25T08:00:00Z"}\n{"action": '
    b'"opened", "coin": "1000PEPE", "reason": "Kalman SuperTrend flip: the bar closed at 0.003955, above '
    b'the upper band 0.00395418; entered at the public quote", "side": "long", "strategy": '
    b'"kalman-supertrend", "ts": "2026-12-25T10:00:00Z"}\n{"action": "opened", "coin": "BNB", "reason": '
    b'"Kalman SuperTrend flip: the bar closed at 473.36, above the upper band 472.454; entered at the '
    b'public quote", "side": "long", "strategy": "kalman-supertrend", "ts": '
    b'"2026-12-25T11:00:00Z"}\n{"action": "opened", "coin": "1000PEPE", "reason": "squeeze box breakout: '
    b'the bar closed at 0.0040542, above the box high 0.0039812; entered at the public quote", "side": '
    b'"long", "strategy": "squeeze-breakout", "ts": "2026-12-25T11:00:00Z"}\n{"action": "opened", "coin": '
    b'"ETH", "reason": "Kalman SuperTrend flip: the bar closed at 1610.89, above the upper band 1599.03; '
    b'entered at the public quote", "side": "long", "strategy": "kalman-supertrend", "ts": '
    b'"2026-12-25T11:00:00Z"}\n{"action": "skipped", "coin": "SOL", "reason": "Kalman SuperTrend flip: the '
    b'bar closed at 62.33, above the upper band 62.0897; the Chop or Expansion filter was on and there was '
    b'no trade to reverse", "side": "long", "strategy": "kalman-supertrend", "ts": '
    b'"2026-12-25T11:00:00Z"}\n{"action": "opened", "coin": "PUMP", "reason": "Kalman SuperTrend flip: the '
    b'bar closed at 0.003114, below the lower band 0.00311539; entered at the public quote", "side": '
    b'"short", "strategy": "kalman-supertrend", "ts": "2026-12-25T11:00:00Z"}\n{"action": "skipped", '
    b'"coin": "INIT", "reason": "Kalman SuperTrend flip: the bar closed at 0.17809, above the upper band '
    b'0.176643; the Chop or Expansion filter was on and there was no trade to reverse", "side": "long", '
    b'"strategy": "kalman-supertrend", "ts": "2026-12-25T12:00:00Z"}\n'
)
SCANNER_LIVE_STATE = (
    b'{"deadline": 1798785627.0, "first_started_at": 1798180828.5121179, "pairs": '
    b'{"kalman-supertrend:1000PEPE": {"awaiting": [], "controller": {"_last_bar_ts": 1798196400.0, '
    b'"_started_at": 1798180837.056117, "executor_failed": false, "loss_bound_crossed_at": null, "pending": '
    b'null, "realized_quote": "0", "trade": {"breakeven": true, "closing": null, "created_at": '
    b'1798192813.4696848, "entry": 0.0039583, "entry_ts": 1798192800.0, "executor_id": '
    b'"9byKD6o1EnmCTMf6HACNoy2j8v8ZRh4cDGELUVhFNgxd", "seen": true, "side": 1, "stop": 0.0039583, '
    b'"stop_sent": false, "tp1": 0.004014767152258601, "tp2": 0.004071234304517203, "tp3": '
    b'0.004127701456775805, "width": 5.6467152258601845e-05}}, "executor": {"close_type": null, '
    b'"filled_amount_quote": "20.00000000000000000000000000", "id": '
    b'"9byKD6o1EnmCTMf6HACNoy2j8v8ZRh4cDGELUVhFNgxd", "is_active": true, "is_done": false, "net_pnl_quote": '
    b'"0", "side": "BUY", "timestamp": 1798192813.4696848}, "last_quote": ["0.0040044", "0.0040045"], '
    b'"last_signal": [1798192800.0, "opened"], "last_tick_ts": 1798201402.6542008, "open_position": '
    b'{"entry_ask": "0.0039583", "entry_bid": "0.0039582", "entry_price": "0.0039583", "entry_ts": '
    b'1798192813.4696848, "executor_id": "9byKD6o1EnmCTMf6HACNoy2j8v8ZRh4cDGELUVhFNgxd", "funding": [], '
    b'"funding_rate_bps": "-1.91860000", "levels": {"entry": 0.0039583, "stop": 0.003901832847741398, '
    b'"tp1": 0.004014767152258601, "tp3": 0.004127701456775805, "width": 5.6467152258601845e-05}, '
    b'"open_funding_usdt": "0", "qty": "5052.674127782128691610034611", "side": "BUY", "stop_loss": '
    b'"0.019265505964328589"}, "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}, '
    b'"kalman-supertrend:BNB": {"awaiting": [], "controller": {"_last_bar_ts": 1798196400.0, "_started_at": '
    b'1798180837.056117, "executor_failed": false, "loss_bound_crossed_at": null, "pending": null, '
    b'"realized_quote": "0", "trade": {"breakeven": false, "closing": null, "created_at": '
    b'1798196408.5398066, "entry": 473.49, "entry_ts": 1798196400.0, "executor_id": '
    b'"9VCYzdE4ya8eNkNoj2cRaz97isnahppEgKH87vpDceJg", "seen": true, "side": 1, "stop": 468.1967555542506, '
    b'"stop_sent": false, "tp1": 478.7832444457494, "tp2": 484.07648889149874, "tp3": 489.36973333724814, '
    b'"width": 5.2932444457493775}}, "executor": {"close_type": null, "filled_amount_quote": '
    b'"20.00000000000000000000000000", "id": "9VCYzdE4ya8eNkNoj2cRaz97isnahppEgKH87vpDceJg", "is_active": '
    b'true, "is_done": false, "net_pnl_quote": "0", "side": "BUY", "timestamp": 1798196408.5398066}, '
    b'"last_quote": ["471.490", "471.500"], "last_signal": [1798196400.0, "opened"], "last_tick_ts": '
    b'1798201402.6542008, "open_position": {"entry_ask": "473.490", "entry_bid": "473.480", "entry_price": '
    b'"473.490", "entry_ts": 1798196408.5398066, "executor_id": '
    b'"9VCYzdE4ya8eNkNoj2cRaz97isnahppEgKH87vpDceJg", "funding": [], "funding_rate_bps": "0.48330000", '
    b'"levels": {"entry": 473.49, "stop": 468.1967555542506, "tp1": 478.7832444457494, "tp3": '
    b'489.36973333724814, "width": 5.2932444457493775}, "open_funding_usdt": "0", "qty": '
    b'"0.04223954043380008025512682422", "side": "BUY", "stop_loss": "0.016179210639610925"}, "outage": '
    b'null, "state_schema": 1, "virtual_balance_usdt": "100"}, "kalman-supertrend:BTC": {"awaiting": [], '
    b'"controller": {"_last_bar_ts": 1798196400.0, "_started_at": 1798180837.056117, "executor_failed": '
    b'false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": null}, '
    b'"executor": null, "last_quote": ["50225.50", "50225.60"], "last_signal": null, "last_tick_ts": '
    b'1798201402.6542008, "open_position": null, "outage": null, "state_schema": 1, "virtual_balance_usdt": '
    b'"100"}, "kalman-supertrend:ETH": {"awaiting": [], "controller": {"_last_bar_ts": 1798196400.0, '
    b'"_started_at": 1798180837.056117, "executor_failed": false, "loss_bound_crossed_at": null, "pending": '
    b'null, "realized_quote": "0", "trade": {"breakeven": false, "closing": null, "created_at": '
    b'1798196429.0869157, "entry": 1612.13, "entry_ts": 1798196400.0, "executor_id": '
    b'"HFcVKCh2r9B8no9xohrHG7aPojfbFe1yT61jeajuRhKp", "seen": true, "side": 1, "stop": 1587.1247952438575, '
    b'"stop_sent": false, "tp1": 1637.1352047561427, "tp2": 1662.140409512285, "tp3": 1687.1456142684274, '
    b'"width": 25.00520475614246}}, "executor": {"close_type": null, "filled_amount_quote": '
    b'"20.00000000000000000000000000", "id": "HFcVKCh2r9B8no9xohrHG7aPojfbFe1yT61jeajuRhKp", "is_active": '
    b'true, "is_done": false, "net_pnl_quote": "0", "side": "BUY", "timestamp": 1798196429.0869157}, '
    b'"last_quote": ["1609.32", "1609.33"], "last_signal": [1798196400.0, "opened"], "last_tick_ts": '
    b'1798201402.6542008, "open_position": {"entry_ask": "1612.13", "entry_bid": "1612.12", "entry_price": '
    b'"1612.13", "entry_ts": 1798196429.0869157, "executor_id": '
    b'"HFcVKCh2r9B8no9xohrHG7aPojfbFe1yT61jeajuRhKp", "funding": [], "funding_rate_bps": "0.47210000", '
    b'"levels": {"entry": 1612.13, "stop": 1587.1247952438575, "tp1": 1637.1352047561427, "tp3": '
    b'1687.1456142684274, "width": 25.00520475614246}, "open_funding_usdt": "0", "qty": '
    b'"0.01240594741118892397015129053", "side": "BUY", "stop_loss": "0.020510662760535726"}, "outage": '
    b'null, "state_schema": 1, "virtual_balance_usdt": "100"}, "kalman-supertrend:PUMP": {"awaiting": [], '
    b'"controller": {"_last_bar_ts": 1798196400.0, "_started_at": 1798180837.056117, "executor_failed": '
    b'false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": {"breakeven": '
    b'false, "closing": null, "created_at": 1798196429.0869157, "entry": 0.003112, "entry_ts": '
    b'1798196400.0, "executor_id": "2aJkwzgqnVhESZB7RXVigkZJrofbzBW9aYnBMpEtnyqn", "seen": true, "side": '
    b'-1, "stop": 0.003202073987171467, "stop_sent": false, "tp1": 0.0030219260128285332, "tp2": '
    b'0.0029318520256570663, "tp3": 0.0028417780384855994, "width": 9.007398717146696e-05}}, "executor": '
    b'{"close_type": null, "filled_amount_quote": "20.00000000000000000000000000", "id": '
    b'"2aJkwzgqnVhESZB7RXVigkZJrofbzBW9aYnBMpEtnyqn", "is_active": true, "is_done": false, "net_pnl_quote": '
    b'"0", "side": "SELL", "timestamp": 1798196429.0869157}, "last_quote": ["0.0031140", "0.0031150"], '
    b'"last_signal": [1798196400.0, "opened"], "last_tick_ts": 1798201402.6542008, "open_position": '
    b'{"entry_ask": "0.0031130", "entry_bid": "0.0031120", "entry_price": "0.0031120", "entry_ts": '
    b'1798196429.0869157, "executor_id": "2aJkwzgqnVhESZB7RXVigkZJrofbzBW9aYnBMpEtnyqn", "funding": [], '
    b'"funding_rate_bps": "0.50000000", "levels": {"entry": 0.003112, "stop": 0.003202073987171467, "tp1": '
    b'0.0030219260128285332, "tp3": 0.0028417780384855994, "width": 9.007398717146696e-05}, '
    b'"open_funding_usdt": "0", "qty": "6426.735218508997429305912596", "side": "SELL", "stop_loss": '
    b'"0.033944083281319713"}, "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}, '
    b'"kalman-supertrend:ZIL": {"awaiting": [], "controller": {"_last_bar_ts": 1798196400.0, "_started_at": '
    b'1798180837.056117, "executor_failed": false, "loss_bound_crossed_at": null, "pending": null, '
    b'"realized_quote": "0", "trade": {"breakeven": false, "closing": null, "created_at": '
    b'1798182015.981508, "entry": 0.0010206, "entry_ts": 1798182000.0, "executor_id": '
    b'"8kghzkYqqNkRuhsmk6bqBRAcMgbWPnqkP5wWWCHpmuAw", "seen": true, "side": -1, "stop": '
    b'0.0010889575306211442, "stop_sent": false, "tp1": 0.0009522424693788556, "tp2": '
    b'0.0008838849387577113, "tp3": 0.000815527408136567, "width": 6.835753062114435e-05}}, "executor": '
    b'{"close_type": null, "filled_amount_quote": "20.00000000000000000000000000", "id": '
    b'"8kghzkYqqNkRuhsmk6bqBRAcMgbWPnqkP5wWWCHpmuAw", "is_active": true, "is_done": false, "net_pnl_quote": '
    b'"0", "side": "SELL", "timestamp": 1798182015.981508}, "last_quote": ["0.0010635", "0.0010641"], '
    b'"last_signal": [1798182000.0, "opened"], "last_tick_ts": 1798201402.6542008, "open_position": '
    b'{"entry_ask": "0.0010207", "entry_bid": "0.0010206", "entry_price": "0.0010206", "entry_ts": '
    b'1798182015.981508, "executor_id": "8kghzkYqqNkRuhsmk6bqBRAcMgbWPnqkP5wWWCHpmuAw", "funding": '
    b'[{"funding_time_ms": 1798185600001, "pnl_usdt": "0.002541359553203997648442092886", "rate": '
    b'"0.00012738", "slot": 1798185600.0}], "funding_rate_bps": "0.50000000", "levels": {"entry": '
    b'0.0010206, "stop": 0.0010889575306211442, "tp1": 0.0009522424693788556, "tp3": 0.000815527408136567, '
    b'"width": 6.835753062114435e-05}, "open_funding_usdt": "0.002541359553203997648442092886", "qty": '
    b'"19596.31589261218890848520478", "side": "SELL", "stop_loss": "0.07197778818454277"}, "outage": null, '
    b'"state_schema": 1, "virtual_balance_usdt": "100"}, "squeeze-breakout:1000PEPE": {"awaiting": [], '
    b'"controller": {"_last_bar_ts": 1798196400.0, "_started_at": 1798180837.056117, "executor_failed": '
    b'false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": {"breakeven": '
    b'false, "closing": null, "created_at": 1798196408.5398066, "entry": 0.0040542, "entry_ts": '
    b'1798196400.0, "executor_id": "MWbBrYs4VsmPTvzwXr4LC5pj1e3dDAzBjYZsKh6wpk1", "seen": true, "side": 1, '
    b'"stop": 0.0038323893516614732, "stop_sent": false, "tp1": 0.0041408436, "tp2": 0.0041944, "tp3": '
    b'0.0042810436, "width": 0.00014020000000000005}}, "executor": {"close_type": null, '
    b'"filled_amount_quote": "20.00024623567216182608374475", "id": '
    b'"MWbBrYs4VsmPTvzwXr4LC5pj1e3dDAzBjYZsKh6wpk1", "is_active": true, "is_done": false, "net_pnl_quote": '
    b'"0", "side": "BUY", "timestamp": 1798196408.5398066}, "last_quote": ["0.0040044", "0.0040045"], '
    b'"last_signal": [1798196400.0, "opened"], "last_tick_ts": 1798201402.6542008, "open_position": '
    b'{"entry_ask": "0.0040612", "entry_bid": "0.0040611", "entry_price": "0.0040612", "entry_ts": '
    b'1798196408.5398066, "executor_id": "MWbBrYs4VsmPTvzwXr4LC5pj1e3dDAzBjYZsKh6wpk1", "funding": [], '
    b'"funding_rate_bps": "-1.16930000", "levels": {"entry": 0.0040542, "stop": 0.0038323893516614732, '
    b'"tp1": 0.0041408436, "tp3": 0.0042810436, "width": 0.00014020000000000005}, "open_funding_usdt": "0", '
    b'"qty": "4924.713443236521674895042045", "side": "BUY", "stop_loss": "0.05971132364918523"}, "outage": '
    b'null, "state_schema": 1, "virtual_balance_usdt": "100"}, "squeeze-breakout:BTC": {"awaiting": [], '
    b'"controller": {"_last_bar_ts": 1798196400.0, "_started_at": 1798180837.056117, "executor_failed": '
    b'false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": null}, '
    b'"executor": null, "last_quote": ["50225.50", "50225.60"], "last_signal": null, "last_tick_ts": '
    b'1798201402.6542008, "open_position": null, "outage": null, "state_schema": 1, "virtual_balance_usdt": '
    b'"100"}, "squeeze-breakout:SKYAI": {"awaiting": [], "controller": {"_last_bar_ts": 1798196400.0, '
    b'"_started_at": 1798180837.056117, "executor_failed": false, "loss_bound_crossed_at": null, "pending": '
    b'null, "realized_quote": "0", "trade": {"breakeven": false, "closing": null, "created_at": '
    b'1798185618.505877, "entry": 0.07304, "entry_ts": 1798185600.0, "executor_id": '
    b'"3dAL2sPKfB53PJw2j93NWT4oK5MKbAk1M6rEQRxPq9CM", "seen": true, "side": -1, "stop": '
    b'0.09519618725770872, "stop_sent": false, "tp1": 0.061545199999999994, "tp2": 0.05443999999999999, '
    b'"tp3": 0.04294519999999998, "width": 0.018600000000000005}}, "executor": {"close_type": null, '
    b'"filled_amount_quote": "19.99863415966673495868332992", "id": '
    b'"3dAL2sPKfB53PJw2j93NWT4oK5MKbAk1M6rEQRxPq9CM", "is_active": true, "is_done": false, "net_pnl_quote": '
    b'"0", "side": "SELL", "timestamp": 1798185618.505877}, "last_quote": ["0.0858600", "0.0858700"], '
    b'"last_signal": [1798185600.0, "opened"], "last_tick_ts": 1798201402.6542008, "open_position": '
    b'{"entry_ask": "0.0732200", "entry_bid": "0.0732100", "entry_price": "0.0732100", "entry_ts": '
    b'1798185618.505877, "executor_id": "3dAL2sPKfB53PJw2j93NWT4oK5MKbAk1M6rEQRxPq9CM", "funding": [], '
    b'"funding_rate_bps": "-2.13410000", "levels": {"entry": 0.07304, "stop": 0.09519618725770872, "tp1": '
    b'0.061545199999999994, "tp3": 0.04294519999999998, "width": 0.018600000000000005}, '
    b'"open_funding_usdt": "0", "qty": "273.1680666530082633340162535", "side": "SELL", "stop_loss": '
    b'"0.3083431990376331"}, "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}}, "results": '
    b'{}, "state_schema": 1}'
)
SCANNER_SKYAI_TRADE = (
    b'{"close_reason": "reversal", "coin": "SKYAI", "entry_price": "0.0732100", "entry_ts_utc": '
    b'"2026-12-25T08:00:18.505877+00:00", "exit_price": "0.0858700", "exit_ts_utc": '
    b'"2026-12-25T12:23:22.654201+00:00", "fees_usdt": "0.02172778802158027726558765280", '
    b'"funding_missing": false, "funding_rate_bps": "-2.13410000", "funding_settlements": [], '
    b'"funding_usdt": "0", "gap_close": false, "gross_pnl_usdt": "-3.458307723827084613808645769", '
    b'"levels": {"entry": 0.07304, "stop": 0.09519618725770872, "tp1": 0.061545199999999994, "tp3": '
    b'0.04294519999999998, "width": 0.018600000000000005}, "leverage": 2, "net_pnl_bps": '
    b'"-1743.116521008791653907296996", "net_pnl_usdt": "-3.485994960132585863075960201", "notional_usdt": '
    b'"19.99863415966673495868332992", "pair": "SKYAI-USDT", "quantity": "273.1680666530082633340162535", '
    b'"side": "SELL", "slippage_usdt": "0.005959448283920972001726779030", "stop_distance_pct": '
    b'30.334319903763312, "strategy": "squeeze-breakout", "ts_utc": "2026-12-25T12:23:22.654201+00:00", '
    b'"venue": "binance_perpetual_public", "version": "v1", "virtual_balance_after_usdt": '
    b'"96.51400503986741413692403980"}\n'
)
SCANNER_SKYAI_RESULTS = (
    b'{"squeeze-breakout": {"closed_trades": 1, "coins": {"SKYAI": {"closed_trades": 1, "net_pnl_usdt": '
    b'"-3.485994960132585863075960201"}}, "net_pnl_usdt": "-3.485994960132585863075960201", '
    b'"virtual_balance_usdt": "96.51400503986741413692403980"}}'
)
SCANNER_LIVE_CONFIG = (
    b'# Paper run of the Dry Runs Scanner v1. Trading values are the two v1 controller yml '
    b'files.\nstrategy: scanner\ndry_run:\n  enabled: true\n  connector_id: public_binance_futures\n  '
    b'version: v1\n  virtual_balance_start_usdt: 100  # per strategy\n  loss_bound_action: record  # as '
    b'both v1 runs\n'
)
# The page read them 28 seconds after that check.
SCANNER_LIVE_READ_AT = datetime(2026, 12, 25, 12, 23, 50, tzinfo=timezone.utc).timestamp()


# Scanner v2's own Session Breakout ETH long, its state.json pair record as read in the practice
# box at 9:30 PM Manila on Dec 25. Session Breakout's controller keeps the trade's stop in its
# position's stop_level, where Squeeze Breakout's and Kalman SuperTrend's keep it in their trade.
SCANNER_V2_SESSION_ETH = (
    b'{"balance_start_usdt": "100", "controller": {"ambiguous_losses": [], "bucket_high": {"__dec__": '
    b'"1586.045"}, "bucket_low": {"__dec__": "1585.105"}, "bucket_start": 1798205400.0, "completed_pro'
    b'cessed_until": null, "config_sha256": "0c17a565c5b7ecd09dd0180a9d9c3692bfccbe6b4a211b7f52be81f14'
    b'337b475", "controller_sha256": "639d4789e9b26b86a777c3e522288dcf715ceec95c2b41c202ade5ff21898f41'
    b'", "day": "2026-12-25", "day_outcome": "entered", "day_start": 1798156800.0, "guard_consumed": t'
    b'rue, "position": {"break_level": {"__dec__": "1581.52"}, "close_reason": null, "close_ts": 17982'
    b'28800.0, "entry_candle_ts": 1798203600.0, "entry_price": {"__dec__": "1591.15"}, "entry_timestam'
    b'p": 1798204234.524559, "executor_id": "C4apVncdQxZnC8W8YctjVT7KHpKqqqsMhT213K3e7t3J", "seen": tr'
    b'ue, "side": {"__trade__": "BUY"}, "stop_level": {"__dec__": "1575.2385"}, "stop_sent": false, "v'
    b'ersion_b_skip": false}, "range_candles": 28, "range_high": {"__dec__": "1581.52"}, "range_low": '
    b'{"__dec__": "1553.62"}, "range_warned_day": null, "started_at": 1798204234.524559, "state_schema'
    b'": 1, "stops": [], "version_b_skips": []}, "executors_info": {"custom_info": {"close_price": nul'
    b'l, "current_position_average_price": "1591.15", "open_order_last_update": "1798204234.524559", "'
    b'side": "BUY"}, "filled_amount_quote": "20", "id": "C4apVncdQxZnC8W8YctjVT7KHpKqqqsMhT213K3e7t3J"'
    b', "is_active": true, "is_done": false, "is_trading": true, "side": "BUY", "timestamp": 179820423'
    b'4.524559}, "last_processed_ts": 1798205424.7577295, "last_quote": ["1586.04", "1586.05"], "last_'
    b'signal": [1798204234.524559, "opened"], "last_tick_ts": 1798205424.7577295, "loss_recorded": fal'
    b'se, "open_position": {"entry_ask": "1591.15", "entry_bid": "1591.14", "entry_price": "1591.15", '
    b'"entry_ts": 1798204234.524559, "executor_id": "C4apVncdQxZnC8W8YctjVT7KHpKqqqsMhT213K3e7t3J", "f'
    b'unding": [], "open_funding_usdt": "0", "qty": "0.01256952518618609182038148509", "side": "BUY"},'
    b' "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}'
)


def scanner_live_files(
    version="v1", status=SCANNER_LIVE_STATUS, state=SCANNER_LIVE_STATE, signals=SCANNER_LIVE_SIGNALS, **more
):
    """One version folder's files: the live records unless named (None leaves one out), its
    config, and any more."""
    files = {
        "status.json": status,
        "state.json": state,
        "signals.jsonl": signals,
        f"code/config_scanner_{version}.yml": SCANNER_LIVE_CONFIG.replace(b"v1", version.encode()),
        **more,
    }
    return {name: raw for name, raw in files.items() if raw is not None}


# Follow-up captain's ask: a v2 follower run trades whichever coin the scanner signals. Its
# records are a v1 runner's files with the coin added, as the v2 followers in the practice box
# wrote them on Dec 25: state.json names the coin at its top ("coin", null before the first
# signal), each trades.jsonl row its coin and pair, and Kalman SuperTrend's follower each event
# line its coin. This one holds the scanner v1's own Squeeze Breakout trades of Dec 25 as a
# follower that took both signals would write them: the SKYAI trade it closed
# (SCANNER_SKYAI_TRADE, whole) and its open 1000PEPE buy (SCANNER_LIVE_STATE's
# squeeze-breakout:1000PEPE, whose shape is a v1 run's state.json), at the balance the close left.
FOLLOWER_PAIR = "1000PEPE-USDT"
_follower_state = json.loads(SCANNER_LIVE_STATE)["pairs"]["squeeze-breakout:1000PEPE"]
_follower_state["coin"] = "1000PEPE"
_follower_state["virtual_balance_usdt"] = json.loads(SCANNER_SKYAI_TRADE)["virtual_balance_after_usdt"]
FOLLOWER_STATE = json.dumps(_follower_state).encode()
# A v1 runner's start line, and the entry line it writes as it opens each position, with the coin
# the Kalman SuperTrend follower adds to each line once it holds one.
FOLLOWER_EVENTS = (
    b'{"bar_ts": 1798180828.5121179, "kind": "start"}\n'
    b'{"bar_ts": 1798185618.505877, "coin": "SKYAI", "kind": "entry", "price": "0.0732100", "side": "SELL"}\n'
    b'{"bar_ts": 1798196408.5398066, "coin": "1000PEPE", "kind": "entry", "price": "0.0040612", "side": "BUY"}\n'
)
# The Kalman SuperTrend v2 follower's state.json and events.jsonl as read in the practice box at
# 9:17 PM Manila on Dec 25, before its first signal, so its state's coin is null.
KALMAN_V2_STATE = (
    b'{"coin": null, "controller": {"_last_bar_ts": null, "_started_at": null, "executor_failed": false, '
    b'"loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": null}, '
    b'"deadline": 1798809186.0, "executor": null, "first_started_at": 1798204393.4637713, "handled": {}, '
    b'"hashes": {"conf_perp_dir_kalman_supertrend_sol.yml": '
    b'"0a36031c9ff0698ff4c24bfd6f87e126d7e4d9cacab04121c2341b3ea789f9eb", '
    b'"config_kalman-supertrend_v2.yml": "0c56a4efc079da4242656cad85a35c744b7dab19cfe95838b399d939f037b555", '
    b'"dry_run_engine_kalman_supertrend.py": "fb42ceb31b80c3585e3791f1e67d5d3c9e9d4aa48665798cf3b7514ecfa54871", '
    b'"dry_run_sim_kalman_supertrend.py": "27303c3a957e048c87e570e1ab17574c2dd56847b6913ca8028f18cad35f2ce4", '
    b'"follower_paper.py": "36167bcfb4f50dbb7f343eca0175899028ea27688852fe792a4b058d93b55795", '
    b'"perp_dir_kalman_supertrend.py": "a95d782ed49c12b9b178a8700039d7c66bf53487083ae2b23d219be8f76ca3b0", '
    b'"run_dry.py": "cc94799c6264dd9d570dae9aa024fe5cb0b31a99a2f84e93cb0bd17ede30d907", '
    b'"run_follower.py": "decf5413ed45b4e2f31f4da9342f73869142467dbd7ba09ceb1c12e2f873d2d9"}, '
    b'"history_start": null, "last_tick_ts": 1798204679.0717978, "open_position": null, "reversing": null, '
    b'"state_schema": 1, "virtual_balance_usdt": "100"}'
)
KALMAN_V2_EVENTS = b'{"bar_ts": 1798204393.4637713, "deadline": 1798809186.0, "kind": "start"}\n'
# The line that follower's record() writes for a signal it skips, here for the scanner v1's INIT
# signal of Dec 25, 8:00 PM Manila, which the Chop or Expansion filter held back. The coin is the
# signal's: the run never traded INIT.
KALMAN_V2_SKIPPED = (
    b'{"action": "skipped", "bar_ts": 1798200000.0, "coin": "INIT", "kind": "scanner_signal", '
    b'"reason": "the Chop or Expansion filter was on and there was no trade to reverse", "side": "long"}\n'
)
FOLLOWER_FILES = {"state.json": FOLLOWER_STATE, "events.jsonl": FOLLOWER_EVENTS, "trades.jsonl": SCANNER_SKYAI_TRADE}
# Its container, hb-squeeze-breakout-v2 as the captain named it: v1's Docker answers, with the
# runner started from the v2 folder the way every runner in the box is started from its own.
FOLLOWER_TOP = SQUEEZE_TOP.replace("/v1/", "/v2/").replace("--version v1", "--version v2")
# Binance's public 1000PEPEUSDT perps daily klines for Dec 23 to 25, read at 8:52 PM Manila on Dec 25.
PEPE_KLINES = json.dumps([
    [1797984000000, "0.0040133", "0.0040147", "0.0038064", "0.0038858", "34637787311", 1798070399999,
     "134476033.4052346", 1050362, "16666226086", "64699548.6360535", "0"],
    [1798070400000, "0.0038857", "0.0039812", "0.0038410", "0.0039117", "35846536957", 1798156799999,
     "140220916.5923478", 1128205, "17541246566", "68637129.3694313", "0"],
    [1798156800000, "0.0039118", "0.0040740", "0.0038658", "0.0039848", "20203319786", 1798243199999,
     "80161230.1134246", 570979, "9766325691", "38702170.7564129", "0"],
]).encode()
# The same two coins' public perps klines at 1h and 4h, as Binance answered them on Dec 30, each
# row's twelve fields as sent: SOLUSDT from Dec 22 00:00 UTC (72 hourly and 18 four-hour candles,
# its first two days the daily rows above), and 1000PEPEUSDT from Dec 24 12:00 UTC (25 hourly
# candles) and from Dec 23 00:00 UTC (18 four-hour candles). Session Breakout's open buy entered
# at 09:47 UTC on Dec 24, inside the 09:00 hourly and 08:00 four-hour candles.
SOL_KLINES_1H = json.dumps([
    [1797897600000, "58.0100", "58.2800", "57.7800", "57.8200", "475319.17", 1797901199999,
     "27586998.608700", 49055, "231874.83", "13457917.929400", "0"],
    [1797901200000, "57.8300", "57.8300", "57.3600", "57.6100", "746399.12", 1797904799999,
     "42980554.483900", 61202, "345069.04", "19870069.371700", "0"],
    [1797904800000, "57.6000", "58.1900", "57.4500", "57.9100", "658488.01", 1797908399999,
     "38104081.299800", 64760, "342548.69", "19822508.930000", "0"],
    [1797908400000, "57.9100", "58.3100", "57.8600", "58.1300", "598633.07", 1797911999999,
     "34750106.316400", 55823, "325808.72", "18913743.388300", "0"],
    [1797912000000, "58.1300", "58.2200", "57.7800", "57.8200", "427649.12", 1797915599999,
     "24804009.554500", 44527, "211514.60", "12271504.591100", "0"],
    [1797915600000, "57.8200", "57.8400", "56.5500", "56.7600", "1352355.41", 1797919199999,
     "77183037.214600", 100260, "617942.75", "35271238.800700", "0"],
    [1797919200000, "56.7600", "57.0200", "56.5700", "56.7100", "732701.84", 1797922799999,
     "41593475.031200", 65304, "366456.95", "20803833.801100", "0"],
    [1797922800000, "56.7100", "57.0400", "56.4500", "56.9700", "734931.09", 1797926399999,
     "41732859.720200", 53904, "386218.66", "21933631.288600", "0"],
    [1797926400000, "56.9700", "57.6300", "56.6900", "57.5100", "787909.48", 1797929999999,
     "45042725.069700", 62473, "437375.41", "25010843.873000", "0"],
    [1797930000000, "57.5000", "57.7500", "57.2500", "57.3000", "582395.97", 1797933599999,
     "33491881.995700", 57270, "257362.91", "14803515.053700", "0"],
    [1797933600000, "57.3000", "57.9600", "57.2300", "57.8000", "588499.23", 1797937199999,
     "33924772.998000", 61120, "330574.95", "19056454.498900", "0"],
    [1797937200000, "57.8000", "57.9100", "57.3000", "57.3500", "431041.58", 1797940799999,
     "24855613.769000", 45271, "181049.52", "10443448.264300", "0"],
    [1797940800000, "57.3400", "57.5400", "57.0900", "57.2800", "526770.93", 1797944399999,
     "30196468.915500", 51304, "266561.18", "15282971.385400", "0"],
    [1797944400000, "57.2900", "57.3200", "57.0000", "57.1600", "592457.86", 1797947999999,
     "33860588.118500", 51926, "296406.88", "16944193.141100", "0"],
    [1797948000000, "57.1600", "57.6500", "57.1400", "57.6400", "806201.32", 1797951599999,
     "46314426.856200", 73497, "423013.72", "24298848.618300", "0"],
    [1797951600000, "57.6400", "57.7500", "57.0400", "57.6100", "1025611.15", 1797955199999,
     "58911327.743400", 79405, "498377.62", "28631063.934100", "0"],
    [1797955200000, "57.6200", "57.7800", "57.1500", "57.4100", "559341.78", 1797958799999,
     "32120342.730500", 52444, "289457.90", "16619662.085400", "0"],
    [1797958800000, "57.4200", "57.4400", "56.7800", "56.9900", "843466.78", 1797962399999,
     "48116908.270600", 67024, "408469.70", "23302907.532500", "0"],
    [1797962400000, "57.0000", "57.4900", "56.8700", "57.4400", "460132.54", 1797965999999,
     "26332816.520600", 47674, "246993.15", "14133510.529100", "0"],
    [1797966000000, "57.4400", "58.0900", "57.2400", "57.9300", "877949.45", 1797969599999,
     "50581953.688100", 61091, "473835.17", "27305310.911300", "0"],
    [1797969600000, "57.9300", "59.9100", "57.8500", "59.9000", "2492274.63", 1797973199999,
     "146967289.067100", 193116, "1326228.41", "78221505.948100", "0"],
    [1797973200000, "59.9000", "61.4000", "59.5600", "61.1700", "2752860.68", 1797976799999,
     "166594971.850200", 199544, "1424616.95", "86212823.943300", "0"],
    [1797976800000, "61.1700", "62.5100", "60.8800", "61.7900", "3414040.21", 1797980399999,
     "210326365.509400", 232523, "1676182.76", "103269034.907100", "0"],
    [1797980400000, "61.7800", "61.8300", "60.3300", "60.3900", "1466663.79", 1797983999999,
     "89453381.908400", 129556, "614903.52", "37495973.964400", "0"],
    [1797984000000, "60.4000", "60.5100", "59.2700", "59.4100", "1189451.52", 1797987599999,
     "71249314.954300", 108705, "502792.85", "30122638.552900", "0"],
    [1797987600000, "59.4100", "59.4300", "58.6600", "58.9200", "1183020.65", 1797991199999,
     "69825523.226000", 98652, "480296.84", "28369811.836200", "0"],
    [1797991200000, "58.9200", "58.9900", "57.9300", "58.9300", "1512064.51", 1797994799999,
     "88375903.739000", 129546, "838782.29", "49047033.150900", "0"],
    [1797994800000, "58.9300", "59.0200", "58.2700", "58.3500", "728448.57", 1797998399999,
     "42671948.021400", 81025, "365925.05", "21440958.152300", "0"],
    [1797998400000, "58.3400", "58.8300", "58.2500", "58.6000", "638573.17", 1798001999999,
     "37390778.979000", 62422, "345282.10", "20219103.757100", "0"],
    [1798002000000, "58.6100", "58.6500", "58.1500", "58.3600", "585657.04", 1798005599999,
     "34201012.285400", 64964, "264632.87", "15454118.824400", "0"],
    [1798005600000, "58.3700", "58.6400", "58.3300", "58.5400", "365560.00", 1798009199999,
     "21375469.553300", 48877, "206037.89", "12047148.296600", "0"],
    [1798009200000, "58.5400", "59.2300", "58.5200", "59.1900", "779952.71", 1798012799999,
     "45932911.091500", 67663, "419103.27", "24683990.993900", "0"],
    [1798012800000, "59.1900", "59.3400", "58.9500", "59.0300", "704509.09", 1798016399999,
     "41644346.199800", 60575, "331112.95", "19572890.724300", "0"],
    [1798016400000, "59.0300", "59.2000", "58.8100", "58.9800", "396715.67", 1798019999999,
     "23395773.533000", 45220, "199272.29", "11753131.863700", "0"],
    [1798020000000, "58.9800", "59.2600", "58.7800", "58.8900", "491782.30", 1798023599999,
     "29032941.724700", 48299, "227627.50", "13440908.547600", "0"],
    [1798023600000, "58.9000", "59.2000", "58.7300", "59.0300", "486476.34", 1798027199999,
     "28692804.757700", 44795, "258884.77", "15271791.619300", "0"],
    [1798027200000, "59.0400", "59.4000", "59.0100", "59.0600", "423430.35", 1798030799999,
     "25076612.802200", 51049, "200322.57", "11863984.905000", "0"],
    [1798030800000, "59.0600", "59.2000", "58.3500", "58.5400", "1165604.45", 1798034399999,
     "68443230.064000", 95449, "577536.52", "33927581.644300", "0"],
    [1798034400000, "58.5400", "58.8300", "58.0400", "58.4900", "1042596.65", 1798037999999,
     "60935666.571600", 103889, "502079.97", "29348592.721100", "0"],
    [1798038000000, "58.5000", "58.8700", "57.9000", "58.4700", "1102551.62", 1798041599999,
     "64298328.289300", 102434, "563647.21", "32880411.159200", "0"],
    [1798041600000, "58.4700", "58.8400", "58.4500", "58.5800", "543892.38", 1798045199999,
     "31889848.082500", 56603, "268196.19", "15726882.145700", "0"],
    [1798045200000, "58.5800", "59.1600", "58.5500", "59.0500", "636240.17", 1798048799999,
     "37466347.677100", 57885, "336943.33", "19842201.552300", "0"],
    [1798048800000, "59.0500", "59.8700", "58.9800", "59.5300", "986562.83", 1798052399999,
     "58700907.446800", 78702, "552329.45", "32865236.512700", "0"],
    [1798052400000, "59.5200", "59.7100", "59.2300", "59.3900", "589343.26", 1798055999999,
     "35016328.509500", 50454, "302859.39", "17997449.580000", "0"],
    [1798056000000, "59.3900", "59.6400", "59.1800", "59.2600", "806584.04", 1798059599999,
     "47891470.417300", 55806, "368775.52", "21897909.628600", "0"],
    [1798059600000, "59.2500", "59.3500", "58.6100", "58.8600", "970939.55", 1798063199999,
     "57155350.718000", 68821, "416410.55", "24511525.515600", "0"],
    [1798063200000, "58.8600", "59.3700", "58.6900", "58.9200", "762818.33", 1798066799999,
     "45048766.606700", 74170, "367627.09", "21702625.730100", "0"],
    [1798066800000, "58.9100", "59.2800", "58.7200", "59.1900", "460023.47", 1798070399999,
     "27161711.721800", 43062, "213611.59", "12619027.349000", "0"],
    [1798070400000, "59.1900", "59.3400", "58.8500", "58.9200", "580841.85", 1798073999999,
     "34313617.806600", 44901, "267900.48", "15828240.236400", "0"],
    [1798074000000, "58.9200", "59.1700", "58.7800", "59.0700", "369322.44", 1798077599999,
     "21793145.443200", 40151, "209067.88", "12336040.551800", "0"],
    [1798077600000, "59.0700", "59.2800", "59.0500", "59.1100", "303603.68", 1798081199999,
     "17960745.060600", 36563, "160678.19", "9506042.120300", "0"],
    [1798081200000, "59.1100", "59.1500", "58.8600", "59.0800", "350375.69", 1798084799999,
     "20668105.196100", 36770, "167018.69", "9854299.068700", "0"],
    [1798084800000, "59.0800", "59.2100", "59.0100", "59.1200", "227921.51", 1798088399999,
     "13471336.518700", 26747, "115561.86", "6830683.031800", "0"],
    [1798088400000, "59.1100", "59.7700", "59.0600", "59.6000", "801645.73", 1798091999999,
     "47636659.413200", 58862, "388545.55", "23095583.308300", "0"],
    [1798092000000, "59.6000", "59.8200", "59.3500", "59.5400", "515978.62", 1798095599999,
     "30744863.527900", 52478, "247808.00", "14766153.530400", "0"],
    [1798095600000, "59.5300", "59.8300", "59.4900", "59.7700", "531798.50", 1798099199999,
     "31745609.801900", 45869, "249537.08", "14896860.950100", "0"],
    [1798099200000, "59.7700", "60.4500", "59.7200", "60.1800", "956576.78", 1798102799999,
     "57527366.328600", 78631, "487383.92", "29310501.457300", "0"],
    [1798102800000, "60.1900", "60.6200", "60.0500", "60.4100", "948307.95", 1798106399999,
     "57248622.933900", 66598, "472102.16", "28502539.366500", "0"],
    [1798106400000, "60.4200", "60.5900", "60.2900", "60.3300", "438270.57", 1798109999999,
     "26476143.181600", 45683, "172685.54", "10433053.527600", "0"],
    [1798110000000, "60.3300", "60.5300", "60.1900", "60.4700", "626596.96", 1798113599999,
     "37834600.438400", 49061, "308413.88", "18624231.914400", "0"],
    [1798113600000, "60.4700", "60.6600", "60.3900", "60.6300", "466130.45", 1798117199999,
     "28219988.720200", 47078, "251931.19", "15253340.313800", "0"],
    [1798117200000, "60.6300", "60.8800", "60.3800", "60.4400", "974582.03", 1798120799999,
     "59073876.121100", 72347, "485925.17", "29462660.276900", "0"],
    [1798120800000, "60.4400", "61.2900", "60.1700", "61.0500", "1558315.60", 1798124399999,
     "94561001.504400", 113940, "841067.44", "51057848.612900", "0"],
    [1798124400000, "61.0400", "62.2600", "60.9300", "61.3600", "3029103.04", 1798127999999,
     "186564055.492700", 191646, "1495737.84", "92120696.668900", "0"],
    [1798128000000, "61.3700", "61.9100", "61.3000", "61.4800", "1211226.12", 1798131599999,
     "74627555.593300", 97916, "591271.21", "36430201.757500", "0"],
    [1798131600000, "61.4900", "61.5700", "60.8000", "61.1300", "1110971.68", 1798135199999,
     "68029940.899700", 90527, "480553.13", "29440586.958700", "0"],
    [1798135200000, "61.1300", "61.1500", "59.8500", "60.1700", "1721175.98", 1798138799999,
     "104136181.163100", 123748, "772611.85", "46747290.753800", "0"],
    [1798138800000, "60.1800", "60.2600", "59.6700", "59.7500", "878285.09", 1798142399999,
     "52604955.126100", 74304, "422090.08", "25284811.168800", "0"],
    [1798142400000, "59.7500", "60.3200", "59.5400", "60.2700", "836976.31", 1798145999999,
     "50161280.146600", 65694, "467851.85", "28042848.140900", "0"],
    [1798146000000, "60.2600", "60.4200", "60.0600", "60.3300", "537279.65", 1798149599999,
     "32358614.235300", 42713, "270197.02", "16276195.224900", "0"],
    [1798149600000, "60.3300", "61.3800", "60.2300", "60.8900", "1178767.48", 1798153199999,
     "71780666.466100", 96054, "621555.70", "37848822.502800", "0"],
    [1798153200000, "60.9000", "61.3800", "60.8600", "61.1900", "475609.57", 1798156799999,
     "29076988.179900", 48820, "252385.96", "15430267.226800", "0"],
]).encode()
SOL_KLINES_4H = json.dumps([
    [1797897600000, "58.0100", "58.3100", "57.3600", "58.1300", "2478839.37", 1797911999999,
     "143421740.708800", 230840, "1245301.28", "72064239.619400", "0"],
    [1797912000000, "58.1300", "58.2200", "56.4500", "56.9700", "3247637.46", 1797926399999,
     "185313381.520500", 263995, "1582132.96", "90280208.481500", "0"],
    [1797926400000, "56.9700", "57.9600", "56.6900", "57.3500", "2389846.26", 1797940799999,
     "137314993.832400", 226134, "1206362.79", "69314261.689900", "0"],
    [1797940800000, "57.3400", "57.7500", "57.0000", "57.6100", "2951041.26", 1797955199999,
     "169282811.633600", 256132, "1484359.40", "85157077.078900", "0"],
    [1797955200000, "57.6200", "58.0900", "56.7800", "57.9300", "2740890.55", 1797969599999,
     "157152021.209800", 228233, "1418755.92", "81361391.058300", "0"],
    [1797969600000, "57.9300", "62.5100", "57.8500", "60.3900", "10125839.31", 1797983999999,
     "613342008.335100", 754739, "5041931.64", "305199338.762900", "0"],
    [1797984000000, "60.4000", "60.5100", "57.9300", "58.3500", "4612985.25", 1797998399999,
     "272122689.940700", 417928, "2187797.03", "128980441.692300", "0"],
    [1797998400000, "58.3400", "59.2300", "58.1500", "59.1900", "2369742.92", 1798012799999,
     "138900171.909200", 243926, "1235056.13", "72404361.872000", "0"],
    [1798012800000, "59.1900", "59.3400", "58.7300", "59.0300", "2079483.40", 1798027199999,
     "122765866.215200", 198889, "1016897.51", "60038722.754900", "0"],
    [1798027200000, "59.0400", "59.4000", "57.9000", "58.4700", "3734183.07", 1798041599999,
     "218753837.727100", 352821, "1843586.27", "108020570.429600", "0"],
    [1798041600000, "58.4700", "59.8700", "58.4500", "59.3900", "2756038.64", 1798055999999,
     "163073431.715900", 243644, "1460328.36", "86431769.790700", "0"],
    [1798056000000, "59.3900", "59.6400", "58.6100", "59.1900", "3000365.39", 1798070399999,
     "177257299.463800", 241859, "1366424.75", "80731088.223300", "0"],
    [1798070400000, "59.1900", "59.3400", "58.7800", "59.0800", "1604143.66", 1798084799999,
     "94735613.506500", 158385, "804665.24", "47524621.977200", "0"],
    [1798084800000, "59.0800", "59.8300", "59.0100", "59.7700", "2077344.36", 1798099199999,
     "123598469.261700", 183956, "1001452.49", "59589280.820600", "0"],
    [1798099200000, "59.7700", "60.6200", "59.7200", "60.4700", "2969752.26", 1798113599999,
     "179086732.882500", 239973, "1440585.50", "86870326.265800", "0"],
    [1798113600000, "60.4700", "62.2600", "60.1700", "61.3600", "6028131.12", 1798127999999,
     "368418921.838400", 425011, "3074661.64", "187894545.872500", "0"],
    [1798128000000, "61.3700", "61.9100", "59.6700", "59.7500", "4921658.87", 1798142399999,
     "299398632.782200", 386495, "2266526.27", "137902890.638800", "0"],
    [1798142400000, "59.7500", "61.3800", "59.5400", "61.1900", "3028633.01", 1798156799999,
     "183377549.027900", 253281, "1611990.53", "97598133.095400", "0"],
]).encode()
PEPE_KLINES_1H = json.dumps([
    [1798113600000, "0.0039326", "0.0039334", "0.0039105", "0.0039171", "1045274068", 1798117199999,
     "4098458.0196521", 32018, "474611121", "1861033.2787657", "0"],
    [1798117200000, "0.0039171", "0.0039332", "0.0038973", "0.0038993", "1445072554", 1798120799999,
     "5652953.8115424", 41758, "716698069", "2804924.3516335", "0"],
    [1798120800000, "0.0038994", "0.0039241", "0.0038555", "0.0039185", "2920524108", 1798124399999,
     "11366834.0832517", 80920, "1471502111", "5729190.0614433", "0"],
    [1798124400000, "0.0039185", "0.0039735", "0.0039085", "0.0039388", "4317655823", 1798127999999,
     "17006678.6325124", 125391, "2158705755", "8504330.4823698", "0"],
    [1798128000000, "0.0039390", "0.0039812", "0.0039254", "0.0039470", "2241237030", 1798131599999,
     "8864777.5445590", 77045, "1104633821", "4369748.5917614", "0"],
    [1798131600000, "0.0039470", "0.0039548", "0.0039151", "0.0039289", "1698146882", 1798135199999,
     "6685366.1050246", 58035, "684797504", "2697257.2686578", "0"],
    [1798135200000, "0.0039288", "0.0039298", "0.0038618", "0.0039005", "2728432671", 1798138799999,
     "10622451.5699992", 91506, "1093057356", "4257459.7605863", "0"],
    [1798138800000, "0.0039005", "0.0039036", "0.0038672", "0.0038698", "1307792991", 1798142399999,
     "5077777.2953322", 49927, "510401587", "1981904.3765713", "0"],
    [1798142400000, "0.0038698", "0.0038777", "0.0038410", "0.0038702", "1839686471", 1798145999999,
     "7094439.6883332", 58687, "804260705", "3102734.6338485", "0"],
    [1798146000000, "0.0038702", "0.0038775", "0.0038578", "0.0038643", "757427676", 1798149599999,
     "2929125.6999238", 29162, "472524200", "1827372.5235100", "0"],
    [1798149600000, "0.0038643", "0.0039249", "0.0038582", "0.0038993", "1765749881", 1798153199999,
     "6881329.1782637", 58224, "934711624", "3641850.4863835", "0"],
    [1798153200000, "0.0038992", "0.0039270", "0.0038968", "0.0039117", "1684731772", 1798156799999,
     "6590995.1486942", 41295, "1006856380", "3939875.6629370", "0"],
    [1798156800000, "0.0039118", "0.0039148", "0.0038844", "0.0038879", "930285859", 1798160399999,
     "3625596.3507487", 32985, "439577853", "1712990.8708497", "0"],
    [1798160400000, "0.0038879", "0.0039017", "0.0038687", "0.0038828", "756635629", 1798163999999,
     "2938672.4389884", 29046, "402219802", "1562424.0007627", "0"],
    [1798164000000, "0.0038827", "0.0038924", "0.0038701", "0.0038768", "676914566", 1798167599999,
     "2626084.1104414", 28119, "363774902", "1411374.6991393", "0"],
    [1798167600000, "0.0038769", "0.0038951", "0.0038658", "0.0038903", "722706313", 1798171199999,
     "2801544.7748507", 27622, "379707419", "1472241.9731364", "0"],
    [1798171200000, "0.0038903", "0.0038965", "0.0038752", "0.0038839", "554446661", 1798174799999,
     "2155025.7932124", 23894, "260063785", "1010936.6631379", "0"],
    [1798174800000, "0.0038838", "0.0039270", "0.0038812", "0.0039107", "1152335909", 1798178399999,
     "4503035.9176931", 35564, "669055861", "2615091.8413575", "0"],
    [1798178400000, "0.0039108", "0.0039224", "0.0039067", "0.0039125", "744252017", 1798181999999,
     "2913820.6233383", 26412, "420681947", "1646916.9648396", "0"],
    [1798182000000, "0.0039124", "0.0039573", "0.0038927", "0.0039445", "1901322789", 1798185599999,
     "7464628.1452836", 49328, "922945188", "3626690.4166900", "0"],
    [1798185600000, "0.0039445", "0.0039507", "0.0039156", "0.0039421", "1384141404", 1798189199999,
     "5444681.2958542", 45268, "731079847", "2875336.9524287", "0"],
    [1798189200000, "0.0039421", "0.0039678", "0.0039269", "0.0039550", "1400492608", 1798192799999,
     "5528719.1265137", 45392, "753181205", "2973809.0780280", "0"],
    [1798192800000, "0.0039551", "0.0040670", "0.0039551", "0.0040542", "5031267398", 1798196399999,
     "20282811.3674040", 102314, "2149895071", "8657892.6208891", "0"],
    [1798196400000, "0.0040542", "0.0040740", "0.0040008", "0.0040138", "2851801974", 1798199999999,
     "11496756.2309257", 70411, "1377288709", "5551226.0690791", "0"],
    [1798200000000, "0.0040138", "0.0040289", "0.0039683", "0.0039810", "2127985420", 1798203599999,
     "8504326.7655029", 56043, "913936909", "3653233.3082899", "0"],
]).encode()
PEPE_KLINES_4H = json.dumps([
    [1797984000000, "0.0040133", "0.0040147", "0.0038501", "0.0038597", "8761614095", 1797998399999,
     "34361914.1193350", 234497, "3833975005", "15039198.7071756", "0"],
    [1797998400000, "0.0038593", "0.0038910", "0.0038064", "0.0038684", "5499519981", 1798012799999,
     "21168221.7364517", 172207, "2830356201", "10897642.9179206", "0"],
    [1798012800000, "0.0038685", "0.0038837", "0.0038335", "0.0038694", "4011055595", 1798027199999,
     "15482884.0682740", 128839, "1966097008", "7590214.9343803", "0"],
    [1798027200000, "0.0038695", "0.0039008", "0.0038086", "0.0038696", "7081418647", 1798041599999,
     "27316398.1486328", 226198, "3402719016", "13131894.1936076", "0"],
    [1798041600000, "0.0038696", "0.0039317", "0.0038437", "0.0039208", "4529367641", 1798055999999,
     "17583688.2522910", 139570, "2348080153", "9115989.6253015", "0"],
    [1798056000000, "0.0039208", "0.0039386", "0.0038689", "0.0038858", "4754811352", 1798070399999,
     "18562927.0802501", 149051, "2284998703", "8924608.2576679", "0"],
    [1798070400000, "0.0038857", "0.0039149", "0.0038776", "0.0039006", "2648677518", 1798084799999,
     "10325029.1471363", 98032, "1290744017", "5030641.7840812", "0"],
    [1798084800000, "0.0039006", "0.0039379", "0.0038861", "0.0039056", "3726734268", 1798099199999,
     "14565920.2819276", 122561, "1864140707", "7287733.3182143", "0"],
    [1798099200000, "0.0039055", "0.0039543", "0.0039034", "0.0039326", "5719393244", 1798113599999,
     "22458780.3861954", 163644, "2953601609", "11601072.7886677", "0"],
    [1798113600000, "0.0039326", "0.0039735", "0.0038555", "0.0039388", "9728526553", 1798127999999,
     "38124924.5469586", 280087, "4821517056", "18899478.1742123", "0"],
    [1798128000000, "0.0039390", "0.0039812", "0.0038618", "0.0038698", "7975609574", 1798142399999,
     "31250372.5149150", 276513, "3392890268", "13306369.9975768", "0"],
    [1798142400000, "0.0038698", "0.0039270", "0.0038410", "0.0039117", "6047595800", 1798156799999,
     "23495889.7152149", 187368, "3218352909", "12511833.3066790", "0"],
    [1798156800000, "0.0039118", "0.0039148", "0.0038658", "0.0038903", "3086542367", 1798171199999,
     "11991897.6750292", 117772, "1585279976", "6159031.5438881", "0"],
    [1798171200000, "0.0038903", "0.0039573", "0.0038752", "0.0039445", "4352357376", 1798185599999,
     "17036510.4795274", 135198, "2272746781", "8899635.8860250", "0"],
    [1798185600000, "0.0039445", "0.0040740", "0.0039156", "0.0040138", "10667703384", 1798199999999,
     "42752968.0206976", 263385, "5011444832", "20058264.7204249", "0"],
    [1798200000000, "0.0040138", "0.0040289", "0.0038824", "0.0039250", "11157309205", 1798214399999,
     "43993801.1192667", 283104, "5267019171", "20765264.7945495", "0"],
    [1798214400000, "0.0039248", "0.0039514", "0.0038858", "0.0038972", "4171367314", 1798228799999,
     "16321862.4184453", 142783, "2150471303", "8415837.1022038", "0"],
    [1798228800000, "0.0038971", "0.0039681", "0.0038638", "0.0039243", "5439005634", 1798243199999,
     "21320593.9888702", 181140, "2419627422", "9483286.5875127", "0"],
]).encode()


def scanner_edit(raw, change):
    """A copy of a JSON record with change applied to its parsed body."""
    body = json.loads(raw)
    change(body)
    return json.dumps(body).encode()


class FakePracticeBox:
    """Stands in for incus: answers file pulls from each version folder of each paper run and of
    the scanner (files["kalman-supertrend"] is that run's v1, files["kalman-supertrend/v2"] its
    v2; files["scanner"] is the scanner's v1), lists each one's version folders, and answers the
    practice box's docker inspect and top, by container, the way the box answers them.

    pilots holds each Strategy Lab pilot's v1 records by slug, and pilot_versions the records of
    any version by slug then version name. A pilot's runner writes them under its own state root
    (pilot_in="state") and its staged code sits in the strategy's own folder (pilot_in="staged");
    only the folder named holds the records, and the other answers Not Found. Each root lists the
    version folders it holds, and the staged root also lists a pilot_code version, a folder with
    only its code, as an install leaves it. A root named in fail_lists fails when listed.
    processes is the practice box's `ps -eo args` listing, or None when the listing fails."""

    def __init__(self, files=None, fail_pulls=False, containers=None, pilots=None, pilot_in="state",
                 processes="", pilot_versions=None, pilot_code=None, fail_lists=()):
        if files is None:
            files = {
                "session-breakout": {"state.json": DRY_RUN_STATE, "events.jsonl": DRY_RUN_EVENTS},
                "squeeze-breakout": {"state.json": SQUEEZE_STATE, "events.jsonl": SQUEEZE_EVENTS},
            }
        if containers is None:
            containers = {
                "hb-session-breakout": (SESSION_INSPECT, SESSION_TOP),
                "hb-squeeze-breakout": (SQUEEZE_INSPECT, SQUEEZE_TOP),
            }
        self.files = files
        self.containers = containers
        self.fail_pulls = fail_pulls
        self.pilots = {slug: {"v1": records} for slug, records in (pilots or {}).items()}
        for slug, versions in (pilot_versions or {}).items():
            self.pilots.setdefault(slug, {}).update(versions)
        self.pilot_in = pilot_in
        self.pilot_code = pilot_code or {}
        self.fail_lists = set(fail_lists)
        self.processes = processes
        self.calls = []

    def pulled(self):
        return [call[call.index("pull") + 1] for call in self.calls if "pull" in call]

    def listed(self):
        return [call[call.index("query") + 1] for call in self.calls if "query" in call]

    def version_folders(self, name):
        return {
            ("v1" if key == name else key.split("/", 1)[1]): folder
            for key, folder in self.files.items()
            if key == name or key.startswith(f"{name}/")
        }

    def scanner_folders(self):
        return self.version_folders("scanner")

    def pilot_pull(self, path):
        """(True, the file's bytes or None) for a pull inside a pilot's state folder or its staged
        folder, (False, None) for any other path."""
        at_state = PILOT_STATE_PULL_RE.fullmatch(path)
        staged = DRY_RUN_PULL_RE.fullmatch(path)
        if at_state:
            slug, version, name, home = at_state.group(1), at_state.group(2), at_state.group(3), "state"
        elif staged and staged.group(1) in server.STRATEGY_LAB_BY_SLUG:
            slug, version, name, home = staged.group(1), staged.group(2), staged.group(3), "staged"
        else:
            return False, None
        holds = home == self.pilot_in and version in self.pilots.get(slug, {})
        return True, self.pilots[slug][version].get(name) if holds else None

    def pilot_listing(self, path):
        """(True, the version folders a pilot's state root or staged root holds, or None when it
        is not there) for a listing of a pilot's folder, (False, None) for any other path."""
        at_state = PILOT_STATE_LIST_RE.fullmatch(path)
        staged = PILOT_STAGED_LIST_RE.fullmatch(path)
        if at_state and at_state.group(1) in server.STRATEGY_LAB_BY_SLUG:
            slug, home = at_state.group(1), "state"
        elif staged and staged.group(1) in server.STRATEGY_LAB_BY_SLUG:
            slug, home = staged.group(1), "staged"
        else:
            return False, None
        names = set(self.pilots.get(slug, {})) if home == self.pilot_in else set()
        if home == "staged":
            names |= set(self.pilot_code.get(slug, ()))
        return True, sorted(names) or None

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        text = kwargs.get("text")

        def answer(code, out=b"", err=b""):
            if text:
                out, err = out.decode(), err.decode()
            return subprocess.CompletedProcess(argv, code, out, err)

        if "query" in argv:
            path = argv[argv.index("query") + 1]
            in_pilot, folders = self.pilot_listing(path)
            if in_pilot:
                if self.fail_pulls or path.split("path=")[1] in self.fail_lists:
                    return answer(1, err=b"Error: permission denied")
                if folders is None:
                    return answer(1, err=b"Error: Not Found")
                return answer(0, json.dumps(folders).encode() + b"\n")
            if path != SCANNER_LIST_PATH and path not in DRY_RUN_LIST_PATHS:
                raise AssertionError(f"listing outside the paper runs' records: {path}")
            if self.fail_pulls:
                return answer(1, err=b"Error: permission denied")
            name = "scanner" if path == SCANNER_LIST_PATH else DRY_RUN_LIST_PATHS[path]
            versions = sorted(self.version_folders(name))
            if not versions:
                return answer(1, err=b"Error: Not Found")
            return answer(0, json.dumps(versions).encode() + b"\n")
        if "pull" in argv:
            path = argv[argv.index("pull") + 1]
            in_pilot, record = self.pilot_pull(path)
            if in_pilot:
                if self.fail_pulls:
                    return answer(1, err=b"Error: permission denied")
                return answer(0, record) if record is not None else answer(1, err=b"Error: Not Found")
            scanner = SCANNER_PULL_RE.fullmatch(path)
            match = scanner or DRY_RUN_PULL_RE.fullmatch(path)
            if not match:
                raise AssertionError(f"pull outside a paper run's folder: {path}")
            if self.fail_pulls:
                return answer(1, err=b"Error: permission denied")
            if scanner:
                folder, name = self.scanner_folders().get(scanner.group(1), {}), scanner.group(2)
            else:
                folder, name = self.version_folders(match.group(1)).get(match.group(2), {}), match.group(3)
            if name in folder:
                return answer(0, folder[name])
            # Incus gives the same answer for a missing file and a missing folder.
            return answer(1, err=b"Error: Not Found")
        if "inspect" in argv:
            container = argv[argv.index("container") + 1]
            if container not in self.containers:
                return answer(1, err=f"Error response from daemon: No such container: {container}\n".encode())
            return answer(0, self.containers[container][0].encode())
        if "top" in argv:
            return answer(0, self.containers[argv[argv.index("top") + 1]][1].encode())
        if "ps" in argv and argv[-1] == "{{.Names}}":
            names = []
            for name, (inspected, _top) in self.containers.items():
                try:
                    state = json.loads(inspected)
                except ValueError:
                    continue
                if isinstance(state, dict) and state.get("Status") == "running":
                    names.append(name)
            return answer(0, ("\n".join(names) + "\n").encode() if names else b"")
        if argv[-3:] == ["ps", "-eo", "args"]:
            if self.processes is None:
                return answer(1, err=b"Error: command not found")
            return answer(0, self.processes.encode())
        raise AssertionError(f"unexpected command {argv}")


def keep_every_v1(test):
    """Shows every strategy's own v1 run card for the rest of one test. Every v1 is retired now,
    but the run card and Dashboard row these tests check are the ones each later follower run
    still uses; the tests feed them the real v1 records Session Breakout and Squeeze Breakout
    wrote. The Scanner's own v1 stays retired."""
    rows = {
        slug: (
            {**row, "retired_versions": frozenset(), "scanner_only": False}
            if row["paper_run"] else row
        )
        for slug, row in server.STRATEGY_BY_SLUG.items()
    }
    patcher = mock.patch.object(server, "STRATEGY_BY_SLUG", rows)
    patcher.start()
    test.addCleanup(patcher.stop)


# XRPUSDT's perps candles for the same three days as SOL_KLINES, from Binance's public klines.
XRP_KLINES = json.dumps([
    [1797897600000, "0.7541", "0.8017", "0.7349", "0.7793", "771728054.4", 1797983999999,
     "585503026.94476", 1486730, "381807039.6", "289752651.42281", "0"],
    [1797984000000, "0.7794", "0.7800", "0.7532", "0.7750", "535306590.4", 1798070399999,
     "410671299.19204", 1186212, "273852905.6", "210094599.60489", "0"],
    [1798070400000, "0.7749", "0.8256", "0.7716", "0.8108", "949992386.7", 1798156799999,
     "760529071.90549", 1696051, "488416688.1", "390894815.01188", "0"],
]).encode()
XRP_KLINES_1H = json.dumps([
    [1797897600000, "0.7541", "0.7557", "0.7521", "0.7521", "9606361.0", 1797901199999,
     "7239501.57689", 32791, "4221455.3", "3181391.34808", "0"],
    [1797901200000, "0.7522", "0.7536", "0.7489", "0.7519", "19072354.6", 1797904799999,
     "14317661.16831", 40954, "9184855.6", "6895694.83776", "0"],
    [1797904800000, "0.7519", "0.7577", "0.7505", "0.7535", "17334639.2", 1797908399999,
     "13065570.94708", 44827, "9651185.2", "7271725.57135", "0"],
    [1797908400000, "0.7536", "0.7581", "0.7532", "0.7563", "15984141.6", 1797911999999,
     "12078492.25284", 34994, "8024709.7", "6064361.28220", "0"],
    [1797912000000, "0.7563", "0.7593", "0.7535", "0.7542", "15469182.5", 1797915599999,
     "11702724.21186", 31481, "7397293.6", "5596567.63685", "0"],
    [1797915600000, "0.7542", "0.7544", "0.7392", "0.7419", "56165618.4", 1797919199999,
     "41830782.27592", 89976, "25300452.9", "18847013.60569", "0"],
    [1797919200000, "0.7420", "0.7447", "0.7374", "0.7385", "27144091.7", 1797922799999,
     "20091955.96967", 52644, "11648230.8", "8624567.44598", "0"],
    [1797922800000, "0.7385", "0.7420", "0.7364", "0.7420", "17404682.1", 1797926399999,
     "12864841.41248", 32221, "8926053.6", "6597659.81553", "0"],
    [1797926400000, "0.7419", "0.7490", "0.7404", "0.7479", "22508869.2", 1797929999999,
     "16770481.96936", 45850, "11477995.2", "8553321.98624", "0"],
    [1797930000000, "0.7478", "0.7512", "0.7464", "0.7469", "18997800.7", 1797933599999,
     "14218599.20350", 41501, "8494386.2", "6358293.89254", "0"],
    [1797933600000, "0.7470", "0.7526", "0.7460", "0.7497", "16402864.0", 1797937199999,
     "12294123.69153", 38119, "9359307.5", "7016883.05545", "0"],
    [1797937200000, "0.7497", "0.7500", "0.7434", "0.7436", "15769286.4", 1797940799999,
     "11778413.52531", 33231, "6775484.1", "5063207.57533", "0"],
    [1797940800000, "0.7436", "0.7458", "0.7401", "0.7406", "19745136.3", 1797944399999,
     "14671690.27355", 40611, "9351398.3", "6949596.16613", "0"],
    [1797944400000, "0.7406", "0.7415", "0.7383", "0.7391", "23168239.7", 1797947999999,
     "17149526.18002", 40438, "11473220.6", "8494079.97898", "0"],
    [1797948000000, "0.7390", "0.7442", "0.7389", "0.7433", "36271034.1", 1797951599999,
     "26913878.11353", 59189, "16647575.5", "12352075.13263", "0"],
    [1797951600000, "0.7432", "0.7463", "0.7371", "0.7443", "32401228.8", 1797955199999,
     "24052359.14381", 60991, "16566253.8", "12300823.09021", "0"],
    [1797955200000, "0.7443", "0.7463", "0.7390", "0.7390", "15403442.7", 1797958799999,
     "11422194.38113", 42816, "7355362.6", "5454081.07453", "0"],
    [1797958800000, "0.7391", "0.7391", "0.7349", "0.7369", "25397800.8", 1797962399999,
     "18716429.61956", 43705, "12312917.6", "9074652.00042", "0"],
    [1797962400000, "0.7369", "0.7432", "0.7355", "0.7420", "13855893.5", 1797965999999,
     "10245245.90221", 38396, "7941716.2", "5872580.69371", "0"],
    [1797966000000, "0.7421", "0.7473", "0.7407", "0.7458", "18112894.9", 1797969599999,
     "13463453.73498", 40290, "9170387.5", "6816458.33372", "0"],
    [1797969600000, "0.7459", "0.7689", "0.7455", "0.7686", "87986916.9", 1797973199999,
     "66780355.62693", 153067, "46974156.1", "35625506.32803", "0"],
    [1797973200000, "0.7687", "0.7872", "0.7661", "0.7856", "96073302.0", 1797976799999,
     "74588211.17155", 180723, "48932326.9", "37972033.37540", "0"],
    [1797976800000, "0.7857", "0.8017", "0.7794", "0.7895", "112523758.5", 1797980399999,
     "88779169.68339", 189195, "56223960.0", "44373457.51467", "0"],
    [1797980400000, "0.7896", "0.7902", "0.7782", "0.7793", "38928514.8", 1797983999999,
     "30467364.90935", 78720, "18396354.8", "14396619.68138", "0"],
    [1797984000000, "0.7794", "0.7800", "0.7691", "0.7701", "48403265.0", 1797987599999,
     "37475719.89478", 78455, "23351695.9", "18072653.16335", "0"],
    [1797987600000, "0.7701", "0.7731", "0.7653", "0.7679", "26853781.8", 1797991199999,
     "20655490.64526", 64205, "14312134.4", "11010657.03675", "0"],
    [1797991200000, "0.7680", "0.7692", "0.7586", "0.7671", "32968831.9", 1797994799999,
     "25169272.03099", 81076, "17999471.8", "13742731.71423", "0"],
    [1797994800000, "0.7672", "0.7683", "0.7608", "0.7623", "19712099.6", 1797998399999,
     "15060975.01794", 57025, "10369366.2", "7923935.38364", "0"],
    [1797998400000, "0.7623", "0.7686", "0.7612", "0.7661", "15675542.0", 1798001999999,
     "11995720.90861", 42894, "8423732.3", "6444547.77474", "0"],
    [1798002000000, "0.7662", "0.7666", "0.7611", "0.7641", "13751226.2", 1798005599999,
     "10503313.92855", 41472, "7663699.6", "5853822.12681", "0"],
    [1798005600000, "0.7641", "0.7679", "0.7640", "0.7664", "11291428.9", 1798009199999,
     "8649980.13118", 32809, "5952840.7", "4559746.40514", "0"],
    [1798009200000, "0.7664", "0.7749", "0.7654", "0.7746", "20698797.2", 1798012799999,
     "15941631.28849", 45581, "11879346.1", "9149954.38948", "0"],
    [1798012800000, "0.7746", "0.7755", "0.7698", "0.7699", "24051379.3", 1798016399999,
     "18573067.19054", 44987, "12372200.4", "9554821.55775", "0"],
    [1798016400000, "0.7699", "0.7733", "0.7696", "0.7698", "11707050.3", 1798019999999,
     "9026953.88905", 31590, "6048112.3", "4663912.57265", "0"],
    [1798020000000, "0.7697", "0.7730", "0.7670", "0.7675", "15720865.1", 1798023599999,
     "12102633.68297", 34603, "7068794.0", "5443049.30688", "0"],
    [1798023600000, "0.7675", "0.7678", "0.7639", "0.7655", "19257144.8", 1798027199999,
     "14747093.72600", 37735, "9724199.4", "7446748.02367", "0"],
    [1798027200000, "0.7655", "0.7697", "0.7651", "0.7661", "15608010.4", 1798030799999,
     "11976364.58096", 37288, "7133992.4", "5473742.47601", "0"],
    [1798030800000, "0.7661", "0.7675", "0.7571", "0.7582", "35366107.2", 1798034399999,
     "26943217.06994", 72610, "16427697.8", "12513453.94363", "0"],
    [1798034400000, "0.7582", "0.7615", "0.7532", "0.7575", "38557409.6", 1798037999999,
     "29194201.79607", 81182, "18841430.7", "14267337.09010", "0"],
    [1798038000000, "0.7575", "0.7634", "0.7533", "0.7616", "28187621.1", 1798041599999,
     "21362674.24846", 62055, "15368726.5", "11648625.89600", "0"],
    [1798041600000, "0.7616", "0.7648", "0.7608", "0.7618", "15584718.5", 1798045199999,
     "11885357.05620", 41291, "7769159.0", "5925912.53623", "0"],
    [1798045200000, "0.7618", "0.7682", "0.7614", "0.7667", "21685043.2", 1798048799999,
     "16582359.11927", 45375, "10960659.5", "8380914.92904", "0"],
    [1798048800000, "0.7668", "0.7742", "0.7665", "0.7719", "27236981.9", 1798052399999,
     "21002996.98035", 56269, "13863767.7", "10690208.58314", "0"],
    [1798052400000, "0.7719", "0.7742", "0.7699", "0.7702", "16421738.3", 1798055999999,
     "12670574.60002", 38177, "7546532.8", "5823127.87608", "0"],
    [1798056000000, "0.7703", "0.7754", "0.7700", "0.7726", "18193127.5", 1798059599999,
     "14045555.37142", 38500, "10617978.9", "8196939.50556", "0"],
    [1798059600000, "0.7726", "0.7736", "0.7680", "0.7706", "20025522.1", 1798063199999,
     "15414151.20983", 37583, "8933577.0", "6876706.99138", "0"],
    [1798063200000, "0.7707", "0.7776", "0.7704", "0.7728", "28069099.5", 1798066799999,
     "21736646.47160", 54112, "15384027.5", "11912069.21008", "0"],
    [1798066800000, "0.7728", "0.7763", "0.7705", "0.7750", "10279799.0", 1798070399999,
     "7955348.35356", 29338, "5839762.7", "4518981.11255", "0"],
    [1798070400000, "0.7749", "0.7770", "0.7718", "0.7730", "11349820.2", 1798073999999,
     "8788121.20482", 29917, "5563149.1", "4307262.23224", "0"],
    [1798074000000, "0.7730", "0.7759", "0.7716", "0.7743", "9084124.0", 1798077599999,
     "7030895.61287", 28808, "5704633.6", "4414876.52833", "0"],
    [1798077600000, "0.7743", "0.7768", "0.7738", "0.7759", "19470103.3", 1798081199999,
     "15090517.10306", 32920, "11765545.7", "9119025.76069", "0"],
    [1798081200000, "0.7759", "0.7796", "0.7737", "0.7790", "33196004.4", 1798084799999,
     "25778195.92407", 44595, "18260103.4", "14182405.09814", "0"],
    [1798084800000, "0.7790", "0.7839", "0.7777", "0.7813", "19087298.0", 1798088399999,
     "14898478.15177", 37533, "10184632.2", "7949431.63327", "0"],
    [1798088400000, "0.7813", "0.7876", "0.7806", "0.7851", "22513276.1", 1798091999999,
     "17656497.07224", 44911, "12572693.1", "9859064.76376", "0"],
    [1798092000000, "0.7851", "0.7907", "0.7843", "0.7848", "24321964.5", 1798095599999,
     "19146030.13143", 46059, "10754602.5", "8468317.74309", "0"],
    [1798095600000, "0.7847", "0.7904", "0.7846", "0.7897", "24617267.5", 1798099199999,
     "19385229.54148", 41588, "12338146.4", "9715613.13595", "0"],
    [1798099200000, "0.7897", "0.7940", "0.7891", "0.7911", "28545699.5", 1798102799999,
     "22603940.15104", 51567, "14813239.6", "11730636.71645", "0"],
    [1798102800000, "0.7911", "0.7930", "0.7883", "0.7887", "36913172.3", 1798106399999,
     "29192628.16911", 52211, "19049917.3", "15066224.45171", "0"],
    [1798106400000, "0.7887", "0.7907", "0.7858", "0.7859", "17533816.8", 1798109999999,
     "13825745.62235", 38422, "7915050.7", "6242332.15833", "0"],
    [1798110000000, "0.7859", "0.7898", "0.7837", "0.7885", "40684728.7", 1798113599999,
     "32027611.88382", 54188, "21420577.0", "16864441.76844", "0"],
    [1798113600000, "0.7884", "0.7907", "0.7867", "0.7880", "21223714.7", 1798117199999,
     "16736557.68100", 40744, "10386976.8", "8190872.70628", "0"],
    [1798117200000, "0.7880", "0.7949", "0.7879", "0.7935", "41726499.9", 1798120799999,
     "33053604.04994", 61615, "21579283.7", "17094028.09640", "0"],
    [1798120800000, "0.7935", "0.8177", "0.7907", "0.8113", "111881210.7", 1798124399999,
     "89748036.98137", 150483, "59426420.4", "47688806.80293", "0"],
    [1798124400000, "0.8114", "0.8256", "0.8098", "0.8200", "154454744.4", 1798127999999,
     "126267520.40916", 217125, "79105263.4", "64662275.95075", "0"],
    [1798128000000, "0.8201", "0.8208", "0.8130", "0.8186", "58709405.6", 1798131599999,
     "47971233.53410", 116758, "29831048.9", "24374370.51653", "0"],
    [1798131600000, "0.8185", "0.8213", "0.8081", "0.8166", "49946822.4", 1798135199999,
     "40643532.94753", 100137, "23879301.2", "19434010.79799", "0"],
    [1798135200000, "0.8166", "0.8169", "0.7977", "0.8036", "69437815.0", 1798138799999,
     "56080050.32877", 137050, "31815321.5", "25697582.57835", "0"],
    [1798138800000, "0.8035", "0.8044", "0.7941", "0.7974", "28887834.8", 1798142399999,
     "23062060.40009", 79611, "14095023.1", "11252888.94553", "0"],
    [1798142400000, "0.7974", "0.8003", "0.7914", "0.7997", "29133578.1", 1798145999999,
     "23179743.86509", 69306, "16359199.9", "13017251.39318", "0"],
    [1798146000000, "0.7997", "0.8003", "0.7958", "0.7978", "21418318.1", 1798149599999,
     "17095382.14307", 55380, "11766477.1", "9391565.71971", "0"],
    [1798149600000, "0.7978", "0.8130", "0.7962", "0.8082", "49275243.1", 1798153199999,
     "39716926.20010", 102758, "26005975.3", "20961255.86789", "0"],
    [1798153200000, "0.8082", "0.8143", "0.8078", "0.8108", "26579924.6", 1798156799999,
     "21550532.79721", 62365, "13824106.2", "11210273.64594", "0"],
]).encode()
XRP_KLINES_4H = json.dumps([
    [1797897600000, "0.7541", "0.7581", "0.7489", "0.7563", "61997496.4", 1797911999999,
     "46701225.94512", 153566, "31082205.8", "23413173.03939", "0"],
    [1797912000000, "0.7563", "0.7593", "0.7364", "0.7420", "116183574.7", 1797926399999,
     "86490303.86993", 206322, "53272030.9", "39665808.50405", "0"],
    [1797926400000, "0.7419", "0.7526", "0.7404", "0.7436", "73678820.3", 1797940799999,
     "55061618.38970", 158701, "36107173.0", "26991706.50956", "0"],
    [1797940800000, "0.7436", "0.7463", "0.7371", "0.7443", "111585638.9", 1797955199999,
     "82787453.71091", 201229, "54038448.2", "40096574.36795", "0"],
    [1797955200000, "0.7443", "0.7473", "0.7349", "0.7458", "72770031.9", 1797969599999,
     "53847323.63788", 165207, "36780383.9", "27217772.10238", "0"],
    [1797969600000, "0.7459", "0.8017", "0.7455", "0.7793", "335512492.2", 1797983999999,
     "260615101.39122", 601705, "170526797.8", "132367616.89948", "0"],
    [1797984000000, "0.7794", "0.7800", "0.7586", "0.7623", "127937978.3", 1797998399999,
     "98361457.58897", 280761, "66032668.3", "50749977.29797", "0"],
    [1797998400000, "0.7623", "0.7749", "0.7611", "0.7746", "61416994.3", 1798012799999,
     "47090646.25683", 162756, "33919618.7", "26008070.69617", "0"],
    [1798012800000, "0.7746", "0.7755", "0.7639", "0.7655", "70736439.5", 1798027199999,
     "54449748.48856", 148915, "35213306.1", "27108531.46095", "0"],
    [1798027200000, "0.7655", "0.7697", "0.7532", "0.7616", "117719148.3", 1798041599999,
     "89476457.69543", 253135, "57771847.4", "43903159.40574", "0"],
    [1798041600000, "0.7616", "0.7742", "0.7608", "0.7702", "80928481.9", 1798055999999,
     "62141287.75584", 181112, "40140119.0", "30820163.92449", "0"],
    [1798056000000, "0.7703", "0.7776", "0.7680", "0.7750", "76567548.1", 1798070399999,
     "59151701.40641", 159533, "40775346.1", "31504696.81957", "0"],
    [1798070400000, "0.7749", "0.7796", "0.7716", "0.7790", "73100051.9", 1798084799999,
     "56687729.84482", 136240, "41293431.8", "32023569.61940", "0"],
    [1798084800000, "0.7790", "0.7907", "0.7777", "0.7897", "90539806.1", 1798099199999,
     "71086234.89692", 170091, "45850074.2", "35992427.27607", "0"],
    [1798099200000, "0.7897", "0.7940", "0.7837", "0.7885", "123677417.3", 1798113599999,
     "97649925.82632", 196388, "63198784.6", "49903635.09493", "0"],
    [1798113600000, "0.7884", "0.8256", "0.7867", "0.8200", "329286169.7", 1798127999999,
     "265805719.12147", 469967, "170497944.3", "137635983.55636", "0"],
    [1798128000000, "0.8201", "0.8213", "0.7941", "0.7974", "206981877.8", 1798142399999,
     "167756877.21049", 433556, "99620694.7", "80758852.83840", "0"],
    [1798142400000, "0.7974", "0.8143", "0.7914", "0.8108", "126407063.9", 1798156799999,
     "101542585.00547", 289809, "67955758.5", "54580346.62672", "0"],
]).encode()


class FakeKlines:
    """Stands in for urlopen against Binance's public klines: SOLUSDT's, 1000PEPEUSDT's and XRPUSDT's daily,
    1h and 4h candles. An interval named in `down` answers like an unreachable server."""

    BODIES = {
        ("SOLUSDT", "1d"): SOL_KLINES, ("SOLUSDT", "1h"): SOL_KLINES_1H, ("SOLUSDT", "4h"): SOL_KLINES_4H,
        ("1000PEPEUSDT", "1d"): PEPE_KLINES, ("1000PEPEUSDT", "1h"): PEPE_KLINES_1H,
        ("1000PEPEUSDT", "4h"): PEPE_KLINES_4H,
        ("XRPUSDT", "1d"): XRP_KLINES, ("XRPUSDT", "1h"): XRP_KLINES_1H, ("XRPUSDT", "4h"): XRP_KLINES_4H,
    }

    def __init__(self, fail=False, down=()):
        self.fail = fail
        self.down = set(down)
        self.requests = []

    def asked(self, request):
        """The (symbol, interval) one request named."""
        return (
            re.search(r"symbol=([A-Z0-9]+)&", request.full_url).group(1),
            re.search(r"interval=(\w+)&", request.full_url).group(1),
        )

    def symbols(self):
        """Each symbol asked for, once, in the order first asked."""
        return list(dict.fromkeys(symbol for symbol, _interval in self.asks()))

    def asks(self):
        return [self.asked(request) for request in self.requests]

    def __call__(self, request, timeout=None):
        self.requests.append(request)
        symbol, interval = self.asked(request)
        if self.fail or interval in self.down:
            raise urllib.error.URLError("unreachable")
        body = self.BODIES[(symbol, interval)]

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, limit=None):
                return body

        return Response()


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "title"}:
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "title"}:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def visible_text(markup):
    parser = VisibleText()
    parser.feed(markup.decode() if isinstance(markup, bytes) else markup)
    return " ".join(" ".join(parser.parts).split())


def section_text(markup, label):
    """Visible text of the first element carrying aria-label=label, up to its section's end."""
    markup = markup.decode() if isinstance(markup, bytes) else markup
    start = markup.index(f'aria-label="{label}"')
    end = markup.index("</section>", start)
    return visible_text(markup[markup.rindex("<", 0, start):end])


def chip_row(page):
    """A type page's row of page chips, from its <nav> to its </nav>."""
    start = page.index('<nav class="page-chips"')
    return page[start:page.index("</nav>", start) + len("</nav>")]


def chip_links(row):
    """Each chip's visible words and where it leads, in order."""
    return [
        (visible_text(words), href)
        for href, words in re.findall(r'<a class="page-chip" href="([^"]+)">(.*?)</a>', row)
    ]


class DryRunsTest(unittest.TestCase):
    """Dry Runs captain's asks: a read-only Dry Runs rail icon after Bots, with Session Breakout,
    Squeeze Breakout, AMD Po3, Adaptive Volatility Trend and Kalman SuperTrend Sentinel tabs and
    full-width paper-run cards. HUD-158: each strategy tab shows only its own Paper run card, with
    its Open trades and Closed trades tables in the Scanner table style; the Scanner paper book
    stays on the Scanner tab."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)
        keep_every_v1(self)

    def snapshot(self, box=None, klines=None):
        box = box or FakePracticeBox()
        klines = klines or FakeKlines()
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=klines):
            return server.build_dry_runs()

    def test_dry_runs_icon_stays_current_on_every_page_with_scanner_first_then_five_named_tabs_then_strategy_lab(self):
        pages = [("scanner", server.scanner_page({}))]
        pages += [(slug, server.dry_run_page(slug, {})) for slug, _name in DRY_RUN_TABS]
        # Strategy Lab's own page and each pilot's page keep the same seven tabs, with Strategy Lab
        # the current one on all of them.
        pages += [("strategy-lab", server.strategy_lab_page({}))]
        pages += [(run["slug"], server.dry_run_page(run["slug"], {})) for run in server.STRATEGY_LAB_RUNS]
        for slug, payload in pages:
            with self.subTest(slug=slug):
                page = payload.decode()
                shell = parse_shell(page)
                self.assertEqual([item["label"] for item in shell.nav if item["current"]], ["Dry Runs"])
                self.assertEqual(
                    [(tab["href"], tab["label"], tab["current"]) for tab in shell.tabs],
                    [
                        ("/dry-runs/scanner", "Scanner", slug == "scanner"),
                        ("/dry-runs/session-breakout", "Session Breakout", slug == "session-breakout"),
                        ("/dry-runs/squeeze-breakout", "Squeeze Breakout", slug == "squeeze-breakout"),
                        ("/dry-runs/amd-po3", "AMD Po3", slug == "amd-po3"),
                        (
                            "/dry-runs/adaptive-volatility-trend",
                            "Adaptive Volatility Trend",
                            slug == "adaptive-volatility-trend",
                        ),
                        ("/dry-runs/kalman-supertrend", "Kalman SuperTrend Sentinel", slug == "kalman-supertrend"),
                        (
                            "/dry-runs/strategy-lab",
                            "Strategy Lab",
                            slug == "strategy-lab" or slug in server.STRATEGY_LAB_BY_SLUG,
                        ),
                    ],
                )
                self.assertNotIn("perp-trial", page.lower())
                self.assertNotIn('href="/sb', page)
                icon = re.search(r'<a href="/dry-runs/scanner" aria-label="Dry Runs"[^>]*>(.*?)</a>', page).group(1)
                self.assertIn('viewBox="0 0 24 24"', icon)
                self.assertNotEqual(icon, server.rail_icon("bots"))
        # The Bots pages keep their own six type tabs, with no Dry Runs tab among them.
        bots_shell = parse_shell(server.type_page("btc-spot-directional", [], ""))
        self.assertEqual(
            [(tab["href"], tab["label"], tab["current"]) for tab in bots_shell.tabs],
            expected_tabs("btc-spot-directional"),
        )

    def test_every_dry_run_link_answers_over_http(self):
        httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()

        def stop():
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)

        self.addCleanup(stop)

        def get(path):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                conn.request("GET", path, headers={"Host": "127.0.0.1:%d" % port})
                res = conn.getresponse()
                return res.status, res.getheader("Content-Type"), res.read()
            finally:
                conn.close()

        server.PAGE_STATE["dashboard"].update(rows=[], problem="", built_at=time.monotonic())
        with mock.patch.object(server, "schedule_page_refresh"):
            # First visit: the snapshot is still building, so the shell and tabs answer at once.
            status, ctype, body = get("/dry-runs/squeeze-breakout")
            self.assertEqual((status, ctype), (200, "text/html; charset=utf-8"))
            self.assertIn("Loading the dry run", visible_text(body))
            self.assertEqual(parse_shell(body).heading, "Squeeze Breakout")

            status, ctype, body = get("/dry-runs/scanner")
            self.assertEqual((status, ctype), (200, "text/html; charset=utf-8"))
            self.assertIn("Loading the scanner", visible_text(body))
            self.assertEqual(parse_shell(body).heading, "Scanner")

            server.PAGE_STATE["dryruns"].update(runs=self.snapshot(), problem="", built_at=time.monotonic())
            # Clicking the rail icon opens Scanner, the first Dry Runs tab.
            _, _, dashboard = get("/")
            href = next(item["href"] for item in parse_shell(dashboard).nav if item["label"] == "Dry Runs")
            self.assertEqual(href, "/dry-runs/scanner")
            status, ctype, body = get(href)
            self.assertEqual((status, ctype), (200, "text/html; charset=utf-8"))
            self.assertEqual(parse_shell(body).heading, "Scanner")
            self.assertIn('<article class="card sc-card" data-style="scanner">', body.decode())
            self.assertIn("Scanner not started yet", visible_text(body))
            for slug, name in DRY_RUN_TABS:
                path = f"/dry-runs/{slug}"
                status, ctype, body = get(path)
                self.assertEqual((status, ctype), (200, "text/html; charset=utf-8"), path)
                self.assertEqual(parse_shell(body).heading, name)
                self.assertIn(f'<article class="card btc-card dry-card" data-style="dry" data-run="{slug}">', body.decode())

    def test_session_breakout_card_shows_the_paper_file(self):
        page = server.dry_run_page("session-breakout", self.snapshot())
        text = visible_text(page)
        self.assertIn(
            "Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.", text
        )
        self.assertIn("Container running since Dec 24, 5:35 PM Bot running Paper", text)
        self.assertNotIn("real orders", text.lower())
        self.assertIn("Binance perps SOL-USDT", text)
        # Price now is the newest daily close, 60.62, against that candle's 59.19 open: +2.42%.
        self.assertIn("SOL price now $60.62 ▲ 2.42% since the 8:00 AM Manila daily open", text)
        self.assertEqual(
            section_text(page, "Start capital"), "Start capital $100.00 Paper money the run started with"
        )
        # One open paper buy and no exit: 0.33134526 SOL x (60.62 - 60.36) = +$0.09 unrealized.
        self.assertEqual(
            section_text(page, "P&amp;L"),
            "P&L No closed trade yet Unrealised +$0.09 Entry 60.36 · price used 60.62 "
            "· before fees and funding",
        )
        self.assertEqual(
            section_text(page, "Position"),
            "Position · paper Side Buy (long) Size 0.3313 SOL · $20.00 "
            "Entry 60.36 · bid 60.35 ask 60.36 Opened Dec 24, 5:47 PM Funding $0.00 · 0 payments",
        )
        # The deadline 1798709708 is Dec 31, 09:35 UTC.
        self.assertEqual(
            section_text(page, "Paper run"),
            "Paper balance $100.00 Start capital plus closed paper trades "
            "Ends Dec 31, 5:35 PM Deadline in the dry-run file, Manila time "
            "Events 1 start · 1 entry Last: entry, Dec 24, 5:47 PM",
        )
        self.assertIn("Script run_dry.py config_session-breakout_v1.yml Container hb-session-breakout", text)
        markup = page.decode()
        # The daily chart is no longer displayed directly; it sits collapsed under the open row's coin.
        self.assertNotIn('<section class="btc-chart-panel"', markup)
        self.assertIn('<button type="button" class="ot-toggle" data-target="otc-paper-session-breakout-v1-0"', markup)
        self.assertRegex(markup, r'<tr class="ot-chart-row" id="otc-paper-session-breakout-v1-0" hidden>')
        self.assertIn('class="entry-l up"', markup)
        self.assertIn("Paper buy 60.36", markup)
        self.assertIn('class="mark mark-buy"', markup)
        for level in ('class="sell-band"', 'class="buyback', 'class="whole"', "Buy back", "Sell orders"):
            self.assertNotIn(level, markup)

    def test_session_breakout_with_an_unreadable_file_says_so_and_keeps_the_page(self):
        unknown_schema = DRY_RUN_STATE.replace(b'"state_schema": 1, "virtual', b'"state_schema": 2, "virtual')
        for name, box in (
            ("unreadable", FakePracticeBox(fail_pulls=True)),
            ("schema 2", FakePracticeBox(files={"session-breakout": {"state.json": unknown_schema}})),
        ):
            with self.subTest(case=name):
                server.reset_dry_run_candles_cache()
                page = server.dry_run_page("session-breakout", self.snapshot(box=box))
                text = visible_text(page)
                self.assertIn("The dry-run file was not read", text)
                self.assertEqual(section_text(page, "Start capital"), "Start capital — Dry-run file not read")
                self.assertEqual(section_text(page, "P&amp;L"), "P&L — Dry-run file not read")
                self.assertNotIn("Paper buy", page.decode())
                self.assertNotIn('<section class="btc-chart-panel"', page.decode())
                self.assertNotIn('class="ot-chart-row"', page.decode())
                self.assertIn("SOL price now $60.62", text)
                self.assertIn("Container hb-session-breakout", text)

    def test_candles_failing_says_chart_unavailable_and_keeps_the_card(self):
        page = server.dry_run_page("session-breakout", self.snapshot(klines=FakeKlines(fail=True)))
        text = visible_text(page)
        self.assertIn("SOL-USDT · 1H Chart unavailable right now", text)
        self.assertIn("SOL price now — Price unavailable right now", text)
        self.assertEqual(
            section_text(page, "Start capital"), "Start capital $100.00 Paper money the run started with"
        )
        # Without a public price there is no unrealized figure.
        self.assertEqual(section_text(page, "P&amp;L"), "P&L No closed trade yet")
        self.assertIn("Opened Dec 24, 5:47 PM", section_text(page, "Position"))
        self.assertIn("Container hb-session-breakout", text)

    def test_squeeze_breakout_shows_its_running_paper_run(self):
        box = FakePracticeBox()
        page = server.dry_run_page("squeeze-breakout", self.snapshot(box=box))
        text = visible_text(page)
        self.assertNotIn("Dry run has not started", text)
        self.assertNotIn("The dry-run file was not read", text)
        # Docker's StartedAt 16:37:45 UTC on Dec 24 is 12:37 AM in Manila on Dec 25.
        self.assertIn("Squeeze Breakout Container running since Dec 25, 12:37 AM Bot running Paper", text)
        self.assertNotIn("real orders", text.lower())
        self.assertIn("Binance perps SOL-USDT", text)
        self.assertIn("SOL price now $60.62 ▲ 2.42% since the 8:00 AM Manila daily open", text)
        # Its runner saves no balance_start_usdt; with no trade closed the $100 balance is the start.
        self.assertEqual(
            section_text(page, "Start capital"), "Start capital $100.00 Paper balance; no trade has closed yet"
        )
        self.assertEqual(section_text(page, "P&amp;L"), "P&L No closed trade yet")
        self.assertEqual(section_text(page, "Position"), "Position · paper No open position")
        # Deadline 1798735065 is Dec 31, 16:37:45 UTC; the start event 1798130341 is Dec 24, 16:39 UTC.
        self.assertEqual(
            section_text(page, "Paper run"),
            "Paper balance $100.00 Start capital plus closed paper trades "
            "Ends Jan 1, 12:37 AM Deadline in the dry-run file, Manila time "
            "Events 1 start Last: start, Dec 25, 12:39 AM",
        )
        self.assertIn("Script run_dry.py config_squeeze-breakout_v1.yml Container hb-squeeze-breakout", text)
        self.assertNotIn('class="entry-l', page.decode())
        folder = "openrig-sandbox/home/team/hummingbot/squeeze-breakout/data/dry_run/squeeze-breakout/v1"
        self.assertEqual(
            [path for path in box.pulled() if "/squeeze-breakout/" in path],
            [f"{folder}/state.json", f"{folder}/events.jsonl", f"{folder}/trades.jsonl"],
        )

    def test_a_run_says_not_started_until_its_state_file_appears_then_picks_it_up(self):
        for slug, name in NEW_RUNS:
            with self.subTest(slug=slug):
                # Before its folder and container exist.
                box = FakePracticeBox()
                server.reset_dry_run_candles_cache()
                page = server.dry_run_page(slug, self.snapshot(box=box))
                text = visible_text(page)
                self.assertIn(
                    f"Dry run has not started Paper run · {name} No container yet Bot not running Paper", text
                )
                self.assertNotIn("Run v1", text)
                self.assertNotIn("The dry-run file was not read", text)
                self.assertEqual(section_text(page, "Start capital"), "Start capital — Dry run has not started")
                self.assertEqual(section_text(page, "P&amp;L"), "P&L — Dry run has not started")
                self.assertEqual(
                    section_text(page, "Position"), "Position · paper No position Dry run has not started"
                )
                self.assertIn("This card picks up the paper run by itself once its state.json appears.", text)
                self.assertIn(f"Script run_dry.py config_{slug}_v1.yml Container hb-{slug}", text)
                self.assertIn("SOL price now $60.62", text)
                self.assertNotIn('<section class="btc-chart-panel"', page.decode())
                self.assertNotIn('class="ot-chart-row"', page.decode())
                self.assertEqual(section_text(page, "Paper run open trades"), "Open trades Dry run has not started")
                self.assertEqual(section_text(page, "Paper run closed trades"), "Closed trades Dry run has not started")
                self.assertNotIn('aria-label="Paper run"', page.decode())
                folder = f"openrig-sandbox/home/team/hummingbot/{slug}/data/dry_run/{slug}/v1"
                self.assertEqual([path for path in box.pulled() if f"/{slug}/" in path], [f"{folder}/state.json"])

                # Its container is built and has exited; the folder is still empty.
                containers = dict(FakePracticeBox().containers)
                containers[f"hb-{slug}"] = (NEW_RUN_INSPECT, "")
                page = server.dry_run_page(slug, self.snapshot(box=FakePracticeBox(containers=containers)))
                text = visible_text(page)
                self.assertIn(
                    f"Dry run has not started Paper run · {name} Container exited Bot not running Paper", text
                )
                self.assertNotIn("Run v1", text)

                # The runner writes its first state.json: the next snapshot shows the run.
                files = dict(FakePracticeBox().files)
                files[slug] = {"state.json": SQUEEZE_STATE, "events.jsonl": SQUEEZE_EVENTS}
                containers[f"hb-{slug}"] = (SQUEEZE_INSPECT, SQUEEZE_TOP.replace("squeeze-breakout", slug))
                page = server.dry_run_page(
                    slug, self.snapshot(box=FakePracticeBox(files=files, containers=containers))
                )
                text = visible_text(page)
                self.assertNotIn("Dry run has not started", text)
                self.assertIn(f"{name} Container running since Dec 25, 12:37 AM Bot running Paper", text)
                self.assertEqual(
                    section_text(page, "Start capital"),
                    "Start capital $100.00 Paper balance; no trade has closed yet",
                )
                self.assertIn("Events 1 start", section_text(page, "Paper run"))
        # The same rule holds for the first run: no state.json yet means not started.
        page = server.dry_run_page("session-breakout", self.snapshot(box=FakePracticeBox(files={})))
        self.assertIn("Dry run has not started Paper run · Session Breakout", visible_text(page))

    def test_missing_fields_keep_the_card(self):
        cases = {
            "only the schema": (
                {"state.json": b'{"state_schema": 1}'},
                {
                    "Start capital": "Start capital — Start capital not in the dry-run file",
                    "P&amp;L": "P&L No closed trade yet",
                    "Position": "Position · paper No open position",
                    "Paper run": "Paper balance — Start capital plus closed paper trades "
                    "Ends — Deadline not in the dry-run file Events — Events file not read",
                },
            ),
            "a position with only side and entry": (
                {
                    "state.json": b'{"state_schema": 1, "virtual_balance_usdt": "100", '
                    b'"open_position": {"side": "SELL", "entry_price": "61.20"}}',
                    "events.jsonl": SQUEEZE_EVENTS,
                },
                {
                    "Start capital": "Start capital $100.00 Paper balance; no trade has closed yet",
                    # No size, so no unrealized figure.
                    "P&amp;L": "P&L No closed trade yet",
                    "Position": "Position · paper Side Sell (short) Size — Entry 61.20 Funding — · 0 payments",
                },
            ),
            "a closed trade with no net P&L": (
                {
                    "state.json": b'{"state_schema": 1, "virtual_balance_usdt": "99.5"}',
                    "trades.jsonl": b'{"side": "BUY", "exit_price": "60.12"}\n',
                },
                {
                    "Start capital": "Start capital — Start capital not in the dry-run file",
                    "P&amp;L": "P&L — Start capital not in the dry-run file",
                    "Position": "Position · paper No open position Last paper trade closed at 60.12",
                },
            ),
        }
        for case, (run_files, tiles) in cases.items():
            with self.subTest(case=case):
                server.reset_dry_run_candles_cache()
                files = dict(FakePracticeBox().files)
                files["amd-po3"] = run_files
                page = server.dry_run_page("amd-po3", self.snapshot(box=FakePracticeBox(files=files)))
                text = visible_text(page)
                self.assertNotIn("Dry run has not started", text)
                self.assertNotIn("The dry-run file was not read", text)
                for label, expected in tiles.items():
                    self.assertEqual(section_text(page, label), expected, label)
                self.assertIn("Script run_dry.py config_amd-po3_v1.yml Container hb-amd-po3", text)
        # The other pages read their own folders and are untouched by it.
        self.assertIn("Opened Dec 24, 5:47 PM", section_text(
            server.dry_run_page("session-breakout", self.snapshot(box=FakePracticeBox(files=files))), "Position"
        ))

    def test_a_paper_runner_position_and_closed_trade_show_from_its_own_files(self):
        # dry_run_sim.Paper, Squeeze Breakout's runner, saves an opened position and its executor
        # this way (Paper._open and Paper.save), and appends this trades.jsonl row on close
        # (Paper._close, priced with dry_run_engine.trade_result at bid 60.12, ask 60.13).
        opened = json.loads(SQUEEZE_STATE)
        opened["open_position"] = {
            "executor_id": "4dEbWAjkN6L5c1vVXHr8sR9gYPpCqf2TzKiu7oJmAt3x", "side": "BUY", "qty": "0.3289",
            "entry_price": "60.80", "entry_ts": 1798137000.0, "entry_bid": "60.79", "entry_ask": "60.80",
            "stop_loss": "0.02", "funding": [], "open_funding_usdt": "0",
            "levels": {"entry": 60.8, "stop": 59.6, "tp1": 62.0, "tp3": 64.4, "width": 1.2},
            "funding_rate_bps": "1.000000",
        }
        opened["executor"] = {
            "id": "4dEbWAjkN6L5c1vVXHr8sR9gYPpCqf2TzKiu7oJmAt3x", "timestamp": 1798137000.0, "side": "BUY",
            "is_active": True, "is_done": False, "filled_amount_quote": "19.997120", "net_pnl_quote": "0",
            "close_type": None,
        }
        files = dict(FakePracticeBox().files)
        files["squeeze-breakout"] = {"state.json": json.dumps(opened).encode(), "events.jsonl": SQUEEZE_EVENTS}
        page = server.dry_run_page("squeeze-breakout", self.snapshot(box=FakePracticeBox(files=files)))
        # Entry 1798137000 is Dec 24, 18:30 UTC; the size is "executor"'s filled amount.
        self.assertEqual(
            section_text(page, "Position"),
            "Position · paper Side Buy (long) Size 0.3289 SOL · $20.00 "
            "Entry 60.80 · bid 60.79 ask 60.80 Opened Dec 25, 2:30 AM Funding $0.00 · 0 payments",
        )
        # 0.3289 SOL x (60.62 - 60.80) = -$0.06 unrealized.
        self.assertEqual(
            section_text(page, "P&amp;L"),
            "P&L No closed trade yet Unrealised −$0.06 Entry 60.80 · price used 60.62 "
            "· before fees and funding",
        )
        self.assertIn('class="mark mark-buy"', page.decode())

        files["squeeze-breakout"] = SQUEEZE_CLOSED_FILES
        page = server.dry_run_page("squeeze-breakout", self.snapshot(box=FakePracticeBox(files=files)))
        # The balance moved only by the trade's net P&L, so the start is $100.00 again.
        self.assertEqual(
            section_text(page, "Start capital"),
            "Start capital $100.00 Paper balance less the closed trades' net P&L",
        )
        self.assertEqual(
            section_text(page, "P&amp;L"), "P&L −$0.24 1 closed trade · Paper balance minus Start capital"
        )
        # The booked executor is gone from state.json; the exit comes from the trade row.
        self.assertEqual(
            section_text(page, "Position"), "Position · paper No open position Last paper trade closed at 60.12"
        )

    def test_reads_only_pull_files_and_ask_docker_and_candles_come_from_public_klines(self):
        box = FakePracticeBox()
        klines = FakeKlines()
        self.snapshot(box=box, klines=klines)
        self.snapshot(box=box, klines=klines)
        self.assertTrue(box.calls)
        for argv in box.calls:
            with self.subTest(argv=argv):
                incus = argv.index(server.INCUS)
                verb = argv[incus + 1:incus + 3]
                if verb == ["file", "pull"]:
                    # Pulled to standard output; nothing is written in the practice box or on the host.
                    self.assertEqual(argv[-1], "-")
                    # The Strategy Lab pilots' runner state root is the one other place a file is pulled from.
                    self.assertTrue(argv[incus + 3].startswith((
                        "openrig-sandbox/home/team/hummingbot/", "openrig-sandbox/home/hummingbot/data/dry_run/",
                    )))
                elif verb[0] == "query":
                    # A records folder's list: with no --request, incus query sends a GET.
                    self.assertEqual(argv[incus + 1], "query")
                    self.assertIn(argv[incus + 2], {SCANNER_LIST_PATH, *DRY_RUN_LIST_PATHS, *PILOT_LIST_PATHS})
                    self.assertEqual(len(argv), incus + 3)
                else:
                    self.assertEqual(verb, ["exec", "openrig-sandbox"])
                    docker = argv[argv.index("--") + 1:]
                    self.assertEqual(docker[0], "docker")
                    self.assertIn(docker[1], {"inspect", "top", "ps"})
        # Both builds inside ten minutes made one public, keyless request per timeframe: the daily
        # candles as before, and the Open Trades chart's 1h and 4h candles beside them, 31 days of each.
        self.assertEqual(
            sorted(request.full_url for request in klines.requests),
            [
                "https://fapi.binance.com/fapi/v1/klines?symbol=SOLUSDT&interval=1d&limit=370",
                "https://fapi.binance.com/fapi/v1/klines?symbol=SOLUSDT&interval=1h&limit=744",
                "https://fapi.binance.com/fapi/v1/klines?symbol=SOLUSDT&interval=4h&limit=186",
            ],
        )
        for request in klines.requests:
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual({name.lower() for name in request.headers}, {"accept"})

    def test_a_closed_paper_trade_shows_its_pnl(self):
        closed = json.loads(DRY_RUN_STATE)
        closed["open_position"] = None
        closed["virtual_balance_usdt"] = "99.5"
        closed["executors_info"].update(is_active=False, is_done=True, is_trading=False)
        closed["executors_info"]["custom_info"]["close_price"] = "59.80"
        trade = {"side": "BUY", "entry_price": "60.3600", "exit_price": "59.8000", "net_pnl_usdt": "-0.5"}
        box = FakePracticeBox(files={"session-breakout": {
            "state.json": json.dumps(closed).encode(),
            "events.jsonl": DRY_RUN_EVENTS,
            "trades.jsonl": (json.dumps(trade) + "\n").encode(),
        }})
        page = server.dry_run_page("session-breakout", self.snapshot(box=box))
        self.assertEqual(
            section_text(page, "P&amp;L"), "P&L −$0.50 1 closed trade · Paper balance minus Start capital"
        )
        self.assertEqual(
            section_text(page, "Position"),
            "Position · paper No open position Last paper trade closed at 59.80",
        )
        self.assertNotIn('class="entry-l', page.decode())

    def test_pages_serve_the_last_snapshot_and_refresh_in_the_background(self):
        seen = []
        handler = direct_handler("/dry-runs/session-breakout", lambda payload: seen.append(payload.decode()))
        snapshot = self.snapshot()
        with mock.patch.object(server, "build_dry_runs", return_value=snapshot):
            server._run_page_refresh("dryruns")
        self.assertIs(server.PAGE_STATE["dryruns"]["runs"], snapshot)
        with mock.patch.object(server, "schedule_page_refresh") as schedule, \
                mock.patch.object(server, "build_dry_runs", side_effect=AssertionError("sync")):
            handler.do_GET()
        self.assertEqual([call.args[0] for call in schedule.call_args_list], ["dryruns"])
        self.assertIn("Updated just now", visible_text(seen[-1]))
        self.assertIn("No closed trade yet", visible_text(seen[-1]))

    def table(self, page, table):
        """Each shown body row of one trade table, charts left out."""
        parser = parse_btc(page)
        found = []
        for line in btc_find(parser, "tr", anc_cls=table):
            if "ot-chart-row" in line["classes"]:
                continue
            cells = [clean(e["text"]) for e in parser.elements
                     if e["tag"] == "td" and any(a is line for a in e["ancestors"])]
            if cells:
                found.append(cells)
        return found

    def test_session_breakouts_closed_paper_trade_shows_in_closed_trades(self):
        box = FakePracticeBox(files={"session-breakout": {
            "state.json": SESSION_CLOSED_STATE, "events.jsonl": SESSION_CLOSED_EVENTS, "trades.jsonl": SESSION_TRADES,
        }})
        page = server.dry_run_page("session-breakout", self.snapshot(box=box))
        self.assertEqual(
            btc_text(parse_btc(page), "th", anc_cls="sc-closed"),
            ["Closed", "Holding (minutes)", "Coin", "Side", "Market direction", "Trend alignment", "Size",
             "Entry price", "Exit price", "Fee", "Total value", "Result", "Why it closed"],
        )
        # Exit 19:31 UTC on Dec 24 is 3:31 AM Manila; entry was 09:47 UTC, 584 minutes before.
        # Holding is not inferred from timestamps: with no metrics feed row it shows a dash.
        # Size is notional_usdt, fee the whole trade's fees, total value the balance after the
        # close, result the net P&L after fees and funding, and stop the Paper run's close_reason.
        self.assertEqual(
            self.table(page, "sc-closed"),
            [["Dec 25, 3:31 AM", "\u2014", "SOL", "Long", "\u2014", "\u2014", "$20.00", "60.36", "59.73",
              "$0.02", "$99.77", "\u2212$0.23", "Stop-loss"]],
        )
        self.assertEqual(section_text(page, "Paper run open trades"), "Open trades No open trades")
        closed = section_text(page, "Paper run closed trades")
        self.assertIn("1 closed \u00b7 newest first, Manila time", closed)
        self.assertIn("Paper trades, simulated by the dry run; no real order reached an exchange.", closed)
        self.assertIn("Fee is the trade's whole fees, entry and exit together.", closed)
        self.assertIn(
            "The run records funding separately from fees, and Result is the net P&L after fees and "
            "funding, as it books the trade when it closes.", closed,
        )
        self.assertIn("Total value is the paper balance after the close. Prices are in USDT.", closed)
        markup = page.decode()
        self.assertIn(
            "The metrics feed (<code>metrics.jsonl</code>) is not there yet, so those fields show a dash.",
            markup,
        )
        self.assertNotIn('aria-label="Paper transactions"', markup)
        self.assertNotIn('class="dry-tx"', markup)
        self.assertLess(markup.index('aria-label="Paper run open trades"'),
                        markup.index('aria-label="Paper run closed trades"'))
        self.assertLess(markup.index('aria-label="Paper run closed trades"'),
                        markup.index('aria-label="Paper run"'))
        self.assertLess(markup.index('aria-label="Paper run"'), markup.index('class="foot btc-foot"'))

    def test_an_open_paper_trade_shows_in_open_trades_and_not_closed(self):
        page = server.dry_run_page("session-breakout", self.snapshot())
        self.assertEqual(
            btc_text(parse_btc(page), "th", anc_cls="sc-open"),
            ["Coin", "Side", "Market direction", "Trend alignment", "Size", "Entry price", "Price now",
             "Unrealised", "Stop-loss", "Opened", "Holding (running)"],
        )
        rows = self.table(page, "sc-open")
        self.assertEqual(len(rows), 1)
        # 0.33134526 SOL at 60.36 is $20.00; the daily close 60.62 gives +$0.09 and +0.43%;
        # the protective stop from the run's controller is 59.756; direction, alignment and
        # holding come only from a matched feed row, so with none they show a dash.
        self.assertEqual(
            rows[0][:-1],
            ["SOL", "Long", "\u2014", "\u2014", "$20.00", "60.36", "60.62", "+$0.09 +0.43%", "59.756",
             "Dec 24, 5:47 PM"],
        )
        self.assertEqual(rows[0][-1], "\u2014")
        opened = section_text(page, "Paper run open trades")
        self.assertIn("1 open \u00b7 newest first, Manila time", opened)
        self.assertIn(
            "Unrealised is before fees and funding: the price move since entry at the latest daily candle close.",
            opened,
        )
        self.assertEqual(section_text(page, "Paper run closed trades"), "Closed trades No closed trades yet")
        # The one row's coin opens its own collapsed daily chart, with a unique DOM id.
        markup = page.decode()
        self.assertEqual(
            re.findall(r'<button type="button" class="ot-toggle" data-target="([^"]+)"', markup),
            ["otc-paper-session-breakout-v1-0"],
        )
        self.assertIn('aria-controls="otc-paper-session-breakout-v1-0"', markup)
        self.assertRegex(markup, r'<tr class="ot-chart-row" id="otc-paper-session-breakout-v1-0" hidden>')
        self.assertIn('aria-label="SOL-USDT 1H chart"', markup)
        self.assertIn('<div class="sc-table-wrap"><table class="sc-table sc-open">', markup)
        self.assertIn(".ot-toggle", markup)
        self.assertIn('document.getElementById(button.getAttribute("data-target")', markup)

    def test_a_short_closed_trade_and_a_new_open_long_are_listed(self):
        # dry_run_sim.Paper (Squeeze Breakout's runner) opening a 0.3290 SOL short at bid 60.79,
        # closing it at ask 60.13 (Paper._close, priced by dry_run_engine.trade_result), then
        # opening a 0.3279 SOL long at ask 61.00 that is still open.
        short = {
            "entry_price": "60.79", "exit_price": "60.13", "quantity": "0.3290", "notional_usdt": "19.999910",
            "gross_pnl_usdt": "0.217140", "fees_usdt": "0.01989134000",
            "slippage_usdt": "0.00009152629239434731662710937336", "funding_usdt": "0",
            "net_pnl_usdt": "0.1971571337076056526833728906", "net_pnl_bps": "98.57901045934989341620681823",
            "strategy": "squeeze-breakout", "version": "v1", "coin": "SOL", "pair": "SOL-USDT",
            "venue": "binance_perpetual_public", "side": "SELL", "leverage": 1,
            "entry_ts_utc": "2026-12-24T18:30:00+00:00", "exit_ts_utc": "2026-12-24T21:10:00+00:00",
            "ts_utc": "2026-12-24T21:10:00+00:00", "close_reason": "tp3", "gap_close": False,
            "funding_settlements": [], "funding_missing": False, "funding_rate_bps": "1.000000",
            "virtual_balance_after_usdt": "100.1971571337076056526833729",
        }
        state = json.loads(SQUEEZE_STATE)
        state["virtual_balance_usdt"] = "100.1971571337076056526833729"
        state["open_position"] = {
            "executor_id": "9pQwJ2xVr6bL1sKdT8mNcE4yHfZaU3oGiR5tWj7Ae2Xk", "side": "BUY", "qty": "0.3279",
            "entry_price": "61.00", "entry_ts": 1798150000.0, "entry_bid": "60.99", "entry_ask": "61.00",
            "stop_loss": "0.02", "funding": [], "open_funding_usdt": "0", "funding_rate_bps": "1.000000",
        }
        events = SQUEEZE_EVENTS + (
            b'{"kind": "entry", "bar_ts": 1798137000.0, "side": "SELL", "price": "60.79", "qty": "0.3290"}\n'
            b'{"kind": "entry", "bar_ts": 1798150000.0, "side": "BUY", "price": "61.00", "qty": "0.3279"}\n'
        )
        files = dict(FakePracticeBox().files)
        files["squeeze-breakout"] = {
            "state.json": json.dumps(state).encode(),
            "events.jsonl": events,
            "trades.jsonl": (json.dumps(short) + "\n").encode(),
        }
        page = server.dry_run_page("squeeze-breakout", self.snapshot(box=FakePracticeBox(files=files)))
        # 18:30, 21:10 and 22:06 UTC are 2:30, 5:10 and 6:06 AM Manila. The short closed on its
        # final target: +$0.20 after fees and funding, paper balance $100.20; holding shows a dash
        # without a matched feed row.
        self.assertEqual(
            self.table(page, "sc-closed"),
            [["Dec 25, 5:10 AM", "\u2014", "SOL", "Short", "\u2014", "\u2014", "$20.00", "60.79", "60.13",
              "$0.02", "$100.20", "+$0.20", "Final target"]],
        )
        open_rows = self.table(page, "sc-open")
        self.assertEqual(
            open_rows[0][:-1],
            ["SOL", "Long", "\u2014", "\u2014", "$20.00", "61.00", "60.62", "\u2212$0.12 \u22120.62%",
             "\u2014", "Dec 25, 6:06 AM"],
        )
        self.assertEqual(open_rows[0][-1], "\u2014")
        self.assertIn("1 open \u00b7 newest first, Manila time", section_text(page, "Paper run open trades"))
        self.assertIn("1 closed \u00b7 newest first, Manila time", section_text(page, "Paper run closed trades"))

    def test_closed_trades_are_newest_close_first_with_each_trades_balance(self):
        trades = (json.dumps(SQUEEZE_CLOSED_TRADE) + "\n").encode() + SESSION_TRADES
        box = FakePracticeBox(files={"session-breakout": {
            "state.json": SESSION_CLOSED_STATE, "events.jsonl": SESSION_CLOSED_EVENTS, "trades.jsonl": trades,
        }})
        page = server.dry_run_page("session-breakout", self.snapshot(box=box))
        # SQUEEZE_CLOSED_TRADE closed at 21:10 UTC (5:10 AM Manila) and SESSION_TRADES at 19:31
        # UTC (3:31 AM): newest close first, each with its own balance after that close.
        self.assertEqual(
            self.table(page, "sc-closed"),
            [
                ["Dec 25, 5:10 AM", "\u2014", "SOL", "Long", "\u2014", "\u2014", "$20.00", "60.80",
                 "60.12", "$0.02", "$99.76", "\u2212$0.24", "Stop-loss"],
                ["Dec 25, 3:31 AM", "\u2014", "SOL", "Long", "\u2014", "\u2014", "$20.00", "60.36",
                 "59.73", "$0.02", "$99.77", "\u2212$0.23", "Stop-loss"],
            ],
        )
        self.assertIn("2 closed \u00b7 newest first, Manila time", section_text(page, "Paper run closed trades"))
        self.assertIn('<div class="sc-table-wrap"><table class="sc-table sc-closed">', page.decode())

    def test_values_the_run_does_not_record_show_a_dash(self):
        # Squeeze Breakout's runner writes no qty on its entry event; this trade row also lacks
        # the quantity, the pair, the fees, the close reason and the balance after it.
        files = dict(FakePracticeBox().files)
        files["amd-po3"] = {
            "state.json": b'{"state_schema": 1, "virtual_balance_usdt": "99.75"}',
            "events.jsonl": SQUEEZE_EVENTS
            + b'{"kind": "entry", "bar_ts": 1798137000.0, "side": "BUY", "price": "60.80"}\n',
            "trades.jsonl": b'{"side": "BUY", "entry_ts_utc": "2026-12-24T18:30:00+00:00", '
            b'"exit_ts_utc": "2026-12-24T21:10:00+00:00", "entry_price": "60.80", "exit_price": "60.12", '
            b'"net_pnl_usdt": "-0.25"}\n',
        }
        page = server.dry_run_page("amd-po3", self.snapshot(box=FakePracticeBox(files=files)))
        self.assertEqual(
            self.table(page, "sc-closed"),
            [["Dec 25, 5:10 AM", "\u2014", "SOL", "Long", "\u2014", "\u2014", "\u2014", "60.80", "60.12",
              "\u2014", "\u2014", "\u2212$0.25", "\u2014"]],
        )
        self.assertEqual(section_text(page, "Paper run open trades"), "Open trades No open trades")

    def test_every_tab_has_open_and_closed_tables_and_says_when_they_are_empty(self):
        snapshot = self.snapshot()
        for slug, _name in DRY_RUN_TABS:
            with self.subTest(slug=slug):
                page = server.dry_run_page(slug, snapshot)
                text = visible_text(page)
                self.assertNotIn("Paper transactions", text)
                self.assertNotIn('class="dry-tx"', page.decode())
                if slug == "session-breakout":
                    self.assertIn("Open trades 1 open", section_text(page, "Paper run open trades"))
                else:
                    self.assertIn(
                        section_text(page, "Paper run open trades"),
                        [
                            "Open trades No open trades",
                            "Open trades Dry run has not started",
                        ],
                    )
                self.assertIn(
                    section_text(page, "Paper run closed trades"),
                    [
                        "Closed trades No closed trades yet",
                        "Closed trades Dry run has not started",
                    ],
                )
        page = server.dry_run_page("session-breakout", self.snapshot(box=FakePracticeBox(fail_pulls=True)))
        self.assertEqual(
            section_text(page, "Paper run open trades"), "Open trades The dry-run file was not read"
        )
        self.assertEqual(
            section_text(page, "Paper run closed trades"), "Closed trades The dry-run file was not read"
        )

class ScannerTest(unittest.TestCase):
    """Scanner captain's ask: the Scanner tab's page, read only, from the scanner's own files."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def snapshot(self, scanner=None, box=None):
        """A Dry Runs snapshot whose scanner v2 folder holds `scanner` (no folder when None)."""
        if box is None:
            files = dict(FakePracticeBox().files)
            if scanner is not None:
                files["scanner/v2"] = scanner
            box = FakePracticeBox(files=files)
        self.box = box
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=SCANNER_READ_AT):
            return server.build_dry_runs()

    def page(self, scanner=None, box=None):
        return server.scanner_page(self.snapshot(scanner, box))

    def grid(self, page):
        """The grid's strategy names (full and phone), and each row's cells with their state."""
        parser = parse_btc(page)
        full = btc_text(parser, "span", cls="sc-full", anc_cls="sc-grid")
        short = btc_text(parser, "span", cls="sc-short", anc_cls="sc-grid")
        rows = []
        for line in btc_find(parser, "tr", anc_tag="tbody", anc_cls=None):
            if not any("sc-grid" in a["classes"] for a in line["ancestors"]):
                continue
            cells = [e for e in parser.elements if e["tag"] in {"th", "td"} and any(a is line for a in e["ancestors"])]
            rows.append([(clean(cell["text"]), cell["attrs"].get("data-state")) for cell in cells])
        return full, short, rows

    def signals(self, page):
        """The Latest signals rows as shown, and the line above them."""
        parser = parse_btc(page)
        rows = []
        for line in btc_find(parser, "tr", anc_cls="sc-signals"):
            cells = [e for e in parser.elements if e["tag"] == "td" and any(a is line for a in e["ancestors"])]
            if cells:
                rows.append([clean(cell["text"]) for cell in cells])
        return rows, btc_text(parser, "p", cls="sc-note", anc_cls="sc-signals")

    def lines(self, page):
        return btc_text(parse_btc(page), "p", cls="sc-line")

    def test_before_its_files_exist_it_says_not_started_and_shows_only_the_layout(self):
        page = self.page()
        markup = page.decode()
        text = visible_text(page)
        self.assertIn("Scanner not started yet Scanner paper book Paper Binance perps", text)
        self.assertIn(
            "A paper-only program that will watch Binance perps coins and check the rules of all five "
            "strategies. Until its files exist this page shows no coins, signals or numbers, and it picks "
            "the scanner up by itself once its status.json appears.",
            text,
        )
        # The five parts in order, each with one line on what it will show.
        self.assertEqual(
            re.findall(r'<section class="sc-part[^"]*" aria-label="([^"]+)">', markup),
            ["Status", "Open trades", "Coins and strategies", "Progress to 30 closed trades",
             "Trade analytics", "Latest signals"],
        )
        self.assertEqual(
            self.lines(page),
            [
                "Will show whether the scanner is running, stopped or its data is too old, the time of its "
                "last check, how many coins it watches, its open trades, and how many are long and short.",
                "Will list every open paper trade: its strategy, coin, side, size, entry price, price now, "
                "unrealised result before fees and funding, stop-loss and opening time.",
                "Will show one row per coin and one column per strategy, each cell one state in words and colour.",
                "Will show one bar per switched-on strategy, counting its closed paper trades up to 30.",
                "Will show closed paper trades by outcome, side, exit reason and pair: trade counts with "
                "averages and medians, worst dip and best gain, time underwater and to recovery, and "
                "movement after exit.",
                "Will list every signal, newest first: its time, coin, strategy, side, whether a trade opened "
                "or was skipped, and the reason in plain words.",
            ],
        )
        full, short, rows = self.grid(page)
        self.assertEqual(
            full, ["Squeeze Breakout", "Kalman SuperTrend", "AMD Po3", "Session Breakout", "Adaptive Volatility Trend"]
        )
        self.assertEqual(short, ["Squeeze", "Kalman", "AMD Po3", "Session", "Adaptive Vol"])
        self.assertEqual(
            btc_text(parse_btc(page), "span", cls="sc-chip"),
            ["Off", "Quiet", "Forming", "Long open", "Short open", "Skipped"],
        )
        self.assertEqual(
            btc_text(parse_btc(page), "th", anc_cls="sc-signals"),
            ["Time", "Coin", "Strategy", "Side", "Result", "Reason"],
        )
        # No coin, signal or number of any kind: no rows, no figures, no bars.
        self.assertEqual(rows, [])
        self.assertNotIn("<tbody", markup)
        self.assertNotIn('class="sc-stats"', markup)
        self.assertNotIn('role="progressbar"', markup)
        self.assertNotRegex(markup, r"<(form|button|input|select|textarea)\b")
        self.assertIn(
            "Files status.json · signals.jsonl · state.json · trades.jsonl · metrics.jsonl Folder in the practice box "
            "/home/team/hummingbot/scanner/data/dry_run/scanner/",
            text,
        )
        # It listed the agreed folder for version folders, found none, and pulled nothing.
        self.assertEqual([path for path in self.box.listed() if "/scanner/" in path], [SCANNER_LIST_PATH])
        self.assertEqual([path for path in self.box.pulled() if "/scanner/" in path], [])

        # The scanner writes its files: the next snapshot shows them with no change to the page.
        page = self.page({"status.json": SCANNER_STATUS, "signals.jsonl": SCANNER_SIGNALS})
        self.assertNotIn("Scanner not started yet", visible_text(page))
        self.assertIn("State Running", section_text(page, "Status"))

    def test_the_status_line_grid_and_progress_show_the_status_file(self):
        page = self.page({"status.json": SCANNER_STATUS, "signals.jsonl": SCANNER_SIGNALS})
        markup = page.decode()
        # Three open cells: BTC's Kalman long, ETH's Squeeze long and SOL's Squeeze short.
        self.assertEqual(
            section_text(page, "Status"),
            "Status State Running Last check Dec 25, 11:05 AM Coins watched 20 Open trades 3 "
            "Long vs short 2 long · 1 short Total unrealised — Realised P&L — "
            "Paper balance — Return of start balance —",
        )
        _full, _short, rows = self.grid(page)
        off = [("Off", "off")] * 3
        self.assertEqual(len(rows), 20)
        self.assertEqual(rows[0], [("BTC", None), ("Forming", "forming"), ("Long open", "long_open")] + off)
        self.assertEqual(rows[1], [("ETH", None), ("Long open", "long_open"), ("Quiet", "quiet")] + off)
        self.assertEqual(rows[2], [("SOL", None), ("Short open", "short_open"), ("Forming", "forming")] + off)
        self.assertEqual(rows[5], [("DOGE", None), ("Skipped", "skipped"), ("Quiet", "quiet")] + off)
        self.assertEqual(rows[18], [("1000PEPE", None), ("Quiet", "quiet"), ("Quiet", "quiet")] + off)
        self.assertEqual([row[0][0] for row in rows], list(SCANNER_COINS))
        # One bar per switched-on strategy: 4 of 30 fills 13%, 1 of 30 fills 3%.
        self.assertEqual(
            section_text(page, "Progress to 30 closed trades"),
            "Progress to 30 closed trades Squeeze Breakout 4 of 30 Kalman SuperTrend 1 of 30",
        )
        self.assertEqual(
            re.findall(r'aria-label="([^"]+)" aria-valuenow="(\d+)"><span style="width: (\d+)%">', markup),
            [("Squeeze Breakout: 4 of 30 closed trades", "4", "13"), ("Kalman SuperTrend: 1 of 30 closed trades", "1", "3")],
        )
        self.assertNotRegex(markup, r"<(form|button|input|select|textarea)\b")

    def test_latest_signals_are_newest_first_with_the_reason_in_words(self):
        page = self.page({"status.json": SCANNER_STATUS, "signals.jsonl": SCANNER_SIGNALS})
        rows, notes = self.signals(page)
        self.assertEqual(notes, ["5 signals · newest first, Manila time"])
        self.assertEqual(
            rows,
            [
                ["Dec 25, 10:50 AM", "AVAX", "Squeeze Breakout", "Short", "Skipped",
                 "Already 3 open trades, the most allowed at once"],
                ["Dec 25, 10:00 AM", "BTC", "Kalman SuperTrend", "Long", "Opened",
                 "Price closed above the Kalman SuperTrend line and the filter turned up"],
                ["Dec 25, 9:30 AM", "DOGE", "Squeeze Breakout", "Long", "Skipped",
                 "Spread was 4.1 bps, above the 3 bps limit"],
                ["Dec 25, 8:45 AM", "SOL", "Squeeze Breakout", "Short", "Opened",
                 "15m close broke below the lower band after a 17-bar squeeze"],
                ["Dec 25, 6:15 AM", "ETH", "Squeeze Breakout", "Long", "Opened",
                 "Bands were inside the Keltner channel for 22 bars, then a 15m close broke above the upper "
                 "band on 1.9x average volume"],
            ],
        )

    def test_old_or_stopped_files_say_so_and_keep_the_page(self):
        too_old = (
            "Data too old: the last check was {} old when the page read the file, "
            "so the states below may have changed."
        )
        cases = {
            # Read at 11:06:35 AM Manila; the default limit is 30 minutes.
            "two hours old": ({"checked_at": "2026-12-25T01:05:00Z"}, "Data too old", too_old.format("2h")),
            "31 minutes old": ({"checked_at": "2026-12-25T02:35:35Z"}, "Data too old", too_old.format("31 min")),
            "29 minutes old": ({"checked_at": "2026-12-25T02:37:35Z"}, "Running", None),
            # Checking hourly, three intervals make three hours.
            "two hours, hourly checks": (
                {"checked_at": "2026-12-25T01:05:00Z", "check_interval_s": 3600}, "Running", None,
            ),
            "stopped": ({"state": "stopped", "checked_at": "2026-12-25T01:05:00Z"}, "Stopped", None),
        }
        for name, (changes, state, message) in cases.items():
            with self.subTest(case=name):
                page = self.page({"status.json": scanner_status(**changes), "signals.jsonl": SCANNER_SIGNALS})
                parser = parse_btc(page)
                self.assertEqual(btc_text(parser, "span", cls="pill", anc_cls="sc-stats"), [state])
                self.assertEqual(btc_text(parser, "p", cls="sc-msg"), [message] if message else [])
                # The grid, progress and signals still show what the file holds.
                self.assertEqual(len(self.grid(page)[2]), 20)
                self.assertIn("Squeeze Breakout 4 of 30", section_text(page, "Progress to 30 closed trades"))
                self.assertEqual(len(self.signals(page)[0]), 5)

    def test_missing_partial_or_unreadable_files_show_a_plain_message(self):
        not_read = "The scanner's status file was not read"
        for name, raw in {
            "cut off mid-write": b'{"schema": 1, "state": "running", "coins": [',
            "another schema": scanner_status(schema=2),
        }.items():
            with self.subTest(case=name):
                page = self.page({"status.json": raw, "signals.jsonl": SCANNER_SIGNALS})
                self.assertIn(f"{not_read} Scanner paper book Paper Scanner v2", visible_text(page))
                self.assertEqual(
                    self.lines(page),
                    ["Status file not read", "The scanner's state file is not there yet"] + ["Status file not read"] * 2,
                )
                self.assertEqual(len(self.signals(page)[0]), 5)

        with self.subTest(case="only the schema"):
            page = self.page({"status.json": b'{"schema": 1}'})
            self.assertEqual(
                section_text(page, "Status"),
                "Status State Not in the status file Last check — Coins watched — Open trades — "
                "Long vs short — The status file gives no time of last check.",
            )
            self.assertEqual(
                self.lines(page),
                [
                    "The scanner's state file is not there yet", "Coins not in the status file",
                    "Strategies not in the status file", "No signals yet",
                ],
            )

        with self.subTest(case="cells and counts missing"):
            status = scanner_status(
                coins=[{"coin": "BTC", "cells": {"squeeze-breakout": "warming", "kalman-supertrend": "long_open"}}],
                strategies={"squeeze-breakout": {"enabled": True}, "kalman-supertrend": {"enabled": False}},
            )
            page = self.page({"status.json": status})
            dash = ("—", "none")
            self.assertEqual(self.grid(page)[2], [[("BTC", None), dash, ("Long open", "long_open"), dash, dash, dash]])
            self.assertIn("Open trades 1 Long vs short 1 long · 0 short", section_text(page, "Status"))
            self.assertEqual(
                section_text(page, "Progress to 30 closed trades"),
                "Progress to 30 closed trades Squeeze Breakout — closed trades not in the status file",
            )

        with self.subTest(case="nothing switched on and no coins yet"):
            status = scanner_status(coins=[], strategies={"squeeze-breakout": {"enabled": False, "closed_trades": 0}})
            page = self.page({"status.json": status})
            self.assertEqual(
                self.lines(page),
                [
                    "The scanner's state file is not there yet", "No coins in the status file",
                    "No strategy is switched on yet", "No signals yet",
                ],
            )

        with self.subTest(case="unreadable signal lines"):
            signals = (
                SCANNER_SIGNALS
                + b'["not", "a", "signal"]\n'
                + b'{"ts": "2026-12-25T03:01:00Z", "coin": "SUI", "strategy": "squeeze-breakout", '
                b'"side": "long", "action": "skipped", "reason": "<b>Volume</b> below 1.5x average"}\n'
                + b'{"ts": "2026-12-25T03:04:00Z", "coin": "LINK", "strat'
            )
            page = self.page({"status.json": SCANNER_STATUS, "signals.jsonl": signals})
            rows, notes = self.signals(page)
            self.assertEqual(
                rows[0], ["Dec 25, 11:01 AM", "SUI", "Squeeze Breakout", "Long", "Skipped", "<b>Volume</b> below 1.5x average"]
            )
            self.assertEqual(len(rows), 6)
            self.assertEqual(notes, ["6 signals · newest first, Manila time", "2 unreadable lines left out."])
            self.assertIn("&lt;b&gt;Volume&lt;/b&gt;", page.decode())

        with self.subTest(case="the practice box refuses every read"):
            page = self.page(box=FakePracticeBox(fail_pulls=True))
            self.assertIn(f"{not_read} Scanner paper book Paper Binance perps", visible_text(page))
            self.assertEqual(
                self.lines(page),
                ["Status file not read", "The scanner's state file was not read"] + ["Status file not read"] * 2
                + ["The signals file was not read"],
            )

    def test_a_signals_file_past_the_read_limit_shows_its_newest_lines(self):
        # 7,000 skipped signals a minute apart from Dec 20, 00:00 UTC, past the 1 MiB read limit.
        start = datetime(2026, 12, 20, tzinfo=timezone.utc)
        signals = b"".join(
            json.dumps({
                "ts": (start + timedelta(minutes=i)).isoformat(), "coin": "SOL", "strategy": "squeeze-breakout",
                "side": "long", "action": "skipped", "reason": "Already 3 open trades, the most allowed at once",
            }).encode() + b"\n"
            for i in range(7000)
        )
        self.assertGreater(len(signals), server.DRY_RUN_MAX_BYTES)
        snapshot = self.snapshot({"status.json": SCANNER_STATUS, "signals.jsonl": signals})
        page = server.scanner_page(snapshot)
        rows, notes = self.signals(page)
        # The newest, 6,999 minutes after the start, is Dec 24, 20:39 UTC: 4:39 AM Manila.
        self.assertEqual(rows[0][0], "Dec 25, 4:39 AM")
        self.assertEqual(rows[1][0], "Dec 25, 4:38 AM")
        # Ten rows a page by default, whatever the file holds.
        self.assertEqual(len(rows), 10)
        self.assertEqual(len(notes), 1)
        markup = page.decode()
        total = int(notes[0].split()[0])
        # The 1 MiB read limit keeps the newest 5,793 of the 7,000 lines.
        self.assertEqual(total, 5793)
        # Rows per page: 10 is current; 50 and 100 are links the server itself answers.
        self.assertIn('<span class="sg-size sg-cur" aria-current="true">10</span>', markup)
        self.assertEqual(
            re.findall(r'<a class="sg-size" href="/dry-runs/scanner\?signals=(\d+)&amp;page=1">(\d+)</a>', markup),
            [("50", "50"), ("100", "100")],
        )
        self.assertIn(f'<span class="sg-pages">Page 1 of {-(-total // 10)}</span>', markup)
        self.assertIn('<span class="sg-prev sg-off">&lsaquo; Prev</span>', markup)
        self.assertIn('<a class="sg-next" href="/dry-runs/scanner?signals=10&amp;page=2">Next &rsaquo;</a>', markup)
        # Page 2 shows the next ten; a size of 100 shows a hundred rows on each of its pages.
        rows2, _notes = self.signals(server.scanner_page(snapshot, signals_size=10, signals_page=2))
        self.assertEqual(rows2[0][0], "Dec 25, 4:29 AM")
        self.assertEqual(len(rows2), 10)
        wide = server.scanner_page(snapshot, signals_size=100, signals_page=2)
        rows3, _notes = self.signals(wide)
        self.assertEqual(len(rows3), 100)
        self.assertEqual(
            re.findall(r'<span class="sg-pages">Page (\d+) of (\d+)</span>', wide.decode()),
            [("2", str(-(-total // 100)))],
        )

class ScannerTradesTest(unittest.TestCase):
    """HUD-158: the five Dry Runs strategy tabs show only their own Paper run card and its
    Open trades and Closed trades tables; the Scanner paper book card is gone from them. The
    Scanner tab keeps its own open and closed trades, the scanner's balance, results and 30-trade
    count kept apart from the Paper run's, and its versions and switched-on strategies read from
    its records. Scanner open rows still carry the same columns plus Strategy on the Scanner tab,
    each row's strategy linking to its tab."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def snapshot(self, scanner=None):
        """A Dry Runs snapshot of the two runs' own files plus these scanner version folders
        (files["scanner/v2"] is v2), read 28 seconds after the scanner's 8:23 PM check."""
        files = dict(FakePracticeBox().files)
        files.update(scanner or {})
        self.box = FakePracticeBox(files=files)
        with mock.patch.object(server.subprocess, "run", side_effect=self.box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=SCANNER_LIVE_READ_AT):
            return server.build_dry_runs()

    def cards(self, page):
        """Each Scanner paper book card on a strategy tab; HUD-158 hides all of them."""
        markup = page.decode() if isinstance(page, bytes) else page
        return re.findall(r'<article class="card sc-card sc-strategy".*?</article>', markup, re.S)

    def rows(self, markup, table):
        """The shown cells of each body row of the tables with class table, charts left out."""
        parser = parse_btc(markup)
        found = []
        for line in btc_find(parser, "tr", anc_cls=table):
            if "ot-chart-row" in line["classes"]:
                continue
            cells = [e for e in parser.elements if e["tag"] == "td" and any(a is line for a in e["ancestors"])]
            if cells:
                found.append([clean(cell["text"]) for cell in cells])
        return found

    def test_switched_on_tabs_show_the_scanners_trades_alone(self):
        snapshot = self.snapshot({"scanner/v2": scanner_live_files("v2")})
        for slug, _name in DRY_RUN_TABS:
            with self.subTest(tab=slug):
                page = server.dry_run_page(slug, snapshot).decode()
                self.assertEqual(self.cards(page), [])
                self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', page), [])
                text = visible_text(page)
                self.assertNotIn("Scanner paper book", text)
                self.assertNotIn("Scanner figures", text)
                self.assertNotIn("Scanner open trades", text)
                self.assertNotIn("Scanner closed trades", text)
                self.assertEqual(len(re.findall(r'<article class="card btc-card dry-card"', page)), 1)
        # Worked by hand from state.json: on the Scanner tab, size is quantity times entry price;
        # price now is the bid for a long and the ask for a short, where a close would fill;
        # unrealised is price now less entry, times quantity, the other way round for a short;
        # the stop-loss is the strategy's current one, moved to the entry price once breakeven.
        cases = {
            "Kalman SuperTrend": [
                ["ETH", "Long", "\u2014", "\u2014", "$20.00", "1,612.13", "1,609.32",
                 "\u2212$0.03 \u22120.17%", "1,587.12", "Dec 25, 7:00 PM", "\u2014"],
                ["PUMP", "Short", "\u2014", "\u2014", "$20.00", "0.003112", "0.003115",
                 "\u2212$0.02 \u22120.10%", "0.0032021", "Dec 25, 7:00 PM", "\u2014"],
                ["BNB", "Long", "\u2014", "\u2014", "$20.00", "473.49", "471.49",
                 "\u2212$0.08 \u22120.42%", "468.20", "Dec 25, 7:00 PM", "\u2014"],
                ["1000PEPE", "Long", "\u2014", "\u2014", "$20.00", "0.0039583", "0.0040044", "+$0.23 +1.16%",
                 "0.0039583 at entry", "Dec 25, 6:00 PM", "\u2014"],
                ["ZIL", "Short", "\u2014", "\u2014", "$20.00", "0.0010206", "0.0010641",
                 "\u2212$0.85 \u22124.26%", "0.001089", "Dec 25, 3:00 PM", "\u2014"],
            ],
            "Squeeze Breakout": [
                ["1000PEPE", "Long", "\u2014", "\u2014", "$20.00", "0.0040612", "0.0040044",
                 "\u2212$0.28 \u22121.40%", "0.0038324", "Dec 25, 7:00 PM", "\u2014"],
                ["SKYAI", "Short", "\u2014", "\u2014", "$20.00", "0.07321", "0.08587",
                 "\u2212$3.46 \u221217.29%", "0.095196", "Dec 25, 4:00 PM", "\u2014"],
            ],
        }
        scanner = server.scanner_page(snapshot).decode()
        parser = parse_btc(scanner)
        self.assertEqual(
            btc_text(parser, "th", anc_cls="sc-open"),
            ["Strategy", "Coin", "Side", "Market direction", "Trend alignment", "Size", "Entry price",
             "Price now", "Unrealised", "Stop-loss", "Opened", "Holding (running)"],
        )
        rows = self.rows(scanner, "sc-open")
        for name, expected in cases.items():
            self.assertEqual([row[1:] for row in rows if row[0] == name], expected, name)
        self.assertEqual([row[0] for row in rows if row[0] in cases].count("Kalman SuperTrend"), 5)
        self.assertEqual([row[0] for row in rows if row[0] in cases].count("Squeeze Breakout"), 2)
        self.assertIn(
            "Unrealised is before fees and funding: the price move since entry, at the scanner's last quote "
            "on the side a close would fill (the bid for a long, the ask for a short). Prices are from its "
            "check at Dec 25, 8:23 PM. Prices are in USDT. Click a coin to open its daily chart.",
            section_text(scanner, "Open trades"),
        )
        self.assertIn("Total unrealised \u2212$4.50", visible_text(scanner))
        self.assertIn("No closed trades yet", visible_text(scanner))
        self.assertNotIn("Recent signals", visible_text(scanner))
        self.assertNotRegex(scanner, r"<(form|input|select|textarea)\b")

    def test_tabs_of_strategies_the_scanner_has_switched_off_say_it_is_not_used(self):
        snapshot = self.snapshot({"scanner/v2": scanner_live_files("v2")})
        for slug, _name in (
            ("session-breakout", "Session Breakout"),
            ("amd-po3", "AMD Po3"),
            ("adaptive-volatility-trend", "Adaptive Volatility Trend"),
        ):
            with self.subTest(tab=slug):
                page = server.dry_run_page(slug, snapshot).decode()
                self.assertEqual(self.cards(page), [])
                text = visible_text(page)
                self.assertNotIn("Scanner paper book", text)
                self.assertNotIn("Not used by the scanner", text)
                self.assertNotIn("switched off in scanner", text)
        # The Scanner tab's coin grid still marks their cells off.
        scanner = server.scanner_page(snapshot).decode()
        self.assertIn('data-state="off"', scanner)
        self.assertIn("Off", visible_text(scanner))

    def test_the_scanner_tabs_open_trades_name_each_strategy_and_link_to_its_tab(self):
        snapshot = self.snapshot({"scanner/v2": scanner_live_files("v2")})
        page = server.scanner_page(snapshot).decode()
        self.assertEqual(
            re.findall(r'<section class="sc-part[^"]*" aria-label="([^"]+)">', page)[:4],
            ["Status", "Open trades", "Coins and strategies", "Progress to 30 closed trades"],
        )
        part = page[page.rindex("<", 0, page.index('aria-label="Open trades"')):]
        part = part[: part.index("</section>")]
        self.assertEqual(
            btc_text(parse_btc(part), "th"),
            ["Strategy", "Coin", "Side", "Market direction", "Trend alignment", "Size", "Entry price",
             "Price now", "Unrealised", "Stop-loss", "Opened", "Holding (running)"],
        )
        self.assertIn("7 open \u00b7 newest first, Manila time", visible_text(part))
        self.assertIn("Unrealised is before fees and funding", visible_text(part))
        # Newest first by opening time; of two opened together, Squeeze Breakout before Kalman
        # SuperTrend as the tabs list them, then by coin.
        expected = [
            ("kalman-supertrend", "Kalman SuperTrend", "ETH"),
            ("kalman-supertrend", "Kalman SuperTrend", "PUMP"),
            ("squeeze-breakout", "Squeeze Breakout", "1000PEPE"),
            ("kalman-supertrend", "Kalman SuperTrend", "BNB"),
            ("kalman-supertrend", "Kalman SuperTrend", "1000PEPE"),
            ("squeeze-breakout", "Squeeze Breakout", "SKYAI"),
            ("kalman-supertrend", "Kalman SuperTrend", "ZIL"),
        ]
        rows = self.rows(part, "sc-open")
        self.assertEqual([(row[0], row[1]) for row in rows], [(name, coin) for _slug, name, coin in expected])
        # Every open row's coin opens a hidden chart row of its own, one per trade.
        self.assertEqual(len(re.findall(r'<tr class="ot-chart-row"', part)), len(expected))
        self.assertEqual(
            len(re.findall(r'<button type="button" class="ot-toggle"', part)), len(expected)
        )
        self.assertEqual(
            re.findall(r'<tr class="ot-row"><td class="ot-strategy" data-label="Strategy">'
                       r'<a class="ot-link" href="([^"]+)">([^<]+)</a>', part),
            [(f"/dry-runs/{slug}", name) for slug, name, _coin in expected],
        )
        # Each strategy tab is its own Paper run only: no scanner card, anchor or pair query.
        for slug, _name, _coin in expected:
            strategy_page = server.dry_run_page(slug, snapshot).decode()
            self.assertEqual(self.cards(strategy_page), [])
            self.assertNotIn('id="scanner-v2"', strategy_page)
            self.assertNotIn("Scanner paper book", visible_text(strategy_page))
            self.assertIn(f'data-run="{slug}"', strategy_page)

    def test_a_session_breakout_trade_shows_the_stop_its_controller_holds(self):
        def session_on(body):
            body["strategies"]["session-breakout"] = {"closed_trades": 0, "enabled": True}
            for item in body["coins"]:
                item["cells"]["session-breakout"] = "long_open" if item["coin"] == "ETH" else "quiet"

        def eth_long(body):
            body["pairs"] = {"session-breakout:ETH": json.loads(SCANNER_V2_SESSION_ETH)}

        snapshot = self.snapshot({
            "scanner/v2": scanner_live_files(
                "v2", status=scanner_edit(SCANNER_LIVE_STATUS, session_on),
                state=scanner_edit(SCANNER_LIVE_STATE, eth_long), signals=None,
            ),
        })
        # Worked by hand from the record: 0.0125695 ETH at 1591.15 is $20.00; the bid, 1586.04,
        # is 5.11 under entry, \u2212$0.06 and \u22120.32%; stop_level 1575.2385 shows as 1,575.24; it
        # opened at 13:10 UTC.
        rows = self.rows(server.scanner_page(snapshot).decode(), "sc-open")
        eth = next(row for row in rows if row[0] == "Session Breakout" and row[1] == "ETH")
        self.assertEqual(
            eth,
            ["Session Breakout", "ETH", "Long", "\u2014", "\u2014", "$20.00", "1,591.15", "1,586.04",
             "\u2212$0.06 \u22120.32%", "1,575.24", "Dec 25, 9:10 PM", "\u2014"],
        )
        strategy_page = server.dry_run_page("session-breakout", snapshot).decode()
        self.assertEqual(self.cards(strategy_page), [])
        self.assertNotIn("Scanner paper book", visible_text(strategy_page))
        self.assertNotIn("1,575.24", strategy_page)

    def test_the_scanners_balance_results_and_count_stay_apart_from_the_runs(self):
        keep_every_v1(self)
        # The scanner closes the SKYAI Squeeze short on an opposite signal: status.json counts the
        # trade, state.json drops the position and books the result, trades.jsonl gains the row.
        def closed_status(body):
            body["strategies"]["squeeze-breakout"]["closed_trades"] = 1
            next(item for item in body["coins"] if item["coin"] == "SKYAI")["cells"]["squeeze-breakout"] = "quiet"

        def closed_state(body):
            body["pairs"]["squeeze-breakout:SKYAI"]["open_position"] = None
            body["results"] = json.loads(SCANNER_SKYAI_RESULTS)

        closed = self.snapshot({"scanner/v2": scanner_live_files(
            "v2",
            status=scanner_edit(SCANNER_LIVE_STATUS, closed_status),
            state=scanner_edit(SCANNER_LIVE_STATE, closed_state),
            **{"trades.jsonl": SCANNER_SKYAI_TRADE},
        )})
        page = server.dry_run_page("squeeze-breakout", closed).decode()
        self.assertEqual(self.cards(page), [])
        self.assertNotIn("Scanner figures", visible_text(page))
        self.assertNotIn("Scanner paper book", visible_text(page))
        self.assertNotIn("$196.51", page)
        self.assertNotIn("$96.51", page)
        # The Scanner tab keeps the scanner's own figures: $100.00 start less the trade's
        # \u2212$3.485994 after fees and funding is its $96.51; with Kalman's $100 start the Status
        # line totals $196.51 and \u2212$3.49 over both switched-on strategies.
        scanner_page = server.scanner_page(closed).decode()
        self.assertEqual(
            section_text(scanner_page, "Status"),
            "Status State Running Last check Dec 25, 8:23 PM Coins watched 20 Open trades 6 "
            "Long vs short 4 long \u00b7 2 short Total unrealised \u2212$1.04 Realised P&L \u2212$3.49 "
            "Paper balance $196.51 Return of start balance \u22121.74%",
        )
        self.assertIn("Open trades 6", section_text(scanner_page, "Open trades"))
        # The run's own card and its Dashboard tile read the same with or without the scanner's
        # trade: no scanner figure is added to the run's.
        alone = self.snapshot()
        own = re.compile(r'<article class="card btc-card dry-card".*?</article>', re.S)
        alone_card = own.search(server.dry_run_page("squeeze-breakout", alone).decode()).group(0)
        self.assertEqual(visible_text(own.search(page).group(0)), visible_text(alone_card))
        self.assertIn("No closed trade yet", visible_text(alone_card))
        now_ms = int(SCANNER_LIVE_READ_AT * 1000)
        self.assertEqual(server.dry_runs_row(closed, now_ms=now_ms), server.dry_runs_row(alone, now_ms=now_ms))

    def test_versions_and_switched_on_strategies_come_from_the_scanners_records(self):
        with self.subTest(case="no scanner folder yet"):
            snapshot = self.snapshot()
            scanner = server.scanner_page(snapshot)
            self.assertIn("Scanner not started yet", visible_text(scanner))
            for slug, _name in DRY_RUN_TABS:
                page = server.dry_run_page(slug, snapshot)
                self.assertEqual(self.cards(page), [])
                self.assertNotIn("Scanner not started yet", visible_text(page))
                self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', page.decode()), [])
            self.assertEqual([path for path in self.box.pulled() if "/scanner/" in path], [])

        with self.subTest(case="a version folder holding only its code"):
            snapshot = self.snapshot({
                "scanner/v2": scanner_live_files("v2"),
                "scanner/v3": {"code/config_scanner_v3.yml": SCANNER_LIVE_CONFIG.replace(b"v1", b"v3")},
            })
            self.assertEqual(
                re.findall(r'<span class="chip">Scanner (v\d+)</span>', server.scanner_page(snapshot).decode()),
                ["v2"],
            )
            for slug, _name in DRY_RUN_TABS:
                page = server.dry_run_page(slug, snapshot).decode()
                self.assertEqual(self.cards(page), [])
                self.assertNotIn('id="scanner-v2"', page)
                self.assertNotIn('id="scanner-v3"', page)
            # It looked for v3's status and state, found neither, and read nothing more there.
            self.assertEqual(
                [path for path in self.box.pulled() if "/scanner/v3/" in path],
                [f"{SCANNER_ROOT_PULLED}/v3/status.json", f"{SCANNER_ROOT_PULLED}/v3/state.json"],
            )

        with self.subTest(case="version 3 starts with Session Breakout switched on"):
            def session_on(body):
                body["strategies"]["session-breakout"] = {"closed_trades": 0, "enabled": True}
                for item in body["coins"]:
                    item["cells"]["session-breakout"] = "quiet"

            def fresh(body):
                body["pairs"] = {}

            snapshot = self.snapshot({
                "scanner/v2": scanner_live_files("v2"),
                "scanner/v3": scanner_live_files(
                    "v3", status=scanner_edit(SCANNER_LIVE_STATUS, session_on),
                    state=scanner_edit(SCANNER_LIVE_STATE, fresh), signals=None,
                ),
            })
            # Only the newest started version shows (Dec 27 ask), so v2's card and sections are gone.
            scanner = server.scanner_page(snapshot).decode()
            self.assertEqual(re.findall(r'<span class="chip">Scanner (v\d+)</span>', scanner), ["v3"])
            self.assertEqual(section_text(scanner, "Open trades"), "Open trades No open trades")
            for slug, _name in DRY_RUN_TABS:
                page = server.dry_run_page(slug, snapshot).decode()
                self.assertEqual(self.cards(page), [])
                self.assertNotIn('id="scanner-v3"', page)
                self.assertNotIn("Scanner paper book", visible_text(page))
# Dashboard rows captain's ask: real readings from the host at 11:55:41 AM Manila on Dec 25,
# as the server gave them. In the same moment free -b said 58815348736 bytes available of
# 67426013184, df -B1 said 872433446912 available on / (28% used), uptime said "up 253 days,
# 12:09" with load 4.83, 6.35, 6.80, incus info said Memory (current) 13.86GiB of the 24GiB
# limit, and the practice box's own df said 145326145536 available (7% used).
SERVER_READ_AT = 1798170941.918652915
SERVER_MEMINFO = (
    "MemTotal:       65845716 kB\n"
    "MemFree:        18599976 kB\n"
    "MemAvailable:   57436864 kB\n"
    "Buffers:         1954732 kB\n"
    "Cached:         33579540 kB\n"
)
# /proc/stat's first line twice, 1.03 seconds apart.
SERVER_STAT_BEFORE = "cpu  371359998 11681371 95506138 25509831192 10096361 0 19618207 0 0 0\n"
SERVER_STAT_AFTER = "cpu  371360102 11681423 95506224 25509832145 10096361 0 19618212 0 0 0\n"
SERVER_LOADAVG = "4.83 6.35 6.80 2/1714 606752\n"
SERVER_STATVFS = (4096, 309609021, 228728998, 212996447)  # f_frsize, f_blocks, f_bfree, f_bavail of /
SERVER_UPTIME = "21902950.19 255098312.47\n"
SERVER_REBOOT_REQUIRED_AT = 1796882863  # the file's time: Dec 10, 2:07 PM Manila
# The memory part of `incus query /1.0/instances/openrig-sandbox/state`; the rest of the answer
# (network addresses and so on) is not read.
BOX_STATE = (
    '{"memory": {"swap_usage": 0, "swap_usage_peak": 0, "total": 25769803776, '
    '"usage": 14880133120, "usage_peak": 0}, "status": "Running"}'
)
BOX_DF = (
    "Filesystem         1-blocks        Used    Available Capacity Mounted on\n"
    "/dev/loop0     157396975616 10443440128 145326145536       7% /\n"
)
HOST_IDS = (
    "a9e4cac90506b6a2c8938c11f874f4e9c3505b772f3b7ade3922d6c0af858436\n"
    "722694e80233b5797763db38ec0f4a192d12b98c1e570f53282df3169efd6ccc\n"
    "443ae90ed84e028c3e4e207370f5a307852cd640c1e0ebfc507d827bae4eaf4f\n"
    "aa02c1fb0236f96394eabd3267b1dceab520143c436efb2bf573fcb0ab19975b\n"
    "da1b2c76c72b1e1384d2d97dd9910912c5ab9760f1d6428d65723ba9bac038f1\n"
    "07c73a61b385ab329dda652df5a2ca8e984c966c1c3e7277c2bdf0ae9c749a04\n"
    "c96e341c395fe40a1d61d8da20aeae438275e31c4a379699b63dd4d93ad82037\n"
    "bb954c6ca60932a048d71343245e4d55e661ed91fe902be2777cb7ec951a7eba\n"
    "2283d6f153a753bc17e320aac3908545f6842ee37a4f0a71f3f7771ef93036f2\n"
    "9a4ae37b5e138c24e1c87d4fc2997cce99a75993381723c789b961ea9def2624\n"
)
# hummingbot-postgres was restarted once by Docker, on Dec 15: long before this reading.
HOST_INSPECT_LINES = (
    "/hummingbot\trunning\t0\t2026-12-23T14:00:21.493405615Z\t",
    "/hb4\trunning\t0\t2026-12-23T14:00:19.968502007Z\t",
    "/hb5\trunning\t0\t2026-12-23T14:00:19.585499104Z\t",
    "/hb6\trunning\t0\t2026-12-23T13:08:57.937256649Z\t",
    "/hb3\trunning\t0\t2026-12-21T18:38:14.965946614Z\t",
    "/hb1\trunning\t0\t2026-12-21T18:38:03.359370397Z\t",
    "/hb2\trunning\t0\t2026-12-21T17:42:48.779441539Z\t",
    "/hummingbot-api\trunning\t0\t2026-12-15T17:05:32.767443565Z\t",
    "/hummingbot-postgres\trunning\t1\t2026-12-15T17:04:55.320395999Z\thealthy",
    "/hummingbot-broker\trunning\t0\t2026-12-15T17:04:52.137373144Z\thealthy",
)
BOX_IDS = (
    "63c068349685f38a5e2ebc4b2b785260c06968ee363b4ecbc20c43c9eaef7740\n"
    "cb25da128ddfbd57675d6e2228408f067787ab39bfe9b82b13511d668b195b10\n"
    "739a7daa1b8b0d37d36c9e224bfdc2a8266c0ddeff0fcb3f45610163a08a13e7\n"
    "89dc77aee4d087db1be852c301bdb91a532c59ffb8b575e679acb5c4a61dae69\n"
    "72531bf6183caa7798bd11606aff6abc05ddc3283e2a21b1e9c8ed0a39bbd3ac\n"
)
BOX_INSPECT_LINES = (
    "/hb-kalman-supertrend\trunning\t0\t2026-12-24T18:33:45.608676573Z\t",
    "/hb-adaptive-volatility-trend\trunning\t0\t2026-12-24T18:32:48.666072606Z\t",
    "/hb-amd-po3\trunning\t0\t2026-12-24T18:31:20.873230288Z\t",
    "/hb-session-breakout\trunning\t0\t2026-12-24T09:35:08.872475608Z\t",
    "/hb-squeeze-breakout\trunning\t0\t2026-12-24T16:37:45.757748302Z\t",
)
SERVER_READINGS = (
    "memory", "cpu", "disk", "containers", "uptime", "box_memory", "box_disk", "box_containers",
)
# The row as the server's own readings above give it.
SERVER_ROW_TILES = {
    "memory": "Memory available OK 54.8 GB 87% of 62.8 GB total",
    "cpu": "CPU OK 21% busy Over the last few seconds Load 6.35 of 12, 5-min average 15-min average 6.80",
    "disk": "Disk free OK 812.5 GB 72% free on the main drive",
    "containers": "Bots OK 10 of 10 running 0 unhealthy · 0 restarting",
    "uptime": "Uptime 253 days, 12 h Restart needed since Dec 10",
    "box_memory": "Memory used OK 13.9 of 24.0 GB 58% of its limit",
    "box_disk": "Disk free OK 135.3 GB 93% free on its own drive",
    "box_containers": "Bots OK 5 of 5 running 0 unhealthy · 0 restarting",
}
# Dry Runs third captain's ask's readings (Session Breakout's closed trade, Squeeze Breakout
# waiting for its first), read 11 seconds after Session Breakout's newest tick: 9:33:40 AM Manila.
DRY_ROW_READ_AT = 1798162420.0


class DryRunVersionsTest(unittest.TestCase):
    """Follow-up captain's ask: the Dry Runs pages read version 2 once it runs. Follower runs
    live in containers hb-<strategy>-v2 with records in data/dry_run/<strategy>/v2/, and each
    trades whichever coin the scanner signals, so the Dashboard's Dry runs row names that coin.
    Every strategy's v1 run is retired (DryRunsV1RemovedTest). Each tab shows a Paper run card
    first, with the newest run's figures or Not started until one runs, and the separate Scanner
    paper book card below it (HUD-154)."""

    def setUp(self):
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_dry_run_candles_cache)

    def box(self, v1=None, **later):
        files = dict(FakePracticeBox().files)
        if v1 is not None:
            files["squeeze-breakout"] = v1
        files.update({f"{slug.replace('_', '-')}/v2": folder for slug, folder in later.items()})
        containers = {
            "hb-session-breakout": (SESSION_INSPECT, SESSION_TOP),
            "hb-squeeze-breakout": (SQUEEZE_INSPECT, SQUEEZE_TOP),
            "hb-squeeze-breakout-v2": (SQUEEZE_INSPECT, FOLLOWER_TOP),
        }
        return FakePracticeBox(files=files, containers=containers)

    def snapshot(self, box, klines=None):
        self.klines = klines or FakeKlines()
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=self.klines), \
                mock.patch.object(server.time, "time", return_value=SCANNER_LIVE_READ_AT):
            return server.build_dry_runs()

    def own_cards(self, page):
        markup = page.decode() if isinstance(page, bytes) else page
        return re.findall(r'<article class="card btc-card dry-card".*?</article>', markup, re.S)

    def test_a_follower_v2_run_shows_on_the_dashboard_row_and_its_tab_keeps_the_scanner(self):
        box = self.box(squeeze_breakout=FOLLOWER_FILES)
        snapshot = self.snapshot(box)

        # The tab shows only its Paper run card; the Scanner paper book card is gone.
        page = server.dry_run_page("squeeze-breakout", snapshot).decode()
        own = self.own_cards(page)
        self.assertEqual(len(own), 1)
        self.assertIn('data-version="v2"', own[0])
        own_text = visible_text(own[0])
        self.assertIn("Paper run \u00b7 Squeeze Breakout", own_text)
        self.assertIn("Run v2", own_text)
        self.assertIn("1000PEPE-USDT", own_text)
        self.assertNotIn("Scanner paper book", visible_text(page))
        self.assertNotIn("Scanner not started yet", visible_text(page))
        self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', page), [])

        # The Dashboard's Dry runs card shows the v2 run's own figures, never v1's.
        row = server.dry_runs_row(snapshot, now_ms=int(SCANNER_LIVE_READ_AT * 1000))
        squeeze = dry_rows(row)["/dry-runs/squeeze-breakout"]
        self.assertEqual(clean(squeeze["pill"]), "Running")
        self.assertEqual(clean(squeeze["meta"][0]), "Paper run \u00b7 Run v2 \u00b7 1000PEPE-USDT")
        # One closed trade at \u2212$3.49: $100.00 start less it leaves a $96.51 paper balance.
        self.assertEqual(
            [clean(cell["text"]) for cell in squeeze["cells"][1:5]],
            ["\u2212$3.49", "$100.00", "$96.51", "1 of 30"],
        )
        self.assertEqual(clean(squeeze["meta"][1]), "\u22123.49% of start")
        # The open 1000PEPE long is \u2212$0.38 unrealised at the daily candle's close.
        self.assertEqual(clean(squeeze["cells"][5]["text"]), "Long \u2212$0.38")
        self.assertEqual(clean(squeeze["meta"][2]), "unrealised, before fees and funding")
        # No other strategy has a later run here and every v1 is retired, so the totals hold this run alone.
        self.assertIn(
            "Paper runs total</strong> &middot; Paper balance $96.51 &middot; Paper P&amp;L \u2212$3.49 "
            "&middot; 1 of 30 closed trades &middot; 1 open position &middot; 1 of 5 paper runs read",
            row,
        )
        # The coin is the one its state names, with its own daily candles.
        self.assertEqual(sorted(self.klines.symbols()), ["1000PEPEUSDT", "SOLUSDT"])

    def test_until_a_v2_run_writes_its_state_no_card_or_row_names_v2(self):
        # A v2 folder with no state.json yet: its code copied in, its runner not started. With
        # every v1 retired, each tab's Paper run card reads Not started and names no version.
        cases = {
            "no v2 folder": self.box(),
            "v2 folder before its first state": self.box(
                squeeze_breakout={}, kalman_supertrend={}, session_breakout={}
            ),
        }
        for case, box in cases.items():
            server.reset_dry_run_candles_cache()
            snapshot = self.snapshot(box)
            row = server.dry_runs_row(snapshot, now_ms=int(SCANNER_LIVE_READ_AT * 1000))
            self.assertNotIn("Run v2", row)
            for slug, _name in DRY_RUN_TABS:
                with self.subTest(case=case, slug=slug):
                    page = server.dry_run_page(slug, snapshot).decode()
                    self.assertNotIn("data-version", page)
                    own = self.own_cards(page)
                    self.assertEqual(len(own), 1)
                    self.assertIn("Dry run has not started", visible_text(own[0]))
                    self.assertNotIn("Run v", visible_text(own[0]))
                    self.assertIn(f"Paper run \u00b7 {dict(DRY_RUN_TABS)[slug]}", visible_text(own[0]))
                    self.assertEqual(
                        re.findall(r'<article class="card[^"]*" data-style="scanner"', page), []
                    )
                    self.assertNotIn("Scanner paper book", visible_text(page))
            inspected = [argv[argv.index("container") + 1] for argv in box.calls if "inspect" in argv]
            self.assertFalse([name for name in inspected if name.endswith("-v2")], case)
            self.assertEqual(self.klines.symbols(), ["SOLUSDT"])

    def test_a_v2_run_whose_records_name_no_coin_yet_says_so(self):
        # A signal the run skipped names a coin it never traded, so the row does not take it.
        events = KALMAN_V2_EVENTS + KALMAN_V2_SKIPPED
        box = self.box(kalman_supertrend={"state.json": KALMAN_V2_STATE, "events.jsonl": events})
        snapshot = self.snapshot(box)
        row = server.dry_runs_row(snapshot, now_ms=int(SCANNER_LIVE_READ_AT * 1000))
        kalman = dry_rows(row)["/dry-runs/kalman-supertrend"]
        self.assertIn("Run v2 \u00b7 No coin yet", clean(kalman["meta"][0]))
        kalman_text = " ".join(
            clean(part) for part in [kalman["pill"]] + kalman["meta"] + [cell["text"] for cell in kalman["cells"]]
        )
        self.assertNotIn("INIT", kalman_text)
        self.assertNotIn("SOL", kalman_text)
        self.assertEqual(self.klines.symbols(), ["SOLUSDT"])
        # Its tab's Paper run card names no coin either, and no Scanner paper book card shows.
        page = server.dry_run_page("kalman-supertrend", snapshot).decode()
        own = self.own_cards(page)
        self.assertEqual(len(own), 1)
        self.assertIn('data-version="v2"', own[0])
        self.assertIn("No coin yet", visible_text(own[0]))
        self.assertNotIn("INIT", visible_text(own[0]))
        self.assertNotIn("SOL", visible_text(page))

    def test_the_dashboard_row_shows_the_newest_run_on_its_own(self):
        snapshot = self.snapshot(self.box(v1=SQUEEZE_CLOSED_FILES, squeeze_breakout=FOLLOWER_FILES))
        now_ms = int(SCANNER_LIVE_READ_AT * 1000)
        with_rows = server.dry_runs_row(snapshot, now_ms=now_ms)
        rows = dry_rows(with_rows)
        # v2's own \u2212$3.49 close, start and balance: v1's \u2212$0.24 is not added in.
        self.assertEqual(
            clean(rows["/dry-runs/squeeze-breakout"]["meta"][0]), "Paper run \u00b7 Run v2 \u00b7 1000PEPE-USDT"
        )
        self.assertEqual(clean(rows["/dry-runs/squeeze-breakout"]["cells"][1]["text"]), "\u2212$3.49")
        # The other strategies' rows read as they do with no v2 run.
        alone_row = server.dry_runs_row(
            self.snapshot(self.box(v1=SQUEEZE_CLOSED_FILES)), now_ms=now_ms
        )
        alone = dry_rows(alone_row)
        self.assertNotIn("Run v2", alone_row)
        # v1 is retired, so with no v2 the row names no run at all.
        self.assertNotIn("Run v1", alone_row)
        # With no v2, the v1 folder's records do not read as a started run, and nothing is summed in.
        self.assertEqual(clean(alone["/dry-runs/squeeze-breakout"]["cells"][1]["text"]), "\u2014")
        for slug, _name in DRY_RUN_TABS:
            if slug != "squeeze-breakout":
                with self.subTest(slug=slug):
                    self.assertEqual(rows[f"/dry-runs/{slug}"], alone[f"/dry-runs/{slug}"])

class DryRunsV1RemovedTest(unittest.TestCase):
    """Scanner v1 removal captain's ask (Dec 26), widened the same day: Dry Runs shows no scanner
    v1 anywhere (no Scanner tab card, no strategy tab section, no #scanner-v1 link) and reads
    none of its records, while scanner v2 still shows and updates; and Session Breakout, Squeeze
    Breakout and Kalman SuperTrend never read their v1 runs' records or containers, so the page
    copes with those containers gone. Their tabs show only their Scanner sections (HUD-121),
    with the v2 runs' figures on the Dashboard's Dry runs card. The Dec 27 ask retired AMD Po3's
    and Adaptive Volatility Trend's SOL-only v1 runs the same way, once their followers ran: no
    v1 is read or shown even while a strategy has no later run that the page could read."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def snapshot(self, box, read_at=SCANNER_LIVE_READ_AT):
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=read_at):
            return server.build_dry_runs()

    def pages(self, snapshot):
        """Every Dry Runs page, and the Dashboard's Dry runs row, by name."""
        pages = {"scanner": server.scanner_page(snapshot).decode()}
        pages.update((slug, server.dry_run_page(slug, snapshot).decode()) for slug, _name in DRY_RUN_TABS)
        pages["dashboard"] = server.dry_runs_row(snapshot, now_ms=int(SCANNER_LIVE_READ_AT * 1000))
        return pages

    def test_scanner_v1_is_never_read_shown_or_linked_and_v2_still_updates(self):
        # The practice box as it stands: v1's folder still holds its records; v2 runs with
        # Session Breakout switched on and its ETH long open.
        def session_on(body):
            body["strategies"]["session-breakout"] = {"closed_trades": 0, "enabled": True}
            for item in body["coins"]:
                item["cells"]["session-breakout"] = "long_open" if item["coin"] == "ETH" else "quiet"

        def eth_long(body):
            body["pairs"] = {"session-breakout:ETH": json.loads(SCANNER_V2_SESSION_ETH)}

        files = dict(FakePracticeBox().files)
        files["scanner"] = scanner_live_files()
        files["scanner/v2"] = scanner_live_files(
            "v2", status=scanner_edit(SCANNER_LIVE_STATUS, session_on), state=scanner_edit(SCANNER_LIVE_STATE, eth_long)
        )
        box = FakePracticeBox(files=files)
        pages = self.pages(self.snapshot(box))

        self.assertEqual([path for path in box.listed() if "/scanner/" in path], [SCANNER_LIST_PATH])
        scanner_pulls = [path for path in box.pulled() if "/scanner/" in path]
        self.assertIn(f"{SCANNER_ROOT_PULLED}/v2/status.json", scanner_pulls)
        self.assertEqual([path for path in scanner_pulls if "/scanner/v1/" in path], [])
        self.assertEqual(re.findall(r'<span class="chip">Scanner (v\d+)</span>', pages["scanner"]), ["v2"])
        for name, page in pages.items():
            with self.subTest(page=name):
                self.assertNotIn("scanner-v1", page)
                self.assertNotIn("/scanner/v1/", page)
                self.assertNotIn("scanner v1", visible_text(page))
                if name in dict(DRY_RUN_TABS):
                    self.assertEqual(re.findall(r'id="(scanner-v\d+)"', page), [])
                    self.assertNotIn("Scanner paper book", visible_text(page))
        # v2's own records show: its 8:23 PM check, and on the Scanner tab the Session Breakout ETH long.
        self.assertIn("State Running Last check Dec 25, 8:23 PM", section_text(pages["scanner"], "Status"))
        self.assertIn(
            "ETH Long — — $20.00 1,591.15",
            section_text(pages["scanner"], "Open trades"),
        )

        # v2 still updates: its next check, five minutes on, shows in the next snapshot.
        files["scanner/v2"] = dict(files["scanner/v2"], **{"status.json": scanner_edit(
            files["scanner/v2"]["status.json"], lambda body: body.update(checked_at="2026-12-25T12:28:22Z")
        )})
        later = self.snapshot(FakePracticeBox(files=files), read_at=SCANNER_LIVE_READ_AT + 300)
        self.assertIn(
            "State Running Last check Dec 25, 8:28 PM", section_text(server.scanner_page(later), "Status")
        )

    def test_no_strategy_reads_or_shows_its_v1_run(self):
        # Session Breakout's and Squeeze Breakout's v1 folders still hold their records, but no
        # v1 container is left. Squeeze Breakout's and Kalman SuperTrend's v2 runs have started;
        # Session Breakout's v2 has written no state yet. AMD Po3's and Adaptive Volatility
        # Trend's SOL-only v1 folders hold those same SOL records and their containers still
        # answer, and neither strategy has a later run the page can read.
        files = {
            "session-breakout": {"state.json": DRY_RUN_STATE, "events.jsonl": DRY_RUN_EVENTS},
            "squeeze-breakout": SQUEEZE_CLOSED_FILES,
            "squeeze-breakout/v2": FOLLOWER_FILES,
            "kalman-supertrend/v2": {"state.json": KALMAN_V2_STATE, "events.jsonl": KALMAN_V2_EVENTS},
            "amd-po3": {"state.json": DRY_RUN_STATE, "events.jsonl": DRY_RUN_EVENTS},
            "adaptive-volatility-trend": SQUEEZE_CLOSED_FILES,
        }
        box = FakePracticeBox(files=files, containers={
            "hb-squeeze-breakout-v2": (SQUEEZE_INSPECT, FOLLOWER_TOP),
            "hb-amd-po3": (SESSION_INSPECT, SESSION_TOP),
            "hb-adaptive-volatility-trend": (SQUEEZE_INSPECT, SQUEEZE_TOP),
        })
        snapshot = self.snapshot(box)
        retired = [slug for slug, _name in DRY_RUN_TABS]

        pulled = box.pulled()
        inspected = [argv[argv.index("container") + 1] for argv in box.calls if "inspect" in argv]
        for slug in retired:
            with self.subTest(slug=slug):
                self.assertEqual([path for path in pulled if f"/{slug}/v1/" in path], [])
                self.assertNotIn(f"hb-{slug}", inspected)
        self.assertEqual(sorted(inspected), ["hb-kalman-supertrend-v2", "hb-squeeze-breakout-v2"])

        pages = self.pages(snapshot)
        own = re.compile(r'<article class="card btc-card dry-card".*?</article>', re.S)
        # Every tab shows one Paper run card: the newest started v2 for Squeeze Breakout and
        # Kalman SuperTrend, and Not started dashes for the three with no later run; the Scanner
        # paper book card is gone from the strategy tabs. No v1 record, container or version shows.
        for slug in retired:
            with self.subTest(slug=slug):
                cards = own.findall(pages[slug])
                self.assertEqual(len(cards), 1)
                own_text = visible_text(cards[0])
                self.assertIn(f"Paper run \u00b7 {dict(DRY_RUN_TABS)[slug]}", own_text)
                self.assertEqual(
                    re.findall(r'<article class="card[^"]*" data-style="scanner"', pages[slug]), []
                )
                self.assertNotIn("Scanner paper book", visible_text(pages[slug]))
                self.assertNotIn(f"config_{slug}_v1.yml", pages[slug])
                self.assertNotIn('<span class="chip">Run v1</span>', pages[slug])
                self.assertNotIn('<span class="chip">Scanner v1</span>', pages[slug])
                self.assertNotIn('data-version="v1"', pages[slug])
                self.assertNotRegex(visible_text(pages[slug]), rf"Container hb-{slug}(?!-v2)")
                self.assertNotIn("SOL-USDT", visible_text(pages[slug]))
                if slug in ("squeeze-breakout", "kalman-supertrend"):
                    self.assertIn('data-version="v2"', cards[0])
                    self.assertIn("Run v2", own_text)
                    self.assertNotIn("Dry run has not started", own_text)
                else:
                    self.assertNotIn("data-version", cards[0])
                    self.assertIn("Dry run has not started", own_text)
                    self.assertIn("Not started", own_text)

        # The Dashboard's Dry runs card still shows each newest run, v2 over v1, on its own.
        rows = dry_rows(pages["dashboard"])
        self.assertEqual(
            clean(rows["/dry-runs/squeeze-breakout"]["meta"][0]), "Paper run \u00b7 Run v2 \u00b7 1000PEPE-USDT"
        )
        self.assertEqual(clean(rows["/dry-runs/squeeze-breakout"]["cells"][1]["text"]), "\u2212$3.49")
        self.assertIn("Paper run \u00b7 Run v2 \u00b7 No coin yet", clean(rows["/dry-runs/kalman-supertrend"]["meta"][0]))
        # A strategy with no later run read names no run or coin, and claims no position.
        for slug in ("session-breakout", "amd-po3", "adaptive-volatility-trend"):
            with self.subTest(row=slug):
                row = rows[f"/dry-runs/{slug}"]
                self.assertEqual(clean(row["pill"]), "Not started")
                self.assertEqual(
                    [clean(cell["text"]) for cell in row["cells"][1:]],
                    ["\u2014", "\u2014", "\u2014", "\u2014", "\u2014", "\u2014"],
                )
                self.assertEqual([clean(meta) for meta in row["meta"]], [])


# HUD-203 (Jan 2, 2027): AMD Po3's v7 follower runs inside the existing container hb-amd-po3-v6
# (Up 6 days), with no hb-amd-po3-v7 container built. Read at 07:23:03 UTC; its state ticked
# 07:22:02 UTC with an open XRP-USDT long, and hb-amd-po3-v6's docker top holds the v7 marker.
AMD_PO3_V7_READ_AT = 1798874583.0
AMD_PO3_V6_INSPECT = (
    '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,'
    '"Pid":2460208,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:56:22.595483942Z",'
    '"FinishedAt":"0001-01-01T00:00:00Z"}'
)
AMD_PO3_V7_TOP = (
    "PID                 CMD\n"
    "2460208             sleep infinity\n"
    "3923907             /opt/conda/envs/hummingbot/bin/python "
    "/home/hummingbot/data/dry_run/amd-po3/v7/code/run_follower.py --strategy amd-po3 "
    "--version v7 --deadline 1799431248\n"
)
AMD_PO3_V7_STATE = json.dumps({
    "state_schema": 1, "virtual_balance_usdt": "99.33", "deadline": 1799431248.0,
    "last_tick_ts": 1798874522.0,
    "open_position": {
        "side": "BUY", "pair": "XRP-USDT", "entry_price": "0.7174", "qty": "27.8",
        "entry_ts": 1798867800.0,
    },
}).encode()


class DryRunsContainerLookupTest(unittest.TestCase):
    """HUD-203 (Jan 2, 2027): a paper run's runner is found by its process marker across the
    practice box's running containers, trying hb-<slug>-<version> first; the hosting container's
    state is shown, and a fresh state.json tick keeps a runner not seen anywhere from reading as
    stopped or No container yet. A not-started run or pilot has no Run v1 chip."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def snapshot(self, box, read_at=AMD_PO3_V7_READ_AT):
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=read_at):
            return server.build_dry_runs()

    def test_amd_po3_v7_shows_running_in_the_container_that_holds_its_marker(self):
        box = FakePracticeBox(
            files={"amd-po3/v7": {"state.json": AMD_PO3_V7_STATE}},
            containers={"hb-amd-po3-v6": (AMD_PO3_V6_INSPECT, AMD_PO3_V7_TOP)},
        )
        snapshot = self.snapshot(box)
        page = server.dry_run_page("amd-po3", snapshot)
        text = visible_text(page)
        self.assertNotIn("No container yet", text)
        self.assertNotIn("Bot not running", text)
        # hb-amd-po3-v6 started 19:56 UTC on Dec 26: 3:56 AM Manila on Dec 27.
        self.assertIn("AMD Po3 Container running since Dec 27, 3:56 AM Bot running Paper Run v7", text)
        self.assertIn("Container hb-amd-po3-v6", text)
        self.assertIn("XRP-USDT", text)
        inspected = [argv[argv.index("container") + 1] for argv in box.calls if "inspect" in argv]
        self.assertEqual(inspected, ["hb-amd-po3-v7", "hb-amd-po3-v6"])
        row = dry_rows(server.dry_runs_row(snapshot, now_ms=int(AMD_PO3_V7_READ_AT * 1000)))
        self.assertEqual(clean(row["/dry-runs/amd-po3"]["pill"]), "Running")

    def test_a_fresh_tick_is_evidence_when_no_container_holds_the_marker(self):
        fresh = {"state.json": AMD_PO3_V7_STATE}
        old_state = json.loads(AMD_PO3_V7_STATE)
        old_state["last_tick_ts"] = AMD_PO3_V7_READ_AT - 11 * 60
        stale = {"state.json": json.dumps(old_state).encode()}
        no_tick = json.loads(AMD_PO3_V7_STATE)
        no_tick.pop("last_tick_ts")
        missing = {"state.json": json.dumps(no_tick).encode()}
        for case, files, reading in (
            ("fresh tick", fresh, "fresh"),
            ("stale tick", stale, "old"),
            ("missing tick", missing, "old"),
        ):
            with self.subTest(case):
                server.reset_dry_run_candles_cache()
                box = FakePracticeBox(
                    files={"amd-po3/v7": files},
                    containers={"hb-session-breakout": (SESSION_INSPECT, SESSION_TOP)},
                )
                snapshot = self.snapshot(box)
                page = visible_text(server.dry_run_page("amd-po3", snapshot))
                row = dry_rows(server.dry_runs_row(snapshot, now_ms=int(AMD_PO3_V7_READ_AT * 1000)))
                if reading == "fresh":
                    self.assertNotIn("No container yet", page)
                    self.assertIn("Container state unknown Bot running Paper Run v7", page)
                    self.assertEqual(clean(row["/dry-runs/amd-po3"]["pill"]), "Running")
                else:
                    self.assertIn("No container yet", page)
                    self.assertIn("Bot not running", page)
                    self.assertEqual(clean(row["/dry-runs/amd-po3"]["pill"]), "Stopped")

    def test_a_not_started_run_shows_no_run_chip(self):
        box = FakePracticeBox(files={}, containers={})
        snapshot = self.snapshot(box)
        for slug in ("amd-po3", "session-breakout"):
            with self.subTest(slug):
                page = visible_text(server.dry_run_page(slug, snapshot))
                self.assertIn("Dry run has not started", page)
                self.assertNotIn("Run v1", page)


# HUD-128 captain's ask (Dec 27): real readings from the practice box, pulled read only at
# 5:02 PM Manila on Dec 27, seven seconds after scanner v3's check. Scanner v3's status.json and
# config whole; its state.json with AMD Po3's two open trades and every strategy's results (its
# other eight open trades, its 90 pairs holding none, code hashes and coin list are left out);
# and its trades.jsonl rows for AMD Po3. Each follower's state.json without its code hashes, and
# its trades.jsonl; AMD Po3's and Adaptive Volatility Trend's events.jsonl too, since their tabs
# list their transactions. Adaptive Volatility Trend v2 has closed no trade, so it has no
# trades.jsonl.
SCANNER_V3_READ_AT = datetime(2026, 12, 27, 9, 2, 26, tzinfo=timezone.utc).timestamp()
SCANNER_V3_STATUS = (
    b'{"check_interval_s": 300, "checked_at": "2026-12-27T09:02:19Z", "coins": [{"cells": {"adaptive-v'
    b'olatility-trend": "quiet", "amd-po3": "quiet", "kalman-supertrend": "skipped", "session-breakout'
    b'": "quiet", "squeeze-breakout": "forming"}, "coin": "BTC"}, {"cells": {"adaptive-volatility-tren'
    b'd": "quiet", "amd-po3": "quiet", "kalman-supertrend": "long_open", "session-breakout": "long_ope'
    b'n", "squeeze-breakout": "forming"}, "coin": "ETH"}, {"cells": {"adaptive-volatility-trend": "qui'
    b'et", "amd-po3": "forming", "kalman-supertrend": "quiet", "session-breakout": "quiet", "squeeze-b'
    b'reakout": "forming"}, "coin": "ZEC"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3"'
    b': "quiet", "kalman-supertrend": "skipped", "session-breakout": "long_open", "squeeze-breakout": '
    b'"quiet"}, "coin": "SOL"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "forming",'
    b' "kalman-supertrend": "quiet", "session-breakout": "quiet", "squeeze-breakout": "quiet"}, "coin"'
    b': "SKYAI"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "quiet", "kalman-supertr'
    b'end": "quiet", "session-breakout": "forming", "squeeze-breakout": "quiet"}, "coin": "MOVE"}, {"c'
    b'ells": {"adaptive-volatility-trend": "quiet", "amd-po3": "quiet", "kalman-supertrend": "quiet", '
    b'"session-breakout": "quiet", "squeeze-breakout": "quiet"}, "coin": "CATI"}, {"cells": {"adaptive'
    b'-volatility-trend": "quiet", "amd-po3": "short_open", "kalman-supertrend": "quiet", "session-bre'
    b'akout": "quiet", "squeeze-breakout": "quiet"}, "coin": "XRP"}, {"cells": {"adaptive-volatility-t'
    b'rend": "quiet", "amd-po3": "quiet", "kalman-supertrend": "quiet", "session-breakout": "forming",'
    b' "squeeze-breakout": "quiet"}, "coin": "HOME"}, {"cells": {"adaptive-volatility-trend": "quiet",'
    b' "amd-po3": "long_open", "kalman-supertrend": "quiet", "session-breakout": "forming", "squeeze-b'
    b'reakout": "forming"}, "coin": "HYPE"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3'
    b'": "quiet", "kalman-supertrend": "quiet", "session-breakout": "forming", "squeeze-breakout": "qu'
    b'iet"}, "coin": "AT"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "forming", "ka'
    b'lman-supertrend": "quiet", "session-breakout": "forming", "squeeze-breakout": "forming"}, "coin"'
    b': "INIT"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "quiet", "kalman-supertre'
    b'nd": "quiet", "session-breakout": "quiet", "squeeze-breakout": "quiet"}, "coin": "DOGE"}, {"cell'
    b's": {"adaptive-volatility-trend": "quiet", "amd-po3": "forming", "kalman-supertrend": "quiet", "'
    b'session-breakout": "forming", "squeeze-breakout": "quiet"}, "coin": "BTW"}, {"cells": {"adaptive'
    b'-volatility-trend": "quiet", "amd-po3": "quiet", "kalman-supertrend": "long_open", "session-brea'
    b'kout": "long_open", "squeeze-breakout": "long_open"}, "coin": "BNB"}, {"cells": {"adaptive-volat'
    b'ility-trend": "quiet", "amd-po3": "forming", "kalman-supertrend": "quiet", "session-breakout": "'
    b'forming", "squeeze-breakout": "quiet"}, "coin": "TAO"}, {"cells": {"adaptive-volatility-trend": '
    b'"quiet", "amd-po3": "forming", "kalman-supertrend": "quiet", "session-breakout": "forming", "squ'
    b'eeze-breakout": "quiet"}, "coin": "ME"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-p'
    b'o3": "forming", "kalman-supertrend": "long_open", "session-breakout": "quiet", "squeeze-breakout'
    b'": "quiet"}, "coin": "IDOL"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "formi'
    b'ng", "kalman-supertrend": "quiet", "session-breakout": "forming", "squeeze-breakout": "forming"}'
    b', "coin": "NEAR"}, {"cells": {"adaptive-volatility-trend": "quiet", "amd-po3": "forming", "kalma'
    b'n-supertrend": "quiet", "session-breakout": "short_open", "squeeze-breakout": "forming"}, "coin"'
    b': "GWEI"}], "schema": 1, "state": "running", "strategies": {"adaptive-volatility-trend": {"close'
    b'd_trades": 0, "enabled": true}, "amd-po3": {"closed_trades": 3, "enabled": true}, "kalman-supert'
    b'rend": {"closed_trades": 2, "enabled": true}, "session-breakout": {"closed_trades": 5, "enabled"'
    b': true}, "squeeze-breakout": {"closed_trades": 1, "enabled": true}}}'
)
SCANNER_V3_STATE = (
    b'{"deadline": 1798919642.0, "first_started_at": 1798314845.1830745, "pairs": {"amd-po3:HYPE": {"a'
    b'waiting": [], "controller": {"_last_bar_ts": 1798361100.0, "_started_at": 1798314858.4389763, "e'
    b'xecutor_failed": false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "'
    b'trade": {"breakeven": false, "closing": null, "created_at": 1798338605.8636162, "entry": 69.005,'
    b' "entry_ts": 1798338600.0, "executor_id": "C6bF1H5JuZw4VuPzzANBZ8rFGTi4jER2jgxn8wHhAuPU", "seen"'
    b': true, "side": 1, "stop": 67.96992499999999, "stop_sent": false, "tp1": 70.04007499999999, "tp2'
    b'": 70.04007499999999, "tp3": 70.04007499999999, "width": 1.0350750000000062}}, "executor": {"clo'
    b'se_type": null, "filled_amount_quote": "20.00014491808505242411726771", "id": "C6bF1H5JuZw4VuPzz'
    b'ANBZ8rFGTi4jER2jgxn8wHhAuPU", "is_active": true, "is_done": false, "net_pnl_quote": "0", "side":'
    b' "BUY", "timestamp": 1798338605.8636162}, "last_quote": ["69.17600", "69.17700"], "last_signal":'
    b' [1798338600.0, "opened"], "last_tick_ts": 1798362139.5886755, "open_position": {"entry_ask": "6'
    b'9.00500", "entry_bid": "69.00400", "entry_price": "69.00500", "entry_ts": 1798338605.8636162, "e'
    b'xecutor_id": "C6bF1H5JuZw4VuPzzANBZ8rFGTi4jER2jgxn8wHhAuPU", "funding": [{"funding_time_ms": 179'
    b'8358400000, "pnl_usdt": "-0.001002789673137259164257403503", "rate": "0.00005000", "slot": 17983'
    b'58400.0}], "funding_rate_bps": "0.13260000", "levels": {"entry": 69.005, "stop": 67.969924999999'
    b'99, "tp1": 70.04007499999999, "tp3": 70.04007499999999, "width": 1.0350750000000062}, "open_fund'
    b'ing_usdt": "-0.001002789673137259164257403503", "qty": "0.2898361701048482345354288488", "side":'
    b' "BUY", "stop_loss": "0.020"}, "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}'
    b', "amd-po3:XRP": {"awaiting": [], "controller": {"_last_bar_ts": 1798361100.0, "_started_at": 17'
    b'98314858.4389763, "executor_failed": false, "loss_bound_crossed_at": null, "pending": null, "rea'
    b'lized_quote": "0", "trade": {"breakeven": false, "closing": null, "created_at": 1798344907.00882'
    b'7, "entry": 0.8049, "entry_ts": 1798344900.0, "executor_id": "HYFJ1LAPbS5hs1Mq4GbKDmuYVBcVSxTsGz'
    b'zJtpPHwxFY", "seen": true, "side": -1, "stop": 0.8169734999999999, "stop_sent": false, "tp1": 0.'
    b'7928265, "tp2": 0.7928265, "tp3": 0.7928265, "width": 0.01207349999999996}}, "executor": {"close'
    b'_type": null, "filled_amount_quote": "19.99875768681284551835517734", "id": "HYFJ1LAPbS5hs1Mq4Gb'
    b'KDmuYVBcVSxTsGzzJtpPHwxFY", "is_active": true, "is_done": false, "net_pnl_quote": "0", "side": "'
    b'SELL", "timestamp": 1798344907.008827}, "last_quote": ["0.8064", "0.8065"], "last_signal": [1798'
    b'344900.0, "opened"], "last_tick_ts": 1798362139.5886755, "open_position": {"entry_ask": "0.8050"'
    b', "entry_bid": "0.8049", "entry_price": "0.8049", "entry_ts": 1798344907.008827, "executor_id": '
    b'"HYFJ1LAPbS5hs1Mq4GbKDmuYVBcVSxTsGzzJtpPHwxFY", "funding": [{"funding_time_ms": 1798358400000, "'
    b'pnl_usdt": "0.001041472687744580408721038574", "rate": "0.00005198", "slot": 1798358400.0}], "fu'
    b'nding_rate_bps": "0.65530000", "levels": {"entry": 0.8049, "stop": 0.8169734999999999, "tp1": 0.'
    b'7928265, "tp3": 0.7928265, "width": 0.01207349999999996}, "open_funding_usdt": "0.00104147268774'
    b'4580408721038574", "qty": "24.84626374308963289645319585", "side": "SELL", "stop_loss": "0.020"}'
    b', "outage": null, "state_schema": 1, "virtual_balance_usdt": "100"}}, "results": {"amd-po3": {"c'
    b'losed_trades": 3, "coins": {"BTW": {"closed_trades": 1, "net_pnl_usdt": "0.277902587494147059798'
    b'4991958"}, "INIT": {"closed_trades": 1, "net_pnl_usdt": "0.08404863236180355936940754309"}, "SKY'
    b'AI": {"closed_trades": 1, "net_pnl_usdt": "-0.4437951244704016873894231380"}}, "net_pnl_usdt": "'
    b'-0.08184390461445106822151639911", "virtual_balance_usdt": "99.91815609538554893177848360"}, "ka'
    b'lman-supertrend": {"closed_trades": 2, "coins": {"AT": {"closed_trades": 1, "net_pnl_usdt": "0.3'
    b'597476496142533781153517570"}, "CATI": {"closed_trades": 1, "net_pnl_usdt": "-0.6578402431083134'
    b'360755372260"}}, "net_pnl_usdt": "-0.2980925934940600579601854690", "virtual_balance_usdt": "99.'
    b'70190740650593994203981453"}, "session-breakout": {"closed_trades": 5, "coins": {"BTW": {"closed'
    b'_trades": 1, "net_pnl_usdt": "-0.1816944635828949210262052402"}, "CATI": {"closed_trades": 1, "n'
    b'et_pnl_usdt": "-0.03291245429124542912454291245"}, "HOME": {"closed_trades": 1, "net_pnl_usdt": '
    b'"-0.07847960705090618435531102559"}, "INIT": {"closed_trades": 1, "net_pnl_usdt": "-0.0882355004'
    b'3135360803008099998"}, "SKYAI": {"closed_trades": 1, "net_pnl_usdt": "0.008850276330583012748197'
    b'630861"}}, "net_pnl_usdt": "-0.3724717490258171297879425474", "virtual_balance_usdt": "99.627528'
    b'25097418287021205745"}, "squeeze-breakout": {"closed_trades": 1, "coins": {"SOL": {"closed_trade'
    b's": 1, "net_pnl_usdt": "-0.3214214740384007888167641565"}}, "net_pnl_usdt": "-0.3214214740384007'
    b'888167641565", "virtual_balance_usdt": "99.67857852596159921118323584"}}, "state_schema": 1}'
)
SCANNER_V3_AMD_TRADES = (
    b'{"close_reason": "stop", "coin": "SKYAI", "counts_toward_result": true, "entry_price": "0.107460'
    b'0", "entry_ts_utc": "2026-12-27T01:30:13.762679+00:00", "exit_price": "0.1051900", "exit_ts_utc"'
    b': "2026-12-27T01:42:14.983616+00:00", "fees_usdt": "0.01978967940067935414824810385", "funding_m'
    b'issing": false, "funding_rate_bps": "3.51960000", "funding_settlements": [], "funding_usdt": "0"'
    b', "gap_close": false, "gross_pnl_usdt": "-0.4225024428830673305104462332", "levels": {"entry": 0'
    b'.10746, "stop": 0.10520442998852975, "tp1": 0.10971557001147025, "tp3": 0.10971557001147025, "wi'
    b'dth": 0.0022555700114702537}, "leverage": 2, "net_pnl_bps": "-221.8872375766192691160918635", "n'
    b'et_pnl_usdt": "-0.4437951244704016873894231380", "notional_usdt": "20.00093062212088781350332697'
    b'", "pair": "SKYAI-USDT", "quantity": "186.1244241775627006653948164", "r_multiple": "-0.22700", '
    b'"side": "BUY", "slippage_usdt": "0.001503002186655002730728800960", "stop_distance_pct": 2.09898'
    b'56797601467, "strategy": "amd-po3", "ts_utc": "2026-12-27T01:42:14.983616+00:00", "venue": "bina'
    b'nce_perpetual_public", "version": "v1", "virtual_balance_after_usdt": "99.5562048755295983126105'
    b'7686"}\n{"close_reason": "target", "coin": "BTW", "counts_toward_result": true, "entry_price": "0'
    b'.6860000", "entry_ts_utc": "2026-12-27T06:00:12.621183+00:00", "exit_price": "0.69629", "exit_ts'
    b'_utc": "2026-12-27T06:18:01.916756+00:00", "fees_usdt": "0.02015146876594503972592754574", "fund'
    b'ing_missing": false, "funding_rate_bps": "-7.55830000", "funding_settlements": [], "funding_usdt'
    b'": "0", "gap_close": false, "gross_pnl_usdt": "0.3000218674830527006341570085", "levels": {"entr'
    b'y": 0.686, "stop": 0.67571, "tp1": 0.69629, "tp3": 0.69629, "width": 0.010290000000000021}, "lev'
    b'erage": 2, "net_pnl_bps": "138.9411661017566878052336176", "net_pnl_usdt": "0.277902587494147059'
    b'7984991958", "notional_usdt": "20.00145783220351337561046723", "pair": "BTW-USDT", "quantity": "'
    b'29.15664407026751220934470442", "r_multiple": "1.00", "side": "BUY", "slippage_usdt": "0.0019678'
    b'11222960601109730266984", "stop_distance_pct": 1.500000000000003, "strategy": "amd-po3", "ts_utc'
    b'": "2026-12-27T06:18:01.916756+00:00", "venue": "binance_perpetual_public", "version": "v1", "vi'
    b'rtual_balance_after_usdt": "99.83410746302374537240907606"}\n{"close_reason": "target", "coin": "'
    b'INIT", "counts_toward_result": true, "entry_price": "0.1760100", "entry_ts_utc": "2026-12-27T04:'
    b'30:10.901310+00:00", "exit_price": "0.1769500", "exit_ts_utc": "2026-12-27T08:00:16.946549+00:00'
    b'", "fees_usdt": "0.02005397573932558734126871395", "funding_missing": false, "funding_rate_bps":'
    b' "0.50000000", "funding_settlements": [{"funding_time_ms": 1798358400000, "pnl_usdt": "-0.001007'
    b'812278060282378341524388", "rate": "0.00005000", "slot": 1798358400.0}], "funding_usdt": "-0.001'
    b'007812278060282378341524388", "gap_close": false, "gross_pnl_usdt": "0.1068151472969517911422970'
    b'938", "levels": {"entry": 0.17601, "stop": 0.17298269280575407, "tp1": 0.17903730719424593, "tp3'
    b'": 0.17903730719424593, "width": 0.0030273071942459318}, "leverage": 2, "net_pnl_bps": "42.02312'
    b'237611282162039820073", "net_pnl_usdt": "0.08404863236180355936940754309", "notional_usdt": "20.'
    b'00056816567711144569756541", "pair": "INIT-USDT", "quantity": "113.6331354222891395130820147", "'
    b'r_multiple": "0.09400", "side": "BUY", "slippage_usdt": "0.001704726917762362053279312369", "sto'
    b'p_distance_pct": 1.719963180640834, "strategy": "amd-po3", "ts_utc": "2026-12-27T08:00:16.946549'
    b'+00:00", "venue": "binance_perpetual_public", "version": "v1", "virtual_balance_after_usdt": "99'
    b'.91815609538554893177848360"}\n'
)
SCANNER_V3_CONFIG = (
    b"# Paper run of the Dry Runs Scanner v3. Trading values are each strategy's own v1 config.\nstrate"
    b'gy: scanner\ndry_run:\n  enabled: true\n  connector_id: public_binance_futures\n  version: v3\n  virt'
    b'ual_balance_start_usdt: 100  # per strategy\n  loss_bound_action: record  # as the five v1 runs\n'
)
SESSION_BREAKOUT_V3_STATE = (
    b'{"balance_start_usdt": "100", "coin": "BNB", "controller": {"ambiguous_losses": [], "bucket_high'
    b'": {"__dec__": "470.365"}, "bucket_low": {"__dec__": "470.035"}, "bucket_start": 1798362000.0, "'
    b'completed_processed_until": null, "config_sha256": "82f00bc093a35b6cd1b5d1ba009a04e739567cbd0db7'
    b'56d187f0ce9350fbebed", "controller_sha256": "639d4789e9b26b86a777c3e522288dcf715ceec95c2b41c202a'
    b'de5ff21898f41", "day": "2026-12-27", "day_outcome": "entered", "day_start": 1798329600.0, "guard'
    b'_consumed": true, "position": {"break_level": {"__dec__": "470.310"}, "close_reason": null, "clo'
    b'se_ts": 1798401600.0, "entry_candle_ts": 1798354800.0, "entry_price": {"__dec__": "470.310"}, "e'
    b'ntry_timestamp": 1798354858.0096169, "executor_id": "FnEVmp1RLybvYLEyemwiFbBUiR5FyAXfevT1REboNa7'
    b'm", "exit_distance": "0.015", "filter_stop": {"__dec__": "465.60195"}, "seen": true, "side": {"_'
    b'_trade__": "BUY"}, "stop_level": {"__dec__": "463.25535"}, "stop_sent": false, "target_level": {'
    b'"__dec__": "477.36465"}, "version_b_skip": false}, "range_candles": 28, "range_high": {"__dec__"'
    b': "470.18"}, "range_low": {"__dec__": "465.34"}, "range_warned_day": null, "started_at": 1798354'
    b'858.0096169, "state_schema": 1, "stops": [], "version_b_skips": []}, "deadline": 1798919751.0, "'
    b'executors_info": {"custom_info": {"close_price": null, "current_position_average_price": "470.31'
    b'0", "open_order_last_update": "1798354858.0096169", "side": "BUY"}, "filled_amount_quote": "20",'
    b' "id": "FnEVmp1RLybvYLEyemwiFbBUiR5FyAXfevT1REboNa7m", "is_active": true, "is_done": false, "is_'
    b'trading": true, "side": "BUY", "timestamp": 1798354858.0096169}, "last_processed_ts": 1798362144'
    b'.594827, "loss_recorded": false, "open_position": {"entry_ask": "470.310", "entry_bid": "470.300'
    b'", "entry_price": "470.310", "entry_ts": 1798354858.0096169, "executor_id": "FnEVmp1RLybvYLEyemw'
    b'iFbBUiR5FyAXfevT1REboNa7m", "funding": [], "open_funding_usdt": "0", "qty": "0.04252514299079330'
    b'654249324913", "side": "BUY"}, "seen": [[1798314858.0, "SKYAI"], [1798314858.0, "CATI"], [179831'
    b'4858.0, "HOME"], [1798314858.0, "INIT"], [1798314858.0, "BTW"], [1798354840.0, "BNB"], [17983550'
    b'34.0, "ETH"], [1798355092.0, "SOL"]], "state_schema": 1, "traded_day": "2026-12-27", "virtual_ba'
    b'lance_usdt": "100.0014017392026290180506583"}'
)
SESSION_BREAKOUT_V3_TRADES = (
    b'{"close_reason": "forced_close_2000", "coin": "SKYAI", "entry_price": "0.1145100", "entry_ts_utc'
    b'": "2026-12-26T19:55:58.797304+00:00", "exit_price": "0.1146600", "exit_ts_utc": "2026-12-26T20:'
    b'00:02.525373+00:00", "fees_usdt": "0.02001309929263819753733298402", "funding_missing": false, "'
    b'funding_rate_bps": "1.5635", "funding_rate_missing": false, "funding_settlements": [{"funding_ti'
    b'me_ms": 1798315200000, "pnl_usdt": "-0.003128092306348790498646406428", "rate": "0.00015635", "s'
    b'lot": 1798315200.0}], "funding_usdt": "-0.003128092306348790498646406428", "gap_close": false, "'
    b'gap_close_bar_ts": null, "gross_pnl_usdt": "0.02619858527639507466596803773", "holiday_flag": fa'
    b'lse, "leverage": 2, "net_pnl_bps": "0.7008696013145090253291342915", "net_pnl_usdt": "0.00140173'
    b'9202629018050658268583", "notional_usdt": "20.00000000000000000000000000", "pair": "SKYAI-USDT",'
    b' "quantity": "174.6572351759671644397869182", "range_regime": {"break_direction": "long", "range'
    b'_candles": 28, "range_high": "0.09365", "range_low": "0.08346", "range_width_bps": "1220.9442"},'
    b' "side": "BUY", "slippage_usdt": "0.001655654474779068579330378699", "strategy": "session-breako'
    b'ut", "time_of_day_utc": {"entry_hour_utc": 19}, "trend_regime": {"ema20_slope_atr": "0.1017", "t'
    b'rend_label": "flat"}, "ts_utc": "2026-12-26T20:00:02.525373+00:00", "venue": "binance_perpetual_'
    b'public", "version": "v3", "virtual_balance_after_usdt": "100.0014017392026290180506583", "volati'
    b'lity": {"atr14_bps": "266.65", "realized_vol_20_bps": "155.08"}, "weekend_flag": true}\n'
)
SQUEEZE_BREAKOUT_V3_STATE = (
    b'{"coin": "BNB", "controller": {"_last_bar_ts": 1798358400.0, "_started_at": 1798358400.0, "execu'
    b'tor_failed": false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "-0.321421'
    b'5481498233603149575856", "trade": {"breakeven": true, "closing": null, "created_at": 1798358435.'
    b'9193366, "entry": 470.45, "entry_ts": 1798358400.0, "executor_id": "3shXWa1BPSYwCju2UVFG4FfAyEYf'
    b'Ei2kcsgKbZiSykWa", "seen": true, "side": 1, "stop": 463.39325, "stop_sent": false, "tp1": 477.50'
    b'675, "tp2": 477.50675, "tp3": 477.50675, "width": 7.056749999999965}}, "deadline": 1798919717.0,'
    b' "executor": {"close_type": null, "filled_amount_quote": "20.00021256469938037390130621", "id": '
    b'"3shXWa1BPSYwCju2UVFG4FfAyEYfEi2kcsgKbZiSykWa", "is_active": true, "is_done": false, "net_pnl_qu'
    b'ote": "0", "side": "BUY", "timestamp": 1798358435.9193366}, "first_started_at": 1798314925.38411'
    b'8, "handled": {"BNB|1798358400": 1798358400.0}, "history_start": 1794758400.0, "last_tick_ts": 1'
    b'798362144.0377102, "open_position": {"entry_ask": "470.450", "entry_bid": "470.440", "entry_pric'
    b'e": "470.450", "entry_ts": 1798358435.9193366, "executor_id": "3shXWa1BPSYwCju2UVFG4FfAyEYfEi2kc'
    b'sgKbZiSykWa", "exit_distance": "0.015", "funding": [], "funding_rate_bps": "0.07160000", "levels'
    b'": {"entry": 470.45, "stop": 463.39325, "tp1": 477.50675, "tp3": 477.50675, "width": 7.056749999'
    b'999965}, "open_funding_usdt": "0", "qty": "0.04251293987607478026124201554", "side": "BUY", "sto'
    b'p_loss": "0.020"}, "state_schema": 1, "virtual_balance_usdt": "99.67857845185017663968504241"}'
)
SQUEEZE_BREAKOUT_V3_TRADES = (
    b'{"close_reason": "stop", "coin": "SOL", "entry_price": "59.5000", "entry_ts_utc": "2026-12-27T03'
    b':00:42.662961+00:00", "exit_price": "60.3925", "exit_ts_utc": "2026-12-27T08:00:20.535723+00:00"'
    b', "fees_usdt": "0.02014830686496933030837744728", "funding_missing": false, "funding_rate_bps": '
    b'"0.50680000", "funding_settlements": [{"funding_time_ms": 1798358400000, "pnl_usdt": "0.00044637'
    b'30778926140660448701790", "rate": "0.00002205", "slot": 1798358400.0}], "funding_usdt": "0.00044'
    b'63730778926140660448701790", "gap_close": false, "gross_pnl_usdt": "-0.2999747920342828333753466'
    b'095", "levels": {"entry": 59.5, "stop": 60.3925, "tp1": 58.6075, "tp3": 58.6075, "width": 0.8924'
    b'999999999983}, "leverage": 2, "net_pnl_bps": "-160.7242791819767987860634549", "net_pnl_usdt": "'
    b'-0.3214215481498233603149575856", "notional_usdt": "19.99831946895218889168977397", "pair": "SOL'
    b'-USDT", "quantity": "0.3361062095622216620452062852", "side": "SELL", "slippage_usdt": "0.001744'
    b'822328463810697278398960", "stop_distance_pct": 1.4999999999999971, "strategy": "squeeze-breakou'
    b't", "ts_utc": "2026-12-27T08:00:20.535723+00:00", "venue": "binance_perpetual_public", "version"'
    b': "v3", "virtual_balance_after_usdt": "99.67857845185017663968504241"}\n'
)
KALMAN_SUPERTREND_V3_STATE = (
    b'{"coin": "BNB", "controller": {"_last_bar_ts": 1798358400.0, "_started_at": 1798354800.0, "execu'
    b'tor_failed": false, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0.3615789'
    b'624591397252250660177", "trade": {"breakeven": true, "closing": null, "created_at": 1798354832.9'
    b'239573, "entry": 470.19, "entry_ts": 1798354800.0, "executor_id": "84kcSVD9ys174KLMtZBzQqBnXxYyM'
    b'fqxx9b6KWALfmMj", "seen": true, "side": 1, "stop": 463.13715, "stop_sent": false, "tp1": 477.242'
    b'85, "tp2": 477.24285, "tp3": 477.24285, "width": 7.052849999999978}}, "deadline": 1798919688.0, '
    b'"executor": {"close_type": null, "filled_amount_quote": "20.00000000000000000000000000", "id": "'
    b'84kcSVD9ys174KLMtZBzQqBnXxYyMfqxx9b6KWALfmMj", "is_active": true, "is_done": false, "net_pnl_quo'
    b'te": "0", "side": "BUY", "timestamp": 1798354832.9239573}, "first_started_at": 1798314896.695376'
    b'9, "handled": {"BTC|1798362000": 1798362000.0, "CATI|1798358400": 1798358400.0, "ETH|1798358400"'
    b': 1798358400.0, "IDOL|1798362000": 1798362000.0, "SOL|1798362000": 1798362000.0}, "history_start'
    b'": 1794754800.0, "last_tick_ts": 1798362135.453044, "open_position": {"entry_ask": "470.190", "e'
    b'ntry_bid": "470.180", "entry_price": "470.190", "entry_ts": 1798354832.9239573, "executor_id": "'
    b'84kcSVD9ys174KLMtZBzQqBnXxYyMfqxx9b6KWALfmMj", "exit_distance": "0.015", "funding": [{"funding_t'
    b'ime_ms": 1798358400000, "pnl_usdt": "-0.0001433005040515536272570662923", "rate": "0.00000716", '
    b'"slot": 1798358400.0}], "funding_rate_bps": "0E-8", "levels": {"entry": 470.19, "stop": 463.1371'
    b'5, "tp1": 477.24285, "tp3": 477.24285, "width": 7.052849999999978}, "open_funding_usdt": "-0.000'
    b'1433005040515536272570662923", "qty": "0.04253599608668836002467087773", "side": "BUY", "stop_lo'
    b'ss": "0.020"}, "reversing": null, "state_schema": 1, "virtual_balance_usdt": "100.36157896245913'
    b'97252250660"}'
)
KALMAN_SUPERTREND_V3_TRADES = (
    b'{"close_reason": "tp3", "coin": "AT", "entry_price": "0.0545100", "entry_ts_utc": "2026-12-27T05'
    b':00:27.864093+00:00", "exit_price": "0.0555625324", "exit_ts_utc": "2026-12-27T05:14:16.632757+0'
    b'0:00", "fees_usdt": "0.02019308978169143276463034306", "funding_missing": false, "funding_rate_b'
    b'ps": "-1.11720000", "funding_settlements": [], "funding_usdt": "0", "gap_close": false, "gross_p'
    b'nl_usdt": "0.3861795633828655292606861127", "levels": {"entry": 0.05451, "stop": 0.0534574676, "'
    b'tp1": 0.0555625324, "tp3": 0.0555625324, "width": 0.0010525324000000003}, "leverage": 2, "net_pn'
    b'l_bps": "180.7894812295698626125330088", "net_pnl_usdt": "0.3615789624591397252250660177", "noti'
    b'onal_usdt": "20.00000000000000000000000000", "pair": "AT-USDT", "quantity": "366.905155017427994'
    b'8633278298", "side": "BUY", "slippage_usdt": "0.004407511142034371270989751904", "stop_distance_'
    b'pct": 1.930897816914328, "strategy": "kalman-supertrend", "ts_utc": "2026-12-27T05:14:16.632757+'
    b'00:00", "venue": "binance_perpetual_public", "version": "v3", "virtual_balance_after_usdt": "100'
    b'.3615789624591397252250660"}\n'
)
AMD_PO3_V6_STATE = (
    b'{"coin": "HYPE", "controller": {"_last_bar_ts": 1798361100.0, "_started_at": 1798338600.0, "exec'
    b'utor_failed": false, "loss_bound_crossed_at": 1798335740.6029143, "pending": null, "realized_quo'
    b'te": "-0.4578222854183199448523665801", "trade": {"breakeven": false, "closing": null, "created_'
    b'at": 1798338610.559496, "entry": 69.005, "entry_ts": 1798338600.0, "executor_id": "677N76qC4iXmr'
    b'Xi5SC9SS8ST6KvZ6EKqN9KBrrEKAY4S", "seen": true, "side": 1, "stop": 67.96992499999999, "stop_sent'
    b'": false, "tp1": 70.04007499999999, "tp2": 70.04007499999999, "tp3": 70.04007499999999, "width":'
    b' 1.0350750000000062}}, "deadline": 1798919782.0, "executor": {"close_type": null, "filled_amount'
    b'_quote": "20.00014491808505242411726771", "id": "677N76qC4iXmrXi5SC9SS8ST6KvZ6EKqN9KBrrEKAY4S", '
    b'"is_active": true, "is_done": false, "net_pnl_quote": "0", "side": "BUY", "timestamp": 179833861'
    b'0.559496}, "first_started_at": 1798314990.5952053, "handled": {}, "history_start": 1797438600.0,'
    b' "last_tick_ts": 1798362145.3546145, "open_position": {"entry_ask": "69.00500", "entry_bid": "69'
    b'.00400", "entry_price": "69.00500", "entry_ts": 1798338610.559496, "executor_id": "677N76qC4iXmr'
    b'Xi5SC9SS8ST6KvZ6EKqN9KBrrEKAY4S", "funding": [{"funding_time_ms": 1798358400000, "pnl_usdt": "-0'
    b'.001002789673137259164257403503", "rate": "0.00005000", "slot": 1798358400.0}], "funding_rate_bp'
    b's": "0.13260000", "levels": {"entry": 69.005, "stop": 67.96992499999999, "tp1": 70.0400749999999'
    b'9, "tp3": 70.04007499999999, "width": 1.0350750000000062}, "open_funding_usdt": "-0.001002789673'
    b'137259164257403503", "qty": "0.2898361701048482345354288488", "side": "BUY", "stop_loss": "0.020'
    b'"}, "state_schema": 1, "virtual_balance_usdt": "99.54217771458168005514763342"}'
)
AMD_PO3_V6_EVENTS = (
    b'{"bar_ts": 1798314990.5952053, "deadline": 1798919782.0, "kind": "start"}\n{"bar_ts": 1798335000.'
    b'0, "box_high": 0.1166, "box_low": 0.10712, "close": 0.10792, "coin": "SKYAI", "kind": "signal", '
    b'"side": 1}\n{"bar_ts": 1798335022.7129858, "coin": "SKYAI", "kind": "entry", "price": "0.1074900"'
    b', "qty": "186.0724752291017351258315114", "side": "BUY"}\n{"action": "opened", "bar_ts": 17983350'
    b'00.0, "coin": "SKYAI", "kind": "scanner_signal", "reason": "entered at the public quote", "side"'
    b': "long"}\n{"action": "record", "bar_ts": 1798335740.6029143, "coin": "SKYAI", "kind": "loss_boun'
    b'd_crossed", "realized_usdt": "-0.4578222854183199448523665801"}\n{"bar_ts": 1798338600.0, "box_hi'
    b'gh": 69.552, "box_low": 69.001, "close": 69.016, "coin": "HYPE", "kind": "signal", "side": 1}\n{"'
    b'bar_ts": 1798338610.559496, "coin": "HYPE", "kind": "entry", "price": "69.00500", "qty": "0.2898'
    b'361701048482345354288488", "side": "BUY"}\n{"action": "opened", "bar_ts": 1798338600.0, "coin": "'
    b'HYPE", "kind": "scanner_signal", "reason": "entered at the public quote", "side": "long"}\n{"acti'
    b'on": "skipped", "bar_ts": 1798344900.0, "coin": "XRP", "kind": "scanner_signal", "reason": "alre'
    b'ady holding a HYPE trade", "side": "short"}\n{"action": "skipped", "bar_ts": 1798345800.0, "coin"'
    b': "INIT", "kind": "scanner_signal", "reason": "already holding a HYPE trade", "side": "long"}\n{"'
    b'action": "skipped", "bar_ts": 1798351200.0, "coin": "BTW", "kind": "scanner_signal", "reason": "'
    b'already holding a HYPE trade", "side": "long"}\n{"bar_ts": 1798358400.0, "coin": "HYPE", "kind": '
    b'"funding_settlement", "pnl_usdt": "-0.001002789673137259164257403503", "slot": 1798358400.0}\n'
)
AMD_PO3_V6_TRADES = (
    b'{"close_reason": "stop", "coin": "SKYAI", "counts_toward_result": true, "entry_price": "0.107490'
    b'0", "entry_ts_utc": "2026-12-27T01:30:22.712986+00:00", "exit_price": "0.1051400", "exit_ts_utc"'
    b': "2026-12-27T01:42:20.602914+00:00", "fees_usdt": "0.01978229520398195096990277714", "funding_m'
    b'issing": false, "funding_rate_bps": "3.51960000", "funding_settlements": [], "funding_usdt": "0"'
    b', "gap_close": false, "gross_pnl_usdt": "-0.4372703167883890775457040518", "levels": {"entry": 0'
    b'.10749, "stop": 0.10523380029282582, "tp1": 0.10974619970717418, "tp3": 0.10974619970717418, "wi'
    b'dth": 0.0022561997071741807}, "leverage": 2, "net_pnl_bps": "-228.9004946887529968948582280", "n'
    b'et_pnl_usdt": "-0.4578222854183199448523665801", "notional_usdt": "20.00093036237614550867562916'
    b'", "pair": "SKYAI-USDT", "quantity": "186.0724752291017351258315114", "r_multiple": "-0.23500", '
    b'"side": "BUY", "slippage_usdt": "0.0007696734259489163367597511674", "stop_distance_pct": 2.0989'
    b'85679760146, "strategy": "amd-po3", "ts_utc": "2026-12-27T01:42:20.602914+00:00", "venue": "bina'
    b'nce_perpetual_public", "version": "v6", "virtual_balance_after_usdt": "99.5421777145816800551476'
    b'3342"}\n'
)
ADAPTIVE_VOLATILITY_TREND_V2_STATE = (
    b'{"coin": null, "controller": {"_last_bar_ts": null, "_started_at": null, "executor_failed": fals'
    b'e, "loss_bound_crossed_at": null, "pending": null, "realized_quote": "0", "trade": null}, "deadl'
    b'ine": 1798919810.0, "executor": null, "first_started_at": 1798315018.3447058, "handled": {}, "hi'
    b'story_start": null, "last_tick_ts": 1798362134.1009429, "open_position": null, "reversing": null'
    b', "state_schema": 1, "virtual_balance_usdt": "100"}'
)
ADAPTIVE_VOLATILITY_TREND_V2_EVENTS = (
    b'{"bar_ts": 1798315018.3447058, "deadline": 1798919810.0, "kind": "start"}\n'
)

# Each follower's container as the practice box's Docker answered at the same moment:
# `docker inspect --format '{{json .State}}'` and `docker top -eo pid,cmd`.
SCANNER_V3_FOLLOWER_CONTAINERS = {
    'hb-session-breakout-v3': (
        '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,"Pid":2459586,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:55:51.378034007Z","FinishedAt":"0001-01-01T00:00:00Z"}',
        (
            'PID                 CMD\n'
            '2459586             sleep infinity\n'
            '2459670             /opt/conda/envs/hummingbot/bin/python /home/hummingbot/data/dry_run/session-breakout/v3/code/run_follower.py'
            ' --strategy session-breakout --version v3 --deadline 1798919751\n'
        ),
    ),
    'hb-squeeze-breakout-v3': (
        '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,"Pid":2458811,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:55:17.82781786Z","FinishedAt":"0001-01-01T00:00:00Z"}',
        (
            'PID                 CMD\n'
            '2458811             sleep infinity\n'
            '2458907             /opt/conda/envs/hummingbot/bin/python /home/hummingbot/data/dry_run/squeeze-breakout/v3/code/run_dry.py'
            ' --strategy squeeze-breakout --version v3 --deadline 1798919717\n'
        ),
    ),
    'hb-kalman-supertrend-v3': (
        '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,"Pid":2458218,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:54:49.246138696Z","FinishedAt":"0001-01-01T00:00:00Z"}',
        (
            'PID                 CMD\n'
            '2458218             sleep infinity\n'
            '2458296             /opt/conda/envs/hummingbot/bin/python /home/hummingbot/data/dry_run/kalman-supertrend/v3/code/run_follower.py'
            ' --strategy kalman-supertrend --version v3 --deadline 1798919688\n'
        ),
    ),
    'hb-amd-po3-v6': (
        '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,"Pid":2460208,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:56:22.595483942Z","FinishedAt":"0001-01-01T00:00:00Z"}',
        (
            'PID                 CMD\n'
            '2460208             sleep infinity\n'
            '2460300             /opt/conda/envs/hummingbot/bin/python /home/hummingbot/data/dry_run/amd-po3/v6/code/run_follower.py'
            ' --strategy amd-po3 --version v6 --deadline 1798919782\n'
        ),
    ),
    'hb-adaptive-volatility-trend-v2': (
        '{"Status":"running","Running":true,"Paused":false,"Restarting":false,"OOMKilled":false,"Dead":false,"Pid":2460823,"ExitCode":0,"Error":"","StartedAt":"2026-12-26T19:56:51.094566622Z","FinishedAt":"0001-01-01T00:00:00Z"}',
        (
            'PID                 CMD\n'
            '2460823             sleep infinity\n'
            '2460921             /opt/conda/envs/hummingbot/bin/python /home/hummingbot/data/dry_run/adaptive-volatility-trend/v2/code/run_follower.py'
            ' --strategy adaptive-volatility-trend --version v2 --deadline 1798919810\n'
        ),
    ),
}


class ScannerV3FollowersTest(unittest.TestCase):
    """HUD-128 captain's ask (Dec 27): scanner v3 and its five followers (Session Breakout v3,
    Squeeze Breakout v3, Kalman SuperTrend v3, AMD Po3 v6 and Adaptive Volatility Trend v2) run in
    paper mode, and the Scanner tab and the five strategy tabs read them and show only the latest
    version. Scanner v2, the v2 follower runs and AMD Po3's and Adaptive Volatility Trend's
    SOL-only v1 runs are no longer shown, and no record is deleted. HUD-154 (Dec 29) restores a
    Paper run figures card for each follower run on its tab, above the separate Scanner paper
    book card, matching its Dashboard row; AMD Po3's v6 and Adaptive Volatility Trend's v2 cards
    return."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def box(self):
        """The practice box as it stood: every older version's folder still holds its records and
        the old runs' containers still answer. Kalman SuperTrend also has a v4 folder holding
        only its code, as an install leaves one before its runner starts."""
        files = {
            "scanner/v2": scanner_live_files("v2"),
            "scanner/v3": {
                "status.json": SCANNER_V3_STATUS,
                "state.json": SCANNER_V3_STATE,
                "trades.jsonl": SCANNER_V3_AMD_TRADES,
                "code/config_scanner_v3.yml": SCANNER_V3_CONFIG,
            },
            "session-breakout/v2": FOLLOWER_FILES,
            "session-breakout/v3": {"state.json": SESSION_BREAKOUT_V3_STATE, "trades.jsonl": SESSION_BREAKOUT_V3_TRADES},
            "squeeze-breakout/v2": FOLLOWER_FILES,
            "squeeze-breakout/v3": {"state.json": SQUEEZE_BREAKOUT_V3_STATE, "trades.jsonl": SQUEEZE_BREAKOUT_V3_TRADES},
            "kalman-supertrend/v2": {"state.json": KALMAN_V2_STATE, "events.jsonl": KALMAN_V2_EVENTS},
            "kalman-supertrend/v3": {
                "state.json": KALMAN_SUPERTREND_V3_STATE, "trades.jsonl": KALMAN_SUPERTREND_V3_TRADES,
            },
            "kalman-supertrend/v4": {},
            "amd-po3": {"state.json": DRY_RUN_STATE, "events.jsonl": DRY_RUN_EVENTS},
            "amd-po3/v6": {"state.json": AMD_PO3_V6_STATE, "events.jsonl": AMD_PO3_V6_EVENTS,
                           "trades.jsonl": AMD_PO3_V6_TRADES},
            "adaptive-volatility-trend": SQUEEZE_CLOSED_FILES,
            "adaptive-volatility-trend/v2": {
                "state.json": ADAPTIVE_VOLATILITY_TREND_V2_STATE, "events.jsonl": ADAPTIVE_VOLATILITY_TREND_V2_EVENTS,
            },
        }
        containers = dict(SCANNER_V3_FOLLOWER_CONTAINERS)
        containers.update({
            "hb-amd-po3": (SESSION_INSPECT, SESSION_TOP),
            "hb-adaptive-volatility-trend": (SQUEEZE_INSPECT, SQUEEZE_TOP),
            "hb-squeeze-breakout-v2": (SQUEEZE_INSPECT, FOLLOWER_TOP),
        })
        return FakePracticeBox(files=files, containers=containers)

    def snapshot(self, box):
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=SCANNER_V3_READ_AT):
            return server.build_dry_runs()

    def own_cards(self, page):
        return re.findall(r'<article class="card btc-card dry-card".*?</article>', page, re.S)

    def rows(self, markup, table):
        parser = parse_btc(markup)
        found = []
        for line in btc_find(parser, "tr", anc_cls=table):
            if "ot-chart-row" in line["classes"]:
                continue
            cells = [clean(e["text"]) for e in parser.elements
                     if e["tag"] == "td" and any(a is line for a in e["ancestors"])]
            if cells:
                found.append(cells)
        return found

    def test_every_page_shows_only_scanner_v3_and_the_newest_follower_runs(self):
        snapshot = self.snapshot(self.box())

        scanner = server.scanner_page(snapshot).decode()
        self.assertEqual(re.findall(r'<span class="chip">Scanner (v\d+)</span>', scanner), ["v3"])
        # v3's 5:02 PM Manila check; its 20 coins hold 8 long and 2 short open cells.
        self.assertIn(
            "State Running Last check Dec 27, 5:02 PM Coins watched 20 Open trades 10 Long vs short 8 long \u00b7 2 short",
            section_text(scanner, "Status"),
        )
        self.assertNotIn("scanner-v2", scanner)
        self.assertNotIn("/scanner/v2/", scanner)

        pages = {slug: server.dry_run_page(slug, snapshot).decode() for slug, _name in DRY_RUN_TABS}
        for slug, page in pages.items():
            with self.subTest(tab=slug):
                own = self.own_cards(page)
                self.assertEqual(len(own), 1)
                self.assertIn('data-version="', own[0])
                self.assertIn(f"Paper run \u00b7 {dict(DRY_RUN_TABS)[slug]}", visible_text(own[0]))
                self.assertIn('aria-label="Paper run figures"', own[0])
                self.assertIn('aria-label="Paper run open trades"', own[0])
                self.assertIn('aria-label="Paper run closed trades"', own[0])
                self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', page), [])
                self.assertNotIn("scanner-v3", page)
                self.assertNotIn("Scanner paper book", visible_text(page))
                self.assertNotIn("Scanner figures", visible_text(page))
                self.assertNotIn("Trade analytics", visible_text(page))
                self.assertNotIn("/scanner/v2/", page)
                self.assertNotIn("switched off in scanner v2", visible_text(page))
                self.assertNotIn("SOL-USDT", visible_text(page))
                self.assertNotIn(f"config_{slug}_v1.yml", page)

        # AMD Po3's restored v6 Paper run card shows its own close (\u2212$0.46, $99.54, 1 of 30);
        # scanner v3's separate AMD book ($99.92, \u2212$0.08, 3 of 30) is not on this tab at all.
        amd = pages["amd-po3"]
        amd_own = self.own_cards(amd)[0]
        self.assertEqual(re.findall(r'<span class="chip">(Run|Scanner) (v\d+)</span>', amd), [
            ("Run", "v6"),
        ])
        self.assertIn("/home/team/hummingbot/amd-po3/data/dry_run/amd-po3/v6", amd_own)
        self.assertIn("Container hb-amd-po3-v6", visible_text(amd))
        self.assertIn("HYPE-USDT", visible_text(amd_own))
        self.assertIn(
            "Paper run figures \u00b7 AMD Po3 Paper P&L \u2212$0.46 \u22120.46% of start Start capital $100.00 "
            "Paper money the run started with Paper balance $99.54 Start capital plus closed paper trades "
            "Closed trades 1 of 30 Closed paper trades so far Open position Long Unrealised not read",
            section_text(amd_own, "Paper run figures"),
        )
        self.assertNotIn("$99.92", amd)
        self.assertNotIn("\u2212$0.08", amd)
        self.assertNotIn("3 of 30", amd)

        # Adaptive Volatility Trend's restored v2 Paper run card has nothing closed and no open
        # position; scanner v3's book is gone from its tab.
        avt = pages["adaptive-volatility-trend"]
        avt_own = self.own_cards(avt)[0]
        avt_text = visible_text(avt_own)
        self.assertEqual(re.findall(r'<span class="chip">(Run|Scanner) (v\d+)</span>', avt), [
            ("Run", "v2"),
        ])
        self.assertIn("/home/team/hummingbot/adaptive-volatility-trend/data/dry_run/adaptive-volatility-trend/v2", avt)
        self.assertIn("Container hb-adaptive-volatility-trend-v2", visible_text(avt))
        self.assertIn("No coin yet", avt_text)
        self.assertIn(
            "Paper run figures \u00b7 Adaptive Volatility Trend Paper P&L No closed trade yet No closed trade yet "
            "Start capital $100.00 Paper money the run started with Paper balance $100.00 Start capital plus "
            "closed paper trades Closed trades 0 of 30 Closed paper trades so far Open position None "
            "No open position",
            section_text(avt_own, "Paper run figures"),
        )
        self.assertEqual(section_text(avt_own, "Paper run open trades"), "Open trades No open trades")
        self.assertEqual(section_text(avt_own, "Paper run closed trades"), "Closed trades No closed trades yet")

        # The Dashboard's Dry runs card names each newest run and its coin; Kalman SuperTrend's
        # code-only v4 folder does not hide its running v3.
        rows = dry_rows(server.dry_runs_row(snapshot, now_ms=int(SCANNER_V3_READ_AT * 1000)))
        expected = {
            "session-breakout": "Paper run \u00b7 Run v3 \u00b7 BNB-USDT",
            "squeeze-breakout": "Paper run \u00b7 Run v3 \u00b7 BNB-USDT",
            "amd-po3": "Paper run \u00b7 Run v6 \u00b7 HYPE-USDT",
            "adaptive-volatility-trend": "Paper run \u00b7 Run v2 \u00b7 No coin yet",
            "kalman-supertrend": "Paper run \u00b7 Run v3 \u00b7 BNB-USDT",
        }
        for slug, line in expected.items():
            with self.subTest(row=slug):
                self.assertEqual(clean(rows[f"/dry-runs/{slug}"]["pill"]), "Running")
                self.assertEqual(clean(rows[f"/dry-runs/{slug}"]["meta"][0]), line)
        # AMD Po3 v6's own close: \u2212$0.46 from a $100.00 start leaves the $99.54 its state holds.
        self.assertEqual(
            [clean(cell["text"]) for cell in rows["/dry-runs/amd-po3"]["cells"][1:5]],
            ["\u2212$0.46", "$100.00", "$99.54", "1 of 30"],
        )

    def paper_figures(self, card):
        markup = card[card.index('aria-label="Paper run figures"'):]
        markup = markup[:markup.index("</section>")]
        pairs = {}
        for dt, dd, sub in re.findall(
            r'<div><dt>(.*?)</dt><dd>(.*?)</dd><p class="sc-sub">(.*?)</p></div>', markup
        ):
            pairs[clean(html.unescape(dt))] = (
                clean(visible_text(html.unescape(dd))), clean(visible_text(html.unescape(sub)))
            )
        return pairs

    def test_home_row_figures_match_each_tabs_paper_run_card_and_scanner_book_stays_separate(self):
        # HUD-158: each home row's Paper P&L, Start capital, Paper balance, Closed trades and
        # Open position equal the Paper run figures card on its own tab, and scanner values do
        # not appear on the strategy tab at all.
        snapshot = self.snapshot(self.box())
        rows = dry_rows(server.dry_runs_row(snapshot, now_ms=int(SCANNER_V3_READ_AT * 1000)))
        for slug, name in DRY_RUN_TABS:
            with self.subTest(strategy=slug):
                page = server.dry_run_page(slug, snapshot).decode()
                own = self.own_cards(page)
                self.assertEqual(len(own), 1)
                figures = self.paper_figures(own[0])
                self.assertEqual(
                    list(figures),
                    ["Paper P&L", "Start capital", "Paper balance", "Closed trades", "Open position"],
                )
                row = rows[f"/dry-runs/{slug}"]
                cells = [clean(cell["text"]) for cell in row["cells"]]
                metas = [clean(meta) for meta in row["meta"]]
                for label, cell in zip(
                    ["Paper P&L", "Start capital", "Paper balance", "Closed trades"], cells[1:5]
                ):
                    self.assertEqual(cell, figures[label][0], f"{slug}: {label}")
                side, side_sub = figures["Open position"]
                if side == "None":
                    self.assertEqual(cells[5], "")
                    self.assertIn("None", metas, slug)
                else:
                    self.assertEqual(cells[5], side, slug)
                    self.assertIn(side_sub, metas, slug)
                self.assertNotIn("Scanner paper book", visible_text(page))
                self.assertNotIn("Scanner figures", visible_text(page))
                self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', page), [])
                # AMD Po3's scanner book figures ($99.92 / \u2212$0.08 / 3 closed) are not on its
                # tab; its Paper run card and row show $99.54 / \u2212$0.46 / 1 of 30.
                if slug == "amd-po3":
                    self.assertEqual(figures["Paper balance"][0], "$99.54")
                    self.assertEqual(figures["Paper P&L"][0], "\u2212$0.46")
                    self.assertEqual(figures["Closed trades"][0], "1 of 30")
                    for leaked in ("$99.92", "\u2212$0.08", "3 of 30"):
                        self.assertNotIn(leaked, page)
                        self.assertNotIn(leaked, " ".join(cells))
                # The row reads the Paper run card, never a scanner book value.
                self.assertIn(figures["Paper balance"][0], cells[3])

    def test_paper_run_tables_show_dashes_even_when_scanner_metrics_exist(self):
        # Scanner v3's metrics feed records a direction and alignment for AMD Po3's SKYAI close;
        # the Paper run's own records do not, so its strategy tab must keep showing dashes and
        # never borrow the scanner's metrics.
        metrics = json.dumps({
            "run": "scanner-v3", "strategy": "amd-po3", "pair": "SKYAI-USDT", "side": "BUY", "status": "closed",
            "entry_ts_utc": "2026-12-27T01:30:13.762000+00:00",
            "exit_ts_utc": "2026-12-27T01:42:14.983000+00:00",
            "holding_minutes": 12, "market_direction_at_entry": "up", "trend_alignment": "with_trend",
            "trend_rule": "breakout above box", "updated_at": "2026-12-27T01:50:00+00:00",
        }).encode() + b"\n"
        box = self.box()
        box.files["scanner/v3"] = {**box.files["scanner/v3"], "metrics.jsonl": metrics}
        snapshot = self.snapshot(box)
        version = snapshot["scanner"]["versions"][0]
        matched = server.scanner_closed_rows(version, "amd-po3")
        skyai = next(row for row in matched if row["coin"] == "SKYAI")
        self.assertEqual((skyai["direction"], skyai["alignment"]), ("Up", "With trend"))
        scanner = server.scanner_page(snapshot).decode()
        self.assertIn("metrics.jsonl", scanner)
        self.assertIn("snapshot read Dec 27, 5:02 PM", scanner)
        page = server.dry_run_page("amd-po3", snapshot).decode()
        self.assertNotIn("breakout above box", page)
        self.assertNotIn("With trend", visible_text(page))
        self.assertIn(
            "No rows for this run in metrics.jsonl yet, so market direction, trend alignment and "
            "holding show a dash.",
            visible_text(page),
        )
        open_row = next(row for row in self.rows(page, "sc-open") if row[0] == "HYPE")
        self.assertEqual(open_row[2:4], ["\u2014", "\u2014"])
        closed_row = next(row for row in self.rows(page, "sc-closed") if row[2] == "SKYAI")
        self.assertEqual(closed_row[4:6], ["\u2014", "\u2014"])
        self.assertEqual(open_row[-1], "\u2014")
        self.assertEqual(closed_row[1], "\u2014")

    def feed_file(self, rows):
        return b"".join(json.dumps(row).encode() + b"\n" for row in rows)

    def test_strategy_tabs_fill_their_own_run_rows_and_never_borrow_across_runs(self):
        def iso(moment):
            return datetime.fromtimestamp(moment, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000000+00:00")

        amd_closed = {
            "run": "amd-po3-v6", "strategy": "amd-po3", "pair": "SKYAI-USDT", "side": "BUY",
            "status": "closed", "entry_ts_utc": "2026-12-27T01:30:22.000000+00:00",
            "exit_ts_utc": "2026-12-27T01:42:20.500000+00:00", "holding_minutes": 12.4,
            "market_direction_at_entry": "down", "trend_alignment": "against_trend",
            "trend_rule": 'breakout <box> & "hold"', "trend_price": 0.10746, "trend_sma50": 0.10519,
            "trend_sma_distance_pct": 2.158, "trend_change_24h_pct": -1.234,
            "quote_source": "binance_perp_public", "last_sample_ts_utc": "2026-12-27T01:42:00Z",
            "already_open_at_start": True, "close_reason": "stop", "net_pnl_usdt": -0.4578,
            "mae_pct": -1.5, "mfe_pct": 0.6, "underwater_minutes": 3, "recovery_minutes": 0,
            "post_exit_move_15m_pct": 0.1, "post_exit_move_60m_pct": -0.2,
            "updated_at": "2026-12-27T01:45:00Z",
        }
        amd_open = {
            "run": "amd-po3-v6", "strategy": "amd-po3", "pair": "HYPE-USDT", "side": "long",
            "status": "open", "entry_ts_utc": iso(1798338610.559496), "holding_minutes": 45.6,
            "market_direction_at_entry": "up", "trend_alignment": "with_trend",
            "trend_rule": "ema up", "trend_price": 69.176,
            "trend_sma_distance_pct": 1.73, "trend_change_24h_pct": 3.21,
            "last_sample_ts_utc": "2026-12-27T09:00:00Z", "already_open_at_start": False,
            "updated_at": "2026-12-27T09:01:00Z",
        }
        scanner_closed = {
            "run": "scanner-v3", "strategy": "amd-po3", "pair": "SKYAI-USDT", "side": "BUY",
            "status": "closed", "entry_ts_utc": "2026-12-27T01:30:13.000000+00:00",
            "exit_ts_utc": "2026-12-27T01:42:14.500000+00:00", "holding_minutes": 10.2,
            "market_direction_at_entry": "up", "trend_alignment": "with_trend",
            "trend_rule": "scanner trend", "trend_price": 0.108, "trend_sma50": 0.106,
            "trend_sma_distance_pct": 1.0, "trend_change_24h_pct": 2.0,
            "quote_source": "scanner_source", "already_open_at_start": False,
            "updated_at": "2026-12-27T08:10:00Z",
        }
        scanner_open = {
            "run": "scanner-v3", "strategy": "amd-po3", "pair": "HYPE-USDT", "side": "long",
            "status": "open", "entry_ts_utc": iso(1798338605.8636162), "holding_minutes": 30.4,
            "market_direction_at_entry": "down", "trend_alignment": "against_trend",
            "trend_rule": "scanner open trend", "quote_source": "scanner_source",
            "updated_at": "2026-12-27T08:00:00Z",
        }
        rows = [
            amd_closed,
            amd_open,
            dict(amd_closed, run="scanner-v3", market_direction_at_entry="up",
                 trend_alignment="neutral", trend_rule="scanner rule", holding_minutes=55,
                 quote_source="scanner_source", trend_sma_distance_pct=9.5, trend_change_24h_pct=4.5),
            dict(amd_closed, run="squeeze-breakout-v3", market_direction_at_entry="sideways",
                 trend_alignment="neutral", trend_rule="other rule", holding_minutes=99,
                 quote_source="other_source"),
            {**{key: value for key, value in amd_closed.items() if key != "run"},
             "market_direction_at_entry": "sideways", "trend_alignment": "neutral",
             "trend_rule": "no run rule", "holding_minutes": 88},
            dict(amd_open, run="squeeze-breakout-v3", market_direction_at_entry="down",
                 trend_alignment="against_trend", trend_rule="other open", holding_minutes=99),
            scanner_closed,
            scanner_open,
        ]
        box = self.box()
        box.files["scanner/v3"] = {**box.files["scanner/v3"], "metrics.jsonl": self.feed_file(rows)}
        snapshot = self.snapshot(box)
        entry = snapshot["later"]["amd-po3"][0]
        self.assertEqual(entry["feed"]["file"], "ok")
        self.assertEqual(entry["feed"]["run"], "amd-po3-v6")
        self.assertEqual({row["run"] for row in entry["feed"]["rows"]}, {"amd-po3-v6"})
        self.assertEqual(len(entry["feed"]["rows"]), 2)
        self.assertEqual(entry["feed"]["read_ms"], int(SCANNER_V3_READ_AT * 1000))
        self.assertEqual(entry["feed"]["unread"], 0)

        amd = server.dry_run_page("amd-po3", snapshot).decode()
        open_row = next(row for row in self.rows(amd, "sc-open") if row[0] == "HYPE")
        self.assertEqual(open_row[:4], ["HYPE", "Long", "Up", "With trend"])
        self.assertEqual(open_row[-1], "46 min")
        closed_row = next(row for row in self.rows(amd, "sc-closed") if row[2] == "SKYAI")
        self.assertEqual(closed_row[1], "12 min")
        self.assertEqual(closed_row[4:6], ["Down", "Against trend"])
        self.assertIn(
            "Market direction, trend alignment and holding come from this run&#x27;s rows in "
            "<code>metrics.jsonl</code>; snapshot read Dec 27, 5:02 PM. Missing fields show a dash.",
            amd,
        )
        self.assertIn("Trend rule: breakout &lt;box&gt; &amp; &quot;hold&quot;", amd)
        self.assertIn("Trend price: 0.10746", amd)
        self.assertIn("SMA50: 0.10519", amd)
        self.assertIn("SMA50 distance: +2.16%", amd)
        self.assertIn("24h change: \u22121.23%", amd)
        self.assertIn("Quote source: binance_perp_public", amd)
        self.assertIn("Last sample: Dec 27, 9:42 AM", amd)
        self.assertIn("Already open at start: Yes", amd)
        self.assertIn("Trend rule: ema up", amd)
        self.assertIn("SMA50 distance: +1.73%", amd)
        self.assertIn("SMA50: \u2014", amd)
        self.assertIn("Quote source: \u2014", amd)
        self.assertIn("Already open at start: No", amd)
        for leaked in ("scanner rule", "other rule", "no run rule", "other open", "scanner_source", "other_source",
                       "55 min", "99 min", "88 min"):
            self.assertNotIn(leaked, amd)

        scanner = server.scanner_page(snapshot).decode()
        scanner_open = next(row for row in self.rows(scanner, "sc-open") if row[1] == "HYPE")
        self.assertEqual(scanner_open[2:5], ["Long", "Down", "Against trend"])
        self.assertEqual(scanner_open[-1], "30 min")
        version = snapshot["scanner"]["versions"][0]
        scanner_skyai = next(
            row for row in server.scanner_closed_rows(version, "amd-po3") if row["coin"] == "SKYAI"
        )
        self.assertEqual(scanner_skyai["holding_minutes"], Decimal("10.2"))
        self.assertEqual((scanner_skyai["direction"], scanner_skyai["alignment"]), ("Up", "With trend"))
        self.assertEqual(scanner_skyai["trend_rule"], "scanner trend")
        self.assertIn("Trend rule: scanner open trend", scanner)
        self.assertNotIn("Trend rule: ema up", scanner)
        self.assertNotIn("breakout &lt;box&gt;", scanner)
        self.assertNotIn("binance_perp_public", scanner)
        self.assertEqual(self.rows(scanner, "an-trend-entry"), [
            ["SMA50 distance %", "1", "+1.00%", "+1.00%"],
            ["24h change %", "1", "+2.00%", "+2.00%"],
        ])
        scanner_text = visible_text(scanner)
        self.assertIn("Feed updated Dec 27, 4:10 PM", scanner_text)
        self.assertIn("Quote source scanner_source", scanner_text)
        self.assertIn("Already open at start 0 of 1", scanner_text)

    def test_strategy_tab_notes_missing_unreadable_and_empty_run_feed(self):
        snapshot = self.snapshot(self.box())
        missing = server.dry_run_page("amd-po3", snapshot).decode()
        self.assertIn(
            "The metrics feed (<code>metrics.jsonl</code>) is not there yet, so those fields show a dash.",
            missing,
        )
        open_row = next(row for row in self.rows(missing, "sc-open") if row[0] == "HYPE")
        self.assertEqual(open_row[:4], ["HYPE", "Long", "\u2014", "\u2014"])
        self.assertEqual(open_row[-1], "\u2014")
        closed_row = next(row for row in self.rows(missing, "sc-closed") if row[2] == "SKYAI")
        self.assertEqual(closed_row[1], "\u2014")
        self.assertEqual(closed_row[4:6], ["\u2014", "\u2014"])

        base_feed = snapshot["later"]["amd-po3"][0]["feed"]
        failed = copy.deepcopy(snapshot)
        failed["later"]["amd-po3"][0]["feed"] = {
            "file": "failed", "rows": [], "unread": 0,
            "read_ms": base_feed["read_ms"], "run": "amd-po3-v6",
        }
        unreadable = server.dry_run_page("amd-po3", failed).decode()
        self.assertIn(
            "The metrics feed (<code>metrics.jsonl</code>) was not read, so those fields show a dash.",
            unreadable,
        )

        empty = copy.deepcopy(snapshot)
        empty["later"]["amd-po3"][0]["feed"] = {
            "file": "ok", "rows": [], "unread": 2,
            "read_ms": base_feed["read_ms"], "run": "amd-po3-v6",
        }
        no_rows = server.dry_run_page("amd-po3", empty).decode()
        self.assertIn(
            "No rows for this run in metrics.jsonl yet, so market direction, trend alignment and "
            "holding show a dash.",
            visible_text(no_rows),
        )

    def test_no_older_version_is_read_and_nothing_is_written(self):
        box = self.box()
        self.snapshot(box)
        newest = {
            "scanner": "v3", "session-breakout": "v3", "squeeze-breakout": "v3", "kalman-supertrend": "v3",
            "amd-po3": "v6", "adaptive-volatility-trend": "v2",
        }
        read = {}
        pilots = {}
        for path in box.pulled():
            if path.startswith("openrig-sandbox/home/hummingbot/data/dry_run/"):
                pilots.setdefault(path.split("/")[-3], []).append(path.split("/")[-1])
                continue
            match = re.fullmatch(r"openrig-sandbox/home/team/hummingbot/([a-z0-9-]+)/data/dry_run/\1/(v\d+)/.+", path)
            read.setdefault(match.group(1), set()).add(match.group(2))
        # No pilot has a version folder, so each is only listed, in both of its roots, and no file of it is pulled.
        self.assertEqual(pilots, {})
        listed_roots = [path for path in box.listed() if path.rsplit("/", 1)[1] in server.STRATEGY_LAB_BY_SLUG]
        self.assertEqual(len(listed_roots), 2 * len(server.STRATEGY_LAB_RUNS))
        # Kalman SuperTrend's v4 is only looked at for its state.json, which is not there yet.
        self.assertEqual(read.pop("kalman-supertrend"), {"v4", "v3"})
        self.assertEqual(
            [path for path in box.pulled() if "/kalman-supertrend/v4/" in path],
            ["openrig-sandbox/home/team/hummingbot/kalman-supertrend/data/dry_run/kalman-supertrend/v4/state.json"],
        )
        del newest["kalman-supertrend"]
        self.assertEqual(read, {name: {version} for name, version in newest.items()})
        inspected = [argv[argv.index("container") + 1] for argv in box.calls if "inspect" in argv]
        self.assertEqual(sorted(inspected), sorted(SCANNER_V3_FOLLOWER_CONTAINERS))
        # Every command only lists, pulls to standard output, inspects or lists processes.
        kinds = {next((word for word in ("query", "pull", "inspect", "top") if word in argv), " ".join(argv))
                 for argv in box.calls}
        self.assertEqual(kinds, {"query", "pull", "inspect", "top"})


class DryRunsOwnerReportTest(unittest.TestCase):
    """HUD-154 owner report (Dec 29): the five follower rows read from their own run records,
    with exact record totals of $498.64 balance and \u2212$1.36 Paper P&L while the rounded rows
    add to $498.62 and \u2212$1.38, so the totals line carries the rounding note. The figures are
    the report's own rows and raw totals; each state and trade file is in the runners' schema."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def folder(self, balance, closed, pair, side=None):
        state = {
            "state_schema": 1,
            "balance_start_usdt": "100",
            "virtual_balance_usdt": balance,
            "deadline": "2027-01-05T09:00:00Z",
            "last_processed_ts": "2026-12-29T09:40:00Z",
            "pair": pair,
        }
        if side:
            state["open_position"] = {"side": side, "entry_price": "1.5", "qty": "2", "pair": pair}
        trade = {
            "pair": pair, "entry_price": "1.4", "exit_price": "1.5", "quantity": "1",
            "net_pnl_usdt": "0", "fees_usdt": "0", "virtual_balance_after_usdt": balance,
            "entry_ts_utc": "2026-12-28T00:00:00Z", "exit_ts_utc": "2026-12-28T01:00:00Z",
        }
        return {
            "state.json": json.dumps(state).encode(),
            "trades.jsonl": b"".join((json.dumps(trade) + "\n").encode() for _ in range(closed)),
        }

    def snapshot(self, box):
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=urllib.error.URLError("no candles")), \
                mock.patch.object(server.time, "time", return_value=1798537200.0):
            return server.build_dry_runs()

    def test_totals_show_exact_record_sums_and_note_that_rounded_rows_differ(self):
        files = {
            "session-breakout/v3": self.folder("100.7034", 4, "IDOL-USDT"),
            "squeeze-breakout/v3": self.folder("98.9733", 7, "INIT-USDT"),
            "amd-po3/v6": self.folder("99.1233", 7, "TAO-USDT", side="SELL"),
            "adaptive-volatility-trend/v2": self.folder("99.5033", 3, "TAO-USDT"),
            "kalman-supertrend/v3": self.folder("100.3333", 9, "MOVE-USDT", side="BUY"),
        }
        box = FakePracticeBox(files=files, containers=dict(SCANNER_V3_FOLLOWER_CONTAINERS))
        snapshot = self.snapshot(box)
        markup = server.dry_runs_row(snapshot, now_ms=int(1798537200.0 * 1000))
        rows = dry_rows(markup)
        expected_rows = {
            "session-breakout": ("Paper run \u00b7 Run v3 \u00b7 IDOL-USDT", "+$0.70", "$100.70", "4 of 30"),
            "squeeze-breakout": ("Paper run \u00b7 Run v3 \u00b7 INIT-USDT", "\u2212$1.03", "$98.97", "7 of 30"),
            "amd-po3": ("Paper run \u00b7 Run v6 \u00b7 TAO-USDT", "\u2212$0.88", "$99.12", "7 of 30"),
            "adaptive-volatility-trend": (
                "Paper run \u00b7 Run v2 \u00b7 TAO-USDT", "\u2212$0.50", "$99.50", "3 of 30"
            ),
            "kalman-supertrend": ("Paper run \u00b7 Run v3 \u00b7 MOVE-USDT", "+$0.33", "$100.33", "9 of 30"),
        }
        for slug, (meta, pnl, balance, closed) in expected_rows.items():
            with self.subTest(row=slug):
                row = rows[f"/dry-runs/{slug}"]
                self.assertEqual(clean(row["meta"][0]), meta)
                self.assertEqual(
                    [clean(cell["text"]) for cell in row["cells"][1:5]],
                    [pnl, "$100.00", balance, closed],
                )
        self.assertIn(
            "Paper runs total</strong> &middot; Paper balance $498.64 &middot; Paper P&amp;L \u2212$1.36 "
            "&middot; 30 of 150 closed trades &middot; 2 open positions &middot; Rounded rows add to $498.62 "
            "and \u2212$1.38; totals are the exact record sums.",
            markup,
        )
        # The rounded rows themselves are the evidence for the note and still show in the table.
        rounded_balances = sum(
            (Decimal("100.70"), Decimal("98.97"), Decimal("99.12"), Decimal("99.50"), Decimal("100.33")),
            Decimal(0),
        )
        rounded_pnl = sum(
            (Decimal("0.70"), Decimal("-1.03"), Decimal("-0.88"), Decimal("-0.50"), Decimal("0.33")),
            Decimal(0),
        )
        self.assertEqual(rounded_balances, Decimal("498.62"))
        self.assertEqual(rounded_pnl, Decimal("-1.38"))


# HUD-173 owner request: the owner's list of Strategy Lab paper pilots, each with the pair it trades.
# The slugs are the strategies' folder names in hummingbot-strategies, where each pilot's runner
# writes its records under <slug>/v<N>. The five before the last started overnight on Jan 1, 2027 and
# the seven after them the next morning, Reaction Level Matrix at 08:48 UTC, Adaptive Momentum
# Classifier at 09:53 UTC, Adaptive Spectral Forecast at 10:40 UTC, TRIX + Chande Momentum at
# 11:26 UTC, Breakout Pattern Setup at 12:10 UTC and Coppock Curve Signal-Line Cross + Balance of
# Power Lead at 13:33 UTC and Nexus Fusion Engine ML at 14:34 UTC that day; their slugs are the
# --strategy values of their 05-paper run scripts.
# Residual Halt is staged and deliberately not launched until about Jan 10, 2027.
OWNER_PILOTS = (
    ("force-led-cross", "Force-Led Cross", "SOL-USDT"),
    ("sanshinsei-three-judges", "Sanshinsei Three Judges", "XRP-USDT"),
    ("vob-volumetric-order-block", "VOB Volumetric Order Blocks", "SOL-USDT"),
    ("multitimescale-zloop", "Multi-Timescale Z-Loop", "SOL-USDT"),
    ("flow-led-flip", "Flow-Led Flip", "ETH-USDT"),
    ("precision-sniper", "Precision Sniper", "BNB-USDT"),
    ("widening-break", "Widening Break", "BTC-USDT"),
    ("signed-crowd", "Signed Crowd", "SOL-USDT"),
    ("apex-941-failed-breakdown", "Apex 941 Failed Breakdown", "SOL-USDT"),
    ("nnfx-indicator-stack", "NNFX Indicator Stack", "XRP-USDT"),
    ("value-area-80rule", "Value-Area 80% Rule", "SOL-USDT"),
    ("obv-led-macd-cross", "OBV-Led MACD Cross (variant)", "SOL-USDT"),
    ("aroon-extreme-eom", "Aroon Extreme + EMV Lead", "SOL-USDT"),
    ("cci-led-mfi-cross", "CCI-Led MFI Cross", "ETH-USDT"),
    ("ichimoku-tenkan-kijun-chikou", "Ichimoku Tenkan/Kijun + Chikou Span Cross", "SOL-USDT"),
    ("stochastic-ultimate-osc", "Stochastic + Ultimate Oscillator Cross", "BNB-USDT"),
    ("vortex-williams-r", "Vortex + Williams %R Cross", "XRP-USDT"),
    ("inside-trail-pullback", "Inside-Trail Pullback", "ETH-USDT"),
    ("htf-sweep-cisd", "HTF Sweep CISD", "XRP-USDT"),
    ("directed-release", "Directed Release", "BNB-USDT"),
    ("zeiierman-vwap-structure", "Zeiierman VWAP Structure", "SOL-USDT"),
    ("reaction-level-matrix", "Reaction Level Matrix", "XRP-USDT"),
    ("adaptive-momentum-classifier", "Adaptive Momentum Classifier", "SOL-USDT"),
    ("adaptive-spectral-forecast", "Adaptive Spectral Forecast", "SOL-USDT"),
    ("trix-chande", "TRIX + Chande Momentum", "BNB-USDT"),
    ("breakout-pattern-setup", "Breakout Pattern Setup", "XRP-USDT"),
    ("coppock-bop", "Coppock Curve Signal-Line Cross + Balance of Power Lead", "BTC-USDT"),
    ("nexus-fusion-engine-ml", "Nexus Fusion Engine ML", "ETH-USDT"),
    ("adaptive-fibonacci-trailing-system", "Adaptive Fibonacci Trailing System", "ETH-USDT"),
    ("adaptive-ichimoku-nexus", "Adaptive Ichimoku Nexus", "SOL-USDT"),
    ("auto-sr-channels", "Auto S/R Channels", "XRP-USDT"),
    ("daily-volume-profile-pro", "Daily Volume Profile Pro", "XRP-USDT"),
    ("ict-session-zones", "ICT Session Zones & Sweep Signals", "XRP-USDT"),
    ("liquidity-trail-matrix", "Liquidity Trail Matrix", "BTC-USDT"),
    ("meridian-flow", "Meridian Flow", "XRP-USDT"),
    ("mirage-liquidity-sweep-pro", "Mirage Liquidity Sweep Pro", "BNB-USDT"),
    ("phantom-trend-cloud", "Phantom Trend Cloud", "ETH-USDT"),
    ("pulse-trend-radar", "Pulse Trend Radar", "XRP-USDT"),
    ("self-aware-trend", "Self-Aware Trend System", "XRP-USDT"),
    ("tg-session-map", "T&G Session Map opening-range breakout", "SOL-USDT"),
    ("volume-weighted-sr-zones", "Volume-Weighted S/R Zones", "XRP-USDT"),
    ("residual-halt", "Residual Halt", "ETH-USDT"),
)
PILOT_RUNNER_LINE = (
    "/opt/conda/envs/hummingbot/bin/python "
    "/home/hummingbot/data/dry_run/{slug}/v1/code/run_dry.py --strategy {slug} --version v1 "
    "--deadline 1798732800\n"
)
PILOT_STARTED = {
    "force-led-cross": {
        "state.json": FORCE_LED_CROSS_STATE, "events.jsonl": FORCE_LED_CROSS_EVENTS,
        "trades.jsonl": FORCE_LED_CROSS_TRADES,
    },
    "sanshinsei-three-judges": {"state.json": SANSHINSEI_STATE, "events.jsonl": SANSHINSEI_EVENTS},
    "widening-break": {"state.json": WIDENING_BREAK_STATE, "events.jsonl": WIDENING_BREAK_EVENTS},
    "flow-led-flip": {"state.json": FLOW_LED_FLIP_STATE_TORN},
}
# The practice box's listing with Force-Led Cross and Sanshinsei Three Judges running.
PILOT_PROCESSES = "/sbin/docker-init -- sleep infinity\n" + "".join(
    PILOT_RUNNER_LINE.format(slug=slug) for slug in ("force-led-cross", "sanshinsei-three-judges")
)
# Signed Crowd's v1 after its restart on v2 (Jan 1, 2027): the run's record 2 h 20 min before the read,
# frozen, with a balance of its own so a page that reads it shows it.
PILOT_FROZEN_V1_STATE = FORCE_LED_CROSS_STATE.replace(
    b'"last_tick_ts": 1798162409.6', b'"last_tick_ts": 1798154009.6',
).replace(
    b'"virtual_balance_usdt": "100.2040067310993137608234773"', b'"virtual_balance_usdt": "97.50"',
)
PILOT_FORBIDDEN_WORDS = ("/home/", "run_dry", "hb-paper-python", "--deadline", "openrig", "incus", "docker")


class StrategyLabPilotsTest(unittest.TestCase):
    """HUD-173 owner request: the Dry Runs page and the Dashboard Dry runs card display and track
    the Strategy Lab paper pilots, read only. Each pilot is a standalone single-pair run whose own
    records give its balance, open trade, closed trades and state; it reads Not started until its
    state.json exists; and the five strategy rows and the Scanner stay as they were."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)
        keep_every_v1(self)

    def snapshot(self, pilots=None, pilot_in="state", processes="", box=None, klines=None):
        self.box = box or FakePracticeBox(pilots=pilots, pilot_in=pilot_in, processes=processes)
        with mock.patch.object(server.subprocess, "run", side_effect=self.box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=klines or FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=DRY_ROW_READ_AT):
            return server.build_dry_runs()

    def dashboard(self, snapshot):
        return server.dry_runs_row(snapshot, built_at=time.monotonic(), now_ms=int(DRY_ROW_READ_AT * 1000))

    def pilot_pulls(self):
        slugs = [slug for slug, _name, _pair in OWNER_PILOTS]
        return [path for path in self.box.pulled() if any(f"/{slug}/" in path for slug in slugs)]

    def pills(self, rows):
        return {href.rsplit("/", 1)[1]: clean(row["pill"]) for href, row in rows.items()}

    def test_pilots_are_the_owners_forty_two_in_order_each_on_its_own_pair_and_roots(self):
        runs = server.STRATEGY_LAB_RUNS
        self.assertEqual([(run["slug"], run["name"], run["pair"]) for run in runs], list(OWNER_PILOTS))
        slugs = [run["slug"] for run in runs]
        self.assertEqual(len(set(slugs)), 42)
        # A slug is a folder name, a --strategy value and a page path, so it takes no other characters.
        self.assertTrue(all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug) for slug in slugs))
        self.assertEqual(set(slugs) & ({"scanner", "strategy-lab"} | set(server.DRY_RUN_BY_SLUG)), set())
        for run in runs:
            slug = run["slug"]
            with self.subTest(pilot=slug):
                self.assertEqual(
                    run["roots"],
                    (f"/home/hummingbot/data/dry_run/{slug}", f"/home/team/hummingbot/{slug}/data/dry_run/{slug}"),
                )

    def test_every_pilot_reads_not_started_until_its_state_json_exists(self):
        records_only = {"force-led-cross": {"events.jsonl": FORCE_LED_CROSS_EVENTS}}
        snapshot = self.snapshot(records_only, processes=PILOT_PROCESSES)
        rows = lab_rows(self.dashboard(snapshot))
        self.assertEqual(self.pills(rows), {slug: "Not started" for slug, _name, _pair in OWNER_PILOTS})
        for row in rows.values():
            self.assertEqual([clean(cell["text"]) for cell in row["cells"][1:7]], ["—"] * 6)
        # Both roots of each pilot are listed; the one version folder found, Force-Led Cross's v1
        # holding only an events file, is looked at for its state.json alone, and nothing else is
        # pulled, and the practice box's process list is not asked about while nothing has started.
        expected = []
        for slug, _name, _pair in OWNER_PILOTS:
            expected += [
                f"/1.0/instances/openrig-sandbox/files?path=/home/hummingbot/data/dry_run/{slug}",
                f"/1.0/instances/openrig-sandbox/files?path=/home/team/hummingbot/{slug}/data/dry_run/{slug}",
            ]
        self.assertEqual([path for path in self.box.listed() if path.rsplit("/", 1)[1] in server.STRATEGY_LAB_BY_SLUG], expected)
        self.assertEqual(
            self.pilot_pulls(),
            ["openrig-sandbox/home/hummingbot/data/dry_run/force-led-cross/v1/state.json"],
        )
        self.assertEqual([call for call in self.box.calls if call[-3:] == ["ps", "-eo", "args"]], [])
        page = visible_text(server.dry_run_page("force-led-cross", snapshot))
        self.assertIn("Dry run has not started", page)
        self.assertIn("This card picks up the paper run by itself once its state.json appears.", page)

    def test_a_started_pilot_shows_its_own_balance_closed_trades_open_trade_and_state_on_the_dashboard(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        markup = self.dashboard(snapshot)
        rows = lab_rows(markup)
        cells = lambda slug: [clean(cell["text"]) for cell in rows[f"/dry-runs/{slug}"]["cells"][1:7]]
        # Force-Led Cross: balance $100.20 after one closed trade of +$0.20, a short on SOL open at
        # 60.55 against the daily close of 60.62 (0.3303 SOL x 0.07 down).
        self.assertEqual(clean(rows["/dry-runs/force-led-cross"]["pill"]), "Running")
        self.assertEqual(
            cells("force-led-cross"),
            ["+$0.20", "$100.00", "$100.20", "1", "Short −$0.02", "6d 14h left of 7 days"],
        )
        self.assertEqual(clean(rows["/dry-runs/force-led-cross"]["meta"][1]), "+0.20% of start")
        # Sanshinsei Three Judges trades XRP, so its short at 0.7996 is marked at XRP's 0.8108 close
        # (25.0125 XRP x 0.0112 up), never SOL's.
        self.assertEqual(clean(rows["/dry-runs/sanshinsei-three-judges"]["pill"]), "Running")
        self.assertEqual(
            cells("sanshinsei-three-judges"),
            ["No closed trade yet", "$100.00", "$100.00", "0", "Short −$0.28", "6d 14h left of 7 days"],
        )
        # Widening Break's last tick is hours old and its runner is not in the process list.
        self.assertEqual(clean(rows["/dry-runs/widening-break"]["pill"]), "Stopped")
        self.assertEqual(cells("widening-break")[:4], ["No closed trade yet", "$100.00", "$100.00", "0"])
        self.assertEqual(clean(rows["/dry-runs/widening-break"]["meta"][1]), "None")
        # Flow-Led Flip's state.json is cut short: its figures are dashes, never zero.
        self.assertEqual(cells("flow-led-flip"), ["—"] * 6)
        # The other thirty-eight have no files yet.
        for slug, _name, _pair in OWNER_PILOTS:
            if slug not in PILOT_STARTED:
                with self.subTest(pilot=slug):
                    self.assertEqual(clean(rows[f"/dry-runs/{slug}"]["pill"]), "Not started")
                    self.assertEqual(cells(slug), ["—"] * 6)
        # The totals add only the three pilots read: $100.20 + $100.00 + $100.00.
        self.assertIn(
            "Strategy Lab pilots total</strong> &middot; 4 of 42 pilots started &middot; Paper balance $300.20 "
            "&middot; Paper P&amp;L +$0.20 &middot; 1 closed trade &middot; 2 open positions "
            "&middot; 1 started but not read",
            markup,
        )

    def test_the_five_strategy_rows_and_their_totals_read_the_same_with_or_without_pilots(self):
        before = self.dashboard(self.snapshot())
        after = self.dashboard(self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES))
        self.assertEqual(
            sorted(dry_rows(after)),
            [f"/dry-runs/{slug}" for slug, _name in sorted(DRY_RUN_TABS)],
        )
        self.assertEqual(dry_rows(after), dry_rows(before))
        totals = re.compile(r'<p class="row-note dry-totals"><strong>Paper runs total</strong>.*?</p>')
        self.assertEqual(totals.search(after).group(0), totals.search(before).group(0))
        self.assertIn('href="/dry-runs/scanner"', after)

    def test_the_strategy_lab_page_lists_every_pilot_with_the_same_figures_as_the_dashboard(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        page = server.strategy_lab_page(snapshot, built_at=time.monotonic())
        shell = parse_shell(page)
        self.assertEqual(shell.heading, "Strategy Lab")
        lab = lab_rows(page)
        dashboard = lab_rows(self.dashboard(snapshot))
        self.assertEqual(list(lab), [f"/dry-runs/{slug}" for slug, _name, _pair in OWNER_PILOTS])
        for href, row in dashboard.items():
            with self.subTest(pilot=href):
                self.assertEqual(clean(lab[href]["pill"]), clean(row["pill"]))
                self.assertEqual(
                    [clean(cell["text"]) for cell in lab[href]["cells"][1:6]],
                    [clean(cell["text"]) for cell in row["cells"][1:6]],
                )

    def test_the_eleven_pilots_started_on_jan_1_show_live_and_residual_halt_reads_not_started(self):
        # Zeiierman VWAP Structure (SOL) and HTF Sweep CISD (XRP) hold an open short, Inside-Trail
        # Pullback (ETH), Directed Release (BNB), Reaction Level Matrix (XRP), Adaptive Momentum
        # Classifier (SOL), Adaptive Spectral Forecast (SOL), TRIX + Chande Momentum (BNB), Breakout
        # Pattern Setup (XRP), Coppock + Balance of Power (BTC) and Nexus Fusion Engine ML (ETH) are
        # flat; all eleven ticked a few seconds before the read.
        flat = WIDENING_BREAK_STATE.replace(b'"last_tick_ts": 1798140010.4', b'"last_tick_ts": 1798162409.6')
        started = {
            "inside-trail-pullback": {"state.json": flat},
            "htf-sweep-cisd": {"state.json": SANSHINSEI_STATE},
            "directed-release": {"state.json": flat},
            "zeiierman-vwap-structure": {
                "state.json": FORCE_LED_CROSS_STATE, "events.jsonl": FORCE_LED_CROSS_EVENTS,
                "trades.jsonl": FORCE_LED_CROSS_TRADES,
            },
            "reaction-level-matrix": {"state.json": flat},
            "adaptive-momentum-classifier": {"state.json": flat},
            "adaptive-spectral-forecast": {"state.json": flat},
            "trix-chande": {"state.json": flat},
            "breakout-pattern-setup": {"state.json": flat},
            "coppock-bop": {"state.json": flat},
            "nexus-fusion-engine-ml": {"state.json": flat},
        }
        processes = "".join(PILOT_RUNNER_LINE.format(slug=slug) for slug in started)
        snapshot = self.snapshot(started, processes=processes)
        markup = self.dashboard(snapshot)
        rows = lab_rows(markup)
        new_slugs = [*started, "residual-halt"]
        shown = [href for href in rows if href.rsplit("/", 1)[1] in set(new_slugs)]
        self.assertEqual(shown, [f"/dry-runs/{slug}" for slug in new_slugs])
        self.assertEqual(
            [href for href in lab_rows(server.strategy_lab_page(snapshot, built_at=time.monotonic())) if href in shown],
            shown,
        )
        cells = lambda slug: [clean(cell["text"]) for cell in rows[f"/dry-runs/{slug}"]["cells"][1:7]]
        for slug, pair in (
            ("inside-trail-pullback", "ETH-USDT"), ("htf-sweep-cisd", "XRP-USDT"),
            ("directed-release", "BNB-USDT"), ("zeiierman-vwap-structure", "SOL-USDT"),
            ("reaction-level-matrix", "XRP-USDT"), ("adaptive-momentum-classifier", "SOL-USDT"),
            ("adaptive-spectral-forecast", "SOL-USDT"), ("trix-chande", "BNB-USDT"),
            ("breakout-pattern-setup", "XRP-USDT"), ("coppock-bop", "BTC-USDT"),
            ("nexus-fusion-engine-ml", "ETH-USDT"),
        ):
            with self.subTest(pilot=slug):
                self.assertEqual(clean(rows[f"/dry-runs/{slug}"]["pill"]), "Running")
                self.assertEqual(clean(rows[f"/dry-runs/{slug}"]["meta"][0]), f"Strategy Lab pilot · Run v1 · {pair}")
        self.assertEqual(
            cells("zeiierman-vwap-structure"),
            ["+$0.20", "$100.00", "$100.20", "1", "Short −$0.02", "6d 14h left of 7 days"],
        )
        self.assertEqual(
            cells("htf-sweep-cisd"),
            ["No closed trade yet", "$100.00", "$100.00", "0", "Short −$0.28", "6d 14h left of 7 days"],
        )
        for slug in (
            "inside-trail-pullback", "directed-release", "reaction-level-matrix",
            "adaptive-momentum-classifier", "adaptive-spectral-forecast", "trix-chande",
            "breakout-pattern-setup", "coppock-bop", "nexus-fusion-engine-ml",
        ):
            self.assertEqual(cells(slug)[:4], ["No closed trade yet", "$100.00", "$100.00", "0"])
        # Residual Halt has no state.json yet: Not started with dashes, never a zero, and it is
        # looked for in both roots but nothing of it is pulled.
        self.assertEqual(clean(rows["/dry-runs/residual-halt"]["pill"]), "Not started")
        self.assertEqual(cells("residual-halt"), ["—"] * 6)
        self.assertEqual(clean(rows["/dry-runs/residual-halt"]["meta"][0]), "Strategy Lab pilot · ETH-USDT")
        self.assertEqual([path for path in self.pilot_pulls() if "/residual-halt/" in path], [])
        self.assertIn("11 of 42 pilots started", markup)
        page = server.dry_run_page("residual-halt", snapshot)
        self.assertIn("Dry run has not started", visible_text(page))
        self.assertNotIn("Run v1", visible_text(page))
        self.assertEqual(parse_shell(page).heading, "Residual Halt")
        self.assertEqual(parse_shell(server.dry_run_page("zeiierman-vwap-structure", snapshot)).heading, "Zeiierman VWAP Structure")

    # HUD-178 owner request: a pilot's page follows the BTC Spot Directional layout, so every pilot is
    # tracked the same way. The fixtures are the pilots' records and Binance's candles of Dec 22 to 24.
    def pilot_page(self, snapshot, slug):
        with mock.patch.object(server.time, "time", return_value=DRY_ROW_READ_AT):
            return server.dry_run_page(slug, snapshot).decode()

    def pilot_card(self, snapshot, slug):
        markup = self.pilot_page(snapshot, slug)
        start = markup.index('<article class="card btc-card dry-card"')
        return parse_tree(markup[start:markup.index("</article>", start) + len("</article>")]).find("article")[0]

    @staticmethod
    def spaced(node):
        """A node's child elements' text, one space apart, as a reader sees a stat's lines."""
        return " ".join(child.text() for child in node.children if isinstance(child, TreeNode))

    @staticmethod
    def tx_table(panel):
        """A trades panel's headings and its rows' cell text."""
        return (
            [th.text() for th in panel.find("th")],
            [[td.text() for td in row.find("td")] for row in panel.find("tbody")[0].find("tr")],
        )

    def test_a_pilots_page_follows_the_btc_spot_directional_layout_in_its_order(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        card = self.pilot_card(snapshot, "force-led-cross")
        # Header, main block, four-stat strip, then the two trade tables: the BTC card's order, with no
        # Paper run figures block and no strategy-tab section in between.
        self.assertEqual(
            [(node.tag, node.attrs["class"]) for node in card.children if isinstance(node, TreeNode)],
            [("header", "btc-head"), ("div", "btc-main"), ("section", "btc-status"),
             ("section", "btc-tx"), ("section", "btc-tx")],
        )
        self.assertEqual(card.find("h2")[0].text(), "Force-Led Cross")
        self.assertEqual(
            [tag.text() for tag in card.find("div", cls="tags")[0].children if isinstance(tag, TreeNode)],
            ["Running", "Paper", "Run v1"],
        )
        venue = card.find("div", cls="btc-venue")[0]
        self.assertEqual([node.text() for node in venue.children], ["Binance perps", "SOL-USDT"])
        price = card.find("div", cls="btc-price")[0]
        self.assertEqual(price.find("span", cls="btc-now-label")[0].text(), "SOL price now")
        self.assertEqual(price.find("strong")[0].text(), "$60.62")
        main = card.find("div", cls="btc-main")[0]
        self.assertEqual(
            [(node.tag, node.attrs.get("class")) for node in main.children],
            [("section", "btc-chart-panel"), ("aside", "btc-side")],
        )
        self.assertEqual(
            [tile.find("h3")[0].text() for tile in main.find("aside")[0].find("section")],
            ["Start capital", "P&L", "Position · paper"],
        )
        self.assertEqual(
            [stat.find("h3")[0].text() for stat in card.find("section", cls="btc-status")[0].find("div", cls="st")],
            ["Paper balance", "Open position", "Closed trades", "Events · deadline"],
        )
        self.assertEqual(
            [panel.find("h3")[0].text() for panel in card.find("section", cls="btc-tx")],
            ["Open trades", "Closed trades"],
        )
        # What the strategy tabs' card has, and the pilot page no longer does.
        self.assertEqual(card.find(cls="dry-figs") + card.find(cls="sc-part") + card.find(cls="sc-table"), [])
        self.assertNotIn("Paper run figures", card.text())
        self.assertEqual(card.find("button", cls="ot-toggle"), [])

    def test_a_pilots_chart_is_its_own_pairs_daily_candles_with_btc_ranges_and_an_ohlc_readout(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        panel = self.pilot_card(snapshot, "sanshinsei-three-judges").find("section", cls="btc-chart-panel")[0]
        self.assertEqual(panel.attrs["aria-label"], "XRP-USDT daily chart")
        self.assertEqual(panel.find("h3")[0].text(), "XRP-USDT · Daily")
        self.assertEqual(
            [(b.attrs["data-range"], b.attrs["aria-pressed"], b.text()) for b in panel.find("button")],
            [("30d", "true", "30D"), ("90d", "false", "90D"), ("1y", "false", "1Y")],
        )
        # XRP's own newest daily candle (Dec 24), never SOL's.
        self.assertEqual(panel.find("p", cls="readout")[0].text(), "Dec 24 O 0.7749 H 0.8256 L 0.7716 C 0.8108")
        shown = panel.find("div", cls="btc-range-panel")
        self.assertEqual([(div.attrs["data-range"], "hidden" in div.attrs) for div in shown],
                         [("30d", False), ("90d", True), ("1y", True)])
        for div in shown:
            wide, narrow = div.find("svg")
            self.assertEqual(
                [wide.attrs["aria-label"], narrow.attrs["aria-label"]],
                [f"XRP-USDT Daily candles, {div.attrs['data-range'].upper()}"] * 2,
            )
            self.assertEqual(len(wide.find("g", cls="candle")), 3)
            self.assertEqual(len(narrow.find("g", cls="candle")), 3)
            # Price now is the newest daily close, as the tag on the right.
            self.assertEqual([t.text() for t in wide.find("text", cls="now-t")], ["0.8108"])
        self.assertEqual(
            panel.find("p", cls="chart-legend")[0].text(), "Open paper entry▼▲Paper sells and buys appear here"
        )

    def test_a_pilots_chart_marks_its_open_entry_and_each_closed_trades_fills(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        panel = self.pilot_card(snapshot, "force-led-cross").find("section", cls="btc-chart-panel")[0]
        for div in panel.find("div", cls="btc-range-panel"):
            for svg in div.find("svg"):
                with self.subTest(range=div.attrs["data-range"], svg=svg.attrs["class"]):
                    # The open short: a dashed sell line at its entry price. Its fill is at 12:20 AM UTC on
                    # Dec 25, after the newest daily candle opened, so no triangle is drawn for it.
                    self.assertEqual(svg.find("line", cls="entry-l")[0].attrs["class"], "entry-l dn")
                    self.assertEqual([t.text() for t in svg.find("text", cls="lvl")], ["Paper sell 60.55"])
                    # The closed long: bought at 59.44 and sold at 60.12 on Dec 24 (UTC), both on that day's candle.
                    buy, sell = svg.find("polygon", cls="mark-buy"), svg.find("polygon", cls="mark-sell")
                    self.assertEqual([m.find("title")[0].text() for m in buy],
                                     ["Paper buy at 59.44 · opens a long · Dec 25, 1:00 AM"])
                    self.assertEqual([m.find("title")[0].text() for m in sell],
                                     ["Paper sell at 60.12 · closes the long · Dec 25, 6:20 AM"])
                    day = [g for g in svg.find("g", cls="candle") if g.find("title")[0].text().startswith("Dec 24 ")]
                    candle_x = float(day[0].find("line")[0].attrs["x1"])
                    for mark in buy + sell:
                        self.assertAlmostEqual(float(mark.attrs["points"].split()[0].split(",")[0]), candle_x, delta=0.06)
                    # The buy points up (apex above its price) and the sell down (apex below it).
                    up = [float(p.split(",")[1]) for p in buy[0].attrs["points"].split()]
                    down = [float(p.split(",")[1]) for p in sell[0].attrs["points"].split()]
                    self.assertLess(up[0], up[1])
                    self.assertGreater(down[0], down[1])

    def test_a_closed_trades_fills_are_marks_by_side_and_only_for_its_own_pair_and_newest_fifty(self):
        def line(side, opened, closed, pair="XRP-USDT"):
            row = {"pair": pair, "side": side, "entry_price": "0.80", "entry_ts_utc": opened}
            if closed is not None:
                row.update(exit_price="0.81", exit_ts_utc=closed)
            return json.dumps(row) + "\n"

        def marks_of(lines):
            paper = {"trades": server.parse_dry_run_trades(lines.encode())}
            return server.pilot_chart_marks(paper, "XRP-USDT")

        # 01:00 and 05:00 UTC on Dec 24 are 1798074000000 and 1798088400000 ms; a short opens with a
        # paper sell and closes with a paper buy.
        self.assertEqual(
            [(m["ms"], str(m["price"]), m["buy"], m["label"]) for m in marks_of(
                line("SELL", "2026-12-24T01:00:00+00:00", "2026-12-24T05:00:00+00:00"))],
            [
                (1798074000000, "0.80", False, "Paper sell at 0.80 · opens a short · Dec 24, 9:00 AM"),
                (1798088400000, "0.81", True, "Paper buy at 0.81 · closes the short · Dec 24, 1:00 PM"),
            ],
        )
        # A long opens with a buy and closes with a sell.
        self.assertEqual(
            [m["buy"] for m in marks_of(line("BUY", "2026-12-24T01:00:00+00:00", "2026-12-24T05:00:00+00:00"))],
            [True, False],
        )
        # A trade with no exit recorded marks its entry alone; another pair's trade is left off.
        rows = line("BUY", "2026-12-24T01:00:00+00:00", None) + line(
            "BUY", "2026-12-24T02:00:00+00:00", "2026-12-24T03:00:00+00:00", pair="SOL-USDT"
        )
        self.assertEqual([m["ms"] for m in marks_of(rows)], [1798074000000])
        # Sixty closed trades an hour apart: the newest fifty are marked, two fills each, so the first
        # mark is trade 11's entry, ten hours after the first trade's.
        sixty = "".join(
            json.dumps({
                "pair": "XRP-USDT", "side": "BUY", "entry_price": "0.80", "exit_price": "0.81",
                "entry_ts_utc": 1798074000 + hour * 3600, "exit_ts_utc": 1798074000 + hour * 3600 + 1800,
            }) + "\n"
            for hour in range(60)
        )
        marks = marks_of(sixty)
        self.assertEqual(len(marks), 100)
        self.assertEqual(marks[0]["ms"], 1798074000000 + 10 * 3_600_000)

    def test_a_chart_draws_a_mark_only_on_a_candle_it_covers_and_leaves_the_price_axis_alone_for_others(self):
        candles = server.normalize_btc_candles(json.loads(SOL_KLINES), keep=3)
        self.assertEqual(len(candles), 3)
        inside = {"ms": 1798074000000, "price": Decimal("60.10"), "buy": True, "label": "inside"}
        # A fill a month before the shown days, and one priced far above them, would stretch the axis.
        before = {"ms": 1795400000000, "price": Decimal("500"), "buy": False, "label": "before"}
        plain = server.dry_run_chart_svg(candles, None, None, False, "30D", "SOL-USDT", "1d")
        self.assertEqual(server.dry_run_chart_svg(candles, None, None, False, "30D", "SOL-USDT", "1d", [before]), plain)
        drawn = server.dry_run_chart_svg(candles, None, None, False, "30D", "SOL-USDT", "1d", [inside, before])
        self.assertEqual(re.findall(r'<polygon [^>]*class="(mark mark-[a-z]+)"', drawn), ["mark mark-buy"])
        self.assertIn("<title>inside</title>", drawn)
        self.assertNotIn("before", drawn)

    def test_a_pilots_trades_are_two_tables_in_the_transactions_style_with_its_own_columns(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        card = self.pilot_card(snapshot, "force-led-cross")
        opened, closed = card.find("section", cls="btc-tx")
        self.assertEqual(opened.attrs["aria-label"], "Paper run open trades")
        self.assertEqual(opened.find("p", cls="tx-note")[0].text(), "1 open · Manila time")
        headings, rows = self.tx_table(opened)
        self.assertEqual(headings, ["Opened", "Side", "Size", "Entry price", "Price now", "Unrealised", "Stop-loss"])
        # The short opened at 60.55, 0.3303 SOL, against the 60.62 close: 0.0231 down on $20.00.
        self.assertEqual(rows, [["Dec 25, 8:20 AM", "Short", "$20.00", "60.55", "60.62", "−$0.02 −0.12%", "—"]])
        self.assertEqual(opened.find("span", cls="tx-side")[0].attrs["class"], "tx-side sell")
        self.assertEqual(closed.attrs["aria-label"], "Paper run closed trades")
        self.assertEqual(closed.find("p", cls="tx-note")[0].text(), "1 closed · newest first, Manila time")
        headings, rows = self.tx_table(closed)
        self.assertEqual(
            headings,
            ["Closed", "Side", "Entry price", "Exit price", "Size", "Fee", "Result", "Total value", "Why it closed"],
        )
        self.assertEqual(
            rows, [["Dec 25, 6:20 AM", "Long", "59.44", "60.12", "$20.00", "$0.02", "+$0.20", "$100.20", "SAR flip"]]
        )
        self.assertEqual(closed.find("span", cls="tx-side")[0].attrs["class"], "tx-side buy")
        self.assertEqual(closed.find("td", cls="tx-value")[0].text(), "$100.20")
        # A pilot has no metrics feed, so neither table has a column for one.
        for panel in (opened, closed):
            self.assertEqual({"Market direction", "Trend alignment", "Holding (minutes)", "Coin"} & set(self.tx_table(panel)[0]), set())
        # Another pilot's own trades alone: Sanshinsei Three Judges has one short open and nothing closed.
        xrp = self.pilot_card(snapshot, "sanshinsei-three-judges").find("section", cls="btc-tx")
        self.assertEqual(
            self.tx_table(xrp[0])[1],
            [["Dec 25, 5:00 AM", "Short", "$20.00", "0.7996", "0.8108", "−$0.28 −1.40%", "—"]],
        )
        self.assertEqual(xrp[1].find("p", cls="tx-empty")[0].text(), "No closed trades yet")
        widening = self.pilot_card(snapshot, "widening-break").find("section", cls="btc-tx")
        self.assertEqual([p.find("p", cls="tx-empty")[0].text() for p in widening], ["No open trades", "No closed trades yet"])

    def test_a_pilots_strip_reads_the_dashboard_rows_figures_and_adds_its_events_and_deadline(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        row = lab_rows(self.dashboard(snapshot))["/dry-runs/force-led-cross"]
        paper_balance, closed, position = [clean(cell["text"]) for cell in row["cells"][3:6]]
        strip = self.pilot_card(snapshot, "force-led-cross").find("section", cls="btc-status")[0]
        stats = [self.spaced(stat) for stat in strip.find("div", cls="st")]
        self.assertEqual(
            stats,
            [
                f"Paper balance {paper_balance} Start capital plus closed paper trades",
                f"Open position {position} unrealised, before fees and funding",
                f"Closed trades {closed} Closed paper trades so far",
                "Events · deadline 1 start · 2 entry Last: entry, Dec 25, 8:20 AM "
                "Ends Jan 1, 12:00 AM · 6d 14h left of 7 days",
            ],
        )
        self.assertEqual((paper_balance, closed, position), ("$100.20", "1", "Short −$0.02"))

    def test_a_long_run_lists_its_newest_fifty_closed_trades_first_and_says_how_many_there_are(self):
        # Sixty SOL longs an hour apart from 01:00 UTC on Dec 24, each closed half an hour after it opened.
        sixty = "".join(
            json.dumps({
                "pair": "SOL-USDT", "side": "BUY", "entry_price": "60.00", "exit_price": "60.50",
                "entry_ts_utc": 1798074000 + hour * 3600, "exit_ts_utc": 1798074000 + hour * 3600 + 1800,
            }) + "\n"
            for hour in range(60)
        )
        pilots = {"force-led-cross": {**PILOT_STARTED["force-led-cross"], "trades.jsonl": sixty.encode()}}
        card = self.pilot_card(self.snapshot(pilots, processes=PILOT_PROCESSES), "force-led-cross")
        closed = card.find("section", cls="btc-tx")[1]
        self.assertEqual(
            closed.find("p", cls="tx-note")[0].text(),
            "60 closed · newest first, Manila time · latest 50 shown",
        )
        shown = [row[0] for row in self.tx_table(closed)[1]]
        self.assertEqual(len(shown), 50)
        # The last trade closed at 12:30 UTC on Dec 26 (8:30 PM Manila); the fiftieth newest, trade 11,
        # closed at 11:30 UTC on Dec 24 (7:30 PM Manila).
        self.assertEqual((shown[0], shown[-1]), ("Dec 26, 8:30 PM", "Dec 24, 7:30 PM"))

    def test_a_pilot_that_has_not_started_or_cannot_be_read_keeps_the_layout_with_dashes_and_a_message(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        dash = "—"
        card = self.pilot_card(snapshot, "signed-crowd")
        self.assertEqual(
            [(node.tag, node.attrs["class"]) for node in card.children if isinstance(node, TreeNode)],
            [("div", "dry-note"), ("header", "btc-head"), ("div", "btc-main"), ("p", "dry-config"),
             ("section", "btc-status"), ("section", "btc-tx"), ("section", "btc-tx")],
        )
        self.assertEqual(card.find("div", cls="dry-note")[0].text(), "Dry run has not started")
        self.assertEqual(card.find("span", cls="dry-state")[0].text(), "Not started")
        strip = [self.spaced(stat) for stat in card.find("div", cls="st")]
        self.assertEqual(
            strip,
            [f"Paper balance {dash} Start capital plus closed paper trades", f"Open position {dash} Not started",
             f"Closed trades {dash} Not started", f"Events · deadline {dash} Not started"],
        )
        self.assertEqual(
            [p.find("p", cls="tx-empty")[0].text() for p in card.find("section", cls="btc-tx")],
            ["Dry run has not started"] * 2,
        )
        # No zero stands in for a figure that was not read.
        self.assertNotIn("$0.00", card.text())
        # A cut-short state.json says so in both tables and the strip and keeps the page whole.
        torn = self.pilot_card(snapshot, "flow-led-flip")
        self.assertEqual(
            [p.find("p", cls="tx-empty")[0].text() for p in torn.find("section", cls="btc-tx")],
            ["The dry-run file was not read"] * 2,
        )
        self.assertEqual(
            self.spaced(torn.find("div", cls="st")[3]), f"Events · deadline {dash} Dry-run file not read"
        )

    def test_a_pilot_whose_pair_has_no_candles_says_the_chart_is_unavailable_and_keeps_its_tables(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES, klines=FakeKlines(fail=True))
        card = self.pilot_card(snapshot, "force-led-cross")
        panel = card.find("section", cls="btc-chart-panel")[0]
        self.assertEqual(panel.find("div", cls="btc-chart-empty")[0].text(), "Chart unavailable right now")
        self.assertEqual(panel.find("button"), [])
        self.assertEqual(card.find("strong", cls="btc-now-price")[0].text(), "—")
        self.assertEqual(card.find("span", cls="btc-now-change")[0].text(), "Price unavailable right now")
        # Without a price the open short has no unrealised result, shown as a dash and never a zero.
        self.assertEqual(self.tx_table(card.find("section", cls="btc-tx")[0])[1][0][4:6], ["—", "—"])
        self.assertEqual(self.tx_table(card.find("section", cls="btc-tx")[1])[1][0][6], "+$0.20")

    def test_pilot_pages_only_display_and_the_strategy_tabs_keep_their_own_paper_run_card(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        for slug, _name, _pair in OWNER_PILOTS:
            with self.subTest(pilot=slug):
                markup = self.pilot_page(snapshot, slug)
                card = self.pilot_card(snapshot, slug)
                # The only controls are the chart's three range buttons: nothing trades, starts or stops.
                self.assertNotIn("<form", markup)
                self.assertIn([button.text() for button in card.find("button")], ([], ["30D", "90D", "1Y"]))
                self.assertEqual({button.attrs["type"] for button in card.find("button")} - {"button"}, set())
                self.assertEqual(card.find("a") + card.find("input"), [])
                self.assertIn(server.BTC_RANGE_SCRIPT, markup)
                self.assertNotIn(server.OT_CHART_SCRIPT, markup)
        for slug, _name in DRY_RUN_TABS:
            with self.subTest(tab=slug):
                markup = self.pilot_page(snapshot, slug)
                self.assertIn('class="sc-part dry-figs"', markup)
                self.assertIn("Paper run figures", visible_text(markup))
                self.assertIn(server.OT_CHART_SCRIPT, markup)
                self.assertNotIn('class="btc-tx"', markup)

    def test_a_pilots_own_page_shows_its_run_and_pair_alone(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        flc = visible_text(self.pilot_page(snapshot, "force-led-cross"))
        self.assertIn("A Strategy Lab paper pilot: one standalone run on SOL-USDT, not part of the scanner.", flc)
        self.assertIn("Force-Led Cross Running Paper Run v1 Binance perps SOL-USDT SOL price now $60.62", flc)
        self.assertIn("Start capital $100.00", flc)
        self.assertIn("P&L +$0.20 1 closed trade", flc)
        self.assertIn("Paper balance $100.20", flc)
        self.assertIn("Open position Short \u2212$0.02 unrealised", flc)
        # The open short, then the one closed long: 0.3364 SOL bought at 59.44 and sold at 60.12 on a SAR flip.
        self.assertIn("Dec 25, 8:20 AM Short $20.00 60.55 60.62 \u2212$0.02 \u22120.12%", flc)
        self.assertIn("Dec 25, 6:20 AM Long 59.44 60.12 $20.00 $0.02 +$0.20 $100.20 SAR flip", flc)
        self.assertNotIn("XRP", flc)
        xrp = visible_text(self.pilot_page(snapshot, "sanshinsei-three-judges"))
        self.assertIn("one standalone run on XRP-USDT", xrp)
        self.assertIn("XRP price now $0.8108", xrp)
        self.assertIn("Paper balance $100.00", xrp)
        self.assertIn("Dec 25, 5:00 AM Short $20.00 0.7996 0.8108 \u2212$0.28 \u22121.40%", xrp)
        self.assertIn("Closed trades No closed trades yet", xrp)
        self.assertNotIn("SOL", xrp)
        self.assertNotIn("59.44", xrp)
        # A stopped pilot with nothing open says so and keeps its own balance.
        widening = visible_text(self.pilot_page(snapshot, "widening-break"))
        self.assertIn("Widening Break Stopped Paper Run v1 Binance perps BTC-USDT", widening)
        self.assertIn("Open trades No open trades", widening)
        self.assertIn("Paper balance $100.00", widening)

    def test_a_pilot_whose_state_file_cannot_be_read_shows_dashes_and_a_plain_message(self):
        snapshot = self.snapshot({"flow-led-flip": PILOT_STARTED["flow-led-flip"]}, processes=PILOT_PROCESSES)
        page = visible_text(server.dry_run_page("flow-led-flip", snapshot))
        self.assertIn("The dry-run file was not read", page)
        self.assertIn("Paper balance — Start capital plus closed paper trades", page)
        self.assertNotIn("$0.00", page)
        self.assertNotIn("$100", page)
        markup = self.dashboard(snapshot)
        self.assertIn("&middot; 1 started but not read", markup)
        self.assertNotIn("Paper balance $", re.search(r"Strategy Lab pilots total.*?</p>", markup).group(0))

    def test_a_pilot_is_running_stopped_or_too_old_by_its_runner_and_its_newest_tick(self):
        both = {slug: PILOT_STARTED[slug] for slug in ("force-led-cross", "widening-break")}
        listed = "".join(PILOT_RUNNER_LINE.format(slug=slug) for slug in both)
        cases = [
            # (processes, Force-Led Cross's tick is 11 s old, Widening Break's is 6 h old)
            ("runners both listed", listed, "Running", "Data too old"),
            ("no runner listed", "/sbin/docker-init -- sleep infinity\n", "Running", "Stopped"),
            ("listing unreadable", None, "Running", "Data too old"),
        ]
        for words, processes, fresh, old in cases:
            with self.subTest(words):
                rows = lab_rows(self.dashboard(self.snapshot(both, processes=processes)))
                self.assertEqual(clean(rows["/dry-runs/force-led-cross"]["pill"]), fresh)
                self.assertEqual(clean(rows["/dry-runs/widening-break"]["pill"]), old)

    def test_a_pilot_is_read_from_its_staged_folder_when_its_state_root_holds_nothing(self):
        snapshot = self.snapshot({"force-led-cross": PILOT_STARTED["force-led-cross"]}, pilot_in="staged")
        rows = lab_rows(self.dashboard(snapshot))
        self.assertEqual(
            [clean(cell["text"]) for cell in rows["/dry-runs/force-led-cross"]["cells"][1:5]],
            ["+$0.20", "$100.00", "$100.20", "1"],
        )
        flc = [path for path in self.pilot_pulls() if "/force-led-cross/" in path]
        self.assertEqual(
            flc[:2],
            [
                "openrig-sandbox/home/team/hummingbot/force-led-cross/data/dry_run/force-led-cross/v1/state.json",
                "openrig-sandbox/home/team/hummingbot/force-led-cross/data/dry_run/force-led-cross/v1/events.jsonl",
            ],
        )

    # Owner request, Jan 1, 2027: a pilot restarted on a corrected version writes a new folder, v2,
    # and leaves its v1 on disk, frozen; the page must read the newest version that has started.
    def test_a_pilot_restarted_on_a_newer_version_is_read_from_that_version_alone(self):
        versions = {
            "signed-crowd": {
                "v1": {"state.json": PILOT_FROZEN_V1_STATE, "events.jsonl": FORCE_LED_CROSS_EVENTS},
                "v2": PILOT_STARTED["force-led-cross"],
            },
            "force-led-cross": {"v2": PILOT_STARTED["force-led-cross"]},
        }
        runner = PILOT_RUNNER_LINE.replace("/v1/", "/v2/").replace("--version v1", "--version v2")
        processes = "".join(runner.format(slug=slug) for slug in versions)
        snapshot = self.snapshot(box=FakePracticeBox(pilot_versions=versions, processes=processes))
        figures = ["+$0.20", "$100.00", "$100.20", "1", "Short −$0.02", "6d 14h left of 7 days"]
        lab = lab_rows(self.dashboard(snapshot))
        tab = lab_rows(server.strategy_lab_page(snapshot, built_at=time.monotonic()))
        for slug in versions:
            for where, rows in (("dashboard", lab), ("strategy lab tab", tab)):
                with self.subTest(pilot=slug, page=where):
                    row = rows[f"/dry-runs/{slug}"]
                    self.assertEqual(clean(row["pill"]), "Running")
                    # The tab reads the clock itself, so its time left is not compared.
                    shown = [clean(cell["text"]) for cell in row["cells"][1:7]]
                    self.assertEqual(shown[:5], figures[:5])
                    self.assertEqual(clean(row["meta"][0]), "Strategy Lab pilot · Run v2 · SOL-USDT")
            with self.subTest(pilot=slug, page="pilot page"):
                card = self.pilot_card(snapshot, slug)
                self.assertEqual(
                    [tag.text() for tag in card.find("div", cls="tags")[0].children if isinstance(tag, TreeNode)],
                    ["Running", "Paper", "Run v2"],
                )
                self.assertNotIn("$97.50", card.text())
        # The frozen v1 is never read, so nothing of it shows. A pilot with no version folder reads
        # Not started and names no run.
        self.assertEqual([path for path in self.pilot_pulls() if "/signed-crowd/v1/" in path], [])
        self.assertIn("2 of 42 pilots started", self.dashboard(snapshot))
        idle = lab["/dry-runs/vortex-williams-r"]
        self.assertEqual(clean(idle["pill"]), "Not started")
        self.assertEqual(clean(idle["meta"][0]), "Strategy Lab pilot · XRP-USDT")

    def test_a_newer_folder_with_no_state_json_does_not_hide_the_version_still_running(self):
        box = FakePracticeBox(
            pilot_versions={"signed-crowd": {"v1": PILOT_STARTED["force-led-cross"]}},
            pilot_code={"signed-crowd": ["v2"]},
            processes=PILOT_RUNNER_LINE.format(slug="signed-crowd"),
        )
        snapshot = self.snapshot(box=box)
        row = lab_rows(self.dashboard(snapshot))["/dry-runs/signed-crowd"]
        self.assertEqual(clean(row["pill"]), "Running")
        self.assertEqual(clean(row["meta"][0]), "Strategy Lab pilot · Run v1 · SOL-USDT")
        # The staged v2, holding only code, is looked at for its state.json and passed over.
        self.assertEqual(
            [path.split("/dry_run/")[1] for path in self.pilot_pulls() if "/signed-crowd/" in path][:2],
            ["signed-crowd/v2/state.json", "signed-crowd/v1/state.json"],
        )

    def test_a_pilot_whose_version_folders_cannot_be_listed_is_unread_and_never_not_started(self):
        box = FakePracticeBox(
            fail_lists={"/home/hummingbot/data/dry_run/signed-crowd"}, processes=PILOT_PROCESSES,
            pilots={"force-led-cross": PILOT_STARTED["force-led-cross"]},
        )
        snapshot = self.snapshot(box=box)
        rows = lab_rows(self.dashboard(snapshot))
        crowd = rows["/dry-runs/signed-crowd"]
        self.assertNotEqual(clean(crowd["pill"]), "Not started")
        self.assertEqual([clean(cell["text"]) for cell in crowd["cells"][1:6]], ["—"] * 5)
        self.assertIn("Dry-run file not read", crowd["meta"])
        self.assertEqual(clean(rows["/dry-runs/force-led-cross"]["pill"]), "Running")
        self.assertEqual(clean(rows["/dry-runs/widening-break"]["pill"]), "Not started")
        self.assertIn("The dry-run file was not read", visible_text(server.dry_run_page("signed-crowd", snapshot)))

    def test_pilots_are_read_with_file_pulls_and_one_process_listing_and_nothing_is_changed(self):
        self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        changing = {"push", "delete", "start", "stop", "restart", "kill", "rm", "edit", "create", "launch", "config"}
        for call in self.box.calls:
            self.assertEqual(changing & set(call), set(), call)
        for path in self.pilot_pulls():
            (call,) = [call for call in self.box.calls if path in call]
            self.assertEqual(call[call.index("pull") + 2], "-", call)
        listings = [call for call in self.box.calls if call[-3:] == ["ps", "-eo", "args"]]
        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0][-4], "--")

    def test_pilot_pages_show_no_folder_path_process_command_or_container_name(self):
        snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
        pages = [server.strategy_lab_page(snapshot, built_at=time.monotonic())]
        pages += [server.dry_run_page(slug, snapshot) for slug, _name, _pair in OWNER_PILOTS]
        pages.append(server.strategy_lab_section(snapshot, "", int(DRY_ROW_READ_AT * 1000)))
        for index, page in enumerate(pages):
            markup = page.decode() if isinstance(page, bytes) else page
            for word in PILOT_FORBIDDEN_WORDS:
                with self.subTest(page=index, word=word):
                    self.assertNotIn(word, markup.lower())

    def test_the_process_listing_names_a_runner_only_by_its_exact_strategy_argument(self):
        listing = (
            "/sbin/init\n"
            + PILOT_RUNNER_LINE.format(slug="force-led-cross")
            + "/opt/conda/envs/hummingbot/bin/python run_dry.py --strategy sanshinsei-three-judges --version v1\n"
            + "/opt/conda/envs/hummingbot/bin/python run_dry.py --strategy=signed-crowd --version v1\n"
            + "/opt/conda/envs/hummingbot/bin/python run_dry.py --strategy force-led-cross-2 --version v1\n"
            + "tail -f /home/hummingbot/data/dry_run/widening-break/v1/events.jsonl --strategy widening-break\n"
        )
        self.assertEqual(
            server.parse_pilot_processes(listing),
            {"force-led-cross", "sanshinsei-three-judges", "signed-crowd", "force-led-cross-2"},
        )

    def test_the_strategy_lab_and_every_pilot_page_are_served_on_their_own_paths(self):
        def get(path):
            sent = []
            direct_handler(path, sent.append).do_GET()
            return sent[0]

        server.PAGE_STATE["dashboard"].update(rows=[], problem="", built_at=time.monotonic())
        with mock.patch.object(server, "schedule_page_refresh"):
            # First visit: the snapshot is still building, so the shell and tabs answer at once.
            body = get("/dry-runs/force-led-cross")
            self.assertIn("Loading the dry run", visible_text(body))
            self.assertEqual(parse_shell(body).heading, "Force-Led Cross")
            body = get("/dry-runs/strategy-lab")
            self.assertIn("Loading the dry run", visible_text(body))
            self.assertEqual(parse_shell(body).heading, "Strategy Lab")
            snapshot = self.snapshot(PILOT_STARTED, processes=PILOT_PROCESSES)
            server.PAGE_STATE["dryruns"].update(runs=snapshot, problem="", built_at=time.monotonic())
            body = get("/dry-runs/strategy-lab")
            self.assertEqual(parse_shell(body).heading, "Strategy Lab")
            self.assertEqual(len(lab_rows(body)), 42)
            for slug, name, _pair in OWNER_PILOTS:
                path = f"/dry-runs/{slug}"
                body = get(path)
                self.assertEqual(parse_shell(body).heading, name, path)
                self.assertIn(f'<article class="card btc-card dry-card" data-style="dry" data-run="{slug}">', body.decode())
            self.assertEqual(len(lab_rows(get("/"))), 42)


class FakeServer:
    """Stands in for the host's docker and the practice box's incus, answering the way they
    answered at SERVER_READ_AT; a command named in fail answers with an error."""

    def __init__(self, host_lines=HOST_INSPECT_LINES, box_lines=BOX_INSPECT_LINES, fail=()):
        self.host_lines = host_lines
        self.box_lines = box_lines
        self.fail = set(fail)
        self.calls = []

    def __call__(self, argv, **kwargs):
        self.calls.append(list(argv))
        args = list(argv)
        if args[0] == server.DOCKER:
            where, rest, lines, ids = "host", args[1:], self.host_lines, HOST_IDS
        elif server.INCUS in args:
            rest = args[args.index(server.INCUS) + 1:]
            if rest[0] == "query":
                return self.answer(argv, "box query", BOX_STATE)
            if rest[0] != "exec" or rest[1] != server.DRY_RUN_INSTANCE:
                raise AssertionError(f"unexpected incus call {argv}")
            rest = rest[rest.index("--") + 1:]
            if rest[0] == "df":
                return self.answer(argv, "box df", BOX_DF)
            where, rest, lines, ids = "box", rest[1:], self.box_lines, BOX_IDS
        else:
            raise AssertionError(f"unexpected command {argv}")
        if rest[0] == "ps":
            return self.answer(argv, f"{where} ps", ids)
        if rest[0] == "inspect":
            return self.answer(argv, f"{where} inspect", "".join(line + "\n" for line in lines))
        raise AssertionError(f"unexpected command {argv}")

    def answer(self, argv, name, out):
        if name in self.fail:
            return subprocess.CompletedProcess(argv, 1, "", "Error: failed\n")
        return subprocess.CompletedProcess(argv, 0, out, "")


def server_tiles(markup):
    """Each server tile's visible text and level, by its reading."""
    markup = markup.decode() if isinstance(markup, bytes) else markup
    tiles = {}
    for chunk in markup.split('<div class="srv-tile"')[1:]:
        reading, level = re.match(r' data-reading="(\w+)" data-level="(\w+)"', chunk).groups()
        tile = chunk.split('<h3 class="srv-group">')[0].split("</section>")[0]
        tiles[reading] = (visible_text("<div" + tile), level)
    return tiles


class DashboardRowsTest(unittest.TestCase):
    """Dashboard rows captain's ask, in the HUD-121 shape: below Bots, a Dry Runs card clearly
    labelled paper money with one row per strategy (name and state of running, stopped, not
    started or data too old; paper profit or loss after costs and its percent of start; start
    capital and paper balance; closed trades out of 30; open position long, short or none with its
    unrealised result; time left of its 7 days only when it reads safely), each row opening its
    strategy's tab, the heading opening the Scanner tab, and a totals line adding only what the
    rows read, counted in no other figure; and a server stats row (memory available, CPU busy and
    5-minute load of 12 cores, disk free, the practice box's memory of its limit and disk free,
    containers running and unhealthy or restarting for each, uptime and a restart needed note)
    with OK, Watch or Act words at the captain's limits kept in one place, read in the background
    about once a minute, refreshed without reloading the page, and not available for a failed or
    old reading, never 0 or an old number."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        server.reset_server_stats()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)
        self.addCleanup(server.reset_server_stats)
        keep_every_v1(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.proc = Path(folder.name) / "proc"
        self.proc.mkdir()
        for name, text in (
            ("meminfo", SERVER_MEMINFO), ("stat", SERVER_STAT_AFTER),
            ("loadavg", SERVER_LOADAVG), ("uptime", SERVER_UPTIME),
        ):
            (self.proc / name).write_text(text)
        self.reboot = Path(folder.name) / "reboot-required"
        self.reboot.write_text("")
        os.utime(self.reboot, (SERVER_REBOOT_REQUIRED_AT, SERVER_REBOOT_REQUIRED_AT))

    def take_readings(self, fake=None, cpu_before=SERVER_STAT_BEFORE):
        fake = fake or FakeServer()
        statvfs = mock.Mock(
            return_value=mock.Mock(**dict(zip(("f_frsize", "f_blocks", "f_bfree", "f_bavail"), SERVER_STATVFS)))
        )
        before = None
        if cpu_before is not None:
            before = (time.monotonic() - 1.03, server.parse_cpu_times(cpu_before))
        with mock.patch.object(server, "PROC_ROOT", self.proc), \
                mock.patch.object(server, "REBOOT_REQUIRED_PATH", self.reboot), \
                mock.patch.object(server.os, "statvfs", statvfs, create=True), \
                mock.patch.object(server.os, "cpu_count", return_value=12), \
                mock.patch.object(server.subprocess, "run", side_effect=fake), \
                mock.patch.object(server.time, "time", return_value=SERVER_READ_AT):
            server.refresh_server_stats(before)
        return fake

    def row(self, seconds_later=5):
        return server.server_stats_row(server.server_stats_snapshot(), now_ms=int(SERVER_READ_AT * 1000) + seconds_later * 1000)

    def dry_snapshot(self, box=None, read_at=DRY_ROW_READ_AT):
        box = box or FakePracticeBox(files={
            "session-breakout": {
                "state.json": SESSION_CLOSED_STATE, "events.jsonl": SESSION_CLOSED_EVENTS,
                "trades.jsonl": SESSION_TRADES,
            },
            "squeeze-breakout": {"state.json": SQUEEZE_STATE, "events.jsonl": SQUEEZE_EVENTS},
        })
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=read_at):
            return server.build_dry_runs()

    def dry_tiles(self, snapshot, now=DRY_ROW_READ_AT):
        """The Dashboard Dry runs card's markup and its rows, keyed by strategy link."""
        markup = server.dry_runs_row(snapshot, built_at=time.monotonic(), now_ms=int(now * 1000))
        return markup, dry_rows(markup)

    def test_server_row_shows_each_reading_as_the_server_reported_it(self):
        self.take_readings()
        row = self.row()
        self.assertEqual({key: text for key, (text, _level) in server_tiles(row).items()}, SERVER_ROW_TILES)
        self.assertEqual(
            {key: level for key, (_text, level) in server_tiles(row).items()},
            {**{key: "ok" for key in SERVER_READINGS}, "uptime": "none"},
        )
        # Nothing else is on the row: no address, user name, folder, key or command.
        self.assertEqual(
            visible_text(row),
            "Server stats Last read 11:55:41 AM, Manila time · refreshes every minute "
            "Main server " + " ".join(SERVER_ROW_TILES[key] for key in SERVER_READINGS[:5])
            + " Practice box · openrig-sandbox " + " ".join(SERVER_ROW_TILES[key] for key in SERVER_READINGS[5:]),
        )

    def test_each_level_starts_at_the_captains_limit_and_the_limits_live_in_one_table(self):
        cases = {
            "memory_available_gb": ((10, "ok"), (9.99, "watch"), (5, "watch"), (4.99, "act")),
            "load_15m": ((12, "ok"), (12.01, "watch"), (18, "watch"), (18.01, "act")),
            "disk_free_pct": ((20, "ok"), (19.9, "watch"), (10, "watch"), (9.9, "act")),
            "box_memory_pct": ((80, "ok"), (80.1, "watch"), (90, "watch"), (90.1, "act")),
            "containers_failing": ((0, "ok"), (1, "act")),
        }
        for kind, pairs in cases.items():
            for value, level in pairs:
                with self.subTest(kind=kind, value=value):
                    self.assertEqual(server.server_level(kind, value), level)
        self.take_readings()
        # 54.8 GB available is OK at the captain's 10 GB; raising Watch to 60 GB in the table alone
        # turns the tile to Watch, word and colour together.
        with mock.patch.dict(server.SERVER_STATS_LIMITS, {"memory_available_gb": {"watch_under": 60, "act_under": 5}}):
            text, level = server_tiles(self.row())["memory"]
        self.assertEqual((text, level), ("Memory available Watch 54.8 GB 87% of 62.8 GB total", "watch"))

    def test_an_unhealthy_or_restarting_container_is_act_and_named(self):
        lines = list(HOST_INSPECT_LINES)
        lines[1] = "/hb4\trestarting\t5\t2026-12-25T03:55:20.000000000Z\t"
        # Docker restarted hb6 on its own three minutes before the reading.
        lines[3] = "/hb6\trunning\t2\t2026-12-25T03:52:41.000000000Z\t"
        lines[9] = "/hummingbot-broker\trunning\t0\t2026-12-15T17:04:52.137373144Z\tunhealthy"
        self.take_readings(FakeServer(host_lines=lines))
        text, level = server_tiles(self.row())["containers"]
        self.assertEqual(
            text,
            "Bots Act 9 of 10 running 1 unhealthy · 2 restarting Unhealthy: hummingbot-broker Restarting: hb4, hb6",
        )
        self.assertEqual(level, "act")
        self.assertEqual(server_tiles(self.row())["box_containers"][1], "ok")

    def test_a_failed_reading_says_not_available_alone_and_never_zero(self):
        (self.proc / "meminfo").unlink()
        self.take_readings(FakeServer(fail={"box query", "host inspect"}), cpu_before=None)
        tiles = server_tiles(self.row())
        self.assertEqual(tiles["memory"], ("Memory available not available", "none"))
        self.assertEqual(tiles["box_memory"], ("Memory used not available", "none"))
        self.assertEqual(tiles["containers"], ("Bots not available", "none"))
        # Load still read while the busy share had no earlier sample to start from.
        self.assertEqual(
            tiles["cpu"],
            ("CPU OK Busy not available Load 6.35 of 12, 5-min average 15-min average 6.80", "ok"),
        )
        for key in ("disk", "uptime", "box_disk", "box_containers"):
            self.assertEqual(tiles[key][0], SERVER_ROW_TILES[key])

    def test_an_old_reading_or_none_yet_shows_not_available_with_the_time_it_was_read(self):
        self.take_readings()
        self.assertEqual({key: text for key, (text, _level) in server_tiles(self.row(179)).items()}, SERVER_ROW_TILES)
        old = self.row(181)
        self.assertIn("Last read 11:55:41 AM, Manila time, too long ago to show.", visible_text(old))
        self.assertEqual(
            {key: text for key, (text, _level) in server_tiles(old).items()},
            {
                "memory": "Memory available not available", "cpu": "CPU not available",
                "disk": "Disk free not available", "containers": "Bots not available",
                "uptime": "Uptime not available", "box_memory": "Memory used not available",
                "box_disk": "Disk free not available", "box_containers": "Bots not available",
            },
        )
        server.reset_server_stats()
        fresh = self.row()
        self.assertIn("Not read yet. The first reading starts with the page service.", visible_text(fresh))
        self.assertEqual({level for _text, level in server_tiles(fresh).values()}, {"none"})
        self.assertNotIn("0 of", visible_text(fresh))

    def test_the_background_loop_reads_once_a_minute_from_two_cpu_samples(self):
        sleeps = []

        class Stop(Exception):
            pass

        def sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 1:
                # The CPU moves on while the first window passes.
                (self.proc / "stat").write_text(SERVER_STAT_AFTER)
                return
            raise Stop

        (self.proc / "stat").write_text(SERVER_STAT_BEFORE)
        statvfs = mock.Mock(
            return_value=mock.Mock(**dict(zip(("f_frsize", "f_blocks", "f_bfree", "f_bavail"), SERVER_STATVFS)))
        )
        with mock.patch.object(server, "PROC_ROOT", self.proc), \
                mock.patch.object(server, "REBOOT_REQUIRED_PATH", self.reboot), \
                mock.patch.object(server.os, "statvfs", statvfs, create=True), \
                mock.patch.object(server.os, "cpu_count", return_value=12), \
                mock.patch.object(server.subprocess, "run", side_effect=FakeServer()), \
                mock.patch.object(server.time, "time", return_value=SERVER_READ_AT), \
                mock.patch.object(server.time, "sleep", side_effect=sleep):
            with self.assertRaises(Stop):
                server.server_stats_loop(60)
        self.assertEqual(sleeps, [2.0, 60])
        self.assertEqual({key: text for key, (text, _level) in server_tiles(self.row()).items()}, SERVER_ROW_TILES)

    def test_the_page_and_its_server_row_never_wait_for_a_reading(self):
        self.take_readings()
        server.PAGE_STATE["dashboard"].update(rows=DASHBOARD_ROWS, problem="", built_at=time.monotonic())
        seen = []
        no_work = AssertionError("a request read the server")
        with mock.patch.object(server, "schedule_page_refresh"), \
                mock.patch.object(server.subprocess, "run", side_effect=no_work), \
                mock.patch.object(server, "PROC_ROOT", Path(self.proc, "absent")), \
                mock.patch.object(server.time, "time", return_value=SERVER_READ_AT + 5):
            direct_handler("/", lambda payload: seen.append(payload.decode())).do_GET()
            direct_handler(server.SERVER_STATS_PATH, lambda payload: seen.append(payload.decode())).do_GET()
        page, fragment = seen
        self.assertTrue(fragment.startswith('<section class="srv-row" id="server-stats"'))
        self.assertIn(fragment, page)
        self.assertEqual({key: text for key, (text, _level) in server_tiles(fragment).items()}, SERVER_ROW_TILES)

    def test_dry_runs_row_shows_each_paper_run_from_its_own_files(self):
        markup, rows = self.dry_tiles(self.dry_snapshot())
        self.assertIn(
            '<h2 class="pnl-heading"><a href="/dry-runs/scanner">Dry runs &middot; paper money</a></h2>', markup
        )
        self.assertIn(
            "Paper money in the practice box. Not counted in Start Balance, Current Balances, Current P&L, "
            "Accounts or Bots. Updated just now.",
            visible_text(markup),
        )
        session = rows["/dry-runs/session-breakout"]
        # Paper balance $99.769 less Start capital $100; the deadline is 6 days 8 hours away.
        self.assertEqual(clean(session["pill"]), "Running")
        self.assertEqual(clean(session["meta"][0]), "Paper run \u00b7 Run v1 \u00b7 SOL-USDT")
        self.assertEqual(
            [clean(cell["text"]) for cell in session["cells"][1:]],
            ["\u2212$0.23", "$100.00", "$99.77", "1 of 30", "", "6d 8h left of 7 days"],
        )
        self.assertEqual(clean(session["meta"][1]), "\u22120.23% of start")
        self.assertEqual(clean(session["meta"][2]), "None")
        # Its newest tick, 5:21 PM Manila on Dec 24, is seven and a half hours before the read.
        squeeze = rows["/dry-runs/squeeze-breakout"]
        self.assertEqual(clean(squeeze["pill"]), "Data too old")
        self.assertEqual(
            [clean(cell["text"]) for cell in squeeze["cells"][1:]],
            ["No closed trade yet", "$100.00", "$100.00", "0 of 30", "", "6d 15h left of 7 days"],
        )
        for slug in ("amd-po3", "adaptive-volatility-trend", "kalman-supertrend"):
            with self.subTest(slug=slug):
                row = rows[f"/dry-runs/{slug}"]
                self.assertEqual(clean(row["pill"]), "Not started")
                self.assertEqual(
                    [clean(cell["text"]) for cell in row["cells"][1:]],
                    ["\u2014", "\u2014", "\u2014", "\u2014", "\u2014", "\u2014"],
                )
        # The totals line adds only what the rows read.
        self.assertIn(
            "Paper runs total</strong> &middot; Paper balance $199.77 &middot; Paper P&amp;L \u2212$0.23 "
            "&middot; 1 of 60 closed trades &middot; 2 of 5 paper runs read", markup
        )

    def test_dry_run_rows_show_an_open_position_and_a_stopped_or_ended_run(self):
        open_long = self.dry_snapshot(
            FakePracticeBox(files={"session-breakout": {"state.json": DRY_RUN_STATE, "events.jsonl": DRY_RUN_EVENTS}}),
            read_at=1798123600.0,
        )
        markup, rows = self.dry_tiles(open_long, now=1798123600.0)
        session = rows["/dry-runs/session-breakout"]
        self.assertEqual(clean(session["pill"]), "Running")
        self.assertEqual(clean(session["cells"][1]["text"]), "No closed trade yet")
        self.assertEqual(clean(session["cells"][4]["text"]), "0 of 30")
        # The open long reads its unrealised result at the daily candle's close.
        self.assertEqual(clean(session["cells"][5]["text"]), "Long +$0.09")
        self.assertEqual(clean(session["meta"][1]), "unrealised, before fees and funding")
        self.assertEqual(clean(session["cells"][6]["text"]), "6d 18h left of 7 days")
        self.assertIn("1 open position", markup)

        short_state = DRY_RUN_STATE.replace(b'"qty": "0.3313452617627567925778661365", "side": "BUY"',
                                            b'"qty": "0.3313452617627567925778661365", "side": "SELL"')
        self.assertNotEqual(short_state, DRY_RUN_STATE)
        open_short = self.dry_snapshot(
            FakePracticeBox(files={"session-breakout": {"state.json": short_state, "events.jsonl": DRY_RUN_EVENTS}}),
            read_at=1798123600.0,
        )
        session = self.dry_tiles(open_short, now=1798123600.0)[1]["/dry-runs/session-breakout"]
        self.assertEqual(clean(session["cells"][5]["text"]), "Short \u2212$0.09")

        stopped = self.dry_snapshot(FakePracticeBox(
            files={"session-breakout": {
                "state.json": SESSION_CLOSED_STATE, "events.jsonl": SESSION_CLOSED_EVENTS, "trades.jsonl": SESSION_TRADES,
            }},
            containers={"hb-session-breakout": (NEW_RUN_INSPECT, "")},
        ))
        # One minute after its deadline, Jan 1, 5:15 AM Manila.
        session = self.dry_tiles(stopped, now=1798709708.0 + 60)[1]["/dry-runs/session-breakout"]
        self.assertEqual(clean(session["pill"]), "Stopped")
        self.assertEqual(
            [clean(cell["text"]) for cell in session["cells"][1:]],
            ["\u2212$0.23", "$100.00", "$99.77", "1 of 30", "", "7 days ended"],
        )

    def test_time_left_is_left_out_unless_the_deadline_reads_as_a_7_day_runs(self):
        now = int(DRY_ROW_READ_AT * 1000)
        day = 86400 * 1000
        self.assertEqual(server.dry_run_time_left(None, now), "")
        self.assertEqual(server.dry_run_time_left(now + 7 * day + 2 * 3600 * 1000, now), "")
        self.assertEqual(server.dry_run_time_left(now + 7 * day, now), "7d 0h left of 7 days")
        self.assertEqual(server.dry_run_time_left(now + 5 * 3600 * 1000 + 20 * 60 * 1000, now), "5h 20m left of 7 days")
        no_deadline = SESSION_CLOSED_STATE.replace(b'"deadline": 1798709708.0, ', b"")
        self.assertNotEqual(no_deadline, SESSION_CLOSED_STATE)
        snapshot = self.dry_snapshot(FakePracticeBox(files={"session-breakout": {
            "state.json": no_deadline, "events.jsonl": SESSION_CLOSED_EVENTS, "trades.jsonl": SESSION_TRADES,
        }}))
        session = self.dry_tiles(snapshot)[1]["/dry-runs/session-breakout"]
        self.assertEqual(clean(session["pill"]), "Running")
        self.assertEqual(
            [clean(cell["text"]) for cell in session["cells"][1:]],
            ["\u2212$0.23", "$100.00", "$99.77", "1 of 30", "", "\u2014"],
        )

    def test_paper_money_changes_no_other_figure_and_both_rows_sit_below_bots(self):
        accounts = dashboard_accounts()
        self.take_readings()
        spot = {"inventory": server.parse_inventory(tracker_file()), "now": TRACKER_NOW}
        with mock.patch.object(server.time, "time", return_value=SERVER_READ_AT):
            without = server.page(DASHBOARD_ROWS, accounts, built_at=time.monotonic(), **spot).decode()
            with_rows = server.page(
                DASHBOARD_ROWS, accounts, built_at=time.monotonic(), **spot,
                dry_runs=self.dry_snapshot(), dry_built_at=time.monotonic(),
                server_stats=server.server_stats_snapshot(),
            ).decode()
        plain, both = parse_dashboard(without), parse_dashboard(with_rows)
        self.assertEqual(
            [(tile["aria"], clean(tile["value"])) for tile in both.dash_tiles],
            [("Start balance", "$6,320.17"), ("Current balances", "$6,322.17"), ("Current P&L", "+$2.00")],
        )

        def bots_table(parsed):
            return next(item for item in parsed.tables if "dry-table" not in item["cls"])

        # The Bots rows keep their own figures; DASHBOARD_ROWS reads no legs, so the rows' start
        # balances sit below zero and carry no percent.
        perps, spot_row = bots_table(both)["rows"]
        self.assertEqual([clean(cell["text"]) for cell in perps["cells"][1:]], ["$0.0000", "$0.0000", "$0.00"])
        self.assertEqual(
            [clean(cell["text"]) for cell in spot_row["cells"][1:]], ["\u2212$2.00", "$0.0000", "+$2.00"]
        )
        self.assertEqual(clean(spot_row["note"]), "All runs: trading +$5.00 \u00b7 leftover \u2212$3.00")
        # Adding the paper row changes no other figure.
        self.assertEqual(
            (both.dash_tiles, bots_table(both), both.strip),
            (plain.dash_tiles, bots_table(plain), plain.strip),
        )
        order = [with_rows.index(f'aria-label="{label}"') for label in ("Bots", "Dry runs", "Server stats")]
        self.assertEqual(order, sorted(order))

    def test_front_page_drops_the_bot_count_cards_and_starts_with_the_balance_cards(self):
        # Bot-count cards captain's ask: no Running, With data or On standby cards and no words about
        # those counts on the Dashboard; Accounts keeps its own Connected card.
        accounts = dashboard_accounts()
        self.take_readings()
        with mock.patch.object(server.time, "time", return_value=SERVER_READ_AT):
            markup = server.page(
                DASHBOARD_ROWS, accounts, built_at=time.monotonic(),
                dry_runs=self.dry_snapshot(), dry_built_at=time.monotonic(),
                server_stats=server.server_stats_snapshot(),
            ).decode()
        dash = parse_dashboard(markup)
        self.assertEqual(dash.stats, {})
        self.assertNotIn('<dl class="stats">', markup)
        text = visible_text(markup)
        for words in ("With data", "On standby", "bot counts"):
            self.assertNotIn(words, text)
        # Nothing sits between the title block and the balance cards, so no gap is left.
        self.assertIn(
            '</header><div class="dash-cards"><section class="dash-tile" aria-label="Start balance">', markup
        )
        self.assertEqual(
            [tile["aria"] for tile in dash.dash_tiles], ["Start balance", "Current balances", "Current P&L"]
        )
        self.assertEqual(parse_dashboard(server.accounts_page(accounts, "")).stats, {"Connected": "3"})


class ScannerMetricsAnalyticsTest(unittest.TestCase):
    """HUD-140 build of the accepted Dry Runs trade analytics plan: new trade-table columns,
    metrics.jsonl feed parsing and matching, Trade analytics blocks, strategy and pair filters,
    missing-data wording, and the metrics feed read from the newest started version only."""

    READ_AT = datetime(2026, 12, 25, 12, 30, 0, tzinfo=timezone.utc)

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)
        self.read_ms = int(self.READ_AT.timestamp() * 1000)
        self.version = self.make_version()
        self.snapshot = {
            "scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [self.version]},
            "markets": {},
        }

    @staticmethod
    def trade_line(**fields):
        return json.dumps(fields).encode()

    @staticmethod
    def metric_line(**fields):
        fields.setdefault("run", "scanner-v3")
        return json.dumps(fields).encode()

    def make_version(self):
        trades = b"".join(line + b"\n" for line in (
            self.trade_line(
                trade_id="t1", pair="BTC-USDT", strategy="squeeze-breakout", coin="BTC", side="BUY",
                entry_price="100", exit_price="110", quantity="0.1", notional_usdt="10",
                net_pnl_usdt="1.0", fees_usdt="0.02", virtual_balance_after_usdt="101",
                entry_ts_utc="2026-12-25T10:00:00Z", exit_ts_utc="2026-12-25T10:10:00Z", close_reason="tp3",
            ),
            self.trade_line(
                pair="ETH-USDT", strategy="squeeze-breakout", coin="ETH", side="SELL",
                entry_price="200", exit_price="190", quantity="0.1", notional_usdt="20",
                net_pnl_usdt="-2.0", fees_usdt="0.02", virtual_balance_after_usdt="98",
                entry_ts_utc="2026-12-25T09:00:00.900Z", exit_ts_utc="2026-12-25T09:06:00.900Z",
                close_reason="reversal",
            ),
            self.trade_line(
                pair="BTC-USDT", strategy="squeeze-breakout", coin="BTC", side="BUY",
                entry_price="100", exit_price="100", quantity="0.1", notional_usdt="10",
                net_pnl_usdt="0", fees_usdt="0.01", virtual_balance_after_usdt="100",
                entry_ts_utc="2026-12-25T08:00:00Z", exit_ts_utc="2026-12-25T08:30:00Z", close_reason="backstop",
            ),
            self.trade_line(
                pair="SOL-USDT", strategy="kalman-supertrend", coin="SOL", side="BUY",
                entry_price="50", exit_price="49", quantity="0.1", notional_usdt="5",
                net_pnl_usdt="-1.5", fees_usdt="0.01", virtual_balance_after_usdt="98.5",
                entry_ts_utc="2026-12-25T07:00:00Z", exit_ts_utc="2026-12-25T07:20:00Z",
                close_reason="weird_reason",
            ),
            self.trade_line(
                pair="BTC-USDT", strategy="squeeze-breakout", coin="BTC", side="BUY",
                entry_price="100", exit_price="101", quantity="0.1", notional_usdt="10",
                fees_usdt="0.01", virtual_balance_after_usdt="100",
                entry_ts_utc="2026-12-25T06:00:00Z", exit_ts_utc="2026-12-25T06:15:00Z", close_reason="reversal",
            ),
            self.trade_line(
                pair="BTC-USDT", strategy="squeeze-breakout", coin="BTC", side="BUY",
                entry_price="100", exit_price="100.5", quantity="0.1", notional_usdt="10",
                net_pnl_usdt="0.5", fees_usdt="0.01", virtual_balance_after_usdt="100.5",
                entry_ts_utc="2026-12-25T05:00:00Z", exit_ts_utc="2026-12-25T05:05:00Z", close_reason="tp3",
            ),
            self.trade_line(
                trade_id="t7", pair="BTC-USDT", strategy="squeeze-breakout", coin="BTC", side="BUY",
                entry_price="100", exit_price="99.5", quantity="0.1", notional_usdt="10",
                net_pnl_usdt="-0.25", fees_usdt="0.01", virtual_balance_after_usdt="99.75",
                entry_ts_utc="2026-12-25T04:00:00Z", exit_ts_utc="2026-12-25T04:10:00Z",
                close_reason="7day_autostop",
            ),
        ))
        metrics = b"".join(line + b"\n" for line in (
            self.metric_line(
                trade_id="open-1", strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="open",
                entry_ts_utc="2026-12-25T11:30:00Z", market_direction_at_entry="Up",
                trend_alignment="with_trend", trend_rule="price above EMA20", updated_at="2026-12-25T12:29:00Z",
            ),
            self.metric_line(
                trade_id="t1", strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T10:00:01Z", exit_ts_utc="2026-12-25T10:10:01Z", holding_minutes=12,
                market_direction_at_entry="up", trend_alignment="with_trend", trend_rule="EMA up",
                trend_price=102.5, trend_sma50=100, trend_sma_distance_pct=2.5, trend_change_24h_pct=-1.2,
                quote_source="binance_perp_public", last_sample_ts_utc="2026-12-25T10:10:00Z",
                already_open_at_start=False,
                mae_pct=-1.5, mfe_pct=6.0, underwater_minutes=2, recovery_minutes=4,
                post_exit_move_15m_pct=0.4, post_exit_move_60m_pct=-0.8, updated_at="2026-12-25T10:20:00Z",
            ),
            self.metric_line(
                trade_id="f2", strategy="Squeeze-Breakout", pair="ETHUSDT", side="short", status="closed",
                entry_ts_utc="2026-12-25T09:00:00.100Z", exit_ts_utc="2026-12-25T09:06:00.500Z",
                market_direction_at_entry="DOWN", trend_alignment="against_trend", trend_rule="EMA down",
                trend_price=195.0, trend_sma50=200, trend_sma_distance_pct=0.5, trend_change_24h_pct=1.0,
                quote_source="binance_perp_public", last_sample_ts_utc="2026-12-25T09:06:00Z",
                already_open_at_start=True,
                mae_pct=-3.0, mfe_pct=1.0, underwater_minutes=3, recovery_minutes=6,
                post_exit_move_15m_pct=0.2, updated_at="2026-12-25T09:10:00Z",
            ),
            self.metric_line(
                strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T08:00:00Z", exit_ts_utc="2026-12-25T08:30:00Z", holding_minutes=30,
                market_direction_at_entry="Sideways", trend_alignment="Neutral",
                mae_pct=-2.0, mfe_pct=2.0, underwater_minutes=10, recovery_minutes=0,
                post_exit_move_15m_pct=0.1, post_exit_move_60m_pct=0.3, updated_at="2026-12-25T08:40:00Z",
            ),
            self.metric_line(
                strategy="kalman-supertrend", pair="SOL-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T07:00:00Z", exit_ts_utc="2026-12-25T07:20:00Z", holding_minutes=20,
                market_direction_at_entry="down", trend_alignment="unknown",
                mae_pct=-5.0, mfe_pct=0.5, underwater_minutes=8, post_exit_move_60m_pct=0.9,
                updated_at="2026-12-25T07:30:00Z",
            ),
            self.metric_line(
                trade_id="amb1", strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T05:00:00Z", exit_ts_utc="2026-12-25T05:05:00Z", holding_minutes=1,
                market_direction_at_entry="up", trend_alignment="with_trend",
                mae_pct=-9.0, updated_at="2026-12-25T05:10:00Z",
            ),
            self.metric_line(
                trade_id="amb2", strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T05:00:00Z", exit_ts_utc="2026-12-25T05:05:00Z", holding_minutes=2,
                market_direction_at_entry="down", trend_alignment="against_trend",
                mae_pct=-8.0, updated_at="2026-12-25T05:11:00Z",
            ),
            self.metric_line(
                trade_id="other", strategy="squeeze-breakout", pair="BTC-USDT", side="long", status="closed",
                entry_ts_utc="2026-12-25T04:00:00Z", exit_ts_utc="2026-12-25T04:10:00Z", holding_minutes=4,
                market_direction_at_entry="down", trend_alignment="neutral",
                mae_pct=-7.0, updated_at="2026-12-25T04:20:00Z",
            ),
        ))
        status = json.dumps({
            "schema": 1, "state": "running", "checked_at": "2026-12-25T12:29:00Z",
            "check_interval_s": 300,
            "coins": [
                {"coin": "BTC", "cells": {"squeeze-breakout": "long_open", "kalman-supertrend": "quiet",
                                          "amd-po3": "off", "session-breakout": "off",
                                          "adaptive-volatility-trend": "off"}},
                {"coin": "ETH", "cells": {"squeeze-breakout": "short_open", "kalman-supertrend": "quiet",
                                          "amd-po3": "off", "session-breakout": "off",
                                          "adaptive-volatility-trend": "off"}},
            ],
            "strategies": {
                "squeeze-breakout": {"enabled": True, "closed_trades": 6},
                "kalman-supertrend": {"enabled": True, "closed_trades": 1},
                "amd-po3": {"enabled": False, "closed_trades": 0},
                "session-breakout": {"enabled": False, "closed_trades": 0},
                "adaptive-volatility-trend": {"enabled": False, "closed_trades": 0},
            },
        }).encode()
        signals = b"".join(
            json.dumps({
                "ts": f"2026-12-25T12:{index:02d}:00Z", "coin": "BTC", "strategy": "squeeze-breakout",
                "side": "long", "action": "skipped", "reason": "volume below average",
            }).encode() + b"\n"
            for index in range(12)
        )
        open_btc_ms = int(datetime(2026, 12, 25, 11, 30, tzinfo=timezone.utc).timestamp() * 1000)
        open_eth_ms = int(datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc).timestamp() * 1000)
        state = {
            "file": "ok",
            "positions": [
                {
                    "strategy": "squeeze-breakout", "coin": "BTC", "side": "BUY",
                    "entry": Decimal("100"), "qty": Decimal("0.2"), "opened_ms": open_btc_ms,
                    "trade_id": "open-1", "stop": Decimal("95"), "at_entry": False,
                    "bid": Decimal("101"), "ask": Decimal("101.1"), "quote_ms": self.read_ms,
                },
                {
                    "strategy": "squeeze-breakout", "coin": "ETH", "side": "SELL",
                    "entry": Decimal("200"), "qty": Decimal("0.1"), "opened_ms": open_eth_ms,
                    "trade_id": "", "stop": Decimal("210"), "at_entry": False,
                    "bid": Decimal("199"), "ask": Decimal("199.1"), "quote_ms": self.read_ms,
                },
            ],
            "results": {},
        }
        parsed_status = server.parse_scanner_status(status)
        return {
            "version": "v3", "folder": "/scanner/v3", "read_ms": self.read_ms, "started": True,
            "status": {"file": "ok", **parsed_status},
            "state": state,
            "signals": {"file": "ok", **server.parse_scanner_signals(signals)},
            "trades": {"file": "ok", **server.parse_scanner_trades(trades)},
            "metrics": {"file": "ok", **server.parse_scanner_metrics(metrics)},
            "start": Decimal("100"),
        }

    def rows(self, page, table):
        parser = parse_btc(page)
        found = []
        for line in btc_find(parser, "tr", anc_cls=table):
            if "ot-chart-row" in line["classes"]:
                continue
            cells = [clean(e["text"]) for e in parser.elements
                     if e["tag"] == "td" and any(a is line for a in e["ancestors"])]
            if cells:
                found.append(cells)
        return found

    def text_value(self, page, cls):
        return btc_text(parse_btc(page), "p", cls=cls)

    def test_metrics_parser_reads_all_28_fields_and_rejects_invalid_types(self):
        full = json.dumps({
            "trade_id": "m1", "strategy": "AMD-Po3", "run": "amd-po3-v6",
            "pair": "BTCUSDT", "side": "long", "status": "closed",
            "close_reason": "tp3", "already_open_at_start": True, "quote_source": "binance_perp_public",
            "entry_ts_utc": "2026-12-29T10:00:00.900Z", "exit_ts_utc": "2026-12-29T10:12:30Z",
            "holding_minutes": 12.5, "net_pnl_usdt": -0.42,
            "market_direction_at_entry": "down", "trend_alignment": "against_trend",
            "trend_rule": "price below EMA50", "trend_price": 91234.5, "trend_sma50": 92000,
            "trend_sma_distance_pct": -0.83, "trend_change_24h_pct": 2.14,
            "mae_pct": -1.2, "mfe_pct": 0.8, "underwater_minutes": 5, "recovery_minutes": 0,
            "post_exit_move_15m_pct": 0.4, "post_exit_move_60m_pct": -0.6,
            "last_sample_ts_utc": "2026-12-29T10:15:00Z", "updated_at": "2026-12-29T10:16:00Z",
        }).encode() + b"\n"
        invalid = json.dumps({
            "trade_id": 123, "strategy": ["x"], "run": {}, "pair": 5, "side": "sideways",
            "status": "pending", "close_reason": 1, "already_open_at_start": "yes",
            "quote_source": 1, "entry_ts_utc": True, "exit_ts_utc": "not-a-time",
            "holding_minutes": "10", "net_pnl_usdt": True,
            "market_direction_at_entry": 5, "trend_alignment": "badword", "trend_rule": 0,
            "trend_price": "1", "trend_sma50": False, "trend_sma_distance_pct": None,
            "trend_change_24h_pct": {}, "mae_pct": "-1", "mfe_pct": [],
            "underwater_minutes": True, "recovery_minutes": "x",
            "post_exit_move_15m_pct": "0.4", "post_exit_move_60m_pct": False,
            "last_sample_ts_utc": 0, "updated_at": "bad-date",
        }).encode() + b"\n"
        parsed = server.parse_scanner_metrics(full + invalid + b"not json\n")
        self.assertEqual(parsed["unread"], 1)
        row, bad = parsed["rows"]
        self.assertEqual(row["trade_id"], "m1")
        self.assertEqual(row["strategy"], "amd-po3")
        self.assertEqual(row["run"], "amd-po3-v6")
        self.assertEqual(row["pair"], "BTC-USDT")
        self.assertEqual(row["side"], "BUY")
        self.assertEqual(row["status"], "closed")
        self.assertEqual(row["close_reason"], "tp3")
        self.assertIs(row["already_open"], True)
        self.assertEqual(row["quote_source"], "binance_perp_public")
        self.assertEqual(row["entry_ms"], int(datetime(2026, 12, 29, 10, 0, 0, 900000, tzinfo=timezone.utc).timestamp() * 1000))
        self.assertEqual(row["exit_ms"], int(datetime(2026, 12, 29, 10, 12, 30, tzinfo=timezone.utc).timestamp() * 1000))
        self.assertEqual(row["holding_minutes"], Decimal("12.5"))
        self.assertEqual(row["net_pnl"], Decimal("-0.42"))
        self.assertEqual(row["direction"], "Down")
        self.assertEqual(row["alignment"], "Against trend")
        self.assertEqual(row["trend_rule"], "price below EMA50")
        self.assertEqual(row["trend_price"], Decimal("91234.5"))
        self.assertEqual(row["trend_sma50"], Decimal("92000"))
        self.assertEqual(row["trend_sma_distance"], Decimal("-0.83"))
        self.assertEqual(row["trend_change_24h"], Decimal("2.14"))
        self.assertEqual(row["mae_pct"], Decimal("-1.2"))
        self.assertEqual(row["mfe_pct"], Decimal("0.8"))
        self.assertEqual(row["underwater_minutes"], Decimal("5"))
        self.assertEqual(row["recovery_minutes"], Decimal("0"))
        self.assertEqual(row["post_15"], Decimal("0.4"))
        self.assertEqual(row["post_60"], Decimal("-0.6"))
        self.assertEqual(row["last_sample_ms"], int(datetime(2026, 12, 29, 10, 15, tzinfo=timezone.utc).timestamp() * 1000))
        self.assertEqual(row["updated_ms"], int(datetime(2026, 12, 29, 10, 16, tzinfo=timezone.utc).timestamp() * 1000))
        for field_name in (
            "trade_id", "strategy", "run", "pair", "side", "status", "close_reason",
            "already_open", "quote_source", "entry_ms", "exit_ms", "holding_minutes", "net_pnl",
            "direction", "alignment", "trend_rule", "trend_price", "trend_sma50",
            "trend_sma_distance", "trend_change_24h", "mae_pct", "mfe_pct", "underwater_minutes",
            "recovery_minutes", "post_15", "post_60", "last_sample_ms", "updated_ms",
        ):
            self.assertIn(field_name, row)
        for field_name in (
            "trade_id", "strategy", "run", "pair", "side", "status", "close_reason",
            "already_open", "quote_source", "entry_ms", "exit_ms", "holding_minutes", "net_pnl",
            "direction", "alignment", "trend_rule", "trend_price", "trend_sma50",
            "trend_sma_distance", "trend_change_24h", "mae_pct", "mfe_pct", "underwater_minutes",
            "recovery_minutes", "post_15", "post_60", "last_sample_ms", "updated_ms",
        ):
            self.assertIsNone(bad[field_name], field_name)

    def test_run_keys_and_scanner_feed_rows_ignore_other_and_older_runs(self):
        self.assertEqual(server.scanner_run_key("v3"), "scanner-v3")
        self.assertEqual(server.follower_run_key("amd-po3", "v6"), "amd-po3-v6")
        self.assertIsNone(server.scanner_run_key(None))
        self.assertIsNone(server.follower_run_key("amd-po3", None))
        version = copy.deepcopy(self.version)
        even_sig = {
            "strategy": "squeeze-breakout", "pair": "BTC-USDT", "side": "BUY", "status": "closed",
            "entry_ts_utc": "2026-12-25T08:00:00Z", "exit_ts_utc": "2026-12-25T08:30:00Z",
            "holding_minutes": 99, "market_direction_at_entry": "down",
            "trend_alignment": "against_trend",
        }
        extra_rows = []
        for run in ("scanner-v2", "amd-po3-v6", None):
            item = dict(even_sig, run=run) if run is not None else dict(even_sig)
            extra_rows.extend(server.parse_scanner_metrics(json.dumps(item).encode()) ["rows"])
        version["metrics"]["rows"] = list(version["metrics"]["rows"]) + extra_rows
        self.assertEqual(len(server.scanner_feed_rows(version)), 8)
        closed = server.scanner_closed_rows(version)
        even = next(row for row in closed if row["net"] == 0)
        self.assertEqual(even["direction"], "Sideways")
        self.assertEqual(even["alignment"], "Neutral")
        self.assertEqual(even["holding_minutes"], Decimal("30"))

    def test_feed_match_requires_agreeing_status_and_rejects_invalid_status(self):
        def rows(*items):
            return server.parse_scanner_metrics(
                b"".join(json.dumps(item).encode() + b"\n" for item in items)
            )["rows"]

        closed_row = {
            "run": "scanner-v3", "trade_id": "same", "strategy": "amd-po3", "pair": "BTC-USDT",
            "side": "BUY", "status": "closed", "entry_ts_utc": "2026-12-25T10:00:00Z",
            "exit_ts_utc": "2026-12-25T10:10:00Z", "market_direction_at_entry": "up",
        }
        index = server.scanner_feed_index(rows(closed_row))
        self.assertIsNotNone(server.scanner_feed_match(
            "same", "amd-po3", "BTC-USDT", "BUY", 0, 0, True, index,
        ))
        self.assertIsNone(server.scanner_feed_match(
            "same", "amd-po3", "BTC-USDT", "BUY", 0, 0, False, index,
        ))
        scanned = server.parse_scanner_metrics(b"".join(
            json.dumps(item).encode() + b"\n" for item in (
                {"run": "scanner-v3", "trade_id": "same2", "strategy": "amd-po3", "pair": "BTC-USDT",
                 "side": "BUY", "status": "pending", "entry_ts_utc": "2026-12-25T10:00:00Z",
                 "exit_ts_utc": "2026-12-25T10:10:00Z"},
                dict(closed_row, trade_id="dup1", status="closed"),
                dict(closed_row, trade_id="dup2", status="closed"),
            )
        ))["rows"]
        self.assertIsNone(scanned[0]["status"])
        index = server.scanner_feed_index(scanned)
        self.assertIsNone(server.scanner_feed_match(
            "same2", "amd-po3", "BTC-USDT", "BUY", 0, 0, False, index,
        ))
        self.assertIsNone(server.scanner_feed_match(
            "", "amd-po3", "BTC-USDT", "BUY",
            int(datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc).timestamp() * 1000),
            int(datetime(2026, 12, 25, 10, 10, tzinfo=timezone.utc).timestamp() * 1000),
            True, index,
        ))

    def test_metrics_parser_validates_lines_dedupes_and_maps_values(self):
        raw = b"".join(line + b"\n" for line in (
            b'{"trade_id": "a", "strategy": "squeeze-breakout", "pair": "ethusdt", "side": "short", '
            b'"status": "closed", "entry_ts_utc": "2026-12-25T10:00:00Z", '
            b'"exit_ts_utc": "2026-12-25T10:10:00Z", "holding_minutes": 10, '
            b'"market_direction_at_entry": "Up", "trend_alignment": "with_trend", "trend_rule": "rule one", '
            b'"mae_pct": -1.5, "mfe_pct": 2.0, "underwater_minutes": 3, "recovery_minutes": 4, '
            b'"post_exit_move_15m_pct": 0.0, "post_exit_move_60m_pct": null, '
            b'"updated_at": "2026-12-25T10:20:00Z"}',
            b'{"trade_id": "a", "market_direction_at_entry": "Down", '
            b'"trend_alignment": "against_trend", "updated_at": "2026-12-25T09:00:00Z"}',
            b'{"trade_id": "a", "pair": "ethusdt", "side": "short", "market_direction_at_entry": "sideways", '
            b'"trend_alignment": "against_trend", "holding_minutes": 10, "mae_pct": -1.5, "mfe_pct": 2.0, '
            b'"underwater_minutes": 3, "recovery_minutes": 4, "post_exit_move_15m_pct": 0.0, '
            b'"updated_at": "2026-12-25T10:20:00Z"}',
            b'{"trade_id": "b", "market_direction_at_entry": "badword", "trend_alignment": "unknown", '
            b'"holding_minutes": "NaN", "mae_pct": "Infinity", "mfe_pct": true, '
            b'"underwater_minutes": "not-a-number", "recovery_minutes": 0}',
            b'{"market_direction_at_entry": "Down", "trend_alignment": "against trend"}',
            b'{"trade_id": "c", "market_direction_at_entry": "Down"}',
            b'not json at all',
            b'[1, 2, 3]',
            b'',
        ))
        parsed = server.parse_scanner_metrics(raw)
        self.assertEqual(parsed["unread"], 2)
        self.assertEqual(len(parsed["rows"]), 4)
        rows_by_id = {}
        no_id = []
        for row in parsed["rows"]:
            if row["trade_id"]:
                rows_by_id.setdefault(row["trade_id"], []).append(row)
            else:
                no_id.append(row)
        self.assertEqual(list(rows_by_id), ["a", "b", "c"])
        kept_a = rows_by_id["a"][0]
        # Same updated_at ties go to the later line; the older updated_at row loses.
        self.assertEqual(kept_a["direction"], "Sideways")
        self.assertEqual(kept_a["alignment"], "Against trend")
        self.assertEqual(kept_a["pair"], "ETH-USDT")
        self.assertEqual(kept_a["side"], "SELL")
        self.assertEqual(kept_a["holding_minutes"], Decimal("10"))
        self.assertEqual(kept_a["post_15"], Decimal("0.0"))
        self.assertIsNone(kept_a["post_60"])
        self.assertEqual(kept_a["updated_ms"], int(datetime(2026, 12, 25, 10, 20, tzinfo=timezone.utc).timestamp() * 1000))
        row_b = rows_by_id["b"][0]
        self.assertIsNone(row_b["direction"])
        self.assertEqual(row_b["alignment"], "Unknown")
        self.assertIsNone(row_b["holding_minutes"])
        self.assertIsNone(row_b["mae_pct"])
        self.assertIsNone(row_b["mfe_pct"])
        self.assertIsNone(row_b["underwater_minutes"])
        self.assertEqual(row_b["recovery_minutes"], Decimal("0"))
        self.assertEqual(no_id[0]["direction"], "Down")
        self.assertEqual(no_id[0]["alignment"], "Against trend")
        self.assertEqual(rows_by_id["c"][0]["direction"], "Down")

    def test_feed_matching_by_trade_id_signature_and_ambiguity(self):
        closed = server.scanner_closed_rows(self.version)
        self.assertEqual(len(closed), 7)
        by_key = {(row["strategy"], row["coin"], row["closed_ms"]): row for row in closed}
        rows = {row["trade_id"]: row for row in closed if row["trade_id"]}
        t1 = rows["t1"]
        self.assertEqual(t1["direction"], "Up")
        self.assertEqual(t1["alignment"], "With trend")
        self.assertEqual(t1["trend_rule"], "EMA up")
        self.assertEqual(t1["holding_minutes"], Decimal("12"))
        self.assertEqual(t1["mae_pct"], Decimal("-1.5"))
        self.assertEqual(t1["post_60"], Decimal("-0.8"))
        t7 = rows["t7"]
        self.assertIsNone(t7["direction"])
        self.assertIsNone(t7["alignment"])
        # No feed row matched t7, so holding is a dash, never inferred from its timestamps.
        self.assertIsNone(t7["holding_minutes"])
        eth = next(r for r in closed if r["coin"] == "ETH")
        self.assertEqual(eth["direction"], "Down")
        self.assertEqual(eth["alignment"], "Against trend")
        self.assertIsNone(eth["holding_minutes"])
        self.assertEqual(eth["mae_pct"], Decimal("-3.0"))
        even = next(r for r in closed if r["net"] == 0)
        self.assertEqual(even["direction"], "Sideways")
        self.assertEqual(even["alignment"], "Neutral")
        self.assertEqual(even["holding_minutes"], Decimal("30"))
        kalman = next(r for r in closed if r["strategy"] == "kalman-supertrend")
        self.assertEqual(kalman["direction"], "Down")
        self.assertEqual(kalman["alignment"], "Unknown")
        self.assertIsNone(kalman["recovery_minutes"])
        self.assertIsNone(kalman["post_15"])
        self.assertEqual(kalman["post_60"], Decimal("0.9"))
        unknown_net = next(r for r in closed if r["coin"] == "BTC" and r["net"] is None)
        self.assertIsNone(unknown_net["direction"])
        self.assertIsNone(unknown_net["alignment"])
        self.assertIsNone(unknown_net["holding_minutes"])
        ambiguous = next(r for r in closed if r["coin"] == "BTC" and r["net"] == Decimal("0.5"))
        self.assertIsNone(ambiguous["direction"])
        self.assertIsNone(ambiguous["alignment"])
        self.assertIsNone(ambiguous["mae_pct"])
        self.assertIsNone(ambiguous["holding_minutes"])

        open_rows = server.scanner_open_trades(self.version)
        self.assertEqual([row["coin"] for row in open_rows], ["ETH", "BTC"])
        btc_open = open_rows[1]
        self.assertEqual(btc_open["direction"], "Up")
        self.assertEqual(btc_open["alignment"], "With trend")
        self.assertEqual(btc_open["trend_rule"], "price above EMA20")
        self.assertIsNone(btc_open["holding_minutes"])
        eth_open = open_rows[0]
        self.assertIsNone(eth_open["direction"])
        self.assertIsNone(eth_open["alignment"])
        self.assertIsNone(eth_open["holding_minutes"])

    def test_trade_tables_show_new_columns_with_dashes_for_unrecorded(self):
        scanner_page = server.scanner_page(self.snapshot).decode()
        self.assertEqual(
            btc_text(parse_btc(scanner_page), "th", anc_cls="sc-open"),
            ["Strategy", "Coin", "Side", "Market direction", "Trend alignment", "Size", "Entry price",
             "Price now", "Unrealised", "Stop-loss", "Opened", "Holding (running)"],
        )
        open_rows = self.rows(scanner_page, "sc-open")
        self.assertEqual([row[1] for row in open_rows], ["ETH", "BTC"])
        # ETH has no metrics feed row: direction, alignment and holding show a dash, never a
        # timestamp-derived value. BTC matches the open feed row and carries its full tooltip.
        self.assertEqual(open_rows[0][2:5], ["Short", "\u2014", "\u2014"])
        self.assertEqual(open_rows[0][-1], "\u2014")
        self.assertEqual(open_rows[1][2:5], ["Long", "Up", "With trend"])
        self.assertEqual(open_rows[1][-1], "\u2014")
        self.assertIn('Trend rule: price above EMA20', scanner_page)
        self.assertIn('data-label="Market direction" title="Not recorded yet"', scanner_page)
        self.assertIn("metrics.jsonl", scanner_page)
        self.assertIn("snapshot read Dec 25, 8:30 PM", section_text(scanner_page, "Open trades"))
        # The strategy tabs show no Scanner paper book, closed scanner table or metrics values.
        for slug, _name in DRY_RUN_TABS:
            with self.subTest(tab=slug):
                tab = server.dry_run_page(slug, self.snapshot).decode()
                self.assertNotIn("Scanner paper book", visible_text(tab))
                self.assertNotIn("Scanner figures", visible_text(tab))
                self.assertNotIn("Trade analytics", visible_text(tab))
                self.assertNotIn("metrics.jsonl", tab)
                self.assertNotIn("price above EMA20", tab)
                self.assertEqual(re.findall(r'<article[^>]*data-style="scanner"', tab), [])

    def test_analytics_blocks_values_break_even_open_line_and_by_pair(self):
        page = server.scanner_page(self.snapshot, strategy_filter="squeeze-breakout").decode()
        self.assertEqual(
            self.text_value(page, "an-open"),
            ["Open trades 2 \u00b7 median running \u2014 \u00b7 direction recorded 1 of 2 "
             "\u00b7 alignment recorded 1 of 2"],
        )
        self.assertEqual(
            self.text_value(page, "an-summary"),
            ["Closed trades 6 \u00b7 Winners 2 \u00b7 Losers 2 \u00b7 Break-even 1 "
             "\u00b7 Outcome not recorded 1"],
        )
        self.assertEqual(self.text_value(page, "an-feed"), [])
        self.assertEqual(self.rows(page, "an-holding"), [
            ["Winners", "2", "12.0 min", "12.0 min"],
            ["Losers", "2", "\u2014", "\u2014"],
        ])
        self.assertEqual(self.rows(page, "an-score"), [
            ["Long", "5", "50.0% (2 of 4)", "+$0.31", "21.0 min", "21.0 min"],
            ["Short", "1", "0.0% (0 of 1)", "\u2212$2.00", "\u2014", "\u2014"],
        ])
        self.assertEqual(self.rows(page, "an-reasons"), [
            ["Final target", "2", "12.0 min", "12.0 min"],
            ["Opposite signal", "2", "\u2014", "\u2014"],
            ["7-day end", "1", "\u2014", "\u2014"],
            ["Safety stop", "1", "30.0 min", "30.0 min"],
        ])
        self.assertEqual(self.rows(page, "an-mae-mfe"), [
            ["Winners", "MAE %", "1", "\u22121.50%", "\u22121.50%"],
            ["Winners", "MFE %", "1", "+6.00%", "+6.00%"],
            ["Losers", "MAE %", "1", "\u22123.00%", "\u22123.00%"],
            ["Losers", "MFE %", "1", "+1.00%", "+1.00%"],
        ])
        self.assertEqual(self.rows(page, "an-underwater"), [
            ["Time underwater", "1", "2.0 min", "2.0 min"],
            ["Time to recovery", "1", "4.0 min", "4.0 min"],
        ])
        self.assertEqual(self.rows(page, "an-post"), [
            ["+15 min", "3", "+0.23%", "+0.20%"],
            ["+60 min", "2", "\u22120.25%", "\u22120.25%"],
        ])
        self.assertEqual(self.rows(page, "an-pairs"), [
            ["BTC-USDT", "5", "2", "1", "21.0 min", "21.0 min", "+$0.31"],
            ["ETH-USDT", "1", "0", "1", "\u2014", "\u2014", "\u2212$2.00"],
        ])
        self.assertEqual(self.rows(page, "an-trend-entry"), [
            ["SMA50 distance %", "2", "+1.50%", "+1.50%"],
            ["24h change %", "2", "\u22120.10%", "\u22120.10%"],
        ])
        self.assertEqual(
            self.text_value(page, "an-provenance"),
            ["Feed updated Dec 25, 6:20 PM \u00b7 Quote source binance_perp_public "
             "\u00b7 Already open at start 1 of 2"],
        )
        # Kalman filter on the Scanner tab: no winners, so winner-only blocks and +15 min show
        # Not recorded yet, never 0%.
        kalman = server.scanner_page(self.snapshot, strategy_filter="kalman-supertrend").decode()
        self.assertEqual(self.rows(kalman, "an-mae-mfe"), [
            ["Winners", "MAE %", "0", "Not recorded yet"],
            ["Winners", "MFE %", "0", "Not recorded yet"],
            ["Losers", "MAE %", "1", "\u22125.00%", "\u22125.00%"],
            ["Losers", "MFE %", "1", "+0.50%", "+0.50%"],
        ])
        self.assertEqual(self.rows(kalman, "an-underwater"), [
            ["Time underwater", "0", "Not recorded yet"],
            ["Time to recovery", "0", "Not recorded yet"],
        ])
        self.assertEqual(self.rows(kalman, "an-post"), [
            ["+15 min", "0", "Not recorded yet"],
            ["+60 min", "1", "+0.90%", "+0.90%"],
        ])
        self.assertEqual(self.rows(kalman, "an-reasons"), [
            ["Weird reason", "1", "20.0 min", "20.0 min"],
        ])
        self.assertEqual(self.rows(kalman, "an-trend-entry"), [
            ["SMA50 distance %", "0", "Not recorded yet"],
            ["24h change %", "0", "Not recorded yet"],
        ])
        self.assertEqual(
            self.text_value(kalman, "an-summary"),
            ["Closed trades 1 \u00b7 Winners 0 \u00b7 Losers 1 \u00b7 Break-even 0 "
             "\u00b7 Outcome not recorded 0"],
        )
        # All strategies on the Scanner page adds Kalman's loser to the totals and pair table.
        scanner = server.scanner_page(self.snapshot).decode()
        self.assertEqual(
            self.text_value(scanner, "an-summary"),
            ["Closed trades 7 \u00b7 Winners 2 \u00b7 Losers 3 \u00b7 Break-even 1 "
             "\u00b7 Outcome not recorded 1"],
        )
        self.assertEqual(self.rows(scanner, "an-score")[0][1:],
                         ["6", "40.0% (2 of 5)", "\u2212$0.05", "20.7 min", "20.0 min"])
        self.assertEqual(self.rows(scanner, "an-pairs")[2][0], "SOL-USDT")
        # Analytics is read only: no form or button inside the section.
        section = re.search(r'<section class="sc-part sc-analytics".*?</section>', scanner, re.S).group(0)
        self.assertNotRegex(section, r"<(form|button|input|select|textarea)\b")
        # Strategy tabs carry none of the scanner analytics.
        for slug, _name in DRY_RUN_TABS:
            with self.subTest(tab=slug):
                tab = server.dry_run_page(slug, self.snapshot).decode()
                self.assertNotIn("Trade analytics", visible_text(tab))
                self.assertEqual(self.text_value(tab, "an-summary"), [])
                self.assertNotIn('<section class="sc-part sc-analytics"', tab)

    def test_filters_by_strategy_and_pair_and_links_preserve_values(self):
        filtered = server.scanner_page(
            self.snapshot, strategy_filter="squeeze-breakout", pair_filter="ETH-USDT",
        ).decode()
        self.assertIn("Trade analytics \u00b7 Squeeze Breakout", visible_text(filtered))
        self.assertEqual(self.rows(filtered, "an-holding"), [
            ["Winners", "0", "\u2014", "\u2014"],
            ["Losers", "1", "\u2014", "\u2014"],
        ])
        self.assertEqual(
            self.text_value(filtered, "an-open"),
            ["Open trades 1 \u00b7 median running \u2014 \u00b7 direction recorded 0 of 1 "
             "\u00b7 alignment recorded 0 of 1"],
        )
        self.assertEqual(
            self.text_value(filtered, "an-summary"),
            ["Closed trades 1 \u00b7 Winners 0 \u00b7 Losers 1 \u00b7 Break-even 0 "
             "\u00b7 Outcome not recorded 0"],
        )
        # The by-pair table still counts every pair in the chosen strategy scope.
        self.assertEqual([row[0] for row in self.rows(filtered, "an-pairs")], ["BTC-USDT", "ETH-USDT"])
        self.assertIn('<span class="an-cur" aria-current="true">Squeeze Breakout</span>', filtered)
        self.assertIn('<span class="an-cur" aria-current="true">ETH-USDT</span>', filtered)
        self.assertIn(
            '<a href="/dry-runs/scanner?strategy=kalman-supertrend&amp;pair=ETH-USDT">Kalman SuperTrend</a>',
            filtered,
        )
        self.assertIn('<a href="/dry-runs/scanner?strategy=squeeze-breakout">All pairs</a>', filtered)
        self.assertIn(
            '<a href="/dry-runs/scanner?strategy=squeeze-breakout&amp;pair=BTC-USDT">BTC-USDT</a>',
            filtered,
        )
        # Signals pager links carry both filters.
        self.assertIn(
            'href="/dry-runs/scanner?signals=10&amp;page=2&amp;strategy=squeeze-breakout&amp;pair=ETH-USDT"',
            filtered,
        )
        self.assertIn(
            'href="/dry-runs/scanner?signals=50&amp;page=1&amp;strategy=squeeze-breakout&amp;pair=ETH-USDT"',
            filtered,
        )
        # Open-trade strategy links go to the strategy tab, which no longer carries a scanner
        # section anchor or pair filter.
        self.assertIn('href="/dry-runs/squeeze-breakout"', filtered)
        self.assertNotIn('#scanner-', filtered)
        self.assertNotIn('/dry-runs/squeeze-breakout?pair=', filtered)

        # Unknown values fall back to all and are dropped from generated links.
        unknown = server.scanner_page(
            self.snapshot, strategy_filter="bogus-strategy", pair_filter="BOGUS-USDT",
        ).decode()
        self.assertEqual(
            self.text_value(unknown, "an-summary"),
            ["Closed trades 7 \u00b7 Winners 2 \u00b7 Losers 3 \u00b7 Break-even 1 "
             "\u00b7 Outcome not recorded 1"],
        )
        self.assertNotIn("bogus-strategy", unknown)
        self.assertNotIn("BOGUS-USDT", unknown)

        # A strategy tab ignores a pair query and shows only its Paper run card, never scanner
        # analytics or values.
        plain_tab = server.dry_run_page("squeeze-breakout", self.snapshot)
        tab = server.dry_run_page("squeeze-breakout", self.snapshot).decode()
        self.assertEqual(visible_text(tab), visible_text(plain_tab))
        self.assertNotIn("Trade analytics", visible_text(tab))
        self.assertEqual(self.text_value(tab, "an-summary"), [])
        self.assertNotIn("Scanner paper book", visible_text(tab))

    def test_missing_unreadable_feed_and_trades_show_plain_messages_never_zero(self):
        missing = copy.deepcopy(self.version)
        missing["metrics"] = {"file": "missing", "rows": [], "unread": 0}
        snapshot = {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [missing]},
                    "markets": {}}
        page = server.scanner_page(snapshot, strategy_filter="squeeze-breakout").decode()
        self.assertEqual(
            self.text_value(page, "an-feed"),
            ["The metrics feed (metrics.jsonl) is not there yet, so market direction, trend alignment "
             "and trade-quality metrics show a dash or Not recorded yet."],
        )
        # Direction and alignment on the scanner open table show dashes, not zero; holding still
        # comes from the timestamps.
        open_rows = self.rows(page, "sc-open")
        btc_open = next(row for row in open_rows if row[1] == "BTC")
        self.assertEqual(btc_open[3:5], ["\u2014", "\u2014"])
        self.assertEqual(btc_open[-1], "\u2014")
        self.assertEqual(self.rows(page, "an-mae-mfe")[0], ["Winners", "MAE %", "0", "Not recorded yet"])
        self.assertEqual(self.rows(page, "an-underwater")[0], ["Time underwater", "0", "Not recorded yet"])
        self.assertEqual(self.rows(page, "an-post")[0], ["+15 min", "0", "Not recorded yet"])
        self.assertEqual(self.rows(page, "an-holding")[0], ["Winners", "2", "\u2014", "\u2014"])
        self.assertEqual(self.rows(page, "an-trend-entry")[0], ["SMA50 distance %", "0", "Not recorded yet"])
        self.assertEqual(
            self.text_value(page, "an-provenance"),
            ["Feed updated \u2014 \u00b7 Quote source \u2014 \u00b7 Already open at start \u2014"],
        )

        failed = copy.deepcopy(self.version)
        failed["metrics"] = {"file": "failed"}
        failed_page = server.scanner_page(
            {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [failed]}, "markets": {}},
            strategy_filter="squeeze-breakout",
        ).decode()
        self.assertEqual(
            self.text_value(failed_page, "an-feed"),
            ["The metrics feed (metrics.jsonl) was not read, so market direction, trend alignment "
             "and trade-quality metrics show a dash or Not recorded yet."],
        )
        self.assertIn("Closed trades 6", self.text_value(failed_page, "an-summary")[0])

        unread = copy.deepcopy(self.version)
        unread["metrics"] = {"file": "ok", "rows": self.version["metrics"]["rows"], "unread": 3}
        unread_page = server.scanner_page(
            {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [unread]}, "markets": {}},
            strategy_filter="squeeze-breakout",
        ).decode()
        self.assertEqual(self.text_value(unread_page, "an-feed"), ["3 unreadable metrics lines left out."])

        # Older snapshot with no metrics key at all reads as missing, not as an error.
        legacy = copy.deepcopy(self.version)
        del legacy["metrics"]
        legacy_page = server.scanner_page(
            {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [legacy]}, "markets": {}},
            strategy_filter="squeeze-breakout",
        ).decode()
        self.assertIn("is not there yet", self.text_value(legacy_page, "an-feed")[0])

        # Unreadable trades file: a plain message, no zero-filled closed-trade analytics, open line stays.
        no_trades = copy.deepcopy(self.version)
        no_trades["trades"] = {"file": "failed"}
        no_trades_page = server.scanner_page(
            {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [no_trades]}, "markets": {}},
            strategy_filter="squeeze-breakout",
        ).decode()
        self.assertIn(
            "The scanner's trades file was not read, so closed-trade analytics are not shown.",
            visible_text(no_trades_page),
        )
        self.assertEqual(self.rows(no_trades_page, "an-holding"), [])
        self.assertEqual(
            self.text_value(no_trades_page, "an-open"),
            ["Open trades 2 \u00b7 median running \u2014 \u00b7 direction recorded 1 of 2 "
             "\u00b7 alignment recorded 1 of 2"],
        )
        self.assertIn("The scanner's trades file was not read", visible_text(no_trades_page))

        # Unreadable state file: open line shows dashes, never zero.
        no_state = copy.deepcopy(self.version)
        no_state["state"] = {"file": "failed"}
        no_state_page = server.scanner_page(
            {"scanner": {"read_ms": self.read_ms, "folders": "ok", "versions": [no_state]}, "markets": {}},
            strategy_filter="squeeze-breakout",
        ).decode()
        self.assertEqual(
            self.text_value(no_state_page, "an-open"),
            ["Open trades \u2014 \u00b7 median running \u2014 \u00b7 direction recorded \u2014 "
             "\u00b7 alignment recorded \u2014"],
        )

    def test_metrics_feed_read_from_newest_started_version_only_and_served_routes(self):
        def feed_row(**fields):
            return json.dumps(fields).encode() + b"\n"
        metrics_v3 = feed_row(
            run="scanner-v3", strategy="amd-po3", pair="BTW-USDT", side="BUY", status="closed",
            entry_ts_utc="2026-12-27T06:00:12.621183+00:00",
            exit_ts_utc="2026-12-27T06:18:01.916756+00:00",
            holding_minutes=10, market_direction_at_entry="up", trend_alignment="with_trend",
            trend_rule="breakout above box", mae_pct=-1.0, mfe_pct=2.0,
            updated_at="2026-12-27T06:20:00+00:00",
        )
        metrics_v2 = feed_row(
            run="scanner-v2", strategy="squeeze-breakout", pair="SKYAI-USDT", side="SHORT", status="closed",
            market_direction_at_entry="down", trend_alignment="neutral",
        )
        files = {
            "scanner/v2": scanner_live_files("v2", **{"metrics.jsonl": metrics_v2}),
            "scanner/v3": {
                "status.json": SCANNER_V3_STATUS,
                "state.json": SCANNER_V3_STATE,
                "trades.jsonl": SCANNER_V3_AMD_TRADES,
                "code/config_scanner_v3.yml": SCANNER_V3_CONFIG,
                "metrics.jsonl": metrics_v3,
            },
        }
        box = FakePracticeBox(files=files, containers=dict(SCANNER_V3_FOLLOWER_CONTAINERS))
        with mock.patch.object(server.subprocess, "run", side_effect=box), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=SCANNER_V3_READ_AT):
            snapshot = server.build_dry_runs()
        pulled = box.pulled()
        self.assertIn(f"{SCANNER_ROOT_PULLED}/v3/metrics.jsonl", pulled)
        self.assertFalse(any("/scanner/v2/" in path for path in pulled))
        # The closed scanner row matched its v3 feed metrics: 10 minutes, Up, With trend, rule.
        version = snapshot["scanner"]["versions"][0]
        rows = server.scanner_closed_rows(version, "amd-po3")
        btw = next(row for row in rows if row["coin"] == "BTW")
        self.assertEqual(btw["holding_minutes"], Decimal("10"))
        self.assertEqual(btw["direction"], "Up")
        self.assertEqual(btw["alignment"], "With trend")
        self.assertEqual(btw["trend_rule"], "breakout above box")

        # Routes carry the filters through query parameters and leave plain pages working.
        server.PAGE_STATE["dryruns"].update(runs=snapshot, problem="", built_at=time.monotonic())
        sent = []
        with mock.patch.object(server, "schedule_page_refresh"):
            direct_handler("/dry-runs/scanner?strategy=amd-po3&pair=BTW-USDT", lambda body: sent.append(body)).do_GET()
            direct_handler("/dry-runs/amd-po3?pair=BTW-USDT", lambda body: sent.append(body)).do_GET()
            direct_handler("/dry-runs/scanner", lambda body: sent.append(body)).do_GET()
        filtered_scanner, filtered_tab, plain_scanner = [item.decode() for item in sent]
        self.assertIn("Trade analytics \u00b7 AMD Po3", visible_text(filtered_scanner))
        self.assertEqual(
            self.text_value(filtered_scanner, "an-summary"),
            ["Closed trades 1 \u00b7 Winners 1 \u00b7 Losers 0 \u00b7 Break-even 0 "
             "\u00b7 Outcome not recorded 0"],
        )
        self.assertEqual(
            [row[0] for row in self.rows(filtered_scanner, "an-pairs")],
            ["BTW-USDT", "INIT-USDT", "SKYAI-USDT"],
        )
        self.assertIn('<span class="an-cur" aria-current="true">BTW-USDT</span>', filtered_scanner)
        # The strategy tab ignores the scanner query and shows only its Paper run card: no
        # scanner analytics, feed note, direction or trend rule leaks in.
        self.assertIn("Paper run figures", visible_text(filtered_tab))
        self.assertNotIn("Trade analytics", visible_text(filtered_tab))
        self.assertEqual(self.text_value(filtered_tab, "an-summary"), [])
        self.assertNotIn("breakout above box", filtered_tab)
        self.assertNotIn("metrics.jsonl", filtered_tab)
        self.assertNotIn("Scanner paper book", visible_text(filtered_tab))
        self.assertIn("Trade analytics \u00b7 All strategies", visible_text(plain_scanner))
        self.assertEqual(
            self.text_value(plain_scanner, "an-summary"),
            ["Closed trades 3 \u00b7 Winners 2 \u00b7 Losers 1 \u00b7 Break-even 0 "
             "\u00b7 Outcome not recorded 0"],
        )

class TreeNode:
    """One parsed element: its tag, attributes, parent and children (elements, and text as strings)."""

    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    def has_class(self, name):
        return name in (self.attrs.get("class") or "").split()

    def walk(self):
        for child in self.children:
            if isinstance(child, TreeNode):
                yield child
                yield from child.walk()

    def find(self, tag=None, cls=None, **attrs):
        return [
            node for node in self.walk()
            if (tag is None or node.tag == tag) and (cls is None or node.has_class(cls))
            and all(node.attrs.get(key.replace("_", "-")) == value for key, value in attrs.items())
        ]

    def text(self):
        return "".join(child if isinstance(child, str) else child.text() for child in self.children)

    def as_json(self):
        return {
            "tag": self.tag, "attrs": self.attrs,
            "children": [child if isinstance(child, str) else child.as_json() for child in self.children],
        }


class TreeParser(HTMLParser):
    """Parses a fragment into TreeNodes under a synthetic root; a valueless attribute reads as ''."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = TreeNode("div", {}, None)
        self.at = self.root

    def handle_starttag(self, tag, attrs):
        node = TreeNode(tag, {key: "" if value is None else value for key, value in attrs}, self.at)
        self.at.children.append(node)
        self.at = node

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.at = self.at.parent

    def handle_endtag(self, tag):
        node = self.at
        while node is not self.root and node.tag != tag:
            node = node.parent
        if node is not self.root:
            self.at = node.parent

    def handle_data(self, data):
        self.at.children.append(data)


def parse_tree(markup):
    parser = TreeParser()
    parser.feed(markup)
    return parser.root


# The page script's behaviour is checked in Node against a small stand-in for the browser's DOM
# built from the served markup: elements, attributes, the selectors the scripts use, document-level
# click listeners and localStorage. It prints the chart's state after each click.
OT_CHART_HARNESS = r"""
const fs = require("fs");
const input = JSON.parse(fs.readFileSync(0, "utf8"));
class Text { constructor(text, parent) { this.textContent = text; this.parent = parent; } }
function compound(el, part) {
  const m = /^([a-z0-9]+)?((?:\.[\w-]+)*)((?:\[[^\]]+\])*)$/i.exec(part);
  if (!m) throw new Error("selector not supported: " + part);
  if (m[1] && el.tagName !== m[1].toLowerCase()) return false;
  for (const name of (m[2] || "").split(".").filter(Boolean)) if (!el.classList.contains(name)) return false;
  for (const attr of (m[3] || "").match(/\[[^\]]+\]/g) || []) {
    const parsed = /^\[([\w-]+)(?:="([^"]*)")?\]$/.exec(attr);
    if (!parsed) throw new Error("selector not supported: " + attr);
    if (!el.hasAttribute(parsed[1])) return false;
    if (parsed[2] !== undefined && el.getAttribute(parsed[1]) !== parsed[2]) return false;
  }
  return true;
}
function matches(el, selector) {
  return selector.split(",").some(function (alternative) {
    const parts = alternative.trim().split(/\s+/);
    if (!compound(el, parts[parts.length - 1])) return false;
    let node = el.parent;
    for (let index = parts.length - 2; index >= 0; index--) {
      while (node instanceof El && !compound(node, parts[index])) node = node.parent;
      if (!(node instanceof El)) return false;
      node = node.parent;
    }
    return true;
  });
}
class El {
  constructor(spec, parent) {
    this.tagName = spec.tag;
    this.attrs = Object.assign({}, spec.attrs);
    this.parent = parent;
    this.children = spec.children.map((child) => typeof child === "string" ? new Text(child, this) : new El(child, this));
    const self = this;
    this.classList = { contains: (name) => (self.attrs["class"] || "").split(/\s+/).includes(name) };
  }
  get id() { return this.attrs.id || ""; }
  get hidden() { return "hidden" in this.attrs; }
  set hidden(on) { if (on) this.attrs.hidden = ""; else delete this.attrs.hidden; }
  get textContent() { return this.children.map((child) => child.textContent).join(""); }
  getAttribute(name) { return name in this.attrs ? this.attrs[name] : null; }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  hasAttribute(name) { return name in this.attrs; }
  removeAttribute(name) { delete this.attrs[name]; }
  descendants() {
    const out = [];
    for (const child of this.children) if (child instanceof El) out.push(child, ...child.descendants());
    return out;
  }
  querySelectorAll(selector) { return this.descendants().filter((el) => matches(el, selector)); }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  closest(selector) {
    for (let el = this; el instanceof El; el = el.parent) if (matches(el, selector)) return el;
    return null;
  }
}
const root = new El(input.tree, null);
const listeners = [];
const document = {
  addEventListener: (type, fn) => { if (type === "click") listeners.push(fn); },
  getElementById: (id) => root.descendants().find((el) => el.id === id) || null,
  querySelector: (selector) => root.querySelector(selector),
  querySelectorAll: (selector) => root.querySelectorAll(selector),
};
const storage = Object.assign({}, input.storage);
const localStorage = {
  getItem: (key) => key in storage ? storage[key] : null,
  setItem: (key, value) => { storage[key] = String(value); },
  removeItem: (key) => { delete storage[key]; },
};
for (const code of input.scripts) new Function("document", "localStorage", code)(document, localStorage);
function state() {
  const chart = root.querySelector(".ot-chart");
  const pairs = (selector, name) => chart.querySelectorAll(selector).map((el) => [el.getAttribute(name), el.getAttribute("aria-pressed")]);
  return {
    frame: chart.getAttribute("data-frame"),
    range: chart.getAttribute("data-range"),
    label: chart.getAttribute("aria-label"),
    titles: chart.querySelectorAll(".ot-title").filter((el) => !el.hidden).map((el) => el.textContent),
    frames: pairs(".ot-frames button", "data-frame"),
    ranges: pairs(".ot-ranges button", "data-range"),
    shown: chart.querySelectorAll(".btc-range-panel").filter((el) => !el.hidden)
      .map((el) => [el.getAttribute("data-frame"), el.getAttribute("data-range")]),
    toggle: root.querySelector(".ot-toggle").getAttribute("title"),
    open: !root.querySelector(".ot-chart-row").hidden,
  };
}
const states = [state()];
for (const selector of input.clicks) {
  const target = root.querySelector(selector);
  if (!target) throw new Error("nothing to click: " + selector);
  for (const fn of listeners) fn({ target });
  states.push(state());
}
process.stdout.write(JSON.stringify({ states, storage }));
"""


class OpenTradeChartTest(unittest.TestCase):
    """Open Trades chart captain's ask (Dec 30): the chart under an open trade's coin on a strategy
    tab offers 1H, 4H and Daily candles and the ranges 1D, 3D, 7D and 30D, and always opens on 1H.
    The fixtures are Binance's real SOLUSDT candles for Dec 22 to 24: 72 hourly, 18 four-hour and
    3 daily, so a range longer than the data holds every candle there is."""

    ROW = "otc-paper-session-breakout-v1-0"
    FRAMES = (("1h", "1H"), ("4h", "4H"), ("1d", "Daily"))
    RANGES = ("1d", "3d", "7d", "30d")
    # Candles each timeframe and range holds: the last 24 hours, 3 days, 7 days or 30 days of the
    # data above, which ends at 11 PM UTC on Dec 24 (hourly), 8 PM (four-hour) and Dec 24 (daily).
    COUNTS = {
        ("1h", "1d"): 24, ("1h", "3d"): 72, ("1h", "7d"): 72, ("1h", "30d"): 72,
        ("4h", "1d"): 6, ("4h", "3d"): 18, ("4h", "7d"): 18, ("4h", "30d"): 18,
        ("1d", "1d"): 1, ("1d", "3d"): 3, ("1d", "7d"): 3, ("1d", "30d"): 3,
    }

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)
        keep_every_v1(self)

    def snapshot(self, klines=None):
        self.klines = klines or FakeKlines()
        with mock.patch.object(server.subprocess, "run", side_effect=FakePracticeBox()), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=self.klines):
            return server.build_dry_runs()

    def page(self, klines=None):
        return server.dry_run_page("session-breakout", self.snapshot(klines)).decode()

    def chart(self, page):
        start = page.index(f'<tr class="ot-chart-row" id="{self.ROW}"')
        return parse_tree(page[start:page.index("</tr>", start)]).find("div", cls="ot-chart")[0]

    def panels(self, chart):
        return {
            (panel.attrs["data-frame"], panel.attrs.get("data-range")): panel
            for panel in chart.find("div", cls="btc-range-panel")
        }

    def expected_state(self, frame, picked, open_row=False):
        """What the script leaves on the chart once `frame` and range `picked` are chosen."""
        label = dict(self.FRAMES)[frame]
        return {
            "frame": frame, "range": picked, "label": f"SOL-USDT {label} chart",
            "titles": [f"SOL-USDT · {label}"],
            "frames": [[key, "true" if key == frame else "false"] for key, _label in self.FRAMES],
            "ranges": [[key, "true" if key == picked else "false"] for key in self.RANGES],
            "shown": [[frame, picked]], "toggle": f"{label} chart", "open": open_row,
        }

    def test_a_chart_opens_on_1h_with_4h_and_daily_beside_it_and_the_four_new_ranges(self):
        page = self.page()
        chart = self.chart(page)
        groups = {group.attrs["aria-label"]: group for group in chart.find("div", cls="range")}
        self.assertEqual(list(groups), ["Chart timeframe", "Chart range"])
        self.assertEqual({group.attrs["role"] for group in groups.values()}, {"group"})

        def pills(group, attribute):
            return [(b.attrs[attribute], b.attrs["aria-pressed"], b.text()) for b in group.find("button")]

        self.assertEqual(
            pills(groups["Chart timeframe"], "data-frame"),
            [("1h", "true", "1H"), ("4h", "false", "4H"), ("1d", "false", "Daily")],
        )
        self.assertEqual(
            pills(groups["Chart range"], "data-range"),
            [("1d", "false", "1D"), ("3d", "false", "3D"), ("7d", "false", "7D"), ("30d", "true", "30D")],
        )
        # Only the 1H panel at the default range shows; 90D and 1Y are gone from the markup.
        panels = self.panels(chart)
        self.assertEqual([key for key, panel in panels.items() if "hidden" not in panel.attrs], [("1h", "30d")])
        self.assertEqual({key[1] for key in panels}, {"1d", "3d", "7d", "30d"})
        self.assertEqual(
            {title.attrs["data-frame"]: ("hidden" in title.attrs, title.text()) for title in chart.find("h3")},
            {"1h": (False, "SOL-USDT · 1H"), "4h": (True, "SOL-USDT · 4H"), "1d": (True, "SOL-USDT · Daily")},
        )
        self.assertEqual((chart.attrs["role"], chart.attrs["aria-label"]), ("group", "SOL-USDT 1H chart"))
        self.assertEqual((chart.attrs["data-default-frame"], chart.attrs["data-default-range"]), ("1h", "30d"))
        # The coin button names the timeframe the chart opens on, and the note says what is inside.
        self.assertIn(
            f'<button type="button" class="ot-toggle" data-target="{self.ROW}" aria-expanded="false" '
            f'aria-controls="{self.ROW}" title="1H chart">SOL</button>',
            page,
        )
        self.assertIn("Click a coin to open its chart, first in 1H candles, then 4H or Daily.", visible_text(page))

    def test_every_timeframe_and_range_draws_the_candles_it_names_from_the_snapshot(self):
        snapshot = self.snapshot()
        # One keyless request per timeframe, all made while the snapshot was built.
        self.assertEqual(self.klines.asks(), [("SOLUSDT", "1d"), ("SOLUSDT", "1h"), ("SOLUSDT", "4h")])
        with mock.patch.object(server.urllib.request, "urlopen", side_effect=AssertionError("fetched")):
            page = server.dry_run_page("session-breakout", snapshot).decode()
        panels = self.panels(self.chart(page))
        self.assertEqual(sorted(panels), sorted(self.COUNTS))
        for key, count in self.COUNTS.items():
            with self.subTest(frame=key[0], range=key[1]):
                svgs = panels[key].find("svg")
                self.assertEqual([svg.attrs["class"] for svg in svgs], ["btc-chart btc-chart-wide", "btc-chart btc-chart-narrow"])
                for svg in svgs:
                    candles = svg.find("g", cls="candle")
                    self.assertEqual(len(candles), count)
                    # Daily on 1D holds a single candle: it stays a candle, not a plot-wide slab.
                    widths = [float(candle.find("rect")[0].attrs["width"]) for candle in candles]
                    self.assertTrue(all(1.2 <= width <= 28.0 for width in widths), widths)

    def test_axis_times_tooltips_and_labels_name_the_timeframe(self):
        panels = self.panels(self.chart(self.page()))

        def axis(panel, which):
            svg = panel.find("svg")[which]
            return [text.text() for text in svg.find("text", cls="ax") if text.attrs["y"] in {"311.0", "225.0"}]

        def first_tooltip(panel):
            return panel.find("g", cls="candle")[0].find("title")[0].text()

        # Hourly and four-hour candles are labelled in Manila time, 8 hours ahead of UTC.
        self.assertEqual(
            axis(panels[("1h", "1d")], 0), ["Dec 24 8 AM", "Dec 24 4 PM", "Dec 24 11 PM", "Dec 25 7 AM"]
        )
        self.assertEqual(axis(panels[("1h", "1d")], 1), ["Dec 24 8 AM", "Dec 24 8 PM", "Dec 25 7 AM"])
        self.assertEqual(
            axis(panels[("4h", "1d")], 0), ["Dec 24 8 AM", "Dec 24 4 PM", "Dec 24 8 PM", "Dec 25 4 AM"]
        )
        # Daily candles keep their UTC day.
        self.assertEqual(axis(panels[("1d", "3d")], 0), ["Dec 22", "Dec 23", "Dec 24"])
        self.assertEqual(
            first_tooltip(panels[("1h", "1d")]), "Dec 24, 8:00 AM Manila · O 59.19 H 59.34 L 58.85 C 58.92"
        )
        self.assertEqual(
            first_tooltip(panels[("4h", "1d")]), "Dec 24, 8:00 AM Manila · O 59.19 H 59.34 L 58.78 C 59.08"
        )
        self.assertEqual(
            panels[("1d", "3d")].find("g", cls="candle")[-1].find("title")[0].text(),
            "Dec 24 · O 59.19 H 60.88 L 58.78 C 60.62",
        )
        labels = {
            key: [svg.attrs["aria-label"] for svg in panel.find("svg")][0] for key, panel in panels.items()
        }
        self.assertEqual(labels[("1h", "7d")], "SOL-USDT 1H candles, 7D, Manila time")
        self.assertEqual(labels[("4h", "3d")], "SOL-USDT 4H candles, 3D, Manila time")
        self.assertEqual(labels[("1d", "30d")], "SOL-USDT Daily candles, 30D")

    def test_the_entry_and_price_now_are_drawn_on_the_candle_that_holds_them_in_every_view(self):
        panels = self.panels(self.chart(self.page()))
        # The paper buy opened at 5:47 PM Manila on Dec 24 (09:47 UTC): inside the 5 PM hourly
        # candle, the 4 PM four-hour candle and the Dec 24 daily candle.
        holding = {"1h": "Dec 24, 5:00 PM Manila ·", "4h": "Dec 24, 4:00 PM Manila ·", "1d": "Dec 24 ·"}
        for (frame, picked), panel in panels.items():
            for svg in panel.find("svg"):
                with self.subTest(frame=frame, range=picked, svg=svg.attrs["class"]):
                    self.assertEqual(len(svg.find("line", cls="entry-l")), 1)
                    self.assertEqual(svg.find("line", cls="entry-l")[0].attrs["class"], "entry-l up")
                    self.assertEqual([text.text() for text in svg.find("text", cls="lvl")], ["Paper buy 60.36"])
                    marks = svg.find("polygon", cls="mark-buy")
                    self.assertEqual(len(marks), 1)
                    self.assertEqual(marks[0].find("title")[0].text(), "Paper buy at 60.36, Dec 24, 5:47 PM")
                    marker_x = float(marks[0].attrs["points"].split()[0].split(",")[0])
                    holder = [
                        g for g in svg.find("g", cls="candle") if g.find("title")[0].text().startswith(holding[frame])
                    ]
                    self.assertEqual(len(holder), 1)
                    self.assertAlmostEqual(marker_x, float(holder[0].find("line")[0].attrs["x1"]), delta=0.06)
                    # Price now is the latest daily close, 60.62, as the tag on the right.
                    self.assertEqual([text.text() for text in svg.find("text", cls="now-t")], ["60.62"])

    def test_an_entry_before_the_shown_candles_keeps_its_price_line_and_draws_no_marker(self):
        candles = server.normalize_btc_candles(json.loads(SOL_KLINES_1H), keep=744)[-24:]
        # Dec 22, 12:00 UTC, two days before the 24 hourly candles of Dec 24.
        before = {"price": Decimal("60.36"), "side": "BUY", "ms": 1797940800000}
        svg = server.dry_run_chart_svg(candles, before, Decimal("60.62"), False, "1D", "SOL-USDT", "1h")
        self.assertIn('class="entry-l up"', svg)
        self.assertIn("Paper buy 60.36", svg)
        self.assertNotIn("<polygon", svg)
        # A short entered at 09:47 UTC on Dec 24 is marked with the downward triangle.
        short = {"price": Decimal("60.36"), "side": "SELL", "ms": 1798105632833}
        svg = server.dry_run_chart_svg(candles, short, Decimal("60.62"), False, "1D", "SOL-USDT", "1h")
        self.assertIn('class="entry-l dn"', svg)
        self.assertEqual(len(re.findall(r'<polygon [^>]*class="mark mark-sell"', svg)), 1)

    @unittest.skipUnless(shutil.which("node"), "the chart script runs in Node.js")
    def test_choosing_a_timeframe_and_range_in_any_order_shows_that_view_and_a_reopen_starts_on_1h(self):
        page = self.page()
        table = page[page.index('<table class="sc-table sc-open">'):]
        tree = parse_tree(table[:table.index("</table>") + len("</table>")])
        scripts = [
            re.search(r"<script>(.*)</script>", whole, re.S).group(1)
            for whole in (server.OT_CHART_SCRIPT, server.OT_TOGGLE_SCRIPT)
        ]
        for whole in (server.OT_CHART_SCRIPT, server.OT_TOGGLE_SCRIPT):
            self.assertIn(whole, page)

        def run(clicks, storage=None):
            payload = {"tree": tree.as_json(), "scripts": scripts, "clicks": clicks, "storage": storage or {}}
            result = subprocess.run(
                ["node", "-e", OT_CHART_HARNESS], input=json.dumps(payload), capture_output=True,
                text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

        def frame_pill(key):
            return f'.ot-frames button[data-frame="{key}"]'

        def range_pill(key):
            return f'.ot-ranges button[data-range="{key}"]'

        # Every timeframe with every range, and each timeframe change keeping the range chosen.
        clicks, expected, picked = [], [self.expected_state("1h", "30d")], "30d"
        for frame, _label in (("4h", "4H"), ("1d", "Daily"), ("1h", "1H")):
            clicks.append(frame_pill(frame))
            expected.append(self.expected_state(frame, picked))
            for key in self.RANGES:
                clicks.append(range_pill(key))
                expected.append(self.expected_state(frame, key))
                picked = key
        self.assertEqual(run(clicks)["states"], expected)

        # Opening or closing the row puts the chart back on 1H and the default range.
        clicks = [
            frame_pill("4h"), range_pill("3d"), ".ot-toggle",
            frame_pill("1d"), range_pill("1d"), ".ot-toggle", ".ot-toggle",
        ]
        states = run(clicks)["states"]
        self.assertEqual(
            states,
            [
                self.expected_state("1h", "30d"),
                self.expected_state("4h", "30d"), self.expected_state("4h", "3d"),
                self.expected_state("1h", "30d", open_row=True),
                self.expected_state("1d", "30d", open_row=True), self.expected_state("1d", "1d", open_row=True),
                self.expected_state("1h", "30d", open_row=False),
                self.expected_state("1h", "30d", open_row=True),
            ],
        )

        # A range an earlier version saved in the browser, 90D or 1Y, changes nothing and is cleared.
        for stale in ("90d", "1y", "30d"):
            with self.subTest(stale=stale):
                answer = run([], {"dryRunChartRange": stale, "otherKey": "kept"})
                self.assertEqual(answer["states"], [self.expected_state("1h", "30d")])
                self.assertEqual(answer["storage"], {"otherKey": "kept"})

    def test_a_timeframe_without_candles_says_so_and_never_pads_candles(self):
        cases = {
            "1h and 4h down": ({"1h", "4h"}, {"1h": False, "4h": False, "1d": True}),
            "4h down": ({"4h"}, {"1h": True, "4h": False, "1d": True}),
            "daily down": ({"1d"}, {"1h": True, "4h": True, "1d": False}),
        }
        for case, (down, available) in cases.items():
            with self.subTest(case=case):
                server.reset_dry_run_candles_cache()
                chart = self.chart(self.page(FakeKlines(down=down)))
                panels = self.panels(chart)
                # The three timeframe pills stay, and the chart still opens on 1H.
                self.assertEqual(
                    [button.text() for button in chart.find("div", cls="ot-frames")[0].find("button")],
                    ["1H", "4H", "Daily"],
                )
                opens_on = ("1h", "30d") if available["1h"] else ("1h", None)
                self.assertEqual([key for key, panel in panels.items() if "hidden" not in panel.attrs], [opens_on])
                for frame, readable in available.items():
                    mine = {key: panel for key, panel in panels.items() if key[0] == frame}
                    if readable:
                        self.assertEqual(sorted(key[1] for key in mine), sorted(self.RANGES))
                        for panel in mine.values():
                            self.assertEqual(len(panel.find("svg")), 2)
                    else:
                        self.assertEqual(list(mine), [(frame, None)])
                        self.assertEqual(mine[(frame, None)].text(), "Chart unavailable right now")
                        self.assertEqual(mine[(frame, None)].find("svg"), [])

    def test_with_no_candles_at_all_the_chart_says_unavailable_and_offers_no_controls(self):
        chart = self.chart(self.page(FakeKlines(fail=True)))
        self.assertEqual(chart.text(), "SOL-USDT · 1HChart unavailable right now")
        self.assertEqual(chart.find("button"), [])
        self.assertEqual(chart.find("svg"), [])

    def test_intraday_candles_survive_a_failed_refresh_for_two_candles_while_daily_ones_stay(self):
        clock = [1000.0]
        with mock.patch.object(server.time, "monotonic", side_effect=lambda: clock[0]):
            with mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()):
                fresh = {key: server.load_dry_run_candles("SOL-USDT", key)["state"] for key in ("1d", "1h", "4h")}
            self.assertEqual(fresh, {"1d": "ok", "1h": "ok", "4h": "ok"})
            with mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines(fail=True)):
                # Past the ten-minute window but inside two hours: every set is the last good one.
                clock[0] = 1000.0 + 700
                kept = {key: server.load_dry_run_candles("SOL-USDT", key) for key in ("1d", "1h", "4h")}
                self.assertEqual({key: market["state"] for key, market in kept.items()}, fresh)
                self.assertEqual(len(kept["1h"]["candles"]), 72)
                # Two hours and a little on: hourly candles are too old to pass for the present.
                clock[0] = 1000.0 + 2 * 3600 + 300
                later = {key: server.load_dry_run_candles("SOL-USDT", key)["state"] for key in ("1d", "1h", "4h")}
                self.assertEqual(later, {"1d": "ok", "1h": "unavailable", "4h": "ok"})
                # Eight hours and a little on: four-hour candles go the same way; daily ones stay.
                clock[0] = 1000.0 + 8 * 3600 + 300
                later = {key: server.load_dry_run_candles("SOL-USDT", key)["state"] for key in ("1d", "1h", "4h")}
                self.assertEqual(later, {"1d": "ok", "1h": "unavailable", "4h": "unavailable"})

    def test_a_fetch_asks_for_and_keeps_the_newest_candles_of_its_timeframe(self):
        klines = FakeKlines()
        # Binance sends as many rows as `limit` names; the stand-in sends all it holds, so only a
        # fetch that keeps the newest `limit` rows returns the 24 and 6 asked for here.
        with mock.patch.object(server, "DRY_RUN_INTRADAY_LIMITS", {"1h": 24, "4h": 6}),                 mock.patch.object(server.urllib.request, "urlopen", side_effect=klines):
            hourly = server.fetch_dry_run_candles("SOLUSDT", "1h")
            four_hourly = server.fetch_dry_run_candles("SOLUSDT", "4h")
        self.assertEqual(
            [request.full_url.split("interval=")[1] for request in klines.requests], ["1h&limit=24", "4h&limit=6"]
        )
        self.assertEqual((len(hourly), hourly[0]["ts"], hourly[-1]["ts"]), (24, 1798070400000, 1798153200000))
        self.assertEqual((len(four_hourly), four_hourly[-1]["ts"]), (6, 1798142400000))

    def test_the_scanner_tab_chart_stays_daily_and_scanner_only_coins_get_no_1h_or_4h_fetch(self):
        files = dict(FakePracticeBox().files)
        files["scanner/v2"] = scanner_live_files("v2")
        klines = FakeKlines()
        with mock.patch.object(server.subprocess, "run", side_effect=FakePracticeBox(files=files)), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=klines), \
                mock.patch.object(server.time, "time", return_value=SCANNER_LIVE_READ_AT):
            snapshot = server.build_dry_runs()
        asked = {}
        for symbol, interval in klines.asks():
            asked.setdefault(symbol, []).append(interval)
        self.assertEqual(asked["SOLUSDT"], ["1d", "1h", "4h"])
        del asked["SOLUSDT"]
        self.assertEqual(
            asked,
            {symbol: ["1d"] for symbol in ("1000PEPEUSDT", "BNBUSDT", "ETHUSDT", "PUMPUSDT", "ZILUSDT", "SKYAIUSDT")},
        )
        page = server.scanner_page(snapshot).decode()
        rows = [row for row in re.findall(r'<tr class="ot-chart-row".*?</tr>', page, re.S) if "1000PEPE-USDT" in row]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIn('aria-label="1000PEPE-USDT daily chart"', row)
            self.assertNotIn("Chart timeframe", row)
            self.assertEqual(
                re.findall(r'<button type="button" data-range="(\w+)" aria-pressed="(\w+)">(\w+)</button>', row),
                [("30d", "true", "30D"), ("90d", "false", "90D"), ("1y", "false", "1Y")],
            )
        self.assertIn("Click a coin to open its daily chart.", visible_text(page))


class ServedPagesTest(unittest.TestCase):
    """HUD-124 bug fixes, found live after the 26 Dec revision: a backslash Python dropped made an
    inline script a syntax error on every page, and another dropped backslash served a control
    character in place of the open-trade coin's arrow. Rail captain's ask (27 Dec): the Bots, Dry
    Runs and Accounts icons are hidden on the Dashboard and show only on a Bots, Dry Runs or
    Accounts page, all three together there. Each page the rail, a tab or a Bots chip opens is
    rendered from the recorded readings and checked as served."""

    def setUp(self):
        server.reset_page_cache()
        server.reset_dry_run_candles_cache()
        self.addCleanup(server.reset_page_cache)
        self.addCleanup(server.reset_dry_run_candles_cache)

    def pages(self):
        """Every page the rail, a tab or a Bots chip opens, keyed by its address, with live open
        trades and the dashboard's recorded bots and accounts."""
        files = dict(FakePracticeBox().files)
        files["scanner/v2"] = scanner_live_files("v2")
        with mock.patch.object(server.subprocess, "run", side_effect=FakePracticeBox(files=files)), \
                mock.patch.object(server.urllib.request, "urlopen", side_effect=FakeKlines()), \
                mock.patch.object(server.time, "time", return_value=SCANNER_LIVE_READ_AT):
            snapshot = server.build_dry_runs()
        accounts = dashboard_accounts()
        pages = {"/": server.page(DASHBOARD_ROWS, accounts, dry_runs=snapshot)}
        for slug in TYPE_SLUGS:
            pages[f"/{slug}"] = server.type_page(slug, DASHBOARD_ROWS, "")
        pages[server.SCANNER_PATH] = server.scanner_page(snapshot)
        for run in server.DRY_RUNS:
            pages[f"/dry-runs/{run['slug']}"] = server.dry_run_page(run["slug"], snapshot)
        pages["/accounts"] = server.accounts_page(accounts, "")
        pages["/notes"] = server.notes_page()
        pages["/tasks"] = server.tasks_page()
        for path in (
            server.SPOT_SCANNER_PATH, server.LEFTOVERS_PATH, server.RUNS_PATH,
            server.PERP_SCANNER_PATH, server.PERP_POSITIONS_PATH,
        ):
            sent = []
            direct_handler(path, sent.append).do_GET()
            pages[path] = sent[0]
        # The open trades and their coin buttons are on the page, so its arrow style is served.
        self.assertIn('class="ot-toggle"', pages[server.SCANNER_PATH].decode())
        return pages

    @unittest.skipUnless(shutil.which("node"), "parsing the served scripts needs Node.js")
    def test_every_pages_inline_scripts_parse_as_javascript(self):
        scripts = []
        for path, payload in self.pages().items():
            found = re.findall(r"<script\b[^>]*>(.*?)</script>", payload.decode(), re.S)
            scripts += [[f"{path} script {n + 1}", body] for n, body in enumerate(found)]
        self.assertTrue(scripts)
        checker = (
            "const vm = require('vm');"
            "const out = [];"
            "for (const [name, body] of JSON.parse(require('fs').readFileSync(0, 'utf8'))) {"
            "  try { new vm.Script(body); } catch (e) { out.push(name + ': ' + e.name + ': ' + e.message); }"
            "}"
            "process.stdout.write(JSON.stringify(out));"
        )
        result = subprocess.run(
            ["node", "-e", checker], input=json.dumps(scripts), capture_output=True, text=True,
            encoding="utf-8", timeout=60,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [])

    def test_bots_dry_runs_and_accounts_show_in_the_rail_only_on_their_own_pages(self):
        for path, payload in self.pages().items():
            with self.subTest(page=path):
                shown = [item["label"] for item in parse_shell(payload).nav if not item["hidden"]]
                if path in ("/", "/notes", "/tasks"):
                    self.assertEqual(shown, ["Dashboard", "Notes", "Tasks"])
                else:
                    self.assertEqual(shown, ["Dashboard", "Bots", "Dry Runs", "Accounts", "Notes", "Tasks"])

    def test_served_pages_carry_no_control_characters(self):
        for path, payload in self.pages().items():
            with self.subTest(page=path):
                text = payload.decode()
                self.assertEqual(re.findall(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", text), [])


if __name__ == "__main__":
    unittest.main()
