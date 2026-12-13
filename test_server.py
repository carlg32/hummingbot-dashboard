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
"""

import os
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

import server

WALLET = "openbot. Wallet not connected."


def make_row(name, phase="Unlabeled", style="Unlabeled", legs=(), script="", note=""):
    return {
        "bot": name,
        "running": "running",
        "phase": phase,
        "style": style,
        "legs": [{"venue": venue, "account": account, "pair": pair} for venue, account, pair in legs],
        "wallet": WALLET,
        "script": script,
        "note": note,
    }


class PageParser(HTMLParser):
    """Reads each card's title, container name, section headings in page order, status
    pill and venue/pair rows, and the standby names."""

    def __init__(self):
        super().__init__()
        self.cards = []
        self.standby_names = []
        self.stack = []
        self.text_target = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        self.stack.append((tag, classes, attributes))
        if tag == "article" and "card" in classes:
            self.cards.append({
                "title": "", "container": "", "headings": [], "pill": "", "rows": [],
                "style": attributes.get("data-style"),
            })
        card = self.cards[-1] if self.cards and self.inside("article") else None
        if card is not None and tag == "h2":
            self.text_target = (card, "title")
        elif card is not None and tag == "h3":
            card["headings"].append("")
            self.text_target = (card, "headings")
        elif card is not None and tag == "code" and self.inside_class("section", "ctr"):
            self.text_target = (card, "container")
        elif card is not None and tag == "span" and "pill" in classes:
            self.text_target = (card, "pill")
        elif card is not None and tag == "tr" and self.inside("tbody"):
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

    def handle_data(self, data):
        if self.text_target:
            card, key = self.text_target
            if key == "headings":
                card[key][-1] += data.strip()
            else:
                card[key] += data.strip()
        if self.cards and self.inside("article") and self.inside("tbody"):
            row = self.cards[-1]["rows"][-1]
            if self.inside("b"):
                row[0] += data.strip()
            elif self.inside("span"):
                row[1] += data.strip()
        if self.standby_names and self.inside_standby() and self.inside("li"):
            self.standby_names[-1] += data.strip()

    def inside(self, tag):
        return any(item[0] == tag for item in self.stack)

    def inside_class(self, tag, name):
        return any(item[0] == tag and name in item[1] for item in self.stack)

    def inside_standby(self):
        return any(item[0] == "section" and item[2].get("aria-label") == "Bots on Standby" for item in self.stack)


def parse(rows):
    parser = PageParser()
    parser.feed(server.page(rows, "").decode())
    return parser


LIVE_ROWS = [
    make_row(
        "hb1", phase="Live Run Test", style="Perps XEMM",
        legs=[("GRVT", "grvt_perpetual", "BNB-USDT"), ("Lighter", "lighter_perpetual", "BNB-USDC")],
        script="perp_xemm_hl_binance.py (conf_perp_xemm_bnb_grvt_lighter.yml)",
        note="bot program not started",
    ),
    make_row("hb2", note="bot program not started"),
    make_row("hb3", note="bot program not started"),
    make_row("hb4", note="bot program not started"),
    make_row(
        "hummingbot", phase="Live Run Test", style="Spot XEMM",
        legs=[("Hyperliquid", "hyperliquid", "USOL-USDC"), ("Binance", "binance", "SOL-USDT")],
        script="v2_with_controllers.py (conf_v2_with_controllers_spot_xemm.yml)",
        note="bot program not started",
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
                ("Perps XEMM", "hb1", ["Phase", "Script", "Container"]),
                ("Spot XEMM", "hummingbot", ["Phase", "Script", "Container"]),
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
            ("Trade style not labeled", "hb1", ["Phase", "Container"]),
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


if __name__ == "__main__":
    unittest.main()
