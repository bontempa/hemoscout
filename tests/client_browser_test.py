"""Exercise the native dashboard in Chromium using only the existing fake Arr."""
import os
from pathlib import Path
import subprocess
import sys
import unittest

from web_test import Web


class BrowserFixture(unittest.TestCase):
    binary = None

    def test_dashboard(self):
        # Use the raw HTTP test's local fixture without selecting its other tests.
        fixture = Web()
        fixture.binary = self.binary
        try:
            fixture.setUp()
            with fixture.serving(extra="web_settings = yes\n"):
                env = dict(os.environ, SCOUT_FIXTURE_URL=f"http://{fixture.host}/",
                           SCOUT_FIXTURE_TOKEN=fixture.token, SCOUT_FIXTURE_KEY=fixture.credential,
                           SCOUT_FIXTURE_APP=fixture.url + "/sonarr")
                subprocess.run(["node", Path(__file__).with_name("client_browser.cjs")],
                               env=env, check=True, timeout=60)
        finally:
            fixture.doCleanups()


if __name__ == "__main__":
    binary, = sys.argv[1:]
    BrowserFixture.binary = str(Path(binary).resolve(strict=True))
    unittest.main(argv=[sys.argv[0], "BrowserFixture.test_dashboard"])
