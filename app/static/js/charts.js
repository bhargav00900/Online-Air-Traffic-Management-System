/* Lightweight dependency-free SVG charts, theme-aware through CSS variables. */
(function () {
  'use strict';

  function esc(value) {
    return String(value === null || value === undefined ? '' : value)
      .replace(/[&<>"']/g, function (char) {
        return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char];
      });
  }

  function niceMax(value) {
    if (!value || value < 1) { return 4; }
    var magnitude = Math.pow(10, Math.floor(Math.log10(value)));
    var normalised = value / magnitude;
    var step = normalised <= 1 ? 1 : normalised <= 2 ? 2 : normalised <= 5 ? 5 : 10;
    return step * magnitude;
  }

  function lineChart(container, config) {
    var width = 720, height = 240;
    var padding = { top: 16, right: 14, bottom: 30, left: 34 };
    var plotW = width - padding.left - padding.right;
    var plotH = height - padding.top - padding.bottom;
    var series = config.series || [];
    var labels = config.labels || [];
    var all = series.reduce(function (acc, s) { return acc.concat(s.values || []); }, []);
    var max = niceMax(Math.max.apply(null, all.concat([1])));

    var parts = [];
    var count = labels.length;
    var stepX = count > 1 ? plotW / (count - 1) : plotW;

    [0, 0.25, 0.5, 0.75, 1].forEach(function (ratio) {
      var y = padding.top + plotH * ratio;
      parts.push('<line class="grid-line" x1="' + padding.left + '" y1="' + y + '" x2="' + (width - padding.right) + '" y2="' + y + '"/>');
      parts.push('<text x="' + (padding.left - 8) + '" y="' + (y + 3) + '" text-anchor="end">' + Math.round(max * (1 - ratio)) + '</text>');
    });

    labels.forEach(function (label, index) {
      if (count > 8 && index % 2 !== 0 && index !== count - 1) { return; }
      var x = padding.left + stepX * index;
      parts.push('<text x="' + x + '" y="' + (height - 8) + '" text-anchor="middle">' + esc(label) + '</text>');
    });

    series.forEach(function (entry) {
      var values = entry.values || [];
      if (!values.length) { return; }
      var points = values.map(function (value, index) {
        var x = padding.left + stepX * index;
        var y = padding.top + plotH - (Math.max(0, value) / max) * plotH;
        return [x, y];
      });
      var line = points.map(function (point, index) {
        return (index === 0 ? 'M' : 'L') + point[0].toFixed(1) + ' ' + point[1].toFixed(1);
      }).join(' ');
      var area = line + ' L' + points[points.length - 1][0].toFixed(1) + ' ' + (padding.top + plotH) +
        ' L' + points[0][0].toFixed(1) + ' ' + (padding.top + plotH) + ' Z';
      parts.push('<path d="' + area + '" fill="' + (entry.fill || 'rgba(34,211,238,0.10)') + '" stroke="none"/>');
      parts.push('<path d="' + line + '" fill="none" class="' + (entry.className || 'series-dep') + '" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>');
      points.forEach(function (point) {
        parts.push('<circle cx="' + point[0].toFixed(1) + '" cy="' + point[1].toFixed(1) + '" r="2.6" class="' +
          (entry.className || 'series-dep') + '" fill="currentColor"/>');
      });
    });

    parts.push('<line class="axis" x1="' + padding.left + '" y1="' + (padding.top + plotH) + '" x2="' + (width - padding.right) + '" y2="' + (padding.top + plotH) + '"/>');
    container.innerHTML = '<svg class="chart" viewBox="0 0 ' + width + ' ' + height + '" role="img" aria-label="' +
      esc(config.alt || 'Chart') + '">' + parts.join('') + '</svg>';
  }

  function barChart(container, config) {
    var width = 720, height = 240;
    var padding = { top: 16, right: 14, bottom: 30, left: 34 };
    var plotW = width - padding.left - padding.right;
    var plotH = height - padding.top - padding.bottom;
    var series = config.series || [];
    var labels = config.labels || [];
    var all = series.reduce(function (acc, s) { return acc.concat(s.values || []); }, []);
    var max = niceMax(Math.max.apply(null, all.concat([1])));
    var groupWidth = labels.length ? plotW / labels.length : plotW;
    var barWidth = Math.max(4, Math.min(16, (groupWidth * 0.6) / Math.max(1, series.length)));

    var parts = [];
    [0, 0.5, 1].forEach(function (ratio) {
      var y = padding.top + plotH * ratio;
      parts.push('<line class="grid-line" x1="' + padding.left + '" y1="' + y + '" x2="' + (width - padding.right) + '" y2="' + y + '"/>');
      parts.push('<text x="' + (padding.left - 8) + '" y="' + (y + 3) + '" text-anchor="end">' + Math.round(max * (1 - ratio)) + '</text>');
    });

    labels.forEach(function (label, index) {
      var centre = padding.left + groupWidth * index + groupWidth / 2;
      parts.push('<text x="' + centre + '" y="' + (height - 8) + '" text-anchor="middle">' + esc(label) + '</text>');
      series.forEach(function (entry, seriesIndex) {
        var value = (entry.values || [])[index] || 0;
        var barHeight = (Math.max(0, value) / max) * plotH;
        var offset = (seriesIndex - (series.length - 1) / 2) * (barWidth + 3);
        var x = centre + offset - barWidth / 2;
        var y = padding.top + plotH - barHeight;
        parts.push('<rect x="' + x.toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + barWidth + '" height="' +
          Math.max(1, barHeight).toFixed(1) + '" rx="3" class="' + (entry.className || 'bar-dep') + '" opacity="0.92"/>');
      });
    });

    parts.push('<line class="axis" x1="' + padding.left + '" y1="' + (padding.top + plotH) + '" x2="' + (width - padding.right) + '" y2="' + (padding.top + plotH) + '"/>');
    container.innerHTML = '<svg class="chart" viewBox="0 0 ' + width + ' ' + height + '" role="img" aria-label="' +
      esc(config.alt || 'Chart') + '">' + parts.join('') + '</svg>';
  }

  var DONUT_COLORS = {
    scheduled: '#60a5fa', boarding: '#22d3ee', taxiing: '#a78bfa', departed: '#38bdf8',
    in_air: '#22d3ee', approaching: '#fbbf24', landing: '#f59e0b', landed: '#34d399',
    delayed: '#fcd34d', cancelled: '#f87171', diverted: '#fb923c'
  };

  function donutChart(container, items, centreLabel) {
    var total = items.reduce(function (acc, item) { return acc + item.count; }, 0);
    var size = 200, radius = 74, circumference = 2 * Math.PI * radius;
    var offset = 0;
    var parts = ['<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + radius + '" fill="none" stroke="var(--border)" stroke-width="16" opacity="0.5"/>'];

    if (!total) {
      parts.push('<text x="' + size / 2 + '" y="' + (size / 2 + 4) + '" text-anchor="middle" style="font-size:11px">No DATA</text>');
    }

    items.forEach(function (item) {
      if (!item.count) { return; }
      var length = (item.count / total) * circumference;
      parts.push('<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + radius + '" fill="none" stroke="' +
        (DONUT_COLORS[item.key] || '#64748b') + '" stroke-width="16" stroke-linecap="butt" ' +
        'stroke-dasharray="' + Math.max(0.5, length - 2).toFixed(2) + ' ' + (circumference - length + 2).toFixed(2) + '" ' +
        'stroke-dashoffset="' + (-offset).toFixed(2) + '" transform="rotate(-90 ' + size / 2 + ' ' + size / 2 + ')">' +
        '<title>' + esc(item.label) + ': ' + item.count + '</title></circle>');
      offset += length;
    });

    parts.push('<text x="' + size / 2 + '" y="' + (size / 2 - 2) + '" text-anchor="middle" style="font-size:22px;font-weight:700;fill:var(--text)">' +
      total + '</text>');
    parts.push('<text x="' + size / 2 + '" y="' + (size / 2 + 16) + '" text-anchor="middle" style="font-size:9px;letter-spacing:0.14em">' +
      esc(centreLabel || 'FLIGHTS') + '</text>');
    container.innerHTML = '<svg class="chart" viewBox="0 0 ' + size + ' ' + size + '" role="img" aria-label="Flight status distribution">' +
      parts.join('') + '</svg>';
  }

  function sparkline(container, values, colour) {
    var width = 120, height = 30;
    if (!values || !values.length) {
      container.innerHTML = '<span class="muted tiny">No data</span>';
      return;
    }
    var max = Math.max.apply(null, values.concat([1]));
    var step = values.length > 1 ? width / (values.length - 1) : width;
    var points = values.map(function (value, index) {
      return (index === 0 ? 'M' : 'L') + (index * step).toFixed(1) + ' ' + (height - (value / max) * (height - 4) - 2).toFixed(1);
    }).join(' ');
    container.innerHTML = '<svg width="' + width + '" height="' + height + '" viewBox="0 0 ' + width + ' ' + height +
      '" fill="none" aria-hidden="true"><path d="' + points + '" stroke="' + (colour || 'var(--accent)') +
      '" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  }

  window.Charts = { lineChart: lineChart, barChart: barChart, donutChart: donutChart, sparkline: sparkline };
})();
