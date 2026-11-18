// Apply the saved theme before first paint (no flash of the wrong theme). Default: dark.
// A classic (non-module) script loaded synchronously in <head> by index.html and kit.html;
// js/ui/theme.js keeps the theme in sync afterwards.
(function () {
  var theme = 'dark';
  try { theme = localStorage.getItem('clipwright.theme') === 'light' ? 'light' : 'dark'; } catch (e) { /* storage blocked */ }
  document.documentElement.setAttribute('data-theme', theme);
})();
