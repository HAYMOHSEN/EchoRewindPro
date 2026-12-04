"""One running copy per user. A second launch hands its request to the first one
(show the window, or open Rewind) and exits."""

from __future__ import annotations

import getpass
import hashlib
import logging

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger(__name__)


def _server_name() -> str:
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "EchoRewindPro-" + hashlib.sha1(user.encode("utf-8", "ignore")).hexdigest()[:12]


class SingleInstance(QObject):
    message = Signal(str)

    def __init__(self):
        super().__init__()
        self._name = _server_name()
        self._server: QLocalServer | None = None

    def send_to_running(self, command: str, timeout_ms: int = 800) -> bool:
        """True if another instance received ``command`` (so this one should exit)."""
        sock = QLocalSocket()
        sock.connectToServer(self._name)
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(command.encode("utf-8") + b"\n")
        sock.flush()
        sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            sock.waitForDisconnected(timeout_ms)
        # Keep the socket until Qt has finished with it (it is reclaimed on exit).
        self._last_socket = sock
        return True

    def listen(self) -> bool:
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        if not server.listen(self._name):
            # Stale name left by a crash: remove it and try once more.
            QLocalServer.removeServer(self._name)
            if not server.listen(self._name):
                log.warning("Single-instance server could not listen: %s", server.errorString())
                return False
        server.newConnection.connect(self._on_connection)
        self._server = server
        return True

    def _on_connection(self) -> None:
        while self._server is not None and self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock: QLocalSocket) -> None:
        data = bytes(sock.readAll()).decode("utf-8", "ignore")
        for line in data.splitlines():
            cmd = line.strip()
            if cmd in ("show", "rewind", "background"):
                self.message.emit(cmd)
