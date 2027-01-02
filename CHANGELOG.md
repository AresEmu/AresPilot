# Changelog

## Unreleased

### Added
- **Open game button**, next to Start: opens Clash of Clans through Google Play Games, or
  brings its window to the front (and restores it if minimised) when it is already open.
- **Stop when gold and elixir reach** (Home Village, *Modes*): ends the run once both are at the
  amount you choose, or both storages are full ("Full" = only when full). Off by default; not
  used with Star Bonus or Ranked attack fill.

### Changed
- **Builder Base machine on a spot of its own**, in both stages: at least 5 tiles from every
  dragon, or the farthest free spot when the floor is crowded (it was dropped on a dragon's
  spot). Dragons dropped again keep away from it too.
- **Timing changes.**

## 1.3.0

### Added
- **Barch strategy** (Home Village): 22 Barbarian + Archer drops along a lap of the village.
  Every attack takes a random start corner, direction and spacing; a full lap takes 17 to 24
  troops, so some laps overlap their start, some close exactly and some stop a little short.

### Changed
- **Earthquakes and heroes**, in every Home Village strategy. After the troops, the
  earthquakes go down along the left-right diagonal of the village, from a random end to the
  other. Dragon Duke and Queen follow at that same corner, then the other heroes, one per side.
  Each ability fires 0.4 s after its own hero (was 0–10 s).
- **Faster deployment, a different length every attack.** Troops, earthquakes and heroes together
  take a random 5.5–7.5 s, ±25% and never below 4.8 s (about 11 s before), and the gaps between
  taps vary by ±25%. Dragged troops keep their own drag time. The screen is checked for the event's reward
  every 0.25 s instead of before every tap.

### Removed
- **Siege machines** are no longer deployed, in any strategy.
- **Earthquake placement setting** (Curve / Random): replaced by the diagonal.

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
