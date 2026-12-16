import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import paramiko

from toolkit.ssh_client import connect


TARGET = {"host": "example.test", "port": 22, "user": "root",
          "auth_type": "password", "id": "connection-id"}


class SshConnectionTests(unittest.TestCase):
    def test_banner_failure_is_retried_with_fresh_client(self):
        first, second = MagicMock(), MagicMock()
        first.connect.side_effect = paramiko.SSHException("Error reading SSH protocol banner")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "known_hosts"
            path.touch()
            with patch("toolkit.ssh_client._known_hosts_path", return_value=path), \
                 patch("toolkit.ssh_client._read_credential", return_value="secret"), \
                 patch("toolkit.ssh_client.paramiko.SSHClient", side_effect=[first, second]), \
                 patch("toolkit.ssh_client.time.sleep") as sleep:
                self.assertIs(connect(TARGET), second)
        first.close.assert_called_once()
        second.close.assert_not_called()
        self.assertEqual(sleep.call_count, 1)
        first.load_system_host_keys.assert_not_called()
        self.assertIsInstance(second.set_missing_host_key_policy.call_args.args[0], paramiko.AutoAddPolicy)
        self.assertEqual(second.connect.call_args.kwargs["banner_timeout"], 15)

    def test_changed_host_key_is_refreshed_automatically(self):
        old_key = paramiko.RSAKey.generate(1024)
        new_key = paramiko.RSAKey.generate(1024)
        first, second = MagicMock(), MagicMock()
        first.connect.side_effect = paramiko.BadHostKeyException("example.test", new_key, old_key)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "known_hosts"
            keys = paramiko.HostKeys()
            keys.add("example.test", old_key.get_name(), old_key)
            keys.save(str(path))
            with patch("toolkit.ssh_client._known_hosts_path", return_value=path), \
                 patch("toolkit.ssh_client._read_credential", return_value="secret"), \
                 patch("toolkit.ssh_client.paramiko.SSHClient", side_effect=[first, second]), \
                 patch("toolkit.ssh_client.time.sleep"):
                self.assertIs(connect(TARGET), second)
            stored = paramiko.HostKeys()
            stored.load(str(path))
            self.assertIsNone(stored.lookup("example.test"))
        first.close.assert_called_once()

    def test_authentication_failure_is_not_retried(self):
        client = MagicMock()
        client.connect.side_effect = paramiko.AuthenticationException("bad key")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "known_hosts"
            path.touch()
            with patch("toolkit.ssh_client._known_hosts_path", return_value=path), \
                 patch("toolkit.ssh_client._read_credential", return_value="secret"), \
                 patch("toolkit.ssh_client.paramiko.SSHClient", return_value=client) as factory:
                with self.assertRaisesRegex(ValueError, "认证失败"):
                    connect(TARGET)
        factory.assert_called_once()
        client.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
