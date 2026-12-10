# Peta Wisata Desa: folder kerja

Website: https://rcyber-go.github.io/peta-desa-interaktif/
Versi tim (dengan catatan data yang masih kurang dan daftar "Yang masih perlu disurvei"): https://rcyber-go.github.io/peta-desa-interaktif/?catatan
Tenggat: 9 Desember 2026

## Isi folder

| Folder / file | Isinya |
|---|---|
| `index.html` | Website peta interaktif (jangan dipindah) |
| `data/` | Tabel data yang diisi tim: destinasi, fasilitas, jalan |
| `foto/` | Foto tiap destinasi |
| `peta-cetak/` | File QGIS dan hasil ekspor peta cetak (PDF/PNG) |
| `qr/` | Gambar QR code untuk peta cetak dan papan destinasi |

## Cara mengisi

1. Buka `data/data-peta-laksana.xlsx` (atau `data/destinasi.csv` dan `data/fasilitas.csv`) di Excel atau Google Sheets.
   Destinasi dan fasilitas sudah diisi dari sheet tim. Di xlsx, sel kuning dan kolom "Perlu dicek / dilengkapi" menandai data yang belum ada atau perlu dicek; tab Petunjuk berisi cara mengisi.
   `data/jalan.csv` masih berisi baris contoh: hapus lalu ganti dengan data asli.
2. Koordinat: buka Google Maps, tekan lama di lokasi, lalu salin angka yang muncul.
   Angka pertama masuk ke kolom `lat`, angka kedua ke kolom `lng`. Contoh: `-7.29274, 110.10366`.
3. Foto: simpan di folder `foto/`, beri nama sesuai kolom `foto` di `destinasi.csv`
   (contoh `kawah-kamojang.jpg`). Foto langsung tampil di website begitu file-nya ada. Pakai foto mendatar (landscape), JPG, lebar sekitar 1600 px.
4. Sejarah: tulis 1 sampai 3 paragraf per destinasi. Sebutkan sumbernya (misalnya hasil wawancara dengan juru kunci atau tokoh desa).

## Memperbarui website setelah data berubah

Data di `data/destinasi.csv` dan `data/fasilitas.csv` disalin ke dalam `index.html`, jadi setelah CSV diubah
jalankan skrip di folder `tools/` (butuh Python 3, sekali pasang: `pip3 install -r tools/requirements.txt`):

```bash
python3 tools/perbarui_peta.py   # salin data CSV ke index.html, ambil ketinggian titik baru
python3 tools/buat_qr.py         # buat ulang QR per destinasi (kalau ada destinasi baru atau nama berubah)
```

Lalu commit dan push. Skrip lain:

- `tools/buat_peta_cetak.py`: buat ulang layout peta cetak A2 (`peta-cetak/`). Lihat `peta-cetak/README.md`.
- `tools/ambil_osm.py`: ambil ulang jalan dan sungai dari OpenStreetMap. Perlu kalau ada titik baru di luar area peta sekarang.
- `tools/buat_sheet_rapi.py`: buat ulang `data/data-peta-laksana.xlsx` (versi rapi untuk Google Sheet tim, dengan foto) dari CSV dan `foto/`.
  Impor ke Google Sheets lewat File > Impor > Upload > Ganti spreadsheet.
- `tools/impor_sheet.py`: impor dari Google Sheet asli tim (kolom Cluster, Titik Koordinat, Akses Jalan, Jam buka, Tiket,
  Kondisi Permukaan Jalan, dst.). Hasilnya menimpa CSV, jadi keputusan per baris (destinasi atau fasilitas, kategori,
  ikon, perbaikan nama, catatan) disimpan di `ATUR` dan `IKON` dalam skrip itu, bukan di CSV. Baris baru di sheet
  yang belum ada di `ATUR` otomatis jadi destinasi dan diberi catatan untuk dicek.

## Memperbarui dari Google Sheet tim

```bash
# File > Download > Microsoft Excel (.xlsx) di Google Sheets, lalu:
python3 tools/impor_sheet.py sheet-tim.xlsx /tmp/impor   # bandingkan dulu dengan data/, lalu salin CSV-nya
python3 tools/perbarui_peta.py
python3 tools/buat_qr.py
```

Foto yang ditempel di sheet tidak ikut otomatis: simpan ke `foto/` dengan nama sesuai kolom `foto` di CSV.

Kalau CSV disimpan dari Excel, pemisah titik koma dan koma desimal (`-7,10456`) tetap terbaca.

Peta dikunci ke area sekitar titik-titik data (sekitar 500 m di sekeliling titik terluar), dan bagian di
luarnya dibuat samar. Garis putus-putus itu bukan batas resmi desa karena batas Desa Laksana belum ada
di OpenStreetMap. Kalau tim punya batas desa (misalnya dari peta desa atau tracing di QGIS), garis
area bisa diganti dengan batas tersebut.

## QR code

- `qr/qr-peta-desa.png` / `.svg`: QR ke halaman utama peta.
- `qr/destinasi/`: satu QR per destinasi (PNG untuk cetak, SVG untuk desain). Tiap QR langsung membuka halaman destinasi itu.
- `qr/qr-destinasi.pdf`: lembar A4 berisi semua QR, siap cetak. Sumbernya `qr/qr-destinasi.html`.
- Alamat QR memakai nama destinasi (contoh `#kawah-kamojang`). Kalau nama destinasi diubah, QR-nya harus dibuat ulang.

## Pilihan isian

- `kategori` destinasi: `alam`, `budaya`, `ekraf`, `seni` (mengikuti cluster di sheet tim)
- `ikon` destinasi (gambar di penanda peta): `daur-ulang`, `kuliner`, `gamelan`, `silat`, `kopi`, `biji-kopi`, `domba`, `edukasi`, `rumah-adat`, `air`, `hutan`, `kawah`, `tani`, `pupuk`, `stroberi`, `makam`
- `jenis` fasilitas: `balai`, `masjid`, `sekolah`, `sehat`, `pasar`, `parkir`, `toilet`, `penginapan`, `perpustakaan`
- Destinasi = tempat atau kegiatan yang didatangi wisatawan. Fasilitas umum = layanan pendukung (kantor desa, penginapan, ibadah, parkir, toilet, dll.)
- Kolom `akses_jalan` (cara ke lokasi) dan `kondisi_jalan` (permukaan jalan) di destinasi diisi teks bebas dari sheet tim.
- `kondisi` di `data/jalan.csv`: `aspal`, `cor`, `tanah`, `setapak`
