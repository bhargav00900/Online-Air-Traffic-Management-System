/* User management: role changes. */
(function () {
  'use strict';

  document.querySelectorAll('[data-user-role-url]').forEach(function (select) {
    select.addEventListener('change', function () {
      var target = select.value;
      select.disabled = true;
      window.OATMS.api(select.dataset.userRoleUrl, { method: 'PATCH', body: { role: target } })
        .then(function (data) {
          window.OATMS.toast('success', 'Role updated', data.message);
          setTimeout(function () { window.location.reload(); }, 500);
        })
        .catch(function (error) {
          select.value = select.dataset.current;
          select.disabled = false;
          window.OATMS.toast('error', 'Role not changed', error.message);
        });
    });
  });
})();
