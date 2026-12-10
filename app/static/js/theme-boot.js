/* Applies the stored theme before first paint to avoid a flash. */
(function () {
  try {
    var root = document.documentElement;
    var pref = (root.dataset.pref || '').trim();
    var stored = localStorage.getItem('oatms-theme');
    var system = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark';
    var theme = pref || stored || system;
    if (pref) { localStorage.setItem('oatms-theme', pref); }
    root.setAttribute('data-theme', theme);
  } catch (error) {
    document.documentElement.setAttribute('data-theme', 'dark');
  }
})();
