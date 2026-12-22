# Bounty squads

PlayerA pays rubles to send a hostile squad after PlayerB. PlayerB's game decides everything: whether it takes the contract, the price, and when and where the squad comes.

## Sending a squad (PlayerA)

```mermaid
sequenceDiagram
    actor PlayerA
    participant PlayerB as PlayerB's game
    actor Squad

    PlayerA->>PlayerB: /bounty PlayerB (or right-click, Place bounty)
    Note over PlayerA: Picks where, faction, squad, size, follow
    PlayerB-->>PlayerA: Price, and how it was worked out
    Note over PlayerA: The price is good for 1 minute
    PlayerA->>PlayerB: Send
    alt PlayerB's rules take it
        PlayerB-->>PlayerA: Contract accepted, PlayerA pays now
        PlayerB->>Squad: Sends the squad when its turn comes
        alt PlayerB wipes out the whole squad
            Note over PlayerB: PlayerB gets the money PlayerA paid
        else The squad never finds PlayerB in time
            PlayerB-->>PlayerA: Money back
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

The price is a base price (30,000 RU unless PlayerB changed it) times PlayerB's rank and reputation, the faction, the squad, the map, the size, Follow, and the extra for overkill. PlayerA never learns why a contract was refused, or anything about PlayerB's rules.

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

### Settings of each Accept rule

| Setting | Default | What it does |
|---|---|---|
| Squads after me at once | 3 | How many contracts can be open on you (1 to 8). |
| How they come | All at once | Or *one after another*: the next squad only after the last one is gone. |
| Next squad after | 60 s | One after another only: the gap before the next squad. |
| Pause after a squad is gone | 60 min | No new contracts for this long after a squad is wiped out or gives up. |
| Refund after | 60 min | A squad that hasn't found you by then is called off and PlayerA gets the money back. |
| Members per wave | 4 | The squad comes in waves this big (3 to 20). |
| Base price | 30,000 RU | What the price starts from, before rank, faction, map and so on. |

## How squads behave

- A squad spawns a few hundred metres away, never inside a base, and its waves set off together from different directions.
- It heads straight for you and fights anything hostile on the way, but it doesn't stop to chase far-off mutants.
- Squads never come during an emission or psy storm; they wait until it's over. Members killed by the storm itself are replaced.
- A squad that hasn't got you after 30 minutes gives up (Follow squads never do).
- Each faction has its own short line about the contract: PlayerA sees it when the contract is accepted, PlayerB when the squad arrives.
- Killing bounty squad members doesn't change your goodwill or reputation.
- **Wipe out the whole squad and the bounty is yours.**
