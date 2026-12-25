(() => {
  "use strict";
  const board = document.getElementById("ll-board");
  if (!board) return;
  const cell = n => board.querySelector('[data-cell="' + n + '"]');
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const sleep = ms => new Promise(resolve => window.setTimeout(resolve, ms));
  const mark = n => {
    board.querySelectorAll(".ll-current").forEach(node => {
      node.classList.remove("ll-current");
      node.removeAttribute("aria-current");
    });
    const target = cell(n);
    if (target) {
      target.classList.add("ll-current");
      target.setAttribute("aria-current", "step");
    }
  };
  const toggle = document.getElementById("ll-links-toggle");
  const links = document.getElementById("ll-links");
  if (toggle && links) {
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
      const shown = toggle.getAttribute("aria-pressed") === "true";
      links.toggleAttribute("hidden", shown);
      toggle.setAttribute("aria-pressed", String(!shown));
      toggle.textContent = shown ? "Показать связи" : "Скрыть связи";
    });
  }
  const print = document.getElementById("ll-print");
  if (print) {
    print.hidden = false;
    print.addEventListener("click", () => window.print());
  }
  board.querySelectorAll("[data-cell]").forEach(node => {
    node.addEventListener("click", () => {
      const target = document.getElementById("ll-cell-detail-" + node.dataset.cell);
      if (target) target.open = true;
    });
  });
  const form = document.getElementById("ll-turn-form");
  if (form) {
    form.addEventListener("submit", () => {
      // No new dice or move is generated in the browser. Only prevent double taps
      // after native form submission has already captured the button's value.
      window.setTimeout(() => form.querySelectorAll("button").forEach(b => b.disabled = true), 0);
    });
  }
  if (!board.hasAttribute("data-origin") || reduced) return;
  const origin = Number(board.dataset.origin);
  const landing = Number(board.dataset.landing);
  const destination = Number(board.dataset.destination);
  if (![origin, landing, destination].every(n => Number.isInteger(n) && n >= 0 && n <= 72) ||
      landing < origin) return;
  const replay = async () => {
    mark(origin);
    const dice = document.getElementById("ll-dice");
    if (dice) dice.classList.add("ll-dice-moving");
    await sleep(530);
    for (let n = origin + 1; n <= landing; n++) {
      mark(n);
      await sleep(115);
    }
    if (landing !== destination) {
      await sleep(350);
      mark(destination);
    }
    mark(destination);
    if (dice) dice.classList.remove("ll-dice-moving");
  };
  replay();
})();
