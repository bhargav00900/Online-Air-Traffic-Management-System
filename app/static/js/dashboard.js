/* Dashboard: charts, live refresh, runway indicators. */
(function () {
  'use strict';

  var root = document.querySelector('[data-dashboard]');
  if (!root || !window.Charts) { return; }

  var charts = JSON.parse(root.getAttribute('data-charts'));
  var activityEl = document.getElementById('chart-activity');
  var compareEl = document.getElementById('chart-compare');
  var statusEl = document.getElementById('chart-status');

  function draw(data) {
    if (activityEl) {
      window.Charts.lineChart(activityEl, {
        labels: data.days,
        series: [
          { values: data.departures, className: 'series-dep', fill: 'rgba(34,211,238,0.12)' },
          { values: data.arrivals, className: 'series-arr', fill: 'rgba(59,130,246,0.10)' }
        ],
        alt: 'Seven day flight activity'
      });
    }
    if (compareEl) {
      window.Charts.barChart(compareEl, {
        labels: data.days,
        series: [
          { values: data.departures, className: 'bar-dep' },
          { values: data.arrivals, className: 'bar-arr' }
        ],
        alt: 'Arrivals compared with departures'
      });
    }
    if (statusEl) {
      window.Charts.donutChart(statusEl, data.statuses.filter(function (item) { return item.count > 0; }), 'FLIGHTS');
    }
  }

  draw(charts);

  document.addEventListener('oatms:theme', function () { draw(charts); });

  var kpiMap = {
    total_flights: 'kpi-total',
    active_flights: 'kpi-active',
    scheduled_arrivals: 'kpi-arrivals',
    scheduled_departures: 'kpi-departures',
    landed: 'kpi-landed',
    delayed: 'kpi-delayed',
    cancelled: 'kpi-cancelled',
    available_runways: 'kpi-available-runways',
    occupied_runways: 'kpi-occupied-runways',
    active_alerts: 'kpi-alerts'
  };

  var stamp = document.querySelector('[data-updated]');

  function refresh() {
    window.OATMS.api('/api/dashboard').then(function (data) {
      Object.keys(kpiMap).forEach(function (key) {
        var node = document.getElementById(kpiMap[key]);
        if (node) { node.textContent = String(data.stats[key]); }
      });
      charts = data.charts;
      draw(charts);
      var badge = document.querySelector('[data-notif-badge]');
      if (badge) {
        badge.textContent = String(data.stats.active_alerts);
        badge.classList.toggle('hide', data.stats.active_alerts === 0);
      }
      if (stamp) {
        stamp.textContent = 'Updated ' + new Date().toISOString().slice(11, 19) + ' UTC';
      }
      var live = document.querySelector('[data-live-dot]');
      if (live) { live.title = 'Live data connected'; }
    }).catch(function () {
      var live = document.querySelector('[data-live-dot]');
      if (live) { live.title = 'Live refresh failed'; live.style.background = 'var(--danger)'; }
    });
  }

  var interval = setInterval(refresh, 30000);
  document.querySelectorAll('[data-manual-refresh]').forEach(function (button) {
    button.addEventListener('click', function (event) {
      event.preventDefault();
      refresh();
      window.OATMS.toast('info', 'Refreshed', 'Dashboard statistics reloaded from the database.');
    });
  });
  window.addEventListener('beforeunload', function () { clearInterval(interval); });
})();
