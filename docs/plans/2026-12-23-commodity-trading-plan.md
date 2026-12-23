# Commodity trading: design

Status: **step 1 and the log parser are being built, against mocks** (user, 2026-12-23: no real trade log yet,
work from specs or mocks and adjust once there is one). Branch `feat/commodity-trading`, cut from
`feat/cockpit-a2` (33c99a6).

## Goal

1. **BUY HERE:** at a station, say what to buy, how much, where to sell it and what it earns, for the
   free hold and the wallet of the moment.
2. **LOOP:** propose repeating circuits, let the pilot pin one, then follow it stop by stop.

The app only advises. It never buys, sells or sends an input to the game from this feature.

## What the data gives

Checked on 2026-12-23 against the live UEX API (game version 5.0.0).

| Fact | Finding |
|---|---|
| Prices | `commodities_prices_all`: every price in one call, about 1.1 MB, 2,609 rows, 135 terminals. Server cache 30 min |
| Key | The read calls used here answered without a key, although the documentation says a bearer token is required. It may be enforced one day |
| Limits | 120 requests/min and 172,800/day (documentation). `UexDistances` already stops at 100/min |
| Buy side | `price_buy`, `scu_buy` (stock), `status_buy` 1 (empty) to 7 (full) |
| Sell side | `price_sell`, `scu_sell` (probably capacity, see below), `scu_sell_stock`, `status_sell` 1 (empty, wants cargo) to 7 (full, no demand) |
| Age | `date_modified` per row. Buy prices: median 1.8 days, 90 % under 3.6 days, 97 % under 7 days |
| Flags | `is_illegal`, `is_volatile_qt`, `is_volatile_time` (commodities); `container_sizes` (price rows); `is_auto_load`, `has_freight_elevator` (terminals) |
| Distance | `terminals_distances`, whole Gm; missing in the same orbit (WP28 fallback applies) |
| Wallet | `ActorState.uec_balance` is already read and published in `cockpit.values` |

**Terms of use** (read 2026-12-23). No formal data licence is published. The API documentation allows use in
any project, open or closed source, free or paid. The website itself is for personal, non-commercial use.
The terms (section 5) give no guarantee of accuracy, and access can change or be withdrawn at any time.
Attribution is not required and redistribution is not addressed. So: prices are fetched live and cached
locally, never committed or shipped with the app, and the page credits UEX.

**What a 0 means.** UEX does not document it. In the live data of 2026-12-23 (2,588 rows on live terminals):
- Every row has a price on exactly one side. `price_buy` 0 = not sold to players there; `price_sell` 0 = not
  bought from players there.
- No row = not traded there, or never reported: UEX does not tell the two apart. Both are "not offered".
- A buy price with `scu_buy` 0 = out of stock (4 rows, all `status_buy` 1).
- `scu_sell` 0 on a row with a sell price (1,604 of 1,894, all `status_sell` 1) = amount unknown. The station
  does buy the goods; 1,307 of these rows even have a stock figure.
- `scu_sell`, when filled, is almost always `scu_sell_stock` x 7 / `status_sell`. It looks like an estimate of
  the station's total capacity, not a reported demand. Room left would then be `scu_sell` - `scu_sell_stock`
  (0 at status 7, "no demand"). This is a deduction, to check against a terminal in the game.

**Unverified**
- `scu_sell` as an estimated total capacity (above): the documentation does not define it.
- That stock and demand figures match the live game: they are player reports.
- That `uec_balance` is filled in the live 5.0 game (seen only in the mock and tests).
- Game.log trade lines (next section): one player's findings, not seen in a log of ours.
- Prices moving while one player sells a full hold: no model, so real profit can be lower.

## Game.log trade lines (measured by others up to 4.10, unverified on 5.0)

Sources, facts only, no code copied: SubliminalsTV-Projects/sc-overlay (533 logs), krt-profit/basetool (217 buys, 90 sells),
voidput/sc-telemetry, T3SoD/NexusApp; Aurelius-Draco/sc-5-data-guides for 5.0. A real 5.0 log with one buy and one
sell is still needed: shops changed in 5.0.

- **Buy** `SendCommodityBuyRequest`: `price` (total), `shopPricePerCentiSCU`, `resourceGUID`, `autoLoading` (1 hold, 0 freight
  elevator), `quantity[6400.000000 cSCU]`, `shopName`, box data. Total = unit price x cSCU in all 217 buys.
- **Sell** `SendCommoditySellRequest`: `amount` (total), `resourceGUID`, `quantity[64]`, **no unit: already in SCU, never divided**.
  It is a ceiling (boxes may be part full) and box data is often empty: trust the total, the volume is then unknown.
- **Refusal** `RmToken_CommodityTransactionResponse`: `result[...]`, `type[Selling]`. Seen 158 to 565 ms after the request.
  Success logs nothing.
- So a request is a trade when the wallet moves by its amount, or, with the wallet unknown, when no refusal of the same
  direction follows within 10 s (others use 2 to 10 s). A refusal cancels the oldest pending request of its direction.
- The commodity is a GUID and UEX's `uuid` field is empty for all 209 commodities. Opening a kiosk may log
  `commodityName[ResourceType.<Name>]` (up to 4.10). Otherwise price, amount and station narrow it down, the pilot
  confirms once and the app remembers the GUID locally.
- Trades are not repeated after a reconnect; the older log is under logbackups.
- `<Vehicle Destroyed>`: the trade cargo aboard is lost. Prices before a trade and station stock are not logged.
- Never parse, store or publish the player handle or ids. Trade events stay in `scfm/trade/log_events.py`.

## Rules

- **Budget:** `uec_balance` × a budget share (25 / 50 / 100 %, default 50 %), so that one bad sale does
  not empty the wallet. Balance unknown: quantities ignore the budget and the panel says so.
- **Hold:** contract cargo comes first. Room for trade = capacity − the contract route's `peak_scu`
  (no contracts: the whole capacity). Capacity is `missions.capacity.capacity_scu`, else
  `cargo.capacity_scu`. The manual cargo log (`cargo.loaded_scu`) is not used: the cockpit can no
  longer correct it (cockpit WP14), so an old value would shrink the room for good. Trade cargo on
  board is counted from step 3 (BOUGHT / SOLD) on.
- **Quantity** = min(room, budget / buy price, stock, room left at the sale station when known). Room unknown: no limit, and
  the row says so.
- **With active cargo contracts,** BUY HERE lists only goods that sell at a later stop of the contract
  route: extra profit with no detour. Loops are off until the contracts are done.
- **Ranking:** profit per hour = profit / (flight time + handling time). Flight time uses the haul
  route's estimate; handling is a placeholder of 10 min per stop, to tune with real runs. Another key
  ranks by profit per run.
- **One row per commodity:** its best sale place under the chosen rank, with up to 3 other places
  in `others`.
- **Refresh:** every 10 minutes while buys are shown (prices are cached 30 min, ages move on). The
  rows stay up meanwhile, and also when the refresh fails (it is retried after a minute).
- **Price age:** always shown. Amber over 3 days; over 7 days excluded. The older of the two prices counts.
- **Left out by default:** illegal goods, other star systems, `status_buy` 1, `status_sell` 7.
- **Loops** (superseded by "Multi-stop loops"): 2 or 3 stations, starting here, profit on every trading leg, one empty leg allowed. The app
  proposes the best 5; the pilot pins one. Building one by hand comes later.
- **Following a pinned loop:** next stop, what to sell, what to buy. Figures are recalculated on each
  landing with fresh prices; a leg that lost its profit turns red and offers the best replacement.
- **Trade cargo on board** is not in the telemetry. The pilot taps BOUGHT / SOLD, prefilled with the
  advised quantity. When the wallet moves by a matching amount while landed, the key is highlighted;
  it is never pressed for them.

## Cockpit

A third key in the HAUL panel: **HAUL · CONTRACTS · TRADE**. The panel now appears when a cargo contract
is active; it would also appear when landed at a trading station or with a loop pinned.

- **TRADE, landed:** the 3 best buys as large rows: commodity, quantity, sale station, profit, price age.
  Tapping a row shows prices, stock, demand and distance.
- **TRADE, LOOPS key:** the proposed loops, one row each: stations, profit per lap, time per lap. Tap to preview, then PIN.
- **TRADE, loop pinned:** the next-stop card already used by HAUL, with sell and buy lines.

**UI as built (step 2).**
- TRADE has two keys, **BUY HERE · LOOPS**. BUY HERE needs a landing at a trading station; LOOPS alone
  is left when only a pinned loop keeps the panel up (in flight, on foot, any station).
- Ranked PER HOUR, rows and proposals lead with profit per hour ("/h"), the per-run or per-lap profit
  beside it; PER RUN leads with the profit.
- A proposal row: figures, lap time, distance, then its stations with stop numbers. Tap = preview,
  with PIN and ALL LOOPS. A pinned loop has SKIP STOP and UNPIN.
- Preview and pinned reuse HAUL: the hold bar (one slot per stop, filled with what is on board when
  leaving it; tab edge green = sell, amber = buy, both edges = both), the stop card (buys left, sells
  right, as in HAUL; unit price; a buy line carries the number of the stop where it is sold), the other
  stops as rows in the order they come (tap = show on the card, ⌖ NEXT = back). Lap profit and time
  are in the header.
- The card shows the current stop, else the quantum target when it is in the loop, else the next stop.
  At the start of lap 1 the first stop shows no sales.
- `unsold` cargo: one amber line, "No buyer:" plus commodity and quantity, in preview and
  pinned; nothing when the list is empty or missing.

Usual limits: English, values ≥ 22 px, touch ≥ 48 px, no unit text for cargo amounts.

## Code

| Module | Role |
|---|---|
| `scfm/trade/prices.py` | UEX prices and commodities, cached 30 min, through the shared client and its rate limit |
| `scfm/trade/advice.py` | Pure functions: quantity, buys here, loops |
| `scfm/trade/service.py` | Watches the hub, publishes `trade`; pinned loop and trade cargo saved in the cache folder |
| `scfm/ui/server.py` | `POST /api/trade` (pin, unpin, bought, sold, budget, ranking) behind the existing guard |

A place can have several commodity terminals (Lorville lists Waste twice at two prices), so trading matches
a place to all its terminals, unlike `_terminal_matches`, which keeps one. Loop search over all current
prices takes well under a second; distances are fetched only for the best candidates.

## Formats

Hub key `trade` (published by `scfm/trade/service.py`):

```
{"status": "none" | "loading" | "ok" | "unavailable",   # none: not at a trading station
 "message": str,                                        # unavailable only
 "place": str, "rank": "hour" | "run", "budget_share": 0.25 | 0.5 | 1.0,
 "budget_auec": int | None,                             # None: wallet unknown
 "room_scu": number, "on_route": bool,                  # on_route: limited to the contract route's stops
 "buys": [{"commodity", "sell_place", "sell_system", "quantity_scu", "price_buy", "price_sell",
           "cost_auec", "profit_auec", "profit_per_hour" | None, "distance_gm" | None,
           "flight_time_seconds" | None, "flight_time_source", "stock_scu",
           "sell_room_scu" | None, "age_days", "stale": bool,
           "limited_by": "room" | "budget" | "stock" | "sell_room",
           "others": [{"sell_place", "price_sell", "profit_auec",       # at most 3, best first
                       "profit_per_hour" | None, "distance_gm" | None}]}]}
                                  # buys: one per commodity, best first, at most 10
```

`POST /api/trade`: `{"op": "budget", "value": 0.25 | 0.5 | 1.0}` or `{"op": "rank", "value": "hour" | "run"}`.

Trade log events (`scfm/trade/log_events.py`), from the unverified lines above:

```
TradeRequest(kind "buy" | "sell", at, guid, quantity_scu | None, amount_auec | None,   # total
             unit_price | None,                                                        # per SCU
             auto_loading | None, quantity_certain: bool, shop_name | None)
TradeRefusal(kind "buy" | "sell" | None, at, result)
ConfirmedTrade(request, amount_auec | None, at, wallet_confirmed: bool)
```

`TradeMatcher` confirms a request when the wallet moves by its amount (within 30 s), and drops it on a refusal
line (within 10 s). With the wallet unknown since the request, no refusal within 10 s counts as done
(`wallet_confirmed` False). Otherwise the request expires into a BOUGHT / SOLD prefill. `quantity_certain` False
means the quantity is a ceiling (sell) or unknown.

A UEX distance of 0 between two different places is a same-orbit pair and takes the WP28 estimate.

A trade whose GUID is unknown takes the commodity of the one advised line with its amount (5 %). When several
lines cost about the same, as they do when the budget is the limit, the one with its quantity (5 %) too. Still
several, or none: no commodity, and the pilot's press names it.

**Trying it without the game.** `scfm --mock trade` (`scfm/mock/trading.py`) flies a round trip at live UEX prices
and writes trade lines in the shapes above, so it tests the app, not the real log format. In replay and mock
mode the core restamps Game.log lines with the current time before the matcher sees them: it compares them with
wallet movements, which happen now.

## Multi-stop loops (step 2, user 2026-12-23: multi-stop, UI modelled on HAUL)

This replaces "2 or 3 stations" in Rules. A loop starts here, visits 2 to 5 stations (this one included) and comes
back. At each stop: sell, then buy. Goods may be sold at any later stop of the lap, not only the next one, and
several commodities may share the hold. Never more on board than the hold takes; purchases never exceed the budget
plus what the lap has already earned back. Every stop must buy or sell something. The same exclusions as BUY HERE.

- **Search:** a bounded search (beam) on profit and handling time, then distances for the best candidates only, then
  the chosen rank. Best 5, no two with the same set of stations. A stated approximation, not the proven best.
- **Pinned loop:** saved to disk. Kept when away from a station. Arriving at the next stop makes it current; leaving
  it moves on. Skipped stops can be passed by hand. Prices refresh at each stop: quantities are recalculated for the
  stations left, the order is kept. A lap that no longer earns anything is flagged, never replaced on its own.
- Active cargo contracts: no loop is proposed, a pinned one is paused.

Hub key `trade_loops`:

```
{"status": "none" | "loading" | "ok" | "paused" | "unavailable", "message": str,   # message: unavailable only
 "loops": [Loop],                        # proposals from here, best first, at most 5
 "pinned": Loop | None, "current": int | None, "next": int | None, "lap": int}     # indexes in pinned.stops
Loop = {"id": str, "profit_auec", "profit_per_hour" | None, "time_seconds" | None, "distance_gm" | None,
        "peak_scu", "capacity_scu", "invest_auec", "stale": bool, "losing": bool, "stops": [Stop],
        "unsold": [{"commodity", "scu", "cost_auec"}]}   # aboard with no buyer left in the lap; normally empty
Stop = {"place", "sells": [{"commodity", "quantity_scu", "price", "amount_auec", "bought_at": int}],
        "buys": [{"commodity", "quantity_scu", "price", "cost_auec", "sell_at": int, "age_days"}],
        "load_after_scu", "load_by_commodity": [{"commodity", "scu"}],
        "leg_distance_gm" | None, "flight_time_seconds" | None, "flight_time_source",   # leg INTO this stop
        "services": {...} | None}
```

`stops[0]` is where the loop starts; its leg and its `sells` belong to the return, so the first lap has nothing to sell
there. `POST /api/trade` also takes `{"op": "pin", "value": id}`, `{"op": "unpin"}`, `{"op": "skip"}`.

**Settled while building** (`scfm/trade/loops.py`, `loop_service.py`)
- **Loaded by hand:** at most 3 buy lines a stop. A line earning less than 1,000 aUEC, or 1 % of the lap's profit,
  is not advised; its room and money go to other lines. Both figures are placeholders to tune.
- **Distances:** on the live data of 2026-12-23 they depend only on the pair of orbits, either direction, and none
  exists inside an orbit. Cached by orbit pair; same-orbit legs are estimated; at most 40 new lookups a search.
- **One price** per side, commodity and place: the best one.
- **Progress:** when nothing is recorded at a stop, the advised cargo counts as bought once the pilot leaves the stop. Losing the
  link changes nothing. Landing again where you just left counts as being back.
- **Recalculation:** on arrival and on skip only, with wallet x share plus what the cargo aboard will earn. A stop
  may end up with nothing to do.
- **No buyer left** (skip or refresh): the cargo moves to the best later stop with room. None: it stays in
  `load_by_commodity`, with no sell line and no buy line, so no station is named. It is listed in `Loop.unsold`, and
  `losing` then means a real loss.
- **Saved** in `trade_loop.json` next to the trade settings. `lap` is 0 with nothing pinned.


## BOUGHT / SOLD (step 3)

The app keeps a **ledger of the trade cargo aboard**. The pilot records it; the app only prefills. Nothing is ever recorded
from the wallet or from Game.log alone.

**Ledger** (`scfm/trade/cargo.py`, saved in `trade_cargo.json`): lots of commodity, quantity, cost, place bought.
- BOUGHT adds a lot. SOLD takes from the oldest lots of that commodity; selling more than is aboard is refused.
- UNDO takes back the last step (up to 10, saved), from anywhere. A step is one record (bought, sold, a correction, a clear),
  or everything assumed on leaving one stop (kind `assumed`, below). CLEAR empties the hold (ship lost); it can be undone too.
  - Steps go back in order, last first. A correction of an assumed lot is its own step, on top of the assumed one.
  - Undone after the stop was left, the stop's advice is not taken as done again: an undone sale puts the cargo back aboard at
    its old cost and confirmed state (the loop finds it a later buyer, or lists it in `unsold`), an undone purchase removes the lot.
    Landing there again shows fresh advice.
  - Refused when putting the cargo back would overfill the hold.
- A double press records once: the same operation, commodity, quantity and amount within 1 s. UNDO, a correction or CLEAR in
  between makes the next press a new one.
- A quantity is a positive number of SCU, at most the hold. An amount is a whole number of aUEC >= 0; when omitted, quantity x advised price.
- Profit = sale amount minus the cost of what was sold. An unconfirmed lot counts at its advised cost.

**Room:** BUY HERE and new loops use capacity minus the ledger (and minus `peak_scu` with contracts), never below 0.

**With a loop pinned:**
- At the current stop each advised line can be recorded. A recorded line replaces the advice: the rest of the lap is
  recalculated with what is really aboard, order kept, and lines already recorded are not advised again.
- Leaving a stop where **at least one** buy or sell was recorded: only the recorded ones count.
- Leaving a stop where **nothing** was recorded: the advice is taken as done, as in step 2, but its lots are
  `confirmed: false` and stay correctable (BOUGHT on such a lot, where it was bought, sets the real quantity and cost; 0 removes it).
  Everything assumed there, sales and purchases, is **one UNDO step** (`assumed`), saved like the others. Leaving a stop where
  nothing was advised adds no step.
- Cargo aboard before the pin is not part of the loop: it only takes room. It is offered for sale at a stop that buys it.
- UNPIN keeps the ledger.
- A loop pinned by step 2 (`trade_loop.json` of the old shape) is dropped at load; the pilot pins again.

**Hint:** one at a time, only prefills and highlights a key. It goes away when recorded, dismissed, replaced or on leaving the station.
- `log`: a trade confirmed by `TradeMatcher`; it wins over `wallet`. A refused trade never makes a hint.
- `wallet`: landed at a trading station, the wallet moved and exactly one advised line, at its advised quantity, is within 5 % of the
  move. Several candidates: no hint. The wallet move becomes the prefilled amount.
- **GUID to name:** the log gives a GUID. When the pilot records a trade from a `log` hint, the app remembers GUID -> commodity in
  `trade_guids.json`. An unknown GUID still gives a hint: `commodity` None, or the one advised line that fits.

**Game.log lines** come from the tail the core already runs (`scfm/gamelog`), through a callback; no second reader. Lines read before
the app caught up with the file are history: they teach nothing and make no hint. A log reset drops pending requests.

Hub key `trade_cargo`:

```
{"loaded_scu": number, "cost_auec": int, "profit_auec": int,        # profit: since the last CLEAR
 "lots": [{"id": str, "commodity", "scu", "cost_auec", "place", "confirmed": bool}],     # oldest first
 "aboard": [{"commodity", "scu", "cost_auec", "confirmed": bool, "price_here" | None}],  # one per commodity;
                                                       # price_here: what the current station pays, None: not bought here
 "hint": {"id": str, "kind": "buy" | "sell", "commodity" | None, "scu" | None, "amount_auec" | None,
          "source": "wallet" | "log"} | None,
 "undo": {"kind": "buy" | "sell" | "set" | "clear" | "assumed",                        # assumed: commodity and scu None
          "commodity" | None, "scu" | None} | None}
```

In `trade_loops.pinned.stops[current]`, each `buys` / `sells` line gets `"recorded": bool`; a recorded line shows the real quantity and amount.
A buy line's `sell_at` is `null` when no stop of the loop is planned to take it (a recorded purchase the loop has no buyer for).

`POST /api/trade`, same guard, bad value = 400:

```
{"op": "bought", "value": {"commodity", "scu", "amount_auec"?, "hint_id"?}}
{"op": "sold",   "value": {"commodity", "scu", "amount_auec"?, "hint_id"?}}
{"op": "set",    "value": {"id": lot id, "scu", "amount_auec"?}}          # correct a lot; scu 0 removes it
{"op": "undo"}   {"op": "clear"}   {"op": "dismiss", "value": hint id}
```

**Cockpit**
- Current stop card and BUY HERE rows: a BOUGHT or SOLD key (48 px or more) on each line. One press records the prefilled quantity; the line then
  shows a check. Tapping the quantity opens an editor in the panel: minus and plus keys, MAX, amount, OK, cancel.
- A hint lights its key and prefills it; its source is an icon, not a sentence.
- ABOARD: the trade cargo with its cost, SOLD where the station buys it, unconfirmed lots in amber, UNDO, and CLEAR with a second press
  to confirm.

**UI as built (step 3).**

- Keys: BUY HERE rows, the current stop's card while landed there, and ABOARD lines the station buys. None in preview, on
  other stops or in flight. A key reads BOUGHT or SOLD, the quantity beside it opens the editor. Pressed: locked, then a check.
- A refusal stays as a red line in the panel; the line and its key stay.
- Keyed card lines put the price and sale stop under the name. With 5 stops the other stops' rows lose flight time and
  services first.
- ABOARD is a third key beside BUY HERE and LOOPS: the hold bar shows the planned loop and the card the stop, neither
  shows the ledger, its cost, UNDO or CLEAR. Header: profit since the last CLEAR and the cargo aboard. An unconfirmed lot
  is amber with a check (as listed) and a pencil (quantity, cost, 0 removes it); the quantity key beside SOLD is how much
  to sell. Seven goods a page, a hinted line first; no scrolling and no BUDGET key there.
- The ABOARD key has an amber mark while a lot is unconfirmed or the latest step is an assumed stop; UNDO then reads LAST STOP.
- Editor: ±1, 8, 32, 128, MIN, MAX; the amount opens a keypad, AUTO returns to quantity x price.
- Hint: its icon on the lit key, its amount and dismiss among the top keys; without a matching line, a row of its own.

## Box sizes (user, 2026-12-23)

UEX price rows carry `container_sizes` ("1,2,4,8,16,24,32") for each side. Measured on the data of 2026-12-23: of 715 buy offers, 147
(21 %) have no box of 1 (smallest 2, 4, 8, 16 or 24) and 14 give no sizes; of 8,268 profitable pairs none has no common size, 594
accept only some of the sizes sold. That the game refuses other sizes at the sale is unverified.

- **Usable sizes** of a purchase = sizes sold here that the sale place accepts. One side unknown: the other side's sizes. Both unknown:
  no restriction, as before. No common size: the pair is left out.
- **Quantity:** after every other limit, the largest amount that whole usable boxes add up to (75 with 8, 16, 24, 32 gives 72). Nothing
  fits: no line. Never rounded up. The same in BUY HERE, loops and the recalculation of a pinned loop.
- **Boxes to take:** the fewest that make the quantity, largest first where equal.
- The ledger takes any quantity the pilot records: it says what happened. Cargo already aboard has unknown boxes: its sale is not
  restricted.
- Not covered: the largest box the ship itself can load.

Formats: a `trade.buys` row and a loop `buys` line (not recorded) get
`"boxes": [{"size": int, "count": int}]` (largest first; empty when the sizes are unknown) and
`"max_box": int | None`, set only when this shop sells a larger box that the sale place refuses. `others` rows in `trade.buys` get
their own `quantity_scu`, which can differ, and `profit_auec` follows it.

Cockpit: the boxes are shown where the quantity is decided (stop card and BUY HERE), with a box icon, as "2×32 1×8". `max_box` is an amber mark: the
pilot must not take larger boxes. Nothing is shown when the sizes are unknown.

**UI as built (boxes).** A crate icon, the amber "≤16", then "2×32 1×8": on the focused stop card (a second line under the name,
price beside the name), on BUY HERE rows (a line of their own) and in the quantity editor. The list shows only while it adds up to
the quantity on screen, so a changed or hinted quantity and a recorded line show none; "≤16" stays. On a card line with keys, a
list too long (seven sizes) ends in "+N"; the editor has it whole. Other stops' rows show no boxes.

## Steps

1. Prices and buys here (logic, tests, hub key), then the TRADE view.
2. Loops: search, pin, follow.
3. BOUGHT / SOLD and the wallet hint; Game.log detection, built on mocked lines, adjusted on a real log.
4. Send prices to UEX (agreed 2026-12-23), see below.

Later: hand-built loops, routes mixing contracts and trade with detours, several commodities in one hold.

**Proposed, not decided** (ideas from a review of ArkanisCorporation/ArkanisOverlay, PolyForm Noncommercial: no code copied)
- **Where to sell the rest** of the cargo aboard, outside a pinned loop.
- **Real stop times:** learn the handling time from arrival and departure, instead of 10 min per stop.

## Sending prices to UEX (step 4)

UEX lives on player reports ("datarunners"), sent through `POST data_submit`.

- **Account:** the pilot's own datarunner key (`secret-key` header) and an app bearer token. Typed by the pilot,
  stored like the telemetry passphrase, never logged, never published on the hub. No key: the feature is hidden.
- **Source:** only what was read on the terminal screen, by OCR of a screenshot the pilot asks for. Prices that
  came from UEX are never sent back: they would look fresh without anyone having checked them.
- **Review:** the pilot sees every row next to the known UEX price and can correct or drop it. Nothing is sent
  before SEND. An unreadable value stays empty, never guessed.
- **Payload:** `id_terminal`, `type` "commodity", `is_production`, `game_version`, `prices[]` (`id_commodity`, one side
  only: price, amount, status 1-7, `container_sizes`). `is_missing` only when the pilot marks it.
- **Screenshot:** required by UEX during the first 90 days (PNG/JPG, 10 MB at most). It is cropped to the terminal
  panel and shown before sending, so that no player name or chat leaves the machine.
- **Limits:** 500 rows per report, no repeat of a row within 5 minutes, a clear message for each refusal.
- **Tests:** a fake UEX server. `is_production` stays 0 until the pilot turns real sending on.
- **Local gain:** prices just read replace the UEX ones in the advice at once.

Order: the client and the review screen on mocked readings first; the OCR last, since it needs real terminal
screenshots and Windows.

**Trigger** (decided 2026-12-23): a key on the cockpit. One press takes one picture of the game screen and reads it; the
pilot scrolls and presses again for the next rows, which are merged without duplicates. Nothing is captured otherwise.
*On standby:* automatic capture when a commodity terminal is open. The telemetry does not say so; leads are the
`AddPlayerCommodityItem` line of Game.log (unverified) and looking for the "COMMODITIES" title on screen while on foot
at a trading station. Check the anti-cheat and CIG position on screen capture before either.

**Prior art: Arkanis Overlay** (https://github.com/ArkanisCorporation/ArkanisOverlay, read at commit 53cf127, 2026-10-31; never
built or run). Windows in-game overlay, C# / .NET 8, WPF hosting Blazor: UEX catalogue search, inventory, hangar, A-to-B trade
routes computed by UEX, trade runs entered by hand. Licence PolyForm Noncommercial 1.0.0: ideas and facts only, copy no code.
- Useful for: trade run stages (`src/Arkanis.Overlay.Domain/Models/Trade/TradeRun.cs`), container sizes shown on both sides, choices
  for a partial sale. Outside trade: game window tracking (`src/Arkanis.Overlay.Host.Desktop/Workers/GameWindowTracker.cs`) and
  the self-updating installer.
- Not found there: Game.log reading, OCR, screen capture, telemetry, UEX price submission.
- Not to imitate: its UEX limiter allows 50 requests per 10 s (300/min; UEX documents 120/min), and account keys appear to
  be saved unencrypted in its preferences file.

**Prior art: SC Datarunner UEX** (github.com/Shebuka/SC-Datarunner-UEX, v0.12.0, 2026-10-06). Closed source, all rights
reserved: the repository holds only its README and images. We use what it documents, not its binary or its images.
- The pilot presses Print Screen; the app watches the game's Screenshots folder (LIVE and PTU). No input is sent
  to the game and nothing is read from its memory. We do the same.
- It moved from Tesseract to PaddleOCR for the kiosk font. Errors remain (6 / 8 in the Pyro font).
- It straightens the perspective and sends UEX that picture with the rows, so UEX receives app-made reports with a
  processed screenshot. Whether a picture cropped to the right-hand panel is accepted is still open.
- Traps it names: names wrapped on two lines ("Ship Ammunition - Size 1"), several kiosks at one place, gateway
  terminals with the same name in two systems, a first row cut by scrolling, glare, hints over the text.

**First trial** (2026-12-23, macOS Vision, one 2560x1440 picture of LOCAL MARKET VALUE): 5/5 names, prices and stock
levels, 3/5 amounts ("0" read as "O"), container sizes unusable. That tab shows price, stock and stock level, never
the room left, which supports reading `scu_sell` as an estimate. The wallet balance is on the same screen.

**Engine trial** (2026-12-23): RapidOCR (Paddle models, ONNX runtime; same on Mac and Windows) is recommended, pilot's
agreement pending. PaddleOCR was slower and no better, macOS Vision is Mac only, Windows' OCR was not tested.
Measured on 49 public captures of the Tallyline project (github.com/tallyline-sc/tallyline, game 4.10.2 where stated; expected
values transcribed by an AI, not checked by a human): blue Stanton, orange Pyro and grey Levski screens.
Images are game content: never copied into this repo.

| | Rows | Price right | Row missed | Price wrong |
|---|---|---|---|---|
| 25 captures used for tuning | 93 | 93 | 0 | 0 |
| 24 new captures | 84 | 80 | 3 | 1 |

What the reader must do:
- Crop to the right-hand panel; turn the text-angle classifier **off** (`use_cls=False`): it flips upright prices.
- Read each price twice: the whole panel, then the price line alone, enlarged, without its currency symbol. On the
  orange screens the symbol is often read as an 8 (3,237 becomes 83,237).
- The one wrong price (671 for 8,671) came from removing a real 8: when the two readings differ, compare both with the last UEX
  price and ask the pilot if neither is close.
- Names wrap onto two lines. The missed rows are long names touching the amount ("Recycled Material Composite",
  "Construction Materials", "Year of the Rat Envelope"): to solve, and a card without a full row must be reported, not skipped.
- Drop cards cut by the top or bottom edge. Not measured: container sizes on this set, stock levels, 5.0 screens,
  speed and load on the gaming PC.

**To check on Windows:** touching the Xeneon must not take the focus from the game nor close the terminal. Suggested
fallback, not decided: Print Screen, the app reading the picture from the game's Screenshots folder.
