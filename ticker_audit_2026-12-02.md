# Audit 57 Ticker Gagal — Full IDX Scanner

Tanggal audit: 2 Desember 2026  
Branch: `full-idx-upgrade`  
Sumber hasil scan: `results.json` dari Run #6.

## Ringkasan hasil Run #6
- Universe: 951 ticker.
- Data berhasil: 894.
- Download gagal: 57.
- Tanggal candle terakhir: 1 Desember 2026.
- Gagal download tidak otomatis berarti saham delisting.

## A. Teridentifikasi delisting pada 2026
Kode yang cocok dengan daftar delisting efektif 10 November 2026 dan data delisting BEI untuk CNTX pada 30 Juli 2026:

`CNTX, COWL, DUCK, ENVY, GOLL, LCGP, LMAS, MABA, MTRA, PLAS, SBAT, SKYB, SRIL, SUGI, TDPM, TOYS, TRIL, UNIT`

Total: 18 ticker.

Sumber:
- BEI, Delisted Company — July 2026: https://www.idx.id/en/market-data/statistical-reports/digital-statistic/monthly/corporate-action-of-listed-companies/delisted-company
- DetikFinance, 10 November 2026: https://finance.detik.com/bursa-dan-valas/d-8746262/bursa-depak-18-emiten-mulai-hari-ini

## B. Cocok dengan daftar suspensi 2026 — bukan berarti delisting

`ARMY, BTEL, CBMF, CPRI, GAMA, HKMU, HOME, HOTL, JSKY, KBRI, NUSA, POOL, PURE, RIMO, SIMA, TECH, TRAM`

Total: 17 ticker. Status suspensi harus dicek ulang sebelum ticker dihapus dari universe.

Sumber:
- CNBC Indonesia, 30 Oktober 2026: https://www.cnbcindonesia.com/market/20261030101234-17-780844/telat-lapor-keuangan-62-saham-kena-suspensi-bursa-ini-daftarnya
- BEI, Suspensi lebih dari 6 bulan: https://www.idx.id/id/perusahaan-tercatat/suspensi-6-bulan/

## C. Belum terklasifikasi — perlu verifikasi

`FORZ, FREN, HDTX, IIKP, JKSW, KPAL, KPAS, KRAH, MAGP, MAMI, MASA, META, MFIN, MYRX, NIPS, OCAP, POSA, PRAS, SCPI, SMRU, TRIO, WSKT`

Total: 22 ticker.

Tidak ada perubahan otomatis terhadap `tickers.txt`. Laporan ini menjadi bahan pemeriksaan sebelum pembaruan manual.

## Rekomendasi
1. Jangan menghapus semua 57 ticker hanya karena Yahoo Finance mengembalikan 404/no data.
2. Tandai 18 ticker bagian A sebagai delisted berdasarkan referensi yang tercantum.
3. Tandai 17 ticker bagian B sebagai suspended/needs status recheck, bukan delisted.
4. Verifikasi 22 ticker bagian C ke data resmi BEI sebelum mengubah `tickers.txt`.
5. Periksa kembali pengumuman terbaru sebelum merge ke branch utama.

Catatan: audit ini mencocokkan daftar error dengan sumber publik yang ditemukan. Ini bukan pengganti pengumuman resmi BEI terbaru untuk setiap kode.
