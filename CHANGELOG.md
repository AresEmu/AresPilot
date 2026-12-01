# Changelog

## Unreleased

### New
- **Connection lost recovery.** Clash of Clans' "Connection lost … TRY AGAIN" dialog is
  clicked automatically; the bot waits 4 s and resumes the interrupted action. After 12
  failed clicks it pauses 60 s before retrying, so a long outage does not become a click
  storm. It works during attacks, result screens, chests, navigation and idle wakes.
- **Power P.E.K.K.A. targeting.** The Battle Copter now goes for the strongest ground-only
  defense on the outer ring first; the Power P.E.K.K.A.s split over every perimeter
  defense, each on its own drop point, and abilities are never fired. Drop points aim for
  5 tiles of separation, stepping down only on a crowded floor.
- **Power P.E.K.K.A. stage 2.** The darkened survivor cards are matched with their own
  template and merged with the fresh card by slot, so the second village deploys all 6-7
  surviving Pekkas instead of one. Only cards with a coloured header are deployable, so a
  card that died in stage 1 is never selected. Stage 2 starts with no card selected, so the
  first undeployed Pekka is tapped to show the red deploy border and stays selected for its
  own drop. A Builder Base army is fixed for the battle, so one round places every ready
  card; a card whose portrait already dimmed is never tapped again, and a round that could
  not deploy is retried (8 failures, the same as the round cap). If the Copter has no
  perimeter ground target in stage 2, the Pekkas deploy without it.
- **Builder Base Fast Forward.** When the green 1x/4x toggle appears after 120 s, the bot
  clicks it to 4×. It clicks only while the 1x art is visible, so it never toggles back.

### Changed
- **Guard Post defense pack.** A second in-game Guard Post crop (lower-level view) is
  matched alongside the max-level crop, so either view counts.

### Fixed
- **An unverified stage-2 round tapped the Copter again.** A round whose Pekka check was
  interrupted looked like a failed drop, so the next round selected the Copter card again.
  The hero card stays coloured while it is alive, so the second tap could fire its ability.
  A successful Copter click is now recorded, and stage 2 does not offer the card again
  even when no Pekka placement could be verified.
- **Stage 2 turned every Copter planning failure into a Pekkas-only attack.** The
  `pekkas_only_fallback` path caught every `ScoutError`, so a real ground target with no
  free Copter spot (or too few Pekka spots around it) silently bypassed the Copter-first
  gate. The planner now raises `CopterTargetUnavailable` only when there is no perimeter
  ground defense; that is the only error the stage-2 fallback catches. Every other
  scouting/planning error leaves the battle as before.
- **An unavailable post-deployment frame marked Pekkas as used.** When the stage-2 bar
  re-read failed, the first `deployed` cards were assumed placed and added to
  `_bb_stage2_used_points`, so a Pekka still on the bar could be skipped forever. The
  round is now unverified and every card stays eligible for the next round.
- **A missing pre-tap frame tapped a card blind.** If the portrait guard could not capture
  the screen, `_bb_click_card_and_drop` still clicked the card, which could fire a deployed
  troop's ability. It now waits and retries the guard before issuing the card click.
- **An aborted first drop still tapped the machine and ran the diamond fallback.**
  `_bb_drop_troops` ignored the abort result from `_bb_tap_cards_onto`, so a battle that
  ended (or a lost capture) during the first Baby Dragon batch still clicked the machine
  and then fell back to the diamond deploy on the home screen/modal. It now stops before
  the machine, and stage 1 only uses the diamond fallback when there was genuinely no
  free drop point. Trophy stage 2 also skips ability activation after an aborted drop.
- **An interrupted post-drop check counted every P.E.K.K.A. as placed.** When the retry's
  card-state read was interrupted (`None`), the plan helper replaced it with an empty
  missed list, reported every Pekka as placed, and stage 2 marked them used. The
  interrupted result is now propagated; the round fails as unverified and the cards stay
  eligible for the next round.
- **A dropped battle during a retry was counted as a successful deploy.** If the server
  dropped the battle while a Power P.E.K.K.A. retry was placing a card, the retry read the
  home screen as an empty troop bar and the caller ran the end rule on a battle that was
  already gone. The abort is now propagated as a distinct `_BB_DEPLOY_BATTLE_OVER` result,
  the stage loops leave the result screen/home immediately, and no drops are counted.
- **Baby Dragon retries and abilities were changed by the Power P.E.K.K.A. work.** Dragon
  retries use their original troop-switch-button detector again (2-3 tiles out), and the
  documented 10-20 s ability activation is preserved (still skipped in Elixir mode). The
  no-ability rule is scoped to Power P.E.K.K.A., whose cards are never re-tapped.
- **Power P.E.K.K.A. retried deployed cards on night maps.** The portrait check required
  saturation ≥158 and brightness ≥160. A dimmed night-map portrait keeps sat ~158-162 while
  its brightness falls to ~160-181, so the saturation test passed and the retry tapped
  deployed cards (firing their abilities). Live 30 Nov 00:41: all six Pekkas were on the
  field by 00:41:52 but the bar was still fully bright at 00:41:47–48, so the retry
  re-tapped five. Live 01:04, 01:10 and 01:30 repeated it, and stage 2's last card read
  sat 159 / val 161. The check now uses brightness (val ≥186) as the separator, with a low
  saturation floor (≥100) to reject grey/dead patches: undeployed val 190-214, deployed
  val 160-181, dead 113-132. A 3 s settle grace (`_BB_DEPLOY_SETTLE_MIN`) still lets the
  fade start before the retry decides. Live 01:36: stage 1 **6/6 in 14.1 s** and stage 2
  **3/3 in 9.4 s**, both with zero retry rounds and no ability taps.
- **Power P.E.K.K.A. retries tapped cards that were already deployed.** The header band
  stays coloured while a deployed troop is alive, so the missed-drop check re-tapped every
  card after a successful drop. Live 19:40: stage 1 placed all 6 by 19:40:33, then retries
  1-2 logged "6 still on the bar" and re-tapped all 6; the final log still said 6/6 while
  retry 3 saw 5 after one died. The portrait background is now the state signal: bright
  while undeployed, dimmed one second after the drop even though the saturation can stay
  high, and grey when dead. Retries drop only bright cards and a dimmed card is never
  tapped, so a tap cannot fire its ability.
- **Power P.E.K.K.A. stage 2 skipped ready cards and counted them as placed.** The old
  portrait sample was a lower strip that mixed in troop art, so a ready card read val ~146
  against a 147 threshold; the scan also sampled the exact slot centre while the deploy
  guard derived the slot from the tap point and landed one pixel off. Live 21:59: three
  Pekkas were ready, one was dropped, two were skipped, and the battle still logged 3/3.
  The check now reads the top-left portrait background (ready val ~190-214, spent ~160-181,
  dead ~113-132), uses the brightness test, and snaps the guard to the scan's slot grid.
- **Power P.E.K.K.A. stage 2 left a card on the bar.** The camera lands while the troop bar
  is still sliding in, so the first scan can miss the last card (live 21:04: 4/4 deployed,
  the fresh seventh card stayed undeployed). The bar is re-read on the border frame and any
  card that appeared meanwhile is added before the plan is made; live 21:29 then placed
  **7/7** in one round.
- **Power P.E.K.K.A. refused a compact stage-2 base.** The perimeter was defined only as
  "within 5 tiles of the red border". Live 21:39: the stage-2 arena was much wider than the
  base, every defense was >10 tiles inside the border, and four scout rounds refused, so six
  Pekkas never left the bar. The border band is still tried first; when it is empty and at
  least three defenses are visible, the base's own outer shell (outer half of the defense
  cluster radius) becomes the perimeter. Fewer hits still fail closed.
- **Power P.E.K.K.A. waited out a countdown it did not need.** Both villages show
  `Battle starts in: Ns` while the cards are already usable, and a drop during the countdown
  starts the battle at once. The deploy now zooms out and scans immediately instead of
  waiting up to 75 s (live 19:39:35: cards and the red border were visible at
  `Battle starts in: 28s`).
- **Retry drops all landed on one pixel.** On a crowded floor the separation steps shrink to
  0.0, where the "far enough away" test accepted a point already used, so four retries in a
  row tapped `(2009, 717)`. A used point is now rejected at every step, and `drop_points`
  returns fewer points instead of duplicates when the floor is full.
- **A dropped battle stalled the run for seven minutes.** When the server closed a battle
  during a connection outage, the game came back to the village with no result screen; the
  trophy loop waited the full 330 s battle timeout, then another 87 s for a Surrender button
  that is not on the home screen. The Battle button is now checked each pass, so a battle
  that vanished ends the wait at once and the next attack starts normally.
- **A connection blip no longer swallows a troop drop.** The card tap and the field tap are
  now separated by a screenshot. If the "Connection lost" dialog opened between them, the
  bot clicks TRY AGAIN, selects the card again and drops it instead of tapping the modal.
  A blip also no longer consumes one of the five retry rounds (live 19:18: two retries were
  spent on the dialog and one Pekka stayed on the bar).
- **Power P.E.K.K.A. stage 2 left its troops on the bar.** The survivor card template also
  matches the cards that died in stage 1 (both show dark art), so the helper selected a
  dead first card; no troop was selected and the red border never appeared — a live 17:05
  run burned eight rounds on `red border not found`. Cards are now classified by their
  header band: a deployable card keeps a saturated purple/blue header, a spent or dead card
  is grey. Stage 2 taps the first undeployed Pekka, the missed-drop retry re-drops only
  cards whose portrait background is still bright, and the `N/M placed` log counts the
  bar's spent cards instead of the clicks.

## 1.2.2

### Fixed
- **Builder Base walls off for the whole run after one bad look.** The first check reads
  the BB wall prices; when that look did not get them (Build panel not opened, list not
  read to the end — before 1.2.1 the walk stopped after 14 scroll steps) the BB walls were
  never tried again until the bot was restarted. A look cut short is now tried again at
  the next checks, up to 3 times; only a whole Build list without a Wall row turns the BB
  walls off for the run.

## 1.2.1

### Fixed
- **Builder Base: dragons stacked on each other** (every mode, both villages of Trophy).
  When a side of the village had no room, its drop slid onto the next one, and with more
  dragons than free zones two shared a spot: those dragons flew as one clump. Each dragon
  now gets its own spot, spread evenly over the sides with room and at least 5 tiles from
  the others (the gap shrinks only on a crowded floor, never to the same spot). Retried
  drops keep away from the spots already used.
- **Walls not upgraded, second round skipped.** The Build panel sorts its list by what
  the loot can pay, so the Wall row moves: after a batch paid with elixir, or with full
  storages and the new November buildings, it sat past the 14 scroll steps the bot
  looked at, and every pass ended with "Wall row not found". The bot now scrolls down to
  the real end of the list (it stops when the list no longer moves), and the panel is
  wheeled back to the top in up to 6 bursts instead of 3.

### Changed
- **Builder Base abilities** fire after a random 10–20 s (was 10–25 s), also in the
  fallback diamond deploy (was a fixed 10 s).

## 1.2.0

### Fixed
- **Reward chests (November 2026 update).** The Claim Reward and Continue buttons changed
  look, so the end-of-battle chest was no longer recognised and the bot waited on the
  result screen. The new buttons are matched again; the bot claims the chest, taps it open
  and presses Continue on the reward, whatever the chest or the reward is.

### New
- **Star Bonus chests.** The chest after 2 stars and the 5-star "Star Bonus Received!"
  popup (Claim) are opened the same way: tap until the reward shows, then Continue. More
  reward screens in a row are all continued.

### Changed
- **New README.** Shorter page: download, a 4-step quick start, an army table and
  troubleshooting answers. The full feature list moved to
  [docs/features.md](docs/features.md); running from source is in a collapsible section.

## 1.1.1

### Fixed
- **Log file.** Every module had its own rotating handler on `arespilot.log`; at 5 MB the
  rotation failed on Windows (file in use) and from then on log lines were lost. All
  modules now share one handler.
- **Logs page.** Opening it again appended the whole file a second time and could freeze
  the window on a big log; it now loads only the end of the file, shows complete lines and
  follows the log after a rotation.
- **Builder Base without Baby Dragons.** A battle that opened with no dragon on the bar
  was left running, and the recovery looked for Surrender only (the button is End Battle
  before any troop is down): the bot waited minutes for the Battle button. The battle is
  now ended at once, and after 4 such battles in a row a timed run stops (run until maxed
  waits 5 minutes and tries again).
- **Deploy check.** The check after the last re-drop round ran before the game had time to
  take the dragons, so it could warn about dragons that were in fact placed.
- **Lost game window.** A window handle that died (game or Google Play Games restarted) is
  searched again instead of failing every capture; waits no longer spin when there is no
  capture.
- Closing the app during a run waits up to 3 s for the bot to stop, so the run summary is
  still written.

### Faster
- Screenshots: the capture is converted in one step (about 14 ms less per frame at
  2560×1440, same image).
- Builder Base troop-bar reads look at the card row only, not at the whole frame.

### Changed
- README: new step-by-step **Setup** section (game in English, 16:9 and the display switch
  for ultrawide monitors, Python and Tesseract install, army per strategy, Run page options,
  common problems, exe build).
- `pywin32` removed from `requirements.txt` (it was not used).

## 1.1.0 — AresPilot

First release under the **AresPilot** name (based on
[BasePilot](https://github.com/efebolukbasi/BasePilot) by Efe Bolukbasi, MIT).

### New
- **New name and logo.** The app, the exe (`AresPilot.exe`) and the data folder
  (`%LOCALAPPDATA%\AresPilot`) are renamed; settings from an older `BasePilot` install are
  copied over on the first start.
- **New interface.** Black, Apple-style design with a sidebar, header Start / Stop and
  iOS-style switches.
- **Builder Base Trophy mode.** Plays the first village to 100%, then attacks the second
  village with the surviving dragons and the fresh cards, and waits for the battle to end.
- **Baby Dragon edge deploy.** Reads the red border around the village and drops the dragons
  in six zones 2–8 tiles outside it, kept on the playable floor; machine with one dragon,
  abilities together after 10–25 s.
- **Missed-drop retries.** Dragons still on the bar after the deploy are dropped again, up to
  5 rounds.
- **Last run remembered.** The Run page restores village, army, Builder Base mode, duration
  and switches.

### Fixed
- Cards were tapped near the troop-switch button, which sometimes switched the troop
  instead of selecting it; the card select also needed more time to register.
- In the second village the Overall Damage stars were read as part of the red border,
  sending drops inside the village.
- Number fields in the interface were not centred.

### Changed
- The Players page shows "Work in progress" while the player list and multi-run are
  reworked.
- Clearer disclaimer: AresPilot is a personal educational project, not affiliated with
  Supercell, and the author does not condone cheating. The app shows it on the first start
  and runs only after it is accepted.
- The log no longer contains the account name from the game window title.
- README: removed the farming statistics section.

## 1.0.1 — BasePilot fork

October 2026 UI update of BasePilot: Home Village templates, Build panel auto upgrade, wall
upgrades, price/HUD reader and the other changes listed in the README.
