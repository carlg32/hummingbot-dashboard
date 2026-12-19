# Hummingbot dashboard

A private page that lists running Hummingbot bots and connected venue accounts. It is read only. It cannot place, cancel, start, or stop a trade.

A left rail of large icons (a top bar on a phone) switches between two pages:

- **Dashboard** (the default at `/`): today's bot cards
- **Accounts** at `/accounts`: every connector Hummingbot has keys for, such as Binance, Hyperliquid, Evedex, GRVT, Lighter, dYdX and Derive, with the balances each exchange reports as a USDT total and a pie chart, split into Spot, Perps and Vault sections (bot keys by market from the connector; `_perpetual` is perps); a Vault wallet with a public address shows the chain balances last saved for it

The Dashboard page shows:

- whether the container is running, and Bot has stopped when the bot program inside it is not running
- phase: Initial Connector Test, Live Run Test, Production Run, or Unlabeled
- trading style: Market making, XEMM, Spot XEMM, Perps XEMM, Arbitrage, Directional, or Unlabeled
- trading numbers: the run number, with P&L, trading volume, fill count and duration from that run's review summary or, before a review, from the bot's strategy database, and an All Runs list of every finished run
- venues and venue account names, each venue on the same row as its market pair; a labeled venue shows its account chips and email and/or wallet identity instead of the raw connector id
- account balances: each strategy venue's totals for the assets its pairs trade, as the connected exchange reports them
- the account name, and the wallet only when the wallet service is connected

Each bot with data gets its own vertical card. The card's title is the bot's trading style, or Trade style not labeled when it has none. On the card, Phase sits above Trading, Venues sit above Balances, and the container name, such as hb1, sits at the bottom below the script. Bots on Standby lists, by container name only, the running bots whose script, venues, pairs, and venue accounts are all blank.

It listens on 127.0.0.1 port 8091. It is not meant to be opened on the public internet.

## How it gets the data

It reads the Hummingbot API on the same machine, on port 8000. The API username and password are taken from the running hummingbot-api container when the page starts. They are not stored in this repository.

Phase and style come from a labels file on the server. A sample is `bot-labels.example.yml`.

Account identity comes from `/var/lib/openbot/account-labels/labels.yml` (schema 1), the file maintained by `labelctl.py`. The page only reads it; a missing or unreadable file leaves every card unlabeled. For a connector, the page uses the row marked default for that connector, or its single row when there is no default. A matched account shows chips: market `spot` or `perps` from the connector (`_perpetual` is perps), account `main` or `sub` from the label, the fund type `test` (practice money, in blue) or `prod` (real money, in amber) from the label's `fund_type` when set, and a short network chip when set (`ethereum` is `eth`, `solana` is `sol`, `avalanche` is `avax`, `evm` is `multi-chain`). An email shows as an identity line when the label sets it. On Accounts, a `sub` account with no email shows its name in the email's place and style instead: its `sub_name` (the sub account's own name), or the label `name` when `sub_name` is blank. The wallet app shows as its own line when set: the optional `address` field, holding the whole address as written (including its `0x` on EVM addresses), is shortened to its first 4 and last 4 characters and placed before the app, such as `0x32...ab42 metamask`. Only a valid public address is kept in `address` (`0x` plus 40 hex characters, or a 32 to 44 character Solana base58 address); a malformed or key-shaped value is ignored and the wallet app shows alone. The short address is in the page's mono font and its tooltip carries the full address. A row with both email and wallet shows both lines, email first. Accounts puts rows with purpose `vault` in the Vault section, shows a label-only Vault card when that label has no connector key, and keeps unlabeled connectors in the Spot or Perps section (from the connector id) with their raw connector id.

Venues and pairs come from the script settings of each bot's newest strategy run. One-off checks, scripts named `*_once.py`, are skipped unless nothing else has run. Values that look like secrets are left off the page.

## Trading numbers

Each card with a strategy shows a Trading strip under Phase: P&L, trading volume, fill count and duration. A reviewed run takes them from its run summary (see Run numbers below), including the summary's own duration text. Otherwise P&L, volume and fills are worked out from the fills the strategy recorded since its first order, taken from the strategy's SQLite file and from later one-off runs, such as close-outs, whose settings name a `*_once.py` script, and duration stays blank until a summary exists.

P&L is sells minus buys, minus fees, plus funding payments, plus any base asset still held at its last fill price. Volume adds each fill's price times its amount. USDT, USDC, USD, FDUSD, USDE and DAI count as $1; fills in other quotes are left out and the card says how many. Hyperliquid's USOL, UBTC and UETH count as SOL, BTC and ETH. The numbers are as of the last fill, not a live price. FundingPayment timestamps may be milliseconds (as TradeFill), whole seconds, or milliseconds / 1e6; the page tells those units apart so a payment inside the run window is counted either way.

The page opens each file read-only, runs only reads, and closes it straight away. A locked or damaged file makes that card's strip say the numbers are unavailable, while the rest of the page still loads. A result is reused until the file's size or modification time changes.

## Run numbers

Two runs that use the same settings file write to the same SQLite file, so counting that file adds the runs together. Each reviewed run therefore has its own summary, written once at the end of the run's review:

```
/var/lib/openbot/hummingbot-strategies/runs/*/06-review/run-summary.json
```

The page reads these files and never writes to that folder. It groups them by container and settings file, and the card's Trading strip shows the highest run number, such as Run 2 · since Dec 13, 9:32 PM, with P&L, volume, fills and duration exactly as the summary gives them, corrected files included. A null P&L, volume or fills reads not read, and so does a duration the review did not read; neither is estimated. Times are in Asia/Manila.

- **All Runs**: under the strip, an All Runs link opens a table of every finished run for that card, newest first, the run on the strip included: Run with its date, Result, P&L, Vol, Fills and Duration. It needs no script. One finished run still gets one row. The link is hidden only when the card has no summary files.
- **Live run**: when the bot has fills after the newest summary's end time, the strip shows Run N+1 (live, not reviewed) with duration blank. It counts every trade file in the container's data folder inside that window, close-out files included, whether or not their settings file is still in `conf/scripts`, with the same maths as above. Files whose name ends `_once.sqlite` are left out: they hold one-off connector-test orders, not a strategy run. All Runs still lists only finished summaries. When that run's summary appears, its numbers replace the live count and the new row joins All Runs.
- **No summary**: a card whose container and settings file no summary names keeps the count described above and says Run # not set, with no All Runs link. The page never guesses a run number.
- **Bad file**: a summary that is not valid JSON, has a schema other than 1, or does not name a run number, container and settings file is skipped and logged once per version of the file. The rest of the page still loads.

## Account balances

Each Dashboard card with a strategy shows its Balances under Venues: one row per venue in the strategy, listing only the non-zero balances for assets named by the strategy pairs (each pair's base and quote). Amounts are shown to two decimal places, and BTC (Hyperliquid's UBTC included) to five, since 0.01 BTC is worth hundreds of dollars. Other coins the account holds, and zero balances, are left out. A venue with no key file on the host says No keys on this host. A venue whose key file exists but whose exchange refused the request, such as a failed login or a rate limit, says Unavailable instead of showing an empty wallet. A venue with nothing non-zero for the strategy pairs says no balance. A card with a script but no venue account says there is no strategy venue to ask.

The Accounts page lists every connector key file across the running bot containers, using the bridge's password-free `connectors` command. A key file missing from the balances answer gets a card marked unavailable. A Total Balance at the top sums every card's USDT equivalent. Each card is titled by the venue name, shows the connector id when unlabeled (otherwise the account chips and identity lines), a prominent USDT total, and a colorful pie chart with a legend for balances worth at least $1, including non-stable holdings such as BTC on Vault cards. On a Spot or Perps card whose connector is in a live strategy (the bot program is running inside its container, not sleep infinity), the top right shows a green filled dot beside that container's name, such as hb2 on Bitget and Bybit while Spot XEMM runs there; a stopped bot, a standby container, or a Vault card shows no mark. Dust under $1 stays in the card total and off the chart. Stables (USDT, USDC, USD, FDUSD, USDE, DAI) count as $1; other assets use the latest bot fill price in one of those quotes from the strategy SQLite files, and when no fill exists the local Hummingbot API market rate for that asset against a stable quote. Assets with no price source are left out of the USDT total and the pie. The same ten-minute cache and bridge call serve both pages, so opening Accounts after Dashboard does not multiply exchange requests for a container that was already fetched.

They come from the host bridge mounted inside each bot's container. `hb_bridge.py balances` is the same code path as the Hummingbot client's `balance` command; it decrypts every connector that has keys and asks each exchange, and the Dashboard card then keeps only the strategy's venues. `hb_bridge.py connectors` lists the connector key files without a password and without calling an exchange; Accounts calls it once per bot, and a Dashboard card calls it only when a strategy venue is missing from the balances answer, to tell a missing key file from an exchange refusal. The page makes one balances call per bot, whether or not the bot program is running, since the bridge needs the client password rather than a live strategy. Asking the bridge for just the strategy venues would take an edit to `hb_bridge.py` on the host, which this change does not make.

The page service runs as root and reads the bridge's password file on the host for each fetch. The password is passed to the bridge on its standard input. It never appears on the page, in a query string, in a file, or in a log line. A result is reused for up to ten minutes for the same container, so opening the page again does not multiply the exchange calls. The amounts are as the exchanges report them, shown to two decimal places (BTC to five), with no conversion between assets. Rounding is for display only: each USDT value and total on Accounts is worked out from the unrounded amount, so 0.00642318 BTC shows as 0.00642 and is priced as 0.00642318. A balance that would show as zero at its places is left out, as before.

Dashboard and Accounts page requests serve the last known snapshot immediately and refresh it in the background, so a browser hit never waits on bridge, SQLite, or Docker work. Each snapshot shows how old it is. A container whose bridge keeps failing is skipped for the same ten-minute window and keeps any last good balances instead of spending the bridge timeout on every rebuild. Balance sweeps run at most three at a time across containers: one at a time made a cold Accounts build wait about 2.5 minutes for five containers, while starting all five together on a busy host ran them past the bridge's time limit and all failed. The password-free `connectors` listing starts no exchange calls and runs on its own limit alongside the sweeps, so it never queues behind them. Each call is allowed about 140 seconds inside the container (with a 150-second client ceiling), because a full multi-exchange sweep on this host often needs 16–22 seconds and its login step alone can take about 40 seconds.

A missing password file, a bridge timeout, or a bridge error with no earlier result makes that card's Balances say the balances are unavailable, while the rest of the page still loads. On Accounts, a failed balances call still lists the container's key files as unavailable when the connectors command answers.

A Vault row with a public `address` and a `network` is a wallet vault, not an exchange login. Its label-only card takes its balances from `wallet-balances.json` beside `labels.yml`, which `walletbal.py` in the same folder writes from public chain data. The page never calls a chain itself, never opens a key, and serves the last saved file. Each Accounts build starts a background refresh that runs `walletbal.py` as the file owner (`hummingbot`) at most once per ten-minute window, in its own process group with a 90-second timeout so a slow chain never delays the page or leaves the script running. After a rewrite it restores the file's ACL mask as the owner (`setfacl -m m::rw`), because `walletbal.py` writes the file 0600. A failed refresh logs a warning and keeps the last good file. The file holds one entry per label id with the wallet's `address`, `network`, `assets` (symbol and amount), `fetched_unix` and `ok`. The card uses an entry only when `ok` is true and its address matches the label (EVM addresses without regard to case, Solana addresses exactly). A row whose connector is `wallet` is titled by its label `name`. The holdings are priced like any other Vault card and join the Total Balance. A wallet with no saved entry, a failed read, or an entry for another address says Balances unavailable right now. A read with no holdings says No non-zero balances reported with its age. A missing or malformed file counts as no entries. A Vault row with no address, such as an exchange main account with no key file on this host, stays a label-only card with no balances.

## Run

Python 3 only. No extra packages. The process starts background refreshes for both pages as soon as it listens.

```
python3 server.py
```

Then open http://127.0.0.1:8091 on that same machine.
