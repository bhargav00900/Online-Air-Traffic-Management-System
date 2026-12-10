/* OATMS shared front-end behaviour: theme, shell, toasts, API forms, modals. */
(function () {
  'use strict';

  var body = document.body;
  var csrf = body.getAttribute('data-csrf') || '';

  /* ------------------------------------------------------------------ API */
  async function api(url, options) {
    options = options || {};
    var headers = { Accept: 'application/json' };
    if (options.body !== undefined) { headers['Content-Type'] = 'application/json'; }
    if (csrf) { headers['X-CSRF-Token'] = csrf; }
    var response = await fetch(url, {
      method: options.method || 'GET',
      headers: headers,
      credentials: 'same-origin',
      body: options.body === undefined ? undefined : JSON.stringify(options.body)
    });
    var data = {};
    try { data = await response.json(); } catch (error) { data = {}; }
    if (!response.ok || data.ok === false) {
      var failure = new Error(data.error || 'The request could not be completed.');
      failure.status = response.status;
      failure.field = data.field || null;
      failure.auth = Boolean(data.auth);
      throw failure;
    }
    return data;
  }

  /* ---------------------------------------------------------------- Toasts */
  var ICON_PATHS = {
    success: '<path d="m4 12 5 5L20 6"/>',
    error: '<path d="M6 6l12 12M18 6 6 18"/>',
    warning: '<path d="M12 9v4"/><path d="M12 17h.01"/><circle cx="12" cy="12" r="9"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>'
  };

  function toast(type, title, message) {
    var stack = document.getElementById('toast-stack');
    if (!stack) { return; }
    var kind = ICON_PATHS[type] ? type : 'info';
    var node = document.createElement('div');
    node.className = 'toast toast--' + kind;
    node.setAttribute('role', 'status');
    node.innerHTML =
      '<span class="toast__icon"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + ICON_PATHS[kind] + '</svg></span>' +
      '<div class="toast__body"><div class="toast__title"></div><div class="toast__msg"></div></div>' +
      '<button class="toast__close" type="button" aria-label="Dismiss notification">' +
      '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" ' +
      'stroke-linecap="round"><path d="M6 6l12 12M18 6 6 18"/></svg></button>';
    node.querySelector('.toast__title').textContent = title || '';
    node.querySelector('.toast__msg').textContent = message || '';
    node.querySelector('.toast__close').addEventListener('click', function () { remove(); });
    stack.appendChild(node);
    var timer = setTimeout(remove, kind === 'error' ? 7000 : 4200);
    function remove() {
      clearTimeout(timer);
      if (!node.isConnected) { return; }
      node.classList.add('is-leaving');
      setTimeout(function () { node.remove(); }, 200);
    }
  }

  /* ----------------------------------------------------------------- Theme */
  function applyTheme(theme, persist) {
    document.documentElement.setAttribute('data-theme', theme);
    try { localStorage.setItem('oatms-theme', theme); } catch (error) { /* private mode */ }
    if (persist) {
      api('/api/prefs/theme', { method: 'PATCH', body: { theme: theme } }).catch(function () { /* ignore */ });
      document.dispatchEvent(new CustomEvent('oatms:theme', { detail: { theme: theme } }));
    }
  }

  document.querySelectorAll('[data-theme-toggle]').forEach(function (button) {
    button.addEventListener('click', function () {
      var next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      applyTheme(next, true);
      toast('info', 'Theme changed', next === 'dark' ? 'Dark command-centre theme applied.' : 'Light theme applied.');
    });
  });

  /* ----------------------------------------------------------------- Shell */
  var navToggle = document.querySelector('[data-nav-toggle]');
  if (navToggle) {
    navToggle.addEventListener('click', function () {
      body.classList.toggle('is-nav-open');
    });
  }
  document.querySelectorAll('[data-nav-close]').forEach(function (node) {
    node.addEventListener('click', function () { body.classList.remove('is-nav-open'); });
  });

  var collapseToggle = document.querySelector('[data-collapse-toggle]');
  if (collapseToggle) {
    if (window.innerWidth > 1024 && window.getComputedStyle(collapseToggle).display === 'none') {
      collapseToggle.style.display = 'inline-grid';
    }
    if (window.localStorage.getItem('oatms-sidebar') === 'collapsed' && window.innerWidth > 1024) {
      body.classList.add('is-collapsed');
    }
    collapseToggle.addEventListener('click', function () {
      body.classList.toggle('is-collapsed');
      try {
        localStorage.setItem('oatms-sidebar', body.classList.contains('is-collapsed') ? 'collapsed' : 'open');
      } catch (error) { /* ignore */ }
    });
  }

  /* ------------------------------------------------------------- Dropdowns */
  document.querySelectorAll('[data-dropdown]').forEach(function (dropdown) {
    var trigger = dropdown.querySelector('[data-dropdown-trigger]');
    if (!trigger) { return; }
    trigger.addEventListener('click', function (event) {
      event.stopPropagation();
      var open = dropdown.classList.contains('is-open');
      document.querySelectorAll('[data-dropdown].is-open').forEach(function (other) {
        other.classList.remove('is-open');
        var otherTrigger = other.querySelector('[data-dropdown-trigger]');
        if (otherTrigger) { otherTrigger.setAttribute('aria-expanded', 'false'); }
      });
      dropdown.classList.toggle('is-open', !open);
      trigger.setAttribute('aria-expanded', String(!open));
    });
  });
  document.addEventListener('click', function () {
    document.querySelectorAll('[data-dropdown].is-open').forEach(function (dropdown) {
      dropdown.classList.remove('is-open');
      var trigger = dropdown.querySelector('[data-dropdown-trigger]');
      if (trigger) { trigger.setAttribute('aria-expanded', 'false'); }
    });
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      document.querySelectorAll('[data-dropdown].is-open').forEach(function (d) { d.classList.remove('is-open'); });
      body.classList.remove('is-nav-open');
      document.querySelectorAll('dialog[open]').forEach(function (dialog) { dialog.close(); });
    }
  });

  /* ----------------------------------------------------------------- Clock */
  function pad(value) { return String(value).padStart(2, '0'); }
  function tick() {
    var now = new Date();
    var local = document.querySelector('[data-clock="local"]');
    var utc = document.querySelector('[data-clock="utc"]');
    if (local) {
      local.textContent = pad(now.getHours()) + ':' + pad(now.getMinutes()) + ':' + pad(now.getSeconds());
    }
    if (utc) {
      utc.textContent = pad(now.getUTCHours()) + ':' + pad(now.getUTCMinutes()) + ':' + pad(now.getUTCSeconds()) + 'Z';
    }
  }
  tick();
  setInterval(tick, 1000);

  /* ------------------------------------------------------------- Confirm UI */
  var confirmDialog = document.getElementById('confirm-dialog');
  function askConfirm(message) {
    if (!confirmDialog) { return Promise.resolve(window.confirm(message)); }
    confirmDialog.querySelector('#confirm-message').textContent = message;
    confirmDialog.showModal();
    return new Promise(function (resolve) {
      function done(result) {
        confirmDialog.removeEventListener('click', onClick);
        confirmDialog.querySelector('[data-confirm-accept]').removeEventListener('click', accept);
        confirmDialog.querySelector('[data-confirm-cancel]').removeEventListener('click', cancel);
        confirmDialog.close();
        resolve(result);
      }
      function onClick(event) { if (event.target === confirmDialog) { done(false); } }
      function accept() { done(true); }
      function cancel() { done(false); }
      confirmDialog.querySelector('[data-confirm-accept]').addEventListener('click', accept);
      confirmDialog.querySelector('[data-confirm-cancel]').addEventListener('click', cancel);
      confirmDialog.addEventListener('click', onClick);
    });
  }
  window.OATMS = { api: api, toast: toast, confirm: askConfirm, applyTheme: applyTheme };

  /* --------------------------------------------------------------- API forms */
  function clearErrors(form) {
    form.querySelectorAll('[data-error-for]').forEach(function (node) { node.textContent = ''; });
    form.querySelectorAll('.field.is-invalid').forEach(function (node) { node.classList.remove('is-invalid'); });
  }

  function showError(form, error) {
    if (error.auth) {
      toast('error', 'Session ended', 'Please sign in again.');
      setTimeout(function () { window.location.href = '/login'; }, 1200);
      return;
    }
    if (error.field) {
      var slot = form.querySelector('[data-error-for="' + error.field + '"]');
      if (slot) {
        slot.textContent = error.message;
        var field = slot.closest('.field');
        if (field) { field.classList.add('is-invalid'); }
        var input = form.querySelector('[name="' + error.field + '"]');
        if (input) { input.focus(); }
      }
    }
    toast('error', 'Action failed', error.message);
  }

  function payloadFrom(form) {
    var payload = {};
    new FormData(form).forEach(function (value, key) {
      if (key === 'csrf_token') { return; }
      payload[key] = value;
    });
    form.querySelectorAll('input[type="checkbox"][name]').forEach(function (input) {
      payload[input.name] = input.checked ? 'on' : '';
    });
    return payload;
  }

  document.querySelectorAll('form[data-api-form]').forEach(function (form) {
    form.addEventListener('submit', async function (event) {
      event.preventDefault();
      clearErrors(form);
      var submit = form.querySelector('[type="submit"]');
      var label = submit ? submit.innerHTML : '';
      if (submit) { submit.disabled = true; submit.textContent = 'Working…'; }
      try {
        var result = await api(form.dataset.apiForm, {
          method: form.dataset.method || 'POST',
          body: payloadFrom(form)
        });
        toast('success', form.dataset.successTitle || 'Saved', result.message || form.dataset.success || 'Change applied.');
        if (result.redirect) {
          setTimeout(function () { window.location.href = result.redirect; }, 400);
        } else if (form.dataset.reload !== '0') {
          setTimeout(function () { window.location.reload(); }, 500);
        }
      } catch (error) {
        showError(form, error);
      } finally {
        if (submit) { submit.disabled = false; submit.innerHTML = label; }
      }
    });
  });

  /* ------------------------------------------------------------- API actions */
  document.querySelectorAll('[data-api-action]').forEach(function (button) {
    button.addEventListener('click', async function (event) {
      event.preventDefault();
      var url = button.dataset.apiAction;
      if (button.dataset.confirm && !(await askConfirm(button.dataset.confirm))) { return; }
      var payload = {};
      if (button.dataset.payload) {
        try { payload = JSON.parse(button.dataset.payload); } catch (error) { payload = {}; }
      }
      var label = button.innerHTML;
      button.disabled = true;
      try {
        var result = await api(url, { method: button.dataset.method || 'POST', body: payload });
        toast('success', button.dataset.successTitle || 'Done', result.message || button.dataset.success || 'Action completed.');
        if (button.dataset.reload !== '0') {
          window.location.reload();
        } else if (button.dataset.after) {
          window.location.href = button.dataset.after;
        }
      } catch (error) {
        showError(button.closest('form') || document.body, error);
      } finally {
        button.disabled = false;
        button.innerHTML = label;
      }
    });
  });

  /* ------------------------------------------------------------------ Modals */
  document.querySelectorAll('[data-modal-open]').forEach(function (trigger) {
    trigger.addEventListener('click', function (event) {
      event.preventDefault();
      var dialog = document.getElementById(trigger.dataset.modalOpen);
      if (!dialog) { return; }
      if (trigger.dataset.fill) {
        try {
          var values = JSON.parse(trigger.dataset.fill);
          Object.keys(values).forEach(function (name) {
            var input = dialog.querySelector('[name="' + name + '"]');
            if (input) {
              if (input.type === 'checkbox') { input.checked = Boolean(values[name]); }
              else { input.value = values[name] === null || values[name] === undefined ? '' : values[name]; }
            }
          });
        } catch (error) { /* ignore malformed payload */ }
      }
      var title = trigger.dataset.modalTitle;
      if (title) {
        var heading = dialog.querySelector('.modal__title');
        if (heading) { heading.textContent = title; }
      }
      var endpoint = trigger.dataset.modalAction;
      if (endpoint) {
        var form = dialog.querySelector('form');
        if (form) {
          form.dataset.apiForm = endpoint;
          form.dataset.method = trigger.dataset.modalMethod || 'POST';
        }
      }
      dialog.showModal();
      var firstInput = dialog.querySelector('input:not([type="hidden"]), select, textarea');
      if (firstInput) { setTimeout(function () { firstInput.focus(); }, 60); }
    });
  });
  document.querySelectorAll('[data-modal-close]').forEach(function (button) {
    button.addEventListener('click', function () {
      var dialog = button.closest('dialog');
      if (dialog) { dialog.close(); }
    });
  });
  document.querySelectorAll('dialog.modal').forEach(function (dialog) {
    dialog.addEventListener('click', function (event) {
      if (event.target === dialog) { dialog.close(); }
    });
  });

  /* -------------------------------------------------- Auto-submitting filters */
  document.querySelectorAll('[data-auto-submit]').forEach(function (control) {
    control.addEventListener('change', function () {
      var form = control.form;
      if (!form) { return; }
      if (typeof form.requestSubmit === 'function') { form.requestSubmit(); } else { form.submit(); }
    });
  });

  /* ------------------------------------------------------- Client-side filter */
  document.querySelectorAll('[data-table-filter]').forEach(function (input) {
    var table = document.querySelector(input.dataset.tableFilter);
    if (!table) { return; }
    input.addEventListener('input', function () {
      var needle = input.value.trim().toLowerCase();
      var shown = 0;
      table.querySelectorAll('tbody tr[data-row]').forEach(function (row) {
        var match = !needle || row.textContent.toLowerCase().indexOf(needle) !== -1;
        row.hidden = !match;
        if (match) { shown += 1; }
      });
      var counter = document.querySelector('[data-filter-count]');
      if (counter) { counter.textContent = String(shown); }
    });
  });

  /* ------------------------------------------------- Password visibility toggles */
  document.querySelectorAll('[data-toggle-password]').forEach(function (button) {
    button.addEventListener('click', function () {
      var input = document.getElementById(button.dataset.togglePassword);
      if (!input) { return; }
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      button.innerHTML = show
        ? '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3l18 18"/><path d="M10.6 6.2A9.6 9.6 0 0 1 12 6c6 0 9.5 6 9.5 6a17 17 0 0 1-3 3.6"/><path d="M6.3 7.8A16.7 16.7 0 0 0 2.5 12S6 18 12 18a9.4 9.4 0 0 0 3.2-.5"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>'
        : '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
    });
  });

  /* -------------------------------------------------------- Notification panel */
  var notifList = document.querySelector('[data-notif-list]');
  if (notifList) {
    var loadNotifications = function () {
      api('/api/alerts?limit=6&status=open').then(function (data) {
        var badge = document.querySelector('[data-notif-badge]');
        if (badge) {
          var unread = data.unread || 0;
          badge.textContent = String(unread);
          badge.classList.toggle('hide', unread === 0);
        }
        if (!data.alerts.length) {
          notifList.innerHTML = '<div class="dropdown__empty">No open alerts. All clear.</div>';
          return;
        }
        notifList.innerHTML = data.alerts.map(function (alert) {
          var safe = function (text) {
            return String(text || '').replace(/[&<>"']/g, function (char) {
              return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char];
            });
          };
          return '<a class="notif" href="/alerts"><span class="notif__dot sev-dot--' + safe(alert.severity) + '"></span>' +
            '<span class="notif__body"><span class="notif__title">' + safe(alert.title) + '</span>' +
            '<span class="notif__meta">' + safe(alert.category) + ' · ' + safe((alert.created_at || '').replace('T', ' ').slice(0, 16)) + ' UTC</span></span></a>';
        }).join('');
      }).catch(function () {
        notifList.innerHTML = '<div class="dropdown__empty">Alerts could not be loaded.</div>';
      });
    };
    loadNotifications();
    setInterval(loadNotifications, 45000);
  }

  /* --------------------------------------------------------------- Live clock labels */
  document.querySelectorAll('[data-local-date]').forEach(function (node) {
    var now = new Date();
    node.textContent = now.toLocaleDateString(undefined, { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });
  });
})();
