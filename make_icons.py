import os
from PIL import Image, ImageDraw

NAVY = (18, 34, 43)
YEL = (255, 214, 10)
OUT = os.path.join("frontend", "public", "icons")
os.makedirs(OUT, exist_ok=True)


def shield(size, pad_ratio):
    img = Image.new("RGB", (size, size), NAVY)
    d = ImageDraw.Draw(img)
    p = size * pad_ratio
    L, R, T, B = p, size - p, p * 0.95, size - p * 0.9
    cx = size / 2
    w = R - L
    pts = [(L, T + w*0.08), (cx, T), (R, T + w*0.08), (R, T + w*0.52),
           (cx + w*0.30, T + w*0.85), (cx, B), (cx - w*0.30, T + w*0.85), (L, T + w*0.52)]
    d.polygon(pts, fill=YEL)
    inner = [(L + w*0.07, T + w*0.15), (cx, T + w*0.07), (R - w*0.07, T + w*0.15), (R - w*0.07, T + w*0.50),
             (cx + w*0.26, T + w*0.80), (cx, B - w*0.06), (cx - w*0.26, T + w*0.80), (L + w*0.07, T + w*0.50)]
    d.polygon(inner, fill=NAVY)
    lw = max(2, int(size * 0.06))
    c1, c2, c3 = (cx - w*0.20, T + w*0.46), (cx - w*0.04, T + w*0.62), (cx + w*0.24, T + w*0.30)
    d.line([c1, c2, c3], fill=YEL, width=lw, joint="curve")
    for pt in (c1, c3):
        d.ellipse([pt[0]-lw/2, pt[1]-lw/2, pt[0]+lw/2, pt[1]+lw/2], fill=YEL)
    return img


shield(512, 0.17).save(os.path.join(OUT, "icon-512.png"))
shield(192, 0.17).save(os.path.join(OUT, "icon-192.png"))
shield(180, 0.17).save(os.path.join(OUT, "apple-touch-icon.png"))
shield(512, 0.27).save(os.path.join(OUT, "icon-maskable-512.png"))
b = Image.new("RGBA", (96, 96), (0, 0, 0, 0))
ImageDraw.Draw(b).polygon([(12, 20), (48, 8), (84, 20), (84, 50), (66, 78), (48, 90), (30, 78), (12, 50)], fill=(255, 255, 255, 255))
b.save(os.path.join(OUT, "badge-96.png"))
print("icons written to", OUT)
