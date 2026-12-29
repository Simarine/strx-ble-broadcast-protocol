# STRx BLE Broadcast Protocol

How the Simarine STRx radar tank level meter announces itself over Bluetooth Low Energy and
broadcasts the tank level, volume and fluid type, so a host can read them without connecting. One
advertising packet carries it all, a passive scan is enough.

- [STRx-ble-advertising.md](STRx-ble-advertising.md), the specification: discovery, packet
  layouts, broadcast modes, AES-CCM protection, display name.
- [examples/python](examples/python), a scanner that parses and decrypts the broadcast, and
  offline tests of the parser.

## Layout

```text
LICENSE                   MIT license
STRx-ble-advertising.md   specification, version in the title
docs/img/                 app screenshots used by the specification
scripts/export-html.py    renders the specification to one self-contained HTML file
.github/workflows/        release on a pushed version tag, with the HTML export attached
examples/python/          reference parser and scanner
```

## Versioning

The version in the specification title is the version of this document. It is independent of the
versions on the wire: `HEADER_VERSION` and `ADV_DATA_VERSION` in the advertising packet move only when
the header or the broadcast data changes incompatibly, `PROTOCOL_VERSION_MAJOR/MINOR` in the scan
response belongs to the interface used once connected. The major number changes on incompatible
layout changes, the minor on backward-compatible additions, the patch on editorial changes.

v2.0.0 describes the broadcast in manufacturer data, v1.0.0 the one of older firmware.

Every content change bumps the version. Tagging the commit `vX.Y.Z`, equal to the title, publishes a
GitHub release with the rendered HTML attached; the workflow refuses a tag that differs from the
title.

## Export

```bash
python scripts/export-html.py
```

Writes `STRx-ble-advertising.html` with the screenshots embedded. The output is not committed.

## Contributing

Issues and pull requests are welcome for the examples and for errors in the specification.
Protocol changes are made by Simarine together with the firmware.

## License

MIT, see [LICENSE](LICENSE). The specification, the examples and the scripts are all covered.
