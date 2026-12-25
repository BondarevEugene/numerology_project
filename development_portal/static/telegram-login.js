const raw = window.location.hash.slice(1);
if (/^[A-Za-z0-9_-]{32}$/.test(raw)) {
  document.getElementById("telegram-ticket").value = raw;
  window.history.replaceState(null, "", window.location.pathname);
}
