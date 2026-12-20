(() => {
  "use strict";
  const menu = document.querySelector(".cab-navigation");
  if (menu) {
    const wide = matchMedia("(min-width: 860px)");
    const syncMenu = () => {
      menu.open = wide.matches;
      menu.classList.toggle("is-docked", wide.matches);
    };
    syncMenu();
    wide.addEventListener("change", syncMenu);
  }
  const dialog = document.querySelector(".vector-board");
  const inline = document.querySelector(".board-inline");
  const root = dialog?.querySelector(".board-surface");
  const launch = document.querySelector(".board-launch");
  if (!root || !launch || !inline || typeof dialog.showModal !== "function") return;
  const view = root.querySelector(".board-view");
  const stage = root.querySelector(".board-stage");
  const cards = Array.from(root.querySelectorAll("[data-node]"));
  const panels = new Map(Array.from(root.querySelectorAll("template[data-panel]"), p => [p.dataset.panel, p]));
  const inspector = root.querySelector(".board-inspector");
  const detail = root.querySelector(".board-detail");
  const scaleLabel = root.querySelector(".board-scale");
  const miniWindow = root.querySelector(".mini-window");
  const points = new Map();
  let x = 0, y = 0, scale = 1, interacted = false;
  let selected = null, pressed = null;
  const clamp = z => Math.max(0.08, Math.min(2.5, z));
  const number = (node, k) => Number(node.dataset[k]);
  const paint = () => {
    stage.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
    const step = Math.max(9, 28 * scale);
    view.style.setProperty("--board-grid", `${step}px`);
    view.style.backgroundPosition = `${x % step}px ${y % step}px`;
    scaleLabel.value = `${Math.round(scale * 100)}%`;
    if (miniWindow) {
      miniWindow.setAttribute("x", -x / scale);
      miniWindow.setAttribute("y", -y / scale);
      miniWindow.setAttribute("width", view.clientWidth / scale);
      miniWindow.setAttribute("height", view.clientHeight / scale);
    }
  };
  const center = (wx, wy, z) => {
    scale = clamp(z);
    x = view.clientWidth / 2 - wx * scale;
    y = view.clientHeight / 2 - wy * scale;
    paint();
  };
  const fit = () => {
    const xs = cards.map(node => number(node, "x")), ys = cards.map(node => number(node, "y"));
    const [left, right] = [Math.min(...xs), Math.max(...xs)];
    const [top, bottom] = [Math.min(...ys), Math.max(...ys)];
    center((left + right) / 2, (top + bottom) / 2,
      Math.min((view.clientWidth - 32) / (right - left + 254),
               (view.clientHeight - 36) / (bottom - top + 112), 1.15));
  };
  const current = () => {
    const node = root.querySelector(".board-card.is-focused") || root.querySelector(".board-card.is-current") || cards[0];
    center(number(node, "x"), number(node, "y"), view.clientWidth < 560 ? 0.88 : 1.1);
  };
  const zoom = (next, ax, ay) => {
    const z = clamp(next), ratio = z / scale;
    x = ax - (ax - x) * ratio;
    y = ay - (ay - y) * ratio;
    scale = z;
    paint();
  };
  const stepZoom = dir => zoom(scale * dir, view.clientWidth / 2, view.clientHeight / 2);
  const clearInspector = () => {
    inspector.hidden = true;
    root.classList.remove("has-selection");
    for (const wire of root.querySelectorAll(".is-related")) wire.classList.remove("is-related");
    if (selected) {
      selected.classList.remove("is-selected");
      selected.setAttribute("aria-pressed", "false");
    }
    selected = null;
  };
  const local = e => {
    const rect = view.getBoundingClientRect();
    return {x:e.clientX - rect.left,y:e.clientY - rect.top};
  };
  const midpoint = (a,b) => ({x:(a.x+b.x)/2,y:(a.y+b.y)/2});
  const distance = (a,b) => Math.hypot(a.x-b.x,a.y-b.y);

  for (const card of cards) {
    card.setAttribute("aria-pressed", "false");
    card.addEventListener("click", () => {
      if (interacted || !panels.has(card.dataset.node)) return;
      clearInspector();
      selected = card;
      selected.classList.add("is-selected");
      detail.replaceChildren(panels.get(card.dataset.node).content.cloneNode(true));
      setFormMode();
      selected.setAttribute("aria-pressed", "true");
      inspector.hidden = false;
      root.classList.add("has-selection");
      for (const wire of root.querySelectorAll(".board-wire")) {
        if (wire.dataset.from === card.dataset.node || wire.dataset.to === card.dataset.node) wire.classList.add("is-related");
      }
      if (getComputedStyle(inspector).position === "absolute") {
        const viewBox = view.getBoundingClientRect();
        const available = Math.max(80, inspector.getBoundingClientRect().top - viewBox.top);
        x = view.clientWidth / 2 - number(card, "x") * scale;
        y = available / 2 - number(card, "y") * scale;
        paint();
      }
      inspector.querySelector(".board-inspector-close").focus({preventScroll:true});
      if (root.closest(".op-map") && matchMedia("(max-width: 859px)").matches) {
        inspector.scrollIntoView({block:"nearest"});
      }
    });
  }
  const setFormMode = () => {
    const field = detail.querySelector('input[name="board"]');
    if (field) field.value = dialog.open ? "1" : "inline";
  };
  const closeInspector = () => {
    const previous = selected;
    clearInspector();
    (previous || view).focus({preventScroll:true});
  };
  root.querySelector(".board-inspector-close").addEventListener("click", closeInspector);
  root.addEventListener("keydown", e => {
    if (e.key === "Escape" && selected) { e.preventDefault(); closeInspector(); }
  });
  inline.hidden = false;
  inline.append(root);
  inline.closest(".vector-panel")?.querySelector(".vector-text")?.removeAttribute("open");
  const refresh = () => view.clientWidth < 600 ? current() : fit();
  const open = () => {
    if (dialog.open) return;
    dialog.append(root);
    dialog.showModal();
    setFormMode();
    requestAnimationFrame(() => { refresh(); view.focus({preventScroll:true}); });
  };
  launch.addEventListener("click", open);
  root.addEventListener("click", e => {
    const link = e.target.closest('a[href^="#op-branch-"]');
    if (link && dialog.open) {
      const section = document.getElementById(link.hash.slice(1));
      dialog.close();
      if (section) setTimeout(() => section.scrollIntoView(), 70);
    }
  });
  dialog.addEventListener("close", () => {
    points.clear();
    inline.append(root);
    setFormMode();
    requestAnimationFrame(() => { refresh(); root.querySelector('[data-control="expand"]').focus(); });
  });
  requestAnimationFrame(() => {
    refresh();
    const selected = inline.closest(".op-map")?.querySelector(".board-card.is-focused");
    if (selected) { current(); selected.click(); }
  });
  if ("ResizeObserver" in window) {
    let previousWidth = 0, previousHeight = 0;
    new ResizeObserver(() => {
      const w = view.clientWidth, h = view.clientHeight;
      if (previousWidth && previousHeight && w && h) {
        x += (w - previousWidth) / 2;
        y += (h - previousHeight) / 2;
        paint();
      }
      previousWidth = w; previousHeight = h;
    }).observe(view);
  }
  for (const button of root.querySelectorAll("[data-control]")) {
    button.addEventListener("click", () => {
      const actions = {out:() => stepZoom(0.8), in:() => stepZoom(1.25), fit, current, expand:open, close:() => dialog.close()};
      actions[button.dataset.control]();
    });
  }
  view.addEventListener("wheel", e => {
    if (!dialog.open && !e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const at = local(e);
    zoom(scale * Math.exp(-e.deltaY * 0.002), at.x, at.y);
  }, {passive:false});
  view.addEventListener("pointerdown", e => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    if (points.size === 0) { interacted = false; pressed = local(e); }
    if (e.target.closest("button") && points.size === 0 && e.pointerType !== "touch") return;
    if (points.size >= 2) return;
    points.set(e.pointerId, local(e));
    if (!e.target.closest("button") || points.size > 1) view.setPointerCapture(e.pointerId);
  });
  view.addEventListener("pointermove", e => {
    if (!points.has(e.pointerId)) return;
    const next = local(e), old = points.get(e.pointerId);
    points.set(e.pointerId, next);
    if (points.size === 1 && pressed && !interacted && distance(pressed,next) < 5) return;
    interacted = true;
    if (points.size === 2) {
      const neighbor = Array.from(points.entries()).find(([id]) => id !== e.pointerId)[1];
      const before = midpoint(old,neighbor), after = midpoint(next,neighbor);
      zoom(scale * distance(next,neighbor) / Math.max(distance(old,neighbor),1), before.x,before.y);
      x += after.x-before.x; y += after.y-before.y;
    } else {
      x += next.x-old.x; y += next.y-old.y;
    }
    paint();
  });
  const release = e => {
    points.delete(e.pointerId);
    if (!points.size) setTimeout(() => { interacted = false; }, 200);
  };
  for (const event of ["pointerup","pointercancel","lostpointercapture"]) view.addEventListener(event, release);
  view.addEventListener("keydown", e => {
    if (e.target !== view) return;
    const keys = {ArrowLeft:[48,0], ArrowRight:[-48,0], ArrowUp:[0,48], ArrowDown:[0,-48]};
    if (e.key in keys) {
      x += keys[e.key][0]; y += keys[e.key][1]; paint();
    } else if (e.key === "+" || e.key === "=") stepZoom(1.25);
    else if (e.key === "-") stepZoom(0.8);
    else if (e.key === "0") fit();
    else return;
    e.preventDefault();
  });
  if (location.hash === "#vector-board") open();
})();
