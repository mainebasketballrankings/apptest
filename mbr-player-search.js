// Player search box for the Player Stats page (tournament.html / tournament_embed.html).
// Same search as the player page: every player on the site, any sport or season,
// each result linking to that player's page. Drop <div id="mbr-player-search"></div>
// where it should go, then load this file.
(function () {
  const mount = document.getElementById('mbr-player-search');
  if (!mount) return;
  const css = document.createElement('style');
  css.textContent = `
    .psearch { position: relative; margin-bottom: 16px; }
    .psearch input { width: 100%; font-family: 'Barlow', sans-serif; font-size: 15px; padding: 10px 14px; border: 1px solid #e2e2e2; border-radius: 8px; outline: none; }
    .psearch input:focus { border-color: #1a7a4a; }
    .psearch-results { margin-top: 4px; background: #fff; border: 1px solid #e2e2e2; border-radius: 8px; box-shadow: 0 6px 18px rgba(0,0,0,.08); z-index: 20; display: none; max-height: 420px; overflow-y: auto; }
    .psearch-results.open { display: block; }
    .psr { display: flex; justify-content: space-between; gap: 12px; padding: 9px 14px; border-bottom: 1px solid #f2f2f2; color: #111; text-decoration: none; }
    .psr:last-child { border-bottom: none; }
    .psr:hover, .psr.on { background: #f6faf8; text-decoration: none; }
    .psr .nm { font-weight: 600; }
    .psr .sub { font-size: 13px; color: #555; text-align: right; }
    .psr-empty { padding: 12px 14px; color: #999; font-size: 14px; }`;
  document.head.appendChild(css);
  mount.innerHTML = '<div class="psearch"><input type="search" placeholder="Find a player’s page by name…" aria-label="Find a player’s page" autocomplete="off" /><div class="psearch-results"></div></div>';
  const input = mount.querySelector('input'), box = mount.querySelector('.psearch-results');

  const E = window.MBREmbed || {};
  const SB_URL = (E.config && E.config.SUPABASE_URL) || 'https://vtwupenqieesoktonbzg.supabase.co';
  const SB_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZ0d3VwZW5xaWVlc29rdG9uYnpnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzI0MTA0MzgsImV4cCI6MjA4Nzk4NjQzOH0.OqkqF7NXr5LBQsQ0sl6S2o-kzQqbtBlRCLFszRnUoHA';
  const SITE = 'https://www.mainebasketballrankings.com';
  const BASKETBALL_ID = 'b31ab283-b28e-4ba8-9684-b1cf30cea219';
  const SPORT_NAME = {
    'b31ab283-b28e-4ba8-9684-b1cf30cea219': 'Basketball', 'fa905ca5-f416-409b-81ac-777179ee5576': 'Football',
    'c87a4d6c-a471-47e1-b6a0-d1643d942bf0': 'Baseball', '095c9841-7261-4cb1-824e-6304792b53d0': 'Softball',
    'ff80a695-0e78-4432-98f2-141b2b571e0e': 'Soccer', '1054869a-20d4-465f-8ca9-4bc4d2bafe1b': 'Field Hockey',
    '9c34ec5c-81b4-4e2e-9f60-740bb30fee4d': 'Lacrosse', 'e26b0fcc-e661-4945-8b2d-063c37ace44f': 'Volleyball',
  };
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const seasonLabel = y => `${String((y - 1) % 100).padStart(2, '0')}-${String(y % 100).padStart(2, '0')}`;
  async function sb(path) {
    const r = await fetch(`${SB_URL}/rest/v1/${path}`, { headers: { apikey: SB_KEY, Authorization: `Bearer ${SB_KEY}` } });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  let timer = null, seq = 0, sel = -1;
  const close = () => { box.classList.remove('open'); sel = -1; };
  async function run(q) {
    const my = ++seq;
    const pat = q.trim().replace(/[*,()]/g, '').split(/\s+/).filter(Boolean).join('*');
    if (pat.length < 2) { close(); return; }
    let ath = [];
    try { ath = await sb(`athletes?name=ilike.*${encodeURIComponent(pat)}*&select=id,name,grad_year,slug&order=name.asc&limit=30`); } catch (e) { return; }
    if (my !== seq) return;
    if (!ath.length) { box.innerHTML = '<div class="psr-empty">No players found.</div>'; box.classList.add('open'); return; }
    let rows = [];
    try { rows = await sb(`players?athlete_id=in.(${ath.map(a => a.id).join(',')})&select=athlete_id,season_year,number,sport_id,teams(school_name,team_region,team_class)&order=season_year.desc`); } catch (e) {}
    if (my !== seq) return;
    const by = {};
    rows.forEach(r => (by[r.athlete_id] = by[r.athlete_id] || []).push(r));
    // Historical award winners have no roster rows; list them by their award years and school.
    // Same for kids whose only roster is an all-star team, so their real school shows.
    const isStar = r => r.teams && (r.teams.team_region === 'Lobster Bowl' || r.teams.team_class === 'ALL');
    const noRows = ath.filter(a => !by[a.id] || by[a.id].every(isStar)).map(a => a.id);
    let aw = [];
    if (noRows.length) { try { aw = await sb(`athlete_awards?athlete_id=in.(${noRows.join(',')})&select=athlete_id,season_year,sport_id,award,school`); } catch (e) {} }
    if (my !== seq) return;
    aw.forEach(w => { if (/HOF/.test(w.award)) return; (by[w.athlete_id] = by[w.athlete_id] || []).push({ season_year: w.season_year, sport_id: w.sport_id || BASKETBALL_ID, teams: w.school ? { school_name: w.school } : null }); });
    // Head coaches with no playing days on file: list them by the teams they coached.
    const noPlay = noRows.filter(id => !by[id]);
    let co = [];
    if (noPlay.length) { try { co = await sb(`athlete_coaching?athlete_id=in.(${noPlay.join(',')})&select=athlete_id,season_year,sport_id,school_name&order=season_year.desc`); } catch (e) {} }
    if (my !== seq) return;
    co.forEach(c => (by[c.athlete_id] = by[c.athlete_id] || []).push({ season_year: c.season_year, sport_id: c.sport_id, teams: { school_name: c.school_name }, coach: true }));
    aw.forEach(w => { if (!by[w.athlete_id]) by[w.athlete_id] = [{ season_year: w.season_year, sport_id: w.sport_id || BASKETBALL_ID, teams: null, hofOnly: true }]; });
    const school = list => { const r = (list || []).find(x => x.teams && x.teams.team_region !== 'Lobster Bowl' && x.teams.team_class !== 'ALL') || (list || [])[0]; return r && r.teams ? r.teams.school_name : ''; };
    const sports = list => [...new Set((list || []).map(r => SPORT_NAME[r.sport_id]).filter(Boolean))].join(', ');
    const items = ath.filter(a => by[a.id]).sort((x, y) => Math.max(...by[y.id].map(r => r.season_year)) - Math.max(...by[x.id].map(r => r.season_year)) || x.name.localeCompare(y.name));
    box.innerHTML = items.map(a => {
      const list = by[a.id], last = Math.max(...list.map(r => r.season_year)), first = Math.min(...list.map(r => r.season_year));
      const span = list[0].hofOnly ? `Hall of Fame ${last}` : first === last ? seasonLabel(last) : `${seasonLabel(first)} to ${seasonLabel(last)}`;
      return `<a class="psr" href="${SITE}/player/?athlete=${encodeURIComponent(a.slug || a.id)}" target="_blank" rel="noopener"><span class="nm">${esc(a.name)}</span>
        <span class="sub">${esc(school(list))} · ${esc(sports(list))}${list[0].coach ? ' coach' : ''}<br>${a.grad_year ? `Class of ${a.grad_year} · ` : ''}${span}</span></a>`;
    }).join('') || '<div class="psr-empty">No players found.</div>';
    box.classList.add('open'); sel = -1;
  }
  input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(() => run(input.value), 220); });
  input.addEventListener('keydown', e => {
    const links = [...box.querySelectorAll('.psr')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      if (!links.length) return; e.preventDefault();
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + links.length) % links.length;
      links.forEach((l, i) => l.classList.toggle('on', i === sel));
    } else if (e.key === 'Enter') {
      const l = links[sel >= 0 ? sel : 0]; if (l) l.click();
    } else if (e.key === 'Escape') close();
  });
  document.addEventListener('click', e => { if (!mount.contains(e.target)) close(); });
})();
