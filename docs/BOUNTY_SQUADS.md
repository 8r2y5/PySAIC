# Bounty squads

PlayerA pays rubles to send a hostile squad after PlayerB. PlayerB's game decides everything: whether it takes the contract, the price, and when and where the squad comes.


## Sending a squad (PlayerA)

Only players who can be hunted can hunt: PlayerA needs **Let other players send bounty squads after me** ticked too (see [Being hunted](#being-hunted-playerb)).

```mermaid
sequenceDiagram
    actor PlayerA
    participant PlayerB as PlayerB's game
    actor Squad

    PlayerA->>PlayerB: /bounty PlayerB (or right-click, Place bounty)
    Note over PlayerA: Picks where, faction, squad, size, follow
    PlayerB-->>PlayerA: Would you take this squad yourself?
    Note over PlayerA: PlayerA's game checks its own<br/>rules, blocked players and prices
    PlayerB-->>PlayerA: Price, and how it was worked out
    Note over PlayerA: The price is good for 1 minute
    PlayerA->>PlayerB: Send
    alt PlayerB's rules take it
        PlayerB-->>PlayerA: Contract accepted, PlayerA pays now
        PlayerA->>PlayerB: Paid
        PlayerB->>Squad: Sends the squad when its turn comes
        alt PlayerB wipes out the whole squad
            Note over PlayerB: PlayerB gets the money PlayerA paid<br/>a few minutes later
        else The squad never finds PlayerB in time
            PlayerB-->>PlayerA: Money back (sent again until PlayerA's game says it got it)
        end
    else PlayerB's rules refuse it
        PlayerB-->>PlayerA: "Nobody wants to take the contract"
    end
```

### Options in the Place Bounty window

| Option | What it does |
|---|---|
| **Where** | *Where they are now*: wherever PlayerB is when the squad's turn comes. *Where they go next*: an ambush at the entrance, 90 seconds after PlayerB arrives in the next area. *Ambush in a chosen area*: the squad waits until PlayerB goes to the area you pick. |
| **Follow** | The squad keeps hunting PlayerB across the Zone until it is wiped out or gets them. Costs 1.6 times as much, and there is no refund for a squad that never finds PlayerB. Without Follow the squad goes after PlayerB to one more area, once. |
| **Faction** | Who you hire. How the faction feels about PlayerB changes the price; hiring PlayerB's own faction costs double. |
| **Squad** | Novice, Advanced, Veteran or Alpha. A squad far above PlayerB's rank costs extra (up to double). |
| **Size** | 1 to 20 men, as far as both players' rules allow (see [Fair by default](#fair-by-default)). |

The price is worked out from these, see [The price](#the-price) below. PlayerA never learns why a contract was refused, or anything about PlayerB's rules.

**Fair play.** Before PlayerB's game names a price, it quietly asks PlayerA's game whether PlayerA would take the same squad from PlayerB, there and then. If PlayerA has bounties off, refuses that squad in their rules, lets fewer hunters come after them or blocked PlayerB, the contract is refused. In short: you can only send what could be sent to you. If your own rules are the reason, the chat tells you. And once PlayerA has sent a squad, their own tick, **Bounty rules** and **Bounty prices** are watched for 15 minutes. If PlayerA changes any of them in that time (turns bounties off, blocks someone, picks cheaper prices), then until the 15 minutes are up PlayerA takes every squad sent after them, whatever their rank, at the Default prices (only Rostok stays safe). Restarting the app doesn't reset the timer. Leave the settings as they were and nothing happens. Only the two players ever see this check: nobody else learns who has bounties on.

## After the contract is accepted

```mermaid
flowchart TD
    A[Contract accepted, PlayerA has paid] --> W{Where?}
    W -- Where they are now --> C[Squad comes to the area<br/>PlayerB is in when its<br/> turn comes]
    W -- Where they go next --> N[Waits for PlayerB to move on,<br/>ambush at the entrance<br/> 90 s later]
    W -- Chosen area --> M[Waits until PlayerB<br/>goes there]
    C --> H
    N --> H
    M --> H
    W -. squad never appears<br/>within the refund time .-> R[Called off,<br/>PlayerA gets<br/>the money back]
    H[The squad hunts PlayerB] --> O{What happens?}
    O -- PlayerB kills the whole squad --> RW[PlayerB gets the bounty]
    O -- Others kill the whole squad --> DW[Contract over,<br/>nobody gets the money]
    O -- The squad kills PlayerB --> K[Contract over,<br/>no refund]
    O -- PlayerB leaves the area --> F{Follow?}
    F -- yes --> FM[Survivors follow,<br/>plus one reinforcement] --> H
    F -- no --> F1{First time?}
    F1 -- yes --> FO[Survivors come along] --> H
    F1 -- no --> G[Squad gives up,<br/>no refund]
    O -- 30 minutes pass, no Follow --> G
```

Follow squads never give up and are never refunded: they hunt until they are wiped out or get PlayerB. During an emission or psy storm nothing spawns; the squad waits until it's over.

## The price

PlayerB's game works out the price by multiplying the **base price** (40,000 RU unless PlayerB set their own) by each of these. The Place Bounty window shows every step. The price is never more than 10,000,000 RU. These are the **Default** numbers: PlayerB can change any of them for their own game in **Bounty prices** (see below).

**PlayerB's rank:** tougher targets cost more, but not many times more: a kill is a kill.

| Novice | Trainee | Experienced | Professional | Veteran | Expert | Master | Legend |
|---|---|---|---|---|---|---|---|
| x0.5 | x0.6 | x0.8 | x1 | x1.2 | x1.4 | x1.75 | x1.8 |

**PlayerB's reputation:** how much the hired faction cares depends on the faction. Lawful factions want more to go after a decent stalker and less for a scumbag; criminals hardly care.

| Reputation | Lawful: Duty, Clear Sky, Military | Neutral: Loners, Ecologists, Freedom, Mercenaries | Criminal: Bandits, Renegades, Monolith, Sin, Unknown Faction |
|---|---|---|---|
| Terrible | x0.7 | x0.75 | x0.9 |
| Dreary | x0.75 | x0.8 | x0.9 |
| Awful | x0.8 | x0.85 | x0.95 |
| Bad | x0.9 | x0.9 | x0.95 |
| Neutral | x1 | x1 | x1 |
| Good | x1.2 | x1.15 | x1.05 |
| Great | x1.4 | x1.3 | x1.1 |
| Brilliant | x1.7 | x1.5 | x1.15 |
| Excellent | x2 | x1.7 | x1.2 |

**The faction you hire:**

| Bandits | Loners, Clear Sky, Renegades | Ecologists, Freedom | Mercenaries | Duty | Military | Monolith, Sin | Unknown Faction |
|---|---|---|---|---|---|---|---|
| x0.8 | x0.9 | x1 | x1.1 | x1.15 | x1.25 | x1.5 | x2 |

**How the hired faction feels about PlayerB's faction:** this goes by what the factions believe in, not by the game's own relations, so the price is the same with every mod pack. Hated x0.7 (happy to do it), enemies x0.85, neutral or leaving each other alone x1, same goals x1.4, friends or their own faction x1.8 ("every faction has bad apples", but they want paying for it). The Unknown Faction is a few dozen men who never turn on each other: hiring them against one of their own is x2.2. Rows are the faction PlayerA hires, columns PlayerB's faction.

**PlayerB's game relations:** on top of that table, how the hired faction gets on with PlayerB's faction in PlayerB's own game (which mod packs change) counts too: enemies x0.85, neutral x1, friends x1.25. PlayerB can switch this off, or change the numbers, in **Bounty prices**.

| Hired \ PlayerB | Loner | Duty | Freedom | Clear Sky | Ecologist | Military | Bandit | Merc | Renegade | Monolith | Sin | Unknown |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Loners** | x1.8 | x1 | x1 | x1 | x1.8 | x0.85 | x0.85 | x1 | x0.85 | x0.85 | x0.85 | x0.85 |
| **Duty** | x1 | x1.8 | x0.7 | x0.7 | x1.8 | x1.8 | x0.7 | x0.85 | x0.7 | x0.7 | x0.7 | x0.7 |
| **Freedom** | x1 | x0.7 | x1.8 | x1 | x1 | x0.85 | x1 | x1 | x0.7 | x0.7 | x0.7 | x0.85 |
| **Clear Sky** | x1 | x0.7 | x1 | x1.8 | x1.8 | x0.85 | x0.85 | x1 | x0.7 | x0.7 | x0.7 | x0.85 |
| **Ecologists** | x1.8 | x1.8 | x1.8 | x1.8 | x1.8 | x1.8 | x1 | x1 | x1 | x0.85 | x0.85 | x1.4 |
| **Military** | x0.7 | x1.8 | x0.7 | x0.7 | x1.8 | x1.8 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 |
| **Bandits** | x0.7 | x0.7 | x0.85 | x0.85 | x0.7 | x0.7 | x1.8 | x0.85 | x1.8 | x0.85 | x0.85 | x0.85 |
| **Mercenaries** | x0.85 | x0.85 | x0.85 | x0.85 | x0.85 | x0.85 | x0.85 | x1.8 | x0.85 | x0.85 | x0.85 | x1 |
| **Renegades** | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x1.8 | x0.85 | x1.8 | x0.85 | x0.85 | x0.85 |
| **Monolith** | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x1.8 | x1.4 | x0.7 |
| **Sin** | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x0.7 | x1.4 | x1.8 | x0.7 |
| **Unknown Faction** | x0.85 | x0.85 | x0.85 | x0.85 | x1.4 | x0.85 | x0.85 | x1 | x0.85 | x0.7 | x0.7 | x2.2 |

**The squad:** Novice x0.8, Advanced x1, Veteran x1.2, Alpha x1.5.

**Overkill:** a squad above PlayerB's rank costs extra. The squad that matches is Novice for Novice and Trainee, Advanced for Experienced and Professional, Veteran for Veteran and Expert, and Alpha for Master and Legend. One step above is x1.25, two steps x1.5, three steps (Alpha on a Novice) x2. A squad at or below PlayerB's level adds nothing.

**The area:** busy areas (Cordon, Garbage, Agroprom, Dark Valley, Army Warehouses, Yantar, Dead City, Jupiter, Pripyat, Rostok) x1.1, the Chernobyl NPP x0.9, underground x0.85, any other area x0.95. *Where they go next* is always priced at x0.95.

**Size:** numbers decide a fight, so every extra man costs more than the one before. Up to 4 men it's simply men divided by 4.

| 1 man | 4 men | 8 men | 12 men | 16 men | 20 men |
|---|---|---|---|---|---|
| x0.25 | x1 | x2.64 | x4.66 | x6.96 | x9.52 |

Hunters already after PlayerB count too, whoever sent them: a new squad is priced on top of them. With 7 men already out, 7 more cost x3.59 instead of x2.19, so three small squads cost as much as one big one.

**Follow:** x1.6.

**Example:** PlayerB is an Experienced Loner with a Neutral reputation in Cordon, and Duty is neutral towards Loners. PlayerA hires 8 Duty Veterans:
40,000 x 0.8 (rank) x 1 (reputation) x 1.15 (Duty) x 1 (Duty on a Loner) x 1.2 (Veteran) x 1.25 (overkill, one step up) x 1.1 (Cordon) x 2.64 (8 men) = **160,301 RU**.

**From cheap to dear**, all in Cordon with neutral game relations:

| Squad | Price |
|---|---|
| 4 Bandit Novices after a Novice Loner | 9,856 RU |
| 4 Mercenary Advanced after a Professional Loner | 41,140 RU |
| 20 Mercenary Alphas after a Novice Loner | 587,479 RU |
| 20 Mercenary Alphas after a Legend Loner | 1,057,463 RU |
| 20 Unknown Faction Alphas with Follow after one of their own, a Legend with Excellent reputation | 9,554,485 RU |

## Being hunted (PlayerB)

Bounties are **off** until PlayerB ticks **Let other players send bounty squads after me** in `Options` -> `Players` -> **Bounty squads**.

```mermaid
flowchart TD
    A[PlayerA asks for a squad] --> B{PlayerB has bounties on?}
    B -- no --> X[No answer at all]
    B -- yes --> C{PlayerA blocked, or not on<br/>Who can attack?}
    C -- yes --> X
    C -- no --> D[Read PlayerB's rules from the top]
    D --> E{A rule is true?}
    E -- Refuse --> N[Nobody wants to take<br/>the contract]
    E -- Accept --> S
    E -- none --> F{Everything else}
    F -- Refuse --> N
    F -- Accept --> S{Room for that many hunters,<br/>and the pause is over?}
    S -- no --> N
    S -- yes --> P[PlayerA pays, the squad<br/>is on its way]
```

### Bounty rules

Press **Bounty rules** next to the tick. The built-in **Default** profile is a fair fight without changing anything; press **New** to make your own copy.

#### Fair by default

With **Default**, nobody comes after you in Rostok, squads are at most one level above you, and your rank sets how many men can be after you in total, whoever sent them:

| Your rank | Strongest squad | Hunters in total |
|---|---|---|
| Novice, Trainee | Advanced | 4 |
| Experienced, Professional | Veteran | 8 |
| Veteran, Expert | Alpha | 12 |
| Master | Alpha | 16 |
| Legend | Alpha | 20 |

You can only send what could be sent to you, so when both players use Default, the lower rank of the two decides. A Novice can send 4 Advanced after a Legend, and a Legend can send no more than 4 Advanced after a Novice. Reputation only changes the price.

In your own profile you decide: let in more, or fewer. Just remember it works both ways.

#### Your own rules

- A rule is **Refuse when** or **Accept when** plus lines like "Area is Jupiter" or "Squad is Alpha", joined with **and** / **or** ("and" is read first). Lines can check the area, squad, faction, size (more or less than), follow, your rank and your reputation.
- The first true rule decides. If none is, **Everything else** decides.
- **Blocked players** never get a squad through. **Who can attack**, if not empty, lets only those players send squads. Both pick players from your chat history and match their nick, user and IP.

Your rule profiles are kept in `bounty_rules.yml`, not in your own settings, so you can share the file or a mod pack can ship one. Your **Blocked players** and **Who can attack** lists are never in it: they stay in your own settings.

### Settings of each Accept rule

| Setting | Default | What it does |
|---|---|---|
| Hunters after me at once, from everyone | 20 | How many men can be after you in total, whoever sent them (4 to 60). One squad is never more than 20 men. Over 20 can make the game lag. A squad counts in full until all of it is gone. |
| How they come | All at once | Or *one after another*: the next squad only after the last one is gone. |
| Next squad after | 20 s | One after another only: the gap before the next squad. |
| Pause after a squad is gone | 60 min | No new contracts for this long after a squad is wiped out, gets you or gives up. Want the next one sooner? Type `/bounty ready` to end the pause. It does nothing to squads that are still after you. |
| Refund after | 15 min | A squad that hasn't found you by then is called off and PlayerA gets the money back. With *one after another* the time starts once the squad before it is gone. |
| Members per wave | 4 | The squad comes in waves this big (3 to 20). |
| Base price | 40,000 RU | What the price starts from, before rank, faction, area and so on. **Price preview** next to it shows what squads would cost. |

### Bounty prices

Press **Bounty prices** under the tick, or **Price preview** next to a base price. At the top a preview shows what a squad after you would cost: pick the squad, its size, the area and Follow, and see the price and every step. Your rank, reputation and faction come from your game.

Below it are all the multipliers from [The price](#the-price) and the price cap. **Default** can't be changed; press **New** for your own copy. Each multiplier can be x0.10 to x10 (rank up to x100) and the cap can only be lowered. They only set what squads sent after *you* cost: PlayerA always sees the full price before paying.

Each profile is a small file in the `bounty_prices` folder, named after the profile. It holds only numbers, so you can share it, or a mod pack can ship its own. Drop a file there and pick it in the window.

**Where these files are:** PySAIC looks for `bounty_rules.yml` and the `bounty_prices` folder next to `pysaic.exe` first, then in the folder above it, then in `%appdata%\PySAIC` (where it makes them if there are none). So a mod pack can put its own next to the app without touching your settings. To use files somewhere else, set `PYSAIC_BOUNTY_RULES` to the file or `PYSAIC_BOUNTY_PRICES` to the folder.

## How squads behave

- A squad spawns a few hundred metres away, never inside a base, and its waves set off together from different directions.
- It heads straight for you and fights anything hostile on the way, but it doesn't stop to chase far-off mutants.
- About 50 m from you the hunters crouch and walk, so you may not hear them coming. Once one of them goes for you or gets hit, the whole squad stops sneaking and runs.
- Squads never come during an emission or psy storm; they wait until it's over. Members killed by the storm itself are replaced.
- Leave the area and the squad comes after you, but only once: the hunters still alive turn up in the next one a bit later. Leave that one too and they give up. Follow squads never stop, and one more man joins them in every area. In an area your rules close (Rostok by default) they wait until you come out.
- A squad that hasn't got you after 30 minutes gives up, both areas together (Follow squads never do).
- Once you die, the contracts of all squads that are out after you are over, Follow or not. It doesn't matter what killed you. A finished squad never comes back, even if you load a save made while it was hunting you. Squads that haven't arrived yet still come. A squad that is still after you finds you again after a load, even in a save from before it arrived.
- Each faction has its own short line about the contract: PlayerA sees it when the contract is accepted, PlayerB 60 to 90 seconds after the first hunter got within 150 m.
- PlayerB hears about the squad in game from a stalker of the hired faction, never from PySAIC, and only learns who paid for it from the leader's PDA or at the end: when PlayerB dies (a stalker tells it in the chat once the save is loaded, and only PlayerB sees it), or a while after the whole squad is dead. When the squad gets PlayerB, PlayerA is told so too. Everyone else whose squad was out at that moment is told that somebody else got PlayerB first, with no refund. Nobody gets money for that, it's just for fun.

  ![A loner tells brzys in the chat that some loners in Dark Valley are looking for them](bounty_message_preview.png)

- The members stay with their leader, who waits for them when they fall too far behind.
- The leader of each wave carries a PDA about the contract that names who paid and who is hunted ("I got info from PlayerA: PlayerB is heading towards Yantar. Get them around Yantar, and don't chase them across the whole Zone."). Loot it and you know who sent them. Like death messages, the notes are put together from pieces that fit the hired faction, how it feels about PlayerB, the squad's tier and the order (get them here, in the next area or in a chosen one, follow or not). Add your own lines to the `bounty_*.xml` files in PySAIC's `res` folder (`%APPDATA%\PySAIC\res`); each file says what goes in it, and updates keep files you edited.

  ![A contract on a dead Duty squad leader's PDA: Kovboy paid, brzys is hunted](bounty_message_pda.png)

- Killing bounty squad members doesn't change your goodwill or reputation.
- **Wipe out the whole squad and the bounty is yours.** You or your companions have to kill at least one of them. If the army, mutants or anyone else kills them all, you get no money, PlayerA is told that the squad died on the way, and there is no refund. The money comes 90 seconds to 3 minutes later, so it doesn't give away that the last one is dead. A stalker who has nothing to do with the squad brings it, with a message that says who paid for the squad. If others killed the squad, you still get the message, just without the money. Don't want to wait? Once the whole squad is dead, open the leader's PDA and the money comes from it right away. You can read there who paid, so no message comes.
