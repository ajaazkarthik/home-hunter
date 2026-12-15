"""brave_page.preflight: stop fast with a clear reason when macOS blocks or Brave stalls (14 Dec 2026)."""
import subprocess, unittest
from unittest import mock
from twice_weekly import brave_page as b


def _proc(rc, err=''):
    return subprocess.CompletedProcess([], rc, stdout='2' if rc == 0 else '', stderr=err)


class Preflight(unittest.TestCase):
    def setUp(self):
        b._PREFLIGHT_OK = False

    def run_with(self, results):
        calls = iter(results)
        def fake(args, **kw):
            if args[0] == '/usr/bin/pgrep':
                return _proc(0)
            r = next(calls)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(b.subprocess, 'run', side_effect=fake), mock.patch('time.sleep'):
            return b.preflight()

    def test_ok(self):
        self.assertEqual(self.run_with([_proc(0)]), 'OK')

    def test_denied_names_the_setting(self):
        with self.assertRaises(RuntimeError) as c:
            self.run_with([_proc(1, 'Not authorized to send Apple events (-1743)')])
        self.assertIn('BRAVE_AUTOMATION_NOT_ALLOWED', str(c.exception))
        self.assertIn('Automation', str(c.exception))

    def test_prompt_timeout_retries_once_then_stops(self):
        with self.assertRaises(RuntimeError) as c:
            self.run_with([_proc(1, 'AppleEvent timed out. (-1712)'),
                           subprocess.TimeoutExpired('osascript', 25)])
        self.assertIn('BRAVE_NOT_ANSWERING', str(c.exception))

    def test_busy_then_ok(self):
        self.assertEqual(self.run_with([_proc(1, 'AppleEvent timed out. (-1712)'), _proc(0)]), 'OK')

    def test_not_running(self):
        with mock.patch.object(b.subprocess, 'run', return_value=_proc(1)):
            self.assertEqual(b.preflight(), 'NOT_RUNNING')


if __name__ == '__main__':
    unittest.main()


class SavedCollection(unittest.TestCase):
    def test_saved_list_is_the_collection_not_the_landing_page(self):
        # the bare /collections/ landing page has a planner and no property cards (14 Dec 2026)
        self.assertTrue(b.SAVED_COLLECTION.startswith(b.COLLECTIONS))
        self.assertNotEqual(b.SAVED_COLLECTION.rstrip('/'), b.COLLECTIONS.rstrip('/'))
        self.assertIn('tabURLs', b.GO_SAVED)
