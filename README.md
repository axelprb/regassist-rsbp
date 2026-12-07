# ITS-RegAssist

Sistem berbasis pengetahuan untuk penalaran Peraturan Akademik Program Sarjana ITS
(Peraturan Rektor No. 33 Tahun 2025) dengan ontologi OWL 2, aturan SWRL, dan reasoner Pellet
melalui Owlready2. Sistem bersifat advisory; keputusan resmi tetap pada dosen wali dan pimpinan ITS.

## Pasal yang dimodelkan
51 (batas sks), 70 ayat (1) (prasyarat), 74 (cuti), 69 ayat (1) huruf b angka 1 (evaluasi tahap sarjana),
75 ayat (1) huruf d (berhenti studi). Data mahasiswa seluruhnya sintetis.

## Kebutuhan
- Python 3.10+ dan Java (Pellet dijalankan lewat Java)
- `pip install -r requirements.txt` (Owlready2 0.47)

Teruji di Python 3.13 dengan OpenJDK 21. Owlready2 0.51 tidak cocok dengan Java 21 pada percobaan ini.

## Cara menjalankan
    python regassist.py build              # membentuk ITS-RegAssist_Week14.owl dari data/
    python regassist.py stats              # jumlah individu dan aturan
    python regassist.py query CQ1 M02      # batas sks
    python regassist.py query CQ2 M05 EF234201   # kelayakan mata kuliah (butuh kode MK)
    python regassist.py query CQ3 CUTI01   # pengajuan cuti (butuh ID pengajuan)
    python regassist.py query CQ4 M11      # evaluasi tahap sarjana
    python regassist.py query CQ5 M12      # dasar berhenti studi
    python regassist.py query CQ6 M13      # data yang masih kurang
Tambahkan `--teks` untuk keluaran berbentuk penjelasan kalimat (default JSON).

## Struktur
- `regassist.py` membangun ontologi, memuat aturan, menjalankan Pellet, dan menjawab CQ
- `data/aturan.json` 21 aturan SWRL (ID, pasal, kondisi, kesimpulan, dasar hukum)
- `data/*.csv` katalog mata kuliah, mahasiswa, pengambilan, pengajuan cuti (sintetis)
- `ITS-RegAssist_Week14.owl` hasil `build`, dapat dibuka di Protégé

## Tiga status keputusan
`Memenuhi`, `TidakMemenuhi`, `DataBelumTersedia`. Status tidak memenuhi hanya diturunkan dari fakta positif
(misalnya nilai E atau total cuti melebihi 4 semester) atau dari transkrip yang ditandai lengkap tanpa
catatan prasyarat. Data kosong menghasilkan `DataBelumTersedia` beserta daftar atribut yang hilang.

## Batasan saat ini
- Perhitungan IPS, IPK, dan total sks dari transkrip lengkap belum diimplementasikan; nilainya dimuat dari kolom CSV.
- Katalog (25 mata kuliah semester I-IV ditambah Keamanan Aplikasi sebagai contoh prasyarat ganda) berasal dari data proyek sebelumnya dan belum dicocokkan dengan dokumen Kurikulum 2023.
- Aturan R74_U6 (masa studi maksimum untuk cuti) adalah asumsi pemodelan atas Pasal 74 ayat (1) huruf b.
