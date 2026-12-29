# Hummingbot dashboard

A private page that lists running Hummingbot bots and connected venue accounts, and keeps private notes and tasks. It saves notes and tasks only; it cannot place, cancel, start, or stop a trade.

A left rail of large icons (a top bar on a phone) switches between six sections, in the order Dashboard, Bots, Dry Runs, Accounts, then a thin divider before Notes and Tasks. Bots, Dry Runs and Accounts show only while you are on one of their pages, and then all three show together; on the Dashboard, Notes and Tasks the rail leaves them out, and the Dashboard's Current Balances card, Bots card and Dry runs card open them instead. Dashboard, Notes and Tasks are always visible. The Bots and Dry Runs sections each have a row of named tabs:

- **Dashboard** (the default at `/`): stat cards only, no bot cards. Three cards sit at the top. **Start Balance** is what the two profit-making strategies started with: the current balances less BTC Spot Directional's P&L and Spot XEMM's Real total (all runs including leftover coins, the same figure as `/spot-xemm`); the card shows that figure alone. It shows a dash when the tracker's file cannot be read or a BTC bot's P&L was not read, and says so. **Current Balances** is the Accounts page's total with its Spot, Perps and Vault split and the account count, and the whole card opens the Accounts page. **Current P&L** is Current Balances minus Start Balance, in USDT and as a percent of Start Balance, counting only BTC Spot Directional and Spot XEMM; a missing input shows a dash and names what. Below them sits **Bots**, one row per bot type that has a bot, in the order Perps XEMM, Spot XEMM, Arbitrage, Market Making, Perps Directional, BTC Spot Directional; a type with no bots is left out entirely. Each row links to its type page, names its bot count, repeats that type's own page links (Spot XEMM: Scanner, Leftovers, Runs; Perps XEMM: Scanner, Profit and positions), and shows the type's own Start Balance, Current Balances and Current P&L in USDT and percent of its Start Balance. A row's Current Balances sums the full account valuations of the connectors its bots use, each account once, so it agrees with the Accounts page; its Current P&L is the type's own figure, latest-run P&L for the other types and the leftover tracker's Real total for Spot XEMM. A run whose P&L the review left null (or whose trading numbers could not be read) is skipped and the row says how many. An Unlabeled strip appears only when an untyped bot exists, and opens `/unlabeled`. Below Bots come two more rows: the enlarged Dry runs card (see On the Dashboard under Dry Runs) and Server stats, the host's and the practice machine's memory, CPU, disk, containers and uptime (see Server stats). A Dashboard visit schedules the Dashboard, Accounts and Dry Runs snapshots; account figures say Loading until the Accounts snapshot exists, and the Dry runs card until the Dry Runs snapshot exists.
- **Bots**: one rail icon marked current on every type page, with named tabs for the six types at `/perps-xemm`, `/spot-xemm`, `/arbitrage`, `/market-making`, `/perps-directional` and `/btc-spot-directional`, plus `/unlabeled` for untyped bots. Each type page shows today's bot cards, unchanged, for bots of that type, a header with the type name, bot count and the same P&L as its Dashboard Bots row, any skipped-run count, that type's standby bots by name, and the wallet line. Spot XEMM and Perps XEMM leave the bot count, P&L and wallet line out of their header and instead show a row of chips that open their own pages (see Page chips below); they keep the skipped-run count and every warning. The exception is `BTC Spot Directional` bots, which use the full-width card described below. A type with no bots says so and names the labels file (`/var/lib/openbot/bot-labels.yml`). Type comes from the labels file's `style` line, ignoring case; `Directional` reads as Perps Directional, `BTC Spot Directional` is its own type, and anything outside the six types (`Unlabeled`, `XEMM`, or no label) is untyped and listed at `/unlabeled`. `bot-labels.example.yml` lists the six names.
- **Leftovers** at `/spot-xemm/leftovers`, under the Spot XEMM tab: what the bots earned from trading, what the coins left over from those runs earned or lost, and the two added together. `/spot-xemm` shows the same four headline numbers above its bot cards, with a Leftovers chip above them that opens this page. See Leftover coins below.
- **Spot XEMM Scanner** at `/spot-xemm/scanner`, under the Spot XEMM tab: the Spot XEMM scanner's latest check of price gaps for the same coin on two exchanges, read only. `/spot-xemm` opens it from its Scanner chip. It is a different scanner from the one under Dry Runs. See Spot XEMM Scanner below.
- **Perps XEMM Scanner** at `/perps-xemm/scanner` and **Profit and positions** at `/perps-xemm/positions`, under the Perps XEMM tab: the perp scanner's latest scan, and each Perps XEMM trade judged by its real total with whatever it left open, both read only. `/perps-xemm` opens both from its Scanner and Profit and positions chips. See Perps XEMM Scanner and Profit and positions below.
- **Dry Runs**: one flask icon, after Bots, marked current on every Dry Runs page, with six named tabs: Scanner at `/dry-runs/scanner` (the icon opens it), then Session Breakout at `/dry-runs/session-breakout`, Squeeze Breakout at `/dry-runs/squeeze-breakout`, AMD Po3 at `/dry-runs/amd-po3`, Adaptive Volatility Trend at `/dry-runs/adaptive-volatility-trend` and Kalman SuperTrend Sentinel at `/dry-runs/kalman-supertrend`. Scanner shows the scanner's status with its money stats, open trades with row charts, coin grid, progress, read-only trade analytics with strategy and pair filters, and paged signals, and says Scanner not started yet until its files exist. Session Breakout, Squeeze Breakout, Kalman SuperTrend, AMD Po3 and Adaptive Volatility Trend show only their Scanner section, because the scanner runs those strategies now. Every page shows only the newest version that has started: the scanner's newest version, and each strategy's newest run. Each Scanner section holds the scanner's own trades for that strategy, read only. See Dry Runs below.
- **Accounts** at `/accounts`: every connector Hummingbot has keys for except KuCoin, such as Binance, Hyperliquid, Evedex, GRVT, Lighter, dYdX and Derive, with the balances each exchange reports as a USDT total and a pie chart, split into Spot, Perps and Vault sections (bot keys by market from the connector; `_perpetual` is perps); a Vault wallet with a public address shows the chain balances last saved for it
- **Notes** at `/notes`: one searchable grid of notes (words and `#tag`, focused with `/`), tag chips with counts, and Manage tags to add, rename, merge or delete tags. New note (or the `n` key) opens an editor with title, body, tags and pin; Ctrl+Enter saves, and Escape asks before dropping edits. Pinned notes sit above Others, and a 2 or 4 column switch is remembered by the browser.
- **Tasks** at `/tasks`: two fixed cards, Hummingbot first and Duma second, side by side on a wide screen and stacked on a phone. Each has its open count, an add row that clears after saving, open tasks with dated ones earliest first then undated newest first, Overdue/Today/date chips by Manila date, a WIP toggle chip, Edit (title, due date, list), Delete with a confirm, and a Done section with Clear done and a confirm. Ticking a task moves it to Done.

Notes and Tasks do not auto-refresh, so typing is never lost; both load their data when opened. Navigation and data are served by the same process, with no sign-in, as before. The page still cannot place, cancel, start or stop a trade.

Each bot card on a type page shows:

- two separate badges: the container's state read from Docker (Container running since its start time, or Container state unknown), and the bot program's state (Bot running, Bot has stopped, or Bot state unknown)
- phase: Initial Connector Test, Live Run Test, Production Run, or Unlabeled
- trading style: Perps XEMM, Spot XEMM, Arbitrage, Market Making, Perps Directional, BTC Spot Directional, or another labels-file style such as Unlabeled
- trading numbers: the run number, with P&L, trading volume, fill count and duration from that run's review summary or, before a review, from the bot's strategy database, and, except on Spot XEMM cards, an All Runs list of every finished run
- venues and venue account names, each venue on the same row as its market pair; a labeled venue shows its account chips and email and/or wallet identity instead of the raw connector id
- account balances: each strategy venue's totals for the assets its pairs trade, as the connected exchange reports them
- the account name, and the wallet only when the wallet service is connected

Each bot with data gets its own vertical card. The card's title is the bot's trading style, or Trade style not labeled when it has none. On the card, Phase sits above Trading, Venues sit above Balances, and the container name, such as hb1, sits at the bottom below the script. Bots on Standby lists, by container name only, the running bots of that page's type whose script, venues, pairs, and venue accounts are all blank. That includes a bot whose earlier runs were all of the other XEMM type.

The Spot XEMM page has no standby list: every container of that type gets a card. One with no Spot XEMM run yet says No run yet, shows dashes for the numbers, venue and pair, and its Balances give the USDT and USDC on each spot account the container has keys for.

A BTC Spot Directional bot gets one full-width card instead. Its header keeps the style name, running state, a Real orders or Dry run chip, and one venue line with the pair and account chips. The rest of the card is:

- a daily BTC-USDT candle chart with 30D, 90D and 1Y ranges (30D default, the chosen range remembered in the browser) drawn from the bot's controller settings: the round level, sell band, buy-back line, exit-above line, open-lot buy lines and closed-trade markers
- the BTC price now with its change since the 8:00 AM daily open
- Start capital, the starting BTC amount at the BTC price of the second the bot first started. It is fixed: the time is the earliest `Controllers` row in the bot's own trade file, so a restart does not move it, and the price is that second's opening price from Binance's public klines. A smaller P&L tile shows balances now minus Start capital in dollars and percent of Start capital. The page header and the Dashboard Bots row for this bot type use the same P&L
- a Balances tile with a BTC row and a USDT row (amount, dollar value, allocation bar and total) and their age
- state tiles for round mode, slices sold and waiting to buy back, loss stop used against its 3% halt, and activity; mode chips; a Halted banner when the state file is halted
- a Transactions table under the mode chips: one row per filled BUY or SELL order with its Manila time, average price, BTC amount, USDT amount, fee and Total value, newest first, the latest 50. Total value is the BTC and USDT held after that order, with the BTC at that order's price, worked out from `starting_btc` the way the controller books its fills. The Fee column is hidden on phones. It reads the bot's own trade file; an order filled in parts is one row, so the count can be lower than the Activity tile's fills
- Script and Container at the bottom

The BTC card leaves out Phase, the run line, All Runs, Duration and the Venues/Pairs table. Its controller settings (`conf/controllers/btc_manager.yml`) and state file (`data/btc_manager_state.json`) are read only. When the chart has no candles it says Chart unavailable right now and P&L and balance values show a dash with a note; Start capital and P&L do the same when the start time or start price cannot be read; a missing or unreadable state file leaves the state tiles saying State file not read. Both cases keep the rest of the card and page.

It listens on 127.0.0.1 port 8091. It is not meant to be opened on the public internet.

## How it gets the data

It reads the Hummingbot API on the same machine, on port 8000. The API username and password are taken from the running hummingbot-api container when the page starts. They are not stored in this repository.

Phase and style come from a labels file on the server. A sample is `bot-labels.example.yml`.

Account identity comes from `/var/lib/openbot/account-labels/labels.yml` (schema 1), the file maintained by `labelctl.py`. The page only reads it; a missing or unreadable file leaves every card unlabeled. For a connector, the page uses the row marked default for that connector, or its single row when there is no default. A matched account shows chips: market `spot` or `perps` from the connector (`_perpetual` is perps), account `main` or `sub` from the label, the fund type `test` (practice money, in blue) or `prod` (real money, in amber) from the label's `fund_type` when set, and a short network chip when set (`ethereum` is `eth`, `solana` is `sol`, `avalanche` is `avax`, `evm` is `multi-chain`). An email shows as an identity line when the label sets it. On Accounts, a `sub` account with no email shows its name in the email's place and style instead: its `sub_name` (the sub account's own name), or the label `name` when `sub_name` is blank. The wallet app shows as its own line when set: the optional `address` field, holding the whole address as written (including its `0x` on EVM addresses), is shortened to its first 4 and last 4 characters and placed before the app, such as `0x32...ab42 metamask`. Only a valid public address is kept in `address` (`0x` plus 40 hex characters, or a 32 to 44 character Solana base58 address); a malformed or key-shaped value is ignored and the wallet app shows alone. The short address is in the page's mono font and its tooltip carries the full address. A row with both email and wallet shows both lines, email first. Accounts puts rows with purpose `vault` in the Vault section, shows a label-only Vault card when that label has no connector key, and keeps unlabeled connectors in the Spot or Perps section (from the connector id) with their raw connector id.

Venues and pairs come from the script settings of each bot's newest strategy run. One-off checks, scripts named `*_once.py`, are skipped unless nothing else has run. On a typed card, a run of the other XEMM type is passed over, because a container can change type and keeps its earlier runs: the type is read from `spot_xemm` or `perp_xemm` in the settings or script name. If only the other type has run, the bot is listed under Bots on Standby, or gets a No run yet card on the Spot XEMM page. While a bot is running one of the two XEMM types, that type decides its page, so an outdated label never hides it. Values that look like secrets are left off the page. A second login on one venue is named `<connector>.<account>`, such as `binance.test03`, and reads as that venue. A BTC Spot Directional bot trades one pair on one venue, so its card lists only the first venue with a pair, and Balances asks only that venue, showing its BTC and/or USDT; a connector with no pair, such as a controller's `candles_connector` price feed, is left off. Other types list every connector.

The BTC Spot Directional chart reads daily BTC-USDT candles from the local Hummingbot API (`POST /market-data/historical-candles` with connector `binance`), falling back to Binance's public `klines` endpoint when the API cannot answer. The candles are cached in memory for at most ten minutes, fetched only while a BTC Spot Directional bot exists, and the last good candles stay in use if a later refresh fails. No key is added and nothing is written back to the bot.

## Trading numbers

Each card with a strategy shows a Trading strip under Phase: P&L, trading volume, fill count and duration. The BTC Spot Directional card has no Trading strip; its Activity tile keeps the fill count and trading volume from those fills, plus the closed-trade count and summed P&L from the bot's state file. A reviewed run takes them from its run summary (see Run numbers below), including the summary's own duration text. Otherwise P&L, volume and fills are worked out from the fills the strategy recorded since its first order, taken from the strategy's SQLite file and from later perps one-off runs, such as close-outs, whose settings name a `perp*_once.py` script, and duration stays blank until a summary exists. Other one-off runs, such as `spot_market_once.py` seeds and leftover sells, move inventory rather than run the strategy, so their fills are left out.

P&L is sells minus buys, minus fees, plus funding payments, plus any base asset still held at its last fill price. Volume adds each fill's price times its amount. USDT, USDC, USD, FDUSD, USDE and DAI count as $1; fills in other quotes are left out and the card says how many. Hyperliquid's USOL, UBTC and UETH count as SOL, BTC and ETH. The numbers are as of the last fill, not a live price. FundingPayment timestamps may be milliseconds (as TradeFill), whole seconds, or milliseconds / 1e6; the page tells those units apart so a payment inside the run window is counted either way.

The page opens each file read-only, runs only reads, and closes it straight away. A locked or damaged file makes that card's strip say the numbers are unavailable, while the rest of the page still loads. A result is reused until the file's size or modification time changes.

## Leftover coins

A Spot XEMM run can end with coins still in the account, so its trading P&L is only half the story. The strategy's own tracker, `inventory_pnl.py`, works out both halves after each cycle and writes two files, which the page only reads:

```
/var/lib/openbot/hummingbot-strategies/_factory/inventory-pnl.json
/var/lib/openbot/hummingbot-strategies/_factory/inventory-pnl-history.csv
```

- **Trading profit** is the matched buys and sells after fees. **Leftover coins** is everything those runs' other coins gained or lost, sold or still held. **Real total** is the two together. These cover every run on file, and the Dashboard's Spot XEMM row shows the same Real total. The P&L on each bot card covers only that bot's latest run.
- **Coins held now** is compared with the $60 limit above which the strategy buys no new starter coins (`MAX_LEFTOVER_USDT` in its `seed_check.py`; `LEFTOVER_CAP_USD` here must match it). Sold coins are not counted.
- The Leftover coins tile also reads as Sold plus Still held. When a buy price is unknown it keeps the plain note instead.\n- **Coins still held** is a table of every coin still on an exchange: its amount, average buy price, price now, dollars paid, worth now, P&L in dollars and percent, and time held. P&L is what selling now would give after the sale fee.\n- **Sold coins** is a separate table, ending with the other sales on our exchanges and All sold, which matches the Sold figure on the tile. Coins on an exchange that is no longer used belong here (`withdrawn` in the tracker file): the tracker saves the price at the moment the exchange is marked off (`frozen_at`), and price, worth, P&L and Held for stop there. Their real sale prices are not on file. In the chart from trading profit to real total they count under Sold. A tracker file without `frozen_at` reads as valued at today's price.
- Three charts show how trading profit turns into the real total, the result by coin, and the change over time.
- Numbers older than 45 minutes carry a warning, on `/spot-xemm` above its chips. A missing or damaged file shows no numbers at all, which `/spot-xemm` says in the same place. An unknown buy price reads not known; nothing is estimated.

## Run numbers

Two runs that use the same settings file write to the same SQLite file, so counting that file adds the runs together. Each reviewed run therefore has its own summary, written once at the end of the run's review:

```
/var/lib/openbot/hummingbot-strategies/runs/*/06-review/run-summary.json
```

The page reads these files and never writes to that folder. It groups them by container and settings file, and the card's Trading strip shows the highest run number, such as Run 2 · since Dec 13, 9:32 PM, with P&L, volume, fills and duration exactly as the summary gives them, corrected files included. A null P&L, volume or fills reads not read, and so does a duration the review did not read; neither is estimated. Times are in Asia/Manila.

- **All Runs**: under the strip, an All Runs link opens a table of every finished run for that card, newest first, the run on the strip included: Run with its date, Result, P&L, Vol, Fills and Duration. It needs no script. One finished run still gets one row. The link is hidden when the card has no summary files, and on every Spot XEMM card, which shows only the current or last run: the Runs page lists them all.
- **Live run**: when the bot has fills after the newest summary's end time, the strip shows Run N+1 (live, not reviewed) with duration blank. It counts every trade file in the container's data folder inside that window, close-out files included, whether or not their settings file is still in `conf/scripts`, with the same maths as above. Files whose name ends `_once.sqlite` are left out: they hold one-off connector-test orders, not a strategy run. All Runs still lists only finished summaries. When that run's summary appears, its numbers replace the live count and the new row joins All Runs.
- **No summary**: a card whose container and settings file no summary names keeps the count described above and says Run # not set, with no All Runs link. The page never guesses a run number.
- **Bad file**: a summary that is not valid JSON, has a schema other than 1, or does not name a run number, container and settings file is skipped and logged once per version of the file. The rest of the page still loads.

## Page chips

`/spot-xemm` and `/perps-xemm` show one row of chips under the page header. On Spot XEMM they are Scanner, Leftovers and Runs, directly above the four leftover tiles; on Perps XEMM they are Scanner and Profit and positions, directly above the bot cards. Each chip is only its page's name with an arrow, a filled square-cornered button unlike the outlined round tabs at the top, and shows no state. A warning that the leftover numbers are old or missing sits above the chips. Both headers leave out the bot count, P&L and wallet line.

## Runs

The Runs chip on `/spot-xemm` opens `/spot-xemm/runs`, under the Spot XEMM tab, with a Back to Spot XEMM link, the same four tiles as the Leftovers page (Trading profit, Leftover coins, Real total, Coins held now) with the tracker's age, and one table of Spot XEMM runs, newest first. The tiles come from the leftover tracker's file, not from adding up the table. When that file is missing or unreadable, a short line replaces the tiles and the table still shows.

The table has the columns Run, Date, Net P&L, Pair, Venues and Volume. It reads the same schema 1 `*/06-review/run-summary.json` files under the runs folder as All Runs, keeping only files whose settings name says spot XEMM and that name a run number. Run reads `Run N`; Date is the Manila day of `start_utc`, or `end_utc` when the start was not read, as All Runs shows. Net P&L and Volume use the page's money format, and a null value reads `not read`. A pair written twice is shown once, and venue names drop a trailing ` spot`, with `okx` and `mexc` shown as OKX and MEXC and `gate_io` as Gate. Every value is escaped; a bad file is skipped and logged once per version. The page is read only and refreshes every 10 minutes.

## Spot XEMM Scanner

The Spot XEMM scanner is a separate program on the host that compares public spot prices for the same coin on two exchanges and rewrites `corridors.json` in its own folder after each check, about every 2 minutes. The page reads only that file (`SPOT_SCANNER_FILE` near the top of `server.py`) on each visit, and nothing else in the folder; the folder's own README explains each value. It writes nothing, and it does not start, stop or change the scanner. It is a different scanner from the Dry Runs one. Its page shares one corridor-scanner shell with the Perps XEMM scanner page, keeping only each scanner's fields, columns and reason wording.

The Scanner chip on `/spot-xemm` opens the page below; the chip shows no state, so Running or Data too old shows only on the page.

`/spot-xemm/scanner`, titled Spot XEMM Scanner, under the Spot XEMM tab with a Back to Spot XEMM link, refreshes every 2 minutes and shows, top to bottom:

- **Status**: Running, or Data too old when `asof` is more than 10 minutes behind the moment the page read the file; the last check; coins compared (`stats.assets_on_2plus_venues`); routes screened (`stats.corridors_screened`) and measured (`stats.measured`); how many routes pass every rule (`lead`); and how many of those clear the required edge (`strategy_ready`). One line says bp are basis points, 100 bp = 1%, and gives the required edge, `settings.required_edge_bps`, which is never typed into the page.
- **Routes that pass every rule**: one row per route with `lead` true, best edge after fees first: coin, side (the maker order's side), maker exchange to hedge exchange, edge after fees (`net_at_clip_bps`), its distance above or below the required edge with Clears or Does not clear in words and colour, largest order (`capacity_usd`, with + when `capacity_open` says the fetched book ran out first), maker spread, the maker exchange's 24 h volume, hours in profit out of the hours the scanner ran in the last 24 (`persist`), and the volume check in words. On a phone each route is a block of labelled values.
- **Measured but did not pass**: a closed section with every other measured route, best edge first, and each of its `blockers` in plain words, such as Edge after fees under 5 bp, Hedge exchange has under $24 at its best price, or Priced in USDC on Hyperliquid and USDT on OKX. Limits are read from the blocker itself.
- The line "These are price gaps after fees at the time of the check, not trades or profit."\n- A note that clearing the required edge is only the first test: a bot also needs at least a 25% chance that the price swings back, which the page does not check.

The scanner's Est/day USD figure is left out, because the scanner's own notes call it optimistic. No folder path is shown. A missing file, one that is half-written or not valid JSON, one over 2 MB, or one without `asof`, `settings.required_edge_bps` or `corridors` shows one plain sentence instead of the status and tables.

## Perps XEMM Scanner

The Perps XEMM scanner is another separate program on the host. It compares public perpetual-contract prices for the same coin on two exchanges and rewrites `corridors.json` in its own folder (`PERP_SCANNER_FILE` near the top of `server.py`) after each scan, about every 2 minutes. The page reads only that file on each visit, never the CSV or SQLite files beside it; the folder's README explains each value. It writes nothing, and it does not start, stop or change the scanner.

The Scanner chip on `/perps-xemm` opens the page below; the chip shows no state, so Running or Scanner stopped or late shows only on the page.

`/perps-xemm/scanner`, titled Perps XEMM Scanner, under the Perps XEMM tab with a Back to Perps XEMM link, refreshes every 2 minutes and shows, top to bottom:

- **Status**: Running, or Scanner stopped or late with the last scan's Manila time when `asof` is more than 10 minutes old; the last scan; coins (`stats.assets_on_2plus_venues`); exchanges that gave prices, of those listed (`stats.venues_ok` less `stats.venues_auth_blocked`, which answered without prices); routes screened (`stats.corridors_screened`); routes that pass every rule (`lead`); and how many of those clear the required edge. The required edge is `settings.required_edge_bps`, never typed into the page, and a route clears it when its edge after fees reaches it.
- **Routes that pass every rule**, best edge after fees first: coin, side, maker exchange to hedge exchange, edge after fees (`net_at_clip_bps`), its distance above or below the required edge, largest order (`capacity_usd`, with + when the fetched book ran out first and ^ when the exchange gave only its best price), maker spread, 24 h volume on the maker and then the hedge exchange, funding per 8 h (`funding_carry_bps_8h`: positive reads you pay, negative you receive, and Not in the feed when that exchange's bulk prices carry no rate), hours in profit of the last 24 with any hours the scanner did not run, and the volume check in words.
- **Routes that failed**: a closed section with the other measured routes, best edge first, and each of their `blockers` in plain words.
- Funding is shown but not subtracted from the edge; the page says so beside the table and in its last line.

The Est/day USD figure is left out. No folder path is shown. A missing file, one that is half-written or not valid JSON, one over 4 MB, or one without `asof`, `settings.required_edge_bps` or `corridors` shows one plain sentence instead of the status and tables.

## Profit and positions

`/perps-xemm/positions`, titled Profit and positions, under the Perps XEMM tab with a Back to Perps XEMM link, judges each Perps XEMM trade by its real total, including any position left open after it. It only displays: it has no close, trade, start or stop control.

It starts from the schema 1 run summaries whose settings name says perp XEMM (see Run numbers). For each summary's container it reads that run's own trade file and every `conf_perp_close_*.sqlite` file in the container's data folder, read-only, reusing a reading until the file's size or modification time changes. Trade files that no run summary names, such as the main bot's early SOL tests, are left out, and the page says tracking covers recorded perp runs only.

- **Netting**: fills are netted by container, exchange and pair, in time order. A run file's fills count only between its run's start and end. A trade starts with a run fill while that coin is flat on every exchange, and ends when it is flat again. A close script's fill only reduces a position a trade left open: one that finds nothing open is set aside and counted in a note, and a fill found in two files (the same exchange trade id) counts once. Funding goes to the trade holding that exchange and pair at the time.
- **Tiles**, over closed trades: Trading profit after fees, Funding, Leftover positions P&L (closing what was left open, after its fees), and Real total, the number to judge by. Unhedged now $ is the open size no other leg covers, at its entry price.
- **Open positions**: each open coin's legs and a net line, with coin, run, exchange, long or short, size, entry price, value at entry, funding so far, how long it has been open and hedge status (Hedged, Part hedged, Unhedged). No saved live reading of exchange positions exists and the trade files' Position tables are empty, so Price now, P&L $, P&L %, Leverage, Distance to liquidation and Last checked on exchange read not available, never 0, and the table says the positions come from trade records, not confirmed on the exchange. When nothing is open the page says so in one sentence.
- **After each trade**, newest first: time, run, coin, maker to hedge exchange, maker and hedge filled, seconds to hedge, left over (size and $), trading P&L, fees, funding, leftover P&L, real total and status: Closed, Closed later (something stayed open and was closed afterwards), or Still open, whose real total reads not available until it closes. Trading P&L and Leftover P&L are before fees, and Real total adds the four columns. The bot records funding only while its run is going, so a trade that stayed open after its run ended is marked as possibly missing funding.
- **Result by coin**, and **Real total over time**: one step per closed trade, with the trade named on hover.

## Dry Runs

The five strategy pages under Dry Runs show paper runs of perps strategies that trade with paper money inside a separate practice machine (the Incus instance `openrig-sandbox`, which runs its own Docker). They are read only: they cannot trade, start, or stop a bot, and they write nothing to the run's files. Each page says so and refreshes every 10 minutes.

Every strategy tab has no run card at all: the scanner runs those strategies now, so their tabs show their Scanner section alone. The run card is no longer shown on a tab; its readings still feed the Dashboard row. It has:

- a header with the strategy name, the container's state, the bot's state, and a Paper chip; the venue line Binance perps with the pair the run trades
- the coin's price now and its change since the 8:00 AM Manila daily open
- a daily candle chart of that pair with 30D, 90D and 1Y ranges (30D default, the chosen range remembered in the browser). When a paper position is open, its entry price is a dashed line and its entry day is marked. There are no sell bands or buy-back lines, because these strategies have none.
- tiles for Start capital, P&L and the paper position
- a Transactions table marked Paper, in the BTC card's Transactions look: one row per simulated entry and exit, with its Manila time, side, price, coin amount (the column is headed by the coin, such as SOL), USDT (amount times price), fee and Total value, newest first, the latest 50, under a "N buys · N sells · newest first, Manila time" line. A long's entry is a BUY and its exit a SELL; a short's entry is a SELL and its exit a BUY. With no trade yet it says No paper trades yet. See Paper transactions below.
- Script and Container at the bottom

Every run lives the same way; v1 is described here, and a later version's folder and container are in Later versions below. A run named `<name>` (`session-breakout`, `squeeze-breakout`, `amd-po3`, `adaptive-volatility-trend` or `kalman-supertrend`) has the container `hb-<name>`, its card names the script `run_dry.py` and the settings `config_<name>_v1.yml`, and the page reads three files from its paper run's folder in the practice machine, `/home/team/hummingbot/<name>/data/dry_run/<name>/v1/`, with `incus file pull` to standard output:

- `state.json` (schema 1): `virtual_balance_usdt` is the paper balance, `deadline` is the run's end shown in Manila time, `open_position` gives the side, size, entry price, entry bid and ask, entry time and funding, and the executor (`executors_info`, or `executor` in Squeeze Breakout's runner) gives the position's dollar size and the last close price
- `events.jsonl`: the count of each event kind, such as start and entry, and the newest event
- `trades.jsonl`, which the paper runner writes when a paper trade closes: a missing file means no trade has closed

Start capital is `balance_start_usdt` when `state.json` has it, as Session Breakout's does. Squeeze Breakout's runner does not save it, and moves the paper balance only when a trade closes, by that trade's `net_pnl_usdt`; so for a run without it, Start capital is the paper balance less the closed trades' net P&L (just the paper balance before any trade closes), and the tile says which. If a trade row has no net P&L, Start capital shows a dash.

P&L is the paper balance minus Start capital once a paper trade has closed, or No closed trade yet. While a position is open and the price was read, the tile adds an unrealized figure, labeled unrealized, with the entry and the price it used, before fees and funding.

A run has not started until its `state.json` exists: until then, and when its folder does not exist yet, the card says Dry run has not started, shows no position and no P&L, and says it picks the run up by itself once the file appears. Each snapshot reads the file again, so a run that starts appears within one refresh, with no change to the page. An unreadable `state.json`, or one that is not schema 1, makes the card say The dry-run file was not read while the rest of the page still loads. A field missing from the file shows a dash or its own short note in that tile only.

The container's state comes from `docker inspect` inside the practice machine; a container that does not exist yet reads No container yet. Bot running means the container's process list (`docker top`) includes the paper runner, `run_dry.py`. The page service runs as root and calls `incus` directly; anyone else calls it through `sudo -n`. No connector login file is opened.

The candles are daily perps candles of the card's pair from Binance's public `fapi/v1/klines` endpoint, with no key. They are cached in memory for ten minutes per pair, and the last good candles stay in use if a later fetch fails. When no candles were read, the chart says Chart unavailable right now and the rest of the card stays. All six Dry Runs pages share one snapshot, built in the background like the other pages, so a page request never waits on the practice machine; the snapshot also reads the scanner's records (see Scanner below).

### Later versions

A strategy keeps one records folder per version, `v1`, `v2` and so on, in `/home/team/hummingbot/<name>/data/dry_run/<name>/`. Each snapshot lists that folder with `incus query` (a GET of the instance's files path, which reads only), so a new version shows up by itself; the code fixes no version list. A version has started once its `state.json` exists. Only the newest started version is read and shown: the page tries the version folders newest first and stops at the first whose `state.json` it finds, so a newer folder holding only its `code/` folder is passed over, and no file or container of an older version is read. Nothing is deleted: older folders and containers stay in the practice machine, unread. Scanner v3's followers are Session Breakout v3, Squeeze Breakout v3, Kalman SuperTrend v3, AMD Po3 v6 and Adaptive Volatility Trend v2.

One table in `server.py`, `DRY_RUN_TABLE`, holds every Dry Runs strategy and its display rules: its tab and scanner names, the short name the scanner grid uses on phones, its scanner grid order, whether its tab shows only its Scanner section, and its retired versions. Every strategy's v1 run is retired: Session Breakout's, Squeeze Breakout's and Kalman SuperTrend's, and the SOL-only v1 runs of AMD Po3 and Adaptive Volatility Trend. The page passes over a retired folder by name before reading anything, so it reads none of its files and asks Docker nothing about its container, and keeps working once those containers and folders are gone. Session Breakout, Squeeze Breakout, Kalman SuperTrend, AMD Po3 and Adaptive Volatility Trend are marked Scanner-only in that table, so they show only their Scanner sections, though a later run still has its Dashboard row. Until a later run of a strategy has started, its tab shows the Scanner section alone, and its Dashboard row names no run and says its file was not read.

Once a later version has started, it still has its Dashboard row, while its tab shows only its Scanner section and no other run's. A later version reads the same three files from its own folder, `/home/team/hummingbot/<name>/data/dry_run/<name>/<version>/`, and runs in its own container, `hb-<name>-<version>`, such as `hb-kalman-supertrend-v2`. Its runner counts as running when a command line in that container names its records folder (`/dry_run/<name>/<version>/`), whatever its script is called; the v2 followers run `code/run_follower.py` from there. Its card names its records folder instead of a script. Each version's balance, P&L, trades and Transactions are its own: nothing of an older version's is added to the one shown.

A follower run trades whichever coin the scanner signals, so its card shows the coin its records name, not SOL. The page takes the pair from, in this order: the open position's `pair`, `trading_pair` or `coin`; the same fields at the top of `state.json`; the newest `trades.jsonl` row's; the newest `entry` line's in `events.jsonl`. Other event lines are passed over: Kalman SuperTrend's follower writes a coin on each line, including a signal it skipped, so such a line can name a coin the run never traded. A pair is written like `1000PEPE-USDT`; `1000PEPEUSDT`, `1000PEPE/USDT` or the coin alone read the same. The header, price, chart, position size and Transactions follow that pair, and a price under 1 USDT shows five significant figures, such as 0.0039848. When a Transactions table holds more than one coin, its amount column is headed Size and each row names its coin. A v1 run trades SOL alone, so its pair is SOL-USDT when no record names one. A later run whose records name no coin yet says No coin yet, shows no price and draws no chart. The v2 followers keep v1's record shapes and add the coin: `"coin": "ETH"` at the top of `state.json` (null before their first signal) and `coin` and `pair` on each `trades.jsonl` row. If a later runner names the coin another way, only `dry_run_record_pair` in `server.py` changes.

### Paper transactions

The table is built from the same three files. A runner writes an `entry` event to `events.jsonl` when it opens a paper position, keeps the position in `state.json` while it is open, and appends one `trades.jsonl` row when it closes it; an entry found in more than one of them is one row, matched by side, time and pair. Each closed trade gives an exit row at `exit_ts_utc` and `exit_price`, and its entry row at `entry_ts_utc` and `entry_price` when no event already gave it; an open position gives its entry row. The coin amount is the event's `qty`, the trade's `quantity` or the position's `qty`.

Total value is the paper balance after the row, explained in a note under the table. Every runner moves the paper balance only when a trade closes, by that trade's net P&L, and saves the result as `virtual_balance_after_usdt`, which is the exit row's Total value. An entry leaves the balance where the last close, or Start capital, left it, so its row shows that balance. Fee is the trade's `fees_usdt`, its entry and exit fees together, on the exit row; the runners record no separate entry fee, so entry rows show a dash. Any other value the files do not hold, such as a missing quantity, also shows a dash, and nothing is estimated. Like the BTC table, the Fee column is hidden on phones. A run that has not started says No paper trades yet; an unreadable `state.json` or `trades.jsonl` says Paper trades unavailable right now.

### Scanner

`/dry-runs/scanner`, the first Dry Runs tab and the page the flask icon opens, shows the scanner: one paper-only program that watches Binance perps coins and checks the rules of the strategies it has switched on. The page only displays; it has no button that starts, stops or trades, and it does not run, change or restart the scanner. One full-width card for the newest scanner version that has started shows, top to bottom:

- **Status**: Running, Stopped or Data too old; the Manila time of the last check; coins watched; open trades; and how many are long and short. Open trades, long and short are counted from the grid's Long open and Short open cells. Below the five, four money stats from the version's own records: **Total unrealised** (the open trades' unrealised results added, before fees and funding), **Realised P&L** (the switched-on strategies' `net_pnl_usdt` added), **Paper balance** (each switched-on strategy's `virtual_balance_usdt`, or the config's start balance before its first close) and **Return of start balance** (Realised P&L over the switched-on strategies' start balances). A figure the records do not carry shows an em dash, never a guess.
- **Open trades**: every open paper trade, newest first, with its strategy, coin, side (Long or Short), market direction, trend alignment, size in USDT (quantity times entry price), entry price, price now, unrealised result in USDT and percent, stop-loss, the Manila time it opened and its running holding time in minutes. Each row links to its strategy's tab, at that version's Scanner section. Price now is the scanner's last quote on the side a close would fill, the bid for a long and the ask for a short, and the note under the table says the unrealised result is before fees and funding and gives the time of that quote. The stop-loss is the strategy's current stop, marked at entry once the strategy has moved it to the entry price. Market direction, trend alignment and holding come from `metrics.jsonl` and show a dash when the feed does not record them; an open trade's holding falls back to the snapshot read time minus its opened time. Prices show five significant figures and at least two decimal places. Each coin opens an accordion row with that coin's daily candle chart (30D, 90D and 1Y ranges, 30D default, the chosen range remembered in the browser), the trade's entry price as a dashed line, its side and entry day marked, and its price now as the tag on the right; clicking the coin again closes it. The candles come from the snapshot's own ten-minute cache, fetched alongside the runs' pairs, so opening a row asks for nothing new, and a pair with no candles says Chart unavailable right now. On a phone each trade is a block of labelled values.
- **Coins and strategies**: one row per coin and one column per strategy, in the order Squeeze Breakout, Kalman SuperTrend, AMD Po3, Session Breakout, Adaptive Volatility Trend. Each cell is one state in words and colour: Off, Quiet, Forming, Long open, Short open or Skipped, with a key under the grid. On a phone the columns take short names (Squeeze, Kalman, AMD Po3, Session, Adaptive Vol) and the cell words wrap.
- **Progress to 30 closed trades**: one bar per strategy that is switched on.
- **Trade analytics**: read only and never a form; the heading names the scope, All strategies or the chosen strategy, and plain links filter by strategy and by pair, carried as `?strategy=...&pair=...`; an unknown value falls back to all, and the chosen filters stay in the signals pager and open-trade strategy links. A line above the tables gives the open trade count, median running holding and how many open trades have a recorded direction or alignment. Then the closed trade count split into Winners (net above $0), Losers (net below $0), Break-even (net exactly $0), and Outcome not recorded, kept apart so a break-even trade counts only in totals and the win-rate denominator. The blocks below are: **Holding minutes by outcome** (winners and losers); **Long vs short scorecard** (trade count, win rate out of trades with a recorded outcome, average net result, average and median holding); **Holding time by exit reason**; **MAE and MFE %**, **Underwater and recovery — winners**, and **Post-exit movement — +15 and +60 min**, all from the metrics feed only; and **By pair**, counting every pair in the chosen strategy scope and marking the pair link that is chosen. Every average sits beside its trade count and median. A feed-only metric with no recorded values says Not recorded yet, never zero, and a missing metric or pair shows a dash.
- **Latest signals**: newest first, paged by the page's own address: 10 rows by default, with 50 and 100 options, Prev and Next links and Page X of Y, all carried as `?signals=50&page=2` so a refresh keeps the place. Each signal has its Manila time, coin, strategy, side, Opened or Skipped, and the reason. On a phone each signal is a block with the reason on its own line.

Profit per strategy, profit per coin and a candle chart are left out until there are closed trades.

Until a version holds `status.json` or `state.json`, and while the scanner's folder does not exist, the card says Scanner not started yet. It still shows the parts, each with one line on what it will show, the grid's column names and the state key, but no coin, signal or number. A later snapshot picks the scanner up by itself.

The scanner keeps one folder per version, `v1`, `v2` and so on, in `/home/team/hummingbot/scanner/data/dry_run/scanner/` in the practice machine. In the same snapshot as the strategy pages, the page lists that folder's names with `incus query` (a GET of the instance's files path, which reads only), then reads each version's files with `incus file pull` to standard output. A version has started once its `status.json` or `state.json` exists; a folder holding only its `code/` folder, as an install leaves it before the start, is skipped. Version `v1` is retired: the page passes over its folder by name before reading anything, so none of its files is read, kept or shown, and no page links to it, even while the folder is still in the practice machine. The retired versions are listed in the Scanner's row of `DRY_RUN_TABLE` in `server.py`. Only the newest started version is shown: the page tries the folders newest first and stops at the first that has started, so it reads no file of an older version, and a new version replaces the one before by itself once it starts. Which version that is comes from the folder names, and which strategies it uses from its `status.json`; neither is fixed in the code. From that version the page reads `status.json`, `state.json`, `signals.jsonl`, `trades.jsonl`, `metrics.jsonl` and the start balance line of `code/config_scanner_<version>.yml`, and writes nothing. The metrics feed is optional: a missing or unreadable `metrics.jsonl` never stops the other files from showing. The folder, the file names and every field name and value sit together near the top of `server.py` (`SCANNER_ROOT`, `SCANNER_FIELDS` and the value tables after it), so a change to the format is made there.

`status.json` is one object, rewritten after each check:

| Field | Type | Meaning |
|---|---|---|
| `schema` | number | `1`; any other value reads as a file not read |
| `state` | text | `running` or `stopped` |
| `checked_at` | text or number | time of the last check: ISO 8601 with a zone, such as `2026-12-25T03:05:00Z`, or Unix seconds or milliseconds |
| `check_interval_s` | number, optional | seconds between checks; see Data too old below |
| `coins` | list | one object per coin watched, in the grid's row order |
| `coins[].coin` | text | the coin as shown, such as `BTC` or `1000PEPE` |
| `coins[].cells` | object | one state per strategy id: `off`, `quiet`, `forming`, `long_open`, `short_open` or `skipped` |
| `strategies` | object | one object per strategy id |
| `strategies.<id>.enabled` | true or false | switched on; only these get a progress bar |
| `strategies.<id>.closed_trades` | whole number | closed paper trades so far |

The page names the strategy ids `squeeze-breakout`, `kalman-supertrend`, `amd-po3`, `session-breakout` and `adaptive-volatility-trend`; another id in `strategies` gets a grid column and a progress bar under its id.

`state.json` (`state_schema` 1) is the scanner's working state, rewritten as it runs. The page reads only:

| Field | Type | Meaning |
|---|---|---|
| `pairs` | object | one object per `<strategy id>:<coin>`, such as `kalman-supertrend:ETH` |
| `pairs.*.open_position` | object or null | the open paper trade: `side` (`BUY` long, `SELL` short), `entry_price`, `qty`, `entry_ts` (Unix seconds) and `levels.stop`, the stop set at entry |
| `pairs.*.controller.trade` | object | `stop`, the stop now, and `breakeven`, true once the stop has moved to the entry price |
| `pairs.*.controller.position` | object | `stop_level`, the stop now for Session Breakout, whose controller keeps no `trade` |
| `pairs.*.last_quote` | list | the last `[bid, ask]` the scanner read |
| `pairs.*.last_tick_ts` | number | Unix seconds of that quote |
| `results` | object | per strategy id once a trade has closed: `closed_trades`, `net_pnl_usdt` after fees and funding, and `virtual_balance_usdt` |

`trades.jsonl` holds one object per closed paper trade, appended when it closes; until the first close the file does not exist, which reads as no closed trades. The page reads `strategy`, `coin`, `side`, `entry_price`, `exit_price`, `quantity`, `notional_usdt`, `net_pnl_usdt`, `entry_ts_utc`, `exit_ts_utc` and `close_reason` (`stop`, `breakeven`, `tp3`, `reversal`, `backstop` or `7day_autostop`, shown as Stop-loss, Stop at entry, Final target, Opposite signal, Safety stop and 7-day end). The closed-trade table also shows Holding (minutes), Market direction and Trend alignment from the matching metrics row: holding comes from the feed first and otherwise from `exit_ts_utc` minus `entry_ts_utc`, and the other two show a dash when not recorded.

`metrics.jsonl` is the scanner's trade-quality feed, one JSON object per line, one per trade and rewritten as values become available. A row matches a trade first by `trade_id`, otherwise by the same strategy, pair, side, entry time and exit time when exactly one feed row matches that signature. Repeated `trade_id` rows keep the one with the newest valid `updated_at`, the later line on a tie. The page reads:

| Field | Type | Meaning |
|---|---|---|
| `trade_id` | text | the scanner trade id, matched against a trade id when present |
| `strategy` | text | strategy id |
| `pair` | text | pair such as `ETH-USDT`; `-` and `/` separators read the same |
| `side` | text | `BUY`/`long` or `SELL`/`short` |
| `market_direction_at_entry` | text | `up`, `down` or `sideways`, shown Up, Down or Sideways |
| `trend_alignment` | text | `with_trend`, `against_trend` or `neutral`, shown With trend, Against trend or Neutral |
| `trend_rule` | text | the rule in words, shown on hover of the alignment cell |
| `holding_minutes` | number | minutes in the trade; wins over timestamp arithmetic when present |
| `mae_pct`, `mfe_pct` | number | worst and best percent move while in the trade |
| `underwater_minutes`, `recovery_minutes` | number | minutes below entry and time to recover, for winners |
| `post_exit_move_15m_pct`, `post_exit_move_60m_pct` | number | percent move 15 and 60 minutes after exit |

A value that is not finite, not a positive number where one is required, or absent reads as missing and shows a dash or Not recorded yet, never zero. Holding minutes in the table and analytics are shown to one decimal place.

`signals.jsonl` holds one object per line, appended for every signal, skipped ones included:

| Field | Type | Meaning |
|---|---|---|
| `ts` | text or number | the signal's time, written like `checked_at` |
| `coin` | text | as in `coins[].coin` |
| `strategy` | text | a strategy id |
| `side` | text | `long` or `short` |
| `action` | text | `opened` or `skipped` |
| `reason` | text | the reason in plain words, shown as written (the first 300 characters) |

Missing, partial or old files never break the page:

- **Data too old**: the last check is more than 30 minutes behind the moment the page read the file, or more than three `check_interval_s` when that is longer. The grid, progress and signals still show, under a line saying the states may have changed. A `stopped` scanner reads Stopped however old its last check.
- **Not read**: a `status.json` that is not valid JSON, or not schema 1, makes the card say The scanner's status file was not read, and the status, grid and progress parts say Status file not read; the signals still show.
- **Missing fields**: each part says what it lacks, such as a dash in the status line, Coins not in the status file, Strategies not in the status file, or a dash for a missing closed-trade count. A cell that is missing or holds a state the page does not know shows a dash.
- **Signals**: a missing `signals.jsonl` after the scanner started says No signals yet. An unreadable line is left out and counted under the table. A file over 1 MiB is read from its newest whole lines, as is `trades.jsonl`.
- **Open trades**: a missing `state.json` says The scanner's state file is not there yet; one that is not valid JSON or not `state_schema` 1 says The scanner's state file was not read. A value the file lacks shows a dash.
- **Metrics feed**: a missing `metrics.jsonl` says The metrics feed (metrics.jsonl) is not there yet, so market direction, trend alignment and trade-quality metrics show a dash or Not recorded yet; one that cannot be read says it was not read; unreadable lines are left out and counted under the analytics tables. The rest of the page still works. If `trades.jsonl` cannot be read, the analytics section shows The scanner's trades file was not read, so closed-trade analytics are not shown, while the open-trades line still shows dashes instead of zero.
- **Folder list**: when the practice machine does not answer the folder listing, the card says The scanner's status file was not read and every part says what it could not read.

### Scanner on each strategy tab

Each strategy tab shows one section for the newest started scanner version, with no run card above it: Session Breakout, Squeeze Breakout, Kalman SuperTrend, AMD Po3 and Adaptive Volatility Trend. It is headed Scanner · the tab's name, with the scanner's state (Running, Stopped or Data too old), a Paper chip and the version. Its first line says these are the scanner's own paper trades for that strategy, and that the scanner's balance, results and closed-trade count are its own and never added to a paper run's. Nothing in it changes a run's card or its Dashboard row, and a run's figures are not added to it.

- **Scanner figures**: Paper balance (the strategy's `virtual_balance_usdt` in `results`, or the config's start balance before any trade closes); Closed trades out of 30 (`closed_trades` in `status.json`); Result, the closed trades' net after fees and funding, or No closed trade yet; and Open trades, with their unrealised total before fees and funding.
- **Open trades**: that strategy's open paper trades, in the Scanner tab's columns without Strategy, each coin opening the same daily-chart accordion as the Scanner tab's.
- **Closed trades**: newest close first, the latest 50, with the Manila time it closed, holding minutes, coin, side, market direction, trend alignment, size, entry and exit price, Fee (the trade's whole fees, entry and exit together), Total value (the paper balance after the close), result after fees and funding, and why it closed; No closed trades yet before the first. Holding comes from the metrics feed first and otherwise from the trade's timestamps; market direction and trend alignment show a dash when not recorded.
- **Trade analytics**: the same read-only analytics blocks as the Scanner tab, scoped to this strategy, with pair filter links and the By pair table for its pairs; the chosen pair keeps the scope on the open-trade links and signals pager.
- a footer with the version's folder and a link to the Scanner tab.

A strategy the version's `status.json` switches off, or does not list, shows Not used by the scanner and says it is switched off in that version, with no figures. Before any version has started the section says Scanner not started yet, and when the records could not be read it says so. On a phone the figures take two columns and each trade is a block of labelled values.

### On the Dashboard

The Dashboard's Dry runs card, below Bots, is one enlarged card with one row per strategy, in the Dry Runs tab order. Its heading, Dry runs · paper money, opens Dry Runs (the Scanner tab), and its note says the money is paper and counts in no other Dashboard figure: not in Start Balance, Current Balances, Current P&L, Accounts or Bots. Each row opens its strategy's tab and shows the strategy's newest run that has started; its row names the version and its pair, such as Run v3 · BNB-USDT, and shows that run's figures alone, never added to an older run's. Before any later run has started the row names no run, and its position reads Not read. Each row shows, from the same Dry Runs snapshot as the tabs:

- the strategy's name, its state pill (Not started until `state.json` exists; Stopped when the practice machine's Docker shows the paper runner not running; Data too old when the newest tick in `state.json` (`last_tick_ts`, or `last_processed_ts` in Session Breakout's runner) is more than 10 minutes behind the moment the file was read; otherwise Running) and the run's pair
- Paper P&L after costs in USDT and as a percent of Start capital, once a paper trade has closed (the paper balance minus Start capital, so after fees and funding), or No closed trade yet
- Start capital and the paper balance
- closed trades out of 30, such as 1 of 30 trades
- the open position now: long or short, with its unrealised result at the snapshot's last candle close for that pair when one is cached, before fees and funding; or none
- the time left of the run's 7 days from `deadline`, such as 6d 5h left of 7 days, or 7 days ended once it has passed; a missing deadline, or one more than 7 days and an hour away, is left out
- a totals line under the rows: the paper balances added, the P&Ls added, the closed trades of the runs that were read, and the open positions

## Server stats

The Dashboard's last row, Server stats, shows the host's health and the practice machine's. It only displays: it has no buttons and changes nothing. It shows no address, user name, folder, key or process command.

Main server:

- **Memory available**: `MemAvailable` from `/proc/meminfo`, in GB and as a percent of `MemTotal`. Available counts memory held only as cache as usable, like the available column of `free`; free memory alone looks far lower.
- **CPU**: percent busy between two `/proc/stat` readings (over the last minute, or the first few seconds after the page service starts), and the 5-minute load average from `/proc/loadavg` against the core count, such as Load 6.35 of 12, with the 15-minute average under it.
- **Disk free**: free space on `/` in GB and percent, as `df` reports it: space available to programs, out of used plus available.
- **Bots**: containers running out of all containers in the host's Docker, and how many are unhealthy (a failing health check) or restarting (restarting now, or restarted within the last 15 minutes), named when there are any.
- **Uptime**: from `/proc/uptime`, with Restart needed since its date when `/var/run/reboot-required` exists.

Practice box (`openrig-sandbox`):

- **Memory used**: the instance's memory use against its limit, from `incus query /1.0/instances/openrig-sandbox/state`.
- **Disk free**: `df` on `/` inside the instance.
- **Bots**: the instance's own Docker containers, counted as above.

GB are binary gigabytes (1024³ bytes), the unit `free -h` and `df -h` print as G. Docker is asked only for each container's name, state, health and restart count with `docker inspect --format`, so no settings, environment or command is read.

Each reading with a limit shows OK, Watch or Act as a word beside its colour. The limits sit together in `SERVER_STATS_LIMITS` near the top of `server.py`:

| Reading | Watch | Act |
|---|---|---|
| Memory available | under 10 GB | under 5 GB (the host has no swap, so running out stops programs) |
| Load, 15-minute average | above 12 | above 18 |
| Disk free, main server and practice box | under 20% | under 10% |
| Practice box memory | above 80% of its limit | above 90% |
| Containers | | any unhealthy or restarting |

A background thread takes every reading once a minute (`SERVER_STATS_INTERVAL_S`), so a page never waits for one. The row says when it was last read, in Manila time, and the page fetches `/dashboard/server-stats` each minute and swaps in just this row, without reloading. A reading that fails shows not available in its own tile, never 0 or an older number. When the last reading is more than three minutes old (`SERVER_STATS_STALE_S`), every tile shows not available beside the time it was read, and the page does the same when it has not fetched the row for three minutes.

## Account balances

Each Dashboard card with a strategy shows its Balances under Venues: one row per venue in the strategy, listing only the non-zero balances for assets named by the strategy pairs (each pair's base and quote). Amounts are shown to two decimal places, and BTC (Hyperliquid's UBTC included) to five, since 0.01 BTC is worth hundreds of dollars. Other coins the account holds, and zero balances, are left out. A venue with no key file on the host says No keys on this host. A venue whose key file exists but whose exchange refused the request, such as a failed login or a rate limit, says Unavailable instead of showing an empty wallet. A venue with nothing non-zero for the strategy pairs says no balance. A card with a script but no venue account says there is no strategy venue to ask.

The Accounts page lists every connector key file across the running bot containers, using the bridge's password-free `connectors` command. A key file missing from the balances answer gets a card marked unavailable. KuCoin is left off: its spot, perps and Vault connectors (`kucoin`, `kucoin_perpetual`, `kucoin_vault`), key-backed or label-only, get no card and count in neither the Total Balance nor the Connected count, so the Dashboard's account tiles leave them out too. A Total Balance at the top sums every card's USDT equivalent. Each card is titled by the venue name, shows the connector id when unlabeled (otherwise the account chips and identity lines), a prominent USDT total, and a colorful pie chart with a legend for balances worth at least $1, including non-stable holdings such as BTC on Vault cards. On a Spot or Perps card whose connector is in a live strategy (the bot program is running inside its container, not sleep infinity), the top right shows a green filled dot beside that container's name, such as hb2 on Bitget and Bybit while Spot XEMM runs there; a stopped bot, a standby container, or a Vault card shows no mark. Dust under $1 stays in the card total and off the chart. Stables (USDT, USDC, USD, FDUSD, USDE, DAI) count as $1; other assets use the latest bot fill price in one of those quotes from the strategy SQLite files, and when no fill exists the local Hummingbot API market rate for that asset against a stable quote. Assets with no price source are left out of the USDT total and the pie. The same ten-minute cache and bridge call serve both pages, so opening Accounts after Dashboard does not multiply exchange requests for a container that was already fetched.

They come from the host bridge mounted inside each bot's container. `hb_bridge.py balances` is the same code path as the Hummingbot client's `balance` command; it decrypts every connector that has keys and asks each exchange, and the Dashboard card then keeps only the strategy's venues. `hb_bridge.py connectors` lists the connector key files without a password and without calling an exchange; Accounts calls it once per bot, and a Dashboard card calls it only when a strategy venue is missing from the balances answer, to tell a missing key file from an exchange refusal. The page makes one balances call per bot, whether or not the bot program is running, since the bridge needs the client password rather than a live strategy. Asking the bridge for just the strategy venues would take an edit to `hb_bridge.py` on the host, which this change does not make.

The page service runs as root and reads the bridge's password file on the host for each fetch. The password is passed to the bridge on its standard input. It never appears on the page, in a query string, in a file, or in a log line. A result is reused for up to ten minutes for the same container, so opening the page again does not multiply the exchange calls. The amounts are as the exchanges report them, shown to two decimal places (BTC to five), with no conversion between assets. Rounding is for display only: each USDT value and total on Accounts is worked out from the unrounded amount, so 0.00642318 BTC shows as 0.00642 and is priced as 0.00642318. A balance that would show as zero at its places is left out, as before.

Dashboard, type page and Accounts page requests serve the last known snapshot immediately and refresh it in the background, so a browser hit never waits on bridge, SQLite, or Docker work. The type pages reuse the Dashboard snapshot and add no bridge or exchange work of their own; the Spot XEMM page reads the leftover tracker's file on each visit, and the Perps XEMM Profit and positions page opens the recorded perp runs' trade files read-only, reusing each reading until the file changes; Dashboard reads the Dashboard, Accounts and Dry Runs snapshots and adds none of its own; its Server stats row comes from a separate background reading (see Server stats). When a BTC Spot Directional bot exists, that Dashboard snapshot also reads the bot's controller settings and state file read-only and fetches the daily candles cached for ten minutes, so the chart does not add work to a type page request. Each snapshot shows how old it is. A container whose bridge keeps failing is skipped for the same ten-minute window and keeps any last good balances instead of spending the bridge timeout on every rebuild. Balance sweeps run at most three at a time across containers: one at a time made a cold Accounts build wait about 2.5 minutes for five containers, while starting all five together on a busy host ran them past the bridge's time limit and all failed. The password-free `connectors` listing starts no exchange calls and runs on its own limit alongside the sweeps, so it never queues behind them. Each call is allowed about 140 seconds inside the container (with a 150-second client ceiling), because a full multi-exchange sweep on this host often needs 16–22 seconds and its login step alone can take about 40 seconds.

A missing password file, a bridge timeout, or a bridge error with no earlier result makes that card's Balances say the balances are unavailable, while the rest of the page still loads. On Accounts, a failed balances call still lists the container's key files as unavailable when the connectors command answers.

A Vault row with a public `address` and a `network` is a wallet vault, not an exchange login. Its label-only card takes its balances from `wallet-balances.json` beside `labels.yml`, which `walletbal.py` in the same folder writes from public chain data. The page never calls a chain itself, never opens a key, and serves the last saved file. Each Accounts build starts a background refresh that runs `walletbal.py` as the file owner (`hummingbot`) at most once per ten-minute window, in its own process group with a 90-second timeout so a slow chain never delays the page or leaves the script running. After a rewrite it restores the file's ACL mask as the owner (`setfacl -m m::rw`), because `walletbal.py` writes the file 0600. A failed refresh logs a warning and keeps the last good file. The file holds one entry per label id with the wallet's `address`, `network`, `assets` (symbol and amount), `fetched_unix` and `ok`. The card uses an entry only when `ok` is true and its address matches the label (EVM addresses without regard to case, Solana addresses exactly). A row whose connector is `wallet` is titled by its label `name`. The holdings are priced like any other Vault card and join the Total Balance. A wallet with no saved entry, a failed read, or an entry for another address says Balances unavailable right now. A read with no holdings says No non-zero balances reported with its age. A missing or malformed file counts as no entries. A Vault row with no address, such as an exchange main account with no key file on this host, stays a label-only card with no balances.

## Notes and Tasks data and write guard

Notes, tags, `note_tags` and tasks are stored in one SQLite file, `data/notes.db`, beside `server.py` (the path can be changed for tests). The tables match cg-dashboard's notes, tags, note_tags and tasks columns. Tasks belong to the fixed lists `hummingbot` and `duma`. The file is created with mode 600 so only the page service reads it. Once each Manila day a copy is written to `data/backups/notes-<date>.db` and only the newest 14 copies are kept.

Only `/api/notes`, `/api/tags` and `/api/tasks` accept POST, PUT and DELETE. Each write must send `Content-Type: application/json`, or it is refused with 415; a write anywhere else is refused with 405. Every route refuses a request whose Host is a host name other than an IP address or `localhost` with 403, and JSON responses are sent with `Cache-Control: no-store`. Limits match cg-dashboard: note title 200 characters, body 100,000 characters, 10 tags per note, and tags of 1 to 32 letters, numbers, `-` or `_`.

## Run

Python 3 only. No extra packages. The process starts background refreshes for both pages as soon as it listens.

```
python3 server.py
```

Then open http://127.0.0.1:8091 on that same machine.
