"use strict";

(() => {
  const form = document.getElementById("area-lookup");
  const input = document.getElementById("area-lookup-input");
  const results = document.getElementById("area-lookup-results");
  const menu = element("menu-button");
  const nav = element("atlas-navigation");
  const layout = element("home-layout");
  let pendingAddress = "";
  const title = element("workspace-title");
  const views = new Map([
    ["#overview", ["overview", "Explore rents across Victoria"]],
    ["#neighbourhood-heading", ["map", "Neighbourhood Map"]],
    ["#trend-heading", ["trends", "Rent Trends"]],
    ["#ranking-heading", ["comparison", "Area Comparison"]],
    ["#favourites-heading", ["favourites", "Favourites"]],
    ["#commute-heading", ["commute", "Commute Planner"]],
    ["#methodology", ["methodology", "Data & methodology"]]
  ]);

  optionsFor(layout, LAYOUTS, state.layout);
  function syncData() {
    if (!state.records.length) return;
    layout.value = state.layout;
    document.querySelectorAll(".atlas-go,[data-quick-area]").forEach(b => b.disabled = false);
  }
  syncData();
  document.addEventListener("urban-atlas-preview-rents", syncData);
  layout.addEventListener("change", () => {
    state.layout = layout.value;
    state.page = 1;
    if (state.records.length) {
      element("layout-select").value = state.layout;
      render();
    }
  });
  element("map-save").addEventListener("click", () => toggleFavourite(state.area));

  function chooseArea(area) {
    if (state.region && state.region !== area.region) {
      state.region = "";
      element("region-select").value = "";
    }
    state.area = area.name;
    state.page = 1;
    updateAreaOptions();
    render();
    results.hidden = true;
    input.value = "";
    element("address-query").value = "";
    element("address-search-results").hidden = true;
  }
  function openMap(area) {
    if (!area) return;
    chooseArea(area);
    location.hash = "neighbourhood-heading";
  }
  document.addEventListener("urban-atlas-preview-select", event => {
    const area = state.areas.find(item => item.name === event.detail.area);
    if (!area) return;
    chooseArea(area);
    if (event.detail.showTrends) location.hash = "trend-heading";
  });
  document.querySelectorAll("[data-quick-area]").forEach(button => {
    button.addEventListener("click", () => openMap(state.areas.find(a => a.name === button.dataset.quickArea)));
  });
  function matches() {
    const q = input.value.trim().toLowerCase();
    return q ? state.areas.filter(a => a.name.toLowerCase().includes(q))
      .sort((a,b) => Number(b.name.toLowerCase().startsWith(q)) - Number(a.name.toLowerCase().startsWith(q))).slice(0,6) : [];
  }
  function showMatches() {
    const areas = matches();
    results.hidden = !areas.length;
    results.replaceChildren();
    for (const area of areas) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = area.name;
      const region = document.createElement("small");
      region.textContent = area.region;
      button.append(region);
      button.addEventListener("click", () => openMap(area));
      results.append(button);
    }
  }
  form.addEventListener("submit", e => {
    e.preventDefault();
    const query = input.value.trim();
    if (!query || !state.records.length) return input.focus();
    const areas = matches();
    const exact = areas.find(a => a.name.toLowerCase() === query.toLowerCase());
    if (exact || areas.length === 1) return openMap(exact || areas[0]);
    if (areas.length) { showMatches(); results.firstChild.focus(); return; }
    pendingAddress = query;
    results.hidden = true;
    location.hash = "neighbourhood-heading";
  });
  input.addEventListener("input", showMatches);
  document.addEventListener("urban-atlas-preview-rents", () => {
    if (document.activeElement === input) showMatches();
  });
  input.addEventListener("focus", showMatches);
  document.addEventListener("click", e => {
    if (!e.target.closest(".atlas-query")) results.hidden = true;
    if (!e.target.closest(".atlas-header")) menu.setAttribute("aria-expanded","false");
  });
  form.addEventListener("focusout", e => {
    if (e.relatedTarget && !e.relatedTarget.closest(".atlas-query")) results.hidden = true;
  });
  form.addEventListener("keydown", e => {
    if (e.key === "Escape") { input.focus(); results.hidden = true; }
    if (results.hidden || !["ArrowDown","ArrowUp"].includes(e.key)) return;
    const items = [input,...results.children];
    if (!items.includes(e.target)) return;
    e.preventDefault();
    const step = e.key === "ArrowDown" ? 1 : -1;
    items[(items.indexOf(e.target) + step + items.length) % items.length].focus();
  });
  menu.addEventListener("click", () => menu.setAttribute("aria-expanded", String(menu.getAttribute("aria-expanded") !== "true")));
  nav.addEventListener("click", () => menu.setAttribute("aria-expanded","false"));
  document.addEventListener("keydown", e => {
    if (e.key === "Escape" && menu.getAttribute("aria-expanded") === "true") {
      menu.setAttribute("aria-expanded","false");
      menu.focus();
    }
  });
  function updateNavigation(focus = false) {
    const hash = views.has(location.hash) ? location.hash : "#overview";
    const [view,label] = views.get(hash);
    document.body.dataset.view = view;
    title.textContent = label;
    document.title = view === "overview" ? "Urban Atlas · Victoria Rental Observatory" : label + " · Urban Atlas";
    menu.setAttribute("aria-expanded","false");
    results.hidden = true;
    document.querySelectorAll(".atlas-header a, .atlas-method").forEach(link => {
      if (link.hash === hash) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    document.dispatchEvent(new Event("urban-atlas-preview-view"));
    if (focus) (view === "overview" ? element("landing-title") : title).focus({preventScroll:true});
    requestAnimationFrame(() => {
      window.scrollTo(0,0);
      if (document.body.dataset.view === "map" && pendingAddress) {
        element("address-query").value = pendingAddress;
        pendingAddress = "";
        element("address-search-button").click();
      }
    });
  }
  document.querySelector(".skip-link").addEventListener("click", e => {
    e.preventDefault();
    element("main-content").focus();
  });
  window.addEventListener("hashchange", () => updateNavigation(true));
  updateNavigation();
})();

// Refresh/date pill only with ?admin=1 (owner view; visitors don't see it)
if (new URLSearchParams(location.search).get("admin") === "1") {
  const style = document.createElement("style");
  style.textContent = ".workspace-topbar{display:flex !important;position:fixed;top:76px;right:20px;z-index:1200;background:#fff;border:1px solid #e3e8f0;border-radius:999px;padding:6px 10px;box-shadow:0 4px 16px rgba(15,35,70,.12)}";
  document.head.append(style);
}
