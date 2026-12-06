#!/usr/bin/env python3
"""
Claude Code Wrapped: turn your local Claude Code history into a
Spotify-Wrapped-style carousel (1080x1350 PNGs + a PDF).

Everything runs locally. Nothing is uploaded anywhere.

    python3 wrapped.py                      # this year, your data
    python3 wrapped.py --year 2026 --handle @you
    python3 wrapped.py --sample             # demo data, no history needed

Python 3.8+ standard library only. Needs Chrome or Chromium to render.
"""
import argparse, collections as C, glob, json, os, re, shutil, subprocess, sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = os.path.dirname(os.path.abspath(__file__))
CLAUDE = os.path.expanduser(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude"))
W, H = 1080, 1350

BUILTIN_LABELS = {
    "Bash": "the terminal", "Read": "opening files", "Edit": "changing code", "MultiEdit": "changing code",
    "Write": "new files", "Grep": "searching code", "Glob": "finding files", "WebFetch": "reading the web",
    "WebSearch": "searching the web", "Agent": "hiring subagents", "Task": "hiring subagents",
    "TodoWrite": "to-do lists", "Skill": "running skills", "ToolSearch": "finding tools",
    "AskUserQuestion": "asking you things", "NotebookEdit": "notebooks",
}


# ---------------------------------------------------------------- helpers
def pretty_server(name):
    """mcp__claude_ai_Google_Drive__x -> Google Drive"""
    n = re.sub(r"^(claude_ai_|plugin_[^_]+_)", "", name)
    n = n.replace("_", " ").replace("-", " ").strip()
    return " ".join(w if w.isupper() else w[:1].upper() + w[1:] for w in n.split()) or name


def parse_ts(ts):
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone()  # local time
    except Exception:
        return None


def prompt_text(e):
    """Return the human-typed text of a user record, or '' if it's a tool result / meta."""
    if e.get("isMeta") or e.get("isSidechain"):
        return ""
    c = (e.get("message") or {}).get("content")
    if isinstance(c, str):
        t = c
    elif isinstance(c, list):
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
            return ""
        t = " ".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    else:
        return ""
    t = t.strip()
    if not t or t.startswith("<") or t.startswith("Caveat:") or t.startswith("[Request interrupted"):
        return ""
    return t


# ---------------------------------------------------------------- analysis
def analyze(year, cfg):
    rename = cfg.get("rename", {})
    hidden = set(cfg.get("hide_projects", []))

    # --- transcripts
    files = glob.glob(os.path.join(CLAUDE, "projects", "**", "*.jsonl"), recursive=True)
    if not files:
        sys.exit(f"No Claude Code transcripts found under {CLAUDE}/projects. Try --sample.")

    daily = C.defaultdict(lambda: C.Counter())       # day -> msgs/tools/sessions (transcripts)
    sess_first = {}
    tools, servers, skills, models, proj_tools = C.Counter(), C.Counter(), C.Counter(), C.Counter(), C.Counter()
    hours, dows = C.Counter(), C.Counter()
    sess_prompts = C.Counter()
    firsts = {}
    written, lines, edits, prompt_words = set(), 0, 0, []
    out_tok = all_tok = 0
    late = 0

    def first(key, t, label):
        if key not in firsts or t < firsts[key][0]:
            firsts[key] = (t, label)

    for f in files:
        try:
            fh = open(f, errors="ignore")
        except OSError:
            continue
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            typ = e.get("type")
            if typ not in ("user", "assistant"):
                continue
            t = parse_ts(e.get("timestamp", ""))
            sid = e.get("sessionId")
            if not t or not sid or t.year != year:
                continue
            day = t.date().isoformat()
            if sid not in sess_first or t < sess_first[sid]:
                sess_first[sid] = t
            daily[day]["msgs"] += 1
            cwd = (e.get("cwd") or "").rstrip("/")
            temp = bool(re.search(r"^(/private)?/tmp/|^/var/folders/|[\\/]Temp[\\/]|scratchpad", cwd))
            proj = "" if temp else (os.path.basename(cwd) or "~")
            if os.path.expanduser("~").rstrip("/").endswith("/" + proj):
                proj = "~ (home)"

            if typ == "user":
                txt = prompt_text(e)
                if txt:
                    hours[t.hour] += 1
                    dows[t.strftime("%A")] += 1
                    sess_prompts[sid] += 1
                    prompt_words.append(len(txt.split()))
                    if t.hour >= 22 or t.hour < 4:
                        late += 1
                continue

            m = e.get("message") or {}
            mod = m.get("model") or ""
            if mod.startswith("claude"):
                models[mod] += 1
            u = m.get("usage") or {}
            out_tok += u.get("output_tokens", 0) or 0
            all_tok += sum((u.get(k, 0) or 0) for k in
                           ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            for b in m.get("content") or []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                n, i = b.get("name", ""), b.get("input") or {}
                daily[day]["tools"] += 1
                if proj:
                    proj_tools[proj] += 1
                if n.startswith("mcp__"):
                    srv = pretty_server(n.split("__")[1])
                    servers[srv] += 1
                    tools["mcp:" + srv] += 1
                    first("mcp", t, f"First connector: {srv}")
                else:
                    tools[n] += 1
                if n == "Skill":
                    skills[str(i.get("skill", "?"))] += 1
                    first("skill", t, f"First skill: /{i.get('skill', '?')}")
                if n in ("Agent", "Task"):
                    first("agent", t, "First subagent hired")
                if n == "Write":
                    written.add(i.get("file_path", ""))
                    lines += str(i.get("content", "")).count("\n") + 1
                    first("write", t, "Claude writes its first file")
                if n in ("Edit", "MultiEdit"):
                    edits += 1
                if n == "WebSearch":
                    first("web", t, "First web search")
        fh.close()

    for sid, t in sess_first.items():
        daily[t.date().isoformat()]["sessions"] += 1

    # --- stats-cache.json fills in days whose transcripts were cleaned up
    cache_cut, cache_models = None, {}
    try:
        sc = json.load(open(os.path.join(CLAUDE, "stats-cache.json")))
        cache_cut = sc.get("lastComputedDate")
        for d in sc.get("dailyActivity", []):
            if d["date"].startswith(str(year)) and cache_cut and d["date"] <= cache_cut:
                daily[d["date"]] = C.Counter(msgs=d.get("messageCount", 0), tools=d.get("toolCallCount", 0),
                                             sessions=d.get("sessionCount", 0), cached=1)
        for d in sc.get("dailyModelTokens", []):
            if d["date"].startswith(str(year)) and cache_cut and d["date"] <= cache_cut:
                for mod, n in d.get("tokensByModel", {}).items():
                    cache_models[mod] = cache_models.get(mod, 0) + n
    except (OSError, ValueError, KeyError):
        pass
    # the cache only keeps a per-day token count; add it to the processed total
    all_tok += sum(cache_models.values())

    days = {d: c for d, c in daily.items() if c["msgs"] or c["sessions"]}
    if not days:
        sys.exit(f"No Claude Code activity found for {year}.")

    # --- first command of the year (history.jsonl)
    first_cmd, first_day = None, min(days)
    try:
        for l in open(os.path.join(CLAUDE, "history.jsonl"), errors="ignore"):
            h = json.loads(l)
            t = datetime.fromtimestamp(h.get("timestamp", 0) / 1000)
            if t.year == year and h.get("display", "").strip():
                first_cmd = h["display"].strip().splitlines()[0][:40]
                first_day = min(first_day, t.date().isoformat())
                break
    except (OSError, ValueError):
        pass

    # --- rollups
    months = C.Counter()
    for d, c in days.items():
        months[d[:7]] += c["msgs"]
    weeks = C.Counter()
    for d, c in days.items():
        dd = date.fromisoformat(d)
        weeks[(dd - timedelta(days=dd.weekday())).isoformat()] += c["sessions"]
    big_week, big_week_sessions = weeks.most_common(1)[0] if weeks else (first_day, 0)
    big_week_msgs = sum(days.get((date.fromisoformat(big_week) + timedelta(days=k)).isoformat(), {}).get("msgs", 0)
                        for k in range(7))
    busiest_day = max(days, key=lambda d: days[d]["msgs"])

    ds = sorted(date.fromisoformat(d) for d in days)
    best, cur, best_end = 1, 1, ds[0]
    for a, b in zip(ds, ds[1:]):
        cur = cur + 1 if (b - a).days == 1 else 1
        if cur > best:
            best, best_end = cur, b

    totals = dict(sessions=sum(c["sessions"] for c in days.values()),
                  messages=sum(c["msgs"] for c in days.values()),
                  tools=sum(c["tools"] for c in days.values()))

    def label(p):
        return rename.get(p, p)
    projects = [(label(p), n) for p, n in proj_tools.most_common() if p and p not in hidden and n >= 20]

    top_tools = []
    for n, v in tools.most_common(12):
        if n.startswith("mcp:"):
            top_tools.append((n[4:], "connector", v))
        else:
            top_tools.append((n, BUILTIN_LABELS.get(n, "tool"), v))
    # merge Edit/MultiEdit duplicates in label space
    top_tools = top_tools[:5]

    model_total = sum(models.values())
    top_model = models.most_common(1)[0][0] if models else None
    all_model_ids = set(models) | set(cache_models)

    milestones = [(first_day, "First session of the year")]
    for k in ("agent", "mcp", "skill", "write", "web"):
        if k in firsts:
            milestones.append((firsts[k][0].date().isoformat(), firsts[k][1]))
    milestones.append((busiest_day, f"Busiest day: {days[busiest_day]['msgs']:,} messages"))
    milestones.append((best_end.isoformat(), f"{best}-day streak complete"))
    seen, auto = set(), []
    for d, l in sorted(milestones):
        if d not in seen:
            seen.add(d); auto.append((d, l))
    custom = [(m["date"], m["label"]) for m in cfg.get("milestones", [])]
    milestones = sorted(custom + auto[:max(0, 8 - len(custom))])[:9]

    tool_total = max(1, sum(tools.values()))
    share = lambda *ns: sum(tools.get(n, 0) for n in ns) / tool_total
    agent_calls = tools.get("Agent", 0) + tools.get("Task", 0)
    archetypes = [
        ("Terminal Wizard", share("Bash") / .45, f"You live in the shell. {tools.get('Bash', 0):,} commands run."),
        ("Code Sculptor", share("Edit", "MultiEdit", "Write") / .15, f"You shape things. {edits:,} edits and {len(written):,} new files."),
        ("Connector Collector", (sum(servers.values()) / tool_total) / .05, f"Claude runs your stack. {len(servers)} apps plugged in."),
        ("Deep Diver", share("Read", "Grep", "Glob") / .25, f"You read before you build. {tools.get('Read', 0):,} files opened."),
        ("Researcher", share("WebFetch", "WebSearch") / .02, f"Curiosity, automated. {tools.get('WebSearch', 0) + tools.get('WebFetch', 0):,} trips to the web."),
        ("Agent Architect", (agent_calls / tool_total * 1000) / 2.0, f"You don't just ask. You hire. {agent_calls:,} subagents spawned."),
        ("Night Owl", (late / max(1, sum(hours.values()))) / .08, f"Best ideas after dark. {late:,} prompts after 10 PM."),
    ]
    persona = max(archetypes, key=lambda a: a[1])

    tracked_since = min(d for d, c in days.items() if not c.get("cached")) if any(not c.get("cached") for c in days.values()) else first_day

    return {
        "year": year,
        "handle": cfg.get("handle", ""),
        "name": cfg.get("name", ""),
        "first_command": None if cfg.get("hide_first_command") else first_cmd,
        "first_day": first_day,
        "tracked_since": tracked_since,
        "totals": totals,
        "active_days": len(days),
        "months": [[f"{year}-{m:02d}", months.get(f"{year}-{m:02d}", 0)] for m in range(1, 13)],
        "hours": [hours.get(h, 0) for h in range(24)],
        "dows": dict(dows),
        "top_tools": top_tools,
        "projects": projects[:5],
        "project_count": len(projects),
        "servers": servers.most_common(12),
        "server_count": len(servers),
        "top_model": top_model,
        "top_model_share": round(100 * models[top_model] / model_total) if top_model else 0,
        "model_count": len(all_model_ids),
        "lines": lines, "files": len(written), "edits": edits,
        "out_tokens": out_tok, "all_tokens": all_tok,
        "milestones": milestones,
        "big_week": big_week, "big_week_sessions": big_week_sessions, "big_week_msgs": big_week_msgs,
        "week_note": cfg.get("week_note", ""),
        "persona": {"title": persona[0], "blurb": cfg.get("persona_blurb", persona[2])},
        "facts": {
            "longest_prompt": max(prompt_words or [0]),
            "most_prompts_session": max(sess_prompts.values() or [0]),
            "streak": best,
            "late_prompts": late,
            "top_skill": skills.most_common(1)[0][0] if skills else None,
        },
        "outro": cfg.get("outro", "What did you build this year?"),
    }


# ---------------------------------------------------------------- rendering
def find_chrome():
    if os.environ.get("CHROME"):
        return os.environ["CHROME"], False
    home = os.path.expanduser("~")
    shells = sorted(glob.glob(f"{home}/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell")
                    + glob.glob(f"{home}/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"))
    if shells:
        return shells[-1], True
    for p in ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]:
        if os.path.exists(p):
            return p, False
    for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome"):
        if shutil.which(n):
            return shutil.which(n), False
    sys.exit("Chrome/Chromium not found. Install Chrome, or set CHROME=/path/to/chrome.")


def crop_png(path, w, h):
    try:
        from PIL import Image
        Image.open(path).crop((0, 0, w, h)).save(path)
        return True
    except ImportError:
        pass
    if sys.platform == "darwin":
        subprocess.run(["sips", "-c", str(h), str(w), "--cropOffset", "0", "0", path], capture_output=True)
        return True
    return False


def render(stats, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    tpl = open(os.path.join(ROOT, "template.html"), encoding="utf-8").read()
    html = tpl.replace("/*__STATS__*/null", json.dumps(stats))
    page = os.path.join(out_dir, "wrapped.html")
    # fonts are referenced relative to the template; point them back at the repo
    html = html.replace("url(fonts/", "url(" + Path(ROOT, "fonts").as_uri() + "/")
    open(page, "w", encoding="utf-8").write(html)
    json.dump(stats, open(os.path.join(out_dir, "stats.json"), "w"), indent=1)

    chrome, exact = find_chrome()
    base = [chrome] + ([] if exact else ["--headless=new"]) + [
        "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1",
        "--allow-file-access-from-files", "--virtual-time-budget=4000", "--no-pdf-header-footer"]
    uri = Path(page).resolve().as_uri()
    n = int(subprocess.run(base + ["--dump-dom", uri + "?count=1"], capture_output=True, text=True, timeout=90)
            .stdout.split('data-count="')[1].split('"')[0])
    tall = H if exact else H + 400
    for i in range(1, n + 1):
        png = os.path.join(out_dir, f"{i:02d}.png")
        subprocess.run(base + [f"--window-size={W},{tall}", f"--screenshot={png}", f"{uri}?s={i}"],
                       capture_output=True, timeout=90)
        if not exact and not crop_png(png, W, H):
            print("  (install Pillow to crop screenshots exactly: pip install pillow)")
        print(f"  {os.path.relpath(png)}")
    pdf = os.path.join(out_dir, f"claude-code-wrapped-{stats['year']}.pdf")
    subprocess.run(base + [f"--print-to-pdf={pdf}", uri], capture_output=True, timeout=120)
    print(f"  {os.path.relpath(pdf)}   <- upload this to LinkedIn as a document post")
    return n


def main():
    ap = argparse.ArgumentParser(description="Your year in Claude Code, as a shareable carousel.")
    ap.add_argument("--year", type=int, default=date.today().year)
    ap.add_argument("--handle", help="shown in the footer, e.g. @you")
    ap.add_argument("--config", help="JSON file: rename/hide projects, extra milestones, notes (see examples/)")
    ap.add_argument("--out", default="out")
    ap.add_argument("--stats", help="render from a saved stats.json instead of reading history")
    ap.add_argument("--sample", action="store_true", help="render the demo carousel")
    ap.add_argument("--json-only", action="store_true", help="print stats and stop")
    a = ap.parse_args()

    cfg = json.load(open(a.config)) if a.config else {}
    if a.handle:
        cfg["handle"] = a.handle
    if a.sample:
        stats = json.load(open(os.path.join(ROOT, "examples", "sample-stats.json")))
    elif a.stats:
        stats = json.load(open(a.stats))
    else:
        print(f"Reading {CLAUDE} ...", file=sys.stderr)
        stats = analyze(a.year, cfg)
    if a.handle:
        stats["handle"] = a.handle
    if a.json_only:
        print(json.dumps(stats, indent=1))
        return
    print("Rendering ...")
    n = render(stats, a.out)
    print(f"Done: {n} slides in {a.out}/  (1080x1350, ready for Instagram + LinkedIn)")


if __name__ == "__main__":
    main()
