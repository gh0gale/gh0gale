"""Generates the live stats cards from real GitHub + LeetCode data.

Runs daily in GitHub Actions (.github/workflows/profile-stats.yml) and commits:
  assets/generated/signal-{dark,light}.svg     activity, consistency, streaks
  assets/generated/focus-{dark,light}.svg      languages + where commits went
  assets/generated/leetcode-{dark,light}.svg   problem-solving snapshot

Env:
  GH_TOKEN        token for the GitHub GraphQL API (STATS_TOKEN secret if set,
                  which also counts private-repo work; else the workflow token)
  GH_LOGIN        GitHub username
  LEETCODE_USER   LeetCode username (optional)
  EXCLUDE_LANGS   comma list of languages to leave out of the language card

If a source fails, the existing card is left untouched (no stale overwrite, no
invented numbers). If there is no card yet, a labelled "unavailable" card is written.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from svgkit import ROOT, Doc, text_width

OUT = Path(os.environ.get("STATS_OUT", ROOT / "assets" / "generated"))
THEMES = ("dark", "light")
UTC = dt.timezone.utc


# ---------------------------------------------------------------- fetching
def post_json(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "gh0gale-profile-stats", **headers},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def gql(query: str, variables: dict) -> dict:
    token = os.environ["GH_TOKEN"]
    res = post_json("https://api.github.com/graphql", {"query": query, "variables": variables},
                    {"Authorization": f"bearer {token}"})
    if res.get("errors"):
        raise RuntimeError(res["errors"])
    return res["data"]


MAIN_Q = """
query($login:String!, $from:DateTime!, $to:DateTime!) {
  user(login:$login) {
    createdAt
    repositories(ownerAffiliations:OWNER, isFork:false, first:100, orderBy:{field:PUSHED_AT, direction:DESC}) {
      totalCount
      nodes { name isPrivate stargazerCount
        languages(first:10, orderBy:{field:SIZE, direction:DESC}) { edges { size node { name } } } }
    }
    contributionsCollection(from:$from, to:$to) {
      totalCommitContributions totalPullRequestContributions totalIssueContributions
      totalPullRequestReviewContributions restrictedContributionsCount
      contributionCalendar { totalContributions weeks { contributionDays { date contributionCount weekday } } }
      commitContributionsByRepository(maxRepositories:25) {
        repository { name isPrivate owner { login } } contributions { totalCount } }
    }
  }
}"""

CAL_Q = """
query($login:String!, $from:DateTime!, $to:DateTime!) {
  user(login:$login) { contributionsCollection(from:$from, to:$to) {
    contributionCalendar { weeks { contributionDays { date contributionCount } } } } }
}"""


def fetch_github(login: str) -> dict:
    now = dt.datetime.now(UTC)
    start = now - dt.timedelta(days=364)
    data = gql(MAIN_Q, {"login": login, "from": start.isoformat(), "to": now.isoformat()})["user"]

    # Full daily history (year by year) for all-time streaks.
    created = dt.datetime.fromisoformat(data["createdAt"].replace("Z", "+00:00"))
    days: dict[str, int] = {}
    cur = created
    while cur < now:
        end = min(cur + dt.timedelta(days=365), now)
        cal = gql(CAL_Q, {"login": login, "from": cur.isoformat(), "to": end.isoformat()})
        for w in cal["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]:
            for d in w["contributionDays"]:
                days[d["date"]] = d["contributionCount"]
        cur = end
    data["all_days"] = days
    return data


LC_Q = """
query($u:String!) {
  allQuestionsCount { difficulty count }
  matchedUser(username:$u) {
    profile { ranking }
    submitStatsGlobal { acSubmissionNum { difficulty count } }
  }
  userContestRanking(username:$u) { rating attendedContestsCount topPercentage }
}"""


def fetch_leetcode(user: str) -> dict:
    res = post_json("https://leetcode.com/graphql", {"query": LC_Q, "variables": {"u": user}},
                    {"Referer": f"https://leetcode.com/u/{user}/"})
    if not res.get("data", {}).get("matchedUser"):
        raise RuntimeError(f"LeetCode user not found or API error: {res.get('errors')}")
    return res["data"]


# ---------------------------------------------------------------- analysis
def streaks(days: dict[str, int], today: dt.date) -> tuple[int, int]:
    longest = run = 0
    for k in sorted(days):
        run = run + 1 if days[k] > 0 else 0
        longest = max(longest, run)
    current = 0
    d = today
    if days.get(d.isoformat(), 0) == 0:  # today not over yet; count from yesterday
        d -= dt.timedelta(days=1)
    while days.get(d.isoformat(), 0) > 0:
        current += 1
        d -= dt.timedelta(days=1)
    return current, longest


def analyse_github(u: dict, login: str, exclude: set[str]) -> dict:
    cc = u["contributionsCollection"]
    weeks = cc["contributionCalendar"]["weeks"]
    flat = [d for w in weeks for d in w["contributionDays"]]
    weekly = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in weeks][-52:]
    week_starts = [w["contributionDays"][0]["date"] for w in weeks][-52:]
    dow = [0] * 7
    for d in flat:
        dow[d["weekday"]] += d["contributionCount"]
    active = sum(1 for d in flat if d["contributionCount"] > 0)
    today = dt.datetime.now(UTC).date()
    cur, longest = streaks(u["all_days"], today)

    langs: Counter = Counter()
    stars = 0
    for r in u["repositories"]["nodes"]:
        stars += r["stargazerCount"]
        for e in r["languages"]["edges"]:
            if e["node"]["name"] not in exclude:
                langs[e["node"]["name"]] += e["size"]

    repos = []
    for item in cc["commitContributionsByRepository"]:
        r = item["repository"]
        name = "private repository" if r["isPrivate"] else (
            r["name"] if r["owner"]["login"].lower() == login.lower() else f"{r['owner']['login']}/{r['name']}")
        repos.append((name, item["contributions"]["totalCount"]))
    merged: dict[str, int] = defaultdict(int)
    for n, c in repos:
        merged[n] += c
    top_repos = sorted(merged.items(), key=lambda x: -x[1])[:6]

    return {
        "total": cc["contributionCalendar"]["totalContributions"],
        "active_days": active, "days_in_window": len(flat),
        "weekly": weekly, "week_starts": week_starts, "dow": dow,
        "current_streak": cur, "longest_streak": longest,
        "commits": cc["totalCommitContributions"], "prs": cc["totalPullRequestContributions"],
        "issues": cc["totalIssueContributions"], "reviews": cc["totalPullRequestReviewContributions"],
        "private": cc["restrictedContributionsCount"],
        "repos_touched": len(merged), "public_repos": u["repositories"]["totalCount"], "stars": stars,
        "langs": langs.most_common(), "top_repos": top_repos,
    }


# ---------------------------------------------------------------- rendering
def frame(d: Doc):
    d.rect(0.5, 0.5, d.w - 1, d.h - 1, fill="surface", stroke="border", rx=14)


def heading(d: Doc, label: str, right: str | None = None):
    d.text(48, 52, label, "mono5", 13, "accent", spacing=2)
    if right:
        d.text(d.w - 48, 52, right, "mono", 12, "faint", anchor="end")


def fmt(n: int) -> str:
    return f"{n:,}"


def updated() -> str:
    return "updated " + dt.datetime.now(UTC).strftime("%d %b %Y")


def signal_card(s: dict, theme: str) -> Doc:
    d = Doc(1200, 500, theme, (
        f"GitHub activity over the last 12 months: {s['total']} contributions on {s['active_days']} active days, "
        f"longest streak {s['longest_streak']} days, commits to {s['repos_touched']} repositories."))
    frame(d)
    heading(d, "ENGINEERING SIGNAL  ·  LAST 12 MONTHS", updated())

    pct = round(100 * s["active_days"] / max(s["days_in_window"], 1))
    kpis = [
        (fmt(s["total"]), "contributions", None),
        (fmt(s["active_days"]), "active days", f"{pct}% of the year"),
        (f"{s['longest_streak']}d", "longest streak", f"current: {s['current_streak']}d"),
        (str(s["repos_touched"]), "repos committed to", f"{s['public_repos']} owned repos"),
    ]
    col = (d.w - 96) / 4
    for i, (num, lab, sub) in enumerate(kpis):
        x = 48 + i * col
        if i:
            d.line(x - 20, 84, x - 20, 168, "rule")
        d.text(x, 128, num, "display5", 42, "text")
        d.text(x, 154, lab, "sans5", 15.5, "muted")
        if sub:
            d.text(x, 174, sub, "mono", 13.5, "faint")

    # weekly bars
    gx, gy, gw, gh = 48, 214, 760, 150
    d.text(gx, gy, "contributions per week", "mono", 13.5, "faint")
    top = gy + 18
    wk = s["weekly"]
    mx = max(wk) if wk and max(wk) > 0 else 1
    bw = gw / max(len(wk), 1)
    base = top + gh
    d.line(gx, base + 0.5, gx + gw, base + 0.5, "rule")
    for i, v in enumerate(wk):
        bx = gx + i * bw + 1.5
        if v == 0:
            d.rect(bx, base - 2, bw - 3, 2, fill="rule", rx=1)
        else:
            h = max(3, gh * v / mx)
            d.rect(bx, base - h, bw - 3, h, fill="accent", rx=1.5, opacity=1 if v == mx else 0.72)
    d.text(gx + gw, top + 10, f"peak {mx}/wk", "mono", 11.5, "faint", anchor="end")
    last_m = None
    for i, ws in enumerate(s["week_starts"]):
        m = dt.date.fromisoformat(ws).strftime("%b")
        if m != last_m and i < len(wk) - 2:
            d.text(gx + i * bw + 1.5, base + 20, m, "mono", 11, "faint")
            last_m = m

    # weekday rhythm
    rx0, rw = 864, 288
    d.text(rx0, gy, "when I ship", "mono", 13.5, "faint")
    names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    order = [1, 2, 3, 4, 5, 6, 0]
    dmx = max(s["dow"]) or 1
    best = max(range(7), key=lambda i: s["dow"][i])
    for j, i in enumerate(order):
        y = top + 4 + j * 21
        hit = i == best and s["dow"][i] > 0
        d.text(rx0, y + 11, names[i], "mono5" if hit else "mono", 13, "accent" if hit else "muted")
        w = (rw - 90) * s["dow"][i] / dmx
        d.rect(rx0 + 44, y + 2, rw - 90, 11, fill="rule", rx=2)
        if w > 0:
            d.rect(rx0 + 44, y + 2, w, 11, fill="accent" if hit else "faint", rx=2)
        d.text(rx0 + rw, y + 11, fmt(s["dow"][i]), "mono", 13, "text" if hit else "muted", anchor="end")

    # footer ledger
    fy = 462
    d.line(48, fy - 30, d.w - 48, fy - 30, "rule")
    items = [("commits", s["commits"]), ("pull requests", s["prs"]), ("issues", s["issues"]),
             ("reviews", s["reviews"]), ("stars earned", s["stars"])]
    if s["private"]:
        items.append(("private contributions", s["private"]))
    x = 48
    for lab, v in items:
        d.spans(x, fy, [(fmt(v), "mono5", "text"), (f" {lab}", "mono", "muted")], size=14.5)
        x += text_width(f"{fmt(v)} {lab}", "mono", 14.5) + 34
    return d


def focus_card(s: dict, theme: str) -> Doc:
    d = Doc(1200, 330, theme, "Languages by code volume and the repositories that received the most commits.")
    frame(d)
    heading(d, "WHERE MY TIME GOES", updated())
    ramp = d.t["ramp"]

    # languages
    lx, lw = 48, 500
    d.text(lx, 96, "languages, by code volume across my repos", "mono", 13.5, "faint")
    langs = s["langs"][:6]
    total = sum(v for _, v in s["langs"]) or 1
    other = total - sum(v for _, v in langs)
    x = lx
    segs = langs + ([("Other", other)] if other > 0 else [])
    for i, (name, v) in enumerate(segs):
        w = lw * v / total
        d.rect(x, 114, max(w - 2, 1), 14, fill=ramp[min(i, len(ramp) - 1)], rx=2)
        x += w
    for i, (name, v) in enumerate(segs[:7]):
        cx = lx + (i % 2) * (lw / 2)
        cy = 168 + (i // 2) * 34
        d.rect(cx, cy - 10, 10, 10, fill=ramp[min(i, len(ramp) - 1)], rx=2)
        d.text(cx + 20, cy, name, "sans5", 15, "text")
        d.text(cx + lw / 2 - 24, cy, f"{100 * v / total:.1f}%", "mono", 13, "muted", anchor="end")

    # top repos
    rx0, rw = 640, 512
    d.line(rx0 - 40, 84, rx0 - 40, 290, "rule")
    d.text(rx0, 96, "commits by repository, last 12 months", "mono", 13.5, "faint")
    reps = s["top_repos"]
    if not reps:
        d.text(rx0, 140, "No commits recorded in this window yet.", "sans", 14, "muted")
    rmx = max((c for _, c in reps), default=1)
    for i, (name, c) in enumerate(reps):
        y = 124 + i * 34
        priv = name == "private repository"
        d.text(rx0, y + 13, name, "sans5" if not priv else "sans", 15, "faint" if priv else "text")
        barx = rx0 + 230
        bw = (rw - 230 - 56) * c / rmx
        d.rect(barx, y + 3, rw - 230 - 56, 12, fill="rule", rx=2)
        d.rect(barx, y + 3, max(bw, 2), 12, fill="accent" if i == 0 else "faint", rx=2)
        d.text(rx0 + rw, y + 13, fmt(c), "mono", 13, "muted", anchor="end")
    return d


def leetcode_card(lc: dict, user: str, theme: str) -> Doc:
    totals = {x["difficulty"]: x["count"] for x in lc["allQuestionsCount"]}
    solved = {x["difficulty"]: x["count"] for x in lc["matchedUser"]["submitStatsGlobal"]["acSubmissionNum"]}
    rank = lc["matchedUser"]["profile"]["ranking"]
    contest = lc.get("userContestRanking")
    d = Doc(1200, 220, theme, f"LeetCode: {solved.get('All', 0)} problems solved.")
    frame(d)
    heading(d, f"PROBLEM SOLVING  ·  LEETCODE / {user.upper()}", updated())
    d.text(48, 140, fmt(solved.get("All", 0)), "display5", 56, "text")
    d.text(48, 170, "problems solved", "sans5", 14, "muted")
    if rank:
        d.text(48, 190, f"global rank {fmt(rank)}", "mono", 13.5, "faint")
    bx, bw = 300, 520
    for i, (lab, key) in enumerate([("Easy", "Easy"), ("Medium", "Medium"), ("Hard", "Hard")]):
        y = 98 + i * 34
        d.text(bx, y + 11, lab, "mono", 13, "muted")
        tw = bw - 170
        d.rect(bx + 80, y + 1, tw, 12, fill="rule", rx=2)
        frac = solved.get(key, 0) / max(totals.get(key, 1), 1)
        d.rect(bx + 80, y + 1, max(tw * frac, 2), 12, fill=d.t["ramp"][i], rx=2)
        d.text(bx + bw, y + 11, f"{solved.get(key, 0)} / {totals.get(key, 0)}", "mono", 13, "text", anchor="end")
    cx = 900
    d.line(cx - 32, 84, cx - 32, 190, "rule")
    if contest and contest.get("attendedContestsCount"):
        d.text(cx, 140, f"{round(contest['rating']):,}", "display5", 42, "text")
        d.text(cx, 168, "contest rating", "sans5", 14, "muted")
        d.text(cx, 188, f"top {contest['topPercentage']}%  ·  {contest['attendedContestsCount']} contests",
               "mono", 13.5, "faint")
    else:
        share_m = solved.get("Medium", 0) + solved.get("Hard", 0)
        pct = round(100 * share_m / max(solved.get("All", 1), 1))
        d.text(cx, 140, f"{pct}%", "display5", 42, "text")
        d.text(cx, 168, "of solves are Medium or Hard", "sans5", 14, "muted")
    return d


def unavailable_card(name: str, label: str, theme: str) -> Doc:
    d = Doc(1200, 160, theme, f"{label}: data unavailable")
    frame(d)
    heading(d, label)
    d.text(48, 104, "Data unavailable right now. This card refreshes on the next scheduled run.", "sans", 15, "muted")
    return d


def write(name: str, builder, *args):
    for theme in THEMES:
        builder(*args, theme).save(OUT / f"{name}-{theme}.svg")


def ensure_placeholder(name: str, label: str):
    if not (OUT / f"{name}-dark.svg").exists():
        for theme in THEMES:
            unavailable_card(name, label, theme).save(OUT / f"{name}-{theme}.svg")


# ---------------------------------------------------------------- main
def main():
    login = os.environ.get("GH_LOGIN", "gh0gale")
    lc_user = os.environ.get("LEETCODE_USER", "")
    exclude = {x.strip() for x in os.environ.get("EXCLUDE_LANGS", "Jupyter Notebook,HTML,CSS").split(",") if x.strip()}
    ok = True

    if "--mock" in sys.argv:  # local preview only; never committed
        gh, lc = json.loads((Path(os.environ["MOCK_DIR"]) / "mock.json").read_text()), None
        s = analyse_github(gh, login, exclude)
        write("signal", signal_card, s)
        write("focus", focus_card, s)
        lc = json.loads((Path(os.environ["MOCK_DIR"]) / "mock_lc.json").read_text())
        write("leetcode", leetcode_card, lc, "gh0gale")
        return

    try:
        s = analyse_github(fetch_github(login), login, exclude)
        write("signal", signal_card, s)
        write("focus", focus_card, s)
        print("github cards updated")
    except Exception as e:  # keep the previous cards rather than publish bad numbers
        ok = False
        print("github fetch failed:", e, file=sys.stderr)
        ensure_placeholder("signal", "ENGINEERING SIGNAL")
        ensure_placeholder("focus", "WHERE MY TIME GOES")

    if lc_user:
        try:
            write("leetcode", leetcode_card, fetch_leetcode(lc_user), lc_user)
            print("leetcode card updated")
        except Exception as e:
            print("leetcode fetch failed:", e, file=sys.stderr)
            ensure_placeholder("leetcode", "PROBLEM SOLVING")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
