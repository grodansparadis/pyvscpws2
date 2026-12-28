# FILE: _wsbase.py
#
# Websocket client base shared by pyvscpws1 and pyvscpws2. The same file is in
# both packages. Keep the copies equal.
#
# This file is part of the VSCP (https://www.vscp.org)
#
# The MIT License (MIT)
#
# Copyright (c) 2000-2026 Ake Hedman, Grodans Paradis AB <info@grodansparadis.com>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Connection, authentication and command handling for the VSCP websocket
protocols ws1 and ws2.

The server sends a challenge (AUTH0) with a session id (sid) when a client
connects. The client answers with AUTH: the sid and "username:password"
encrypted with AES-CBC, the shared vscpkey as key and the sid as IV, zero
padded to whole blocks. After a successful AUTH the client sends OPEN to
start getting events.
"""

import collections
import logging
import queue
import re
import threading
import time

from . import _common

log = logging.getLogger(__name__)

MAX_QUEUED_EVENTS = 2000

ERROR_CODES = {
    0: "No error",
    1: "Syntax error",
    2: "Unknown command",
    3: "Transmit buffer full",
    4: "Problem allocating memory",
    5: "Not authorized",
    6: "Not authorized to send events",
    7: "Not allowed to do that",
    8: "Parse error, invalid format",
    9: "Unknown message type",
}

# Reply names a command can get
REPLY_ALIASES = {
    "NOOP": ("NOOP",),
    "CHALLENGE": ("CHALLENGE", "AUTH0"),
    "AUTH": ("AUTH", "AUTH1"),
    "OPEN": ("OPEN",),
    "CLOSE": ("CLOSE",),
    "SETFILTER": ("SETFILTER", "SF"),
    "SF": ("SF", "SETFILTER"),
    "CLRQUEUE": ("CLRQUEUE", "CLRQ"),
    "CLRQ": ("CLRQ", "CLRQUEUE"),
    "VERSION": ("VERSION", "VER"),
    "VER": ("VER", "VERSION"),
    "COPYRIGHT": ("COPYRIGHT",),
    "EVENT": ("EVENT",),
}


class WsError(Exception):
    """A command failed (negative reply), timed out or the connection failed.

    ``code`` is the error code of a negative reply (None otherwise).
    """

    def __init__(self, message, command=None, code=None):
        super(WsError, self).__init__(message)
        self.command = command
        self.code = code


def encrypt_credentials(username, password, key, sid):
    """Return the AUTH crypto string (upper case hex).

    ``key`` is the shared vscpkey (hex string or bytes, 16 bytes for
    vscpl2drv-websocksrv) and ``sid`` the session id from the challenge.
    """
    try:
        from Crypto.Cipher import AES
    except ImportError:  # pragma: no cover
        raise WsError("Authentication needs the pycryptodome package")
    if isinstance(key, str):
        key = bytes.fromhex(key.strip())
    key = bytes(key)
    if len(key) not in (16, 24, 32):
        raise WsError("The vscpkey must be 16, 24 or 32 bytes (32, 48 or 64 hex digits)")
    iv = bytes.fromhex(sid)
    if len(iv) != 16:
        raise WsError("The session id must be 16 bytes")
    credentials = (username + ":" + password).encode("utf-8")
    credentials += b"\x00" * (-len(credentials) % 16)
    return AES.new(key, AES.MODE_CBC, iv=iv).encrypt(credentials).hex().upper()


_ISO = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})(\.\d+)?\s*(Z|[+-]00:?00)?\s*$")


def parse_iso_seconds(text):
    """Seconds since the epoch for an ISO 8601 UTC date/time, or None."""
    import calendar
    match = _ISO.match(text or "")
    if not match:
        return None
    parts = [int(match.group(i)) for i in range(1, 7)]
    return calendar.timegm(tuple(parts) + (0, 0, 0))


def iso_from_ns(timestamp_ns):
    """ISO 8601 UTC with nanoseconds, as vscp_getDateStringFromEvent()."""
    seconds, nanos = divmod(int(timestamp_ns), 1000000000)
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(seconds)) + ".{:09d}Z".format(nanos)


class Reply(object):
    """A positive or negative reply."""

    def __init__(self, ok, command, payload=None, code=None, message=None):
        self.ok = ok
        self.command = command
        self.payload = payload
        self.code = code
        self.message = message


class WsClient(object):
    """Base class of Ws1Client and Ws2Client."""

    _default_url = "ws://localhost:8884/ws1"

    def __init__(self, url=None, username="admin", password="secret", key=None,
                 timeout=5.0, sslopt=None, open_channel=True, filter=None, **connect_options):
        self.url = url or self._default_url
        self.username = username
        self.password = password
        self.key = key
        self.timeout = timeout
        self.sslopt = sslopt
        self.open_channel = open_channel
        self.filter = filter
        self.connect_options = connect_options
        self.on_event = None
        self.user = None
        self.sid = None
        self.dropped = 0
        self._ws = None
        self._thread = None
        self._replies = queue.Queue()
        self._events = collections.deque()
        self._ready = threading.Condition()
        self._command_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._connected = False

    # -- to be provided by ws1/ws2 ----------------------------------------

    def _dispatch(self, message):  # pragma: no cover
        raise NotImplementedError

    def _command_message(self, command, args):  # pragma: no cover
        raise NotImplementedError

    def _event_message(self, event):  # pragma: no cover
        raise NotImplementedError

    def _filter_args(self, flt):  # pragma: no cover
        raise NotImplementedError

    # -- connection --------------------------------------------------------

    def connect(self):
        """Connect, authenticate and (with open_channel) open the channel.

        Returns the user information from the server (a dict, may be empty).
        """
        try:
            import websocket
        except ImportError:  # pragma: no cover
            raise WsError("The websocket-client package is needed")
        if self._ws is not None:
            return self.user
        options = dict(self.connect_options)
        if self.sslopt is not None:
            options["sslopt"] = self.sslopt
        try:
            self._ws = websocket.create_connection(self.url, timeout=self.timeout, **options)
        except Exception as error:
            raise WsError("Cannot connect to {}: {}".format(self.url, error))
        self._ws.settimeout(None)
        self._replies = queue.Queue()
        self._connected = True
        self._thread = threading.Thread(target=self._reader, name="vscp-ws", daemon=True)
        self._thread.start()
        try:
            challenge = self._wait_reply(("AUTH0",), self.timeout)
            if not challenge.ok:
                raise WsError("No challenge from the server", "AUTH0", challenge.code)
            self.sid = challenge.payload
            self.user = self.authenticate(self.sid)
            if self.filter is not None:
                self.set_filter(self.filter)
            if self.open_channel:
                self.open()
        except Exception:
            self.disconnect()
            raise
        return self.user

    def disconnect(self):
        """Close the connection."""
        self._connected = False
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:  # noqa: B902
                pass
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(2)

    def is_connected(self):
        return self._connected and self._ws is not None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.disconnect()

    def _reader(self):
        while self._connected:
            try:
                message = self._ws.recv()
            except Exception as error:  # noqa: B902 - closed or broken connection
                if self._connected:
                    log.info("Websocket closed: %s", error)
                break
            if isinstance(message, bytes):
                message = message.decode("utf-8", "replace")
            if not message:
                continue
            try:
                self._dispatch(message)
            except Exception:  # noqa: B902 - a bad message must not stop reading
                log.exception("Cannot handle message %r", message)
        self._connected = False
        self._replies.put(None)

    def _send_text(self, text):
        if not self.is_connected():
            raise WsError("Not connected")
        with self._send_lock:
            try:
                self._ws.send(text)
            except Exception as error:
                raise WsError("Send failed: {}".format(error))

    # -- replies and events ------------------------------------------------

    def _wait_reply(self, names, timeout):
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise WsError("Timeout waiting for {}".format(names[0]), names[0])
            try:
                reply = self._replies.get(timeout=remaining)
            except queue.Empty:
                continue
            if reply is None:
                raise WsError("Connection closed", names[0])
            if reply.command is None or reply.command.upper() in names:
                return reply
            log.debug("Ignored reply to %s", reply.command)

    def _put_reply(self, reply):
        self._replies.put(reply)

    def _put_event(self, event):
        callback = self.on_event
        if callback is not None:
            try:
                callback(event)
            except Exception:  # noqa: B902 - a callback must not stop reading
                log.exception("Event callback failed")
            return
        with self._ready:
            if len(self._events) >= MAX_QUEUED_EVENTS:
                self.dropped += 1
                log.warning("Event queue full (%d events), event dropped", MAX_QUEUED_EVENTS)
                return
            self._events.append(event)
            self._ready.notify()

    def command(self, command, args=None, timeout=None):
        """Send a command and return its positive reply (a Reply).

        Raises WsError on a negative reply or when no reply comes in time.
        """
        command = command.upper()
        names = REPLY_ALIASES.get(command, (command,))
        with self._command_lock:
            while True:  # Drop replies nobody waits for
                try:
                    if self._replies.get_nowait() is None:
                        self._replies.put(None)
                        break
                except queue.Empty:
                    break
            self._send_text(self._command_message(command, args))
            reply = self._wait_reply(names, timeout)
        if not reply.ok:
            raise WsError("{} failed: {} {}".format(command, reply.code, reply.message or ""),
                          command, reply.code)
        return reply

    # -- commands ----------------------------------------------------------

    def authenticate(self, sid=None):
        """Send AUTH for the session id (default: the last challenge)."""
        sid = sid or self.sid
        if self.key is None:
            raise WsError("A vscpkey is needed to authenticate")
        crypto = encrypt_credentials(self.username, self.password, self.key, sid)
        reply = self.command("AUTH", {"iv": sid, "crypto": crypto})
        return reply.payload or {}

    def challenge(self):
        """Ask for a new session id (CHALLENGE). Returns the sid."""
        self.sid = self.command("CHALLENGE").payload
        return self.sid

    def noop(self):
        self.command("NOOP")

    def open(self):
        """Start getting events (OPEN)."""
        self.command("OPEN")

    def close(self):
        """Stop getting events (CLOSE). The server keeps queueing them."""
        self.command("CLOSE")

    def clear_queue(self):
        """Clear the server's queue for this client (CLRQUEUE) and the local one."""
        self.command("CLRQUEUE")
        self.clear()

    def set_filter(self, flt):
        """Set the server side filter (vscp.vscpEventFilter or dict)."""
        if isinstance(flt, dict):
            flt = _common.make_filter(flt)
        self.command("SETFILTER", self._filter_args(flt))

    def version(self):
        """Return the protocol version string of the server."""
        return self.command("VERSION").payload

    def copyright(self):
        return self.command("COPYRIGHT").payload

    def send(self, event, timeout=None):
        """Send a vscp.vscpEventEx and wait for the server to accept it."""
        with self._command_lock:
            self._send_text(self._event_message(event))
            reply = self._wait_reply(("EVENT",), timeout)
        if not reply.ok:
            raise WsError("Event not accepted: {} {}".format(reply.code, reply.message or ""),
                          "EVENT", reply.code)

    def receive(self, timeout=None):
        """Return the next received event, or None if none came in time.

        ``timeout`` is in seconds; None waits forever, 0 does not wait.
        Events go to ``on_event`` instead when it is set.
        """
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._ready:
            while not self._events:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return None
                self._ready.wait(remaining)
            return self._events.popleft()

    def count(self):
        """Number of received events waiting in the local queue."""
        with self._ready:
            return len(self._events)

    def clear(self):
        """Remove all received events from the local queue."""
        with self._ready:
            self._events.clear()
