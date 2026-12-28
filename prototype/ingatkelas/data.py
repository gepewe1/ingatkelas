"""Synthetic Biology XII data. NO real students, NO PII.

Students are pseudonyms (S-01..S-12) and every answer below was invented
for this prototype. Misconception bank is curated rule-based patterns for
heredity (pewarisan sifat) and evolution — the deterministic core that
keeps the demo $0 and reproducible without any LLM.
"""
from __future__ import annotations

# Each misconception: detection patterns (all substrings of a group must
# appear, case-insensitive), the correct concept, Socratic openers for the
# tutor agent, and a remedial-question template for the question agent.
MISCONCEPTIONS = [
    {
        "id": "M01", "topic": "heredity",
        "label": "Alel dominan = alel yang lebih umum/banyak di populasi",
        "patterns": [["dominan", "lebih umum"], ["dominan", "paling banyak"],
                     ["dominan", "lebih sering ditemukan"]],
        "correct": "Dominan/resesif soal ekspresi fenotipe pada heterozigot, "
                   "bukan frekuensi alel di populasi; alel resesif bisa jauh "
                   "lebih umum (mis. golongan darah O).",
        "socratic": [
            "Kalau alel dominan selalu yang paling umum, kenapa golongan "
            "darah O — yang resesif — justru paling banyak di dunia?",
            "Apa bedanya 'muncul pada heterozigot' dengan 'banyak di populasi'?",
        ],
        "remedial": {
            "stem": "Alel I^O bersifat resesif terhadap I^A, tetapi frekuensi "
                    "golongan darah O adalah yang tertinggi di banyak populasi. "
                    "Kesimpulan yang tepat adalah…",
            "options": ["A. Alel resesif selalu hilang dari populasi",
                        "B. Dominansi tidak menentukan frekuensi alel",
                        "C. I^O sebenarnya dominan",
                        "D. Frekuensi alel ditentukan fenotipe"],
            "key": "B",
            "rationale": "Menargetkan M01: memisahkan dominansi dari frekuensi.",
        },
    },
    {
        "id": "M02", "topic": "heredity",
        "label": "Persilangan Aa x Aa menghasilkan semua keturunan dominan",
        "patterns": [["aa x aa", "semua dominan"], ["aa x aa", "semuanya dominan"],
                     ["heterozigot", "semua anaknya dominan"]],
        "correct": "Aa x Aa -> genotipe 1 AA : 2 Aa : 1 aa, fenotipe 3 dominan "
                   ": 1 resesif; peluang resesif 25% tiap keturunan.",
        "socratic": [
            "Dari induk Aa, gamet apa saja yang bisa terbentuk — dan kalau "
            "gamet a bertemu gamet a, fenotipenya apa?",
            "Coba isi kotak Punnett 2x2 itu: berapa kotak yang aa?",
        ],
        "remedial": {
            "stem": "Persilangan Aa x Aa menghasilkan keturunan berfenotipe "
                    "resesif dengan peluang…",
            "options": ["A. 0%", "B. 25%", "C. 50%", "D. 75%"],
            "key": "B",
            "rationale": "Menargetkan M02: kotak Punnett Aa x Aa = 1/4 aa.",
        },
    },
    {
        "id": "M03", "topic": "evolution",
        "label": "Evolusi bertujuan / mutasi muncul karena dibutuhkan",
        "patterns": [["evolusi bertujuan"], ["mutasi", "karena dibutuhkan"],
                     ["bermutasi supaya"], ["beradaptasi karena ingin"]],
        "correct": "Mutasi acak terhadap kebutuhan; seleksi alam menyaring "
                   "variasi yang sudah ada, bukan menciptakan sifat sesuai tujuan.",
        "socratic": [
            "Kalau bakteri 'bermutasi supaya' kebal antibiotik, kenapa mutasi "
            "kebal juga ditemukan pada populasi yang belum pernah kena antibiotik?",
            "Mana yang datang dulu: variasinya, atau tekanannya?",
        ],
        "remedial": {
            "stem": "Resistensi antibiotik pada bakteri paling tepat dijelaskan "
                    "karena…",
            "options": ["A. Bakteri bermutasi karena membutuhkan kekebalan",
                        "B. Variasi resisten yang sudah ada terseleksi antibiotik",
                        "C. Antibiotik menciptakan gen resisten",
                        "D. Semua bakteri berubah bersamaan"],
            "key": "B",
            "rationale": "Menargetkan M03: variasi dulu, seleksi kemudian.",
        },
    },
    {
        "id": "M04", "topic": "evolution",
        "label": "Sifat yang diperoleh selama hidup diwariskan (Lamarckian)",
        "patterns": [["diwariskan ke anak", "latihan"], ["leher", "memanjang", "diwariskan"],
                     ["otot", "diwariskan"], ["sifat yang diperoleh", "diwariskan"]],
        "correct": "Perubahan somatik selama hidup tidak mengubah DNA sel "
                   "gamet, jadi tidak diwariskan; yang diwariskan adalah variasi genetik.",
        "socratic": [
            "Kalau otot hasil latihan diwariskan, anak binaragawan lahir "
            "berotot besar — kenyataannya bagaimana?",
            "Sel mana yang DNA-nya diteruskan ke anak: sel otot atau sel gamet?",
        ],
        "remedial": {
            "stem": "Jerapah berleher panjang hasil seleksi, bukan karena "
                    "induknya meregangkan leher, sebab…",
            "options": ["A. Leher tidak bisa memanjang",
                        "B. Perubahan somatik tidak mengubah DNA gamet",
                        "C. Anak jerapah tidak mewarisi sifat induk",
                        "D. Seleksi alam tidak bekerja pada mamalia"],
            "key": "B",
            "rationale": "Menargetkan M04: somatik vs gamet.",
        },
    },
    {
        "id": "M05", "topic": "evolution",
        "label": "Individu berevolusi selama hidupnya / yang terkuat yang selamat",
        "patterns": [["individu berevolusi"], ["yang paling kuat yang selamat"],
                     ["terkuat yang bertahan"]],
        "correct": "Yang berevolusi adalah populasi (frekuensi alel berubah "
                   "antar-generasi); 'fit' berarti keberhasilan reproduksi, "
                   "bukan kekuatan fisik.",
        "socratic": [
            "Satu ekor ngengat bisa berubah warna gen-nya selama hidup? "
            "Lalu apa yang sebenarnya berubah dari generasi ke generasi?",
            "Apakah 'paling kuat' selalu 'paling banyak keturunannya'?",
        ],
        "remedial": {
            "stem": "Pernyataan yang tepat tentang evolusi adalah…",
            "options": ["A. Individu berevolusi selama hidupnya",
                        "B. Frekuensi alel populasi berubah antar-generasi",
                        "C. Yang terkuat selalu yang selamat",
                        "D. Evolusi berhenti pada manusia"],
            "key": "B",
            "rationale": "Menargetkan M05: populasi, bukan individu.",
        },
    },
    {
        "id": "M06", "topic": "heredity",
        "label": "Mutasi selalu merugikan",
        "patterns": [["mutasi selalu merugikan"], ["mutasi selalu berbahaya"],
                     ["mutasi pasti buruk"]],
        "correct": "Mutasi bisa merugikan, netral, atau menguntungkan "
                   "tergantung konteks lingkungan (mis. toleransi laktosa).",
        "socratic": [
            "Toleransi laktosa pada orang dewasa berasal dari mutasi — "
            "merugikan atau menguntungkan bagi peternak susu?",
            "Kalau semua mutasi buruk, dari mana variasi baru berasal?",
        ],
        "remedial": {
            "stem": "Contoh mutasi yang menguntungkan dalam konteks tertentu "
                    "adalah…",
            "options": ["A. Toleransi laktosa pada populasi peternak",
                        "B. Semua mutasi pada DNA",
                        "C. Mutasi yang menyebabkan penyakit",
                        "D. Tidak ada, mutasi selalu merugikan"],
            "key": "A",
            "rationale": "Menargetkan M06: efek mutasi bergantung konteks.",
        },
    },
]

BY_ID = {m["id"]: m for m in MISCONCEPTIONS}

# Synthetic quiz answers (invented). S-07 is the demo hero from PLAN.md.
STUDENT_ANSWERS = [
    {"student": "S-01", "question": "Apa arti alel dominan?",
     "answer": "Alel dominan adalah alel yang lebih umum di populasi."},
    {"student": "S-02", "question": "Hasil persilangan Aa x Aa?",
     "answer": "Aa x Aa hasilnya semua dominan karena kedua induk membawa A."},
    {"student": "S-03", "question": "Kenapa bakteri jadi resisten?",
     "answer": "Bakteri bermutasi supaya kebal terhadap antibiotik."},
    {"student": "S-04", "question": "Kenapa leher jerapah panjang?",
     "answer": "Induk jerapah meregangkan lehernya, leher yang memanjang "
               "itu diwariskan ke anaknya."},
    {"student": "S-05", "question": "Siapa yang berevolusi?",
     "answer": "Individu berevolusi selama hidupnya menyesuaikan lingkungan."},
    {"student": "S-06", "question": "Apakah mutasi berbahaya?",
     "answer": "Mutasi selalu merugikan bagi organisme."},
    {"student": "S-07", "question": "Apa arti alel dominan? Hasil Aa x Aa?",
     "answer": "Alel dominan itu yang paling banyak ditemukan, jadi pada "
               "Aa x Aa semua dominan karena A adalah yang lebih umum."},
    {"student": "S-08", "question": "Apa arti alel dominan?",
     "answer": "Dominan artinya fenotipenya muncul pada heterozigot, "
               "frekuensinya di populasi bisa kecil."},
    {"student": "S-09", "question": "Kenapa ngengat gelap meningkat?",
     "answer": "Yang paling kuat yang selamat, ngengat gelap lebih kuat."},
    {"student": "S-10", "question": "Hasil persilangan Aa x Aa?",
     "answer": "Rasio fenotipe 3 dominan banding 1 resesif."},
    {"student": "S-11", "question": "Apakah sifat latihan diwariskan?",
     "answer": "Otot besar hasil latihan akan diwariskan ke anaknya."},
    {"student": "S-12", "question": "Kenapa bakteri jadi resisten?",
     "answer": "Mutasi muncul karena dibutuhkan saat ada antibiotik."},
]

# Self-written mini knowledge base (also saved under ../knowledge/*.md).
KNOWLEDGE_DOCS = [
    {"title": "Pewarisan sifat: dominansi dan persilangan monohibrid",
     "text": "Alel dominan mengekspresikan fenotipenya pada heterozigot; "
             "dominansi tidak sama dengan frekuensi alel di populasi. "
             "Persilangan Aa x Aa menghasilkan genotipe 1 AA : 2 Aa : 1 aa "
             "dan fenotipe 3 dominan : 1 resesif. Golongan darah O bersifat "
             "resesif tetapi paling umum di banyak populasi."},
    {"title": "Evolusi: variasi, mutasi, dan seleksi alam",
     "text": "Mutasi bersifat acak terhadap kebutuhan dan dapat merugikan, "
             "netral, atau menguntungkan tergantung konteks. Seleksi alam "
             "menyaring variasi yang sudah ada dalam populasi; frekuensi "
             "alel berubah antar-generasi. Perubahan somatik selama hidup "
             "tidak mengubah DNA sel gamet sehingga tidak diwariskan."},
]
