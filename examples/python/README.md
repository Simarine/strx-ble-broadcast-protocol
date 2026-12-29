# Python example

Reads the STRx broadcast with [bleak](https://github.com/hbldh/bleak), decrypts the tank data with
[cryptography](https://cryptography.io).

```bash
pip install -r requirements.txt

python scan.py                                   # list Simarine devices in range
python scan.py -a AA:BB:CC:DD:EE:FF              # follow one device
python scan.py -a AA:BB:CC:DD:EE:FF -k <32 hex>  # with the key from the app
```

| File                     | Content                                                                     |
|--------------------------|-----------------------------------------------------------------------------|
| `strx_broadcast.py`      | Parser, AES-CCM verification, display name. No BLE                          |
| `scan.py`                | Scanner that prints devices and their tank data, replay and downgrade rules |
| `test_strx_broadcast.py` | Offline checks, `python -m unittest test_strx_broadcast`                    |

`strx_broadcast.py` takes the payloads as bytes, without company ID and UUID, so it can be reused
with any BLE stack. It reads the layout of specification v2.0.0 only, not the one of older firmware.
