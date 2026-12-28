# FILE: ws2.py
#
# VSCP websocket ws2 (JSON protocol) client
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

"""VSCP websocket ws2, the JSON protocol.

Messages::

    {"type": "CMD", "command": "...", "args": {...} or null}       command
    {"type": "+", "command": "...", "args": ...}                   positive reply
    {"type": "-", "command": "...", "errcode": n, "errstr": "..."} negative reply
    {"type": "EVENT", "event": {...}}                              event

Events are written as vscp_convertEventToJSON() in the vscp repository does::

    {"head": 352, "obid": 0, "datetime": "2026-12-28T12:00:00.123456789Z",
     "timestamp_ns": "0x188...", "class": 10, "type": 6,
     "guid": "FF:...:00", "data": [137, 2, 0, 230], "note": ""}

Received events may also use the older keys vscpHead, vscpObId,
vscpDateTime, vscpTimeStamp, vscpClass, vscpType, vscpGuid and vscpData.
"""

import json
import logging
import time

from . import _common
from ._wsbase import Reply, WsClient, WsError, iso_from_ns, parse_iso_seconds

log = logging.getLogger(__name__)

_NS = 1000000000


def event_to_dict(event, note=""):
    """Return the ws2 event object for a vscp.vscpEventEx."""
    timestamp_ns = _common.event_timestamp_ns(event)
    return {
        "head": (int(event.head) & ~_common.FRAME_VERSION_MASK & 0xFFFF) | _common.FRAME_VERSION_UNIX_NS,
        "obid": int(event.obid),
        "datetime": iso_from_ns(timestamp_ns),
        "timestamp_ns": "0x{:016x}".format(timestamp_ns),
        "class": int(event.vscpclass),
        "type": int(event.vscptype),
        "guid": _common.format_guid(event.guid),
        "data": list(_common.event_data(event)),
        "note": note,
    }


def _get(obj, primary, legacy):
    if primary in obj:
        return obj[primary]
    return obj.get(legacy)


def _unsigned(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def event_from_dict(obj):
    """Return a vscp.vscpEventEx from a ws2 event object.

    Follows vscp_convertJSONToEvent(): timestamp_ns (number or "0x.." /
    decimal string) wins; else datetime plus timestamp (microseconds); else
    a timestamp over 10^12 is nanoseconds and a smaller one microseconds.
    """
    head = _get(obj, "head", "vscpHead")
    obid = _get(obj, "obid", "vscpObId")
    timestamp_ns = 0
    if "timestamp_ns" in obj:
        value = obj["timestamp_ns"]
        if isinstance(value, str):
            try:
                timestamp_ns = int(value, 0)
            except ValueError:
                timestamp_ns = 0
        elif _unsigned(value):
            timestamp_ns = value
    else:
        datetime_text = _get(obj, "datetime", "vscpDateTime")
        timestamp = _get(obj, "timestamp", "vscpTimeStamp")
        if isinstance(datetime_text, str) and parse_iso_seconds(datetime_text) is not None:
            timestamp_ns = parse_iso_seconds(datetime_text) * _NS
            if _unsigned(timestamp):
                timestamp_ns += (timestamp & 0xFFFFFFFF) * 1000
        elif _unsigned(timestamp):
            timestamp_ns = timestamp if timestamp > 1000000000000 else timestamp * 1000
    vscp_class = _get(obj, "class", "vscpClass")
    vscp_type = _get(obj, "type", "vscpType")
    guid = _get(obj, "guid", "vscpGuid")
    data = _get(obj, "data", "vscpData")
    if not isinstance(data, list):
        data = []
    if len(data) > _common.MAX_DATA:
        raise ValueError("Too much data in event")
    return _common.new_event(
        head if _unsigned(head) else 0,
        vscp_class if _unsigned(vscp_class) else 0,
        vscp_type if _unsigned(vscp_type) else 0,
        _common.parse_guid(guid) if isinstance(guid, str) else None,
        [int(b) & 0xFF for b in data],
        timestamp_ns=timestamp_ns or time.time_ns(),
        obid=obid if _unsigned(obid) else 0)


class Ws2Client(WsClient):
    """VSCP websocket client for the ws2 (JSON) protocol.

    Arguments:

    url
        Default ``ws://localhost:8884/ws2``. Use ``wss://`` for TLS and
        ``sslopt`` for websocket-client TLS options.
    username, password
        The VSCP user.
    key
        The shared vscpkey (32 hex digits, AES-128) that encrypts the
        credentials.
    timeout
        Seconds to wait for a reply.
    open_channel
        Send OPEN after a successful authentication (default True).
    filter
        Server side filter, set after authentication.

    Example::

        from vscpws2 import Ws2Client, new_event

        with Ws2Client("ws://localhost:8884/ws2", "admin", "secret",
                       key="2DBB079A38985AF00EBEEFE22F9FFA0E") as client:
            client.send(new_event(vscp_class=10, vscp_type=6,
                                  data=[0x89, 0x02, 0x00, 0xE6]))
            event = client.receive(timeout=5)
    """

    _default_url = "ws://localhost:8884/ws2"

    def _dispatch(self, message):
        try:
            obj = json.loads(message)
        except ValueError:
            log.debug("Not JSON: %r", message)
            return
        if not isinstance(obj, dict):
            return
        kind = str(obj.get("type", "")).strip().upper()
        if kind in ("EVENT", "E"):
            try:
                event = event_from_dict(obj.get("event") or {})
            except (ValueError, TypeError) as error:
                log.debug("Bad event %r: %s", message, error)
                return
            self._put_event(event)
            return
        command = obj.get("command")
        command = command.strip().upper() if isinstance(command, str) else None
        args = obj.get("args")
        if kind == "+":
            if command is None and isinstance(args, list) and args and args[0] == "AUTH0":
                # Challenge sent when a client connects
                self._put_reply(Reply(True, "AUTH0", args[1] if len(args) > 1 else None))
                return
            if command == "CHALLENGE":
                payload = args.get("sid") if isinstance(args, dict) else None
            elif command in ("VERSION", "VER"):
                payload = args.get("version") if isinstance(args, dict) else args
            elif command == "COPYRIGHT":
                payload = args.get("copyright") if isinstance(args, dict) else args
            else:
                payload = args
            self._put_reply(Reply(True, command, payload))
        elif kind == "-":
            code = obj.get("errcode", obj.get("error-code"))
            text = obj.get("errstr", obj.get("error-str", ""))
            self._put_reply(Reply(False, command, code=code, message=text))

    def _command_message(self, command, args):
        return json.dumps({"type": "CMD", "command": command, "args": args})

    def _event_message(self, event):
        return json.dumps({"type": "EVENT", "event": event_to_dict(event)})

    def _filter_args(self, flt):
        return {
            "mask_priority": int(flt.mask_priority),
            "mask_class": int(flt.mask_class),
            "mask_type": int(flt.mask_type),
            "mask_guid": _common.format_guid(flt.mask_guid),
            "filter_priority": int(flt.filter_priority),
            "filter_class": int(flt.filter_class),
            "filter_type": int(flt.filter_type),
            "filter_guid": _common.format_guid(flt.filter_guid),
        }


__all__ = ["Ws2Client", "WsError", "event_to_dict", "event_from_dict"]
