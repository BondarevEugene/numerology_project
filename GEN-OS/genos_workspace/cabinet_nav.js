(() => {
  "use strict";
  const shell = document.querySelector(".cab-shell");
  const drawer = shell?.querySelector("#cab-drawer");
  const navigation = shell?.querySelector(".cab-navigation");
  const links = navigation?.querySelector("#cab-section-links");
  const launcher = shell?.querySelector(".cab-drawer-launch");
  const close = drawer?.querySelector(".cab-drawer-close");
  const target = drawer?.querySelector(".cab-drawer-links");
  if (!links || !launcher || !close || !target || typeof drawer.showModal !== "function") return;
  const desktop = matchMedia("(min-width: 860px)");

  const restoreLinks = () => {
    navigation.append(links);
    navigation.open = true;
    launcher.setAttribute("aria-expanded", "false");
    document.documentElement.classList.remove("cab-drawer-open");
  };

  launcher.addEventListener("click", () => {
    if (desktop.matches || drawer.open) return;
    target.append(links);
    try {
      drawer.showModal();
    } catch {
      restoreLinks();
      shell.classList.remove("cab-drawer-ready");
      launcher.hidden = true;
      navigation.querySelector("summary")?.focus();
      return;
    }
    launcher.setAttribute("aria-expanded", "true");
    document.documentElement.classList.add("cab-drawer-open");
    const active = links.querySelector("[aria-current]");
    if (active) {
      active.focus({preventScroll: true});
      active.scrollIntoView({block: "nearest"});
    }
  });

  close.addEventListener("click", () => drawer.close());

  const outside = (event) => {
    const box = drawer.getBoundingClientRect();
    return event.target === drawer && (event.clientX < box.left || event.clientX >= box.right
      || event.clientY < box.top || event.clientY >= box.bottom);
  };
  let backdropPressed = false;
  drawer.addEventListener("pointerdown", (event) => { backdropPressed = outside(event); });
  drawer.addEventListener("click", (event) => {
    if (backdropPressed && outside(event)) drawer.close();
    backdropPressed = false;
  });

  drawer.addEventListener("close", () => {
    restoreLinks();
    if (desktop.matches) (links.querySelector("[aria-current]") || links.querySelector("a"))?.focus();
    else launcher.focus();
  });

  desktop.addEventListener("change", () => {
    if (desktop.matches && drawer.open) drawer.close();
    else if (desktop.matches) navigation.open = true;
    else if (navigation.contains(document.activeElement)) launcher.focus();
  });

  shell.classList.add("cab-drawer-ready");
  launcher.hidden = false;
})();
