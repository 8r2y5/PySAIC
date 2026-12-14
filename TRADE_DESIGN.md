# PySAIC In-Game Trade System Specification

## 1. Overview & Core Principles

### 1.1 In-Game Exclusive Execution & No Tkinter UI
* **No Desktop UI**: PySAIC's desktop client acts strictly as a secure communication bridge, cryptographic/state validator, and peer-to-peer transport. It does not render any trade interface in Tkinter.
* **In-Game Requirement**: Both players must be connected to IRC and actively in-game (`in_game == True`) to initiate, negotiate, or finalize a trade.

### 1.2 Anti-Spam & Security: No Trade Window Without Consent
* **The Threat**: On an open IRC network, malicious users or automated bots could spam CTCP trade requests to random players, locking their screens, spamming HUD tip dialogs, or causing unwanted UI interruptions during combat/gameplay.
* **Mutual Command Handshake (`/trade <Target>`)**:
  - Neither player will ever see a trade window or an accept/decline prompt they did not ask for. The trade window opens only after both players typed `/trade`.
  - Player A sends an out-of-band private message or in-game chat to Player B:  
    `"/msg PlayerB Hey, want to trade? Type /trade PlayerA"`.
  - Player A executes: `/trade PlayerB`.
  - Player B's PySAIC notes the incoming request in memory and shows **one plain trade notice**: *"PlayerA wants to trade with you. Type /trade PlayerA within 30 seconds to accept."* (PySAIC chat + game `Trade/Notice`: trade chat if a trade window is open, otherwise a normal news tip). Nothing has to be clicked or closed.
  - The notice is shown once per pending request: a REQ from a nick that already has a pending request (case-insensitive) only refreshes it, with no second notice. Blocked users' CTCPs are dropped before they reach the trade code, so they never cause a notice.
  - Trade negotiation begins **only** when Player B explicitly confirms mutual intent by executing: `/trade PlayerA`.
  - If Player B does not execute `/trade PlayerA` within 30 seconds, Player A's request quietly expires.
  - A sender can cause at most one notice per 30-second request window, and never a window or prompt, so spam, trolling and griefing stay harmless.

### 1.3 Anti-Crash Protection (Modpack Compatibility)
* Spawning or rendering an item section that does not exist in a player's `system.ltx` causes an immediate, unrecoverable **Crash To Desktop (CTD)** in S.T.A.L.K.E.R. Anomaly.
* **Pre-Flight Section Verification (`CHECK`)**: Before any item appears in the trade window, its section name is checked against the target player's installed files using `ini_sys:section_exist(item_id)` (already established in `pysaic_item_utils.script`).

### 1.4 IRC CTCP Constraints (512-Byte Hard Limit)
* Raw IRC protocol enforces a 512-byte limit per line (including prefixes, user hosts, targets, and `\r\n`).
* After message overhead, usable CTCP payload capacity is approximately **360–400 bytes**.
* Complex items (weapons/armor with multiple upgrades, individual subpart conditions, and attachments) are streamed in discrete, sequential messages (`ADDCOMPLEX` $\to$ `MODIFY` chunks $\to$ `ITEMDONE`) to prevent truncation.

---

## 2. In-Memory State Architecture (`src/pysaic/state.py`)

All active trade data and pending handshake requests are held directly in memory inside the `State` class.

### 2.1 Trade Data Structures

```python
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Optional, Dict, List

class TradeStatus(StrEnum):
    IDLE = "IDLE"
    WAITING_HANDSHAKE = "WAITING_HANDSHAKE"
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"
    ACCEPTED = "ACCEPTED"
    COMMITTING = "COMMITTING"

@dataclass
class TradeItem:
    ref_id: str                      # Unique reference ID within the trade session ('1', '2', ...)
    item_id: str                     # LTX section name (e.g., 'wpn_ak74', 'beer')
    amount: int = 1                  # Quantity or charges
    amount_type: str = "single"      # "single", "ammo", or "uses"
    condition: float = 1.0           # Item condition (0.0 to 1.0)
    parts: Dict[str, float] = field(default_factory=dict)       # part_sec -> condition
    upgrades: List[str] = field(default_factory=list)           # installed upgrade sections
    attachments: Dict[str, str] = field(default_factory=dict)   # type ('s', 'sn', 'gl') -> sec
    game_id: Optional[str] = None    # Lua game object ID (used for actor inventory verification)

@dataclass
class TradeSession:
    session_id: str                  # 4-character hex ID (e.g., 'FF1A')
    partner_nick: str                # Target player's IRC nickname
    is_initiator: bool               # True if we initiated /trade first
    status: TradeStatus              # Current trade session state
    created_at: datetime             # Session start timestamp

    # In-memory storage for offered items
    my_items: Dict[str, TradeItem] = field(default_factory=dict)        # ref_id -> TradeItem
    partner_items: Dict[str, TradeItem] = field(default_factory=dict)   # ref_id -> TradeItem

    # Buffer for reassembling partner's streamed complex items
    partial_partner_items: Dict[str, TradeItem] = field(default_factory=dict)

    # Two-step agreement flags
    my_locked: bool = False
    partner_locked: bool = False
    my_accepted: bool = False
    partner_accepted: bool = False
```

### 2.2 Variables Added to `State` (`src/pysaic/state.py`)

Inside `State.__init__`:
```python
# Active trade session (None when not trading)
self.trade: Optional[TradeSession] = None

# Pending handshake requests:
# maps partner_nick -> (session_id, expiration_datetime)
self.pending_incoming_trades: dict[str, tuple[str, datetime]] = {}
self.pending_outgoing_trades: dict[str, tuple[str, datetime]] = {}
```

---

## 3. Mutual Command Handshake Protocol (`/trade <Target>`)

```mermaid
sequenceDiagram
    autonumber
    actor A as Player A
    participant PyA as PySAIC (A)
    participant IRC as IRC Network
    participant PyB as PySAIC (B)
    actor B as Player B

    Note over A, B: Phase 1: Handshake via Mutual /trade
    A->>B: Private Message: "/msg PlayerB Want to trade? Type /trade PlayerA"
    A->>PyA: Command: /trade PlayerB
    PyA->>PyA: Generate session_id (e.g. A7F2), set 30s timer
    PyA-->>A: "Waiting for PlayerB to type /trade PlayerA (30s)..."
    PyA->>IRC: CTCP SAICTRADE.REQ 1/A7F2 -> PlayerB
    IRC->>PyB: CTCP SAICTRADE.REQ 1/A7F2

    Note over PyB, B: PyB stores request in memory and shows one trade notice (no window, no prompt)
    PyB->>PyB: pending_incoming_trades["PlayerA"] = ("A7F2", expires_in_30s)
    PyB-->>B: "PlayerA wants to trade with you. Type /trade PlayerA within 30 seconds to accept." (only if no request from PlayerA was pending)

    alt Player B Accepts by typing /trade PlayerA
        B->>PyB: Command: /trade PlayerA
        PyB->>PyB: Validates pending request from PlayerA exists & not expired!
        PyB->>IRC: CTCP SAICTRADE.ACCEPT_REQ 1/A7F2 -> PlayerA
        IRC->>PyA: CTCP SAICTRADE.ACCEPT_REQ 1/A7F2

        Note over PyA, PyB: Both sides transition to ACTIVE session
        PyA->>A: Open Trade Window (Socket: Trade/Open/A7F2/PlayerB)
        PyB->>B: Open Trade Window (Socket: Trade/Open/A7F2/PlayerA)
    else Ignored / 30s Timeout
        PyA-->>A: "Trade request with PlayerB expired."
        PyA->>PyA: Clears pending outgoing trade
        PyB->>PyB: Silent expiry, request discarded from memory
    end
```

---

## 4. Item Exchange & Pre-Flight Validation Protocol

### 4.1 Message Syntax
```text
\x01SAICTRADE.<ACTION> <message_version>/<session_id>/<payload>\x01
```

| Action | Direction | Purpose | Payload Syntax |
| :--- | :--- | :--- | :--- |
| `REQ` | $A \to B$ | Trade request handshake (one notice to B) | `{ver}/{session_id}` |
| `ACCEPT_REQ` | $B \to A$ | Accept mutual handshake | `{ver}/{session_id}` |
| `CHECK` | $A \to B$ | Query if item exists in target modpack | `{ver}/{session_id}/{ref_id}/{item_id}/{amount}/{condition}` |
| `CHECK_RESP` | $B \to A$ | Compatibility response (`1`=OK, `0`=Missing) | `{ver}/{session_id}/{ref_id}/{status}` |
| `ADD` | $A \to B$ | Add simple item (beer, ammo, medkit) | `{ver}/{session_id}/{ref_id}/{item_id}/{amount}/{condition}` |
| `ADDCOMPLEX` | $A \to B$ | Add complex item base shell (weapons/armor) | `{ver}/{session_id}/{ref_id}/{item_id}/{amount}/{condition}` |
| `MODIFY` | $A \to B$ | Stream parts, upgrades, or attachments | `{ver}/{session_id}/{ref_id}/{type}/{data}` |
| `ITEMDONE` | $A \to B$ | Finalize complex item assembly | `{ver}/{session_id}/{ref_id}` |
| `DEL` | $A \to B$ | Remove an item from the offer | `{ver}/{session_id}/{ref_id}` |
| `AMOUNT` | $A \to B$ | New count of an offered item | `{ver}/{session_id}/{ref_id}/{amount}` |
| `LOCK` | $A \rightleftharpoons B$ | Lock offer (no more item edits) | `{ver}/{session_id}` |
| `UNLOCK` | $A \rightleftharpoons B$ | Unlock offer (triggered if any item changes) | `{ver}/{session_id}` |
| `ACCEPT` | $A \rightleftharpoons B$ | Accept trade deal | `{ver}/{session_id}` |
| `COMMIT` | $A \rightleftharpoons B$ | Both passed inventory check, execute swap | `{ver}/{session_id}` |
| `CANCEL` | $A \rightleftharpoons B$ | Abort trade session | `{ver}/{session_id}/{reason}` |

---

### 4.2 Handling Simple Items (e.g. Beer)
1. **Pre-check**: Player A queries if Player B has `beer` installed:
   ```text
   \x01SAICTRADE.CHECK 1/FF1A/1/beer/3/1\x01
   ```
2. **Compatibility Response**: Player B's Lua script checks `ini_sys:section_exist("beer")`:
   ```text
   \x01SAICTRADE.CHECK_RESP 1/FF1A/1/1\x01
   ```
3. **Add to In-Memory Offer & Send**:
   Player A registers `beer` in `state.trade.my_items['1']` and sends:
   ```text
   \x01SAICTRADE.ADD 1/FF1A/1/beer/3/1\x01
   ```
   Player B registers `beer` in `state.trade.partner_items['1']` and notifies Lua to display it in the trade grid.

---

### 4.3 Handling Complex Items (Weapons & Armor)
To prevent exceeding the 512-byte IRC buffer:
1. **Compatibility Pre-check**:
   ```text
   \x01SAICTRADE.CHECK 1/A7F2/1/wpn_ak74/1/0.85\x01
   ```
2. **Response**:
   ```text
   \x01SAICTRADE.CHECK_RESP 1/A7F2/1/1\x01
   ```
3. **Add Base Shell**:
   ```text
   \x01SAICTRADE.ADDCOMPLEX 1/A7F2/1/wpn_ak74/1/0.85\x01
   ```
   *(Stored in `state.trade.partial_partner_items['1']`)*.
4. **Stream Subparts**:
   ```text
   \x01SAICTRADE.MODIFY 1/A7F2/1/parts/barrel_rifled:0.65,trigger:0.90,bolt_carrier:0.45,gas_tube:0.70\x01
   ```
5. **Stream Upgrades**:
   ```text
   \x01SAICTRADE.MODIFY 1/A7F2/1/upgrades/up_firsta_ak74,up_firstc_ak74,up_secona_ak74\x01
   ```
6. **Stream Attachments**:
   ```text
   \x01SAICTRADE.MODIFY 1/A7F2/1/attach/wpn_addon_scope:s,wpn_addon_silencer:sn\x01
   ```
7. **Commit to Active Offer**:
   ```text
   \x01SAICTRADE.ITEMDONE 1/A7F2/1\x01
   ```
   *(PySAIC moves the item from `partial_partner_items` to `partner_items['1']` and commands Lua to render it in the partner's barter window)*.

---

### 4.4 Skipping Repeated Checks
`CHECK` only asks whether sections exist in the partner's game, so the answers hold for the whole trade:
* **Sender** (`TradeSession.partner_known_sections` / `partner_refused_items`): a `CHECK_RESP 1` adds the item section and its attachment sections to the known set; a `CHECK_RESP 0` to a real `CHECK` records the `(item section, attachment sections)` signature as refused. A `CHECK_RESP 0` for an item that was not waiting for a `CHECK` (the reply to the post-`ITEMDONE` parts/upgrades check) records nothing.
  - A new item whose signature is all known skips `CHECK` and goes straight to `ADD` / `ADDCOMPLEX`.
  - A new item whose signature was refused is dropped at once (`Trade/CheckFailed`), without asking again.
* **Receiver** (`TradeSession.my_game_known_sections`): sections our game answered `1` for (`Trade/Check` results, tracked per ref in `sections_in_game_check`). An `ADD` of a section our game never confirmed is held as pending and checked by our own game first (local, no IRC round trip); `ITEMDONE` also checks the item section when it was not confirmed. A failed local check sends `CHECK_RESP 0` like any rejected item.

### 4.5 Item Counts
Identical items can be offered as **one item with a count** instead of one cell each.
* Always on: both sides speak protocol version `2` (see 4.6), so no capability flag is needed.
* **What a bundle is**: an ordinary offered item whose `amount` is the total. `handle_add_item` already spawns totals: ammo as rounds (repacked into full boxes like Anomaly's own ammo merge), multi-use items as full packs + remainder, single items as `amount` copies with one condition.
* **Identical** (Lua `bundle_key`): same section and no parts, upgrades or attachments; never weapons, outfits or helmets.
  - Ammo: any boxes of the section (amount = rounds).
  - Multi-use: only full packs (amount = uses), so nothing is repacked differently.
  - Single items: same condition to 2 decimals (amount = pieces).
* **Messages**: the first object sends `TradeAddItem` as before; later objects joining the item send `TradeSetAmount/<session_id>/<ref_id>/<amount>`. A stack moved at once (Ctrl) sends one `TradeAddItem` (or one `TradeSetAmount`) with the total. PySAIC sends `AMOUNT` unless the item is still waiting for its `CHECK_RESP` (then the following `ADD` carries the new amount).
* **Merged updates**: while an `AMOUNT` for a ref is still in the rate-limited send queue (`TradeSession.queued_amount_updates`), a newer count rewrites that queued line instead of queueing another, so many quick clicks cost about one line. A queued `AMOUNT` counts as "in flight": accepting waits until it has been sent.
* **Receiver**: `AMOUNT` updates the item (validated like `ADD` amounts; an invalid one rejects the item with `CHECK_RESP 0`), resets acceptance and re-sends `Trade/PartnerAdd` for the same ref, which replaces the cell. An `AMOUNT` for an unknown ref (crossed with `DEL`) is ignored.
* The amount is part of the offer hash, so a count that changed while accepting resets acceptance like any other change.

### 4.6 Protocol Version
* 1.0.0 speaks trade protocol `2` (`AMOUNT`, skipped `CHECK`s); the beta clients speak `1`. Trades between different versions are refused: no backward-compatible paths.
* Every message with another `{ver}` is dropped. For `REQ` / `ACCEPT_REQ` PySAIC also tells the local player (`<nick> uses an older/newer PySAIC version, so you can't trade`) and DMs the other player, so a beta player learns why nothing happens. At most once per nick per `HANDSHAKE_TIMEOUT_SECONDS` (`State.trade_version_notices`).
* A beta client drops our `REQ` silently, so a 1.0.0 request to a beta player just expires (the expiry notice mentions that an older version may be the reason); when the beta player then types `/trade`, their `REQ` triggers the notice on both sides.

---

## 5. Lua Integration (`pysaic_item_utils.script` & `pysaic.script`)

### 5.1 Existing Utilities Leveraged
1. **Adding Items to Player Inventory**:
   The logic in [`pysaic_item_utils.script`](file:///gamedata/scripts/pysaic_item_utils.script#L162-L272) (`handle_add_item`) is already fully functional for spawning items, applying condition, installing upgrades, setting subpart wear via `item_parts.set_parts_con()`, and attaching addons.
   When a trade completes successfully, PySAIC issues:
   ```text
   Item/add/<item_id>/none/<amount>/<amount_type>/<condition>/<parts_string>/<upgrades_string>/<attachments_string>
   ```
   which `pysaic.script` directly dispatches to `handle_add_item`.

2. **Compatibility Check**:
   [`pysaic_item_utils.script`](file:///gamedata/scripts/pysaic_item_utils.script#L157-L159) already implements:
   ```lua
   local function is_item_valid(item_id)
       return ini_sys:section_exist(item_id)
   end
   ```
   When PySAIC receives `SAICTRADE.CHECK`, it sends `Trade/Check/<session_id>/<ref_id>/<item_id>` to the socket. Lua replies with `TradeCheckResult/<session_id>/<ref_id>/<1|0>`.

3. **Removing Offered Items on Commit**:
   When the trade finalizes, offered items from the player's own inventory are released using `alife():release(alife_object(game_id), true)`.

---

## 6. Security, Anti-Cheat & Verification

1. **Auto-Unready on Offer Modification**:
   If Player A clicks "Accept", and Player B alters any part of their offer (adds, deletes, or modifies an item), Player A's acceptance status is **immediately reset**. Both players must re-accept after any modification.
2. **Pre-Swap Verification Snapshot**:
   When items are added to the offer, Lua records the `game_id` of every object in each offered item and the rounds/uses each one adds. Immediately before `COMMIT`, Lua verifies that every object still exists in the actor's inventory with the same section and the same rounds/uses, so nothing was dropped, sold, used, or disassembled in the background. On success every object of every offered item is released.
3. **Session Binding**:
   All trade packets must match the active `state.trade.session_id`. Any packets with mismatched IDs are ignored.
4. **Hostile partner client** (assume the other side sends anything; tests in `use_cases/tests/test_trade_hostile_partner.py`):
   * Partner ref ids must be 1-9 ASCII digits. A `CHECK`, `ADD` or `ADDCOMPLEX` for a ref still in use (shown, being streamed, or with our game check running) rejects that ref. `DEL` does not free a ref while our game is still checking it, so a reused ref can't slip other sections into that check's answer (`my_game_known_sections`).
   * At most `MAX_PARTNER_OFFER_ITEMS` (200) partner refs at once.
   * `MODIFY` after `ITEMDONE` (or on a pending `ADD`) rejects the item: those sections would never be checked, and spawning an unknown section crashes the game. A repeated `ITEMDONE` starts no second check.
   * `AMOUNT` is accepted only for plain items that are shown or waiting for our game's check: never for items with parts, upgrades or attachments, or while an item is still streaming. An unchanged amount is ignored (no redraw, no acceptance reset).
   * A `CHECK_RESP 1` that answers no `CHECK` of ours is ignored (it used to make us send the whole item again).
   * Version notices (4.6) are pruned after 30 s and limited to one every 5 s overall, so many nicks can't make us send a stream of DMs.
   * Known limit (by design of a P2P trade): the receiver can't prove the sender owns what it offers. The sender's own game verifies its inventory before `COMMIT`; a modified client can skip that.

---

## 7. In-Game Trade UI Implementation (`pysaic_trade_grid.script` & `pysaic_trade_grid.xml`)

The in-game barter interface is a standalone engine dialog (`CUIScriptWnd`, class `TradeGridWindow`). `pysaic_trade.script` only holds the dispatcher: it opens the window when PySAIC sends `Trade/Open/<session_id>/<partner_nick>` and passes every other `Trade/...` line to it. (The older text-list window was removed in 1.0.0.)

### 7.1 Visual Layout & Panels
1. **Player's Backpack & Offer** (Anomaly item grids, `utils_ui.UICellContainer`):
   - `cont_backpack`: Your inventory as item cells, filtered by `edit_search`.
   - Drag an item (or double click it) from the backpack to `cont_my_offer` to offer it (`TradeAddItem`); drag it back or double click it in the offer to take it out (`TradeDelItem`). Double clicks can be repeated without waiting, like in Anomaly's inventory.
   - Hold Ctrl (as in Anomaly's inventory) to move every object of a stacked cell at once.
   - With item counts on (4.5), an identical object joins the offered item already in the offer: the cell becomes a stack showing the total (pieces, rounds for ammo, uses of all packs for multi-use items; never the number of boxes or packs) and PySAIC gets `TradeSetAmount`. Taking one out removes the last object added; with Ctrl the whole offered item goes back.
   - Offered items are tinted orange while PySAIC checks them with the partner and green when they are ready; `lbl_sync` says what the trade is waiting for.
   - `lbl_my_status`: Your acceptance status (*NOT READY* / *READY*).
2. **Partner's Offer (Items You Will Receive)**:
   - `cont_partner_offer`: "Showcase" cells drawn from the section names the partner sent, with condition bar, upgrade arrow, attachment icons and total count (ammo rounds, pieces, or uses of all packs) added from the streamed data (there is no game object for them). Only sections with inventory grid icons can be shown; others get a system message.
   - `lbl_partner_status`: Partner acceptance status (*WAITING* / *READY*).
3. **Chat & Actions**:
   - `scroll_chat`, `edit_chat` & `btn_chat_send`: Direct chat with the partner; trade notices from PySAIC show here too.
   - `btn_accept`: Signals offer acceptance via `TradeAccept`. Resets automatically if either side changes an offered item.
   - `btn_finalize`: Enabled only when both players have accepted. Triggers pre-swap inventory verification and atomic swap.
   - `btn_cancel`: Aborts trade session and closes dialog.
