# pyvscpws2

**Documentation:** <https://grodansparadis.github.io/pyvscpws2/>

A Python client for the [VSCP](https://www.vscp.org) websocket interface ws2 (the JSON protocol) of [vscpl2drv-websocksrv](https://github.com/grodansparadis/vscpl2drv-websocksrv) and VSCP devices: login, all commands, and events both ways in the format of the current VSCP library.

## Install

```bash
pip install pyvscpws2
```

Python 3.8 or later.

## Example

```python
from vscpws2 import Ws2Client, new_event

with Ws2Client("ws://localhost:8884/ws2", "admin", "secret",
               key="2DBB079A38985AF00EBEEFE22F9FFA0E") as client:
    # CLASS1.MEASUREMENT, TYPE=6 temperature
    client.send(new_event(vscp_class=10, vscp_type=6, data=[0x89, 0x02, 0x00, 0xE6]))
    event = client.receive(timeout=5)
    if event:
        print(event.vscpclass, event.vscptype, bytes(event.data[:event.sizedata]))
```

The [documentation](https://grodansparadis.github.io/pyvscpws2/) describes all
settings, the security options and the message format.

## Tests

```bash
pip install pytest
pytest
```

## License

MIT, see [LICENSE](LICENSE). Part of the [VSCP project](https://www.vscp.org).
