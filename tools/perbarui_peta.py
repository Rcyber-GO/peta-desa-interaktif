"""Perbarui data di index.html dari data/destinasi.csv dan data/fasilitas.csv.

Jalankan dari folder proyek:
    python3 tools/perbarui_peta.py

Yang dikerjakan:
- Menyalin destinasi dan fasilitas dari CSV ke bagian "DATA OTOMATIS" di index.html.
- Mengambil ketinggian (mdpl) titik baru dari Open-Meteo, disimpan di data/ketinggian.json.
- Menghitung area peta dari semua titik (+ sekitar 500 m) dan memotong jalan/sungai ke area itu.
- Menyusun daftar "Yang masih perlu disurvei" dari data yang masih kosong.
Bagian lain index.html (tampilan, profil desa, kategori) tidak diubah.
"""
import json
import math
import os
import sys
import urllib.request

from umum import DATA, IKON, JENIS_FASILITAS, KATEGORI, ROOT, baca_csv, punya_koordinat, slug

INDEX = os.path.join(ROOT, "index.html")
MULAI = "/* --- DATA OTOMATIS"
AKHIR = "/* --- akhir data otomatis --- */"
CACHE = os.path.join(DATA, "ketinggian.json")
JARAK_AREA = 0.0045  # derajat, sekitar 500 m
DESA = (-7.10419, 107.77035)  # titik desa di OpenStreetMap
J = lambda v: json.dumps(v, ensure_ascii=False)
peringatan = []


def angka(s):
    return float(s.replace(",", ".")) if s else None


def ketinggian(titik):
    """mdpl untuk tiap (lat, lng); yang belum ada di cache diambil dari Open-Meteo."""
    cache = json.load(open(CACHE)) if os.path.exists(CACHE) else {}
    kunci = lambda p: f"{p[0]:.6f},{p[1]:.6f}"
    baru = [p for p in titik if kunci(p) not in cache]
    for i in range(0, len(baru), 100):
        bag = baru[i:i + 100]
        url = ("https://api.open-meteo.com/v1/elevation?latitude=" + ",".join(f"{p[0]:.6f}" for p in bag)
               + "&longitude=" + ",".join(f"{p[1]:.6f}" for p in bag))
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                for p, h in zip(bag, json.load(r)["elevation"]):
                    cache[kunci(p)] = round(h)
        except Exception as e:  # tanpa internet: titik tetap tampil, ketinggian kosong
            peringatan.append(f"Ketinggian belum bisa diambil ({e}). Jalankan lagi saat ada internet.")
    with open(CACHE, "w") as f:
        json.dump(dict(sorted(cache.items())), f, indent=0)
    return {p: cache.get(kunci(p)) for p in titik}


def hull(P):
    P = sorted(set(P))
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in P:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def area(titik):
    ring = [(la + JARAK_AREA * math.sin(t), lo + JARAK_AREA / math.cos(math.radians(la)) * math.cos(t))
            for la, lo in titik for t in [k * math.pi / 16 for k in range(32)]]
    return [[round(a, 5), round(b, 5)] for a, b in hull(ring)]


def potong_osm(osm, ar):
    S, N = min(a for a, _ in ar) - .003, max(a for a, _ in ar) + .003
    W, E = min(b for _, b in ar) - .003, max(b for _, b in ar) + .003
    di = lambda q: S <= q[0] <= N and W <= q[1] <= E

    def potong(p):
        runs, cur = [], []
        for i, q in enumerate(p):
            if di(q):
                if not cur and i > 0:
                    cur.append(p[i - 1])
                cur.append(q)
            elif cur:
                cur.append(q); runs.append(cur); cur = []
        if cur:
            runs.append(cur)
        return [r for r in runs if len(r) > 1]
    return {k: [dict(x, p=r) for x in osm[k] for r in potong(x["p"])] for k in osm}


def main():
    dest, fas = baca_csv("destinasi.csv"), baca_csv("fasilitas.csv")
    for r in dest + fas:
        r["lat"], r["lng"] = angka(r.get("lat", "")), angka(r.get("lng", ""))
    titik = [(r["lat"], r["lng"]) for r in dest + fas if punya_koordinat(r)]
    mdpl = ketinggian(titik)

    ids = set()
    dest_js = []
    for i, r in enumerate(dest, 1):
        nama = r["nama"]
        if r["kategori"] not in KATEGORI:
            peringatan.append(f"{nama}: kategori '{r['kategori']}' tidak dikenal, dipakai 'alam'.")
            r["kategori"] = "alam"
        if r.get("ikon") not in IKON:
            peringatan.append(f"{nama}: ikon '{r.get('ikon')}' tidak dikenal, dipakai 'edukasi'.")
            r["ikon"] = "edukasi"
        id_ = slug(nama)
        if id_ in ids:
            peringatan.append(f"{nama}: nama kembar, alamat halamannya bentrok.")
        ids.add(id_)
        ada = punya_koordinat(r)
        h = mdpl.get((r["lat"], r["lng"])) if ada else None
        dusun = r.get("dusun", "").replace("Dusun ", "")
        lokasi = (f"Dusun {dusun}" if dusun else "") + ("" if ada else (". " if dusun else "") + "Titik lokasi belum dipetakan.")
        paragraf = [p.strip() for p in r.get("deskripsi", "").split("\n\n") if p.strip()]
        sumber = ["tim"] + (["elev"] if h else [])
        dest_js.append(
            f" {{id:{J(id_)},nama:{J(nama)},kat:{J(r['kategori'])},ikon:{J(r['ikon'])},"
            f"lat:{J(r['lat'])},lng:{J(r['lng'])},mdpl:{J(h)},\n"
            f"  lokasi:{J(lokasi)},akses:{J(r.get('akses_jalan', ''))},jalan:{J(r.get('kondisi_jalan', ''))},kendaraan:{J(r.get('kendaraan', ''))},"
            f"jam:{J(r.get('jam_buka', ''))},tiket:{J(r.get('tiket', ''))},foto:{J('foto/' + r['foto'] if r.get('foto') else '')},\n"
            f"  ket:{J(paragraf)},\n  sejarah:[],src:{J(sumber)}}}")

    fas_js = []
    for r in fas:
        if r["jenis"] not in JENIS_FASILITAS:
            peringatan.append(f"{r['nama']}: jenis fasilitas '{r['jenis']}' tidak dikenal.")
        foto = slug(r["nama"]) + ".jpg"
        foto = "foto/" + foto if os.path.exists(os.path.join(ROOT, "foto", foto)) else ""
        fas_js.append(f" {{nama:{J(r['nama'])},jenis:{J(r['jenis'])},lat:{J(r['lat'])},lng:{J(r['lng'])},"
                      f"ket:{J(r.get('ringkasan') or 'Keterangan belum ada')},foto:{J(foto)},src:'tim'}}")

    ar = area([DESA] + titik)
    osm = potong_osm(json.load(open(os.path.join(DATA, "osm-jalan-sungai.json"))), ar)

    # daftar "Yang masih perlu disurvei"
    kosong = lambda kol: [r["nama"] for r in dest if not r.get(kol)]
    todo = []
    tanpa_titik = [r["nama"] for r in dest + fas if not punya_koordinat(r)]
    if tanpa_titik:
        todo.append("Titik GPS: " + ", ".join(tanpa_titik))
    if kosong("deskripsi"):
        todo.append("Deskripsi: " + ", ".join(kosong("deskripsi")))
    for kol, label in (("akses_jalan", "Akses jalan"), ("jam_buka", "Jam buka"), ("tiket", "Tiket"),
                       ("kondisi_jalan", "Kondisi permukaan jalan")):
        if kosong(kol):
            todo.append(f"{label}: " + ("semua destinasi" if len(kosong(kol)) == len(dest) else ", ".join(kosong(kol))))
    tanpa_foto = [r["nama"] for r in dest if not (r.get("foto") and os.path.exists(os.path.join(ROOT, "foto", r["foto"])))]
    if tanpa_foto:
        todo.append("Foto tiap destinasi" if len(tanpa_foto) == len(dest) else "Foto: " + ", ".join(tanpa_foto))
    todo.append("Sejarah desa, asal nama, dan sejarah tiap destinasi dari wawancara")
    lain = {"masjid": "masjid", "sekolah": "sekolah", "sehat": "layanan kesehatan", "pasar": "pasar", "parkir": "parkir", "toilet": "toilet"}
    belum = [v for k, v in lain.items() if k not in {r["jenis"] for r in fas}]
    if belum:
        todo.append("Fasilitas umum lain: " + ", ".join(belum))
    todo.append("Garis batas desa untuk peta (dari peta desa atau tracing di QGIS)")

    blok = (f"{MULAI}: dibuat oleh tools/perbarui_peta.py dari folder data/. Jangan diedit manual. --- */\n"
            f"const DEST=[\n{(',' + chr(10)).join(dest_js)}\n];\n"
            f"const FAS=[\n{(',' + chr(10)).join(fas_js)}\n];\n"
            f"// Area peta: titik-titik data + ±500 m. Bukan batas resmi desa (belum ada di OpenStreetMap).\n"
            f"const AREA={json.dumps(ar)};\n"
            f"const TODO={J(todo)};\n"
            f"const OSM={json.dumps(osm, separators=(',', ':'))};\n"
            f"{AKHIR}")

    html = open(INDEX, encoding="utf-8").read()
    a, b = html.find(MULAI), html.find(AKHIR)
    if a < 0 or b < 0:
        sys.exit("Penanda DATA OTOMATIS tidak ditemukan di index.html.")
    html = html[:a] + blok + html[b + len(AKHIR):]
    with open(INDEX, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"index.html diperbarui: {len(dest)} destinasi ({sum(map(punya_koordinat, dest))} di peta), "
          f"{len(fas)} fasilitas, {len(osm['roads'])} ruas jalan, {len(osm['water'])} sungai.")
    for p in peringatan:
        print("PERINGATAN:", p)


if __name__ == "__main__":
    main()
