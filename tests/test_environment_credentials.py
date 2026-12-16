"""Environment renames keep database and backend credential references usable."""

import unittest
from unittest.mock import patch

import pywintypes
import win32cred

from toolkit.api import copy_environment_credentials
from toolkit.database import _credential_target as database_target
from toolkit.tournament import _credential_target as backend_target


class EnvironmentCredentialTests(unittest.TestCase):
    def test_copies_both_credentials_without_returning_secrets(self):
        existing = {
            database_target("0:Dev"): {"CredentialBlob": b"db secret"},
            backend_target("0:Dev"): {"CredentialBlob": b"admin secret"},
        }
        written = []

        with patch.object(win32cred, "CredRead", side_effect=lambda target, *_: existing[target]), \
                patch.object(win32cred, "CredWrite", side_effect=lambda item, _: written.append(item)):
            result = copy_environment_credentials({"source": "0:Dev", "target": "0:New"})

        self.assertEqual(result, {"database": True, "backend": True})
        self.assertEqual([item["TargetName"] for item in written],
                         [database_target("0:New"), backend_target("0:New")])
        self.assertEqual([item["CredentialBlob"] for item in written], [b"db secret", b"admin secret"])

    def test_missing_credentials_are_reported(self):
        with patch.object(win32cred, "CredRead", side_effect=pywintypes.error(1168, "CredRead", "Not found")):
            self.assertEqual(copy_environment_credentials({"source": "0:Dev", "target": "0:New"}),
                             {"database": False, "backend": False})


if __name__ == "__main__":
    unittest.main()
