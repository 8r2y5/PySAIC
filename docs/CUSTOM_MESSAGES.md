# Writing your own messages

Death reports, travel messages and bounty texts are put together from lines in text files. You can add your own lines, change the ones that are there, and name places and maps PySAIC doesn't know.

## Who sees your lines

| Text | Who sees it |
|---|---|
| Death reports and travel messages | **Everyone in the chat**, when you die or travel. Your PySAIC writes the message, so it uses your files. |
| Notes on bounty squad leaders' PDAs | Only you, on squads sent after you. |
| The message that comes with the bounty | Only you, after you wiped out a squad. |
| The line about the hired squad | Only you, when you pay for a squad or one arrives for you. |

## Editing a file

The files are in `%appdata%\PySAIC\res` (paste that into the address bar of Explorer). Open one in Notepad or any text editor.

Each line of text sits between `<string>` and `</string>`. To add yours, copy a line and change the text:

```xml
<root>
	<eng>
		<string>kicked the bucket</string>
		<string>forgot which end of the grenade to hold</string>
	</eng>
</root>
```

- PySAIC picks a line at random. To make yours come up more often, add it twice.
- Only the lines inside `<eng>` are used, not the ones inside `<rus>`.
- Write `&amp;` instead of `&`, and `&lt;` instead of `<`.
- Save and you're done. The next message uses the new file, no restart needed.

**Check the file after you edit it:** drag it into your web browser. If the browser shows an error, a tag is missing or misspelled, and messages that use that file won't be sent until you fix it.

### Updates

- Updating PySAIC keeps the files you changed, so those files don't get new lines from updates either.
- To get the original back, delete your file and start PySAIC.
- The first start of version 1.0.0 replaces files you changed in an older version, once. Save a copy before you update to it.
- Your own place and map names are never replaced.

## Death reports

```mermaid
flowchart LR
    F["$when $saw $name $death $level"] --> R["Just now word is Wolf<br/>was gored by a boar<br/>around Yantar near Drainage Entrance."]
```

A report is one pattern from `death_formats.xml`, with each part filled from its own file:

| Part | File | Example |
|---|---|---|
| `$name` | | your nick |
| `$death` | `death_classes.xml` | "was gored by a boar" |
| `$level` | `death_levels.xml` | "around Yantar" |
| `$saw` | `death_observances.xml` | "word is" |
| `$when` | `death_times.xml` | "just now" |

- About 1 in 11 deaths use a line from `death_generic.xml` ("kicked the bucket") instead of naming the killer.
- About 1 in 9 reports end with a remark from `death_remarks.xml`. Write a whole sentence with its full stop. `{{day}}` turns into the day of the week.
- The first letter and the full stop at the end are added for you.
- If the place where you died has a name, "near ..." is added after `$level`.
- In `death_formats.xml` write only the parts from the table. **Any other word there stops the report from being sent.**

### Lines for one killer

In `death_classes.xml` the lines are grouped by what killed you. Put yours inside the right group:

```xml
<SM_BOARW>
	<string>was gored by a boar</string>
	<string>tried to pet a boar</string>
</SM_BOARW>
```

| Killer | Group |
|---|---|
| Factions | `STALKER` (Loners), `BANDIT`, `CSKY`, `DOLG` (Duty), `FREEDOM`, `KILLER` (Mercenaries), `ARMY`, `ECOLOG`, `MONOLITH`, `RENEGADE`, `GREH` (Sin), `ISG`, `ZOMBIED` |
| Mutants | `SM_BLOOD` (bloodsucker), `SM_BOARW` (boar), `SM_BURER`, `SM_CHIMS` (chimera), `SM_CONTR` (controller), `SM_FLESH`, `SM_GIANT` (pseudogiant), `SM_SNORK` and others |
| Mines | `Z_MBALD` |
| Yourself | `O_ACTOR` |

The existing lines in a group show what it is for. A group like `<S_ACTOR clone="O_ACTOR"/>` uses the lines of the other group, so add yours there.

## Travel messages

The patterns are in `travel_formats.xml`. Unlike in death reports, you can write anything around the tags:

```xml
<string>$name crawled out of $from and $arrived $to.</string>
```

| Tag | What it becomes | From |
|---|---|---|
| `$name` | your nick | |
| `$saw` | "Word is" | `location_remarks.xml` |
| `$to` | the new map with a word before it: "in Garbage" | `death_levels.xml` |
| `$to_name` | the new map alone: "the Garbage" | `death_levels.xml` |
| `$from` | the map you came from: "Cordon" | `death_levels.xml` |
| `$region` | the place on the new map: "Rookie Village" | `death_regions.xml` |
| `$left` | the place you left on the old map | `death_regions.xml` |
| `$arrived` | "just showed up", fits before `$to` | `travel_arrived.xml` |
| `$moving` | "heading", fits before "toward" | `travel_moving.xml` |

- A pattern with `$region`, `$left` or `$from` is only used when that place is known.
- A misspelled tag means the pattern is never used.
- About 1 in 9 messages end with a line from `travel_remarks.xml`.

How often others hear about your travels is set in `Options` -> `Gameplay` -> **Announce my map change once in (map changes)**.

## Bounty squads

What these texts are for: [Bounty squads guide](BOUNTY_SQUADS.md).

**The line about the hired squad** is in `bounty_flavour.xml`, grouped by faction. You can use `$target`, `$map` and `$faction` in it.

**Notes on squad leaders' PDAs** are built from the patterns in `bounty_formats.xml`:

| Tag | File | What it says |
|---|---|---|
| `$source` | `bounty_sources.xml` | who passed the contract on, always right before `$attacker` |
| `$news` | `bounty_news.xml` | where the target is, always right after `$target` |
| `$order` | `bounty_orders.xml` | what the hunters must do |
| `$relation` | `bounty_relations.xml` | how the hired faction feels about the target |
| `$crew` | `bounty_crews.xml` | a word to the squad, by how good it is |
| `$crime` | `bounty_crimes.xml` | what the target supposedly did, always right after `$target` |
| `$remark` | `bounty_remarks.xml` | a closing sentence |

You can also use `$attacker` (who paid), `$target` (who is hunted), `$map`, `$in_map` ("around Yantar"), `$faction`, `$target_faction`, `$size` and `$price`.

- Every pattern needs both `$attacker` and `$target`, others are skipped.
- A finished note can have up to 400 characters. Longer ones are thrown away.
- Lines can be for everyone or for one faction only. The comment at the top of each file explains its groups.

**The message that comes with the bounty** after you wiped out a squad is all in `bounty_payouts.xml`: the patterns are under `<format>`, and each of their tags has its lines below, for example `$gift` under `<gift>`. Every pattern needs `$attacker`.

## Naming places

Some places, mostly from map mods, have no name in PySAIC, so messages only say which map you were on. You can name them in `death_regions_custom.xml`:

1. Die there. PySAIC writes a line like `No name for region 'esc_smart_terrain_2_12'` in `%appdata%\PySAIC\logs\pysaic.log`.
2. Add that name inside `<eng>`:

```xml
<esc_smart_terrain_2_12><string>Rookie Village</string></esc_smart_terrain_2_12>
```

A name here also replaces PySAIC's own name for that place. If you add several `<string>` lines, one is picked each time.

If you name places, please share them on our [Discord](https://discord.gg/9ef8NKjEjg) so everyone can have them.

## Naming maps

If you enter a map PySAIC doesn't know, the app says "Unknown location: ..." with the map's id. Close PySAIC, add the id and a name to `locations.yml`, and start it again:

```yaml
my_new_map: My New Map
```

Messages then say "in My New Map". For more variety, add the map to `death_levels.xml` too, inside `<eng>`:

```xml
<my_new_map>
	<string>in My New Map</string>
	<string>around My New Map</string>
</my_new_map>
```
