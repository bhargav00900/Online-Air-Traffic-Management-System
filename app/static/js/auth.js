/* Auth page behaviour: welcome animation, live validation, password strength. */
(function () {
  'use strict';

  /* -------------------------------------------------------------- Splash */
  var template = document.getElementById('splash-template');
  var reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var seen = false;
  try { seen = sessionStorage.getItem('oatms-splash') === '1'; } catch (error) { seen = false; }

  if (template && !seen) {
    try { sessionStorage.setItem('oatms-splash', '1'); } catch (error) { /* ignore */ }
    var node = template.content.firstElementChild.cloneNode(true);
    document.body.appendChild(node);
    var duration = reduced ? 350 : 2400;
    setTimeout(function () {
      node.classList.add('is-hidden');
      setTimeout(function () { node.remove(); }, reduced ? 50 : 650);
    }, duration);
  }

  /* ------------------------------------------------------- Password fields */
  var source = document.querySelector('[data-strength-source]');
  var confirmInput = document.querySelector('[data-confirm-source]');
  var bars = document.querySelectorAll('[data-strength] .strength__bar');
  var strengthLabel = document.querySelector('[data-strength-label]');

  function score(value) {
    var points = 0;
    if (value.length >= 8) { points += 1; }
    if (value.length >= 12) { points += 1; }
    if (/[A-Z]/.test(value) && /[a-z]/.test(value)) { points += 1; }
    if (/[^A-Za-z0-9]/.test(value)) { points += 1; }
    return Math.min(points, 4);
  }

  if (source) {
    source.addEventListener('input', function () {
      var value = source.value;
      var points = score(value);
      bars.forEach(function (bar, index) {
        bar.className = 'strength__bar' + (index < points ? ' is-on-' + points : '');
      });
      if (strengthLabel) {
        var labels = ['Too weak — use 8+ characters', 'Weak', 'Fair', 'Good', 'Strong'];
        strengthLabel.textContent = value ? labels[points] : 'Use at least 8 characters with letters, numbers and a symbol.';
      }
      if (confirmInput && confirmInput.value) { checkConfirm(); }
    });
  }

  function setFieldState(name, message) {
    var slot = document.querySelector('[data-error-for="' + name + '"]');
    if (!slot) { return; }
    slot.textContent = message || '';
    var field = slot.closest('.field');
    if (field) {
      field.classList.toggle('is-invalid', Boolean(message));
      field.classList.toggle('is-valid', !message && Boolean(slot.dataset.touched));
    }
  }

  function checkConfirm() {
    if (!source || !confirmInput) { return true; }
    if (!confirmInput.value) { setFieldState('confirm_password', ''); return false; }
    var mismatch = confirmInput.value !== source.value;
    setFieldState('confirm_password', mismatch ? 'Passwords do not match.' : '');
    return !mismatch;
  }
  if (confirmInput) {
    confirmInput.addEventListener('input', function () { confirmInput.dataset.touched = '1'; checkConfirm(); });
  }
  if (source) {
    source.addEventListener('blur', function () {
      if (source.value && source.value.length < 8) { setFieldState('password', 'Password must contain at least 8 characters.'); }
      else if (source.value && !(/[A-Za-z]/.test(source.value) && /[0-9]/.test(source.value))) {
        setFieldState('password', 'Password must contain at least one letter and one number.');
      } else { setFieldState('password', ''); }
    });
  }

  /* ------------------------------------------------ Username / email checks */
  var usernameInput = document.querySelector('[data-validate-username]');
  if (usernameInput && window.OATMS) {
    var userTimer = null;
    usernameInput.addEventListener('input', function () {
      clearTimeout(userTimer);
      var value = usernameInput.value.trim();
      usernameInput.dataset.touched = '1';
      if (!value) { setFieldState('username', ''); return; }
      if (value.length < 4 || value.length > 24) {
        setFieldState('username', 'Username must be 4 to 24 characters long.'); return;
      }
      if (!/^[A-Za-z0-9._-]+$/.test(value)) {
        setFieldState('username', 'Username cannot contain spaces or unsupported special characters.'); return;
      }
      if (!/[A-Za-z]/.test(value) || !/[0-9]/.test(value)) {
        setFieldState('username', 'Username must contain letters and numbers.'); return;
      }
      setFieldState('username', '');
      userTimer = setTimeout(function () {
        window.OATMS.api('/api/auth/check-username?value=' + encodeURIComponent(value)).then(function (data) {
          if (data.available) {
            var slot = document.querySelector('[data-error-for="username"]');
            if (slot && !slot.textContent) { slot.textContent = 'Username is available.'; slot.style.color = 'var(--ok)'; }
          } else {
            var errorSlot = document.querySelector('[data-error-for="username"]');
            if (errorSlot) { errorSlot.style.color = ''; }
            setFieldState('username', data.error || 'This username is already taken.');
          }
        }).catch(function () { /* silent */ });
      }, 420);
    });
  }

  var emailInput = document.querySelector('[data-validate-email]');
  if (emailInput && window.OATMS) {
    var emailTimer = null;
    emailInput.addEventListener('input', function () {
      clearTimeout(emailTimer);
      var value = emailInput.value.trim().toLowerCase();
      emailInput.dataset.touched = '1';
      if (!value) { setFieldState('email', ''); return; }
      if (value.indexOf('@gmail.com') === -1 || value.slice(-10) !== '@gmail.com') {
        setFieldState('email', 'Only @gmail.com email addresses are accepted.'); return;
      }
      if (!/^[a-z0-9](?:[a-z0-9._%+-]{0,62})@gmail\.com$/.test(value)) {
        setFieldState('email', 'Please enter a valid Gmail address.'); return;
      }
      setFieldState('email', '');
      emailTimer = setTimeout(function () {
        window.OATMS.api('/api/auth/check-email?value=' + encodeURIComponent(value)).then(function (data) {
          if (!data.available) { setFieldState('email', data.error || 'An account may already exist with this email.'); }
        }).catch(function () { /* silent */ });
      }, 420);
    });
  }

  /* ------------------------------------------------------------ Form results */
  var registerForm = document.getElementById('register-form');
  if (registerForm && window.OATMS) {
    registerForm.addEventListener('submit', function () {
      var ok = checkConfirm();
      if (!ok) { return false; }
      registerForm.dataset.apiForm = '/api/auth/register';
    });
  }

  var loginForm = document.querySelector('form[data-api-form="/api/auth/login"]');
  if (loginForm) {
    loginForm.addEventListener('submit', function () {
      var errorBox = document.querySelector('[data-login-error]');
      if (errorBox) { errorBox.hidden = true; errorBox.textContent = ''; }
    });
  }

  /* Supabase recovery links arrive with the token in the URL fragment. */
  var resetForm = document.getElementById('reset-form');
  if (resetForm) {
    var hash = window.location.hash.replace(/^#/, '');
    if (hash) {
      var params = new URLSearchParams(hash);
      var accessToken = params.get('access_token');
      if (accessToken) {
        var hidden = resetForm.querySelector('[name="access_token"]');
        if (hidden) { hidden.value = accessToken; }
        history.replaceState(null, '', window.location.pathname);
      }
    }
  }

  /* After a successful auth API call, follow the redirect from the server. */
  document.addEventListener('oatms:auth-success', function (event) {
    var target = event.detail && event.detail.redirect;
    if (target) { window.location.href = target; }
  });
})();
