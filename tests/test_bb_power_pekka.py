'''Power P.E.K.K.A. Builder Base strategy: manifest gate, scouting, drop plan and the
Copter-first deployment order.  These tests use synthetic frames and mocks; the shipped
16:9 crop pack is checked separately (see docs/strategies/power-pekka.md).'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from app.config import Config
from app.core import bb_edge, bb_power_pekka


def frame_16_9():
    return np.zeros((1440, 2560, 3), dtype = np.uint8)


def plan_hull(scale = 1.5):
    '''A synthetic border big enough to have a real middle outside the 5-tile band.

    The unscaled ``bb_edge.synthetic_hull`` puts its centre only ~4.9 tiles from the edge,
    so the planner's 5-tile perimeter band would include it.'''
    hull = bb_edge.synthetic_hull((1280, 720), frame_16_9()).reshape(-1, 2)
    (cx, cy) = (1280, 720)
    points = [[int(round(cx + (x - cx) * scale)), int(round(cy + (y - cy) * scale))]
              for (x, y) in hull]
    return np.array(points, dtype = np.int32).reshape(-1, 1, 2)


class ManifestTests(unittest.TestCase):

    def write_manifest(self, folder, payload, templates = ('fc.png',)):
        for name in templates:
            (Path(folder) / name).write_bytes(b'not-a-real-png')
        path = Path(folder) / bb_power_pekka.MANIFEST_FILENAME
        path.write_text(json.dumps(payload), encoding = 'utf-8')
        return path

    def test_missing_manifest_is_a_reported_gate(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(bb_power_pekka.ManifestError) as ctx:
                bb_power_pekka.load_manifest(Path(folder) / bb_power_pekka.MANIFEST_FILENAME)
            self.assertIn('no defense template pack', str(ctx.exception))

    def test_manifest_requires_an_air_targeting_defense(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Cannon', 'air_targeting': False, 'range_tiles': 7, 'templates': ['fc.png']}]})
            with self.assertRaises(bb_power_pekka.ManifestError) as ctx:
                bb_power_pekka.load_manifest(path)
            self.assertIn('air_targeting', str(ctx.exception))

    def test_manifest_rejects_a_missing_template_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['missing.png']}]}, templates = ())
            with self.assertRaises(bb_power_pekka.ManifestError) as ctx:
                bb_power_pekka.load_manifest(path)
            self.assertIn('template not found', str(ctx.exception))

    def test_manifest_loads_ranges_and_air_capability(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'min_air_defenses': 2, 'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['fc.png']}]})
            manifest = bb_power_pekka.load_manifest(path)
            self.assertEqual(manifest.min_air_defenses, 2)
            self.assertEqual(len(manifest.defenses), 1)
            self.assertTrue(manifest.defenses[0].air_targeting)
            self.assertEqual(manifest.defenses[0].range_tiles, 7.0)

    def test_manifest_loads_strength_and_defaults_to_range(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['fc.png']},
                {'name': 'Cannon', 'air_targeting': False, 'range_tiles': 8,
                 'strength': 5, 'templates': ['fc.png']}]})
            manifest = bb_power_pekka.load_manifest(path)
            specs = {spec.name: spec for spec in manifest.defenses}
            self.assertEqual(specs['Firecracker'].strength, 7.0)
            self.assertEqual(specs['Cannon'].strength, 5.0)

    def test_manifest_rejects_a_negative_strength(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'strength': -1, 'templates': ['fc.png']}]})
            with self.assertRaises(bb_power_pekka.ManifestError) as ctx:
                bb_power_pekka.load_manifest(path)
            self.assertIn('strength', str(ctx.exception))

    def test_manifest_loads_family_templates_and_threshold(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Hidden Tesla', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['fc.png'], 'family_templates': ['family_1.png', 'family_2.png'],
                 'family_threshold': 0.8}]}, templates = ('fc.png', 'family_1.png', 'family_2.png'))
            spec = bb_power_pekka.load_manifest(path).defenses[0]
            self.assertEqual(spec.family_templates, ('family_1.png', 'family_2.png'))
            self.assertEqual(spec.family_threshold, 0.8)

    def test_manifest_allows_a_family_only_defense(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'X-Bow', 'air_targeting': True, 'range_tiles': 12,
                 'family_templates': ['family_xbow_1.png']}]}, templates = ('family_xbow_1.png',))
            spec = bb_power_pekka.load_manifest(path).defenses[0]
            self.assertEqual(spec.templates, ())
            self.assertEqual(spec.family_templates, ('family_xbow_1.png',))

    def test_manifest_rejects_a_missing_family_template_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_manifest(folder, {'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['fc.png'], 'family_templates': ['missing_family.png']}]})
            with self.assertRaises(bb_power_pekka.ManifestError) as ctx:
                bb_power_pekka.load_manifest(path)
            self.assertIn('family template not found', str(ctx.exception))


class ShippedPackTests(unittest.TestCase):

    def test_shipped_16_9_pack_loads(self):
        '''Every template named by the shipped manifest must exist next to it.'''
        root = Path(__file__).resolve().parents[1]
        path = root / 'templates' / '16_9' / bb_power_pekka.MANIFEST_FILENAME
        if not path.is_file():
            self.skipTest('no shipped 16:9 defense pack')
        for name in ('battlecopter.png', 'powerpekka.png'):
            self.assertTrue((path.parent / name).is_file(), name)
        manifest = bb_power_pekka.load_manifest(path)
        self.assertTrue(any(spec.air_targeting for spec in manifest.defenses))
        self.assertGreaterEqual(manifest.min_air_defenses, 1)
        xbow = next(spec for spec in manifest.defenses if spec.name == 'X-Bow')
        self.assertTrue(xbow.air_targeting)
        self.assertEqual(xbow.templates, ())
        self.assertEqual(len(xbow.family_templates), 5)
        cannon = next(spec for spec in manifest.defenses if spec.name == 'Cannon')
        giant = next(spec for spec in manifest.defenses if spec.name == 'Giant Cannon')
        guard = next(spec for spec in manifest.defenses if spec.name == 'Guard Post')
        self.assertEqual(cannon.strength, 5.0)
        self.assertEqual(giant.strength, 10.0)
        self.assertEqual(len(guard.templates), 2)


class ScoutTests(unittest.TestCase):

    class FakeVision:

        def __init__(self, hits):
            self.hits = hits
            self.scales = None
            self.family_calls = []

        def find_all_template_centers_scaled(self, _frame, template, *, scales = (), **_kwargs):
            self.scales = tuple(scales)
            return list(self.hits.get(template, ()))

        def find_all_template_centers(self, _frame, template, **_kwargs):
            return list(self.hits.get(template, ()))

        def find_all_template_centers_family(self, _frame, template, *, scales = (),
                                             threshold = None, region = None, **_kwargs):
            self.family_calls.append((template, tuple(scales), threshold, region))
            return list(self.hits.get(template, ()))

    def manifest(self):
        return bb_power_pekka.DefenseManifest(
            path = Path('bb_defenses.json'),
            defenses = (bb_power_pekka.DefenseSpec(
                name = 'Firecracker', templates = ('fc.png',), air_targeting = True,
                range_tiles = 7.0),),
            min_air_defenses = 1)

    def test_multiple_level_templates_merge_into_one_building(self):
        vision = self.FakeVision({'fc.png': [(1000, 500), (1010, 505)]})
        hits = bb_power_pekka.scout_defenses(frame_16_9(), self.manifest(), vision)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].name, 'Firecracker')
        self.assertTrue(hits[0].air_targeting)
        self.assertEqual(vision.scales, bb_power_pekka.SCOUT_SCALES)

    def test_scout_uses_the_zoom_scales(self):
        vision = self.FakeVision({'fc.png': [(1000, 500)]})
        bb_power_pekka.scout_defenses(frame_16_9(), self.manifest(), vision)
        self.assertIn(1.0, vision.scales)
        self.assertIn(0.78, vision.scales)

    def test_family_templates_are_searched_at_family_scales(self):
        manifest = bb_power_pekka.DefenseManifest(
            path = Path('bb_defenses.json'),
            defenses = (bb_power_pekka.DefenseSpec(
                name = 'Firecracker', templates = ('fc.png',), air_targeting = True,
                range_tiles = 7.0, family_templates = ('family_fc_1.png',),
                family_threshold = 0.77),),
            min_air_defenses = 1)
        vision = self.FakeVision({'family_fc_1.png': [(1200, 600)]})
        hits = bb_power_pekka.scout_defenses(frame_16_9(), manifest, vision)
        self.assertEqual(len(hits), 1)
        self.assertEqual(vision.family_calls[0][0], 'family_fc_1.png')
        self.assertEqual(vision.family_calls[0][1], bb_power_pekka.FAMILY_SCALES)
        self.assertEqual(vision.family_calls[0][2], 0.77)

    def test_family_only_defense_scouts_without_in_game_crops(self):
        manifest = bb_power_pekka.DefenseManifest(
            path = Path('bb_defenses.json'),
            defenses = (bb_power_pekka.DefenseSpec(
                name = 'X-Bow', templates = (), air_targeting = True,
                range_tiles = 12.0, family_templates = ('family_xbow_1.png',)),),
            min_air_defenses = 1)
        vision = self.FakeVision({'family_xbow_1.png': [(1200, 600)]})
        hits = bb_power_pekka.scout_defenses(frame_16_9(), manifest, vision)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].name, 'X-Bow')
        self.assertEqual(hits[0].range_tiles, 12.0)

    def test_family_hits_from_two_levels_merge_into_one_building(self):
        manifest = bb_power_pekka.DefenseManifest(
            path = Path('bb_defenses.json'),
            defenses = (bb_power_pekka.DefenseSpec(
                name = 'Firecracker', templates = (), air_targeting = True,
                range_tiles = 7.0, family_templates = ('family_fc_1.png', 'family_fc_2.png')),),
            min_air_defenses = 1)
        vision = self.FakeVision({'family_fc_1.png': [(1200, 600)],
                                  'family_fc_2.png': [(1240, 620)]})
        hits = bb_power_pekka.scout_defenses(frame_16_9(), manifest, vision)
        self.assertEqual(len(hits), 1)

    def test_battlefield_region_stops_above_the_bottom_ui(self):
        frame = frame_16_9()
        hull = plan_hull()
        (_x, y, _w, h) = bb_power_pekka._battlefield_region(frame, hull)
        self.assertGreater(h, 0)
        self.assertLessEqual(y + h, int(0.76 * frame.shape[0]))

    def test_no_visible_air_defense_is_a_gate(self):
        vision = self.FakeVision({})
        with self.assertRaises(bb_power_pekka.ScoutError) as ctx:
            bb_power_pekka.scout_defenses(frame_16_9(), self.manifest(), vision)
        self.assertIn('air-targeting defense', str(ctx.exception))

    def test_min_air_defenses_is_enforced(self):
        vision = self.FakeVision({'fc.png': [(1000, 500)]})
        manifest = bb_power_pekka.DefenseManifest(
            path = Path('bb_defenses.json'),
            defenses = (bb_power_pekka.DefenseSpec(
                name = 'Firecracker', templates = ('fc.png',), air_targeting = True,
                range_tiles = 7.0),),
            min_air_defenses = 2)
        with self.assertRaises(bb_power_pekka.ScoutError):
            bb_power_pekka.scout_defenses(frame_16_9(), manifest, vision)


class PlanTests(unittest.TestCase):

    def plan(self, count = 5, clearance = None):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0)]
        return bb_power_pekka.plan_deployment(
            frame, hull, hits, count, clearance_tiles = clearance)

    def test_copter_targets_the_strongest_perimeter_ground_defense(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0, 5.0),
            bb_power_pekka.DefenseHit('Giant Cannon', 921, 720, False, 9.0, 10.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 3)
        self.assertEqual(plan.copter_target.name, 'Giant Cannon')
        self.assertIsNotNone(plan.copter_point)
        # The Giant Cannon is on the left; the Copter is dropped on that side.
        self.assertGreater(plan.copter_angle_deg, 135.0)
        self.assertLess(plan.copter_angle_deg, 225.0)
        target = (921, 720)
        self.assertLess(
            np.hypot(plan.copter_point[0] - target[0], plan.copter_point[1] - target[1]),
            np.hypot(plan.copter_point[0] - 1638, plan.copter_point[1] - 720))
        self.assertIn('Copter -> Giant Cannon (strength 10.0)', plan.summary())

    def test_pekka_targets_include_perimeter_air_and_ground_defenses(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1638, 720, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 921, 720, False, 8.0),
            bb_power_pekka.DefenseHit('Double Cannon', 1280, 720, False, 7.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 3)
        self.assertEqual([assignment.defense.name for assignment in plan.pekka_assignments],
                         ['Cannon', 'Firecracker'])
        self.assertEqual([assignment.count for assignment in plan.pekka_assignments], [2, 1])
        self.assertNotIn('Double Cannon',
                         [assignment.defense.name for assignment in plan.pekka_assignments])
        self.assertIn('Double Cannon', [hit.name for hit in plan.ground_defenses])
        self.assertIn('2 perimeter target(s): Cannon x2, Firecracker x1', plan.summary())

    def test_no_copter_plan_still_places_the_pekka_group(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 3, copter = False)
        self.assertIsNone(plan.copter_point)
        self.assertIsNone(plan.copter_angle_deg)
        self.assertIsNone(plan.copter_target)
        self.assertEqual(len(plan.pekka_points), 3)
        self.assertEqual(len(plan.pekka_assignments), 2)
        self.assertEqual(sum(assignment.count for assignment in plan.pekka_assignments), 3)

    def test_a_clearance_that_cannot_be_met_refuses_to_deploy(self):
        with self.assertRaises(bb_power_pekka.ScoutError) as ctx:
            self.plan(clearance = 99.0)
        self.assertIn('Copter spot', str(ctx.exception))

    def test_more_pekkas_than_targets_get_distinct_drop_points(self):
        frame = frame_16_9()
        hull = plan_hull()
        # The Firecracker is a middle defense, so the Cannon is the only Pekka target.
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 720, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 6)
        self.assertEqual(len(plan.pekka_assignments), 1)
        self.assertEqual(plan.pekka_assignments[0].count, 6)
        self.assertEqual(len(plan.pekka_points), 6)
        self.assertEqual(len(set(plan.pekka_points)), 6)
        self.assertEqual(len(set(plan.pekka_assignments[0].points)), 6)

    def test_pekka_drop_points_keep_five_tiles_apart(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 10, copter = False)
        self.assertEqual(len(plan.pekka_points), 10)
        self.assertGreaterEqual(
            bb_edge.min_separation_tiles(plan.pekka_points, frame.shape[1]), 5.0)

    def test_a_crowded_floor_steps_the_gap_down_but_never_shares_a_point(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 14, copter = False)
        self.assertEqual(len(set(plan.pekka_points)), 14)
        self.assertGreaterEqual(
            bb_edge.min_separation_tiles(plan.pekka_points, frame.shape[1]), 1.0)

    def test_more_targets_than_pekkas_takes_the_targets_closest_to_the_border(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1638, 720, False, 8.0),
            bb_power_pekka.DefenseHit('Double Cannon', 1500, 720, False, 7.0),
            bb_power_pekka.DefenseHit('Multi Mortar', 1450, 720, False, 11.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 1)
        self.assertEqual(len(plan.pekka_assignments), 1)
        self.assertEqual(plan.pekka_assignments[0].defense.name, 'Cannon')
        self.assertEqual(plan.pekka_assignments[0].defense.x, 1638)

    def test_no_perimeter_ground_defense_refuses_to_plan(self):
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 1280, 720, False, 8.0)]
        with self.assertRaises(bb_power_pekka.ScoutError) as ctx:
            bb_power_pekka.plan_deployment(frame, hull, hits, 3)
        self.assertIn('around the base perimeter', str(ctx.exception))

    def test_a_ground_hit_outside_the_border_is_not_a_target(self):
        # A stray match on terrain outside the no-deploy line must not become a Pekka
        # target; with no valid ground target the plan stays closed.
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 1280, 400, True, 7.0),
            bb_power_pekka.DefenseHit('Cannon', 300, 300, False, 8.0)]
        with self.assertRaises(bb_power_pekka.ScoutError) as ctx:
            bb_power_pekka.plan_deployment(frame, hull, hits, 3)
        self.assertIn('around the base perimeter', str(ctx.exception))

    def test_a_compact_base_uses_its_own_outer_ring_as_the_perimeter(self):
        # Live 21:39 stage 2: the arena was much wider than the base, so every defense sat
        # more than 5 tiles from the red border and the plan refused, leaving 6 Pekkas on
        # the bar.  The base's outer shell is the perimeter in that case; the inner Tesla
        # is a middle defense and must stay out.
        frame = frame_16_9()
        hull = plan_hull(2.0)
        hits = [
            bb_power_pekka.DefenseHit('Archer Tower', 1180, 620, True, 10.0),
            bb_power_pekka.DefenseHit('Cannon', 1380, 620, False, 8.0, 5.0),
            bb_power_pekka.DefenseHit('Archer Tower', 1380, 820, True, 10.0),
            bb_power_pekka.DefenseHit('Cannon', 1180, 820, False, 8.0, 5.0),
            bb_power_pekka.DefenseHit('Hidden Tesla', 1280, 720, True, 7.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 4)
        self.assertEqual(len(plan.pekka_assignments), 4)
        self.assertNotIn('Hidden Tesla',
                         [assignment.defense.name for assignment in plan.pekka_assignments])
        self.assertEqual(plan.copter_target.name, 'Cannon')
        self.assertEqual(len(plan.pekka_points), 4)
        self.assertEqual(len(set(plan.pekka_points)), 4)

    def test_a_compact_base_with_too_few_defenses_still_fails_closed(self):
        frame = frame_16_9()
        hull = plan_hull(2.0)
        hits = [
            bb_power_pekka.DefenseHit('Archer Tower', 1250, 700, True, 10.0),
            bb_power_pekka.DefenseHit('Cannon', 1310, 740, False, 8.0)]
        with self.assertRaises(bb_power_pekka.ScoutError) as ctx:
            bb_power_pekka.plan_deployment(frame, hull, hits, 4)
        self.assertIn('around the base perimeter', str(ctx.exception))

    def test_copter_target_beats_air_defense_clearance(self):
        # The strongest ground target is on top; the Copter must go there even though the
        # left and right sides are farther from the air defenses.
        frame = frame_16_9()
        hull = plan_hull()
        hits = [
            bb_power_pekka.DefenseHit('Firecracker', 921, 720, True, 7.0),
            bb_power_pekka.DefenseHit('Roaster', 1638, 720, True, 7.0),
            bb_power_pekka.DefenseHit('Giant Cannon', 1280, 500, False, 9.0, 10.0)]
        plan = bb_power_pekka.plan_deployment(frame, hull, hits, 3)
        self.assertEqual(plan.copter_target.name, 'Giant Cannon')
        self.assertGreater(plan.copter_angle_deg, 225.0)
        self.assertLess(plan.copter_angle_deg, 315.0)
        target = (1280, 500)
        self.assertLess(
            np.hypot(plan.copter_point[0] - target[0], plan.copter_point[1] - target[1]),
            np.hypot(plan.copter_point[0] - 921, plan.copter_point[1] - 720))

    def test_no_air_targeting_hit_refuses_to_plan(self):
        frame = frame_16_9()
        hull = plan_hull()
        with self.assertRaises(bb_power_pekka.ScoutError):
            bb_power_pekka.plan_deployment(frame, hull, [], 3)

    def test_no_pekka_card_refuses_to_plan(self):
        frame = frame_16_9()
        hull = plan_hull()
        with self.assertRaises(bb_power_pekka.ScoutError):
            bb_power_pekka.plan_deployment(frame, hull, [], 0)


class ReadyCardTests(unittest.TestCase):
    '''A deployable card keeps its saturated header; a spent or dead card's header greys.
    The art is dark in both states, so the header is the only reliable state signal.'''

    @staticmethod
    def frame(live_slots, size = (2560, 1440)):
        from app.core.bot import _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y
        (w, h) = size
        frame = np.zeros((h, w, 3), dtype = np.uint8)
        half = max(6, int(w * 0.0156))
        (y0, y1) = (int(0.862 * h), int(0.892 * h))
        (px0, px1) = _BB_CARD_PORTRAIT_DX
        (py0, py1) = _BB_CARD_PORTRAIT_Y
        for i in range(11):
            x = int((0.1732 + i * 0.0659) * w)
            colour = (200, 60, 200) if i in live_slots else (90, 90, 90)  # BGR purple / grey
            frame[y0:y1, max(0, x - half):min(w, x + half)] = colour
            # The portrait background stays bright while the troop is on the bar and dims
            # once it is deployed.  Both live and spent headers are painted above, so this
            # is the only state signal a retry can trust.
            portrait = (200, 120, 60) if i in live_slots else (90, 90, 90)  # BGR blue / grey
            frame[int(py0 * h):int(py1 * h),
                  max(0, int(x + px0 * w)):min(w, int(x + px1 * w))] = portrait
        return frame

    @staticmethod
    def tap_point(slot, size = (2560, 1440)):
        from app.core.bot import _BB_CARD_TAP_DX, _BB_CARD_TAP_Y
        (w, h) = size
        x = int((0.1732 + slot * 0.0659) * w)  # snapped slot centre, as the bot uses it
        return (int(x + _BB_CARD_TAP_DX * w), int(_BB_CARD_TAP_Y * h))

    def test_dead_and_empty_slots_are_skipped(self):
        from app.core.bot import Bot
        frame = self.frame({0, 2, 3, 5, 7})
        xs = [x for (x, _y) in Bot._bb_ready_card_slots(frame)]
        self.assertEqual(xs, [int((0.1732 + i * 0.0659) * 2560) for i in (0, 2, 3, 5, 7)])

    def test_header_test_scales_with_the_frame(self):
        from app.core.bot import Bot
        for (w, h) in ((1920, 1080), (1280, 720)):
            xs = [x for (x, _y) in Bot._bb_ready_card_slots(self.frame({1, 4}, (w, h)))]
            self.assertEqual(len(xs), 2, (w, h))

    def test_a_template_hit_on_a_dead_slot_is_skipped(self):
        from app.core.bot import Bot
        from app.services.vision import VisionService
        frame = self.frame({2})
        Config().set_target_size_from_frame(frame)  # 16:9 pack, independent of the desktop
        bot = Bot.__new__(Bot)
        x1 = int((0.1732 + 1 * 0.0659) * 2560)
        x2 = int((0.1732 + 2 * 0.0659) * 2560)
        with patch.object(VisionService, 'find_all_template_centers',
                          return_value = [(x1, 1339), (x2, 1339)]):
            cards = bot._bb_find_troop_cards(frame, 'powerpekka.png')
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0], self.tap_point(2))

    def test_a_deployed_card_keeps_its_header_but_dims_its_portrait(self):
        from app.core.bot import (Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y)
        frame = self.frame({1})
        (h, w) = frame.shape[:2]
        x = int((0.1732 + 1 * 0.0659) * w)
        # Header still purple, exactly like a live card; the portrait is what dims.
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x + _BB_CARD_PORTRAIT_DX[0] * w):int(x + _BB_CARD_PORTRAIT_DX[1] * w)] = (90, 90, 90)
        bot = Bot.__new__(Bot)
        self.assertFalse(Bot._bb_card_undeployed(frame, x))
        self.assertEqual(bot._bb_missed_card_points(frame, [self.tap_point(1)]), [])

    def test_the_live_deployed_card_colour_is_not_mistaken_for_undeployed(self):
        from app.core.bot import (Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y)
        frame = self.frame({1})
        (h, w) = frame.shape[:2]
        x = int((0.1732 + 1 * 0.0659) * w)
        # Live 21:08: just-dropped cards keep sat ~163 but their value falls to ~138.  A
        # saturation-only check called these undeployed and re-tapped them (ability fired).
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x + _BB_CARD_PORTRAIT_DX[0] * w):int(x + _BB_CARD_PORTRAIT_DX[1] * w)] = (138, 50, 50)
        self.assertFalse(Bot._bb_card_undeployed(frame, x))

    def test_a_bright_top_left_portrait_is_not_hidden_by_a_dark_lower_strip(self):
        from app.core.bot import Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y
        frame = np.zeros((1440, 2560, 3), dtype = np.uint8)
        (h, w) = frame.shape[:2]
        x = int((0.1732 + 1 * 0.0659) * w)
        # Live 21:59 stage 2: this card was ready, but the old lower-strip sample read
        # val ~146 (below its 147 threshold) and the bot skipped it while still counting
        # it as placed.  The top-left background is the reliable sample.
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x + _BB_CARD_PORTRAIT_DX[0] * w):int(x + _BB_CARD_PORTRAIT_DX[1] * w)] = (200, 120, 60)
        self.assertTrue(Bot._bb_card_undeployed(frame, x))

    def test_the_live_night_map_deployed_colour_is_dim(self):
        from app.core.bot import Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y
        frame = np.zeros((1440, 2560, 3), dtype = np.uint8)
        (h, w) = frame.shape[:2]
        x = int((0.1732 + 1 * 0.0659) * w)
        # Live 30 Nov 01:21: a dimmed night-map portrait keeps sat ~158-162 but its value
        # falls to ~164-172.  The old sat>=158 test called it undeployed and the retry
        # tapped a deployed Power P.E.K.K.A. (ability fired).  Live 01:24/01:30 stage 2:
        # sat ~159 / val ~161 did the same on the last card.  Brightness separates them.
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x + _BB_CARD_PORTRAIT_DX[0] * w):int(x + _BB_CARD_PORTRAIT_DX[1] * w)] = (161, 65, 60)
        self.assertFalse(Bot._bb_card_undeployed(frame, x))

    def test_a_mid_fade_card_is_dim(self):
        from app.core.bot import Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y
        frame = np.zeros((1440, 2560, 3), dtype = np.uint8)
        (h, w) = frame.shape[:2]
        x = int((0.1732 + 1 * 0.0659) * w)
        # Mid-fade: sat ~150 / val ~177 (live 23:38) — still fading, never tap it.
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x + _BB_CARD_PORTRAIT_DX[0] * w):int(x + _BB_CARD_PORTRAIT_DX[1] * w)] = (150, 50, 40)
        self.assertFalse(Bot._bb_card_undeployed(frame, x))

    def test_a_bright_portrait_marks_a_card_still_on_the_bar(self):
        from app.core.bot import Bot
        frame = self.frame({1})
        bot = Bot.__new__(Bot)
        self.assertTrue(Bot._bb_card_undeployed(frame, int((0.1732 + 1 * 0.0659) * 2560)))
        self.assertEqual(bot._bb_missed_card_points(frame, [self.tap_point(1)]),
                         [self.tap_point(1)])

    def test_the_portrait_slot_snaps_to_the_scan_grid(self):
        from app.core.bot import Bot
        for slot in (1, 3, 7):
            card = self.tap_point(slot)
            self.assertEqual(Bot._bb_card_slot_x(card[0], 2560),
                             int((0.1732 + slot * 0.0659) * 2560))

    def test_undeployed_only_skips_a_dimmed_portrait(self):
        from app.core.bot import Bot, _BB_CARD_PORTRAIT_DX, _BB_CARD_PORTRAIT_Y
        from app.services.vision import VisionService
        frame = self.frame({2})
        (h, w) = frame.shape[:2]
        x2 = int((0.1732 + 2 * 0.0659) * w)
        frame[int(_BB_CARD_PORTRAIT_Y[0] * h):int(_BB_CARD_PORTRAIT_Y[1] * h),
              int(x2 + _BB_CARD_PORTRAIT_DX[0] * w):int(x2 + _BB_CARD_PORTRAIT_DX[1] * w)] = (90, 90, 90)
        bot = Bot.__new__(Bot)
        with patch.object(VisionService, 'find_all_template_centers',
                          return_value = [(x2, 1339)]):
            cards = bot._bb_find_troop_cards(frame, 'powerpekka.png', undeployed_only = True)
        self.assertEqual(cards, [])


class AllForcesDeployedTests(unittest.TestCase):
    '''The game's red "All forces deployed" banner is the only confirmation that every
    troop is on the field; a live card header does not mean the troop is still on the bar.'''

    @staticmethod
    def frame():
        frame = np.zeros((1440, 2560, 3), dtype = np.uint8)
        frame[360:470, 900:1650] = (0, 0, 220)  # BGR red banner area
        return frame

    def test_banner_confirms_every_drop(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        with patch('pytesseract.image_to_string', return_value = 'All forces deployed'):
            self.assertTrue(bot._bb_all_forces_deployed(self.frame()))

    def test_tesseracts_deplored_typo_still_confirms(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        with patch('pytesseract.image_to_string', return_value = 'All forces deplored'):
            self.assertTrue(bot._bb_all_forces_deployed(self.frame()))

    def test_battle_timer_is_not_the_banner(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        with patch('pytesseract.image_to_string', return_value = 'Battle ends in: 1M 47s'):
            self.assertFalse(bot._bb_all_forces_deployed(self.frame()))

    def test_ocr_failure_is_not_confirmation(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        with patch('pytesseract.image_to_string', side_effect = RuntimeError('tesseract missing')):
            self.assertFalse(bot._bb_all_forces_deployed(self.frame()))


class ImmediateDeployTests(unittest.TestCase):
    '''Both villages show their cards while the "Battle starts in" countdown is running;
    a drop starts the battle at once, so the deploy must not wait for the countdown.'''

    @staticmethod
    def frame(value = 0):
        return np.full((1440, 2560, 3), value, dtype = np.uint8)

    def bot(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.stop_event = Mock()
        bot.stop_event.wait.return_value = False
        bot.window = Mock()
        bot.window.screenshot.return_value = self.frame(0)
        bot._update_config_size = Mock()
        bot._handle_connection_error = Mock(return_value = False)
        return bot

    def test_stage1_scans_and_deploys_without_a_countdown_wait(self):
        from app.core.bot import _BB_DEPLOY_NO_CARDS
        bot = self.bot()
        bot.input = Mock()
        bot._bb_zoom_out = Mock()
        frame = self.frame(0)
        bot._bb_read_border = Mock(return_value = (frame, None))
        bot._bb_power_pekka_cards = Mock(return_value = (None, []))
        self.assertEqual(bot._deploy_bb_power_pekka(frame), _BB_DEPLOY_NO_CARDS)
        bot._bb_zoom_out.assert_called_once_with(frame)
        self.assertFalse(hasattr(bot, '_bb_wait_battle_start'))

    def test_stage1_uses_the_frame_it_was_given(self):
        from app.core.bot import _BB_DEPLOY_NO_CARDS
        bot = self.bot()
        bot.input = Mock()
        bot._bb_zoom_out = Mock()
        frame = self.frame(50)
        bot._bb_read_border = Mock(return_value = (frame, None))
        bot._bb_power_pekka_cards = Mock(return_value = (None, []))
        self.assertEqual(bot._deploy_bb_power_pekka(frame), _BB_DEPLOY_NO_CARDS)
        self.assertIs(bot._bb_zoom_out.call_args.args[0], frame)


class DropPointTests(unittest.TestCase):
    '''A crowded floor must not make the retry tap the same point for every card.'''

    def frame(self):
        return np.zeros((1440, 2560, 3), dtype = np.uint8)

    def hull(self):
        return np.array([[[800, 400]], [[1800, 400]], [[1800, 1000]], [[800, 1000]]],
                        dtype = np.int32)

    def test_crowded_floor_returns_unique_points_not_repeats(self):
        from app.core import bb_edge
        rays = [(0, [(4.0, (100, 100)), (4.5, (110, 100))])]
        with patch.object(bb_edge, 'free_spots', return_value = rays):
            points = bb_edge.drop_points(self.frame(), self.hull(), 4)
        self.assertEqual(len(points), 2)
        self.assertEqual(len(set(points)), 2)

    def test_avoid_points_are_never_reused(self):
        from app.core import bb_edge
        rays = [(0, [(4.0, (100, 100)), (4.5, (110, 100))])]
        with patch.object(bb_edge, 'free_spots', return_value = rays):
            points = bb_edge.drop_points(self.frame(), self.hull(), 2, avoid = [(100, 100)])
        self.assertNotIn((100, 100), points)
        self.assertEqual(len(set(points)), len(points))


class DeployTests(unittest.TestCase):

    def bot(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.stop_event = Mock()
        bot.stop_event.wait.return_value = False
        bot.stop_event.is_set.return_value = False
        bot.input = Mock()
        bot.window = Mock()
        bot.window.screenshot.return_value = frame_16_9()
        bot.vision = Mock()
        bot.vision.find_template.return_value = (None, None)
        bot._update_config_size = Mock()
        bot._handle_connection_error = Mock(return_value = False)
        bot._loot_prioritise = 'both'
        bot._bb_zoom_out = Mock()
        bot._bb_read_border = Mock(return_value = (frame_16_9(), plan_hull()))
        bot._bb_redeploy_missed_cards = Mock(return_value = [])
        bot._bb_all_forces_deployed = Mock(return_value = False)
        bot._bb_card_undeployed = Mock(return_value = True)
        bot._bb_surrender_and_return_home = Mock()
        return bot

    def plan(self):
        defense = bb_power_pekka.DefenseHit('Cannon', 500, 500, False, 8.0)
        assignment = bb_power_pekka.PekkaAssignment(
            defense = defense,
            points = ((400, 400), (450, 420)), angle_deg = 10.0)
        return bb_power_pekka.DeployPlan(
            pekka_points = ((400, 400), (450, 420)),
            pekka_assignments = (assignment,),
            copter_point = (300, 300),
            copter_angle_deg = 180.0,
            copter_clearance_tiles = 5.0,
            air_defenses = (),
            copter_target = defense)

    def test_copter_is_clicked_first_then_each_pekka_point(self):
        from app.core.bot import _BB_DEPLOY_OK
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900), (300, 900)]))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan())
        result = bot._deploy_bb_power_pekka(frame_16_9())
        self.assertEqual(result, _BB_DEPLOY_OK)
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        self.assertEqual(points, [
            (100, 900), (300, 300),
            (200, 900), (400, 400),
            (300, 900), (450, 420)])
        bot._bb_redeploy_missed_cards.assert_called_once()

    def test_a_deployed_card_is_never_tapped_again(self):
        bot = self.bot()
        # First Pekka is already on the field: its portrait dimmed, so the guard must skip
        # the tap instead of firing the troop's ability.
        bot._bb_card_undeployed = Mock(side_effect = [False, True])
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900), (300, 900)]))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan())
        bot._deploy_bb_power_pekka(frame_16_9())
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # Only the card whose portrait dimmed is skipped; the next card is still deployed.
        self.assertEqual(points, [(100, 900), (300, 300), (300, 900), (450, 420)])

    def test_a_preselected_card_is_dropped_without_tapping_it_again(self):
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        plan = self.plan()
        pekkas_only = bb_power_pekka.DeployPlan(
            pekka_points = plan.pekka_points, pekka_assignments = plan.pekka_assignments,
            copter_point = None, copter_angle_deg = None,
            copter_clearance_tiles = 0.0, air_defenses = (), copter_target = None)
        bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), None, cards, pekkas_only,
                                       'stage 2', preselected = cards[0])
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # No second tap on the selected card (that would deselect it): straight to its point.
        self.assertEqual(points, [(400, 400), (300, 900), (450, 420)])

    def test_a_rejected_drop_is_not_counted_as_placed(self):
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        bot._bb_redeploy_missed_cards = Mock(return_value = [cards[1]])
        placed = bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), None, cards,
                                                self.plan(), 'stage 2')
        self.assertEqual(placed, 1)

    def test_retry_uses_the_bright_portrait_not_the_header(self):
        bot = self.bot()
        del bot._bb_redeploy_missed_cards  # use the real portrait check
        del bot._bb_card_undeployed
        live = ReadyCardTests.frame({1})
        spent = ReadyCardTests.frame(set())
        # The settle poll sees the bright card, then the dimmed one after the retry.
        bot._bb_settle_card_states = Mock(side_effect = [live, spent])
        bot.window.screenshot.side_effect = [live, spent]
        bot._handle_connection_error = Mock(return_value = False)
        cards = [ReadyCardTests.tap_point(1)]
        left = bot._bb_redeploy_missed_cards(frame_16_9(), plan_hull(), cards, 'stage 2', [(400, 400)],
                                             guard_undeployed = True)
        self.assertEqual(left, [])
        # One retry round: the bright card is tapped and dropped once more.  The header
        # stays purple in both frames; only the portrait tells the states apart.
        self.assertEqual(bot.input.click.call_count, 2)

    def test_a_dimming_card_is_not_tapped_again(self):
        bot = self.bot()
        del bot._bb_redeploy_missed_cards  # use the real retry loop
        del bot._bb_card_undeployed
        live = ReadyCardTests.frame({1})
        spent = ReadyCardTests.frame(set())
        calls = {'n': 0}

        def shot():
            calls['n'] += 1
            # The drop dims the portrait while the retry is polling: the card is deployed,
            # so it must never be tapped (a tap would fire its ability).
            return live if calls['n'] <= 2 else spent

        bot.window.screenshot.side_effect = shot
        bot._handle_connection_error = Mock(return_value = False)
        left = bot._bb_redeploy_missed_cards(frame_16_9(), plan_hull(),
                                             [ReadyCardTests.tap_point(1)], 'stage 2', [(400, 400)],
                                             guard_undeployed = True)
        self.assertEqual(left, [])
        bot.input.click.assert_not_called()

    def test_the_settle_grace_waits_out_the_initial_bright_bar(self):
        bot = self.bot()
        del bot._bb_card_undeployed
        live = ReadyCardTests.frame({1})
        spent = ReadyCardTests.frame(set())
        calls = {'n': 0}

        def shot():
            calls['n'] += 1
            # The bar is still fully bright for a moment after the drop (the fade starts
            # later).  A settle that returns during that window would re-tap deployed cards.
            return live if calls['n'] <= 5 else spent

        bot.window.screenshot.side_effect = shot
        started = time.time()
        settled = bot._bb_settle_card_states([ReadyCardTests.tap_point(1)],
                                             timeout = 1.0, min_wait = 0.25)
        self.assertIs(settled, spent)
        self.assertGreaterEqual(time.time() - started, 0.25)

    def test_a_dropped_battle_is_not_counted_as_deployed(self):
        bot = self.bot()
        bot._bb_card_undeployed = Mock(return_value = False)
        bot.vision.find_template.return_value = (True, (100, 1300))  # attack.png: home screen
        self.assertFalse(bot._bb_click_card_and_drop((200, 900), (400, 400),
                                                     guard_undeployed = True))
        bot.input.click.assert_not_called()

    def test_the_all_forces_banner_stops_a_retry(self):
        bot = self.bot()
        del bot._bb_redeploy_missed_cards  # use the real retry loop
        bot._bb_settle_card_states = Mock(return_value = ReadyCardTests.frame({1}))
        bot._bb_all_forces_deployed = Mock(return_value = True)
        left = bot._bb_redeploy_missed_cards(frame_16_9(), plan_hull(),
                                             [ReadyCardTests.tap_point(1)], 'stage 1')
        self.assertEqual(left, [])
        bot.input.click.assert_not_called()

    def test_a_connection_dialog_between_card_and_drop_is_retried(self):
        bot = self.bot()
        bot._handle_connection_error = Mock(side_effect = [False, True, False, False])
        card = (200, 900)
        point = (400, 400)
        self.assertTrue(bot._bb_click_card_and_drop(card, point, guard_undeployed = True))
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # The first card tap was swallowed by the modal: TRY AGAIN, select the card again,
        # then drop it.  No click lands on the dialog's drop point.
        self.assertEqual(points, [(200, 900), (200, 900), (400, 400)])
        self.assertEqual(bot.window.screenshot.call_count, 4)

    def test_a_dropped_battle_during_retry_is_propagated(self):
        from app.core.bot import _BB_DEPLOY_BATTLE_OVER
        bot = self.bot()
        del bot._bb_redeploy_missed_cards  # use the real retry loop
        live = ReadyCardTests.frame({1})
        bot._bb_settle_card_states = Mock(return_value = live)
        bot._bb_battle_over_now = Mock(side_effect = [False, True])  # settle, then aborted tap
        bot._bb_tap_cards_onto = Mock(return_value = False)
        bot.window.screenshot.return_value = live
        left = bot._bb_redeploy_missed_cards(frame_16_9(), plan_hull(),
                                             [ReadyCardTests.tap_point(1)], 'stage 2')
        self.assertEqual(left, _BB_DEPLOY_BATTLE_OVER)
        bot._bb_tap_cards_onto.assert_called_once()

    def test_a_battle_over_result_is_not_counted_as_a_drop(self):
        from app.core.bot import _BB_DEPLOY_BATTLE_OVER
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        bot._bb_redeploy_missed_cards = Mock(return_value = _BB_DEPLOY_BATTLE_OVER)
        placed = bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), None, cards,
                                                self.plan(), 'stage 2')
        self.assertEqual(placed, _BB_DEPLOY_BATTLE_OVER)

    def test_an_interrupted_retry_is_not_counted_as_placed(self):
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        bot._bb_redeploy_missed_cards = Mock(return_value = None)
        placed = bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), None, cards,
                                                self.plan(), 'stage 2')
        self.assertIsNone(placed)

    def test_a_dropped_copter_is_flagged_even_when_the_retry_is_interrupted(self):
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        bot._bb_click_card_and_drop = Mock(return_value = True)
        bot._bb_redeploy_missed_cards = Mock(return_value = None)
        placed = bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), (100, 900),
                                                cards, self.plan(), 'stage 2')
        self.assertIsNone(placed)
        # The hero card stays coloured while it is alive, so its drop cannot be confirmed
        # from the portrait; the successful click is the only evidence that it went down.
        self.assertTrue(bot._bb_plan_copter_dropped)

    def test_an_unverified_deployment_is_not_reported_as_success(self):
        from app.core.bot import _BB_DEPLOY_NO_CARDS
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900)]))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan())
        bot._bb_deploy_power_pekka_plan = Mock(return_value = None)
        self.assertEqual(bot._deploy_bb_power_pekka(frame_16_9()), _BB_DEPLOY_NO_CARDS)

    def test_stage_one_maps_a_battle_over_result(self):
        from app.core.bot import _BB_DEPLOY_BATTLE_OVER
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900)]))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan())
        bot._bb_deploy_power_pekka_plan = Mock(return_value = _BB_DEPLOY_BATTLE_OVER)
        self.assertEqual(bot._deploy_bb_power_pekka(frame_16_9()), _BB_DEPLOY_BATTLE_OVER)

    def test_a_dropped_battle_is_not_clicked_on_the_home_screen(self):
        bot = self.bot()
        bot.vision.find_template.return_value = (80, 1300)  # the Battle button = home
        self.assertFalse(bot._bb_click_card_and_drop((200, 900), (400, 400)))
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # Only the card tap; no field tap lands on the village/home UI.
        self.assertEqual(points, [(200, 900)])

    def test_a_missing_guard_frame_is_waited_out_before_the_card_tap(self):
        bot = self.bot()
        frame = frame_16_9()
        bot.window.screenshot.side_effect = [None, frame, frame]
        self.assertTrue(bot._bb_click_card_and_drop((200, 900), (400, 400),
                                                    guard_undeployed = True))
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # Nothing is clicked until a frame confirms the portrait is still bright.
        self.assertEqual(points, [(200, 900), (400, 400)])
        bot.stop_event.wait.assert_any_call(0.3)

    def test_a_connection_blip_does_not_burn_a_retry_round(self):
        bot = self.bot()
        del bot._bb_redeploy_missed_cards  # use the real retry loop
        del bot._bb_card_undeployed
        live = ReadyCardTests.frame({1})
        spent = ReadyCardTests.frame(set())
        bot._bb_settle_card_states = Mock(side_effect = [live, spent])
        bot.window.screenshot.side_effect = [live, live, live]
        bot._handle_connection_error = Mock(side_effect = [True, False, False])
        cards = [ReadyCardTests.tap_point(1)]
        left = bot._bb_redeploy_missed_cards(frame_16_9(), plan_hull(), cards, 'stage 2', [(400, 400)],
                                             guard_undeployed = True)
        self.assertEqual(left, [])
        # The blip is retried without using a retry round; the card is still placed once.
        self.assertEqual(bot.input.click.call_count, 2)

    def test_a_copter_drop_clears_the_preselection(self):
        bot = self.bot()
        cards = [(200, 900), (300, 900)]
        bot._bb_deploy_power_pekka_plan(frame_16_9(), plan_hull(), (100, 900), cards,
                                       self.plan(), 'stage 2', preselected = cards[0])
        points = [(call.args[0], call.args[1]) for call in bot.input.click.call_args_list]
        # The Copter card tap moved the selection, so the first Pekka is tapped normally.
        self.assertEqual(points, [(100, 900), (300, 300), (200, 900), (400, 400),
                                  (300, 900), (450, 420)])

    def test_missing_cards_leave_the_battle_for_the_loop_to_recover(self):
        from app.core.bot import _BB_DEPLOY_NO_CARDS
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = (None, []))
        result = bot._deploy_bb_power_pekka(frame_16_9())
        self.assertEqual(result, _BB_DEPLOY_NO_CARDS)
        bot.input.click.assert_not_called()
        bot._bb_surrender_and_return_home.assert_not_called()

    def test_scout_failure_leaves_without_dropping_a_troop(self):
        from app.core.bot import _BB_DEPLOY_SCOUT_FAILED
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900)]))
        bot._bb_scout_power_pekka = Mock(side_effect = bb_power_pekka.ScoutError('no visible air defense'))
        result = bot._deploy_bb_power_pekka(frame_16_9())
        self.assertEqual(result, _BB_DEPLOY_SCOUT_FAILED)
        bot.input.click.assert_not_called()
        bot._bb_surrender_and_return_home.assert_called_once_with('endbattle.png')
        self.assertIn('no visible air defense', bot._bb_last_failure_reason)

    def test_unreadable_border_aborts_before_scouting(self):
        from app.core.bot import _BB_DEPLOY_SCOUT_FAILED
        bot = self.bot()
        bot._bb_read_border = Mock(return_value = (frame_16_9(), None))
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), [(200, 900)]))
        bot._bb_scout_power_pekka = Mock()
        result = bot._deploy_bb_power_pekka(frame_16_9())
        self.assertEqual(result, _BB_DEPLOY_SCOUT_FAILED)
        bot._bb_scout_power_pekka.assert_not_called()
        bot.input.click.assert_not_called()


class SurvivorCardTests(unittest.TestCase):
    '''Stage 2 shows survivors with darkened card art; the fresh crop only sees the one new
    card.  Both templates are matched and merged by slot so every survivor is deployed.'''

    def bot(self, by_template):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot._bb_find_troop_cards = Mock(
            side_effect = lambda frame, template, **kw: list(by_template.get(template, [])))
        return bot

    def test_survivor_and_fresh_hits_merge_into_one_card_per_slot(self):
        from app.core.bot import (_BB_POWER_PEKKA_COPTER_TEMPLATE,
                                  _BB_POWER_PEKKA_SURVIVOR_TEMPLATE,
                                  _BB_POWER_PEKKA_TEMPLATE)
        cards = [(443, 1339), (612, 1339), (781, 1339), (950, 1339),
                 (1119, 1339), (1288, 1339), (1457, 1339)]
        bot = self.bot({
            _BB_POWER_PEKKA_TEMPLATE: [cards[-1]],
            _BB_POWER_PEKKA_SURVIVOR_TEMPLATE: cards,
            _BB_POWER_PEKKA_COPTER_TEMPLATE: [],
        })
        (copter, pekkas) = bot._bb_power_pekka_cards(frame_16_9())
        self.assertIsNone(copter)
        self.assertEqual(pekkas, cards)

    def test_a_few_pixels_between_the_two_templates_still_merge(self):
        from app.core.bot import (_BB_POWER_PEKKA_COPTER_TEMPLATE,
                                  _BB_POWER_PEKKA_SURVIVOR_TEMPLATE,
                                  _BB_POWER_PEKKA_TEMPLATE)
        bot = self.bot({
            _BB_POWER_PEKKA_TEMPLATE: [(1635, 1312)],
            _BB_POWER_PEKKA_SURVIVOR_TEMPLATE: [(1634, 1326)],
            _BB_POWER_PEKKA_COPTER_TEMPLATE: [],
        })
        (_copter, pekkas) = bot._bb_power_pekka_cards(frame_16_9())
        self.assertEqual(pekkas, [(1635, 1312)])

    def test_the_copter_card_is_not_counted_as_a_pekka(self):
        from app.core.bot import (_BB_POWER_PEKKA_COPTER_TEMPLATE,
                                  _BB_POWER_PEKKA_SURVIVOR_TEMPLATE,
                                  _BB_POWER_PEKKA_TEMPLATE)
        bot = self.bot({
            _BB_POWER_PEKKA_TEMPLATE: [],
            _BB_POWER_PEKKA_SURVIVOR_TEMPLATE: [(500, 1339), (700, 1339)],
            _BB_POWER_PEKKA_COPTER_TEMPLATE: [(500, 1339)],
        })
        (copter, pekkas) = bot._bb_power_pekka_cards(frame_16_9())
        self.assertEqual(copter, (500, 1339))
        self.assertEqual(pekkas, [(700, 1339)])


SCREENS = Path(__file__).resolve().parent / 'screens'
STAGE2_CARDS = SCREENS / 'bb_power_pekka_stage2_cards.png'


@unittest.skipUnless(STAGE2_CARDS.exists(),
                     'screens/ with the stage-2 card bar not available')
class Stage2CaptureTests(unittest.TestCase):
    '''Real stage-2 card bar (six darkened survivors + one fresh card) from a live battle.'''

    def test_live_card_bar_yields_all_seven_pekkas(self):
        import cv2
        from app.core.bot import Bot
        crop = cv2.imread(str(STAGE2_CARDS))
        frame = np.zeros((1440, 2560, 3), dtype = np.uint8)
        frame[1245:1245 + crop.shape[0], 300:300 + crop.shape[1]] = crop
        Config().set_target_size_from_frame(frame)  # 16:9 pack, independent of the desktop
        bot = Bot.__new__(Bot)
        (copter, pekkas) = bot._bb_power_pekka_cards(frame)
        self.assertIsNotNone(copter)
        self.assertEqual(len(pekkas), 7)
        self.assertEqual(len({card[0] for card in pekkas}), 7)


class Stage2Tests(unittest.TestCase):
    '''The second village must deploy every Pekka card the bar offers, not just the fresh
    one, and must not redeploy a card that is already on the field.'''

    def bot(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.stop_event = Mock()
        bot.stop_event.wait.return_value = False
        bot.stop_event.is_set.return_value = False
        bot.input = Mock()
        bot.window = Mock()
        bot.window.screenshot.return_value = frame_16_9()
        bot._update_config_size = Mock()
        bot._bb_zoom_out = Mock()
        bot._bb_read_border = Mock(return_value = (frame_16_9(), plan_hull()))
        bot._bb_redeploy_missed_cards = Mock()
        bot._bb_deploy_power_pekka_plan = Mock(side_effect = lambda shot, hull, copter, cards, plan, label, preselected = None: len(cards))
        return bot

    @staticmethod
    def cards(count = 7):
        # One full card slot apart, like the real troop bar (~169 px at 2560).
        return [(200 + index * 170, 900) for index in range(count)]

    @staticmethod
    def plan(count):
        points = tuple((300 + index * 40, 700) for index in range(count))
        return bb_power_pekka.DeployPlan(
            pekka_points = points, pekka_assignments = (),
            copter_point = None, copter_angle_deg = None,
            copter_clearance_tiles = 0.0, air_defenses = (), copter_target = None)

    def test_every_detected_card_is_deployed_and_reported(self):
        bot = self.bot()
        cards = self.cards(7)
        bot._bb_power_pekka_cards = Mock(return_value = (None, cards))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(7))
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (7, 7))
        self.assertEqual(bot._bb_scout_power_pekka.call_args.args[2], 7)
        self.assertFalse(bot._bb_scout_power_pekka.call_args.kwargs['copter'])
        self.assertEqual(bot._bb_deploy_power_pekka_plan.call_args.args[3], cards)
        # The first card is tapped so the game shows the red deploy border, and it stays
        # selected for its drop (no second tap that would deselect it).
        bot.input.click.assert_any_call(cards[0][0], cards[0][1], pause = 0.22, rand = False)
        self.assertIs(bot._bb_deploy_power_pekka_plan.call_args.kwargs['preselected'], cards[0])

    def test_an_unverified_round_does_not_mark_cards_used(self):
        bot = self.bot()
        cards = self.cards(3)
        bot._bb_power_pekka_cards = Mock(return_value = (None, cards))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(3))
        bot._bb_deploy_power_pekka_plan = Mock(return_value = None)
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 3))
        self.assertEqual(bot._bb_stage2_used_points, set())

    def test_a_missing_post_deploy_frame_leaves_cards_eligible(self):
        bot = self.bot()
        cards = self.cards(3)
        bot._bb_power_pekka_cards = Mock(return_value = (None, cards))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(3))
        bot._bb_deploy_power_pekka_plan = Mock(return_value = 2)
        bot.window.screenshot.return_value = None
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 3))
        self.assertEqual(bot._bb_stage2_used_points, set())

    def test_a_copter_dropped_in_an_unverified_round_is_not_tapped_again(self):
        bot = self.bot()
        cards = self.cards(3)
        plan = bb_power_pekka.DeployPlan(
            pekka_points = ((300, 700), (340, 700), (380, 700)),
            pekka_assignments = (), copter_point = (200, 300),
            copter_angle_deg = 180.0, copter_clearance_tiles = 5.0,
            air_defenses = (), copter_target = None)

        def interrupted(*args, **kwargs):
            bot._bb_plan_copter_dropped = True
            return None

        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), cards))
        bot._bb_scout_power_pekka = Mock(return_value = plan)
        bot._bb_deploy_power_pekka_plan = Mock(side_effect = interrupted)
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 3))
        self.assertTrue(bot._bb_stage2_copter_done)
        # The next round still sees the Copter card (the hero is alive), but tapping it
        # again would fire its ability; only the Pekkas may be deployed.
        bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9())
        self.assertFalse(bot._bb_scout_power_pekka.call_args.kwargs['copter'])
        self.assertIsNone(bot._bb_deploy_power_pekka_plan.call_args.args[2])

    def test_copter_without_a_ground_target_still_deploys_the_pekkas(self):
        bot = self.bot()
        cards = self.cards(7)
        bot._bb_power_pekka_cards = Mock(return_value = ((100, 900), cards))
        # The real helper falls back to a Pekkas-only plan from the same scan.
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(7))
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (7, 7))
        bot._bb_scout_power_pekka.assert_called_once()
        self.assertTrue(bot._bb_scout_power_pekka.call_args.kwargs['copter'])
        self.assertTrue(bot._bb_scout_power_pekka.call_args.kwargs['pekkas_only_fallback'])
        self.assertIsNone(bot._bb_deploy_power_pekka_plan.call_args.args[2])

    def test_cards_already_on_the_field_are_not_redeployed(self):
        bot = self.bot()
        bot._bb_stage2_used_points = {(200, 900), (370, 900)}
        bot._bb_power_pekka_cards = Mock(return_value = (None, self.cards(4)))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(2))
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (2, 2))
        self.assertEqual(bot._bb_scout_power_pekka.call_args.args[2], 2)
        self.assertEqual(bot._bb_deploy_power_pekka_plan.call_args.args[3],
                         [(540, 900), (710, 900)])

    def test_a_second_scan_after_a_full_round_deploys_nothing(self):
        bot = self.bot()
        cards = self.cards(7)
        bot._bb_power_pekka_cards = Mock(return_value = (None, cards))
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(7))
        bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9())
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 0))
        bot._bb_deploy_power_pekka_plan.assert_called_once()

    def test_a_card_that_appears_after_the_first_scan_is_deployed_too(self):
        bot = self.bot()
        cards = self.cards(5)
        # The camera lands while the bar slides in: the first scan sees four cards, the
        # border frame sees the fifth.  Leaving it out would strand a Pekka on the bar.
        bot._bb_power_pekka_cards = Mock(side_effect = [(None, cards[:4]), (None, cards)])
        bot._bb_scout_power_pekka = Mock(return_value = self.plan(5))
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (5, 5))
        self.assertEqual(bot._bb_scout_power_pekka.call_args.args[2], 5)
        self.assertEqual(bot._bb_deploy_power_pekka_plan.call_args.args[3], cards)

    def test_the_second_village_is_scanned_without_a_countdown_wait(self):
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = (None, []))
        bot._bb_scout_power_pekka = Mock()
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 0))
        bot._bb_power_pekka_cards.assert_called_once()
        bot._bb_scout_power_pekka.assert_not_called()

    def test_no_card_leaves_the_second_village_alone(self):
        bot = self.bot()
        bot._bb_power_pekka_cards = Mock(return_value = (None, []))
        bot._bb_scout_power_pekka = Mock()
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 0))
        bot._bb_scout_power_pekka.assert_not_called()
        bot._bb_deploy_power_pekka_plan.assert_not_called()

    def test_unreadable_border_reports_the_cards_without_dropping_them(self):
        bot = self.bot()
        bot._bb_read_border = Mock(return_value = (frame_16_9(), None))
        bot._bb_power_pekka_cards = Mock(return_value = (None, self.cards(7)))
        self.assertEqual(bot._bb_trophy_deploy_stage2_power_pekka(frame_16_9()), (0, 7))
        bot._bb_deploy_power_pekka_plan.assert_not_called()


class ScoutFallbackTests(unittest.TestCase):
    '''Stage 2 may have lost the ground-only perimeter defense that the Copter used.  The
    fallback must plan the Pekkas from the same defense scan, not scan the base twice.'''

    def test_pekkas_only_fallback_reuses_one_scan(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.vision = Mock()
        bot._bb_defense_manifest = Mock()
        hits = [bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0)]
        with patch('app.core.bot.bb_power_pekka.scout_defenses',
                   return_value = hits) as scout:
            plan = bot._bb_scout_power_pekka(
                frame_16_9(), plan_hull(), 3,
                copter = True, pekkas_only_fallback = True)
        scout.assert_called_once()
        self.assertIsNone(plan.copter_point)
        self.assertEqual(len(plan.pekka_points), 3)

    def test_without_the_flag_the_copter_gate_still_refuses(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.vision = Mock()
        bot._bb_defense_manifest = Mock()
        hits = [bb_power_pekka.DefenseHit('Firecracker', 1280, 475, True, 7.0)]
        with patch('app.core.bot.bb_power_pekka.scout_defenses', return_value = hits):
            with self.assertRaises(bb_power_pekka.ScoutError):
                bot._bb_scout_power_pekka(frame_16_9(), plan_hull(), 3, copter = True)

    def test_other_copter_failures_are_not_turned_into_pekkas_only(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.vision = Mock()
        bot._bb_defense_manifest = Mock()
        hits = [bb_power_pekka.DefenseHit('Cannon', 1280, 475, False, 7.0)]
        error = bb_power_pekka.ScoutError(
            'no free Copter drop spot 2-8 tiles outside the border')
        with patch('app.core.bot.bb_power_pekka.scout_defenses', return_value = hits):
            with patch('app.core.bot.bb_power_pekka.plan_deployment',
                       side_effect = error) as plan:
                with self.assertRaises(bb_power_pekka.ScoutError):
                    bot._bb_scout_power_pekka(
                        frame_16_9(), plan_hull(), 3,
                        copter = True, pekkas_only_fallback = True)
        plan.assert_called_once()


class FastForwardTests(unittest.TestCase):
    '''The 1x/4x toggle appears after 120 s.  Clicking is only safe while the 1x art is on
    screen; once it disappears the button is on 4x and must not be clicked again.'''

    def bot(self, folder):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot._bb_fast_forward_checked_at = None
        bot._update_config_size = Mock()
        bot._handle_connection_error = Mock(return_value = False)
        bot.window = Mock()
        bot.window.screenshot.return_value = frame_16_9()
        bot.input = Mock()
        bot.vision = Mock()
        return bot

    def template(self, folder):
        (Path(folder) / 'bb_fastforward_1x.png').write_bytes(b'x')

    def test_one_click_then_the_1x_art_is_gone(self):
        with tempfile.TemporaryDirectory() as folder:
            self.template(folder)
            bot = self.bot(folder)
            bot.vision.find_template.side_effect = [(300, 400), (None, None)]
            with patch('app.core.bot.get_template_path',
                       side_effect = lambda name: Path(folder) / name):
                self.assertTrue(bot._bb_ensure_fast_forward(frame_16_9()))
            bot.input.click.assert_called_once_with(300, 400, pause = 0.8, rand = False)

    def test_a_button_that_stays_on_1x_is_clicked_at_most_three_times(self):
        with tempfile.TemporaryDirectory() as folder:
            self.template(folder)
            bot = self.bot(folder)
            bot.vision.find_template.return_value = (300, 400)
            with patch('app.core.bot.get_template_path',
                       side_effect = lambda name: Path(folder) / name):
                self.assertTrue(bot._bb_ensure_fast_forward(frame_16_9()))
            self.assertEqual(bot.input.click.call_count, 3)

    def test_missing_template_is_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            bot = self.bot(folder)
            with patch('app.core.bot.get_template_path',
                       side_effect = lambda name: Path(folder) / name):
                self.assertFalse(bot._bb_ensure_fast_forward(frame_16_9()))
            bot.input.click.assert_not_called()
            bot.vision.find_template.assert_not_called()

    def test_checks_are_throttled(self):
        with tempfile.TemporaryDirectory() as folder:
            self.template(folder)
            bot = self.bot(folder)
            bot.vision.find_template.return_value = (None, None)
            with patch('app.core.bot.get_template_path',
                       side_effect = lambda name: Path(folder) / name):
                self.assertFalse(bot._bb_ensure_fast_forward(frame_16_9()))
                bot.vision.find_template.reset_mock()
                self.assertFalse(bot._bb_ensure_fast_forward(frame_16_9()))
            bot.vision.find_template.assert_not_called()


class ScoutPhaseAbortTests(unittest.TestCase):
    '''A gate refusal during the 1-minute scouting phase has no Surrender button yet; the
    leave helper must wait for the battle to start instead of stranding the loop in it.'''

    def bot(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot.stop_event = Mock()
        bot.stop_event.wait.return_value = False
        bot.input = Mock()
        bot._bb_dismiss_okay_and_return_home = Mock()
        return bot

    def test_surrender_waits_out_the_scouting_phase(self):
        bot = self.bot()
        bot._wait_for_image = Mock(side_effect = [
            (None, None), (None, None),      # Surrender / End Battle before the battle starts
            (None, None), (100, 200)])       # polled again until the button appears
        bot._bb_surrender_and_return_home('endbattle.png')
        bot.input.click.assert_called_once_with(100, 200, pause = 0.15)
        bot._bb_dismiss_okay_and_return_home.assert_called_once()

    def test_surrender_gives_up_when_stopped(self):
        bot = self.bot()
        bot._wait_for_image = Mock(return_value = (None, None))
        bot.stop_event.wait.return_value = True
        bot._bb_surrender_and_return_home()
        bot.input.click.assert_not_called()


class PreflightTests(unittest.TestCase):

    def test_missing_assets_stop_before_any_attack(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot._status_callback = Mock()
        with tempfile.TemporaryDirectory() as folder:
            with patch('app.core.bot.get_template_path', side_effect = lambda name: Path(folder) / name):
                self.assertFalse(bot._bb_power_pekka_preflight())
        bot._status_callback.assert_called_once()

    def test_complete_pack_passes_preflight(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot._status_callback = Mock()
        with tempfile.TemporaryDirectory() as folder:
            for name in ('battlecopter.png', 'powerpekka.png', 'powerpekka_survivor.png', 'fc.png'):
                (Path(folder) / name).write_bytes(b'x')
            (Path(folder) / bb_power_pekka.MANIFEST_FILENAME).write_text(json.dumps({'defenses': [
                {'name': 'Firecracker', 'air_targeting': True, 'range_tiles': 7,
                 'templates': ['fc.png']}]}), encoding = 'utf-8')
            with patch('app.core.bot.get_template_path', side_effect = lambda name: Path(folder) / name):
                self.assertTrue(bot._bb_power_pekka_preflight())
        bot._status_callback.assert_not_called()


class EndRuleTests(unittest.TestCase):

    def bot(self):
        from app.core.bot import Bot
        bot = Bot.__new__(Bot)
        bot._loot_prioritise = 'both'
        bot._bb_end_battle_and_return_home = Mock()
        bot._bb_surrender_and_return_home = Mock()
        bot._bb_gold_prioritise_end_battle_and_return_home = Mock()
        bot._bb_trophy_play_both_stages_and_return_home = Mock()
        return bot

    def test_both_waits_for_the_natural_result(self):
        bot = self.bot()
        bot._bb_finish_power_pekka_battle()
        bot._bb_end_battle_and_return_home.assert_called_once()

    def test_removed_early_end_options_are_ignored(self):
        bot = self.bot()
        bot._bb_options = {'early_end': True, 'min_destruction': 55}
        bot._bb_finish_power_pekka_battle()
        bot._bb_end_battle_and_return_home.assert_called_once()

    def test_trophy_mode_uses_the_power_pekka_stage_two(self):
        bot = self.bot()
        bot._loot_prioritise = 'trophy'
        bot._bb_finish_power_pekka_battle()
        bot._bb_trophy_play_both_stages_and_return_home.assert_called_once()
        callback = bot._bb_trophy_play_both_stages_and_return_home.call_args.kwargs['deploy_stage2']
        self.assertEqual(callback, bot._bb_trophy_deploy_stage2_power_pekka)

    def test_elixir_mode_still_surrenders_immediately(self):
        bot = self.bot()
        bot._loot_prioritise = 'elixir'
        bot._bb_finish_power_pekka_battle()
        bot._bb_surrender_and_return_home.assert_called_once()

    def test_gold_mode_uses_the_gold_end_rule(self):
        bot = self.bot()
        bot._loot_prioritise = 'gold'
        bot._bb_finish_power_pekka_battle()
        bot._bb_gold_prioritise_end_battle_and_return_home.assert_called_once()


class ConstantsTests(unittest.TestCase):

    def test_power_pekka_is_a_selectable_builder_base_strategy(self):
        from app.ui.qt._constants import BUILDER_BASE_ATTACK_STRATEGIES
        self.assertEqual(BUILDER_BASE_ATTACK_STRATEGIES['Power P.E.K.K.A.'], 6)


if __name__ == '__main__':
    unittest.main()
