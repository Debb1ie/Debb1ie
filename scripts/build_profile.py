"""Render every SVG card in assets/ for the Debb1ie profile README.

    python scripts/build_profile.py            # all cards
    python scripts/build_profile.py dynamic    # only the cards that use live GitHub data

Standard library only. Live data comes from the GitHub GraphQL API using the
GH_TOKEN environment variable (falls back to `gh auth token` locally). Use a
token that belongs to Debb1ie so private contributions are counted.
"""
import base64, datetime as dt, html, json, math, os, pathlib, random, re, subprocess, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
SRC = ASSETS / "src"
LOGIN = "Debb1ie"

# --------------------------------------------------------------------------- design tokens (dev.ie palette)
BG = "#0A0A0E"
CARD = "#101016"
CARD2 = "#15151C"
LINE = "rgba(245,243,239,0.10)"
LINE2 = "rgba(245,243,239,0.18)"
TEXT = "#F5F3EF"
DIM = "#9C99A8"
FAINT = "#65637A"
VIOLET = "#8B5CF6"
CYAN = "#2DE0FF"
ORANGE = "#FF8A3D"
SANS = "Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
DISPLAY = "'Space Grotesk', Inter, -apple-system, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"

esc = lambda s: html.escape(str(s), quote=True)


def b64(path, mime):
    return f"data:{mime};base64," + base64.b64encode(pathlib.Path(path).read_bytes()).decode()


def write(name, svg):
    (ASSETS / name).write_text(svg, encoding="utf-8")
    print(f"  {name:<28} {len(svg) / 1024:6.1f} KB")


def svg_doc(w, h, body, defs="", style="", title=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{esc(title)}">'
            f'<title>{esc(title)}</title><defs>{defs}<style>{style}</style></defs>{body}</svg>')


def card_bg(w, h, r=22, glow=VIOLET, glow2=CYAN, uid="c"):
    """Rounded dark card with a soft corner glow and hairline border."""
    return (f'<linearGradient id="{uid}bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#15141C"/><stop offset="1" stop-color="#0B0B10"/></linearGradient>'
            f'<radialGradient id="{uid}g1" cx="0.08" cy="0" r="0.7"><stop offset="0" stop-color="{glow}" stop-opacity="0.22"/><stop offset="1" stop-color="{glow}" stop-opacity="0"/></radialGradient>'
            f'<radialGradient id="{uid}g2" cx="1" cy="1" r="0.6"><stop offset="0" stop-color="{glow2}" stop-opacity="0.12"/><stop offset="1" stop-color="{glow2}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="{uid}clip"><rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r}"/></clipPath>',
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r}" fill="url(#{uid}bg)"/>'
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r}" fill="url(#{uid}g1)"/>'
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r}" fill="url(#{uid}g2)"/>'
            f'<rect x="1" y="1" width="{w - 2}" height="{h - 2}" rx="{r}" fill="none" stroke="{LINE2}"/>')


def eyebrow(x, y, label, w=None, anchor="start"):
    out = f'<text x="{x}" y="{y}" font-family="{MONO}" font-size="12" letter-spacing="2.4" fill="{DIM}" text-anchor="{anchor}">{esc(label.upper())}</text>'
    if w:
        tw = len(label) * 9.6 + 18
        out += f'<line x1="{x + tw}" y1="{y - 4}" x2="{x + w}" y2="{y - 4}" stroke="{LINE}"/>'
    return out


def chip(x, y, label, size=13, pad=14, h=30, fill="rgba(245,243,239,0.04)", stroke=LINE2, color=TEXT, font=SANS, cw=7.1):
    w = len(label) * cw * size / 13 + pad * 2
    return (f'<rect x="{x}" y="{y}" width="{w:.1f}" height="{h}" rx="{h / 2}" fill="{fill}" stroke="{stroke}"/>'
            f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + size * 0.36:.1f}" font-family="{font}" font-size="{size}" fill="{color}" text-anchor="middle">{esc(label)}</text>'), w


def chips_row(x, y, labels, maxw, gap=8, **kw):
    out, cx, cy = "", x, y
    h = kw.get("h", 30)
    for lab in labels:
        s, w = chip(0, 0, lab, **kw)
        if cx + w > x + maxw:
            cx, cy = x, cy + h + gap
        s, w = chip(cx, cy, lab, **kw)
        out += s
        cx += w + gap
    return out, cy + h


def logo_mark(cx, cy, s=1.0, glow=False):
    """The dev.ie three-node mark."""
    f = 'filter="url(#glow)"' if glow else ""
    return (f'<g transform="translate({cx} {cy}) scale({s}) translate(-13 -13)" {f}>'
            f'<path d="M13 7.6L6.6 17M13 7.6L19.4 17M7.6 19H18.4" stroke="{DIM}" stroke-width="1.2"/>'
            f'<circle cx="13" cy="5" r="2.6" fill="{TEXT}"/><circle cx="5" cy="19" r="2.6" fill="{DIM}"/><circle cx="21" cy="19" r="2.6" fill="{FAINT}"/></g>')


# --------------------------------------------------------------------------- GitHub data
def token():
    t = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if t:
        return t
    return subprocess.run(["gh", "auth", "token"], capture_output=True, text=True).stdout.strip()


def gql(query, **variables):
    req = urllib.request.Request("https://api.github.com/graphql",
                                 data=json.dumps({"query": query, "variables": variables}).encode(),
                                 headers={"Authorization": f"bearer {TOKEN}", "User-Agent": "debb1ie-profile-builder"})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = json.loads(r.read())
    if "errors" in out:
        raise RuntimeError(out["errors"])
    return out["data"]


def fetch_stats():
    u = gql("""query($l:String!){user(login:$l){name createdAt followers{totalCount}
        repositories(ownerAffiliations:OWNER, privacy:PUBLIC){totalCount}
        repositoriesContributedTo(includeUserRepositories:false, contributionTypes:[COMMIT,PULL_REQUEST,REPOSITORY]){totalCount}
        contributionsCollection{contributionYears totalCommitContributions restrictedContributionsCount
          totalPullRequestContributions totalPullRequestReviewContributions totalIssueContributions totalRepositoryContributions
          contributionCalendar{totalContributions weeks{contributionDays{date contributionCount}}}}}}""", l=LOGIN)["user"]
    # stars across owned public repos, languages across owned public non-fork repos
    stars, langs, after = 0, {}, None
    while True:
        page = gql("""query($l:String!,$a:String){user(login:$l){repositories(ownerAffiliations:OWNER, privacy:PUBLIC, first:100, after:$a){
            pageInfo{hasNextPage endCursor} nodes{stargazerCount isFork languages(first:8, orderBy:{field:SIZE,direction:DESC}){edges{size node{name color}}}}}}}""",
                   l=LOGIN, a=after)["user"]["repositories"]
        for n in page["nodes"]:
            if not n["isFork"]:
                stars += n["stargazerCount"]
                for e in n["languages"]["edges"]:
                    k = e["node"]["name"]
                    langs.setdefault(k, [0, e["node"]["color"] or DIM])[0] += e["size"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]
    # all-time contributions, one aliased query over every contribution year
    years = u["contributionsCollection"]["contributionYears"]
    parts = " ".join(f'y{y}:contributionsCollection(from:"{y}-01-01T00:00:00Z", to:"{y}-12-31T23:59:59Z"){{contributionCalendar{{totalContributions}}}}' for y in years)
    per_year = gql(f'query($l:String!){{user(login:$l){{{parts}}}}}', l=LOGIN)["user"]
    all_time = sum(v["contributionCalendar"]["totalContributions"] for v in per_year.values())
    years_tot = sorted((int(k[1:]), v["contributionCalendar"]["totalContributions"]) for k, v in per_year.items())
    cc = u["contributionsCollection"]

    days = [(d["date"], d["contributionCount"]) for w in u["contributionsCollection"]["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    return dict(
        name=u["name"], created=u["createdAt"][:10], followers=u["followers"]["totalCount"],
        repos=u["repositories"]["totalCount"], contributed=u["repositoriesContributedTo"]["totalCount"], stars=stars,
        year_total=u["contributionsCollection"]["contributionCalendar"]["totalContributions"],
        all_time=all_time, days=days, per_year=years_tot,
        mix=dict(commits=cc["totalCommitContributions"], prs=cc["totalPullRequestContributions"], reviews=cc["totalPullRequestReviewContributions"],
                 issues=cc["totalIssueContributions"], repos=cc["totalRepositoryContributions"], private=cc["restrictedContributionsCount"]),
        langs=sorted(((k, v[0], v[1]) for k, v in langs.items()), key=lambda t: -t[1]),
        generated=dt.datetime.now(dt.timezone.utc).strftime("%b %d, %Y · %H:%M UTC"),
    )


def streaks(days):
    longest = run = 0
    for _, c in days:
        run = run + 1 if c else 0
        longest = max(longest, run)
    cur = 0
    seq = [c for _, c in days]
    if seq and seq[-1] == 0:  # today not counted yet: streak may still be alive from yesterday
        seq = seq[:-1]
    for c in reversed(seq):
        if not c:
            break
        cur += 1
    return cur, longest


def monthly(days, n=12):
    m = {}
    for d, c in days:
        m[d[:7]] = m.get(d[:7], 0) + c
    keys = sorted(m)[-n:]
    return [(dt.date(int(k[:4]), int(k[5:]), 1).strftime("%b"), m[k]) for k in keys]


def uptime(created):
    a = dt.date.fromisoformat(created)
    b = dt.date.today()
    y = b.year - a.year - ((b.month, b.day) < (a.month, a.day))
    m = (b.month - a.month - (b.day < a.day)) % 12
    anchor = dt.date(a.year + y + (a.month + m - 1) // 12, (a.month + m - 1) % 12 + 1, 1)
    d = (b - anchor.replace(day=min(a.day, 28))).days
    return f"{y} years, {m} months, {d} days"


# --------------------------------------------------------------------------- 1. HEADER (glass isometric scene)
def iso(tx, ty, s=1.0):
    """Lay a flat card onto the isometric floor: x runs up-right, y runs down-right."""
    return f"matrix({0.866 * s:.4f} {-0.5 * s:.4f} {0.866 * s:.4f} {0.5 * s:.4f} {tx} {ty})"


def glass_card(w, h, inner, uid, layers=2):
    out = ""
    for k in range(layers, 0, -1):  # stacked slabs underneath for thickness
        out += f'<rect x="{k * 7}" y="{k * 7}" width="{w}" height="{h}" rx="18" fill="rgba(160,170,200,{0.05 + 0.02 * (layers - k)})" stroke="rgba(245,243,239,0.10)"/>'
    out += (f'<rect width="{w}" height="{h}" rx="18" fill="url(#glassFill)" stroke="url(#glassEdge)" stroke-width="1.4"/>'
            f'<rect width="{w}" height="{h}" rx="18" fill="url(#glassSheen)"/>')
    return out + inner


def build_header(S):
    W, H = 1200, 620
    langs = S["langs"][:4]
    ltotal = sum(v for _, v, _ in S["langs"]) or 1
    months = monthly(S["days"])
    mmax = max(c for _, c in months) or 1
    cur, longest = streaks(S["days"])
    avatar = b64(SRC / "avatar.jpg", "image/jpeg")

    defs = (
        f'<linearGradient id="hbg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#121219"/><stop offset="0.55" stop-color="#0A0A0E"/><stop offset="1" stop-color="#0D0E14"/></linearGradient>'
        '<linearGradient id="beam" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#C8CCE0" stop-opacity="0"/><stop offset="0.5" stop-color="#C8CCE0" stop-opacity="0.07"/><stop offset="1" stop-color="#C8CCE0" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="glassFill" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#E8ECF8" stop-opacity="0.20"/><stop offset="1" stop-color="#9AA3C0" stop-opacity="0.07"/></linearGradient>'
        '<linearGradient id="glassEdge" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity="0.45"/><stop offset="0.5" stop-color="#FFFFFF" stop-opacity="0.10"/><stop offset="1" stop-color="#8B5CF6" stop-opacity="0.45"/></linearGradient>'
        '<linearGradient id="glassSheen" x1="0" y1="0" x2="0.6" y2="1"><stop offset="0" stop-color="#FFFFFF" stop-opacity="0.16"/><stop offset="0.35" stop-color="#FFFFFF" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="barA" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}"/><stop offset="1" stop-color="#7DB5FF"/></linearGradient>'
        f'<linearGradient id="barB" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stop-color="{VIOLET}" stop-opacity="0.55"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0.95"/></linearGradient>'
        f'<radialGradient id="nodeGlow"><stop offset="0" stop-color="#DDE6FF" stop-opacity="0.9"/><stop offset="0.45" stop-color="#9DB4FF" stop-opacity="0.35"/><stop offset="1" stop-color="#9DB4FF" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="wire1" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{CYAN}" stop-opacity="0.15"/><stop offset="1" stop-color="{CYAN}" stop-opacity="0.9"/></linearGradient>'
        f'<linearGradient id="wire2" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{VIOLET}" stop-opacity="0.9"/><stop offset="1" stop-color="{VIOLET}" stop-opacity="0.15"/></linearGradient>'
        '<filter id="glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '<filter id="shadow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="14"/></filter>'
        f'<clipPath id="hclip"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="26"/></clipPath>'
        '<clipPath id="avclip"><circle cx="40" cy="40" r="40"/></clipPath>'
        '<clipPath id="pavclip"><circle cx="26" cy="26" r="26"/></clipPath>'
    )
    style = ("@keyframes float{0%,100%{transform:translateY(0)}50%{transform:translateY(-7px)}}"
             "@keyframes pulse{0%,100%{opacity:.75}50%{opacity:1}}"
             "@keyframes dash{to{stroke-dashoffset:-40}}"
             ".f1{animation:float 6s ease-in-out infinite}.f2{animation:float 7s ease-in-out -2s infinite}"
             ".f3{animation:float 6.5s ease-in-out -4s infinite}.f4{animation:float 7.5s ease-in-out -1s infinite}"
             ".pulse{animation:pulse 3.2s ease-in-out infinite}.wire{stroke-dasharray:6 8;animation:dash 3s linear infinite}"
             "@media (prefers-reduced-motion:reduce){.f1,.f2,.f3,.f4,.pulse,.wire{animation:none}}")

    b = f'<g clip-path="url(#hclip)"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="26" fill="url(#hbg)"/>'
    # diagonal light beams + faint floor grid
    b += '<path d="M640 -40 L900 -40 L420 700 L160 700 Z" fill="url(#beam)"/><path d="M980 -40 L1120 -40 L760 700 L620 700 Z" fill="url(#beam)" opacity="0.7"/>'
    grid = "".join(f'<line x1="{-200 + k * 48}" y1="0" x2="{-200 + k * 48 + 620 * 1.732}" y2="620" />' for k in range(0, 34))
    grid += "".join(f'<line x1="{-200 + k * 48}" y1="620" x2="{-200 + k * 48 + 620 * 1.732}" y2="0" />' for k in range(-10, 30))
    b += f'<g stroke="rgba(245,243,239,0.035)" stroke-width="1">{grid}</g>'

    # ---------- left: identity
    b += (f'<g transform="translate(64 66)"><circle cx="40" cy="40" r="44" fill="none" stroke="{LINE2}"/>'
          f'<image href="{avatar}" width="80" height="80" clip-path="url(#avclip)" preserveAspectRatio="xMidYMid slice"/></g>')
    b += f'<text x="168" y="98" font-family="{MONO}" font-size="12.5" letter-spacing="2.6" fill="{DIM}">AI ENGINEER</text>'
    b += f'<text x="168" y="118" font-family="{MONO}" font-size="12.5" letter-spacing="2.6" fill="{DIM}">AGENTIC SOFTWARE ENGINEER</text>'
    b += (f'<text font-family="{DISPLAY}" font-weight="700" font-size="54" letter-spacing="-1.6" fill="{TEXT}">'
          f'<tspan x="62" y="216">Precious Grace</tspan><tspan x="62" y="276">Deborah Manucom</tspan></text>')
    b += f'<text x="64" y="314" font-family="{MONO}" font-size="15" fill="{DIM}">debby@manucom:~$ <tspan fill="{TEXT}">building agents that cite their sources</tspan></text>'
    rows, _ = chips_row(62, 344, ["Agentic SWE @ Amihan", "Claude Certified Architect — Pro", "IEEE Xplore author",
                                  "President, DEVCON Manila", "DOST-SEI Scholar"], 520, h=34, size=14)
    b += rows
    b += (f'<text x="64" y="560" font-family="{MONO}" font-size="12" fill="{FAINT}">Manila, PH · UTC+8</text>'
          f'<text x="560" y="560" font-family="{MONO}" font-size="12" fill="{FAINT}" text-anchor="end">refreshed {esc(S["generated"])}</text>')

    # ---------- right: isometric scene
    cx, cy = 880, 318
    SC = 0.8
    PLACE = {"a": (590, 200, 260, 166), "b": (880, 205, 250, 166), "c": (612, 455, 230, 160), "d": (868, 445, 262, 170)}
    centre = lambda tx, ty, w, h: (tx + 0.866 * SC * (w + h) / 2, ty + 0.5 * SC * (h - w) / 2)
    wires = [(centre(*PLACE[k]), g) for k, g in (("a", "wire1"), ("b", "wire2"), ("c", "wire1"), ("d", "wire2"))]
    for (x, y), g in wires:
        b += f'<path class="wire" d="M{cx} {cy} L{x} {y}" stroke="url(#{g})" stroke-width="1.6" fill="none" filter="url(#glow)"/>'
    b += (f'<ellipse cx="{cx}" cy="{cy + 6}" rx="80" ry="40" fill="#000" opacity="0.5" filter="url(#shadow)"/>'
          f'<circle class="pulse" cx="{cx}" cy="{cy}" r="78" fill="url(#nodeGlow)"/>'
          f'<circle cx="{cx}" cy="{cy}" r="50" fill="rgba(20,22,32,0.85)" stroke="url(#glassEdge)" stroke-width="1.5"/>'
          f'<circle cx="{cx}" cy="{cy}" r="34" fill="#E9EEFF" opacity="0.95"/>'
          f'<g transform="translate({cx} {cy}) scale(1.75) translate(-13 -12)"><path d="M13 7.6L6.6 17M13 7.6L19.4 17M7.6 19H18.4" stroke="#3a3d52" stroke-width="1.3"/>'
          f'<circle cx="13" cy="5" r="2.7" fill="#0A0A0E"/><circle cx="5" cy="19" r="2.7" fill="#3a3d52"/><circle cx="21" cy="19" r="2.7" fill="#6b6f8a"/></g>')

    # card A: Repositories / languages
    inner = (f'<text x="20" y="34" font-family="{DISPLAY}" font-weight="600" font-size="19" fill="{TEXT}">Repositories</text>'
             f'<text x="20" y="54" font-family="{MONO}" font-size="10.5" fill="{DIM}">{S["repos"]} public · by language</text>')
    for k, (name, size, color) in enumerate(langs):
        y = 74 + k * 22
        pct = size / ltotal
        inner += (f'<rect x="20" y="{y}" width="170" height="7" rx="3.5" fill="rgba(245,243,239,0.08)"/>'
                  f'<rect x="20" y="{y}" width="{max(8, 170 * pct / (langs[0][1] / ltotal)):.1f}" height="7" rx="3.5" fill="{color}"/>'
                  f'<text x="198" y="{y + 7}" font-family="{MONO}" font-size="10" fill="{DIM}">{esc(name)} {pct * 100:.0f}%</text>')
    b += f'<g class="f1"><g transform="{iso(*PLACE["a"][:2], SC)}">{glass_card(260, 166, inner, "a")}</g></g>'

    # card B: Profile
    inner = (f'<text x="20" y="34" font-family="{DISPLAY}" font-weight="600" font-size="19" fill="{TEXT}">Profile</text>'
             f'<g transform="translate(20 50)"><image href="{avatar}" width="52" height="52" clip-path="url(#pavclip)"/></g>'
             f'<text x="84" y="70" font-family="{SANS}" font-weight="600" font-size="13" fill="{TEXT}">@{LOGIN}</text>'
             f'<text x="84" y="88" font-family="{MONO}" font-size="10" fill="{DIM}">Manila · UTC+8</text>'
             f'<text x="20" y="128" font-family="{MONO}" font-size="10.5" fill="{DIM}">followers <tspan fill="{TEXT}">{S["followers"]}</tspan>   stars <tspan fill="{TEXT}">{S["stars"]}</tspan></text>'
             f'<text x="20" y="148" font-family="{MONO}" font-size="10.5" fill="{DIM}">on GitHub since <tspan fill="{TEXT}">{dt.date.fromisoformat(S["created"]).strftime("%b %Y")}</tspan></text>')
    b += f'<g class="f2"><g transform="{iso(*PLACE["b"][:2], SC)}">{glass_card(250, 166, inner, "b")}</g></g>'

    # card C: Contributions (streaks)
    inner = (f'<text x="20" y="34" font-family="{DISPLAY}" font-weight="600" font-size="19" fill="{TEXT}">Contributions</text>'
             f'<text x="20" y="84" font-family="{DISPLAY}" font-weight="700" font-size="38" fill="{TEXT}">{S["year_total"]:,}</text>'
             f'<text x="20" y="104" font-family="{MONO}" font-size="10.5" fill="{DIM}">in the last year</text>'
             f'<text x="20" y="136" font-family="{MONO}" font-size="10.5" fill="{DIM}">streak <tspan fill="{CYAN}">{cur}d</tspan> · best <tspan fill="{CYAN}">{longest}d</tspan></text>')
    b += f'<g class="f3"><g transform="{iso(*PLACE["c"][:2], SC)}">{glass_card(230, 160, inner, "c")}</g></g>'

    # card D: Analytics (monthly bars)
    inner = (f'<text x="20" y="34" font-family="{DISPLAY}" font-weight="600" font-size="19" fill="{TEXT}">Analytics</text>'
             f'<text x="250" y="34" font-family="{MONO}" font-size="10" fill="{DIM}" text-anchor="end">last 12 months</text>')
    for k, (mon, c) in enumerate(months):
        bh = 4 + 92 * c / mmax
        x = 22 + k * 19
        inner += (f'<rect x="{x}" y="{142 - bh:.1f}" width="12" height="{bh:.1f}" rx="4" fill="url(#barB)"/>'
                  f'<text x="{x + 6}" y="158" font-family="{MONO}" font-size="7.5" fill="{FAINT}" text-anchor="middle">{mon[0]}</text>')
    b += f'<g class="f4"><g transform="{iso(*PLACE["d"][:2], SC)}">{glass_card(262, 170, inner, "d")}</g></g>'

    b += f'</g><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="26" fill="none" stroke="{LINE2}"/>'
    write("header.svg", svg_doc(W, H, b, defs, style, "Precious Grace Deborah Manucom — AI Engineer and Agentic Software Engineer"))


# --------------------------------------------------------------------------- 2. NEOFETCH card
def build_neofetch(S):
    W = 1200
    portrait = (SRC / "portrait.txt").read_text(encoding="utf-8").rstrip("\n").split("\n")
    FS, LH = 10.4, 11.2
    CW = FS * 0.6
    cur, longest = streaks(S["days"])
    H = max(int(len(portrait) * LH) + 100, 620)

    def kv(key, val, key_color=ORANGE):
        return (key, val, key_color)

    lines = [
        ("head", "debby@manucom"),
        kv("Role", "AI Engineer · Agentic Software Engineer"),
        kv("Host", "Amihan Global Strategies Phils. Inc."),
        kv("Kernel", "Claude Certified Architect — Professional"),
        kv("Uptime", uptime(S["created"]) + " on GitHub"),
        kv("Shell", "President @ DEVCON Manila"),
        kv("Research", "HydroCast · IEEE Xplore (ICBDA 2026)"),
        kv("Education", "BS Computer Science, PUP · DOST-SEI"),
        ("gap",),
        kv("Languages.Programming", "Python, TypeScript, PHP, Rust"),
        kv("Languages.AI", "Claude API, LangGraph, PyTorch, GNNs"),
        kv("Languages.Real", "English, Filipino"),
        kv("Side.Quests", "hackathons, game jams, tech writing"),
        ("gap",),
        ("head", "Contact"),
        kv("Email", "deborahgrace0118@gmail.com"),
        kv("Portfolio", "prec1ous-manucom.vercel.app"),
        kv("LinkedIn", "in/precious-grace-deborah-manucom"),
        ("gap",),
        ("head", "GitHub Stats"),
        ("stats", [("Repos", f'{S["repos"]}', f'{{Contributed: {S["contributed"]}}}'), ("Stars", f'{S["stars"]}', "")]),
        ("stats", [("Contributions", f'{S["year_total"]:,}', "(last year)"), ("Followers", f'{S["followers"]}', "")]),
        ("stats", [("All-time", f'{S["all_time"]:,}', ""), ("Streak", f"{cur}d", f"(best {longest}d)")]),
    ]

    defs, frame = card_bg(W, H, uid="n")
    b = frame
    # window chrome
    b += ''.join(f'<circle cx="{30 + k * 18}" cy="28" r="5.5" fill="{c}"/>' for k, c in enumerate(["#FF5F57", "#FEBC2E", "#28C840"]))
    b += f'<text x="{W / 2}" y="32" font-family="{MONO}" font-size="12" fill="{FAINT}" text-anchor="middle">~/neofetch — debby@manucom</text>'
    b += f'<line x1="1" y1="52" x2="{W - 1}" y2="52" stroke="{LINE}"/>'

    # portrait (ASCII), coloured with a vertical violet → cyan gradient
    defs += (f'<linearGradient id="asc" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#C9B8FF"/>'
             f'<stop offset="0.5" stop-color="#E9E6F5"/><stop offset="1" stop-color="{CYAN}"/></linearGradient>')
    px, py = 40, 84
    txt = "".join(f'<text x="{px}" y="{py + i * LH:.1f}">{esc(r).replace(" ", chr(160))}</text>' for i, r in enumerate(portrait))
    b += f'<g font-family="{MONO}" font-size="{FS}" fill="url(#asc)">{txt}</g>'

    # info column with dotted leaders
    x0, x1 = 470, W - 44
    y, step = 88, 22.6
    fs = 15
    cw = fs * 0.6
    info = ""
    for item in lines:
        kind = item[0]
        if kind == "gap":
            y += step * 0.55
            continue
        if kind == "head":
            label = item[1]
            info += f'<text x="{x0}" y="{y}" font-size="{fs}" fill="{TEXT}" font-weight="600">{esc(label)} <tspan fill="{FAINT}" font-weight="400">{"—" * int((x1 - x0 - (len(label) + 1) * cw) / cw)}</tspan></text>'
        elif kind == "stats":
            segs = []
            for k, (key, val, extra) in enumerate(item[1]):
                segs.append((key, val, extra))
            (k1, v1, e1), (k2, v2, e2) = segs
            left = f". {k1}: "
            left_val = f"{v1}" + (f" {e1}" if e1 else "")
            right = f" | {k2}: "
            right_val = f"{v2}" + (f" {e2}" if e2 else "")
            mid = (x0 + x1) / 2 + 40
            dots_l = max(2, int((mid - x0 - (len(left) + len(left_val)) * cw) / cw))
            dots_r = max(2, int((x1 - mid - (len(right) + len(right_val)) * cw) / cw))
            info += (f'<text x="{x0}" y="{y}" font-size="{fs}" xml:space="preserve">'
                     f'<tspan fill="{FAINT}">. </tspan><tspan fill="{ORANGE}">{esc(k1)}</tspan><tspan fill="{FAINT}">:{"." * dots_l} </tspan>'
                     f'<tspan fill="#9FDCFF">{esc(v1)}</tspan>{f" <tspan fill={chr(34)}{DIM}{chr(34)}>{esc(e1)}</tspan>" if e1 else ""}'
                     f'<tspan fill="{FAINT}"> | </tspan><tspan fill="{ORANGE}">{esc(k2)}</tspan><tspan fill="{FAINT}">:{"." * dots_r} </tspan>'
                     f'<tspan fill="#9FDCFF">{esc(v2)}</tspan>{f" <tspan fill={chr(34)}{DIM}{chr(34)}>{esc(e2)}</tspan>" if e2 else ""}</text>')
        else:
            key, val, kc = item
            dots = max(2, int((x1 - x0 - (len(key) + len(val) + 5) * cw) / cw))
            info += (f'<text x="{x0}" y="{y}" font-size="{fs}">'
                     f'<tspan fill="{FAINT}">. </tspan><tspan fill="{kc}">{esc(key)}</tspan>'
                     f'<tspan fill="{FAINT}">:{"." * dots} </tspan><tspan fill="#9FDCFF">{esc(val)}</tspan></text>')
        y += step
    b += f'<g font-family="{MONO}">{info}</g>'
    # colour blocks, like neofetch
    palette = ["#0A0A0E", "#FF5F57", "#28C840", "#FEBC2E", "#5B8CFF", VIOLET, CYAN, TEXT]
    b += "".join(f'<rect x="{x0 + k * 30}" y="{y + 2}" width="30" height="16" fill="{c}"/>' for k, c in enumerate(palette))
    write("neofetch.svg", svg_doc(W, H, b, defs, "", "neofetch-style card: ASCII portrait of Debby and her GitHub stats"))


# --------------------------------------------------------------------------- 3. CONTRIBUTION CITY
def build_city(S):
    W, H = 1200, 700
    days = S["days"][-365:]
    counts = [c for _, c in days]
    nz = sorted(c for c in counts if c)
    q = lambda f: nz[min(len(nz) - 1, int(len(nz) * f))] if nz else 1
    q1, q2, q3, q4 = q(.25), q(.5), q(.75), q(.95)
    level = lambda c: 0 if not c else 1 if c < q1 else 2 if c < q2 else 3 if c < q3 else 4 if c < q4 else 5
    cmax = max(counts) or 1
    busiest = max(days, key=lambda t: t[1])
    active = sum(1 for c in counts if c)
    cur, longest = streaks(S["days"])

    # (top, left face, right face) per level: violet → cyan
    PAL = [("#1A1A26", "#121219", "#16161F"),
           ("#3B3478", "#1F1B45", "#2A2560"),
           ("#5A4BC4", "#2C2470", "#3E3496"),
           ("#7A63F2", "#3A2C9A", "#5241C4"),
           ("#5FA8FF", "#22408F", "#2F5BC0"),
           ("#5CF0FF", "#1D5E8C", "#2A86B8")]
    a, bb = 14.2, 7.1          # isometric step per cell along x / y
    X0, Y0 = 170, 236
    gap = 0.14
    first = dt.date.fromisoformat(days[0][0])
    off = (first.weekday() + 1) % 7  # Sunday-first rows like GitHub

    def P(i, j, z=0.0):
        return (X0 + (i - j) * a, Y0 + (i + j) * bb - z)

    rnd = random.Random(2026)
    defs = (f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0E0E18"/><stop offset="1" stop-color="#07070B"/></linearGradient>'
            f'<radialGradient id="moonGlow"><stop offset="0" stop-color="#E8EEFF" stop-opacity="0.35"/><stop offset="1" stop-color="#E8EEFF" stop-opacity="0"/></radialGradient>'
            f'<pattern id="cgrid" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="rgba(245,243,239,0.035)"/></pattern>'
            f'<clipPath id="cityclip"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="24"/></clipPath>')
    style = ("@keyframes tw{0%,100%{opacity:.25}50%{opacity:1}}"
             "@keyframes flick{0%,92%,100%{opacity:1}95%{opacity:.25}}"
             ".st{animation:tw 3.4s ease-in-out infinite}.fl{animation:flick 5s steps(1) infinite}"
             "@media (prefers-reduced-motion:reduce){.st,.fl{animation:none}}")
    b = f'<g clip-path="url(#cityclip)"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="24" fill="url(#sky)"/><rect width="{W}" height="{H}" fill="url(#cgrid)"/>'
    # stars + moon
    for _ in range(46):
        x, y = rnd.uniform(560, W - 40), rnd.uniform(110, 300)
        b += f'<circle class="st" cx="{x:.0f}" cy="{y:.0f}" r="{rnd.choice([0.8, 1, 1.3])}" fill="#E8EEFF" style="animation-delay:{rnd.uniform(0, 3.4):.2f}s"/>'
    b += (f'<circle cx="1070" cy="150" r="70" fill="url(#moonGlow)"/><circle cx="1070" cy="150" r="24" fill="#F2F4FF"/>'
          f'<circle cx="1081" cy="141" r="21" fill="#0D0D17"/>')
    # header
    b += (f'<text x="40" y="56" font-family="{MONO}" font-weight="700" font-size="24" fill="{TEXT}"><tspan fill="{CYAN}">~/</tspan>contribution-city</text>'
          f'<line x1="40" y1="74" x2="{W - 40}" y2="74" stroke="{LINE}"/><line x1="40" y1="74" x2="200" y2="74" stroke="{CYAN}" stroke-width="2"/>'
          f'<text x="{W - 40}" y="56" font-family="{MONO}" font-size="14" fill="{FAINT}" text-anchor="end">// live</text>'
          f'<text x="40" y="112" font-family="{MONO}" font-size="17" fill="{DIM}"><tspan fill="#28C840">$</tspan> render-city --last 365d <tspan fill="{FAINT}"># one building per day</tspan></text>')

    # ground slab
    gi0, gj0, gi1, gj1 = -0.4, -0.4, 53.4, 7.4
    g = [P(gi0, gj0), P(gi1, gj0), P(gi1, gj1), P(gi0, gj1)]
    gd = [P(gi1, gj0), P(gi1, gj1), (P(gi1, gj1)[0], P(gi1, gj1)[1] + 10), (P(gi1, gj0)[0], P(gi1, gj0)[1] + 10)]
    gl = [P(gi0, gj1), P(gi1, gj1), (P(gi1, gj1)[0], P(gi1, gj1)[1] + 10), (P(gi0, gj1)[0], P(gi0, gj1)[1] + 10)]
    pts = lambda ps: " ".join(f"{x:.1f},{y:.1f}" for x, y in ps)
    b += f'<polygon points="{pts(gl)}" fill="#0E0E15"/><polygon points="{pts(gd)}" fill="#13131C"/><polygon points="{pts(g)}" fill="#15151F" stroke="rgba(245,243,239,0.06)"/>'

    cells = []
    for n, (d, c) in enumerate(days):
        k = n + off
        cells.append((k // 7, k % 7, c, d))
    cells.sort(key=lambda t: (t[0] + t[1], t[0]))
    for i, j, c, d in cells:
        lv = level(c)
        top, lf, rf = PAL[lv]
        i0, j0, i1, j1 = i + gap, j + gap, i + 1 - gap, j + 1 - gap
        if not c:
            b += f'<polygon points="{pts([P(i0, j0), P(i1, j0), P(i1, j1), P(i0, j1)])}" fill="{top}"/>'
            continue
        h = 8 + 112 * math.sqrt(c / cmax)
        T, R, B, L = P(i0, j0, h), P(i1, j0, h), P(i1, j1, h), P(i0, j1, h)
        Rb, Bb, Lb = P(i1, j0), P(i1, j1), P(i0, j1)
        g = (f'<polygon points="{pts([L, B, Bb, Lb])}" fill="{lf}"/>'
             f'<polygon points="{pts([B, R, Rb, Bb])}" fill="{rf}"/>'
             f'<polygon points="{pts([T, R, B, L])}" fill="{top}"/>')
        # windows: two columns per face, one row every 9px
        floors = int((h - 6) // 9)
        lit, dark = [], []
        for face, (sx, sy, ex, ey) in (("l", (*Lb, *Bb)), ("r", (*Bb, *Rb))):
            for f in range(floors):
                for u in (0.22, 0.6):
                    du = 0.2
                    x_a, y_a = sx + (ex - sx) * u, sy + (ey - sy) * u - 6 - f * 9
                    dx, dy = (ex - sx) * du, (ey - sy) * du
                    seg = f"M{x_a:.1f} {y_a:.1f}l{dx:.1f} {dy:.1f}v-4.2l{-dx:.1f} {-dy:.1f}z"
                    (lit if rnd.random() < 0.3 + 0.1 * lv else dark).append(seg)
        if lit:
            cls = ' class="fl"' if rnd.random() < 0.08 else ""
            g += f'<path{cls} d="{"".join(lit)}" fill="#C9F7FF" opacity="0.9" style="animation-delay:{rnd.uniform(0, 5):.1f}s"/>'
        if dark:
            g += f'<path d="{"".join(dark)}" fill="#0B0B14" opacity="0.55"/>'
        b += f'<g><title>{d}: {c} contributions</title>{g}</g>'

    # stats + legend
    bd = dt.date.fromisoformat(busiest[0]).strftime("%b %d").replace(" 0", " ")
    sx = W - 44
    b += (f'<g font-family="{MONO}" font-size="16" text-anchor="end">'
          f'<text x="{sx}" y="360" fill="{DIM}"><tspan fill="{CYAN}" font-weight="700">{sum(counts):,}</tspan> contributions · last 365 days</text>'
          f'<text x="{sx}" y="388" fill="{DIM}">busiest day <tspan fill="{TEXT}" font-weight="700">{bd}</tspan> · {busiest[1]}</text>'
          f'<text x="{sx}" y="416" fill="{DIM}">{active} active days · streak {cur}d · best {longest}d</text></g>')
    ly = H - 34
    b += f'<text x="40" y="{ly}" font-family="{MONO}" font-size="13" fill="{FAINT}">quiet</text>'
    b += "".join(f'<rect x="{96 + k * 20}" y="{ly - 12}" width="14" height="14" rx="2" fill="{PAL[k][0]}"/>' for k in range(6))
    b += f'<text x="{96 + 6 * 20 + 6}" y="{ly}" font-family="{MONO}" font-size="13" fill="{FAINT}">skyscraper</text>'
    b += f'<text x="{W - 40}" y="{ly}" font-family="{MONO}" font-size="12" fill="{FAINT}" text-anchor="end">updated {esc(S["generated"])}</text>'
    b += f'</g><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="24" fill="none" stroke="{LINE2}"/>'
    write("city.svg", svg_doc(W, H, b, defs, style, f"Contribution city: {sum(counts):,} contributions in the last 365 days, one building per day"))


# --------------------------------------------------------------------------- 4. ANALYTICS (charts)
def bar_up(x, y, w, h, r=4):
    """Vertical bar anchored to the baseline at y + h, rounded only at its data end."""
    r = min(r, w / 2, h)
    return f'M{x:.1f},{y + h:.1f}V{y + r:.1f}Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f}H{x + w - r:.1f}Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f}V{y + h:.1f}Z'


def bar_right(x, y, w, h, r=4):
    """Horizontal bar anchored at x, rounded only at its data end."""
    r = min(r, h / 2, w)
    return f'M{x:.1f},{y:.1f}H{x + w - r:.1f}Q{x + w:.1f},{y:.1f} {x + w:.1f},{y + r:.1f}V{y + h - r:.1f}Q{x + w:.1f},{y + h:.1f} {x + w - r:.1f},{y + h:.1f}H{x:.1f}Z'


def nice_step(vmax, ticks=3):
    raw = vmax / ticks
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def panel(x, y, w, h, label, note=""):
    out = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="rgba(245,243,239,0.025)" stroke="{LINE}"/>'
           f'<text x="{x + 22}" y="{y + 32}" font-family="{MONO}" font-size="11.5" letter-spacing="1.8" fill="{DIM}">{esc(label.upper())}</text>')
    if note:
        out += f'<text x="{x + w - 22}" y="{y + 32}" font-family="{MONO}" font-size="11" fill="{FAINT}" text-anchor="end">{esc(note)}</text>'
    return out


def build_analytics(S):
    W, H = 1200, 760
    defs, frame = card_bg(W, H, uid="an", glow=VIOLET, glow2=CYAN)
    b = frame
    days = S["days"]
    total = S["year_total"]
    active = sum(1 for _, c in days if c)
    cur, longest = streaks(days)
    mix = S["mix"]

    b += (f'<text x="40" y="52" font-family="{MONO}" font-weight="700" font-size="20" fill="{CYAN}">~/<tspan fill="{TEXT}">analytics</tspan></text>'
          f'<text x="{W - 40}" y="52" font-family="{MONO}" font-size="12" fill="{FAINT}" text-anchor="end">last 365 days · updated {esc(S["generated"])}</text>')

    # KPI tiles: one headline number each
    tiles = [("Contributions", f"{total:,}", f"{S['all_time']:,} all-time"),
             ("Public commits", f"{mix['commits']:,}", f"{mix['prs']:,} pull requests"),
             ("Private", f"{mix['private']:,}", "work & private repos"),
             ("Active days", f"{active}", f"{round(100 * active / max(len(days), 1))}% of the year"),
             ("Best streak", f"{longest}d", f"current {cur}d")]
    tw, gap, ty = (W - 80 - 4 * 14) / 5, 14, 76
    for i, (lab, val, sub) in enumerate(tiles):
        x = 40 + i * (tw + gap)
        b += (f'<rect x="{x:.1f}" y="{ty}" width="{tw:.1f}" height="100" rx="16" fill="rgba(245,243,239,0.03)" stroke="{LINE2}"/>'
              f'<text x="{x + 20:.1f}" y="{ty + 30}" font-family="{MONO}" font-size="11" letter-spacing="1.6" fill="{FAINT}">{esc(lab.upper())}</text>'
              f'<text x="{x + 20:.1f}" y="{ty + 68}" font-family="{DISPLAY}" font-weight="700" font-size="34" fill="{TEXT}">{esc(val)}</text>'
              f'<text x="{x + 20:.1f}" y="{ty + 88}" font-family="{MONO}" font-size="11" fill="{DIM}">{esc(sub)}</text>')

    # contributions by month (vertical bars, one hue)
    months = monthly(days)
    px, py, pw, ph = 40, 196, 740, 260
    b += panel(px, py, pw, ph, "Contributions by month")
    vmax = max(c for _, c in months) or 1
    step = nice_step(vmax)
    top = step * math.ceil(vmax / step)
    gx0, gx1, gy0, gy1 = px + 62, px + pw - 22, py + 56, py + ph - 40
    for k in range(0, int(top / step) + 1):
        v = k * step
        yy = gy1 - (gy1 - gy0) * v / top
        b += (f'<line x1="{gx0}" y1="{yy:.1f}" x2="{gx1}" y2="{yy:.1f}" stroke="{LINE if k else LINE2}"/>'
              f'<text x="{gx0 - 10}" y="{yy + 4:.1f}" font-family="{MONO}" font-size="10.5" fill="{FAINT}" text-anchor="end">{int(v):,}</text>')
    slot = (gx1 - gx0) / len(months)
    bw = slot * 0.58
    peak = max(range(len(months)), key=lambda i: months[i][1])
    for i, (m, c) in enumerate(months):
        x = gx0 + i * slot + (slot - bw) / 2
        hgt = (gy1 - gy0) * c / top
        if c:
            b += f'<path d="{bar_up(x, gy1 - hgt, bw, hgt)}" fill="{VIOLET}"/>'
        b += f'<text x="{x + bw / 2:.1f}" y="{gy1 + 20}" font-family="{MONO}" font-size="11" fill="{DIM}" text-anchor="middle">{m}</text>'
        if i in (peak, len(months) - 1):
            b += f'<text x="{x + bw / 2:.1f}" y="{gy1 - hgt - 8:.1f}" font-family="{MONO}" font-size="11.5" font-weight="700" fill="{TEXT}" text-anchor="middle">{c:,}</text>'

    # by weekday (horizontal bars, every value labelled: the image has no table view)
    wx, wy, ww, wh = 800, 196, 360, 260
    names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    wd = [0] * 7
    for d, c in days:
        wd[dt.date.fromisoformat(d).weekday()] += c
    busiest = max(range(7), key=lambda i: wd[i])
    b += panel(wx, wy, ww, wh, "By weekday", f"busiest: {names[busiest]}")
    bx0, bx1 = wx + 62, wx + ww - 70
    rowh = (wh - 64) / 7
    for i, c in enumerate(wd):
        yy = wy + 52 + i * rowh
        bl = (bx1 - bx0) * c / (max(wd) or 1)
        b += f'<text x="{wx + 22}" y="{yy + rowh / 2 + 4:.1f}" font-family="{MONO}" font-size="11.5" fill="{DIM}">{names[i]}</text>'
        if c:
            b += f'<path d="{bar_right(bx0, yy + 6, bl, rowh - 12)}" fill="{CYAN}"/>'
        b += f'<text x="{bx0 + bl + 8:.1f}" y="{yy + rowh / 2 + 4:.1f}" font-family="{MONO}" font-size="11.5" fill="{TEXT}">{c:,}</text>'

    # languages (named rows; GitHub's language colour marks identity, never alone)
    lx, ly, lw, lh = 40, 476, 360, 244
    b += panel(lx, ly, lw, lh, "Languages", "public repos · by size")
    ltot = sum(v for _, v, _ in S["langs"]) or 1
    top6 = S["langs"][:6]
    lmax = top6[0][1] if top6 else 1
    for i, (name, v, color) in enumerate(top6):
        yy = ly + 56 + i * 30
        pct = 100 * v / ltot
        b += (f'<text x="{lx + 22}" y="{yy + 14}" font-family="{SANS}" font-size="13" fill="{TEXT}">{esc(name)}</text>'
              f'<path d="{bar_right(lx + 150, yy + 4, max(3, 130 * v / lmax), 12)}" fill="{color}"/>'
              f'<text x="{lx + lw - 22}" y="{yy + 14}" font-family="{MONO}" font-size="11.5" fill="{DIM}" text-anchor="end">{pct:.1f}%</text>')

    # year over year
    yx, yy0, yw, yh = 420, 476, 360, 244
    b += panel(yx, yy0, yw, yh, "Year over year")
    per = S["per_year"]
    ymax = max((c for _, c in per), default=1) or 1
    gx0, gx1, gt, gb = yx + 30, yx + yw - 30, yy0 + 70, yy0 + yh - 40
    slot = (gx1 - gx0) / max(len(per), 1)
    bw = min(48, slot * 0.5)
    b += f'<line x1="{gx0}" y1="{gb}" x2="{gx1}" y2="{gb}" stroke="{LINE2}"/>'
    for i, (yr, c) in enumerate(per):
        x = gx0 + i * slot + (slot - bw) / 2
        hgt = (gb - gt) * c / ymax
        if c:
            b += f'<path d="{bar_up(x, gb - hgt, bw, hgt)}" fill="{VIOLET}"/>'
        b += (f'<text x="{x + bw / 2:.1f}" y="{gb - hgt - 8:.1f}" font-family="{MONO}" font-size="11.5" font-weight="700" fill="{TEXT}" text-anchor="middle">{c:,}</text>'
              f'<text x="{x + bw / 2:.1f}" y="{gb + 20}" font-family="{MONO}" font-size="11" fill="{DIM}" text-anchor="middle">{yr}</text>')

    # what the activity is made of
    mx, my, mw, mh = 800, 476, 360, 244
    b += panel(mx, my, mw, mh, "Contribution mix")
    parts = [("Private repos", mix["private"]), ("Public commits", mix["commits"]), ("New repos", mix["repos"]),
             ("Pull requests", mix["prs"]), ("Issues", mix["issues"]), ("Code reviews", mix["reviews"])]
    rest = total - sum(v for _, v in parts)
    if rest > 0:
        parts.append(("Other", rest))
    parts = [p for p in parts if p[1]][:6]
    pmax = max((v for _, v in parts), default=1) or 1
    for i, (name, v) in enumerate(parts):
        yy = my + 56 + i * 30
        b += (f'<text x="{mx + 22}" y="{yy + 14}" font-family="{SANS}" font-size="13" fill="{TEXT}">{esc(name)}</text>'
              f'<path d="{bar_right(mx + 140, yy + 4, max(3, 130 * v / pmax), 12)}" fill="{CYAN}"/>'
              f'<text x="{mx + mw - 22}" y="{yy + 14}" font-family="{MONO}" font-size="11.5" fill="{DIM}" text-anchor="end">{v:,}</text>')

    title = (f"GitHub analytics, last 365 days: {total:,} contributions ({mix['private']:,} in private repos, {mix['commits']:,} public commits, "
             f"{mix['prs']:,} pull requests), {active} active days, best streak {longest} days. Busiest month "
             f"{months[peak][0]} ({months[peak][1]:,}); busiest weekday {names[busiest]}. "
             f"Top languages: {', '.join(n for n, _, _ in top6)}. Per year: {', '.join(f'{y} {c:,}' for y, c in per)}.")
    write("analytics.svg", svg_doc(W, H, b, defs, "", title))


# --------------------------------------------------------------------------- static cards
def build_title(name, label):
    W, H = 1200, 64
    b = eyebrow(4, 40, label) + f'<line x1="{len(label) * 9.7 + 26}" y1="36" x2="{W - 4}" y2="36" stroke="{LINE2}"/>'
    write(f"title-{name}.svg", svg_doc(W, H, b, "", "", label))


def build_button(name, label, icon_path, accent=False):
    w = int(len(label) * 8.6 + 76)
    H = 48
    fill = TEXT if accent else "#121219"
    color = BG if accent else TEXT
    b = (f'<rect x="1" y="1" width="{w - 2}" height="{H - 2}" rx="23" fill="{fill}" stroke="{LINE2}"/>'
         f'<g transform="translate(22 14) scale(0.8333)" fill="none" stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{icon_path}</g>'
         f'<text x="52" y="30" font-family="{SANS}" font-weight="600" font-size="15" fill="{color}">{esc(label)}</text>')
    write(f"btn-{name}.svg", svg_doc(w, H, b, "", "", label))


PROJECTS = [
    ("hydrosentinel", "HydroSentinel", "AI AGENT · META GLOBAL AI HACKATHON 2026",
     "Verifiable flood early-warning agent: every figure in a briefing is checked against the tool result it cites.",
     ["Python", "TypeScript", "Meta Model API", "SAM 3.1"], "hydrosentinel-plum.vercel.app"),
    ("pactpop", "PactPop", "AI OPS · PAYPAL AI HACKATHON",
     "AI agents + PayPal for freelancers and agencies — agreements, scope changes and payments on one record.",
     ["Next.js 16", "PostgreSQL", "Drizzle", "PayPal APIs"], "pact-pop.vercel.app"),
    ("lens", "Lens", "VISION AI PWA · NEW",
     "Point the camera, get a cited answer. Works offline with on-device OCR, and on smartwatches.",
     ["Groq", "Claude Vision", "Tavily", "PWA"], "lens-pied-five.vercel.app"),
    ("ventie", "Ventie", "AI GOVERNANCE",
     "Control plane that turns scattered model settings, prompts and agent permissions into one audited source of truth.",
     ["TypeScript", "CLI", "SDK", "CI gates"], "ventie.vercel.app"),
    ("pinkbooth", "Pink Booth", "PWA · NEW",
     "A cute pink photobooth: live filters, strips, frames and stickers — photos never leave the device.",
     ["JavaScript", "Canvas", "PWA"], "debb1ie.github.io/pink-booth"),
    ("claude-foundations-reviewer", "Claude Certified Exams Reviewer", "AI · EDTECH",
     "Practice exams for Claude Architect Foundations, Developer and Professional — timed mode and sourced explanations.",
     ["Next.js", "Vercel", "Anthropic API"], "claude-foundations-reviewer.vercel.app"),
]


def wrap(text, width_chars):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width_chars:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + ([cur] if cur else [])


def build_projects():
    W, H = 590, 560
    for slug, name, tag, desc, stack, url in PROJECTS:
        defs, frame = card_bg(W, H, uid="p")
        shot = b64(SRC / "shots" / f"{slug}.jpg", "image/jpeg")
        defs += ('<linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0.55" stop-color="#0E0E14" stop-opacity="0"/>'
                 '<stop offset="1" stop-color="#0E0E14" stop-opacity="1"/></linearGradient>'
                 f'<clipPath id="shotclip"><rect x="14" y="14" width="{W - 28}" height="{(W - 28) * 0.625:.0f}" rx="14"/></clipPath>')
        sh = (W - 28) * 0.625
        b = frame + (f'<g clip-path="url(#shotclip)"><image href="{shot}" x="14" y="14" width="{W - 28}" height="{sh:.0f}" preserveAspectRatio="xMidYMin slice"/>'
                     f'<rect x="14" y="14" width="{W - 28}" height="{sh:.0f}" fill="url(#fade)"/></g>'
                     f'<rect x="14" y="14" width="{W - 28}" height="{sh:.0f}" rx="14" fill="none" stroke="{LINE}"/>')
        y = sh + 52
        b += f'<text x="30" y="{y}" font-family="{MONO}" font-size="11.5" letter-spacing="1.6" fill="{DIM}">{esc(tag)}</text>'
        b += f'<text x="30" y="{y + 36}" font-family="{DISPLAY}" font-weight="700" font-size="28" letter-spacing="-0.6" fill="{TEXT}">{esc(name)}</text>'
        for k, ln in enumerate(wrap(desc, 66)[:2]):
            b += f'<text x="30" y="{y + 64 + k * 21}" font-family="{SANS}" font-size="15" fill="{DIM}">{esc(ln)}</text>'
        row, _ = chips_row(30, y + 98, stack, W - 200, h=26, size=12, font=MONO, cw=7.6, pad=11, color=DIM)
        b += row
        b += f'<text x="{W - 30}" y="{y + 116}" font-family="{MONO}" font-size="13" fill="{TEXT}" text-anchor="end">live ↗</text>'
        write(f"project-{slug}.svg", svg_doc(W, H, b, defs, "", f"{name} — {desc} ({url})"))


# The newest project gets a wide card above the grid.
LATEST = ("petalreach", "Petalreach", "3D BROWSER RPG · NEW",
          "A 3D fantasy adventure that opens in a browser tab, with nothing to install. Take quests, fight bosses, craft gear, build a house, and ride or fly between lands.",
          [("10", "lands"), ("96", "monsters and bosses"), ("59", "quests")],
          ["Three.js", "WebGL", "Node.js", "Web Workers"], "debb1ie.github.io/petalreach-play")


def build_latest():
    slug, name, tag, desc, stats, stack, url = LATEST
    W, H, iw, ih = 1200, 410, 611, 382
    defs, frame = card_bg(W, H, uid="l")
    shot = b64(SRC / "shots" / f"{slug}.jpg", "image/jpeg")
    defs += f'<clipPath id="latestclip"><rect x="14" y="14" width="{iw}" height="{ih}" rx="14"/></clipPath>'
    x = iw + 50
    b = frame + (f'<image href="{shot}" x="14" y="14" width="{iw}" height="{ih}" preserveAspectRatio="xMidYMid slice" clip-path="url(#latestclip)"/>'
                 f'<rect x="14" y="14" width="{iw}" height="{ih}" rx="14" fill="none" stroke="{LINE}"/>')
    b += f'<text x="{x}" y="60" font-family="{MONO}" font-size="12.5" letter-spacing="1.6" fill="{DIM}">{esc(tag)}</text>'
    b += f'<text x="{x}" y="108" font-family="{DISPLAY}" font-weight="700" font-size="40" letter-spacing="-1" fill="{TEXT}">{esc(name)}</text>'
    for k, ln in enumerate(wrap(desc, 58)):
        b += f'<text x="{x}" y="{146 + k * 24}" font-family="{SANS}" font-size="16.5" fill="{DIM}">{esc(ln)}</text>'
    sx = x
    for n, label in stats:
        b += f'<text x="{sx}" y="268" font-family="{DISPLAY}" font-weight="700" font-size="30" fill="{TEXT}">{n}</text>'
        b += f'<text x="{sx}" y="290" font-family="{SANS}" font-size="13.5" fill="{DIM}">{esc(label)}</text>'
        sx += max(110, len(label) * 8 + 36)
    row, _ = chips_row(x, 334, stack, W - 150, h=28, size=12.5, font=MONO, cw=7.8, pad=12, color=DIM)
    b += row + f'<text x="{W - 34}" y="353" font-family="{MONO}" font-size="14" fill="{TEXT}" text-anchor="end">play ↗</text>'
    write(f"project-{slug}.svg", svg_doc(W, H, b, defs, "", f"{name} — {desc} ({url})"))


def build_research():
    W, H = 1200, 330
    defs, frame = card_bg(W, H, uid="r", glow=CYAN, glow2=VIOLET)
    b = frame
    b += (f'<rect x="40" y="38" width="118" height="28" rx="14" fill="{TEXT}"/><text x="99" y="57" font-family="{MONO}" font-weight="700" font-size="12" fill="{BG}" text-anchor="middle">IEEE Xplore</text>'
          f'<text x="174" y="57" font-family="{MONO}" font-size="12.5" fill="{DIM}">PUBLISHED · pp. 393–398 · CORRESPONDING CO-AUTHOR</text>')
    title = "HydroCast: Graph-Attention Transformer with Spatio-Temporal Graph Autoencoder for Multi-Horizon River Water Level Forecasting"
    for k, ln in enumerate(wrap(title, 62)):
        b += f'<text x="40" y="{108 + k * 34}" font-family="{DISPLAY}" font-weight="700" font-size="27" letter-spacing="-0.5" fill="{TEXT}">{esc(ln)}</text>'
    b += (f'<text x="40" y="214" font-family="{SANS}" font-size="14.5" fill="{FAINT}">A. C. Fabregas, P. A. O. Macaraeg, R. C. Frilles, R. P. Manansala, <tspan fill="{TEXT}" font-weight="600">P. G. D. S. Manucom</tspan>, D. A. Sulit</text>'
          f'<text x="40" y="242" font-family="{SANS}" font-size="14.5" fill="{DIM}">2026 11th International Conference on Big Data Analytics (ICBDA) · Waseda University, Tokyo</text>'
          f'<text x="40" y="290" font-family="{MONO}" font-size="13" fill="{FAINT}">doi: 10.1109/ICBDA69616.2026.11762814</text>')
    for k, (v, l) in enumerate([("0.844 m", "MAE"), ("2.425 m", "RMSE"), ("0.751", "NSE")]):
        x = 860 + k * 104
        b += (f'<rect x="{x}" y="120" width="94" height="96" rx="14" fill="rgba(245,243,239,0.03)" stroke="{LINE2}"/>'
              f'<text x="{x + 47}" y="168" font-family="{DISPLAY}" font-weight="700" font-size="21" fill="{TEXT}" text-anchor="middle">{v}</text>'
              f'<text x="{x + 47}" y="194" font-family="{MONO}" font-size="11" fill="{FAINT}" text-anchor="middle">{l}</text>')
    b += f'<text x="{W - 40}" y="290" font-family="{MONO}" font-size="13" fill="{TEXT}" text-anchor="end">read on IEEE Xplore ↗</text>'
    write("research.svg", svg_doc(W, H, b, defs, "", "HydroCast — published in IEEE Xplore, ICBDA 2026"))


EXPERIENCE = [
    (True, "Agentic Software Engineer", "Amihan Global Strategies · Full-time", "Sep 2026 — now"),
    (True, "President", "DEVCON Manila", "Feb 2025 — now"),
    (True, "UI/UX Lead", "ARK – AcademiTech Research and Knowledge", "Jan 2026 — now"),
    (False, "Agentic Laravel Engineer", "CAGR Investments · Contract", "Aug — Dec 2026"),
    (False, "Full Stack Developer Intern", "OTis Philippines Inc.", "Jul — Sep 2026"),
    (False, "AI Engineer & PM Intern", "DEVCON Philippines", "Jun — Aug 2026"),
    (False, "IT Intern · Technical Author", "Tutorials Dojo", "Aug 2026"),
    (False, "WiTech × Sun Life Intern", "Sun Life Global Solutions", "IT Girls 2.0"),
    (False, "Full-Stack Developer Intern", "DOST LODI", "Jan — Jun 2025"),
    (False, "COO / Programs Manager", "AWS Cloud Club PUP & PH", "2022 — 2024"),
]


def build_experience():
    W = 1200
    rows = (len(EXPERIENCE) + 1) // 2
    H = 70 + rows * 74 + 20
    defs, frame = card_bg(W, H, uid="e")
    b = frame
    for k, (now, role, org, when) in enumerate(EXPERIENCE):
        col, row = k % 2, k // 2
        x, y = 40 + col * 570, 62 + row * 74
        dot = (f'<circle cx="{x + 7}" cy="{y + 2}" r="6" fill="{CYAN}" opacity="0.25"/><circle cx="{x + 7}" cy="{y + 2}" r="3.5" fill="{CYAN}"/>'
               if now else f'<circle cx="{x + 7}" cy="{y + 2}" r="4" fill="none" stroke="{DIM}"/>')
        b += dot
        b += (f'<text x="{x + 26}" y="{y + 8}" font-family="{SANS}" font-weight="600" font-size="17" fill="{TEXT}">{esc(role)}</text>'
              f'<text x="{x + 26}" y="{y + 32}" font-family="{SANS}" font-size="14" fill="{DIM}">{esc(org)}</text>'
              f'<text x="{x + 530}" y="{y + 8}" font-family="{MONO}" font-size="12" fill="{CYAN if now else FAINT}" text-anchor="end">{esc(when)}</text>')
    b += f'<line x1="600" y1="50" x2="600" y2="{H - 30}" stroke="{LINE}"/>'
    write("experience.svg", svg_doc(W, H, b, defs, "", "Experience: Agentic Software Engineer at Amihan, President of DEVCON Manila, and more"))


def build_certs():
    W, H = 1200, 360
    defs, frame = card_bg(W, H, uid="k")
    b = frame
    items = [("claude-pro", "Claude Certified Architect", "PROFESSIONAL · ANTHROPIC"),
             ("claude-foundations", "Claude Certified Architect", "FOUNDATIONS · ANTHROPIC"),
             ("aws-ccp", "AWS Certified", "CLOUD PRACTITIONER"),
             ("githubcopilot", "GitHub Copilot", "MICROSOFT · VALID TO 2028")]
    cw = (W - 80 - 3 * 16) / 4
    for k, (key, t1, t2) in enumerate(items):
        x = 40 + k * (cw + 16)
        b += f'<rect x="{x:.1f}" y="40" width="{cw:.1f}" height="210" rx="18" fill="rgba(245,243,239,0.03)" stroke="{LINE2}"/>'
        cxm = x + cw / 2
        bp = SRC / "badges" / f"{key}.png"
        if bp.exists():
            b += f'<image href="{b64(bp, "image/png")}" x="{cxm - 54:.1f}" y="58" width="108" height="108" preserveAspectRatio="xMidYMid meet"/>'
        else:
            d, color = icon_path(key)
            b += f'<circle cx="{cxm:.1f}" cy="112" r="48" fill="#1A1A24" stroke="{LINE2}"/>'
            b += f'<g transform="translate({cxm - 26:.1f} 86) scale(2.1667)"><path d="{d}" fill="{TEXT}"/></g>'
        b += (f'<text x="{cxm:.1f}" y="200" font-family="{SANS}" font-weight="600" font-size="15.5" fill="{TEXT}" text-anchor="middle">{esc(t1)}</text>'
              f'<text x="{cxm:.1f}" y="224" font-family="{MONO}" font-size="11" letter-spacing="1.4" fill="{DIM}" text-anchor="middle">{esc(t2)}</text>')
    more = ["Six Sigma Essentials", "DataCamp ×11", "Alteryx Designer Core", "KNIME L1", "GCPinas Tier 1"]
    b += f'<text x="40" y="300" font-family="{MONO}" font-size="12" letter-spacing="1.6" fill="{FAINT}">ALSO</text>'
    row, _ = chips_row(96, 280, more, W - 140, h=30, size=13, color=DIM)
    b += row
    write("certifications.svg", svg_doc(W, H, b, defs, "", "Certifications: Claude Certified Architect Professional and Foundations, AWS Cloud Practitioner, GitHub Copilot and more"))


def icon_path(slug):
    raw = (SRC / "icons" / f"{slug}.svg").read_text(encoding="utf-8")
    d = re.search(r'\sd="([^"]+)"', raw).group(1)
    m = re.search(r'fill="(#[0-9A-Fa-f]{6})"', raw)
    color = m.group(1) if m else TEXT
    r, g, bl = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    if 0.299 * r + 0.587 * g + 0.114 * bl < 70:  # brand colour too dark for a dark card
        color = TEXT
    return d, color


STACK = [
    ("AI & LLM", [("anthropic", "Claude API"), (None, "OpenAI API"), ("googlegemini", "Gemini API"), ("meta", "Meta Model API"), (None, "Groq"),
                  ("ollama", "Ollama"), ("langchain", "LangChain"), ("langchain", "LangGraph"), ("crewai", "CrewAI"), (None, "Hermes Agent"),
                  ("modelcontextprotocol", "MCP"), (None, "RAG"), (None, "Tool calling"), (None, "Structured outputs"), (None, "Agent orchestration")]),
    ("ML & GenAI", [("pytorch", "PyTorch"), ("tensorflow", "TensorFlow"), ("scikitlearn", "scikit-learn"), ("huggingface", "Diffusers"),
                    (None, "GNNs · GAT"), (None, "Transformers"), (None, "Time-series forecasting"), (None, "WhisperX")]),
    ("Training · MLOps", [("googlecolab", "Google Colab"), ("kaggle", "Kaggle"), ("nvidia", "CUDA"), ("weightsandbiases", "Weights & Biases"), ("mlflow", "MLflow")]),
    ("Languages", [("python", "Python"), ("typescript", "TypeScript"), ("javascript", "JavaScript"), ("openjdk", "Java"), ("dart", "Dart"),
                   ("php", "PHP"), ("rust", "Rust"), (None, "C#"), ("cplusplus", "C++"), (None, "SQL"), ("html5", "HTML"), ("css", "CSS"),
                   ("internetcomputer", "Motoko"), ("sui", "Move")]),
    ("Frameworks", [("nextdotjs", "Next.js"), ("react", "React 19"), ("nodedotjs", "Node.js"), ("express", "Express"), ("fastapi", "FastAPI"),
                    ("flask", "Flask"), ("laravel", "Laravel"), ("astro", "Astro"), ("react", "React Native"), ("flutter", "Flutter"),
                    ("tailwindcss", "Tailwind v4"), ("bootstrap", "Bootstrap"), ("threedotjs", "Three.js / R3F"), ("gsap", "GSAP"), ("zod", "Zod")]),
    ("Cloud & Infra", [("vercel", "Vercel"), (None, "AWS · Bedrock"), ("googlecloud", "Google Cloud"), (None, "Azure"), ("docker", "Docker"),
                       ("github", "GitHub Pages"), ("opentelemetry", "OpenTelemetry"), ("grafana", "Grafana Cloud")]),
    ("Databases", [("postgresql", "PostgreSQL"), ("neon", "Neon"), ("supabase", "Supabase"), ("mysql", "MySQL"), ("mongodb", "MongoDB"),
                   (None, "ChromaDB"), ("drizzle", "Drizzle ORM"), ("prisma", "Prisma")]),
    ("APIs & Testing", [("paypal", "PayPal REST APIs"), ("telegram", "Telegram Bot API"), ("ffmpeg", "FFmpeg"), ("vitest", "Vitest"), (None, "Playwright")]),
    ("Data", [("pandas", "Pandas"), ("numpy", "NumPy"), ("googlebigquery", "BigQuery"), ("looker", "Looker"), (None, "Power BI"), (None, "Excel"),
              (None, "Alteryx"), ("knime", "KNIME"), ("jupyter", "Jupyter")]),
    ("Web3", [("stellar", "Soroban (Stellar)"), ("sui", "Sui Move"), ("internetcomputer", "Internet Computer (ICP)"), (None, "Smart contracts")]),
    ("Design & Tools", [("figma", "Figma"), (None, "Canva"), ("git", "Git"), ("github", "GitHub"), ("githubcopilot", "GitHub Copilot"), (None, "VS Code"), ("vite", "Vite")]),
]


def stack_layout(tools, x0, x1):
    """Place chips left to right, wrapping inside [x0, x1]. Returns [(x, line, slug, label, w)] and the line count."""
    out, x, line = [], x0, 0
    for slug, label in tools:
        has = bool(slug) and (SRC / "icons" / f"{slug}.svg").exists()
        w = len(label) * 7.3 + (52 if has else 28)
        if x + w > x1 and x > x0:
            x, line = x0, line + 1
        out.append((x, line, slug if has else None, label, w))
        x += w + 8
    return out, line + 1


def build_stack():
    W, X0, X1 = 1200, 210, 1160
    LH, PAD = 40, 18
    rows = [(cat,) + stack_layout(tools, X0, X1) for cat, tools in STACK]
    H = 28 + sum(n * LH + PAD * 2 for _, _, n in rows) + 12
    defs, frame = card_bg(W, H, uid="s")
    b = frame
    total = sum(len(t) for _, t in STACK)
    y = 28
    for r, (cat, chips, n) in enumerate(rows):
        y += PAD
        b += f'<text x="40" y="{y + 22}" font-family="{MONO}" font-size="12" letter-spacing="1.6" fill="{DIM}">{esc(cat.upper())}</text>'
        b += f'<text x="40" y="{y + 40}" font-family="{MONO}" font-size="11" fill="{FAINT}">{len(chips)} tools</text>'
        for x, line, slug, label, w in chips:
            cy = y + line * LH
            b += f'<rect x="{x:.1f}" y="{cy + 2}" width="{w:.1f}" height="32" rx="16" fill="rgba(245,243,239,0.035)" stroke="{LINE2}"/>'
            tx = x + 14
            if slug:
                d, color = icon_path(slug)
                b += f'<g transform="translate({x + 12:.1f} {cy + 9}) scale(0.75)"><path d="{d}" fill="{color}"/></g>'
                tx = x + 37
            b += f'<text x="{tx:.1f}" y="{cy + 23}" font-family="{SANS}" font-size="13.5" fill="{TEXT}">{esc(label)}</text>'
        y += n * LH + PAD
        if r < len(rows) - 1:
            b += f'<line x1="40" y1="{y}" x2="{W - 40}" y2="{y}" stroke="{LINE}"/>'
    labels = ", ".join(l for _, t in STACK for _, l in t)
    write("stack.svg", svg_doc(W, H, b, defs, "", f"Tech stack ({total} tools): {labels}"))


def build_community():
    W, H = 1200, 300
    defs, frame = card_bg(W, H, uid="m", glow=ORANGE, glow2=VIOLET)
    b = frame
    big = [("President", "DEVCON Manila", "Feb 2025 — now"),
           ("COO · Alumni", "AWS User Group BuildHers+ PH", "Mar 2025 — Jan 2026"),
           ("Lead Mentor", "SUI Code Camp · SHEisDEVCON", "Mar 2026 · 100+ students")]
    for k, (t, o, m) in enumerate(big):
        x = 40 + k * 380
        b += (f'<text x="{x}" y="78" font-family="{DISPLAY}" font-weight="700" font-size="26" fill="{TEXT}">{esc(t)}</text>'
              f'<text x="{x}" y="104" font-family="{SANS}" font-size="15" fill="{DIM}">{esc(o)}</text>'
              f'<text x="{x}" y="128" font-family="{MONO}" font-size="12" fill="{FAINT}">{esc(m)}</text>')
    b += f'<line x1="40" y1="162" x2="{W - 40}" y2="162" stroke="{LINE}"/>'
    b += f'<text x="40" y="200" font-family="{MONO}" font-size="12" letter-spacing="1.6" fill="{FAINT}">TALKS &amp; EVENTS</text>'
    row, _ = chips_row(40, 216, ["“AI in Education” · CS Expo", "GDGoC PLM EmpowHER", "LITS keynote", "“The Secure Developer”",
                                 "Stack Up Build AI", "iThink Hackathon · PH Blockchain Week", "ICP Hack the North mentor", "AWS Community Day PH"],
                       W - 80, h=30, size=13, color=DIM)
    b += row
    write("community.svg", svg_doc(W, H, b, defs, "", "Community: President of DEVCON Manila, former COO (alumni) of AWS User Group BuildHers+ PH, SUI Code Camp lead mentor, speaker"))


def build_footer():
    W, H = 1200, 150
    b = (f'<text x="{W / 2}" y="62" font-family="{DISPLAY}" font-size="22" fill="{TEXT}" text-anchor="middle" font-style="italic">'
         f'“Empowering tech is one thing. Making it accessible and inclusive — that’s what truly matters.”</text>'
         f'{logo_mark(W / 2 - 40, 112, 0.9)}<text x="{W / 2 - 22}" y="118" font-family="{DISPLAY}" font-weight="700" font-size="17" fill="{TEXT}">dev<tspan fill="{DIM}">.ie</tspan></text>')
    write("footer.svg", svg_doc(W, H, b, "", "", "Quote: Empowering tech is one thing. Making it accessible and inclusive — that's what truly matters."))


ICONS_UI = {
    "portfolio": '<circle cx="12" cy="12" r="10"/><path d="M2 12h20M12 2a15 15 0 010 20M12 2a15 15 0 000 20"/>',
    "email": '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="M22 6l-10 7L2 6"/>',
    "linkedin": '<rect x="2" y="2" width="20" height="20" rx="4"/><path d="M7 10v7M7 7v.01M11 17v-4a2 2 0 014 0v4M11 10v7"/>',
    "ieee": '<path d="M4 19.5A2.5 2.5 0 016.5 17H20V2H6.5A2.5 2.5 0 004 4.5v15z"/><path d="M8 7h8M8 11h6"/>',
    "articles": '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 013 3L7 19l-4 1 1-4z"/>',
    "resume": '<path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h6"/>',
}


def build_static():
    build_title("projects", "Featured projects")
    build_title("research", "Peer-reviewed research")
    build_title("experience", "Experience")
    build_title("certifications", "Certifications")
    build_title("stack", "Tech stack")
    build_title("analytics", "GitHub analytics")
    build_title("community", "Community & speaking")
    build_title("connect", "Let's connect")
    build_button("portfolio", "Portfolio", ICONS_UI["portfolio"], accent=True)
    build_button("email", "Email", ICONS_UI["email"])
    build_button("linkedin", "LinkedIn", ICONS_UI["linkedin"])
    build_button("ieee", "IEEE Xplore", ICONS_UI["ieee"])
    build_button("resume", "Resume", ICONS_UI["resume"])
    build_button("articles", "Tutorials Dojo articles", ICONS_UI["articles"])
    build_projects()
    build_latest()
    build_research()
    build_experience()
    build_certs()
    build_stack()
    build_community()
    build_footer()


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    TOKEN = token()
    if mode in ("all", "static"):
        print("static cards")
        build_static()
    if mode in ("all", "dynamic"):
        print("fetching GitHub data …")
        S = fetch_stats()
        (ROOT / "assets" / "src" / "stats.json").write_text(json.dumps({k: v for k, v in S.items() if k != "days"}, indent=1), encoding="utf-8")
        print(f"  {S['year_total']:,} contributions last year · {S['all_time']:,} all-time · {S['repos']} repos")
        build_header(S)
        build_neofetch(S)
        build_city(S)
        build_analytics(S)
