"""Builds every card on the profile from real data.

    python scripts/build.py            fetch GitHub + LeetCode, write all cards
    python scripts/build.py --offline  write cards without fetching (data shows as "-")

Cards (each in -dark and -light):
  hero        name + a quote-style panel: contributions as a candlestick chart
  tape        scrolling ticker of project headline figures (static content)
  watchlist   projects, key figures and 52-week commit sparklines per repo
  fundamentals  activity stats, LeetCode, language allocation

Env: GH_TOKEN, GH_LOGIN, LEETCODE_USER, EXCLUDE_LANGS (see the workflow file).
A failed fetch never overwrites an existing card with blanks or made-up numbers.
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

OUT = Path(os.environ.get("CARDS_OUT", ROOT / "assets" / "cards"))
UTC = dt.timezone.utc
THEMES = ("dark", "light")

# ------------------------------------------------------------------ content
NAME = "YASH GHOGALE"
TAGLINE = "Data and AI engineer. I build pipelines, screeners and agents that run on real data."
META = "GITHUB: GH0GALE   ·   MUMBAI, IN   ·   B.TECH CS (DATA SCIENCE) '27"

WATCHLIST = [
    {"sym": "INVR", "name": "INVR", "repo": "gh0gale/INVR", "live": True,
     "desc": "NSE stock screener. Rules decide, a LangGraph agent explains.",
     "fig": "75–80%", "fig_label": "dir. accuracy, 2-yr backtest"},
    {"sym": "CRSQ", "name": "CreaseIQ", "repo": "gh0gale/CreaseIQ", "live": True,
     "desc": "Cricket companion: why this ball matters to you.",
     "fig": "2.5M", "fig_label": "deliveries of evidence"},
    {"sym": "SPND", "name": "SpendStream", "repo": "gh0gale/SpendStream", "live": True,
     "desc": "Turns UPI alerts in Gmail into a monthly budget.",
     "fig": "87.8%", "fig_label": "classifier accuracy"},
    {"sym": "LKHS", "name": "Modern Data Lakehouse", "repo": "gh0gale/Modern-Data-Lakehouse", "live": False,
     "desc": "Databricks medallion pipeline, DLT + Unity Catalog.",
     "fig": "3-tier", "fig_label": "bronze, silver, gold"},
    {"sym": "TRVL", "name": "Travelr", "repo": "Sidd0712/travelr", "live": False,
     "desc": "Team app matching commuters. I wrote the A* router.",
     "fig": "0.4s", "fig_label": "per recommendation"},
]

TAPE = [
    ("INVR", "75–80% directional acc."), ("CRSQ", "2.5M balls indexed"),
    ("SPND", "87.8% classifier acc."), ("TRVL", "0.4–0.6s per match"),
    ("LKHS", "bronze → silver → gold"), ("GODREJ INFOTECH", "8k+ records/day via SSIS"),
    ("STACK", "Python · SQL · LangGraph · FastAPI · PySpark"), ("STATUS", "open to full-time roles"),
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
  repositories(ownerAffiliations:OWNER,isFork:false,first:100){ totalCount nodes{ stargazerCount
    languages(first:10,orderBy:{field:SIZE,direction:DESC}){ edges{ size node{ name } } } } }
  contributionsCollection(from:$from,to:$to){ totalCommitContributions totalPullRequestContributions
    totalIssueContributions restrictedContributionsCount
    commitContributionsByRepository(maxRepositories:50){ repository{ nameWithOwner } }
    contributionCalendar{ totalContributions weeks{ contributionDays{ date contributionCount weekday } } } } } }"""

CAL_Q = """query($login:String!,$from:DateTime!,$to:DateTime!){ user(login:$login){
  contributionsCollection(from:$from,to:$to){ contributionCalendar{ weeks{ contributionDays{ date contributionCount } } } } } }"""

HIST_Q = """query($owner:String!,$name:String!,$since:GitTimestamp!,$uid:ID!,$after:String){
  repository(owner:$owner,name:$name){ defaultBranchRef{ target{ ... on Commit{
    history(since:$since,author:{id:$uid},first:100,after:$after){
      totalCount pageInfo{ hasNextPage endCursor } nodes{ committedDate } } } } } } }"""

LC_Q = """query($u:String!){ allQuestionsCount{ difficulty count }
  matchedUser(username:$u){ submitStatsGlobal{ acSubmissionNum{ difficulty count } } } }"""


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

    since = (now - dt.timedelta(days=364)).isoformat()
    u["repo_commits"] = {}
    for p in WATCHLIST:
        owner, name = p["repo"].split("/")
        dates, after = [], None
        try:
            for _ in range(15):
                r = gql(HIST_Q, {"owner": owner, "name": name, "since": since, "uid": u["id"], "after": after})
                ref = (r.get("repository") or {}).get("defaultBranchRef")
                if not ref:
                    break
                h = ref["target"]["history"]
                dates += [n["committedDate"][:10] for n in h["nodes"]]
                if not h["pageInfo"]["hasNextPage"]:
                    break
                after = h["pageInfo"]["endCursor"]
            u["repo_commits"][p["repo"]] = dates
        except Exception as e:  # private / renamed repo: show it without a sparkline
            print(f"history for {p['repo']} unavailable: {e}", file=sys.stderr)
    return u


def fetch_leetcode(user):
    res = post("https://leetcode.com/graphql", {"query": LC_Q, "variables": {"u": user}},
               {"Referer": f"https://leetcode.com/u/{user}/"})
    m = (res.get("data") or {}).get("matchedUser")
    if not m:
        raise RuntimeError(res.get("errors"))
    solved = {x["difficulty"]: x["count"] for x in m["submitStatsGlobal"]["acSubmissionNum"]}
    return solved


# ------------------------------------------------------------------ analysis
def analyse(u, exclude):
    today = dt.datetime.now(UTC).date()
    days = u["all_days"]
    seq = [(today - dt.timedelta(days=i)) for i in range(364 + 6, -1, -1)]
    daily = [days.get(d.isoformat(), 0) for d in seq]          # 371 values, last = today
    roll = [sum(daily[i - 6:i + 1]) / 7 for i in range(6, len(daily))]  # 365 values
    last = daily[6:]
    candles = []
    for w in range(52):
        a, b = 1 + w * 7, 1 + w * 7 + 7
        seg = roll[a:b]
        candles.append({"o": roll[a - 1], "c": seg[-1], "h": max(seg + [roll[a - 1]]),
                        "l": min(seg + [roll[a - 1]]), "v": sum(last[a:b]),
                        "start": seq[6 + a]})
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

    langs = Counter()
    for r in u["repositories"]["nodes"]:
        for e in r["languages"]["edges"]:
            if e["node"]["name"] not in exclude:
                langs[e["node"]["name"]] += e["size"]

    cc = u["contributionsCollection"]
    weeks = {}
    for repo, dates in u.get("repo_commits", {}).items():
        buckets = [0] * 52
        for ds in dates:
            age = (today - dt.date.fromisoformat(ds)).days
            if 0 <= age < 364:
                buckets[51 - age // 7] += 1
        weeks[repo] = buckets

    return {
        "total": total, "prior": prior, "candles": candles, "active": active, "dow": dow,
        "longest": longest, "current": cur_streak, "langs": langs.most_common(),
        "commits": cc["totalCommitContributions"], "prs": cc["totalPullRequestContributions"],
        "repos": len(cc["commitContributionsByRepository"]), "private": cc["restrictedContributionsCount"],
        "repo_weeks": weeks, "stars": sum(r["stargazerCount"] for r in u["repositories"]["nodes"]),
    }


# ------------------------------------------------------------------ drawing helpers
def frame(d: Doc):
    d.rect(0.5, 0.5, d.w - 1, d.h - 1, fill="surface", stroke="border", rx=4)


def tri(d: Doc, x, y, up=True, s=7, fill=None):
    fill = fill or ("up" if up else "down")
    if up:
        pts = f"{x},{y} {x + s},{y} {x + s / 2},{y - s * 0.86}"
    else:
        pts = f"{x},{y - s * 0.86} {x + s},{y - s * 0.86} {x + s / 2},{y}"
    d.raw(f'<polygon points="{pts}" fill="{d.c(fill)}"/>')


def stamp():
    return dt.datetime.now(UTC).strftime("%d %b %Y").upper()


def fmt(n):
    return f"{n:,}"


# ------------------------------------------------------------------ cards
def hero(s, theme):
    d = Doc(1200, 548, theme, f"Yash Ghogale. {TAGLINE}")
    frame(d)
    d.text(40, 46, META, "mono", 12.5, "muted", spacing=0.6)
    live_x = 1160
    d.text(live_x, 46, f"UPDATED {stamp()}" if s else "AWAITING FIRST RUN", "mono", 12.5, "faint", anchor="end")
    d.line(40, 64, 1160, 64, "rule")

    d.text(36, 160, NAME, "display", 112, "text", spacing=1)
    d.text(40, 198, TAGLINE, "sans", 19, "muted")

    # quote block
    if s:
        d.text(1160, 136, fmt(s["total"]), "display8", 76, "text", anchor="end")
        if s["prior"]:
            ch = 100 * (s["total"] - s["prior"]) / s["prior"]
            up = ch >= 0
            lab = f"{'+' if up else '−'}{abs(ch):.1f}% VS PRIOR 12M"
        else:
            up, lab = True, "FIRST YEAR ON RECORD"
        w = text_width(lab, "mono7", 14)
        d.text(1160, 166, lab, "mono7", 14, "up" if up else "down", anchor="end")
        tri(d, 1160 - w - 16, 166 - 1, up, 9)
        d.text(1160, 190, "contributions, last 12 months", "mono", 12, "faint", anchor="end")

    # chart
    cx, cy, cw, ch_ = 40, 230, 1000, 200
    vol_h = 44
    d.rect(cx, cy - 10, 1120, ch_ + vol_h + 40, fill="panel", rx=3)
    px, pw, top, bot = cx + 16, cw - 24, cy + 12, cy + ch_ - 24
    for i in range(5):
        y = top + (bot - top) * i / 4
        d.line(px, y, px + pw + 40, y, "grid")
    if not s:
        d.text(cx + 560, cy + 110, "Chart fills in after the first workflow run.", "mono", 14, "muted", anchor="middle")
        return d
    cs = s["candles"]
    hi = max(c["h"] for c in cs) or 1
    lo = min(c["l"] for c in cs)
    rng = (hi - lo) or 1
    hi, lo = hi + rng * 0.08, max(0, lo - rng * 0.08)
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    step = pw / len(cs)
    bw = step * 0.56
    vmax = max(c["v"] for c in cs) or 1
    vbase = cy + ch_ + vol_h
    sma = []
    for i, c in enumerate(cs):
        x = px + i * step + (step - bw) / 2
        up = c["c"] >= c["o"]
        col = "up" if up else "down"
        mid = x + bw / 2
        d.line(mid, Y(c["h"]), mid, Y(c["l"]), col, 1.2)
        y1, y2 = sorted((Y(c["o"]), Y(c["c"])))
        d.rect(x, y1, bw, max(y2 - y1, 1.5), fill=col, rx=0.5)
        vh = vol_h * c["v"] / vmax
        d.rect(x, vbase - vh, bw, max(vh, 1), fill=col, rx=0.5, opacity=0.45)
        win = cs[max(0, i - 3):i + 1]
        sma.append((mid, Y(sum(w["c"] for w in win) / len(win))))
    d.path("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in sma), "muted", 1.3)
    # right axis
    for i in range(5):
        v = hi - (hi - lo) * i / 4
        d.text(px + pw + 44, top + (bot - top) * i / 4 + 4, f"{v:.1f}", "mono", 11.5, "faint", anchor="end")
    # last price tag
    lc = cs[-1]
    ty = Y(lc["c"])
    col = "up" if lc["c"] >= lc["o"] else "down"
    d.rect(px + pw + 50, ty - 10, 58, 20, fill=col, rx=2)
    d.text(px + pw + 79, ty + 4.5, f"{lc['c']:.1f}", "mono7", 12, "surface", anchor="middle")
    # months
    last_m = None
    for i, c in enumerate(cs):
        m = c["start"].strftime("%b").upper()
        if m != last_m and 0 < i < len(cs) - 1:
            d.text(px + i * step, vbase + 18, m, "mono", 11, "faint")
            last_m = m
    d.text(40, 530, "CANDLES: 7-DAY AVG CONTRIBUTIONS/DAY, WEEKLY OHLC   ·   LINE: 4-WEEK SMA   ·   BARS: WEEKLY VOLUME",
           "mono", 11, "faint")
    d.text(1160, 530, "SOURCE: GITHUB API", "mono", 11, "faint", anchor="end")
    return d


def tape(theme):
    d = Doc(1200, 46, theme, "Ticker: " + "; ".join(f"{a} {b}" for a, b in TAPE))
    d.rect(0, 0, 1200, 46, fill="panel")
    d.line(0, 0.5, 1200, 0.5, "border")
    d.line(0, 45.5, 1200, 45.5, "border")
    # one sequence, drawn twice for a seamless loop
    items, x = [], 0.0
    for sym, txt in TAPE:
        items.append((x, sym, txt))
        x += text_width(sym, "mono7", 13) + 14 + 12 + text_width(txt, "mono", 13) + 48
    seq_w = x
    d.css = (f"@keyframes run{{from{{transform:translateX(0)}}to{{transform:translateX(-{seq_w:.0f}px)}}}}"
             f".tape{{animation:run {seq_w / 45:.0f}s linear infinite}}"
             "@media (prefers-reduced-motion:reduce){.tape{animation:none}}")
    d.raw('<g class="tape">')
    for rep in (0, 1, 2):
        for ox, sym, txt in items:
            bx = 20 + ox + rep * seq_w
            d.text(bx, 28, sym, "mono7", 13, "text")
            sx = bx + text_width(sym, "mono7", 13) + 10
            tri(d, sx, 27.5, True, 9)
            d.text(sx + 16, 28, txt, "mono", 13, "up")
    d.raw("</g>")
    return d


def watchlist(s, theme):
    rows = len(WATCHLIST)
    d = Doc(1200, 92 + rows * 78 + 14, theme, "Watchlist of projects: " + "; ".join(
        f"{p['name']}: {p['desc']} {p['fig']} {p['fig_label']}" for p in WATCHLIST))
    frame(d)
    d.text(40, 46, "WATCHLIST", "display8", 26, "text", spacing=1.5)
    d.text(1160, 46, f"UPDATED {stamp()}" if s else "", "mono", 12, "faint", anchor="end")
    hy = 80
    for x, lab, anc in [(40, "SYMBOL", "start"), (160, "PROJECT", "start"), (640, "KEY FIGURE", "start"),
                        (900, "COMMITS · 52W", "start"), (1160, "12M", "end")]:
        d.text(x, hy, lab, "mono", 11.5, "faint", anchor=anc, spacing=0.8)
    d.line(40, hy + 12, 1160, hy + 12, "border")
    for i, p in enumerate(WATCHLIST):
        y = hy + 12 + i * 78
        if i:
            d.line(40, y, 1160, y, "rule")
        d.text(40, y + 36, p["sym"], "mono7", 19, "text")
        if p["live"]:
            d.circle(44, y + 55, 3.5, "up")
            d.text(53, y + 59, "LIVE", "mono7", 11, "up", spacing=0.8)
        else:
            d.text(40, y + 59, "CODE", "mono", 11, "faint", spacing=0.8)
        d.text(160, y + 34, p["name"], "sans6", 19, "text")
        d.text(160, y + 58, p["desc"], "sans", 15.5, "muted")
        d.text(640, y + 40, p["fig"], "display8", 34, "text")
        d.text(640, y + 61, p["fig_label"], "mono", 12, "muted")
        # sparkline
        sx, sw, sy, sh = 900, 190, y + 18, 42
        wk = (s or {}).get("repo_weeks", {}).get(p["repo"]) if s else None
        if wk is not None:
            wk = [sum(wk[max(0, j - 2):j + 1]) / len(wk[max(0, j - 2):j + 1]) for j in range(len(wk))]
            mx = max(wk) or 1
            pts = [(sx + j * sw / 51, sy + sh - sh * v / mx) for j, v in enumerate(wk)]
            area = f"M{sx},{sy + sh} " + " ".join(f"L{a:.1f},{b:.1f}" for a, b in pts) + f" L{sx + sw},{sy + sh} Z"
            d.raw(f'<path d="{area}" fill="{d.c("up_soft")}"/>')
            d.path("M" + " L".join(f"{a:.1f},{b:.1f}" for a, b in pts), "up", 1.6)
            tot = sum((s or {})["repo_weeks"][p["repo"]])
            d.text(1160, y + 44, fmt(tot), "mono7", 17, "text" if tot else "faint", anchor="end")
        else:
            d.line(sx, sy + sh, sx + sw, sy + sh, "faint", 1, dash="3 4")
            d.text(1160, y + 44, "–", "mono7", 17, "faint", anchor="end")
    return d


def fundamentals(s, lc, theme):
    d = Doc(1200, 330, theme, "Fundamentals: activity, problem solving and language allocation.")
    frame(d)
    d.text(40, 46, "FUNDAMENTALS", "display8", 26, "text", spacing=1.5)
    d.text(1160, 46, f"UPDATED {stamp()}" if s else "", "mono", 12, "faint", anchor="end")
    d.line(40, 64, 1160, 64, "rule")
    dash = "–"
    if s:
        pct = round(100 * s["active"] / 364)
        best = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"][max(range(7), key=lambda i: s["dow"][i])]
    cells = [
        ("CONTRIBUTIONS 12M", fmt(s["total"]) if s else dash, None),
        ("ACTIVE DAYS", fmt(s["active"]) if s else dash, f"{pct}% of days · peak {best}" if s else None),
        ("LONGEST STREAK", f"{s['longest']}d" if s else dash, f"current {s['current']}d" if s else None),
        ("COMMITS 12M", fmt(s["commits"]) if s else dash, f"+{fmt(s['private'])} private" if s and s["private"] else None),
        ("PULL REQUESTS", fmt(s["prs"]) if s else dash, None),
        ("REPOS SHIPPED TO", str(s["repos"]) if s else dash, "in the last 12 months" if s else None),
        ("LEETCODE SOLVED", fmt(lc.get("All", 0)) if lc else dash,
         f"{lc.get('Easy', 0)}E · {lc.get('Medium', 0)}M · {lc.get('Hard', 0)}H" if lc else None),
        ("STARS EARNED", fmt(s["stars"]) if s else dash, "across my repos" if s else None),
    ]
    cw = 170
    for i, (lab, val, sub) in enumerate(cells):
        x = 40 + (i % 4) * cw
        y = 100 + (i // 4) * 112
        d.text(x, y, lab, "mono", 11, "faint", spacing=0.6)
        d.text(x, y + 44, val, "display8", 40 if len(val) < 9 else 30, "text")
        if sub:
            d.text(x, y + 66, sub, "mono", 11, "muted")
    # allocation
    ax, aw = 760, 400
    d.line(ax - 40, 84, ax - 40, 300, "rule")
    d.text(ax, 100, "ALLOCATION · LANGUAGES BY CODE VOLUME", "mono", 11, "faint", spacing=0.6)
    if not s or not s["langs"]:
        d.text(ax, 140, dash, "display8", 40, "faint")
        return d
    tot = sum(v for _, v in s["langs"]) or 1
    top = s["langs"][:5]
    other = tot - sum(v for _, v in top)
    segs = top + ([("Other", other)] if other > 0 else [])
    ramp = d.t["ramp"]
    x = ax
    for i, (_, v) in enumerate(segs):
        w = aw * v / tot
        d.rect(x, 116, max(w - 2, 1), 10, fill=ramp[min(i, 5)])
        x += w
    for i, (n, v) in enumerate(segs):
        y = 156 + i * 26
        d.rect(ax, y - 9, 9, 9, fill=ramp[min(i, 5)])
        d.text(ax + 20, y, n.upper(), "mono", 12.5, "text")
        d.text(ax + aw, y, f"{100 * v / tot:.1f}%", "mono7", 12.5, "text", anchor="end")
        d.line(ax + 20 + text_width(n.upper(), "mono", 12.5) + 8, y - 4,
               ax + aw - text_width(f"{100 * v / tot:.1f}%", "mono7", 12.5) - 8, y - 4, "rule", 1, dash="1 4")
    return d


# ------------------------------------------------------------------ main
def save_all(name, fn, *args):
    for t in THEMES:
        fn(*args, t).save(OUT / f"{name}-{t}.svg")


def main():
    login = os.environ.get("GH_LOGIN", "gh0gale")
    exclude = {x.strip() for x in os.environ.get("EXCLUDE_LANGS", "Jupyter Notebook,HTML,CSS").split(",") if x.strip()}
    offline = "--offline" in sys.argv

    save_all("tape", lambda t: tape(t))

    s = lc = None
    ok = True
    if os.environ.get("MOCK_DIR"):  # local layout preview only
        m = Path(os.environ["MOCK_DIR"])
        s = analyse(json.loads((m / "gh.json").read_text()), exclude)
        lc = json.loads((m / "lc.json").read_text())
    elif not offline:
        try:
            s = analyse(fetch_github(login), exclude)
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
        save_all("watchlist", watchlist, s)
        save_all("fundamentals", fundamentals, s, lc)
    print("cards written" if (s or offline or not have) else "fetch failed, kept existing cards")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
