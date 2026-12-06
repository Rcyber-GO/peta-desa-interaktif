"""Buat QR code per destinasi dan lembar A4 berisi semua QR.

    pip3 install -r tools/requirements.txt   (sekali saja)
    python3 tools/buat_qr.py

Hasil:
- qr/destinasi/NN-nama.png dan .svg: satu QR per destinasi, membuka halaman destinasi itu di website.
- qr/qr-destinasi.html: lembar A4 siap cetak. Buka di Chrome, lalu Cetak > Simpan sebagai PDF
  (atau qr/qr-destinasi.pdf kalau sudah diekspor).
Ikon diambil dari index.html, jadi jalankan tools/perbarui_peta.py lebih dulu kalau data berubah.
"""
import glob
import html
import io
import os
import re

import segno

from umum import KATEGORI, ROOT, SITUS, baca_csv, slug


def main():
    folder = os.path.join(ROOT, "qr", "destinasi")
    os.makedirs(folder, exist_ok=True)
    for lama in glob.glob(os.path.join(folder, "*.png")) + glob.glob(os.path.join(folder, "*.svg")):
        os.remove(lama)  # buang QR destinasi yang sudah tidak ada atau berganti nama

    kartu = []
    for no, r in enumerate(baca_csv("destinasi.csv"), 1):
        id_ = slug(r["nama"])
        q = segno.make(SITUS + "#" + id_, error="m")
        nama_file = f"{no:02d}-{id_}"
        q.save(os.path.join(folder, nama_file + ".svg"), scale=10, border=4)
        q.save(os.path.join(folder, nama_file + ".png"), scale=16, border=4)
        buf = io.BytesIO()
        q.save(buf, kind="svg", scale=4, border=0, xmldecl=False, svgns=True, omitsize=True)
        label, warna = KATEGORI.get(r["kategori"], KATEGORI["alam"])
        dusun = html.escape(r.get("dusun", ""))
        kartu.append(
            f'<div class="card"><div class="top"><span class="ic" style="background:{warna}" data-ikon="{html.escape(r.get("ikon", ""))}"></span>'
            f'<span class="no" style="color:{warna}">{no}</span></div>'
            f'<div class="nm">{html.escape(r["nama"])}</div><div class="kt" style="color:{warna}">{label}{" · " + dusun if dusun else ""}</div>'
            f'<div class="qr">{buf.getvalue().decode()}</div><div class="hint">Pindai untuk foto, cerita, dan petunjuk arah</div></div>')

    # ikon yang sama dengan peta, diambil dari index.html
    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    m = re.search(r"// Ikon destinasi.*?\nconst ikon=.*?;\n", idx, re.S)
    if not m:
        raise SystemExit("Definisi ikon tidak ditemukan di index.html.")

    halaman = f'''<!DOCTYPE html><html lang="id"><head><meta charset="utf-8"><title>QR Destinasi Desa Wisata Laksana</title>
<link href="https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;800&display=swap" rel="stylesheet">
<style>
@page{{size:A4;margin:10mm}}
body{{margin:0;font-family:Overpass,system-ui,sans-serif;color:#13242e}}
h1{{font-size:20px;margin:0 0 2px}} p.s{{margin:0 0 6mm;font-size:12px;color:#55646b}}
.grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:5mm}}
.card{{border:1px solid #d5d5ca;border-radius:4mm;padding:4mm;break-inside:avoid;display:flex;flex-direction:column;align-items:center;text-align:center}}
.top{{display:flex;align-items:center;gap:2mm;align-self:stretch;justify-content:center}}
.ic{{width:11mm;height:11mm;border-radius:50%;display:grid;place-items:center}} .ic svg{{width:6.5mm;height:6.5mm}}
.no{{font-weight:800;font-size:22px}}
.nm{{font-weight:800;font-size:13px;line-height:1.2;margin-top:2mm;min-height:2.4em;display:flex;align-items:center}}
.kt{{font-size:10px;font-weight:600;margin-top:1mm}}
.qr{{width:36mm;margin-top:3mm}} .qr svg{{width:100%;height:auto;display:block}}
.hint{{font-size:9px;color:#55646b;margin-top:2mm}}
</style></head><body>
<h1>QR Destinasi · Desa Wisata Laksana</h1><p class="s">Setiap QR membuka halaman destinasi di peta interaktif ({SITUS}). File terpisah tiap QR ada di folder qr/destinasi/.</p>
<div class="grid">{"".join(kartu)}</div>
<script>{m.group(0)}
document.querySelectorAll('[data-ikon]').forEach(e=>e.innerHTML=ikon(e.dataset.ikon));</script>
</body></html>'''
    with open(os.path.join(ROOT, "qr", "qr-destinasi.html"), "w", encoding="utf-8") as f:
        f.write(halaman)
    print(f"{len(kartu)} QR dibuat di qr/destinasi/ dan qr/qr-destinasi.html")


if __name__ == "__main__":
    main()
