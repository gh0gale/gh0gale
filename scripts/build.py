"""Builds every card on the profile.

    python scripts/build.py            fetch GitHub + LeetCode, write all cards
    python scripts/build.py --offline  write cards without fetching (data shows as "-")

Cards (each in -dark and -light) in assets/cards/:
  hero          name + contributions drawn as a candlestick chart
  tape          scrolling ticker of project headline figures
  fundamentals  activity stats, LeetCode, language allocation
  rhythm        commits by hour of day (IST) + contributions by year
  recent        most recently pushed public repositories
Static (no data): link buttons in assets/links/, pointer icons in assets/icons/.

Env: GH_TOKEN, GH_LOGIN, LEETCODE_USER, EXCLUDE_LANGS (see the workflow file).
A failed fetch never overwrites existing cards with blanks or made-up numbers.

Type rule: cards are 1200 wide and shown at ~840px on GitHub (x0.7), so no text
is set below 15 units (about 10.5px on screen); body text is 17+.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request
from collections import Counter
from pathlib import Path

from svgkit import ROOT, Doc, text_width

ASSETS = Path(os.environ.get("CARDS_OUT", ROOT / "assets"))
OUT = ASSETS / "cards"
UTC = dt.timezone.utc
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
THEMES = ("dark", "light")
BRAND = json.loads((Path(__file__).parent / "brand_icons.json").read_text())

# ------------------------------------------------------------------ content
NAME = "YASH GHOGALE"
META = "MUMBAI, INDIA   ·   DATA & AI ENGINEERING   ·   GITHUB.COM/GH0GALE"
TAGLINE = "Pipelines, screeners and agents that run on real data."

TAPE = [
    ("INVR", "75–80% directional acc."), ("CRSQ", "2.5M balls indexed"),
    ("SPND", "87.8% classifier acc."), ("TRVL", "0.4–0.6s per match"),
    ("LKHS", "bronze → silver → gold"), ("LEETCODE", "gh0gale"),
    ("STATUS", "open to full-time roles"),
]

LINKS = [  # slug, label, icon
    ("portfolio", "Portfolio", "globe"),
    ("linkedin", "LinkedIn", "linkedin"),
    ("leetcode", "LeetCode", "leetcode"),
    ("email", "Email", "gmail"),
    ("resume", "Resume", "doc"),
]

# ------------------------------------------------------------------ fetch
def post(url, payload, headers):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        "Content-Type": "application/json", "User-Agent": "gh0gale-profile", **headers})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def gql(q, v):
    res = post("https://api.github.com/graphql", {"query": q, "variables": v},
               {"Authorization": f"bearer {os.environ['GH_TOKEN']}"})
    if res.get("errors"):
        raise RuntimeError(res["errors"])
    return res["data"]


USER_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  id createdAt
  repositories(ownerAffiliations:OWNER,isFork:false,first:100,orderBy:{field:PUSHED_AT,direction:DESC}){
    totalCount nodes{ name description pushedAt isPrivate isArchived stargazerCount
      primaryLanguage{ name }
      languages(first:10,orderBy:{field:SIZE,direction:DESC}){ edges{ size node{ name } } } } }
  contributionsCollection(from:$from,to:$to){ totalCommitContributions totalPullRequestContributions
    restrictedContributionsCount
    commitContributionsByRepository(maxRepositories:50){ repository{ nameWithOwner } } } } }"""

CAL_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  contributionsCollection(from:$from,to:$to){ contributionCalendar{ weeks{ contributionDays{ date contributionCount } } } } } }"""

HIST_Q = """query($owner:String!,$name:String!,$since:GitTimestamp!,$uid:ID!,$after:String){
  repository(owner:$owner,name:$name){ defaultBranchRef{ target{ ... on Commit{
    history(since:$since,author:{id:$uid},first:100,after:$after){
      pageInfo{ hasNextPage endCursor } nodes{ committedDate } } } } } } }"""

LC_Q = """query($u:String!){ matchedUser(username:$u){ submitStatsGlobal{ acSubmissionNum{ difficulty count } } } }"""


def fetch_github(login):
    now = dt.datetime.now(UTC)
    u = gql(USER_Q, {"login": login, "from": (now - dt.timedelta(days=364)).isoformat(),
                     "to": now.isoformat()})["user"]
    days, cur = {}, dt.datetime.fromisoformat(u["createdAt"].replace("Z", "+00:00"))
    while cur < now:
        end = min(cur + dt.timedelta(days=365), now)
        cal = gql(CAL_Q, {"login": login, "from": cur.isoformat(), "to": end.isoformat()})
        for w in cal["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
        cur = end
    u["all_days"] = days

    # commit timestamps from the 10 most recently pushed public repos (for the hour chart)
    since = (now - dt.timedelta(days=364)).isoformat()
    stamps = []
    for r in [r for r in u["repositories"]["nodes"] if not r["isPrivate"]][:10]:
        after = None
        try:
            for _ in range(5):
                res = gql(HIST_Q, {"owner": login, "name": r["name"], "since": since, "uid": u["id"], "after": after})
                ref = (res.get("repository") or {}).get("defaultBranchRef")
                if not ref:
                    break
                h = ref["target"]["history"]
                stamps += [n["committedDate"] for n in h["nodes"]]
                if not h["pageInfo"]["hasNextPage"]:
                    break
                after = h["pageInfo"]["endCursor"]
        except Exception as e:
            print(f"history for {r['name']} unavailable: {e}", file=sys.stderr)
    u["commit_stamps"] = stamps
    return u


def fetch_leetcode(user):
    res = post("https://leetcode.com/graphql", {"query": LC_Q, "variables": {"u": user}},
               {"Referer": f"https://leetcode.com/u/{user}/"})
    m = (res.get("data") or {}).get("matchedUser")
    if not m:
        raise RuntimeError(res.get("errors"))
    return {x["difficulty"]: x["count"] for x in m["submitStatsGlobal"]["acSubmissionNum"]}


# ------------------------------------------------------------------ analysis
def analyse(u, exclude, login):
    now = dt.datetime.now(UTC)
    today = now.date()
    days = u["all_days"]
    seq = [(today - dt.timedelta(days=i)) for i in range(364 + 6, -1, -1)]
    daily = [days.get(d.isoformat(), 0) for d in seq]
    roll = [sum(daily[i - 6:i + 1]) / 7 for i in range(6, len(daily))]
    last = daily[6:]
    candles = []
    for w in range(52):
        a, b = 1 + w * 7, 1 + w * 7 + 7
        seg = roll[a:b]
        candles.append({"o": roll[a - 1], "c": seg[-1], "h": max(seg + [roll[a - 1]]),
                        "l": min(seg + [roll[a - 1]]), "v": sum(last[a:b]), "start": seq[6 + a]})
    total = sum(last[1:])
    prior = sum(days.get((today - dt.timedelta(days=i)).isoformat(), 0) for i in range(365, 729))
    active = sum(1 for x in last[1:] if x > 0)
    dow = [0] * 7
    for d, x in zip(seq[7:], last[1:]):
        dow[d.weekday()] += x

    run = longest = 0
    for k in sorted(days):
        run = run + 1 if days[k] > 0 else 0
        longest = max(longest, run)
    cur_streak, d = 0, today
    if days.get(d.isoformat(), 0) == 0:
        d -= dt.timedelta(days=1)
    while days.get(d.isoformat(), 0) > 0:
        cur_streak += 1
        d -= dt.timedelta(days=1)

    years = Counter()
    for k, v in days.items():
        years[int(k[:4])] += v

    hours = [0] * 24
    for st in u.get("commit_stamps", []):
        t = dt.datetime.fromisoformat(st.replace("Z", "+00:00")).astimezone(IST)
        hours[t.hour] += 1

    langs = Counter()
    for r in u["repositories"]["nodes"]:
        for e in r["languages"]["edges"]:
            if e["node"]["name"] not in exclude:
                langs[e["node"]["name"]] += e["size"]

    recent = [r for r in u["repositories"]["nodes"]
              if not r["isPrivate"] and not r["isArchived"] and r["name"].lower() != login.lower()][:6]

    cc = u["contributionsCollection"]
    return {
        "total": total, "prior": prior, "candles": candles, "active": active, "dow": dow,
        "longest": longest, "current": cur_streak, "langs": langs.most_common(),
        "commits": cc["totalCommitContributions"], "prs": cc["totalPullRequestContributions"],
        "repos": len(cc["commitContributionsByRepository"]), "private": cc["restrictedContributionsCount"],
        "stars": sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
        "years": sorted(years.items()), "hours": hours, "recent": recent, "now": now,
    }


# ------------------------------------------------------------------ helpers
def frame(d: Doc):
    d.rect(0.5, 0.5, d.w - 1, d.h - 1, fill="surface", stroke="border", rx=4)


def title(d: Doc, label: str):
    d.text(40, 54, label, "display8", 32, "text", spacing=1.5)
    d.line(40, 74, d.w - 40, 74, "rule")


def tri(d: Doc, x, y, up=True, s=7, fill=None):
    fill = fill or ("up" if up else "down")
    pts = (f"{x},{y} {x + s},{y} {x + s / 2},{y - s * 0.86}" if up
           else f"{x},{y - s * 0.86} {x + s},{y - s * 0.86} {x + s / 2},{y}")
    d.raw(f'<polygon points="{pts}" fill="{d.c(fill)}"/>')


def fmt(n):
    return f"{n:,}"


def ago(iso, now):
    delta = now - dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))
    days = delta.days
    if days < 1:
        h = max(1, delta.seconds // 3600)
        return f"{h}h ago"
    if days < 30:
        return f"{days}d ago"
    if days < 365:
        return f"{days // 30}mo ago"
    return f"{days // 365}y ago"


def fit(s, width, key, size):
    if text_width(s, key, size) <= width:
        return s
    while s and text_width(s + "…", key, size) > width:
        s = s[:-1]
    return s.rstrip(" ,.;:") + "…"


# ------------------------------------------------------------------ cards
def hero(s, theme):
    d = Doc(1200, 586, theme, "Yash Ghogale, data and AI engineer, Mumbai. GitHub contributions drawn as a candlestick chart.")
    frame(d)
    d.text(40, 50, META, "mono", 16, "muted", spacing=0.6)
    d.line(40, 70, 1160, 70, "rule")
    d.text(34, 170, NAME, "display", 118, "text", spacing=1)
    d.text(40, 212, TAGLINE, "sans", 22, "muted")

    if s:
        d.text(1160, 150, fmt(s["total"]), "display8", 80, "text", anchor="end")
        if s["prior"]:
            ch = 100 * (s["total"] - s["prior"]) / s["prior"]
            up = ch >= 0
            lab = f"{'+' if up else '−'}{abs(ch):.1f}% VS PRIOR 12M"
        else:
            up, lab = True, "FIRST YEAR ON RECORD"
        w = text_width(lab, "mono7", 17)
        d.text(1160, 182, lab, "mono7", 17, "up" if up else "down", anchor="end")
        tri(d, 1160 - w - 18, 181, up, 11)
        d.text(1160, 210, "contributions, last 12 months", "mono", 15, "faint", anchor="end")

    cx, cy, ch_ = 40, 250, 200
    vol_h = 44
    d.rect(cx, cy - 10, 1120, ch_ + vol_h + 46, fill="panel", rx=3)
    px, pw, top, bot = cx + 16, 960, cy + 12, cy + ch_ - 24
    for i in range(5):
        y = top + (bot - top) * i / 4
        d.line(px, y, px + pw + 50, y, "grid")
    if not s:
        d.text(cx + 560, cy + 120, "Chart fills in after the first workflow run.", "mono", 18, "muted", anchor="middle")
        return d
    cs = s["candles"]
    hi = max(c["h"] for c in cs) or 1
    lo = min(c["l"] for c in cs)
    rng = (hi - lo) or 1
    hi, lo = hi + rng * 0.08, max(0, lo - rng * 0.08)
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    step = pw / len(cs)
    bw = step * 0.58
    vmax = max(c["v"] for c in cs) or 1
    vbase = cy + ch_ + vol_h
    sma = []
    for i, c in enumerate(cs):
        x = px + i * step + (step - bw) / 2
        col = "up" if c["c"] >= c["o"] else "down"
        mid = x + bw / 2
        d.line(mid, Y(c["h"]), mid, Y(c["l"]), col, 1.3)
        y1, y2 = sorted((Y(c["o"]), Y(c["c"])))
        d.rect(x, y1, bw, max(y2 - y1, 1.5), fill=col, rx=0.5)
        vh = vol_h * c["v"] / vmax
        d.rect(x, vbase - vh, bw, max(vh, 1), fill=col, rx=0.5, opacity=0.45)
        win = cs[max(0, i - 3):i + 1]
        sma.append((mid, Y(sum(w["c"] for w in win) / len(win))))
    d.path("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in sma), "muted", 1.5)
    for i in range(5):
        v = hi - (hi - lo) * i / 4
        d.text(px + pw + 50, top + (bot - top) * i / 4 + 5, f"{v:.1f}", "mono", 15, "faint", anchor="end")
    lc = cs[-1]
    ty = Y(lc["c"])
    col = "up" if lc["c"] >= lc["o"] else "down"
    d.rect(px + pw + 58, ty - 13, 70, 26, fill=col, rx=2)
    d.text(px + pw + 93, ty + 6, f"{lc['c']:.1f}", "mono7", 16, "surface", anchor="middle")
    last_m, last_x = None, -99
    for i, c in enumerate(cs):
        m = c["start"].strftime("%b").upper()
        x = px + i * step
        if m != last_m and i < len(cs) - 2:
            if x - last_x > 48:
                d.text(x, vbase + 24, m, "mono", 15, "faint")
                last_x = x
            last_m = m
    d.text(40, 566, "CANDLES: 7-DAY AVG CONTRIBUTIONS PER DAY, WEEKLY   ·   LINE: 4-WEEK AVG   ·   BARS: WEEKLY TOTAL",
           "mono", 15, "faint")
    return d


def tape(theme):
    d = Doc(1200, 58, theme, "Ticker: " + "; ".join(f"{a} {b}" for a, b in TAPE))
    d.rect(0, 0, 1200, 58, fill="panel")
    d.line(0, 0.5, 1200, 0.5, "border")
    d.line(0, 57.5, 1200, 57.5, "border")
    items, x = [], 0.0
    for sym, txt in TAPE:
        items.append((x, sym, txt))
        x += text_width(sym, "mono7", 18) + 34 + text_width(txt, "mono", 18) + 60
    seq_w = x
    d.css = (f"@keyframes run{{from{{transform:translateX(0)}}to{{transform:translateX(-{seq_w:.0f}px)}}}}"
             f".tape{{animation:run {seq_w / 50:.0f}s linear infinite}}"
             "@media (prefers-reduced-motion:reduce){.tape{animation:none}}")
    d.raw('<g class="tape">')
    for rep in (0, 1, 2):
        for ox, sym, txt in items:
            bx = 24 + ox + rep * seq_w
            d.text(bx, 36, sym, "mono7", 18, "text")
            sx = bx + text_width(sym, "mono7", 18) + 12
            tri(d, sx, 35, True, 12)
            d.text(sx + 22, 36, txt, "mono", 18, "up")
    d.raw("</g>")
    return d


def fundamentals(s, lc, theme):
    d = Doc(1200, 400, theme, "Fundamentals: contributions, active days, streaks, commits, pull requests, repos, LeetCode, stars, languages.")
    frame(d)
    title(d, "FUNDAMENTALS")
    dash = "–"
    if s:
        pct = round(100 * s["active"] / 364)
        best = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"][max(range(7), key=lambda i: s["dow"][i])]
    cells = [
        ("CONTRIBUTIONS", fmt(s["total"]) if s else dash, "last 12 months" if s else None),
        ("ACTIVE DAYS", fmt(s["active"]) if s else dash, f"{pct}% · peak {best}" if s else None),
        ("BEST STREAK", f"{s['longest']}d" if s else dash, f"current {s['current']}d" if s else None),
        ("COMMITS", fmt(s["commits"]) if s else dash, f"+{fmt(s['private'])} private" if s and s["private"] else ("last 12 months" if s else None)),
        ("PULL REQS", fmt(s["prs"]) if s else dash, "last 12 months" if s else None),
        ("REPOS", str(s["repos"]) if s else dash, "committed to, 12M" if s else None),
        ("LEETCODE", fmt(lc.get("All", 0)) if lc else dash,
         f"{lc.get('Easy', 0)}E {lc.get('Medium', 0)}M {lc.get('Hard', 0)}H" if lc else None),
        ("STARS", fmt(s["stars"]) if s else dash, "across my repos" if s else None),
    ]
    cw = 170
    for i, (lab, val, sub) in enumerate(cells):
        x = 40 + (i % 4) * cw
        y = 118 + (i // 4) * 138
        d.text(x, y, lab, "mono", 15, "faint", spacing=0.4)
        d.text(x, y + 56, val, "display8", 54 if len(val) < 7 else 40, "text")
        if sub:
            d.text(x, y + 84, sub, "mono", 15, "muted")
    ax, aw = 760, 400
    d.line(ax - 40, 100, ax - 40, 370, "rule")
    d.text(ax, 118, "LANGUAGES BY CODE VOLUME", "mono", 15, "faint", spacing=0.4)
    if not s or not s["langs"]:
        d.text(ax, 180, dash, "display8", 54, "faint")
        return d
    tot = sum(v for _, v in s["langs"]) or 1
    top = s["langs"][:5]
    other = tot - sum(v for _, v in top)
    segs = top + ([("Other", other)] if other > 0 else [])
    ramp = d.t["ramp"]
    x = ax
    for i, (_, v) in enumerate(segs):
        w = aw * v / tot
        d.rect(x, 136, max(w - 2, 1), 14, fill=ramp[min(i, 5)])
        x += w
    for i, (n, v) in enumerate(segs):
        y = 186 + i * 33
        d.rect(ax, y - 12, 12, 12, fill=ramp[min(i, 5)])
        d.text(ax + 24, y, n, "sans6", 18, "text")
        pc = f"{100 * v / tot:.1f}%"
        d.text(ax + aw, y, pc, "mono7", 17, "text", anchor="end")
        d.line(ax + 24 + text_width(n, "sans6", 18) + 10, y - 5,
               ax + aw - text_width(pc, "mono7", 17) - 10, y - 5, "rule", 1.2, dash="1 5")
    return d


def rhythm(s, theme):
    d = Doc(1200, 400, theme, "When I commit, by hour of day in IST, and contributions by year.")
    frame(d)
    title(d, "WORK RHYTHM")
    # hours
    hx, hw, top, base = 40, 680, 150, 320
    d.text(hx, 118, "COMMITS BY HOUR OF DAY (IST)", "mono", 15, "faint", spacing=0.4)
    hours = s["hours"] if s else None
    if not hours or sum(hours) == 0:
        d.text(hx, 230, "–", "display8", 54, "faint")
    else:
        mx = max(hours)
        peak = hours.index(mx)
        step = hw / 24
        for h, v in enumerate(hours):
            bh = (base - top) * v / mx
            d.rect(hx + h * step + 2, base - bh, step - 5, max(bh, 2), fill="up" if h == peak else "faint",
                   rx=1, opacity=1 if h == peak else 0.75)
        d.line(hx, base + 0.5, hx + hw, base + 0.5, "rule")
        for h in range(0, 24, 3):
            d.text(hx + h * step + 2, base + 26, f"{h:02d}", "mono", 15, "faint")
        tot = sum(hours)
        night = sum(hours[h] for h in (20, 21, 22, 23, 0, 1, 2, 3))
        note = f"peak {peak:02d}:00   ·   {round(100 * night / tot)}% after 8 pm   ·   {fmt(tot)} commits sampled"
        d.text(hx, 368, note, "mono", 15, "muted")
    # years
    yx, yw = 780, 380
    d.line(yx - 40, 100, yx - 40, 370, "rule")
    d.text(yx, 118, "CONTRIBUTIONS BY YEAR", "mono", 15, "faint", spacing=0.4)
    yrs = [(y, v) for y, v in (s["years"] if s else []) if v > 0][-5:]
    if not yrs:
        d.text(yx, 180, "–", "display8", 54, "faint")
        return d
    ymx = max(v for _, v in yrs) or 1
    cur_year = s["now"].year
    for i, (y, v) in enumerate(yrs):
        ry = 150 + i * 44
        lab = f"{y}" + (" YTD" if y == cur_year else "")
        d.text(yx, ry + 18, lab, "mono", 16, "text" if y == cur_year else "muted")
        bx, bwid = yx + 100, yw - 170
        d.rect(bx, ry + 4, bwid, 18, fill="grid", rx=2)
        d.rect(bx, ry + 4, max(bwid * v / ymx, 2), 18, fill="up" if y == cur_year else "faint", rx=2)
        d.text(yx + yw, ry + 19, fmt(v), "mono7", 17, "text", anchor="end")
    return d


def recent(s, theme):
    rows = (s["recent"] if s else [])[:6]
    n = max(len(rows), 1)
    d = Doc(1200, 104 + n * 74 + 16, theme, "Recently pushed repositories: " + ", ".join(r["name"] for r in rows))
    frame(d)
    title(d, "RECENTLY PUSHED")
    if not rows:
        d.text(40, 150, "Fills in after the first workflow run.", "mono", 18, "muted")
        return d
    ramp = d.t["ramp"]
    langs = {}
    for i, r in enumerate(rows):
        y = 92 + i * 74
        if i:
            d.line(40, y, 1160, y, "rule")
        d.text(40, y + 34, r["name"], "sans6", 23, "text")
        if r.get("description"):
            d.text(40, y + 60, fit(r["description"], 780, "sans", 17), "sans", 17, "muted")
        lang = (r.get("primaryLanguage") or {}).get("name")
        if lang:
            col = ramp[min(langs.setdefault(lang, len(langs)), 5)]
            lw = text_width(lang, "mono", 16)
            d.rect(1010 - lw - 22, y + 29, 12, 12, fill=col)
            d.text(1010, y + 41, lang, "mono", 16, "muted", anchor="end")
        d.text(1160, y + 41, ago(r["pushedAt"], s["now"]), "mono7", 16, "text", anchor="end")
        if r["stargazerCount"]:
            d.text(1160, y + 63, f"{r['stargazerCount']} star" + ("s" if r["stargazerCount"] > 1 else ""), "mono", 15, "faint", anchor="end")
    return d


# ------------------------------------------------------------------ static: links + icons
def icon_paths(name: str, x: float, y: float, size: float, color: str) -> str:
    sc = size / 24
    if name in BRAND:
        return (f'<path transform="translate({x},{y}) scale({sc})" d="{BRAND[name]}" fill="{color}"/>')
    g = f'<g transform="translate({x},{y}) scale({sc})" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    shapes = {
        "globe": '<circle cx="12" cy="12" r="9.5"/><path d="M2.5 12h19M12 2.5c3 3.2 3 15.8 0 19M12 2.5c-3 3.2-3 15.8 0 19"/>',
        "doc": '<path d="M6 2.5h8.5L19 7v14.5H6z"/><path d="M14.5 2.5V7H19M9 12h7M9 15.5h7M9 19h4"/>',
        "pin": '<path d="M12 21.5s-7-6.4-7-12a7 7 0 0 1 14 0c0 5.6-7 12-7 12z"/><circle cx="12" cy="9.5" r="2.6"/>',
        "build": '<path d="M3 21h18M5 21V10l7-5 7 5v11"/><path d="M10 21v-6h4v6"/>',
        "learn": '<path d="M2.5 8.5 12 4l9.5 4.5L12 13z"/><path d="M6.5 10.5v5c0 1.5 2.5 3 5.5 3s5.5-1.5 5.5-3v-5M21.5 8.5v6"/>',
        "brief": '<rect x="3" y="7" width="18" height="13" rx="1.5"/><path d="M9 7V4.5h6V7M3 12.5h18"/>',
    }
    if name == "linkedin":
        return (f'<g transform="translate({x},{y}) scale({sc})"><rect x="1.5" y="1.5" width="21" height="21" rx="3" fill="{color}"/>'
                f'<rect x="5.6" y="9.6" width="2.9" height="8.6" fill="BG"/><circle cx="7.05" cy="6.6" r="1.75" fill="BG"/>'
                f'<path d="M10.9 9.6h2.8v1.3c.5-.9 1.6-1.6 3.1-1.6 2.6 0 3.2 1.7 3.2 4v4.9h-2.9v-4.3c0-1.1-.2-2.1-1.4-2.1s-1.9.8-1.9 2.1v4.3h-2.9z" fill="BG"/></g>')
    return g + shapes[name] + "</g>"


def link_button(label, icon, theme):
    w = int(64 + text_width(label, "sans6", 22) + 28)
    d = Doc(w, 60, theme, label)
    d.rect(0.75, 0.75, w - 1.5, 58.5, fill="panel", stroke="border", rx=8, sw=1.5)
    d.raw(icon_paths(icon, 22, 17, 26, d.c("text")).replace("BG", d.c("panel")))
    d.text(62, 38, label, "sans6", 22, "text")
    return d


def pointer_icon(name):
    # neutral grey reads on both GitHub themes
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" role="img" '
            f'aria-label="{name}">' + icon_paths(name, 0, 0, 24, "#8b939e") + "</svg>")


# ------------------------------------------------------------------ main
def save_all(name, fn, *args):
    for t in THEMES:
        fn(*args, t).save(OUT / f"{name}-{t}.svg")


def build_static():
    save_all("tape", tape)
    for slug, label, icon in LINKS:
        for t in THEMES:
            link_button(label, icon, t).save(ASSETS / "links" / f"{slug}-{t}.svg")
    (ASSETS / "icons").mkdir(parents=True, exist_ok=True)
    for n in ("pin", "build", "learn", "brief"):
        (ASSETS / "icons" / f"{n}.svg").write_text(pointer_icon(n))


def main():
    login = os.environ.get("GH_LOGIN", "gh0gale")
    exclude = {x.strip() for x in os.environ.get("EXCLUDE_LANGS", "Jupyter Notebook,HTML,CSS").split(",") if x.strip()}
    offline = "--offline" in sys.argv
    build_static()

    s = lc = None
    ok = True
    if os.environ.get("MOCK_DIR"):  # local layout preview only
        m = Path(os.environ["MOCK_DIR"])
        s = analyse(json.loads((m / "gh.json").read_text()), exclude, login)
        lc = json.loads((m / "lc.json").read_text())
    elif not offline:
        try:
            s = analyse(fetch_github(login), exclude, login)
        except Exception as e:
            ok = False
            print("GitHub fetch failed:", e, file=sys.stderr)
        if os.environ.get("LEETCODE_USER"):
            try:
                lc = fetch_leetcode(os.environ["LEETCODE_USER"])
            except Exception as e:
                print("LeetCode fetch failed:", e, file=sys.stderr)

    have = (OUT / "hero-dark.svg").exists()
    if s or offline or not have:
        save_all("hero", hero, s)
        save_all("fundamentals", fundamentals, s, lc)
        save_all("rhythm", rhythm, s)
        save_all("recent", recent, s)
        print("cards written")
    else:
        print("fetch failed, kept existing cards")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
