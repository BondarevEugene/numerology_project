// The fragment never reaches HTTP logs or Referer. Keep it only in the form.
(() => {
  const field = document.querySelector('#duo-token');
  if (!field) return;
  const token = window.location.hash.slice(1);
  if (/^[A-Za-z0-9_-]{43}$/.test(token)) {
    field.value = token;
    window.history.replaceState(null, '', window.location.pathname + window.location.search);
  }
})();
