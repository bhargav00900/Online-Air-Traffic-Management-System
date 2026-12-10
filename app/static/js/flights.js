/* Flight board interactions: status updates and the details dialog. */
(function () {
  'use strict';

  document.querySelectorAll('[data-status-url]').forEach(function (select) {
    select.addEventListener('change', function () {
      var next = select.value;
      var previous = select.dataset.current;
      if (next === previous) { return; }
      select.disabled = true;
      window.OATMS.api(select.dataset.statusUrl, { method: 'PATCH', body: { status: next } })
        .then(function (data) {
          window.OATMS.toast('success', 'Status updated', data.message);
          setTimeout(function () { window.location.reload(); }, 450);
        })
        .catch(function (error) {
          select.value = previous;
          select.disabled = false;
          window.OATMS.toast('error', 'Status not changed', error.message);
        });
    });
  });

  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, function (char) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char];
    });
  }

  var detailDialog = document.getElementById('flight-detail');
  if (detailDialog) {
    document.querySelectorAll('[data-flight-view]').forEach(function (button) {
      button.addEventListener('click', function () {
        var body = detailDialog.querySelector('[data-detail-body]');
        body.innerHTML = '<div class="skeleton skel-line" style="width:60%"></div><div class="skeleton skel-line" style="width:80%"></div><div class="skeleton skel-line" style="width:45%"></div>';
        detailDialog.showModal();
        window.OATMS.api('/api/flights/' + button.dataset.flightView).then(function (data) {
          var f = data.flight;
          var rows = [
            ['Flight number', f.flight_no], ['Airline', f.airline], ['Aircraft', f.aircraft_type],
            ['Route', f.origin + ' → ' + f.destination], ['Operation', f.direction],
            ['Scheduled departure', f.scheduled_departure || '—'], ['Scheduled arrival', f.scheduled_arrival || '—'],
            ['Actual departure', f.actual_departure || '—'], ['Actual arrival', f.actual_arrival || '—'],
            ['Runway', f.runway_ident || 'Not assigned'], ['Gate', f.gate || '—'],
            ['Altitude', f.altitude_ft + ' ft'], ['Speed', f.speed_kts + ' kt'],
            ['Status', f.status_label], ['Delay', f.delay_minutes ? f.delay_minutes + ' min' : 'None'],
            ['Created', f.created_at || '—'], ['Updated', f.updated_at || '—']
          ];
          var html = '<div class="modal__grid">' + rows.map(function (row) {
            return '<div class="detail"><div class="detail__label">' + esc(row[0]) + '</div><div class="detail__value ' +
              (row[0].indexOf('time') !== -1 || row[0] === 'Flight number' ? 'mono' : '') + '">' + esc(row[1]) + '</div></div>';
          }).join('') + '</div>';
          if (f.remarks) {
            html += '<div class="detail mt-12"><div class="detail__label">Remarks</div><div class="detail__value">' + esc(f.remarks) + '</div></div>';
          }
          html += '<p class="small muted mt-12">Educational simulation record. Not for real aircraft operations.</p>';
          body.innerHTML = html;
        }).catch(function (error) {
          body.innerHTML = '<div class="form-alert">' + esc(error.message) + '</div>';
        });
      });
    });
  }
})();
