"""Tests for the Bots on Standby rule on the bot page.

Intent: the captain asked that each running bot with data get one vertical card and
that running bots with no data be listed by name in one Bots on Standby card
(HUD-3 spec, built as HUD-4).
"""

import unittest
from html.parser import HTMLParser

import server

WALLET = "openbot. Wallet not connected."


def make_row(name, phase="Unlabeled", style="Unlabeled", venues="", pairs="", accounts="", script="", note=""):
    return {
        "bot": name,
        "running": "running",
        "phase": phase,
        "style": style,
        "venues": venues,
        "pairs": pairs,
        "accounts": accounts,
        "wallet": WALLET,
        "script": script,
        "note": note,
    }


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cards = []
        self.standby_names = []
        self.in_standby = False
        self.in_card = False
        self.in_h2 = False
        self.in_li = False
        self.current_h2 = ""
        self.current_li = ""

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "article" and "card" in classes:
            self.in_card = True
            self.cards.append("")
        if tag == "section" and attributes.get("aria-label") == "Bots on Standby":
            self.in_standby = True
        if tag == "h2":
            self.in_h2 = True
            self.current_h2 = ""
        if tag == "li" and self.in_standby:
            self.in_li = True
            self.current_li = ""

    def handle_endtag(self, tag):
        if tag == "h2" and self.in_h2:
            self.in_h2 = False
            if self.in_card and self.cards:
                self.cards[-1] = self.current_h2.strip()
        if tag == "li" and self.in_li:
            self.in_li = False
            self.standby_names.append(self.current_li.strip())
        if tag == "article":
            self.in_card = False
        if tag == "section":
            self.in_standby = False

    def handle_data(self, data):
        if self.in_card and self.in_h2:
            self.current_h2 += data
        if self.in_li:
            self.current_li += data


LIVE_ROWS = [
    make_row(
        "hb1", phase="Live Run Test", style="XEMM", venues="GRVT, Lighter",
        pairs="BNB-USDT, BNB-USDC", accounts="grvt_perpetual, lighter_perpetual",
        script="perp_xemm_hl_binance.py (conf_perp_xemm_bnb_grvt_lighter.yml)",
        note="bot program not started",
    ),
    make_row("hb2", note="bot program not started"),
    make_row("hb3", note="bot program not started"),
    make_row("hb4", note="bot program not started"),
    make_row(
        "hummingbot", phase="Live Run Test", style="XEMM", venues="Hyperliquid, Binance",
        pairs="USOL-USDC, SOL-USDT", accounts="hyperliquid, binance",
        script="v2_with_controllers.py (conf_v2_with_controllers_spot_xemm.yml)",
        note="bot program not started",
    ),
]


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
        markup = server.page(LIVE_ROWS, "").decode()
        parser = PageParser()
        parser.feed(markup)
        self.assertEqual(parser.cards, ["hb1", "hummingbot"])
        self.assertEqual(parser.standby_names, ["hb2", "hb3", "hb4"])


if __name__ == "__main__":
    unittest.main()
