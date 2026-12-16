import unittest
from wsgiref.simple_server import make_server

from server import LocalServer, application


class ServerBindingTests(unittest.TestCase):
    def test_second_server_cannot_share_port(self):
        with make_server("127.0.0.1", 0, application, server_class=LocalServer) as first:
            with self.assertRaises(OSError):
                with make_server("127.0.0.1", first.server_port, application,
                                 server_class=LocalServer):
                    pass


if __name__ == "__main__":
    unittest.main()
