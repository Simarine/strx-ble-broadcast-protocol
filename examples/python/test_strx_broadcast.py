"""
Offline checks of the parser and of the host rules in scan.py, no radio needed.

    python -m unittest test_strx_broadcast
"""

import unittest

from cryptography.hazmat.primitives.ciphers.aead import AESCCM

import strx_broadcast as strx
from scan import Device

# Test vectors of the specification
KEY = bytes.fromhex("000102030405060708090A0B0C0D0E0F")
VECTOR_OFF = bytes.fromhex("0101D204000700E8030001FFFFFFFFFF00000000")
VECTOR_ENCRYPTED = bytes.fromhex("0101D204010700E803000199FDE60BA589F07D86")
VECTOR_OPEN = bytes.fromhex("0101D204040700E80300017B02C8000100000000")
VECTOR_DATA = bytes.fromhex("7B02C80001")

WRONG_KEY = bytes(16)
NEW_KEY = bytes(range(16, 32))
SCAN_RESPONSE = bytes.fromhex("01010DD204")


def patched(payload, offset, value):
    """Payload with the bytes at offset replaced."""
    return payload[:offset] + value + payload[offset + len(value):]


def message(mode, boot=7, counter=1000, data=VECTOR_DATA, flags=0, key=KEY):
    """Advertising payload of an STR1, encrypted with key when the mode asks for it."""
    counters = boot.to_bytes(2, "little") + counter.to_bytes(3, "little")
    header = VECTOR_OFF[:4] + bytes([mode | flags]) + counters + VECTOR_OFF[10:11]
    if mode != strx.BEACON_ENCRYPTED:
        return header + data + bytes(4)
    nonce = header[2:4] + counters + bytes(6)
    return header + AESCCM(key, tag_length=4).encrypt(nonce, data, header)


def read(payload, key=None):
    """Parse and read one payload."""
    return strx.read_broadcast(strx.parse_broadcast(payload), key)


class ParseTest(unittest.TestCase):
    def test_header_fields(self):
        broadcast = strx.parse_broadcast(VECTOR_ENCRYPTED)
        self.assertEqual(broadcast.product_type, 1)
        self.assertEqual(broadcast.serial_prefix, 1234)
        self.assertEqual(broadcast.adv_data_version, 1)
        self.assertEqual(broadcast.beacon_mode, strx.BEACON_ENCRYPTED)
        self.assertEqual(broadcast.boot_counter, 7)
        self.assertEqual(broadcast.message_counter, 1000)
        self.assertEqual(broadcast.display_name, "STR1-1234")
        self.assertEqual(broadcast.payload, VECTOR_ENCRYPTED)

    def test_message_counter_is_24_bit(self):
        broadcast = strx.parse_broadcast(message(strx.BEACON_OPEN, counter=0x123456))
        self.assertEqual(broadcast.message_counter, 0x123456)

    def test_short_payload_rejected(self):
        self.assertEqual(strx.parse_broadcast(VECTOR_OPEN[:15]).display_name, "STR1-1234")
        with self.assertRaises(ValueError):
            strx.parse_broadcast(VECTOR_OPEN[:14])

    def test_unknown_header_version_ignored(self):
        payload = patched(VECTOR_OPEN, 0, b"\x02")
        with self.assertRaises(ValueError):
            strx.parse_broadcast(payload)
        device = Device("AA:BB:CC:DD:EE:FF")
        device.update({strx.COMPANY_ID: payload}, {})
        self.assertFalse(device.found)

    def test_scan_response(self):
        rsp = strx.parse_scan_response(SCAN_RESPONSE)
        self.assertEqual((rsp.product_type, rsp.protocol_major, rsp.protocol_minor), (1, 1, 13))
        self.assertEqual(rsp.serial_prefix, 1234)
        self.assertEqual(rsp.display_name, "STR1-1234")
        self.assertEqual(strx.parse_scan_response(SCAN_RESPONSE + b"\x01"), rsp)
        with self.assertRaises(ValueError):
            strx.parse_scan_response(SCAN_RESPONSE[:4])

    def test_display_name(self):
        for product_type, serial_prefix, name in (
                (0x01, 1234, "STR1-1234"), (0x02, 5678, "STR2-5678"), (0x03, 42, "STR3-0042"),
                (0x04, 1234, "STR4-1234"), (0x05, 1234, "STR5-1234"),
                (0x06, 1234, "STRx-1234"), (0x0F, 1234, "STRx-1234"),
                (0x00, 1234, "Simarine-1234"), (0x10, 1234, "Simarine-1234"),
                (0x01, 0xFFFF, "STR1"), (0x10, 0xFFFF, "Simarine")):
            with self.subTest(product_type=product_type, serial_prefix=serial_prefix):
                payload = bytes([strx.HEADER_VERSION, product_type]) + serial_prefix.to_bytes(2, "little") + bytes(11)
                self.assertEqual(strx.parse_broadcast(payload).display_name, name)


class ReadTest(unittest.TestCase):
    def assert_vector_values(self, data):
        self.assertEqual(data, strx.TankData(level_permille=635, volume_total_l=200, tank_type=1))
        self.assertEqual(data.tank_type_name, "FRESH_WATER")

    def test_vectors(self):
        self.assertIsNone(read(VECTOR_OFF, KEY))
        self.assert_vector_values(read(VECTOR_ENCRYPTED, KEY))
        self.assert_vector_values(read(VECTOR_OPEN))

    def test_encrypted_needs_the_right_key(self):
        self.assertIsNone(read(VECTOR_ENCRYPTED))
        self.assertIsNone(read(VECTOR_ENCRYPTED, WRONG_KEY))

    def test_every_byte_is_protected(self):
        # Not offset 0, another HEADER_VERSION is refused before the MIC
        for offset, value in list(enumerate(VECTOR_ENCRYPTED))[1:]:
            with self.subTest(offset=offset):
                self.assertIsNone(read(patched(VECTOR_ENCRYPTED, offset, bytes([value ^ 0x80])), KEY))

    def test_reserved_mode_bits(self):
        # Masked to read the mode, authenticated as transmitted
        self.assert_vector_values(read(message(strx.BEACON_OPEN, flags=0xF0)))
        self.assert_vector_values(read(message(strx.BEACON_ENCRYPTED, flags=0xF0), KEY))

    def test_reserved_modes_have_no_values(self):
        for mode in (0x02, 0x03, 0x05, 0x0F):
            with self.subTest(mode=mode):
                self.assertIsNone(read(message(mode), KEY))

    def test_unknown_values(self):
        data = read(message(strx.BEACON_OPEN, data=b"\xff" * 5))
        self.assertEqual(data, strx.TankData(None, None, None))
        self.assertIsNone(data.tank_type_name)

    def test_device_could_not_encrypt(self):
        self.assertIsNone(read(patched(VECTOR_OFF, 4, b"\x01"), KEY))

    def test_tank_model_not_known_yet(self):
        self.assert_vector_values(read(patched(VECTOR_OPEN, 1, b"\x04")))

    def test_other_product_has_no_values(self):
        self.assertIsNone(read(patched(VECTOR_OPEN, 1, b"\x10")))

    def test_unknown_data_version_keeps_the_name(self):
        payload = patched(VECTOR_OPEN, 10, b"\x02")
        self.assertEqual(strx.parse_broadcast(payload).display_name, "STR1-1234")
        self.assertIsNone(read(payload))

    def test_extra_data_ignored(self):
        data = VECTOR_DATA + b"\xaa\xbb"
        self.assert_vector_values(read(message(strx.BEACON_OPEN, data=data)))
        self.assert_vector_values(read(message(strx.BEACON_ENCRYPTED, data=data), KEY))
        tampered = bytearray(message(strx.BEACON_ENCRYPTED, data=data))
        tampered[16] ^= 0x80
        self.assertIsNone(read(bytes(tampered), KEY))

    def test_truncated_tank_data_has_no_values(self):
        for size in range(15, 20):
            encrypted = message(strx.BEACON_ENCRYPTED, data=VECTOR_DATA[:size - 15])
            for payload in (VECTOR_OPEN[:size], encrypted):
                with self.subTest(size=size, mode=payload[4]):
                    self.assertEqual(len(payload), size)
                    self.assertEqual(strx.parse_broadcast(payload).display_name, "STR1-1234")
                    self.assertIsNone(read(payload, KEY))


class KeyTest(unittest.TestCase):
    def test_key_from_hex(self):
        self.assertEqual(strx.key_from_hex("0001 0203 0405 0607 0809 0a0b 0c0d 0e0f"), KEY)
        for text in ("0001", "0" * 31, "0" * 48, "g" * 32):
            with self.subTest(text=text), self.assertRaises(ValueError):
                strx.key_from_hex(text)

    def test_key_length_checked(self):
        # AES would take 24 and 32 bytes too
        for size in (0, 15, 24, 32):
            with self.subTest(size=size), self.assertRaises(ValueError):
                read(VECTOR_ENCRYPTED, bytes(size))


class DeviceTest(unittest.TestCase):
    """Host rules, @see Device in scan.py."""

    def setUp(self):
        self.device = Device("AA:BB:CC:DD:EE:FF", KEY)

    def receive(self, mode, boot=7, counter=1000, level=635, key=KEY):
        """Hand one message to the device, returns the level it shows, None when it shows none."""
        payload = message(mode, boot, counter, level.to_bytes(2, "little") + VECTOR_DATA[2:], key=key)
        return self.receive_payload(payload)

    def receive_payload(self, payload):
        self.device.update({strx.COMPANY_ID: payload}, {})
        return None if self.device.note else self.device.data.level_permille

    def test_newer_messages_accepted(self):
        for mode in (strx.BEACON_OPEN, strx.BEACON_ENCRYPTED):
            with self.subTest(mode=mode):
                self.device = Device("AA:BB:CC:DD:EE:FF", KEY)
                self.assertEqual(self.receive(mode, 7, 1000, 100), 100)
                self.assertEqual(self.receive(mode, 7, 1001, 200), 200)
                self.assertEqual(self.receive(mode, 8, 0, 300), 300)

    def test_replay_refused(self):
        for mode in (strx.BEACON_OPEN, strx.BEACON_ENCRYPTED):
            with self.subTest(mode=mode):
                self.device = Device("AA:BB:CC:DD:EE:FF", KEY)
                self.receive(mode, 7, 1000, 100)
                self.assertIsNone(self.receive(mode, 7, 999, 200))
                self.assertIsNone(self.receive(mode, 6, 5000, 200))
                self.assertEqual(self.device.data.level_permille, 100)

    def test_repeat_is_normal(self):
        self.receive(strx.BEACON_ENCRYPTED, level=100)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, level=100), 100)

    def test_downgrade_refused(self):
        self.receive(strx.BEACON_ENCRYPTED, counter=1000, level=100)
        for counter in (999, 1000, 1001):
            with self.subTest(counter=counter):
                self.assertIsNone(self.receive(strx.BEACON_OPEN, counter=counter, level=200))
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, counter=1001, level=300), 300)

    def test_open_accepted_after_unverified_encrypted(self):
        for key in (None, WRONG_KEY):
            with self.subTest(key=key):
                self.device = Device("AA:BB:CC:DD:EE:FF", key)
                self.assertIsNone(self.receive(strx.BEACON_ENCRYPTED, counter=1000))
                self.assertEqual(self.receive(strx.BEACON_OPEN, counter=1001, level=200), 200)

    def test_new_key_clears_the_state(self):
        """Factory reset: new key, BOOT_COUNTER starts over."""
        self.receive(strx.BEACON_OPEN, 90, 1000)
        self.receive(strx.BEACON_ENCRYPTED, 90, 1001)
        self.device.set_key(NEW_KEY)
        self.assertEqual(self.receive(strx.BEACON_OPEN, 1, 4, 100), 100)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 1, 5, 200, NEW_KEY), 200)
        self.assertIsNone(self.receive(strx.BEACON_OPEN, 1, 6))

    def test_same_key_clears_nothing(self):
        self.receive(strx.BEACON_OPEN, counter=1000)
        self.device.set_key(KEY)
        self.assertIsNone(self.receive(strx.BEACON_OPEN, counter=999))
        self.receive(strx.BEACON_ENCRYPTED, counter=1001)
        self.device.set_key(KEY)
        self.assertIsNone(self.receive(strx.BEACON_ENCRYPTED, counter=1000))
        self.assertIsNone(self.receive(strx.BEACON_OPEN, counter=1002))

    def test_reset_clears_the_state(self):
        self.receive(strx.BEACON_OPEN, 90, 1000)
        self.assertIsNone(self.receive(strx.BEACON_OPEN, 1, 5))
        self.device.reset()
        self.assertEqual(self.receive(strx.BEACON_OPEN, 1, 5, 100), 100)
        self.receive(strx.BEACON_ENCRYPTED, 90, 1001)
        self.device.reset()
        self.assertEqual(self.receive(strx.BEACON_OPEN, 90, 1002, 200), 200)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 1, 6, 300), 300)

    def test_change_to_encrypted_accepted(self):
        self.assertEqual(self.receive(strx.BEACON_OPEN, counter=1000, level=100), 100)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, counter=1001, level=200), 200)

    def test_forged_message_does_not_move_the_counters(self):
        self.receive(strx.BEACON_ENCRYPTED, 7, 1000, 100)
        forged = patched(message(strx.BEACON_ENCRYPTED, 0xFFFF, 0xFFFFFF), 16, bytes(4))
        self.assertIsNone(self.receive_payload(forged))
        # A repeat of the last genuine message still reads
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 7, 1000, 100), 100)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 7, 1001, 200), 200)

    def test_forged_open_does_not_lock_out_encrypted(self):
        self.receive(strx.BEACON_OPEN, 0xFFFF, 0xFFFFFF)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 7, 1000, 100), 100)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 7, 1001, 200), 200)
        self.assertIsNone(self.receive(strx.BEACON_ENCRYPTED, 7, 1000, 100))
        self.assertEqual(self.device.data.level_permille, 200)
        self.assertEqual(self.receive(strx.BEACON_ENCRYPTED, 8, 1, 300), 300)

    def test_forged_encrypted_does_not_block_open(self):
        self.receive(strx.BEACON_OPEN, counter=1000)
        forged = patched(message(strx.BEACON_ENCRYPTED, 0xFFFF, 0xFFFFFF), 16, bytes(4))
        self.assertIsNone(self.receive_payload(forged))
        self.assertEqual(self.receive(strx.BEACON_OPEN, counter=1001, level=200), 200)

    def test_off_clears_the_values(self):
        self.receive(strx.BEACON_OPEN, counter=1000)
        self.assertIsNone(self.receive(strx.BEACON_OFF, counter=1001))
        self.assertIsNone(self.device.data)

    def test_named_by_either_packet(self):
        self.assertFalse(self.device.found)
        self.device.update({}, {strx.SCAN_RESPONSE_UUID: SCAN_RESPONSE})
        self.assertTrue(self.device.found)
        self.assertEqual(self.device.name, "STR1-1234")
        self.device = Device("AA:BB:CC:DD:EE:FF")
        self.device.update({strx.COMPANY_ID: VECTOR_OPEN}, {})
        self.assertEqual(self.device.name, "STR1-1234")
        self.assertIn("63.5 %", self.device.describe())
        self.assertIn("127.0 l", self.device.describe())

    def test_packets_parsed_separately(self):
        self.device.update({strx.COMPANY_ID: b"\x01\x02"}, {strx.SCAN_RESPONSE_UUID: SCAN_RESPONSE})
        self.assertEqual(self.device.name, "STR1-1234")
        self.device = Device("AA:BB:CC:DD:EE:FF", KEY)
        self.device.update({strx.COMPANY_ID: VECTOR_ENCRYPTED}, {strx.SCAN_RESPONSE_UUID: b"\x01"})
        self.assertEqual(self.device.data.level_permille, 635)

    def test_foreign_payload_ignored(self):
        self.device.update({strx.COMPANY_ID: b"\x01\x02"}, {strx.SCAN_RESPONSE_UUID: b"\x01"})
        self.assertFalse(self.device.found)


if __name__ == "__main__":
    unittest.main()
