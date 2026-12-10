# Peta cetak

| File | Isinya |
|---|---|
| `peta-cetak-A2.pdf` | File siap cetak, A2 mendatar (594 x 420 mm), vektor |
| `pratinjau.png` | Gambar pratinjau untuk dikirim ke grup atau percetakan |
| `layout-peta-cetak.html` | Sumber layout. Buka di Chrome untuk melihat, atau ekspor ulang ke PDF |

Layout dibuat dari data yang sama dengan website: destinasi dan fasilitas dari `data/`, jalan dan sungai dari
OpenStreetMap, relief dan kontur dari data ketinggian (Terrain Tiles, SRTM) yang disimpan di `data/dem-laksana.png`.

Isi lembar:

- Peta kecil seluruh wilayah (sekitar 1 : 60.000) untuk orientasi, dengan kotak letak panel A dan B.
- Panel A, Dusun Bawah / pusat desa, skala 1 : 5.000.
- Panel B, Kamojang, skala 1 : 8.000.
- Di panel A dan B, setiap destinasi tampil dengan ikon dan nomornya, dan setiap fasilitas umum tampil dengan simbol
  dan namanya. Simbol yang terlalu rapat (misalnya kelompok Kahuripan Kamojang) digeser sedikit, dan letak tepatnya
  ditandai titik kecil dengan garis penunjuk.
- Daftar destinasi dan fasilitas di samping. Huruf di kanan tiap baris menunjukkan panel tempat titik itu berada.
- Satu QR besar ke peta interaktif.

Destinasi atau fasilitas yang belum punya koordinat tetap masuk daftar dengan keterangan "belum dipetakan".
Saat ini Puskesmas Kecamatan Ibun, SDN Cibeet 1, dan MTs & MA Al Hidayah masih belum dipetakan. Isi kolom `lat` dan `lng`-nya
di `data/fasilitas.csv`, lalu buat ulang petanya.

## Membuat ulang setelah data berubah

```bash
python3 tools/perbarui_peta.py      # kalau CSV berubah
python3 tools/buat_peta_cetak.py    # tulis ulang layout-peta-cetak.html
```

Lalu buka `layout-peta-cetak.html` di Chrome, Cetak > Simpan sebagai PDF (ukuran kertas otomatis A2 mendatar,
centang "Grafis latar belakang"). Panel diatur di `PANEL` (skala, ukuran, dan aturan titik mana masuk panel mana). Letak label diatur di `LABEL`, dan simbol
yang digeser karena terlalu rapat diatur di `GESER`. Kalau ada destinasi baru, periksa pratinjau dan geser labelnya bila bertabrakan.

## Saat mencetak

- Cetak tanpa skala ulang ("Actual size" / 100%) supaya keterangan "Skala 1 : 20.000" tetap benar.
  Kalau dicetak di ukuran lain (A1, A0, banner), pakai skala batang di pojok kiri bawah.
- Bahan yang disarankan untuk dipasang di luar: albatros atau vinyl dengan laminasi doff, supaya tidak silau.
- Scan QR utama dari hasil cetak percobaan sebelum mencetak final.

## Referensi dari klien

`referensi/papan-peta-lama-klien.jpg`: foto papan peta Desa Wisata Laksana yang lama (kerja sama Telkom University).
Dipakai sebagai acuan desain peta cetak:

- Wilayah desa digambar sebagai satu bentuk memanjang mengikuti jalan utama Majalaya sampai Samarang (Garut).
- Arah peta di papan terbalik (Garut di atas, Majalaya di bawah). Peta cetak baru sebaiknya tetap utara di atas, dengan panah utara yang jelas.
- Tiap destinasi memakai ikon gambar dalam lingkaran, dan di daftar samping ada QR per destinasi.
- Beberapa destinasi di papan belum ada di data tim: Kamojang Hill Bridge, Bumi Perkemahan Rasamala, Kawasan Food Court,
  Curug Madi, Kawasan Pengkayaan Tanaman, Kamojang Bike Park, Palawija Pass. Perlu dicek apakah masih aktif.
