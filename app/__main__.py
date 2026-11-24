"""
Launcher for normal (non-development) runs:  python -m app

With HOST set to a loopback address it listens on 127.0.0.1 and on ::1, so
that http://localhost:PORT answers at once on Windows, where localhost
resolves to ::1 first. With any other HOST it binds that address only.
For development with auto-reload use:  archimateapi.bat run
"""

from __future__ import annotations

import logging
import socket
import sys

import uvicorn

from app.config import settings
from app.context import CallerFilter

logger = logging.getLogger("app.launcher")

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class _Server(uvicorn.Server):
    """MU-14 (3.17.0): Ctrl+C ends the open event streams too; uvicorn would wait for them otherwise."""

    def handle_exit(self, sig, frame) -> None:
        from app.services.events import hub

        hub.close()
        super().handle_exit(sig, frame)


def _bound_socket(family: socket.AddressFamily, host: str, port: int) -> socket.socket:
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            # Binding "::" alone would not do: Windows sockets default to
            # IPv6-only, so IPv4 clients would be refused. Hence two sockets.
            sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        sock.bind((host, port))
    except OSError:
        sock.close()
        raise
    return sock


def loopback_sockets(port: int) -> list[socket.socket]:
    """Sockets on 127.0.0.1 and ::1, same port. IPv6 is left out if unavailable."""
    ipv4 = _bound_socket(socket.AF_INET, "127.0.0.1", port)
    sockets = [ipv4]
    try:
        # With port 0 the system picks one; IPv6 must then use the same.
        sockets.append(_bound_socket(socket.AF_INET6, "::1", ipv4.getsockname()[1]))
    except OSError as exc:
        logger.warning("Cannot listen on [::1] (%s); continuing with 127.0.0.1 only.", exc)
    return sockets


def main() -> None:
    # MU-24 (3.11.0): every line names the user and the request it belongs to, when there is one.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s%(caller)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(CallerFilter())
    # BL-54 (3.13.1): requests run in threads that take turns at the interpreter. A thread that hands over
    # to SQLite for each row it reads waits for its turn every time, by default up to 5 ms; with 1 ms the load
    # test (10 readers, 5 writers) served 18 % more requests, and each faster.
    sys.setswitchinterval(0.001)
    # The API logs each request itself, with the user (REQUEST_LOG); uvicorn's own line would repeat it.
    access_log = not settings.request_log
    if settings.host in _LOOPBACK_HOSTS:
        config = uvicorn.Config("app.main:app", log_level="info", access_log=access_log, timeout_graceful_shutdown=5)
        try:
            _Server(config).run(sockets=loopback_sockets(settings.port))
        except KeyboardInterrupt:
            # Ctrl+C: the server has already shut down cleanly; uvicorn.run() swallows this too
            pass
    else:
        config = uvicorn.Config("app.main:app", host=settings.host, port=settings.port, log_level="info",
                                access_log=access_log, timeout_graceful_shutdown=5)
        try:
            _Server(config).run()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
