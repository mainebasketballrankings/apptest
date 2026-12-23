// Football side of the Player Stats page (tournament.html / tournament_embed.html).
// Adds a Basketball | Football switch. Basketball is left exactly as it was: its
// filters and views are hidden, not changed, while Football is showing.
//
// Football stats come from the same two places as the football team pages:
//   1. players table: season totals (box score imports and loaded past seasons)
//   2. live-scored games (player_final_stats), for games with no imported box score
(function () {
  'use strict';
  var FB = 'fa905ca5-f416-409b-81ac-777179ee5576';
  var FIRST = 2019;                       // earliest football season with stats
  var KEYS = ['pass_comp', 'pass_att', 'pass_yds', 'pass_td', 'pass_int', 'rush_att', 'rush_yds', 'rush_td',
    'rec', 'rec_yds', 'rec_td', 'tkl', 'tkl_ast', 'sk', 'def_int', 'pd'];
  var LIVE = { pc: 'pass_comp', pa: 'pass_att', pyd: 'pass_yds', ptd: 'pass_td', pint: 'pass_int', ra: 'rush_att', ryd: 'rush_yds', rtd: 'rush_td',
    rec: 'rec', recyd: 'rec_yds', rectd: 'rec_td', tkl: 'tkl', ast: 'tkl_ast', sack: 'sk', dint: 'def_int', pd: 'pd' };
  var CLASS_ORDER = ['A', 'B', 'C', 'D', '8Large', '8Small'];
  var CLASS_LABEL = { '8Large': '8-Man Large', '8Small': '8-Man Small' };
  var clsLabel = function (c) { return CLASS_LABEL[c] || c; };
  var avg = function (y, n) { return n ? (y / n).toFixed(1) : '—'; };
  var pct = function (m, a) { return a ? (m / a * 100).toFixed(1) + '%' : '—'; };
  var tot = function (s) { return s.tkl + s.tkl_ast; };

  // Columns: [heading, what to show, what to sort by]
  var CATS = [
    { key: 'pass', label: 'Passing', has: function (s) { return s.pass_att > 0; }, sort: 1, cols: [
      ['C/A', function (s) { return s.pass_comp + '/' + s.pass_att; }, function (s) { return s.pass_comp; }],
      ['YDS', function (s) { return s.pass_yds; }], ['TD', function (s) { return s.pass_td; }], ['INT', function (s) { return s.pass_int; }],
      ['CMP%', function (s) { return pct(s.pass_comp, s.pass_att); }, function (s) { return s.pass_comp / s.pass_att; }]] },
    { key: 'rush', label: 'Rushing', has: function (s) { return s.rush_att > 0; }, sort: 1, cols: [
      ['ATT', function (s) { return s.rush_att; }], ['YDS', function (s) { return s.rush_yds; }],
      ['AVG', function (s) { return avg(s.rush_yds, s.rush_att); }, function (s) { return s.rush_yds / s.rush_att; }], ['TD', function (s) { return s.rush_td; }]] },
    { key: 'recv', label: 'Receiving', has: function (s) { return s.rec > 0; }, sort: 1, cols: [
      ['REC', function (s) { return s.rec; }], ['YDS', function (s) { return s.rec_yds; }],
      ['AVG', function (s) { return avg(s.rec_yds, s.rec); }, function (s) { return s.rec_yds / s.rec; }], ['TD', function (s) { return s.rec_td; }]] },
    { key: 'def', label: 'Defense', has: function (s) { return tot(s) + s.sk + s.def_int + s.pd > 0; }, sort: 2, cols: [
      ['TKL', function (s) { return s.tkl; }], ['AST', function (s) { return s.tkl_ast; }], ['TOT', tot],
      ['SK', function (s) { return s.sk; }], ['INT', function (s) { return s.def_int; }], ['PD', function (s) { return s.pd; }]] }
  ];
  var LEADERS = [
    ['Passing Yards', function (s) { return s.pass_yds; }], ['Passing Touchdowns', function (s) { return s.pass_td; }],
    ['Rushing Yards', function (s) { return s.rush_yds; }], ['Rushing Touchdowns', function (s) { return s.rush_td; }],
    ['Receiving Yards', function (s) { return s.rec_yds; }], ['Receiving Touchdowns', function (s) { return s.rec_td; }],
    ['Receptions', function (s) { return s.rec; }],
    ['Yards Per Carry (30+ carries)', function (s) { return s.rush_att >= 30 ? s.rush_yds / s.rush_att : 0; }, function (v) { return v.toFixed(1); }],
    ['Completion % (30+ attempts)', function (s) { return s.pass_att >= 30 ? s.pass_comp / s.pass_att * 100 : 0; }, function (v) { return v.toFixed(1) + '%'; }],
    ['Total Tackles', tot], ['Sacks', function (s) { return s.sk; }], ['Interceptions', function (s) { return s.def_int; }]
  ];

  var st = { on: false, view: 'leaders', cat: 'pass', season: null, cls: 'All', reg: 'All', search: '', team: null, sortCol: null, asc: false };
  var seasons = null, cache = {}, rows = [], root, req = 0;
  var esc = function (s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return '&#' + c.charCodeAt(0) + ';'; }); };
  var norm = function (s) { return String(s || '').toLowerCase().replace(/[^a-z]/g, ''); };
  var firstNum = function (s) { return String(s == null ? '' : s).split('/')[0].trim(); };
  var cat = function () { return CATS.find(function (c) { return c.key === st.cat; }); };

  async function get(path) {
    var out = [];
    for (var off = 0; ; off += 1000) {
      var res = await fetch(SB_URL + '/rest/v1/' + path + '&limit=1000&offset=' + off, { headers: HDRS });
      if (!res.ok) throw new Error('stats ' + res.status);
      var b = await res.json();
      out = out.concat(b);
      if (b.length < 1000) return out;
    }
  }

  async function load(yr) {
    var G = 'games!inner(status,owner_id)&games.sport_id=eq.' + FB + '&games.season_year=eq.' + yr + '&games.status=eq.final';
    var r = await Promise.all([
      get('teams?sport_id=eq.' + FB + '&owner_id=is.null&select=id,school_name,team_class,team_region&order=id'),
      get('rankings_latest?season_year=eq.' + yr + '&select=team_id,team_class,team_region&order=team_id'),
      get('players?sport_id=eq.' + FB + '&season_year=eq.' + yr + '&select=id,name,number,team_id,' + KEYS.join(',') + '&order=id'),
      get('game_stat_imports?select=game_id,player_id,' + G + '&order=id'),
      get('game_events?event_type=eq.player_final_stats&select=game_id,team_id,notes,created_at,' + G + '&order=created_at.desc')
    ]);
    var snap = {}; r[1].forEach(function (s) { snap[s.team_id] = s; });
    var teams = {};
    r[0].forEach(function (t) {
      if (t.team_class === 'ALL') return;                       // all-star teams
      // A past season shows the class from that season, or none if it isn't on file.
      var c = snap[t.id] || {}, now = yr === CUR_SEASON ? t : {};
      teams[t.id] = { id: t.id, name: t.school_name, cls: c.team_class || now.team_class || '', reg: c.team_region || now.team_region || '' };
    });
    var list = [], byId = {}, byTeam = {};
    var add = function (p) {
      var row = { pid: p.id || null, name: p.name, num: p.number || '', team: teams[p.team_id], games: new Set(), s: {} };
      KEYS.forEach(function (k) { row.s[k] = +p[k] || 0; });
      list.push(row); (byTeam[p.team_id] = byTeam[p.team_id] || []).push(row);
      if (p.id) byId[p.id] = row;
      return row;
    };
    r[2].forEach(function (p) { if (p.name && teams[p.team_id]) add(p); });
    var imported = {};
    r[3].forEach(function (i) { var p = byId[i.player_id]; if (p) { p.games.add(i.game_id); imported[i.game_id + '|' + p.team.id] = 1; } });
    var seen = {};                                              // newest wins if End Game was pressed twice
    r[4].forEach(function (e) {
      if (!teams[e.team_id] || (e.games && e.games.owner_id) || imported[e.game_id + '|' + e.team_id]) return;
      var d; try { d = JSON.parse(e.notes || '{}'); } catch (x) { return; }
      var k = e.game_id + '|' + e.team_id + '|' + norm(d.name);
      if (!d.name || seen[k]) return;
      seen[k] = 1;
      var team = byTeam[e.team_id] || [], p = team.find(function (x) { return norm(x.name) === norm(d.name); });
      if (!p && firstNum(d.number)) {
        var hits = team.filter(function (x) { return firstNum(x.num) === firstNum(d.number); });
        if (hits.length === 1) p = hits[0];
      }
      p = p || add({ name: d.name, number: d.number, team_id: e.team_id });
      p.games.add(e.game_id);
      Object.keys(LIVE).forEach(function (a) { p.s[LIVE[a]] += +d[a] || 0; });
    });
    return list.filter(function (p) { return CATS.some(function (c) { return c.has(p.s); }); });
  }

  async function findSeasons() {
    var ys = []; for (var y = CUR_SEASON; y >= FIRST; y--) ys.push(y);
    var some = 'or=(' + ['pass_att', 'rush_att', 'rec', 'tkl', 'tkl_ast', 'sk', 'def_int'].map(function (k) { return k + '.gt.0'; }).join(',') + ')';
    var ok = await Promise.all(ys.map(function (y) { 
      return fetch(SB_URL + '/rest/v1/players?sport_id=eq.' + FB + '&season_year=eq.' + y + '&' + some + '&select=id&limit=1', { headers: HDRS })
        .then(function (res) { if (!res.ok) throw new Error('seasons ' + res.status); return res.json(); });
    }));
    return ys.filter(function (y, i) { return ok[i].length; });
  }

  var scoped = function () {
    return rows.filter(function (p) { return (st.cls === 'All' || p.team.cls === st.cls) && (st.reg === 'All' || p.team.reg === st.reg); });
  };
  function link(p) {
    var u = p.pid ? PLAYER_URL + '?id=' + p.pid
      : PLAYER_URL + '?team=' + p.team.id + '&name=' + encodeURIComponent(p.name) + (p.num ? '&num=' + encodeURIComponent(p.num) : '');
    return '<a class="plink" href="' + u + '" target="_blank" rel="noopener">' + esc(p.name) + '</a>';
  }
  var badge = function (t) { return t.cls ? ' <span class="class-badge">' + esc(clsLabel(t.cls)) + '</span>' : ''; };
  var empty = function (m) { return '<div class="empty"><strong>No data</strong>' + m + '</div>'; };

  function leaders() {
    var pool = scoped();
    var cards = LEADERS.map(function (c) {
      var top = pool.map(function (p) { return [p, c[1](p.s)]; }).filter(function (x) { return x[1] > 0; })
        .sort(function (a, b) { return b[1] - a[1]; }).slice(0, 5);
      if (!top.length) return '';
      return '<div class="leader-card"><div class="leader-card-title">' + c[0] + '</div>' + top.map(function (x, i) {
        return '<div class="leader-row"><div class="leader-rank ' + (['gold', 'silver', 'bronze'][i] || '') + '">' + (i + 1) + '</div>' +
          '<div class="leader-info"><div class="leader-name">' + link(x[0]) + '</div><div class="leader-team">' + esc(x[0].team.name) + badge(x[0].team) + '</div></div>' +
          '<div class="leader-stat">' + (c[2] ? c[2](x[1]) : x[1]) + '</div></div>';
      }).join('') + '</div>';
    }).join('');
    return cards ? '<div class="leaders-grid">' + cards + '</div>' : empty('No players match this filter.');
  }

  function table(list, c, withTeam, sortCol, asc) {
    var showG = list.some(function (p) { return p.games.size; });
    var by = sortCol === 'G' ? function (p) { return p.games.size; }
      : (function (k) { var f = k[2] || k[1]; return function (p) { return f(p.s); }; })(c.cols[sortCol == null ? c.sort : sortCol]);
    list = list.slice().sort(function (a, b) { return (asc ? 1 : -1) * (by(a) - by(b)) || a.name.localeCompare(b.name); });
    var th = function (label, id) {
      var on = String(sortCol == null ? c.sort : sortCol) === String(id);
      return '<th data-fbsort="' + id + '"' + (on ? ' class="sorted' + (asc ? ' asc' : '') + '"' : '') + '>' + label + '</th>';
    };
    return '<div class="table-wrap"><table><thead><tr><th class="left" style="width:32px;cursor:default">#</th><th class="left" style="cursor:default">Player</th>' +
      c.cols.map(function (k, i) { return th(k[0], i); }).join('') + (showG ? th('G', 'G') : '') + '</tr></thead><tbody>' +
      list.map(function (p, i) {
        return '<tr><td class="rank-cell">' + (withTeam ? i + 1 : esc(p.num || '—')) + '</td><td class="left"><span class="player-name">' + link(p) + '</span>' +
          (withTeam ? '<span class="team-tag">' + esc(p.team.name) + badge(p.team) + '</span>' : '') + '</td>' +
          c.cols.map(function (k) { return '<td>' + k[1](p.s) + '</td>'; }).join('') + (showG ? '<td>' + (p.games.size || '—') + '</td>' : '') + '</tr>';
      }).join('') + '</tbody></table></div>';
  }

  var catBtns = function (cur) {
    return '<div class="filter-group" style="flex-wrap:wrap">' + CATS.map(function (c) {
      return '<button class="filter-btn' + (c.key === cur ? ' active' : '') + '" data-fbcat="' + c.key + '">' + c.label + '</button>';
    }).join('') + '</div>';
  };
  function players() {
    var c = cat(), q = st.search.toLowerCase();
    var list = scoped().filter(function (p) { return c.has(p.s) && (!q || p.name.toLowerCase().includes(q) || p.team.name.toLowerCase().includes(q)); });
    return list.length ? table(list, c, true, st.sortCol, st.asc) : empty('No players match this filter.');
  }
  function teams() {
    var T = {}, q = st.search.toLowerCase();
    scoped().forEach(function (p) { (T[p.team.id] = T[p.team.id] || { t: p.team, ps: [] }).ps.push(p); });
    var list = Object.values(T).filter(function (x) { return !q || x.t.name.toLowerCase().includes(q); })
      .sort(function (a, b) { return a.t.name.localeCompare(b.t.name); });
    if (!list.length) return empty('No teams match this filter.');
    var h = '<div class="team-grid">' + list.map(function (x) {
      var meta = [x.t.cls ? (/^8/.test(x.t.cls) ? clsLabel(x.t.cls) : 'Class ' + x.t.cls) : '', x.t.reg, x.ps.length + (x.ps.length === 1 ? ' player' : ' players')].filter(Boolean).join(' · ');
      return '<div class="team-card' + (st.team === x.t.id ? ' active' : '') + '" data-fbteam="' + x.t.id + '"><div class="team-card-info"><div class="team-card-name">' +
        esc(x.t.name) + '</div><div class="team-card-meta">' + esc(meta) + '</div></div></div>';
    }).join('') + '</div>';
    var cur = list.find(function (x) { return x.t.id === st.team; });
    if (cur) {
      h += '<div class="team-detail" id="fbTeamDetail"><div class="team-detail-header"><div class="team-detail-name">' + esc(cur.t.name) + '</div></div>' +
        CATS.map(function (c) {
          var l = cur.ps.filter(function (p) { return c.has(p.s); });
          return l.length ? '<div style="padding:14px 12px 4px;font-weight:600;font-size:14px">' + c.label + '</div><div class="fb-plain">' + table(l, c, false, null, false) + '</div>' : '';
        }).join('') + '</div>';
    }
    return h;
  }

  function filters() {
    var uniq = function (f) { return Array.from(new Set(rows.map(f).filter(Boolean))); };
    var cls = uniq(function (p) { return p.team.cls; }).sort(function (a, b) { return CLASS_ORDER.indexOf(a) - CLASS_ORDER.indexOf(b); });
    var reg = uniq(function (p) { return p.team.reg; }).sort();
    if (!cls.includes(st.cls)) st.cls = 'All';
    if (!reg.includes(st.reg)) st.reg = 'All';
    var h = '<div class="filter-group"><span class="filter-label">Season</span><span class="min-games-wrap" style="margin-left:0"><select id="fbSeason">' +
      (seasons || []).map(function (y) { return '<option value="' + y + '"' + (y === st.season ? ' selected' : '') + '>' + seasonLabel(y) + '</option>'; }).join('') + '</select></span></div>';
    if (cls.length) h += '<div class="filter-group" style="flex-wrap:wrap"><span class="filter-label">Class</span>' + ['All'].concat(cls).map(function (c) {
      return '<button class="filter-btn' + (c === st.cls ? ' active' : '') + '" data-fbclass="' + esc(c) + '">' + esc(clsLabel(c)) + '</button>'; }).join('') + '</div>';
    if (reg.length) h += '<div class="filter-group"><span class="filter-label">Region</span><span class="min-games-wrap" style="margin-left:0"><select id="fbRegion">' +
      ['All'].concat(reg).map(function (r) { return '<option' + (r === st.reg ? ' selected' : '') + '>' + esc(r) + '</option>'; }).join('') + '</select></span></div>';
    root.querySelector('#fbFilters').innerHTML = h;
  }
  function body() {
    root.querySelector('#fbBody').innerHTML = st.view === 'leaders' ? leaders() : st.view === 'players' ? players() : teams();
  }
  function draw() {
    root.querySelectorAll('[data-fbview]').forEach(function (b) { b.classList.toggle('active', b.dataset.fbview === st.view); });
    filters();
    root.querySelector('#fbTools').innerHTML = st.view === 'leaders' ? '' :
      '<input type="text" class="search-input" id="fbSearch" placeholder="' + (st.view === 'teams' ? 'Search team…' : 'Search player or team…') + '" value="' + esc(st.search) + '">' +
      (st.view === 'players' ? catBtns(st.cat) : '');
    body();
  }
  function sub() {
    var n = new Set(rows.map(function (p) { return p.team.id; })).size;
    if (st.on && st.season) document.getElementById('pageSub').textContent = seasonLabel(st.season) + ' Football' + (n ? ' · ' + n + ' teams with stats' : '');
  }
  function url() {
    try {
      var u = new URL(location.href);
      if (st.on) { u.searchParams.set('sport', 'football'); u.searchParams.delete('type'); if (st.season) u.searchParams.set('season', st.season); }
      else { u.searchParams.delete('sport'); u.searchParams.set('type', statType); if (season) u.searchParams.set('season', season); }
      history.replaceState(null, '', u);
    } catch (e) { /* no-op */ }
  }
  async function refresh() {
    var mine = ++req;
    rows = []; sub();
    root.querySelector('#fbBody').innerHTML = '<div class="loading-state">Loading player stats…</div>';
    try {
      if (!seasons) seasons = await findSeasons();
      if (!seasons.includes(st.season)) st.season = seasons[0] || null;
      var got = st.season ? (cache[st.season] = cache[st.season] || await load(st.season)) : [];
      if (mine !== req) return;                                 // a newer pick is loading
      rows = got;
      sub(); url(); draw();
    } catch (e) {
      if (mine !== req) return;
      console.warn('football stats', e);
      root.querySelector('#fbBody').innerHTML = '<div class="empty"><strong>Couldn\u2019t load stats</strong><button class="filter-btn" id="fbRetry">Try again</button></div>';
    }
  }

  function setSport(football) {
    st.on = football;
    document.querySelectorAll('[data-statsport]').forEach(function (b) { b.classList.toggle('active', (b.dataset.statsport === 'football') === football); });
    document.body.classList.toggle('fb-on', football);
    if (football) refresh();
    else { req++; url(); setSub(); }
  }

  function init() {
    var css = document.createElement('style');
    css.textContent = '.fb-on .bb-only{display:none!important}body:not(.fb-on) #fbRoot{display:none}.fb-plain .table-wrap{border:none;border-radius:0}.fb-plain th{pointer-events:none}.fb-plain th.sorted::after{content:""!important}.fb-plain{border-bottom:1px solid var(--border)}@media(max-width:640px){#fbRoot th,#fbRoot td{padding-left:6px;padding-right:6px}#fbRoot td.left{white-space:normal}}';
    document.head.appendChild(css);
    var tabs = document.querySelector('.view-tabs');
    [tabs, document.getElementById('sharedFilters'), document.getElementById('view-leaders'), document.getElementById('view-players'), document.getElementById('view-teams')]
      .forEach(function (e) { e.classList.add('bb-only'); });
    var sw = document.createElement('div');
    sw.className = 'filter-bar';
    sw.innerHTML = '<div class="filter-group"><span class="filter-label">Sport</span><button class="filter-btn active" data-statsport="basketball">Basketball</button><button class="filter-btn" data-statsport="football">Football</button></div>';
    tabs.parentNode.insertBefore(sw, tabs);
    root = document.createElement('div');
    root.id = 'fbRoot';
    root.innerHTML = '<div class="view-tabs" id="fbViews"><button class="view-tab active" data-fbview="leaders">Stat Leaders</button><button class="view-tab" data-fbview="players">All Players</button><button class="view-tab" data-fbview="teams">Browse by Team</button></div>' +
      '<div class="filter-bar" id="fbFilters"></div><div class="filter-bar" id="fbTools"></div><div id="fbBody"></div>';
    tabs.parentNode.insertBefore(root, tabs);

    sw.addEventListener('click', function (e) { var b = e.target.closest('[data-statsport]'); if (b && (b.dataset.statsport === 'football') !== st.on) setSport(b.dataset.statsport === 'football'); });
    root.addEventListener('click', function (e) {
      var b = e.target.closest('[data-fbview],[data-fbcat],[data-fbclass],[data-fbteam],[data-fbsort],#fbRetry');
      if (!b || e.target.closest('a')) return;
      var d = b.dataset;
      if (b.id === 'fbRetry') return refresh();
      if (d.fbview) { st.view = d.fbview; st.search = ''; return draw(); }
      if (d.fbcat) { st.cat = d.fbcat; st.sortCol = null; st.asc = false; return draw(); }
      if (d.fbclass) { st.cls = d.fbclass; return draw(); }
      if (d.fbteam) { st.team = st.team === d.fbteam ? null : d.fbteam; body(); var t = document.getElementById('fbTeamDetail'); if (t) t.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); return; }
      if (d.fbsort != null && st.view === 'players') {
        var id = d.fbsort === 'G' ? 'G' : +d.fbsort, cur = st.sortCol == null ? cat().sort : st.sortCol;
        st.asc = id === cur ? !st.asc : false; st.sortCol = id; body();
      }
    });
    root.addEventListener('change', function (e) {
      if (e.target.id === 'fbSeason') { st.season = +e.target.value; st.team = null; st.sortCol = null; st.asc = false; refresh(); }
      if (e.target.id === 'fbRegion') { st.reg = e.target.value; draw(); }
    });
    root.addEventListener('input', function (e) { if (e.target.id === 'fbSearch') { st.search = e.target.value; body(); } });
    return new URLSearchParams(location.search).get('sport') === 'football';
  }
  window.MBRFootballStats = { init: init, show: function () { st.season = +new URLSearchParams(location.search).get('season') || null; setSport(true); }, active: function () { return st.on; } };
})();
