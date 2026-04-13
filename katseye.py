"""
Katseye Lightstick Controller
Control your KATSEYE OLS lightstick via Bluetooth LE.

Protocol: 9-byte Fanlight v2 format
  [01] [FF] [00] [RR] [GG] [BB] [00] [00] [CHECKSUM]
  Checksum = sum of bytes[2:8] & 0xFF
  Written to characteristic 00010203-0405-0607-0809-0a0b0c0d2b19
"""

import asyncio
import colorsys
from bleak import BleakClient, BleakScanner

LIGHTSTICK_NAME = "KATSEYE OLS"
SERVICE_UUID = "00010203-0405-0607-0809-0a0b0c0d1911"
TX_CHAR_UUID = "00010203-0405-0607-0809-0a0b0c0d2b19"
RX_CHAR_UUID = "00010203-0405-0607-0809-0a0b0c0d2b18"
BATTERY_UUID = "00002a19-0000-1000-8000-00805f9b34fb"


def make_color_cmd(r: int, g: int, b: int) -> bytes:
    """Build a 9-byte color command."""
    r, g, b = max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b))
    cmd = bytearray([0x01, 0xFF, 0x00, r, g, b, 0x00, 0x00, 0x00])
    cmd[8] = sum(cmd[2:8]) & 0xFF
    return bytes(cmd)


class KatseyeLightstick:
    def __init__(self, address: str | None = None):
        self.address = address
        self.client: BleakClient | None = None
        self.device_name: str | None = None

    @staticmethod
    async def scan(timeout: float = 10.0):
        """Scan for nearby Katseye lightsticks. Returns list of (address, name, rssi)."""
        found = []
        devices = await BleakScanner.discover(timeout=timeout, return_adv=True)
        for addr, (device, adv_data) in devices.items():
            name = adv_data.local_name or device.name or ""
            if LIGHTSTICK_NAME.lower() in name.lower():
                found.append((addr, name, adv_data.rssi))
        return found

    async def connect(self, timeout: float = 60.0, on_status=None):
        """Connect to the lightstick by scanning for it by name or address."""
        def status(msg):
            if on_status:
                on_status(msg)

        status("Searching for lightstick...")
        device = None
        elapsed = 0
        while elapsed < timeout:
            if self.address:
                device = await BleakScanner.find_device_by_address(self.address, timeout=10.0)
            else:
                device = await BleakScanner.find_device_by_name(LIGHTSTICK_NAME, timeout=10.0)
            if device:
                break
            elapsed += 10
            status(f"Searching... ({elapsed}s)")

        if not device:
            raise ConnectionError("Lightstick not found. Is it on and in Bluetooth mode?")

        self.address = device.address
        self.device_name = device.name or LIGHTSTICK_NAME
        status(f"Found {self.device_name}, connecting...")

        self.client = BleakClient(device, timeout=30.0)
        await self.client.connect()
        status("Connected!")

    async def disconnect(self):
        if self.client and self.client.is_connected:
            await self.client.disconnect()

    @property
    def is_connected(self):
        return self.client is not None and self.client.is_connected

    async def set_color(self, r: int, g: int, b: int):
        """Set the lightstick to an RGB color."""
        if not self.is_connected:
            raise ConnectionError("Not connected")
        await self.client.write_gatt_char(TX_CHAR_UUID, make_color_cmd(r, g, b), response=False)

    async def set_color_hex(self, hex_color: str):
        """Set color from hex string like '#FF00FF' or 'FF00FF'."""
        hex_color = hex_color.lstrip("#")
        r, g, b = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
        await self.set_color(r, g, b)

    async def set_color_hsv(self, h: float, s: float, v: float):
        """Set color from HSV (h=0-360, s=0-100, v=0-100)."""
        r, g, b = colorsys.hsv_to_rgb(h / 360, s / 100, v / 100)
        await self.set_color(int(r * 255), int(g * 255), int(b * 255))

    async def off(self):
        """Turn off the LEDs."""
        await self.set_color(0, 0, 0)

    async def get_battery(self) -> int | None:
        """Read battery level (0-100). Returns None on failure."""
        if not self.is_connected:
            return None
        try:
            data = await self.client.read_gatt_char(BATTERY_UUID)
            return data[0]
        except Exception:
            return None

    async def test_colors(self):
        """Cycle through test colors."""
        colors = [
            (255, 0, 0), (0, 255, 0), (0, 0, 255),
            (255, 255, 255), (128, 0, 255), (255, 20, 147),
            (0, 255, 255), (255, 255, 0),
        ]
        for r, g, b in colors:
            await self.set_color(r, g, b)
            await asyncio.sleep(1.0)
        await self.set_color(128, 0, 255)


if __name__ == "__main__":
    async def demo():
        stick = KatseyeLightstick()
        await stick.connect()
        print(f"Battery: {await stick.get_battery()}%")
        await stick.test_colors()
        await stick.disconnect()

    asyncio.run(demo())
