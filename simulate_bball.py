#!/usr/bin/env python3
"""
MBR Basketball Season Simulation — playoff / seeding odds (Heal Points)

10,000 Monte Carlo simulations of the rest of the regular season for boys and
girls basketball. For every team it works out how often they finish in each
seed, make the tournament, get a bye, and what their record looks like — the
same tournament_odds / wl_distribution format the Gold Ball Odds page already
shows for the fall and spring sports.

Everything comes from Supabase, not the workbook, so it matches what the site
shows (and needs no file paths except the regions file):

  games      — 2026-27 regular-season games (no preseason, no tournament, no
               coach-owned games). Finals are locked in; every unplayed game is
               decided by its games.win_prob (the home team's GameDay win %,
               written by push_basketball.py from column L of ALL GAMES).
  classes    — team_classifications for the current cycle (class + region).
  Heal Points — identical to mbr_compute_heals() in Supabase / the Heals page:
               PI   = win points (by the beaten team's class: A40 B38 C36 D34
                      S32) / max(games scheduled, min divisor); 1.0 if no wins
               Heal = sum of beaten opponents' PI / max(scheduled, min) * 10
               (min divisor from season_cutoffs, default 12; ties count half)
  IN / BYE   — Regions_and_playoff_teams.xlsx, 'Basketball' sheet: columns
               Region (e.g. "A North"), Gender, IN, BYE. Same file the fall
               and spring sims use.

Tournament: each simulated season is then played through its own
tournament, seeded from that season's final Heal Points (IN teams, 16-slot MPA
bracket: 1v16 8v9 4v13 5v12 2v15 7v10 3v14 6v11, empty slots are byes).
Prelims are at the higher seed; quarterfinals on are neutral; the North and
South champions meet for the Gold Ball. Tournament win % uses the workbook's own
GameDay formula (ALL GAMES column L):
    p = a(1-b)K / (a(1-b)K + (1-a)b(1-K)),  then  p^A2 / (p^A2 + (1-p)^A2)
with a, b = each team's Overall!BN value, K = the home factor (column K of a
non-neutral game; 0.5 on a neutral floor) and A2 = the ALL GAMES stretch.
Those three come from the power-rankings workbooks in ~/Downloads (the same
files push_basketball.py reads).

Run after push_basketball.py (odds are written onto each team's latest
snapshot):

    python3 simulate_bball.py                 # both genders, push
    python3 simulate_bball.py --gender Boys   # one gender
    python3 simulate_bball.py --no-push       # look, don't write
"""

import os
import argparse
from collections import defaultdict
from datetime import date, datetime, timezone

import numpy as np
import openpyxl
import pandas as pd
from supabase import create_client

# ── Config ────────────────────────────────────────────────────────────────────
SPORT_ID     = "b31ab283-b28e-4ba8-9684-b1cf30cea219"
SEASON_YEAR  = 2027                       # 26-27
NUM_SIMS     = 10_000
DEFAULT_SEED = 2027                       # fixed: same inputs -> same odds
REGIONS_XLS  = os.path.expanduser("~/Downloads/mbr-push/Regions_and_playoff_teams.xlsx")
REGIONS_SHEET = "Basketball"
RUN_AT       = datetime.now(timezone.utc).isoformat(timespec="seconds")
WIN_PTS      = {"A": 40, "B": 38, "C": 36, "D": 34, "S": 32}
XLSX_DIR     = os.path.expanduser("~/Downloads")
WORKBOOKS = {
    "Boys":  ["Power Rankings Boys 26-27.xlsm", "Power_Rankings_Boys_26-27.xlsm",
              "Power Rankings Boys 26-27.xlsx", "Power_Rankings_Boys_26-27.xlsx"],
    "Girls": ["Power Rankings Girls 26-27.xlsm", "Power_Rankings_Girls_26-27.xlsm",
              "Power Rankings Girls 26-27.xlsx", "Power_Rankings_Girls_26-27.xlsx"],
}
BRACKET_PAIRS = [(1, 16), (8, 9), (4, 13), (5, 12), (2, 15), (7, 10), (3, 14), (6, 11)]
ROUND_KEYS = ["w_prelim", "w_quarters", "w_semis", "w_regional", "w_gold_ball"]

SUPABASE_URL = "https://vtwupenqieesoktonbzg.supabase.co"
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_KEY") or os.environ.get("SUPABASE_KEY") or ""
if not SUPABASE_KEY:
    raise SystemExit(
        "ERROR: no Supabase key found.\n"
        "  Set the service role key once:\n"
        '    echo \'export SUPABASE_SERVICE_KEY="<key>"\' >> ~/.zshrc && source ~/.zshrc'
    )


def paged(q_fn):
    out, off = [], 0
    while True:
        rows = q_fn(off).execute().data or []
        out.extend(rows)
        if len(rows) < 1000:
            return out
        off += 1000


# ── Loading ───────────────────────────────────────────────────────────────────
def load_slots(gender):
    """{region: (IN, BYE)} for one gender from the regions file."""
    if not os.path.exists(REGIONS_XLS):
        raise SystemExit(f"ERROR: {REGIONS_XLS} not found")
    xl = pd.ExcelFile(REGIONS_XLS)
    if REGIONS_SHEET not in xl.sheet_names:
        raise SystemExit(
            f"ERROR: no '{REGIONS_SHEET}' sheet in {os.path.basename(REGIONS_XLS)}.\n"
            "  Add one with columns Region, Gender, IN, BYE — one row per region and\n"
            "  gender, e.g.  A North | Boys | 10 | 6")
    df = pd.read_excel(REGIONS_XLS, sheet_name=REGIONS_SHEET)
    slots = {}
    for _, row in df.iterrows():
        region = " ".join(str(row.get("Region", "")).split())
        g = str(row.get("Gender", "")).strip()
        if not region or region == "nan":
            continue
        if g and g != "nan" and g != gender:
            continue
        if region in slots:
            print(f"  ! WARNING: '{region}' ({gender}) appears twice on the {REGIONS_SHEET} sheet — the second row wins")
        n_in = int(row["IN"]) if pd.notna(row.get("IN")) else None
        n_bye = int(row["BYE"]) if pd.notna(row.get("BYE")) else 0
        slots[region] = (n_in, n_bye)
    return slots


def load_teams(sb, gender):
    """{team_id: (name, class, 'A North')} for classified, visible public teams."""
    teams = {t["id"]: t for t in paged(lambda o: sb.table("teams")
             .select("id,school_name,gender,is_hidden,active")
             .eq("sport_id", SPORT_ID).eq("gender", gender).is_("owner_id", "null")
             .order("id").range(o, o + 999))}
    cyc = (sb.table("classification_cycles").select("id").eq("is_current", True)
           .limit(1).execute().data or [])
    if not cyc:
        raise SystemExit("ERROR: no classification_cycles row has is_current = true")
    cls = paged(lambda o: sb.table("team_classifications")
                .select("team_id,classes(name),regions(name)")
                .eq("cycle_id", cyc[0]["id"])
                .order("team_id").range(o, o + 999))
    out = {}
    for r in cls:
        t = teams.get(r["team_id"])
        if not t or t.get("is_hidden") or not t.get("active"):
            continue
        c = (r.get("classes") or {}).get("name")
        reg = (r.get("regions") or {}).get("name")
        if not c:
            continue
        out[t["id"]] = (t["school_name"], c, f"{c} {reg}" if reg else c)
    return out


def load_games(sb, team_ids):
    rows = paged(lambda o: sb.table("games")
                 .select("id,home_team_id,away_team_id,home_score,away_score,status,win_prob,game_date")
                 .eq("sport_id", SPORT_ID).eq("season_year", SEASON_YEAR)
                 .eq("is_tournament", False).eq("is_preseason", False)
                 .is_("owner_id", "null").neq("status", "cancelled")
                 .order("id").range(o, o + 999))
    # Both sides must be teams of this gender (drops the other gender + any
    # stray out-of-state/unclassified opponent, same as the Heals page scope).
    return [g for g in rows if g["home_team_id"] in team_ids and g["away_team_id"] in team_ids]


def load_strength(gender):
    """Team strength (Overall!BN), home factor K and stretch A2 from the workbook."""
    path = next((os.path.join(XLSX_DIR, f) for f in WORKBOOKS[gender]
                 if os.path.exists(os.path.join(XLSX_DIR, f))), None)
    if not path:
        raise SystemExit(f"ERROR: no {gender} power-rankings workbook in {XLSX_DIR} "
                         f"(looked for {WORKBOOKS[gender][0]} and variants)")
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    strength = {}
    for row in wb["Overall"].iter_rows(min_col=21, max_col=66, values_only=True):
        name, val = row[0], row[-1]           # column U, column BN
        if isinstance(name, str) and name.strip() and isinstance(val, (int, float)):
            strength.setdefault(name.strip(), float(val))
    ws = wb["ALL GAMES"]
    a2 = ws["A2"].value
    a2 = float(a2) if isinstance(a2, (int, float)) else 1.0
    ks = defaultdict(int)
    for row in ws.iter_rows(min_row=5, max_col=11, values_only=True):
        neutral, k = row[8], row[10]          # columns I and K
        if not neutral and isinstance(k, (int, float)) and 0 < k < 1:
            ks[round(float(k), 4)] += 1
    k_home = max(ks, key=ks.get) if ks else 0.55
    wb.close()
    print(f"  Workbook: {os.path.basename(path)} — {len(strength)} team strengths, "
          f"home factor K={k_home}, stretch A2={a2:.3f}")
    return strength, k_home, a2


def make_win_prob(a2):
    def wp(a, b, k):
        """Workbook column L: probability team a beats team b with home factor k."""
        num = a * (1 - b) * k
        den = num + (1 - a) * b * (1 - k)
        p = num / den if den else 0.5
        p = min(max(p, 1e-9), 1 - 1e-9)
        return p ** a2 / (p ** a2 + (1 - p) ** a2)
    return wp


def load_min_denom(sb):
    rows = (sb.table("season_cutoffs").select("min_denom").eq("sport_id", SPORT_ID)
            .eq("season_year", SEASON_YEAR).eq("class_name", "*").limit(1).execute().data or [])
    return int(rows[0]["min_denom"]) if rows and rows[0].get("min_denom") else 12


# ── Simulation ────────────────────────────────────────────────────────────────
def run(sb, gender, num_sims, seed):
    print(f"\n{'=' * 60}\nBasketball — {gender}\n{'=' * 60}")
    slots = load_slots(gender)
    teams = load_teams(sb, gender)
    games = load_games(sb, set(teams))
    # A classified team with no games this season isn't fielding a team
    # (e.g. Piscataquis girls) — leave it out rather than rank it last.
    on_sched = {g["home_team_id"] for g in games} | {g["away_team_id"] for g in games}
    dropped = sorted(teams[t][0] for t in teams if t not in on_sched)
    if dropped:
        print(f"  Left out (no games this season): {', '.join(dropped)}")
    teams = {t: v for t, v in teams.items() if t in on_sched}
    min_denom = load_min_denom(sb)
    strength, k_home, a2 = load_strength(gender)
    wp = make_win_prob(a2)

    ids = sorted(teams)
    ix = {t: i for i, t in enumerate(ids)}
    n = len(ids)
    name = np.array([teams[t][0] for t in ids])
    region = np.array([teams[t][2] for t in ids])
    win_pts = np.array([WIN_PTS.get(teams[t][1], 36) for t in ids], dtype=float)
    no_str = [teams[t][0] for t in ids if teams[t][0] not in strength]
    if no_str:
        print(f"  ! no Overall!BN strength for {', '.join(no_str)} — treated as 0.5 in the tournament")
    stren = np.array([strength.get(teams[t][0], 0.5) for t in ids], dtype=float).clip(0.001, 0.999)
    cls_regions = defaultdict(list)          # class -> its regions (North/South)

    regions = sorted(set(region))
    for r in regions:
        cls_regions[r.split()[0]].append(r)
    missing = [r for r in regions if r not in slots or slots[r][0] is None]
    if missing:
        raise SystemExit(f"ERROR: no IN count on the {REGIONS_SHEET} sheet for {gender}: {', '.join(missing)}")

    H = np.array([ix[g["home_team_id"]] for g in games])
    A = np.array([ix[g["away_team_id"]] for g in games])
    played = np.array([g["home_score"] is not None and g["away_score"] is not None for g in games])
    credit_fixed = np.array([
        (1.0 if g["home_score"] > g["away_score"] else 0.0 if g["home_score"] < g["away_score"] else 0.5)
        if p else np.nan for g, p in zip(games, played)])
    prob = np.array([g["win_prob"] if g["win_prob"] is not None else 0.5 for g in games], dtype=float).clip(0, 1)
    no_prob = sum(1 for g, p in zip(games, played) if not p and g["win_prob"] is None)

    # Heal divisor: every game on the schedule, played or not.
    sched = np.bincount(H, minlength=n) + np.bincount(A, minlength=n)
    denom = np.maximum(sched, min_denom).astype(float)

    print(f"  Teams: {n}   Games: {len(games)} ({int(played.sum())} played, {int((~played).sum())} to simulate)"
          + (f"   ! {no_prob} unplayed without a win % (treated as 50/50)" if no_prob else ""))
    print(f"  Minimum divisor: {min_denom}")

    rng = np.random.default_rng(seed)
    sim_idx = np.where(~played)[0]

    seed_counts = np.zeros((n, 17), dtype=np.int32)      # seed 1..16 (0 unused)
    tier = np.zeros((n, 3), dtype=np.int32)              # bye / in / out
    rounds_won = np.zeros((n, len(ROUND_KEYS)), dtype=np.int32)
    heal_sum = np.zeros(n)
    heal_max = np.zeros(n)
    wl = defaultdict(lambda: {"count": 0, "playoff": 0, "seeds": defaultdict(int)})

    reg_members = {r: np.where(region == r)[0] for r in regions}

    for _ in range(num_sims):
        credit = credit_fixed.copy()
        credit[sim_idx] = (rng.random(len(sim_idx)) < prob[sim_idx]).astype(float)
        hc, ac = credit, 1.0 - credit

        # PI = win points earned / divisor (1.0 if none)
        pts = np.bincount(H, weights=hc * win_pts[A], minlength=n) + \
              np.bincount(A, weights=ac * win_pts[H], minlength=n)
        pi = np.where(pts > 0, pts / denom, 1.0)
        # Heal = beaten opponents' PI / divisor * 10
        heal = (np.bincount(H, weights=hc * pi[A], minlength=n) +
                np.bincount(A, weights=ac * pi[H], minlength=n)) / denom * 10
        wins = np.bincount(H, weights=(hc == 1), minlength=n) + np.bincount(A, weights=(ac == 1), minlength=n)
        losses = np.bincount(H, weights=(hc == 0), minlength=n) + np.bincount(A, weights=(ac == 0), minlength=n)

        heal_sum += heal
        np.maximum(heal_max, heal, out=heal_max)

        rank = np.zeros(n, dtype=np.int32)
        champ = {}
        for r, mem in reg_members.items():
            order = mem[np.argsort(-heal[mem], kind="stable")]
            rank[order] = np.arange(1, len(order) + 1)
            n_in, n_bye = slots[r]
            for k, t in enumerate(order, start=1):
                if k <= 16:
                    seed_counts[t, k] += 1
                tier[t, 0 if k <= n_bye else 1 if k <= n_in else 2] += 1
            # ── this season's tournament for the region ──
            seed_team = {k: int(t) for k, t in enumerate(order[:min(n_in, 16)], start=1)}
            level = [seed_team.get(s) for pair in BRACKET_PAIRS for s in pair]
            for rnd in range(4):              # prelim, quarters, semis, regional final
                nxt = []
                for i in range(0, len(level), 2):
                    x, y = level[i], level[i + 1]
                    if x is None or y is None:
                        w = x if y is None else y
                    else:
                        # prelims: lower seed number hosts; from the quarters on, neutral
                        kx = (k_home if rank[x] < rank[y] else 1 - k_home) if rnd == 0 else 0.5
                        w = x if rng.random() < wp(stren[x], stren[y], kx) else y
                    if w is not None:
                        rounds_won[w, rnd] += 1
                    nxt.append(w)
                level = nxt
            champ[r] = level[0]
        for c, regs in cls_regions.items():
            finalists = [champ.get(r) for r in sorted(regs) if champ.get(r) is not None]
            if len(finalists) == 1:
                rounds_won[finalists[0], 4] += 1
            elif len(finalists) == 2:
                x, y = finalists
                w = x if rng.random() < wp(stren[x], stren[y], 0.5) else y
                rounds_won[w, 4] += 1

        for t in range(n):
            key = (int(wins[t]), int(losses[t]))
            slot = wl[(t, key)]
            slot["count"] += 1
            n_in = slots[region[t]][0]
            if rank[t] <= n_in:
                slot["playoff"] += 1
            if rank[t] <= 16:
                slot["seeds"][int(rank[t])] += 1

    # ── Results ──
    results = {}
    for t in range(n):
        avg_seed = sum(k * seed_counts[t, k] for k in range(1, 17)) / max(seed_counts[t, 1:].sum(), 1)
        odds = {
            "as_of":   RUN_AT,
            "playoff": round(float(tier[t, 0] + tier[t, 1]) / num_sims, 4),
            "bye":     round(float(tier[t, 0]) / num_sims, 4),
            "in":      round(float(tier[t, 1]) / num_sims, 4),
            "avg_heals": round(float(heal_sum[t]) / num_sims, 2),
            "max_heals": round(float(heal_max[t]), 2),
            # Chance of WINNING each tournament round (a bye counts as winning
            # the prelim), across every season — including the ones where the
            # team doesn't make the field.
            **{k: round(float(rounds_won[t, i]) / num_sims, 4) for i, k in enumerate(ROUND_KEYS)},
        }
        for k in range(1, 17):
            if seed_counts[t, k]:
                odds[f"s{k}"] = round(float(seed_counts[t, k]) / num_sims, 4)
        dist = {}
        for (tt, (w, l)), d in wl.items():
            if tt != t:
                continue
            dist[f"{w}-{l}"] = {
                "how_often": round(d["count"] / num_sims * 100, 1),
                "in_pct":    round(d["playoff"] / d["count"] * 100, 1),
                "seeds":     {str(s): round(c / d["count"] * 100, 1) for s, c in d["seeds"].items() if c},
            }
        results[ids[t]] = (odds, dist, avg_seed)

    # Print each region
    for r in regions:
        n_in, n_bye = slots[r]
        print(f"\n  {r}  (IN {n_in}, BYE {n_bye})")
        print(f"  {'Team':<24}{'AvgSeed':>8}{'Bye%':>7}{'In%':>7}{'Avg HP':>8}{'Semis':>7}{'Final':>7}{'GoldB':>7}")
        mem = sorted(reg_members[r], key=lambda t: results[ids[t]][2])
        for t in mem:
            o = results[ids[t]][0]
            print(f"  {name[t][:23]:<24}{results[ids[t]][2]:>8.2f}{o['bye']*100:>7.1f}"
                  f"{o['playoff']*100:>7.1f}{o['avg_heals']:>8.2f}{o['w_quarters']*100:>7.1f}"
                  f"{o['w_semis']*100:>7.1f}{o['w_gold_ball']*100:>7.1f}")
    return results


# ── Push ──────────────────────────────────────────────────────────────────────
def push(sb, results):
    ids = sorted(results)
    latest = {}
    for i in range(0, len(ids), 100):
        for r in (sb.table("rankings_snapshots").select("id,team_id,snapshot_date")
                  .eq("season_year", SEASON_YEAR).in_("team_id", ids[i:i + 100])
                  .order("snapshot_date", desc=True).execute().data or []):
            latest.setdefault(r["team_id"], r)
    n, no_snap = 0, 0
    stale = set()
    today = date.today().isoformat()
    for tid, (odds, dist, _) in results.items():
        snap = latest.get(tid)
        if not snap:
            no_snap += 1
            continue
        if snap["snapshot_date"] != today:
            stale.add(snap["snapshot_date"])
        sb.table("rankings_snapshots").update({"tournament_odds": odds, "wl_distribution": dist or None}) \
          .eq("id", snap["id"]).execute()
        n += 1
    print(f"  ✓ Pushed odds for {n} teams" + (f"  ({no_snap} had no snapshot this season)" if no_snap else ""))
    if stale:
        print(f"  note: written onto snapshot(s) dated {', '.join(sorted(stale))} — no snapshot for today yet. "
              f"Run push_basketball.py first if you meant to refresh the rankings too.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--gender", nargs="+", default=["Boys", "Girls"], choices=["Boys", "Girls"])
    p.add_argument("--sims", type=int, default=NUM_SIMS)
    p.add_argument("--seed", type=int, default=DEFAULT_SEED)
    p.add_argument("--no-push", action="store_true", help="compute and print, don't write to Supabase")
    args = p.parse_args()

    sb = create_client(SUPABASE_URL, SUPABASE_KEY)
    for g in args.gender:
        results = run(sb, g, args.sims, args.seed)
        if not args.no_push:
            push(sb, results)
    print("\n=== Done ===")


if __name__ == "__main__":
    main()
