<!-- Public specification of the STRx BLE broadcast. The version in the title is this document's own, independent of HEADER_VERSION, ADV_DATA_VERSION and PROTOCOL_VERSION on the wire; bump it on every content change and tag the commit with the same version, which publishes a release with the HTML export. This document is handed to customers and third parties on its own, so it must stand on its own. scripts/export-html.py renders it to a single HTML file with the images under docs/img embedded. -->

# STRx BLE Broadcasting and Device Discovery v2.0.0

This document describes how the STRx radar tank level meter announces itself over Bluetooth Low Energy and how it broadcasts the tank data: the advertising parameters, the layout of the advertising and scan response payloads, how the broadcast is protected, and how to build the device display name shown to the user. It covers everything a host application needs to discover a device and read its tank data without connecting to it. The broadcast is switched on, and its encryption key obtained, in the Simarine Connect app, see _Enabling the Broadcast_.

One advertising packet carries everything needed to identify, decrypt and show a tank, so a passive scan is enough. Devices with older firmware use a different layout, described by v1.0.0 of this document.

## Device Discovery and Filtering

### Enabling the Broadcast

The broadcast is off from the factory. It is switched on per device in the Simarine Connect app
while connected to the device. Open the settings with the gear icon on the main screen, then
**Device Management -> Broadcast Settings**:

<img src="docs/img/app_main.jpg" alt="Main screen, gear icon opens the settings" width="160"> <img src="docs/img/app_mainsettings.jpg" alt="Settings, Device Management" width="160"> <img src="docs/img/app_mainsettings_device_managament.jpg" alt="Device Management, Broadcast Settings" width="160">

1. Turn **Broadcast Mode** on. The encryption entries appear once it is on:

   <img src="docs/img/app_main_settings_device_managament_broadcast_settings_off.jpg" alt="Broadcast Settings, Broadcast Mode off" width="160"> <img src="docs/img/app_main_settings_device_managament_broadcast_settings_on.jpg" alt="Broadcast Settings, Broadcast Mode on" width="160">

2. Choose **Encryption**. The setting decides what a host can read without the key and is
   advertised as `BEACON_MODE`, see _Broadcast Modes_:

   <img src="docs/img/app_main_settings_device_managament_broadcast_settings_encryption.jpg" alt="Encryption setting" width="160">

   | App setting        | `BEACON_MODE` | Readable without the key    |
   |--------------------|---------------|-----------------------------|
   | Broadcast Mode off | Off           | Nothing, no values are sent |
   | Encrypted          | Encrypted     | Nothing                     |
   | Open               | Open          | Level, tank volume and type |

   Older app versions, as in the screenshot, show High, Medium and Low Security instead of
   Encrypted. All three mean Encrypted on this firmware.

3. For Encrypted, hand the encryption key to the host: **Show Encryption Key** opens the
   **Encryption Key** dialog, which shows the key as 32 hexadecimal digits and copies it to the
   clipboard with **Copy**. The digits are the 16 key bytes in order, the first pair is byte 0,
   see _Broadcast Encryption_. Open needs no key.

   <img src="docs/img/app_main_settings_device_managament_broadcast_settings_enryption_key.jpg" alt="Encryption Key dialog" width="160">

Two actions replace the key, and every host holding the old one stops being able to read the values
until it is given the new one:

- **Regenerate Encryption Key** in Broadcast Settings.
- **Device Management -> Factory Reset**, which also restarts `BOOT_COUNTER`, see _Counter Rules_.

`TANK_VOLUME_TOTAL` and `TANK_TYPE` in the broadcast come from the full tank volume and the fluid
type entered under **Device Settings**.

### Advertising Parameters

| Parameter             | Value                                                |
|-----------------------|------------------------------------------------------|
| Advertising Interval  | 62.5 - 250 ms, the controller picks within the range |
| Payload Update Period | 1000 ms, one broadcast message per second            |
| Advertising Type      | Connectable undirected (`ADV_IND`), scannable        |
| Address Type          | Identity (Public)                                    |

The two periods are different things: the controller sends the advertising packet every 62.5 to
250 ms, while the payload in it is refreshed once a second while the broadcast is on. Every packet
sent in between repeats the same message, so a scanner that wants each message once keys on
`MESSAGE_COUNTER`, not on the number of packets it hears.

The advertiser is connectable, so it stops while a host is connected: a device that another host is
already connected to does not show up in a scan.

### Filtering Devices

| Packet                     | Look for                                                  | Payload                          |
|----------------------------|-----------------------------------------------------------|----------------------------------|
| Advertising (`ADV_IND`)    | Manufacturer data, company ID `0x1166`                    | Identity, mode, tank data        |
| Scan response (`SCAN_RSP`) | Service data, UUID `ea4a96f3-a497-42a7-a177-f5a0b3214a0e` | Identity, to find, name, connect |

Both packets are the same for every Simarine product. Either one identifies a Simarine device, and
`PRODUCT_TYPE` in both tells which product it is. **Check `PRODUCT_TYPE` before treating a device as
a tank level sensor**, see _Unknown Products and Versions_.

The scan response is only sent to an active scan and is never needed to read the broadcast.

### Packet Conventions

All multi-byte fields are little-endian, including the company ID and the 128-bit UUID (transmitted
LSB first, i.e. the reverse of the string form). Bit 0 is the least significant bit. Offsets count
from the first byte after the company ID or the UUID.

### Advertising Packet (ADV_IND)

| Field             | Type                      | Size                           | Description                     |
|-------------------|---------------------------|--------------------------------|---------------------------------|
| Flags             | BT_DATA_FLAGS             | 1 byte + (2 B length & type)   | General discoverable, no BR/EDR |
| Manufacturer Data | BT_DATA_MANUFACTURER_DATA | 22 bytes + (2 B length & type) | Company ID + payload            |

`TOTAL = (1 + 2) + (22 + 2) = 27 bytes` of the 31 bytes available in a legacy `ADV_IND` PDU.

**Company ID:** `0x1166`, SIMARINE d.o.o., transmitted as `66 11`.

#### Advertising Payload Layout

```mermaid
---
title: "Advertising Data - Payload after the Company ID"
---
packet-beta
0-7: "HEADER_VERSION (u8)"
8-15: "PRODUCT_TYPE (u8)"
16-31: "SERIAL_PREFIX (u16)"
32-39: "MODE_FLAGS (u8)"
40-55: "BOOT_COUNTER (u16)"
56-79: "MESSAGE_COUNTER (u24)"
80-87: "ADV_DATA_VERSION (u8)"
88-103: "LEVEL (u16) [‰]"
104-119: "TANK_VOLUME_TOTAL (u16) [l]"
120-127: "TANK_TYPE (u8)"
128-159: "MIC (4 bytes)"
```

| Offset | Field               | Type    | Part                           |
|--------|---------------------|---------|--------------------------------|
| 0      | `HEADER_VERSION`    | u8      | Header, same for every product |
| 1      | `PRODUCT_TYPE`      | u8      | Header, same for every product |
| 2      | `SERIAL_PREFIX`     | u16     | Header                         |
| 4      | `MODE_FLAGS`        | u8      | Header                         |
| 5      | `BOOT_COUNTER`      | u16     | Header                         |
| 7      | `MESSAGE_COUNTER`   | u24     | Header                         |
| 10     | `ADV_DATA_VERSION`  | u8      | Header                         |
| 11     | `LEVEL`             | u16     | Data of tank level sensors     |
| 13     | `TANK_VOLUME_TOTAL` | u16     | Data                           |
| 15     | `TANK_TYPE`         | u8      | Data                           |
| 16     | `MIC`               | 4 bytes | Always the last 4 bytes        |

- `HEADER_VERSION` - Version of the header, `1` for the layout above.
- `PRODUCT_TYPE` - Decides which data follows the header:
  - `0x01` = STR1 (Analog output)
  - `0x02` = STR2 (CAN bus)
  - `0x03` = STR3 (CAN bus)
  - `0x04` = STR4 (Analog output)
  - `0x05` = STR5 (Analog output)
  - `0x06` - `0x0F` = Reserved for further tank level sensors, with the same data
- `SERIAL_PREFIX` - Last 4 digits of the serial number (`serial_number % 10000`), range [0-9999].
  `0xFFFF` if the serial number is not provisioned yet.
- `MODE_FLAGS`:
  - b0-3 `BEACON_MODE` - The Broadcast Mode and Encryption setting chosen in the app, see
    _Broadcast Modes_.
  - b4-7 - Reserved, transmitted as 0. Mask them off to read the mode, but authenticate the byte as
    received, see _Associated Data_.
- `BOOT_COUNTER` - Incremented on every boot and whenever `MESSAGE_COUNTER` wraps.
- `MESSAGE_COUNTER` - Incremented with every new message: once a second while the broadcast is on and
  nobody is connected, and at once when a setting changes the message. With `BOOT_COUNTER` it
  identifies the message, see _Counter Rules_.
- `ADV_DATA_VERSION` - Version of the data between header and `MIC`, `1` for the layout above. Tank
  level sensors share one version, other products count their own.
- `LEVEL` - Current tank level in permille (0-1000). `0xFFFF` if invalid or not available.
- `TANK_VOLUME_TOTAL` - Full tank volume entered in the app, rounded down to whole liters. Tanks of
  65535 l and more are reported as 65534. `0xFFFF` if unknown.
- `TANK_TYPE` - Fluid type chosen in the app, `0xFF` if unknown:
  - `OTHER = 0x00` (Undefined fluid)
  - `FRESH_WATER = 0x01`
  - `GRAY_WATER = 0x02`
  - `BLACK_WATER = 0x03`
  - `FUEL = 0x04`
- `MIC` - AES-CCM tag, see _Broadcast Encryption_. Zero when the message is not encrypted.

The tank volume in liters is `LEVEL / 1000 × TANK_VOLUME_TOTAL`, when both are known.

#### Unknown Products and Versions

`HEADER_VERSION` is always the first byte and `MIC` the last 4. The header is the same for every
product, so every device with a known `HEADER_VERSION` can be named.

| Received                                  | Host does                                    |
|-------------------------------------------|----------------------------------------------|
| Unknown `HEADER_VERSION`                  | Ignore it, the scan response has the name    |
| `PRODUCT_TYPE` `0x06` - `0x0F`            | Read it as a tank level sensor               |
| Any other unknown `PRODUCT_TYPE`          | Show an unknown Simarine device, no values   |
| Unknown `ADV_DATA_VERSION`                | Show the device by name, no values           |
| Unknown `BEACON_MODE`                     | Show the device by name, no values           |
| Data longer than the layout               | Read the known fields, ignore the extra ones |
| Data shorter than the layout              | Show the device by name, no values           |
| Payload under 15 bytes (header and `MIC`) | Ignore it                                    |

New fields are added between the last known field and `MIC` without a new `ADV_DATA_VERSION`, so
locate `MIC` from the end of the payload. The extra bytes are encrypted and authenticated like the rest.

### Scan Response Packet (SCAN_RSP)

| Field        | Type                | Size                           | Description                  |
|--------------|---------------------|--------------------------------|------------------------------|
| Service Data | BT_DATA_SVC_DATA128 | 21 bytes + (2 B length & type) | Scan Response UUID + payload |

`TOTAL = 21 + 2 = 23 bytes` of the 31 bytes available in a legacy `SCAN_RSP` PDU.

**Scan Response UUID:** `ea4a96f3-a497-42a7-a177-f5a0b3214a0e`

#### Scan Response Payload Layout

```mermaid
---
title: "Scan Response - Payload after the UUID"
---
packet-beta
0-7: "PRODUCT_TYPE (u8)"
8-15: "PROTOCOL_VERSION_MAJOR (u8)"
16-23: "PROTOCOL_VERSION_MINOR (u8)"
24-39: "SERIAL_PREFIX (u16)"
```

| Offset | Field                    | Type | Description                                   |
|--------|--------------------------|------|-----------------------------------------------|
| 0      | `PRODUCT_TYPE`           | u8   | Same value as in the advertising packet       |
| 1      | `PROTOCOL_VERSION_MAJOR` | u8   | Version of the interface used once connected, |
| 2      | `PROTOCOL_VERSION_MINOR` | u8   | not of the broadcast                          |
| 3      | `SERIAL_PREFIX`          | u16  | Same value as in the advertising packet       |

It helps to find, name and connect to a device. Ignore any bytes that follow.

### Broadcast Modes

The mode is chosen in the app, see _Enabling the Broadcast_, and advertised as `BEACON_MODE`.

| Value           | Mode          | `LEVEL`, `TANK_VOLUME_TOTAL`, `TANK_TYPE` | `MIC`       |
|-----------------|---------------|-------------------------------------------|-------------|
| `0x00`          | Off (default) | Unknown (`0xFFFF`, `0xFFFF`, `0xFF`)      | Zero        |
| `0x01`          | Encrypted     | AES-CCM                                   | AES-CCM tag |
| `0x04`          | Open          | Plaintext                                 | Zero        |
| `0x02`, `0x03`  | Reserved      |                                           |             |
| `0x05` - `0x0F` | Reserved      |                                           |             |

- Off - The packet still goes out, so the device stays discoverable.
- Encrypted - Only a host holding the key reads the values. If the device cannot encrypt, it sends
  the unknown values with a zero `MIC` and never falls back to plaintext. Such a message does not
  verify and gives no values.
- Open - Anyone in radio range can read the values.

### Broadcast Encryption

In Encrypted the tank data is hidden, and `MIC` protects the header and the tank data against changes:

| Offset  | Field                                     | Without the key | Protected by `MIC` |
|---------|-------------------------------------------|-----------------|--------------------|
| 0 - 10  | Header                                    | Readable        | Yes                |
| 11 - 15 | `LEVEL`, `TANK_VOLUME_TOTAL`, `TANK_TYPE` | Encrypted       | Yes                |
| 16 - 19 | `MIC`                                     | Readable        |                    |

So product, serial number digits, mode and counters are readable by anyone. The company ID, the
Bluetooth address and the scan response are not protected.

| Parameter       | Value                                                                      |
|-----------------|----------------------------------------------------------------------------|
| Algorithm       | AES-128 in CCM mode (RFC 3610)                                             |
| Key             | 128 bit, the Encryption Key shown in the app, see _Enabling the Broadcast_ |
| Plaintext       | Everything between the header and `MIC`, 5 bytes in this layout            |
| Nonce length    | 13 bytes (`L = 2`)                                                         |
| Tag length      | 4 bytes, transmitted as `MIC`                                              |
| Associated data | The header, 11 bytes (offsets 0-10)                                        |

#### Nonce

```mermaid
---
title: "AES-CCM Nonce (13 bytes)"
---
packet-beta
0-15: "SERIAL_PREFIX (u16)"
16-31: "BOOT_COUNTER (u16)"
32-55: "MESSAGE_COUNTER (u24)"
56-103: "RESERVED (6 bytes, zero)"
```

All fields are taken from the header as transmitted, little-endian.

#### Associated Data

The 11 header bytes exactly as received, with the reserved bits of `MODE_FLAGS` included. A change to
any of them makes the tag fail to verify.

#### Reading an Encrypted Message

`MIC` is the standard CCM tag, so any AES-CCM library verifies it. Most take the encrypted data and
`MIC` as one input, in the order received. If it does not verify, discard the message. In Python, with
the [cryptography](https://cryptography.io) package:

```python
import struct
from cryptography.hazmat.primitives.ciphers.aead import AESCCM

def read_encrypted(key, payload):
    header = payload[:11]
    nonce = header[2:4] + header[5:10] + bytes(6)
    # Raises InvalidTag if MIC does not verify
    data = AESCCM(key, tag_length=4).decrypt(nonce, payload[11:], header)
    return struct.unpack("<HHB", data[:5])  # LEVEL, TANK_VOLUME_TOTAL, TANK_TYPE
```

A complete parser and scanner with the counter rules is in the
[Python example](https://github.com/Simarine/strx-ble-broadcast-protocol/tree/master/examples/python).

#### Counter Rules

`(BOOT_COUNTER, MESSAGE_COUNTER)` only counts up under one key, so no nonce repeats. After 65536
steps of `BOOT_COUNTER` the key has to be replaced with **Regenerate Encryption Key** in the app. A
factory reset restarts `BOOT_COUNTER` and replaces the key.

A host must:

- Reject an Encrypted message whose `(BOOT_COUNTER, MESSAGE_COUNTER)` pair is not newer than the last
  one it **verified** from that device. Only a verified `MIC` moves this pair.
- Keep a separate last pair for Open and reject older Open messages against it. It must never be
  compared with Encrypted messages.
- Accept repeats of the last pair as normal, since each message is advertised several times.
- Mark a device as "seen Encrypted" only when an Encrypted message **verified**, and refuse Open from
  it after that.
- Store the last verified pair, the Open pair and "seen Encrypted" across restarts.
- Clear all three when the user enters a different key. The same key again changes nothing.
- Let the user clear all three by hand, after a factory reset of a device in Open or a deliberate
  change from Encrypted to Open.

Off and Open carry no tag, so both can be forged. Before the first verified message a forged Open
message is taken as genuine, and with high counters it blocks a device in Open until the state is
cleared. A forged Off or Encrypted message can hide the values until the next genuine message.

#### Test Vectors

STR1, `SERIAL_PREFIX` 1234, `BOOT_COUNTER` 7, `MESSAGE_COUNTER` 1000, `LEVEL` 635,
`TANK_VOLUME_TOTAL` 200, `TANK_TYPE` `FRESH_WATER`:

```text
Key        00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F
Nonce      D2 04 07 00 E8 03 00 00 00 00 00 00 00
```

Payload after the company ID:

```text
Off        01 01 D2 04 00 07 00 E8 03 00 01 FF FF FF FF FF 00 00 00 00
Encrypted  01 01 D2 04 01 07 00 E8 03 00 01 99 FD E6 0B A5 89 F0 7D 86
Open       01 01 D2 04 04 07 00 E8 03 00 01 7B 02 C8 00 01 00 00 00 00
```

### Constructing the Display Name

Neither packet carries a name. The host derives the display name from the header of the advertising
packet, or from the scan response:

```text
<PRODUCT_NAME>-<SERIAL_PREFIX>
```

`PRODUCT_NAME` is mapped from `PRODUCT_TYPE`:

| `PRODUCT_TYPE` | `PRODUCT_NAME` |
|----------------|----------------|
| `0x01`         | `STR1`         |
| `0x02`         | `STR2`         |
| `0x03`         | `STR3`         |
| `0x04`         | `STR4`         |
| `0x05`         | `STR5`         |
| `0x06`-`0x0F`  | `STRx`         |
| Any other      | `Simarine`     |

`SERIAL_PREFIX` is rendered as **four decimal digits, zero-padded**. The device transmits
`serial_number % 10000`, so a serial ending in `0042` arrives as the value `42` and must still be
displayed as `0042` to match the label printed on the device.

**Examples:**

| `PRODUCT_TYPE` | `SERIAL_PREFIX` | Display name    |
|----------------|-----------------|-----------------|
| `0x01`         | `1234`          | `STR1-1234`     |
| `0x02`         | `5678`          | `STR2-5678`     |
| `0x03`         | `42`            | `STR3-0042`     |
| `0x06`         | `1234`          | `STRx-1234`     |
| `0x10`         | `1234`          | `Simarine-1234` |

This provides users with a unique identifier matching the physical device label.

`SERIAL_PREFIX = 0xFFFF` means the serial number is not provisioned yet: show the product name alone.

Once connected, the standard GATT Device Name characteristic (`0x2A00`) returns the product name
directly and can be used instead of the `PRODUCT_TYPE` mapping.
