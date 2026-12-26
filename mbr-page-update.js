/* mbr-page-update.js: the "Update this page" form on player and coach pages.
   Loaded only when someone taps the link. Nothing changes until it's approved in updates.html.
   No uploads, on purpose. Current players never see the link; the database refuses them too. */
(function () {
  'use strict';
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const season = y => `${y - 1}-${String(y % 100).padStart(2, '0')}`;
  const TWO = ['basketball', 'soccer', 'lacrosse'];
  const css = `.pu{margin-top:22px;border:1px solid #e2e2e2;border-radius:10px;padding:18px 16px;color:#111;font-size:15px;line-height:1.45}
.pu h2{font-weight:600;font-size:20px;margin:0 0 4px}.pu h3{font-weight:600;font-size:16px;margin:20px 0 8px}.pu .sm{color:#555;font-size:14px}
.pu input,.pu select,.pu textarea{font:400 16px 'Barlow',sans-serif;border:1px solid #bbb;border-radius:6px;padding:9px 10px;background:#fff;color:#111;width:100%;min-width:0;box-sizing:border-box}
.pu label{display:block;font-size:14px;color:#444}.pu label span{display:block;margin-bottom:3px}
.pu .r{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;padding:12px 0;border-top:1px solid #eee}.pu .r .w{grid-column:1/-1}
.pu .r .t{display:flex;justify-content:space-between;gap:10px;font-weight:600}
.pu button{font:600 15px 'Barlow',sans-serif;border:1px solid #bbb;background:#fff;border-radius:6px;padding:9px 14px;cursor:pointer;color:#111}
.pu button.go{background:#1a7a4a;border-color:#1a7a4a;color:#fff}.pu button.x{border:0;padding:0;color:#b3261e;font-weight:500;font-size:14px;background:none}
.pu button:disabled{opacity:.5}.pu .btns{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}.pu .msg{margin-top:12px;font-weight:600;color:#b3261e}.pu .hp{position:absolute;left:-9999px}
.pu :focus-visible{outline:2px solid #1a7a4a;outline-offset:1px}`;

  window.MBRPageUpdate = function (box, o) {   // o: {url,key,id,name,gender,rows,gradYear,cur,sports:[[id,key,label]]}
    if (!document.getElementById('pu-css')) { const s = document.createElement('style'); s.id = 'pu-css'; s.textContent = css; document.head.appendChild(s); }
    const H = { apikey: o.key, Authorization: `Bearer ${o.key}`, 'Content-Type': 'application/json' };
    const years = max => { let h = '<option value="">Choose</option>'; for (let y = max; y >= 1920; y--) h += `<option value="${y}">${season(y)}</option>`; return h; };
    const PLAY = years(o.cur - 1), COACH = years(o.cur);
    const sports = `<option value="">Choose</option>${o.sports.map(s => `<option value="${s[0]}" data-two="${TWO.includes(s[1]) ? 1 : ''}">${esc(s[2])}</option>`).join('')}`;
    const f = (label, name, attrs, val) => `<label><span>${label}</span><input name="${name}" ${attrs || ''} value="${esc(val)}"></label>`;
    const details = r => f('Number', 'number', 'inputmode="numeric" maxlength="2" autocomplete="off"', r && r.number) + f('Height', 'height', `placeholder="6'1" maxlength="5" autocomplete="off"`, r && r.height) + f('Position', 'position', 'maxlength="20" autocomplete="off"', r && r.position);
    const rows = o.rows.filter(r => r.id).slice().sort((a, b) => b.season_year - a.season_year);
    box.innerHTML = `<form class="pu" novalidate><h2>Update this page</h2><p class="sm">Tell us what's missing or wrong for ${esc(o.name)}. We check everything before it goes on the page.</p>
      ${rows.length ? `<h3>Seasons on this page</h3>${rows.map(r => `<div class="r" data-k="season" data-pid="${esc(r.id)}"><div class="w t">${season(r.season_year)} ${esc(r.school)} ${esc(r.sport)}</div>${details(r)}</div>`).join('')}` : ''}
      <h3>Other seasons played</h3><div data-list="play"></div><button type="button" data-add="play">Add seasons played</button>
      <h3>After high school</h3>${(o.career || []).filter(c => c.current).map(c => `<div class="r" data-k="left" data-cid="${esc(c.id)}"><div class="w t">${esc(c.kind === 'prep' ? 'Playing' : c.role || (c.kind === 'coach' ? 'Coaching' : 'Playing'))}, ${esc(c.place)}</div><label><span>Still there?</span><select name="still"><option>Yes</option><option>No</option></select></label></div>`).join('')}
      <div data-list="after"></div><button type="button" data-add="after">Add prep school, college, pro or a job</button>
      <h3>High school head coaching</h3><div data-list="coach"></div><button type="button" data-add="coach">Add a coaching job</button>
      <h3>Anything else</h3><div class="r" style="border:0;padding-top:0">${f('Graduation year', 'grad', 'inputmode="numeric" maxlength="4" autocomplete="off"', o.gradYear)}
        <label class="w"><span>Something else we should fix</span><textarea name="other" rows="3" maxlength="600"></textarea></label></div>
      <h3>About you</h3><div class="r" style="border:0;padding-top:0">${f('Your name', 'who', 'autocomplete="name" maxlength="100"')}${f('Your email', 'mail', 'type="email" autocomplete="email" maxlength="200"')}
        <label><span>How do you know them?</span><select name="rel"><option value="">Choose</option><option>This is me</option><option>Family</option><option>Coach or teammate</option><option>Other</option></select></label></div>
      <p class="sm">Your email isn't shown on the site. We only use it if we have a question.</p>
      <label class="hp" aria-hidden="true">Website<input name="site" tabindex="-1" autocomplete="off"></label>
      <div class="btns"><button class="go" type="submit">Send</button><button type="button" data-cancel>Cancel</button></div><div class="msg" role="status"></div></form><datalist id="pu-schools"></datalist>`;
    const form = box.querySelector('form'), msg = form.querySelector('.msg');
    fetch(`${o.url}/rest/v1/school_search?select=school_name&order=school_name.asc`, { headers: H }).then(r => r.json()).then(l => { box.querySelector('#pu-schools').innerHTML = l.map(s => `<option value="${esc(s.school_name)}">`).join(''); }).catch(() => {});

    const add = k => {
      const d = document.createElement('div'); d.className = 'r'; d.dataset.k = k;
      if (k === 'after') {
        d.innerHTML = `<div class="w t"><span>After high school</span><button type="button" class="x" data-x>Remove</button></div>
          <label><span>What</span><select name="kind"><option value="">Choose</option><option value="prep">Played at a prep school</option><option value="college">Played in college</option><option value="pro">Played pro</option><option value="coach">College or pro coach</option><option value="work">Other job</option></select></label>
          <label><span>Now or in the past?</span><select name="now"><option value="">Choose</option><option value="1">Now</option><option value="0">In the past</option></select></label>
          <label class="w"><span>School, team or employer</span><input name="place" maxlength="80" autocomplete="off"></label>
          <label data-s><span>Sport</span><select name="sport">${sports}</select></label>
          <label data-t hidden><span>Job title</span><input name="role" maxlength="80" autocomplete="off"></label>
          <label class="w"><span>Link to a roster, stats or bio (optional)</span><input name="url" type="url" maxlength="400" placeholder="https://" autocomplete="off"></label>`;
        form.querySelector('[data-list="after"]').appendChild(d); d.querySelector('select').focus();
        return;
      }
      d.innerHTML = `<div class="w t"><span>${k === 'play' ? 'Played' : 'Coached'}</span><button type="button" class="x" data-x>Remove</button></div>
        <label class="w"><span>School</span><input name="school" list="pu-schools" maxlength="60" autocomplete="off"></label>
        <label><span>Sport</span><select name="sport">${sports}</select></label>${k === 'coach' || !o.gender ? '<label data-g hidden><span>Team</span><select name="gender"><option value="">Choose</option><option>Boys</option><option>Girls</option></select></label>' : ''}
        <label><span>First season</span><select name="from">${k === 'play' ? PLAY : COACH}</select></label><label><span>Last season</span><select name="to">${k === 'play' ? PLAY : COACH}</select></label>${k === 'play' ? details() : ''}`;
      form.querySelector(`[data-list="${k}"]`).appendChild(d); d.querySelector('input').focus();
    };
    form.addEventListener('click', e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.add) add(b.dataset.add);
      if ('x' in b.dataset) b.closest('.r').remove();
      if ('cancel' in b.dataset) o.onClose();
    });
    form.addEventListener('change', e => {
      if (e.target.name === 'kind') { const r = e.target.closest('.r'), v = e.target.value; r.querySelector('[data-s]').hidden = v === 'work'; r.querySelector('[data-t]').hidden = v !== 'coach' && v !== 'work'; return; }
      if (e.target.name !== 'sport') return;
      const g = e.target.closest('.r').querySelector('[data-g]'); if (g) g.hidden = !e.target.selectedOptions[0].dataset.two;
    });
    // 6'1", 6-1, 6 1, 6 ft 1 all become 6'1
    const height = v => { v = v.trim(); if (!v) return ''; const m = v.match(/^([4-7])\s*(?:'|’|′|-|ft\.?|feet|\s)\s*(\d{1,2})?\s*(?:"|”|″|''|'|in\.?|inches)?$/i); if (!m || +(m[2] || 0) > 11) throw new Error(`Height should look like 6'1`); return `${m[1]}'${+(m[2] || 0)}`; };
    const number = v => { v = v.trim().replace(/^#/, ''); if (v && !/^\d{1,2}$/.test(v)) throw new Error('Numbers can only be one or two digits'); return v; };
    const collect = () => {
      const items = [];
      form.querySelectorAll('[data-k]').forEach(d => {
        const v = n => { const x = d.querySelector(`[name="${n}"]`); return x ? x.value.trim() : ''; }, k = d.dataset.k;
        if (k === 'left') { if (v('still') === 'No') items.push({ k, cid: d.dataset.cid }); return; }
        if (k === 'after') {
          if (![...d.querySelectorAll('input,select')].some(x => x.value.trim())) return;
          const kind = v('kind'), url = v('url') && !/^[a-z]+:/i.test(v('url')) ? `https://${v('url')}` : v('url').replace(/^http:/i, 'https:');
          if (!kind || !v('now') || !v('place')) throw new Error("Please say what they did, where, and if it's now or in the past");
          if (kind !== 'work' && !v('sport')) throw new Error('Please choose the sport');
          if (kind === 'work' && !v('role')) throw new Error('Please add the job title');
          items.push(Object.assign({ k, kind, place: v('place'), now: v('now') === '1' }, kind !== 'work' ? { sport_id: v('sport') } : {}, (kind === 'coach' || kind === 'work') && v('role') ? { role: v('role') } : {}, url ? { url } : {}));
          return;
        }
        if (k === 'season') {
          const r = rows.find(x => x.id === d.dataset.pid), it = { k, pid: r.id };
          if (v('number') !== String(r.number == null ? '' : r.number).trim() && v('number')) it.number = number(v('number'));
          if (v('height') !== String(r.height || '').trim() && v('height')) { const h = height(v('height')); if (h !== String(r.height || '').replace(/["']+$/, '')) it.height = h; }
          if (v('position') !== String(r.position || '').trim() && v('position')) it.position = v('position');
          if (Object.keys(it).length > 2) items.push(it);
          return;
        }
        if (![...d.querySelectorAll('input,select')].some(x => x.value.trim())) return;
        const from = +v('from'), to = +(v('to') || v('from')), two = d.querySelector('[name="sport"]').selectedOptions[0].dataset.two;
        if (!v('school') || !v('sport') || !from) throw new Error('Please fill in the school, sport and seasons');
        if (to < from) throw new Error('The last season is before the first one');
        if (k === 'play' && to - from > 5) throw new Error('Please check the seasons played');
        if ((k === 'coach' || !o.gender) && two && !v('gender')) throw new Error('Please choose the boys or girls team');
        items.push(Object.assign({ k, school: v('school'), sport_id: v('sport'), from, to }, two && v('gender') ? { gender: v('gender') } : {}, k === 'coach' ? {} : { number: number(v('number')), height: height(v('height')), position: v('position') }));
      });
      const g = form.elements.grad.value.trim();
      if (g && g !== String(o.gradYear || '')) { if (!/^(19|20)\d\d$/.test(g) || +g >= o.cur) throw new Error('Please check the graduation year'); items.push({ k: 'grad', v: +g }); }
      if (form.elements.other.value.trim()) items.push({ k: 'other', v: form.elements.other.value.trim() });
      return items;
    };
    form.addEventListener('submit', async e => {
      e.preventDefault(); msg.textContent = '';
      const btn = form.querySelector('.go'), E = form.elements;
      try {
        const items = collect();
        if (!items.length) throw new Error("You haven't changed anything yet");
        if (E.who.value.trim().length < 2 || !/^\S+@\S+\.\S+$/.test(E.mail.value.trim())) throw new Error('Please add your name and email');
        if (!E.rel.value) throw new Error('Please say how you know them');
        btn.disabled = true;
        const r = await fetch(`${o.url}/rest/v1/rpc/page_update_submit`, { method: 'POST', headers: H, body: JSON.stringify({ p_athlete: o.id, p_items: items, p_name: E.who.value, p_email: E.mail.value.trim(), p_relation: E.rel.value, p_site: E.site.value }) });
        if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.code === 'P0001' && j.message ? j.message : "That didn't go through. Please try again"); }
        box.innerHTML = `<div class="pu" role="status" tabindex="-1"><h2>Thanks, we got it</h2><p class="sm">We'll look it over before anything changes on the page.</p></div>`;
        box.firstChild.focus();
      } catch (x) { btn.disabled = false; msg.textContent = `${x.message}.`; }
    });
    form.querySelector('h2').tabIndex = -1; form.querySelector('h2').focus();
  };
})();
