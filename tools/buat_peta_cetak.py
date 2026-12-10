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

# ---- kertas dan tata letak (mm) ----
PW, PH = 594, 420
MX, MY, MH = 14, 14, 392                    # tepi kiri/atas dan tinggi bidang isi
SX, SW = 434, 146                           # sidebar
HEAD = 8                                    # tinggi judul panel
SC = 20000                                  # skala bidang maya untuk relief dan kontur
VX, VY, VW, VH = 0, 0, 320, 440             # bidang maya (mm pada 1 : 20.000), harus mencakup semua panel
INK, MUTE, SEL = "#13242e", "#55646b", "#d6127e"
f2 = lambda v: f"{v:.2f}"

# Panel peta. pilih = destinasi/fasilitas yang masuk panel; geser = (dx, dy) mm untuk memusatkan isi.
OV = dict(x=14, y=14, w=100, h=136)        # peta seluruh wilayah
PANEL = {
    "A": dict(x=122, y=14, w=302, h=136, sc=5000, seg=[0, 50, 100, 200], judul="Dusun Bawah · pusat desa", skala_kanan=True,
              pilih=lambda r: r["lat"] > -7.12, arah=("Majalaya", "Kamojang · Garut")),
    "B": dict(x=14, y=158, w=410, h=248, sc=8000, seg=[0, 100, 200, 400], judul="Kamojang",
              pilih=lambda r: r["lat"] <= -7.12, arah=("Dusun Bawah · Majalaya", "Samarang · Kab. Garut")),
}
# Simbol yang terlalu rapat digeser (dx, dy dalam mm); letak tepatnya tetap ditandai titik kecil dan garis.
GESER = {
    "A": {"kopi-wanoja": (-4, 0), "balebat-entertainment": (4, 0)},
    "B": {"kelompok-tani-hutan-kth-gunung-kamojang": (-5, -14), "kelompok-wanita-tani-kwt-rengganis-76": (0, -15),
          "kahuripan-kamojang": (5.5, -14), "Musala Kahuripan Kamojang": (-10, 8), "Toilet Kahuripan Kamojang": (0, 10),
          "Parkir Kahuripan Kamojang": (10, 8), "Homestay Abil Shanum": (-6.5, 0)},
}
# Letak label: (dx, dy, anchor[, lebar maks]) relatif simbol. Bawaan: di kanan simbol.
LABEL = {
    "A": {"kopi-wanoja": (-5.6, 1.2, "end"), "kuliner-borondong-madu-rasa-putra": (-5.6, 1.2, "end"),
          "pemeliharaan-domba-adu": (-5.6, 1.2, "end")},
    "B": {"kelompok-tani-hutan-kth-gunung-kamojang": (-5.6, 1.2, "end", 44), "kelompok-wanita-tani-kwt-rengganis-76": (0, -6.6, "middle", 80),
          "kamojang-bersih-kasih": (-5.6, 1.2, "end"), "kampung-sunda": (-5.6, 1.2, "end"),
          "Musala Kahuripan Kamojang": (0, 6, "middle"), "Toilet Kahuripan Kamojang": (0, 6, "middle"),
          "Parkir Kahuripan Kamojang": (0, 6, "middle"), "Homestay Abil Shanum": (-3.4, 1.1, "end")},
}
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


def gambar_jalan(osm, proj, f=1.0):
    s = ""
    for w in osm["water"]:
        s += f'<path d="{path_d([proj(a, b) for a, b in w["p"]])}" fill="none" stroke="#3f8fc0" stroke-width="{(.9 if w["w"] == "river" else .6) * f:.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
    for k in ("setapak", "tanah", "desa", "utama"):
        st = JALAN[k]
        ds = [path_d([proj(a, b) for a, b in r["p"]]) for r in osm["roads"] if r["k"] == k]
        if not ds:
            continue
        d = "".join(ds)
        if st.get("cas"):
            s += f'<path d="{d}" fill="none" stroke="#fff" stroke-width="{st["cas"] * f:.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
        dash = f'stroke-dasharray="{st["d"]}" stroke-linecap="{st.get("cap", "butt")}"' if st.get("d") else 'stroke-linecap="round"'
        s += f'<path d="{d}" fill="none" stroke="{st["c"]}" stroke-width="{st["w"] * f:.2f}" stroke-linejoin="round" {dash}/>'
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
def ubah(P, Q):
    """Pemetaan mm di proyeksi P ke mm di proyeksi Q."""
    return lambda x, y: Q(*P.inv(x, y))


def arah_jalan(osm, Q, box, nama_atas, nama_bawah, uk=3.2):
    """Label arah di tempat jalan utama keluar dari bidang peta."""
    x0, y0, w, h = box
    utama = [Q(a, b) for r in osm["roads"] if r["k"] == "utama" for a, b in r["p"]]
    dalam = [(x, y) for x, y in utama if x0 <= x <= x0 + w and y0 <= y <= y0 + h]
    s = []
    for atas, nama in ((True, nama_atas), (False, nama_bawah)):
        bagian = [p for p in dalam if (p[1] < y0 + h / 2) == atas]
        if not bagian or not nama:
            continue
        tepi = lambda p: min(p[0] - x0, x0 + w - p[0], p[1] - y0, y0 + h - p[1])
        x, y = min(bagian, key=tepi)
        jarak = {"kiri": x - x0, "kanan": x0 + w - x, "atas": y - y0, "bawah": y0 + h - y}
        sisi = min(jarak, key=jarak.get)
        panah = {"kiri": "◀ ", "kanan": "▶ ", "atas": "▲ ", "bawah": "▼ "}[sisi]
        lw, hh = lebar(panah + nama, uk, True) + uk * 1.2, uk * 1.75
        lx = {"kiri": x0 + 2 + lw / 2, "kanan": x0 + w - 2 - lw / 2}.get(sisi, min(max(x, x0 + 2 + lw / 2), x0 + w - 2 - lw / 2))
        ly = {"atas": y0 + 2 + hh * .72, "bawah": y0 + h - 2 - hh * .28}.get(sisi, min(max(y + (8 if atas else -6), y0 + 2 + hh), y0 + h - 2))
        s.append(f'<rect x="{f2(lx - lw / 2)}" y="{f2(ly - hh * .72)}" width="{f2(lw)}" height="{f2(hh)}" rx="1" fill="#fff" opacity=".92"/>')
        s.append(teks(lx, ly, panah + nama, uk, True, INK, "middle"))
    return "".join(s)


def skala_kotak(x, y, sc, seg, uk=1):
    """Kotak putih berisi panah utara dan skala batang, pojok kiri atas di (x, y)."""
    mmpm = 1000 / sc
    lb = seg[-1] * mmpm
    w, h = (lb + 30) * 1, 17 * uk
    s = [f'<rect x="{f2(x)}" y="{f2(y)}" width="{f2(w)}" height="{f2(h)}" rx="1.5" fill="#fff" opacity=".92"/>']
    s.append(f'<g transform="translate({f2(x + 7)} {f2(y + 2.2)}) scale({.72 * uk:.2f})"><path d="M0 0 5.5 15 0 11.8-5.5 15z" fill="{INK}"/><path d="M0 0 0 11.8-5.5 15z" fill="{MUTE}"/>'
             f'<text x="0" y="19.6" text-anchor="middle" style="font-size:3.8px;font-weight:800;fill:{INK}">U</text></g>')
    sx0, sy0 = x + 16, y + 7.5 * uk
    for k in range(len(seg) - 1):
        s.append(f'<rect x="{f2(sx0 + seg[k] * mmpm)}" y="{f2(sy0)}" width="{f2((seg[k + 1] - seg[k]) * mmpm)}" height="1.6" fill="{"#fff" if k % 2 else INK}" stroke="{INK}" stroke-width=".25"/>')
    for m in seg:
        lbl = ribu(m) if m < 1000 else f"{m / 1000:g} km".replace(".", ",")
        s.append(teks(sx0 + m * mmpm, sy0 - 1.2, lbl if m != seg[-1] or m >= 1000 else f"{lbl} m", 2.4, False, INK, "middle"))
    s.append(teks(sx0, sy0 + 6.2, f"Skala 1 : {ribu(sc)}", 2.7, True))
    return "".join(s)


def jarak_km(a, b):
    R, rr = 6371, math.pi / 180
    dl, dg = (a["lat"] - b["lat"]) * rr, (a["lng"] - b["lng"]) * rr
    x_ = math.sin(dl / 2) ** 2 + math.cos(b["lat"] * rr) * math.cos(a["lat"] * rr) * math.sin(dg / 2) ** 2
    return 2 * R * math.asin(math.sqrt(x_))


def main():
    global IKON, GLY
    IKON, GLY = ikon_dari_index()
    dest, fas = muat_data()
    osm = json.load(open(os.path.join(DATA, "osm-jalan-sungai.json")))
    titik = [(r["lat"], r["lng"]) for r in dest + fas if punya_koordinat(r)]
    AR = area([DESA] + titik)
    la, lo = [a for a, _ in AR], [b for _, b in AR]
    lat0, lng0 = (min(la) + max(la)) / 2, (min(lo) + max(lo)) / 2
    # bidang maya 1 : 20.000 untuk menghitung relief dan kontur sekali saja; tiap panel memetakan ulang
    P = Proj(lat0, lng0, SC, VX + VW / 2, VY + VH / 2)
    n_, w_ = P.inv(VX, VY); s_, e_ = P.inv(VX + VW, VY + VH)
    balai = next((f for f in fas if f["jenis"] == "balai" and punya_koordinat(f)), None)

    # ---- relief dan kontur ----
    meta, dem = siapkan_dem(s_ - .01, n_ + .01, w_ - .01, e_ + .01)
    RES = 3  # piksel per mm pada 1 : 20.000
    xs = VX + (np.arange(VW * RES) + .5) / RES; ys = VY + (np.arange(VH * RES) + .5) / RES
    LAT = (P.lat0 - (ys - P.oy) / P.ky)[:, None] * np.ones((1, len(xs)))
    LNG = (P.lng0 + (xs - P.ox) / P.kx)[None, :] * np.ones((len(ys), 1))
    E = haluskan(sampel(dem, meta, LAT, LNG), 2, 3)
    hmin, hmax = math.floor(E.min() / 50) * 50, math.ceil(E.max() / 50) * 50
    img = relief(E, SC / 1000 / RES, hmin, hmax)
    buf = io.BytesIO(); img.save(buf, "PNG", optimize=True)
    relief_uri = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
    garis = kontur(E[::2, ::2], range(int(hmin) + 50, int(hmax), 50), VX + .5 / RES, VY + .5 / RES, 2 / RES)

    s = [f'<defs><linearGradient id="ramp">' + "".join(f'<stop offset="{p}" stop-color="rgb{c}"/>' for p, c in RAMP) + '</linearGradient></defs>',
         f'<rect width="{PW}" height="{PH}" fill="#fff"/>']

    def dasar(Q, box, cid, f_jalan=1.0, f_garis=1.0, pins=(), label_kontur=True):
        """Latar satu panel: relief, kontur, area samar, jalan, sungai. Grup clip dibiarkan terbuka."""
        x, y, w, h = box
        out = [f'<clipPath id="{cid}"><rect x="{f2(x)}" y="{f2(y)}" width="{f2(w)}" height="{f2(h)}"/></clipPath>',
               f'<g clip-path="url(#{cid})"><rect x="{f2(x)}" y="{f2(y)}" width="{f2(w)}" height="{f2(h)}" fill="#f7f5ec"/>']
        k = SC / Q.sc
        ix, iy = Q(*P.inv(VX, VY))
        out.append(f'<image href="{relief_uri}" x="{f2(ix)}" y="{f2(iy)}" width="{f2(VW * k)}" height="{f2(VH * k)}" preserveAspectRatio="none"/>')
        T = ubah(P, Q)
        dalam = lambda px, py, m=0: x + m <= px <= x + w - m and y + m <= py <= y + h - m
        garisQ = {L: [[T(*p) for p in l] for l in ls] for L, ls in garis.items()}
        minor = "".join(path_d(l) for L, ls in garisQ.items() if L % 250 for l in ls if any(dalam(*p) for p in l))
        indeks = "".join(path_d(l) for L, ls in garisQ.items() if not L % 250 for l in ls if any(dalam(*p) for p in l))
        out.append(f'<path d="{minor}" fill="none" stroke="#a8551b" stroke-width="{.18 * f_garis:.2f}" opacity=".55"/>')
        out.append(f'<path d="{indeks}" fill="none" stroke="#a8551b" stroke-width="{.4 * f_garis:.2f}" opacity=".8"/>')
        AQ = [Q(a, b) for a, b in AR]
        if label_kontur:
            lab = []
            for L, ls in garisQ.items():
                if L % 250:
                    continue
                for l in ls:
                    for m in range(3, len(l) - 3, 2):
                        cx, cy = l[m]
                        if (not dalam(cx, cy, 14) or not di_poligon(cx, cy, AQ) or any(math.hypot(cx - a, cy - b) < 55 for a, b in lab)
                                or any(math.hypot(cx - a, cy - b) < 14 for a, b in pins)):
                            continue
                        (x1, y1), (x2, y2) = l[m - 1], l[m + 1]
                        ang = math.degrees(math.atan2(y2 - y1, x2 - x1))
                        ang = ang - 180 if ang > 90 else ang + 180 if ang < -90 else ang
                        lab.append((cx, cy))
                        out.append(f'<text transform="translate({f2(cx)} {f2(cy)}) rotate({ang:.1f})" text-anchor="middle" dy=".9" class="halo" style="font-size:2.6px;fill:#8a4a1c">{ribu(L)} m</text>')
                        break
        out.append(f'<path d="M{f2(x)} {f2(y)}h{f2(w)}v{f2(h)}h-{f2(w)}Z{path_d(AQ, True)}" fill="#fff" fill-rule="evenodd" opacity=".55"/>')
        out.append(gambar_jalan(osm, Q, f_jalan))
        out.append(f'<path d="{path_d(AQ, True)}" fill="none" stroke="#7a1050" stroke-width="{.5 * f_garis:.2f}" stroke-dasharray="3 2" opacity=".85"/>')
        return out

    # ---- panel detail ----
    tdest = [d for d in dest if punya_koordinat(d)]
    tfas = [f for f in fas if punya_koordinat(f)]
    for kode, pn in PANEL.items():
        pn["d"] = [d for d in tdest if pn["pilih"](d)]
        pn["f"] = [f for f in tfas if pn["pilih"](f)]
        for r in pn["d"] + pn["f"]:
            r["peta"] = kode
        tt = [(r["lat"], r["lng"]) for r in pn["d"] + pn["f"]]
        gx, gy = pn.get("geser", (0, 0))
        pn["Q"] = Proj((min(a for a, _ in tt) + max(a for a, _ in tt)) / 2, (min(b for _, b in tt) + max(b for _, b in tt)) / 2, pn["sc"],
                       pn["x"] + pn["w"] / 2 + gx, pn["y"] + HEAD + (pn["h"] - HEAD) / 2 + gy)

    for kode, pn in PANEL.items():
        Q = pn["Q"]; G = GESER.get(kode, {}); L = LABEL.get(kode, {})
        box = (pn["x"], pn["y"] + HEAD, pn["w"], pn["h"] - HEAD)
        pos = {}
        for r in pn["d"] + pn["f"]:
            kunci = r.get("id") or r["nama"]
            x, y = Q(r["lat"], r["lng"]); gx, gy = G.get(kunci, (0, 0))
            pos[kunci] = (x, y, x + gx, y + gy)
        s.extend(dasar(Q, box, f"panel{kode}", pn.get("f_jalan", 1.2), 1.0, [(p[2], p[3]) for p in pos.values()]))
        s.append(arah_jalan(osm, Q, box, *pn["arah"]))
        for kunci, (x, y, px, py) in pos.items():
            if (px, py) != (x, y):
                s.append(f'<path d="M{f2(x)} {f2(y)}L{f2(px)} {f2(py)}" stroke="{INK}" stroke-width=".3"/><circle cx="{f2(x)}" cy="{f2(y)}" r=".8" fill="{INK}" stroke="#fff" stroke-width=".25"/>')
        for f in pn["f"]:
            _, _, px, py = pos[f["nama"]]
            nama = f["nama"].replace(" Kahuripan Kamojang", "")
            dx, dy, anc = L.get(f["nama"], (3.8, 1.1, "start"))
            s.append(fas_simbol(px, py, f["jenis"], 4.8))
            for k2, b in enumerate(bungkus(nama, 3, 44, True)):
                s.append(teks(px + dx, py + dy + k2 * 3.4, b, 3, True, "#2a3a42", anc, True))
        for d in pn["d"]:
            _, _, px, py = pos[d["id"]]
            s.append(label_dest(px, py, d, 3.6, L.get(d["id"], (5.6, 1.2, "start")), 50, jarak=0))
        for d in pn["d"]:
            _, _, px, py = pos[d["id"]]
            s.append(pin(px, py, d, 3.9))
        lk = pn["seg"][-1] * 1000 / pn["sc"] + 30
        s.append(skala_kotak(pn["x"] + pn["w"] - 3 - lk if pn.get("skala_kanan") else pn["x"] + 3, pn["y"] + pn["h"] - 20, pn["sc"], pn["seg"]))
        s.append('</g>')
        s.append(f'<rect x="{pn["x"]}" y="{pn["y"]}" width="{pn["w"]}" height="{HEAD}" fill="{INK}"/>')
        s.append(f'<circle cx="{pn["x"] + 5.5}" cy="{pn["y"] + HEAD / 2}" r="3.2" fill="#fff"/>' + teks(pn["x"] + 5.5, pn["y"] + HEAD / 2 + 1.35, kode, 3.8, True, INK, "middle"))
        s.append(teks(pn["x"] + 11.5, pn["y"] + 5.6, pn["judul"], 4.2, True, "#fff"))
        s.append(teks(pn["x"] + pn["w"] - 3, pn["y"] + 5.6, f"skala 1 : {ribu(pn['sc'])}", 3, False, "#fff", "end"))
        s.append(f'<rect x="{pn["x"]}" y="{pn["y"]}" width="{pn["w"]}" height="{pn["h"]}" fill="none" stroke="{INK}" stroke-width=".5"/>')

    # ---- peta seluruh wilayah ----
    tinggi_m = (max(la) - min(la)) * 110574; lebar_m = (max(lo) - min(lo)) * 111320 * math.cos(math.radians(lat0))
    sc_ov = math.ceil(max(tinggi_m / (OV["h"] - HEAD - 8), lebar_m / (OV["w"] - 8)) * 1000 / 5000) * 5000
    Qo = Proj(lat0, lng0, sc_ov, OV["x"] + OV["w"] / 2, OV["y"] + HEAD + (OV["h"] - HEAD) / 2)
    box = (OV["x"], OV["y"] + HEAD, OV["w"], OV["h"] - HEAD)
    s.extend(dasar(Qo, box, "ikhtisar", .45, .6, label_kontur=False))
    for kode, pn in PANEL.items():
        q = ubah(pn["Q"], Qo)
        (ax, ay), (bx, by) = q(pn["x"], pn["y"] + HEAD), q(pn["x"] + pn["w"], pn["y"] + pn["h"])
        s.append(f'<rect x="{f2(ax)}" y="{f2(ay)}" width="{f2(bx - ax)}" height="{f2(by - ay)}" fill="#fff" fill-opacity=".25" stroke="{INK}" stroke-width=".45"/>')
        s.append(f'<circle cx="{f2(bx)}" cy="{f2(ay)}" r="2.6" fill="{INK}"/>' + teks(bx, ay + 1.05, kode, 3, True, "#fff", "middle"))
    for d in tdest:
        x, y = Qo(d["lat"], d["lng"])
        s.append(f'<circle cx="{f2(x)}" cy="{f2(y)}" r=".9" fill="{KATEGORI[d["kategori"]][1]}" stroke="#fff" stroke-width=".25"/>')
    s.append(arah_jalan(osm, Qo, box, "Majalaya", "Samarang · Garut", 2.6))
    s.append(skala_kotak(OV["x"] + 2, OV["y"] + OV["h"] - 19, sc_ov, [0, 500, 1000], .95))
    s.append('</g>')
    s.append(f'<rect x="{OV["x"]}" y="{OV["y"]}" width="{OV["w"]}" height="{HEAD}" fill="{INK}"/>')
    s.append(teks(OV["x"] + 3, OV["y"] + 5.6, "Seluruh wilayah", 4.2, True, "#fff"))
    s.append(f'<rect x="{OV["x"]}" y="{OV["y"]}" width="{OV["w"]}" height="{OV["h"]}" fill="none" stroke="{INK}" stroke-width=".5"/>')

    # ---- sidebar ----
    s.append(teks(SX, MY + 5, "PETA WISATA", 4.4, True, SEL, extra='letter-spacing=".5"'))
    s.append(teks(SX, MY + 17, "Desa Wisata Laksana", 11.5, True, INK, extra='letter-spacing="-.3"'))
    s.append(teks(SX, MY + 23.5, "Kecamatan Ibun · Kabupaten Bandung · Jawa Barat", 3.5, False, MUTE))
    jml = {k: sum(1 for d in dest if d["kategori"] == k) for k in KATEGORI}
    s.append(teks(SX, MY + 29, f"{len(dest)} destinasi wisata: " + ", ".join(f"{n} {KATEGORI[k][0].lower()}" for k, n in jml.items() if n) + ".", 3, False, INK))
    s.append(f'<line x1="{SX}" x2="{SX + SW}" y1="{MY + 33}" y2="{MY + 33}" stroke="{INK}" stroke-width=".4"/>')
    y = MY + 41
    s.append(teks(SX, y, "Destinasi wisata", 4.6, True) + teks(SX + SW, y, "huruf = panel peta", 2.7, False, MUTE, "end"))
    y += 4.5
    RH = 8.7
    for d in dest:
        warna = KATEGORI[d["kategori"]][1]
        cy = y + RH / 2
        s.append(pin(SX + 3.3, cy, d, 3.3, badge=False))
        s.append(teks(SX + 14.2, cy + 1.4, str(d["no"]), 4.2, True, warna, "end"))
        s.append(teks(SX + 16.4, cy - .2, d["nama"], 3.5, True))
        info = [KATEGORI[d["kategori"]][0], d.get("dusun", "")]
        if d.get("mdpl"): info.append(f"±{ribu(round(d['mdpl'] / 10) * 10)} mdpl")
        if balai and punya_koordinat(d): info.append(f"{jarak_km(d, balai):.1f} km dari kantor desa".replace(".", ","))
        s.append(teks(SX + 16.4, cy + 3.4, " · ".join(info), 2.6, False, MUTE))
        if d.get("peta"):
            s.append(f'<rect x="{f2(SX + SW - 5)}" y="{f2(cy - 2.5)}" width="5" height="5" rx="1" fill="{INK}"/>' + teks(SX + SW - 2.5, cy + 1.05, d["peta"], 3, True, "#fff", "middle"))
        else:
            s.append(teks(SX + SW, cy + 1, "belum dipetakan", 2.5, False, MUTE, "end", miring=True))
        y += RH
    y += 6
    s.append(teks(SX, y, "Fasilitas umum", 4.6, True)); y += 3
    for f in fas:
        cy = y + 2.6
        s.append(fas_simbol(SX + 3.3, cy - .1, f["jenis"], 4.6) + teks(SX + 8.6, cy + 1.1, f["nama"], 3.3, False))
        if f.get("peta"):
            s.append(f'<rect x="{f2(SX + SW - 5)}" y="{f2(cy - 2.5)}" width="5" height="5" rx="1" fill="{INK}"/>' + teks(SX + SW - 2.5, cy + 1.05, f["peta"], 3, True, "#fff", "middle"))
        else:
            s.append(teks(SX + SW, cy + 1, "lokasi belum dipetakan", 2.5, False, MUTE, "end", miring=True))
        y += 6
    y += 5
    s.append(f'<line x1="{SX}" x2="{SX + SW}" y1="{y - 3}" y2="{y - 3}" stroke="{INK}" stroke-width=".25"/>')
    s.append(teks(SX, y + 3.5, "Legenda", 4.6, True)); y += 9
    c1, c2 = SX, SX + 74
    s.append(teks(c1, y, "Destinasi wisata (warna = kategori)", 2.7, True, MUTE))
    for n, (k, (nm, col)) in enumerate(KATEGORI.items()):
        y_ = y + 5 + n * 4.6
        s.append(f'<circle cx="{c1 + 2.2}" cy="{f2(y_ - 1)}" r="2" fill="{col}" stroke="#fff" stroke-width=".4"/>' + teks(c1 + 6.5, y_, nm, 3))
    y_ = y + 5 + 4 * 4.6
    s.append(f'<circle cx="{c1 + 2.2}" cy="{f2(y_ - 1)}" r=".8" fill="{INK}"/>' + teks(c1 + 6.5, y_, "Letak tepat bila simbol digeser", 3))
    s.append(teks(c2, y, "Jalan dan perairan", 2.7, True, MUTE))
    RL = [("utama", "Jalan utama"), ("desa", "Jalan desa / lingkungan"), ("tanah", "Jalan tanah / kebun"), ("setapak", "Jalan setapak")]
    for n, (k, nm) in enumerate(RL):
        y2 = y + 5 + n * 4.6; st = JALAN[k]; yl = f2(y2 - 1)
        if st.get("cas"):
            s.append(f'<line x1="{c2}" x2="{c2 + 8}" y1="{yl}" y2="{yl}" stroke="#ccc" stroke-width="{st["cas"] + .3}"/><line x1="{c2}" x2="{c2 + 8}" y1="{yl}" y2="{yl}" stroke="#fff" stroke-width="{st["cas"]}"/>')
        dash = f'stroke-dasharray="{st["d"]}"' if st.get("d") else ""
        s.append(f'<line x1="{c2}" x2="{c2 + 8}" y1="{yl}" y2="{yl}" stroke="{st["c"]}" stroke-width="{st["w"]}" {dash}/>' + teks(c2 + 10.5, y2, nm, 3))
    y2 = y + 5 + 4 * 4.6
    s.append(f'<line x1="{c2}" x2="{c2 + 8}" y1="{f2(y2 - 1)}" y2="{f2(y2 - 1)}" stroke="#3f8fc0" stroke-width=".9" stroke-linecap="round"/>' + teks(c2 + 10.5, y2, "Sungai", 3))
    y += 5 + 5 * 4.6 + 2
    s.append(teks(c1, y, "Peta dasar", 2.7, True, MUTE))
    TL = [(f'<line x1="{c1}" x2="{c1 + 8}" y1="Y" y2="Y" stroke="#a8551b" stroke-width=".18"/>', "Kontur, interval 50 m"),
          (f'<line x1="{c1}" x2="{c1 + 8}" y1="Y" y2="Y" stroke="#a8551b" stroke-width=".4"/>', "Kontur indeks, tiap 250 m"),
          (f'<line x1="{c2}" x2="{c2 + 8}" y1="Y" y2="Y" stroke="#7a1050" stroke-width=".5" stroke-dasharray="3 2"/>', "Area peta (bukan batas resmi)"),
          (f'<text x="{c2 + 4}" y="YT" text-anchor="middle" style="font-size:2.8px;font-weight:800;fill:{INK}">▲</text>', "Arah ke luar peta")]
    for n, (g, nm) in enumerate(TL):
        cx = c1 if n < 2 else c2
        y2 = y + 5 + (n % 2) * 4.6
        s.append(g.replace("YT", f2(y2)).replace("Y", f2(y2 - 1)) + teks(cx + 10.5, y2, nm, 3))
    y2 = y + 5 + 2 * 4.6 + 1
    s.append(f'<rect x="{c1}" y="{f2(y2 - 2)}" width="{SW}" height="2.6" rx="1" fill="url(#ramp)" stroke="#c9c9bd" stroke-width=".2"/>')
    s.append(teks(c1, y2 + 4, f"{ribu(hmin)} mdpl", 2.5, False, MUTE) + teks(c1 + SW / 2, y2 + 4, "warna relief (ketinggian)", 2.5, False, MUTE, "middle")
             + teks(c1 + SW, y2 + 4, f"{ribu(hmax)} mdpl", 2.5, False, MUTE, "end"))
    # QR utama
    qs = 44; qy = MY + MH - qs; qx = SX
    s.append(qr_path(SITUS, qx + 2, qy + 2, qs - 4))
    s.append(f'<rect x="{qx}" y="{qy}" width="{qs}" height="{qs}" fill="none" stroke="{INK}" stroke-width=".3"/>')
    tx = qx + qs
    s.append(f'<rect x="{tx}" y="{qy}" width="{SW - qs}" height="{qs}" fill="{SEL}"/>')
    s.append(teks(tx + 5, qy + 10, "Pindai untuk", 5.6, True, "#fff"))
    s.append(teks(tx + 5, qy + 16.5, "peta interaktif", 5.6, True, "#fff"))
    s.append(teks(tx + 5, qy + 24, "Foto, cerita, jam buka, dan petunjuk", 3, False, "#fff"))
    s.append(teks(tx + 5, qy + 28, "arah Google Maps untuk tiap destinasi.", 3, False, "#fff"))
    s.append(teks(tx + 5, qy + 38, SITUS.replace("https://", "").rstrip("/"), 2.8, True, "#fff"))
    # kaki
    s.append(teks(MX, PH - 5, "Data destinasi: survei tim Desa Wisata Laksana (2026) · Jalan dan sungai: © kontributor OpenStreetMap (ODbL) · "
                  "Ketinggian: Terrain Tiles (Mapzen, AWS Open Data; data SRTM) · Koordinat WGS 84 · Disusun Desember 2026", 2.6, False, MUTE))
    s.append(teks(SX + SW, PH - 5, "Skala batang tetap benar bila dicetak di ukuran lain", 2.6, False, MUTE, "end"))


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
