"use strict";
(() => {
  const cards = [...document.querySelectorAll("[data-digit-card]")];
  const controls = [...document.querySelectorAll("[data-digit-target]")];
  if (!cards.length || !controls.length) return;
  const select = (digit, moveFocus = false) => {
    const selected = cards.find(card => card.dataset.digitCard === digit);
    if (!selected) return;
    for (const card of cards) {
      card.hidden = card !== selected;
      card.classList.toggle("np-selected", card === selected);
    }
    for (const control of controls) {
      if (control.dataset.digitTarget === digit) control.setAttribute("aria-current", "true");
      else control.removeAttribute("aria-current");
    }
    if (moveFocus) {
      const heading = selected.querySelector("h3");
      if (heading) heading.focus({preventScroll: true});
      const square = document.querySelector(".np-matrix-reading");
      (square || selected).scrollIntoView({block:"nearest",behavior:window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"});
    }
  };
  for (const control of controls) {
    control.addEventListener("click", event => {
      const digit = control.dataset.digitTarget;
      event.preventDefault();
      select(digit, true);
    });
  }
  const initial = window.location.hash.match(/^#np-digit-([1-9])$/);
  select(initial ? initial[1] : cards[0].dataset.digitCard);
})();
