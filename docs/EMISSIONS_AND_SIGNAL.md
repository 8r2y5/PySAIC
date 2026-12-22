# Emissions and signal loss

Two separate things happen around emissions:

- **Synced emissions:** PlayerA's emission or psy storm can come to PlayerB's game too. Off by default.
- **Signal loss:** your own chat breaks up or drops while you are in an emission, a psy storm or underground. On by default.

## Synced emissions

Turn it on in `Options` -> `Gameplay` -> **Sync emissions and psy-storms from other players**. Only the player receiving the emission needs this option on.

```mermaid
flowchart TD
    A[PlayerA's game gets an<br/>emission or psy storm] --> B[PlayerA's PySAIC<br/>tells the others]
    B --> C{PlayerB's game<br/>can take it?}
    C -- no --> X[Nothing happens<br/>in PlayerB's game]
    C -- yes --> F[PlayerB's chat warns<br/>that it is coming]
    F --> G[It hits PlayerB<br/>6 to 14 seconds later]
```

PlayerB's game can take it when:

- syncing is on and the cooldown is over,
- both players are in game and not AFK,
- PlayerB isn't already in an emission, a psy storm or underground.

Good to know:

- The time in the warning is only a guess, the emission can hit a bit earlier or later. That is on purpose.
- The cooldown is 45 minutes by default. Change it in **Cooldown between synced hazards (minutes)**. It only counts emissions that came from other players, not your game's own.
- It also works when PlayerA drops out of the chat because of the emission.
- If PlayerA's own chat isn't affected (see [Signal loss](#signal-loss)), the emission can reach PlayerB later, or not at all.
- Going underground is never synced.

## Signal loss

Like a real radio, PySAIC can lose signal. Pick what happens in `Options` -> `Gameplay`, separately for each:

- **Disconnect during emission** (psy storms too)
- **Disconnect underground**

```mermaid
flowchart TD
    A[Emission, psy storm<br/>or underground] --> S{Your setting}
    S -- Never --> OK[Chat works as usual]
    S -- Malform Signal Only --> M[Messages are garbled]
    S -- Always --> D[You drop out of the chat]
    S -- Random or Weights --> R[PySAIC picks one<br/>of the three]
    R --> OK
    R --> M
    R --> D
    M --> E[It's over: chat is back to normal]
    D --> E
```

**Random** and **Weights** pick again each time an emission or psy storm starts or you go underground. These are the chances:

| Setting | Drop out | Garbled | Nothing happens |
|---|---|---|---|
| **Weights** (default) | 67% (10 in 15) | 27% (4 in 15) | 7% (1 in 15) |
| **Random** | 33% | 33% | 33% |
| **Always** | 100% | - | - |
| **Malform Signal Only** | - | 100% | - |
| **Never** | - | - | 100% |

- **Drop out:** in an emission or psy storm you have about 10 more seconds of chat, underground it happens right away. Others see that you lost the signal. PySAIC joins the chat again by itself when it's over.
- **Garbled:** channel messages you send and receive lose letters and get mixed up:
  - before: `forgot i haven't done scorcher in this run and got a guide to jupiter lmao`
  - after: `fORgOt i haven't done scIrche' in.th*s rhn]4nD g8t - gqid/ to juPite! lmAo`

Dropping out of the chat also cancels a trade you have open.
