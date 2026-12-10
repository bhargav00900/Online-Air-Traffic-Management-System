/* Simulated radar display: sweep, moving tracks, zoom and selection. */
(function () {
  'use strict';

  var stage = document.querySelector('[data-radar]');
  if (!stage) { return; }

  var canvas = stage.querySelector('[data-radar-canvas]');
  var ctx = canvas.getContext('2d');
  var listEl = document.querySelector('[data-track-list]');
  var detailEl = document.querySelector('[data-track-detail]');
  var countEl = document.querySelector('[data-track-count]');
  var rangeEl = document.querySelector('[data-radar-range]');
  var sweepEl = document.querySelector('[data-radar-sweep]');
  var runways = [];
  try { runways = JSON.parse(stage.getAttribute('data-runways') || '[]'); } catch (error) { runways = []; }

  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, function (char) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char];
    });
  }

  var state = {
    tracks: [],
    selected: null,
    running: true,
    sweep: 0,
    zoom: 1,
    rangeNm: 50,
    lastFrame: 0
  };

  function resize() {
    var rect = stage.getBoundingClientRect();
    var dpr = window.devicePixelRatio || 1;
    canvas.width = Math.max(320, rect.width) * dpr;
    canvas.height = Math.max(320, rect.height) * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    state.width = Math.max(320, rect.width);
    state.height = Math.max(320, rect.height);
  }

  function themeColour(name, fallback) {
    var value = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (value || '').trim() || fallback;
  }

  function draw() {
    if (!state.width) { resize(); }
    var w = state.width, h = state.height;
    var cx = w / 2, cy = h / 2;
    var radius = Math.min(w, h) / 2 - 24;
    var dark = document.documentElement.getAttribute('data-theme') !== 'light';
    var accent = themeColour('--accent', '#22d3ee');
    var dim = dark ? 'rgba(148,178,214,0.22)' : 'rgba(30,64,110,0.22)';
    var text = dark ? 'rgba(200,220,240,0.72)' : 'rgba(20,45,75,0.7)';

    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.translate(cx, cy);

    // Range rings
    for (var ring = 1; ring <= 4; ring += 1) {
      ctx.beginPath();
      ctx.arc(0, 0, (radius / 4) * ring, 0, Math.PI * 2);
      ctx.strokeStyle = dim;
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    // Crosshair and radials
    ctx.beginPath();
    ctx.moveTo(-radius, 0); ctx.lineTo(radius, 0);
    ctx.moveTo(0, -radius); ctx.lineTo(0, radius);
    ctx.strokeStyle = dim;
    ctx.stroke();

    for (var step = 0; step < 12; step += 1) {
      var angle = (step / 12) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(Math.cos(angle) * (radius - 8), Math.sin(angle) * (radius - 8));
      ctx.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
      ctx.strokeStyle = dim;
      ctx.stroke();
    }

    ctx.fillStyle = text;
    ctx.font = '11px "JetBrains Mono", ui-monospace, monospace';
    ctx.textAlign = 'center';
    ctx.fillText('N', 0, -radius - 6);
    ctx.fillText('S', 0, radius + 14);
    ctx.fillText('E', radius + 12, 4);
    ctx.fillText('W', -radius - 12, 4);

    // Range labels
    ctx.font = '9px "JetBrains Mono", ui-monospace, monospace';
    ctx.fillStyle = dim;
    for (var label = 1; label <= 4; label += 1) {
      ctx.fillText(Math.round((state.rangeNm / 4) * label) + ' NM', 0, -((radius / 4) * label) - 4);
    }

    // Sweep
    var sweepGradient = ctx.createConicGradient
      ? ctx.createConicGradient(state.sweep, 0, 0)
      : null;
    if (sweepGradient) {
      sweepGradient.addColorStop(0, dark ? 'rgba(34,211,238,0.32)' : 'rgba(8,145,178,0.24)');
      sweepGradient.addColorStop(0.12, 'rgba(34,211,238,0.03)');
      sweepGradient.addColorStop(1, 'rgba(34,211,238,0)');
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.arc(0, 0, radius, 0, Math.PI * 2);
      ctx.fillStyle = sweepGradient;
      ctx.fill();
    }
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(Math.cos(state.sweep) * radius, Math.sin(state.sweep) * radius);
    ctx.strokeStyle = accent;
    ctx.globalAlpha = 0.7;
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.globalAlpha = 1;

    // Airport runways at the centre (first three only, for a clean symbol)
    runways.slice(0, 3).forEach(function (runway, index) {
      var heading = ((runway.heading || 0) * Math.PI) / 180;
      var length = radius * 0.1;
      var offset = (index - 1) * 5;
      ctx.save();
      ctx.rotate(heading);
      ctx.strokeStyle = dark ? 'rgba(220,235,255,0.42)' : 'rgba(20,50,80,0.4)';
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      ctx.moveTo(-length / 2, offset);
      ctx.lineTo(length / 2, offset);
      ctx.stroke();
      ctx.restore();
    });
    ctx.beginPath();
    ctx.arc(0, 0, 3.5, 0, Math.PI * 2);
    ctx.fillStyle = accent;
    ctx.fill();

    // Tracks
    state.tracks.forEach(function (track) {
      var scaled = (track.range_nm / state.rangeNm) * radius * state.zoom;
      var rad = ((track.bearing - 90) * Math.PI) / 180;
      var x = Math.cos(rad) * scaled;
      var y = Math.sin(rad) * scaled;
      var colour = track.direction === 'arrival' ? themeColour('--warn', '#fbbf24') : accent;
      if (track.status === 'landing' || track.status === 'approaching') { colour = themeColour('--danger', '#f87171'); }
      if (state.selected === track.id) { colour = themeColour('--danger', '#f87171'); }

      ctx.save();
      ctx.translate(x, y);
      ctx.rotate(((track.heading || track.bearing) * Math.PI) / 180);
      ctx.beginPath();
      ctx.moveTo(0, -6);
      ctx.lineTo(4.4, 5);
      ctx.lineTo(0, 2.6);
      ctx.lineTo(-4.4, 5);
      ctx.closePath();
      ctx.fillStyle = colour;
      ctx.fill();
      ctx.restore();

      if (state.selected === track.id) {
        ctx.beginPath();
        ctx.arc(x, y, 12, 0, Math.PI * 2);
        ctx.strokeStyle = colour;
        ctx.globalAlpha = 0.7;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      var selected = state.selected === track.id;
      if (selected || track.range_nm > 9) {
        ctx.fillStyle = dark ? 'rgba(226,240,255,0.92)' : 'rgba(12,32,52,0.9)';
        ctx.font = '10px "JetBrains Mono", ui-monospace, monospace';
        ctx.textAlign = 'left';
        ctx.fillText(track.flight_no, x + 9, y - 5);
        if (selected) {
          ctx.fillStyle = dark ? 'rgba(150,175,200,0.75)' : 'rgba(70,95,120,0.9)';
          ctx.font = '8.5px "JetBrains Mono", ui-monospace, monospace';
          ctx.fillText(Math.round(track.altitude_ft / 100) * 100 + ' ft', x + 9, y + 6);
        }
      }
      track._x = x + cx;
      track._y = y + cy;
    });

    ctx.restore();
  }

  function step(timestamp) {
    var delta = state.lastFrame ? Math.min(64, timestamp - state.lastFrame) : 16;
    state.lastFrame = timestamp;
    if (state.running) {
      state.sweep = (state.sweep + delta * 0.0015) % (Math.PI * 2);
      state.tracks.forEach(function (track) {
        var speed = Math.max(60, track.speed_kts) / 1800;
        if (track.direction === 'arrival') {
          track.range_nm = Math.max(1.2, track.range_nm - speed * (delta / 16));
        } else {
          track.range_nm = Math.min(state.rangeNm * 1.05, track.range_nm + speed * (delta / 16));
        }
        track.heading = track.direction === 'arrival' ? (track.bearing + 180) % 360 : track.bearing;
      });
    }
    draw();
    window.requestAnimationFrame(step);
  }

  function renderList() {
    if (!state.tracks.length) {
      listEl.innerHTML = '<div class="empty" style="padding:22px"><strong>No tracks</strong><p>No active flights are available for the radar.</p></div>';
      countEl.textContent = '0 tracks';
      return;
    }
    countEl.textContent = state.tracks.length + ' tracks';
    listEl.innerHTML = state.tracks.map(function (track) {
      return '<div class="track ' + (state.selected === track.id ? 'is-selected' : '') + '" data-track-id="' + esc(track.id) + '">' +
        '<span class="track__id">' + esc(track.flight_no) + '</span>' +
        '<span class="badge-soft">' + (track.direction === 'arrival' ? 'ARR' : 'DEP') + '</span>' +
        '<span class="track__meta">' + esc(track.range_nm.toFixed(1)) + ' NM</span></div>';
    }).join('');
    listEl.querySelectorAll('[data-track-id]').forEach(function (row) {
      row.addEventListener('click', function () { select(row.getAttribute('data-track-id')); });
    });
  }

  function select(id) {
    state.selected = id;
    var track = state.tracks.filter(function (item) { return item.id === id; })[0];
    renderList();
    if (!track) { return; }
    var rows = [
      ['Flight', track.flight_no], ['Airline', track.airline], ['Aircraft', track.aircraft_type],
      ['Route', track.origin + ' → ' + track.destination], ['Operation', track.direction],
      ['Status', track.status.replace('_', ' ')],
      ['Altitude', track.altitude_ft + ' ft'], ['Speed', track.speed_kts + ' kt'],
      ['Range', track.range_nm.toFixed(1) + ' NM'], ['Bearing', String(Math.round(track.bearing)).padStart(3, '0') + '°'],
      ['Gate', track.gate || '—']
    ];
    detailEl.innerHTML = rows.map(function (row) {
      return '<div class="stat-line"><span>' + esc(row[0]) + '</span><span>' + esc(row[1]) + '</span></div>';
    }).join('') + '<p class="tiny muted mt-12">Simulated track. Not real surveillance data.</p>';
  }

  canvas.addEventListener('click', function (event) {
    var rect = canvas.getBoundingClientRect();
    var x = event.clientX - rect.left;
    var y = event.clientY - rect.top;
    var best = null;
    var bestDistance = 18;
    state.tracks.forEach(function (track) {
      if (track._x === undefined) { return; }
      var distance = Math.hypot(track._x - x, track._y - y);
      if (distance < bestDistance) { best = track.id; bestDistance = distance; }
    });
    if (best) { select(best); }
  });

  function reload() {
    window.OATMS.api('/api/radar/tracks').then(function (data) {
      var previous = {};
      state.tracks.forEach(function (track) { previous[track.id] = track.range_nm; });
      state.tracks = data.tracks.map(function (track) {
        if (previous[track.id] !== undefined) { track.range_nm = previous[track.id]; }
        return track;
      });
      renderList();
      if (state.selected && !state.tracks.some(function (t) { return t.id === state.selected; })) {
        state.selected = null;
      }
    }).catch(function (error) {
      window.OATMS.toast('error', 'Radar unavailable', error.message);
    });
  }

  document.querySelectorAll('[data-radar-zoom]').forEach(function (button) {
    button.addEventListener('click', function () {
      var direction = button.getAttribute('data-radar-zoom');
      state.zoom = direction === 'in' ? Math.min(2.2, state.zoom + 0.25) : Math.max(0.6, state.zoom - 0.25);
    });
  });

  var playButton = document.querySelector('[data-radar-play]');
  if (playButton) {
    playButton.addEventListener('click', function () {
      state.running = !state.running;
      playButton.innerHTML = state.running
        ? '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><path d="M9 4.5v15M15 4.5v15"/></svg> Pause'
        : '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4.5v15l13-7.5Z"/></svg> Start';
      if (sweepEl) { sweepEl.textContent = state.running ? 'Running' : 'Paused'; }
    });
  }

  var resetButton = document.querySelector('[data-radar-reset]');
  if (resetButton) {
    resetButton.addEventListener('click', function () {
      state.sweep = 0;
      state.zoom = 1;
      state.tracks.forEach(function (track) { delete track.range_nm_override; });
      reload();
      if (rangeEl) { rangeEl.textContent = state.rangeNm + ' NM'; }
      window.OATMS.toast('info', 'Radar reset', 'Sweep and zoom returned to default.');
    });
  }

  var reloadButton = document.querySelector('[data-radar-reload]');
  if (reloadButton) {
    reloadButton.addEventListener('click', function () {
      reload();
      window.OATMS.toast('info', 'Tracks reloaded', 'Positions refreshed from the flight database.');
    });
  }

  window.addEventListener('resize', function () { resize(); draw(); });
  document.addEventListener('oatms:theme', function () { draw(); });

  resize();
  reload();
  window.requestAnimationFrame(step);
  setInterval(reload, 15000);
})();
