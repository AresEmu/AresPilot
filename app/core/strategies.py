import math
import time
import random
import cv2
from typing import Any, List, Optional, Tuple
from app.services.input import InputService
from app.services.vision import VisionService
from app.config import ASPECT_16_9, Config
from app.utils.logger import setup_logger
logger = setup_logger('Strategies')
_EDRAG_COUNT = 12
_EDRAG_DELAY = 0.2  # Builder Base fallback deploy (bot.py)
# Single drops (Edrags, Barch, earthquakes) go down at a steady pace. Capturing the
# screen to look for the event's reward overlay costs 30-40 ms, so it is done every
# _REWARD_CHECK_EVERY seconds, not before every tap.
_TAP_EVERY = 0.07
_EDRAG_TAP_EVERY = 0.1
_SELECT_PAUSE = 0.12  # after a card is selected
_REWARD_CHECK_EVERY = 0.25
_CARD_SETTLE = 0.12  # after the last tap, before looking at the card
_CARD_EMPTY_SATURATION = 0.5  # an empty card turns grey: below this share of its first colour
# Whole deployment, first troop to last ability: a new length is drawn for every attack,
# then stretched or shortened by up to _DEPLOY_JITTER, but never more than
# _DEPLOY_UNDER below the shortest _DEPLOY_SECONDS (4.8 to about 9.4 s in all). It is shared out among the steps
# that are in the bar, in proportion to _STEP_WEIGHTS (about the seconds each one needs).
_DEPLOY_SECONDS = (5.5, 7.5)
_DEPLOY_JITTER = 0.25
_DEPLOY_UNDER = 0.125
_STEP_WEIGHTS = {'troops': 1.9, 'dragons': 1.4, 'quakes': 1.1}
_HEROES_WEIGHT = (0.7, 0.35)  # fixed part, plus this much per hero
_TAP_JITTER = 0.25  # each gap between two taps or two heroes: ±25%
_TAP_MIN = 0.045  # never tap faster than this, even when the time is short
_EDRAG_CORNER_MARGIN = 100
# Barch: one click per troop along a lap of the village. A full lap takes a new
# random number of troops every attack: with fewer than _BARCH_COUNT the last ones
# overlap the start, with the same number the lap closes exactly, with more
# (tighter spacing) it stops a little short.
_BARCH_COUNT = 22
_BARCH_LAP_TROOPS = (17, 24)
_BARCH_SPACING_JITTER = 0.2  # each troop: ±20% of the spacing around its own slot
_BARCH_START_TILES = 1.5  # the lap starts within this distance of a random corner
# Strip along the village's perimeter for single drops (Barch, heroes).
# Sideways offset in tiles, + = away from the village. With buildings up to the edge the
# red "no deploy" line runs 0.7-1.65 tiles inside the upper sides of our diamond, but only
# 0.35-0.7 inside the lower ones (measured at 16:9).
_EDGE_SIDE_TILES = {'upper': (-0.5, 0.3), 'lower': (-0.1, 0.8)}
# Clickable part of the perimeter (fractions of the frame height). The bottom corner is
# under the troop bar, and on its left the "Boost Heroes" button sits higher up.
_EDGE_TOP_Y_FRAC = 0.03
_EDGE_BOTTOM_Y_FRAC = {'left': 0.745, 'right': 0.82}
_DIAMOND_EDGES = (('left', 'top'), ('top', 'right'))
_MAP_TILES = 44  # tiles along one edge of the village diamond (the left/top/right/bottom points)
# Troop drag: instead of a straight glide corner to corner, wander between random
# points of a band _DRAG_BAND_TILES thick centred on the old path. Every waypoint
# takes an independent sideways offset; the path through them is only half-smoothed
# (_DRAG_SMOOTHNESS: 0 = straight hops, 1 = full Catmull-Rom wave).
_DRAG_BAND_TILES = 3.5
_DRAG_WAYPOINT_TILES = (1.5, 3.0)  # spacing of the random waypoints along an edge
_DRAG_SMOOTHNESS = 0.55
# The path is sampled at irregular sub-tile steps (and irregular positions inside
# each step), so the cursor never paces a regular grid: troops drop between tiles.
_DRAG_SAMPLE_TILES = (0.2, 0.45)
_DRAG_SPEED_JITTER = 0.3  # each hop between two waypoints: its own pace, ±30%
# Near each corner the drag speeds up: two edges meet there, so the same pace would
# drop a double-thick clump of troops.
# The extra speed (+40%) itself varies ±30% at every corner (→ +28%..+52%), so the
# corners are not all thinned out the same way.
_DRAG_CORNER_TILES = 4.0
_DRAG_CORNER_SPEEDUP = 1.4
_DRAG_CORNER_SPEEDUP_JITTER = 0.3
# Earthquakes: a line along the village's left-right diagonal, from either end. Heroes come
# right after, from that same corner. The top-bottom diagonal is not used: its corners
# cannot be clicked, so Duke and Queen would land away from them.
_START_CORNERS = ('left', 'right')
_QUAKE_COUNT = 11
_QUAKE_INSET = 8 / _MAP_TILES  # first and last spell: well inside the corners, on the buildings
_QUAKE_SPACING_JITTER = 0.2  # ±20% of the spacing along the line...
_QUAKE_SIDE_TILES = 0.7  # ...and up to this far off it
_CORNER_HEROES = ('dragonduke', 'queen')  # at the start corner, in this order
_SIDE_HEROES = ('RC', 'warden', 'king', 'prince')  # one per side of the village
_HERO_CORNER_BOX_TILES = 3.0
_HERO_SIDE_MARGIN_TILES = 5.0  # side heroes keep clear of the corners
_HERO_DROP_PAUSE = 0.08  # after the card and after the drop
_HERO_ABILITY_PAUSE = 0.4  # the hero must have landed before its card fires the ability

class AttackStrategy:
    '''Base class for attack strategies.'''
    
    def __init__(self, input_service, vision_service, config, stop_event = None):
        self.input = input_service
        self.vision = vision_service
        self.config = config
        self.stop_event = stop_event
        self.event_handler = None
        self._pace_weights = {}
        self._pace_total = 0.0
        self._pace_ends = {}  # step -> when it should be over (monotonic clock)
        self._heroes_seen = 0
        self.CORNER_ORDER = [
            'left',
            'top',
            'right',
            'bottom']

    
    def execute(self, frame, stop_event = None):
        raise NotImplementedError

    
    def _expand_loc(self, x, y):
        return (x + random.randint(-10, 10), y + random.randint(-10, 10))

    
    def _sync_frame_size(self, frame):
        self.config.set_target_size_from_frame(frame)

    def _reward_checkpoint(self, frame=None, selected=None):
        """Clear event overlays before input; reselect a displaced troop/spell.

        Return a current frame and whether a choice interrupted deployment.
        A missing capture or a stuck overlay must stop further battle clicks.
        """
        if self.stop_event and self.stop_event.is_set():
            raise InterruptedError('Bot stopped by user')
        if self.event_handler is None:
            return frame, False
        # Callers may retain a frame from before a previous deployment/choice.
        frame = self.input.window_service.screenshot()
        if frame is None:
            raise RuntimeError('Game capture unavailable during deployment')
        handled = self.event_handler.handle(frame)
        if handled:
            frame = self.input.window_service.screenshot()
            if frame is None:
                raise RuntimeError('Game capture unavailable after event choice')
            self._sync_frame_size(frame)
            if selected:
                roi = self.vision.bottom_half_region(frame)
                x, y = self.vision.find_template(frame, selected, region=roi)
                if x is None:
                    return None, True  # The previously selected troop is exhausted.
                self.input.click(x, y, pause=0.2, rand=False)
        return frame, handled

    
    def _point(self, key):
        return self.config.get_point(key)

    
    def _plan_pace(self, frame, dragged = False):
        '''Draw how long this deployment takes, from the cards in the bar. With ``dragged``
        the main troops keep their own drag time, and the rest gets its share of the window.'''
        roi = self.vision.bottom_half_region(frame)
        weights = dict(_STEP_WEIGHTS)
        for (step, card) in (('dragons', 'goldendrag.png'), ('quakes', 'earthquake.png')):
            if not self.vision.find_template(frame, card, region = roi)[0]:
                del weights[step]
        self._heroes_seen = sum(1 for hero in _CORNER_HEROES + _SIDE_HEROES
                                if self.vision.find_template(frame, f'''{hero}.png''', threshold = 0.7, region = roi)[0])
        if self._heroes_seen:
            weights['heroes'] = _HEROES_WEIGHT[0] + _HEROES_WEIGHT[1] * self._heroes_seen
        total = 0.0
        while total < _DEPLOY_SECONDS[0] * (1 - _DEPLOY_UNDER):  # too short: draw again
            total = random.uniform(*_DEPLOY_SECONDS) * random.uniform(1 - _DEPLOY_JITTER, 1 + _DEPLOY_JITTER)
        if dragged:
            whole = sum(weights.values())
            total *= (whole - weights.pop('troops')) / whole
        self._pace_weights = weights
        self._pace_total = total
        self._pace_ends = {}

    def _start_pace(self):
        '''Start the clock of the planned deployment.'''
        at = time.monotonic()
        whole = sum(self._pace_weights.values())
        for (step, weight) in self._pace_weights.items():
            at += self._pace_total * weight / whole
            self._pace_ends[step] = at
        logger.info('Deployment window: %.1f s%s', self._pace_total, '' if 'troops' in self._pace_weights else ' after the troops')
        return time.monotonic()

    def _finish_attack(self, ev):
        '''After the main troops, in every strategy: Super Dragons, the earthquakes along
        the diagonal, then the heroes, starting from the corner of the first earthquake.'''
        for step in ('dragons', 'spells', 'heroes'):
            frame = self.input.window_service.screenshot()
            if frame is None or (ev and ev.is_set()):
                return
            self._sync_frame_size(frame)
            if step == 'dragons':
                self.deploy_golden_drags_if_present(frame, ev)
                corner = random.choice(_START_CORNERS)
                logger.info('Earthquakes and heroes start from the %s corner', corner)
            elif step == 'spells':
                self.deploy_spells(frame, corner)
            else:
                self.deploy_heroes(frame, corner)

    def _nap(self, seconds):
        '''Wait that a Stop cuts short.'''
        if self.stop_event is None:
            time.sleep(max(0.0, seconds))
        elif self.stop_event.wait(max(0.0, seconds)):
            raise InterruptedError('Bot stopped by user')

    def _card_color(self, frame, x, y):
        '''Mean saturation of the middle of a card: it collapses when the card is used up.'''
        r = max(6, round(frame.shape[0] * 0.02))
        patch = frame[max(0, y - r):y + r, max(0, x - r):x + r]
        return float(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)[:, :, 1].mean()) if patch.size else 0.0

    def _tap_all(self, frame, card, xy, points, every, end = None):
        '''Select ``card`` (at ``xy``) and tap every point at a steady pace. If the card still
        has its colour at the end, some taps were not taken: one more round. Taps past the
        last troop or spell do nothing. With ``end`` the pace is the one that is over by then.'''
        if end is not None and points:
            spare = end - time.monotonic() - _SELECT_PAUSE - _CARD_SETTLE
            every = max(_TAP_MIN, spare / len(points))
        color = self._card_color(frame, *xy)
        self.input.click_at(*xy)
        self._nap(_SELECT_PAUSE)
        self._tap_round(card, points, every)
        self._nap(_CARD_SETTLE)
        (fresh, _) = self._reward_checkpoint(selected = card)
        if fresh is None:
            return
        left = self._card_color(fresh, *xy)
        # (Without an event handler the checkpoint takes no new capture: nothing to compare.)
        if self.event_handler is not None and color > 0 and left >= _CARD_EMPTY_SATURATION * color:
            logger.info('%s: card not empty after %d taps (colour %.0f -> %.0f), one more round', card, len(points), color, left)
            self._tap_round(card, points, every)

    def _tap_round(self, card, points, every):
        queue = list(points)
        unchecked = []  # tapped since the last look at the screen
        due = time.monotonic()
        next_check = due + _REWARD_CHECK_EVERY
        while queue:
            if time.monotonic() >= next_check:
                fresh, handled = self._reward_checkpoint(selected = card)
                if handled:
                    if fresh is None:
                        return
                    # The overlay may have swallowed the latest taps: do them again at the end.
                    queue += unchecked
                    due = time.monotonic()
                unchecked = []
                next_check = time.monotonic() + _REWARD_CHECK_EVERY
            point = queue.pop(0)
            self.input.click_at(*point)
            unchecked.append(point)
            due += every * random.uniform(1 - _TAP_JITTER, 1 + _TAP_JITTER)  # paced on the clock: a look at the screen does not slow the taps
            self._nap(max(every / 2, due - time.monotonic()))

    def deploy_heroes(self, frame, corner):
        '''Dragon Duke and Queen together at ``corner``, then every other hero on a side of
        its own, one right after the other. Each ability fires _HERO_ABILITY_PAUSE after its
        own hero, without holding up the next one. Missing heroes are skipped. In a planned
        deployment the drops are spread so that the last ability closes the window.'''
        end = self._pace_ends.get('heroes')
        left = self._heroes_seen
        self._sync_frame_size(frame)
        corner_spots = iter(self._corner_spots(frame, corner, len(_CORNER_HEROES)))
        side_spots = iter(self._side_spots(frame))
        pending = []  # (due time, card x, card y, live portrait)
        for hero in _CORNER_HEROES + tuple(random.sample(_SIDE_HEROES, len(_SIDE_HEROES))):
            (frame, pending) = self._fire_abilities(frame, pending)
            (bx, by) = self.vision.find_template(frame, f'''{hero}.png''', threshold = 0.7, region = self.vision.bottom_half_region(frame))
            if not bx:
                continue
            if end is not None and left > 0:
                gap = (end - _HERO_ABILITY_PAUSE - _HERO_DROP_PAUSE - time.monotonic()) / left
                if left > 1:
                    gap *= random.uniform(1 - _TAP_JITTER, 1 + _TAP_JITTER)
                left -= 1
                if gap > 0.1:
                    (frame, pending) = self._wait_firing(frame, pending, time.monotonic() + gap - 0.05)
                    (bx, by) = self.vision.find_template(frame, f'''{hero}.png''', threshold = 0.7, region = self.vision.bottom_half_region(frame))
                    if not bx:
                        continue
            (px, py) = next(corner_spots if hero in _CORNER_HEROES else side_spots)
            self.input.click_at(bx, by)
            self._nap(_HERO_DROP_PAUSE)
            self.input.click_at(px, py)
            due = time.monotonic() + _HERO_ABILITY_PAUSE
            logger.info('Hero %s dropped at %d,%d', hero, px, py)
            self._nap(_HERO_DROP_PAUSE)
            # Remember the live, deployed appearance only for relocation after
            # a reward shifts the bar. Normal ability clicks keep the same slot.
            live = self.input.window_service.screenshot() if self.event_handler else frame
            radius = max(8, round(frame.shape[0]*.025))
            tile = None
            if live is not None and bx >= radius and by >= radius:
                tile = live[by-radius:by+radius, bx-radius:bx+radius].copy()
            pending.append((due, bx, by, tile))
        while pending:
            self._nap(pending[0][0] - time.monotonic())
            (frame, pending) = self._fire_abilities(frame, pending)

    def _wait_firing(self, frame, pending, until):
        '''Wait until ``until``, firing on time the abilities due before it. Ends with a look
        for the reward overlay.'''
        while pending and pending[0][0] < until:
            self._nap(pending[0][0] - time.monotonic())
            (frame, pending) = self._fire_abilities(frame, pending)
        self._nap(until - time.monotonic())
        return self._fire_abilities(frame, pending)

    def _fire_abilities(self, frame, pending):
        '''Click the abilities that are due, after a look for the reward overlay. Returns the
        latest frame and the abilities still waiting.'''
        fresh, interrupted = self._reward_checkpoint()
        if fresh is not None:
            frame = fresh
        if interrupted:
            moved = []
            for (due, *hero) in pending:
                moved += [(due, *spot) for spot in self._relocate_abilities([hero], frame)]
            pending = moved
        while pending and pending[0][0] <= time.monotonic():
            (_due, hx, hy, _tile) = pending.pop(0)
            self.input.click_at(hx, hy)
            logger.info('Hero ability clicked at %d,%d', hx, hy)
            self._nap(_HERO_DROP_PAUSE)
        return frame, pending

    def _relocate_abilities(self, heroes, frame):
        """Match cached live portraits only when an event actually moved slots."""
        if frame is None:
            return []
        top = frame.shape[0]//2
        roi = cv2.cvtColor(frame[top:], cv2.COLOR_BGR2GRAY)
        relocated = []
        for x, y, tile in heroes:
            if tile is None or not tile.size:
                continue
            gray = cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY)
            _, score, _, loc = cv2.minMaxLoc(cv2.matchTemplate(roi, gray, cv2.TM_CCOEFF_NORMED))
            if score >= .65:
                relocated.append((loc[0]+tile.shape[1]//2, top+loc[1]+tile.shape[0]//2, tile))
            else:
                logger.info('Hero no longer recognizable after reward; skipping stale slot')
        return relocated

    
    @staticmethod
    def _quantize_deploy_to_frame(px, py, fw, fh):
        '''Clamp to ``[0, fw-1]`` x ``[0, fh-1]``, round to nearest pixels.'''
        if fw <= 0 or fh <= 0:
            return (int(round(px)), int(round(py)))
        cx = max(0, min(float(fw - 1), float(px)))
        cy = max(0, min(float(fh - 1), float(py)))
        return (int(round(cx)), int(round(cy)))

    
    # ---- humanized geometry ----

    def _tile_px(self):
        '''Length of one tile along a diamond edge, in current screen pixels.'''
        (lx, ly) = self._point('left')
        (tx, ty) = self._point('top')
        return max(4.0, math.hypot(tx - lx, ty - ly) / _MAP_TILES)

    def _diamond_center(self):
        pts = [self._point(c) for c in self.CORNER_ORDER]
        return (sum(p[0] for p in pts) / 4.0, sum(p[1] for p in pts) / 4.0)

    def _band_segment(self, start, a, b, offset, tile):
        '''Path from ``start`` (where the mouse is) toward corner ``b`` of edge a→b,
        through random points of the band, half-smoothed and sampled at irregular
        sub-tile steps. ``offset`` is the current sideways offset (pixels, + = outward);
        returns (dense path, end point, final offset, one speed factor per path span —
        each hop ±30%, faster within _DRAG_CORNER_TILES of either corner).'''
        (ax, ay) = a
        (bx, by) = b
        length = math.hypot(bx - ax, by - ay) or 1.0
        (ux, uy) = ((bx - ax) / length, (by - ay) / length)
        (nx, ny) = (-uy, ux)
        (cx, cy) = self._diamond_center()
        if nx * (ax - cx) + ny * (ay - cy) < 0:
            (nx, ny) = (-nx, -ny)  # normal points away from the village
        half = _DRAG_BAND_TILES * tile / 2.0
        waypoints = [start]
        along = [0.0]  # distance of each waypoint along the edge
        d = random.uniform(*_DRAG_WAYPOINT_TILES) * tile
        while d < length - _DRAG_WAYPOINT_TILES[0] * tile:
            offset = random.uniform(-half, half)
            waypoints.append((ax + ux * d + nx * offset, ay + uy * d + ny * offset))
            along.append(d)
            d += random.uniform(*_DRAG_WAYPOINT_TILES) * tile
        offset = random.uniform(-half, half)
        end = (bx + nx * offset, by + ny * offset)
        waypoints.append(end)
        along.append(length)
        corner = _DRAG_CORNER_TILES * tile
        boost = [1.0 + (_DRAG_CORNER_SPEEDUP - 1.0) * random.uniform(1 - _DRAG_CORNER_SPEEDUP_JITTER, 1 + _DRAG_CORNER_SPEEDUP_JITTER)
                 for _ in range(2)]  # start corner, end corner: each its own extra speed
        hop_speeds = []
        for (d1, d2) in zip(along, along[1:]):
            mid = (d1 + d2) / 2.0
            base = boost[0] if mid < corner else boost[1] if mid > length - corner else 1.0
            hop_speeds.append(base * random.uniform(1 - _DRAG_SPEED_JITTER, 1 + _DRAG_SPEED_JITTER))
        # Half-smoothed curve through the waypoints, sampled at irregular sub-tile steps.
        padded = [waypoints[0]] + waypoints + [waypoints[-1]]
        path = [start]
        speeds = []
        for k in range(len(waypoints) - 1):
            (p0, p1, p2, p3) = padded[k:k + 4]
            hop = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            n = max(2, int(round(hop / (random.uniform(*_DRAG_SAMPLE_TILES) * tile))))
            for j in range(1, n + 1):
                t = 1.0 if j == n else (j + random.uniform(-0.35, 0.35)) / n
                (cx_, cy_) = self._catmull_rom(p0, p1, p2, p3, t)
                (lx_, ly_) = (p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t)
                (qx, qy) = (lx_ + (cx_ - lx_) * _DRAG_SMOOTHNESS, ly_ + (cy_ - ly_) * _DRAG_SMOOTHNESS)
                # Keep the curve's small overshoot inside the band.
                side = (qx - ax) * nx + (qy - ay) * ny
                if abs(side) > half:
                    excess = side - math.copysign(half, side)
                    (qx, qy) = (qx - nx * excess, qy - ny * excess)
                path.append((qx, qy))
                speeds.append(hop_speeds[k])
        path[-1] = end
        return (path, end, offset, speeds)

    @staticmethod
    def _catmull_rom(p0, p1, p2, p3, t):
        '''Uniform Catmull-Rom point between p1 and p2 (t in 0..1).'''
        t2 = t * t
        t3 = t2 * t
        return tuple(0.5 * (2 * p1[i] + (p2[i] - p0[i]) * t + (2 * p0[i] - 5 * p1[i] + 4 * p2[i] - p3[i]) * t2
                            + (3 * p1[i] - p0[i] - 3 * p2[i] + p3[i]) * t3) for i in range(2))

    def _random_diamond_perimeter_point(self, frame):
        (c1, c2) = random.choice(_DIAMOND_EDGES)
        (x1, y1) = self._point(c1)
        (x2, y2) = self._point(c2)
        edge_len = math.hypot(x2 - x1, y2 - y1)
        if edge_len <= 2 * _EDRAG_CORNER_MARGIN:
            t = 0.5
        else:
            t_min = _EDRAG_CORNER_MARGIN / edge_len
            t_max = 1 - t_min
            t = random.uniform(t_min, t_max)
        xf = x1 + (x2 - x1) * t
        yf = y1 + (y2 - y1) * t
        (fh, fw) = frame.shape[:2]
        return self._quantize_deploy_to_frame(xf, yf, fw, fh)

    
    def _visible_lap(self, frame):
        '''The diamond's perimeter, clockwise from the left corner, without the parts
        that cannot be clicked. Returns ``(pieces, corner distances)``: each piece is
        ``(start, end, length)`` and the hidden parts take no distance, so a lap of
        evenly spaced points jumps straight over them.'''
        fh = frame.shape[0]
        top = fh * _EDGE_TOP_Y_FRAC
        pieces = []
        corners = []
        total = 0.0
        for i, name in enumerate(self.CORNER_ORDER):
            corners.append(total)
            nxt = self.CORNER_ORDER[(i + 1) % 4]
            (a, b) = (self._point(name), self._point(nxt))
            bottom = fh * _EDGE_BOTTOM_Y_FRAC['left' if 'left' in (name, nxt) else 'right']
            dy = b[1] - a[1]
            if dy == 0:
                (t0, t1) = (0.0, 1.0) if top <= a[1] <= bottom else (0.0, 0.0)
            else:
                (t0, t1) = sorted(((top - a[1]) / dy, (bottom - a[1]) / dy))
                (t0, t1) = (max(0.0, t0), min(1.0, t1))
            if t1 <= t0:
                continue
            (p, q) = [(a[0] + (b[0] - a[0]) * t, a[1] + dy * t) for t in (t0, t1)]
            length = math.hypot(q[0] - p[0], q[1] - p[1])
            pieces.append((p, q, length))
            total += length
        return (pieces, corners)

    def _strip_point(self, frame, pieces, d):
        '''Clickable point at distance ``d`` along the visible lap (it wraps around), at a
        random sideways offset inside the strip where troops can be dropped.'''
        (cx, cy) = self._diamond_center()
        (fh, fw) = frame.shape[:2]
        d %= sum(length for (_p, _q, length) in pieces)
        for (p, q, length) in pieces:
            if d <= length:
                break
            d -= length
        t = min(1.0, d / length)
        (ux, uy) = ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
        (nx, ny) = (uy, -ux)
        if nx * (p[0] - cx) + ny * (p[1] - cy) < 0:
            (nx, ny) = (-nx, -ny)  # normal points away from the village
        half = 'upper' if min(p[1], q[1]) < self._point('left')[1] - 1 else 'lower'
        side = random.uniform(*_EDGE_SIDE_TILES[half]) * self._tile_px()
        (x, y) = (p[0] + (q[0] - p[0]) * t + nx * side, p[1] + (q[1] - p[1]) * t + ny * side)
        # The sideways offset must not push a click onto the bar or a button.
        bottom = fh * _EDGE_BOTTOM_Y_FRAC['left' if x < cx else 'right']
        y = max(fh * _EDGE_TOP_Y_FRAC, min(bottom, y))
        return self._quantize_deploy_to_frame(x, y, fw, fh)

    def _corner_spots(self, frame, corner, count):
        '''``count`` random spots in a small box at the left or right corner of the village.'''
        (pieces, corners) = self._visible_lap(frame)
        d = corners[self.CORNER_ORDER.index(corner)]
        box = _HERO_CORNER_BOX_TILES * self._tile_px()
        return [self._strip_point(frame, pieces, d + random.uniform(-box, box)) for _ in range(count)]

    def _side_spots(self, frame):
        '''One random spot per side of the village, away from the corners, in random order.'''
        out = []
        start = 0.0
        pieces = self._visible_lap(frame)[0]
        for (_p, _q, length) in pieces:
            margin = min(_HERO_SIDE_MARGIN_TILES * self._tile_px(), length / 4)
            out.append(self._strip_point(frame, pieces, start + random.uniform(margin, length - margin)))
            start += length
        random.shuffle(out)
        return out

    def _quake_points(self, frame, corner):
        '''Evenly spaced points, slightly off line, along the village's diagonal from
        ``corner`` (left or right) to the opposite one.'''
        (fh, fw) = frame.shape[:2]
        (ax, ay) = self._point(corner)
        (bx, by) = self._point('right' if corner == 'left' else 'left')
        (dx, dy) = (bx - ax, by - ay)
        (t0, t1) = (_QUAKE_INSET, 1 - _QUAKE_INSET)
        length = math.hypot(dx, dy)
        # Room for the jitter at both ends: the first and the last vary as much as the others,
        # never past the inset.
        step = (t1 - t0) / (_QUAKE_COUNT - 1 + 2 * _QUAKE_SPACING_JITTER)
        out = []
        for i in range(_QUAKE_COUNT):
            t = t0 + (i + random.uniform(0, 2 * _QUAKE_SPACING_JITTER)) * step
            side = random.uniform(-_QUAKE_SIDE_TILES, _QUAKE_SIDE_TILES) * self._tile_px() / length
            out.append(self._quantize_deploy_to_frame(ax + dx * t - dy * side, ay + dy * t + dx * side, fw, fh))
        return out

    def _lap_points(self, frame, count, lap_troops):
        '''``count`` points around the village, ``lap_troops`` of them to a full lap,
        from a random corner in a random direction. Past a full lap the points
        overlap the first ones (never pixel for pixel: each has its own jitter).'''
        (pieces, corners) = self._visible_lap(frame)
        total = sum(length for (_p, _q, length) in pieces)
        if total <= 0:
            return []
        tile = self._tile_px()
        spacing = total / lap_troops
        direction = random.choice((1, -1))
        start = random.choice(corners) + random.uniform(-_BARCH_START_TILES, _BARCH_START_TILES) * tile
        out = []
        for i in range(count):
            jitter = random.uniform(-_BARCH_SPACING_JITTER, _BARCH_SPACING_JITTER)
            d = start + direction * (i + jitter) * spacing
            out.append(self._strip_point(frame, pieces, d))
        return out


    @staticmethod
    def _point_on_polyline_at_distance(vertices, distance):
        '''Point ``distance`` pixels along a polyline from the first vertex.'''
        if not vertices:
            return (0, 0)
        if len(vertices) == 1:
            return (float(vertices[0][0]), float(vertices[0][1]))
        remaining = max(0, float(distance))
        # [recovered: pycdc reversed every dual-store here, transposing x/y mid-walk — verified against bytecode]
        (x0, y0) = (float(vertices[0][0]), float(vertices[0][1]))
        for i in range(len(vertices) - 1):
            (x1, y1) = (float(vertices[i + 1][0]), float(vertices[i + 1][1]))
            seg_len = math.hypot(x1 - x0, y1 - y0)
            if seg_len <= 0:
                (x0, y0) = (x1, y1)
                continue
            if remaining <= seg_len:
                t = remaining / seg_len
                return (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            remaining -= seg_len
            (x0, y0) = (x1, y1)
        return (x0, y0)

    
    def _even_diamond_top_perimeter_points(self, frame, count, *, deviation_frac = 0.1, reserve_top_corner_slot = False):
        '''
Evenly spaced deploy clicks along left→top→right diamond edges (Edrag front),
with ±``deviation_frac`` jitter per slot and corner margin clamping.

When ``reserve_top_corner_slot`` is set, spacing uses ``count + 1`` slots and the
slot nearest the top vertex is left empty (virtual troop at the apex).
'''
        if count <= 0:
            return []
        vertices = [ tuple(self._point(corner)) for corner in ('left', 'top', 'right') ]
        seg_lens = [ math.hypot(vertices[i + 1][0] - vertices[i][0], vertices[i + 1][1] - vertices[i][1]) for i in range(len(vertices) - 1) ]
        total_len = sum(seg_lens)
        margin = float(self.config.scale_scalar(_EDRAG_CORNER_MARGIN))
        start_d = margin
        end_d = total_len - margin
        span = end_d - start_d
        (fh, fw) = frame.shape[:2]
        if span <= 0:
            mid = self._point_on_polyline_at_distance(vertices, total_len / 2)
            return [
                self._quantize_deploy_to_frame(mid[0], mid[1], fw, fh)]
        slot_count = count + 1 if reserve_top_corner_slot else count
        spacing = span / slot_count
        slot_distances = []
        for i in range(slot_count):
            d = start_d + (i + 0.5) * spacing
            d += random.uniform(-deviation_frac, deviation_frac) * spacing
            d = max(start_d, min(end_d, d))
            slot_distances.append(d)
        skip_idx = None
        if reserve_top_corner_slot and slot_count > 1:
            top_d = seg_lens[0]
            skip_idx = min(range(slot_count), key = (lambda i: abs(slot_distances[i] - top_d)))
        out = []
        for i, d in enumerate(slot_distances):
            if i == skip_idx:
                continue
            (xf, yf) = self._point_on_polyline_at_distance(vertices, d)
            out.append(self._quantize_deploy_to_frame(xf, yf, fw, fh))
        return out
        corner = None
        i = None

    
    def _deploy_diamond_perimeter_troop(self, frame, template_name, stop_event = None, *, count = _EDRAG_COUNT, every = _EDRAG_TAP_EVERY, points = None, step = 'troops'):
        '''Select troop in the bottom bar and tap ``count`` random points on the diamond
        perimeter, or exactly ``points`` when given.'''
        frame, _ = self._reward_checkpoint(frame)
        roi = self.vision.bottom_half_region(frame)
        (tx, ty) = self.vision.find_template(frame, template_name, region = roi)
        if tx is None:
            return False
        if points is None:
            points = [self._random_diamond_perimeter_point(frame) for _ in range(count)]
        self._tap_all(frame, template_name, (tx, ty), points, every, self._pace_ends.get(step))
        return True

    
    def deploy_golden_drags_if_present(self, frame, stop_event = None):
        '''Optional Super Dragon deploy after main troops, before heroes.'''
        ev = stop_event or self.stop_event
        if self._deploy_diamond_perimeter_troop(frame, 'goldendrag.png', ev, step = 'dragons'):
            logger.info('Deployed golden dragons')
        return bool(ev and ev.is_set())

    
    def deploy_spells(self, frame, corner):
        '''Earthquakes along the diagonal that starts at ``corner``.'''
        frame, _ = self._reward_checkpoint(frame)
        self._sync_frame_size(frame)
        roi = self.vision.bottom_half_region(frame)
        (bx, by) = self.vision.find_template(frame, 'earthquake.png', region = roi)
        if bx:
            self._tap_all(frame, 'earthquake.png', (bx, by), self._quake_points(frame, corner), _TAP_EVERY, self._pace_ends.get('quakes'))



class TroopSpamStrategy(AttackStrategy):
    
    def __init__(self, input_service, vision_service, config, stop_event, troop_name, duration, status_callback = None):
        super().__init__(input_service, vision_service, config, stop_event)
        self.troop_name = troop_name
        self.duration = duration
        self.status_callback = status_callback

    
    def execute(self, frame, stop_event = None):
        ev = stop_event or self.stop_event
        frame, _ = self._reward_checkpoint(frame)
        self._sync_frame_size(frame)
        logger.info(f'''Executing {self.troop_name} strategy''')
        roi = self.vision.bottom_half_region(frame)
        (tx, ty) = self.vision.find_template(frame, f'''{self.troop_name}.png''', region = roi)
        if tx is None:
            msg = f'''Troop {self.troop_name} not found!'''
            logger.warning(msg)
            if self.status_callback:
                self.status_callback(msg)
            return False
        self._plan_pace(frame, dragged = True)
        self.input.click_at(tx, ty)
        if ev and ev.wait(_SELECT_PAUSE):
            return True
        corners = [
            'top',
            'right',
            'bottom',
            'left']
        if self.config.aspect_key == ASPECT_16_9:
            start_idx = random.choice([
                1,
                3])
        else:
            start_idx = random.choice([
                0,
                1,
                3])
        direction = random.choice([
            1,
            -1])
        ordered_corners = []
        for i in range(5):
            idx = (start_idx + i * direction) % 4
            ordered_corners.append(corners[idx])
        start_corner = ordered_corners[0]
        (curr_x, curr_y) = self._expand_loc(*self._point(start_corner))
        self.input.mouse_down(curr_x, curr_y)
        if ev and ev.wait(0.65):
            self.input.mouse_up(curr_x, curr_y)
            return True
        
        try:
            # A (min, max) duration is drawn again for every attack.
            total_duration = random.uniform(*self.duration) if isinstance(self.duration, tuple) else self.duration
            segment_duration = total_duration / 4
            tile = self._tile_px()
            offset = 0.0  # sideways position inside the band, carried across corners
            for i in range(len(ordered_corners) - 1):
                if ev and ev.is_set():
                    break  # [recovered: decompiler dropped this break]
                fresh, handled = self._reward_checkpoint(selected=f'{self.troop_name}.png')
                if handled:
                    if fresh is None:
                        break
                    self.input.mouse_down(curr_x, curr_y)
                a = self._point(ordered_corners[i])
                b = self._expand_loc(*self._point(ordered_corners[i + 1]))
                # Wander inside the band around the old corner-to-corner line, along a
                # half-smoothed random curve, each hop at its own pace (faster at corners).
                (path, end, offset, speeds) = self._band_segment((curr_x, curr_y), a, b, offset, tile)
                duration = random.uniform(segment_duration * 0.9, segment_duration * 1.1)
                self.input.drag_path(path, duration = duration, speed_jitter = 0.0, speeds = speeds)
                (curr_x, curr_y) = (int(end[0]), int(end[1]))
            self.input.mouse_up(curr_x, curr_y)
            if ev and ev.is_set():
                return True
            started = self._start_pace()
            self._finish_attack(ev)
            logger.info('Deployment after the troops took %.1f s', time.monotonic() - started)
            return True
        finally:
            self.input.mouse_up(curr_x, curr_y)




class EdragStrategy(AttackStrategy):
    troop_name = 'edrag'
    
    def __init__(self, input_service, vision_service, config, stop_event, status_callback = None):
        super().__init__(input_service, vision_service, config, stop_event)
        self.status_callback = status_callback

    
    def _deploy_troops(self, frame, ev):
        '''Put the main troops down; False when their card is not in the bar.'''
        return self._deploy_diamond_perimeter_troop(frame, f'''{self.troop_name}.png''', ev)


    def execute(self, frame, stop_event = None):
        ev = stop_event or self.stop_event
        self._sync_frame_size(frame)
        logger.info(f'''Executing {self.troop_name} strategy''')
        self._plan_pace(frame)
        started = self._start_pace()
        if not self._deploy_troops(frame, ev):
            msg = f'''Troop {self.troop_name} not found!'''
            logger.warning(msg)
            if self.status_callback:
                self.status_callback(msg)
            return False
        self._finish_attack(ev)
        logger.info('Deployment took %.1f s', time.monotonic() - started)
        return True



class BarchStrategy(EdragStrategy):
    '''Barbarians + Archers: one lap of the village, a troop per click.'''
    troop_name = 'barch'

    def _deploy_troops(self, frame, ev):
        lap_troops = random.randint(*_BARCH_LAP_TROOPS)
        points = self._lap_points(frame, _BARCH_COUNT, lap_troops)
        logger.info('Barch: %d troops, full lap every %d', _BARCH_COUNT, lap_troops)
        return self._deploy_diamond_perimeter_troop(frame, 'barch.png', ev, every = _TAP_EVERY, points = points)
