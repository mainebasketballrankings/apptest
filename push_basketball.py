#!/usr/bin/env python3
"""
MBR Basketball Push Script — 2026-27 season (season_year = 2027)
=================================================================

ONE script, ONE run, both genders:

    Power Rankings Boys 26-27.xlsm (or .xlsx)   →  Boys basketball
    Power Rankings Girls 26-27.xlsx (or .xlsm)  →  Girls basketball

    SILK tab       →  rankings_snapshots (+ teams, only if a school is new)
    ALL GAMES tab  →  games (+ tournament_slots for TBD bracket rows)

Run it nightly:

    python3 push_basketball.py

Useful flags:
    --dry-run             parse + report, write nothing
    --games-only          skip rankings
    --rankings-only       skip games
    --gender boys|girls   one workbook only
    --force               bypass the "is the workbook actually this season?" guard
    --xlsx-dir DIR        read workbooks from somewhere other than ~/Downloads
    --no-seo              skip regenerating the static SEO pages

Built from push_fall.py. What's different for basketball
--------------------------------------------------------
* Scheduled games are UPDATED IN PLACE, never cleared and reinserted.
  The nightly picks contest stores game ids (picks_slates, picks), and those
  tables cascade-delete with the game, so the fall approach of wiping every
  scheduled row and inserting it again would silently erase everyone's picks.
  Only rows that have disappeared from the workbook (a date moved, a game was
  removed) are deleted, and never one that picks, lineups or stats point at.
* A game marked postponed on the scoreboard stays postponed until Excel gives
  it a score or it drops off the schedule.
* SILK columns are found by header name, not position. The boys and girls
  SILK tabs differ (girls has five extra bracket columns before W/L).
* Class/region: basketball classifications live in team_classifications, so
  this script does NOT write teams.team_class. It stores the SILK class on the
  snapshot (rankings_snapshots.team_class / team_region) and prints any school
  whose SILK class disagrees with the current classification cycle.
* Tournament odds: if simulate_* has written odds (they carry "as_of"), those
  are carried forward. Otherwise the SILK Play-In … Gold Ball columns are used.
* Summer-league rows (is_summer) are never touched.
"""

import argparse
import datetime as _dt
import os
import re
import time
from collections import defaultdict, Counter
from datetime import date, datetime

import openpyxl
from supabase import create_client


# ── Retry transient gateway errors (same as push_fall.py) ─────────────────────
def _install_retry(attempts=5, base_delay=2.0):
    try:
        import postgrest._sync.request_builder as rb
    except Exception:
        return
    def transient(e):
        code = str(getattr(e, "code", "") or "")
        text = str(e)
        return (code in {"520", "521", "522", "523", "524", "502", "503", "504"}
                or "JSON could not be generated" in text
                or "Connection" in type(e).__name__ or "Timeout" in type(e).__name__
                or "RemoteProtocolError" in type(e).__name__)
    for name in dir(rb):
        cls = getattr(rb, name)
        if not isinstance(cls, type) or "execute" not in cls.__dict__:
            continue
        orig = cls.__dict__["execute"]
        def wrapped(self, *a, _orig=orig, **k):
            for i in range(attempts):
                try:
                    return _orig(self, *a, **k)
                except Exception as e:
                    if i == attempts - 1 or not transient(e):
                        raise
                    wait = base_delay * (2 ** i)
                    print(f"  … Supabase hiccup ({type(e).__name__}), retrying in {wait:.0f}s")
                    time.sleep(wait)
        cls.execute = wrapped

_install_retry()

# ── Config ────────────────────────────────────────────────────────────────────
SUPABASE_URL = "https://vtwupenqieesoktonbzg.supabase.co"
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY") or ""

SEASON_YEAR   = 2027                 # 26-27 school year
SEASON_START  = "2026-12-01"         # first regular-season games
SEASON_END    = "2027-03-31"         # latest (Gold Balls are early March)
SNAPSHOT_DATE = date.today().isoformat()

XLSX_DIR = os.path.expanduser("~/Downloads")
SPORT_ID = "b31ab283-b28e-4ba8-9684-b1cf30cea219"

SPORTS = {
    "boys": {
        "gender": "Boys",
        "files": ["Power Rankings Boys 26-27.xlsm", "Power_Rankings_Boys_26-27.xlsm",
                  "Power Rankings Boys 26-27.xlsx", "Power_Rankings_Boys_26-27.xlsx"],
    },
    "girls": {
        "gender": "Girls",
        "files": ["Power Rankings Girls 26-27.xlsm", "Power_Rankings_Girls_26-27.xlsm",
                  "Power Rankings Girls 26-27.xlsx", "Power_Rankings_Girls_26-27.xlsx"],
    },
}
GAMES_TAB = "ALL GAMES"

# ── SILK: columns found by header (row 1) ─────────────────────────────────────
# First match wins, so the girls tab's second "Play-In … Gold Ball" block
# (Y/X progress markers) is ignored in favour of the probabilities.
SILK_HEADERS = {
    "team": "Team", "class": "Class", "games": "G", "ewins": "eWins",
    "avg_pf": "avPF", "avg_pa": "avPA", "avg_diff": "Diff",
    "sos": "SOS", "sos_rank": "SOS Rnk",
    "pct_perfect": "%Heals", "vs_top_50": "%Heals v Top 50", "vs_top_25": "%Heals v Top 25",
    "mheals": "mHeals", "mheals_18": "mHeals/18",
    "proj_record": "Proj W-L", "signature_win": "Signature Win",
    "wins": "W", "losses": "L",
    "odds_play_in": "Play-In", "odds_quarters": "Quarters", "odds_semis": "Semis",
    "odds_regionals": "Regionals", "odds_gold_ball": "Gold Ball",
}
SILK_REQUIRED = ["team", "class", "mheals", "mheals_18", "wins", "losses"]
ODDS_KEYS = {"odds_play_in": "play_in", "odds_quarters": "quarters", "odds_semis": "semis",
             "odds_regionals": "regionals", "odds_gold_ball": "gold_ball"}

# ── ALL GAMES column map — identical in both workbooks (checked against row 4) ─
G = {
    "game_code": 1, "sch_date": 2, "play_date": 3,
    "home": 4, "home_score": 5, "away": 6, "away_score": 7,
    "neutral": 8, "site": 9,
    "win_prob": 11,          # GameDay projected home win %
    "pick_team": 13, "spread": 14,
    "actual_win_prob": 19,   # post-game
    "game_time": 47,
    "stax_index": 57,
}
# Either name is fine: the boys workbook's macro renames some headers.
G_HEADER_CHECK = {4: ("Home", "HomeTeam"), 6: ("Away", "AwayTeam"),
                  11: ("GameDay", "WinProb"), 13: ("GameDay",),
                  47: ("Game Time",), 57: ("Stax Index",)}
GAMES_FIRST_ROW = 4          # 0-based: header is row 4, games start on row 5

PLACEHOLDER_TEAMS = {"bye", "tbd", "tba", "tbc", ""}

# ── Tournament code parsing (as push_fall.py, plus Class S) ───────────────────
ROUND_TOKENS = [
    ("playin",  "Play-In"),
    ("prelim",  "Play-In"),
    ("quarter", "Quarterfinal"),
    ("qrt",     "Quarterfinal"),
    ("sem",     "Semifinal"),
    ("reg",     "Regional Final"),
    ("gold",    "Gold Ball"),
    ("gb",      "Gold Ball"),
]
CLASS_TOKENS = [("aa", "AA"), ("a", "A"), ("b", "B"), ("c", "C"), ("d", "D"), ("s", "S")]
REGION_TOKENS = [("north", "North"), ("south", "South")]

CODE_RE = re.compile(
    r"^(?P<prefix>[A-Za-z0-9]*?)(?P<round>" + "|".join(t for t, _ in ROUND_TOKENS) + r")",
    re.IGNORECASE,
)


def parse_game_code(code):
    """'ANorthQuarter512' → ('A', 'North', 'Quarterfinal'). Non-tournament → (None,)*3"""
    if not code:
        return None, None, None
    code = str(code).strip()
    if not code or code[:5].isdigit():          # regular season: date-serial prefix
        return None, None, None
    m = CODE_RE.match(code)
    if not m:
        return None, None, None
    round_val = next(label for tok, label in ROUND_TOKENS if tok == m.group("round").lower())
    prefix = m.group("prefix")
    if prefix.lower() == "tchamp":
        return "TChamp", None, round_val
    p = prefix.lower()
    region_val = None
    for tok, label in REGION_TOKENS:
        if p.endswith(tok):
            region_val = label
            p = p[: -len(tok)]
            break
    class_val = next((label for tok, label in CLASS_TOKENS if p == tok), None)
    return class_val, region_val, round_val


def code_seeds(code):
    """'ANorthPlayin512' -> ('Play-In', 5, 12); see push_fall.py."""
    m = CODE_RE.match(str(code or "").strip())
    if not m:
        return None, None, None
    round_val = next(label for tok, label in ROUND_TOKENS if tok == m.group("round").lower())
    if round_val not in ("Play-In", "Quarterfinal"):
        return round_val, None, None
    d = re.sub(r"\D", "", str(code)[m.end():])
    if len(d) < 2 or d[0] == "0" or d[1] == "0":
        return round_val, None, None
    return round_val, int(d[0]), int(d[1:])


def assign_seeds(games):
    seed, weak = {}, {}
    for g in games:
        if not g["is_tournament"]:
            continue
        rnd, hs, as_ = code_seeds(g["game_code"])
        if hs is None:
            continue
        h, a = (g["sport_key"], g["home_name"]), (g["sport_key"], g["away_name"])
        if rnd == "Play-In":
            seed[h], seed[a] = hs, as_
        else:
            seed.setdefault(h, hs)
            weak.setdefault(a, as_)
    for k, v in weak.items():
        seed.setdefault(k, v)
    n = 0
    for g in games:
        if not g["is_tournament"]:
            continue
        g["home_seed"] = seed.get((g["sport_key"], g["home_name"]))
        g["away_seed"] = seed.get((g["sport_key"], g["away_name"]))
        n += g["home_seed"] is not None and g["away_seed"] is not None
    return n


def build_event(class_val, region_val, round_val):
    if not round_val:
        return None
    if class_val == "TChamp":
        return f"Tournament of Champions · {round_val}"
    if round_val == "Gold Ball":
        return f"Class {class_val} · Gold Ball" if class_val else "Gold Ball"
    if class_val and region_val:
        return f"{class_val} {region_val} · {round_val}"
    if class_val:
        return f"{class_val} · {round_val}"
    return round_val


# ── Value coercion ────────────────────────────────────────────────────────────
def safe_float(val, default=None):
    if val is None or isinstance(val, bool):
        return default
    if isinstance(val, str):
        if val.startswith("#"):
            return default
        val = val.strip()
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def safe_int(val, default=None):
    f = safe_float(val)
    return default if f is None else int(round(f))


def safe_str(val):
    if val is None:
        return None
    s = str(val).strip()
    return None if (not s or s.startswith("#")) else s


def rnd(v, n):
    return round(v, n) if v is not None else None


def parse_date(val):
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    if isinstance(val, str):
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
            try:
                return datetime.strptime(val.strip(), fmt).date().isoformat()
            except ValueError:
                pass
    return None


def parse_time(val):
    if val is None:
        return None
    if isinstance(val, _dt.time):
        return val.strftime("%H:%M:%S")
    if isinstance(val, datetime):
        return val.time().strftime("%H:%M:%S")
    s = str(val).replace("\xa0", " ").strip().upper()
    if not s or ":" not in s:
        return None
    for fmt in ("%I:%M%p", "%I:%M %p", "%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).time().strftime("%H:%M:%S")
        except ValueError:
            pass
    return None


def split_class(raw):
    """'A North' → ('A', 'North');  'S' → ('S', None);  blank/0/# → (None, None)"""
    s = safe_str(raw)
    if not s or s == "0":
        return None, None
    parts = s.split()
    return parts[0], (parts[1] if len(parts) > 1 else None)


def resolve_xlsx(names, xlsx_dir):
    for n in names:
        p = os.path.join(xlsx_dir, n)
        if os.path.exists(p):
            return p
    tried = "\n    ".join(os.path.join(xlsx_dir, n) for n in names)
    raise SystemExit(f"ERROR: workbook not found. Tried:\n    {tried}")


# ── SILK reader ───────────────────────────────────────────────────────────────
def read_silk(wb, sport_key):
    ws = wb["SILK"]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    col = {}
    for key, label in SILK_HEADERS.items():
        idx = next((i for i, h in enumerate(header)
                    if isinstance(h, str) and h.strip() == label), None)
        col[key] = idx
    missing = [k for k in SILK_REQUIRED if col.get(k) is None]
    if missing:
        raise SystemExit(f"ERROR: SILK ({sport_key}) is missing column(s): "
                         + ", ".join(SILK_HEADERS[k] for k in missing))

    def cell(row, key):
        i = col.get(key)
        return row[i] if i is not None and len(row) > i else None

    records = []
    for row in rows:
        team = cell(row, "team")
        if not isinstance(team, str) or not team.strip():
            continue
        cls, region = split_class(cell(row, "class"))
        records.append({
            "sport_key":     sport_key,
            "school_name":   team.strip(),
            "class":         safe_str(cell(row, "class")),
            "team_class":    cls,
            "team_region":   region,
            "games":         safe_int(cell(row, "games")),
            "avg_pf":        safe_float(cell(row, "avg_pf")),
            "avg_pa":        safe_float(cell(row, "avg_pa")),
            "avg_diff":      safe_float(cell(row, "avg_diff")),
            "sos":           safe_float(cell(row, "sos")),
            "sos_rank":      safe_int(cell(row, "sos_rank")),
            "pct_perfect":   safe_float(cell(row, "pct_perfect")),
            "vs_top_50":     safe_float(cell(row, "vs_top_50")),
            "vs_top_25":     safe_float(cell(row, "vs_top_25")),
            "mheals":        safe_float(cell(row, "mheals")),
            "mheals_18":     safe_float(cell(row, "mheals_18")),
            "proj_record":   safe_str(cell(row, "proj_record")),
            "signature_win": safe_str(cell(row, "signature_win")),
            "wins":          safe_int(cell(row, "wins"), 0),
            "losses":        safe_int(cell(row, "losses"), 0),
            "silk_odds":     {v: safe_float(cell(row, k)) for k, v in ODDS_KEYS.items()
                              if col.get(k) is not None},
        })
    return records


def compute_ranks(records):
    """rank_overall within each gender, rank_class within each gender + class."""
    by_sport = defaultdict(list)
    for r in records:
        by_sport[r["sport_key"]].append(r)
    for group in by_sport.values():
        for i, r in enumerate(sorted(group, key=lambda x: x["mheals"] or 0, reverse=True)):
            r["rank_overall"] = i + 1
        by_class = defaultdict(list)
        for r in group:
            by_class[r["team_class"] or "Unknown"].append(r)
        for cls_group in by_class.values():
            for i, r in enumerate(sorted(cls_group, key=lambda x: x["mheals"] or 0, reverse=True)):
                r["rank_class"] = i + 1
    return records


# ── ALL GAMES reader ──────────────────────────────────────────────────────────
def check_games_header(ws, sport_key):
    for i, row in enumerate(ws.iter_rows(min_row=4, max_row=4, max_col=60, values_only=True)):
        bad = [f"col {c}: expected '{' or '.join(want)}', found '{row[c] if len(row) > c else None}'"
               for c, want in G_HEADER_CHECK.items()
               if len(row) <= c or str(row[c] or "").strip() not in want]
        if bad:
            raise SystemExit(f"ERROR: {sport_key} ALL GAMES layout changed — "
                             + "; ".join(bad) + "\n  Update G in push_basketball.py.")


def read_games(wb, sport_key):
    cfg = SPORTS[sport_key]
    ws = wb[GAMES_TAB]
    check_games_header(ws, sport_key)
    games = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i < GAMES_FIRST_ROW:
            continue
        cell = lambda idx: row[idx] if len(row) > idx else None
        home_name, away_name = cell(G["home"]), cell(G["away"])
        if not isinstance(home_name, str) or not isinstance(away_name, str):
            continue
        home_name, away_name = home_name.strip(), away_name.strip()
        if home_name.lower() in PLACEHOLDER_TEAMS or away_name.lower() in PLACEHOLDER_TEAMS:
            continue
        if home_name.startswith("#") or away_name.startswith("#"):
            continue                                   # #REF! bracket rows
        if home_name.lower() in ("home", "hometeam") and away_name.lower() in ("away", "awayteam"):
            continue                                   # repeated header row
        game_date = parse_date(cell(G["play_date"])) or parse_date(cell(G["sch_date"]))
        if not game_date:
            continue

        game_code = safe_str(cell(G["game_code"])) or ""
        cls, region, round_val = parse_game_code(game_code)
        home_score = safe_int(cell(G["home_score"]))
        away_score = safe_int(cell(G["away_score"]))
        status = "final" if (home_score is not None and away_score is not None) else "scheduled"

        games.append({
            "sport_key":       sport_key,
            "gender":          cfg["gender"],
            "game_code":       game_code,
            "home_name":       home_name,
            "away_name":       away_name,
            "game_date":       game_date,
            "home_score":      home_score,
            "away_score":      away_score,
            "is_neutral":      bool(safe_str(cell(G["neutral"]))),
            "location":        safe_str(cell(G["site"])),
            "status":          status,
            "game_number":     None,
            "pick_team":       safe_str(cell(G["pick_team"])),
            "spread":          rnd(safe_float(cell(G["spread"])), 2),
            "win_prob":        rnd(safe_float(cell(G["win_prob"])), 4),
            "actual_win_prob": rnd(safe_float(cell(G["actual_win_prob"])), 4),
            "game_time":       parse_time(cell(G["game_time"])),
            "stax_index":      rnd(safe_float(cell(G["stax_index"])), 2),
            "event":           build_event(cls, region, round_val),
            "is_tournament":   round_val is not None,
        })
    return games


def read_slots(wb, sport_key):
    """TBD bracket rows that already have a date/site → tournament_slots."""
    cfg = SPORTS[sport_key]
    ws = wb[GAMES_TAB]
    key_of = {"Play-In": "play_in", "Quarterfinal": "quarters", "Semifinal": "semis",
              "Regional Final": "regional", "Gold Ball": "gold_ball"}
    out = []
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i < GAMES_FIRST_ROW:
            continue
        cell = lambda idx: row[idx] if len(row) > idx else None
        code = safe_str(cell(G["game_code"])) or ""
        cls, region, round_val = parse_game_code(code)
        if not round_val or round_val not in key_of or not cls or cls == "TChamp":
            continue
        names = [str(cell(G[k]) or "").strip().lower() for k in ("home", "away")]
        if not any(n in PLACEHOLDER_TEAMS for n in names):
            continue
        game_date = parse_date(cell(G["play_date"])) or parse_date(cell(G["sch_date"]))
        site = safe_str(cell(G["site"]))
        if not game_date and not site:
            continue
        if game_date and not (SEASON_START <= game_date <= SEASON_END):
            continue
        m = CODE_RE.match(code)
        out.append({
            "sport_id": SPORT_ID, "gender": cfg["gender"], "season_year": SEASON_YEAR,
            "game_code": code, "team_class": cls, "team_region": region,
            "round": key_of[round_val], "slot": re.sub(r"\D", "", code[m.end():]) if m else "",
            "game_date": game_date, "game_time": parse_time(cell(G["game_time"])),
            "location": site, "is_neutral_site": bool(safe_str(cell(G["neutral"]))),
        })
    return out


def assign_game_numbers(games):
    """DH-flagged rows are #2; otherwise repeated matchups number by date."""
    matchups = defaultdict(list)
    for g in games:
        if "DH" in (g["game_code"] or ""):
            g["game_number"] = 2
        else:
            matchups[(g["home_name"].lower(), g["away_name"].lower(), g["sport_key"])].append(g)
    for group in matchups.values():
        group.sort(key=lambda x: x["game_date"] or "9999-99-99")
        for i, g in enumerate(group):
            g["game_number"] = i + 1
    return games


# ── Supabase helpers ──────────────────────────────────────────────────────────
def paged(query_fn, page_size=1000):
    out, page = [], 0
    while True:
        resp = query_fn(page * page_size, (page + 1) * page_size - 1)
        if not resp.data:
            break
        out.extend(resp.data)
        if len(resp.data) < page_size:
            break
        page += 1
    return out


def load_teams(sb):
    """(canonical map, coach-owned names, team_id → gender) for basketball."""
    rows = paged(lambda lo, hi: sb.table("teams")
                 .select("id,school_name,gender,owner_id")
                 .eq("sport_id", SPORT_ID).order("id").range(lo, hi).execute())
    canonical, owned, gender_of = {}, set(), {}
    for t in rows:
        key = (t["school_name"], t["gender"])
        gender_of[t["id"]] = t["gender"]
        if t.get("owner_id") is None:
            canonical[key] = t["id"]
        else:
            owned.add(key)
    return canonical, owned, gender_of


def ensure_team(sb, canonical, owned, name, gender, dry=False):
    """team_id, or None if the name only exists as a coach-owned team."""
    key = (name, gender)
    if key in canonical:
        return canonical[key]
    if key in owned:
        print(f"  !! SKIP '{name}' ({gender}) — name belongs to a coach-owned team, not creating")
        return None
    if dry:
        print(f"  [dry] would create team: {name} ({gender})")
        canonical[key] = f"dry-{name}-{gender}"
        return canonical[key]
    resp = sb.table("teams").insert({"school_name": name, "sport_id": SPORT_ID,
                                     "gender": gender, "active": True}).execute()
    canonical[key] = resp.data[0]["id"]
    print(f"  + created team: {name} ({gender}) — add it to team_classifications")
    return canonical[key]


def check_classifications(sb, records, canonical):
    """Print schools whose SILK class differs from the current classification cycle."""
    try:
        rows = paged(lambda lo, hi: sb.table("team_classifications")
                     .select("team_id,classes(name),regions(name),classification_cycles!inner(is_current)")
                     .eq("classification_cycles.is_current", True).range(lo, hi).execute())
    except Exception as e:
        print(f"  (couldn't read team_classifications: {e})")
        return
    cur = {}
    for r in rows:
        cls = (r.get("classes") or {}).get("name")
        reg = (r.get("regions") or {}).get("name") if isinstance(r.get("regions"), dict) else None
        cur[r["team_id"]] = (cls, reg)
    diffs, missing = [], []
    for r in records:
        tid = canonical.get((r["school_name"], SPORTS[r["sport_key"]]["gender"]))
        if not tid:
            continue
        if tid not in cur:
            missing.append(f"{r['school_name']} ({r['sport_key']})")
        elif cur[tid][0] != r["team_class"]:
            diffs.append(f"{r['school_name']} ({r['sport_key']}): SILK {r['class']}, "
                         f"classifications {cur[tid][0]}")
    if diffs:
        print(f"  ! {len(diffs)} school(s) where SILK class ≠ current classification:")
        for d in diffs[:20]:
            print(f"    {d}")
    if missing:
        print(f"  ! {len(missing)} school(s) with no current classification row: "
              + ", ".join(missing[:15]) + (" …" if len(missing) > 15 else ""))


# ── Rankings push ─────────────────────────────────────────────────────────────
def push_rankings(sb, records, canonical, owned, dry=False):
    print(f"\n── Rankings ({SNAPSHOT_DATE}) ─────────────────────────────────")

    # Simulation odds (marked with "as_of") are carried forward; workbook odds
    # are only used for a team the simulation hasn't covered.
    prev = {}
    if not dry:
        ids = [t for t in set(canonical.values()) if not str(t).startswith("dry-")]
        for i in range(0, len(ids), 100):
            resp = (sb.table("rankings_snapshots")
                    .select("team_id,snapshot_date,tournament_odds,wl_distribution")
                    .eq("season_year", SEASON_YEAR).in_("team_id", ids[i:i + 100])
                    .order("snapshot_date", desc=True).execute())
            for row in resp.data or []:
                o = row.get("tournament_odds")
                if row["team_id"] not in prev and isinstance(o, dict) and o.get("as_of"):
                    prev[row["team_id"]] = (o, row.get("wl_distribution"))
        print(f"  carrying forward simulation odds for {len(prev)} teams")

    rows = []
    for r in records:
        gender = SPORTS[r["sport_key"]]["gender"]
        team_id = ensure_team(sb, canonical, owned, r["school_name"], gender, dry=dry)
        if not team_id:
            continue
        wins, losses = r["wins"] or 0, r["losses"] or 0
        snap = {
            "team_id":       team_id,
            "season_year":   SEASON_YEAR,
            "snapshot_date": SNAPSHOT_DATE,
            "rank_overall":  r.get("rank_overall"),
            "rank_class":    r.get("rank_class"),
            "pi":            r["mheals_18"],
            "heal_points":   r["mheals"],     # = DIRIGO (legacy column name)
            "dirigo":        r["mheals"],
            "mheals_18":     r["mheals_18"],
            "sos":           r["sos"],
            "sos_rank":      r["sos_rank"],
            "win_pct":       round(wins / (wins + losses), 4) if wins + losses else 0.0,
            "wins":          wins,
            "losses":        losses,
            "ties":          0,
            "avg_pf":        r["avg_pf"],
            "avg_pa":        r["avg_pa"],
            "avg_diff":      r["avg_diff"],
            "vs_top_25":     r["vs_top_25"],
            "vs_top_50":     r["vs_top_50"],
            "pct_perfect":   r["pct_perfect"],
            "proj_record":   r["proj_record"],
            "signature_win": r["signature_win"],
            "team_class":    r["team_class"],
            "team_region":   r["team_region"],
            "raw_data":      {"class": r["class"], "games": r["games"]},
        }
        if team_id in prev:
            snap["tournament_odds"], wl = prev[team_id]
            if wl:
                snap["wl_distribution"] = wl
        elif any(v is not None for v in r["silk_odds"].values()):
            snap["tournament_odds"] = dict(r["silk_odds"], source="workbook")
        rows.append(snap)

    if dry:
        print(f"  {len(rows)} snapshots (dry run)")
        return len(rows)
    # Same key set on every row of a batch, or PostgREST nulls the gaps.
    by_keys = defaultdict(list)
    for s in rows:
        by_keys[tuple(sorted(s))].append(s)
    for group in by_keys.values():
        for i in range(0, len(group), 200):
            sb.table("rankings_snapshots").upsert(
                group[i:i + 200], on_conflict="team_id,snapshot_date").execute()
    print(f"  {len(rows)} snapshots upserted")
    return len(rows)


# ── Games push ────────────────────────────────────────────────────────────────
OPTIONAL = ["pick_team", "spread", "game_time", "stax_index", "win_prob",
            "actual_win_prob", "event", "home_seed", "away_seed"]
REFERENCING = [("picks_slates", "picks contest slate"), ("picks", "contest picks"),
               ("game_lineups", "lineup"), ("game_stats", "stats"),
               ("game_stat_imports", "stat import"), ("game_events", "scorer events")]


def referenced_ids(sb, ids):
    """ids that another table points at → {id: reason}. Those are never deleted."""
    out = {}
    ids = list(ids)
    for table, why in REFERENCING:
        for i in range(0, len(ids), 100):
            try:
                resp = sb.table(table).select("game_id").in_("game_id", ids[i:i + 100]).execute()
            except Exception:
                continue
            for r in resp.data or []:
                out.setdefault(r["game_id"], why)
    return out


def push_games(sb, all_games, canonical, owned, gender_of, genders, dry=False):
    print(f"\n── Games (season_year {SEASON_YEAR}) ──────────────────────────")

    snaps = paged(lambda lo, hi: sb.table("rankings_snapshots")
                  .select("team_id,rank_overall,snapshot_date")
                  .eq("season_year", SEASON_YEAR)
                  .order("snapshot_date", desc=True).range(lo, hi).execute())
    snap_map = defaultdict(list)
    for s in snaps:
        snap_map[s["team_id"]].append((s["snapshot_date"], s["rank_overall"]))

    def rank_before(team_id, game_date):
        for d, r in snap_map.get(team_id, []):
            if d < game_date:
                return r
        return None

    existing = paged(lambda lo, hi: sb.table("games").select(
        "id,home_team_id,away_team_id,game_date,game_number,status,is_summer,is_preseason"
    ).eq("sport_id", SPORT_ID).eq("season_year", SEASON_YEAR)
     .is_("owner_id", "null").order("id").range(lo, hi).execute())
    # Preseason / scrimmage games scored before the season starts (e.g. Dexter
    # at John Bapst girls, 11/28) aren't in the workbook. Ignoring them here
    # means a regular-season meeting of the same two teams can never be
    # mistaken for that game and update or block it.
    existing = [g for g in existing if not g.get("is_summer")
                and not g.get("is_preseason")      # in-season exhibitions (Expo, 12/30) aren't in the workbook either
                and g["game_date"] >= SEASON_START
                and gender_of.get(g["home_team_id"]) in genders]
    print(f"  {len(existing)} existing rows for {SEASON_YEAR} ({', '.join(sorted(genders))})")

    by_key, finals_map = {}, {}
    for g in existing:
        k = (g["home_team_id"], g["away_team_id"], g["game_date"], g.get("game_number") or 1)
        by_key[k] = g
        if g["status"] == "final":
            finals_map.setdefault((g["home_team_id"], g["away_team_id"],
                                   g.get("game_number") or 1), g)

    touched = set()
    upserts = []
    updates = []            # (id, data)
    n_skip_live = n_stale = n_noteam = 0

    for g in all_games:
        home_id = ensure_team(sb, canonical, owned, g["home_name"], g["gender"], dry=dry)
        away_id = ensure_team(sb, canonical, owned, g["away_name"], g["gender"], dry=dry)
        if not home_id or not away_id:
            n_noteam += 1
            continue
        is_final = g["home_score"] is not None and g["away_score"] is not None
        key = (home_id, away_id, g["game_date"], g["game_number"])
        prior = by_key.get(key)

        record = {
            "sport_id":        SPORT_ID,
            "season_year":     SEASON_YEAR,
            "home_team_id":    home_id,
            "away_team_id":    away_id,
            "game_date":       g["game_date"],
            "game_number":     g["game_number"],
            "is_neutral_site": g["is_neutral"],
            "location":        g["location"],
            "is_tournament":   bool(g["is_tournament"]),
            "is_summer":       False,
            "status":          "final" if is_final else "scheduled",
        }
        if is_final:
            record["home_score"], record["away_score"] = g["home_score"], g["away_score"]
            hr, ar = rank_before(home_id, g["game_date"]), rank_before(away_id, g["game_date"])
            if hr is not None:
                record["home_rank"] = hr
            if ar is not None:
                record["away_rank"] = ar
        for k in OPTIONAL:
            if g.get(k) is not None:
                record[k] = g[k]

        if is_final:
            # Final already in the DB for this matchup: update that row, even if
            # Excel moved its date (same rule as push_fall.py).
            fk = (home_id, away_id, g["game_number"])
            ex = finals_map.get(fk)
            if ex:
                # A scheduled row left on the new date stays untouched, so it's
                # removed below as no longer in the workbook.
                touched.add(ex["id"])
                data = {k: v for k, v in record.items()
                        if k not in ("sport_id", "season_year", "home_team_id",
                                     "away_team_id", "game_number")}
                updates.append((ex["id"], data))
                continue
        else:
            if prior and prior["status"] in ("active", "final"):
                touched.add(prior["id"])
                n_skip_live += 1                 # scorer app / scoreboard got there first
                continue
            fk = (home_id, away_id, g["game_number"])
            if fk in finals_map:
                n_stale += 1
                print(f"  ~ skip {g['home_name']} v {g['away_name']} {g['game_date']} "
                      f"#{g['game_number']} — already final on {finals_map[fk]['game_date']}; "
                      f"update the play date/score in Excel")
                continue
            if prior and prior["status"] == "postponed":
                record.pop("status")             # keep the scoreboard's PPD
        if prior:
            touched.add(prior["id"])
        upserts.append(record)

    # A date changed in Excel: move the existing row to the new date instead of
    # inserting a second one. Keeps its id, so picks / slate entries on it survive
    # (and the old row isn't left behind because something references it).
    from datetime import date as _d
    movable = defaultdict(list)
    for g in existing:
        if g["id"] not in touched and g["status"] in ("scheduled", "postponed"):
            movable[(g["home_team_id"], g["away_team_id"], g.get("game_number") or 1)].append(g)
    kept, n_moved = [], 0
    for r in upserts:
        k4 = (r["home_team_id"], r["away_team_id"], r["game_date"], r["game_number"])
        cands = movable.get((r["home_team_id"], r["away_team_id"], r["game_number"]), [])
        if k4 in by_key or not cands:
            kept.append(r)
            continue
        new_d = _d.fromisoformat(r["game_date"])
        c = min(cands, key=lambda g: abs((_d.fromisoformat(g["game_date"]) - new_d).days))
        cands.remove(c)
        touched.add(c["id"])
        data = {k: v for k, v in r.items()
                if k not in ("sport_id", "season_year", "home_team_id", "away_team_id", "game_number")}
        data["status"] = "scheduled"
        data["new_date"] = None
        updates.append((c["id"], data))
        n_moved += 1
        print(f"  ↷ moved {c['game_date']} → {r['game_date']}  ({c['id'][:8]})")
    upserts = kept
    if n_moved:
        print(f"  {n_moved} game(s) moved to a new date in place")

    # Rows no longer in the workbook (date moved / game removed).
    leftovers = [g for g in existing if g["id"] not in touched
                 and g["status"] in ("scheduled", "postponed")]

    if dry:
        print(f"  [dry] would upsert {len(upserts)}, update {len(updates)} finals, "
              f"remove up to {len(leftovers)} rows no longer in the workbook")
        print(f"  {n_skip_live} left alone (live/final in DB), {n_stale} stale rescheduled "
              f"rows skipped, {n_noteam} skipped (no team)")
        return

    # Upserts keep the row id when the key already exists, so picks survive.
    by_keys = defaultdict(list)
    for r in upserts:
        by_keys[tuple(sorted(r))].append(r)
    for group in by_keys.values():
        for i in range(0, len(group), 200):
            sb.table("games").upsert(
                group[i:i + 200],
                on_conflict="sport_id,season_year,home_team_id,away_team_id,game_number,game_date"
            ).execute()
    for gid, data in updates:
        sb.table("games").update(data).eq("id", gid).execute()

    removed, kept = 0, []
    if leftovers:
        refs = referenced_ids(sb, [g["id"] for g in leftovers])
        for g in leftovers:
            if g["id"] in refs:
                kept.append((g, refs[g["id"]]))
                continue
            try:
                sb.table("games").delete().eq("id", g["id"]).execute()
                removed += 1
            except Exception as e:
                kept.append((g, f"delete failed: {e}"))
    print(f"  {len(upserts)} upserted, {len(updates)} finals updated, {removed} removed "
          f"(no longer in the workbook), {n_skip_live} left alone (live/final in DB), "
          f"{n_stale} stale rescheduled rows skipped, {n_noteam} skipped (no team)")
    if kept:
        print(f"  ! {len(kept)} row(s) are gone from the workbook but were kept because "
              f"something points at them — fix by hand if the game really moved:")
        for g, why in kept[:15]:
            print(f"    {g['game_date']}  game {g['id']}  ({why})")


def push_slots(sb, slots, dry=False):
    if not slots:
        return
    if dry:
        print(f"  [dry] would save {len(slots)} scheduled bracket slot(s) with TBD teams")
        return
    for i in range(0, len(slots), 200):
        sb.table("tournament_slots").upsert(
            [dict(x, updated_at=datetime.now().isoformat()) for x in slots[i:i + 200]],
            on_conflict="sport_id,gender,season_year,game_code").execute()
    print(f"  {len(slots)} scheduled bracket slot(s) with TBD teams saved")


# ── Season-window guard ───────────────────────────────────────────────────────
def check_season_window(all_games, force):
    in_window = [g for g in all_games if SEASON_START <= g["game_date"] <= SEASON_END]
    dropped = len(all_games) - len(in_window)
    pct = (len(in_window) / len(all_games) * 100) if all_games else 0
    print(f"\n  {len(in_window)}/{len(all_games)} games fall inside "
          f"{SEASON_START}..{SEASON_END} ({pct:.0f}%)")
    if dropped:
        print(f"  dropped {dropped} out-of-window row(s)")
    if len(in_window) >= 50 and pct >= 50:
        return in_window
    dates = sorted({g["game_date"] for g in all_games})
    span = f"{dates[0]} .. {dates[-1]}" if dates else "no dates"
    msg = ("\n" + "=" * 70 +
           f"\nABORTING — the workbooks still hold out-of-season dates ({span})."
           f"\nExpected {SEASON_START}..{SEASON_END} for season_year {SEASON_YEAR}."
           "\n\nThe 26-27 files are still copies of last season. Load the new"
           "\nschedules first. Run with --force to push anyway.\n" + "=" * 70)
    if not force:
        raise SystemExit(msg)
    print(msg.replace("ABORTING", "WARNING (--force)"))
    return in_window


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser(description="MBR basketball push (boys + girls)")
    ap.add_argument("--dry-run", action="store_true", help="parse and report, write nothing")
    ap.add_argument("--games-only", action="store_true")
    ap.add_argument("--rankings-only", action="store_true")
    ap.add_argument("--gender", default="", help="boys, girls, or both (default)")
    ap.add_argument("--force", action="store_true", help="bypass the season-window guard")
    ap.add_argument("--xlsx-dir", default=XLSX_DIR)
    ap.add_argument("--no-seo", action="store_true")
    args = ap.parse_args()

    if not SUPABASE_KEY and not args.dry_run:
        raise SystemExit(
            "ERROR: no Supabase key found.\n"
            "  Set the service role key once:\n"
            '    echo \'export SUPABASE_SERVICE_KEY="<key>"\' >> ~/.zshrc && source ~/.zshrc')

    keys = [s.strip().lower() for s in args.gender.split(",") if s.strip()] or list(SPORTS)
    bad = [k for k in keys if k not in SPORTS]
    if bad:
        raise SystemExit(f"ERROR: unknown gender(s): {', '.join(bad)}. Use boys or girls.")

    all_games, all_records, all_slots = [], [], []
    for key in keys:
        path = resolve_xlsx(SPORTS[key]["files"], args.xlsx_dir)
        print(f"Reading {path} ...")
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        games = read_games(wb, key)
        recs = read_silk(wb, key)
        all_games.extend(games)
        all_records.extend(recs)
        all_slots.extend(read_slots(wb, key))
        finals = sum(1 for g in games if g["home_score"] is not None)
        print(f"  {key:<6} {len(games):>4} games ({finals} final, "
              f"{sum(g['is_tournament'] for g in games)} tournament), {len(recs)} SILK rows")

    if not all_games:
        raise SystemExit("ERROR: no games parsed — check the ALL GAMES tab.")

    all_games = check_season_window(all_games, args.force)
    assign_game_numbers(all_games)
    seeded = assign_seeds(all_games)
    if seeded:
        print(f"  {seeded} tournament game(s) seeded from bracket codes")

    cls_counts = Counter((r["sport_key"], r["team_class"], r["team_region"]) for r in all_records)
    print("\n  Class / region parse:")
    for (sk, c, rg), n in sorted(cls_counts.items(), key=lambda x: tuple(map(str, x[0]))):
        print(f"    {sk:<6} {str(c):<5} {str(rg):<7} {n:>3}")

    if args.dry_run and not SUPABASE_KEY:
        print("\n(dry run, no Supabase key — parse only)")
        return

    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    print("\nLoading teams ...")
    canonical, owned, gender_of = load_teams(sb)
    print(f"  {len(canonical)} canonical, {len(owned)} coach-owned")
    check_classifications(sb, all_records, canonical)

    if not args.games_only:
        compute_ranks(all_records)
        push_rankings(sb, all_records, canonical, owned, dry=args.dry_run)

    if not args.rankings_only:
        if not all_games:
            print("\n  no in-window games — skipping the games push")
        else:
            genders = {SPORTS[k]["gender"] for k in keys}
            push_games(sb, all_games, canonical, owned, gender_of, genders, dry=args.dry_run)
        push_slots(sb, all_slots, dry=args.dry_run)

    print("\n✓ Done" + (" (dry run — nothing written)" if args.dry_run else ""))
    if not args.no_seo and not args.dry_run:
        run_seo_generator()


def run_seo_generator():
    import subprocess
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "generate_seo_pages.py")
    if not os.path.exists(script):
        print("\n! generate_seo_pages.py not found next to this script — skipping")
        return
    print("\n── Static SEO pages ───────────────────────────────────────────")
    r = subprocess.run(["python3", script], cwd=here)
    if r.returncode != 0:
        print(f"  ! generator exited {r.returncode} — the Supabase push above still succeeded")
    else:
        print("  pages written into the repo - push from GitHub Desktop to deploy")


if __name__ == "__main__":
    main()
