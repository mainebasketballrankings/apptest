/* mbr-ot.js — the overtime tag shown next to a final score.
 * Overtime lives in games.notes: usually just "OT" or "2OT", sometimes inside a
 * sentence ("Went to OT", "DOUBLE OVERTIME! ..."). MBR_OT(notes, names) gives
 * "OT", "2OT", ... or "". names = the two schools, because "OT" in a sentence
 * can also mean Old Town.
 */
(function () {
  'use strict';
  function ot(notes, names) {
    var s = String(notes || '').trim();
    if (!s) return '';
    var m = s.match(/(\d+)\s?-?\s?OT\b/i);
    if (m) return +m[1] > 1 ? m[1] + 'OT' : 'OT';
    if (/\b(double|second|2nd) (overtime|OT)\b/i.test(s)) return '2OT';
    if (/\b(triple|third|3rd) (overtime|OT)\b/i.test(s)) return '3OT';
    if (/^OT[.!]?$/i.test(s) || /\bovertime\b/i.test(s)) return 'OT';
    var oldTown = (names || []).some(function (n) { return /old town/i.test(n || ''); });
    return (oldTown ? /\b(in|to|of|after) OT\b/ : /\bOT\b/).test(s) ? 'OT' : '';
  }
  window.MBR_OT = ot;
  // The tag itself. Styled here so every page's looks the same.
  window.MBR_OT_TAG = function (notes, names) {
    var t = ot(notes, names);
    return t ? ' <span class="mbr-ot" title="' + (t === 'OT' ? 'Overtime' : t.replace('OT', ' overtimes')) + '" style="display:inline-block;font-family:\'Barlow Condensed\',sans-serif;font-size:10px;font-weight:700;letter-spacing:.3px;line-height:1.5;padding:0 5px;border-radius:3px;background:#eef0f2;color:#555;vertical-align:middle">' + t + '</span>' : '';
  };
  // True when the note says nothing but the overtime, so it needn't be printed twice.
  window.MBR_OT_ONLY = function (notes) { return /^((went to|in)\s+)?\d*\s?OT[.!]?$/i.test(String(notes || '').trim()); };
})();
