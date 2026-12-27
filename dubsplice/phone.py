"""Kontrolle am Handy: Adresse im eigenen WLAN und der QR-Code dazu.

Der Code trägt nur die Adresse mit dem Schlüssel. Er entsteht hier, ohne fremden Dienst. Größe und Fehlerschutz stehen fest
(Version 5, Stufe L): Das reicht für 106 Zeichen, eine Adresse hat etwa 45.
"""
import ipaddress
import socket

SIZE, DATA, ECC = 37, 108, 26           # Kästchen je Seite, Daten- und Prüfwörter bei Version 5-L


def address():
    """Adresse dieses Rechners im eigenen Netz oder None. Gesendet wird dafür nichts"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))         # reservierte Adresse, sie verrät nur, welche Netzkarte zuständig ist
        ip = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    a = ipaddress.ip_address(ip)
    return ip if a.is_private and not a.is_loopback and not a.is_link_local else None


def _tables():
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x = x << 1 ^ (0x11d if x & 128 else 0)
    exp[255:510] = exp[:255]
    return exp, log


def _check(data):
    """Reed-Solomon-Prüfwörter"""
    exp, log = _tables()
    mul = lambda a, b: exp[log[a] + log[b]] if a and b else 0
    gen = [1]
    for i in range(ECC):
        gen = [mul(a, 1) ^ mul(b, exp[i]) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * ECC
    for i in range(len(data)):
        f = rest[i]
        for k, g in enumerate(gen):
            rest[i + k] ^= mul(g, f)
    return rest[-ECC:]


def code(text):
    """QR-Code als Zeilen aus 0 und 1, ohne Rand"""
    raw = text.encode()
    if len(raw) > DATA - 2:
        raise ValueError("Zu lang für den Code.")
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw) + "0000"
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(DATA - len(words))]
    stream = "".join(f"{b:08b}" for b in words + _check(words)) + "0" * 7
    m = [[None] * SIZE for _ in range(SIZE)]

    def square(y, x, rings):
        n = len(rings) - 1
        for dy in range(-n, n + 1):
            for dx in range(-n, n + 1):
                if 0 <= y + dy < SIZE and 0 <= x + dx < SIZE:
                    m[y + dy][x + dx] = rings[max(abs(dy), abs(dx))]
    for y, x in ((3, 3), (3, SIZE - 4), (SIZE - 4, 3)):
        square(y, x, (1, 1, 0, 1, 0))
    square(30, 30, (1, 0, 1))
    for i in range(8, SIZE - 8):
        m[6][i] = m[i][6] = 1 - i % 2
    m[SIZE - 8][8] = 1
    fmt = 0b01000                            # Stufe L, Muster 0: dunkel getauscht, wo Zeile + Spalte gerade ist
    r = fmt << 10
    for i in range(14, 9, -1):
        if r >> i & 1:
            r ^= 0b10100110111 << i - 10
    f = (fmt << 10 | r) ^ 0b101010000010010
    for i in range(15):
        b = f >> i & 1
        m[i if i < 6 else i + 1 if i < 8 else SIZE - 15 + i][8] = b
        m[8][SIZE - 1 - i if i < 8 else 7 if i == 8 else 14 - i] = b
    k, up = 0, True
    for x in range(SIZE - 1, 0, -2):
        x -= x <= 6
        for y in range(SIZE - 1, -1, -1) if up else range(SIZE):
            for c in (x, x - 1):
                if m[y][c] is None:
                    m[y][c] = int(stream[k]) ^ (y + c + 1) % 2
                    k += 1
        up = not up
    return m
