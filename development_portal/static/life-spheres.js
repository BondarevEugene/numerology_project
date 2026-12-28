/* Progressive enhancement: native details and ordinary POST/GET remain usable. */
(() => {
  const editor = document.getElementById("checkin");
  if (!editor) return;
  const form = editor.querySelector("form");
  const summary = editor.querySelector("summary");
  const cancel = editor.querySelector("[data-lab-cancel]");
  document.querySelectorAll("[data-lab-open]").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      editor.open = true;
      editor.scrollIntoView({block: "start"});
      summary.focus({preventScroll: true});
    });
  });
  if (cancel && form && summary) {
    cancel.addEventListener("click", (event) => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      // If a POST returned validation errors, GET a clean form instead.
      if (form.querySelector(".lab-error") || editor.querySelector(".lab-error")) return;
      event.preventDefault();
      form.reset();
      editor.open = false;
      summary.focus();
    });
  }
})();
