"""A minimal RFB (VNC) client for VMware's built-in server: it connects
without a password and sends pointer and key events. Nothing else of the
protocol is used, and framebuffer updates are never requested."""
import socket
import struct
import time


class Vnc:
    def __init__(self, port, timeout=30):
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.socket = socket.create_connection(("127.0.0.1", port), timeout=5)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.5)
        version = self.read(12)
        assert version.startswith(b"RFB 003."), version
        self.socket.sendall(b"RFB 003.008\n")
        count = self.read(1)[0]
        types = self.read(count) if count else b""
        assert 1 in types, f"the server wants authentication: {list(types)}"
        self.socket.sendall(bytes([1]))
        assert struct.unpack(">I", self.read(4))[0] == 0, "security handshake failed"
        self.socket.sendall(bytes([1]))  # share the display
        width, height = struct.unpack(">HH", self.read(4))
        self.read(16)
        self.read(struct.unpack(">I", self.read(4))[0])
        self.size = (width, height)

    def read(self, n):
        data = b""
        while len(data) < n:
            part = self.socket.recv(n - len(data))
            assert part, "the VNC server closed the connection"
            data += part
        return data

    def pointer(self, x, y, buttons=0):
        # RFB masks: 1 left, 2 middle, 4 right.
        mask = (buttons & 1) | (4 if buttons & 2 else 0) | (2 if buttons & 4 else 0)
        self.socket.sendall(struct.pack(">BBHH", 5, mask, x, y))

    def key(self, keysym):
        for down in (1, 0):
            self.socket.sendall(struct.pack(">BBxxI", 4, down, keysym))

    def close(self):
        self.socket.close()
