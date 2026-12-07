/* "I was there" and My Stats. Everything stays in this browser (localStorage); nothing is sent anywhere. */
(function () {
  'use strict';
  var KEY = 'mango.attended';
  var D = window.MANGO || { shows: [], songs: {} };
  var root = document.body.getAttribute('data-root') || '';
  var memory = null;   // used when the browser blocks localStorage

  function load() {
    if (memory) return memory.slice();
    try {
      var a = JSON.parse(window.localStorage.getItem(KEY) || '[]');
      return Array.isArray(a) ? a.filter(function (x) { return typeof x === 'string'; }) : [];
    } catch (e) { return []; }
  }
  function save(a) {
    try { window.localStorage.setItem(KEY, JSON.stringify(a)); memory = null; }
    catch (e) { memory = a.slice(); }
  }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function $(id) { return document.getElementById(id); }
  function attended() {            // the shows ticked, oldest first, ignoring ids that no longer exist
    var ids = load();
    return D.shows.filter(function (s) { return ids.indexOf(s.id) !== -1; });
  }
  function seenCounts(shows) {
    var seen = {};
    shows.forEach(function (s) { s.songs.forEach(function (g) { seen[g] = (seen[g] || 0) + 1; }); });
    return seen;
  }
  function songLink(slug, extra) {
    var s = D.songs[slug];
    return '<a href="' + root + 'songs/' + slug + '.html">' + esc(s ? s.name : slug) + (extra || '') + '</a>';
  }
  function byName(a, b) { return D.songs[a].name.localeCompare(D.songs[b].name); }

  function paint() {
    var ids = load();
    var boxes = document.querySelectorAll('input[data-attend]');
    for (var i = 0; i < boxes.length; i++) boxes[i].checked = ids.indexOf(boxes[i].getAttribute('data-attend')) !== -1;
    var mine = attended();
    var seen = seenCounts(mine);

    var you = $('you');                      // home page line
    if (you) {
      you.hidden = !mine.length;
      you.innerHTML = 'You were at <b>' + mine.length + ' of ' + D.shows.length + '</b> shows. <a href="' + root + 'me.html">See your stats →</a>';
    }

    var one = document.querySelector('[data-seen-song]');     // song page line
    if (one) {
      var n = seen[one.getAttribute('data-seen-song')] || 0;
      one.hidden = !mine.length;
      one.textContent = n ? '✓ You’ve seen this ' + (n === 1 ? 'once' : n + ' times') + '.' : 'You haven’t caught this one yet.';
    }

    var rows = document.querySelectorAll('#song-list li');     // songs list ticks
    for (var r = 0; r < rows.length; r++) rows[r].classList.toggle('seen', !!seen[rows[r].getAttribute('data-slug')]);

    if ($('me')) paintMe(mine, seen);
  }

  function paintMe(mine, seen) {
    $('me').hidden = !mine.length;
    $('me-empty').hidden = !!mine.length;
    if (!mine.length) return;
    var all = Object.keys(D.songs);
    var got = all.filter(function (g) { return seen[g]; });
    var never = all.filter(function (g) { return !seen[g]; }).sort(byName);
    var plays = 0, mins = 0;
    mine.forEach(function (s) { plays += s.count; mins += s.mins; });
    var time = mins >= 60 ? (mins / 60).toFixed(1) + ' h' : mins + ' min';
    var tiles = [[mine.length, 'of ' + D.shows.length + ' shows'], [got.length, 'of ' + all.length + ' songs seen'],
                 [plays, 'songs heard']];
    if (mins) tiles.push([time, 'of music']);
    $('me-tiles').innerHTML = tiles.map(function (t) {
      return '<div class="tile"><b>' + esc(t[0]) + '</b><span>' + esc(t[1]) + '</span></div>';
    }).join('');
    var pct = Math.round(got.length / all.length * 100);
    $('me-progress-label').textContent = 'Catalog seen: ' + pct + '%';
    $('me-progress').style.width = pct + '%';

    var top = 0;
    got.forEach(function (g) { if (seen[g] > top) top = seen[g]; });
    var best = got.filter(function (g) { return seen[g] === top; }).sort(byName);
    var shown = best.slice(0, 6).map(function (g) { return songLink(g); }).join(', ');
    if (best.length > 6) shown += ' and ' + (best.length - 6) + ' more';
    $('me-most').innerHTML = top > 1
      ? shown + ': <b>' + top + ' times</b>' + (best.length > 1 ? ' each' : '') + '.'
      : 'Every song once so far. Catch another show to find your most-seen song.';

    got.sort(function (a, b) { return seen[b] - seen[a] || byName(a, b); });
    $('me-seen').innerHTML = got.map(function (g) { return songLink(g, ' <b>×' + seen[g] + '</b>'); }).join('');
    $('me-never').innerHTML = never.length
      ? never.map(function (g) { return songLink(g); }).join('')
      : '<em>Nothing. You’ve seen every song the band has played.</em>';
  }

  document.addEventListener('change', function (e) {
    var t = e.target;
    if (!t || !t.getAttribute || !t.getAttribute('data-attend')) return;
    var id = t.getAttribute('data-attend');
    var ids = load().filter(function (x) { return x !== id; });
    if (t.checked) ids.push(id);
    save(ids);
    paint();
  });
  window.addEventListener('storage', function (e) { if (e.key === KEY || e.key === null) paint(); });
  window.addEventListener('pageshow', paint);

  var reset = $('me-reset');
  if (reset) reset.addEventListener('click', function () {
    if (window.confirm('Clear the shows you ticked on this device?')) { save([]); paint(); }
  });

  // songs page: filter + sort
  var tools = $('song-tools'), list = $('song-list');
  if (tools && list) {
    tools.hidden = false;
    var filter = 'all';
    var apply = function () {
      var sort = $('song-sort').value;
      var items = Array.prototype.slice.call(list.children);
      items.sort(function (a, b) {
        if (sort === 'name') return a.getAttribute('data-name').localeCompare(b.getAttribute('data-name'));
        var d = Number(b.getAttribute('data-' + sort)) - Number(a.getAttribute('data-' + sort));
        return d || a.getAttribute('data-name').localeCompare(b.getAttribute('data-name'));
      });
      items.forEach(function (li) {
        li.hidden = filter !== 'all' && li.getAttribute('data-kind') !== filter;
        list.appendChild(li);
      });
    };
    tools.addEventListener('click', function (e) {
      var b = e.target.closest ? e.target.closest('button[data-filter]') : null;
      if (!b) return;
      filter = b.getAttribute('data-filter');
      var all = tools.querySelectorAll('button[data-filter]');
      for (var i = 0; i < all.length; i++) all[i].classList.toggle('on', all[i] === b);
      apply();
    });
    $('song-sort').addEventListener('change', apply);
  }

  paint();
})();
