/* ============================================================================
 * mbr-embed.js — shared harness for every *_embed.html iframe surface
 * Served from GitHub Pages; loaded by the embeds on mainebasketballrankings.com
 * (the Ghost site) inside their iframes.
 *
 * WHY THIS EXISTS
 * Every embed used to hand-roll the same two things — the parent-resize
 * postMessage loop and the Supabase URL/key constants. They drifted: some
 * used `const`, some `var`; some debounced clicks at 100ms, some 150ms; the
 * anon key was copy-pasted into ten files. Drift like that is invisible until
 * one embed behaves differently from its siblings. This file is the single
 * source of truth for all of it.
 *
 * DESIGN NOTES
 * - No hard dependency: an embed that loads this gets the shared behavior, but
 *   each embed also keeps a tiny inline fallback (see the snippet the HTML
 *   files carry) so a failed load of THIS file never blanks the page. That
 *   removes the "one file breaks all ten" risk of a shared dependency.
 * - This file does NOT create the Supabase client. storageKey differs per page
 *   (that's the GoTrueClient-deadlock fix — each iframe needs its own key), and
 *   three embeds use raw REST with no client at all. So the client stays in the
 *   page; this file only hands it the URL + key so those aren't copied around.
 * ==========================================================================*/
(function (global) {
  'use strict';

  // ── Config: the ONE place these constants live ────────────────────────────
  var CONFIG = {
    SUPABASE_URL: 'https://vtwupenqieesoktonbzg.supabase.co',
    SUPABASE_KEY: 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6InZ0d3VwZW5xaWVlc29rdG9uYnpnIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzI0MTA0MzgsImV4cCI6MjA4Nzk4NjQzOH0.OqkqF7NXr5LBQsQ0sl6S2o-kzQqbtBlRCLFszRnUoHA',
    // R2 buckets — team logos and site/streamer images (Cloudinary is deprecated)
    R2_LOGOS:   'https://pub-c29fa4b169e04191805575af7679d5f9.r2.dev',
    R2_SITE:    'https://pub-607e71f4996b41a88bb949335554456d.r2.dev'
  };

  // ── Sport UUIDs — canonical, so no embed hand-copies its own drifting map ──
  var SPORT_IDS = {
    basketball:    'b31ab283-b28e-4ba8-9684-b1cf30cea219',
    baseball:      'c87a4d6c-a471-47e1-b6a0-d1643d942bf0',
    softball:      '095c9841-7261-4cb1-824e-6304792b53d0',
    lacrosse:      '9c34ec5c-81b4-4e2e-9f60-740bb30fee4d',
    soccer:        'ff80a695-0e78-4432-98f2-141b2b571e0e',
    field_hockey:  '1054869a-20d4-465f-8ca9-4bc4d2bafe1b',
    football:      'fa905ca5-f416-409b-81ac-777179ee5576',
    volleyball:    'e26b0fcc-e661-4945-8b2d-063c37ace44f'
  };

  // ── Auto-resize: tell the parent page how tall this embed is ──────────────
  // documentElement.scrollHeight (not body) — body can under-report in an iframe
  // and leave the frame clipped. This is the behavior all ten had converged on.
  function initResize(opts) {
    opts = opts || {};
    var debounceMs = opts.debounceMs != null ? opts.debounceMs : 120;
    var lastH = -1;

    function height() { return document.documentElement.scrollHeight; }

    function send() {
      var h = height();
      // Skip no-op posts; a resize storm otherwise floods the parent.
      if (h === lastH) return;
      lastH = h;
      window.parent.postMessage({ type: 'mbr-embed-resize', height: h }, '*');
    }

    // send on load, on any DOM size change, and after clicks (tabs change height)
    window.addEventListener('load', send);
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(send).observe(document.body);
    } else {
      // very old browsers: poll instead of observe
      setInterval(send, 500);
    }
    document.addEventListener('click', function () { setTimeout(send, debounceMs); });

    // let a page force a re-measure after an async render
    return send;
  }

  // ── Supabase client factory ───────────────────────────────────────────────
  // Each embed passes its OWN storageKey. Two iframes sharing a key deadlock
  // GoTrueClient, so this never defaults the key — it throws if you forget,
  // which is a loud failure at dev time instead of a silent hang in production.
  function makeClient(storageKey, supabaseGlobal) {
    var lib = supabaseGlobal || global.supabase;
    if (!lib || !lib.createClient) {
      throw new Error('[mbr-embed] supabase-js not loaded before makeClient()');
    }
    if (!storageKey) {
      throw new Error('[mbr-embed] makeClient requires a unique storageKey per embed');
    }
    return lib.createClient(CONFIG.SUPABASE_URL, CONFIG.SUPABASE_KEY, {
      auth: { storageKey: storageKey, persistSession: false, autoRefreshToken: false }
    });
  }

  // Cloudinary → R2 rewrite for any logo URL that slipped through un-migrated.
  function normalizeLogoUrl(url) {
    if (!url) return '';
    if (url.indexOf('res.cloudinary.com') !== -1) {
      var m = url.match(/\/([^\/]+)\.(png|jpg|jpeg|webp|svg)(\?|$)/i);
      if (m) return CONFIG.R2_LOGOS + '/' + m[1] + '.' + m[2];
    }
    return url;
  }

  // Maine Basketball Hall of Fame tag. Put data-hof-name="Coach Name" on any
  // element that shows a person's name and call tagHOF(); inductees get a small
  // HOF badge linking to their player card.
  var hofPromise = null;
  function hofKey(n) {
    var t = String(n || '').replace(/["“”][^"“”]*["“”]/g, ' ').replace(/\b(Jr|Sr|II|III|IV)\.?\b/gi, ' ')
      .toLowerCase().replace(/[^a-z\s-]/g, '').split(/[\s-]+/).filter(Boolean);
    return t;
  }
  function loadHOF() {
    if (!hofPromise) {
      hofPromise = fetch(CONFIG.SUPABASE_URL + '/rest/v1/athlete_awards?award=eq.Maine%20Basketball%20HOF&athlete_id=not.is.null' +
        '&select=season_year,detail,athlete_id,athletes(name)', { headers: { apikey: CONFIG.SUPABASE_KEY, Authorization: 'Bearer ' + CONFIG.SUPABASE_KEY } })
        .then(function (r) { return r.ok ? r.json() : []; }).catch(function () { return []; });
      // Some coach under another name than the one they went in as (Dave / David
      // Halligan, Lynne Hasson / Lynne McGouldrick). athlete_coaches says who's who.
      var also = restGet('athlete_coaches?select=coach_name,athlete_id,athletes!inner(athlete_awards!inner(award))' +
        '&athletes.athlete_awards.award=eq.Maine%20Basketball%20HOF');
      hofPromise = Promise.all([hofPromise, also]).then(function (res) {
        res[0].forEach(function (h) {
          h.also = res[1].filter(function (c) { return c.athlete_id === h.athlete_id; }).map(function (c) { return hofKey(c.coach_name).join(' '); });
        });
        return res[0];
      });
    }
    return hofPromise;
  }
  function hofMatch(list, name) {
    var t = hofKey(name);
    if (t.length < 2) return null;
    var full = t.join(' ');
    for (var k = 0; k < list.length; k++) if ((list[k].also || []).indexOf(full) !== -1) return list[k];
    var first = t[0], last = t[t.length - 1];
    for (var i = 0; i < list.length; i++) {
      var h = hofKey(list[i].athletes && list[i].athletes.name);
      if (h.length < 2) continue;
      // Same first name and the last name matches either the inductee's last
      // name or (for married names) any later part of it.
      if (h[0] === first && h.slice(1).indexOf(last) !== -1) return list[i];
    }
    return null;
  }
  function tagHOF(root) {
    var els = (root || document).querySelectorAll('[data-hof-name]:not([data-hof-done])');
    if (!els.length) return Promise.resolve();
    return loadHOF().then(function (list) {
      Array.prototype.forEach.call(els, function (el) {
        el.setAttribute('data-hof-done', '1');
        var m = hofMatch(list, el.getAttribute('data-hof-name'));
        if (!m) return;
        var a = document.createElement('a');
        a.href = 'https://www.mainebasketballrankings.com/player/?athlete=' + m.athlete_id;
        a.target = '_top';
        a.title = 'Maine Basketball Hall of Fame · Class of ' + m.season_year + (m.detail ? ' (' + m.detail + ')' : '');
        a.textContent = "HOF '" + String(m.season_year).slice(-2);
        a.style.cssText = 'display:inline-block;margin-left:6px;padding:1px 6px;border-radius:4px;background:#1f2a44;color:#fff;' +
          'font-size:11px;font-weight:700;letter-spacing:.5px;line-height:1.5;vertical-align:middle;text-decoration:none;';
        el.appendChild(a);
      });
    });
  }

  // 1,000 / 2,000 career point tags. Finds player links (a.plink with ?id=<players.id>)
  // under root and adds a small "1K" or "2K" pill after the name.
  // Career marks outside basketball, shown only on that sport's pages.
  var MARKS = { '100 Goals': '100G', '100 Hits': '100H', '500 Strikeouts': '500K', '1,000 Kills': '1K kills', '1,000 Assists': '1K ast', '1,000 Digs': '1K digs' };
  function milestonePill(k, title) {
    var b = document.createElement('span');
    b.className = 'mbr-pts-tag';
    b.textContent = k;
    b.title = title || (k === '2K' ? '2,000 career points' : '1,000 career points');
    b.style.cssText = 'display:inline-block;margin-left:5px;padding:0 4px;border-radius:3px;font-size:10px;font-weight:700;' +
      'line-height:1.5;vertical-align:1px;letter-spacing:.3px;' +
      (k === '2K' ? 'background:#d4a017;color:#2b1d00;' : 'background:#e8f1ea;color:#1f6b3a;border:1px solid #b9d6c1;');
    return b;
  }
  function restGet(path) {
    return fetch(CONFIG.SUPABASE_URL + '/rest/v1/' + path, { headers: { apikey: CONFIG.SUPABASE_KEY, Authorization: 'Bearer ' + CONFIG.SUPABASE_KEY } })
      .then(function (r) { return r.ok ? r.json() : []; }).catch(function () { return []; });
  }
  // Small "★ 3" pill: how many awards the player won that season, in that sport.
  // Career points have their own pill and the Hall of Fame isn't a season award.
  function awardPill(list, href) {
    var b = document.createElement('a');
    b.className = 'mbr-award-tag';
    b.href = href; b.target = '_blank'; b.rel = 'noopener';
    b.textContent = '\u2605' + list.length;
    b.title = list.join(' \u00b7 ');
    b.setAttribute('aria-label', list.length + (list.length === 1 ? ' award: ' : ' awards: ') + list.join(', '));
    b.style.cssText = 'display:inline-block;margin-left:5px;padding:0 4px;border-radius:3px;font-size:10px;font-weight:700;' +
      'line-height:1.5;vertical-align:1px;letter-spacing:.3px;text-decoration:none;background:#fdf3d7;color:#8a6100;border:1px solid #ecd9a0;';
    return b;
  }
  // opts.awards: also show that season's award count (team pages).
  function tagMilestones(root, opts) {
    var wantAwards = !!(opts && opts.awards);
    var links = Array.prototype.filter.call((root || document).querySelectorAll('a.plink:not([data-pts-done])'), function (a) {
      return /[?&]id=[0-9a-f-]{36}/i.test(a.getAttribute('href') || '');
    });
    if (!links.length) return Promise.resolve();
    var pids = [];
    links.forEach(function (a) { a.setAttribute('data-pts-done', '1'); var m = a.getAttribute('href').match(/[?&]id=([0-9a-f-]{36})/i); if (pids.indexOf(m[1]) < 0) pids.push(m[1]); });
    var chunks = []; for (var i = 0; i < pids.length; i += 80) chunks.push(pids.slice(i, i + 80));
    return Promise.all(chunks.map(function (c) { return restGet('players?id=in.(' + c.join(',') + ')&select=id,athlete_id,season_year,sport_id'); }))
      .then(function (res) {
        var ath = {}; [].concat.apply([], res).forEach(function (r) { if (r.athlete_id) ath[r.id] = r; });
        var aids = Object.keys(ath).map(function (k) { return ath[k].athlete_id; }).filter(function (v, i, a) { return a.indexOf(v) === i; });
        if (!aids.length) return;
        var ac = []; for (var j = 0; j < aids.length; j += 80) ac.push(aids.slice(j, j + 80));
        var which = wantAwards ? '&award=neq.Maine%20Basketball%20HOF' : '&award=in.(' + ['1,000 Points', '2,000 Points'].concat(Object.keys(MARKS)).map(function (m) { return encodeURIComponent('"' + m + '"'); }).join(',') + ')';
        return Promise.all(ac.map(function (c) { return restGet('athlete_awards?athlete_id=in.(' + c.join(',') + ')' + which + '&select=athlete_id,award,detail,season_year,sport_id&order=award'); }))
          .then(function (r2) {
            var best = {}, won = {}, marks = {};
            [].concat.apply([], r2).forEach(function (w) {
              if (/^[12],000 Points$/.test(w.award)) best[w.athlete_id] = (best[w.athlete_id] === '2K' || /^2/.test(w.award)) ? '2K' : '1K';
              else if (MARKS[w.award]) (marks[w.athlete_id] = marks[w.athlete_id] || []).push(w);
              else (won[w.athlete_id] = won[w.athlete_id] || []).push(w);
            });
            links.forEach(function (a) {
              var href = a.getAttribute('href');
              var r = ath[href.match(/[?&]id=([0-9a-f-]{36})/i)[1]];
              if (!r) return;
              var after = a, k = best[r.athlete_id];
              if (k) {
                if (!(a.nextSibling && a.nextSibling.className === 'mbr-pts-tag')) a.parentNode.insertBefore(milestonePill(k), a.nextSibling);
                after = a.nextSibling;
              }
              (marks[r.athlete_id] || []).forEach(function (w) {
                if (w.sport_id && r.sport_id && w.sport_id !== r.sport_id) return;
                var p = milestonePill(MARKS[w.award], (w.detail || w.award.split(' ')[0]) + ' career ' + w.award.split(' ')[1].toLowerCase());
                after.parentNode.insertBefore(p, after.nextSibling); after = p;
              });
              if (!wantAwards) return;
              var list = (won[r.athlete_id] || []).filter(function (w) {
                return w.season_year === r.season_year && (!w.sport_id || !r.sport_id || w.sport_id === r.sport_id);
              }).map(function (w) { return w.award + (w.detail ? ' (' + w.detail + ')' : ''); });
              if (list.length) after.parentNode.insertBefore(awardPill(list, href), after.nextSibling);
            });
          });
      });
  }

  // Keep tagging as a page swaps content (box score tabs, etc.).
  function watchMilestones(root) {
    root = root || document.body;
    var t = null;
    tagMilestones(root);
    if (!window.MutationObserver) return;
    new MutationObserver(function () { clearTimeout(t); t = setTimeout(function () { tagMilestones(root); }, 150); })
      .observe(root, { childList: true, subtree: true });
  }

  // ── Gold Balls ────────────────────────────────────────────────────────────
  // A gold ball drawn as that sport's ball, with a label on hover, tap or focus.
  // Used by the player and team pages: MBREmbed.goldBall('softball', '25-26 ...').
  var G1 = '#d9a514', G2 = '#7a5600';
  var ball = inner => `<circle cx="16" cy="16" r="14" fill="url(#mbrGold)" stroke="${G2}" stroke-width="1.6"/>${inner}`;
  var line = (d, w) => `<path d="${d}" fill="none" stroke="${G2}" stroke-width="${w || 1.6}" stroke-linecap="round" stroke-linejoin="round"/>`;
  var GOLD_ART = {
    basketball: ball(line('M2 16H30M16 2V30M6 6.2C11 11 11 21 6 25.8M26 6.2C21 11 21 21 26 25.8')),
    football: `<g transform="rotate(-35 16 16)"><path d="M1.5 16C6 7 26 7 30.5 16C26 25 6 25 1.5 16Z" fill="url(#mbrGold)" stroke="${G2}" stroke-width="1.6"/>${line('M10.5 16H21.5M13 13.8V18.2M16 13.8V18.2M19 13.8V18.2M6 11.6V20.4M26 11.6V20.4')}</g>`,
    baseball: ball(line('M7 5.5C12 11 12 21 7 26.5M25 5.5C20 11 20 21 25 26.5') + line('M8.2 10.5L11.8 9.4M9.4 14.6L13 14.4M9.4 18.2L13 18.6M8.2 22L11.6 23.2M23.8 10.5L20.2 9.4M22.6 14.6L19 14.4M22.6 18.2L19 18.6M23.8 22L20.4 23.2', 1.2)),
    softball: ball(line('M5.5 7C11 9.5 21 9.5 26.5 7M5.5 25C11 22.5 21 22.5 26.5 25') + line('M10 7.2L9.4 10.4M14 7.6V11M18 7.6V11M22 7.2L22.6 10.4M10 24.8L9.4 21.6M14 24.4V21M18 24.4V21M22 24.8L22.6 21.6', 1.2)),
    soccer: ball(`<path d="M16 10.5L21.2 14.3L19.2 20.4H12.8L10.8 14.3Z" fill="${G2}"/>` + line('M16 10.5V2.4M21.2 14.3L29 11.8M19.2 20.4L24 27M12.8 20.4L8 27M10.8 14.3L3 11.8', 1.5)),
    field_hockey: ball([[11, 9], [16, 8], [21, 9], [8.5, 14], [13.5, 13.5], [18.5, 13.5], [23.5, 14], [8.5, 19], [13.5, 19], [18.5, 19], [23.5, 19], [11, 24], [16, 24.5], [21, 24]].map(c => `<circle cx="${c[0]}" cy="${c[1]}" r="1.2" fill="${G2}"/>`).join('')),
    lacrosse: ball(line('M8 11C10 7.5 13 6 16.5 6', 2)),
    volleyball: ball(line('M16 16C16 9 12 4.5 7.5 5M16 16C22 12.5 28 14.5 29.6 18.5M16 16C10 19.5 9 25.5 11.8 29M16 10.2C21 7.6 26 9 28 11.5M21 18.3C20.7 24 17 28 14.5 29.6M11 18.8C6.5 16.5 3.5 12 3.8 9.5', 1.5)),
  };
  var goldReady = false;
  function goldBall(sport, tip, size) {
    if (!GOLD_ART[sport]) return '';
    if (!goldReady) {
      goldReady = true;
      var st = document.createElement('style');
      st.textContent = '.gold-ball{position:relative;display:inline-block;line-height:0;cursor:help;outline:none}' +
        '.gold-ball::after{content:attr(data-tip);position:absolute;top:calc(100% + 7px);left:50%;transform:translateX(calc(-50% + var(--dx,0px)));z-index:50;' +
        "padding:5px 9px;border-radius:5px;background:#111;color:#fff;font:600 12px/1.3 'Barlow',sans-serif;white-space:nowrap;letter-spacing:0;text-transform:none;" +
        'opacity:0;visibility:hidden;transition:opacity .12s;pointer-events:none}' +
        '.gold-ball:hover::after,.gold-ball:focus::after{opacity:1;visibility:visible}';
      document.head.appendChild(st);
      // Keep the label on screen when the ball sits near an edge (phones).
      var fit = function (e) {
        var b = e.target.closest && e.target.closest('.gold-ball');
        if (!b) return;
        var r = b.getBoundingClientRect(), mid = r.left + r.width / 2, half = parseFloat(getComputedStyle(b, '::after').width) / 2 + 12;
        var vw = document.documentElement.clientWidth, dx = Math.max(0, half - mid) - Math.max(0, mid + half - vw);
        b.style.setProperty('--dx', dx + 'px');
      };
      document.addEventListener('mouseover', fit);
      document.addEventListener('focusin', fit);
      var d = document.createElement('div');
      d.innerHTML = '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><radialGradient id="mbrGold" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#ffe9a3"/><stop offset=".45" stop-color="#f0c33c"/><stop offset="1" stop-color="' + G1 + '"/></radialGradient></defs></svg>';
      document.body.appendChild(d.firstChild);
    }
    var t = String(tip || '').replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'), px = size || 26;
    return '<span class="gold-ball" tabindex="0" role="img" aria-label="' + t + '" data-tip="' + t + '"><svg viewBox="0 0 32 32" width="' + px + '" height="' + px + '" aria-hidden="true">' + GOLD_ART[sport] + '</svg></span>';
  }

  // ── Team links → the plain team pages ─────────────────────────────────────
  // Links are written as /team/?id=<uuid>. Teams with a page of their own
  // (/woodland-boys-basketball/) are listed in /teams/links.json, which the
  // site build writes. Anything not on the list keeps its old link, which
  // still works.
  var teamPages = null;
  var TEAM_LINK = /^https:\/\/(?:www\.)?mainebasketballrankings\.com\/team\/?\?id=([0-9a-f-]{36})(?:&(.*))?$/i;
  function teamPageUrl(url) {
    var m = teamPages && TEAM_LINK.exec(String(url || ''));
    var slug = m && teamPages[m[1].toLowerCase()];
    return slug ? 'https://www.mainebasketballrankings.com/' + slug + '/' + (m[2] ? '?' + m[2] : '') : url;
  }
  function fixTeamLinks() {
    Array.prototype.forEach.call(document.querySelectorAll('a[href*="/team/?id="]'), function (a) {
      var now = a.getAttribute('href'), to = teamPageUrl(now);
      if (to !== now) a.setAttribute('href', to);
    });
  }
  function startTeamLinks() {
    fetch('/teams/links.json').then(function (r) { return r.ok ? r.json() : null; }).then(function (list) {
      if (!list) return;
      teamPages = list;
      var open = global.open;
      global.open = function (url) {
        var args = Array.prototype.slice.call(arguments);
        if (args.length) args[0] = teamPageUrl(url);
        return open.apply(global, args);
      };
      fixTeamLinks();
      var t = null;
      new MutationObserver(function () { clearTimeout(t); t = setTimeout(fixTeamLinks, 60); })
        .observe(document.documentElement, { childList: true, subtree: true });
    }).catch(function () {});
  }
  if (global.fetch && global.MutationObserver) startTeamLinks();

  global.MBREmbed = {
    goldBall: goldBall,
    tagMilestones: tagMilestones,
    watchMilestones: watchMilestones,
    tagHOF: tagHOF,
    loadHOF: loadHOF,
    hofMatch: hofMatch,
    config: CONFIG,
    SPORT_IDS: SPORT_IDS,
    initResize: initResize,
    makeClient: makeClient,
    normalizeLogoUrl: normalizeLogoUrl
  };
})(window);
