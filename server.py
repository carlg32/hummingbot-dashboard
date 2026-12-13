#!/usr/bin/env python3
"""Private read-only list of Hummingbot containers.

Listens on 127.0.0.1 only. Reads the API password in memory and never writes it.
GET requests only. No start, stop, or trade actions.
"""

from __future__ import annotations

import base64
import html
import json
import re
import subprocess
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8091
API_BASE = "http://127.0.0.1:8000"
DOCKER = "/usr/bin/docker"
LABELS_PATH = Path("/var/lib/openbot/bot-labels.yml")
HIDE = {"hummingbot-api", "hummingbot-postgres", "hummingbot-broker"}
ORDER = ["hb1", "hb2", "hb3", "hb4", "hummingbot"]
PHASES = {"Initial Connector Test", "Live Run Test", "Production Run", "Unlabeled"}
STYLES = {"Market making", "XEMM", "Spot XEMM", "Perps XEMM", "Arbitrage", "Directional", "Unlabeled"}
VENUE_NAMES = {
    "grvt": "GRVT",
    "lighter": "Lighter",
    "binance": "Binance",
    "hyperliquid": "Hyperliquid",
    "dydx": "dYdX",
    "evedex": "Evedex",
    "derive": "Derive",
}
PAIR_RE = re.compile(r"^[A-Z0-9]{2,15}-[A-Z0-9]{2,15}$")
CONNECTOR_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
SECRET_WORDS = ("password", "secret", "api_key", "private", "token", "credential", "passphrase")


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
        elif key == "style" and value in STYLES:
            labels[current]["style"] = value
    return labels


def label_for(name: str, labels: dict[str, dict[str, str]]) -> tuple[str, str]:
    item = labels.get(name) or {}
    phase = item.get("phase") if item.get("phase") in PHASES else "Unlabeled"
    style = item.get("style") if item.get("style") in STYLES else "Unlabeled"
    return phase or "Unlabeled", style or "Unlabeled"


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
    wallet = wallet_text()
    rows = []
    visible = []
    for item in containers:
        if not isinstance(item, dict):
            continue
        name = short(item.get("name"))
        if not name or name in HIDE:
            continue
        visible.append(item)
    visible.sort(key=lambda item: (0, ORDER.index(item["name"])) if item.get("name") in ORDER else (1, item.get("name") or ""))
    for item in visible:
        name = short(item.get("name"))
        phase, style = label_for(name, labels)
        script, legs = active_script(instance_root(name))
        note = strategy_note(name)
        rows.append(
            {
                "bot": name,
                "running": short(item.get("status")) or "unknown",
                "phase": phase,
                "style": style,
                "legs": [
                    {"venue": venue_name(connector) if connector else "", "account": connector, "pair": pair}
                    for connector, pair in legs
                ],
                "wallet": wallet,
                "script": script,
                "note": note,
            }
        )
    rows.extend(extra_bot_runs({row["bot"] for row in rows}))
    for row in rows:
        if not row["wallet"]:
            row["wallet"] = wallet
    return rows, ""


STYLE_CLASS = {
    "XEMM": "xemm", "Spot XEMM": "xemm", "Perps XEMM": "xemm",
    "Market making": "mm", "Arbitrage": "arb", "Directional": "dir",
}
PHASE_STEP = {"Initial Connector Test": 1, "Live Run Test": 2, "Production Run": 3}
PAGE_STYLE = """
:root {
  --bg: #121417; --card: #1b1e23; --line: #2c3139; --ink: #ece9e2;
  --muted: #9d978d; --soft: #b9b3a8; --ok: #4cc38a; --ok-bg: #173327;
  --wait: #e8ae4a; --wait-bg: #3a2c12; --idle: #6f6a63;
  --xemm: #3fb8ae; --mm: #8d9cf2; --arb: #e3a04a; --dir: #ec7a90; --unl: #8f8a82;
  --shadow: 0 1px 2px rgba(0,0,0,.4), 0 8px 24px rgba(0,0,0,.22);
}
* { box-sizing: border-box; }
html { background: var(--bg); }
body {
  margin: 0 auto; padding: 32px 28px 44px; max-width: 1180px;
  font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  color: var(--ink); background: var(--bg);
}
h1 { font: 30px/1.1 Georgia, "Times New Roman", serif; margin: 0 0 8px; }
p { margin: 0; color: var(--soft); font-size: 14px; }
.problem { color: #ec7a90; margin-bottom: 18px; }
.head { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 18px; margin-bottom: 24px; }
.acct { margin-top: 7px; color: var(--muted); font-size: 13px; }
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
.unl { margin-top: 7px; text-align: center; font-size: 12px; color: var(--muted); }
.markets table { width: 100%; border-collapse: separate; border-spacing: 0 8px; margin: -8px 0; }
.markets th { padding: 8px 11px 0 0; text-align: left; vertical-align: bottom; font: 600 11px/1.2 system-ui, sans-serif; letter-spacing: .07em; text-transform: uppercase; color: var(--muted); }
.markets th + th { padding-left: 12px; }
.markets td { --edge: color-mix(in srgb, var(--acc) 35%, var(--line)); padding: 8px 11px; vertical-align: middle; background: color-mix(in srgb, var(--acc) 7%, var(--card)); border-top: 1px solid var(--edge); border-bottom: 1px solid var(--edge); }
.markets td:first-child { border-left: 1px solid var(--edge); border-radius: 10px 0 0 10px; overflow-wrap: anywhere; }
.markets td:last-child { width: 1%; padding-left: 12px; border-right: 1px solid var(--edge); border-radius: 0 10px 10px 0; white-space: nowrap; }
.markets b { display: block; font-size: 15.5px; font-weight: 650; color: var(--ink); }
.markets code, .foot code { display: block; font: 11.5px/1.45 ui-monospace, "Cascadia Mono", Consolas, monospace; color: var(--soft); overflow-wrap: anywhere; }
.pair { display: inline-block; padding: 4px 9px; border: 1px solid var(--line); border-radius: 999px; background: var(--bg); color: var(--ink); font: 600 13px/1 ui-monospace, "Cascadia Mono", Consolas, monospace; }
.foot { display: flex; flex-direction: column; gap: 12px; margin-top: auto; padding-top: 12px; border-top: 1px solid var(--line); }
.foot .ctr code { font-size: 13.5px; font-weight: 600; color: var(--ink); }
.standby { margin-top: 16px; padding: 18px 20px 20px; background: var(--card); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
.sb-head { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; }
.sb-head h2 { margin: 0; font: 20px/1.15 Georgia, serif; }
.count { display: inline-flex; align-items: center; justify-content: center; min-width: 28px; height: 24px; padding: 0 8px; border-radius: 999px; background: var(--line); color: var(--ink); font: 600 13px/1 system-ui, sans-serif; }
.standby p { margin-bottom: 14px; }
.standby ul { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 8px 18px; margin: 0; padding: 0; list-style: none; }
.standby li { padding: 6px 0; border-bottom: 1px dashed var(--line); color: var(--ink); font-size: 14px; overflow-wrap: anywhere; }
@media (max-width: 520px) {
  body { padding: 20px 16px 32px; }
  h1 { font-size: 25px; }
  .head { margin-bottom: 18px; }
  .stats div { min-width: 84px; padding: 8px 12px 9px; }
  .stats dd { font-size: 25px; }
  .card { min-height: 0; }
  .standby { padding: 16px; }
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
            parts.append(f"<tr><td><b>{venue}</b>")
            if account:
                parts.append(f"<code>{html.escape(account)}</code>")
            parts.append("</td><td>")
            if pair:
                parts.append(f'<span class="pair">{html.escape(pair)}</span>')
            parts.append("</td></tr>")
        parts.append("</tbody></table></section>")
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


def page(rows: list[dict], problem: str) -> bytes:
    cards = [row for row in rows if not on_standby(row)]
    standby = [row for row in rows if on_standby(row)]
    wallet = next((row.get("wallet") or "" for row in rows if row.get("wallet")), "")
    body = ['<header class="head"><div><h1>Hummingbot bots</h1>']
    body.append("<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>")
    if rows and wallet:
        body.append(f'<p class="acct">{html.escape(wallet)}</p>')
    body.append("</div>")
    if rows:
        body.append(
            '<dl class="stats">'
            f"<div><dt>Running</dt><dd>{len(rows)}</dd></div>"
            f'<div class="s-ok"><dt>With data</dt><dd>{len(cards)}</dd></div>'
            f'<div class="s-idle"><dt>On standby</dt><dd>{len(standby)}</dd></div>'
            "</dl>"
        )
    body.append("</header>")
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    if not rows and not problem:
        body.append("<p>No bot containers are running.</p>")
    if rows:
        if cards:
            body.append('<div class="grid">' + "".join(bot_card(row) for row in cards) + "</div>")
        if standby:
            body.append(standby_card(standby))
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="600">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hummingbot bots</title>
<style>{PAGE_STYLE}</style>
</head>
<body>
{''.join(body)}
</body>
</html>
"""
    return document.encode()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?", 1)[0] not in {"/", "/index.html"}:
            self.send_error(404)
            return
        try:
            rows, _note = build_rows()
            payload = page(rows, "")
            status = 200
        except Exception as exc:
            payload = page([], "The list could not be loaded.")
            status = 200
            self.log_error("list failed: %s", type(exc).__name__)
        self.send_response(status)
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
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"listening http://{HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
