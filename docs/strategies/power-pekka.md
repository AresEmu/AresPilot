# Power P.E.K.K.A. (Builder Base)

A selectable Builder Base strategy: **one Battle Copter first, aimed at the strongest
ground-only defense on the outer ring**, then the **Power P.E.K.K.A.s split over the
perimeter defenses**. Defenses in the middle are ignored. The Copter is dropped where that
ground defense is its nearest target; air-defense clearance is only a tie-breaker, so the
Copter may be inside an air defense's range. Every Pekka gets its own drop point. Abilities
are **never** fired. The battle ends by the same Gold / Both / Elixir / Trophy rules as the
Baby Dragon flow.

The strategy is deliberately **template-gated**. It will not drop a troop until it can match
the Copter and Pekka cards, at least one air-targeting defense, at least one ground-only
defense in the outer ring for the Copter, at least one perimeter defense for the Pekkas, and
read the red no-deploy border. If any of that is missing, the bot reports the reason and
leaves the battle without deploying. This is the fail-safe the request asked for: a wrong
guess is worse than a skipped attack.

## What the bot can and cannot do

It can:

- read the red deploy border and choose drop points;
- match card and defense crops with OpenCV template matching;
- deploy the Copter first at the strongest perimeter ground defense, wait, then place the
  Pekkas on distinct points at least five tiles apart around the perimeter defenses;
- play the Trophy two-stage flow and deploy every surviving Pekka in the second village;
- switch the battle to 4× speed when the Fast Forward toggle appears;
- wait out the one-minute scouting phase before surrendering a refused battle, so a gate
  refusal never strands the loop inside an open battle;
- log every scouting, deployment and end-rule decision.

It cannot:

- command troop AI. Once deployed, the game chooses targets. Dropping the Copter where a
  perimeter ground defense is nearest makes it *likely* to attack it first, not certain;
  dropping Pekkas next to a perimeter defense makes them *likely* to attack it, not certain;
- see hidden traps. **Seeking Air Mines** have no visible sprite before they trigger, and a
  **Hidden Tesla** is invisible to the attacker while it is still buried. The pack's four
  Tesla crops include the hidden-state art (visible only in your own base) and the revealed
  tower; only the revealed tower can match in an attack. **Air Bombs** is a visible defense
  and is in the pack; the gate covers visible defenses only;
- read the game version or the army's housing capacity. Template matches are the UI-version
  gate, and the game itself refuses to deploy more troops than the army contains. The bot
  deploys exactly one Copter card and every ready Pekka card; it never invents troops;
- configure the army. Select the Battle Copter as the hero and fill the army camps with
  Power P.E.K.K.A.s in the game first; the Copter must be ready, not recovering. The Battle
  Copter is the Builder Hall 8 hero; on a lower Builder Hall the card template will not match,
  so the run stops before deploying.

## Required assets

Assets live per aspect: `templates/16_9/` or `templates/16_10/`, authored at 2560×1440 or
2560×1600. `tools/crop_template.py` crops from any screenshot and rescales to the reference
size.

### 1. Card crops

Three files in each aspect folder you use:

- `battlecopter.png` — the Battle Copter card face;
- `powerpekka.png` — the fresh Power P.E.K.K.A. card face;
- `powerpekka_survivor.png` — the darkened survivor card face shown in stage 2.

Take a battle screenshot, run:

```text
python tools/crop_template.py screens/bb_battle.png battlecopter.png
python tools/crop_template.py screens/bb_battle.png powerpekka.png
python tools/crop_template.py screens/bb_stage2.png powerpekka_survivor.png
```

Crop the card's **upper half** (the unit art), not the green troop-switch button at the
bottom right. The bot snaps the match to the ready card slot and taps above that button.
The survivor crop is face-only and smaller (96×40) because the darkened card carries a
health bar; it matches survivors at 0.97-1.00 and a fresh card at about 0.85, so both
templates are matched at the 0.80 threshold and merged by slot.

The shipped crops are 2560-native: `battlecopter.png` is 110×65 and `powerpekka.png` is
120×65. A crop taken from a scaled screenshot must be resized to the 2560×1440 reference
before saving, or the template will not match at the default `scale_template` setting. The
first live version was 1.25× too large and matched neither card; downscaling with
`INTER_AREA` fixed it (self-match ≈0.99).

`bb_fastforward_1x.png` is the "1x" label on the green Fast Forward button that appears
after 120 s of battle time (74×61 at the 2560×1440 reference). It is optional: when the
file is absent, the speed check is skipped silently. The bot clicks only while the 1x art
is visible and treats its disappearance as confirmation of 4×, so it never toggles back.

### 2. Defense pack

Create `bb_defenses.json` next to the crops. Copy
[`templates/bb_defenses.example.json`](../../templates/bb_defenses.example.json) as a starting
point and replace the filenames with real crops:

```json
{
  "version": 1,
  "min_air_defenses": 1,
  "defenses": [
    {
      "name": "Firecracker",
      "air_targeting": true,
      "range_tiles": 9.0,
      "templates": ["bb_airdef_firecracker_lv1.png", "bb_airdef_firecracker_lv2.png"],
      "family_templates": ["bb_family_firecrackers_1.png", "…", "bb_family_firecrackers_10.png"],
      "family_threshold": 0.72
    }
  ]
}
```

- `air_targeting: true` is what the gate counts. List **every level you expect to meet**;
  several templates for one defense are merged into one building by distance.
- `family_templates` is an optional second pack: wiki-art crops of the distinctive upper
  band, one per level. They are matched with a masked NCC against the alpha shape, so grass
  and UI do not contribute. `family_threshold` defaults to 0.72; raise it for a type that
  produces weak false hits (the shipped Hidden Tesla entry uses 0.80).
- Both packs run and their hits are merged. In-game crops are exact-angle but only cover the
  levels they were captured from; family art covers every level but is drawn from a different
  camera angle, so neither pack is a superset.
- `range_tiles` is used to measure how far a Copter spot is outside each air defense's
  range. Adjust it to the level you face; the example values are conservative starting
  points.
- `strength` is an optional relative threat score for the Copter's target choice (higher =
  stronger). It defaults to `range_tiles`, so older packs still load. The shipped ground
  values are Giant Cannon 10, Lava Launcher 9, Multi Mortar 8, Double Cannon 6, Cannon 5,
  Guard Post 2.
- `min_air_defenses` defaults to 1. Raise it to 2 if you want a stricter gate.
- Every listed file must exist, or the preflight stops the run with the missing path. This is
  intentional: a silently skipped level template would make the gate lie.

Crop each defense from a real Builder Base battle screenshot with the same
`tools/crop_template.py`. Include the whole building, not just its roof, and avoid the
selection outline and damage smoke. One crop per level is the reliable way; a single
max-level crop will not match lower levels.

**Hidden traps are not in the manifest.** Seeking Air Mines have no visible sprite before
they trigger, so they are a known, unavoidable risk of any screen-reading bot. The Hidden
Tesla entries cover its hidden-state art and the revealed tower, but a still-buried Tesla is
invisible to the attacker; only the revealed tower can match during a battle. Air Bombs is a
visible defense and is included.

### Shipped 16_9 pack

`templates/16_9/bb_defenses.json` is filled in from the supplied Builder Base crops plus a
full-level family pack:

| Air-targeting (gate) | Ground-only (Copter targets) |
| --- | --- |
| Archer Tower (5 in-game + 10 family) | Cannon (2 + 10) |
| Firecrackers (2 + 10) | Double Cannon (2 + 10) |
| Air Bombs (2 + 10) | Multi Mortar (1 + 10) |
| Mega Tesla (1 + 10) | Giant Cannon (1 + 10) |
| Roaster (2 + 10) | Lava Launcher (1 + 7) |
| Hidden Tesla (4 states + 10) | Guard Post (2 + 10) |
| X-Bow air mode (5 family) | |

Guard Post has two in-game crops: the max-level view and a second, lower-level view supplied
by the user. The matcher merges hits from both into one building, so either view counts.

The family pack is generated from the Clash of Clans wiki Builder Base art for levels 1-10
(`bb_family_<type>_<level>.png`, 122 files, ~2.4 MB). Each file is the distinctive upper
band of the building, with the level badge and green switch button excluded, so it matches
the same way the card crops do. The matcher runs at five half-resolution scales and verifies
every candidate with a masked NCC against the art's alpha shape.

The X-Bow is family-only because no live crop was supplied. The Builder Base X-Bow has five
levels and two modes; only the **air-mode** art is in the pack, because a ground-mode X-Bow
cannot hit the Copter. Air mode carries cyan accents and ground mode gold ones, and the two
sets score below 0.35 against each other, so a ground-mode X-Bow is not counted as an air
threat. Its 12-tile range is included in the Copter clearance calculation.

The air/ground split was verified by pasting wiki art onto a real battlefield at object
heights from 90 to 180 px. Air-mode X-Bow was detected at most sizes (all ten heights for
level 1; six to seven of ten for levels 3 and 5), while ground-mode art was never detected
at any height. The five half-resolution scales are coarse enough that an object landing
exactly between two steps can be missed; if that happens and no other air defense matches,
the gate aborts instead of attacking blind. A live X-Bow crop would remove that gap.

The ranges are conservative starting points; tune them for the levels you face. The in-game
crops include some ground, so a different ground theme (day/night or surface/cavern) can
lower their match score; the family art has a transparent background and is less affected.

The live-tested floor for in-game crops is **0.65** (`MATCH_THRESHOLD` in
`bb_power_pekka.py`): a max-level base matched Archer Tower, Firecrackers, Air Bombs and a
revealed Tesla at 0.70-0.82, while the player's own base produced no hit at that floor. A
low-level base initially matched only its Archer Tower (0.757); live captures of its
Firecrackers and Air Bombs were added as extra level crops, after which that base matched
five air defenses and planned normally. Family hits scored 0.85-0.95 on the same frames,
including levels the in-game crops did not cover. Raise either floor if a theme starts
producing false hits.

The full scan takes roughly 30-40 s at 2560×1440 (in-game crops at full resolution, family
art at half resolution). That fits inside the one-minute Builder Base scouting phase; the
battle does not start until the first troop is dropped.

The pack is **16:9 only** because the source screenshots are 2048×1152. A 16:10 game needs
its own `templates/16_10/` crops and manifest. The X-Bow is covered by air-mode family art
only; if the camera angle or a future redesign defeats that match, the gate still fails
closed when no other air defense matches. Add a live X-Bow crop when you have one.

## Options (Run → Builder Base → Power P.E.K.K.A.)

| Control | Default | Meaning |
| --- | --- | --- |
| Prioritise | Both | Gold ends at 2 stars; Elixir surrenders right after deploy; Trophy plays both villages; Both waits for the result. |

That is the only control. The strategy has **no** Min destruction, Early end, Deploy gap or
Ability delay settings: the Copter-to-Pekka gap is fixed at 1 s, **abilities are never
fired**, and *Both* always waits for the natural result. The choice is saved with the other
Run choices.

**Options that do not exist for this mode.** Builder Base has no spells, and the game does
not show the defender's loot before an attack, so there is nothing to compare against a
minimum-loot setting. The Copter is a hero and the requested opening move, so it is always
deployed first; there is no separate "use heroes" toggle. The run uses the existing
Builder Base *Prioritise* choice for the end rule. The bot also cannot read the game version
or the army's housing capacity: the card templates are the UI-version check, and deploying
only the cards the game shows guarantees it never exceeds the trained army.

## Scouting and deployment sequence

1. Preflight: card templates + defense manifest. Missing = stop before matchmaking.
2. Attack → Find Now. Wait for both card templates on the troop bar.
3. No countdown wait: the cards are usable while `Battle starts in: Ns` is still shown and
   the first drop starts the battle at once, so the bot zooms out and reads the border
   immediately.
4. Zoom out, read the red border. No border = abort (no synthetic fallback).
5. Match both packs in the battlefield area: in-game crops at full resolution, then the
   all-level family art at half resolution with masked NCC. Merge duplicate hits.
6. Gate: at least one visible air-targeting building, at least one ground-only building in
   the outer ring for the Copter, and at least one perimeter defense for the Pekkas.
   Otherwise abort.
7. Pick the Copter target: the ground-only defense within 5 tiles of the red border with the
   highest `strength` (ties: closest to the border, then name). Choose the free spot where
   that target is the nearest visible defense when the floor allows it, preferring the most
   air-defense clearance and then the largest target margin. If no spot makes the target
   nearest, use the spot with the best target margin. The Copter may be inside an air
   defense's range.
8. Pick the Pekka targets: every defense within 5 tiles of the red border, closest to it
   first. Defenses deeper inside the border are middle defenses and are ignored. Each target
   gets a 4–8 tile drop spot outside the border. The band starts at 4 tiles because the
   Hough hull can follow the base's red walls instead of the deploy line, which sits a few
   tiles farther out; 4–8 keeps the drop on the open floor, and the wider fallback band
   (2–8) is used only when a corner cannot hold every Pekka.
9. Assign the ready Pekkas one per target; when there are more Pekkas than targets the extras
   are distributed round-robin. Every Pekka gets its own drop point, at least
   `PEKKA_SEPARATION_TILES` (5.0) from the others when the floor allows; on a crowded floor
   the gap steps down 4.0 → 3.0 → 2.0 → 1.0 → 0.0, and the last step only rejects the exact
   same pixel. If there are more targets than Pekkas, the targets closest to the border win.
10. Deploy the Copter first. Wait 1 s.
11. Deploy the Pekkas on their distinct points.
12. Retry cards the game did not take. A deployed card's portrait background dims while its
    header can stay coloured, so the bright portrait is the only safe "still on the bar"
    signal. Brightness is the separator: a dimmed night-map portrait keeps a high
    saturation (~158–162) but its value falls to ~160–181, while an undeployed card reads
    ~190–214. The check therefore requires val ≥186 (plus a sat ≥100 floor for grey/dead
    patches). A just-dropped card stays fully bright for a second or two before the fade
    starts, so the retry first waits a short grace (`_BB_DEPLOY_SETTLE_MIN`, 3 s), then
    polls until the bright-card set stops shrinking (or the game shows its red "All forces
    deployed" banner) before it decides. Retries drop those cards 6–8 tiles outside the
    border so the retry clears the deploy line and every earlier drop point. A dimmed card
    is never tapped again, and a visible Attack button means the battle already ended, not
    that the card was deployed.
13. Never fire abilities.
14. Every couple of seconds, click the Fast Forward toggle while it shows 1x; once the 1x art
    is gone the battle is at 4× and the toggle is not clicked again.
15. End by the prioritise mode; collect the elixir cart; repeat.

Trophy mode: after stage 1 reaches 100% (read twice), stage 2 is re-scanned with the same
gate. Both the fresh card art and the darkened survivor art are matched, so **every**
surviving Pekka is redeployed, not just the one fresh card. The Copter goes first when it
still has a perimeter ground target; if it does not, the Pekkas are deployed without it
rather than skipping the second village. A Builder Base army is fixed for the battle, so
one successful round places every ready card at once. The card **portrait background** is
the state signal: it is bright (val ≥186) while the troop is still on the bar and dims
(val ~160–181) as soon as the troop is on the field (the header can stay coloured while a
deployed troop is alive), so the retry re-drops only cards the game did not take and the
`N/M placed` count comes from the bar, not from the clicks. A card whose portrait already
dimmed is never tapped again — in Builder Base that tap fires the troop's ability. Stage 2
starts with no card selected, so the first **undeployed** Pekka is tapped to show the red
deploy border and stays selected for its own drop. Cards already placed are not tapped
again. A round that cannot deploy is retried: 8 consecutive failures (the same as the round
cap), or `_BB_TROPHY_MAX_STAGE2_ROUNDS` (8) rounds, stop the attempts. If stage 2's border
or air defenses cannot be read, the bot does not deploy there.
## Live tuning notes

- **Scouting countdown (corrected 29 Nov 2026).** The earlier build waited out `Battle starts
  in:` because the 18:16 retries were ignored. The countdown was not the cause: a live
  capture at 19:39:35 shows all Pekka cards on the bar, the red border drawn, and
  `Battle starts in: 28s`; a drop during prep starts the battle at once. Both villages now
  scan and deploy immediately (`_bb_wait_battle_start` and the countdown OCR are gone).
  `_bb_surrender_and_return_home` still waits `_BB_SCOUT_PHASE_WAIT` for a battle that was
  opened but never started, so a refused deploy is not looped on.
- **False-live retries (29 Nov 2026).** The old retry read the card header, which stays
  coloured while a deployed troop is alive. Live 19:40: stage 1 placed all 6 by 19:40:33,
  then retries 1–2 logged “6 still on the bar” and re-tapped every card; the final count
  still said 6/6 while retry 3 saw 5 after one died. Retries now read the portrait
  background: live 21:08 showed sat ~172–176 / val ~149–156 before a drop and sat ~132–165 /
  val ~136–144 one second after it, while dead cards are grey (sat 0). The check requires
  **both** a saturated and a bright strip (`_BB_CARD_UNDEPLOYED_MIN_SAT`,
  `_BB_CARD_UNDEPLOYED_MIN_VAL`); a saturation-only threshold called the just-dropped
  cards undeployed and re-tapped them. A dimmed card is never tapped, so a tap cannot fire
  an ability.
- **A dimming card was retried too early (30 Nov 2026).** The portrait takes a second or two
  to *start* darkening after a drop, and the retry polled straight away. Live 00:41: all six
  Pekkas were on the field by 00:41:52, but the bar was still fully bright at 00:41:47–48,
  so the poll saw the same bright set twice and returned before the fade; the retry then
  re-tapped five deployed cards (the 23:31 blue-white ability burst is the same failure).
  The retry now waits `_BB_DEPLOY_SETTLE_MIN` (3 s) for the fade to start, then polls until
  the bright set stops shrinking (same set twice in a row), the red “All forces deployed”
  banner appears, or the bar has stayed empty for 2 s. Only a card that is still bright
  after that is tapped. A visible Attack button in the bar check means the battle already
  ended (server drop), so the card is not counted as deployed either.
- **Night-map saturation read deployed cards as bright (30 Nov 2026, 01:21).** The portrait
  test required sat ≥158 and val ≥160. On the dark night map a dimmed card's top-left
  background keeps sat ~158–162 while its value drops to ~160–181, so every deployed card
  still passed the saturation test. The retry then tapped the whole bar; the guard's fresh
  check used the same thresholds and tapped them too. The settle logged all six as bright
  at 01:21:50, yet the screen showed four Pekkas already on the field. Stage 2 hit the same
  false bright on its last card (sat 159 / val 161 at 01:24 and 01:30). Brightness is the
  separator: undeployed val ~190–214, deployed ~160–181, mid-fade ~160–177, dead ~113–132.
  The check is now val ≥186 with a sat ≥100 floor (the floor only rejects grey/dead
  patches). Live 01:36: stage 1 **6/6 in 14.1 s** and stage 2 **3/3 in 9.4 s**, both with
  zero retry rounds, no ability taps, and the bar settled empty after the drops.
- **Stage-2 ready cards were skipped and counted as placed (29 Nov 2026, 21:59).** The
  lower portrait strip mixed in troop art and the ready-card value sat on the threshold
  (~146 vs 147). Worse, the scan sampled the exact slot centre while the deploy guard
  derived the slot from the tap point and landed one pixel off, so the same card read ready
  in the scan and spent in the guard. Live 21:59: three Pekkas were ready, one was dropped,
  two were skipped, and the battle still logged **3/3 placed**. The sample is now the
  top-left portrait background (ready val ~190–214, spent ~160–181, dead ~113–132), the
  state test is val ≥186 with a sat ≥100 floor, and the guard snaps to the same slot grid
  as the scan.
- **Stage-2 late card (29 Nov 2026).** The second village's camera lands while the troop bar
  is still sliding in. Live 21:04 the first scan saw 4 Pekkas, deployed 4/4 and left the
  fresh seventh card on the bar. The bar is now re-read on the border frame and any card
  that appeared meanwhile is added before the plan is made, so stage 2 deploys every card.
- **Dropped battles.** A connection outage can end the battle server-side and put the
  village back on screen without a result screen. The trophy loop checks for the Battle
  button on every pass and returns at once, so the run resumes instead of waiting out the
  330 s cap and then 87 s for a Surrender button that is not there (live 18:49–18:56: five
  TRY AGAIN recoveries, then the battle was gone).
- **Connection-safe drops.** Every card tap is followed by a screenshot before the field
  tap. If TRY AGAIN is up, the bot dismisses it, re-selects the card and drops it; a blip
  does not use up a retry round. The same screenshot stops the drop if the Battle button
  shows the battle was lost, so no field tap lands on the home screen. This keeps the
  remaining troops moving after the frequent short outages seen live at 19:18 (three TRY
  AGAIN dialogs during one stage-2 deployment).
- **Defense match floors.** `MATCH_THRESHOLD = 0.65` for in-game crops and
  `FAMILY_MATCH_THRESHOLD = 0.72` for family art (Hidden Tesla uses 0.80). Scores are
  measured on the same 2560×1440 capture the scout uses. If a future game update or a
  different zoom level drops a real defense below its floor, add a crop from that exact
  view rather than lowering the floor further; a lower floor starts matching terrain and
  decorations.
- **Return Home.** The result-screen button changed size in the current game build, so the
  old `breturnhome.png` scored only 0.57 and the abort path could not leave the result screen.
  Both `breturnhome.png` (2560-native) and `breturnhome1920.png` (1920-native) were refreshed
  from a live result screen; the new crops match at 1.0. If the button art changes again,
  re-crop it the same way.
- **Card sizes.** `battlecopter.png` 110×65 and `powerpekka.png` 120×65, both 2560-native.
  The first live crops were 1.25× too large and detected no cards; do not resize them to the
  card's on-screen footprint unless the screenshot itself is 2560×1440.
- **Stage-2 survivor cards.** The fresh `powerpekka.png` crop scores only ~0.43 on a darkened
  survivor card, so the old flow saw just the one fresh card and dropped a single Pekka. The
  face-only `powerpekka_survivor.png` crop scores 0.97-1.00 on survivors and about 0.85 on a
  fresh card; both templates are matched at 0.80 and merged by slot. On the stored stage-2
  frame this finds all 7 Pekka cards at 2560×1440, 1920×1080, 1600×900 and 1280×720.
- **Fast Forward.** The green 1x/4x toggle appears after 120 s of battle time. The shipped
  template was cut from a live 2560×1440 capture and validated at all four common sizes
  (0.96-1.00) with no false positive below 0.46 on non-button frames. The bot clicks it in
  the trophy, gold and natural-end loops; the click is confirmed by the 1x art disappearing,
  so a second click cannot switch the battle back to 1x. A live run logged
  `Fast Forward is now 4x` after the click; the 4× state itself is inferred from the 1x
  art disappearing (a distinct 4× crop has not been captured yet).
- **Stage-2 replay (29 Nov 2026).** On the stored `live_new_battle_51s.png` frame the card
  matcher found all 7 Pekka cards (6 darkened survivors + 1 fresh). Stage 1 had destroyed
  the only ground-only perimeter defense, so the Copter plan refused with "no ground defense
  was found around the base perimeter"; the single-scan fallback then planned 7 Pekkas over
  Mega Tesla ×3 and Firecrackers ×2 + ×2 with 5.17 tiles minimum separation. The whole
  scan + plan took 23 s, because the fallback reuses the first defense scan instead of
  scanning the base again.
- **Level coverage.** The family pack covers levels 1-10 of every Builder Base defense
  (levels 1-5 for the X-Bow) and the in-game pack keeps the live low-level variants of
  Archer Tower, Firecrackers and Air Bombs. Both packs run because neither is a superset:
  a fixed family crop band can miss a level the in-game crop catches, and the in-game pack
  does not cover levels it was never captured from. A base whose art still matches neither
  pack is refused by the gate rather than attacked blindly. The Hidden Tesla's buried state
  and Seeking Air Mines remain invisible; see the limitations above.
- **Live verification (28 Nov 2026, earlier build).** Three complete Builder Base attacks ran
  through the real code path on a 2560×1440 game window **with the earlier one-side Pekka
  plan and automatic abilities**:
  - Run 1: 4 air-targeting defenses found; Copter dropped first on side 186° with 3.4 tiles
    of clearance; 6 Power P.E.K.K.A.s dropped as one group on side 282°; abilities fired on
    7 cards after 12 s; result +2 trophies.
  - Run 2: 3 air-targeting defenses found; Copter on side 177° with 5.1 tiles of clearance;
    6 Power P.E.K.K.A.s on side 261°; abilities on 7 cards; deliberate surrender after the
    ability check (−47 trophies), which confirms the configured end rule.
  - Run 3: the complete 13-defense pack was active. 6 air-targeting defenses found in 28.7 s;
    Copter on side 183° with 1.9 tiles of clearance; 6 Power P.E.K.K.A.s on side 159°;
    abilities on 7 cards; result +2 trophies (2086 → 2088).
  The scan plus card wait took 29-49 s per attack, inside the 60 s scouting phase. Annotated
  scout frames showed the Copter on the side farthest from every air defense and the Pekka
  group on the air-defense side. None of the three live bases had an X-Bow, so its live
  true-positive is still pending; the synthetic height sweep above covers the matcher.
  The current build changes the plan (strongest perimeter ground defense first, distinct
  Pekka points) and never fires abilities; those runs verify the card and manifest path, not
  the current targeting rules.
- **Copter target and Pekka split (current build).** The Copter is aimed at the strongest
  ground-only defense on the outer ring; the Pekkas go to every perimeter defense on
  distinct points. The Copter may be inside an air defense's range when that is the only way
  to put the target first. Abilities are never fired. Covered by unit tests, an offline
  replay, and a live attack. Watch the `base scan` log line: it lists the Copter target and
  every Pekka target before a troop lands.
- **Offline replay (current build).** On the stored `live3_scout.png` frame the planner
  found 6 air-targeting defenses and two perimeter targets: the Guard Post (strength 2, 4.1
  tiles inside the border) and a Firecrackers (strength 9, 4.7 tiles inside). The Copter went
  for the Guard Post, the only ground-only perimeter defense, on side 201° with 2.1 tiles of
  negative clearance (inside air-defense range). The 6 Pekkas were split 3+3 over the Guard
  Post and Firecrackers with six distinct drop points. The Cannon 9.9 tiles inside was
  correctly ignored as a middle defense.
- **Live verification (29 Nov 2026, current build).** One complete Builder Base attack ran
  through the real code path on the 2560×1440 window after the game recovered from its
  connection-lost dialog. 5 air-targeting defenses were found; the three perimeter targets
  were Double Cannon (strength 6) ×2, Double Cannon ×2 and Guard Post ×2. The Copter went for
  the stronger Double Cannon on side 6° with 1.5 tiles of clearance — inside air-defense
  range, as designed for target-first placement. The 6 Pekkas were split 2+2+2 over the three
  targets on six distinct drop points, and no ability was clicked (0 calls). At 30 s the
  attack was at 82% / 2 stars with the Copter still firing at the planned Double Cannon;
  stage 1 then reached 100% and the *Both* rule ended the battle when stage 2 scouting
  appeared. Annotated frames are in the local verification folder.
- **Prep countdown (corrected 29 Nov 2026).** Live 18:16 stage 1 placed only 3/6. The scan
  ran at 18:16:03, the Copter and retries 1–4 at 18:16:10–18:16:28 all fell inside `Battle
  starts in: 16s/4s`, and every one was ignored; retry 5 after zero placed troops. That
  looked like the countdown rejecting drops, so the next build waited it out (18:41–18:46:
  58 s wait, **6/6**; stage 2 waited 56 s, **3/3**). A 19:39:35 capture then showed the
  cards and the red border during `Battle starts in: 28s`, and a drop during prep starts the
  battle immediately, so the wait is gone again: both villages scan and deploy at once. The
  18:16 losses were the header-based retry tapping already-deployed cards, fixed separately.
- **Retry points (29 Nov 2026).** Four stage-1 retries tapped `(2009, 717)` four times. On a
  crowded floor the separation steps reach 0.0, where the distance test accepts a point
  already used. `drop_points` now rejects used points at every step and returns fewer points
  instead of duplicates; the retry then uses the free spots that are left.
- **Stage-2 live verification (29 Nov 2026).** Two trophy attacks reached the second village
  after a 100% stage 1. Each one detected all 7 Pekka cards (6 darkened survivors + 1 fresh),
  sent the Copter first, and placed all 7 on distinct points around 5-6 perimeter defenses.
  Both attacks recovered TRY AGAIN dialogs mid-flow and the Fast Forward toggle logged
  `now 4x` in both. After the connection-safe drop change (19:31 build) the 19:40 cycle
  placed **6/6** in stage 1 and **5/5** in stage 2 with `all forces deployed`, both at 4×.
  The 19:33 cycle lost its battle to a client restart during stage 2; the bot saw the Battle
  button, left the dead battle at once and started the next cycle.
- **Portrait retry and late-card live verification (29 Nov 2026, 21:27-21:30).** One trophy
  cycle ran on the rebuilt bot. Stage 1 detected 6 perimeter targets and placed **6/6**; the
  guard logged `card at x=1439 is already deployed — not tapping it (ability stays unused)`
  when the deploy loop reached a card that had already dimmed, then retry 1 placed the one
  genuinely missed Pekka. Stage 2 re-read the bar on the border frame, found **7/7** cards
  (six survivors + the fresh one) and placed all seven in one round, 8.7 s, no retry. Fast
  Forward reached 4×; the battle closed with Return Home after 114 s. No ability was fired.
- **Compact stage-2 base (29 Nov 2026, 21:39).** A stage-2 arena was much wider than the
  base: the red border ring sat >10 tiles from every defense, so `_perimeter_targets` found
  no target and the scout gate refused four rounds in a row. The bot left all six Pekkas on
  the bar and lost the second village. The border band is still tried first; when it is
  empty and at least three defenses are visible inside the border, the base's own outer
  shell (outer half of the defense cluster radius) is used as the perimeter. Fewer than
  three hits still fails closed.
- **Stage-2 card state (29 Nov 2026).** A 17:05 trophy run exposed the remaining stage-2
  failure: three Pekka cards had died in stage 1, and the survivor template also matches
  those dead cards because both show dark art. The helper tapped the first *dead* card, so
  no troop was selected and the red border never appeared — eight rounds of
  `red border not found — not deploying`. The card **header** is the state signal for a
  deployable card: it keeps its saturated purple/blue header (sat ~140-170), while a spent
  or dead card's header is grey (sat 0). `_bb_ready_card_slots` reads the header strip and
  `_bb_find_troop_cards` refuses template hits on grey slots. For a card that was already
  dropped, however, the header stays coloured while the troop is alive; the **portrait
  background** is the signal there (bright while undeployed, dimmed on the field, dark when
  dead). `_bb_redeploy_missed_cards` retries only bright portraits, and the `N/M placed` log
  counts the bar's spent cards rather than the clicks.
- **Stage-2 red border.** A Builder Base battle auto-selects the first troop card in stage 1,
  which is why the red deploy border is visible there without a click. The second village
  starts with nothing selected, so the helper taps the first **live** Pekka before reading
  the border and keeps it selected for its drop (a Copter drop clears that state, so the
  first Pekka is then tapped normally). A dead first card was the 17:05 failure above: no
  selection means no border. If the selection is lost during the scan, the missed-card
  retry places the Pekka anyway. The fix is live-confirmed: on 29 Nov 2026 at 15:47 the
  stage-2 scan found the border on the first attempt and `7/7 card(s) deployed (round
  1/8)`; the captured frames show the Copter first, the Pekkas spread around the village
  and the stage-2 star animation, and the battle ended with Return Home after 101 s.

## Logs

Each battle logs lines such as:

```text
Power P.E.K.K.A.: preflight passed — card templates and defense pack found (13 defense(s))
Builder Base (Power P.E.K.K.A., stage 1): base scan — 5 air-targeting defense(s); 3 perimeter target(s): Double Cannon x2, Double Cannon x2, Guard Post x2; Copter -> Double Cannon (strength 6.0) side 6° (1.5 tiles clear)
Builder Base (Power P.E.K.K.A., stage 1): Battle Copter deployed first -> Double Cannon on side 6° (1.5 tiles clear of air-defense range)
Builder Base (stage 1): 6 Power P.E.K.K.A.(s) still on the bar - retry 1/5
Builder Base (stage 1): all forces deployed
Builder Base (Power P.E.K.K.A., stage 1): 6/6 Power P.E.K.K.A.(s) placed on 6 distinct point(s) around 3 perimeter defense(s) (Double Cannon x2, Double Cannon x2, Guard Post x2) in 10.6s
Builder Base (trophy): stage 1 done (100%) after 34s — moving to the second village
Builder Base (Power P.E.K.K.A., stage 2): base scan — 4 air-targeting defense(s); 3 perimeter target(s): Mega Tesla x3, Firecrackers x2, Firecrackers x2; Copter skipped
Builder Base (trophy): stage 2 — 7/7 card(s) deployed (round 1/8)
Builder Base: Fast Forward shows 1x — clicking it (attempt 1/3)
Builder Base: Fast Forward is now 4x
```

A gate refusal logs the exact reason, e.g.:

```text
Builder Base (Power P.E.K.K.A.): scout gate — only 0 air-targeting defense(s) matched (need 1); matches: Firecracker=0. Not deploying.
```

## Tests

```text
python -m unittest discover -s tests -p 'test_bb_power_pekka.py' -v
```

The tests use synthetic frames and mocks; they do not need the game. The shipped-pack test
reads the real 16:9 crops and skips when that pack is absent.
