#!/usr/bin/env python3
"""
generate_seo_pages.py

Single entry point for every static SEO page this project builds.
Consolidates what were two separate scripts tonight (generate_rankings.py
and generate_team_pages.py) into one run: each sport's teams, ratings,
and (where relevant) games get fetched ONCE and reused across every
page type, rather than each page type hitting Supabase separately for
overlapping data.

Adding a new page type later (school pages, game pages) means adding
one new build_*_page() function and a call to it in main() — not a
sixth script to remember to run.

Things this script relies on, hard-won across tonight's sessions:

1. Classification lives in TWO places depending on sport. Basketball
   uses the relational team_classifications -> classes tables. Every
   other sport uses the legacy teams.team_class / teams.team_region
   columns directly.
2. Region varies per TEAM, not per sport — football Class C has no
   region, soccer's Class D splits by region for Boys but not Girls.
   Grouping by whatever (class, gender, region) each team actually
   has lets these fall out naturally instead of needing hardcoding.
3. Football has a junk "ALL" class (the July 2026 Lobster Bowl
   exhibition) — excluded, not a real division.
4. A sport that has not started yet shows its last finished season
   (spring sports, until spring).
5. DIRIGO has no statistical model in code — copied as-is from an
   Excel "SILK" tab via each sport's push script. Never describe it
   as using a named model.
6. ALWAYS paginate. rankings_snapshots and games are history tables
   that can silently exceed Supabase's default row cap (basketball
   alone has 2,485 games this season) — this bit team pages once
   already tonight (Winthrop's schedule cut off in early January).
7. Team pages are only built for sports listed with
   build_team_pages=True below — basketball is the only one proven
   and tested so far. Turn on more sports here once each is verified,
   same "pilot first" approach as everything else tonight.

Run once: `python3 generate_seo_pages.py`
Deploy the same way as always — drag the output folders into the
repo. Once team pages cover more than ~100 files across every sport,
GitHub Desktop (no file-count cap) beats the web drag-and-drop.
"""

import os
import re
import json
import time
from datetime import date, datetime, timezone
from html import escape
from string import Template
import requests

# ---- Shared config ----
SUPABASE_URL = "https://vtwupenqieesoktonbzg.supabase.co"
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_KEY"]

# Season is derived, not hardcoded. MBR labels a season by the year it ENDS in
# (the 26-27 school year is season_year 2027), and a season starts in August.
# This was previously pinned to 2026, so regenerating mid-season silently
# rebuilt every page with last year's data and a "25-26" heading.
# SEO_SEASON_YEAR in the environment overrides it for backfilling an old season.
def _default_season_year():
    n = datetime.now()
    return n.year + 1 if n.month >= 8 else n.year

SEASON_YEAR = int(os.environ.get("SEO_SEASON_YEAR") or _default_season_year())
SEASON_LABEL = f"{str(SEASON_YEAR - 1)[2:]}-{str(SEASON_YEAR)[2:]}"
SEASON_LONG = f"{SEASON_YEAR - 1}-{str(SEASON_YEAR)[2:]}"      # how people type it into Google


def use_season(year):
    """Spring sports have no games until spring, so until then their pages
    show the last finished season instead of going blank."""
    global SEASON_YEAR, SEASON_LABEL, SEASON_LONG
    SEASON_YEAR = year
    SEASON_LABEL = f"{str(year - 1)[2:]}-{str(year)[2:]}"
    SEASON_LONG = f"{year - 1}-{str(year)[2:]}"


BASE_URL = "https://app.mainebasketballrankings.com"

OUTPUT_ROOT = os.environ.get(
    "SEO_OUTPUT_ROOT",
    os.path.expanduser("~/Documents/GitHub/apptest"),
)
# Templates live next to this script, not in the working directory — resolving
# them relative to __file__ means it runs correctly no matter where it's
# invoked from (including as a subprocess of push_fall.py).
_HERE = os.path.dirname(os.path.abspath(__file__))
RANKINGS_TEMPLATE_PATH = os.path.join(_HERE, "rankings_template.html")
TEAM_TEMPLATE_PATH = os.path.join(_HERE, "team_page_template.html")
PLAYER_TEMPLATE_PATH = os.path.join(_HERE, "player_page_template.html")

HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
}

SPORTS = [
    {
        "key": "basketball",
        "sport_id": "b31ab283-b28e-4ba8-9684-b1cf30cea219",
        "display_name": "Basketball",
        "classification_source": "relational",
        "class_order": ["A", "B", "C", "D", "S"],
        "exclude_classes": [],
        "build_team_pages": True,  # proven + tested tonight
        "has_roster_stats": True,  # 97% of players have real per-game stats
    },
    {
        "key": "baseball",
        "sport_id": "c87a4d6c-a471-47e1-b6a0-d1643d942bf0",
        "display_name": "Baseball",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C", "D"],
        "exclude_classes": [],
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # AB tracked for everyone, but BA/OPS only ~15% populated — needs its own careful build
    },
    {
        "key": "softball",
        "sport_id": "095c9841-7261-4cb1-824e-6304792b53d0",
        "display_name": "Softball",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C", "D"],
        "exclude_classes": [],
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # same partial-data situation as baseball
    },
    {
        "key": "lacrosse",
        "sport_id": "9c34ec5c-81b4-4e2e-9f60-740bb30fee4d",
        "display_name": "Lacrosse",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C"],
        "exclude_classes": [],
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # no stat columns exist for this sport yet
    },
    {
        "key": "football",
        "sport_id": "fa905ca5-f416-409b-81ac-777179ee5576",
        "display_name": "Football",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C", "D", "8L", "8S"],
        "exclude_classes": ["ALL"],  # Lobster Bowl exhibition rows
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # no stat columns exist for this sport yet
    },
    {
        "key": "soccer",
        "sport_id": "ff80a695-0e78-4432-98f2-141b2b571e0e",
        "display_name": "Soccer",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C", "D", "8"],
        "exclude_classes": [],
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # no stat columns exist for this sport yet
    },
    {
        "key": "field-hockey",
        "sport_id": "1054869a-20d4-465f-8ca9-4bc4d2bafe1b",
        "display_name": "Field Hockey",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C"],
        "exclude_classes": [],
        "build_team_pages": True,  # generalized from the basketball pilot
        "has_roster_stats": False,  # no stat columns exist for this sport yet
    },
    {
        "key": "volleyball",
        "sport_id": "e26b0fcc-e661-4945-8b2d-063c37ace44f",
        "display_name": "Volleyball",
        "classification_source": "legacy",
        "class_order": ["A", "B", "C", "D"],
        "exclude_classes": [],
        "build_team_pages": True,
        "has_roster_stats": False,
    },
]


GHOST_DATA = []
ONE_GENDER = {"Baseball", "Softball", "Football", "Field Hockey", "Volleyball"}


def sport_label(gender, sport_name):
    """Nobody searches for "Orono Boys Football"."""
    return sport_name if sport_name in ONE_GENDER else f"{gender} {sport_name}"


def class_label(class_name):
    """'D' -> 'Class D', football's '8Small' -> 'Eight-Man Small'"""
    m = re.match(r"8(Small|Large)$", class_name or "")
    return f"Eight-Man {m[1]}" if m else f"Class {class_name}"


def compute_team_slug(sport_config, team):
    return f"{slugify(team['school_name'])}-{team['gender'].lower()}-{sport_config['key']}"


def slugify(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def paginated_get(url_base, page_size=1000):
    """
    Fetches every row for a query, paginating past PostgREST's default
    row cap. This exact bug ("the hidden 1,000-row cap") has hit this
    codebase more than once now — never assume one request is everything.
    """
    all_rows = []
    offset = 0
    while True:
        sep = "&" if "?" in url_base else "?"
        url = f"{url_base}{sep}limit={page_size}&offset={offset}"
        for attempt in range(4):               # a busy moment shouldn't cost the whole build
            resp = requests.get(url, headers=HEADERS)
            if getattr(resp, "status_code", 200) < 500:
                break
            print(f"  database busy, trying again: {url.split('/rest/v1/')[1][:60]}")
            time.sleep(3 * (attempt + 1))
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return all_rows


# ---- Basketball-only: relational classification lookup ----

def fetch_current_cycle_id():
    url = f"{SUPABASE_URL}/rest/v1/classification_cycles?is_current=eq.true&select=id&limit=1"
    resp = requests.get(url, headers=HEADERS)
    resp.raise_for_status()
    rows = resp.json()
    if not rows:
        raise RuntimeError("No classification_cycles row has is_current = true.")
    return rows[0]["id"]


def fetch_basketball_class_lookup(sport_id, cycle_id):
    url = (
        f"{SUPABASE_URL}/rest/v1/team_classifications"
        f"?cycle_id=eq.{cycle_id}"
        f"&select=team_id,classes!inner(name,sport_id),regions(name)"
        f"&classes.sport_id=eq.{sport_id}"
    )
    resp = requests.get(url, headers=HEADERS)
    resp.raise_for_status()
    return {row["team_id"]: (row["classes"]["name"], (row.get("regions") or {}).get("name")) for row in resp.json()}


# ---- Shared fetches — one call per sport, reused by every page type ----

def fetch_teams(sport_id):
    """{team_id: {school_name, gender, team_class, team_region}}"""
    url = (
        f"{SUPABASE_URL}/rest/v1/teams"
        f"?sport_id=eq.{sport_id}&owner_id=is.null&active=eq.true&is_hidden=eq.false"
        f"&select=id,school_name,gender,team_class,team_region,logo_url&order=id.asc"
    )
    rows = paginated_get(url)
    return {t["id"]: t for t in rows}


_rankings_by_season = {}


def fetch_rankings(teams_by_id):
    """This season's current ranking per team -> {team_id: row}. Reads the small
    rankings_latest view once per season, not the whole history per sport: that
    one is slow enough to be cut off when GitHub runs this with the public key."""
    if SEASON_YEAR not in _rankings_by_season:
        rows = paginated_get(
            f"{SUPABASE_URL}/rest/v1/rankings_latest?season_year=eq.{SEASON_YEAR}"
            "&select=team_id,snapshot_date,dirigo,wins,losses,rank_class,rank_overall&order=team_id.asc")
        _rankings_by_season[SEASON_YEAR] = {r["team_id"]: r for r in rows}
    return {t: r for t, r in _rankings_by_season[SEASON_YEAR].items() if t in teams_by_id}


def fetch_games(sport_id):
    """All {SEASON_YEAR} games for this sport, excluding summer ball."""
    url = (
        f"{SUPABASE_URL}/rest/v1/games"
        f"?sport_id=eq.{sport_id}&season_year=eq.{SEASON_YEAR}"
        f"&owner_id=is.null&or=(is_summer.is.null,is_summer.eq.false)"
        f"&select=id,home_team_id,away_team_id,game_date,game_time,status,home_score,away_score,is_forfeit,is_preseason,is_neutral_site,is_tournament,event,date_unknown"
        f"&order=game_date.asc,id.asc"
    )
    return [g for g in paginated_get(url) if not g.get("is_preseason") and g["status"] != "cancelled"]


# ================== RANKINGS PAGES ==================

def group_by_division(sport_config, teams_by_id, rankings_by_team, class_lookup):
    """
    Groups rated teams by (class, gender, region) — region comes from
    each team's own data, so per-team quirks (no-region classes,
    gender-specific splits) fall out naturally.
    """
    groups = {}
    excluded = set(sport_config["exclude_classes"])
    unclassified_count = 0

    for team_id, team in teams_by_id.items():
        snapshot = rankings_by_team.get(team_id)
        if not snapshot or snapshot["dirigo"] is None:
            continue  # no rating yet, not rankable

        if sport_config["classification_source"] == "relational":
            class_name = (class_lookup.get(team_id) or (None, None))[0]
        else:
            class_name = team.get("team_class")

        if class_name in excluded:
            continue
        if class_name is None:
            class_name = "Unclassified"
            unclassified_count += 1

        gender = team["gender"]
        region = team.get("team_region")
        key = (class_name, gender, region)
        groups.setdefault(key, []).append({
            "team_id": team_id,
            "teams": team,
            "dirigo": snapshot["dirigo"],
            "wins": snapshot["wins"],
            "losses": snapshot["losses"],
        })

    for key in groups:
        groups[key].sort(key=lambda r: float(r["dirigo"]), reverse=True)

    if unclassified_count:
        print(f"    NOTE: {unclassified_count} team(s) had no class — grouped as 'Unclassified'.")
    return groups


def build_rankings_table_rows(rows, team_page_slugs_by_id):
    html_rows = []
    for i, row in enumerate(rows, start=1):
        team = row["teams"]
        record = f"{row.get('wins', 0)}-{row.get('losses', 0)}"
        team_id = row["team_id"]
        if team_id in team_page_slugs_by_id:
            href = f"/teams/{team_page_slugs_by_id[team_id]}.html"
        else:
            href = f"/team.html?team_id={team_id}"
        html_rows.append(f"""        <tr>
          <td>{i}</td>
          <td><a href="{href}">{team['school_name']}</a></td>
          <td>{record}</td>
          <td>{float(row['dirigo']):.1f}</td>
        </tr>""")
    return "\n".join(html_rows)


def build_division_slug(sport_config, class_name, gender, region):
    parts = [slugify(class_name)]
    if gender:
        parts.append(gender.lower())
    if region:
        parts.append(region.lower())
    parts.append(sport_config["key"])
    return "-".join(parts)


def build_rankings_page(sport_config, class_name, gender, region, rows, template, team_page_slugs_by_id):
    bits = [class_label(class_name)]
    if gender and sport_config["display_name"] not in ONE_GENDER:
        bits.append(gender)
    if region:
        bits.append(region)
    breadcrumb_label = " ".join(bits)
    page_heading = f"{breadcrumb_label} {sport_config['display_name']} Rankings"

    title = f"Maine {breadcrumb_label} {sport_config['display_name']} Rankings {SEASON_LONG}"
    description = (
        f"{SEASON_LONG} power rankings for Maine high school {breadcrumb_label} {sport_config['display_name'].lower()}. "
        f"No. 1 is {rows[0]['teams']['school_name']}. Records and ratings for all {len(rows)} teams."
    )
    slug = build_division_slug(sport_config, class_name, gender, region)
    canonical = f"{BASE_URL}/rankings/{slug}.html"

    json_ld = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": f"{breadcrumb_label} {sport_config['display_name']} Rankings, {SEASON_LABEL}",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i,
                "item": {"@type": "SportsTeam", "name": row["teams"]["school_name"]},
            }
            for i, row in enumerate(rows, start=1)
        ],
    }

    html = template.safe_substitute(
        title=title,
        description=description,
        canonical=canonical,
        breadcrumb_label=breadcrumb_label,
        page_heading=page_heading,
        season_long=SEASON_LONG,
        table_rows=build_rankings_table_rows(rows, team_page_slugs_by_id),
        json_ld=json.dumps(json_ld, indent=2),
        generated_at=datetime.now().strftime("%b %-d, %Y, %-I:%M %p"),
    )
    return slug, html


def build_hub_page(all_divisions):
    by_sport, sport_display, sport_class_order = {}, {}, {}
    for d in all_divisions:
        by_sport.setdefault(d["sport_key"], []).append(d)
        sport_display[d["sport_key"]] = d["sport_display_name"]
        sport_class_order[d["sport_key"]] = d["class_order"]

    sections_html = []
    for sport_key, divisions in by_sport.items():
        class_order = sport_class_order[sport_key]

        def sort_key(d):
            ci = class_order.index(d["class_name"]) if d["class_name"] in class_order else len(class_order)
            gender_order = 0 if d["gender"] == "Boys" else 1 if d["gender"] == "Girls" else 2
            return (ci, gender_order, d["region"] or "")

        links = []
        for d in sorted(divisions, key=sort_key):
            bits = [class_label(d['class_name'])]
            if d["gender"] and d["sport_display_name"] not in ONE_GENDER:
                bits.append(d["gender"])
            if d["region"]:
                bits.append(d["region"])
            label = " ".join(bits)
            links.append(f'<a href="{d["slug"]}.html">{label} ({d["count"]} teams)</a>')

        sections_html.append(f"""      <div class="sport-section">
        <h2>{sport_display[sport_key]}</h2>
        <div class="sport-links">{" &middot; ".join(links)}</div>
      </div>""")

    title = "Maine High School Sports Rankings — All Divisions | Maine Basketball Rankings"
    description = (
        f"Current Maine high school power rankings across every sport, class, and gender, "
        f"{SEASON_LABEL} season. Updated automatically from live results."
    )
    canonical = f"{BASE_URL}/rankings/"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <link rel="canonical" href="{canonical}">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:type" content="website">
  <meta property="og:url" content="{canonical}">
  <style>
    body {{ font-family: system-ui, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 20px; color: #222; }}
    h1 {{ font-size: 26px; margin-bottom: 6px; }}
    p.sub {{ color: #666; margin-bottom: 28px; }}
    .sport-section {{ margin-bottom: 26px; }}
    h2 {{ font-size: 17px; border-bottom: 2px solid #eee; padding-bottom: 6px; margin-bottom: 10px; }}
    .sport-links a {{ color: #ee6730; text-decoration: none; font-weight: 600; font-size: 14px; line-height: 2; }}
    .site-banner {{ background: #ee6730; margin: -40px -20px 24px -20px; padding: 14px 20px; text-align: center; }}
    .site-banner a {{ color: #fff; text-decoration: none; font-weight: 700; font-size: 15px; }}
    .site-banner a:hover {{ text-decoration: underline; }}
  </style>
</head>
<body>
  <div class="site-banner">
    <a href="https://mainebasketballrankings.com/">&larr; Maine Basketball Rankings &mdash; rankings, articles, the podcast &amp; more</a>
  </div>
  <h1>Maine High School Sports Rankings &mdash; {SEASON_LABEL}</h1>
  <p class="sub">Current power rankings across every sport, class, and gender, updated automatically from live results.</p>
{"".join(sections_html)}
</body>
</html>"""


def build_sitemap(entries):
    """entries: [(url, last real change or None)]. The date is the last game or
    ranking, not today's: Google ignores the dates on a site where every page
    claims to be new every day."""
    body = "\n".join(
        f"  <url>\n    <loc>{u}</loc>" + (f"\n    <lastmod>{str(d)[:10]}</lastmod>" if d else "") + "\n  </url>" for u, d in entries
    )
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + "\n</urlset>\n")


# ================== TEAM PAGES ==================

def fetch_players(sport_id):
    """{team_id: [this season's roster]} — one season only, never old rosters."""
    url = (
        f"{SUPABASE_URL}/rest/v1/players"
        f"?sport_id=eq.{sport_id}&season_year=eq.{SEASON_YEAR}"
        f"&select=id,team_id,athlete_id,name,number&order=id.asc"
    )
    by_team = {}
    for r in paginated_get(url):
        by_team.setdefault(r["team_id"], []).append(r)
    return by_team


def fetch_seo_players():
    """Basketball averages, game logs and honors, already worked out in the
    database (mbr_refresh_seo_players, three times a day). Regular season only;
    tournament stats stay separate."""
    url = f"{SUPABASE_URL}/rest/v1/seo_players?select=athlete_id,slug,page,data,updated_at&order=athlete_id.asc"
    return {r["athlete_id"]: r for r in paginated_get(url, 500)}


def fetch_schools():
    rows = paginated_get(f"{SUPABASE_URL}/rest/v1/schools?select=school_name,mascot,town,display_color,alt_color&order=school_name.asc")
    return {r["school_name"]: r for r in rows}


def fetch_coaches():
    rows = paginated_get(f"{SUPABASE_URL}/rest/v1/team_coaches?season_year=eq.{SEASON_YEAR}&select=team_id,head_coach&order=team_id.asc")
    return {r["team_id"]: r["head_coach"] for r in rows if r["head_coach"]}


def nice_date(d, year=False):
    if not d:
        return "Date unknown"
    x = date.fromisoformat(str(d)[:10])
    return x.strftime("%b ") + str(x.day) + (f", {x.year}" if year else "")


def nice_time(t):
    if not t or str(t)[:5] == "00:00":
        return ""
    h, m = int(t[:2]), t[3:5]
    return f"{h % 12 or 12}:{m} {'PM' if h >= 12 else 'AM'}"


def format_jersey_number(raw):
    """Players table stores number as text like '1.0' — display as '1'."""
    if not raw:
        return ""
    try:
        f = float(raw)
        return str(int(f)) if f == int(f) else str(f)
    except (ValueError, TypeError):
        return raw


def build_roster_section(team_id, players, seo_players):
    """This season's roster, with averages when there are box scores."""
    if not players:
        return ""
    rows, any_stats = [], False
    for p in players:
        sp = seo_players.get(p.get("athlete_id"))
        avg = next((x for x in sp["data"]["s"] if x[0] == SEASON_YEAR and x[1] == team_id), None) if sp else None
        any_stats = any_stats or bool(avg)
        num = format_jersey_number(p.get("number"))
        # Enough games for a page of their own -> that page. Everyone else -> the player card on the main site.
        link = f'href="/players/{sp["slug"]}.html"' if sp and sp["page"] else f'rel="nofollow" href="https://www.mainebasketballrankings.com/player/?id={p["id"]}"'
        rows.append((num, p.get("name") or "Unknown", avg, link))
    n = lambda x: int(x[0]) if x[0].isdigit() else 999
    rows.sort(key=(lambda x: (-(float(x[2][4] or 0)) if x[2] else 1, n(x), x[1])) if any_stats else (lambda x: (n(x), x[1])))
    f1 = lambda v: "\u2014" if v is None else f"{float(v):.1f}"
    out = []
    for num, name, avg, href in rows:
        nm = f'<a {href}>{escape(name)}</a>'
        cells = f"<td>{escape(num)}</td><td>{nm}</td>"
        if any_stats:
            cells += "".join(f"<td>{c}</td>" for c in ([avg[3], f1(avg[4]), f1(avg[5]), f1(avg[6])] if avg else ["\u2014"] * 4))
        out.append(f"        <tr>{cells}</tr>")
    head = "".join(f'<th scope="col">{h}</th>' for h in ["#", "Name"] + (["Games", "PPG", "RPG", "APG"] if any_stats else []))
    note = '\n    <p class="note">Averages are from games with a box score.</p>' if any_stats else ""
    return f"""
    <h2>{SEASON_LONG} Roster{" &amp; Stats" if any_stats else ""}</h2>
    <table>
      <thead><tr>{head}</tr></thead>
      <tbody>
{chr(10).join(out)}
      </tbody>
    </table>{note}"""


def build_schedule_for_team(team_id, games, teams_by_id):
    schedule = []
    today = date.today().isoformat()
    for g in games:
        if g["home_team_id"] != team_id and g["away_team_id"] != team_id:
            continue
        is_home = g["home_team_id"] == team_id
        opp_id = g["away_team_id"] if is_home else g["home_team_id"]
        opp = teams_by_id.get(opp_id)
        opp_name = opp["school_name"] if opp else "TBD"

        own_score = g["home_score"] if is_home else g["away_score"]
        opp_score = g["away_score"] if is_home else g["home_score"]
        final = g["status"] == "final" and own_score is not None and opp_score is not None

        if final:
            score_text = f"{own_score}-{opp_score}"
            result = "W" if own_score > opp_score else ("L" if own_score < opp_score else "T")
        else:
            result = ""
            if g["status"] == "postponed":
                score_text = "Postponed"
            elif g["game_date"] and g["game_date"][:10] < today:
                score_text = "\u2014"
            else:
                score_text = nice_time(g.get("game_time")) or "TBD"

        schedule.append({
            "date": None if g.get("date_unknown") else g["game_date"], "opponent_name": opp_name, "opponent_id": opp_id,
            "is_home": is_home, "neutral": bool(g.get("is_neutral_site")), "score_text": score_text, "result": result,
            "final": final, "status": g["status"], "time": nice_time(g.get("game_time")),
        })
    return schedule


def build_schedule_rows(schedule, team_page_slugs_by_id):
    if not schedule:
        return '        <tr><td colspan="4">No games yet this season.</td></tr>'
    rows = []
    for g in schedule:
        result_class = "result-w" if g["result"] == "W" else ("result-l" if g["result"] == "L" else "")
        where = "vs" if g["is_home"] or g["neutral"] else "at"
        opp_id = g["opponent_id"]
        name = escape(g["opponent_name"])
        if opp_id in team_page_slugs_by_id:
            name = f'<a href="/teams/{team_page_slugs_by_id[opp_id]}.html">{name}</a>'
        rows.append(f"""        <tr>
          <td>{nice_date(g['date'])}</td>
          <td>{where} {name}</td>
          <td>{g['score_text']}</td>
          <td class="{result_class}">{g['result']}</td>
        </tr>""")
    return "\n".join(rows)


def build_team_page(sport_config, team_id, team, class_name, region, snapshot, schedule, players, template,
                    team_page_slugs_by_id, school, coach, seo_players, division_slug, siblings):
    school_name, gender, sport_name = team["school_name"], team["gender"], sport_config["display_name"]
    mascot, town = school.get("mascot"), school.get("town")
    full = f"{school_name} {mascot}" if mascot else school_name
    label = sport_label(gender, sport_name)
    team_name = f"{school_name} {label}"
    done = [g for g in schedule if g["final"]]
    w, l, t = (sum(g["result"] == x for g in done) for x in "WLT")
    record = f"{w}-{l}" + (f"-{t}" if t else "")
    division = f"{class_label(class_name)}{' ' + region if region else ''}" if class_name and class_name != "Unclassified" else ""

    # A few plain sentences: this is what a search result quotes.
    bits = []
    place = f" of {town}, Maine," if town else ""
    verb = "are" if mascot else "is"
    lead = f"The {full}{place} {verb} {record} in {label.lower()} for {SEASON_LONG}" if done else f"{full}{place} {label.lower()} schedule for {SEASON_LONG}"
    if not mascot and done:
        lead = lead.replace("The ", "", 1)
    bits.append(lead + (f", playing in {division}." if division else "."))
    if snapshot and snapshot.get("rank_class") and snapshot.get("rank_overall") and class_name:
        bits.append(f"They rank No. {snapshot['rank_class']} in {class_label(class_name)} and No. {snapshot['rank_overall']} in the state in the Maine Basketball Rankings power rankings.")
    if coach:
        bits.append(f"The head coach is {coach}.")
    if done:
        g = done[-1]
        bits.append(f"Last game: {dict(W='beat', L='lost to', T='tied')[g['result']]} {g['opponent_name']} {g['score_text']}" + (f" on {nice_date(g['date'])}." if g["date"] else "."))
    today = date.today().isoformat()
    nxt = next((g for g in schedule if not g["final"] and g["date"] and g["date"][:10] >= today and g["status"] != "postponed"), None)
    if nxt:
        bits.append(f"Next game: {'vs' if nxt['is_home'] or nxt['neutral'] else 'at'} {nxt['opponent_name']}, {nice_date(nxt['date'])}{' at ' + nxt['time'] if nxt['time'] else ''}.")
    intro = " ".join(bits)

    title = f"{full} {label} {SEASON_LONG}: Schedule, Scores & {'Roster' if players else 'Rankings'}"
    description = " ".join(bits[:1] + bits[-2 if nxt and done else -1:] if len(bits) > 1 else bits) + f" Full schedule, scores{', roster' if players else ''} and power ranking."
    slug = compute_team_slug(sport_config, team)
    canonical = f"{BASE_URL}/teams/{slug}.html"

    ld = {"@context": "https://schema.org", "@type": "SportsTeam", "name": f"{full} {label}", "sport": sport_name, "url": canonical,
          "gender": "https://schema.org/Male" if gender == "Boys" else "https://schema.org/Female"}
    if team.get("logo_url"):
        ld["logo"] = team["logo_url"]
    if town:
        ld["location"] = {"@type": "Place", "name": f"{town}, Maine"}
    if coach:
        ld["coach"] = {"@type": "Person", "name": coach}

    div_html = escape(division or "Unclassified")
    if division_slug:
        div_html = f'<a href="/rankings/{division_slug}.html">{div_html}</a>'
    meta = f"<strong>{div_html}</strong> &middot; {record}"
    if snapshot and snapshot["dirigo"] is not None:
        meta += f" &middot; DIRIGO {float(snapshot['dirigo']):.1f}"
    more = ""
    if siblings:
        more = f"\n    <h2>More {escape(school_name)} teams</h2>\n    <p>" + " &middot; ".join(f'<a href="/teams/{sl}.html">{escape(nm)}</a>' for nm, sl in siblings) + "</p>"

    html = template.safe_substitute(
        title=escape(title), description=escape(description), canonical=canonical, team_name=escape(team_name),
        heading=escape(f"{full} {label}"), intro=escape(intro), meta_line=meta, season_long=SEASON_LONG,
        schedule_rows=build_schedule_rows(schedule, team_page_slugs_by_id),
        roster_section=build_roster_section(team_id, players, seo_players), more_section=more,
        json_ld=json.dumps(ld, indent=2).replace("</", "<\\/"), team_id=team_id,
    )
    if sport_config["key"] == "basketball":        # ghost_pages.py turns these into pages on the main site
        GHOST_DATA.append({
            "slug": slug, "team_id": team_id, "title": title, "description": description, "heading": f"{full} {label}",
            "intro": escape(intro), "meta": meta, "season": SEASON_LONG, "ld": ld, "more": more,
            "schedule": build_schedule_rows(schedule, team_page_slugs_by_id),
            "roster": build_roster_section(team_id, players, seo_players), "plays": bool(schedule), "school": school_name, "logo": team.get("logo_url"),
            "color": school.get("display_color"), "alt": school.get("alt_color"), "gender": gender, "division": division or "Unclassified",
        })
    return slug, html, (done[-1]["date"] if done else None)


# ================== PLAYER PAGES ==================

def build_player_page(sp, template, team_page_slugs_by_id):
    """Basketball only so far. sp['data']: n name, g gender, gy grad year,
    s [season, team_id, school, games, ppg, rpg, apg, spg, bpg], a honors,
    l latest season's games."""
    d = sp["data"]
    name, gender = d["n"], d.get("g") or ""
    seasons, log, honors = d["s"], d["l"], d["a"]
    lab = lambda y: f"{y - 1}-{str(y)[2:]}"
    school = seasons[0][2] if seasons else next((a[3] for a in honors if a[3]), None)
    if not school:
        return None
    f1 = lambda v: "\u2014" if v is None else f"{float(v):.1f}"
    bits = []
    if seasons:
        y, tid, sch, gp, ppg, rpg, apg = seasons[0][:7]
        now = y == _default_season_year()
        line = f"{name} {'plays' if now else 'played'} basketball for {sch} in Maine"
        if d.get("gy"):
            line += f" (class of {d['gy']})"
        bits.append(line + ".")
        av = [f"{f1(v)} {w}" for v, w in ((ppg, "points"), (rpg, "rebounds"), (apg, "assists")) if v is not None]
        if av:
            bits.append(f"{'Averaging' if now else 'Averaged'} {', '.join(av)} over {gp} game{'s' if gp != 1 else ''} with stats in {lab(y)}.")
    else:
        bits.append(f"{name} played basketball for {school} in Maine.")
    if honors:
        show = [a for a in honors][:3]
        bits.append("Honors include " + ", ".join(f"{a[1]}{' ' + a[2] if a[2] and len(a[2]) < 30 else ''}{' (' + lab(a[0]) + ')' if a[0] else ''}" for a in show) + ".")
    intro = " ".join(bits)
    title = f"{name} | {school} {gender} Basketball Stats" + (f" {lab(seasons[0][0])}" if seasons else " & Honors")
    canonical = f"{BASE_URL}/players/{sp['slug']}.html"

    def link(tid, nm):
        return f'<a href="/teams/{team_page_slugs_by_id[tid]}.html">{escape(nm)}</a>' if tid in team_page_slugs_by_id else escape(nm)

    def table(head, rows):
        return ("    <table>\n      <thead><tr>" + "".join(f'<th scope="col">{h}</th>' for h in head) + "</tr></thead>\n      <tbody>\n"
                + "\n".join("        <tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "\n      </tbody>\n    </table>")

    parts = []
    if seasons:
        parts.append("    <h2>Regular Season Averages</h2>\n" + table(["Season", "Team", "GP", "PPG", "RPG", "APG", "SPG", "BPG"],
                     [[lab(x[0]), link(x[1], x[2]), x[3]] + [f1(v) for v in x[4:9]] for x in seasons]))
    if log:
        c = lambda v: "\u2014" if v is None else (int(v) if float(v) == int(float(v)) else v)
        rows = []
        for dt, opp, home, us, them, tour, pts, reb, ast, oid in log:
            res = "" if us is None or them is None else f"{'W' if us > them else 'L' if us < them else 'T'} {us}-{them}"
            rows.append([nice_date(dt), f"{'vs' if home or tour else 'at'} {link(oid, opp)}", res, c(pts), c(reb), c(ast)])
        parts.append(f"    <h2>{lab(d['my'])} Game Log</h2>\n" + table(["Date", "Opponent", "Result", "PTS", "REB", "AST"], rows))
    if honors:
        parts.append("    <h2>Honors</h2>\n    <ul>\n" + "\n".join(
            f"      <li>{escape(' '.join(str(x) for x in (lab(a[0]) if a[0] else '', a[1]) if x))}{' &mdash; ' + escape(a[2]) if a[2] else ''}</li>" for a in honors) + "\n    </ul>")

    ld = {"@context": "https://schema.org", "@type": "ProfilePage", "url": canonical,
          "mainEntity": {"@type": "Person", "name": name, "affiliation": {"@type": "SportsTeam", "name": f"{school} {gender} Basketball", "sport": "Basketball"}}}
    if honors:
        ld["mainEntity"]["award"] = [a[1] for a in honors]
    return template.safe_substitute(
        title=escape(title), description=escape(intro), canonical=canonical, name=escape(name), intro=escape(intro),
        crumb=(link(seasons[0][1], f"{school} {gender} Basketball") if seasons else escape(school)), sections="\n".join(parts),
        slug=sp["slug"], json_ld=json.dumps(ld, indent=2).replace("</", "<\\/"))


# ================== MAIN ==================

def main():
    # Writing into the repo, so confirm it's actually there. Without this, a
    # renamed or moved folder would silently create a new empty tree and the
    # run would look successful while the live site never changed.
    if not os.path.isdir(OUTPUT_ROOT):
        raise SystemExit(
            f"Output folder not found: {OUTPUT_ROOT}\n"
            "This should be the apptest repo. If it moved, set SEO_OUTPUT_ROOT "
            "to the new path."
        )

    rankings_dir = os.path.join(OUTPUT_ROOT, "rankings")
    teams_dir = os.path.join(OUTPUT_ROOT, "teams")
    os.makedirs(rankings_dir, exist_ok=True)
    os.makedirs(teams_dir, exist_ok=True)
    players_dir = os.path.join(OUTPUT_ROOT, "players")
    os.makedirs(players_dir, exist_ok=True)

    with open(RANKINGS_TEMPLATE_PATH) as f:
        rankings_template = Template(f.read())
    with open(TEAM_TEMPLATE_PATH) as f:
        team_template = Template(f.read())
    with open(PLAYER_TEMPLATE_PATH) as f:
        player_template = Template(f.read())

    cycle_id = fetch_current_cycle_id()

    all_divisions = []
    team_page_slugs_by_id = {}
    total_team_pages = 0
    this_season = SEASON_YEAR
    schools = fetch_schools()
    seo_players = fetch_seo_players()
    team_urls, school_teams, pending = [], {}, []

    for sport_config in SPORTS:
        print(f"\n=== {sport_config['display_name']} ===")
        use_season(this_season)
        games = fetch_games(sport_config["sport_id"])
        if not games:
            use_season(this_season - 1)
            games = fetch_games(sport_config["sport_id"])
            print(f"  not started yet, showing {SEASON_LABEL}")

        # Fetched ONCE per sport, reused by both page types below
        teams_by_id = fetch_teams(sport_config["sport_id"])
        rankings_by_team = fetch_rankings(teams_by_id)
        print(f"  {len(teams_by_id)} teams, {len(rankings_by_team)} rated")

        if sport_config["classification_source"] == "relational":
            class_lookup = fetch_basketball_class_lookup(sport_config["sport_id"], cycle_id)
        else:
            class_lookup = {}

        # Slugs are pure functions of team data, so they can be computed up
        # front — before either page type gets built — rather than only
        # becoming known after a team's own page happens to get written.
        # That's what lets rankings pages link straight to team pages
        # instead of only being able to fall back to team.html.
        excluded = set(sport_config["exclude_classes"])
        if sport_config["build_team_pages"]:
            for team_id, team in teams_by_id.items():
                class_name, region = (class_lookup.get(team_id) or (None, None)) if sport_config["classification_source"] == "relational" else (team.get("team_class"), team.get("team_region"))
                if class_name in excluded:
                    continue
                team_page_slugs_by_id[team_id] = compute_team_slug(sport_config, team)
                school_teams.setdefault(team["school_name"], []).append((sport_label(team["gender"], sport_config["display_name"]), team_page_slugs_by_id[team_id], team_id))

        # --- Rankings pages ---
        groups = group_by_division(sport_config, teams_by_id, rankings_by_team, class_lookup)
        for (class_name, gender, region), group_rows in groups.items():
            slug, html = build_rankings_page(sport_config, class_name, gender, region, group_rows, rankings_template, team_page_slugs_by_id)
            path = os.path.join(rankings_dir, f"{slug}.html")
            with open(path, "w") as f:
                f.write(html)
            print(f"  wrote rankings/{slug}.html ({len(group_rows)} teams)")
            all_divisions.append({
                "sport_key": sport_config["key"], "sport_display_name": sport_config["display_name"],
                "class_order": sport_config["class_order"], "class_name": class_name,
                "gender": gender, "region": region, "slug": slug, "count": len(group_rows),
                "team_ids": [r["team_id"] for r in group_rows],
                "changed": max((rankings_by_team[r["team_id"]]["snapshot_date"] or "" for r in group_rows), default=None),
            })

        # Team pages wait until every sport is read, so each can link to the
        # school's other teams.
        if sport_config["build_team_pages"]:
            print(f"  {len(games)} games loaded")
            division_of = {t: d["slug"] for d in all_divisions if d["sport_key"] == sport_config["key"] for t in d["team_ids"]}
            pending.append((SEASON_YEAR, sport_config, teams_by_id, rankings_by_team, class_lookup, games,
                            fetch_players(sport_config["sport_id"]), fetch_coaches(), division_of))

    for year, sport_config, teams_by_id, rankings_by_team, class_lookup, games, players_by_team, coaches, division_of in pending:
        use_season(year)
        excluded = set(sport_config["exclude_classes"])
        played = {g["home_team_id"] for g in games} | {g["away_team_id"] for g in games}
        written = 0
        for team_id, team in teams_by_id.items():
            class_name, region = (class_lookup.get(team_id) or (None, None)) if sport_config["classification_source"] == "relational" else (team.get("team_class"), team.get("team_region"))
            if class_name in excluded:
                continue
            slug, html, last = build_team_page(
                sport_config, team_id, team, class_name, region, rankings_by_team.get(team_id),
                build_schedule_for_team(team_id, games, teams_by_id), players_by_team.get(team_id, []), team_template,
                team_page_slugs_by_id, schools.get(team["school_name"]) or {}, coaches.get(team_id), seo_players,
                division_of.get(team_id), [(n, sl) for n, sl, tid in school_teams[team["school_name"]] if tid != team_id])
            with open(os.path.join(teams_dir, f"{slug}.html"), "w") as f:
                f.write(html)
            written += 1
            if team_id in played:              # a team with no games is not worth sending Google to
                team_urls.append((f"{BASE_URL}/teams/{slug}.html", last))
        total_team_pages += written
        print(f"  {sport_config['display_name']}: wrote {written} team pages")
    use_season(this_season)

    # --- Player pages ---
    player_urls = []
    for sp in seo_players.values():
        if not sp["page"]:
            continue
        html = build_player_page(sp, player_template, team_page_slugs_by_id)
        if not html:
            continue
        with open(os.path.join(players_dir, f"{sp['slug']}.html"), "w") as f:
            f.write(html)
        player_urls.append((sp["data"].get("my") or 0, f"{BASE_URL}/players/{sp['slug']}.html", sp["updated_at"]))
    player_urls.sort(key=lambda x: (-x[0], x[1]))
    print(f"\nwrote {len(player_urls)} player pages")

    hub_html = build_hub_page(all_divisions)
    with open(os.path.join(rankings_dir, "index.html"), "w") as f:
        f.write(hub_html)
    print(f"\nwrote rankings/index.html (hub linking to {len(all_divisions)} divisions)")

    newest = max((d["changed"] or "" for d in all_divisions), default=None)
    sitemap_xml = build_sitemap(
        [(f"{BASE_URL}/rankings/", newest)] + [(f"{BASE_URL}/rankings/{d['slug']}.html", d["changed"]) for d in all_divisions]
        + team_urls + [(u, c) for _, u, c in player_urls])
    with open(os.path.join(OUTPUT_ROOT, "sitemap.xml"), "w") as f:
        f.write(sitemap_xml)
    print("wrote sitemap.xml")

    if os.environ.get("GHOST_DATA_FILE"):
        with open(os.environ["GHOST_DATA_FILE"], "w") as f:
            json.dump(GHOST_DATA, f)

    print(f"\nTotal: {len(all_divisions)} rankings pages, {total_team_pages} team pages, {len(player_urls)} player pages")
    print(f"Written into: {OUTPUT_ROOT}")


if __name__ == "__main__":
    main()
