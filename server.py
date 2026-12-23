#!/usr/bin/env python3
"""Private read-only list of Hummingbot containers.

Listens on 127.0.0.1 only. Reads the API password and the bridge's client password in
memory and never writes either.
GET requests only. No start, stop, or trade actions.
"""

from __future__ import annotations

import base64
import html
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
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8091
API_BASE = "http://127.0.0.1:8000"
DOCKER = "/usr/bin/docker"
LABELS_PATH = Path("/var/lib/openbot/bot-labels.yml")
# Account labels are a separate schema-1 file maintained by labelctl.py; the page only reads it.
ACCOUNT_LABELS_PATH = Path("/var/lib/openbot/account-labels/labels.yml")
WALLET_BALANCES_PATH = ACCOUNT_LABELS_PATH.with_name("wallet-balances.json")
HIDE = {"hummingbot-api", "hummingbot-postgres", "hummingbot-broker"}
ORDER = ["hb1", "hb2", "hb3", "hb4", "hummingbot"]
PHASES = {"Initial Connector Test", "Live Run Test", "Production Run", "Unlabeled"}
STYLE_CANONICAL = {
    "market making": "Market making",
    "xemm": "XEMM",
    "spot xemm": "Spot XEMM",
    "perps xemm": "Perps XEMM",
    "arbitrage": "Arbitrage",
    "directional": "Directional",
    "perps directional": "Perps Directional",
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
CONNECTOR_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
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


def label_for(name: str, labels: dict[str, dict[str, str]]) -> tuple[str, str]:
    item = labels.get(name) or {}
    phase = item.get("phase") if item.get("phase") in PHASES else "Unlabeled"
    style = item.get("style") if item.get("style") in STYLES else "Unlabeled"
    return phase or "Unlabeled", style or "Unlabeled"


def bot_type(style: object) -> str:
    """One of BOT_TYPES' slugs, or unlabeled for anything outside the five types."""
    key = " ".join(str(style or "").strip().lower().split())
    return TYPE_STYLE_MATCH.get(key, UNLABELED_SLUG)


def rows_for_type(rows: list[dict], slug: str) -> list[dict]:
    return [row for row in rows if bot_type(row.get("style")) == slug]


def pnl_sum(rows: list[dict]) -> tuple[Decimal, int]:
    """Latest-run P&L for these bots, plus how many runs had no P&L read.

    A bot with no run and no fills adds nothing; a run whose review left P&L null,
    or whose trading numbers could not be read, is skipped and counted.
    """
    total = Decimal(0)
    skipped = 0
    for row in rows:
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
    """spot or perps from the connector id; `_perpetual` is perps, everything else is spot."""
    return "perps" if (connector or "").endswith("_perpetual") else "spot"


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
    """Email then wallet, each an identity line; wallet carries its valid full address.

    With sub_name_line, a sub account with no email shows its name where the email would be.
    """
    entries: list[tuple[str, str, str]] = []
    email = str(label.get("email") or "").strip()
    if email:
        entries.append(("email", email, ""))
    elif sub_name_line and (name := sub_account_name(label)):
        entries.append(("name", name, ""))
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
    token = connector.split("_", 1)[0]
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
        if prefix is not None and CONNECTOR_RE.fullmatch(value):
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


def active_script(root: Path | None) -> tuple[str, list[tuple[str, str]]]:
    if root is None:
        return "", []
    scripts = root / "conf" / "scripts"
    logs = root / "logs"
    if not scripts.is_dir():
        return "", []
    files = {path.name: path for path in scripts.glob("*.yml") if ".bak" not in path.name}
    chosen = None
    newest = None
    if logs.is_dir():
        ordered = sorted(logs.glob("logs_*.log"), key=lambda path: path.stat().st_mtime, reverse=True)
        # One-off checks (scripts named *_once.py, such as a position read or a close)
        # run between strategy runs on the same bot. The card describes the bot's
        # strategy, so they are passed over unless nothing else has run.
        for log in ordered:
            candidate = log.name[len("logs_") : -len(".log")] + ".yml"
            if candidate not in files:
                continue
            newest = newest or files[candidate]
            if not one_off(files[candidate]):
                chosen = files[candidate]
                break
    chosen = chosen or newest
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
        fills = connection.execute(
            "SELECT timestamp, market, base_asset, quote_asset, trade_type, price, amount,"
            " COALESCE(trade_fee_in_quote, 0) FROM TradeFill ORDER BY timestamp"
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
        "fills": fills,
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


def trading_summary(root: Path | None, settings: str) -> dict:
    """The numbers for one card, or a state that keeps the rest of the page loading."""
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


def live_run(root: Path, end_ms: int) -> dict | None:
    """Fills recorded after the newest reviewed run ended, or None when there are none.

    Every trade file in the container's data folder counts, close-outs included, chosen
    by time and not by whether its settings file is still in conf/scripts. end_utc is
    written to the second, so a fill inside that second belongs to the reviewed run.
    One-off connector-test files (*_once.sqlite) are left out: a test order is not a run.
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
            live = live_run(root, latest["end"])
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


def unit_price_usdt(symbol: str, fill_prices: dict[str, Decimal]) -> Decimal | None:
    """USDT price of one unit: stables at $1, otherwise a price from the given map.

    The map is filled from bot fills first, then the local Hummingbot API market rates
    for anything still missing. An asset with no entry has no price here and is left out
    of USDT totals and the pie so the card can say so instead of guessing.
    """
    key = normalize_asset(symbol)
    if not key:
        return None
    if key in PAR_QUOTES:
        return Decimal(1)
    return fill_prices.get(key)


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
    """USDT unit prices from the local Hummingbot API for assets with no bot fill.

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


def value_account_assets(
    assets: list[tuple[str, str]], fill_prices: dict[str, Decimal]
) -> dict:
    """USDT values for one account's non-zero balances.

    The card total sums every priced asset, including those under $1. The pie and legend
    keep only slices of at least DUST_USDT. Unpriced assets are listed but left out of
    both the total and the chart.
    """
    priced: list[dict] = []
    unpriced: list[tuple[str, str]] = []
    for symbol, amount_text in assets:
        try:
            amount = Decimal(amount_text)
        except Exception:
            unpriced.append((symbol, amount_text))
            continue
        unit = unit_price_usdt(symbol, fill_prices)
        if unit is None:
            unpriced.append((symbol, amount_text))
            continue
        usdt = amount * unit
        priced.append(
            {
                "symbol": symbol,
                "amount": amount_text,
                "usdt": usdt,
                "unit": unit,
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


def trading_strip(trading: dict | None) -> str:
    trading = trading or {}
    state = trading.get("state") or "empty"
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
            + all_runs(trading.get("previous") or [])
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
        + all_runs(trading.get("previous") or [])
        + "</section>"
    )


def strategy_note(name: str) -> str:
    result = subprocess.run(
        [DOCKER, "top", name, "-eo", "pid,cmd"],
        text=True,
        capture_output=True,
        timeout=15,
    )
    if result.returncode != 0:
        return ""
    commands = result.stdout.lower()
    if any(token in commands for token in ("hummingbot.cli", "hummingbot_quickstart", "bin/hbot")):
        return ""
    if "sleep infinity" in commands:
        return "bot program not started"
    return ""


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
        script, legs = active_script(root)
        note = strategy_note(name)
        settings = settings_name(script)
        trading = run_trading(root, name, settings, summaries) or trading_summary(root, settings)
        return {
            "bot": name,
            "running": short(item.get("status")) or "unknown",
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

    workers = min(8, max(1, len(visible)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(one_row, visible))
    rows.extend(extra_bot_runs({row["bot"] for row in rows}))

    def attach_balances(row: dict) -> dict:
        if not row["wallet"]:
            row["wallet"] = wallet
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
    Each row also carries a USDT valuation from stables at $1, bot fill prices, and
    local market rates for anything still missing (so vault holdings like BTC join the
    card and page totals when priced above dust). Containers are read in parallel;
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
    fill_prices = collect_fill_prices(names)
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
    needed: set[str] = set()
    for row in rows:
        for symbol, _amount in row.get("assets") or []:
            key = normalize_asset(symbol)
            if key and key not in PAR_QUOTES and key not in fill_prices:
                needed.add(key)
    # Fills win when both sources have a price; market rates only fill the gaps.
    prices = dict(collect_market_prices(needed))
    prices.update(fill_prices)
    for row in rows:
        row["valuation"] = value_account_assets(row.get("assets") or [], prices)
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
.pill { display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.pill::before { content: ""; width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
.pill.ok { color: var(--ok); background: var(--ok-bg); }
.pill.wait { color: var(--wait); background: var(--wait-bg); }
.pill.other { color: var(--muted); background: var(--line); }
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
.trade-nums { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 5px; margin: 0; }
.trade-nums div { background: var(--bg); border: 1px solid var(--line); border-radius: 10px; padding: 6px 6px 7px; min-width: 0; }
.trade-nums dt { font: 600 10px/1.2 system-ui, sans-serif; letter-spacing: .05em; text-transform: uppercase; color: var(--muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.trade-nums dd { margin: 3px 0 0; font: 600 15px/1.2 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.trade-nums div:last-child dd { font-size: 13.5px; line-height: 1.25; min-height: 1.25em; }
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
.dash-tile .tb-split { margin: 8px 0 0; font-size: 12.5px; color: var(--soft); }
.pnl-heading {
  margin: 0 0 10px; font: 600 12px/1.2 system-ui, sans-serif; letter-spacing: .08em;
  text-transform: uppercase; color: var(--muted);
}
.pnl-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr)); gap: 12px; }
.pnl-tile {
  --acc: var(--unl); display: flex; flex-direction: column; gap: 6px; min-height: 116px;
  padding: 14px 14px 12px; background: var(--card); border: 1px solid var(--line);
  border-left: 4px solid var(--acc); border-radius: 12px; box-shadow: var(--shadow);
  color: inherit; text-decoration: none;
}
.pnl-tile[data-type="perps-xemm"], .pnl-tile[data-type="spot-xemm"] { --acc: var(--xemm); }
.pnl-tile[data-type="arbitrage"] { --acc: var(--arb); }
.pnl-tile[data-type="market-making"] { --acc: var(--mm); }
.pnl-tile[data-type="perps-directional"] { --acc: var(--dir); }
.pnl-tile:hover { border-color: var(--muted); border-left-color: var(--acc); }
.pnl-name { font-size: 13.5px; font-weight: 650; color: var(--ink); }
.pnl-value { font: 600 22px/1.15 system-ui, sans-serif; font-variant-numeric: tabular-nums; color: var(--ink); }
.pnl-value.pos { color: var(--ok); }
.pnl-value.neg { color: var(--bad); }
.pnl-value.none { color: var(--muted); }
.pnl-meta, .pnl-note { font-size: 12px; color: var(--muted); }
.unlabeled-strip {
  display: flex; align-items: center; justify-content: space-between; gap: 14px;
  margin-top: 18px; padding: 12px 16px; border: 1px dashed var(--line);
  border-radius: 12px; color: var(--soft); text-decoration: none; font-size: 13.5px;
}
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
  .main { padding: 20px 16px 32px; max-width: none; }
  .total-balance { max-width: none; }
}
@media (max-width: 520px) {
  h1 { font-size: 25px; }
  .head { margin-bottom: 18px; }
  .stats div { min-width: 84px; padding: 8px 12px 9px; }
  .stats dd { font-size: 25px; }
  .total-balance .tb-value { font-size: 30px; }
  .acct-total { font-size: 24px; }
  .card, .acct-card { min-height: 0; }
  .standby { padding: 16px; }
  /* Four tiles stay readable on a single-column card; Duration is not clipped. */
  .trade-nums { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; }
  .trade-nums div { padding: 7px 9px 8px; }
  .trade-nums dt { font-size: 10.5px; }
  .trade-nums dd { font-size: 17px; }
  .trade-nums div:last-child dd { font-size: 15px; }
  .all-runs table { min-width: max-content; width: 100%; font-size: 11.5px; }
  .all-runs th, .all-runs td { padding: 5px 0 5px 6px; }
  .all-runs small { font-size: 10.5px; }
  /* Duration stays under the run label; its column needs more width than a phone card. */
  .all-runs th:nth-child(6), .all-runs td:nth-child(6) { display: none; }
  .all-runs .dur-note { display: inline; }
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
        return "ok", "Running"
    return "other", running


def card_title(style: str) -> tuple[str, str]:
    """A card with no style label says so instead of falling back to the container
    name, which every card already shows in its footer, so the title never means two things."""
    if not style or style == "Unlabeled":
        return "unl-title", "Trade style not labeled"
    return "", style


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
        f'<span class="pill {pill_class}">{html.escape(pill_text)}</span></div></div>',
        '<section class="phase"><h3>Phase</h3>',
        f'<ol class="track" data-at="{step}"><li>Connector test</li><li>Live run</li><li>Production</li></ol>',
    ]
    if step == 0:
        parts.append('<p class="unl">Phase not labeled</p>')
    parts.append("</section>")
    parts.append(trading_strip(row.get("trading")))
    legs = row.get("legs") or []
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
        "<p>Running, but no script, venue, pair or venue account was found.</p>"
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
    # Wallet mark for Accounts.
    return (
        '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
        '<rect x="3" y="6.5" width="18" height="12" rx="2.5"/>'
        '<path d="M3 10h18"/>'
        '<circle cx="16.5" cy="14.5" r="1.2" fill="currentColor" stroke="none"/>'
        "</svg>"
    )


def rail_nav(current: str) -> str:
    """Left rail (top bar on a phone): Dashboard, Bots and Accounts as large icons."""
    items = (
        ("dashboard", "/", "Dashboard"),
        ("bots", "/perps-xemm", "Bots"),
        ("accounts", "/accounts", "Accounts"),
    )
    links = []
    for key, href, label in items:
        current_attr = ' aria-current="page"' if key == current else ""
        safe = html.escape(label)
        links.append(
            f'<a href="{href}" aria-label="{safe}" title="{safe}"{current_attr}>'
            f"{rail_icon(key)}</a>"
        )
    return f'<nav class="rail" aria-label="Main">{"".join(links)}</nav>'


def type_tabs(current_slug: str) -> str:
    """Named tabs for the five bot types, shown above every Bots page."""
    links = []
    for slug, name in BOT_TYPES:
        current_attr = ' aria-current="page"' if slug == current_slug else ""
        safe = html.escape(name)
        links.append(
            f'<a href="/{slug}" aria-label="{safe}"{current_attr}>{safe}</a>'
        )
    return f'<nav class="type-tabs" aria-label="Bot types">{"".join(links)}</nav>'


def document(title: str, current: str, main: str, tabs: str = "") -> bytes:
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="600">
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
    return page.encode()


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


def dashboard_body(
    rows: list[dict],
    accounts: list[dict] | None,
    problem: str = "",
    accounts_problem: str = "",
    built_at: float | None = None,
) -> str:
    """Stats only: account balances, bot counts and one P&L tile per bot type."""
    with_data = [row for row in rows if not on_standby(row)]
    standby = [row for row in rows if on_standby(row)]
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
    body.append(
        '<dl class="stats">'
        f"<div><dt>Running</dt><dd>{len(rows)}</dd></div>"
        f'<div class="s-ok"><dt>With data</dt><dd>{len(with_data)}</dd></div>'
        f'<div class="s-idle"><dt>On standby</dt><dd>{len(standby)}</dd></div>'
        "</dl>"
    )

    accounts_ready = accounts is not None and not accounts_problem
    if accounts_ready:
        grand, counts, totals = account_totals(accounts or [])
        total_value = money(grand)
        count_value = str(len(accounts or []))
        total_splits = (
            f'<p class="tb-split">Spot {html.escape(money(totals["spot"]))}'
            f' &middot; Perps {html.escape(money(totals["perps"]))}</p>'
            f'<p class="tb-split">Vault {html.escape(money(totals["vault"]))}</p>'
        )
        count_splits = (
            f'<p class="tb-split">{counts["spot"]} spot &middot; {counts["perps"]} perps</p>'
            f'<p class="tb-split">{counts["vault"]} vault</p>'
        )
    else:
        placeholder = "Unavailable" if accounts_problem else "Loading"
        total_value = count_value = placeholder
        total_splits = count_splits = ""
    if accounts_problem:
        body.append(f"<p class='problem'>{html.escape(accounts_problem)}</p>")
    body.append(
        '<div class="dash-cards">'
        '<section class="dash-tile" aria-label="Total balance">'
        '<p class="tb-label">Total Balance</p>'
        f'<p class="tb-value">{html.escape(total_value)}</p>{total_splits}</section>'
        '<section class="dash-tile" aria-label="Accounts">'
        '<p class="tb-label">Accounts</p>'
        f'<p class="tb-value">{html.escape(count_value)}</p>{count_splits}</section>'
        "</div>"
    )

    body.append(
        '<section class="pnl-section" aria-label="P&amp;L by bot type">'
        '<h2 class="pnl-heading">P&amp;L by bot type</h2><div class="pnl-grid">'
    )
    for slug, name in BOT_TYPES:
        type_rows = rows_for_type(rows, slug)
        total, skipped = pnl_sum(type_rows)
        if type_rows:
            value = html.escape(money(total, signed=True))
            tone = "pos" if total > 0 else "neg" if total < 0 else ""
            meta = bot_count_text(len(type_rows))
        else:
            value = "&mdash;"
            tone = "none"
            meta = "No bots yet"
        tone_attr = f' class="pnl-value {tone}"' if tone else ' class="pnl-value"'
        skip_html = (
            f'<span class="pnl-note">{html.escape(skipped_note(skipped))}</span>'
            if skipped else ""
        )
        body.append(
            f'<a class="pnl-tile" href="/{slug}" data-type="{slug}">'
            f'<span class="pnl-name">{html.escape(name)}</span>'
            f"<span{tone_attr}>{value}</span>"
            f'<span class="pnl-meta">{html.escape(meta)}</span>{skip_html}</a>'
        )
    body.append("</div></section>")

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
    return "".join(body)


def page(
    rows: list[dict],
    accounts: list[dict] | None,
    problem: str = "",
    accounts_problem: str = "",
    built_at: float | None = None,
) -> bytes:
    """Dashboard (default): stat tiles only, inside the shared shell and left rail."""
    return document(
        "Dashboard · Hummingbot",
        "dashboard",
        dashboard_body(rows, accounts, problem=problem, accounts_problem=accounts_problem, built_at=built_at),
    )


def type_body(slug: str, rows: list[dict], problem: str = "", built_at: float | None = None) -> str:
    name = BOT_TYPE_NAMES.get(slug, UNLABELED_NAME)
    type_rows = rows_for_type(rows, slug)
    cards = [row for row in type_rows if not on_standby(row)]
    standby = [row for row in type_rows if on_standby(row)]
    total, skipped = pnl_sum(type_rows)
    wallet = next((row.get("wallet") or "" for row in rows if row.get("wallet")), "")
    if type_rows:
        summary = f"{bot_count_text(len(type_rows))} &middot; P&amp;L {html.escape(money(total, signed=True))}"
    else:
        summary = "0 bots &middot; P&amp;L &mdash;"
    body = [f'<header class="head"><div><h1>{html.escape(name)}</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    body.append(f'<p class="type-summary">{summary}</p>')
    if skipped:
        body.append(f'<p class="type-skip">{html.escape(skipped_note(skipped))}</p>')
    age = data_age_caption(built_at)
    if age:
        body.append(f'<p class="acct">{html.escape(age)}</p>')
    if rows and wallet:
        body.append(f'<p class="acct">{html.escape(wallet)}</p>')
    body.append("</div></header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    if not type_rows and not problem:
        labels_file = LABELS_PATH.as_posix()
        if slug == UNLABELED_SLUG:
            message = f"No bot is untyped. Set a container's style in {labels_file}."
        else:
            message = f"No bot carries this type. Set a container's style in {labels_file}."
        body.append(f'<p class="empty-type">{html.escape(message)}</p>')
    if cards:
        body.append('<div class="grid">' + "".join(bot_card(row) for row in cards) + "</div>")
    if standby:
        body.append(standby_card(standby))
    return "".join(body)


def type_page(slug: str, rows: list[dict], problem: str = "", built_at: float | None = None) -> bytes:
    """One bot type's page (or the Unlabeled list), with today's bot cards unchanged."""
    name = BOT_TYPE_NAMES.get(slug, UNLABELED_NAME)
    return document(
        f"{name} · Hummingbot",
        "bots",
        type_body(slug, rows, problem=problem, built_at=built_at),
        tabs=type_tabs(slug),
    )


def account_valuation(row: dict) -> dict:
    """Valuation already attached by build_accounts, or stables-only when fixtures omit prices."""
    existing = row.get("valuation")
    if isinstance(existing, dict) and "total" in existing:
        return existing
    return value_account_assets(row.get("assets") or [], {})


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
    age = data_age_caption(built_at)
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


def reset_page_cache() -> None:
    """Clear page snapshots and in-flight flags (tests)."""
    with PAGE_CACHE_LOCK:
        for kind in PAGE_STATE:
            PAGE_STATE[kind] = {
                "rows": None,
                "accounts": None,
                "problem": "",
                "built_at": None,
                "building": False,
            }


def _run_page_refresh(kind: str) -> None:
    """Rebuild one page snapshot off the request path."""
    try:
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


def serve_dashboard() -> bytes:
    """Last known Dashboard HTML at once; a visit schedules both snapshots' refreshes."""
    schedule_page_refresh("dashboard")
    schedule_page_refresh("accounts")
    with PAGE_CACHE_LOCK:
        rows = PAGE_STATE["dashboard"]["rows"]
        problem = PAGE_STATE["dashboard"]["problem"]
        built_at = PAGE_STATE["dashboard"]["built_at"]
        accounts = PAGE_STATE["accounts"]["accounts"]
        accounts_problem = PAGE_STATE["accounts"]["problem"]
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
    return type_page(slug, rows or [], problem, built_at=built_at)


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


TYPE_PATHS = {"/" + slug: slug for slug, _name in BOT_TYPES}
TYPE_PATHS["/" + UNLABELED_SLUG] = UNLABELED_SLUG


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html", "/dashboard"}:
            self._send_html(serve_dashboard())
            return
        if path == "/accounts":
            self._send_html(serve_accounts())
            return
        if path in TYPE_PATHS:
            self._send_html(serve_type(TYPE_PATHS[path]))
            return
        self.send_error(404)

    def _send_html(self, payload: bytes) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def do_POST(self):
        self.send_error(405)

    def do_PUT(self):
        self.send_error(405)

    def do_DELETE(self):
        self.send_error(405)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def log_message(self, fmt, *args):
        message = fmt % args
        if any(word in message.lower() for word in SECRET_WORDS):
            return
        super().log_message("%s", message[:200])


def main() -> None:
    if HOST != "127.0.0.1":
        raise SystemExit("This page must stay on localhost.")
    # Warm both snapshots so the first browser hit is already served from memory.
    schedule_page_refresh("dashboard", force=True)
    schedule_page_refresh("accounts", force=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"listening http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
