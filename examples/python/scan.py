#!/usr/bin/env python3
"""
Scan for Simarine devices and print their broadcast tank level.

    python scan.py                        list devices seen in 5 seconds
    python scan.py -a AA:BB:CC:DD:EE:FF   follow one device
    python scan.py -a ... -k <32 hex>     with the key from the app, to read
                                          a device in Encrypted mode

Requires bleak and cryptography.
"""

import argparse
import asyncio
from typing import Optional

from bleak import BleakScanner

import strx_broadcast as strx

SCAN_TIME_S = 5.0


class Device:
    """
    What is known about one Simarine device across scan callbacks.

    Applies the host rules of the specification: a message older than the
    last one accepted in its mode is refused, and a device is not read as Open
    once an Encrypted message verified. A host that runs for long stores
    last_counters across restarts, this example does not.
    """

    def __init__(self, address: str, key: Optional[bytes] = None) -> None:
        self.address = address
        self.key = key
        self.scan_response: Optional[strx.ScanResponse] = None
        self.broadcast: Optional[strx.Broadcast] = None  # last message not refused
        self.data: Optional[strx.TankData] = None  # its values
        self.note = ""  # why the last message gave no values
        # Last pair accepted per mode: Open can be forged, so it must not move the verified one.
        # A pair for Encrypted means a message verified, so the device was seen Encrypted
        self.last_counters: dict[int, tuple[int, int]] = {}

    def set_key(self, key: bytes) -> None:
        """Enter the key from the app, a different one clears the state."""
        if key != self.key:
            self.key = key
            self.reset()

    def reset(self) -> None:
        """Clear the state, when the user asks for it."""
        self.last_counters.clear()

    def update(self, manufacturer_data: dict, service_data: dict) -> None:
        """Take in the payloads of one callback, either packet may be missing."""
        # A payload that does not parse is not ours, and says nothing about the other one
        payload = service_data.get(strx.SCAN_RESPONSE_UUID)
        if payload is not None:
            try:
                self.scan_response = strx.parse_scan_response(payload)
            except ValueError:
                pass
        payload = manufacturer_data.get(strx.COMPANY_ID)
        if payload is not None:
            try:
                broadcast = strx.parse_broadcast(payload)
            except ValueError:
                return
            self.receive(broadcast)

    def receive(self, broadcast: strx.Broadcast) -> None:
        """Take over the values of one message, or note why not."""
        mode = broadcast.beacon_mode
        if mode == strx.BEACON_OPEN and strx.BEACON_ENCRYPTED in self.last_counters:
            self.note = "downgrade to Open refused"
            return

        counters = (broadcast.boot_counter, broadcast.message_counter)
        # Equal counters are the same message, it is advertised several times
        if mode in self.last_counters and counters < self.last_counters[mode]:
            self.note = "replay refused"
            return

        self.broadcast = broadcast
        self.data = strx.read_broadcast(broadcast, self.key)
        if self.data is not None:
            self.last_counters[mode] = counters
            self.note = ""
        elif broadcast.product_type not in strx.TANK_PRODUCT_TYPES:
            self.note = "not a tank sensor"
        elif broadcast.adv_data_version != strx.TANK_ADV_DATA_VERSION:
            self.note = f"unknown data version {broadcast.adv_data_version}"
        elif mode == strx.BEACON_OFF:
            self.note = "broadcast is off"
        elif mode == strx.BEACON_ENCRYPTED:
            self.note = "encryption key needed" if self.key is None else "not verified, wrong key or no values"
        else:
            self.note = "no values"

    @property
    def found(self) -> bool:
        """True once a packet of a Simarine device arrived."""
        return self.broadcast is not None or self.scan_response is not None

    @property
    def name(self) -> str:
        """Display name, either packet is enough. The address before both."""
        packet = self.broadcast or self.scan_response
        return packet.display_name if packet else self.address

    def describe(self) -> str:
        """One line with the mode and the tank data."""
        if self.broadcast is None:
            return f"{self.name}: {self.note or 'no broadcast received'}"

        mode = self.broadcast.beacon_mode
        parts = [self.name, strx.BEACON_MODE_NAMES.get(mode, f"mode 0x{mode:02x}")]
        if self.note:
            parts.append(self.note)
        elif self.data is not None:
            level, volume = self.data.level_permille, self.data.volume_total_l
            if self.data.tank_type_name is not None:
                parts.append(self.data.tank_type_name)
            if volume is not None:
                parts.append(f"{volume} l total")
            if level is None:
                parts.append("no valid level")
            else:
                text = f"level {level / 10:.1f} %"
                if volume is not None:
                    text += f" = {level / 1000 * volume:.1f} l"
                parts.append(text)
        return ", ".join(parts)


async def list_devices(key: Optional[bytes]) -> None:
    """Scan for SCAN_TIME_S and print every Simarine device once."""
    devices: dict[str, Device] = {}

    def on_detection(ble_device, advertisement_data) -> None:
        device = devices.setdefault(ble_device.address, Device(ble_device.address, key))
        device.update(advertisement_data.manufacturer_data, advertisement_data.service_data)

    print(f"Scanning {SCAN_TIME_S:.0f} s for Simarine devices...")
    async with BleakScanner(detection_callback=on_detection):
        await asyncio.sleep(SCAN_TIME_S)

    found = [device for device in devices.values() if device.found]
    if not found:
        print("No Simarine device found")
    for device in found:
        print(f"{device.address}  {device.describe()}")


async def follow_device(address: str, key: Optional[bytes]) -> None:
    """Print every new message of one device until interrupted."""
    device = Device(address.upper(), key)
    printed = ""

    def on_detection(ble_device, advertisement_data) -> None:
        nonlocal printed
        if ble_device.address.upper() != device.address:
            return
        device.update(advertisement_data.manufacturer_data, advertisement_data.service_data)
        if device.broadcast is None:
            return
        line = f"#{device.broadcast.message_counter:<8} {device.describe()}"
        if line != printed:
            print(line)
            printed = line

    print(f"Following {device.address}, Ctrl-C to stop")
    async with BleakScanner(detection_callback=on_detection):
        while True:
            await asyncio.sleep(1)


def main() -> None:
    """Parse the command line and run the scanner."""
    parser = argparse.ArgumentParser(description="Read the STRx BLE broadcast")
    parser.add_argument("-a", "--address", help="follow this device address")
    parser.add_argument("-k", "--key", help="encryption key from the app, 32 hex digits")
    args = parser.parse_args()

    try:
        key = strx.key_from_hex(args.key) if args.key is not None else None
    except ValueError as error:
        parser.error(str(error))
    try:
        if args.address:
            asyncio.run(follow_device(args.address, key))
        else:
            asyncio.run(list_devices(key))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
