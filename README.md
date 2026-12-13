# Hummingbot dashboard

A private page that lists running Hummingbot bots. It is read only. It cannot place, cancel, start, or stop a trade.

The page shows:

- whether the container is running, and Bot has stopped when the bot program inside it is not running
- phase: Initial Connector Test, Live Run Test, Production Run, or Unlabeled
- trading style: Market making, XEMM, Spot XEMM, Perps XEMM, Arbitrage, Directional, or Unlabeled
- venues and venue account names, each venue on the same row as its market pair
- trading numbers: P&L, trading volume and fill count from the bot's strategy database
- the account name, and the wallet only when the wallet service is connected

Each bot with data gets its own vertical card. The card's title is the bot's trading style, or Trade style not labeled when it has none, and its container name, such as hb1, sits at the bottom below the script. Bots on Standby lists, by container name only, the running bots whose script, venues, pairs, and venue accounts are all blank.

It listens on 127.0.0.1 port 8091. It is not meant to be opened on the public internet.

## How it gets the data

It reads the Hummingbot API on the same machine, on port 8000. The API username and password are taken from the running hummingbot-api container when the page starts. They are not stored in this repository.

Phase and style come from a labels file on the server. A sample is `bot-labels.example.yml`.

Venues and pairs come from the script settings of each bot's newest strategy run. One-off checks, scripts named `*_once.py`, are skipped unless nothing else has run. Values that look like secrets are left off the page.

## Trading numbers

Each card with a strategy shows a Trading strip under its title: P&L, trading volume and fill count. They are worked out from the fills the strategy recorded since its first order, taken from the strategy's SQLite file and from later one-off runs, such as close-outs, whose settings name a `*_once.py` script.

P&L is sells minus buys, minus fees, plus funding payments, plus any base asset still held at its last fill price. Volume adds each fill's price times its amount. USDT, USDC, USD, FDUSD, USDE and DAI count as $1; fills in other quotes are left out and the card says how many. Hyperliquid's USOL, UBTC and UETH count as SOL, BTC and ETH. The numbers are as of the last fill, not a live price.

The page opens each file read-only, runs only reads, and closes it straight away. A locked or damaged file makes that card's strip say the numbers are unavailable, while the rest of the page still loads. A result is reused until the file's size or modification time changes.

## Run

Python 3 only. No extra packages.

```
python3 server.py
```

Then open http://127.0.0.1:8091 on that same machine.
