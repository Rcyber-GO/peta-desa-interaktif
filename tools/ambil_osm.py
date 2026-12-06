"""Ambil ulang jalan dan sungai dari OpenStreetMap untuk area di sekitar semua titik data.

Perlu dijalankan hanya kalau ada titik baru di luar area peta sekarang, atau data OSM mau diperbarui:
    python3 tools/ambil_osm.py
    python3 tools/perbarui_peta.py
Hasil disimpan di data/osm-jalan-sungai.json.
"""
import json
import os
import urllib.parse
import urllib.request

from umum import DATA, baca_csv, punya_koordinat

SERVER = ["https://overpass-api.de/api/interpreter",
          "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
          "https://overpass.kumi.systems/api/interpreter"]
KELAS = {"primary": "utama", "secondary": "utama", "tertiary": "utama", "trunk": "utama",
         "primary_link": "utama", "secondary_link": "utama", "tertiary_link": "utama",
         "unclassified": "desa", "residential": "desa", "living_street": "desa", "service": "desa",
         "track": "tanah", "path": "setapak", "footway": "setapak", "steps": "setapak", "bridleway": "setapak"}
TEPI = 0.012  # sekitar 1,3 km di luar titik terluar


def sederhanakan(p, tol=0.00002):  # Douglas-Peucker, toleransi sekitar 2 m
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = (dx * dx + dy * dy) or 1e-12
    jauh, idx = 0, 0
    for i in range(1, len(p) - 1):
        q = p[i]
        t = max(0, min(1, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L))
        d = ((q[0] - a[0] - t * dx) ** 2 + (q[1] - a[1] - t * dy) ** 2) ** .5
        if d > jauh:
            jauh, idx = d, i
    return sederhanakan(p[:idx + 1], tol)[:-1] + sederhanakan(p[idx:], tol) if jauh > tol else [a, b]


def main():
    pts = [(float(r["lat"].replace(",", ".")), float(r["lng"].replace(",", ".")))
           for f in ("destinasi.csv", "fasilitas.csv") for r in baca_csv(f) if punya_koordinat(r)]
    S, N = min(a for a, _ in pts) - TEPI, max(a for a, _ in pts) + TEPI
    W, E = min(b for _, b in pts) - TEPI, max(b for _, b in pts) + TEPI
    bbox = f"{S:.4f},{W:.4f},{N:.4f},{E:.4f}"
    q = f'[out:json][timeout:90];(way["highway"]({bbox});way["waterway"~"river|stream"]({bbox}););out geom;'
    raw = None
    for url in SERVER:
        try:
            req = urllib.request.Request(url, data=urllib.parse.urlencode({"data": q}).encode(),
                                         headers={"User-Agent": "peta-desa-osm/1.0"})
            with urllib.request.urlopen(req, timeout=180) as r:
                raw = json.load(r)
            break
        except Exception as e:
            print(f"{url} gagal ({e}), coba server lain...")
    if raw is None:
        raise SystemExit("Semua server Overpass sedang sibuk. Coba lagi beberapa menit lagi.")

    di = lambda q: S <= q[0] <= N and W <= q[1] <= E
    out = {"roads": [], "water": []}
    for e in raw["elements"]:
        t, g = e.get("tags", {}), e.get("geometry")
        if not g:
            continue
        p = [[round(x["lat"], 5), round(x["lon"], 5)] for x in g]
        runs, cur = [], []  # potong ke kotak area
        for i, q in enumerate(p):
            if di(q):
                if not cur and i > 0:
                    cur.append(p[i - 1])
                cur.append(q)
            elif cur:
                cur.append(q); runs.append(cur); cur = []
        if cur:
            runs.append(cur)
        for r in runs:
            if len(r) < 2:
                continue
            r = sederhanakan(r)
            if "waterway" in t:
                out["water"].append({"n": t.get("name", ""), "w": t["waterway"], "p": r})
            elif t.get("highway") in KELAS:
                out["roads"].append({"k": KELAS[t["highway"]], "h": t["highway"], "n": t.get("name", ""),
                                     "s": t.get("surface", ""), "b": "yes" if t.get("bridge") else "", "p": r})
    path = os.path.join(DATA, "osm-jalan-sungai.json")
    with open(path, "w") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"{len(out['roads'])} ruas jalan, {len(out['water'])} sungai disimpan. Lanjutkan dengan: python3 tools/perbarui_peta.py")


if __name__ == "__main__":
    main()
