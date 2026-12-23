import os
import socket
import sys
import threading
import unittest
from urllib.request import ProxyHandler, build_opener

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import socks
from init import SocksiPyHandler

HOST = "game.invalid"


class ProxyTest(unittest.TestCase):
    """Opens a page through a small proxy running on this computer."""

    def fetch(self, proxy_type, handshake, username=None, password=None):
        """
        Posts a form through a proxy and returns the request the proxy received.
        `handshake` is a list of tuples (bytes expected from the client, bytes to answer)
        """
        server = socket.create_server(("127.0.0.1", 0))
        server.settimeout(5)
        received = []

        def serve():
            with server, server.accept()[0] as conn:
                conn.settimeout(5)
                stream = conn.makefile("rb")
                for expected, answer in handshake:
                    received.append(stream.read(len(expected)))
                    conn.sendall(answer)
                request = b""
                while not request.endswith(b"a=1"):
                    data = stream.read(1)
                    if not data:
                        break
                    request += data
                received.append(request)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nhi")

        thread = threading.Thread(target=serve)
        thread.start()
        handler = SocksiPyHandler(proxy_type, "127.0.0.1", server.getsockname()[1], True, username, password)
        try:
            opener = build_opener(ProxyHandler({}), handler)
            self.assertEqual(opener.open("http://%s/page" % HOST, b"a=1", timeout=5.0).read(), b"hi")
        finally:
            thread.join()
        self.assertEqual(received[:-1], [expected for expected, answer in handshake])
        return received[-1]

    def test_socks5_with_password(self):
        name = HOST.encode()
        request = self.fetch(socks.PROXY_TYPE_SOCKS5, [
            (b"\x05\x02\x00\x02", b"\x05\x02"),
            (b"\x01\x04user\x04pass", b"\x01\x00"),
            (b"\x05\x01\x00\x03" + bytes([len(name)]) + name + b"\x00\x50",
             b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50"),
        ], "user", "pass")
        self.assertTrue(request.startswith(b"POST /page HTTP/1.1\r\n"))

    def test_socks5_refusing_every_method(self):
        with self.assertRaises(Exception) as caught:
            self.fetch(socks.PROXY_TYPE_SOCKS5, [(b"\x05\x01\x00", b"\x05\xff")])
        self.assertIn("all offered authentication methods were rejected", str(caught.exception))

    def test_socks4(self):
        self.fetch(socks.PROXY_TYPE_SOCKS4, [
            (b"\x04\x01\x00\x50\x00\x00\x00\x01user\x00" + HOST.encode() + b"\x00",
             b"\x00\x5a\x00\x50\x7f\x00\x00\x01"),
        ], "user")

    def test_http_without_tunnel(self):
        request = self.fetch(socks.PROXY_TYPE_HTTP_NO_TUNNEL, [], "user", "pass")
        self.assertTrue(request.startswith(b"POST http://game.invalid/page HTTP/1.1\r\n"))
        self.assertIn(b"Proxy-Authorization: Basic dXNlcjpwYXNz\r\n", request)

    def test_http_tunnel(self):
        connect = b"CONNECT game.invalid:80 HTTP/1.1\r\nHost: game.invalid\r\n\r\n"
        self.fetch(socks.PROXY_TYPE_HTTP, [(connect, b"HTTP/1.1 200 OK\r\n\r\n")])


if __name__ == "__main__":
    unittest.main()
