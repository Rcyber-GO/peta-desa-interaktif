"""Buat versi rapi sheet tim (data/data-peta-laksana.xlsx) dari data/destinasi.csv, data/fasilitas.csv, dan foto/.

Hasilnya diimpor ke Google Sheet tim:
    File > Impor > Upload > pilih file ini > "Ganti spreadsheet"

    python3 tools/buat_sheet_rapi.py

Isi sheet:
- Destinasi Wisata dan Fasilitas Umum: satu baris per tempat, foto di dalam baris, link ke Google Maps.
- Sel kuning = belum ada atau perlu dicek. Kolom "Perlu dicek / dilengkapi" merangkum apa yang kurang.
- Petunjuk: cara mengisi dan daftar yang masih perlu disurvei.
"""
import os
import re

import openpyxl
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from PIL import Image

from umum import DATA, JENIS_FASILITAS, KATEGORI, ROOT, SITUS, baca_csv, punya_koordinat

OUT = os.path.join(DATA, "data-peta-laksana.xlsx")
FOTO = os.path.join(ROOT, "foto")
TMP_FOTO = os.path.join(DATA, ".thumb")  # thumbnail sementara untuk ditanam di xlsx

JENIS_LABEL = {"balai": "Kantor desa", "penginapan": "Penginapan", "perpustakaan": "Perpustakaan / taman baca",
               "masjid": "Tempat ibadah", "sekolah": "Sekolah", "sehat": "Layanan kesehatan", "pasar": "Pasar",
               "parkir": "Parkir", "toilet": "Toilet umum"}

HIJAU, KUNING, ABU = "1F4E3D", "FFF2CC", "F3F4F2"
garis = Side(style="thin", color="D9D9D9")
KOTAK = Border(left=garis, right=garis, top=garis, bottom=garis)
FOTO_W, FOTO_H = 168, 118  # piksel


def isi_kuning(c):
    c.fill = PatternFill("solid", fgColor=KUNING)


def thumbnail(nama_file):
    """Foto dari foto/ dikecilkan agar xlsx tetap ringan. None kalau fotonya belum ada."""
    if not nama_file or not os.path.exists(os.path.join(FOTO, nama_file)):
        return None
    os.makedirs(TMP_FOTO, exist_ok=True)
    tujuan = os.path.join(TMP_FOTO, nama_file)
    im = Image.open(os.path.join(FOTO, nama_file)).convert("RGB")
    # potong ke rasio kotak foto supaya semua seragam
    r = FOTO_W / FOTO_H
    w, h = im.size
    if w / h > r:
        nw = int(h * r); im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w / r); im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    im = im.resize((FOTO_W * 2, FOTO_H * 2))
    im.save(tujuan, quality=82)
    img = XLImage(tujuan)
    img.width, img.height = FOTO_W, FOTO_H
    return img


def catatan_bersih(teks):
    """Buang kalimat 'X belum ada.' dari catatan: kekurangan itu sudah dihitung otomatis."""
    teks = re.sub(r"(Koordinat|Deskripsi|Keterangan)( dan (koordinat|deskripsi))? belum ada\.\s*", "", teks or "")
    teks = re.sub(r"Cluster belum dicentang; diusulkan (\w+)", r"Kategori belum dicentang di sheet; sementara diisi \1", teks)
    return teks.strip()


def tabel(ws, kolom, baris):
    """kolom: list (judul, lebar). baris: list of list nilai."""
    ws.append([k for k, _ in kolom])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=HIJAU)
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = KOTAK
    ws.row_dimensions[1].height = 34
    for b in baris:
        ws.append(b)
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
            c.border = KOTAK
    for i, (_, w) in enumerate(kolom, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "C2"
    ws.sheet_view.zoomScale = 90


def tinggi_baris(teks, lebar):
    """Perkiraan tinggi (pt) agar teks panjang terbaca dan foto muat."""
    baris = sum(max(1, -(-len(p) // int(lebar * 1.15))) for p in (teks or "").split("\n"))
    return max(FOTO_H * 0.75 + 10, min(baris * 15 + 8, 400))


def link_peta(r):
    if not punya_koordinat(r):
        return ""
    return f'=HYPERLINK("https://www.google.com/maps?q={r["lat"]},{r["lng"]}","Buka di Maps")'


def koordinat(r):
    return f'{r["lat"]}, {r["lng"]}' if punya_koordinat(r) else ""


def dropdown(ws, pilihan, rentang, ketat=True):
    dv = DataValidation(type="list", formula1='"' + ",".join(pilihan) + '"', allow_blank=True,
                        showErrorMessage=ketat)
    ws.add_data_validation(dv)
    dv.add(rentang)


# ------------------------------------------------------------------ destinasi
dest = baca_csv("destinasi.csv")
fas = baca_csv("fasilitas.csv")
wb = openpyxl.Workbook()

K_DEST = [("No", 5), ("Nama destinasi", 30), ("Dusun", 15), ("Kategori", 15), ("Titik koordinat", 22),
          ("Peta", 13), ("Foto", 25), ("Deskripsi", 70), ("Akses & kondisi jalan", 20), ("Kendaraan", 16),
          ("Jam buka", 14), ("Tiket", 14), ("Sejarah singkat", 30), ("Perlu dicek / dilengkapi", 42)]
COL = {k: i for i, (k, _) in enumerate(K_DEST)}
SURVEI = ["Akses & kondisi jalan", "Kendaraan", "Jam buka", "Tiket", "Sejarah singkat"]

ws = wb.active
ws.title = "Destinasi Wisata"
data, kurang_semua = [], []
for i, r in enumerate(dest, 1):
    kurang = []
    if not punya_koordinat(r): kurang.append("titik koordinat")
    if not r.get("deskripsi"): kurang.append("deskripsi")
    if not (r.get("foto") and os.path.exists(os.path.join(FOTO, r["foto"]))): kurang.append("foto")
    tebak = r.get("cluster_di_sheet") == "(kosong)"
    if tebak: kurang.append("kategori")
    cat = catatan_bersih(r.get("catatan"))
    rangkum = ("Belum ada: " + ", ".join(kurang) + "." if kurang else "") + ("\n" + cat if cat and kurang else cat)
    kurang_semua.append((r["nama"], kurang))
    data.append([i, r["nama"], r.get("dusun", ""), KATEGORI[r["kategori"]][0], koordinat(r), link_peta(r), "",
                 r.get("deskripsi", ""), "\n".join(x for x in (r.get("akses_jalan", ""), r.get("kondisi_jalan", "")) if x), r.get("kendaraan", ""), r.get("jam_buka", ""),
                 r.get("tiket", ""), "", rangkum])
tabel(ws, K_DEST, data)

for n, r in enumerate(dest, 2):
    row = ws[n]
    ws.row_dimensions[n].height = max(tinggi_baris(r.get("deskripsi"), K_DEST[COL["Deskripsi"]][1]),
                                      tinggi_baris(row[COL["Perlu dicek / dilengkapi"]].value, K_DEST[-1][1]))
    img = thumbnail(r.get("foto"))
    foto_sel = row[COL["Foto"]]
    if img:
        ws.add_image(img, foto_sel.coordinate)
    else:
        foto_sel.value = "Foto belum ada"
        foto_sel.font = Font(italic=True, color="7F6000")
        isi_kuning(foto_sel)
    if not punya_koordinat(r): isi_kuning(row[COL["Titik koordinat"]])
    if not r.get("deskripsi"): isi_kuning(row[COL["Deskripsi"]])
    if r.get("cluster_di_sheet") == "(kosong)": isi_kuning(row[COL["Kategori"]])
    if row[COL["Perlu dicek / dilengkapi"]].value: isi_kuning(row[COL["Perlu dicek / dilengkapi"]])
    row[COL["Peta"]].font = Font(color="1155CC", underline="single")
    row[COL["No"]].alignment = Alignment(vertical="top", horizontal="center")
    for k in SURVEI:
        row[COL[k]].fill = PatternFill("solid", fgColor=ABU)
for k in SURVEI:
    ws.cell(1, COL[k] + 1).fill = PatternFill("solid", fgColor="5B7F6E")
akhir = len(dest) + 60
dropdown(ws, [v[0] for v in KATEGORI.values()], f"D2:D{akhir}")
dropdown(ws, ["Dusun Bawah", "Dusun Kamojang"], f"C2:C{akhir}", ketat=False)
ws.auto_filter.ref = f"A1:{get_column_letter(len(K_DEST))}{len(dest) + 1}"

# ------------------------------------------------------------------ fasilitas
K_FAS = [("No", 5), ("Nama fasilitas", 30), ("Jenis", 22), ("Dusun", 15), ("Titik koordinat", 22), ("Peta", 13),
         ("Foto", 25), ("Ringkasan singkat", 34), ("Keterangan", 70), ("Perlu dicek / dilengkapi", 42)]
FC = {k: i for i, (k, _) in enumerate(K_FAS)}
ws2 = wb.create_sheet("Fasilitas Umum")
data = []
for i, r in enumerate(fas, 1):
    kurang = []
    if not punya_koordinat(r): kurang.append("titik koordinat")
    if not r.get("keterangan"): kurang.append("keterangan")
    if not r.get("ringkasan"): kurang.append("ringkasan singkat")
    cat = catatan_bersih(r.get("catatan"))
    rangkum = ("Belum ada: " + ", ".join(kurang) + "." if kurang else "") + ("\n" + cat if cat and kurang else cat)
    kurang_semua.append((r["nama"], kurang))
    data.append([i, r["nama"], JENIS_LABEL.get(r["jenis"], r["jenis"]), r.get("dusun", ""), koordinat(r),
                 link_peta(r), "", r.get("ringkasan", ""), r.get("keterangan", ""), rangkum])
tabel(ws2, K_FAS, data)
for n, r in enumerate(fas, 2):
    row = ws2[n]
    ws2.row_dimensions[n].height = max(tinggi_baris(r.get("keterangan"), K_FAS[FC["Keterangan"]][1]),
                                       tinggi_baris(row[FC["Perlu dicek / dilengkapi"]].value, K_FAS[-1][1]))
    nama_foto = re.sub(r"[^a-z0-9]+", "-", r["nama"].lower()).strip("-") + ".jpg"
    img = thumbnail(nama_foto)
    if img:
        ws2.add_image(img, row[FC["Foto"]].coordinate)
    else:
        row[FC["Foto"]].value = "Foto belum ada"
        row[FC["Foto"]].font = Font(italic=True, color="7F6000")
    if not punya_koordinat(r): isi_kuning(row[FC["Titik koordinat"]])
    if not r.get("keterangan"): isi_kuning(row[FC["Keterangan"]])
    if not r.get("ringkasan"): isi_kuning(row[FC["Ringkasan singkat"]])
    if row[FC["Perlu dicek / dilengkapi"]].value: isi_kuning(row[FC["Perlu dicek / dilengkapi"]])
    row[FC["Peta"]].font = Font(color="1155CC", underline="single")
    row[FC["No"]].alignment = Alignment(vertical="top", horizontal="center")
akhir = len(fas) + 60
dropdown(ws2, [JENIS_LABEL[j] for j in JENIS_FASILITAS], f"C2:C{akhir}")
dropdown(ws2, ["Dusun Bawah", "Dusun Kamojang"], f"D2:D{akhir}", ketat=False)
ws2.auto_filter.ref = f"A1:{get_column_letter(len(K_FAS))}{len(fas) + 1}"

# ------------------------------------------------------------------ petunjuk
ws3 = wb.create_sheet("Petunjuk")
ws3.column_dimensions["A"].width = 26
ws3.column_dimensions["B"].width = 100
def judul(t):
    ws3.append([t])
    ws3.cell(ws3.max_row, 1).font = Font(bold=True, size=13, color=HIJAU)


def baris(a, b=""):
    ws3.append([a, b])
    for c in ws3[ws3.max_row]:
        c.alignment = Alignment(vertical="top", wrap_text=True)

judul("Data Peta Desa Wisata Laksana")
baris("Peta web", SITUS)
baris("")
judul("Cara mengisi")
baris("Satu baris = satu tempat", "Tempat baru ditambahkan di baris kosong paling bawah. Jangan menggabung sel dan jangan menambah baris judul dusun; dusun diisi di kolom Dusun.")
baris("Titik koordinat", "Buka Google Maps, tekan lama di lokasi, salin angka yang muncul (contoh: -7.102666, 107.771986), tempel di kolom ini. Format derajat (7°06'03\"S 107°46'19\"E) juga bisa.")
baris("Kategori", "Pilih salah satu: Alam, Budaya, Ekonomi kreatif, atau Seni. Peta hanya bisa menampilkan satu kategori per tempat.")
baris("Jenis fasilitas", "Pilih dari daftar: " + ", ".join(JENIS_LABEL[j] for j in JENIS_FASILITAS) + ".")
baris("Foto", "Sisipkan > Gambar > Gambar di sel, satu foto utama per tempat. Utamakan foto mendatar (landscape) yang terang.")
baris("Deskripsi", "Tulis biasa tanpa tanda bintang (*) dan tanpa mengulang nama tempat sebagai judul di baris pertama.")
baris("Kolom abu-abu", "Akses & kondisi jalan, kendaraan, jam buka, tiket, dan sejarah singkat: diisi dari survei lapangan dan wawancara.")
baris("Sel kuning", "Data belum ada atau perlu dicek. Lihat kolom \"Perlu dicek / dilengkapi\" di ujung kanan.")
baris("")
judul("Yang masih perlu disurvei")
for nama, kurang in kurang_semua:
    if kurang:
        baris(nama, ", ".join(kurang))
baris("Semua destinasi", "Akses & kondisi jalan, kendaraan, jam buka, tiket, dan sejarah singkat.")
ada = {r["jenis"] for r in fas}
belum = [JENIS_LABEL[j] for j in ("masjid", "sekolah", "sehat", "pasar", "parkir", "toilet") if j not in ada]
if belum:
    baris("Fasilitas umum lain", ", ".join(belum) + ".")
baris("Desa", "Sejarah desa dan asal nama, batas wilayah desa.")
for row in ws3.iter_rows(min_row=1):
    if row[0].value and row[1].value and not row[0].font.bold:
        row[0].font = Font(bold=True)

wb.save(OUT)
for f in os.listdir(TMP_FOTO):
    os.remove(os.path.join(TMP_FOTO, f))
os.rmdir(TMP_FOTO)
print(f"Tersimpan: {OUT}  ({len(dest)} destinasi, {len(fas)} fasilitas, {os.path.getsize(OUT) // 1024} KB)")
