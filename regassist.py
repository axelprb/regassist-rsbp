#!/usr/bin/env python3
"""ITS-RegAssist: sistem berbasis pengetahuan untuk penalaran Peraturan Akademik
Program Sarjana ITS (Peraturan Rektor No. 33 Tahun 2025), memakai ontologi OWL 2,
aturan SWRL, dan reasoner Pellet melalui Owlready2.

Perintah:
    python regassist.py build
    python regassist.py stats
    python regassist.py query CQ1 M02
    python regassist.py query CQ2 M05 EF234201
    python regassist.py query CQ3 CUTI01
    python regassist.py query CQ4 M11
    python regassist.py query CQ5 M12
    python regassist.py query CQ6 M13
Tambahkan --teks untuk keluaran berbentuk penjelasan kalimat.
"""
import argparse
import csv
import json
import sys
import types
from pathlib import Path

from owlready2 import (
    AllDisjoint, DataProperty, FunctionalProperty, Imp, ObjectProperty, Thing,
    get_ontology, sync_reasoner_pellet, OwlReadyInconsistentOntologyError,
)

BASE = Path(__file__).resolve().parent
DATA = BASE / "data"
OWL_PATH = BASE / "ITS-RegAssist_Week14.owl"
IRI = "http://its.ac.id/regassist/onto.owl"

KUOTA_CUTI_UMUM = 4        # Pasal 74 ayat (2) a
SEMESTER_EVALUASI = 10     # Pasal 69 ayat (1) b angka 1
SKS_EVALUASI = 100         # Pasal 69 ayat (1) b angka 1

NILAI = {"A": 400, "AB": 350, "B": 300, "BC": 250, "C": 200, "D": 100, "E": 0}  # Pasal 68 ayat (3)

PASAL = {
    "Pasal_51_1": ("Pasal 51 ayat (1)", "Semester I dan II: beban belajar paling banyak 20 sks."),
    "Pasal_51_2": ("Pasal 51 ayat (2)", "Semester III dst.: beban belajar menurut IPS semester sebelumnya dan persetujuan dosen wali."),
    "Pasal_70_1": ("Pasal 70 ayat (1)", "Mata kuliah berprasyarat dapat diambil jika nilai prasyarat paling rendah D."),
    "Pasal_74_1": ("Pasal 74 ayat (1)", "Syarat cuti: sudah 2 semester pertama kecuali hamil/pengobatan; dalam masa studi maksimum."),
    "Pasal_74_2": ("Pasal 74 ayat (2) a", "Cuti Program Sarjana paling lama 4 semester selama studi."),
    "Pasal_74_3": ("Pasal 74 ayat (3)", "Pengajuan paling lambat 4 minggu setelah semester dimulai, kecuali alasan khusus dengan dokumen."),
    "Pasal_74_4": ("Pasal 74 ayat (4)", "Cuti alasan khusus tidak mengurangi hak cuti ayat (2)."),
    "Pasal_74_6": ("Pasal 74 ayat (6)", "Setiap cuti paling lama 2 semester berturut-turut."),
    "Pasal_69_1_b_1": ("Pasal 69 ayat (1) huruf b angka 1", "Evaluasi pertama tahap sarjana akhir semester X: minimal 100 sks nilai minimal C."),
    "Pasal_75_1_d": ("Pasal 75 ayat (1) huruf d", "Dapat dinyatakan berhenti studi bila tidak memenuhi evaluasi tahap sarjana."),
}


# ---------------------------------------------------------------- data


def baca_csv(nama):
    with open(DATA / nama, newline="", encoding="utf-8") as f:
        return [{k.strip(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(f)]


def ke_int(s):
    return int(s) if s != "" else None


def ke_ips(s):
    """'3,72' atau '3.72' -> 372 (satuan perseratus). Kosong -> None."""
    if s == "":
        return None
    return int(round(float(s.replace(",", ".")) * 100))


def ke_bool(s):
    s = s.lower()
    if s == "":
        return None
    if s in ("ya", "true", "1"):
        return True
    if s in ("tidak", "false", "0"):
        return False
    raise ValueError(f"nilai boolean tidak dikenal: {s!r}")


def muat_data():
    D = {
        "mk": baca_csv("matakuliah.csv"),
        "mhs": baca_csv("mahasiswa.csv"),
        "ambil": baca_csv("pengambilan.csv"),
        "cuti": baca_csv("cuti.csv"),
        "aturan": json.load(open(DATA / "aturan.json", encoding="utf-8")),
    }
    kesalahan = []
    kode_mk = [r["kode"] for r in D["mk"]]
    id_mhs = [r["id_mhs"] for r in D["mhs"]]
    for nama, daftar in (("kode mata kuliah", kode_mk), ("ID mahasiswa", id_mhs),
                         ("ID pengajuan", [r["id_pengajuan"] for r in D["cuti"]]),
                         ("ID aturan", [a["id"] for a in D["aturan"]])):
        if len(daftar) != len(set(daftar)):
            kesalahan.append(f"duplikasi {nama}")
    for r in D["mk"]:
        for p in filter(None, r["prasyarat"].split(";")):
            if p not in kode_mk:
                kesalahan.append(f"prasyarat {p} pada {r['kode']} tidak ada di katalog")
    for r in D["mhs"]:
        ips = ke_ips(r["ips_semester_lalu"])
        if ips is not None and not 0 <= ips <= 400:
            kesalahan.append(f"IPS di luar rentang untuk {r['id_mhs']}")
        for k in ("semester_tujuan", "semester_ditempuh", "semester_evaluasi"):
            v = ke_int(r[k])
            if v is not None and not 1 <= v <= 14:
                kesalahan.append(f"{k} di luar rentang untuk {r['id_mhs']}")
    seen = set()
    for r in D["ambil"]:
        if r["id_mhs"] not in id_mhs:
            kesalahan.append(f"pengambilan: mahasiswa {r['id_mhs']} tidak ada")
        if r["kode_mk"] not in kode_mk:
            kesalahan.append(f"pengambilan: mata kuliah {r['kode_mk']} tidak ada")
        if r["nilai_huruf"] not in NILAI:
            kesalahan.append(f"pengambilan: nilai {r['nilai_huruf']} tidak dikenal")
        kunci = (r["id_mhs"], r["kode_mk"], r["semester_ambil"])
        if kunci in seen:
            kesalahan.append(f"pengambilan duplikat: {kunci}")
        seen.add(kunci)
    for r in D["cuti"]:
        if r["id_mhs"] not in id_mhs:
            kesalahan.append(f"cuti: mahasiswa {r['id_mhs']} tidak ada")
        if r["jalur"] not in ("umum", "khusus"):
            kesalahan.append(f"cuti: jalur {r['jalur']} tidak dikenal")
    if kesalahan:
        raise SystemExit("Data tidak valid:\n  - " + "\n  - ".join(kesalahan))
    return D


# ------------------------------------------------------------- ontologi


def definisikan_skema(onto):
    with onto:
        class Mahasiswa(Thing): pass
        class MataKuliah(Thing): pass
        class NilaiHuruf(Thing): pass
        class Pengambilan(Thing): pass
        class PengajuanCuti(Thing): pass
        class Pasal(Thing): pass
        class Keputusan(Thing): pass
        class Memenuhi(Keputusan): pass
        class TidakMemenuhi(Keputusan): pass
        class DataBelumTersedia(Keputusan): pass
        AllDisjoint([Memenuhi, TidakMemenuhi, DataBelumTersedia])
        class PeriksaBeban(Keputusan): pass
        class PeriksaPrasyarat(Keputusan): pass
        class PeriksaItemPrasyarat(Keputusan): pass
        class PeriksaCutiUmum(Keputusan): pass
        class PeriksaCutiKhusus(Keputusan): pass
        class PeriksaEvaluasiSarjana(Keputusan): pass
        class PeriksaBerhentiStudi(Keputusan): pass

        def op(nama, domain, rng, fungsional=False):
            bases = (ObjectProperty, FunctionalProperty) if fungsional else (ObjectProperty,)
            k = types.new_class(nama, bases)
            k.domain = [domain]
            k.range = [rng]

        def dp(nama, tipe, fungsional=True):
            bases = (DataProperty, FunctionalProperty) if fungsional else (DataProperty,)
            k = types.new_class(nama, bases)
            k.range = [tipe]

        op("memiliki_prasyarat", MataKuliah, MataKuliah)
        op("pemilik_rekaman", Pengambilan, Mahasiswa, True)
        op("mata_kuliah_rekaman", Pengambilan, MataKuliah, True)
        op("bernilai", Pengambilan, NilaiHuruf, True)
        op("diajukan_oleh", PengajuanCuti, Mahasiswa, True)
        op("untuk_mahasiswa", Keputusan, Mahasiswa, True)
        op("mata_kuliah_tujuan", Keputusan, MataKuliah, True)
        op("item_prasyarat", PeriksaPrasyarat, PeriksaItemPrasyarat)
        op("memakai_rekaman", PeriksaItemPrasyarat, Pengambilan, True)
        op("merujuk_evaluasi", PeriksaBerhentiStudi, PeriksaEvaluasiSarjana, True)
        op("dasar_hukum", Keputusan, Pasal)

        # data property (tanpa domain agar reasoner tidak menyimpulkan kelas dari domain)
        for nama in ("kode", "nama", "status_katalog", "jalur", "label_pasal", "ringkasan"):
            dp(nama, str)
        dp("aturan_terpicu", str, fungsional=False)
        for nama in ("sks", "bobot_perseratus", "semester_ambil",
                     "semester_tujuan", "ips_terakhir_perseratus", "ips_perseratus",
                     "semester_ditempuh", "cuti_umum_terpakai", "durasi",
                     "semester_evaluasi", "sks_minimal_c", "maks_sks", "sisa_cuti"):
            dp(nama, int)
        for nama in ("transkrip_lengkap", "rekap_lengkap", "dokumen_ada",
                     "tenggat_ok", "bukti_belum_diambil"):
            dp(nama, bool)


def isi_abox(onto, D):
    nilai = {}
    for huruf, bobot in NILAI.items():
        n = onto.NilaiHuruf(f"Nilai_{huruf}")
        n.bobot_perseratus = bobot
        nilai[huruf] = n
    for nama, (label, ringkasan) in PASAL.items():
        p = onto.Pasal(nama)
        p.label_pasal = label
        p.ringkasan = ringkasan

    mk = {}
    for r in D["mk"]:
        k = onto.MataKuliah(f"MK_{r['kode']}")
        k.kode, k.nama, k.status_katalog = r["kode"], r["nama"], r["status_katalog"]
        if ke_int(r["sks"]) is not None:
            k.sks = ke_int(r["sks"])
        mk[r["kode"]] = k
    for r in D["mk"]:
        for p in filter(None, r["prasyarat"].split(";")):
            mk[r["kode"]].memiliki_prasyarat.append(mk[p])

    mhs = {}
    for r in D["mhs"]:
        m = onto.Mahasiswa(r["id_mhs"])
        m.nama = r["nama"]
        for kolom, prop, fn in (
            ("semester_tujuan", "semester_tujuan", ke_int),
            ("ips_semester_lalu", "ips_terakhir_perseratus", ke_ips),
            ("transkrip_lengkap", "transkrip_lengkap", ke_bool),
            ("semester_ditempuh", "semester_ditempuh", ke_int),
            ("cuti_umum_terpakai", "cuti_umum_terpakai", ke_int),
            ("semester_evaluasi", "semester_evaluasi", ke_int),
            ("sks_minimal_c", "sks_minimal_c", ke_int),
            ("rekap_lengkap", "rekap_lengkap", ke_bool),
        ):
            v = fn(r[kolom])
            if v is not None:
                setattr(m, prop, v)
        mhs[r["id_mhs"]] = m

    for r in D["ambil"]:
        g = onto.Pengambilan(f"PGB_{r['id_mhs']}_{r['kode_mk']}_S{r['semester_ambil']}")
        g.pemilik_rekaman = mhs[r["id_mhs"]]
        g.mata_kuliah_rekaman = mk[r["kode_mk"]]
        g.bernilai = nilai[r["nilai_huruf"]]
        g.semester_ambil = int(r["semester_ambil"])

    for r in D["cuti"]:
        c = onto.PengajuanCuti(r["id_pengajuan"])
        c.diajukan_oleh = mhs[r["id_mhs"]]
        c.jalur = r["jalur"]
        c.durasi = int(r["durasi"])
        for kolom in ("dokumen_ada", "tenggat_ok"):
            v = ke_bool(r[kolom])
            if v is not None:
                setattr(c, kolom, v)


def muat_aturan(onto, aturan):
    for a in aturan:
        kepala = list(a["kesimpulan"])
        kepala.append(f'aturan_terpicu(?x, "{a["id"]}")')
        kepala += [f"dasar_hukum(?x, {d})" for d in a["dasar"]]
        teks = f'{a["kondisi"]} -> {", ".join(kepala)}'
        with onto:
            Imp().set_as_rule(teks)


def build():
    D = muat_data()
    onto = get_ontology(IRI)
    definisikan_skema(onto)
    isi_abox(onto, D)
    muat_aturan(onto, D["aturan"])
    onto.save(file=str(OWL_PATH), format="rdfxml")
    print(f"Berkas {OWL_PATH.name} dibuat: {len(D['aturan'])} aturan SWRL.")


def stats():
    onto = get_ontology(f"file://{OWL_PATH}").load()
    D = muat_data()
    hasil = {k: len(list(getattr(onto, k).instances()))
             for k in ("MataKuliah", "Mahasiswa", "Pengambilan", "NilaiHuruf", "PengajuanCuti", "Pasal")}
    hasil["total_individu_dasar"] = sum(hasil.values())
    hasil["aturan_swrl"] = len(list(onto.rules()))
    per_pasal = {}
    for a in D["aturan"]:
        nomor = "Pasal " + a["pasal"].split()[0]
        per_pasal[nomor] = per_pasal.get(nomor, 0) + 1
    hasil["aturan_per_pasal"] = per_pasal
    print(json.dumps(hasil, ensure_ascii=False, indent=2))


# ------------------------------------------------------------ penalaran


def pellet():
    sync_reasoner_pellet(infer_property_values=True, infer_data_property_values=True, debug=0)


def status_dari(onto, p):
    if isinstance(p, onto.TidakMemenuhi):
        return "TidakMemenuhi"
    if isinstance(p, onto.Memenuhi):
        return "Memenuhi"
    return None


def jejak(*pemeriksaan):
    aturan, dasar = set(), set()
    for p in pemeriksaan:
        aturan.update(p.aturan_terpicu)
        dasar.update(d.label_pasal for d in p.dasar_hukum)
    return sorted(aturan), sorted(dasar)


def dbt(cq, m, hilang, **extra):
    return {"cq": cq, "mahasiswa": m.name, "status": "DataBelumTersedia", "data_hilang": hilang, **extra}


def cq1(onto, m):
    sem, ips = m.semester_tujuan, m.ips_terakhir_perseratus
    hilang = []
    if sem is None:
        hilang.append("semester_tujuan")
    elif sem >= 3 and ips is None:
        hilang.append("ips_semester_sebelumnya")
    if hilang:
        return dbt("CQ1", m, hilang)
    p = onto.PeriksaBeban(f"PeriksaBeban_{m.name}")
    p.untuk_mahasiswa = m
    p.semester_tujuan = sem
    if ips is not None:
        p.ips_perseratus = ips
    pellet()
    aturan, dasar = jejak(p)
    maks = p.maks_sks
    return {"cq": "CQ1", "mahasiswa": m.name, "status": "Memenuhi" if maks is not None else "TidakTerbukti",
            "maks_sks": int(maks) if maks is not None else None,
            "fakta": {"semester_tujuan": sem, "ips_semester_sebelumnya": ips / 100 if ips is not None else None},
            "aturan": aturan, "dasar": dasar,
            "catatan": "Pengambilan tetap memerlukan persetujuan dosen wali (Pasal 51 ayat (2))."}


def cq2(onto, m, kode):
    tujuan = onto[f"MK_{kode}"]
    if tujuan is None:
        raise SystemExit(f"Mata kuliah {kode} tidak ada di katalog.")
    catatan = f"Katalog: {tujuan.status_katalog}" if tujuan.status_katalog else None
    prasyarat = list(tujuan.memiliki_prasyarat)
    if not prasyarat:
        return {"cq": "CQ2", "mahasiswa": m.name, "mata_kuliah": kode, "status": "Memenuhi",
                "catatan": "Mata kuliah tidak berprasyarat di katalog. " + (catatan or "")}
    induk = onto.PeriksaPrasyarat(f"PeriksaPrasyarat_{m.name}_{kode}")
    induk.untuk_mahasiswa = m
    induk.mata_kuliah_tujuan = tujuan
    items, hilang = {}, []
    for pr in prasyarat:
        rekaman = [r for r in onto.Pengambilan.instances()
                   if r.pemilik_rekaman == m and r.mata_kuliah_rekaman == pr]
        item = onto.PeriksaItemPrasyarat(f"Item_{m.name}_{pr.kode}")
        item.untuk_mahasiswa = m
        item.mata_kuliah_tujuan = pr
        induk.item_prasyarat.append(item)
        if rekaman:
            item.memakai_rekaman = max(rekaman, key=lambda r: r.semester_ambil)  # nilai terakhir (Pasal 64 ayat 14)
        elif m.transkrip_lengkap is True:
            item.bukti_belum_diambil = True  # closed-world lokal: transkrip lengkap tanpa catatan
        else:
            hilang.append(f"nilai_{pr.kode}")
        items[pr.kode] = item
    pellet()
    rincian, semua = [], []
    for kd, item in items.items():
        st = status_dari(onto, item)
        semua.append(st)
        aturan, dasar = jejak(item)
        nilai = item.memakai_rekaman.bernilai.name.replace("Nilai_", "") if item.memakai_rekaman else None
        rincian.append({"prasyarat": kd, "nilai": nilai, "status": st or "DataBelumTersedia",
                        "aturan": aturan, "dasar": dasar})
    if "TidakMemenuhi" in semua:
        status = "TidakMemenuhi"
    elif all(s == "Memenuhi" for s in semua):
        status = "Memenuhi"
    else:
        status = "DataBelumTersedia"
    h = {"cq": "CQ2", "mahasiswa": m.name, "mata_kuliah": kode, "status": status, "rincian": rincian}
    if status == "DataBelumTersedia":
        h["data_hilang"] = hilang
    if catatan:
        h["catatan"] = catatan
    return h


def cq3(onto, c):
    m = c.diajukan_oleh
    umum = c.jalur == "umum"
    hilang = []
    terpakai = m.cuti_umum_terpakai
    if c.durasi is None:
        hilang.append("durasi")
    if terpakai is None:
        hilang.append("cuti_umum_terpakai")
    if umum:
        if m.semester_ditempuh is None:
            hilang.append("semester_ditempuh")
        if c.tenggat_ok is None:
            hilang.append("tenggat_ok")
    elif c.dokumen_ada is None:
        hilang.append("dokumen_ada")
    if hilang:
        return dbt("CQ3", m, hilang, pengajuan=c.name)
    kelas = onto.PeriksaCutiUmum if umum else onto.PeriksaCutiKhusus
    p = kelas(f"PeriksaCuti_{c.name}")
    p.untuk_mahasiswa = m
    p.durasi = c.durasi
    p.cuti_umum_terpakai = terpakai
    if umum:
        p.semester_ditempuh = m.semester_ditempuh
        p.tenggat_ok = c.tenggat_ok
    else:
        p.dokumen_ada = c.dokumen_ada
    pellet()
    st = status_dari(onto, p)
    aturan, dasar = jejak(p)
    sisa = p.sisa_cuti if st == "Memenuhi" else KUOTA_CUTI_UMUM - terpakai
    return {"cq": "CQ3", "mahasiswa": m.name, "pengajuan": c.name, "jalur": c.jalur,
            "status": st or "TidakTerbukti", "sisa_jatah_cuti_umum": int(sisa),
            "fakta": {"durasi": c.durasi, "cuti_umum_terpakai": terpakai},
            "aturan": aturan, "dasar": dasar}


def bangun_evaluasi(onto, m):
    sem, sks, lengkap = m.semester_evaluasi, m.sks_minimal_c, m.rekap_lengkap
    hilang = []
    if sem is None:
        hilang.append("semester_evaluasi")
    if sks is None:
        hilang.append("rekap_sks_minimal_c")
    elif sks < SKS_EVALUASI and lengkap is not True:
        hilang.append("kelengkapan_rekap_sks")
    if hilang:
        return None, hilang
    p = onto.PeriksaEvaluasiSarjana(f"PeriksaEvaluasi_{m.name}")
    p.untuk_mahasiswa = m
    p.semester_evaluasi = sem
    p.sks_minimal_c = sks
    if lengkap is not None:
        p.rekap_lengkap = lengkap
    return p, []


def cq4(onto, m):
    p, hilang = bangun_evaluasi(onto, m)
    if p is None:
        return dbt("CQ4", m, hilang)
    if p.semester_evaluasi < SEMESTER_EVALUASI:
        return {"cq": "CQ4", "mahasiswa": m.name, "status": "BelumWaktunya",
                "catatan": "Evaluasi pertama tahap sarjana dilakukan pada akhir semester X."}
    pellet()
    st = status_dari(onto, p)
    aturan, dasar = jejak(p)
    h = {"cq": "CQ4", "mahasiswa": m.name, "status": st or "TidakTerbukti",
         "fakta": {"semester_evaluasi": p.semester_evaluasi, "sks_minimal_c": p.sks_minimal_c},
         "aturan": aturan, "dasar": dasar}
    if st == "TidakMemenuhi":
        h["kekurangan_sks"] = SKS_EVALUASI - p.sks_minimal_c
    return h


def cq5(onto, m):
    e, hilang = bangun_evaluasi(onto, m)
    if e is None:
        return dbt("CQ5", m, hilang)
    if e.semester_evaluasi < SEMESTER_EVALUASI:
        return {"cq": "CQ5", "mahasiswa": m.name, "status": "BelumWaktunya",
                "catatan": "Evaluasi pertama tahap sarjana dilakukan pada akhir semester X."}
    b = onto.PeriksaBerhentiStudi(f"PeriksaBerhenti_{m.name}")
    b.untuk_mahasiswa = m
    b.merujuk_evaluasi = e
    pellet()
    st_b, st_e = status_dari(onto, b), status_dari(onto, e)
    aturan, dasar = jejak(e, b)
    uraian = {"Memenuhi": "Memenuhi dasar berhenti studi (tidak memenuhi evaluasi tahap sarjana).",
              "TidakMemenuhi": "Tidak ada dasar berhenti studi dari evaluasi tahap sarjana."}
    return {"cq": "CQ5", "mahasiswa": m.name, "status": st_b or "TidakTerbukti",
            "evaluasi_tahap_sarjana": st_e, "uraian": uraian.get(st_b),
            "fakta": {"semester_evaluasi": e.semester_evaluasi, "sks_minimal_c": e.sks_minimal_c},
            "aturan": aturan, "dasar": dasar,
            "catatan": "Penetapan berhenti studi dilakukan dengan Keputusan Rektor (Pasal 75 ayat (2))."}


def cq6(onto, m):
    kurang = {}
    h1 = []
    if m.semester_tujuan is None:
        h1.append("semester_tujuan")
    elif m.semester_tujuan >= 3 and m.ips_terakhir_perseratus is None:
        h1.append("ips_semester_sebelumnya")
    if h1:
        kurang["CQ1"] = h1
    if m.transkrip_lengkap is not True:
        kurang["CQ2"] = ["transkrip_lengkap"]
    for c in onto.PengajuanCuti.instances():
        if c.diajukan_oleh == m:
            hc = []
            if m.cuti_umum_terpakai is None:
                hc.append("cuti_umum_terpakai")
            if c.jalur == "umum":
                if m.semester_ditempuh is None:
                    hc.append("semester_ditempuh")
                if c.tenggat_ok is None:
                    hc.append("tenggat_ok")
            elif c.dokumen_ada is None:
                hc.append("dokumen_ada")
            if hc:
                kurang[f"CQ3:{c.name}"] = hc
    _, h4 = bangun_evaluasi(onto, m)
    if h4:
        kurang["CQ4/CQ5"] = h4
    return {"cq": "CQ6", "mahasiswa": m.name, "status": "DataBelumTersedia" if kurang else "Lengkap",
            "data_hilang_per_cq": kurang}


# ------------------------------------------------------------ keluaran


def teks(h, deskripsi):
    baris = [f"{k:<10}: {v}" for k, v in h.items()
             if k not in ("aturan", "dasar", "fakta", "rincian", "data_hilang", "data_hilang_per_cq", "catatan")]
    if h.get("fakta"):
        baris.append("Fakta     : " + ", ".join(f"{k} = {v}" for k, v in h["fakta"].items()))
    for r in h.get("rincian", []):
        baris.append(f"Prasyarat : {r['prasyarat']} nilai {r['nilai']} -> {r['status']} ({', '.join(r['aturan'])})")
    if h.get("data_hilang"):
        baris.append("Data hilang: " + ", ".join(h["data_hilang"]))
    if h.get("data_hilang_per_cq"):
        for k, v in h["data_hilang_per_cq"].items():
            baris.append(f"Data hilang {k}: {', '.join(v)}")
    for a in h.get("aturan", []):
        baris.append(f"Aturan    : {a} ({deskripsi.get(a, '')})")
    if h.get("dasar"):
        baris.append("Dasar     : " + "; ".join(h["dasar"]) + " Peraturan Rektor ITS No. 33 Tahun 2025")
    if h.get("catatan"):
        baris.append("Catatan   : " + h["catatan"])
    return "\n".join(baris)


def query(cq, ident, kode, sebagai_teks):
    if not OWL_PATH.exists():
        raise SystemExit("Jalankan 'python regassist.py build' terlebih dahulu.")
    onto = get_ontology(f"file://{OWL_PATH}").load()
    deskripsi = {a["id"]: a["deskripsi"] for a in json.load(open(DATA / "aturan.json", encoding="utf-8"))}
    entitas = onto[ident]
    if entitas is None:
        raise SystemExit(f"ID {ident} tidak ditemukan.")
    try:
        if cq == "CQ1": h = cq1(onto, entitas)
        elif cq == "CQ2":
            if not kode:
                raise SystemExit("CQ2 membutuhkan kode mata kuliah.")
            h = cq2(onto, entitas, kode)
        elif cq == "CQ3": h = cq3(onto, entitas)
        elif cq == "CQ4": h = cq4(onto, entitas)
        elif cq == "CQ5": h = cq5(onto, entitas)
        elif cq == "CQ6": h = cq6(onto, entitas)
        else:
            raise SystemExit("CQ harus salah satu dari CQ1 sampai CQ6.")
    except OwlReadyInconsistentOntologyError:
        h = {"cq": cq, "status": "Inkonsisten",
             "catatan": "Reasoner mendeteksi data atau aturan yang saling bertentangan."}
    print(teks(h, deskripsi) if sebagai_teks else json.dumps(h, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(description="ITS-RegAssist")
    sub = ap.add_subparsers(dest="perintah", required=True)
    sub.add_parser("build")
    sub.add_parser("stats")
    q = sub.add_parser("query")
    q.add_argument("cq")
    q.add_argument("ident", help="ID mahasiswa (CQ1,2,4,5,6) atau ID pengajuan cuti (CQ3)")
    q.add_argument("kode", nargs="?", help="kode mata kuliah (khusus CQ2)")
    q.add_argument("--teks", action="store_true", help="keluaran berbentuk penjelasan kalimat")
    a = ap.parse_args()
    if a.perintah == "build": build()
    elif a.perintah == "stats": stats()
    else: query(a.cq.upper(), a.ident, a.kode, a.teks)


if __name__ == "__main__":
    main()
