# Peta cetak

| File | Isinya |
|---|---|
| `peta-cetak-A2.pdf` | File siap cetak, A2 mendatar (594 x 420 mm), vektor |
| `pratinjau.png` | Gambar pratinjau untuk dikirim ke grup atau percetakan |
| `layout-peta-cetak.html` | Sumber layout. Buka di Chrome untuk melihat, atau ekspor ulang ke PDF |

Layout dibuat dari data yang sama dengan website: destinasi dan fasilitas dari `data/`, jalan dan sungai dari
OpenStreetMap, relief dan kontur dari data ketinggian (Terrain Tiles, SRTM) yang disimpan di `data/dem-laksana.png`.

Isi lembar:

- Peta utama skala 1 : 20.000, utara di atas, relief + kontur 50 m, jalan, sungai, dan titik destinasi bergambar ikon.
- Peta detail A skala 1 : 6.000 untuk pusat desa (Dusun Bawah), karena titik-titiknya terlalu rapat di peta utama.
- Peta detail B skala 1 : 1.500 untuk kelompok Kahuripan Kamojang (KTH Gunung Kamojang, KWT Rengganis 76,
  Kahuripan Kamojang, musala, toilet, parkir), yang jaraknya hanya puluhan meter. Isi kelompok ini diatur di `B_ID`.
- Daftar semua destinasi (nomor sama dengan titik di peta), tanpa QR per destinasi.
- Satu QR besar ke peta interaktif.

Destinasi yang titiknya belum ada tetap masuk daftar dengan keterangan "Titik belum dipetakan".

## Membuat ulang setelah data berubah

```bash
python3 tools/perbarui_peta.py      # kalau CSV berubah
python3 tools/buat_peta_cetak.py    # tulis ulang layout-peta-cetak.html
```

Lalu buka `layout-peta-cetak.html` di Chrome, Cetak > Simpan sebagai PDF (ukuran kertas otomatis A2 mendatar,
centang "Grafis latar belakang"). Letak label nama destinasi diatur di `LABEL`, `LABEL_A`, `LABEL_B`, dan `FLABEL` dalam skrip;
kalau ada destinasi baru, periksa pratinjau dan geser labelnya bila bertabrakan.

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
