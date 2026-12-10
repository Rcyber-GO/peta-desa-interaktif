"""Pengaturan dan fungsi bersama untuk skrip di folder tools/."""
import csv
import os
import re
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SITUS = "https://rcyber-go.github.io/peta-desa-interaktif/"

# Pilihan isian yang dikenali peta (lihat README.md)
KATEGORI = {"alam": ("Alam", "#2f7d4f"), "budaya": ("Budaya", "#b5452a"),
            "ekraf": ("Ekonomi kreatif", "#a87508"), "seni": ("Seni", "#7b3f99")}
IKON = ["daur-ulang", "kuliner", "gamelan", "silat", "kopi", "biji-kopi", "domba", "edukasi",
        "rumah-adat", "air", "hutan", "kawah", "tani", "pupuk", "stroberi", "makam"]
JENIS_FASILITAS = ["balai", "penginapan", "perpustakaan", "masjid", "sekolah", "sehat", "pasar", "parkir", "toilet"]


def slug(teks):
    """'Kawah Kamojang' -> 'kawah-kamojang'. Dipakai untuk alamat halaman (#...) dan nama file QR."""
    t = unicodedata.normalize("NFKD", teks).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def baca_csv(nama_file):
    with open(os.path.join(DATA, nama_file), encoding="utf-8-sig", newline="") as f:
        teks = f.read()
    # Excel berbahasa Indonesia kadang menyimpan CSV dengan pemisah titik koma
    baris1 = teks.split("\n", 1)[0]
    pemisah = ";" if baris1.count(";") > baris1.count(",") else ","
    rows = csv.DictReader(teks.splitlines(keepends=True), delimiter=pemisah)
    return [{k.strip(): (v or "").strip() for k, v in r.items() if k} for r in rows]


def punya_koordinat(r):
    return bool(r.get("lat")) and bool(r.get("lng"))
