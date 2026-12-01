'''Power P.E.K.K.A. scouting and drop planning for the Builder Base.

The bot cannot read the game's memory or command troop AI.  What it can do is look at the
enemy village, match the visible defenses from a template pack, and drop the Battle Copter
so the strongest ground-only defense on the outer ring is its first target.  The Power
P.E.K.K.A.s then go to the perimeter defenses, closest to the red border first, with one
distinct drop point per Pekka so they do not walk as one clump.  Defenses in the middle are
ignored; on a compact base in a wide arena the base's own outer shell stands in for the
border ring.  The troop AI still chooses its own targets once the troops are on the field.

The template pack is deliberately fail-closed: ``templates/<aspect>/bb_defenses.json`` lists
the defense templates, their ranges, their relative strength, and whether they target air.
Without the manifest, a template file, at least one visible air-targeting defense, a ground-
only defense in the outer ring for the Copter, or any perimeter defense for the Pekkas,
:func:`scout_defenses` / :func:`plan_deployment` raise :class:`ScoutError` and the bot does
not deploy.

Manifest shape (all names are files next to the manifest)::

    {
      "version": 1,
      "min_air_defenses": 1,
      "defenses": [
        {
          "name": "Firecracker",
          "air_targeting": true,
          "range_tiles": 7.0,
          "templates": ["bb_airdef_firecracker_lv1.png", "bb_airdef_firecracker_lv2.png"],
          "family_templates": ["bb_family_firecrackers_1.png", "…", "bb_family_firecrackers_10.png"],
          "family_threshold": 0.72
        },
        {
          "name": "Cannon",
          "air_targeting": false,
          "range_tiles": 7.0,
          "strength": 5.0,
          "templates": ["bb_def_cannon_lv1.png"]
        }
      ]
    }

``strength`` is an optional relative threat score for the Copter's target choice.  When it is
missing, the defense's ``range_tiles`` is used, so older packs still load.  Only the
air-targeting entries are required for the scout gate.  The Copter also needs at least one
ground-only entry in the outer ring; a pack with no ground-only defense is refused rather
than attacked blindly.
'''
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from app.core import bb_edge

MANIFEST_FILENAME = 'bb_defenses.json'
# TM_CCOEFF_NORMED score.  One crop per defense is not enough across building levels; the
# manifest can list several templates per defense and the matcher merges their hits.
# Real in-game defenses score lower than a pasted crop: lighting, level art and the red
# border differ.  Live max-level samples scored 0.70-0.82 while a home base scored no hit
# at 0.65, so 0.65 is the working floor.  Raise it if a theme starts producing false hits.
MATCH_THRESHOLD = 0.65
# The scout calls _bb_zoom_out before matching, which shrinks buildings to ~0.78 of their
# default-zoom size (measured live: Air Bombs 0.875 -> 0.879 at 0.78, Archer Tower 0.753 ->
# 0.780, Firecrackers 0.720 -> 0.735).  Match at the default scale as well so the same crop
# works before and after the zoom, and at 0.74 for a slightly deeper zoom.  This is a zoom
# correction only: different building LEVELS still need their own crops in the manifest.
SCOUT_SCALES = (1.0, 0.78, 0.74)
# Family templates are wiki art for every building level, cropped to the distinctive upper
# band.  The matcher searches a half-resolution copy, so these scales are relative to the
# wiki art size (0.22-0.46 on the half-size image is 0.44-0.92 on screen).  The masked NCC
# then verifies the hit against the alpha shape, so grass and UI never contribute.
FAMILY_SCALES = (0.22, 0.28, 0.34, 0.40, 0.46)
FAMILY_MATCH_THRESHOLD = 0.72
FAMILY_PREFILTER_THRESHOLD = 0.45
# Different levels of one building can land a few dozen pixels apart.  Merge family hits at
# a wider radius than in-game crops so one building is not counted several times.
FAMILY_MERGE_FRAC = 0.035
DEFAULT_RANGE_TILES = 7.0
MIN_AIR_DEFENSES = 1
# Defenses within this many tiles of the red border are on the perimeter.  Anything deeper
# inside the border is a middle defense and is left alone.  A fixed band is robust: one stray
# match far from the base cannot shrink the target set.  The border is ~6 tiles from the
# village centre on the live captures, so 5 tiles keeps the middle out while catching the
# ring.  When the band is empty because the arena is much wider than the base (stage 2), the
# base's own outer shell is used instead; see _perimeter_targets.
PERIMETER_DEPTH_TILES = 5.0
# A compact base in a wide arena can sit entirely outside that border band.  With at least
# this many visible defenses the base's own outer shell is used instead: hits in the outer
# half of the defense cluster's radius.  Fewer hits cannot define a ring, so the gate stays
# shut rather than aiming Pekkas at a guess.
_COMPACT_MIN_DEFENSES = 3
_COMPACT_OUTER_RADIUS_FRAC = 0.5
# Drop bands outside the red border, in tiles.  The Pekkas land in a band far enough out
# to clear the deploy line even when the red hull is the base's wall line (the line sits
# 4-7 tiles outside the walls on the live captures); the Copter may use a wider one because
# it is aimed at a specific perimeter defense and may need to come closer to put that
# defense first.
PEKKA_DISTANCE_TILES = (4.0, 8.0)
COPTER_DISTANCE_TILES = (2.0, 8.0)
# Pekkas dropped close together walk and fight as one clump.  Five tiles is the target; the
# planner moves a Pekka farther along the open perimeter rather than accepting a pair.
PEKKA_SEPARATION_TILES = 5.0
# On a crowded floor the gap shrinks step by step.  The last step only rejects the exact same
# pixel, so two Pekkas never share a drop point.
PEKKA_SEPARATION_STEPS = (PEKKA_SEPARATION_TILES, 4.0, 3.0, 2.0, 1.0, 0.0)
PEKKA_FALLBACK_DISTANCE_TILES = (2.0, 8.0)
# The strategy has no user-facing options and never fires abilities.  The Copter still goes
# first; this gap is fixed so the Run page stays clean.
DEPLOY_GAP_SECONDS = 1.0
# Kept as a positive default for callers that still want a hard air-defense clearance gate.
# The strategy itself passes None: hitting the strongest ground defense first is the primary
# goal, and air-defense clearance is only a tie-breaker.
DEFAULT_COPTER_CLEARANCE_TILES = None


class ScoutError(RuntimeError):
    '''The layout or its air-targeting defenses could not be identified reliably.'''


class ManifestError(ScoutError):
    '''The defense template pack is missing or invalid.'''


class CopterTargetUnavailable(ScoutError):
    '''No ground-only defense on the outer ring for the Copter.

    Stage 2 may continue with the Pekkas when this is the only failure; every other
    planning/scouting error stays fatal (the Copter-first gate must not be bypassed).'''


@dataclass(frozen = True)
class DefenseSpec:
    name: str
    templates: Tuple[str, ...]
    air_targeting: bool
    range_tiles: float
    family_templates: Tuple[str, ...] = ()
    family_threshold: float = FAMILY_MATCH_THRESHOLD
    strength: Optional[float] = None

    def __post_init__(self):
        if self.strength is None:
            object.__setattr__(self, 'strength', self.range_tiles)


@dataclass(frozen = True)
class DefenseManifest:
    path: Path
    defenses: Tuple[DefenseSpec, ...]
    min_air_defenses: int = MIN_AIR_DEFENSES


@dataclass(frozen = True)
class DefenseHit:
    name: str
    x: int
    y: int
    air_targeting: bool
    range_tiles: float
    strength: Optional[float] = None

    def __post_init__(self):
        if self.strength is None:
            object.__setattr__(self, 'strength', self.range_tiles)


@dataclass(frozen = True)
class PekkaAssignment:
    '''One perimeter defense and the distinct Pekka drop points around it.'''
    defense: DefenseHit
    points: Tuple[Tuple[int, int], ...]
    angle_deg: float

    @property
    def count(self):
        return len(self.points)


@dataclass(frozen = True)
class DeployPlan:
    pekka_points: Tuple[Tuple[int, int], ...]
    pekka_assignments: Tuple[PekkaAssignment, ...]
    copter_point: Optional[Tuple[int, int]]
    copter_angle_deg: Optional[float]
    copter_clearance_tiles: float
    air_defenses: Tuple[DefenseHit, ...]
    ground_defenses: Tuple[DefenseHit, ...] = ()
    copter_target: Optional[DefenseHit] = None

    def summary(self):
        '''One-line scouting summary for the run log.'''
        if self.copter_point is not None and self.copter_angle_deg is not None:
            target = (' -> %s (strength %.1f)' % (self.copter_target.name, self.copter_target.strength)
                      if self.copter_target is not None else '')
            copter = 'Copter%s side %.0f° (%.1f tiles clear)' % (
                target, self.copter_angle_deg, self.copter_clearance_tiles)
        else:
            copter = 'Copter skipped'
        groups = ', '.join('%s x%d' % (assignment.defense.name, assignment.count)
                           for assignment in self.pekka_assignments)
        return ('%d air-targeting defense(s); %d perimeter target(s): %s; %s'
                % (len(self.air_defenses), len(self.pekka_assignments), groups, copter))


def load_manifest(path):
    '''Read and validate a defense manifest.  Raises :class:`ManifestError` on any gap.'''
    path = Path(path)
    if not path.is_file():
        raise ManifestError(
            'no defense template pack at %s — create bb_defenses.json and the defense crops '
            '(see docs/strategies/power-pekka.md)' % path)
    try:
        raw = json.loads(path.read_text(encoding = 'utf-8'))
    except (OSError, ValueError) as e:
        raise ManifestError('%s is not readable JSON: %s' % (path, e)) from e
    if isinstance(raw, list):
        entries = raw
        min_air = MIN_AIR_DEFENSES
    elif isinstance(raw, dict):
        entries = raw.get('defenses')
        min_air = raw.get('min_air_defenses', MIN_AIR_DEFENSES)
    else:
        raise ManifestError('%s must contain a JSON object or list' % path)
    if not isinstance(entries, list) or not entries:
        raise ManifestError('%s has no "defenses" list' % path)
    try:
        min_air = max(1, int(min_air))
    except (TypeError, ValueError) as e:
        raise ManifestError('%s: min_air_defenses must be an integer' % path) from e
    specs = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise ManifestError('%s: defense #%d is not an object' % (path, index + 1))
        name = str(entry.get('name') or '').strip()
        if not name:
            raise ManifestError('%s: defense #%d has no name' % (path, index + 1))
        templates = entry.get('templates')
        if templates is None and entry.get('template'):
            templates = [entry['template']]
        if templates is None:
            templates = []
        if not isinstance(templates, list):
            raise ManifestError('%s: %s templates must be a list' % (path, name))
        clean_templates = []
        for template in templates:
            template = str(template or '').strip()
            if not template:
                raise ManifestError('%s: %s has an empty template name' % (path, name))
            if not (path.parent / template).is_file():
                raise ManifestError('%s: %s template not found: %s' % (path, name, path.parent / template))
            clean_templates.append(template)
        family_templates = entry.get('family_templates')
        if family_templates is None and entry.get('family_template'):
            family_templates = [entry['family_template']]
        if family_templates is None:
            family_templates = []
        if not isinstance(family_templates, list):
            raise ManifestError('%s: %s family_templates must be a list' % (path, name))
        clean_family = []
        for template in family_templates:
            template = str(template or '').strip()
            if not template:
                raise ManifestError('%s: %s has an empty family template name' % (path, name))
            if not (path.parent / template).is_file():
                raise ManifestError('%s: %s family template not found: %s'
                                    % (path, name, path.parent / template))
            clean_family.append(template)
        if not clean_templates and not clean_family:
            raise ManifestError('%s: %s has no templates' % (path, name))
        try:
            range_tiles = float(entry.get('range_tiles', DEFAULT_RANGE_TILES))
        except (TypeError, ValueError) as e:
            raise ManifestError('%s: %s has a non-numeric range' % (path, name)) from e
        if range_tiles <= 0:
            raise ManifestError('%s: %s range must be positive' % (path, name))
        strength = entry.get('strength')
        if strength is not None:
            try:
                strength = float(strength)
            except (TypeError, ValueError) as e:
                raise ManifestError('%s: %s has a non-numeric strength' % (path, name)) from e
            if strength < 0:
                raise ManifestError('%s: %s strength must not be negative' % (path, name))
        try:
            family_threshold = float(entry.get('family_threshold', FAMILY_MATCH_THRESHOLD))
        except (TypeError, ValueError) as e:
            raise ManifestError('%s: %s has a non-numeric family_threshold' % (path, name)) from e
        if not 0.0 < family_threshold <= 1.0:
            raise ManifestError('%s: %s family_threshold must be in (0, 1]' % (path, name))
        specs.append(DefenseSpec(
            name = name,
            templates = tuple(clean_templates),
            air_targeting = bool(entry.get('air_targeting', False)),
            range_tiles = range_tiles,
            family_templates = tuple(clean_family),
            family_threshold = family_threshold,
            strength = strength))
    if not any(spec.air_targeting for spec in specs):
        raise ManifestError('%s: no defense is marked "air_targeting": true' % path)
    return DefenseManifest(path = path, defenses = tuple(specs), min_air_defenses = min_air)


def _dedupe(centers, min_distance):
    '''Merge hits from several level templates of the same building.'''
    kept = []
    for (x, y) in centers:
        if all(math.dist((x, y), other) >= min_distance for other in kept):
            kept.append((int(x), int(y)))
    return kept


def _battlefield_region(frame, hull = None):
    '''Search box for defense matching, clipped to the red deploy border when known.

    The bottom ``Boost`` buttons and the card bar use the same colours as some buildings and
    produced false Air Bombs hits on live frames.  Ending the box at 76% of the frame height
    keeps the playable floor (a bottom cannon at 74% still matches) without the UI.
    '''
    (h, w) = frame.shape[:2]
    if hull is not None and len(hull) > 0:
        points = hull.reshape(-1, 2)
        margin = int(0.03 * w)
        x0 = max(0, int(points[:, 0].min()) - margin)
        y0 = max(0, int(points[:, 1].min()) - margin)
        x1 = min(w, int(points[:, 0].max()) + margin)
        y1 = min(h, int(0.76 * h))
        if x1 - x0 > 40 and y1 - y0 > 40:
            return (x0, y0, x1 - x0, y1 - y0)
    return (int(0.02 * w), int(0.08 * h), int(0.94 * w), int(0.68 * h))


def scout_defenses(frame, manifest, vision, threshold = MATCH_THRESHOLD, hull = None):
    '''Match every defense template in the battlefield area and return the visible hits.

    Two packs are merged per defense: in-game crops (``templates``) cover the levels they
    were captured from, and wiki-art family templates (``family_templates``) cover every
    level.  Family hits are verified against the alpha shape at a per-defense threshold.

    Raises :class:`ScoutError` when fewer than ``manifest.min_air_defenses`` air-targeting
    buildings are visible.  A miss is never treated as "the base has none": the gate stays
    shut instead.
    '''
    (h, w) = frame.shape[:2]
    region = _battlefield_region(frame, hull)
    merge_distance = max(12, int(0.02 * w))
    family_merge_distance = max(merge_distance, int(FAMILY_MERGE_FRAC * w))
    hits = []
    matched_counts = {}
    for spec in manifest.defenses:
        centers = []
        for template in spec.templates:
            scaled = getattr(vision, 'find_all_template_centers_scaled', None)
            if scaled is not None:
                found = scaled(
                    frame, template, threshold = threshold, region = region,
                    scales = SCOUT_SCALES, max_matches = 6, suppress_pad_frac = 0.55)
            else:
                found = vision.find_all_template_centers(
                    frame, template, threshold = threshold, region = region,
                    max_matches = 6, suppress_pad_frac = 0.55)
            centers.extend(found or ())
        # The family pack adds the levels the in-game crops do not cover.  Both packs run
        # because neither is a superset: a fixed family crop band can miss a level that an
        # in-game crop catches (live level-1 Archer Tower), and vice versa.
        family = getattr(vision, 'find_all_template_centers_family', None)
        if family is not None and spec.family_templates:
            for template in spec.family_templates:
                found = family(
                    frame, template, threshold = spec.family_threshold, region = region,
                    scales = FAMILY_SCALES, max_matches = 3,
                    prefilter_threshold = FAMILY_PREFILTER_THRESHOLD)
                centers.extend(found or ())
        centers = _dedupe(centers, family_merge_distance if spec.family_templates else merge_distance)
        matched_counts[spec.name] = len(centers)
        for (x, y) in centers:
            hits.append(DefenseHit(
                name = spec.name, x = x, y = y,
                air_targeting = spec.air_targeting, range_tiles = spec.range_tiles,
                strength = spec.strength))
    air_hits = [hit for hit in hits if hit.air_targeting]
    if len(air_hits) < manifest.min_air_defenses:
        seen = ', '.join('%s=%d' % (name, count) for (name, count) in matched_counts.items()) or 'none'
        raise ScoutError(
            'only %d air-targeting defense(s) matched (need %d); matches: %s'
            % (len(air_hits), manifest.min_air_defenses, seen))
    return tuple(hits)


def _angle_of(point, centre):
    return math.degrees(math.atan2(point[1] - centre[1], point[0] - centre[0])) % 360.0


def _perimeter_targets(hull, hits, frame_width, *, ground_only = False):
    '''Defenses on the base perimeter as ``(depth, hit)`` pairs, closest to it first.

    A defense is on the perimeter when it is inside the border but no more than
    ``PERIMETER_DEPTH_TILES`` tiles from it.  Deeper defenses are middle defenses and are
    left out.  A hit outside the border is treated as a false match, not as a target.
    ``ground_only`` keeps the ``air_targeting == False`` entries for the Copter target.

    In the second village the arena is often much wider than the base: every defense can
    sit far from the red border, and the border band is empty even though the base clearly
    has an outer ring.  When at least ``_COMPACT_MIN_DEFENSES`` defenses are visible inside
    the border, the base's own outer shell (the outer half of the defense cluster) is used
    instead, so a compact base still gets its Pekkas.  Fewer visible defenses keep the gate
    shut: the outer ring cannot be inferred from one or two hits.
    '''
    inside = []
    for hit in hits:
        depth = -bb_edge.outside_distance_tiles(hull, (hit.x, hit.y), frame_width)
        if depth < 0.0:
            continue
        inside.append((depth, hit))
    ring = [item for item in inside
            if item[0] <= PERIMETER_DEPTH_TILES
            and not (ground_only and item[1].air_targeting)]
    if ring:
        ring.sort(key = lambda item: (item[0], item[1].name))
        return ring
    if len(inside) < _COMPACT_MIN_DEFENSES:
        return []
    centre_x = sum(hit.x for (_depth, hit) in inside) / len(inside)
    centre_y = sum(hit.y for (_depth, hit) in inside) / len(inside)
    radii = [math.dist((hit.x, hit.y), (centre_x, centre_y)) for (_depth, hit) in inside]
    outer_radius = max(radii)
    if outer_radius <= 0.0:
        return []
    ring = [(depth, hit) for ((depth, hit), radius) in zip(inside, radii)
            if radius >= _COMPACT_OUTER_RADIUS_FRAC * outer_radius
            and not (ground_only and hit.air_targeting)]
    ring.sort(key = lambda item: (item[0], item[1].name))
    return ring


def _points_for_target(rays, target, tile_px, count, taken):
    '''``count`` distinct free Pekka spots around ``target``, closest to it first.

    The preferred band is ``PEKKA_DISTANCE_TILES``.  If a corner target cannot hold every
    Pekka there, the wider ``PEKKA_FALLBACK_DISTANCE_TILES`` band is used.  Separation
    shrinks step by step on a crowded floor; the last step only rejects the exact same
    pixel, so two Pekkas never share a drop point.
    '''
    if count < 1:
        return ()
    for distance_range in (PEKKA_DISTANCE_TILES, PEKKA_FALLBACK_DISTANCE_TILES):
        candidates = []
        seen = set()
        for (_deg, spots) in rays:
            for (tiles, point) in spots:
                if not (distance_range[0] <= tiles <= distance_range[1]):
                    continue
                if point in seen:
                    continue
                seen.add(point)
                candidates.append((math.dist(point, (target.x, target.y)),
                                   abs(tiles - 3.0), point))
        if len(candidates) < count:
            continue
        candidates.sort(key = lambda item: (item[0], item[1], item[2]))
        for gap_tiles in PEKKA_SEPARATION_STEPS:
            gap = gap_tiles * tile_px
            chosen = []
            used = list(taken)
            for (_dist, _band, point) in candidates:
                if point in used:
                    continue
                if gap > 0.0 and any(math.dist(point, other) < gap for other in used):
                    continue
                chosen.append(point)
                used.append(point)
                if len(chosen) == count:
                    return tuple(chosen)
    return None


def _copter_spot(rays, target, hits, air, tile_px):
    '''The free Copter spot that puts ``target`` first, then the most clearance.

    The Copter attacks the nearest defense when it lands, so the spot is chosen where the
    strongest perimeter ground defense is the closest visible defense.  If the floor does
    not allow that, the spot with the best "target is nearly nearest" margin is used.  Among
    equally good spots, the one farther outside the border and farther from air-defense
    range wins, so the Copter is not needlessly exposed.
    '''
    best = None
    fallback = None
    for (deg, spots) in rays:
        for (tiles, point) in spots:
            if not (COPTER_DISTANCE_TILES[0] <= tiles <= COPTER_DISTANCE_TILES[1]):
                continue
            target_tiles = math.dist(point, (target.x, target.y)) / tile_px
            nearest_other = min(
                (math.dist(point, (hit.x, hit.y)) / tile_px
                 for hit in hits if hit is not target),
                default = math.inf)
            clearance = min(
                (math.dist(point, (hit.x, hit.y)) / tile_px - hit.range_tiles
                 for hit in air),
                default = math.inf)
            target_first = target_tiles < nearest_other
            margin = nearest_other - target_tiles
            # Among spots where the target is nearest, survival matters most: take the one
            # with the most air-defense clearance, then the clearest target margin, then the
            # closest/farthest-out spot.
            key = (target_first, clearance, margin, -target_tiles, tiles)
            if best is None or key > best[0]:
                best = (key, deg, point, clearance, target_first)
            fallback_key = (margin, clearance, -target_tiles, tiles)
            if fallback is None or fallback_key > fallback[0]:
                fallback = (fallback_key, deg, point, clearance, target_first)
    if best is not None and best[0][0]:
        return best
    return fallback


def plan_deployment(frame, hull, hits, pekka_count, *, copter = True,
                    clearance_tiles = DEFAULT_COPTER_CLEARANCE_TILES):
    '''Aim the Copter at the strongest perimeter ground defense, then split the Pekkas.

    The Copter goes first to the free spot that makes the strongest ground-only defense on
    the outer ring its nearest target, preferring air-defense clearance when there is a
    choice.  The Pekkas then go to every defense within ``PERIMETER_DEPTH_TILES`` of the red
    border, closest to it first.  One Pekka is assigned per target; when there are more
    Pekkas than targets, the extras are distributed round-robin and each gets its own drop
    point, kept ``PEKKA_SEPARATION_TILES`` from every other point (farther along the open
    perimeter when the nearest spots are taken), so the Pekkas do not walk as one clump.
    Defenses deeper inside the base are ignored.  Raises :class:`ScoutError` when no safe
    plan exists.
    '''
    if pekka_count < 1:
        raise ScoutError('no Power P.E.K.K.A. card is ready')
    air = [hit for hit in hits if hit.air_targeting]
    if not air:
        raise ScoutError('no air-targeting defense was identified')
    (h, w) = frame.shape[:2]
    centre = bb_edge.hull_centre(hull)
    rays = bb_edge.free_spots(hull, centre, w, h, distance = (2.0, 8.0),
                              mask = bb_edge.red_edge_mask(frame))
    if not rays:
        raise ScoutError('the red border left no free drop spots on the playable floor')
    tile_px = bb_edge.TILE_FRAC * w

    copter_target = None
    copter_choice = None
    if copter:
        ground_ring = _perimeter_targets(hull, hits, w, ground_only = True)
        if not ground_ring:
            raise CopterTargetUnavailable('no ground defense was found around the base perimeter')
        copter_target = min(
            ground_ring,
            key = lambda item: (-item[1].strength, item[0], item[1].name))[1]
        copter_choice = _copter_spot(rays, copter_target, hits, air, tile_px)
        if copter_choice is None:
            raise ScoutError('no free Copter drop spot 2-8 tiles outside the border')
        if clearance_tiles is not None and copter_choice[3] < clearance_tiles:
            raise ScoutError(
                'best Copter spot is only %.1f tiles outside air-defense range (need %.1f)'
                % (copter_choice[3], clearance_tiles))

    ring = _perimeter_targets(hull, hits, w)
    if not ring:
        raise ScoutError('no defense was found around the base perimeter')
    selected = ring[:pekka_count]
    counts = [1] * len(selected)
    for index in range(pekka_count - len(selected)):
        counts[index % len(selected)] += 1

    taken = []
    if copter_choice is not None:
        taken.append(copter_choice[2])
    pekka_points = []
    assignments = []
    for ((_depth, target), count) in zip(selected, counts):
        points = _points_for_target(rays, target, tile_px, count, taken)
        if points is None:
            raise ScoutError('not enough free Pekka drop spots around %s' % target.name)
        taken.extend(points)
        pekka_points.extend(points)
        assignments.append(PekkaAssignment(
            defense = target,
            points = points,
            angle_deg = _angle_of((target.x, target.y), centre)))

    return DeployPlan(
        pekka_points = tuple(pekka_points),
        pekka_assignments = tuple(assignments),
        copter_point = None if copter_choice is None else copter_choice[2],
        copter_angle_deg = None if copter_choice is None else float(copter_choice[1]),
        copter_clearance_tiles = 0.0 if copter_choice is None else float(copter_choice[3]),
        air_defenses = tuple(air),
        ground_defenses = tuple(hit for hit in hits if not hit.air_targeting),
        copter_target = copter_target)
