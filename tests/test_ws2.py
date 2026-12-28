"""ws2 client tests against a fake server connection."""

import json
import queue
import time

import pytest
import websocket
from Crypto.Cipher import AES

from vscpws2 import Ws2Client, WsError, new_event, format_guid, event_timestamp_ns
from vscpws2.ws2 import event_from_dict, event_to_dict

KEY = "2DBB079A38985AF00EBEEFE22F9FFA0E"
SID = "5A475C082C80DCDF7F2DFBD976253B24"
GUID = "FF:FF:FF:FF:FF:FF:FF:F5:00:00:00:00:00:05:00:00"


def positive(command, args=None):
    return json.dumps({"type": "+", "command": command, "args": args})


class FakeServer(object):
    """Answers like vscpl2drv-websocksrv does for ws2."""

    def __init__(self, url, timeout=None, **kwargs):
        self.incoming = queue.Queue()
        self.sent = []
        self.closed = False
        self.incoming.put(json.dumps({"type": "+", "args": ["AUTH0", SID]}))

    def settimeout(self, value):
        pass

    def recv(self):
        message = self.incoming.get()
        if message is None:
            raise websocket.WebSocketConnectionClosedException("closed")
        return message

    def close(self):
        self.closed = True
        self.incoming.put(None)

    def send(self, text):
        obj = json.loads(text)
        self.sent.append(obj)
        if obj["type"] == "EVENT":
            ev = event_from_dict(obj["event"])
            if ev.vscpclass == 512:
                self.incoming.put(json.dumps({"type": "-", "command": "EVENT", "errcode": 7,
                                              "errstr": "Not allowed to do that"}))
            else:
                self.incoming.put(positive("EVENT"))
            return
        assert obj["type"] == "CMD" and "args" in obj
        command = obj["command"]
        if command == "AUTH":
            args = obj["args"]
            plain = AES.new(bytes.fromhex(KEY), AES.MODE_CBC, iv=bytes.fromhex(args["iv"])).decrypt(
                bytes.fromhex(args["crypto"])).rstrip(b"\x00")
            if args["iv"] == SID and plain == b"admin:secret":
                self.incoming.put(positive("AUTH"))
            else:
                self.incoming.put(json.dumps({"type": "-", "command": "AUTH", "errcode": 5,
                                              "errstr": "Not authorized"}))
        elif command == "VERSION":
            self.incoming.put(positive("VERSION", {"version": "1.0.0-0"}))
        elif command == "COPYRIGHT":
            self.incoming.put(positive("COPYRIGHT", {"copyright": "Copyright (C) Grodans Paradis AB"}))
        elif command == "CHALLENGE":
            self.incoming.put(positive("CHALLENGE", {"sid": SID}))
        else:
            self.incoming.put(positive(command))


@pytest.fixture
def server(monkeypatch):
    servers = []

    def create(url, timeout=None, **kwargs):
        servers.append(FakeServer(url, timeout, **kwargs))
        return servers[-1]

    monkeypatch.setattr(websocket, "create_connection", create)
    return servers


def test_event_object_format():
    ev = new_event(head=0x60, vscp_class=10, vscp_type=6, guid=GUID, data=[0x89, 2, 0, 0xE6],
                   timestamp_ns=1767000000123456000, obid=7)
    obj = event_to_dict(ev)
    assert obj == {"head": 0x160, "obid": 7, "datetime": "2025-12-29T09:20:00.123456000Z",
                   "timestamp_ns": "0x1885a5235d794a00", "class": 10, "type": 6, "guid": GUID,
                   "data": [0x89, 2, 0, 0xE6], "note": ""}
    back = event_from_dict(obj)
    assert (back.vscpclass, back.vscptype, back.obid, format_guid(back.guid)) == (10, 6, 7, GUID)
    assert event_timestamp_ns(back) == 1767000000123456000


def test_event_object_legacy_keys():
    ev = event_from_dict({"vscpHead": 0, "vscpObId": 5, "vscpDateTime": "2020-01-27T20:47:55Z",
                          "vscpTimeStamp": 1000, "vscpClass": 20, "vscpType": 3, "vscpGuid": GUID,
                          "vscpData": [15, 14]})
    assert (ev.year, ev.month, ev.day, ev.hour, ev.minute, ev.second, ev.timestamp) == \
        (2020, 1, 27, 20, 47, 55, 1000)
    assert (ev.obid, ev.vscpclass, ev.vscptype) == (5, 20, 3)
    assert bytes(ev.data[:ev.sizedata]) == b"\x0f\x0e"
    # A large timestamp without a date is nanoseconds, a small one microseconds
    assert event_timestamp_ns(event_from_dict({"timestamp": 1767000000123456000})) == 1767000000123456000
    assert event_timestamp_ns(event_from_dict({"timestamp_ns": 1767000000123456000})) == 1767000000123456000


def test_session(server):
    received = []
    with Ws2Client("ws://example:8884/ws2", "admin", "secret", key=KEY) as client:
        auth = server[0].sent[0]
        assert auth["command"] == "AUTH" and auth["args"]["iv"] == SID
        assert server[0].sent[1] == {"type": "CMD", "command": "OPEN", "args": None}
        assert client.version() == "1.0.0-0"
        assert client.copyright().startswith("Copyright")
        assert client.challenge() == SID
        client.noop()
        client.set_filter({"type-filter": 6, "type-mask": 0xFFFF})
        assert server[0].sent[-1]["args"]["filter_type"] == 6
        assert server[0].sent[-1]["args"]["mask_guid"] == ":".join(["00"] * 16)
        client.clear_queue()
        client.send(new_event(vscp_class=10, vscp_type=6))
        with pytest.raises(WsError) as error:
            client.send(new_event(vscp_class=512, vscp_type=6))
        assert error.value.code == 7
        server[0].incoming.put(json.dumps({"type": "EVENT", "event": {
            "head": 352, "timestamp_ns": "0x1885a5235d794a00", "class": 20, "type": 3, "guid": GUID,
            "data": [1]}}))
        ev = client.receive(timeout=2)
        assert (ev.vscpclass, ev.vscptype) == (20, 3)
        client.on_event = received.append
        server[0].incoming.put(json.dumps({"type": "E", "event": {"class": 20, "type": 4}}))
        deadline = time.monotonic() + 2
        while not received and time.monotonic() < deadline:
            time.sleep(0.01)
        assert received[0].vscptype == 4
    assert server[0].closed


def test_wrong_password(server):
    client = Ws2Client("ws://example:8884/ws2", "admin", "wrong", key=KEY)
    with pytest.raises(WsError) as error:
        client.connect()
    assert error.value.code == 5
    assert not client.is_connected()
