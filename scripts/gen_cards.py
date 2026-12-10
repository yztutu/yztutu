#!/usr/bin/env python3
"""Generate self-hosted GitHub profile cards (stats / streak / activity).

Stdlib only. Every number rendered comes from the GitHub API at run time;
a stat that cannot be fetched is omitted rather than guessed.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

USER = "yztutu"
FIRST_YEAR = 2021  # account creation year; contribution history starts here
TOKEN = os.environ.get("GITHUB_TOKEN", "")

BG = "#1a1b27"
ACCENT = "#70a5fd"
SECONDARY = "#bf91f3"
GREEN = "#38bdae"
TEXT = "#a9b1d6"
MUTED = "#565f89"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Arial, sans-serif"

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def api(url, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    req.add_header("User-Agent", "yztutu-profile-cards")
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    if data:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def try_fetch(fn, label):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - omit the stat, never invent it
        print(f"warning: could not fetch {label}: {exc}", file=sys.stderr)
        return None


# ---------------------------------------------------------------- data -----

def fetch_user():
    return api(f"https://api.github.com/users/{USER}")


def fetch_total_stars():
    total, page = 0, 1
    while True:
        repos = api(
            f"https://api.github.com/users/{USER}/repos"
            f"?per_page=100&type=owner&page={page}"
        )
        if not repos:
            break
        total += sum(r["stargazers_count"] for r in repos if not r["fork"])
        if len(repos) < 100:
            break
        page += 1
    return total


def fetch_merged_prs():
    # GraphQL, not REST search: under the Actions GITHUB_TOKEN the search
    # API returns a scope-restricted count (213 vs the real 1,165 when
    # checked 2026-12-10), while pullRequests.totalCount is accurate.
    result = api(
        "https://api.github.com/graphql",
        {
            "query": "query($login: String!) { user(login: $login) "
                     "{ pullRequests(states: MERGED) { totalCount } } }",
            "variables": {"login": USER},
        },
    )
    if result.get("errors"):
        raise RuntimeError(f"GraphQL errors: {result['errors']}")
    return result["data"]["user"]["pullRequests"]["totalCount"]


CALENDAR_QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def fetch_contributions(today):
    """Return {date: count} for every day from FIRST_YEAR to today."""
    days = {}
    now = datetime.now(timezone.utc)
    for year in range(FIRST_YEAR, today.year + 1):
        start = datetime(year, 1, 1, tzinfo=timezone.utc)
        end = min(datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc), now)
        if start > now:
            break
        result = api(
            "https://api.github.com/graphql",
            {
                "query": CALENDAR_QUERY,
                "variables": {
                    "login": USER,
                    "from": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "to": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
            },
        )
        if result.get("errors"):
            raise RuntimeError(f"GraphQL errors for {year}: {result['errors']}")
        calendar = result["data"]["user"]["contributionsCollection"][
            "contributionCalendar"
        ]
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                d = date.fromisoformat(day["date"])
                if start.date() <= d <= today:
                    days[d] = day["contributionCount"]
    if not days:
        raise RuntimeError("contribution calendar returned no days")
    return days


def streaks(days, today):
    """(current, current_start, longest, longest_start, longest_end)."""
    longest = run = 0
    longest_start = longest_end = run_start = None
    d = min(days)
    while d <= today:
        if days.get(d, 0) > 0:
            if run == 0:
                run_start = d
            run += 1
            if run > longest:
                longest, longest_start, longest_end = run, run_start, d
        else:
            run = 0
        d += timedelta(days=1)

    # Current streak: today may still be empty without breaking the streak.
    cursor = today if days.get(today, 0) > 0 else today - timedelta(days=1)
    current = 0
    current_start = None
    while days.get(cursor, 0) > 0:
        current += 1
        current_start = cursor
        cursor -= timedelta(days=1)
    return current, current_start, longest, longest_start, longest_end


# ----------------------------------------------------------------- svg -----

def fmt(n):
    return f"{n:,}"


def card_open(width, height, title):
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}" '
        f'font-family="{FONT}" role="img" aria-label="{escape(title)}">',
        f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
        f'rx="10" fill="{BG}" stroke="#2f354d"/>',
    ]


def stats_svg(rows):
    width, height = 495, 170
    out = card_open(width, height, f"{USER}'s GitHub Stats")
    out.append(
        f'<text x="25" y="38" font-size="18" font-weight="600" '
        f'fill="{ACCENT}">{escape(USER)}&#8217;s GitHub Stats</text>'
    )
    y = 70
    for glyph, label, value in rows:
        out.append(
            f'<text x="25" y="{y}" font-size="14" fill="{GREEN}">{glyph}</text>'
        )
        out.append(
            f'<text x="52" y="{y}" font-size="14" fill="{TEXT}">'
            f"{escape(label)}</text>"
        )
        out.append(
            f'<text x="{width - 25}" y="{y}" font-size="14" font-weight="600" '
            f'text-anchor="end" fill="{SECONDARY}">{escape(fmt(value))}</text>'
        )
        y += 22
    out.append("</svg>")
    return "\n".join(out) + "\n"


def _fmt_range(start, end):
    if start is None:
        return ""
    if start == end:
        return start.strftime("%b %d, %Y")
    return f"{start.strftime('%b %d, %Y')} – {end.strftime('%b %d, %Y')}"


def streak_svg(total, current, current_start, longest, longest_start,
               longest_end, today):
    width, height = 495, 170
    out = card_open(width, height, "GitHub contribution streak")
    for x in (165, 330):
        out.append(
            f'<line x1="{x}" y1="30" x2="{x}" y2="140" stroke="{MUTED}" '
            f'stroke-opacity="0.4"/>'
        )
    # Left: total contributions.
    out.append(
        f'<text x="82" y="72" font-size="26" font-weight="700" '
        f'text-anchor="middle" fill="{TEXT}">{fmt(total)}</text>'
    )
    out.append(
        f'<text x="82" y="96" font-size="13" text-anchor="middle" '
        f'fill="{ACCENT}">Total Contributions</text>'
    )
    out.append(
        f'<text x="82" y="116" font-size="11" text-anchor="middle" '
        f'fill="{MUTED}">since {FIRST_YEAR}</text>'
    )
    # Centre: current streak in a ring.
    cx, cy, r = 247, 72, 40
    out.append(
        f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="none" '
        f'stroke="{GREEN}" stroke-width="3"/>'
    )
    out.append(
        f'<text x="{cx}" y="{cy - 34}" font-size="16" '
        f'text-anchor="middle">&#128293;</text>'
    )
    out.append(
        f'<text x="{cx}" y="{cy + 10}" font-size="28" font-weight="700" '
        f'text-anchor="middle" fill="{GREEN}">{fmt(current)}</text>'
    )
    out.append(
        f'<text x="{cx}" y="136" font-size="13" font-weight="600" '
        f'text-anchor="middle" fill="{ACCENT}">Current Streak</text>'
    )
    if current_start is not None:
        out.append(
            f'<text x="{cx}" y="154" font-size="10" text-anchor="middle" '
            f'fill="{MUTED}">{escape(_fmt_range(current_start, today))}</text>'
        )
    # Right: longest streak.
    out.append(
        f'<text x="412" y="72" font-size="26" font-weight="700" '
        f'text-anchor="middle" fill="{TEXT}">{fmt(longest)}</text>'
    )
    out.append(
        f'<text x="412" y="96" font-size="13" text-anchor="middle" '
        f'fill="{ACCENT}">Longest Streak</text>'
    )
    if longest_start is not None:
        out.append(
            f'<text x="412" y="116" font-size="10" text-anchor="middle" '
            f'fill="{MUTED}">'
            f"{escape(_fmt_range(longest_start, longest_end))}</text>"
        )
    out.append("</svg>")
    return "\n".join(out) + "\n"


def activity_svg(days, today):
    width, height = 1000, 220
    series = [(today - timedelta(days=30 - i),
               days.get(today - timedelta(days=30 - i), 0))
              for i in range(31)]
    peak = max(count for _, count in series)
    total = sum(count for _, count in series)
    left, right, top, bottom = 45, width - 25, 55, height - 35
    plot_w, plot_h = right - left, bottom - top
    scale = plot_h / peak if peak else 0

    def px(i):
        return left + plot_w * i / (len(series) - 1)

    def py(count):
        return bottom - count * scale

    out = card_open(width, height, "Contribution activity, last 31 days")
    out.append(
        f'<text x="25" y="34" font-size="17" font-weight="600" '
        f'fill="{ACCENT}">Contribution Activity</text>'
    )
    out.append(
        f'<text x="{width - 25}" y="34" font-size="13" text-anchor="end" '
        f'fill="{MUTED}">last 31 days &#183; {fmt(total)} contributions</text>'
    )
    # Gridlines at 0, mid, peak.
    for value in sorted({0, peak // 2, peak}):
        y = py(value)
        out.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" '
            f'stroke="{MUTED}" stroke-opacity="0.25"/>'
        )
        out.append(
            f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" '
            f'text-anchor="end" fill="{MUTED}">{value}</text>'
        )
    points = " ".join(f"{px(i):.1f},{py(c):.1f}"
                      for i, (_, c) in enumerate(series))
    out.append(
        f'<polygon points="{left},{bottom} {points} {right},{bottom}" '
        f'fill="{SECONDARY}" fill-opacity="0.18"/>'
    )
    out.append(
        f'<polyline points="{points}" fill="none" stroke="{ACCENT}" '
        f'stroke-width="2.5" stroke-linejoin="round" '
        f'stroke-linecap="round"/>'
    )
    for i, (_, count) in enumerate(series):
        if count == peak and peak > 0:
            out.append(
                f'<circle cx="{px(i):.1f}" cy="{py(count):.1f}" r="4" '
                f'fill="{GREEN}"/>'
            )
    for i, (d, _) in enumerate(series):
        if i % 5 == 0 or i == len(series) - 1:
            anchor = "end" if i == len(series) - 1 else "middle"
            out.append(
                f'<text x="{px(i):.1f}" y="{height - 12}" font-size="11" '
                f'text-anchor="{anchor}" fill="{MUTED}">'
                f"{d.strftime('%m-%d')}</text>"
            )
    out.append("</svg>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- main -----

def main():
    today = datetime.now(timezone.utc).date()
    # Contributions drive two cards; if they cannot be fetched, fail the
    # run so the previously committed cards stay in place.
    days = fetch_contributions(today)
    total_contributions = sum(days.values())
    current, current_start, longest, longest_start, longest_end = streaks(
        days, today
    )

    user = try_fetch(fetch_user, "user profile")
    stars = try_fetch(fetch_total_stars, "total stars")
    merged = try_fetch(fetch_merged_prs, "merged PR count")

    rows = []
    if stars is not None:
        rows.append(("&#9733;", "Total Stars Earned", stars))
    rows.append(("&#128293;", "Total Contributions", total_contributions))
    if merged is not None:
        rows.append(("&#10548;", "Merged Pull Requests", merged))
    if user is not None:
        rows.append(("&#128101;", "Followers", user["followers"]))
        rows.append(("&#128230;", "Public Repositories",
                     user["public_repos"]))

    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "stats.svg").write_text(stats_svg(rows), encoding="utf-8")
    (ASSETS / "streak.svg").write_text(
        streak_svg(total_contributions, current, current_start, longest,
                   longest_start, longest_end, today),
        encoding="utf-8",
    )
    (ASSETS / "activity.svg").write_text(
        activity_svg(days, today), encoding="utf-8"
    )
    print(f"stars={stars} contributions={total_contributions} "
          f"merged_prs={merged} followers="
          f"{user['followers'] if user else None} "
          f"public_repos={user['public_repos'] if user else None} "
          f"current_streak={current} longest_streak={longest}")


if __name__ == "__main__":
    main()
