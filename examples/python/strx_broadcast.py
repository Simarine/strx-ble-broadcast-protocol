"""
Parser for the STRx BLE broadcast, specification v2.0.0.

Turns the payloads of a Simarine device into fields, verifies and decrypts the
tank data, and builds the display name. Nothing here talks to a radio: hand in
the payloads a BLE library gives you, see scan.py for a bleak based scanner.

@see STRx-ble-advertising.md
"""

import struct
from dataclasses import dataclass
from typing import Optional

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESCCM

# Manufacturer data company ID, SIMARINE d.o.o.
COMPANY_ID = 0x1166

# Service data UUID of the scan response
SCAN_RESPONSE_UUID = "ea4a96f3-a497-42a7-a177-f5a0b3214a0e"

# Payload layout, without company ID and UUID
HEADER_VERSION = 1
HEADER_SIZE = 11
MIC_SIZE = 4
TANK_DATA_SIZE = 5
SCAN_RESPONSE_PAYLOAD_SIZE = 5

# PRODUCT_TYPE of tank level sensors and the ADV_DATA_VERSION this parser reads
TANK_PRODUCT_TYPES = range(0x01, 0x10)
TANK_ADV_DATA_VERSION = 1

# Reserved bits b4-7 of MODE_FLAGS must be masked off to read the mode
BEACON_MODE_MASK = 0x0F

# Sentinels for fields that are invalid, not provisioned or not broadcast
LEVEL_INVALID = 0xFFFF
SERIAL_PREFIX_NONE = 0xFFFF
TANK_VOLUME_TOTAL_UNKNOWN = 0xFFFF
TANK_TYPE_UNKNOWN = 0xFF

# BEACON_MODE
BEACON_OFF = 0x00
BEACON_ENCRYPTED = 0x01
BEACON_OPEN = 0x04

BEACON_MODE_NAMES = {
    BEACON_OFF: "Off",
    BEACON_ENCRYPTED: "Encrypted",
    BEACON_OPEN: "Open",
}

PRODUCT_NAMES = {0x01: "STR1", 0x02: "STR2", 0x03: "STR3", 0x04: "STR4", 0x05: "STR5"}

TANK_TYPE_NAMES = {
    0x00: "OTHER",
    0x01: "FRESH_WATER",
    0x02: "GRAY_WATER",
    0x03: "BLACK_WATER",
    0x04: "FUEL",
}

# AES-CCM parameters, fixed by the protocol
KEY_SIZE = 16
NONCE_SIZE = 13


def build_display_name(product_type: int, serial_prefix: int) -> str:
    """
    Name shown to the user, matching the label on the device.

    Args:
        product_type: PRODUCT_TYPE of either packet
        serial_prefix: SERIAL_PREFIX of either packet

    Returns:
        Product and serial, "STRx" for a newer tank sensor and "Simarine" for
        any other product, without the serial if it is not provisioned
    """
    fallback = "STRx" if product_type in TANK_PRODUCT_TYPES else "Simarine"
    product_name = PRODUCT_NAMES.get(product_type, fallback)
    if serial_prefix == SERIAL_PREFIX_NONE:
        return product_name
    return f"{product_name}-{serial_prefix:04d}"


@dataclass
class ScanResponse:
    """Fields of the scan response service data."""

    product_type: int
    protocol_major: int
    protocol_minor: int
    serial_prefix: int

    @property
    def display_name(self) -> str:
        """Name shown to the user."""
        return build_display_name(self.product_type, self.serial_prefix)


@dataclass
class Broadcast:
    """Header of the advertising payload, the same for every product."""

    product_type: int
    serial_prefix: int
    mode_flags: int
    boot_counter: int
    message_counter: int
    adv_data_version: int
    payload: bytes

    @property
    def beacon_mode(self) -> int:
        """BEACON_MODE, the low nibble of MODE_FLAGS."""
        return self.mode_flags & BEACON_MODE_MASK

    @property
    def display_name(self) -> str:
        """Name shown to the user."""
        return build_display_name(self.product_type, self.serial_prefix)


@dataclass
class TankData:
    """Values of a tank level sensor, None if unknown."""

    level_permille: Optional[int]
    volume_total_l: Optional[int]
    tank_type: Optional[int]

    @property
    def tank_type_name(self) -> Optional[str]:
        """Tank type name, None if unknown."""
        if self.tank_type is None:
            return None
        return TANK_TYPE_NAMES.get(self.tank_type, f"0x{self.tank_type:02x}")


def parse_scan_response(payload: bytes) -> ScanResponse:
    """
    Parse the scan response service data.

    Args:
        payload: Service data for SCAN_RESPONSE_UUID, without the UUID

    Returns:
        ScanResponse, trailing bytes are ignored

    Raises:
        ValueError: payload too short
    """
    if len(payload) < SCAN_RESPONSE_PAYLOAD_SIZE:
        raise ValueError(f"scan response payload too short: {len(payload)} bytes")
    return ScanResponse(*struct.unpack("<BBBH", payload[:SCAN_RESPONSE_PAYLOAD_SIZE]))


def parse_broadcast(payload: bytes) -> Broadcast:
    """
    Parse the header of the advertising payload, for any product and data version.

    Args:
        payload: Manufacturer data for COMPANY_ID, without the company ID

    Returns:
        Broadcast, hand it to read_broadcast() for the values

    Raises:
        ValueError: payload too short for the header and the MIC, or another
            HEADER_VERSION
    """
    if len(payload) < HEADER_SIZE + MIC_SIZE:
        raise ValueError(f"advertising payload too short: {len(payload)} bytes")
    if payload[0] != HEADER_VERSION:
        raise ValueError(f"unknown header version: {payload[0]}")
    return Broadcast(
        *struct.unpack("<BHBH", payload[1:7]),
        message_counter=int.from_bytes(payload[7:10], "little"),
        adv_data_version=payload[10],
        payload=bytes(payload),
    )


def decrypt_data(broadcast: Broadcast, key: bytes) -> Optional[bytes]:
    """
    Verify the MIC and decrypt everything between the header and the MIC.

    Args:
        broadcast: Encrypted message
        key: 16 byte encryption key shown in the app

    Returns:
        Decrypted data, None if the MIC did not verify
    """
    header = broadcast.payload[:HEADER_SIZE]
    # SERIAL_PREFIX, BOOT_COUNTER, MESSAGE_COUNTER, padded with zeros
    nonce = (header[2:4] + header[5:10]).ljust(NONCE_SIZE, b"\x00")
    try:
        return AESCCM(key, tag_length=MIC_SIZE).decrypt(nonce, broadcast.payload[HEADER_SIZE:], header)
    except InvalidTag:
        return None


def read_broadcast(broadcast: Broadcast, key: Optional[bytes] = None) -> Optional[TankData]:
    """
    Values of one message, decrypted when the mode calls for it.

    Keeps no state: the caller refuses replays and the downgrade to Open, see
    Device in scan.py.

    Args:
        broadcast: Message to read
        key: 16 byte encryption key, None if the host has none

    Returns:
        TankData, None if the message has no values this host can read: another
        product or data version, broadcast off, no key, or a MIC that did not verify

    Raises:
        ValueError: key is not 16 bytes
    """
    if key is not None and len(key) != KEY_SIZE:
        raise ValueError(f"key must be {KEY_SIZE} bytes, got {len(key)}")
    if broadcast.product_type not in TANK_PRODUCT_TYPES or broadcast.adv_data_version != TANK_ADV_DATA_VERSION:
        return None

    if broadcast.beacon_mode == BEACON_OPEN:
        data = broadcast.payload[HEADER_SIZE:-MIC_SIZE]
    elif broadcast.beacon_mode == BEACON_ENCRYPTED and key is not None:
        data = decrypt_data(broadcast, key)
    else:
        return None
    if data is None or len(data) < TANK_DATA_SIZE:
        return None

    level, volume, tank_type = struct.unpack("<HHB", data[:TANK_DATA_SIZE])
    return TankData(
        level_permille=None if level == LEVEL_INVALID else level,
        volume_total_l=None if volume == TANK_VOLUME_TOTAL_UNKNOWN else volume,
        tank_type=None if tank_type == TANK_TYPE_UNKNOWN else tank_type,
    )


def key_from_hex(text: str) -> bytes:
    """
    Key as the app shows it, 32 hexadecimal digits, first pair is byte 0.

    Args:
        text: Key text, spaces and colons allowed

    Returns:
        16 key bytes

    Raises:
        ValueError: not 32 hexadecimal digits
    """
    digits = text.replace(":", "").replace(" ", "")
    if len(digits) != 2 * KEY_SIZE:
        raise ValueError(f"key must be {2 * KEY_SIZE} hex digits, got {len(digits)}")
    return bytes.fromhex(digits)
