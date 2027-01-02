# Deploy mechanics

What AresPilot actually does during a raid, for anyone tuning strategies or reading the code.

For the recommended army and the setup that makes it work, see
[Prepare your army](../README.md#3-prepare-your-army) in the README Quick start.

## Valkyries, Sneaky Goblins, Super Minions

These three share one routine. Per raid, in order:

1. **Select the troop** in the deploy bar. Abort if its icon isn't there.
2. **Drag-deploy around the perimeter.** One continuous press-and-drag from a randomly chosen
   corner, through four corner segments, then release — this empties the selected slot in a line
   along the base edges. Start corner and direction are randomized every raid (at 16:9 it starts
   left or right; at 16:10 it may also start from the top), and each segment's duration is
   jittered ±10%.
3. **Super Dragon**, if it's in the bar.
4. **Earthquake spells**, then **heroes** (see below).

Siege machines are never deployed, in any strategy.

Because step 2 is a drag rather than individual taps, exact troop count matters less than
filling the slot — the drag spreads whatever you're carrying along the edges.

## Earthquakes and heroes

The same in every Home Village strategy, once the troops are down:

1. **Pick a corner** of the village at random: left or right.
2. **Earthquakes**: 11 clicks along the diagonal from that corner towards the opposite one. The
   first and the last stay well inside the village (18% of the diagonal from its corners), evenly
   spaced with a small jitter (±20% of the spacing, up to 0.7 tiles off the line). It clicks all
   11 points regardless of how many Earthquakes you're carrying; once you're out, the remaining
   clicks land harmlessly.
3. **Dragon Duke, then Queen**, each at a random spot of a 3-tile box at that same corner, 0.4 s
   later its ability.
4. **Royal Champion, Warden, King, Prince**, in random order, each on a different side of the
   village and away from the corners. The heroes go down one right after the other: each
   ability fires 0.4 s after its own hero, without holding up the next.

**How long it takes.** Every attack draws its own length for the whole deployment, first troop to
last ability: 5.5 to 7.5 s, then ±25% on top, never below 4.8 s (so 4.8 to 9.4 s). It is shared out among troops,
earthquakes and heroes, and each gap between two taps or two heroes varies by ±25%. Strategies that
drag their troops keep their own drag time: only the earthquakes and heroes follow the window, with
their share of it. A step that runs late is made up for by the next ones. A second round of taps, or
the event's reward, can make an attack longer.

The bot looks for the event's reward overlay every 0.25 s; taps made just before it showed up are done
again. After the last tap, if the card has not turned grey, the points are tapped once more.

Heroes that are not in the bar are skipped. The top and bottom corners are never the start: one
is off the screen, the other under the troop bar.

## Edrags

A different routine: **12 Electro Dragons** placed individually around the diamond perimeter,
one tap each, rather than dragged. Earthquakes and heroes follow as above.

## Barch

**22 troops, one click each**, along a lap of the village (barbarians and archers share one
card). Every attack draws again:

- the **corner** the lap starts from (within 1.5 tiles) and its **direction**;
- how many troops make a **full lap**, from **17 to 24**: with 18, the last 4 overlap the first
  ones; with 22 the lap closes exactly; with 24 the troops are closer together and the lap stops
  a little short;
- each troop's own spot: ±20% of the spacing, and less than a tile off the line, always
  outside the red "no deploy" border.

The parts of the perimeter that cannot be clicked are skipped: the top corner is off the screen,
the bottom one is under the troop bar and the *Boost Heroes* button. Earthquakes and heroes follow as
above.

## Builder Base

Baby Dragon is the only supported strategy (Night Witches is listed in the UI but still under
development). Per battle:

1. **Full zoom-out**, fast: the game shows the red "no deploy" border only for a few seconds.
2. **Read the border.** Red-dominant pixels → straight segments along the two isometric grid
   directions → convex hull. The Overall Damage panel is masked out (its stars are red too), and
   a hull smaller than a real border (fire, wooden walls) is rejected.
3. **One spot per dragon**, each a random **2–8 tiles** outside the border, spread evenly
   around the village from a random side. Only spots on the playable floor count (not on the
   HUD, the troop bar or the buttons): when a big village fills the floor on one side, the
   dragons are spread evenly over the open sides instead.
4. **Never stacked.** Every dragon lands at least **5 tiles** from the others. On a crowded
   floor that gap shrinks step by step; past that, each dragon takes the free spot farthest
   from the others, so two dragons never share a spot.
5. **Drop** each dragon on its spot, its card selected on the dragon's head — never on the
   troop-switch button — all within ~3 s. The Battle Machine / Flying Machine goes
   last, on a spot of its own at least 5 tiles from every dragon (the farthest free spot on
   a crowded floor).
6. **Retry missed drops.** A card that still shows its troop-switch button was not deployed:
   it is dropped again 2–3 tiles out, away from every spot already used, up to 5 rounds.
7. **Abilities**: every card clicked together after a random **10–20 s** (not in *Elixir*
   mode, which surrenders right away).

If no border shows, the bot falls back to the older diamond deploy.

**Trophy mode, second village.** After the first village reaches 100% (read twice from the
Overall Damage percent), the bot zooms out, selects a ready card and taps the village centre (on
the buildings) so the game shows the border, then repeats steps 2–6 with the surviving dragons
and the fresh cards only (grey cards are dead and skipped). With no border it uses a ring around
the village centre.
