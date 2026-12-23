// mbr-roster.js — roster help shared by the football, field and baseball scorers.
//
//   <script src="mbr-core.js?v=17"></script>
//   <script src="mbr-roster.js?v=1"></script>
//
//   • Photo check  — read a picture of a program or roster sheet, show what
//                    doesn't match, accept or reject each one (setup screen)
//   • Teams I score — "I do all the Windham boys games": those go to the top of
//                    today's list, saved to the account when signed in
//   • Keypad       — a kid checks in who isn't listed: punch in the number and
//                    he's "Windham #3" until someone finds out his name
//   • Names        — put the real name on him later without leaving the game
//
// The basketball scorer has its own copy of these (it also does uniform colors).
//
// Each page calls MBRRoster.init({...}) with functions that read its own state:
//   sportId(), sportKey(), sportName(), gendered()
//   testMode(), gameId(), teamId(side), teamName(side), gender(side)
//   photoHost, followHost         ids of empty divs to draw into
//   players(side)                 setup roster: [{ref, num, name, dbId}]
//   add(side,{num,name,position}) returns the ref it created
//   fix(ref,{num}|{name}), done(side)        change one; redraw a side
//   onFollow()                    the list of teams changed
(function (global) {
  'use strict';
  const MBR = global.MBR;
  if (!MBR) return;
  let C = null;
  const SIDES = ['away', 'home'];
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  const isGirls = g => /girl/i.test(g || '');

  const css = `
  .mr-t{font:800 13px 'Barlow Condensed',sans-serif;letter-spacing:.04em;color:#1a1a2e;margin-bottom:4px}
  .mr-n{font:400 12.5px/1.45 'Barlow',sans-serif;color:#6b7280}
  .mr-box{border:1px solid #d0d3e8;border-radius:10px;padding:11px;margin-bottom:12px;background:#fafbfe;text-align:left}
  .mr-b{padding:10px 13px;border-radius:8px;border:1.5px solid #c3c7dc;background:#fff;color:#1a1a2e;font:700 14px 'Barlow',sans-serif;cursor:pointer}
  .mr-b.go{background:#16a34a;border-color:#16a34a;color:#fff}.mr-b.w{width:100%}.mr-b:disabled{opacity:.45}
  .mr-row{display:flex;align-items:center;gap:7px;padding:8px 0;border-top:1px solid #e6e8f2}
  .mr-row>div{flex:1;min-width:0;font:400 14px/1.35 'Barlow',sans-serif;color:#1a1a2e}
  .mr-row small{display:block;color:#7b8092;font-size:12px}
  .mr-row button{padding:8px 10px;border-radius:7px;border:1.5px solid #d0d3e8;background:#fff;color:#4b5563;font:700 13px 'Barlow',sans-serif;cursor:pointer}
  .mr-row button.y.on{background:#16a34a;border-color:#16a34a;color:#fff}.mr-row button.n.on{background:#6b7280;border-color:#6b7280;color:#fff}
  .mr-f{display:flex;flex-wrap:wrap;gap:7px;align-items:center;margin-top:6px}
  .mr-chip{display:inline-flex;align-items:center;gap:7px;background:#fff7e6;border:1.5px solid #f0c36d;border-radius:18px;padding:5px 5px 5px 12px;font:600 13px 'Barlow',sans-serif;color:#1a1a2e}
  .mr-chip button{border:none;background:rgba(0,0,0,.08);border-radius:50%;width:24px;height:24px;color:#555;cursor:pointer}
  .mr-in{padding:9px;border:1.5px solid #c3c7dc;border-radius:8px;background:#fff;color:#0f1117;font:600 16px 'Barlow',sans-serif;min-width:0;-webkit-user-select:text;user-select:text}
  .mr-ov{position:fixed;inset:0;z-index:9000;background:rgba(15,17,23,.66);display:flex;align-items:center;justify-content:center;padding:12px;-webkit-user-select:none;user-select:none}
  .mr-card{background:#fff;border-radius:14px;padding:16px;width:min(300px,94vw);max-height:94dvh;overflow-y:auto;touch-action:pan-y;color:#0f1117}
  .mr-h{font:800 18px 'Barlow Condensed',sans-serif;margin-bottom:2px}
  .mr-num{font:900 52px/1 'Barlow Condensed',sans-serif;text-align:center;min-height:54px}
  .mr-kp{display:grid;grid-template-columns:repeat(3,1fr);gap:7px;margin:8px 0 10px}
  .mr-kp button{padding:14px 0;border-radius:10px;border:1.5px solid #d0d3e8;background:#e8eaf2;color:#0f1117;font:700 25px 'Barlow Condensed',sans-serif;cursor:pointer}
  .mr-kp button.go{background:#16a34a;border-color:#16a34a;color:#fff}
  .mr-add{width:100%;padding:12px;margin-bottom:8px;border-radius:9px;border:none;background:#16a34a;color:#fff;font:700 16px 'Barlow Condensed',sans-serif;letter-spacing:.05em;cursor:pointer}
  @media(max-height:520px){.mr-card.k{width:min(430px,94vw);padding:11px 14px}.mr-kp{grid-template-columns:repeat(6,1fr)}.mr-kp button{padding:11px 0}.mr-num{font-size:34px;min-height:34px}}`;

  function init(opts) {
    C = opts;
    if (!$('mr-css')) { const st = document.createElement('style'); st.id = 'mr-css'; st.textContent = css; document.head.appendChild(st); }
    const go = () => { drawPhoto(); fwLoad(); drawFollow(); fwSync(); };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', go); else go();
    global.addEventListener('mbr:signedin', () => fwSync());
  }

  // ══ DATABASE ══════════════════════════════════════════════════════════
  // Same reach as the Roster Submit page: add a player, or fix a name/number,
  // for this season on a Maine schedule team. Never deletes, never touches a
  // team somebody made themselves (that roster lives on the team row), and
  // writes nothing in test mode.
  const season = () => MBR.seasonYearFor(new Date().toLocaleDateString('en-CA'));
  const H = extra => Object.assign({ apikey: MBR.SB_KEY, Authorization: `Bearer ${MBR.SB_KEY}`, 'Content-Type': 'application/json' }, extra || {});
  const _canon = {};
  async function isScheduleTeam(id) {
    if (!id) return false;
    if (_canon[id] !== undefined) return _canon[id];
    const rows = await MBR.sbFetch(`teams?id=eq.${id}&select=owner_id`);
    if (!Array.isArray(rows)) throw new Error('team lookup failed');
    return _canon[id] = !!(rows[0] && rows[0].owner_id === null);
  }
  function cleanPos(p) {
    p = String(p || '').trim();
    // Football lists two-way players as WR/DB; the site keeps the offensive spot.
    if (C.sportKey() === 'football') p = p.split(/[\/,]/)[0].trim();
    return p || null;
  }
  async function dbAdd(teamId, p) {
    if (C.testMode() || !(await isScheduleTeam(teamId))) return null;
    const r = await fetch(`${MBR.SB_URL}/rest/v1/players?select=id`, { method: 'POST', headers: H({ Prefer: 'return=representation' }),
      body: JSON.stringify({ team_id: teamId, sport_id: C.sportId(), season_year: season(), name: p.name,
        number: p.num !== '' && p.num != null ? String(p.num) : null, grade: p.grade || null, height: p.height || null, position: cleanPos(p.position) }) });
    if (r.status === 409) return null;                    // already on the roster
    if (!r.ok) throw new Error('add player ' + r.status);
    const d = await r.json(); return d && d[0] ? d[0].id : null;
  }
  async function dbFix(teamId, dbId, patch) {
    if (C.testMode() || !dbId || !(await isScheduleTeam(teamId))) return;
    const r = await fetch(`${MBR.SB_URL}/rest/v1/players?id=eq.${dbId}&team_id=eq.${teamId}`, { method: 'PATCH', headers: H({ Prefer: 'return=minimal' }), body: JSON.stringify(patch) });
    if (!r.ok) throw new Error('fix player ' + r.status);
  }

  // ══ PHOTO CHECK ═══════════════════════════════════════════════════════
  let RC = { run: 0, diffs: [], seen: {} };
  function drawPhoto() {
    const el = $(C.photoHost); if (!el) return;
    el.innerHTML = `<div class="mr-box"><div class="mr-t">Check Rosters Against a Photo</div>
      <div class="mr-n" style="margin-bottom:8px">Take a picture of the program or roster sheet. Anything that doesn't match comes up here to accept or reject.</div>
      <input type="file" id="mr-file" accept="image/*" multiple style="display:none">
      <button type="button" class="mr-b w" id="mr-go">📷 Take or Choose a Photo</button><div id="mr-out"></div></div>`;
    $('mr-go').onclick = () => $('mr-file').click();
    $('mr-file').onchange = e => { const f = [...e.target.files]; e.target.value = ''; onFiles(f); };
    $('mr-out').onclick = e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.i != null) { const d = RC.diffs[+b.dataset.i], v = b.dataset.v === '1'; d.ok = d.ok === v ? undefined : v; drawDiffs(); }
      else if (b.dataset.do === 'all') { RC.diffs.forEach(d => { if (d.ok === undefined) d.ok = true; }); drawDiffs(); }
      else if (b.dataset.do === 'save') saveDiffs();
    };
  }
  const out = h => { const o = $('mr-out'); if (o) o.innerHTML = h; };
  function resetPhoto() { RC.run++; RC.diffs = []; out(''); if ($('mr-go')) $('mr-go').disabled = false; }

  async function rcShrink(file){
    let src;
    try{ src=await createImageBitmap(file,{imageOrientation:'from-image'}); }
    catch(e){ src=await new Promise((ok,no)=>{ const im=new Image(); im.onload=()=>ok(im); im.onerror=()=>no(new Error("that photo couldn't be opened")); im.src=URL.createObjectURL(file); }); }
    const w=src.width||src.naturalWidth, h=src.height||src.naturalHeight, k=Math.min(1,1800/Math.max(w,h));
    const c=document.createElement('canvas'); c.width=Math.round(w*k); c.height=Math.round(h*k);
    c.getContext('2d').drawImage(src,0,0,c.width,c.height);
    const u=c.toDataURL('image/jpeg',0.85); return u.slice(u.indexOf(',')+1);
  }
  const rcClean=n=>String(n||'').replace(/["“][^"“”]*["”]/g,' ').replace(/["“”*]/g,'').replace(/\((c|cc|capt\.?|captain)\)/ig,'').replace(/\s+/g,' ').trim();
  const rcNum=n=>{ const m=/\d+/.exec(String(n??'')); return m?String(parseInt(m[0],10)):''; };
  const rcNorm=n=>rcClean(n).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z]/g,'');
  function rcSim(a,b){
    a=rcNorm(a); b=rcNorm(b); if(!a||!b) return 0;
    let prev=Array.from({length:b.length+1},(_,i)=>i);
    for(let i=1;i<=a.length;i++){ const cur=[i];
      for(let j=1;j<=b.length;j++) cur[j]=Math.min(prev[j]+1,cur[j-1]+1,prev[j-1]+(a[i-1]===b[j-1]?0:1));
      prev=cur; }
    return 1-prev[b.length]/Math.max(a.length,b.length);
  }
  const rcSplit=n=>{ const w=rcClean(n).split(' '); return {f:rcNorm(w[0]), l:rcNorm(w.slice(1).join(' '))}; };
  const RC_NICK=[['mike','michael'],['bill','william'],['will','william'],['bob','robert'],['rob','robert'],['jim','james'],['jimmy','james'],['jack','john'],['johnny','john'],
    ['jon','jonathan'],['kate','katherine'],['katie','katherine'],['katie','kathryn'],['kate','kathryn'],['liz','elizabeth'],['beth','elizabeth'],['libby','elizabeth'],['maggie','margaret'],
    ['tony','anthony'],['drew','andrew'],['andy','andrew'],['nick','nicholas'],['zach','zachary'],['zack','zachary'],['jake','jacob'],['charlie','charles'],['chuck','charles'],
    ['ted','theodore'],['teddy','theodore'],['theo','theodore'],['hank','henry'],['harry','henry'],['wes','wesley'],['becca','rebecca'],['lexi','alexis'],['lexi','alexandra'],['ally','allison'],['ollie','oliver'],['eddie','edward'],['dick','richard'],['rick','richard']];
  // Mike / Michael, Gabe / Gabriel: the same kid under a short name.
  function rcSameFirst(a,b){
    if(a===b) return true; const [s,l]=a.length<=b.length?[a,b]:[b,a];
    if(s.length>=2 && l.startsWith(s)) return true;
    if(s.length>=3 && l.length-s.length>=2 && l.startsWith(s.slice(0,3))) return true;
    return RC_NICK.some(([x,y])=>s===x&&l===y);
  }
  const rcClean2=h=>{ const m=/(\d)\s*['’\-‘]\s*(\d{1,2})/.exec(String(h||'')); return m?`${m[1]}'${m[2]}"`:null; };
  function compare(side, photo) {
    const db = C.players(side).filter(p => p.name || p.num).map(p => ({ p, name: String(p.name || '').trim(), num: rcNum(p.num), used: false }));
    const ph = photo.map(x => ({ name: rcClean(x.name), num: rcNum(x.number), raw: x, m: null })).filter(x => x.name);
    const pass = t => ph.forEach(x => { if (x.m) return; const hit = db.filter(d => !d.used && t(x, d)).sort((a, b) => rcSim(x.name, b.name) - rcSim(x.name, a.name))[0]; if (hit) { hit.used = true; x.m = hit; } });
    const S = (x, d) => [rcSplit(x.name), rcSplit(d.name)];
    // Same name, two kids: take the one whose number agrees first.
    pass((x, d) => rcNorm(x.name) === rcNorm(d.name) && x.num === d.num);
    pass((x, d) => rcNorm(x.name) === rcNorm(d.name));
    pass((x, d) => { const [a, b] = S(x, d); return a.l && a.l === b.l && rcSameFirst(a.f, b.f); });
    pass((x, d) => { const [a, b] = S(x, d); return x.num !== '' && x.num === d.num && (rcSim(x.name, d.name) >= .55 || (a.f && a.l && a.f === b.l && a.l === b.f)); });
    pass((x, d) => rcSim(x.name, d.name) >= .8);
    const diffs = [];
    ph.forEach(x => {
      if (!x.m) { diffs.push({ side, type: 'add', name: x.name, num: x.num, raw: x.raw }); return; }
      const d = x.m, [a, b] = S(x, d);
      // Short name vs long name for the same kid: the short one is what he goes by.
      if (rcNorm(x.name) !== rcNorm(d.name) && !(a.l && a.l === b.l && rcSameFirst(a.f, b.f) && a.f.length > b.f.length))
        diffs.push({ side, type: 'name', p: d.p, from: d.name, name: x.name, num: x.num || d.num });
      if (x.num !== '' && x.num !== d.num) diffs.push({ side, type: 'num', p: d.p, name: d.name, from: d.num, num: x.num });
    });
    return { diffs, extra: db.filter(d => !d.used && d.name), matched: ph.filter(x => x.m).length, total: ph.length };
  }
  async function onFiles(list) {
    const files = list.filter(f => /^image\//.test(f.type) || /\.(heic|jpe?g|png)$/i.test(f.name)).slice(0, 4);
    if (!files.length) return;
    if (!C.teamName('home') && !C.teamName('away')) { out('<div class="mr-n" style="color:#b91c1c;margin-top:8px">Pick the teams first.</div>'); return; }
    resetPhoto(); const run = RC.run; $('mr-go').disabled = true;
    out('<div class="mr-n" style="margin-top:8px">Reading the photo… this can take up to a minute. You can keep setting up.</div>');
    try {
      const lists = await readPhoto(await Promise.all(files.map(rcShrink)));
      if (run !== RC.run) return;                          // teams changed while it was reading
      const seen = {}, diffs = [];
      lists.forEach(t => {
        const pl = (t.players || []).filter(p => p && rcClean(p.name)); if (!pl.length) return;
        // Trust the names over the heading when the rosters make it obvious.
        const h = compare('home', pl).matched, a = compare('away', pl).matched;
        const side = Math.max(h, a) >= 3 && h !== a ? (h > a ? 'home' : 'away') : t.side;
        if (!SIDES.includes(side) || seen[side]) return;
        seen[side] = compare(side, pl); diffs.push(...seen[side].diffs);
      });
      if (!seen.home && !seen.away) throw new Error("I couldn't find either team's roster in that photo. Try a closer, straighter shot.");
      RC.seen = seen; RC.diffs = diffs; drawDiffs();
    } catch (e) { if (run === RC.run) out(`<div class="mr-n" style="color:#b91c1c;margin-top:8px">${esc(e.message || 'That didn’t work. Try again.')}</div>`); }
    finally { if (run === RC.run) $('mr-go').disabled = false; }
  }
  async function readPhoto(images) {
    const sport = C.sportName(), g = C.gendered() ? (isGirls(C.gender('home')) ? 'girls ' : 'boys ') : '';
    const ro = s => C.players(s).filter(p => p.name).map(p => `${p.num || ''} ${p.name}`.trim()).join('; ') || '(none on file)';
    const prompt = `These photos show high school ${sport} rosters (a game program, roster sheet or scorebook page) for ${C.teamName('away') || 'the visitors'} at ${C.teamName('home') || 'the home team'}, ${g}varsity ${sport}.

Read the ${g}varsity ${sport} roster for each of these two teams that appears. Ignore other teams, other sports, JV and freshman lists, coaches, managers and athletic directors.

What we have on file, only to help with unclear handwriting:
home = ${C.teamName('home')}: ${ro('home')}
away = ${C.teamName('away')}: ${ro('away')}

Rules:
- Report what the photo says, even where it differs from our list. Finding the differences is the point, so never copy a name or number from our list that you can't see in the photo.
- Include every player. Football rosters can run past 60 names in several columns.
- Names as "First Last", without captain marks or asterisks.
- number is the jersey number as text ("00" stays "00"). If there are separate home and away numbers, use the first. Leave it empty if there isn't one.
- height like 5'10", grade as digits (Fr=9, So=10, Jr=11, Sr=12), position as printed. Leave out anything not shown.
Give the result by calling the save_rosters tool.`;
    const str = { type: 'string' };
    const tool = { name: 'save_rosters', description: 'Save the rosters read from the photos.', input_schema: { type: 'object', required: ['teams'], properties: {
      teams: { type: 'array', items: { type: 'object', required: ['side', 'players'], properties: {
        side: { type: 'string', enum: ['home', 'away', 'unknown'] },
        players: { type: 'array', items: { type: 'object', required: ['name', 'number'], properties: { name: str, number: str, grade: str, height: str, position: str } } } } } } } } };
    const content = images.map(data => ({ type: 'image', source: { type: 'base64', media_type: 'image/jpeg', data } }));
    content.push({ type: 'text', text: prompt });
    let resp;
    try { resp = await fetch(`${MBR.SB_URL}/functions/v1/claude-proxy`, { method: 'POST', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${MBR.SB_KEY}` },
      body: JSON.stringify({ model: 'claude-sonnet-5-5', max_tokens: 32000, tools: [tool], tool_choice: { type: 'auto' }, messages: [{ role: 'user', content }] }) }); }
    catch (e) { throw new Error('No connection. Try again when you have signal.'); }
    const d = await resp.json().catch(() => ({}));
    if (!resp.ok || d.error) { console.error('[roster photo]', d); throw new Error('The photo reader had a problem. Try again in a minute.'); }
    const use = (d.content || []).find(b => b.type === 'tool_use');
    if (!use || !use.input || !Array.isArray(use.input.teams)) throw new Error("I couldn't read that photo. Try a closer, straighter shot.");
    return use.input.teams;
  }
  const tag = n => n !== '' && n != null ? '#' + esc(n) + ' ' : '';
  function drawDiffs() {
    const line = d => d.type === 'add' ? `<b>${tag(d.num)}${esc(d.name)}</b><small>In the photo, not on our roster. Accept adds the player.</small>`
      : d.type === 'num' ? `<b>${esc(d.name)}: ${tag(d.from) || 'no number '}→ ${tag(d.num)}</b><small>Different number in the photo.</small>`
      : `<b>${tag(d.num)}${esc(d.from)} → ${esc(d.name)}</b><small>Spelled differently in the photo.</small>`;
    let h = '';
    SIDES.forEach(s => {
      const t = RC.seen[s]; h += `<div class="mr-t" style="margin-top:12px">${esc(C.teamName(s) || s)}</div>`;
      if (!t) { h += '<div class="mr-n">Not in the photo.</div>'; return; }
      const ds = RC.diffs.filter(d => d.side === s);
      h += `<div class="mr-n">${ds.length ? `${t.total} players in the photo, ${ds.length} difference${ds.length === 1 ? '' : 's'}` : `✓ All ${t.total} players match`}</div>`;
      if (t.extra.length) h += `<div class="mr-n">Not in the photo, still available: ${t.extra.map(d => tag(d.num) + esc(d.name)).join(', ')}</div>`;
      ds.forEach(d => { const i = RC.diffs.indexOf(d);
        h += `<div class="mr-row"><div>${line(d)}</div><button type="button" class="y${d.ok === true ? ' on' : ''}" data-i="${i}" data-v="1">Accept</button><button type="button" class="n${d.ok === false ? ' on' : ''}" data-i="${i}" data-v="0">Reject</button></div>`; });
    });
    if (RC.diffs.length) { const n = RC.diffs.filter(d => d.ok).length;
      h += `<div style="display:flex;gap:8px;margin-top:8px"><button type="button" class="mr-b" style="flex:1" data-do="all">Accept all</button><button type="button" class="mr-b go" id="mr-save" style="flex:1" data-do="save" ${n ? '' : 'disabled'}>Save ${n} change${n === 1 ? '' : 's'}</button></div>`; }
    out(h);
  }
  async function saveDiffs() {
    const list = RC.diffs.filter(d => d.ok), run = RC.run, tid = { home: C.teamId('home'), away: C.teamId('away') };
    if (!list.length) return;
    const jobs = [];
    C.players('home'); C.players('away');                  // pull any half-typed edits off the screen first
    list.forEach(d => {
      if (d.type === 'add') {
        const ref = C.add(d.side, { num: d.num, name: d.name, position: cleanPos(d.raw.position) || '' });
        const num = /\d/.test(d.raw.number || '') ? String(d.raw.number).trim() : '';
        jobs.push(async () => { const id = await dbAdd(tid[d.side], { name: d.name, num, grade: rcNum(d.raw.grade), height: rcClean2(d.raw.height), position: d.raw.position }); if (id && ref) ref.dbId = id; });
        return;
      }
      C.fix(d.p.ref, d.type === 'num' ? { num: d.num } : { name: d.name });
      const patch = d.type === 'num' ? { number: d.num } : { name: d.name };
      jobs.push(async () => { if (d.p.ref.dbId) return dbFix(tid[d.side], d.p.ref.dbId, patch); });
    });
    SIDES.forEach(s => { if (list.some(d => d.side === s)) C.done(s); });
    out('<div class="mr-n" style="margin-top:8px">Saving…</div>');
    let bad = 0; for (const j of jobs) { try { await j(); } catch (e) { bad++; console.warn('roster save', e); } }
    if (run !== RC.run) return;
    RC.diffs = []; const n = list.length;
    out(`<div class="mr-n" style="margin-top:8px;color:${bad ? '#b45309' : '#16a34a'}">✓ ${n} change${n === 1 ? '' : 's'} made for this game${bad ? `, but ${bad} couldn't be saved to the roster database` : C.testMode() ? ' (test mode: database not changed)' : ' and saved to the roster'}.</div>`);
  }

  // ══ TEAMS I SCORE ═════════════════════════════════════════════════════
  let FW = [], fwAdding = false;
  const fwKey = () => 'mbr_follow_' + C.sportKey(), fwMeta = () => 'scores_for_' + C.sportKey();
  function fwLoad() { try { FW = JSON.parse(localStorage.getItem(fwKey()) || '[]') || []; } catch (e) { FW = []; } }
  const fwStore = () => { try { localStorage.setItem(fwKey(), JSON.stringify(FW)); } catch (e) {} };
  const mine = (homeId, awayId) => FW.some(t => t.id === homeId || t.id === awayId);
  function drawFollow(note) {
    const el = $(C.followHost); if (!el) return;
    el.innerHTML = `<div class="mr-box"><div class="mr-t">Teams I Score</div>
      ${FW.length ? '' : '<div class="mr-n">Score the same team all season? Add it and its games go to the top of the list.</div>'}
      <div class="mr-f">${FW.map((t, i) => `<span class="mr-chip">★ ${esc(t.name)}${t.gender ? ' ' + (isGirls(t.gender) ? 'Girls' : 'Boys') : ''} <button type="button" data-x="${i}" aria-label="Remove">✕</button></span>`).join('')}
      ${fwAdding ? '' : '<button type="button" class="mr-b" style="padding:7px 12px" data-do="open">+ Add a team</button>'}</div>
      ${fwAdding ? `<div class="mr-f"><input class="mr-in" id="mr-fw" list="mr-fwl" placeholder="School" autocomplete="off" style="flex:1"><datalist id="mr-fwl"></datalist>
        ${C.gendered() ? '<select class="mr-in" id="mr-fwg"><option value="boys">Boys</option><option value="girls">Girls</option></select>' : ''}<button type="button" class="mr-b" data-do="add">Add</button></div>` : ''}
      <div class="mr-n" id="mr-fwm" style="margin-top:5px">${note || (FW.length ? (MBR.isSignedIn() ? 'Saved to your account.' : 'Saved on this phone. Sign in to have it on every phone you use.') : '')}</div></div>`;
    el.onclick = e => { const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.x != null) { FW.splice(+b.dataset.x, 1); fwChanged(); }
      else if (b.dataset.do === 'open') { fwAdding = true; drawFollow(); $('mr-fw').focus();
        MBR.loadSchools().then(l => { const d = $('mr-fwl'); if (d) d.innerHTML = (l || []).map(n => `<option value="${esc(n)}">`).join(''); }); }
      else if (b.dataset.do === 'add') fwAdd(); };
  }
  async function fwAdd() {
    const typed = $('mr-fw').value.trim(), gs = $('mr-fwg'), gender = gs ? gs.value : '', key = C.sportKey(); if (!typed) return;
    $('mr-fwm').textContent = 'Looking up…';
    let row = null;
    try {
      const list = await MBR.loadSchools(), name = (list || []).find(n => n.toLowerCase() === typed.toLowerCase()) || typed;
      const rows = await MBR.sbFetch(`teams?school_name=eq.${encodeURIComponent(name)}&sport_id=eq.${C.sportId()}${gender ? `&gender=ilike.${gender}` : ''}&owner_id=is.null&select=id,school_name,gender&limit=1`);
      row = Array.isArray(rows) && rows[0];
    } catch (e) { if ($('mr-fwm')) $('mr-fwm').textContent = 'No connection. Try again.'; return; }
    if (key !== C.sportKey()) return;
    if (!row) { if ($('mr-fwm')) $('mr-fwm').textContent = `No ${gender ? gender + ' ' : ''}${C.sportName()} team found for "${typed}". Pick the school from the list.`; return; }
    if (!FW.some(t => t.id === row.id)) FW.push({ id: row.id, name: row.school_name, gender });
    fwAdding = false; fwChanged();
  }
  function fwChanged() { fwStore(); try { localStorage.setItem(fwKey() + '_dirty', '1'); } catch (e) {} drawFollow(); if (C.onFollow) C.onFollow(); fwSync(); }
  async function fwSync() {
    if (!MBR.isSignedIn()) return;
    const key = fwKey(), meta = fwMeta();
    try {
      const s = await MBR.ensureSession(); if (!s) return;
      const h = { apikey: MBR.SB_KEY, Authorization: `Bearer ${s.access_token}`, 'Content-Type': 'application/json' }, url = `${MBR.SB_URL}/auth/v1/user`;
      const u = await (await fetch(url, { headers: h })).json(); if (!u || !u.id || key !== fwKey()) return;
      const acct = u.user_metadata && u.user_metadata[meta], before = JSON.stringify(FW);
      if (localStorage.getItem(key + '_dirty')) {
        const r = await fetch(url, { method: 'PUT', headers: h, body: JSON.stringify({ data: { [meta]: FW } }) });
        if (r.ok) localStorage.removeItem(key + '_dirty');
      } else if (Array.isArray(acct)) { FW = acct; fwStore(); }
      if (key !== fwKey()) return;
      if (!fwAdding) drawFollow();
      if (before !== JSON.stringify(FW) && C.onFollow) C.onFollow();
    } catch (e) { console.warn('teams I score', e); }
  }
  // The page switched sport (soccer → lacrosse, baseball → softball).
  function sportChanged() { if (!C) return; fwAdding = false; resetPhoto(); fwLoad(); drawFollow(); fwSync(); }

  // ══ KEYPAD ════════════════════════════════════════════════════════════
  function overlay(html, cls) {
    const o = document.createElement('div'); o.className = 'mr-ov'; o.innerHTML = `<div class="mr-card ${cls || ''}">${html}</div>`;
    document.body.appendChild(o); return o;
  }
  function askNumber(title, cb, okLabel) {
    let v = '';
    const o = overlay(`<div class="mr-h">${esc(title)}</div><div class="mr-n">Jersey number. You can add the name later.</div><div class="mr-num">#</div>
      <div class="mr-kp">${[1,2,3,4,5,6,7,8,9].map(n => `<button type="button" data-n="${n}">${n}</button>`).join('')}<button type="button" data-n="x">⌫</button><button type="button" data-n="0">0</button><button type="button" class="go" data-n="ok">${esc(okLabel || 'ADD')}</button></div>
      <button type="button" class="mr-b w" data-n="no">Cancel</button>`, 'k');
    o.onclick = e => { const b = e.target.closest('button'); if (!b) return; const n = b.dataset.n;
      if (n === 'no') { o.remove(); return; }
      if (n === 'ok') { if (v === '') return; o.remove(); cb(String(parseInt(v, 10))); return; }
      v = n === 'x' ? v.slice(0, -1) : (v + n).slice(-2);
      o.querySelector('.mr-num').textContent = '#' + v; };
  }
  const tempName = (team, num) => `${String(team || 'Team').trim()} #${num}`;
  const isTemp = name => /\s#\d+$/.test(String(name || ''));

  // ══ NAMES, LATER ══════════════════════════════════════════════════════
  // list: [{name, num, team, side}] of nameless players.
  // save(item, realName) returns an error message, or nothing when it worked.
  function askNames(list, save, addNew) {
    const o = overlay(`<div class="mr-h">Players Without Names</div><div class="mr-n" style="margin-bottom:8px">${list.length ? 'Fill in the ones you know. The rest can wait.' : 'Everyone has a name.'}</div>
      ${list.map((p, i) => `<div style="margin-bottom:8px"><div class="mr-t">${esc(p.team)} #${esc(p.num)}</div><input class="mr-in" style="width:100%" data-i="${i}" placeholder="Name" autocapitalize="words" autocomplete="off"></div>`).join('')}
      <div class="mr-n" data-err style="color:#b91c1c"></div>
      <div style="display:flex;gap:8px;margin:8px 0"><button type="button" class="mr-b" style="flex:1" data-n="no">Close</button>${list.length ? '<button type="button" class="mr-b go" style="flex:1" data-n="ok">Save</button>' : ''}</div>
      ${addNew ? SIDES.map(s => `<button type="button" class="mr-b w" style="margin-top:6px" data-add="${s}">+ Player for ${esc(C.teamName(s) || s)}</button>`).join('') : ''}`);
    o.onclick = e => { const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.n === 'no') o.remove();
      else if (b.dataset.add) { o.remove(); addNew(b.dataset.add); }
      else if (b.dataset.n === 'ok') {
        let err = '';
        o.querySelectorAll('input').forEach(inp => { const nm = rcClean(inp.value), it = list[+inp.dataset.i]; if (!nm || it.done) return;
          const m = /#\d+$/.test(nm) ? 'Type the player\'s name.' : save(it, nm); if (m) err = m; else { it.done = true; inp.disabled = true; } });
        if (err) o.querySelector('[data-err]').textContent = err; else o.remove();
      } };
  }

  // Swap "Windham #3" for the real name everywhere inside some state: strings,
  // object keys ("home_Windham_#3" too), nested lists. Works in place, so
  // references the game is holding stay good.
  const reFor = from => new RegExp(from.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/ /g, '([ _])') + '(?!\\d)', 'g');
  function swap(str, from, to) { return str.replace(reFor(from), (m, sep) => sep === '_' ? to.replace(/\s+/g, '_') : to); }
  function rename(obj, from, to, seen) {
    seen = seen || new WeakSet();
    if (!obj || typeof obj !== 'object' || seen.has(obj)) return;
    seen.add(obj);
    Object.keys(obj).forEach(k => {
      const v = obj[k];
      if (typeof v === 'string') { if (v.indexOf('#') >= 0) obj[k] = swap(v, from, to); }
      else rename(v, from, to, seen);
      if (!Array.isArray(obj) && k.indexOf('#') >= 0) { const k2 = swap(k, from, to); if (k2 !== k) { obj[k2] = obj[k]; delete obj[k]; } }
    });
  }

  // …and on every play already sent, plus any still waiting for signal.
  const RQ = 'mbr_rename_queue';
  const rqLoad = () => { try { return JSON.parse(localStorage.getItem(RQ) || '[]') || []; } catch (e) { return []; } };
  const inJson = v => JSON.stringify(v).slice(1, -1);
  function rowEdit(r, from, to) {
    const e = {};
    if (r.player_name === from) e.player_name = to;
    if (r.pitcher_name === from) e.pitcher_name = to;
    let n = r.notes; const obj = n && typeof n === 'object'; if (obj) n = JSON.stringify(n);
    if (n && n.indexOf('#') >= 0) { const n2 = n.replace(reFor(from), () => /^\s*[\[{]/.test(n) ? inJson(to) : to); if (n2 !== n) e.notes = n2; }
    return Object.keys(e).length ? e : null;
  }
  function renameOnline(from, to) {
    const gid = C.gameId(); if (!gid || C.testMode()) return;
    const q = rqLoad(); q.push({ gid, from, to, at: Date.now() });
    try { localStorage.setItem(RQ, JSON.stringify(q)); } catch (e) {}
    fixQueued(from, to, gid); clearTimeout(_rT); _rT = setTimeout(runRenames, 300);   // several names saved together go up together
  }
  function fixQueued(from, to, gid) {
    try { const q = MBR.queueLoad(); let hit = false;
      q.forEach(it => { if (it.row && it.row.game_id === gid) { const e = rowEdit(it.row, from, to); if (e) { Object.assign(it.row, e); hit = true; } } });
      if (hit) MBR.queueSave(q); } catch (e) {}
  }
  let _rBusy = false, _rT = 0;
  async function runRenames() {
    if (_rBusy || !navigator.onLine) return; const q = rqLoad(); if (!q.length) return; _rBusy = true;
    try {
      const rows = {};
      for (const j of q.slice()) {
        if (!rows[j.gid]) { rows[j.gid] = [];
          for (let off = 0; ; off += 1000) { const r = await MBR.sbFetch(`game_events?game_id=eq.${j.gid}&select=id,event_type,player_name,pitcher_name,notes&order=created_at.asc&limit=1000&offset=${off}`);
            if (!Array.isArray(r)) throw new Error('read plays'); rows[j.gid].push(...r); if (r.length < 1000) break; } }
        const edits = [], finals = [];
        rows[j.gid].forEach(r => { const e = rowEdit(r, j.from, j.to); if (!e) return;
          if (r.event_type === 'player_final_stats') { finals.push([r, e]); return; }      // can't be edited, only replaced
          Object.assign(r, e); edits.push(Object.assign({ id: r.id }, e)); });
        for (const [r, e] of finals) {
          const full = await MBR.sbFetch(`game_events?id=eq.${r.id}&select=*`); if (!Array.isArray(full)) throw new Error('read final stats'); if (!full[0]) continue;
          const row = Object.assign({}, full[0], e); delete row.id; delete row.created_at;
          const there = rows[j.gid].some(x => x !== r && x.event_type === 'player_final_stats' && x.player_name === row.player_name && x.notes === row.notes);
          if (!there) { const a = await fetch(`${MBR.SB_URL}/rest/v1/game_events`, { method: 'POST', headers: H({ Prefer: 'return=minimal' }), body: JSON.stringify(row) }); if (!a.ok) throw new Error('final stats ' + a.status); }
          const x = await fetch(`${MBR.SB_URL}/rest/v1/game_events?id=eq.${r.id}`, { method: 'DELETE', headers: H({ Prefer: 'return=minimal' }) }); if (!x.ok) throw new Error('old final stats ' + x.status);
          Object.assign(r, e);
        }
        if (edits.length) { const r = await fetch(`${MBR.SB_URL}/rest/v1/rpc/mbr_edit_game_events`, { method: 'POST', headers: H(), body: JSON.stringify({ p_edits: edits }) }); if (!r.ok) throw new Error('rename ' + r.status); }
        // Go round once more a little later: a play can still be on its way up.
        const left = rqLoad(), i = left.findIndex(x => x.gid === j.gid && x.from === j.from && x.at === j.at);
        if (i >= 0) { if (Date.now() - j.at > 20000) left.splice(i, 1); localStorage.setItem(RQ, JSON.stringify(left)); }
      }
    } catch (e) { console.warn('rename will retry', e); }
    finally { _rBusy = false; }
  }
  setInterval(runRenames, 25000);
  global.addEventListener('online', runRenames);

  // Real name found: keep him for next time.
  function saveNew(side, p) { return dbAdd(C.teamId(side), p).catch(e => { console.warn('player save', e); return null; }); }

  global.MBRRoster = { init, resetPhoto, sportChanged, mine, askNumber, askNames, tempName, isTemp, rename, renameOnline, saveNew, _compare: compare };
})(window);
