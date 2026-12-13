(() => {
  "use strict";

  window.SH = window.SH || {};
  const { el } = window.SH.core;

  let currentRoute = { view: "overview", matchId: null };
  let routeHandler = null;
  let bound = false;

  function parse(hashStr = window.location.hash) {
    const clean = String(hashStr || "").replace(/^#\/?/, "").trim();
    if (!clean || clean === "overview") {
      return { view: "overview", matchId: null };
    }
    if (clean === "matches") {
      return { view: "matches", matchId: null };
    }
    if (clean.startsWith("matches/")) {
      const rest = clean.slice("matches/".length);
      return { view: "matches", matchId: rest ? decodeURIComponent(rest) : null };
    }
    if (clean === "settings") {
      return { view: "settings", matchId: null };
    }
    return { view: "overview", matchId: null };
  }

  function applyDom(route) {
    const ov = el("viewOverview");
    const mv = el("viewMatches");
    const sv = el("viewSettings");
    if (ov) ov.classList.toggle("hidden", route.view !== "overview");
    if (mv) mv.classList.toggle("hidden", route.view !== "matches");
    if (sv) sv.classList.toggle("hidden", route.view !== "settings");

    const isSettings = route.view === "settings";
    const gfWrap = el("globalFilterWrap");
    const gfChips = el("activeFilterChips");
    if (gfWrap) gfWrap.classList.toggle("hidden", isSettings);
    if (gfChips) gfChips.classList.toggle("hidden", isSettings);

    const nav = el("topNav");
    if (nav) {
      for (const link of nav.querySelectorAll(".nav-tab[data-view]")) {
        link.classList.toggle("active", link.dataset.view === route.view);
      }
    }
  }

  function dispatch() {
    const next = parse(window.location.hash);
    const prev = currentRoute;
    currentRoute = next;
    applyDom(next);
    if (typeof routeHandler === "function") {
      routeHandler(next, prev);
    }
  }

  function go(targetHash) {
    const normalized = targetHash.startsWith("#") ? targetHash : `#${targetHash}`;
    if (window.location.hash === normalized) {
      dispatch();
    } else {
      window.location.hash = normalized;
    }
  }

  function init(onRoute) {
    routeHandler = onRoute;
    if (!bound) {
      bound = true;
      window.addEventListener("hashchange", dispatch);
    }
    if (!window.location.hash || window.location.hash === "#" || window.location.hash === "#/") {
      window.location.replace("#/overview");
    }
    dispatch();
  }

  window.SH.router = {
    parse,
    go,
    current: () => currentRoute,
    init,
  };
})();
