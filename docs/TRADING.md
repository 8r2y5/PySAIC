# Trading

PlayerA and PlayerB swap items from their own backpacks. It doesn't matter which modpack or mod versions they use: if the other player's game knows the item, it can be traded.

## Before you start

- Trades are **blocked** until you untick **Block trades** in `Options` -> `Players`. Both players need to do this.
- Both players need to be in game, in the same chat, and on PySAIC 1.0.0 or newer. Beta versions can't trade with 1.0.0.
- You can be in one trade at a time.

## Starting a trade

```mermaid
sequenceDiagram
    actor PlayerA
    actor PlayerB

    PlayerA->>PlayerB: /trade PlayerB (or right-click, Start trade)
    Note over PlayerB: "PlayerA wants to trade with you"
    alt PlayerB agrees within 30 seconds
        PlayerB->>PlayerA: /trade PlayerA (or right-click, Start trade)
        Note over PlayerA,PlayerB: The trade window opens for both
    else PlayerB does nothing
        Note over PlayerA: "Trade request with PlayerB expired"
    end
```

The trade window never opens unless both players asked for it. If PlayerB has trades blocked, PlayerB sees nothing and the request just expires.

## Offering items

```mermaid
flowchart TD
    A[PlayerA puts an item in the offer] --> O[Orange: checking<br/>and sending]
    O --> C{Does PlayerB's game<br/>know the item, its upgrades<br/>and attachments?}
    C -- yes --> G[Green: PlayerB can see<br/>the complete item]
    C -- no --> R[The item goes back to<br/>PlayerA's backpack,<br/>the trade goes on]
```

The line at the top right says what the trade is waiting for, or **All items synced** when everything is ready. Weapons and armor take longer than simple items, because their parts and upgrades are sent too. Once an item has been checked, more of the same is added right away.

### Moving items

| Do this | What happens |
|---|---|
| Drag an item to **Your Offer**, or double-click it | Offers one. For ammo and multi-use items, that is one box or one pack. |
| Hold `Ctrl` while you drag or double-click | Offers the whole stack. |
| Drag it back, or double-click it in your offer | Takes one out. With `Ctrl`, all of it. |
| Type in the box above your backpack | Shows only items with that name. |
| Point at an item in the partner's offer | Shows its condition, uses, number of upgrades and attachments. |
| Type in **Private Trade Chat** | Sends a direct message to the other player. |

### What you can offer

| Item | How it is traded |
|---|---|
| **Ammo** | By rounds: "x105" is 105 rounds, not 105 boxes. |
| **Multi-use items** (cigarettes, repair kits) | By uses. Unopened packs are counted together, and a partly used one is offered on its own with the uses it has left. |
| **Simple items** | Identical ones with the same condition are counted together. |
| **Weapons, armor, helmets** | One by one, with their condition, parts and upgrades. Detachable attachments arrive as separate items in the backpack. |
| **Equipped items, items on your belt, quest items** | Can't be offered. Take equipped items off before you start the trade. |
| **Money** | Not part of the trade window. Use `/pay` instead. |

## Making the swap

There are two steps: both players **accept** the offer, then both **finalize** it.

```mermaid
sequenceDiagram
    actor PlayerA
    actor PlayerB

    PlayerA->>PlayerB: Accept Offer
    PlayerB->>PlayerA: Accept Offer
    Note over PlayerA,PlayerB: Finalize Trade can now be clicked
    PlayerA->>PlayerB: Finalize Trade
    PlayerB->>PlayerA: Finalize Trade
    Note over PlayerA,PlayerB: Items are swapped
```

- If anyone adds, removes or changes an item after an **Accept**, both players have to accept again. Nobody can swap something at the last second.
- You can't accept while an item is still orange.
- When you click **Finalize Trade**, your game checks that everything you offered is still in your backpack and unchanged. If it isn't, the trade is canceled.
- After you finalize, don't touch your offer: changing it cancels the trade.
- Nothing leaves your backpack until both players have finalized.
- Save your game after a trade. If you load an older save, the items you got are not in it.

## When a trade is canceled

You keep everything you offered. A trade is canceled when:

- either player clicks **Cancel Trade**, presses `Esc` or types `/trade cancel`,
- either player leaves the chat, loses the connection to it or closes the game,
- nobody changes the offer or clicks **Accept Offer** or **Finalize Trade** for 10 minutes (chatting doesn't count),
- an offered item is no longer in the backpack when its owner finalizes.

## If something doesn't work

| Message | What to do |
|---|---|
| "Trades are blocked" | Untick **Block trades** in `Options` -> `Players`. |
| "You need to be in game to trade" | Start the game and load a save first. |
| "... is not in game" | The other player has to be in game too. |
| "Trade request with ... expired" | They didn't answer within 30 seconds, have trades blocked, or use an older PySAIC. Ask them, then try again. |
| "... uses an older PySAIC version" | They need to update PySAIC. If it says newer, you do. |
| "Partner's game can't accept ..." | Their game doesn't have that item, or one of its parts, upgrades or attachments. Offer something else. |
| "Skipped ...'s item" | Your game doesn't have something they offered, probably because you are missing a mod they have. The trade goes on without it. |
| "Wait until all items are loaded" | Wait for **All items synced**, then accept again. |
| "The offer changed" | Look at the offer again, then both accept again. |
