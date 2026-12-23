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
            Note over PlayerB: PlayerB gets the money PlayerA paid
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
| **Where** | *Current map*: wherever PlayerB is when the squad's turn comes. *Next map*: an ambush at the entrance, 90 seconds after PlayerB arrives on the next map. *Map*: the squad waits until PlayerB goes to the map you pick. |
| **Follow** | The squad keeps hunting PlayerB across maps until it is wiped out. Costs 2.5 times as much and is never refunded. |
| **Faction** | Who you hire. How the faction feels about PlayerB changes the price; hiring PlayerB's own faction costs double. |
| **Squad** | Novice, Advanced, Veteran or Alpha. A squad far above PlayerB's rank costs extra (up to double). |
| **Size** | 1 to 20 men. |

The price is worked out from these, see [The price](#the-price) below. PlayerA never learns why a contract was refused, or anything about PlayerB's rules.

**Fair play.** Before PlayerB's game names a price, it quietly asks PlayerA's game whether PlayerA would take the same squad from PlayerB, there and then. If PlayerA has bounties off, refuses that squad in their rules or blocked PlayerB, the contract is refused. And once PlayerA has sent a squad, their own tick, **Bounty rules** and **Bounty prices** are watched for 15 minutes. If PlayerA changes any of them in that time (turns bounties off, blocks someone, picks cheaper prices), then until the 15 minutes are up PlayerA takes every squad sent after them, with the Default rules and prices. Restarting the app doesn't reset the timer. Leave the settings as they were and nothing happens. Only the two players ever see this check: nobody else learns who has bounties on.

## After the contract is accepted

```mermaid
flowchart TD
    A[Contract accepted, PlayerA has paid] --> W{Where?}
    W -- Current map --> C[Squad comes to the map<br/>PlayerB is on when its<br/> turn comes]
    W -- Next map --> N[Waits for PlayerB to change map,<br/>ambush at the entrance<br/> 90 s later]
    W -- Map --> M[Waits until PlayerB<br/>goes to that map]
    C --> H
    N --> H
    M --> H
    W -. squad never appears<br/>within the refund time .-> R[Called off,<br/>PlayerA gets<br/>the money back]
    H[The squad hunts PlayerB] --> O{What happens?}
    O -- PlayerB kills the whole squad --> RW[PlayerB gets the bounty]
    O -- PlayerB changes map --> F{Follow?}
    F -- yes --> FM[Survivors follow,<br/>plus one reinforcement] --> H
    F -- no --> G[Squad gives up,<br/>no refund]
    O -- 30 minutes pass, no Follow --> G
```

Follow squads never give up and are never refunded: they hunt until they are wiped out. During an emission or psy storm nothing spawns; the squad waits until it's over.

## The price

PlayerB's game works out the price by multiplying the **base price** (30,000 RU unless PlayerB set their own) by each of these. The Place Bounty window shows every step. The price is never more than 30,000,000 RU. These are the **Default** numbers: PlayerB can change any of them for their own game in **Bounty prices** (see below).

**PlayerB's rank:** tougher targets cost more.

| Novice, Trainee | Experienced, Professional | Veteran | Expert | Master | Legend |
|---|---|---|---|---|---|
| x1 | x3 | x9 | x18 | x36 | x74.1 |

**PlayerB's reputation:** how much the hired faction cares depends on the faction. Lawful factions want more to go after a decent stalker and less for a scumbag; criminals hardly care.

| Reputation | Lawful: Duty, Clear Sky, Military | Neutral: Loners, Ecologists, Freedom, Mercenaries | Criminal: Bandits, Renegades, Monolith, Sin, Unknown Faction |
|---|---|---|---|
| Terrible | x0.75 | x0.80 | x0.90 |
| Dreary | x0.80 | x0.85 | x0.90 |
| Awful | x0.85 | x0.90 | x0.95 |
| Bad | x0.90 | x0.95 | x0.95 |
| Neutral | x1.15 | x1.15 | x1.05 |
| Good | x1.50 | x1.35 | x1.10 |
| Great | x1.80 | x1.55 | x1.15 |
| Brilliant | x2.20 | x1.80 | x1.20 |
| Excellent | x2.60 | x2.00 | x1.25 |

**The faction you hire:**

| Bandits | Loners, Clear Sky | Ecologists | Renegades, Freedom | Mercenaries | Duty | Military | Monolith | Sin | Unknown Faction |
|---|---|---|---|---|---|---|---|---|---|
| x0.80 | x1 | x1.10 | x1.15 | x1.35 | x1.55 | x1.75 | x2.40 | x2.50 | x3.50 |

**How the hired faction feels about PlayerB's faction:** this goes by what the factions believe in, not by the game's own relations, so the price is the same with every mod pack. Hated x0.8 (happy to do it), enemies x1, leave each other alone x1.1, neutral x1.35, same goals x1.5, friends or their own faction x2 ("every faction has bad apples", but they want paying for it). The Unknown Faction is a few dozen men who never turn on each other: hiring them against one of their own is x3.5. Rows are the faction PlayerA hires, columns PlayerB's faction.

**PlayerB's game relations:** on top of that table, how the hired faction gets on with PlayerB's faction in PlayerB's own game (which mod packs change) counts too: enemies x0.85, neutral x1, friends x1.25. PlayerB can switch this off, or change the numbers, in **Bounty prices**.

| Hired \ PlayerB | Loner | Duty | Freedom | Clear Sky | Ecologist | Military | Bandit | Merc | Renegade | Monolith | Sin | Unknown |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| **Loners** | x2 | x1.35 | x1.35 | x1.35 | x2 | x1 | x1 | x1.35 | x1 | x1 | x1 | x1 |
| **Duty** | x1.35 | x2 | x0.8 | x0.8 | x2 | x2 | x0.8 | x1 | x0.8 | x0.8 | x0.8 | x0.8 |
| **Freedom** | x1.35 | x0.8 | x2 | x1.35 | x1.35 | x1 | x1.35 | x1.35 | x0.8 | x0.8 | x0.8 | x1 |
| **Clear Sky** | x1.35 | x0.8 | x1.35 | x2 | x2 | x1 | x1 | x1.35 | x0.8 | x0.8 | x0.8 | x1 |
| **Ecologists** | x2 | x2 | x2 | x2 | x2 | x2 | x1.35 | x1.35 | x1.35 | x1 | x1 | x1.5 |
| **Military** | x0.8 | x2 | x0.8 | x0.8 | x2 | x2 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 |
| **Bandits** | x0.8 | x0.8 | x1 | x1 | x0.8 | x0.8 | x2 | x1 | x2 | x1 | x1 | x1 |
| **Mercenaries** | x1 | x1 | x1 | x1 | x1 | x1 | x1 | x2 | x1 | x1 | x1 | x1.1 |
| **Renegades** | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x2 | x1 | x2 | x1 | x1 | x1 |
| **Monolith** | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x2 | x1.5 | x0.8 |
| **Sin** | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x0.8 | x1.5 | x2 | x0.8 |
| **Unknown Faction** | x1 | x1 | x1 | x1 | x1.5 | x1 | x1 | x1.1 | x1 | x0.8 | x0.8 | x3.5 |

**The squad:** Novice x1, Advanced x1.3, Veteran x1.7, Alpha x2.6.

**Overkill:** a squad above PlayerB's rank costs extra. The squad that matches is Novice for Novice and Trainee, Advanced for Experienced and Professional, Veteran for Veteran and Expert, and Alpha for Master and Legend. One step above is x1.25, two steps x1.5, three steps (Alpha on a Novice) x2. A squad at or below PlayerB's level adds nothing.

**The map:** busy maps (Cordon, Garbage, Agroprom, Dark Valley, Army Warehouses, Yantar, Dead City, Jupiter, Pripyat, Rostok) x1.25, Wild Territory and Zaton x0.90, any other map x0.85, the Chernobyl NPP x0.75, underground x0.70. *Next map* is always priced at x0.85.

**Size:** men divided by 4, so 4 men x1, 8 men x2, 20 men x5.

**Follow:** x2.5.

**Example:** PlayerB is an Experienced Loner with a Neutral reputation in Cordon, and Duty is neutral towards Loners. PlayerA hires 8 Duty Veterans:
30,000 x 3 (rank) x 1.15 (reputation) x 1.55 (Duty) x 1.35 (Duty on a Loner) x 1.7 (Veteran) x 1.25 (overkill, one step up) x 1.25 (Cordon) x 2 (8 men) = **1,150,548 RU**.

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
    F -- Accept --> S{Room for one more squad,<br/>and the pause is over?}
    S -- no --> N
    S -- yes --> P[PlayerA pays, the squad<br/>is on its way]
```

### Bounty rules

Press **Bounty rules** next to the tick. The built-in **Default** profile keeps squads out of Rostok and accepts everything else; press **New** to make your own copy.

- A rule is **Refuse when** or **Accept when** plus lines like "Map is Jupiter" or "Squad is Alpha", joined with **and** / **or** ("and" is read first). Lines can check the map, squad, faction, size (more or less than), follow, your rank and your reputation.
- The first true rule decides. If none is, **Everything else** decides.
- **Blocked players** never get a squad through. **Who can attack**, if not empty, lets only those players send squads. Both pick players from your chat history and match their nick, user and IP.

Your rule profiles are kept in `bounty_rules.yml`, not in your own settings, so you can share the file or a mod pack can ship one. Your **Blocked players** and **Who can attack** lists are never in it: they stay in your own settings.

### Settings of each Accept rule

| Setting | Default | What it does |
|---|---|---|
| Squads after me at once | 3 | How many contracts can be open on you (1 to 8). |
| How they come | All at once | Or *one after another*: the next squad only after the last one is gone. |
| Next squad after | 60 s | One after another only: the gap before the next squad. |
| Pause after a squad is gone | 60 min | No new contracts for this long after a squad is wiped out or gives up. |
| Refund after | 60 min | A squad that hasn't found you by then is called off and PlayerA gets the money back. |
| Members per wave | 4 | The squad comes in waves this big (3 to 20). |
| Base price | 30,000 RU | What the price starts from, before rank, faction, map and so on. **Price preview** next to it shows what squads would cost. |

### Bounty prices

Press **Bounty prices** under the tick, or **Price preview** next to a base price. At the top a preview shows what a squad after you would cost: pick the squad, its size, the map and Follow, and see the price and every step. Your rank, reputation and faction come from your game.

Below it are all the multipliers from [The price](#the-price) and the price cap. **Default** can't be changed; press **New** for your own copy. Each multiplier can be x0.10 to x10 (rank up to x100) and the cap can only be lowered. They only set what squads sent after *you* cost: PlayerA always sees the full price before paying.

Each profile is a small file in the `bounty_prices` folder, named after the profile. It holds only numbers, so you can share it, or a mod pack can ship its own. Drop a file there and pick it in the window.

**Where these files are:** PySAIC looks for `bounty_rules.yml` and the `bounty_prices` folder next to `pysaic.exe` first, then in the folder above it, then in `%appdata%\PySAIC` (where it makes them if there are none). So a mod pack can put its own next to the app without touching your settings. To use files somewhere else, set `PYSAIC_BOUNTY_RULES` to the file or `PYSAIC_BOUNTY_PRICES` to the folder.

## How squads behave

- A squad spawns a few hundred metres away, never inside a base, and its waves set off together from different directions.
- It heads straight for you and fights anything hostile on the way, but it doesn't stop to chase far-off mutants.
- Squads never come during an emission or psy storm; they wait until it's over. Members killed by the storm itself are replaced.
- A squad that hasn't got you after 30 minutes gives up (Follow squads never do).
- Each faction has its own short line about the contract: PlayerA sees it when the contract is accepted, PlayerB when the squad arrives.
- PlayerB hears about the squad in game from a stalker of the hired faction, never from PySAIC, and only learns who paid for it at the end: when the squad is wiped out or gets PlayerB. When it gets PlayerB, PlayerA is told so too. Nobody gets money for that, it's just for fun.
- Every hunter carries a PDA about the contract that names who paid and who is hunted ("I got info from PlayerA: PlayerB is heading towards Yantar. Get them there and don't blow the disguise, don't follow them."). Loot one and you know who sent them. Like death messages, the notes are put together from pieces that fit the hired faction, how it feels about PlayerB, the squad's tier and the order (wait on this map, the next one or a chosen one, follow or not). Add your own lines to the `bounty_*.xml` files in PySAIC's `res` folder (`%APPDATA%\PySAIC\res`); each file says what goes in it, and updates keep files you edited.
- Killing bounty squad members doesn't change your goodwill or reputation.
- **Wipe out the whole squad and the bounty is yours.**
