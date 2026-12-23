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
    volleyball:    'e26b0fcc-0000-0000-0000-000000000000'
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
    }
    return hofPromise;
  }
  function hofMatch(list, name) {
    var t = hofKey(name);
    if (t.length < 2) return null;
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
  function milestonePill(k) {
    var b = document.createElement('span');
    b.className = 'mbr-pts-tag';
    b.textContent = k;
    b.title = k === '2K' ? '2,000 career points' : '1,000 career points';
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
        var which = wantAwards ? '&award=neq.Maine%20Basketball%20HOF' : '&award=in.(%221,000%20Points%22,%222,000%20Points%22)';
        return Promise.all(ac.map(function (c) { return restGet('athlete_awards?athlete_id=in.(' + c.join(',') + ')' + which + '&select=athlete_id,award,detail,season_year,sport_id&order=award'); }))
          .then(function (r2) {
            var best = {}, won = {};
            [].concat.apply([], r2).forEach(function (w) {
              if (/^[12],000 Points$/.test(w.award)) best[w.athlete_id] = (best[w.athlete_id] === '2K' || /^2/.test(w.award)) ? '2K' : '1K';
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

  global.MBREmbed = {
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
