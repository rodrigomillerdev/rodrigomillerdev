"""Generates the analytics cards of the profile README (assets/stats/*.svg).

Runs daily in GitHub Actions with the workflow's GITHUB_TOKEN (public data only).
Stdlib only, so the workflow needs no install step.

Jupyter notebooks are measured by the text of their cells, not by their outputs:
embedded images in outputs would otherwise make "Jupyter Notebook" look like 80 %+
of everything.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import urllib.request
from html import escape
from pathlib import Path

USER = os.environ.get("STATS_USER", "rodrigomillerdev")
TOKEN = os.environ["GITHUB_TOKEN"]
OUT = Path(__file__).resolve().parents[1] / "assets" / "stats"

ACCENT = "#00E676"
LANG_COLORS = {
    "TypeScript": "#3178C6", "Python": "#3FC1A5", "Jupyter Notebook": "#F37726",
    "JavaScript": "#F1E05A", "CSS": "#8C5CD6", "HTML": "#E34C26", "Shell": "#89E051",
    "PowerShell": "#5391FE", "Batchfile": "#C1F12E", "PHP": "#777BB4", "Vue": "#41B883",
}
OTHER = "#6E7681"
TOP_LANGS = 5
HEATMAP_MIN_ACTIVE_DAYS = 30

# ojevision is the public showcase of a project whose source is in a private repository,
# which the workflow token cannot read. File sizes in bytes, measured on 2026-12-29.
PRIVATE_SOURCE = {
    "ojevision": {"JavaScript": 423500, "CSS": 80377, "HTML": 24081},
}


# --------------------------------------------------------------------------- data
def api(path: str, raw: bool = False):
    req = urllib.request.Request(
        path if path.startswith("http") else f"https://api.github.com/{path}",
        headers={"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json",
                 "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    return body if raw else json.loads(body)


def graphql(query: str, **variables):
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "User-Agent": "profile-stats"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(r.read())
    if "errors" in out:
        raise RuntimeError(out["errors"])
    return out["data"]


def notebook_text_bytes(repo: str, branch: str) -> int:
    """Size of the cells' source (code + markdown) of every .ipynb in the repo."""
    tree = api(f"repos/{USER}/{repo}/git/trees/{branch}?recursive=1")["tree"]
    total = 0
    for item in tree:
        if item["type"] != "blob" or not item["path"].endswith(".ipynb"):
            continue
        blob = api(f"repos/{USER}/{repo}/git/blobs/{item['sha']}")
        nb = json.loads(base64.b64decode(blob["content"]))
        for cell in nb.get("cells", []):
            src = cell.get("source", "")
            total += len("".join(src) if isinstance(src, list) else src)
    return total


def collect():
    repos = [r for r in api(f"users/{USER}/repos?per_page=100&type=owner")
             if not r["fork"] and not r["archived"] and r["name"] != USER]
    per_repo = []
    for r in repos:
        langs = api(f"repos/{USER}/{r['name']}/languages")
        if "Jupyter Notebook" in langs:
            langs["Jupyter Notebook"] = notebook_text_bytes(r["name"], r["default_branch"])
        langs = {k: v for k, v in langs.items() if v > 0} or dict(PRIVATE_SOURCE.get(r["name"], {}))
        per_repo.append({"name": r["name"], "langs": langs, "pushed": r["pushed_at"],
                         "stars": r["stargazers_count"], "desc": r["description"] or "",
                         "lang": r["language"] or ""})

    try:
        cal = graphql(
            """query($login: String!) { user(login: $login) {
             createdAt
             contributionsCollection { contributionCalendar { totalContributions
               weeks { contributionDays { date contributionCount } } } } } }""",
        login=USER,
        )["user"]
    except Exception as exc:  # the card still renders without the calendar
        print("contribution calendar unavailable:", exc)
        today = dt.date.today()
        days = [{"date": (today - dt.timedelta(days=364 - i)).isoformat(), "contributionCount": 0} for i in range(365)]
        return per_repo, days, api(f"users/{USER}")["created_at"], False
    days = [d for w in cal["contributionsCollection"]["contributionCalendar"]["weeks"]
            for d in w["contributionDays"]]
    return per_repo, days, cal["createdAt"], True


# --------------------------------------------------------------------------- helpers
def fmt_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024 or unit == "MB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} MB"


def streaks(days):
    longest = cur = 0
    for d in days:
        cur = cur + 1 if d["contributionCount"] > 0 else 0
        longest = max(longest, cur)
    # current streak: ignore today if it has no contributions yet
    current = 0
    for d in reversed(days[:-1] if days and days[-1]["contributionCount"] == 0 else days):
        if d["contributionCount"] == 0:
            break
        current += 1
    return current, longest


STYLE = f"""
<style>
  .t  {{ font: 600 15px 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; fill: #E6EDF3; }}
  .k  {{ font: 400 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #8B949E; letter-spacing: .06em; }}
  .v  {{ font: 600 26px 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; fill: #E6EDF3; }}
  .s  {{ font: 400 12px 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; fill: #8B949E; }}
  .l  {{ font: 500 13px 'Segoe UI', Ubuntu, 'Helvetica Neue', sans-serif; fill: #C9D1D9; }}
  .m  {{ font: 400 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; fill: #8B949E; }}
  .card {{ fill: #0D1117; stroke: #30363D; }}
  .rule {{ stroke: #30363D; }}
  .track {{ fill: #21262D; }}
  .c0 {{ fill: #161B22; }}
  .a  {{ fill: {ACCENT}; }}
  @media (prefers-color-scheme: light) {{
    .t, .v {{ fill: #1F2328; }} .l {{ fill: #31363C; }} .k, .s, .m {{ fill: #59636E; }}
    .card {{ fill: #FFFFFF; stroke: #D1D9E0; }} .rule {{ stroke: #D1D9E0; }}
    .track {{ fill: #EFF2F5; }} .c0 {{ fill: #EFF2F5; }} .a {{ fill: #00A152; }}
  }}
  .fade {{ opacity: 0; animation: in .6s ease-out forwards; }}
  @keyframes in {{ to {{ opacity: 1; }} }}
  @media (prefers-reduced-motion: reduce) {{ .fade {{ animation: none; opacity: 1; }} }}
</style>"""


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>{STYLE}'
            f'<rect class="card" x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="12"/>{body}</svg>')


# --------------------------------------------------------------------------- cards
def overview_card(per_repo, days, created_at, has_calendar=True):
    W, H = 900, 300
    total = sum(d["contributionCount"] for d in days)
    active = sum(1 for d in days if d["contributionCount"] > 0)
    current, longest = streaks(days)
    langs = {k for r in per_repo for k in r["langs"]}
    since = dt.date.fromisoformat(created_at[:10])
    today = dt.date.fromisoformat(days[-1]["date"])

    code = sum(sum(r["langs"].values()) for r in per_repo)
    kpis = [
        ("CONTRIBUTIONS", f"{total:,}".replace(",", ".") if has_calendar else "—", "last 12 months"),
        ("PUBLIC REPOS", f"{len(per_repo)}", "original work, no forks"),
        ("LANGUAGES", f"{len(langs)}", "across all repositories"),
        ("CODE", fmt_bytes(code), "public and private source"),
    ]
    if active >= HEATMAP_MIN_ACTIVE_DAYS:
        kpis[2] = ("STREAK", f"{current} d", f"longest {longest} d")
    b = [f'<text class="t" x="28" y="40">GitHub activity</text>',
         f'<text class="k" x="{W - 28}" y="40" text-anchor="end">{f"UPDATED {today:%d %b %Y}".upper()}</text>',
         f'<line class="rule" x1="28" x2="{W - 28}" y1="58" y2="58"/>']
    colw = (W - 56) / len(kpis)
    for i, (k, v, s) in enumerate(kpis):
        x = 28 + i * colw
        b.append(f'<g class="fade" style="animation-delay:{i * 80}ms">'
                 f'<rect class="a" x="{x:.0f}" y="76" width="3" height="54" rx="1.5"/>'
                 f'<text class="k" x="{x + 14:.0f}" y="88">{k}</text>'
                 f'<text class="v" x="{x + 14:.0f}" y="116">{v}</text>'
                 f'<text class="s" x="{x + 14:.0f}" y="132">{escape(s)}</text></g>')

    if active >= HEATMAP_MIN_ACTIVE_DAYS:
        b += heatmap(days, W)
    else:
        b += projects(per_repo, W)
    b.append(f'<text class="m" x="28" y="{H - 22}">on GitHub since {since:%b %Y}</text>')
    return svg(W, H, "".join(b), f"GitHub activity of {USER}: {total} contributions in the last 12 months")


def projects(per_repo, W):
    """Most recently updated repositories, used while the contribution calendar is still sparse."""
    b = [f'<text class="k" x="28" y="168">RECENT PROJECTS</text>']
    recent = sorted(per_repo, key=lambda r: r["pushed"], reverse=True)[:3]
    for i, r in enumerate(recent):
        y = 196 + i * 26
        when = dt.date.fromisoformat(r["pushed"][:10])
        lang = r["lang"] or (max(r["langs"], key=r["langs"].get) if r["langs"] else "")
        desc = r["desc"] if len(r["desc"]) <= 74 else r["desc"][:73].rstrip(" ,.:;") + "…"
        b.append(f'<g class="fade" style="animation-delay:{300 + i * 80}ms">'
                 f'<circle cx="34" cy="{y - 4}" r="4.5" fill="{LANG_COLORS.get(lang, OTHER)}"/>'
                 f'<text class="l" x="48" y="{y}">{escape(r["name"])}</text>'
                 f'<text class="s" x="250" y="{y}">{escape(desc)}</text>'
                 f'<text class="m" x="{W - 28}" y="{y}" text-anchor="end">{when:%d %b %Y}</text></g>')
    return b


def heatmap(days, W):
    """Contribution heatmap (53 weeks x 7 days), 5 levels of the accent."""
    b = []
    cell, gap = 11, 3
    x0, y0 = 28 + 26, 162
    peak = max((d["contributionCount"] for d in days), default=0) or 1
    first = dt.date.fromisoformat(days[0]["date"])
    lead = (first.weekday() + 1) % 7  # GitHub weeks start on Sunday
    last_month = None
    for i, d in enumerate(days):
        k = i + lead
        col, row = divmod(k, 7)
        x, y = x0 + col * (cell + gap), y0 + row * (cell + gap)
        c = d["contributionCount"]
        if c == 0:
            b.append(f'<rect class="c0" x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5"/>')
        else:
            level = 0.25 + 0.75 * min(1, (c / peak) ** 0.6)
            b.append(f'<rect class="a" x="{x}" y="{y}" width="{cell}" height="{cell}" rx="2.5" '
                     f'fill-opacity="{level:.2f}"><title>{c} on {d["date"]}</title></rect>')
        date = dt.date.fromisoformat(d["date"])
        if date.day <= 7 and row == 0 and date.month != last_month:
            last_month = date.month
            b.append(f'<text class="m" x="{x}" y="{y0 - 8}">{date:%b}</text>')
    for row, name in ((1, "Mon"), (3, "Wed"), (5, "Fri")):
        b.append(f'<text class="m" x="28" y="{y0 + row * (cell + gap) + 9}">{name}</text>')
    # legend
    lx = W - 28 - 5 * (cell + gap) - 70
    ly = y0 + 7 * (cell + gap) + 12
    b.append(f'<text class="m" x="{lx - 8}" y="{ly + 9}" text-anchor="end">less</text>')
    for j, o in enumerate((0, .25, .5, .75, 1)):
        cls = "c0" if o == 0 else "a"
        op = "" if o == 0 else f' fill-opacity="{o}"'
        b.append(f'<rect class="{cls}" x="{lx + j * (cell + gap)}" y="{ly}" width="{cell}" height="{cell}" rx="2.5"{op}/>')
    b.append(f'<text class="m" x="{lx + 5 * (cell + gap) + 4}" y="{ly + 9}">more</text>')
    return b


def languages_card(per_repo):
    W = 900
    totals: dict[str, int] = {}
    for r in per_repo:
        for k, v in r["langs"].items():
            totals[k] = totals.get(k, 0) + v
    grand = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: -kv[1])
    top = ranked[:TOP_LANGS]
    rest = sum(v for _, v in ranked[TOP_LANGS:])
    rows = top + ([("Other", rest)] if rest else [])
    color = lambda name: LANG_COLORS.get(name, OTHER) if name != "Other" else OTHER

    repos = sorted([r for r in per_repo if r["langs"]], key=lambda r: -sum(r["langs"].values()))
    H = max(300, 120 + 34 * len(rows) + 44, 144 + 50 * len(repos) + 44)
    b = [f'<text class="t" x="28" y="40">Languages</text>',
         f'<text class="k" x="{W - 28}" y="40" text-anchor="end">{fmt_bytes(grand).upper()} OF CODE · {len(per_repo)} REPOS</text>',
         f'<line class="rule" x1="28" x2="{W - 28}" y1="58" y2="58"/>']

    # 100 % stacked bar with 2px gaps between segments
    bx, bw, by = 28, W - 56, 76
    x = bx
    for i, (name, v) in enumerate(rows):
        w = max(bw * v / grand - 2, 1.5)
        b.append(f'<rect x="{x:.1f}" y="{by}" width="{w:.1f}" height="10" rx="3" fill="{color(name)}">'
                 f'<title>{escape(name)} {v / grand:.1%}</title></rect>')
        x += w + 2

    # left: ranking with share bars
    ly = 120
    for i, (name, v) in enumerate(rows):
        y = ly + i * 34
        share = v / grand
        b.append(f'<g class="fade" style="animation-delay:{i * 60}ms">'
                 f'<circle cx="34" cy="{y - 4}" r="5" fill="{color(name)}"/>'
                 f'<text class="l" x="48" y="{y}">{escape(name)}</text>'
                 f'<text class="m" x="402" y="{y}" text-anchor="end">{share:.1%}</text>'
                 f'<rect class="track" x="48" y="{y + 8}" width="354" height="4" rx="2"/>'
                 f'<rect x="48" y="{y + 8}" width="{max(354 * share, 2):.1f}" height="4" rx="2" fill="{color(name)}"/></g>')

    # right: composition per repository
    rx, rw = 470, W - 28 - 470
    b.append(f'<line class="rule" x1="{rx - 24}" x2="{rx - 24}" y1="112" y2="{H - 46}"/>')
    b.append(f'<text class="k" x="{rx}" y="{ly - 4}">BY REPOSITORY</text>')
    for i, r in enumerate(repos):
        y = ly + 24 + i * 50
        size = sum(r["langs"].values())
        main = max(r["langs"].items(), key=lambda kv: kv[1])[0]
        b.append(f'<g class="fade" style="animation-delay:{200 + i * 80}ms">'
                 f'<text class="l" x="{rx}" y="{y}">{escape(r["name"])}</text>'
                 f'<text class="m" x="{rx + rw}" y="{y}" text-anchor="end">{fmt_bytes(size)} · {escape(main)}</text>')
        x = rx
        for name, v in sorted(r["langs"].items(), key=lambda kv: -kv[1]):
            w = rw * v / size - 2
            if w < 1:
                continue
            nm = name if name in dict(top) else "Other"
            b.append(f'<rect x="{x:.1f}" y="{y + 10}" width="{w:.1f}" height="8" rx="2" fill="{color(nm)}">'
                     f'<title>{escape(name)} {v / size:.1%}</title></rect>')
            x += w + 2
        b.append("</g>")

    b.append(f'<text class="m" x="28" y="{H - 22}">Bytes from GitHub Linguist · Jupyter without outputs · '
             f'ojevision: private source, by file size</text>')
    return svg(W, H, "".join(b), "Languages used across projects")


def main():
    per_repo, days, created, has_calendar = collect()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "overview.svg").write_text(overview_card(per_repo, days, created, has_calendar), encoding="utf-8")
    (OUT / "languages.svg").write_text(languages_card(per_repo), encoding="utf-8")
    print("cards written to", OUT)


if __name__ == "__main__":
    main()
