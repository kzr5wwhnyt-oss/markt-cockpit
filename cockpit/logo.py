"""Kursfalke-Logo: Wanderfalke, flach gezeichnet nach den Proportionen eines Fotos von Sumeet Moghe
(Wikimedia Commons, „Peregrine Falcon (male) cropped.jpg“, CC BY-SA 4.0). Farben wie die App."""
import sys
from PIL import Image, ImageDraw
K = 4
def spline(pts, n=14, zu=True):
    P = pts + pts[:3] if zu else [pts[0]] + pts + [pts[-1]]
    out = []
    for i in range(len(P) - 3):
        p0, p1, p2, p3 = P[i:i + 4]
        for s in range(n):
            t = s / n; t2, t3 = t * t, t * t * t
            out.append(tuple(K * .5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2 + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in (0, 1)))
    return out
def kreis(d, c, r, f): d.ellipse([(c[0] - r) * K, (c[1] - r) * K, (c[0] + r) * K, (c[1] + r) * K], fill=f)
UMRISS = [(-40, 800), (60, 690), (150, 600), (205, 505), (245, 420), (320, 330), (400, 287), (480, 270), (560, 276), (630, 302), (680, 342), (708, 382),
          (740, 402), (758, 436), (763, 478), (750, 520), (738, 548), (730, 508), (712, 494), (676, 488), (640, 482), (630, 505), (636, 560), (656, 622),
          (700, 690), (720, 780), (730, 900), (735, 1080), (-40, 1080)]
WANGE = [(298, 606), (306, 528), (346, 474), (410, 456), (466, 470), (492, 522), (496, 582), (470, 640), (428, 664), (378, 660), (328, 640)]
BRUST = [(604, 478), (632, 486), (640, 520), (640, 566), (660, 626), (702, 694), (722, 790), (732, 1080), (500, 1080), (504, 850), (472, 770), (470, 700),
         (500, 660), (536, 624), (576, 604), (598, 560), (602, 510)]
FLUEGEL = [(-40, 830), (90, 722), (170, 706), (252, 708), (334, 726), (420, 752), (488, 800), (512, 870), (514, 1080), (-40, 1080)]
SCHNABEL = [(686, 388), (736, 396), (766, 430), (776, 478), (764, 528), (744, 566), (744, 566), (744, 566), (736, 524), (716, 500), (684, 492), (648, 482), (628, 470), (650, 452), (684, 436)]
WACHSHAUT = [(648, 402), (682, 386), (704, 392), (708, 414), (692, 436), (660, 450), (628, 458), (618, 438)]
Z, OX, OY = 1.3, 90, 205
def zoom(pts): return [((x - OX) * Z, (y - OY) * Z) for x, y in pts]
UMRISS, WANGE, BRUST, FLUEGEL, SCHNABEL, WACHSHAUT = map(zoom, (UMRISS, WANGE, BRUST, FLUEGEL, SCHNABEL, WACHSHAUT))
def zp(c): return ((c[0] - OX) * Z, (c[1] - OY) * Z)
def logo(grund, haube, fluegel, hell, akzent, auge, schnabel, name, gross=1024, nase=(20, 30, 52), spitze=(20, 30, 52)):
    img = Image.new("RGB", (1024 * K, 1024 * K), grund); d = ImageDraw.Draw(img)
    d.polygon(spline(UMRISS, zu=False), fill=haube)
    d.polygon(spline(FLUEGEL, zu=False), fill=fluegel)
    d.polygon(spline(WANGE), fill=hell)
    d.polygon(spline(BRUST, zu=False), fill=hell)
    d.polygon(spline(SCHNABEL), fill=schnabel)
    d.polygon(spline(WACHSHAUT), fill=akzent)
    kreis(d, zp((680, 412)), 9 * Z, nase)                   # Nasenloch
    kreis(d, zp((540, 378)), 58 * Z, akzent)                # gelber Augenring → Orange
    kreis(d, zp((540, 376)), 43 * Z, auge)                  # Auge
    kreis(d, zp((556, 358)), 10 * Z, hell)                  # Lichtpunkt
    d.line(spline(zoom([(604, 465), (640, 476), (676, 486)]), n=10, zu=False), fill=auge, width=int(5 * Z * K))   # Schnabelspalt
    img = img.resize((gross, gross), Image.LANCZOS); img.save(f"{name}-1024.png"); return img
NAVY, ORANGE, HELL = (11, 19, 34), (240, 106, 30), (255, 234, 216)
if __name__ == "__main__":  # erzeugt das App-Symbol (Variante A) – python cockpit/logo.py ZIELORDNER
    ziel = sys.argv[1] if len(sys.argv) > 1 else "."
    A = logo(NAVY, (56, 84, 132), (40, 62, 102), HELL, ORANGE, (6, 10, 20), (150, 168, 198), ziel + "/icon")
    for g in (512, 192, 180):
        A.resize((g, g), Image.LANCZOS).save(f"{ziel}/icon-{g}.png")
