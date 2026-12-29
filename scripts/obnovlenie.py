#!/usr/bin/env python3
"""Самообновление скилла. Моделей не зовёт, токенов не тратит. Python 3.9.
  obnovlenie.py sverka [файл.md]     — сверить цены и версии со страницей Anthropic, обновить modeli.json,
                                       назвать строки таблицы, которые пора перемерить
  obnovlenie.py primenit zamer.json  — изменить строку таблицы, только если замер это доказал
  obnovlenie.py snyat "начало строки" — строка проверена и осталась прежней: убрать из ПЕРЕМЕРИТЬ
  obnovlenie.py vylozhit "что нового" — отправить свою копию на GitHub (только хозяину репозитория)
  obnovlenie.py samotest
zamer.json: {"stroka": "начало строки таблицы", "model": "sonnet", "effort": "low", "zadacha": "что мерили",
             "bylo": {"verno": [100, 100, 100], "cena": [0.5, 0.6, 0.5]}, "stalo": {"verno": [...], "cena": [...]}}"""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, time, urllib.request

TUT = os.environ.get("VYBOR_MODELI") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
F = lambda x: os.path.join(TUT, x)
POLYA = ("vhod", "zapis_5m", "zapis_1h", "chtenie_kesha", "vyhod")
LESTNICA = ("haiku", "sonnet", "opus", "fable")
SROK = 31          # дней до следующей сверки
MIN_PROGONOV = 3   # Haiku ошибался в одном прогоне из трёх-четырёх: два чистых прогона ничего не доказывают
VYGODA = 0.9       # новая цена не выше 90% прежней, иначе это шум
NE_SAM = "Деньги, право"   # эту строку программа не меняет никогда

def chitat(p):
    with open(p, encoding="utf-8") as f: return f.read()

def pisat(p, s):
    papka = F("kopii"); os.makedirs(papka, exist_ok=True)
    if os.path.exists(p):
        shutil.copy2(p, os.path.join(papka, time.strftime("%Y-%m-%d-%H%M%S-") + os.path.basename(p)))
    with open(p + ".tmp", "w", encoding="utf-8") as f: f.write(s)
    os.replace(p + ".tmp", p)

def zapis(s):
    p = F("izmeneniya.md"); t = chitat(p) if os.path.exists(p) else "# Что менялось\n"
    with open(p, "w", encoding="utf-8") as f: f.write(t.rstrip("\n") + f"\n- {datetime.date.today():%d.%m.%Y} — {s}\n")

def razbor(md):
    """Таблица цен → {семья: (версия, цены, [порог, множитель])}; берём самую новую версию семьи."""
    r = {}
    for l in md.split("\n"):
        m = re.match(r"\| Claude (Haiku|Sonnet|Opus|Fable) ([\d.]+)([^|]*)\|(.+)\|\s*$", l)
        c = [float(x) for x in re.findall(r"\$([\d.]+) / MTok", m.group(4))] if m else []
        if len(c) != 5 or "retired" in m.group(3): continue
        k, v = m.group(1).lower(), tuple(map(int, m.group(2).split(".")))
        e = r.setdefault(k, {}).setdefault(v, {"versiya": f"{m.group(1)} {m.group(2)}"})
        dl = re.search(r"over ([\d,]+) tokens", m.group(3))
        if dl: e["dlinnyj"] = (int(dl.group(1).replace(",", "")), c[0])
        else: e.update(zip(POLYA, c))
    itog = {}
    for k, v in r.items():
        e = v[max(v)]
        if "dlinnyj" in e:
            ot, vh = e.pop("dlinnyj"); e["dlinnyj_ot"], e["dlinnyj_mnozhitel"] = ot, round(vh / e["vhod"], 2)
        itog[k] = e
    return itog

def tablica():
    return re.findall(r"^\| (.+?) \| `(\w+)` \| `(\w+)` \| `([\w-]+)` \|$", chitat(F("SKILL.md")), re.M)

def sverka(put=None):
    d = json.loads(chitat(F("modeli.json")))
    if put: md = chitat(put)
    else:
        z = urllib.request.Request(d["istochniki"]["ceny"] + ".md", headers={"User-Agent": "Mozilla/5.0"})
        try: md = urllib.request.urlopen(z, timeout=30).read().decode("utf-8")
        except Exception as e: sys.exit(f"Страница цен не открылась ({e}). Ничего не менял, повтори позже.")
    n = razbor(md)
    if set(n) < set(d["modeli"]) or any(not all(p in e and 0 < e[p] < 1000 for p in POLYA) for e in n.values()):
        sys.exit("Страница цен изменила вид: программа её не поняла. Ничего не менял, сверь цены вручную.")
    novye, ceny = [], []
    for k in d["modeli"]:
        s, e = d["modeli"][k], n[k]
        if s["versiya"] != e["versiya"]: novye.append((k, s["versiya"], e["versiya"]))
        if {x: v for x, v in s.items() if x != "versiya"} != {x: v for x, v in e.items() if x != "versiya"}: ceny.append(k)
        d["modeli"][k] = e
    zhdut = d.setdefault("peremerit", [])
    for k, a, b in novye:
        vyshe = LESTNICA[LESTNICA.index(k) + 1] if k != LESTNICA[-1] else None
        for v, m, e, _ in tablica():
            if m == k: x = f"{v} — новая {b}: качество не упало?"
            elif m == vyshe and not v.startswith(NE_SAM): x = f"{v} — сейчас {m}: справится ли теперь {b}?"
            else: continue
            if x not in zhdut: zhdut.append(x)
    seg = datetime.date.today(); d["svereno"], d["goden_do"] = seg.isoformat(), (seg + datetime.timedelta(SROK)).isoformat()
    pisat(F("modeli.json"), json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    chto = [f"{a} → {b}" for _, a, b in novye] + ([f"новые цены: {', '.join(ceny)}"] if ceny else [])
    if chto: zapis("; ".join(chto) + ". Источник: " + d["istochniki"]["ceny"])
    print("ИЗМЕНИЛОСЬ: " + "; ".join(chto) if chto else f"Без изменений, годно до {d['goden_do']}")
    for x in zhdut: print("ПЕРЕМЕРИТЬ: " + x)

def mozhno(z, staraya):
    """Пустая строка — замер доказал; иначе причина отказа."""
    b, s = z["bylo"], z["stalo"]
    if staraya[0].startswith(NE_SAM): return "эту строку меняет только человек"
    if z["model"] not in LESTNICA or z["effort"] not in ("low", "medium", "high"): return "неизвестная модель или усилие"
    if min(map(len, (b["verno"], b["cena"], s["verno"], s["cena"]))) < MIN_PROGONOV: return f"нужно не меньше {MIN_PROGONOV} прогонов на вариант"
    sr = lambda x: sum(x) / len(x)
    if min(s["verno"]) < min(b["verno"]) or sr(s["verno"]) < sr(b["verno"]): return "качество хуже прежнего"
    if sr(s["cena"]) > VYGODA * sr(b["cena"]): return "дешевле не стало"
    return ""

def primenit(put):
    z = json.loads(chitat(put)); st = [x for x in tablica() if x[0].startswith(z["stroka"])]
    if len(st) != 1: sys.exit(f"Строк с таким началом: {len(st)}, нужна одна. Ничего не менял.")
    v, m, e, a = st[0]; otkaz = mozhno(z, st[0])
    if otkaz: sys.exit(f"НЕ МЕНЯЮ «{v}»: {otkaz}. Прежнее правило остаётся; если оно само ошибается — покажи пользователю.")
    pisat(F("SKILL.md"), chitat(F("SKILL.md")).replace(f"| {v} | `{m}` | `{e}` | `{a}` |", f"| {v} | `{z['model']}` | `{z['effort']}` | `{z.get('agent', a)}` |"))
    d = json.loads(chitat(F("modeli.json"))); d["peremerit"] = [x for x in d.get("peremerit", []) if not x.startswith(v)]
    pisat(F("modeli.json"), json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    sr = lambda x: sum(x) / len(x); pr = round(100 * (sr(z["stalo"]["cena"]) / sr(z["bylo"]["cena"]) - 1))
    t = f"«{v}»: {m}/{e} → {z['model']}/{z['effort']}, цена {pr}%, верно {sr(z['bylo']['verno']):.0f}% → {sr(z['stalo']['verno']):.0f}%, прогонов {len(z['stalo']['verno'])} ({z['zadacha']})"
    zapis(t); print("ИЗМЕНЕНО: " + t)

def snyat(nachalo):
    d = json.loads(chitat(F("modeli.json"))); o = [x for x in d.get("peremerit", []) if not x.startswith(nachalo)]
    print(f"Снято: {len(d.get('peremerit', [])) - len(o)}, осталось: {len(o)}"); d["peremerit"] = o
    pisat(F("modeli.json"), json.dumps(d, ensure_ascii=False, indent=2) + "\n")

def git(*a):
    return subprocess.run(["git", "-C", TUT] + list(a), capture_output=True, text=True)

def lichnoe():
    """Личное в файлах, которые уйдут наружу: домашняя папка, почта, ключи и слова из mestnoe-slova.txt."""
    sl = [os.path.expanduser("~"), r"[\w.+-]+@[\w-]+\.\w{2,}", r"(sk-|gh[pousr]_|xox)[\w-]{10,}"]
    sl[0] = re.escape(sl[0])
    if os.path.exists(F("mestnoe-slova.txt")): sl += [re.escape(x.strip()) for x in chitat(F("mestnoe-slova.txt")).split("\n") if x.strip()]
    r = []
    for x in git("ls-files", "-co", "--exclude-standard").stdout.split("\n"):
        if x and os.path.isfile(F(x)):
            for i, l in enumerate(chitat(F(x)).split("\n"), 1):
                if any(re.search(s, l, re.I) for s in sl) and "noreply" not in l: r.append(f"{x}:{i}: {l.strip()[:80]}")
    return r

def vylozhit(chto):
    if not os.path.isdir(F(".git")) or git("remote", "get-url", "origin").returncode: sys.exit("Скилл не связан с GitHub: выкладывать некуда.")
    for s in ("rashod.py", "storozh.py", "obnovlenie.py"):
        if subprocess.run([sys.executable, F("scripts/" + s), "samotest"], capture_output=True).returncode: sys.exit(f"Самотест {s} не прошёл. Не выкладываю.")
    l = lichnoe()
    if l: sys.exit("В файлах личное, не выкладываю:\n" + "\n".join(l))
    git("add", "-A")
    if not git("diff", "--cached", "--quiet").returncode: return print("Нового нет, выкладывать нечего.")
    for a in (("commit", "-m", chto), ("push", "origin", "HEAD")):
        r = git(*a)
        if r.returncode: sys.exit(f"git {a[0]} не прошёл: {r.stderr.strip()[:300]}")
    print("Выложено: " + git("remote", "get-url", "origin").stdout.strip())

def samotest():
    global TUT
    st = TUT; T = lambda n, c: f"| Claude {n} | " + " | ".join(f"${x} / MTok" for x in c) + " |"
    md = "\n".join([T("Fable 5.2", (8, 10, 16, .2, 40)), T("Opus 4.8", (5, 6.25, 10, .5, 25)), T("Opus 5.6", (4, 5, 8, .2, 20)), T("Sonnet 5.10", (2, 2.5, 4, .1, 10)),
                    T("Sonnet 5.6", (3, 3, 3, 3, 3)), T("Haiku 5.5 (for prompts up to 100,000 tokens)", (.1, .125, .2, .01, .5)), T("Haiku 5.5 (for prompts over 100,000 tokens)", (.5, .625, 1, .05, 2.5))])
    r = razbor(md)
    assert r["opus"]["versiya"] == "Opus 5.6" and r["sonnet"]["versiya"] == "Sonnet 5.10" and r["sonnet"]["vyhod"] == 10
    assert r["haiku"]["dlinnyj_ot"] == 100000 and r["haiku"]["dlinnyj_mnozhitel"] == 5
    with tempfile.TemporaryDirectory() as t:
        for x in ("SKILL.md", "modeli.json"): shutil.copy(F(x), t)
        TUT = t
        try:
            d = json.loads(chitat(F("modeli.json"))); d["modeli"]["sonnet"]["versiya"] = "Sonnet 5.6"; d["peremerit"] = []; open(F("modeli.json"), "w").write(json.dumps(d))
            open(F("p.md"), "w").write(md); sverka(F("p.md")); d = json.loads(chitat(F("modeli.json")))
            assert d["modeli"]["sonnet"]["versiya"] == "Sonnet 5.10" and d["peremerit"] and not any(x.startswith(NE_SAM) for x in d["peremerit"])
            bylo = chitat(F("modeli.json")); open(F("p.md"), "w").write("другая страница")
            try: sverka(F("p.md")); assert 0
            except SystemExit: assert chitat(F("modeli.json")) == bylo
            v = next(x for x in tablica() if x[1] == "opus" and not x[0].startswith(NE_SAM)); do = chitat(F("SKILL.md"))
            z = {"stroka": v[0], "model": "sonnet", "effort": "high", "zadacha": "проба", "bylo": {"verno": [100] * 3, "cena": [1] * 3}, "stalo": {"verno": [100] * 3, "cena": [.5] * 3}}
            def pr(**k):
                open(F("z.json"), "w").write(json.dumps(dict(z, **k)))
                try: primenit(F("z.json")); return True
                except SystemExit: assert chitat(F("SKILL.md")) == do; return False
            assert not pr(stalo={"verno": [100, 100, 90], "cena": [.1] * 3}) and not pr(stalo={"verno": [100] * 2, "cena": [.1] * 2})
            assert not pr(stalo={"verno": [100] * 3, "cena": [.95] * 3}) and not pr(stroka=NE_SAM) and not pr(stroka="нет такой")
            assert pr() and any(x[0] == v[0] and x[1:3] == ("sonnet", "high") for x in tablica()) and "проба" in chitat(F("izmeneniya.md")) and os.listdir(F("kopii"))
        finally: TUT = st
    print("самотест пройден")

if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["sverka"]: sverka(*a[1:2])
    elif a[:1] == ["primenit"] and len(a) == 2: primenit(a[1])
    elif a[:1] == ["snyat"] and len(a) == 2 and a[1].strip(): snyat(a[1])
    elif a[:1] == ["vylozhit"] and len(a) == 2: vylozhit(a[1])
    elif a == ["samotest"]: samotest()
    else: print(__doc__)
