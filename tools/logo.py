"""Zeichnet das Logo und erzeugt daraus alle Bilder: Symbole der App, Startbild und SVG-Dateien für README und Website.

Die Form steht nur hier. Nach einer Änderung einmal aufrufen:  .venv/bin/python tools/logo.py"""
import math
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(ROOT, "dubsync", "res")
INK, PAPER, DIM = "#111614", "#ffffff", "#3b4540"
SMALL = 24              # bis zu dieser Größe ohne Pegelbalken, sie verschwimmen dort nur
T = 22                  # Strichstärke des Bogens; das D ist 108 hoch, die Fläche des Symbols 180 mal 180


def arc(cx, cy, r, a, b, n=60):
    """Punkte auf einem Kreis oder einer Ellipse (r = Zahl oder (rx, ry)), Winkel in Grad, 0 = rechts, 90 = unten"""
    rx, ry = r if isinstance(r, tuple) else (r, r)
    return [(cx + rx * math.cos(math.radians(a + (b - a) * i / n)), cy + ry * math.sin(math.radians(a + (b - a) * i / n))) for i in range(n + 1)]


def cut(y, x):
    """Kante des schrägen Schnitts, die oben bei x beginnt"""
    return x - (y - 36) * 0.26


def mark(bars=True):
    """Das D als Liste von Vielecken"""
    out = [[(39, 36), (84, 36), (cut(144, 84), 144), (39, 144)],
           [(96, 36), *arc(93, 90, 54, -87, 90), (cut(144, 96), 144), (cut(144 - T, 96), 144 - T), *arc(93, 90, 54 - T, 90, -90), (cut(36 + T, 96), 36 + T)]]
    return out + [[(x, 90 - h), (x + 7, 90 - h), (x + 7, 90 + h), (x, 90 + h)] for x, h in ((86, 10), (98, 19), (110, 10))] if bars else out


def stroke(p, w=15):
    """Linie der Breite w mit geraden Enden als Vieleck"""
    side = [[], []]
    for i, (x, y) in enumerate(p):
        (x0, y0), (x1, y1) = p[max(0, i - 1)], p[min(len(p) - 1, i + 1)]
        n = math.hypot(x1 - x0, y1 - y0) or 1
        for k, s in enumerate((1, -1)):
            side[k].append((x - s * (y1 - y0) / n * w / 2, y + s * (x1 - x0) / n * w / 2))
    return side[0] + side[1][::-1]


def word():
    """Schriftzug: Vielecke, x-Höhe 0 bis 64, Oberlängen schräg geschnitten wie das D. Rückgabe: (Vielecke, Breite)"""
    box = lambda x, a, b, w=15: [(x, a), (x + w, a), (x + w, b), (x, b)]
    cap = lambda x, a, b: [(x, a + 3), (x + 15, a), (x + 15, b), (x, b)]
    ring = lambda x: [stroke(arc(x, 32, 24.5, 0, 181, 90)), stroke(arc(x, 32, 24.5, 180, 361, 90))]
    s = [*arc(275.25, -5.75, (22.75, 20.75), -27, -270, 90), *arc(275.25, 35.75, (22.75, 20.75), -90, 153, 90)[1:]]
    return [box(0, -34, 64), stroke([(0, -26.5), (34, -26.5), *arc(34, 15, 41.5, -90, 90, 90), (0, 56.5)]),
            stroke([(101.5, 0), (101.5, 32), *arc(126, 32, 24.5, 180, 0, 90), (150.5, 0)]), box(143, 32, 64),
            cap(169, -34, 64), *ring(201), stroke(s), box(318.5, 0, 98), *ring(350.5), cap(393.5, -34, 64), box(420.5, 0, 64), cap(420.5, -28, -12),
            stroke(arc(478.5, 32, 24.5, -48, -312, 90)), box(513, 25.5, 40.5, 49), stroke(arc(537.5, 32, 24.5, 2, -318, 90))], 569.5


def draw(size, shapes, color, scale=1.0, dx=0.0, dy=0.0, over=8):
    """Vielecke mit weichen Kanten auf eine durchsichtige Fläche zeichnen"""
    w, h = size
    m = Image.new("L", (w * over, h * over))
    d = ImageDraw.Draw(m)
    for p in shapes:
        d.polygon([((x * scale + dx) * over, (y * scale + dy) * over) for x, y in p], fill=255)
    return tint(m.resize(size, Image.Resampling.BOX), color)


def tint(mask, color):
    out = Image.new("RGBA", mask.size, color)
    out.putalpha(mask)
    return out


def icon(n, ground=INK, front=PAPER):
    m = Image.new("L", (n * 8, n * 8))
    ImageDraw.Draw(m).rounded_rectangle((0, 0, n * 8 - 1, n * 8 - 1), n * 8 * 40 / 180, fill=255)
    out = tint(m.resize((n, n), Image.Resampling.BOX), ground)
    k = 1.0 if n > SMALL else 1.16                              # winzig füllt das Zeichen die Fläche etwas mehr
    out.alpha_composite(draw((n, n), mark(n > SMALL), front, n / 180 * k, n * (1 - k) / 2, n * (1 - k) / 2))
    return out


def svg(shapes, box, color, more=""):
    d = "".join('<path d="M' + "L".join(f"{x:.1f} {y:.1f}" for x, y in p) + 'Z"/>' for p in shapes)         # je Form ein Pfad: überlappende heben sich sonst auf
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}"><title>DubSplice</title>{more}<g fill="{color}">{d}</g></svg>\n'


def lockup(scale=1.0, dx=0.0, dy=0.0):
    """Zeichen und Schriftzug nebeneinander, 108 hoch"""
    w, n = word()
    return [[((x - 39) * scale + dx, (y - 36) * scale + dy) for x, y in p] for p in mark()] + [[((x + 132) * scale + dx, (y + 40) * scale + dy) for x, y in p] for p in w], (n + 132) * scale


def main():
    save = lambda im, name, **k: im.save(os.path.join(RES, name), **k)
    for n in (16, 32, 48, 256):
        save(icon(n), f"icon_{n}.png", optimize=True)
    for name, sizes, more in (("icon.ico", (16, 20, 24, 32, 40, 48, 64, 128, 256), {}), ("icon_tk.ico", (16, 20, 24, 32, 40, 48, 64, 128), dict(bitmap_format="bmp"))):
        save(icon(sizes[-1]), name, sizes=[(n, n) for n in sizes], append_images=[icon(n) for n in sizes[:-1]], **more)
    # Startbild: Das Zeichen ist erst grau und füllt sich beim Laden
    for name, color in (("logo_grau.png", DIM), ("logo_farbe.png", PAPER)):
        save(draw((150, 150), mark(), color, 1.2, -33, -33), name, optimize=True)
    bg = Image.new("RGBA", (520, 300), INK)
    w, _ = word()
    bg.alpha_composite(draw((520, 300), w, PAPER, 0.44, 210, 124))
    save(bg.convert("RGB"), "splash_bg.png", optimize=True)
    full = bg.copy()
    full.alpha_composite(draw((520, 300), mark(), DIM, 1.2, 7, 24))
    save(full.convert("RGB"), "splash_exe.png", optimize=True)
    for name, color in (("logo_hell.svg", INK), ("logo_dunkel.svg", PAPER)):
        shapes, width = lockup()
        with open(os.path.join(RES, name), "w", encoding="utf-8") as f:
            f.write(svg(shapes, f"-6 -6 {width + 12:.0f} 150", color))
    with open(os.path.join(RES, "icon.svg"), "w", encoding="utf-8") as f:
        f.write(svg(mark(), "0 0 180 180", PAPER, f'<rect width="180" height="180" rx="40" fill="{INK}"/>'))


if __name__ == "__main__":
    main()
