#!/usr/bin/env python3
"""
ghost_pages.py

Keeps a real page on mainebasketballrankings.com for each basketball team in
ghost_teams.txt, e.g. /woodland-boys-basketball/. The record, schedule and
roster are written into the page, below the live team page, so Google can read them.

Runs on GitHub right after generate_seo_pages.py (see .github/workflows/site.yml).
  GHOST_ADMIN_KEY   secret, from Ghost Admin > Settings > Integrations. Blank = do nothing.
  GHOST_DATA_FILE   what generate_seo_pages.py wrote
  SITE_DIR          the app site about to go online

It only ever touches pages it made itself (they carry the hidden tag
#team-page). It never deletes, never overwrites a page of yours, and only
writes when something on the page changed. Pages don't send email.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time

import requests

ADMIN = "https://maine-basketball-rankings.ghost.io/ghost/api/admin"
WWW = "https://www.mainebasketballrankings.com"
APP = "https://app.mainebasketballrankings.com"
TAG = "#team-page"
MAX_WRITES = 300          # per run; the rest go in the next one
HERE = os.path.dirname(os.path.abspath(__file__))


def token(key):
    kid, secret = key.split(":")
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    msg = b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": kid}).encode()) + b"." + b64(
        json.dumps({"iat": now, "exp": now + 240, "aud": "/admin/"}).encode())
    return (msg + b"." + b64(hmac.new(bytes.fromhex(secret), msg, hashlib.sha256).digest())).decode()


def call(key, method, path, **kw):
    for attempt in range(5):
        r = requests.request(method, ADMIN + path, timeout=60, allow_redirects=False,
                             headers={"Authorization": f"Ghost {token(key)}", "Accept-Version": "v6.0"}, **kw)
        if r.status_code != 429 and r.status_code < 500:
            break
        time.sleep(5 * (attempt + 1))
    if r.status_code >= 300:
        raise RuntimeError(f"Ghost said {r.status_code} to {method} {path.split('?')[0]}: {r.text[:300]}")
    return r.json()


def our_pages(key):
    out, page = {}, 1
    while page:
        d = call(key, "GET", f"/pages/?filter=tag:hash-team-page&include=tags&formats=html&limit=50&page={page}")
        for p in d["pages"]:
            out[p["slug"]] = p
        page = d["meta"]["pagination"]["next"]
    return out


def links(html, on_site):
    """App links -> the team's page on the main site when it has one, else the full app address."""
    def fix(m):
        t = re.match(r"/teams/(.+)\.html$", m[1])
        return f'href="{WWW}/{t[1]}/"' if t and t[1] in on_site else f'href="{APP}{m[1]}"'
    return re.sub(r'href="(/[^"]*)"', fix, html)


def build(d, on_site):
    url = f"{WWW}/{d['slug']}/"
    ld = json.dumps({**d["ld"], "url": url}).replace("</", "<\\/")
    body = links(f"""<style>
  :root {{ --content-width: 1500px; }}
  .gh-main {{ padding-top: 0 !important; }}
  .gh-article-header, .page .article-title {{ display: none !important; }}
  .gh-article, .gh-content {{ padding: 0 !important; margin-top: 0 !important; }}
  .gh-content {{ max-width: 100% !important; }}
  .tp {{ max-width: 1000px; margin: 0 auto; padding: 16px 20px 0; font-size: 15px; line-height: 1.5; }}
  .tp h1 {{ font-size: 20px; margin: 0 0 6px; }}
  .tp h2 {{ font-size: 18px; margin: 24px 0 4px; }}
  .tp p {{ font-size: 15px; margin: 0 0 8px; }}
  .tp a {{ color: #ee6730; text-decoration: none; }}
  .tp details {{ margin: 8px 0 32px; border-top: 1px solid #ddd; padding-top: 14px; }}
  .tp summary {{ cursor: pointer; font-weight: 700; }}
  .tp table {{ width: 100%; border-collapse: collapse; font-size: 14px; display: table; }}
  .tp th, .tp td {{ text-align: left; padding: 7px 6px; border-bottom: 1px solid #eee; }}
  .tp .note {{ font-size: 13px; color: #666; margin-top: 8px; }}
  #team-frame {{ width: 100%; border: none; display: block; min-height: 900px; }}
</style>
<script type="application/ld+json">{ld}</script>
<iframe id="team-frame" src="{APP}/team_embed.html?team_id={d['team_id']}" scrolling="no" frameborder="0" title="{d['heading']}"></iframe>
<div class="tp"><h1>{d['heading']}</h1><p>{d['meta']}</p><p>{d['intro']}</p>
<details><summary>{d['season']} schedule, scores and roster as a list</summary>
<h2>{d['season']} Schedule &amp; Scores</h2>
<table><thead><tr><th>Date</th><th>Opponent</th><th>Score</th><th>Result</th></tr></thead><tbody>
{d['schedule']}
</tbody></table>
{d['roster']}</details>
{d['more']}</div>
<script>
(function () {{
  var f = document.getElementById('team-frame'), q = new URLSearchParams(location.search);
  if (q.get('season')) f.src += '&season=' + encodeURIComponent(q.get('season'));
  addEventListener('message', function (e) {{
    if (!e.data || e.source !== f.contentWindow) return;
    if (e.data.type === 'mbr-embed-resize') f.style.height = e.data.height + 'px';
    if (e.data.type === 'mbr-team-season') {{
      e.data.season ? q.set('season', e.data.season) : q.delete('season');
      history.replaceState(null, '', location.pathname + (q.toString() ? '?' + q : ''));
    }}
  }});
}})();
</script>""", on_site)
    mark = hashlib.md5((body + d["title"] + d["description"]).encode()).hexdigest()
    html = f"<!--kg-card-begin: html-->\n<!-- team-page {mark} -->\n{body}\n<!--kg-card-end: html-->"
    return mark, {
        "title": d["heading"], "slug": d["slug"], "html": html, "status": "published",
        "visibility": "public",      # Ghost makes new pages members-only when that is the site default
        "tags": [{"name": TAG}],
        "meta_title": d["title"][:300], "meta_description": d["description"][:490], "show_title_and_feature_image": False,
    }


def share_picture(slug):
    """The team's picture for link previews (share_images.py). It goes online with
    the site right after this step. Bump v if the design changes, or Facebook keeps the old one."""
    if os.path.exists(os.path.join(os.environ.get("SITE_DIR", "."), "teams", "share", f"{slug}.jpg")):
        return f"{APP}/teams/share/{slug}.jpg?v=1"
    return None


def build_directory(data):
    """/teams/: the team search, with every team listed under it so Google can walk to each page."""
    cols = []
    for gender in ("Boys", "Girls"):
        groups = {}
        for d in data.values():
            if d["gender"] == gender:
                groups.setdefault(d["division"], []).append((d["school"], d["slug"]))
        cols.append(f"<h2>{gender} Basketball Teams</h2>" + "".join(
            f"<h3>{div}</h3><p>" + " &middot; ".join(f'<a href="{WWW}/{slug}/">{name}</a>' for name, slug in sorted(v)) + "</p>"
            for div, v in sorted(groups.items(), key=lambda x: (x[0] == "Unclassified", x[0]))))
    body = f"""<style>
  :root {{ --content-width: 1500px; }}
  .gh-main {{ padding-top: 0 !important; }}
  .gh-article-header, .page .article-title {{ display: none !important; }}
  .gh-article, .gh-content {{ padding: 0 !important; margin-top: 0 !important; }}
  .gh-content {{ max-width: 100% !important; }}
  .tp {{ max-width: 1000px; margin: 0 auto; padding: 8px 20px 32px; }}
  .tp h1 {{ font-size: 24px; margin: 0 0 6px; }}
  .tp h2 {{ font-size: 20px; margin: 24px 0 4px; }}
  .tp h3 {{ font-size: 15px; margin: 14px 0 2px; }}
  .tp p {{ font-size: 15px; line-height: 1.8; margin: 0; }}
  .tp a {{ color: #ee6730; text-decoration: none; }}
  #team-frame {{ width: 100%; border: none; display: block; min-height: 460px; }}
</style>
<iframe id="team-frame" src="{APP}/team_embed.html" scrolling="no" frameborder="0" title="Team search"></iframe>
<div class="tp"><h1>Maine High School Basketball Teams</h1><p>Schedules, scores, rosters and rankings for every high school basketball team in Maine.</p>
{''.join(cols)}</div>
<script>
addEventListener('message', function (e) {{
  var f = document.getElementById('team-frame');
  if (e.data && e.source === f.contentWindow && e.data.type === 'mbr-embed-resize') f.style.height = Math.max(460, e.data.height) + 'px';
}});
</script>"""
    title = "Maine High School Basketball Teams: Schedules, Scores & Rosters"
    mark = hashlib.md5((body + title).encode()).hexdigest()
    return mark, {
        "title": "Maine High School Basketball Teams", "slug": "teams", "status": "published", "visibility": "public",
        "html": f"<!--kg-card-begin: html-->\n<!-- team-page {mark} -->\n{body}\n<!--kg-card-end: html-->",
        "tags": [{"name": TAG}], "meta_title": title, "show_title_and_feature_image": False,
        "meta_description": f"Find any of Maine's {len(data)} boys and girls high school basketball teams: schedule, scores, roster, record and ranking.",
    }


def hand_off(site, live, data):
    """The app copies now say the main site's page is the real one, and the
    embeds get the list they need to link straight to these pages."""
    if os.path.isdir(os.path.join(site, "teams")):
        with open(os.path.join(site, "teams", "links.json"), "w") as f:
            json.dump({data[s]["team_id"]: s for s in sorted(live)}, f, separators=(",", ":"))
    for slug in live:
        p = os.path.join(site, "teams", f"{slug}.html")
        if os.path.exists(p):
            s = open(p).read()
            open(p, "w").write(re.sub(
                r'(<link rel="canonical" href="|<meta property="og:url" content=")[^"]*', lambda m: f"{m[1]}{WWW}/{slug}/", s))
    p = os.path.join(site, "sitemap.xml")
    if os.path.exists(p):
        s = open(p).read()
        s = re.sub(r"  <url>\n    <loc>[^<]*/teams/([^<]+)\.html</loc>.*?</url>\n?", lambda m: "" if m[1] in live else m[0], s, flags=re.S)
        open(p, "w").write(s)


def main():
    key = os.environ.get("GHOST_ADMIN_KEY", "").strip()
    if not key:
        print("No Ghost key yet, skipping the pages on the main site.")
        return
    if not re.fullmatch(r"[0-9a-f]+:[0-9a-f]+", key):
        sys.exit("GHOST_ADMIN_KEY doesn't look like an Admin API key (letters and numbers, a colon, more letters and numbers).")
    data = {d["slug"]: d for d in json.load(open(os.environ["GHOST_DATA_FILE"])) if d["plays"]}
    names = [x.strip() for x in open(os.path.join(HERE, "ghost_teams.txt")) if x.strip() and not x.startswith("#")]
    want = sorted(data) if names == ["all"] else [n for n in names if n in data]
    have = our_pages(key)
    on_site = set(want) | set(have)
    made = changed = same = 0
    trouble = []
    for slug in want + (["teams"] if names == ["all"] else []):
        mark, page = build_directory(data) if slug == "teams" else build(data[slug], on_site)
        old = have.get(slug)
        pic = share_picture(slug)
        if pic:
            page["og_image"] = page["twitter_image"] = pic
        if old and mark in (old.get("html") or "") and old.get("visibility") == "public" and (not pic or old.get("og_image") == pic):
            same += 1
            continue
        if not old and f"{slug}-2" in have:
            trouble.append(f"{slug}: address already taken by another page or post on the site")
            continue
        if made + changed >= MAX_WRITES:
            print("Reached this run's limit; the rest go next time.")
            break
        try:
            if old:
                page["updated_at"] = old["updated_at"]
                call(key, "PUT", f"/pages/{old['id']}/?source=html", json={"pages": [page]})
                changed += 1
            else:
                new = call(key, "POST", "/pages/?source=html", json={"pages": [{**page, "status": "draft"}]})["pages"][0]
                if new["slug"] != slug:          # that address is already one of your pages or posts
                    trouble.append(f"{slug}: address already taken, left as a draft")
                    continue
                call(key, "PUT", f"/pages/{new['id']}/", json={"pages": [{"status": "published", "updated_at": new["updated_at"]}]})
                have[slug] = {**new, "status": "published"}
                made += 1
        except RuntimeError as e:
            trouble.append(f"{slug}: {e}")
            if len(trouble) >= 5:
                break
    hand_off(os.environ.get("SITE_DIR", "."), {s for s, p in have.items() if p.get("status") == "published" and s in data}, data)
    print(f"Main site team pages: {made} new, {changed} updated, {same} unchanged")
    if trouble:
        print("\n".join(trouble))
        sys.exit(1)


if __name__ == "__main__":
    main()
