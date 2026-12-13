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
STYLES = {"Market making", "XEMM", "Arbitrage", "Directional", "Unlabeled"}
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


def collect_markets(conf: Path, script_path: Path, seen: set[Path] | None = None) -> tuple[list[str], list[str], str]:
    seen = seen or set()
    if script_path in seen or not script_path.is_file():
        return [], [], ""
    seen.add(script_path)
    scalars, lists = simple_yaml(script_path)
    connectors: list[str] = []
    pairs: list[str] = []
    for key, value in scalars.items():
        if key == "connector_name" or key.endswith("_connector"):
            if CONNECTOR_RE.fullmatch(value):
                connectors.append(value)
        if key == "trading_pair" or key.endswith("_trading_pair"):
            if PAIR_RE.fullmatch(value):
                pairs.append(value)
    script_name = scalars.get("script_file_name", "")
    if script_name and (secretish(script_name) or "/" in script_name or ".." in script_name):
        script_name = ""
    for item in lists.get("controllers_config", []):
        if not item.endswith((".yml", ".yaml")):
            continue
        child = conf / "controllers" / Path(item).name
        child_connectors, child_pairs, _child_script = collect_markets(conf, child, seen)
        connectors.extend(child_connectors)
        pairs.extend(child_pairs)
    return connectors, pairs, script_name


def unique(items: list[str]) -> list[str]:
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def active_script(root: Path | None) -> tuple[str, list[str], list[str]]:
    if root is None:
        return "", [], []
    scripts = root / "conf" / "scripts"
    logs = root / "logs"
    if not scripts.is_dir():
        return "", [], []
    files = {path.name: path for path in scripts.glob("*.yml") if ".bak" not in path.name}
    chosen = None
    if logs.is_dir():
        ordered = sorted(logs.glob("logs_*.log"), key=lambda path: path.stat().st_mtime, reverse=True)
        for log in ordered:
            candidate = log.name[len("logs_") : -len(".log")] + ".yml"
            if candidate in files:
                chosen = files[candidate]
                break
    if chosen is None:
        return "", [], []
    connectors, pairs, script_name = collect_markets(root / "conf", chosen)
    shown = script_name or chosen.name
    if script_name and script_name != chosen.name:
        shown = f"{script_name} ({chosen.name})"
    return shown, unique(connectors), unique(pairs)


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


def extra_bot_runs(existing: set[str]) -> list[dict[str, str]]:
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
                "venues": "",
                "pairs": "",
                "accounts": "",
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


def build_rows() -> tuple[list[dict[str, str]], str]:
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
        script, connectors, pairs = active_script(instance_root(name))
        note = strategy_note(name)
        rows.append(
            {
                "bot": name,
                "running": short(item.get("status")) or "unknown",
                "phase": phase,
                "style": style,
                "venues": ", ".join(venue_name(item) for item in connectors),
                "pairs": ", ".join(pairs),
                "accounts": ", ".join(connectors),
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


def page(rows: list[dict[str, str]], problem: str) -> bytes:
    columns = [
        ("bot", "Bot"),
        ("running", "Running"),
        ("phase", "Phase"),
        ("style", "Style"),
        ("venues", "Venues"),
        ("pairs", "Pairs"),
        ("accounts", "Venue accounts"),
        ("wallet", "Wallet"),
        ("script", "Script"),
    ]
    body = []
    if problem:
        body.append(f"<p class='problem'>{html.escape(problem)}</p>")
    if not rows and not problem:
        body.append("<p>No bot containers are running.</p>")
    if rows:
        head = "".join(f"<th>{html.escape(title)}</th>" for _key, title in columns)
        rendered = []
        for row in rows:
            cells = []
            for key, _title in columns:
                value = html.escape(row.get(key) or "—")
                if key == "running" and row.get("note"):
                    value += f"<br><span class='note'>{html.escape(row['note'])}</span>"
                cells.append(f"<td>{value}</td>")
            rendered.append("<tr>" + "".join(cells) + "</tr>")
        body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rendered)}</tbody></table>")
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="refresh" content="600">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hummingbot bots</title>
<style>
body {{ margin: 28px; font: 16px/1.45 Georgia, serif; color: #1d1a16; background: #f4f0e8; }}
h1 {{ font-size: 28px; margin: 0 0 6px; }}
p {{ color: #5c564c; }}
.problem {{ color: #8a2b2b; }}
table {{ width: 100%; border-collapse: collapse; background: #fffdf8; }}
th, td {{ border-bottom: 1px solid #e4dccf; text-align: left; padding: 10px 12px; vertical-align: top; }}
th {{ font: 12px/1.2 sans-serif; letter-spacing: .05em; text-transform: uppercase; color: #6d655b; }}
td {{ font: 15px/1.35 sans-serif; }}
.note {{ color: #6d655b; }}
</style>
</head>
<body>
<h1>Hummingbot bots</h1>
<p>Read only. This page cannot trade, start, or stop a bot. It refreshes every 10 minutes.</p>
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
