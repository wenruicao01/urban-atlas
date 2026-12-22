"use strict";

(() => {
  const form = document.getElementById("area-lookup");
  const input = document.getElementById("area-lookup-input");
  const results = document.getElementById("area-lookup-results");
  const nav = [...document.querySelectorAll(".workspace-nav a")];
  const collapse = document.getElementById("workspace-collapse");
  const title = document.getElementById("workspace-title");
  const views = new Map([
    ["#overview", ["overview", "Explore rents across Victoria"]],
    ["#neighbourhood-heading", ["map", "Neighbourhood Map"]],
    ["#trend-heading", ["trends", "Rent Trends"]],
    ["#ranking-heading", ["comparison", "Area Comparison"]],
    ["#favourites-heading", ["favourites", "Favourites"]],
    ["#commute-heading", ["commute", "Commute Planner"]],
    ["#methodology", ["methodology", "Data & methodology"]]
  ]);

  function matches() {
    const query = input.value.trim().toLowerCase();
    if (!query) return [];
    return state.areas.filter(area => area.name.toLowerCase().includes(query)).sort((a, b) =>
      Number(b.name.toLowerCase().startsWith(query)) - Number(a.name.toLowerCase().startsWith(query))
    ).slice(0, 7);
  }

  function selectArea(area) {
    if (state.region && state.region !== area.region) {
      state.region = "";
      document.getElementById("region-select").value = "";
    }
    state.area = area.name;
    state.page = 1;
    updateAreaOptions();
    render();
    input.value = "";
    results.hidden = true;
    input.focus();
  }

  document.addEventListener("urban-atlas-preview-select", event => {
    const area = state.areas.find(item => item.name === event.detail.area);
    if (!area) return;
    selectArea(area);
    if (event.detail.showTrends) location.hash = "trend-heading";
  });

  function showMatches() {
    results.replaceChildren();
    const query = input.value.trim();
    results.hidden = !query;
    if (!query) return;
    const areas = matches();
    for (const area of areas) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = area.name;
      const region = document.createElement("small");
      region.textContent = area.region;
      button.append(region);
      button.addEventListener("click", () => selectArea(area));
      results.append(button);
    }
    if (!areas.length) {
      const empty = document.createElement("p");
      empty.textContent = "No matching rental areas.";
      results.append(empty);
    }
  }

  form.addEventListener("submit", event => {
    event.preventDefault();
    const [first] = matches();
    if (first) selectArea(first);
  });
  input.addEventListener("input", showMatches);
  input.addEventListener("focus", showMatches);
  form.addEventListener("focusout", event => {
    if (!form.contains(event.relatedTarget)) results.hidden = true;
  });
  form.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      input.focus();
      results.hidden = true;
    }
    if (event.key === "ArrowDown" && event.target === input && !results.hidden) {
      const first = results.querySelector("button");
      if (first) {
        event.preventDefault();
        first.focus();
      }
    }
  });

  function updateNavigation(scrollToTop = false) {
    const hash = views.has(location.hash) ? location.hash : "#overview";
    const [view, label] = views.get(hash);
    document.body.dataset.view = view;
    if (view === "overview") title.innerHTML = 'Explore rents across <span class="hero-accent">Victoria</span>';
    else title.textContent = label;
    document.dispatchEvent(new Event("urban-atlas-preview-view"));
    [...nav, document.querySelector(".workspace-foot")].forEach(link => {
      if (link.hash === hash) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
    if (scrollToTop) {
      title.focus({ preventScroll: true });
      requestAnimationFrame(() => window.scrollTo(0, 0));
    }
  }
  window.addEventListener("hashchange", () => updateNavigation(true));
  collapse.addEventListener("click", () => {
    const collapsed = document.body.classList.toggle("sidebar-collapsed");
    collapse.setAttribute("aria-expanded", String(!collapsed));
    collapse.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
    document.dispatchEvent(new Event("urban-atlas-preview-view"));
  });
  updateNavigation();
})();

  document.querySelectorAll("[data-quick-area]").forEach(button => {
    button.addEventListener("click", () => {
      document.dispatchEvent(new CustomEvent("urban-atlas-preview-select",
        { detail: { area: button.dataset.quickArea, showTrends: false } }));
    });
  });

  // Mockup layout: search lives in the hero, nav labels shortened
  const intro = document.querySelector(".intro");
  const search = document.querySelector(".address-search");
  const quick = document.querySelector(".hero-quick");
  if (intro && search) intro.insertBefore(search, quick);
  const labels = { "Overview": "Home", "Neighbourhood Map": "Map", "Rent Trends": "Trends",
    "Area Comparison": "Compare", "Favourites": "Saved", "Commute Planner": "Commute" };
  document.querySelectorAll(".workspace-nav a span").forEach(span => {
    if (labels[span.textContent]) span.textContent = labels[span.textContent];
  });

  // Feedback pill at the end of the top nav, like the mockup
  const navBar = document.querySelector(".workspace-nav");
  if (navBar && !navBar.querySelector(".nav-feedback")) {
    const feedback = document.createElement("a");
    feedback.className = "nav-feedback";
    feedback.href = "#methodology";
    feedback.textContent = "Feedback";
    navBar.append(feedback);
  }
  // Layout picker inside the hero search, like the mockup
  const layoutSelect = document.getElementById("layout-select");
  const searchBox = document.querySelector(".address-search");
  if (layoutSelect && searchBox && !searchBox.querySelector(".hero-layout")) {
    const wrap = document.createElement("span");
    wrap.className = "hero-layout";
    searchBox.insertBefore(wrap, searchBox.querySelector("button"));
    wrap.append(layoutSelect);
  }
