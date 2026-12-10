"""Buat layout peta cetak A2 (peta-cetak/layout-peta-cetak.html) dari data yang sama dengan website.

    pip3 install -r tools/requirements.txt   (sekali saja)
    python3 tools/buat_peta_cetak.py

Lalu buka peta-cetak/layout-peta-cetak.html di Chrome dan Cetak > Simpan sebagai PDF
(ukuran kertas mengikuti layout: A2 mendatar, margin tidak ada, grafis latar dicentang).

Sumber:
- Destinasi dan fasilitas: data/destinasi.csv, data/fasilitas.csv
- Jalan dan sungai: data/osm-jalan-sungai.json (OpenStreetMap)
- Ketinggian: Terrain Tiles (Mapzen, AWS Open Data; data SRTM), disimpan di data/dem-laksana.png
- Ikon: diambil dari index.html supaya sama dengan website
"""
import base64
import io
import json
import math
import os
import re
import urllib.request
from html import escape

import numpy as np
import segno
from PIL import Image

from perbarui_peta import DESA, angka, area
from umum import DATA, KATEGORI, ROOT, SITUS, baca_csv, punya_koordinat, slug

OUT = os.path.join(ROOT, "peta-cetak", "layout-peta-cetak.html")
DEM_PNG, DEM_META = os.path.join(DATA, "dem-laksana.png"), os.path.join(DATA, "dem-laksana.json")

# ---- kertas dan bingkai (mm) ----
PW, PH = 594, 420
MX, MY, MW, MH = 14, 14, 262, 392          # bidang peta
SX, SW = 290, 290                           # sidebar
SC = 20000                                  # skala peta utama
INK, MUTE, SEL = "#13242e", "#55646b", "#d6127e"
f2 = lambda v: f"{v:.2f}"
FK = {"balai": "Kantor desa", "penginapan": "Penginapan", "perpustakaan": "Perpustakaan / taman baca", "masjid": "Tempat ibadah",
      "sekolah": "Sekolah", "sehat": "Layanan kesehatan", "pasar": "Pasar", "parkir": "Parkir", "toilet": "Toilet umum"}

# Peta detail B: kelompok Kahuripan Kamojang (titik-titiknya hanya puluhan meter)
B_ID = {"kelompok-tani-hutan-kth-gunung-kamojang", "kelompok-wanita-tani-kwt-rengganis-76", "kahuripan-kamojang"}
B_SC, BX, BY, BW, BH = 1500, MX + 176, MY + 312, 84, 64
LABEL_B = {  # (dx, dy, anchor[, lebar maks])
    "kelompok-tani-hutan-kth-gunung-kamojang": (0, 8.5, "middle", 28),
    "kelompok-wanita-tani-kwt-rengganis-76": (0, -8, "middle", 40),
    "kahuripan-kamojang": (0, 7.5, "middle", 22),
    "masjid": (0, 5.6, "middle"), "toilet": (0, 5.6, "middle"), "parkir": (3.2, 1, "start"),
}
FLABEL = {"Homestay Abil Shanum": (-7.6, .4, "end")}   # label fasilitas di peta utama
FGESER = {"Homestay Abil Shanum": (-4.6, 0)}           # geser simbol yang tertutup pin destinasi
ribu = lambda n: f"{n:,}".replace(",", ".")


# ================= data =================
def ikon_dari_index():
    """Ambil definisi ikon destinasi dan simbol fasilitas dari index.html."""
    s = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    sw = re.search(r"const SW='([^']*)'", s).group(1)
    dk = re.search(r",DK='([^']*)'", s).group(1)
    def blok(nama):
        b = re.search(r"const " + nama + r"=\{\n(.*?)\n\};", s, re.S).group(1)
        out = {}
        for baris in b.split("\n"):
            m = re.match(r"\s*'?([a-z-]+)'?:\s*([`'])(.*)\2,?\s*$", baris)
            if m:
                out[m.group(1)] = m.group(3).replace("${SW}", sw).replace("${DK}", dk)
        return out
    return blok("IKON"), blok("GLY")


def muat_data():
    dest, fas = baca_csv("destinasi.csv"), baca_csv("fasilitas.csv")
    for r in dest + fas:
        r["lat"], r["lng"] = angka(r.get("lat", "")), angka(r.get("lng", ""))
    cache = json.load(open(os.path.join(DATA, "ketinggian.json")))
    for no, r in enumerate(dest, 1):
        r["no"], r["id"] = no, slug(r["nama"])
        r["mdpl"] = cache.get(f"{r['lat']:.6f},{r['lng']:.6f}") if punya_koordinat(r) else None
    return dest, fas


# ================= proyeksi =================
class Proj:
    """Proyeksi datar sederhana (cukup akurat untuk wilayah beberapa km)."""
    def __init__(self, lat0, lng0, sc, ox, oy):
        self.lat0, self.lng0, self.sc, self.ox, self.oy = lat0, lng0, sc, ox, oy
        self.kx = 111320 * math.cos(math.radians(lat0)) / sc * 1000  # mm per derajat bujur
        self.ky = 110574 / sc * 1000
    def __call__(self, lat, lng):
        return self.ox + (lng - self.lng0) * self.kx, self.oy - (lat - self.lat0) * self.ky
    def inv(self, x, y):
        return self.lat0 - (y - self.oy) / self.ky, self.lng0 + (x - self.ox) / self.kx


# ================= ketinggian =================
def merc(lat, lng, z):
    n = 256 * 2 ** z
    return (lng + 180) / 360 * n, (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n


def siapkan_dem(s, n, w, e, z=14):
    """Unduh Terrain Tiles sekali, simpan sebagai PNG 16-bit (desimeter) di data/."""
    if os.path.exists(DEM_PNG) and os.path.exists(DEM_META):
        meta = json.load(open(DEM_META))
        x0, y0 = merc(n, w, meta["z"]); x1, y1 = merc(s, e, meta["z"])
        if x0 >= meta["px0"] and y0 >= meta["py0"] and x1 <= meta["px0"] + meta["w"] and y1 <= meta["py0"] + meta["h"]:
            return meta, np.asarray(Image.open(DEM_PNG), dtype=np.float64) / 10
    tx0, ty0 = [int(v // 256) for v in merc(n, w, z)]
    tx1, ty1 = [int(v // 256) for v in merc(s, e, z)]
    mos = np.zeros(((ty1 - ty0 + 1) * 256, (tx1 - tx0 + 1) * 256))
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            url = f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{tx}/{ty}.png"
            with urllib.request.urlopen(url, timeout=60) as r:
                a = np.asarray(Image.open(io.BytesIO(r.read())).convert("RGB"), dtype=np.float64)
            mos[(ty - ty0) * 256:(ty - ty0 + 1) * 256, (tx - tx0) * 256:(tx - tx0 + 1) * 256] = a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768
    meta = {"z": z, "px0": tx0 * 256, "py0": ty0 * 256, "w": mos.shape[1], "h": mos.shape[0],
            "sumber": "Terrain Tiles (Mapzen, AWS Open Data), terrarium z14; nilai = ketinggian dalam desimeter"}
    Image.fromarray(np.clip(mos * 10, 0, 65535).astype(np.uint16)).save(DEM_PNG)
    json.dump(meta, open(DEM_META, "w"), indent=1)
    return meta, mos


def sampel(dem, meta, lat, lng):
    """Ketinggian bilinear untuk array lat/lng."""
    z = meta["z"]; n = 256 * 2 ** z
    px = (lng + 180) / 360 * n - meta["px0"] - .5
    la = np.radians(lat)
    py = (1 - np.log(np.tan(la) + 1 / np.cos(la)) / np.pi) / 2 * n - meta["py0"] - .5
    x0 = np.clip(np.floor(px).astype(int), 0, dem.shape[1] - 2); y0 = np.clip(np.floor(py).astype(int), 0, dem.shape[0] - 2)
    fx, fy = np.clip(px - x0, 0, 1), np.clip(py - y0, 0, 1)
    return (dem[y0, x0] * (1 - fx) * (1 - fy) + dem[y0, x0 + 1] * fx * (1 - fy)
            + dem[y0 + 1, x0] * (1 - fx) * fy + dem[y0 + 1, x0 + 1] * fx * fy)


def haluskan(a, r=2, kali=3):
    for _ in range(kali):
        p = np.pad(a, r, mode="edge")
        c = np.cumsum(np.cumsum(p, 0), 1)
        c = np.pad(c, ((1, 0), (1, 0)))
        k = 2 * r + 1
        a = (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)
    return a


RAMP = [(0, (212, 228, 190)), (.25, (230, 235, 196)), (.5, (240, 228, 190)), (.75, (228, 206, 166)), (1, (208, 182, 146))]


def relief(E, piksel_m, hmin, hmax):
    gy, gx = np.gradient(E, piksel_m)
    az, alt = math.radians(315), math.radians(45)
    lx, ly, lz = math.cos(alt) * math.sin(az), math.cos(alt) * math.cos(az), math.sin(alt)
    nz = 1 / np.sqrt(gx ** 2 + gy ** 2 + 1)
    shade = np.clip((-gx * lx + gy * ly + lz) * nz, 0, 1)  # baris bertambah ke selatan
    t = np.clip((E - hmin) / (hmax - hmin), 0, 1)
    rgb = np.zeros(E.shape + (3,))
    for c in range(3):
        rgb[..., c] = np.interp(t, [p for p, _ in RAMP], [col[c] for _, col in RAMP])
    rgb *= (.62 + .5 * shade)[..., None]
    return Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8))


def kontur(E, levels, x0, y0, step):
    """Marching squares + penyambungan segmen jadi garis. Hasil: {level: [[(x,y),...], ...]} dalam mm."""
    H, W = E.shape
    out = {}
    for L in levels:
        b = (E > L).astype(np.int8)
        case = b[1:, :-1] * 8 + b[1:, 1:] * 4 + b[:-1, 1:] * 2 + b[:-1, :-1]  # tl tr br bl (baris 0 = utara)
        js, is_ = np.nonzero((case > 0) & (case < 15))
        TB = {1: ["lb"], 2: ["br"], 3: ["lr"], 4: ["tr"], 5: ["lb", "tr"], 6: ["bt"], 7: ["lt"], 8: ["lt"],
              9: ["bt"], 10: ["lt", "br"], 11: ["tr"], 12: ["lr"], 13: ["br"], 14: ["lb"]}
        segs = []
        for j, i in zip(js.tolist(), is_.tolist()):
            bl, br, tr, tl = E[j, i], E[j, i + 1], E[j + 1, i + 1], E[j + 1, i]
            def tepi(e):
                if e == "b": return ("h", i, j), (i + (L - bl) / (br - bl), j)
                if e == "t": return ("h", i, j + 1), (i + (L - tl) / (tr - tl), j + 1)
                if e == "l": return ("v", i, j), (i, j + (L - bl) / (tl - bl))
                return ("v", i + 1, j), (i + 1, j + (L - br) / (tr - br))
            for s in TB[int(case[j, i])]:
                segs.append((tepi(s[0]), tepi(s[1])))
        adj = {}
        for k, (a, b2) in enumerate(segs):
            adj.setdefault(a[0], []).append(k); adj.setdefault(b2[0], []).append(k)
        used, lines = [False] * len(segs), []
        for k in range(len(segs)):
            if used[k]:
                continue
            used[k] = True
            a, b2 = segs[k]
            line = [a, b2]
            for arah in (1, 0):
                while True:
                    ujung = line[-1] if arah else line[0]
                    nxt = [m for m in adj.get(ujung[0], []) if not used[m]]
                    if not nxt:
                        break
                    m = nxt[0]; used[m] = True
                    p, q = segs[m]
                    lanjut = q if p[0] == ujung[0] else p
                    if arah: line.append(lanjut)
                    else: line.insert(0, lanjut)
            pts = [(x0 + px * step, y0 + py * step) for _, (px, py) in line]
            if len(pts) > 3:
                lines.append(sederhana(pts, .12))
        out[L] = lines
    return out


def sederhana(p, tol):
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]; L = (dx * dx + dy * dy) or 1e-12
    jauh, idx = 0, 0
    for i in range(1, len(p) - 1):
        t = max(0, min(1, ((p[i][0] - a[0]) * dx + (p[i][1] - a[1]) * dy) / L))
        d = math.hypot(p[i][0] - a[0] - t * dx, p[i][1] - a[1] - t * dy)
        if d > jauh:
            jauh, idx = d, i
    return sederhana(p[:idx + 1], tol)[:-1] + sederhana(p[idx:], tol) if jauh > tol else [a, b]


def path_d(pts, tutup=False):
    return "M" + "L".join(f"{f2(x)} {f2(y)}" for x, y in pts) + ("Z" if tutup else "")


def di_poligon(x, y, poly):
    dalam = False
    for i in range(len(poly)):
        (x1, y1), (x2, y2) = poly[i - 1], poly[i]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dalam = not dalam
    return dalam


# ================= simbol dan teks =================
LEBAR_HURUF = {c: .3 for c in "il.,:;'|!()[]"} | {c: .4 for c in "frtjI -"} | {c: .78 for c in "mwMW"}


def lebar(teks, ukuran, tebal=False):
    return sum(LEBAR_HURUF.get(c, .62 if c.isupper() else .53) for c in teks) * ukuran * (1.05 if tebal else 1)


def bungkus(teks, ukuran, maks, tebal=False):
    baris, cur = [], ""
    for kata in teks.split():
        coba = (cur + " " + kata).strip()
        if lebar(coba, ukuran, tebal) <= maks or not cur:
            cur = coba
        else:
            baris.append(cur); cur = kata
    return baris + [cur] if cur else baris


def teks(x, y, isi, ukuran, tebal=False, warna=INK, anchor="start", halo=False, miring=False, extra=""):
    st = f"font-size:{ukuran}px;fill:{warna}" + (";font-weight:800" if tebal else "") + (";font-style:italic" if miring else "")
    kelas = ' class="halo"' if halo else ""
    isi = isi.replace(" · ", "\u2002·\u2002")  # spasi pemisah tidak menyusut
    return f'<text x="{f2(x)}" y="{f2(y)}" text-anchor="{anchor}" style="{st}"{kelas} {extra}>{escape(isi)}</text>'


def pin(x, y, d, r=3.3, badge=True):
    c = KATEGORI[d["kategori"]][1]
    s = (f'<circle cx="{f2(x)}" cy="{f2(y + .3)}" r="{r}" fill="#000" opacity=".25"/>'
         f'<circle cx="{f2(x)}" cy="{f2(y)}" r="{r}" fill="{c}" stroke="#fff" stroke-width="{r * .2:.2f}"/>'
         f'<g transform="translate({f2(x - r * .62)} {f2(y - r * .62)}) scale({r * 1.24 / 16:.4f})" fill="#fff">{IKON.get(d["ikon"], IKON["edukasi"])}</g>')
    if badge:
        bx, by, br = x + r * .78, y - r * .78, r * .5
        s += (f'<circle cx="{f2(bx)}" cy="{f2(by)}" r="{f2(br)}" fill="#fff" stroke="{INK}" stroke-width=".15"/>'
              f'<text x="{f2(bx)}" y="{f2(by + br * .55)}" text-anchor="middle" style="font-size:{f2(br * 1.45)}px;font-weight:800;fill:{INK}">{d["no"]}</text>')
    return s


def fas_simbol(x, y, jenis, s=4.4):
    return (f'<g transform="translate({f2(x - s / 2)} {f2(y - s / 2)})"><rect width="{s}" height="{s}" rx="{s * .22:.2f}" fill="#2a3a42" stroke="#fff" stroke-width="{s * .12:.2f}"/>'
            f'<g transform="translate({s * .14:.2f} {s * .14:.2f}) scale({s * .72 / 16:.4f})" fill="#fff">{GLY.get(jenis, "")}</g></g>')


def qr_path(url, x, y, ukuran):
    q = segno.make(url, error="m")
    m = q.matrix
    n = len(m); sel = ukuran / n
    d = "".join(f"M{f2(x + c * sel)} {f2(y + r * sel)}h{sel + .02:.3f}v{sel + .02:.3f}h-{sel + .02:.3f}z"
                for r, row in enumerate(m) for c, v in enumerate(row) if v)
    return f'<rect x="{f2(x - sel * 2)}" y="{f2(y - sel * 2)}" width="{f2(ukuran + sel * 4)}" height="{f2(ukuran + sel * 4)}" fill="#fff"/><path d="{d}" fill="{INK}"/>'


JALAN = {"utama": dict(c="#d1453b", w=1.25, cas=1.95), "desa": dict(c="#e38b2c", w=.7, cas=1.15),
         "tanah": dict(c="#8a5a2b", w=.5, d="1.6 1"), "setapak": dict(c="#5b3d24", w=.38, d=".2 .9", cap="round")}


def gambar_jalan(osm, proj):
    s = ""
    for w in osm["water"]:
        s += f'<path d="{path_d([proj(a, b) for a, b in w["p"]])}" fill="none" stroke="#3f8fc0" stroke-width="{.9 if w["w"] == "river" else .6}" stroke-linecap="round" stroke-linejoin="round"/>'
    for k in ("setapak", "tanah", "desa", "utama"):
        st = JALAN[k]
        ds = [path_d([proj(a, b) for a, b in r["p"]]) for r in osm["roads"] if r["k"] == k]
        if not ds:
            continue
        d = "".join(ds)
        if st.get("cas"):
            s += f'<path d="{d}" fill="none" stroke="#fff" stroke-width="{st["cas"]}" stroke-linecap="round" stroke-linejoin="round"/>'
        dash = f'stroke-dasharray="{st["d"]}" stroke-linecap="{st.get("cap", "butt")}"' if st.get("d") else 'stroke-linecap="round"'
        s += f'<path d="{d}" fill="none" stroke="{st["c"]}" stroke-width="{st["w"]}" stroke-linejoin="round" {dash}/>'
    return s


def label_dest(x, y, d, ukuran, arah, maks=46, jarak=None):
    """arah = (dx, dy, anchor) relatif titik; garis penunjuk kalau label jauh dari titik."""
    dx, dy, anc = arah[:3]
    if len(arah) > 3:
        maks = arah[3]
    baris = bungkus(d["nama"], ukuran, maks, True)
    s = ""
    lx, ly = x + dx, y + dy
    if jarak is None:
        jarak = math.hypot(dx, dy)
    if jarak > 7:
        s += f'<path d="M{f2(x)} {f2(y)}L{f2(lx - (1 if anc == "start" else -1 if anc == "end" else 0))} {f2(ly - ukuran * .35)}" stroke="{INK}" stroke-width=".25" fill="none"/>'
    y0 = ly - (len(baris) - 1) * ukuran * 1.12 / 2 + ukuran * .35
    for k, b in enumerate(baris):
        s += teks(lx, y0 + k * ukuran * 1.12, b, ukuran, True, INK, anc, True)
    return s


# ================= susun lembar =================
def main():
    global IKON, GLY
    IKON, GLY = ikon_dari_index()
    dest, fas = muat_data()
    osm = json.load(open(os.path.join(DATA, "osm-jalan-sungai.json")))
    titik = [(r["lat"], r["lng"]) for r in dest + fas if punya_koordinat(r)]
    AR = area([DESA] + titik)
    la, lo = [a for a, _ in AR], [b for _, b in AR]
    lat0, lng0 = (min(la) + max(la)) / 2, (min(lo) + max(lo)) / 2
    P = Proj(lat0, lng0, SC, MX + MW / 2, MY + MH / 2)
    n_, w_ = P.inv(MX, MY); s_, e_ = P.inv(MX + MW, MY + MH)
    balai = next((f for f in fas if f["jenis"] == "balai" and punya_koordinat(f)), None)

    # ---- relief ----
    meta, dem = siapkan_dem(s_ - .01, n_ + .01, w_ - .01, e_ + .01)
    RES = 3  # piksel per mm
    xs = MX + (np.arange(MW * RES) + .5) / RES; ys = MY + (np.arange(MH * RES) + .5) / RES
    LAT = (P.lat0 - (ys - P.oy) / P.ky)[:, None] * np.ones((1, len(xs)))
    LNG = (P.lng0 + (xs - P.ox) / P.kx)[None, :] * np.ones((len(ys), 1))
    E = haluskan(sampel(dem, meta, LAT, LNG), 2, 3)
    hmin, hmax = math.floor(E.min() / 50) * 50, math.ceil(E.max() / 50) * 50
    img = relief(E, SC / 1000 / RES, hmin, hmax)
    buf = io.BytesIO(); img.save(buf, "PNG", optimize=True)
    relief_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    Ek = E[::2, ::2]
    garis = kontur(Ek, range(int(hmin) + 50, int(hmax), 50), MX + .5 / RES, MY + .5 / RES, 2 / RES)
    # baris E = dari utara ke selatan, jadi koordinat y kontur sudah benar (y bertambah ke bawah)

    AREA_mm = [P(a, b) for a, b in AR]
    s = []
    s.append(f'<defs><clipPath id="bidang"><rect x="{MX}" y="{MY}" width="{MW}" height="{MH}"/></clipPath>'
             f'<linearGradient id="ramp">' + "".join(f'<stop offset="{p}" stop-color="rgb{c}"/>' for p, c in RAMP) + '</linearGradient></defs>')
    s.append(f'<rect width="{PW}" height="{PH}" fill="#fff"/>')
    s.append('<g clip-path="url(#bidang)">')
    s.append(f'<image href="{relief_uri}" x="{MX}" y="{MY}" width="{MW}" height="{MH}" preserveAspectRatio="none"/>')
    minor = "".join(path_d(l) for L, ls in garis.items() if L % 250 for l in ls)
    indeks = "".join(path_d(l) for L, ls in garis.items() if not L % 250 for l in ls)
    s.append(f'<path d="{minor}" fill="none" stroke="#a8551b" stroke-width=".15" opacity=".55"/>')
    s.append(f'<path d="{indeks}" fill="none" stroke="#a8551b" stroke-width=".35" opacity=".8"/>')
    # label kontur indeks di dalam area
    lab = []
    for L, ls in garis.items():
        if L % 250:
            continue
        for l in ls:
            if len(l) < 6:
                continue
            m = len(l) // 2
            (x1, y1), (x2, y2) = l[m - 1], l[m + 1]
            cx, cy = l[m]
            if not di_poligon(cx, cy, AREA_mm) or any(math.hypot(cx - a, cy - b) < 40 for a, b in lab):
                continue
            ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
            if ang > 90: ang -= 180
            if ang < -90: ang += 180
            lab.append((cx, cy))
            s.append(f'<text transform="translate({f2(cx)} {f2(cy)}) rotate({ang:.1f})" text-anchor="middle" dy=".9" class="halo" style="font-size:2.5px;fill:#8a4a1c">{ribu(L)}</text>')
    # luar area dibuat samar
    s.append(f'<path d="M{MX} {MY}h{MW}v{MH}h-{MW}Z{path_d(AREA_mm, True)}" fill="#fff" fill-rule="evenodd" opacity=".55"/>')
    s.append(gambar_jalan(osm, P))
    s.append(f'<path d="{path_d(AREA_mm, True)}" fill="none" stroke="#7a1050" stroke-width=".5" stroke-dasharray="3 2" opacity=".85"/>')

    # graticule tiap 1 menit
    grat = []
    for k in range(math.ceil(s_ * 60), math.floor(n_ * 60) + 1):
        y = P(k / 60, lng0)[1]; grat.append(("lat", k / 60, y))
        s.append(f'<line x1="{MX}" x2="{MX + MW}" y1="{f2(y)}" y2="{f2(y)}" stroke="{INK}" stroke-width=".12" opacity=".35"/>')
    for k in range(math.ceil(w_ * 60), math.floor(e_ * 60) + 1):
        x = P(lat0, k / 60)[0]; grat.append(("lng", k / 60, x))
        s.append(f'<line y1="{MY}" y2="{MY + MH}" x1="{f2(x)}" x2="{f2(x)}" stroke="{INK}" stroke-width=".12" opacity=".35"/>')

    # arah jalan utama keluar peta (dari papan klien: Majalaya di utara, Samarang Garut di selatan)
    utama = [P(a, b) for r in osm["roads"] if r["k"] == "utama" for a, b in r["p"]]
    dalam = [(x, y) for x, y in utama if MX <= x <= MX + MW and MY <= y <= MY + MH]
    for atas, nama in ((True, "Majalaya"), (False, "Samarang · Kab. Garut")):
        bagian = [p for p in dalam if (p[1] < MY + MH / 2) == atas]
        if not bagian:
            continue
        # titik jalan utama yang paling dekat ke tepi bingkai
        tepi = lambda p: min(p[0] - MX, MX + MW - p[0], p[1] - MY, MY + MH - p[1])
        x, y = min(bagian, key=tepi)
        jarak = {"kiri": x - MX, "kanan": MX + MW - x, "atas": y - MY, "bawah": MY + MH - y}
        sisi = min(jarak, key=jarak.get)
        panah = {"kiri": "◀ ", "kanan": "▶ ", "atas": "▲ ", "bawah": "▼ "}[sisi]
        w = lebar(panah + nama, 3.2, True) + 4
        lx = {"kiri": MX + 3 + w / 2, "kanan": MX + MW - 3 - w / 2}.get(sisi, min(max(x, MX + 3 + w / 2), MX + MW - 3 - w / 2))
        ly = {"atas": MY + 7, "bawah": MY + MH - 4}.get(sisi, min(max(y + (8 if atas else -6), MY + 7), MY + MH - 4))
        s.append(f'<rect x="{f2(lx - w / 2)}" y="{f2(ly - 4)}" width="{f2(w)}" height="5.6" rx="1.2" fill="#fff" opacity=".9"/>')
        s.append(teks(lx, ly, panah + nama, 3.2, True, INK, "middle"))

    # ---- peta detail A: pusat desa (Dusun Bawah) ----
    pusat = [r for r in dest if punya_koordinat(r) and r["lat"] > -7.115] + ([balai] if balai else [])
    A_SC, AX, AY, AW, AH = 6000, MX + 138, MY + 10, 116, 112
    cl_la = [r["lat"] for r in pusat]; cl_lo = [r["lng"] for r in pusat]
    PA = Proj((min(cl_la) + max(cl_la)) / 2, (min(cl_lo) + max(cl_lo)) / 2 + .0002, A_SC, AX + AW / 2, AY + 6 + (AH - 6) / 2)
    xs_ = [P(r["lat"], r["lng"])[0] for r in pusat]; ys_ = [P(r["lat"], r["lng"])[1] for r in pusat]
    bx0, by0, bx1, by1 = min(xs_) - 5, min(ys_) - 5, max(xs_) + 5, max(ys_) + 5
    grupB = [d for d in dest if d["id"] in B_ID and punya_koordinat(d)]
    fasB = [f for f in fas if "Kahuripan" in f["nama"] and punya_koordinat(f)]
    semuaB = grupB + fasB

    # ---- titik destinasi di peta utama ----
    GESER = {}
    LABEL = {  # (dx, dy, anchor)
        "geothermal-information-center": (5.5, 1.2, "start"),
        "kampung-sunda": (-5.2, 1.2, "end"),
        "tirta-anyar-kamojang": (-5.2, -2.5, "end"),
        "kawah-kamojang": (0, 8.2, "middle"),
        "kamojang-bersih-kasih": (-14, 3, "end"),
        "kelompok-tani-hutan-kth-cikondang": (-16, 6, "end"),
        "petik-strawberry-abil-shanum": (4.8, -3.6, "start"),
        "pokja-pustaka-buana-kamojang": (-5.2, 1.4, "end"),
    }
    for f in fas:
        if punya_koordinat(f) and f is not balai and f not in fasB:
            x, y = P(f["lat"], f["lng"]); gx, gy = FGESER.get(f["nama"], (0, 0))
            if gx or gy:
                s.append(f'<path d="M{f2(x)} {f2(y)}L{f2(x + gx)} {f2(y + gy)}" stroke="{INK}" stroke-width=".25"/>')
            s.append(fas_simbol(x + gx, y + gy, f["jenis"], 4))
    for f in fas:
        if f["nama"] in FLABEL and punya_koordinat(f):
            x, y = P(f["lat"], f["lng"]); dx, dy, a = FLABEL[f["nama"]]
            for k2, b in enumerate(f["nama"].replace("Homestay ", "Homestay\n").split("\n")):
                s.append(teks(x + dx, y + dy + k2 * 3, b, 2.7, False, INK, a, True))
    for d in dest:
        if not punya_koordinat(d) or d in pusat or d in grupB:
            continue
        x0, y0 = P(d["lat"], d["lng"]); gx, gy = GESER.get(d["id"], (0, 0))
        if gx or gy:
            s.append(f'<circle cx="{f2(x0)}" cy="{f2(y0)}" r=".6" fill="{INK}"/>')
        s.append(label_dest(x0 + gx, y0 + gy, d, 3.4, LABEL.get(d["id"], (5.2, 1.2, "start"))))
    for d in dest:
        if punya_koordinat(d) and d not in pusat and d not in grupB:
            x0, y0 = P(d["lat"], d["lng"]); gx, gy = GESER.get(d["id"], (0, 0))
            s.append(pin(x0 + gx, y0 + gy, d))
    # kelompok pusat desa: kotak "A" dan titik kecil
    s.append(f'<rect x="{f2(bx0)}" y="{f2(by0)}" width="{f2(bx1 - bx0)}" height="{f2(by1 - by0)}" rx="2" fill="#fff" fill-opacity=".35" stroke="{INK}" stroke-width=".35" stroke-dasharray="1.5 1"/>')
    for r in pusat:
        x, y = P(r["lat"], r["lng"])
        s.append(f'<circle cx="{f2(x)}" cy="{f2(y)}" r="1.1" fill="{KATEGORI[r["kategori"]][1] if r in dest else "#2a3a42"}" stroke="#fff" stroke-width=".3"/>')
    s.append(f'<circle cx="{f2(bx1)}" cy="{f2(by0)}" r="3" fill="{INK}"/>' + teks(bx1, by0 + 1.15, "A", 3.4, True, "#fff", "middle"))
    s.append(f'<path d="M{f2(bx1 + 3)} {f2(by0)}L{AX} {AY + 20}" stroke="{INK}" stroke-width=".3" stroke-dasharray="1.5 1" fill="none"/>')

    # isi peta detail A
    s.append(f'<clipPath id="detailA"><rect x="{AX}" y="{AY}" width="{AW}" height="{AH}" rx="2"/></clipPath>')
    s.append(f'<rect x="{AX + .6}" y="{AY + .8}" width="{AW}" height="{AH}" rx="2" fill="#000" opacity=".18"/>')
    s.append(f'<g clip-path="url(#detailA)"><rect x="{AX}" y="{AY}" width="{AW}" height="{AH}" fill="#f7f5ec"/>')
    # relief yang sama, diperbesar
    k = SC / A_SC
    ix, iy = PA(P.inv(MX, MY)[0], P.inv(MX, MY)[1])
    s.append(f'<image href="{relief_uri}" x="{f2(ix)}" y="{f2(iy)}" width="{f2(MW * k)}" height="{f2(MH * k)}" preserveAspectRatio="none" opacity=".75"/>')
    s.append(gambar_jalan(osm, PA))
    LABEL_A = {"edukasi-bank-sampah-sangkan-amanah": (6, 1.2, "start"), "sukaenak-by-bu-nani-kerupuk-kulit-singkong": (-6, 1.2, "end", 30),
               "balebat-entertainment": (6, 1.2, "start"), "kopi-wanoja": (-6, 1.2, "end"),
               "kuliner-borondong-madu-rasa-putra": (-6, 1.2, "end")}
    GESER_A = {"kopi-wanoja": (-3.4, 0), "balebat-entertainment": (3.4, 0)}
    if balai:
        x, y = PA(balai["lat"], balai["lng"])
        s.append(fas_simbol(x, y, "balai", 5))
        s.append(teks(x + 4, y + 1, balai["nama"], 3.1, True, INK, "start", True))
    for d in pusat:
        if d is balai:
            continue
        x0, y0 = PA(d["lat"], d["lng"]); gx, gy = GESER_A.get(d["id"], (0, 0))
        if gx or gy:
            s.append(f'<circle cx="{f2(x0)}" cy="{f2(y0)}" r=".7" fill="{INK}"/>')
        s.append(label_dest(x0 + gx, y0 + gy, d, 3.3, LABEL_A.get(d["id"], (6, 1.2, "start")), 44))
    for d in pusat:
        if d is not balai:
            x0, y0 = PA(d["lat"], d["lng"]); gx, gy = GESER_A.get(d["id"], (0, 0))
            s.append(pin(x0 + gx, y0 + gy, d, 3.6))
    s.append(f'<rect x="{AX}" y="{AY}" width="{AW}" height="7" fill="{INK}"/>')
    s.append(teks(AX + 3, AY + 5, "A  Pusat desa (Dusun Bawah)", 3.4, True, "#fff"))
    s.append(teks(AX + AW - 3, AY + 5, f"skala 1 : {ribu(A_SC)}", 2.8, False, "#fff", "end"))
    # skala batang detail
    mmpm = 1000 / A_SC
    s.append(f'<rect x="{AX + 4}" y="{AY + AH - 6}" width="{f2(100 * mmpm)}" height="1.4" fill="{INK}"/>'
             + teks(AX + 4 + 100 * mmpm + 1.5, AY + AH - 4.6, "100 m", 2.5))
    s.append('</g>')
    s.append(f'<rect x="{AX}" y="{AY}" width="{AW}" height="{AH}" rx="2" fill="none" stroke="{INK}" stroke-width=".4"/>')
    # kelompok Kahuripan: kotak "B" dan titik kecil
    if semuaB:
        xb = [P(r["lat"], r["lng"])[0] for r in semuaB]; yb = [P(r["lat"], r["lng"])[1] for r in semuaB]
        cx0, cy0, cx1, cy1 = min(xb) - 3, min(yb) - 3, max(xb) + 3, max(yb) + 3
        s.append(f'<rect x="{f2(cx0)}" y="{f2(cy0)}" width="{f2(cx1 - cx0)}" height="{f2(cy1 - cy0)}" rx="1.5" fill="#fff" fill-opacity=".35" stroke="{INK}" stroke-width=".35" stroke-dasharray="1.5 1"/>')
        for r in semuaB:
            x, y = P(r["lat"], r["lng"])
            s.append(f'<circle cx="{f2(x)}" cy="{f2(y)}" r=".9" fill="{KATEGORI[r["kategori"]][1] if r in dest else "#2a3a42"}" stroke="#fff" stroke-width=".25"/>')
        s.append(f'<path d="M{f2(cx1)} {f2(cy0)}L{BX} {BY + 20}" stroke="{INK}" stroke-width=".3" stroke-dasharray="1.5 1" fill="none"/>')
        s.append(f'<circle cx="{f2(cx1)}" cy="{f2(cy0)}" r="3" fill="{INK}"/>' + teks(cx1, cy0 + 1.15, "B", 3.4, True, "#fff", "middle"))
        bla = [r["lat"] for r in semuaB]; blo = [r["lng"] for r in semuaB]
        PB = Proj((min(bla) + max(bla)) / 2, (min(blo) + max(blo)) / 2, B_SC, BX + BW / 2, BY + 7 + (BH - 7) / 2)
        s.append(f'<clipPath id="detailB"><rect x="{BX}" y="{BY}" width="{BW}" height="{BH}" rx="2"/></clipPath>')
        s.append(f'<rect x="{BX + .6}" y="{BY + .8}" width="{BW}" height="{BH}" rx="2" fill="#000" opacity=".18"/>')
        s.append(f'<g clip-path="url(#detailB)"><rect x="{BX}" y="{BY}" width="{BW}" height="{BH}" fill="#f7f5ec"/>')
        k = SC / B_SC
        ix, iy = PB(P.inv(MX, MY)[0], P.inv(MX, MY)[1])
        s.append(f'<image href="{relief_uri}" x="{f2(ix)}" y="{f2(iy)}" width="{f2(MW * k)}" height="{f2(MH * k)}" preserveAspectRatio="none" opacity=".75"/>')
        s.append(gambar_jalan(osm, PB))
        for f in fasB:
            x, y = PB(f["lat"], f["lng"]); dx, dy, a = LABEL_B.get(f["jenis"], (0, 6, "middle"))
            s.append(fas_simbol(x, y, f["jenis"], 4.4) + teks(x + dx, y + dy, f["nama"].replace(" Kahuripan Kamojang", ""), 2.7, True, INK, a, True))
        for d in grupB:
            x0, y0 = PB(d["lat"], d["lng"])
            s.append(label_dest(x0, y0, d, 3.2, LABEL_B.get(d["id"], (0, 7.5, "middle", 30)), jarak=0))
        for d in grupB:
            x0, y0 = PB(d["lat"], d["lng"]); s.append(pin(x0, y0, d, 3.6))
        s.append(f'<rect x="{BX}" y="{BY}" width="{BW}" height="7" fill="{INK}"/>')
        s.append(teks(BX + 3, BY + 5, "B  Kahuripan Kamojang", 3.4, True, "#fff"))
        s.append(teks(BX + BW - 3, BY + 5, f"skala 1 : {ribu(B_SC)}", 2.8, False, "#fff", "end"))
        mmpm = 1000 / B_SC
        s.append(f'<rect x="{BX + 4}" y="{BY + BH - 6}" width="{f2(20 * mmpm)}" height="1.4" fill="{INK}"/>'
                 + teks(BX + 4 + 20 * mmpm + 1.5, BY + BH - 4.6, "20 m", 2.5))
        s.append('</g>')
        s.append(f'<rect x="{BX}" y="{BY}" width="{BW}" height="{BH}" rx="2" fill="none" stroke="{INK}" stroke-width=".4"/>')
    s.append('</g>')  # akhir clip bidang peta

    # ---- bingkai, koordinat, skala ----
    s.append(f'<rect x="{MX}" y="{MY}" width="{MW}" height="{MH}" fill="none" stroke="{INK}" stroke-width=".6"/>')
    s.append(f'<rect x="{MX - 2.2}" y="{MY - 2.2}" width="{MW + 4.4}" height="{MH + 4.4}" fill="none" stroke="{INK}" stroke-width=".25"/>')
    def dms(v, pos, neg):
        a = abs(v); dd = int(a + 1e-9); mm = round((a - dd) * 60)
        if mm == 60: dd, mm = dd + 1, 0
        return f"{dd}°{mm:02d}′ {neg if v < 0 else pos}"
    for jenis, v, p in grat:
        if jenis == "lng":
            s.append(teks(p, MY - 3.6, dms(v, "BT", "BB"), 2.6, False, MUTE, "middle"))
            s.append(teks(p, MY + MH + 6.2, dms(v, "BT", "BB"), 2.6, False, MUTE, "middle"))
        else:
            s.append(f'<text transform="translate({MX - 3.8} {f2(p)}) rotate(-90)" text-anchor="middle" style="font-size:2.6px;fill:{MUTE}">{dms(v, "LU", "LS")}</text>')
            s.append(f'<text transform="translate({MX + MW + 5.6} {f2(p)}) rotate(-90)" text-anchor="middle" style="font-size:2.6px;fill:{MUTE}">{dms(v, "LU", "LS")}</text>')
    bx, by = MX + 4, MY + MH - 27
    s.append(f'<rect x="{bx}" y="{by}" width="84" height="23" rx="2" fill="#fff" opacity=".92"/>')
    s.append(f'<g transform="translate({bx + 9} {by + 3})"><path d="M0 0 5.5 15 0 11.8-5.5 15z" fill="{INK}"/><path d="M0 0 0 11.8-5.5 15z" fill="{MUTE}"/>'
             f'<text x="0" y="19.4" text-anchor="middle" style="font-size:3.8px;font-weight:800;fill:{INK}">U</text></g>')
    mmpm = 1000 / SC; seg = [0, 250, 500, 1000]; sx0, sy0 = bx + 21, by + 10
    for k in range(len(seg) - 1):
        s.append(f'<rect x="{f2(sx0 + seg[k] * mmpm)}" y="{sy0}" width="{f2((seg[k + 1] - seg[k]) * mmpm)}" height="1.8" fill="{"#fff" if k % 2 else INK}" stroke="{INK}" stroke-width=".25"/>')
    for m in seg:
        s.append(teks(sx0 + m * mmpm, sy0 - 1.3, ribu(m) if m < 1000 else "1 km", 2.5, False, INK, "middle"))
    s.append(teks(sx0, sy0 + 7, f"Skala 1 : {ribu(SC)} (cetak A2)", 2.8))

    # ---- sidebar ----
    s.append(teks(SX, MY + 6, "PETA WISATA", 5, True, SEL, extra='letter-spacing=".6"'))
    s.append(teks(SX, MY + 22, "Desa Wisata Laksana", 15, True, INK, extra='letter-spacing="-.3"'))
    s.append(teks(SX, MY + 30, "Kecamatan Ibun · Kabupaten Bandung · Jawa Barat", 4.4, False, MUTE))
    jml = {k: sum(1 for d in dest if d["kategori"] == k) for k in KATEGORI}
    ringkas = ", ".join(f"{n} {KATEGORI[k][0].lower()}" for k, n in jml.items() if n)
    s.append(teks(SX, MY + 36.5, f"{len(dest)} destinasi wisata: {ringkas}.", 3.4, False, INK))
    s.append(f'<line x1="{SX}" x2="{SX + SW}" y1="{MY + 41}" y2="{MY + 41}" stroke="{INK}" stroke-width=".4"/>')
    s.append(teks(SX, MY + 49, "Destinasi wisata", 5, True))
    s.append(teks(SX + SW, MY + 49, "Nomor sama dengan titik di peta", 3, False, MUTE, "end"))
    cols, gap, ch = 4, 3, 29
    rows = math.ceil(len(dest) / cols)
    cw = (SW - gap * (cols - 1)) / cols
    gy0 = MY + 53
    for i, d in enumerate(dest):
        cx = SX + (i % cols) * (cw + gap); cy = gy0 + (i // cols) * (ch + gap)
        warna = KATEGORI[d["kategori"]][1]
        s.append(f'<rect x="{f2(cx)}" y="{f2(cy)}" width="{f2(cw)}" height="{ch}" rx="2.5" fill="#fff" stroke="#d5d5ca" stroke-width=".3"/>')
        s.append(pin(cx + 6.5, cy + 7.2, d, 4.2, badge=False))
        s.append(teks(cx + 6.5, cy + 18.6, str(d["no"]), 6.4, True, warna, "middle"))
        nx = cx + 13.5
        baris = bungkus(d["nama"], 3.6, cw - (nx - cx) - 2.5, True)[:3]
        for k2, b in enumerate(baris):
            s.append(teks(nx, cy + 6.4 + k2 * 4.3, b, 3.6, True))
        yy = cy + 6.4 + len(baris) * 4.3 + .8
        s.append(teks(nx, yy, f"{KATEGORI[d['kategori']][0]} · {d.get('dusun', '')}", 2.8, True, warna))
        if punya_koordinat(d):
            info = []
            if d.get("mdpl"): info.append(f"±{ribu(round(d['mdpl'] / 10) * 10)} mdpl")
            if balai:
                R, rr = 6371, math.pi / 180
                dl, dg = (d["lat"] - balai["lat"]) * rr, (d["lng"] - balai["lng"]) * rr
                x_ = math.sin(dl / 2) ** 2 + math.cos(balai["lat"] * rr) * math.cos(d["lat"] * rr) * math.sin(dg / 2) ** 2
                info.append(f"{2 * R * math.asin(math.sqrt(x_)):.1f} km dari kantor desa".replace(".", ","))
            s.append(teks(nx, yy + 4, " · ".join(info), 2.8, False, MUTE))
        else:
            s.append(teks(nx, yy + 4, "Titik belum dipetakan", 2.8, False, MUTE, miring=True))
    ly = gy0 + rows * ch + (rows - 1) * gap + 9
    s.append(f'<line x1="{SX}" x2="{SX + SW}" y1="{ly - 3}" y2="{ly - 3}" stroke="{INK}" stroke-width=".25"/>')
    s.append(teks(SX, ly + 4, "Legenda", 5, True))
    c1, c2, c3 = SX, SX + 98, SX + 196
    yy = ly + 11
    s.append(teks(c1, yy, "Destinasi wisata (warna = kategori)", 3, True, MUTE))
    for n, (k, (nm, col)) in enumerate(KATEGORI.items()):
        y_ = yy + 5.6 + n * 5.4
        s.append(f'<circle cx="{c1 + 2.4}" cy="{f2(y_ - 1.1)}" r="2.2" fill="{col}" stroke="#fff" stroke-width=".4"/>' + teks(c1 + 7, y_, nm, 3.2))
    y_ = yy + 5.6 + 4 * 5.4 + 3
    s.append(teks(c1, y_, "Fasilitas umum", 3, True, MUTE))
    for n, j in enumerate(dict.fromkeys(f["jenis"] for f in fas if punya_koordinat(f))):
        y2 = y_ + 5.6 + n * 5.4
        s.append(fas_simbol(c1 + 2.4, y2 - 1.1, j, 4) + teks(c1 + 7, y2, FK.get(j, j), 3.2))
    s.append(teks(c2, yy, "Jalan dan perairan", 3, True, MUTE))
    RL = [("utama", "Jalan utama (provinsi/kabupaten)"), ("desa", "Jalan desa / lingkungan"), ("tanah", "Jalan tanah / kebun"), ("setapak", "Jalan setapak")]
    for n, (k, nm) in enumerate(RL):
        y2 = yy + 5.6 + n * 5.4; st = JALAN[k]
        if st.get("cas"):
            s.append(f'<line x1="{c2}" x2="{c2 + 9}" y1="{f2(y2 - 1.1)}" y2="{f2(y2 - 1.1)}" stroke="#ccc" stroke-width="{st["cas"] + .3}"/><line x1="{c2}" x2="{c2 + 9}" y1="{f2(y2 - 1.1)}" y2="{f2(y2 - 1.1)}" stroke="#fff" stroke-width="{st["cas"]}"/>')
        dash = f'stroke-dasharray="{st["d"]}"' if st.get("d") else ""
        s.append(f'<line x1="{c2}" x2="{c2 + 9}" y1="{f2(y2 - 1.1)}" y2="{f2(y2 - 1.1)}" stroke="{st["c"]}" stroke-width="{st["w"]}" {dash}/>' + teks(c2 + 12, y2, nm, 3.2))
    y2 = yy + 5.6 + 4 * 5.4
    s.append(f'<line x1="{c2}" x2="{c2 + 9}" y1="{f2(y2 - 1.1)}" y2="{f2(y2 - 1.1)}" stroke="#3f8fc0" stroke-width=".9" stroke-linecap="round"/>' + teks(c2 + 12, y2, "Sungai", 3.2))
    y2 += 5.4
    s.append(teks(c2 + 4.5, y2, "▲", 3, True, INK, "middle") + teks(c2 + 12, y2, "Arah ke luar peta", 3.2))
    s.append(teks(c3, yy, "Peta dasar", 3, True, MUTE))
    TL = [(f'<line x1="{c3}" x2="{c3 + 9}" y1="Y" y2="Y" stroke="#a8551b" stroke-width=".15"/>', "Garis kontur, interval 50 m"),
          (f'<line x1="{c3}" x2="{c3 + 9}" y1="Y" y2="Y" stroke="#a8551b" stroke-width=".35"/>', "Kontur indeks, tiap 250 m"),
          (f'<line x1="{c3}" x2="{c3 + 9}" y1="Y" y2="Y" stroke="#7a1050" stroke-width=".5" stroke-dasharray="3 2"/>', "Area peta (bukan batas resmi desa)"),
          (f'<rect x="{c3}" y="YR" width="9" height="3" rx=".8" fill="#e8e8e0" stroke="{INK}" stroke-width=".35" stroke-dasharray="1.5 1"/>', "Lihat peta detail A dan B")]
    for n, (g, nm) in enumerate(TL):
        y2 = yy + 5.6 + n * 5.4
        s.append(g.replace("YR", f2(y2 - 2.6)).replace("Y", f2(y2 - 1.1)) + teks(c3 + 12, y2, nm, 3.2))
    y2 = yy + 5.6 + 4 * 5.4 + 1
    s.append(f'<rect x="{c3}" y="{f2(y2 - 2)}" width="90" height="3" rx="1" fill="url(#ramp)" stroke="#c9c9bd" stroke-width=".2"/>')
    s.append(teks(c3, y2 + 5, f"{ribu(hmin)} mdpl", 2.6, False, MUTE) + teks(c3 + 45, y2 + 5, "warna relief", 2.6, False, MUTE, "middle")
             + teks(c3 + 90, y2 + 5, f"{ribu(hmax)} mdpl", 2.6, False, MUTE, "end"))
    # QR utama
    qs = 50; qy = MY + MH - qs; qx = SX
    s.append(qr_path(SITUS, qx + 2, qy + 2, qs - 4))
    s.append(f'<rect x="{qx}" y="{qy}" width="{qs}" height="{qs}" fill="none" stroke="{INK}" stroke-width=".3"/>')
    tx = qx + qs
    s.append(f'<rect x="{tx}" y="{qy}" width="{SW - qs}" height="{qs}" fill="{SEL}"/>')
    s.append(teks(tx + 7, qy + 15, "Pindai untuk peta interaktif", 7.4, True, "#fff"))
    s.append(teks(tx + 7, qy + 25, "Semua destinasi dengan foto, cerita, jam buka, dan petunjuk arah", 3.6, False, "#fff"))
    s.append(teks(tx + 7, qy + 30, "Google Maps langsung dari ponsel.", 3.6, False, "#fff"))
    s.append(teks(tx + 7, qy + 42, SITUS.replace("https://", "").rstrip("/"), 3.4, True, "#fff"))
    # kaki
    s.append(teks(MX, PH - 3, "Data destinasi: survei tim Desa Wisata Laksana (2026) · Jalan dan sungai: © kontributor OpenStreetMap (ODbL) · "
                  "Ketinggian: Terrain Tiles (Mapzen, AWS Open Data; data SRTM) · Koordinat WGS 84 · Disusun Desember 2026", 2.6, False, MUTE))
    s.append(teks(SX + SW, PH - 3, "Skala batang tetap benar bila dicetak di ukuran lain", 2.6, False, MUTE, "end"))

    html = f'''<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<title>Peta Cetak Desa Wisata Laksana</title>
<!-- Dibuat oleh tools/buat_peta_cetak.py. Jangan diedit manual: ubah data atau skripnya, lalu jalankan ulang. -->
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Overpass:ital,wght@0,400;0,600;0,800;1,400&display=swap" rel="stylesheet">
<style>
@page{{size:594mm 420mm;margin:0}}
html,body{{margin:0;background:#fff}}
body{{width:594mm;height:420mm;overflow:hidden;font-family:Overpass,system-ui,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}}
svg{{display:block;width:594mm;height:420mm}}
text{{font-family:Overpass,system-ui,sans-serif}}
.halo{{paint-order:stroke;stroke:#fff;stroke-width:.9px;stroke-linejoin:round}}
</style>
</head>
<body>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {PW} {PH}">
{chr(10).join(s)}
</svg>
</body>
</html>'''
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"Layout dibuat: {os.path.relpath(OUT, ROOT)} ({len(html) // 1024} KB). Relief {hmin}-{hmax} mdpl, "
          f"{sum(len(v) for v in garis.values())} garis kontur.")


if __name__ == "__main__":
    main()
