"""Impor ulang dari format Google Sheet asli tim (kolom Cluster Alam/Budaya/Ekraf/Seni, Fasilitas Umum, dst.)
menjadi destinasi.csv, fasilitas.csv, dan data-peta-laksana.xlsx.

Biasanya TIDAK perlu dijalankan: sesudah impor awal, data diubah langsung di data/destinasi.csv dan
data/fasilitas.csv. Jalankan ini hanya kalau tim kembali mengisi sheet format lama.

    1. Di Google Sheets: File > Download > Microsoft Excel (.xlsx)
    2. python3 tools/impor_sheet.py nama-file.xlsx folder-hasil
    3. Bandingkan hasilnya dengan data/ sebelum menimpa, karena perubahan manual di CSV akan hilang.

Keputusan per baris (destinasi atau fasilitas, kategori, ikon, perbaikan nama) ada di ATUR dan IKON di bawah.
Baris baru yang belum ada di ATUR otomatis jadi destinasi dan diberi catatan untuk dicek.
"""
import csv, os, re, sys, unicodedata
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

if len(sys.argv) != 3:
    sys.exit(__doc__)
SRC, OUT = sys.argv[1], sys.argv[2]
os.makedirs(OUT, exist_ok=True)
ws = openpyxl.load_workbook(SRC).active

def koordinat(s):
    """DMS ('7°06'03.4"S 107°46'19.0"E') atau desimal ('-7.10, 107.77') -> (lat, lng)."""
    if not s or not str(s).strip():
        return "", ""
    s = str(s).strip()
    m = re.findall(r'(\d+)°\s*(\d+)\'\s*([\d.]+)"\s*([NSEW])', s)
    if len(m) == 2:
        out = []
        for d, mi, se, h in m:
            v = int(d) + int(mi) / 60 + float(se) / 3600
            out.append(round(-v if h in "SW" else v, 6))
        return out[0], out[1]
    a, b = [float(x) for x in s.split(",")]
    if a > 0 and b > 100:  # Desa Laksana di lintang selatan: tanda minus yang terlewat
        a = -a
    return round(a, 6), round(b, 6)

def slug(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")

def bersihkan(teks, judul_dibuang=None):
    """Buang tanda * markdown, judul berulang di awal, dan spasi berlebih. Paragraf dipisah baris kosong."""
    if not teks:
        return ""
    t = teks.replace("*", "")
    if judul_dibuang:
        t = re.sub(r"^\s*" + re.escape(judul_dibuang) + r"\s*\n+", "", t, flags=re.I)
    paras = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n|\n(?=[A-Z])", t)]
    return "\n\n".join(p for p in paras if p)

# ---- baca baris mentah ----
rows, dusun = [], None
for r in ws.iter_rows(min_row=3, values_only=True):
    if r[0] is None and r[1] is None:
        continue
    if isinstance(r[0], str) and r[0].strip().upper().startswith("DUSUN"):
        dusun = r[0].strip().title()
        continue
    r = list(r) + [None] * 18
    cl = [n for n, v in zip(["alam", "budaya", "ekraf", "seni"], r[2:6]) if v]
    # "-" atau "-." di sheet berarti belum ada / tidak berlaku: dikosongkan supaya tidak tampil di web
    teks = lambda v: "" if not v or re.fullmatch(r"[\s\-–.]*", str(v)) else re.sub(r"\s+", " ", str(v)).strip()
    rows.append(dict(nama=r[1].strip(), dusun=dusun, cluster=cl,
                     koord=r[6] or r[9], fasum=r[8], info=r[10] or "",
                     akses=teks(r[11]), kendaraan=teks(r[12]), jam=teks(r[13]), tiket=teks(r[14]),
                     permukaan=teks(r[17])))

# ---- keputusan per baris (nama di sheet -> pengaturan) ----
# tipe: D = destinasi, F = fasilitas umum
ATUR = {
 "Edukasi Bank Sampah Sangkan Amanah": dict(tipe="D", kat="ekraf"),
 "Sukaenak by Bu Nani": dict(tipe="D", kat="ekraf", nama="Sukaenak by Bu Nani (Kerupuk Kulit Singkong)"),
 "Balebat Entertaitment": dict(tipe="D", kat="seni", nama="Balebat Entertainment",
     catatan="Nama diperbaiki dari 'Entertaitment'."),
 "Pencak Silat Gadjah Putih": dict(tipe="D", kat="seni",
     catatan="Koordinat di sheet tanpa tanda minus (7.105810); dibaca -7.105810. Deskripsi menyebut Dusun Garung, tetapi di sheet tercatat di Dusun Bawah: mohon cek. Ejaan nama: 'Gadjah' (sheet) atau 'Gajah' (deskripsi)?"),
 "Kopi Wanoja": dict(tipe="D", kat="ekraf"),
 "Kuliner Borondong Madu Rasa Putra": dict(tipe="D", kat="ekraf"),
 "Kantor Desa Laksana": dict(tipe="F", jenis="balai",
     catatan="Di kolom Fasilitas Umum lainnya ditulis 'Kantor Desa Laksana & GOR Desa': GOR dianggap satu lokasi dengan kantor desa."),
 "Pemeliharaan Domba Adu": dict(tipe="D", kat="seni",
     catatan="Di sheet dicentang Budaya dan Seni; peta hanya memakai satu kategori, dipakai Seni (ketangkasan domba). Deskripsi menyebut 'Peternakan Domba Garut Pak Baran': pakai nama itu?"),
 "Geothermal Information Center": dict(tipe="D", kat="alam", judul="GEOTHERMAL INFORMATION CENTER",
     catatan="Cluster belum dicentang; diusulkan Alam (wisata edukasi panas bumi)."),
 "Kampung Sunda": dict(tipe="D", kat="budaya", judul="Kampung Sunda"),
 "Tirtaanyar Kamojang": dict(tipe="D", kat="alam", nama="Tirta Anyar Kamojang"),
 "Kelompok Tani Hutan Cikondang": dict(tipe="D", kat="alam", nama="Kelompok Tani Hutan (KTH) Cikondang",
     judul="KELOMPOK TANI HUTAN GUNUNG KAMOJANG",
     catatan="Judul deskripsi di sheet 'Kelompok Tani Hutan Gunung Kamojang', isinya tentang KTH Cikondang: judul dibuang, mohon cek."),
 "Kawah Kamojang": dict(tipe="D", kat="alam", judul="KAWAH KAMOJANG"),
 "Kamojang Bersih": dict(tipe="D", kat="ekraf", nama="Kamojang Bersih (KASIH)", judul="KASIH (Kamojang Bersih)"),
 "Kelompok Wanita Tani": dict(tipe="D", kat="alam", nama="Kelompok Wanita Tani (KWT) Rengganis 76", judul="KELOMPOK WANITA TANI RENGGANIS 76",
     catatan="Cluster belum dicentang; diusulkan Alam (edukasi pertanian, sama dengan KTH Cikondang)."),
 "Produksi Pupuk Organik GeO-fert": dict(tipe="D", kat="ekraf", nama="Produksi Pupuk Organik Geo-Fert",
     catatan="Cluster belum dicentang; diusulkan Ekraf. Deskripsi belum ada. Lokasinya ±100 m dari KTH Cikondang dan Geo-Fert disebut sebagai produk KTH Cikondang: gabung jadi satu titik?"),
 "KTH Gunung Kamojang": dict(tipe="D", kat="ekraf", nama="Kelompok Tani Hutan (KTH) Gunung Kamojang",
     judul="KTH Gunung Kamojang"),
 "POKJA Pustaka Buana Kamojang": dict(tipe="D", kat="alam",
     catatan="Cluster belum dicentang; diusulkan Alam. Dulu ditaruh di fasilitas (dugaan taman baca); deskripsi baru menyebut kelompok tani, jadi dipindah ke destinasi seperti KTH dan KWT."),
 "Homestay Abil Shanum": dict(tipe="F", jenis="penginapan",
     catatan="Dipindah ke fasilitas umum: penginapan adalah fasilitas pendukung, bukan atraksi."),
 "Petik Strawberry Abil Shanum": dict(tipe="D", kat="alam",
     catatan="Cluster belum dicentang; diusulkan Alam (agrowisata). Koordinat sama persis dengan Homestay Abil Shanum."),
 "Makam Pahlawan Tak Dikenal": dict(tipe="D", kat="budaya",
     catatan="Cluster belum dicentang; diusulkan Budaya (situs sejarah)."),
 "Geothermal Coffee Processing": dict(tipe="D", kat="ekraf",
     catatan="Cluster belum dicentang; diusulkan Ekraf."),
 "Kahuripan Kamojang": dict(tipe="D", kat="ekraf",
     catatan="Cluster belum dicentang; diusulkan Ekraf (KASIH, KTH Gunung Kamojang, dan KWT beroperasi bersama Kahuripan Kamojang)."),
 "Musala": dict(tipe="F", jenis="masjid", nama="Musala Kahuripan Kamojang",
     catatan="Di sheet hanya 'Musala', tercatat setelah Kahuripan Kamojang dan titiknya di area itu: nama dilengkapi."),
 "parkir": dict(tipe="F", jenis="parkir", nama="Parkir Kahuripan Kamojang",
     catatan="Di sheet hanya 'parkir', titiknya di area Kahuripan Kamojang: nama dilengkapi."),
 "toilet": dict(tipe="F", jenis="toilet", nama="Toilet Kahuripan Kamojang",
     catatan="Di sheet hanya 'toilet', titiknya di area Kahuripan Kamojang: nama dilengkapi."),
}

# Kolom "Fasilitas Umum lainnya" berisi teks bebas tanpa koordinat: dipecah manual di sini.
# GOR Desa sudah digabung ke Kantor Desa Laksana.
FASUM_LAIN = [
 dict(nama="Puskesmas Kecamatan Ibun", jenis="sehat", ringkasan="Pemeriksaan umum dan gigi, MTBS, PONED/KIA, farmasi, laboratorium",
      keterangan="Pusat layanan kesehatan masyarakat tingkat kecamatan dengan fasilitas lengkap, meliputi Pemeriksaan Umum, Pemeriksaan Gigi, MTBS, PONED/KIA, Ruang Menyusui, Konsultasi, Farmasi, dan Laboratorium."),
 dict(nama="SDN Cibeet 1", jenis="sekolah", ringkasan="Sekolah dasar negeri",
      keterangan="Fasilitas pendidikan dasar negeri yang melayani masyarakat di kawasan Desa Laksana dan sekitarnya."),
 dict(nama="MTs & MA Al Hidayah", jenis="sekolah", ringkasan="Madrasah Tsanawiyah dan Madrasah Aliyah",
      keterangan="Lembaga pendidikan menengah berbasis keagamaan (Madrasah Tsanawiyah dan Madrasah Aliyah) yang menjadi pusat pendidikan remaja di wilayah Desa Laksana."),
]

IKON = {'Petik Strawberry Abil Shanum': 'stroberi', 'Makam Pahlawan Tak Dikenal': 'makam', 'Geothermal Coffee Processing': 'biji-kopi',
        'Kahuripan Kamojang': 'edukasi', 'POKJA Pustaka Buana Kamojang': 'tani',
        'Edukasi Bank Sampah Sangkan Amanah': 'daur-ulang', 'Sukaenak by Bu Nani': 'kuliner', 'Balebat Entertaitment': 'gamelan', 'Pencak Silat Gadjah Putih': 'silat', 'Kopi Wanoja': 'kopi', 'Kuliner Borondong Madu Rasa Putra': 'kuliner', 'Pemeliharaan Domba Adu': 'domba', 'Geothermal Information Center': 'edukasi', 'Kampung Sunda': 'rumah-adat', 'Tirtaanyar Kamojang': 'air', 'Kelompok Tani Hutan Cikondang': 'hutan', 'Kawah Kamojang': 'kawah', 'Kamojang Bersih': 'daur-ulang', 'Kelompok Wanita Tani': 'tani', 'Produksi Pupuk Organik GeO-fert': 'pupuk', 'KTH Gunung Kamojang': 'biji-kopi'}

KAT_LABEL = {"alam": "Alam", "budaya": "Budaya", "ekraf": "Ekonomi kreatif", "seni": "Seni"}
dest, fas = [], []
RINGKAS = {"Kantor Desa Laksana": "Pelayanan publik, pusat informasi wisata, dan GOR desa. Senin–Jumat 08.00–16.00",
           "Homestay Abil Shanum": "3 kamar tidur, 2 kamar mandi dalam, dapur outdoor, Wi-Fi, karaoke"}

for r in rows:
    if r["nama"] in ATUR:
        a = ATUR[r["nama"]]
    elif r["fasum"]:
        a = dict(tipe="F", jenis="balai", catatan="Baris baru: cek jenis fasilitas.")
    else:
        a = dict(tipe="D", kat=(r["cluster"] or ["alam"])[0],
                 catatan="Baris baru: cek kategori dan ikon." + ("" if r["cluster"] else " Cluster belum dicentang."))
    nama = a.get("nama", r["nama"])
    lat, lng = koordinat(r["koord"])
    info = bersihkan(r["info"], a.get("judul"))
    # perbaikan kecil pada awal paragraf yang judulnya menyatu dengan kalimat
    info = re.sub(r"^Kelompok Tani Hutan \(KTH\) Cikondang\s*\n\nmerupakan", "Kelompok Tani Hutan (KTH) Cikondang merupakan", info)
    info = re.sub(r"^Kelompok Wanita Tani\s*\n\n\(KWT\) merupakan", "Kelompok Wanita Tani (KWT) merupakan", info)
    info = re.sub(r"^Kelompok Wanita Tani\s*\n*\(KWT\)", "Kelompok Wanita Tani (KWT)", info)
    info = re.sub(r"^\(KWT\) merupakan", "Kelompok Wanita Tani (KWT) merupakan", info)
    info = re.sub(r"^merupakan", nama + " merupakan", info)
    info = re.sub(r"^TIRTA ANYAR KAMOJANG", "Tirta Anyar Kamojang", info)
    if a["tipe"] == "D":
        dest.append(dict(no=len(dest) + 1, nama=nama, dusun=r["dusun"], kategori=a["kat"], ikon=IKON.get(r["nama"], "edukasi"),
                         cluster_di_sheet=", ".join(KAT_LABEL[c] for c in r["cluster"]) or "(kosong)",
                         lat=lat, lng=lng, foto=slug(nama) + ".jpg", akses_jalan=r["akses"], kondisi_jalan=r["permukaan"],
                         kendaraan=r["kendaraan"], jam_buka=r["jam"], tiket=r["tiket"],
                         deskripsi=info, sumber="", catatan=a.get("catatan", "")))
    else:
        fas.append(dict(nama=nama, jenis=a["jenis"], dusun=r["dusun"], lat=lat, lng=lng,
                        ringkasan=RINGKAS.get(nama, ""), keterangan=info, catatan=a.get("catatan", "")))
for f in FASUM_LAIN:
    fas.append(dict(nama=f["nama"], jenis=f["jenis"], dusun="", lat="", lng="", ringkasan=f["ringkasan"],
                    keterangan=f["keterangan"], catatan="Dari kolom Fasilitas Umum lainnya. Koordinat dan dusun belum ada."))

# ---- tulis CSV ----
def tulis(path, data):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
        w.writeheader(); w.writerows(data)

tulis(f"{OUT}/destinasi.csv", dest)
tulis(f"{OUT}/fasilitas.csv", fas)

# ---- tulis xlsx untuk diimpor ke Google Sheets ----
wb = openpyxl.Workbook()
hdr_fill, warn = PatternFill("solid", fgColor="1F4E3D"), PatternFill("solid", fgColor="FFF2CC")
def sheet(ws, data, lebar):
    keys = list(data[0].keys())
    ws.append(keys)
    for d in data:
        ws.append([d[k] for k in keys])
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), hdr_fill
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
            if c.value in ("", None) and keys[c.column - 1] in ("lat", "lng", "deskripsi", "keterangan"):
                c.fill = warn
        if row[keys.index("catatan")].value:
            row[keys.index("catatan")].fill = warn
    for i, k in enumerate(keys):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = lebar.get(k, 14)
    ws.freeze_panes = "C2"

ws1 = wb.active; ws1.title = "Destinasi Wisata"
sheet(ws1, dest, dict(no=5, nama=34, dusun=16, kategori=10, ikon=12, cluster_di_sheet=16, lat=11, lng=11, foto=30, deskripsi=80, catatan=50))
ws2 = wb.create_sheet("Fasilitas Umum")
sheet(ws2, fas, dict(nama=30, jenis=13, ringkasan=40, dusun=16, lat=11, lng=11, keterangan=80, catatan=50))
ws3 = wb.create_sheet("Keterangan")
for line in [
    ["Kolom kuning = data belum ada atau perlu dicek tim."],
    [],
    ["kategori destinasi", "alam, budaya, ekraf, seni (mengikuti cluster di sheet asli)"],
    ["ikon destinasi", "daur-ulang, kuliner, gamelan, silat, kopi, biji-kopi, domba, edukasi, rumah-adat, air, hutan, kawah, tani, pupuk"],
    ["jenis fasilitas", "balai, masjid, sekolah, sehat, pasar, parkir, toilet, penginapan, perpustakaan"],
    ["ringkasan", "Keterangan singkat fasilitas yang tampil di daftar dan popup peta."],
    ["koordinat", "Sudah diubah ke desimal (lat negatif = lintang selatan). Format DMS dari sheet dikonversi otomatis."],
    ["foto", "Nama file yang disarankan; simpan foto di folder foto/ dengan nama ini."],
]:
    ws3.append(line)
ws3.column_dimensions["A"].width = 22; ws3.column_dimensions["B"].width = 100
wb.save(f"{OUT}/data-peta-laksana.xlsx")

print(f"destinasi: {len(dest)}  fasilitas: {len(fas)}")
for d in dest: print(f"  D{d['no']:>2} {d['kategori']:<6} {str(d['lat']):>10} {str(d['lng']):>11}  {d['nama']}")
for f in fas: print(f"  F   {f['jenis']:<12} {str(f['lat']):>10} {str(f['lng']):>11}  {f['nama']}")
