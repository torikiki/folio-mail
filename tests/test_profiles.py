"""Desktop preparation checks. Never open the user's profile."""
import http.client
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
import folio


class Profiles(unittest.TestCase):
    def test_explicit_opt_in(self):
        with patch.object(folio, 'run') as launch:
            folio.main([])
            launch.assert_called_once_with(test_profile=False)
            launch.reset_mock()
            folio.main(['--test-profile'])
            launch.assert_called_once_with(test_profile=True)

    def test_windows_profile_locations(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(folio, 'os') as system:
                system.name = 'nt'
                system.environ = {'LOCALAPPDATA': tmp}
                self.assertEqual(folio.profile_directory(), Path(tmp) / 'Folio')
                self.assertEqual(folio.profile_directory(True), Path(tmp) / 'Folio-Test')

    def test_reject_same_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(folio, 'profile_directory', return_value=Path(tmp)):
                with self.assertRaises(RuntimeError):
                    folio.run(test_profile=True)
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_visible_test_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            for test_mode in (True, False):
                directory = Path(tmp) / ('test' if test_mode else 'regular')
                server = folio.create(directory, test_profile=test_mode)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                client = http.client.HTTPConnection(server.addr, timeout=5)
                try:
                    client.request('GET', '/')
                    response = client.getresponse()
                    self.assertEqual(response.status, 200)
                    page = response.read()
                    self.assertEqual(b'Folio TEST' in page, test_mode)
                    self.assertEqual(b'<title>TEST | Folio' in page, test_mode)
                    self.assertTrue((directory / 'mail.db').is_file())
                finally:
                    client.close()
                    server.shutdown()
                    thread.join()
                    server.server_close()
