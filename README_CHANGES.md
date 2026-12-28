# Changes in pyvscpws2

Every change that goes into a release is listed here, newest release first.
Add each change under **Unreleased** when it is made. When a release is
tagged, rename **Unreleased** to the version and date, and start a new
**Unreleased** section above it.

## Unreleased

- Ws2Client: ws2 client for vscpl2drv-websocksrv and VSCP devices: AES encrypted login, NOOP, CHALLENGE, OPEN, CLOSE, SETFILTER, CLRQUEUE, VERSION, COPYRIGHT, sending events and receiving them (queue or callback), with the JSON event of the current VSCP library (timestamp_ns); the older vscp... keys are read too. Tested against vscpl2drv-websocksrv's testapp
- Packaging: version 1.0.0, Python 3.8 or later, depends on pyvscp, pycryptodome and websocket-client; the template sample package (which installed a `sample` command), its data file and the tests copied from pyvscp are removed, and pytest tests are added
- Docs: the README and the GitHub Pages manual (docs/index.md) describe the package
- Docs: add the documentation page so that the GitHub Pages build succeeds
- Docs: link to the documentation at the top of the README
- Added pyvscp to dependencies (06c92df)
- Initial check in (cc338ac)
- Initial commit (63d4963)

No release has been tagged yet.
