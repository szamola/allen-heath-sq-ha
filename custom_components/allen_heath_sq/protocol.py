"""SQ MIDI/TCP addressing and streaming NRPN decoder (no HA dependencies)."""
from dataclasses import dataclass
import math
from bisect import bisect_right

PORT = 51325
MIN_DB = -90  # UI sentinel for -infinity (MIDI value 0)
MAX_DB = 10
Address = tuple[int, int]


@dataclass(frozen=True)
class Strip:
    key: str
    name: str
    mute: Address
    level: Address


def build_strips(inputs: list[int], auxes: list[int], matrices: list[int], master: bool = True) -> list[Strip]:
    strips = []
    for numbers, limit in ((inputs, 48), (auxes, 12), (matrices, 6)):
        if len(set(numbers)) != len(numbers) or any(type(n) is not int or not 1 <= n <= limit for n in numbers):
            raise ValueError("Invalid channel selection")
    for n in inputs:
        strips.append(Strip(f"input_{n}", f"Input {n}", (0x00, n-1), (0x40, n-1)))
    if master:
        strips.append(Strip("lr", "LR Master", (0x00, 0x44), (0x4F, 0x00)))
    for n in auxes:
        strips.append(Strip(f"aux_{n}", f"Aux {n}", (0x00, 0x44+n), (0x4F, n)))
    for n in matrices:
        strips.append(Strip(f"matrix_{n}", f"Matrix {n}", (0x00, 0x54+n), (0x4F, 0x10+n)))
    return strips


def _prefix(channel: int, address: Address) -> bytes:
    if not 1 <= channel <= 16 or any(not 0 <= v <= 127 for v in address):
        raise ValueError("Invalid MIDI address")
    status = 0xB0 + channel - 1
    return bytes((status, 0x63, address[0], status, 0x62, address[1]))


def get_message(channel: int, address: Address) -> bytes:
    return _prefix(channel, address) + bytes((0xB0 + channel - 1, 0x60, 0x7F))


def set_message(channel: int, address: Address, value: int) -> bytes:
    if type(value) is not int or not 0 <= value <= 16383:
        raise ValueError("Invalid NRPN value")
    status = 0xB0 + channel - 1
    return _prefix(channel, address) + bytes((status, 0x06, value >> 7, status, 0x26, value & 0x7F))


# Linear mode: documented reference points 0 dB=76/5C, -10 dB=6D/39,
# +10 dB=7F/7F. Values between these follow the high-resolution dB mapping.
UNITY = 0x76 * 128 + 0x5C
SLOPE = (16383 - UNITY) / 10

# Audio Taper is nonlinear. Documented approximate calibration points.
# Each value here is expressed as a 14-bit integer.
AUDIO_POINTS = [
    (-89, 0x01, 0x40), (-85, 0x02, 0), (-80, 0x02, 0x40),
    (-75, 0x03, 0x40), (-70, 0x04, 0), (-65, 0x05, 0),
    (-60, 0x06, 0), (-55, 0x07, 0), (-50, 0x08, 0),
    (-45, 0x0C, 0), (-40, 0x0F, 0x40), (-38, 0x12, 0x40),
    (-36, 0x15, 0x40), (-35, 0x17, 0), (-34, 0x19, 0),
    (-33, 0x1A, 0x40), (-32, 0x1C, 0), (-31, 0x1D, 0x40),
    (-30, 0x1F, 0), (-29, 0x20, 0x40), (-28, 0x22, 0),
    (-27, 0x23, 0x40), (-26, 0x25, 0), (-25, 0x26, 0x40),
    (-24, 0x28, 0x40), (-23, 0x2A, 0), (-22, 0x2B, 0x40),
    (-21, 0x2D, 0), (-20, 0x2E, 0x40), (-19, 0x30, 0),
    (-18, 0x31, 0x40), (-17, 0x33, 0), (-16, 0x34, 0x40),
    (-15, 0x36, 0), (-14, 0x38, 0), (-13, 0x39, 0x40),
    (-12, 0x3B, 0), (-11, 0x3C, 0x40), (-10, 0x3E, 0),
    (-9, 0x41, 0x40), (-8, 0x44, 0x40), (-7, 0x48, 0),
    (-6, 0x4B, 0), (-5, 0x4E, 0x40), (-4, 0x52, 0x40),
    (-3, 0x56, 0x40), (-2, 0x5A, 0x40), (-1, 0x5E, 0),
    (0, 0x62, 0), (1, 0x65, 0x40), (2, 0x69, 0),
    (3, 0x6C, 0x40), (4, 0x70, 0), (5, 0x73, 0x40),
    (6, 0x75, 0x40), (7, 0x78, 0), (8, 0x7A, 0x40), (9, 0x7D, 0),
    (10, 0x7F, 0x40),
]
_AUDIO = [(MIN_DB, 0)] + [(db, c * 128 + f) for db, c, f in AUDIO_POINTS]


def _interp(value: float, points: list[tuple[int, int]]) -> float:
    x = [p[0] for p in points]
    if value <= x[0]:
        return points[0][1]
    if value >= x[-1]:
        return points[-1][1]
    i = bisect_right(x, value)
    a, b = points[i-1], points[i]
    return a[1] + (b[1]-a[1]) * (value-a[0])/(b[0]-a[0])


def db_to_raw(db: float, law: str) -> int:
    if law not in ("linear", "audio") or not math.isfinite(db) or not MIN_DB <= db <= MAX_DB:
        raise ValueError("Invalid level or fader law")
    if db == MIN_DB:
        return 0
    if law == "linear":
        return min(16383, max(1, round(UNITY + db * SLOPE)))
    return min(16320, max(64, round(_interp(db, _AUDIO)/64)*64))


def raw_to_db(raw: int, law: str) -> float:
    if law not in ("linear", "audio") or not 0 <= raw <= 16383:
        raise ValueError("Invalid level or fader law")
    if raw == 0:
        return MIN_DB
    if law == "linear":
        db = (raw - UNITY) / SLOPE
    else:
        db = _interp(raw, [(r, db) for db, r in _AUDIO])
    # Don't display a nonzero raw value as -infinity.
    return round(min(MAX_DB, max(MIN_DB + 1, db)), 1)


class Decoder:
    """Parse MIDI byte streams (including TCP fragmentation/running status).
    Emits complete coarse+fine NRPN values only on the configured MIDI channel.
    """
    def __init__(self, channel: int):
        self.target_status = 0xB0 + channel - 1
        self.status = None
        self.data = []
        self.remaining = 0
        self.sysex = False
        self.msb = self.lsb = self.coarse = None

    def feed(self, chunk: bytes) -> list[tuple[Address, int]]:
        results = []
        for b in chunk:
            if b >= 0xF8:
                continue  # real-time messages can occur between any two bytes
            if b & 0x80:
                self.data = []
                if b == 0xF0:
                    self.sysex = True
                    self.status = None
                elif b == 0xF7:
                    self.sysex = False
                    self.status = None
                elif b >= 0xF0:
                    self.sysex = False
                    self.status = None
                    self.remaining = {0xF1: 1, 0xF2: 2, 0xF3: 1}.get(b, 0)
                else:
                    self.sysex = False
                    self.status = b
                    self.remaining = 0
                continue
            if self.sysex:
                continue
            if self.remaining:
                self.remaining -= 1
                continue
            if self.status is None:
                continue
            self.data.append(b)
            expected = 1 if self.status & 0xF0 in (0xC0, 0xD0) else 2
            if len(self.data) < expected:
                continue
            if self.status == self.target_status:
                item = self._cc(*self.data)
                if item is not None:
                    results.append(item)
            self.data = []
        return results

    def _cc(self, cc: int, value: int):
        if cc == 0x63:
            self.msb = value
            self.lsb = self.coarse = None
        elif cc == 0x62:
            self.lsb = value
            self.coarse = None
        elif cc in (0x64, 0x65):
            # RPN selection invalidates the NRPN.
            self.msb = self.lsb = self.coarse = None
        elif cc == 0x06:
            self.coarse = value
        elif cc == 0x26 and None not in (self.msb, self.lsb, self.coarse):
            return ((self.msb, self.lsb), self.coarse * 128 + value)
        return None
