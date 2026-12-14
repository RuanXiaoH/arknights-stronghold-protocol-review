(() => {
  "use strict";

  const { core, store, router, overview, match, settings, onboarding } = window.SH;

  let resizeTimer = null;
  function handleResize() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const view = router.current().view;
      if (view === "overview") overview.resize();
      else if (view === "matches") match.resize();
    }, 60);
  }

  async function startApp() {
    await store.init();
    if (onboarding) onboarding.maybeOpen();
    router.init((route) => {
      if (route.view === "overview") {
        overview.onEnter();
      } else if (route.view === "matches") {
        match.onEnter(route.matchId);
      } else if (route.view === "settings" && settings) {
        settings.onEnter();
      }
    });
  }

  function boot() {
    core.syncThemeTokens();
    core.registerRhodesTheme();
    core.tooltip.init();
    overview.init();
    match.init();
    if (settings) settings.init();
    if (onboarding) onboarding.init();

    window.addEventListener("resize", handleResize);
    if (typeof ResizeObserver === "function") {
      const ro = new ResizeObserver(handleResize);
      const body = document.querySelector(".app-body");
      if (body) ro.observe(body);
    }

    if (core.getApi()) {
      startApp();
    } else {
      window.addEventListener("pywebviewready", startApp, { once: true });
    }
  }

  window.addEventListener("DOMContentLoaded", boot);
})();
