#!/usr/bin/env python3
"""Сторож: не даёт запустить помощника общего типа, пока не выбрана модель. Python 3.9, в сеть не ходит.
  storozh.py status   — какой режим стоит
  storozh.py vsegda   — работать всегда: одна запись в settings.json (копия файла рядом)
  storozh.py vyzov    — только по вызову: убрать запись
  storozh.py hook     — сам сторож (PreToolUse, инструмент Agent)
  storozh.py samotest
Вызов с моделью, именованного агента и fork пропускает. Сломался сам — тоже пропускает."""
import datetime, json, os, re, shutil, subprocess, sys, tempfile, time

TUT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OBSHCHIE = ("", "general-purpose", "explore", "claude", "plan")

def nastrojki():
    return os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "settings.json")

def tablica():
    """Строки таблицы из SKILL.md — другого места у правил нет."""
    with open(os.path.join(TUT, "SKILL.md"), encoding="utf-8") as f:
        return re.findall(r"^\| (.+?) \| `(\w+)` \| `(\w+)` \| `([\w-]+)` \|$", f.read(), re.M)

def ustarelo():
    with open(os.path.join(TUT, "modeli.json"), encoding="utf-8") as f:
        return datetime.date.today().isoformat() > json.load(f)["goden_do"]

def reshenie(vhod):
    """Причина отказа или None."""
    t = vhod.get("tool_input") or {}
    if vhod.get("tool_name") != "Agent" or t.get("model") or (t.get("subagent_type") or "").lower() not in OBSHCHIE:
        return None
    s = ["[выбор модели] Помощник без model возьмёт дорогую модель этой сессии. Повтори тот же вызов, добавив model и effort по виду работы:"]
    s += [f"- {v} → {m}, {e}, {a}" for v, m, e, a in tablica()]
    s.append("Сомневаешься между двумя строками — бери сильнее. Слово пользователя о модели сильнее таблицы. "
             "Скажи ему одной строкой, кому что отдал. Подробно — скилл vybor-modeli.")
    if ustarelo():
        s.append(f"Цены в скилле просрочены: после задачи запусти python3 \"{TUT}/scripts/obnovlenie.py\" sverka.")
    return "\n".join(s)

def hook():
    try:
        p = reshenie(json.load(sys.stdin))
    except Exception:
        return
    if p:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": p}}, ensure_ascii=False))

def nash(h):
    return h.get("command", "").endswith('scripts/storozh.py" hook')   # папку скилла могли назвать иначе

def pravka(dobavit):
    put = nastrojki(); d = {}
    if os.path.exists(put):
        with open(put, encoding="utf-8") as f:
            d = json.load(f)          # битый файл — падаем, а не затираем
    hooks = d.setdefault("hooks", {}); gr = hooks.get("PreToolUse", [])
    est = any(nash(h) for g in gr for h in g.get("hooks", []))
    if est == dobavit:
        return print("Уже так, ничего не менял.")
    for g in gr:
        g["hooks"] = [h for h in g.get("hooks", []) if not nash(h)]
    gr = [g for g in gr if g["hooks"]]
    if dobavit:
        py = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else sys.executable
        gr.append({"matcher": "Agent", "hooks": [{"type": "command", "command": f'{py} "{os.path.abspath(__file__)}" hook', "timeout": 10}]})
    if gr: hooks["PreToolUse"] = gr
    else: hooks.pop("PreToolUse", None)
    if not hooks: d.pop("hooks")
    os.makedirs(os.path.dirname(put), exist_ok=True)
    if os.path.exists(put):
        shutil.copy2(put, put + time.strftime(".bak-%Y-%m-%d-%H%M%S-vybor-modeli"))
    with open(put + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2); f.write("\n")
    os.replace(put + ".tmp", put)
    print("Готово: " + ("сторож подключён, действует с новой сессии." if dobavit else "сторож убран, скилл работает по вызову."))

def status():
    try:
        with open(nastrojki(), encoding="utf-8") as f:
            est = any(nash(h) for g in json.load(f).get("hooks", {}).get("PreToolUse", []) for h in g.get("hooks", []))
    except (OSError, ValueError):
        est = False
    print("Режим: " + ("всегда (сторож подключён)" if est else "по вызову (сторожа нет)"))

def samotest():
    r = lambda **t: reshenie({"tool_name": "Agent", "tool_input": t})
    assert len(tablica()) >= 8, "таблица в SKILL.md не читается"
    assert r(prompt="x") and r(subagent_type="Explore") and r(subagent_type="general-purpose", effort="low")
    assert not r(model="opus") and not r(subagent_type="moj-agent") and not r(subagent_type="fork")
    assert not reshenie({"tool_name": "Bash", "tool_input": {}})
    ya = [sys.executable, os.path.abspath(__file__)]
    with tempfile.TemporaryDirectory() as t:
        env = dict(os.environ, CLAUDE_CONFIG_DIR=t); p = os.path.join(t, "settings.json")
        chuzhoe = {"model": "opus", "hooks": {"PreToolUse": [{"matcher": "Agent", "hooks": [{"type": "command", "command": "chuzhoj.py"}]}]}}
        json.dump(chuzhoe, open(p, "w"))
        z = lambda *a, **k: subprocess.run(ya + list(a), env=env, capture_output=True, text=True, **k)
        z("vsegda"); z("vsegda"); d = json.load(open(p))["hooks"]["PreToolUse"]
        assert len(d) == 2 and "storozh.py" in d[1]["hooks"][0]["command"], d
        assert "всегда" in z("status").stdout
        o = z("hook", input='{"tool_name":"Agent","tool_input":{"prompt":"x"}}').stdout
        assert json.loads(o)["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert z("hook", input="мусор").stdout == "" and z("hook", input="мусор").returncode == 0
        z("vyzov"); assert json.load(open(p)) == chuzhoe
        open(p, "w").write("{битый"); assert z("vsegda").returncode and open(p).read() == "{битый"
    print("самотест пройден")

if __name__ == "__main__":
    k = sys.argv[1] if len(sys.argv) > 1 else ""
    {"hook": hook, "status": status, "samotest": samotest, "vsegda": lambda: pravka(True), "vyzov": lambda: pravka(False)}.get(k, lambda: print(__doc__))()
