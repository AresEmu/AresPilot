'''"Open game" button: opens Clash of Clans through Google Play Games.'''
import _testenv  # noqa: F401
import os
import tempfile
import unittest
from unittest.mock import Mock, patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QObject, QSettings, Signal
from PySide6.QtWidgets import QApplication
from app.services import game_launcher
from app.services.window import WindowCandidate, WindowService
from app.utils.window_settings_store import WindowSelection
from app.ui.qt.pages import run as run_page


class LaunchTests(unittest.TestCase):

    def test_opens_the_shortcut_address(self):
        with patch.object(game_launcher.os, 'startfile') as startfile:
            self.assertTrue(game_launcher.launch_game())
        startfile.assert_called_once_with('googleplaygames://launch/?id=com.supercell.clashofclans&lid=1&pid=1')

    def test_windows_refusal_is_reported(self):
        with patch.object(game_launcher.os, 'startfile', side_effect = OSError('no handler')):
            self.assertFalse(game_launcher.launch_game())

    def test_exe_dll_folder_is_not_inherited_and_comes_back(self):
        kernel32 = game_launcher.ctypes.windll.kernel32
        buf = game_launcher.ctypes.create_unicode_buffer(1024)

        def current():
            return buf.value if kernel32.GetDllDirectoryW(len(buf), buf) else ''

        folder = tempfile.gettempdir()
        seen = []
        kernel32.SetDllDirectoryW(folder)
        try:
            with patch.object(game_launcher.os, 'startfile', side_effect = lambda _url: seen.append(current())):
                game_launcher.launch_game()
            self.assertEqual(seen, [''])
            self.assertEqual(current(), folder)
        finally:
            kernel32.SetDllDirectoryW(None)

    def test_missing_play_games(self):
        with patch.object(game_launcher.winreg, 'OpenKey', side_effect = FileNotFoundError):
            self.assertFalse(game_launcher.is_play_games_installed())


class FindGameWindowTests(unittest.TestCase):

    def find(self, *candidates):
        service = WindowService.__new__(WindowService)
        service.window_name = 'Clash of Clans'
        service.enumerate_windows = lambda: list(candidates)
        return service.find_game_top_hwnd()

    def test_window_picked_in_settings_comes_first(self):
        picked = WindowCandidate(top_hwnd = 4, title = 'My game', top_class = 'W', child_hwnd = 40, child_class = 'CROSVM_1')
        game = WindowCandidate(top_hwnd = 3, title = 'Clash of Clans', child_hwnd = 30, child_class = 'CROSVM_1')
        with patch('app.services.window.load_window_selection', return_value = WindowSelection('my game', 'W', 'CROSVM_1')):
            self.assertEqual(self.find(game, picked), 4)
            self.assertEqual(self.find(game), 3)  # the picked one is closed
        with patch('app.services.window.load_window_selection', return_value = None):  # unreadable file
            self.assertEqual(self.find(game, picked), 3)

    @patch('app.services.window.load_window_selection', Mock(return_value = WindowSelection()))
    def test_only_the_game_itself(self):
        browser = WindowCandidate(top_hwnd = 1, title = 'Clash of Clans - Chrome')
        other = WindowCandidate(top_hwnd = 2, title = 'Another game', child_hwnd = 20, child_class = 'CROSVM_1')
        game = WindowCandidate(top_hwnd = 3, title = 'Clash of Clans - x', child_hwnd = 30, child_class = 'CROSVM_1')
        self.assertEqual(self.find(browser, other), 0)
        self.assertEqual(self.find(browser, other, game), 3)


class FakeController(QObject):
    statusChanged = Signal(str, bool)
    botStarted = Signal()
    botFinished = Signal(object)
    runningChanged = Signal(bool)
    stateChanged = Signal(dict)
    lootChanged = Signal(int, int, int, float)
    runSummary = Signal(dict)

    def __init__(self):
        super().__init__()
        self.hwnd = 0
        self.stop = Mock()

    def is_running(self):
        return False

    def game_window(self):
        return self.hwnd


class OpenGameButtonTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ini = os.path.join(folder.name, 'ui.ini')
        # Never the user's real settings.
        self.enterContext(patch.object(run_page, 'QSettings', lambda *_a: QSettings(ini, QSettings.Format.IniFormat)))
        self.launcher = self.enterContext(patch.object(run_page, 'game_launcher'))
        self.show_error = self.enterContext(patch.object(run_page, 'show_error'))
        self.controller = FakeController()
        self.status = []
        self.controller.statusChanged.connect(lambda msg, warning: self.status.append((msg, warning)))
        self.page = run_page.RunPage(self.controller, Mock())
        self.addCleanup(self.page.deleteLater)
        self.addCleanup(self.page._game_timer.stop)
        self.button = self.page._btn_open_game

    def test_opens_then_comes_back_when_the_window_shows(self):
        self.button.click()
        self.launcher.launch_game.assert_called_once_with()
        self.assertFalse(self.button.isEnabled())
        self.assertTrue(self.page._game_timer.isActive())
        self.page._check_game_opened()
        self.assertFalse(self.button.isEnabled())
        self.controller.hwnd = 42
        self.page._check_game_opened()
        self.assertTrue(self.button.isEnabled())
        self.assertEqual(self.button.text(), 'Open game')
        self.assertFalse(self.page._game_timer.isActive())
        self.assertEqual(self.status[-1], ('Clash of Clans is open', False))

    def test_already_open_comes_to_the_front(self):
        self.controller.hwnd = 42
        self.button.click()
        self.launcher.bring_to_front.assert_called_once_with(42)
        self.launcher.launch_game.assert_not_called()
        self.assertTrue(self.button.isEnabled())

    def test_gives_up_with_a_warning(self):
        self.button.click()
        for _ in range(run_page._GAME_POLL_TRIES):
            self.page._check_game_opened()
        self.assertTrue(self.button.isEnabled())
        self.assertFalse(self.page._game_timer.isActive())
        self.assertTrue(self.status[-1][1])

    def test_no_play_games(self):
        self.launcher.is_play_games_installed.return_value = False
        self.button.click()
        self.launcher.launch_game.assert_not_called()
        self.show_error.assert_called_once()
        self.assertTrue(self.button.isEnabled())

    def test_refused_by_windows(self):
        self.launcher.launch_game.return_value = False
        self.button.click()
        self.show_error.assert_called_once()
        self.assertTrue(self.button.isEnabled())
        self.assertFalse(self.page._game_timer.isActive())


if __name__ == '__main__':
    unittest.main()
