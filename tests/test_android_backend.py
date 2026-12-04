'''Android (ADB) backend: wire format of the input messages, screenshot decoding, device
selection, the touch state machine, and a whole session against a stand-in adb binary.'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import os
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from app.services.android import adb, scrcpy
from app.services.android.display import DisplayService, target_16_9
from app.services.android.input import InputService
from app.services.android.window import WindowService
from app.utils.window_settings_store import WindowSelection

FAKE_ADB = Path(__file__).resolve().parent / 'fake_adb.py'


class WireFormatTests(unittest.TestCase):
    '''Expected bytes come from scrcpy's own test_control_msg_serialize.c (v3.3.4).'''

    def test_touch_down_layout(self):
        got = scrcpy.pack_touch(scrcpy.ACTION_DOWN, 100, 200, 1080, 1920)
        expected = bytes([2, 0]) + bytes([0xFF] * 7 + [0xFE]) + bytes([0, 0, 0, 0x64, 0, 0, 0, 0xC8, 0x04, 0x38, 0x07, 0x80, 0xFF, 0xFF, 0, 0, 0, 0, 0, 0, 0, 0])
        self.assertEqual(got, expected)
        self.assertEqual(len(got), 32)

    def test_touch_up_has_no_pressure(self):
        got = scrcpy.pack_touch(scrcpy.ACTION_UP, 1, 2, 1920, 1080)
        self.assertEqual(got[1], 1)
        self.assertEqual(got[22:24], b'\x00\x00')

    def test_scroll_full_range_matches_scrcpy(self):
        got = scrcpy.pack_scroll(260, 1026, 1080, 1920, -16)
        self.assertEqual(got, bytes([3, 0, 0, 0x01, 0x04, 0, 0, 0x04, 0x02, 0x04, 0x38, 0x07, 0x80, 0, 0, 0x80, 0x00, 0, 0, 0, 0]))
        self.assertEqual(scrcpy.pack_scroll(0, 0, 1, 1, 16)[15:17], b'\x7f\xff')

    def test_one_wheel_click_is_a_sixteenth_of_the_range(self):
        (up,) = struct.unpack('>h', scrcpy.pack_scroll(0, 0, 1, 1, 1)[15:17])
        (down,) = struct.unpack('>h', scrcpy.pack_scroll(0, 0, 1, 1, -1)[15:17])
        self.assertEqual((up, down), (2048, -2048))

    def test_vendored_server_is_the_pinned_release(self):
        import hashlib
        digest = hashlib.sha256(scrcpy.server_jar().read_bytes()).hexdigest()
        self.assertEqual(digest, '8588238c9a5a00aa542906b6ec7e6d5541d9ffb9b5d0f6e1bc0e365e2303079e')


class ScreencapTests(unittest.TestCase):

    def raw(self, header_words):
        pixels = np.zeros((2, 3, 4), dtype = np.uint8)
        pixels[..., 0] = 200  # red in RGBA
        pixels[..., 3] = 255
        return struct.pack(f'<{len(header_words)}I', *header_words) + pixels.tobytes()

    def test_android_9_header(self):
        frame = adb._decode_raw(self.raw((3, 2, 1, 0)))
        self.assertEqual(frame.shape, (2, 3, 3))
        self.assertEqual(frame[0, 0].tolist(), [0, 0, 200])  # BGR

    def test_old_header_without_colour_space(self):
        self.assertEqual(adb._decode_raw(self.raw((3, 2, 1))).shape, (2, 3, 3))

    def test_other_pixel_format_is_left_to_png(self):
        self.assertIsNone(adb._decode_raw(self.raw((3, 2, 4, 0))))

    def test_truncated_dump_is_rejected(self):
        self.assertIsNone(adb._decode_raw(self.raw((3, 2, 1, 0))[:-5]))

    def test_devices_listing(self):
        text = 'List of devices attached\n192.168.240.112:5555 device product:lineage_waydroid_x86_64 model:WayDroid_x86_64_Device device:x transport_id:3\nABC unauthorized usb:1-2 transport_id:4\n'
        devs = adb._parse_devices(text)
        self.assertEqual([(d.serial, d.ready, d.model) for d in devs], [('192.168.240.112:5555', True, 'WayDroid x86 64 Device'), ('ABC', False, '')])


class TargetSizeTests(unittest.TestCase):

    def test_tall_phone_keeps_its_short_side(self):
        self.assertEqual(target_16_9((1080, 2400)), (1080, 1920))

    def test_landscape_device_keeps_its_orientation(self):
        self.assertEqual(target_16_9((2400, 1080)), (1920, 1080))

    def test_squarer_tablet_shrinks_the_short_side(self):
        self.assertEqual(target_16_9((1536, 2048)), (1152, 2048))


class DeviceSelectionTests(unittest.TestCase):

    def service(self, devices, pinned = ''):
        selection = WindowSelection(top_class = 'adb', child_class = pinned) if pinned else WindowSelection()
        with patch('app.services.android.window.adb.devices', return_value = devices), patch('app.services.android.window.load_window_selection', return_value = selection):
            return WindowService()

    def test_first_ready_device_is_used(self):
        ws = self.service([adb.AdbDevice('X', 'unauthorized'), adb.AdbDevice('A', 'device'), adb.AdbDevice('B', 'device')])
        self.assertEqual(ws.serial, 'A')
        self.assertTrue(ws.hwnd)

    def test_pinned_device_wins(self):
        self.assertEqual(self.service([adb.AdbDevice('A', 'device'), adb.AdbDevice('B', 'device')], pinned = 'B').serial, 'B')

    def test_no_device(self):
        ws = self.service([adb.AdbDevice('X', 'offline')])
        self.assertFalse(ws.hwnd)
        self.assertIsNone(ws.get_outer_pixel_size())

    def test_failed_capture_drops_the_device_and_size_is_cached(self):
        ws = self.service([adb.AdbDevice('A', 'device')])
        with patch('app.services.android.window.adb.screencap', return_value = np.zeros((1080, 1920, 3), np.uint8)) as cap:
            self.assertEqual(ws.get_outer_pixel_size(), (1920, 1080))
            self.assertEqual(ws.get_outer_pixel_size(), (1920, 1080))
            self.assertEqual(cap.call_count, 1)
        with patch('app.services.android.window.adb.screencap', side_effect = adb.AdbError('gone')):
            self.assertIsNone(ws.screenshot())
        self.assertFalse(ws.hwnd)


class TouchStateTests(unittest.TestCase):

    def setUp(self):
        self.window = Mock(hwnd = 1, serial = 'A')
        self.window.get_outer_pixel_size.return_value = (1920, 1080)
        self.sent = []
        control = Mock()
        control.send.side_effect = lambda payload: self.sent.append(payload) or True
        patcher = patch('app.services.android.input.scrcpy.get_control', return_value = control)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.input = InputService(self.window)

    def actions(self):
        return [(p[0], p[1]) for p in self.sent]

    def test_click_is_down_then_up_at_the_same_point(self):
        self.input.click_at(300, 400)
        self.assertEqual(self.actions(), [(2, 0), (2, 1)])
        self.assertEqual(struct.unpack('>ii', self.sent[0][10:18]), (300, 400))

    def test_stray_mouse_up_and_hover_send_nothing(self):
        self.input.mouse_up(0, 0)
        self.input.move(10, 10)
        self.input.move(10, 10, 1)  # "held" move with no finger down
        self.assertEqual(self.sent, [])

    def test_drag_is_down_moves_up(self):
        self.input.mouse_down(100, 100)
        self.input.human_move(100, 100, 500, 300, duration = 0.05)
        self.input.mouse_up(500, 300)
        actions = [a for (_, a) in self.actions()]
        self.assertEqual(actions[0], 0)
        self.assertEqual(actions[-1], 1)
        self.assertTrue(len(actions) > 3 and set(actions[1:-1]) == {2})
        self.assertEqual(struct.unpack('>ii', self.sent[-2][10:18]), (500, 300))

    def test_coordinates_are_clamped_to_the_screen(self):
        self.input.click_at(5000, -20)
        self.assertEqual(struct.unpack('>ii', self.sent[0][10:18]), (1919, 0))

    def test_scroll_sends_one_message_per_click(self):
        self.input.scroll(960, 540, 3, pause = (0, 0))
        self.input.scroll(960, 540, 1, upward = True, pause = (0, 0))
        self.assertEqual([p[0] for p in self.sent], [3, 3, 3, 3])
        self.assertEqual([struct.unpack('>h', p[15:17])[0] for p in self.sent], [-2048, -2048, -2048, 2048])


@unittest.skipIf(sys.platform == 'win32', 'the stand-in adb is a script with a shebang')
class FakeAdbSessionTests(unittest.TestCase):
    '''The real code paths (subprocess, forward, server start, socket) against tests/fake_adb.py.'''

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        env = patch.dict(os.environ, {'ARESPILOT_ADB': str(FAKE_ADB), 'FAKE_ADB_DIR': self.dir.name})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(scrcpy.close_all)
        sel = patch('app.services.android.window.load_window_selection', return_value = WindowSelection())
        sel.start()
        self.addCleanup(sel.stop)

    def received(self, size):
        path = Path(self.dir.name) / 'control.bin'
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if path.exists() and path.stat().st_size >= size:
                break
            time.sleep(0.02)
        return path.read_bytes() if path.exists() else b''

    def test_capture_click_and_scroll(self):
        ws = WindowService()
        self.assertEqual(ws.serial, 'emulator-5554')
        frame = ws.screenshot()
        self.assertEqual(frame.shape, (1080, 1920, 3))
        self.assertEqual(frame[0, 0].tolist(), [30, 20, 10])
        inp = InputService(ws)
        inp.click_at(640, 360)
        inp.scroll(960, 540, 2, pause = (0, 0))
        data = self.received(32 * 2 + 21 * 2)
        self.assertEqual(len(data), 32 * 2 + 21 * 2)
        self.assertEqual(data[:32], scrcpy.pack_touch(scrcpy.ACTION_DOWN, 640, 360, 1920, 1080))
        self.assertEqual(data[32:64], scrcpy.pack_touch(scrcpy.ACTION_UP, 640, 360, 1920, 1080))
        self.assertEqual(data[64:85], scrcpy.pack_scroll(960, 540, 1920, 1080, -1))
        command = (Path(self.dir.name) / 'server_command').read_text()
        for option in ('video=false', 'audio=false', 'control=true', 'tunnel_forward=true', f' {scrcpy.SERVER_VERSION} '):
            self.assertIn(option, command)

    def test_server_is_restarted_after_it_dies(self):
        ws = WindowService()
        inp = InputService(ws)
        inp.click_at(10, 10)
        self.received(64)
        scrcpy.get_control(ws.serial)._proc.kill()
        scrcpy.get_control(ws.serial)._proc.wait()
        inp.click_at(20, 20)
        self.assertEqual(len(self.received(128)), 128)

    def test_16_9_switch_and_restore(self):
        display = DisplayService()
        self.assertEqual(display.switch_to_16_9(), (True, (1080, 1920), 'ok'))
        self.assertEqual(display.switch_to_16_9(), (True, (1080, 1920), 'already_16_9'))
        self.assertEqual(display.restore(), (True, (1080, 2400), 'ok'))
        self.assertEqual(display.restore()[2], 'nothing_to_restore')


if __name__ == '__main__':
    unittest.main()
