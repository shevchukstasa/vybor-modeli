#!/usr/bin/env python3
"""Расход помощников по журналам Claude Code. Только читает.
  rashod.py proverit            — не устарели ли цены и имена моделей
  rashod.py sessiya [id|файл]   — помощники одной сессии (без id — последняя по времени)
  rashod.py dni [N]             — все сессии за N суток (по умолчанию 1)
  rashod.py samotest
Сравнение «на модели сессии» — оценка: те же токены по цене другой модели. Сколько токенов
потратила бы другая модель на самом деле, видно только из парного прогона."""
import collections, datetime, glob, json, os, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

TUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CENY = json.load(open(os.path.join(TUT, "modeli.json"), encoding="utf-8"))
M = CENY["modeli"]
KOREN = os.path.expanduser("~/.claude/projects")

def semya(imya):
    return next((k for k in M if k in (imya or "")), None)

def cena(k, u):
    """u = (вход, чтение кэша, запись 5м, запись 1ч, выход) одного запроса."""
    p = M[k]
    c = (u[0]*p["vhod"] + u[1]*p["chtenie_kesha"] + u[2]*p["zapis_5m"] + u[3]*p["zapis_1h"] + u[4]*p["vyhod"]) / 1e6
    if p.get("dlinnyj_ot") and sum(u[:4]) > p["dlinnyj_ot"]:
        c *= p["dlinnyj_mnozhitel"]
    return c

def zhurnal(put, s_vremeni=""):
    """Один ответ модели пишется несколькими строками — берём последнюю по id.
    s_vremeni (ISO, UTC) отсекает запросы старше: длинная сессия живёт дольше окна."""
    otv = {}
    with open(put, "rb") as f:
        for l in f:
            if b'"usage"' not in l:
                continue
            try:
                o = json.loads(l); m = o.get("message") or {}
            except ValueError:
                continue
            if s_vremeni and (o.get("timestamp") or "") < s_vremeni:
                continue
            k, u = semya(m.get("model")), m.get("usage")
            if k and u:
                cc = u.get("cache_creation") or {}
                w5, w1 = cc.get("ephemeral_5m_input_tokens", 0), cc.get("ephemeral_1h_input_tokens", 0)
                if not cc:
                    w5 = u.get("cache_creation_input_tokens", 0)
                otv[m.get("id")] = (k, (u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0), w5, w1, u.get("output_tokens", 0)))
    return list(otv.values())

def meta(put):
    try:
        return json.load(open(put[:-6] + ".meta.json", encoding="utf-8"))
    except (OSError, ValueError):
        return {}

def svodka(puti, model_sessii=None):
    s = collections.OrderedDict()
    for k, us in puti:
        a = s.setdefault(k, {"zaprosov": 0, "tokenov": 0, "vyhod": 0, "cena": 0.0, "na_sessii": 0.0})
        for u in us:
            a["zaprosov"] += 1; a["tokenov"] += sum(u); a["vyhod"] += u[4]; a["cena"] += cena(k, u)
            if model_sessii:
                a["na_sessii"] += cena(model_sessii, u)
    return s

def najti(chto):
    if chto and os.path.exists(chto):
        return chto
    f = glob.glob(os.path.join(KOREN, "*", (chto or "*") + ".jsonl"))
    return max(f, key=os.path.getmtime) if f else None

def sessiya(chto):
    p = najti(chto)
    if not p:
        return print("Журнал сессии не найден")
    glav = zhurnal(p)
    ms = glav[-1][0] if glav else "opus"
    print(f"Сессия {os.path.basename(p)[:8]}, модель сессии: {ms}, её расход ${sum(cena(k, u) for k, u in glav):.2f}")
    it = nas = 0
    for f in sorted(glob.glob(os.path.join(p[:-6], "subagents", "**", "*.jsonl"), recursive=True), key=os.path.getmtime):
        z = zhurnal(f)
        if not z:
            continue
        d = meta(f); c = sum(cena(k, u) for k, u in z); n = sum(cena(ms, u) for _, u in z)
        it += c; nas += n
        print(f"  {(d.get('description') or d.get('agentType') or '?')[:44]:44} {z[-1][0]:6} {sum(sum(u) for _, u in z)/1e3:8.0f} тыс. ${c:.3f} (на {ms}: ${n:.3f})")
    if nas:
        print(f"Помощники: ${it:.2f}; те же токены на {ms}: ${nas:.2f}; разница {100*(it-nas)/nas:+.0f}%")

def dni(n):
    t = time.time() - n*86400
    f = [x for x in glob.glob(os.path.join(KOREN, "**", "*.jsonl"), recursive=True) if os.path.getmtime(x) > t]
    s = datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    with ThreadPoolExecutor(4) as ex:
        r = list(ex.map(lambda x: ("subagents" in x, zhurnal(x, s)), f))
    vsego = sum(cena(k, u) for _, z in r for k, u in z) or 1
    for pod, imya in ((False, "Сами сессии"), (True, "Помощники")):
        g = collections.defaultdict(list)
        for s, z in r:
            if s == pod:
                for k, u in z: g[k].append(u)
        print(imya)
        for k, a in sorted(svodka(g.items()).items(), key=lambda x: -x[1]["cena"]):
            print(f"  {k:6} запросов {a['zaprosov']:6}  токенов {a['tokenov']/1e6:8.1f} млн  ${a['cena']:8.2f}  {100*a['cena']/vsego:3.0f}%")

def proverit(segodnya=None):
    d = segodnya or datetime.date.today().isoformat()
    ok = d <= CENY["goden_do"]
    print(("Цены и имена в силе" if ok else "УСТАРЕЛО: открой источники и обнови modeli.json") + f" (сверено {CENY['svereno']}, годно до {CENY['goden_do']})")
    if not ok:
        for v in CENY["istochniki"].values(): print("  " + v)
    return ok

def samotest():
    assert semya("claude-opus-5-6") == "opus" and semya("gemini") is None
    assert abs(cena("opus", (0, 0, 1000000, 0, 0)) - 5) < 1e-9
    assert abs(cena("haiku", (50000, 0, 0, 0, 0)) - 0.005) < 1e-9
    assert abs(cena("haiku", (200000, 0, 0, 0, 0)) - 0.1) < 1e-9
    assert proverit(CENY["svereno"]) and not proverit("2099-01-01")
    with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as f:
        for o in (1, 7):
            f.write(json.dumps({"timestamp": "2026-12-29T10:00:00Z", "message": {"id": "a", "model": "claude-sonnet-5-6", "usage": {"input_tokens": 3, "output_tokens": o}}}) + "\n")
        f.write('битая строка "usage"\n')
    try:
        assert zhurnal(f.name) == [("sonnet", (3, 0, 0, 0, 7))] == zhurnal(f.name, "2026-12-29T09:00:00")
        assert zhurnal(f.name, "2026-12-29T11:00:00") == []
    finally:
        os.unlink(f.name)
    print("самотест пройден")

if __name__ == "__main__":
    a = sys.argv[1:] or ["sessiya"]
    if a[0] == "proverit": sys.exit(0 if proverit() else 1)
    elif a[0] == "sessiya": sessiya(a[1] if len(a) > 1 else None)
    elif a[0] == "dni": dni(float(a[1]) if len(a) > 1 else 1)
    elif a[0] == "samotest": samotest()
    else: print(__doc__)
