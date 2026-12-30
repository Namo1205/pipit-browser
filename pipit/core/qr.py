"""QR codes for sending an address to a phone. Bytes only, error correction level L."""

# For versions 1 to 40: correction bytes in each block, and the number of blocks
_CORRECTION = (7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28,
               28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30)
_BLOCKS = (1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12,
           13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25)
_MASKS = (lambda x, y: (x + y) % 2, lambda x, y: y % 2, lambda x, y: x % 3,
          lambda x, y: (x + y) % 3, lambda x, y: (x // 3 + y // 2) % 2,
          lambda x, y: x * y % 2 + x * y % 3, lambda x, y: (x * y % 2 + x * y % 3) % 2,
          lambda x, y: ((x + y) % 2 + x * y % 3) % 2)


def _multiply(a, b):
    """In the field with 256 elements that QR codes calculate in."""
    result = 0
    while b:
        if b & 1:
            result ^= a
        a = a << 1 ^ (0x11d if a & 0x80 else 0)
        b >>= 1
    return result


def _correction(data, size):
    divisor, root = [0] * (size - 1) + [1], 1
    for _ in range(size):
        divisor = [_multiply(value, root) ^ (divisor[i + 1] if i + 1 < size else 0)
                   for i, value in enumerate(divisor)]
        root = _multiply(root, 2)
    rest = [0] * size
    for byte in data:
        factor = byte ^ rest.pop(0)
        rest.append(0)
        rest = [value ^ _multiply(part, factor) for value, part in zip(rest, divisor)]
    return rest


def _space(version):
    """Bytes for data and correction together."""
    bits = (16 * version + 128) * version + 64
    if version >= 2:
        marks = version // 7 + 2
        bits -= (25 * marks - 10) * marks - 55
        if version >= 7:
            bits -= 36
    return bits // 8


def _codewords(text):
    """(version, all bytes in the order they are drawn)"""
    data = text.encode()
    for version in range(1, 41):
        size, blocks = _CORRECTION[version - 1], _BLOCKS[version - 1]
        total = _space(version)
        room = total - size * blocks
        length = 8 if version < 10 else 16
        if 4 + length + 8 * len(data) <= 8 * room:
            break
    else:
        raise ValueError("Too long for a QR code")
    bits = f"0100{len(data):0{length}b}" + "".join(f"{byte:08b}" for byte in data)
    bits += "0" * min(4, 8 * room - len(bits))
    bits += "0" * (-len(bits) % 8)
    found = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    found += [(0xec, 0x11)[i % 2] for i in range(room - len(found))]
    short, longer = room // blocks, room % blocks  # The last blocks have one byte more.
    parts, start = [], 0
    for number in range(blocks):
        end = start + short + (number >= blocks - longer)
        parts.append(found[start:end])
        start = end
    checks = [_correction(part, size) for part in parts]
    mixed = [part[i] for i in range(short + 1) for part in parts if i < len(part)]
    return version, mixed + [check[i] for i in range(size) for check in checks]


class _Drawing:
    def __init__(self, version):
        self.size = size = 17 + 4 * version
        self.dark = [[False] * size for _ in range(size)]
        self.fixed = [[False] * size for _ in range(size)]
        for i in range(size):
            self._put(6, i, i % 2 == 0)
            self._put(i, 6, i % 2 == 0)
        for x, y in ((3, 3), (size - 4, 3), (3, size - 4)):
            self._square(x, y, 4, (2, 4))
        if version > 1:
            count = version // 7 + 2
            step = (version * 8 + count * 3 + 5) // (count * 4 - 4) * 2
            places = [size - 7 - i * step for i in range(count - 1)] + [6]
            corners = {(6, 6), (6, places[0]), (places[0], 6)}
            for x in places:
                for y in places:
                    if (x, y) not in corners:
                        self._square(x, y, 2, (1,))
        if version >= 7:
            rest = version
            for _ in range(12):
                rest = rest << 1 ^ (rest >> 11) * 0x1f25
            bits = version << 12 | rest
            for i in range(18):
                a, b = size - 11 + i % 3, i // 3
                self._put(a, b, bits >> i & 1)
                self._put(b, a, bits >> i & 1)
        self.format(0)

    def _put(self, x, y, dark):
        self.dark[y][x], self.fixed[y][x] = bool(dark), True

    def _square(self, x, y, reach, light):
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                if 0 <= x + dx < self.size and 0 <= y + dy < self.size:
                    self._put(x + dx, y + dy, max(abs(dx), abs(dy)) not in light)

    def format(self, mask):
        """Which mask was used, twice around the corners."""
        data = 1 << 3 | mask  # Level L
        rest = data
        for _ in range(10):
            rest = rest << 1 ^ (rest >> 9) * 0x537
        bits = (data << 10 | rest) ^ 0x5412
        size = self.size
        around = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [
            (14 - i, 8) for i in range(9, 15)]
        apart = [(size - 1 - i, 8) for i in range(8)] + [(8, size - 15 + i) for i in range(8, 15)]
        for i in range(15):
            for x, y in (around[i], apart[i]):
                self._put(x, y, bits >> i & 1)
        self._put(8, size - 8, True)

    def fill(self, codewords):
        """Up and down in columns two wide, from the right."""
        bits = [byte >> i & 1 for byte in codewords for i in range(7, -1, -1)]
        place, size = 0, self.size
        for right in [*range(size - 1, 6, -2), 5, 3, 1]:
            upwards = (right + 1) & 2 == 0
            for step in range(size):
                y = size - 1 - step if upwards else step
                for x in (right, right - 1):
                    if not self.fixed[y][x] and place < len(bits):
                        self.dark[y][x] = bool(bits[place])
                        place += 1

    def masked(self, mask):
        self.format(mask)
        test = _MASKS[mask]
        return [[dark ^ (not self.fixed[y][x] and test(x, y) == 0) for x, dark in enumerate(row)]
                for y, row in enumerate(self.dark)]


def _penalty(rows):
    """How hard a drawing is to read: runs, blocks, false corners, and uneven darkness."""
    size, points = len(rows), 0
    for line in (*rows, *map(list, zip(*rows))):
        text = "".join("1" if dark else "0" for dark in line)
        run = 1
        for i in range(1, size + 1):
            if i < size and text[i] == text[i - 1]:
                run += 1
                continue
            points += run - 2 if run >= 5 else 0
            run = 1
        for corner in ("10111010000", "00001011101"):
            points += 40 * sum(text.startswith(corner, i) for i in range(size - 10))
    points += 3 * sum(rows[y][x] == rows[y][x + 1] == rows[y + 1][x] == rows[y + 1][x + 1]
                      for y in range(size - 1) for x in range(size - 1))
    share = sum(map(sum, rows)) * 20 / size ** 2
    return points + 10 * int(abs(share - 10))


def encode(text):
    """Rows of True for dark. Raises ValueError if the text is too long."""
    version, codewords = _codewords(text)
    drawing = _Drawing(version)
    drawing.fill(codewords)
    return min((drawing.masked(mask) for mask in range(8)), key=_penalty)
