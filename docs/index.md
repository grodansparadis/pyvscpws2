---
layout: default
title: pyvscpws2 - VSCP websocket ws2 client for Python
---

# pyvscpws2

A Python client for the VSCP websocket interface **ws2**, the JSON
protocol. Servers are the
[vscpl2drv-websocksrv](https://github.com/grodansparadis/vscpl2drv-websocksrv)
driver and devices that export the interface. For the text protocol use
[pyvscpws1](https://grodansparadis.github.io/pyvscpws1/).

- Connects with `ws://` or `wss://` (TLS) and logs in with the encrypted
  credentials the server asks for.
- Sends events, and gets events as they arrive (queue or callback).
- All commands: NOOP, CHALLENGE, AUTH, OPEN, CLOSE, SETFILTER, CLRQUEUE,
  VERSION and COPYRIGHT.
- The event format of the current VSCP library (nanosecond Unix
  timestamps); received events with the older `vscp...` keys are read too.

It has been tested against vscpl2drv-websocksrv (its `testapp`, built from
the current sources): login, every command, events both ways and a wrong
password.

## Install

```bash
pip install pyvscpws2
```

Python 3.8 or later. It installs [pyvscp](https://github.com/grodansparadis/pyvscp)
(the event classes), [pycryptodome](https://pypi.org/project/pycryptodome/)
(AES) and [websocket-client](https://pypi.org/project/websocket-client/).

## Quick start

```python
from vscpws2 import Ws2Client, new_event

with Ws2Client("ws://localhost:8884/ws2", "admin", "secret",
               key="2DBB079A38985AF00EBEEFE22F9FFA0E") as client:
    print(client.version())
    # CLASS1.MEASUREMENT, TYPE=6 temperature
    client.send(new_event(vscp_class=10, vscp_type=6,
                          data=[0x89, 0x02, 0x00, 0xE6]))
    event = client.receive(timeout=5)     # None if nothing came in 5 s
    if event:
        print(event.vscpclass, event.vscptype, bytes(event.data[:event.sizedata]))
```

The key is the server's `vscpkey`. The one above is the default key of
vscpl2drv-websocksrv; a real server should have its own.

## Ws2Client

```python
Ws2Client(url="ws://localhost:8884/ws2", username="admin", password="secret",
          key=None, timeout=5.0, sslopt=None, open_channel=True, filter=None)
```

| Argument | Meaning |
| --- | --- |
| `url` | `ws://host:port/ws2`, or `wss://...` for TLS. The default port of vscpl2drv-websocksrv is 8884. |
| `username`, `password` | The VSCP user. |
| `key` | The shared `vscpkey` as hex (32 digits for vscpl2drv-websocksrv, AES-128) or bytes. |
| `timeout` | Seconds to wait for a reply. |
| `sslopt` | TLS options for websocket-client, for example `{"ca_certs": "/etc/vscp/certs/ca.pem"}`. |
| `open_channel` | Send OPEN after the login, so that events start to arrive. |
| `filter` | A filter to set after the login (see `set_filter()`). |

Other keyword arguments go to `websocket.create_connection()` (for example
`header`, `origin` or `http_proxy_host`).

`connect()` connects, waits for the challenge
(`{"type": "+", "args": ["AUTH0", sid]}`), sends the AUTH command and, with
`open_channel`, OPEN.

Methods:

| Method | Command | Description |
| --- | --- | --- |
| `connect()` / `disconnect()` | | Connect and log in / close. The client is also a context manager. |
| `is_connected()` | | True while connected. |
| `send(event)` | EVENT | Send an event and wait for the positive reply. |
| `receive(timeout=None)` | | The next received event, or `None` after `timeout` seconds (`None` waits for ever, `0` does not wait). |
| `count()`, `clear()` | | Events in the local queue (at most 2000) / empty it. |
| `on_event` | | Set to a function `f(event)` to get events in the reader thread instead of the queue. |
| `noop()` | NOOP | |
| `open()`, `close()` | OPEN, CLOSE | Start / stop getting events. The server queues events while the channel is closed. |
| `set_filter(filter)` | SETFILTER | Server side filter: a `vscp.vscpEventFilter` or a dict (`class-filter`, `class-mask`, ... as in `make_filter()`). |
| `clear_queue()` | CLRQUEUE | Clear the server's queue and the local one. |
| `version()` | VERSION | The protocol version, for example `"1.0.0-0"`. |
| `copyright()` | COPYRIGHT | |
| `challenge()` | CHALLENGE | Get a new session id, for example to log in again after a failed AUTH. vscpl2drv-websocksrv answers it only before a successful login. |
| `authenticate(sid=None)` | AUTH | Log in with the session id. |
| `command(name, args=None)` | any | Send a command; returns the reply. |

A negative reply raises `WsError`; its `code` is the error code
(1 syntax error, 2 unknown command, 5 not authorized, 6 not allowed to send
events, 7 not allowed to do that, 8 parse error). A timeout or a closed
connection also raises `WsError`.

## Messages

Command and replies:

```json
{"type": "CMD", "command": "SETFILTER", "args": {"filter_class": 10, "mask_class": 65535, ...}}
{"type": "+", "command": "SETFILTER", "args": null}
{"type": "-", "command": "AUTH", "errcode": 5, "errstr": "Not authorized"}
```

Events, as `vscp_convertEventToJSON()` writes them:

```json
{"type": "EVENT",
 "event": {"head": 352, "obid": 0, "datetime": "2026-12-28T12:00:00.123456000Z",
           "timestamp_ns": "0x18f5691d26644a00", "class": 10, "type": 6,
           "guid": "FF:FF:FF:FF:FF:FF:FF:FE:00:26:55:CA:00:06:00:01",
           "data": [137, 2, 0, 230], "note": ""}}
```

The head has frame version 1 (bit 8) and `timestamp_ns` is nanoseconds
since the Unix epoch. Received events may instead use `vscpHead`,
`vscpObId`, `vscpDateTime`, `vscpTimeStamp` (microseconds), `vscpClass`,
`vscpType`, `vscpGuid` and `vscpData`.

## Events

Events are `vscp.vscpEventEx` objects from pyvscp. Create one with
`new_event(head=0, vscp_class=0, vscp_type=0, guid=None, data=b"", timestamp_ns=None, obid=0)`.
`guid` is a string (`"FF:FF:...:01"`) or 16 bytes; a server gives an
all-zero GUID the GUID of the interface. `data` is up to 512 bytes.

Received events have the time in the date fields (`year` ... `second`) plus
`timestamp` in microseconds; `event_timestamp_ns(event)` gives nanoseconds.
The time is kept to the microsecond.

## Authentication

The server sends a session id (sid, 16 random bytes as hex) when a client
connects. The client encrypts `username:password` with AES-CBC, the
`vscpkey` as key and the sid as IV, zero padded to whole 16-byte blocks,
and sends it as `{"type": "CMD", "command": "AUTH", "args": {"iv": sid, "crypto": hex}}`.
`encrypt_credentials(username, password, key, sid)` does this. Use `wss://`
so that the session cannot be read.

## Tests

```bash
pip install pytest
pytest
```

The tests use a fake server connection, so no server is needed.

## Links

- [Source code](https://github.com/grodansparadis/pyvscpws2)
- [Changes](https://github.com/grodansparadis/pyvscpws2/blob/main/README_CHANGES.md)
- [The websocket protocols in the VSCP specification](https://grodansparadis.github.io/vscp-doc-spec/#/vscp_websocket)
- [vscpl2drv-websocksrv](https://github.com/grodansparadis/vscpl2drv-websocksrv)
- [VSCP project](https://www.vscp.org)
