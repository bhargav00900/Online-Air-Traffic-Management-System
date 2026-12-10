/* Runway page: status changes and allocation history. */
(function () {
  'use strict';

  document.querySelectorAll('[data-runway-status-url]').forEach(function (select) {
    select.addEventListener('change', function () {
      if (!select.value) { return; }
      var target = select.value;
      select.disabled = true;
      window.OATMS.api(select.dataset.runwayStatusUrl, { method: 'PATCH', body: { status: target } })
        .then(function (data) {
          window.OATMS.toast('success', 'Runway updated', data.message);
          setTimeout(function () { window.location.reload(); }, 450);
        })
        .catch(function (error) {
          select.value = '';
          select.disabled = false;
          window.OATMS.toast('error', 'Status not changed', error.message);
        });
    });
  });
})();
