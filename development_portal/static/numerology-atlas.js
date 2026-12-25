/* Read-only educational interaction. No analytics, storage or network. */
(() => {
  "use strict";
  const square = document.querySelector(".na-ls-square");
  if (!square) return;
  const cells = Array.from(square.querySelectorAll(".na-ls-cell"));
  const lines = Array.from(document.querySelectorAll("[data-na-line]"));
  const rotate = document.querySelector("[data-na-rotate]");
  const live = document.querySelector(".na-ls-live");
  if (cells.length !== 9 || lines.length !== 8 || !rotate || !live) return;
  let values = cells.map(cell => Number(cell.dataset.naValue));
  if (new Set(values).size !== 9 || values.some(n => !Number.isInteger(n) || n < 1 || n > 9)) return;
  document.documentElement.classList.add("na-js");
  rotate.hidden = false;
  let selection = null;
  let rotations = 0;
  function indexes(line) {
    return line.dataset.naLine.split(",").map(Number);
  }
  function formula(line) {
    const nums = indexes(line).map(i => values[i]);
    return nums.join(" + ") + " = " + nums.reduce((a, b) => a + b, 0);
  }
  function update() {
    const selected = selection ? indexes(selection) : [];
    cells.forEach((cell, i) => {
      cell.textContent = String(values[i]);
      cell.classList.toggle("na-selected", selected.includes(i));
    });
    lines.forEach(line => {
      line.querySelector("[data-na-equation]").textContent = formula(line);
      line.setAttribute("aria-pressed", String(line === selection));
    });
    live.textContent = (rotations ? "Поворот: " + rotations * 90 + "°. " : "") +
      (selection ? formula(selection) + "." : "Сумма каждой линии: 15.");
  }
  lines.forEach(line => {
    line.disabled = false;
    line.addEventListener("click", () => {
      selection = selection === line ? null : line;
      update();
    });
  });
  rotate.addEventListener("click", () => {
    values = [6, 3, 0, 7, 4, 1, 8, 5, 2].map(i => values[i]);
    rotations = (rotations + 1) % 4;
    cells.forEach(cell => {
      cell.classList.remove("na-vanish");
      // Re-trigger a short, optional transition after user input.
      void cell.offsetWidth;
      cell.classList.add("na-vanish");
    });
    update();
  });
})();
