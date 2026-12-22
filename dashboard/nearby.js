"use strict";

(() => {
  const byId = (id) => document.getElementById(id);
  const categories = [
    { key: "coles", label: "Coles", mark: "C" },
    { key: "woolworths", label: "Woolworths / WWS", mark: "W" },
    { key: "aldi", label: "ALDI", mark: "A" },
    { key: "grocers", label: "Other supermarkets", mark: "G" },
    { key: "food", label: "Food shops", mark: "F" },
    { key: "rail", label: "Train stations", mark: "R" },
    { key: "bus", label: "Bus stops", mark: "B" },
    { key: "tram", label: "Tram stops", mark: "T" },
    { key: "education", label: "Education", mark: "E" },
    { key: "medical", label: "Medical", mark: "+" },
    { key: "attractions", label: "Attractions", mark: "V" }
  ];
  const local = {
    map: null, markers: null, rentLayer: null, referenceLayer: null, referenceBounds: null,
    origin: null, radius: 2000, places: [], enabled: new Set(),
    data: null, rentalArea: "", searchId: 0, loadId: 0,
    selected: null, destinationMarker: null, ready: null,
    registry: null, references: [], points: [], areaId: 0, controller: null
  };
  function node(tag, text, className) {
    const result = document.createElement(tag);
    if (text !== undefined) result.textContent = text;
    if (className) result.className = className;
    return result;
  }
  const distance = (metres) => metres < 1000 ? `${metres} m` : `${(metres / 1000).toFixed(1)} km`;
  function mapUrl(destination, mode) {
    const url = new URL("https://www.google.com/maps/dir/");
    url.search = new URLSearchParams({
      api: "1",
      origin: local.origin.lat + "," + local.origin.lon,
      destination: destination.lat + "," + destination.lon,
      travelmode: mode
    }).toString();
    return url.toString();
  }
  function link(text, url, className) {
    const anchor = node("a", text, className);
    anchor.href = url;
    anchor.target = "_blank";
    anchor.rel = "noopener noreferrer";
    return anchor;
  }
  function icon(category) {
    const definition = categories.find(item => item.key === category);
    const mark = definition ? definition.mark : category === "origin" ? "S" : "D";
    const icons = { rail: "train-front", bus: "bus-front", tram: "tram-front", grocers: "shopping-basket", food: "shopping-basket", attractions: "landmark", education: "book-open", medical: "cross", origin: "map-pin", destination: "map-pin" };
    const symbol = icons[category];
    const content = symbol ? '<svg class="ui-icon" aria-hidden="true"><use href="/vendor/lucide/icons.svg#' + symbol + '"></use></svg>' : mark;
    const size = category === "origin" || category === "destination" ? 34 : 26;
    return L.divIcon({
      className: "place-map-marker marker-" + category,
      html: "<span>" + content + "</span>",
      iconSize: [size, size], iconAnchor: [size / 2, size / 2], popupAnchor: [0, -size / 2]
    });
  }
  function groupForCategory(category) {
    if (["coles", "woolworths", "aldi", "grocers"].includes(category)) return "supermarkets";
    if (["rail", "bus", "tram"].includes(category)) return category;
    if (category === "education" || category === "medical") return category;
    return category === "food" ? "food" : "attractions";
  }
  function renderFilters() {
    const chips = [];
    categories.forEach(category => {
      chips.push(chipFor(category));
      if (category.key === "food" || category.key === "tram") {
        const br = node("span", undefined, "map-filter-break");
        chips.push(br);
      }
    });
    byId("map-filters").replaceChildren(...chips);
  }
  function chipFor(category) {
      const successful = local.data && local.data.successful_groups.includes(groupForCategory(category.key));
      const count = successful ? local.data.counts[category.key] : "—";
      const button = node("button", undefined, "map-filter filter-" + category.key);
      button.type = "button";
      button.dataset.category = category.key;
      button.setAttribute("aria-pressed", String(local.enabled.has(category.key)));
      button.setAttribute("aria-label", `Toggle ${category.label} on the map`);
      button.append(node("i", category.mark), node("span", category.label), node("b", String(count)));
      if (local.data && !local.data.complete_groups.includes(groupForCategory(category.key))) button.title = "This category has incomplete results. The count shows places loaded so far.";
      button.addEventListener("click", () => {
        if (local.enabled.has(category.key)) local.enabled.delete(category.key);
        else local.enabled.add(category.key);
        renderFilters();
        renderPlaces();
      });
      return button;
  }
  function visiblePlaces() {
    const query = byId("nearby-name-filter").value.trim().toLocaleLowerCase().replace(/\bwws\b/g, "woolworths");
    return local.places.filter(place => local.enabled.has(place.category) && (!query || [place.name, place.address, place.food_style || ""].join(" ").toLocaleLowerCase().includes(query)));
  }
  function popupFor(place) {
    const popup = node("div", undefined, "place-popup");
    popup.append(node("strong", place.name), node("p", place.category_label || "Public place"));
    if (place.address) popup.append(node("p", place.address));
    const button = node("button", "View details and directions");
    button.type = "button";
    button.addEventListener("click", () => selectPlace(place));
    popup.append(button);
    return popup;
  }
  function renderPlaces() {
    if (!local.map) return;
    const places = visiblePlaces();
    local.markers.clearLayers();
    const visibleMarkers = local.map.getZoom() >= 13 ? places : [];
    const cells = new Set();
    const cellSize = local.map.getZoom() >= 16 ? 20 : 35;
    visibleMarkers.forEach(place => {
      const point = local.map.project([place.lat, place.lon], local.map.getZoom());
      const cell = Math.floor(point.x / cellSize) + ":" + Math.floor(point.y / cellSize);
      if (cells.has(cell)) return;
      cells.add(cell);
      const marker = L.marker([place.lat, place.lon], { icon: icon(place.category), title: place.name });
      marker.bindPopup(popupFor(place));
      marker.on("click", () => selectPlace(place, false));
      marker.addTo(local.markers);
    });
    byId("nearby-total").textContent = local.data ? `${places.length} ${places.length === 1 ? "place" : "places"}` : "Loading…";
    if (document.body.dataset.view === "overview") return;
    const list = byId("nearby-list");
    list.replaceChildren();
    if (!local.data) {
      list.append(node("p", "Loading nearby places from the public map…", "nearby-empty"));
      return;
    }
    if (!places.length) {
      list.append(node("p", !local.enabled.size ? "Choose a category in Map layers to see nearby places." : "No mapped places match these filters. Try increasing the radius, enabling more categories or searching for a specific place.", "nearby-empty"));
      return;
    }
    const priority = { coles: 0, woolworths: 0, aldi: 0, grocers: 1, rail: 2, tram: 3, bus: 4, education: 5, medical: 5, attractions: 6, food: 7 };
    const ordered = [...places].sort((a, b) => priority[a.category] - priority[b.category] || a.distance_m - b.distance_m);
    ordered.slice(0, 80).forEach(place => {
      const item = node("button", undefined, "nearby-place-item");
      item.type = "button";
      item.setAttribute("aria-label", `View ${place.name}`);
      const badge = node("span", categories.find(c => c.key === place.category).mark, "place-list-badge marker-" + place.category);
      const copy = node("span", undefined, "place-list-copy");
      copy.append(node("strong", place.name), node("small", place.category_label + (local.points.length > 1 ? " · " + place.nearby_reference : "")));
      const range = node("span", distance(place.distance_m), "place-list-distance");
      item.append(badge, copy, range);
      item.addEventListener("click", () => selectPlace(place));
      list.append(item);
    });
  }
  function renderRentMarkers() {
    if (!local.rentLayer || !local.registry || document.body.dataset.view !== "map") return;
    local.rentLayer.clearLayers();
    const map = local.map;
    const rents = new Map(state.records.filter(row => sameLayout(row) && row.quarter === state.quarter)
      .map(row => [row.rental_area, row]));
    const origin = local.registry.areas[state.area]?.anchors[0];
    if (!origin) return;
    const candidates = state.areas.filter(area => !state.region || state.region === area.region).flatMap(area => {
      const anchor = local.registry.areas[area.name]?.anchors[0];
      if (!anchor || !map.getBounds().contains([anchor.lat, anchor.lon])) return [];
      return [{ area, anchor, gap: map.distance([origin.lat, origin.lon], [anchor.lat, anchor.lon]) }];
    }).sort((a, b) => a.gap - b.gap);
    const overlay = document.querySelector(".map-overview").getBoundingClientRect();
    const container = map.getContainer().getBoundingClientRect();
    const occupied = [];
    for (const { area, anchor } of candidates) {
      const point = map.latLngToContainerPoint([anchor.lat, anchor.lon]);
      const row = rents.get(area.name);
      const label = available(row?.median_rent) ? money(row.median_rent) : "N/A";
      const width = area.name === state.area ? Math.min(270, Math.max(125, area.name.length * 8 + 64)) : 76;
      const rect = { left: point.x - width / 2, right: point.x + width / 2, top: point.y - 34, bottom: point.y + 5 };
      if (rect.left < 10 || rect.right > container.width - 10 || rect.top < 14 || rect.bottom > container.height - 31) continue;
      if (overlay.width && rect.left < overlay.right - container.left + 8 && rect.top < overlay.bottom - container.top + 6 && rect.bottom > overlay.top - container.top - 6) continue;
      if (occupied.some(box => rect.left < box.right + 10 && rect.right > box.left - 10 && rect.top < box.bottom + 8 && rect.bottom > box.top - 8)) continue;
      if (occupied.length >= 16) break;
      occupied.push(rect);
      const selected = area.name === state.area;
      const pill = node("span", undefined, "rent-pill");
      if (selected) pill.append(node("span", area.name));
      pill.append(node("strong", label));
      const marker = L.marker([anchor.lat, anchor.lon], {
        title: area.name + " · " + label,
        zIndexOffset: selected ? 1800 : 1200,
        icon: L.divIcon({ className: "rent-map-marker" + (selected ? " is-selected" : ""), html: pill, iconSize: [width, 30], iconAnchor: [width / 2, 30], popupAnchor: [0, -29] })
      });
      const card = node("div", undefined, "rent-map-popup");
      card.append(node("h3", area.name), node("p", area.region));
      const fields = node("dl");
      const facts = [["Median weekly rent", label], ["Annual rent change", available(row?.yoy_change_pct) ? percent(row.yoy_change_pct) : "N/A"], ["Property type", layoutDefinition().label], ["Reporting quarter", quarterLabel(state.quarter)]];
      facts.forEach(([title, value]) => fields.append(node("dt", title), node("dd", value)));
      card.append(fields);
      const actions = node("div", undefined, "rent-map-actions");
      for (const [label, showTrends] of [["Explore area", false], ["View rent trends", true]]) {
        const button = node("button", label, "outline-button");
        button.type = "button";
        button.addEventListener("click", () => {
          map.closePopup();
          document.dispatchEvent(new CustomEvent("urban-atlas-preview-select", { detail: { area: area.name, showTrends } }));
        });
        actions.append(button);
      }
      card.append(actions);
      marker.bindPopup(card, { maxWidth: 310 }).addTo(local.rentLayer);
    }
  }
  function straightDistance(place) {
    const metres = local.map.distance([local.origin.lat, local.origin.lon], [place.lat, place.lon]);
    return Math.round(metres);
  }
  function selectPlace(place, centre = true) {
    local.selected = place;
    const panel = byId("map-selection");
    panel.hidden = false;
    panel.replaceChildren();
    const copy = node("div", undefined, "selected-place-copy");
    copy.append(node("span", place.category_label || "Search result", "eyebrow"), node("h4", place.name));
    if (place.address) copy.append(node("p", place.address));
    copy.append(node("p", `${distance(straightDistance(place))} from the starting point (straight line)`));
    if (local.points.length > 1 && place.nearby_reference) copy.append(node("p", `Nearest reference point: ${place.nearby_reference} · ${distance(place.distance_m)} (straight line)`));
    if (place.food_style) copy.append(node("p", `Public food tag: ${place.food_style}`));
    if (place.opening_hours) copy.append(node("p", `Listed opening hours: ${place.opening_hours}. Confirm with the business.`));
    const actions = node("div", undefined, "selected-place-actions");
    actions.append(link("Walking directions", mapUrl(place, "walking"), "place-route-primary"), link("Public transport", mapUrl(place, "transit"), "place-route-secondary"));
    if (place.source_url) actions.append(link("View map record", place.source_url, "place-source-link"));
    const useOrigin = node("button", "Start from here", "place-origin-button");
    useOrigin.type = "button";
    useOrigin.addEventListener("click", () => setOrigin(place));
    actions.append(useOrigin);
    panel.append(copy, actions);
    if (centre) {
      if (local.destinationMarker) local.destinationMarker.remove();
      local.destinationMarker = L.marker([place.lat, place.lon], { icon: icon("destination"), title: place.name }).addTo(local.map).bindPopup(popupFor(place));
      local.map.setView([place.lat, place.lon], 15);
      local.destinationMarker.openPopup();
    }
  }
  function clearPlaces() {
    ++local.loadId;
    if (local.controller) local.controller.abort();
    local.data = null;
    local.places = [];
    local.selected = null;
    if (local.destinationMarker) local.destinationMarker.remove();
    local.destinationMarker = null;
    byId("map-selection").hidden = true;
    renderFilters();
    renderPlaces();
  }
  async function loadNearby() {
    if (!local.points.length) return;
    clearPlaces();
    const loadId = local.loadId;
    const controller = new AbortController();
    local.controller = controller;
    const points = [...local.points];
    const responses = [];
    const failures = [];
    const merged = new Map();
    for (let index = 0; index < points.length; index++) {
      const point = points[index];
      if (loadId !== local.loadId) return;
      byId("nearby-status").textContent = `Loading places within ${distance(local.radius)} of ${point.name} (${index + 1}/${points.length})…`;
      const parameters = new URLSearchParams({
        lat: Number(point.lat).toFixed(6), lon: Number(point.lon).toFixed(6), radius: String(local.radius)
      });
      try {
        const response = await fetch("/api/places/nearby?" + parameters, { signal: controller.signal });
        const payload = await response.json();
        if (loadId !== local.loadId) return;
        if (!response.ok) throw new Error(payload.error || "Nearby places are temporarily unavailable.");
        responses.push(payload);
        payload.places.forEach(place => merged.set(place.id, place));
      } catch (error) {
        if (loadId !== local.loadId || error.name === "AbortError") return;
        failures.push(`${point.name}: ${error.message}`);
      }
      if (loadId !== local.loadId) return;
      // Deduplicate overlapping circles by OSM ID. Distances refer to the nearest
      // active reference, while route links always use the labelled origin.
      local.places = [...merged.values()].map(place => {
        const nearest = points.map(reference => ({
          name: reference.name,
          distance: local.map.distance([reference.lat, reference.lon], [place.lat, place.lon])
        })).sort((a, b) => a.distance - b.distance)[0];
        return { ...place, distance_m: Math.round(nearest.distance), nearby_reference: nearest.name };
      });
      const groups = [...new Set(responses.flatMap(payload => payload.successful_groups))];
      local.data = responses.length ? {
        counts: Object.fromEntries(categories.map(category => [category.key, local.places.filter(place => place.category === category.key).length])),
        successful_groups: groups,
        complete_groups: groups.filter(group => responses.length === points.length && responses.every(payload => payload.successful_groups.includes(group)))
      } : null;
      renderFilters();
      renderPlaces();
    }
    if (loadId !== local.loadId) return;
    if (!responses.length) {
      byId("nearby-status").textContent = failures.join(" ");
      byId("nearby-list").replaceChildren(node("p", "Nearby places could not be loaded. Please try again later.", "nearby-empty"));
      byId("nearby-total").textContent = "Unavailable";
      return;
    }
    const loadedAt = new Date(responses.map(payload => payload.fetched_at).sort()[0]).toLocaleString("en-AU", { dateStyle: "medium", timeStyle: "short" });
    const limited = responses.some(payload => payload.limited_groups.length);
    const warnings = [...new Set([...failures, ...responses.flatMap(payload => payload.warnings)])];
    const summary = `${local.places.length} mapped ${local.places.length === 1 ? "place" : "places"} · ${responses.length}/${points.length} reference points loaded · Data from ${loadedAt}.`;
    const limitNote = limited ? " Some categories reached the result limit. Try a smaller radius." : "";
    byId("nearby-status").textContent = [summary + limitNote, ...warnings].join(" ");
  }
  function showPoints(points) {
    local.points = points.map(point => ({ ...point, lat: Number(point.lat), lon: Number(point.lon) }));
    local.origin = local.points[0];
    local.referenceLayer.clearLayers();
    local.referenceBounds = L.latLngBounds();
    local.points.forEach((point, index) => {
      L.marker([point.lat, point.lon], { icon: icon("origin"), title: `Reference point: ${point.name}`, zIndexOffset: 1000 })
        .addTo(local.referenceLayer).bindPopup(node("strong", point.name + (index === 0 ? " · Current starting point" : " · Select in the reference point menu")));
      const circle = L.circle([point.lat, point.lon], { radius: local.radius, color: "#317cf2", weight: 1, fillOpacity: .08, dashArray: "5 5", interactive: false }).addTo(local.referenceLayer);
      local.referenceBounds.extend(circle.getBounds());
    });
    local.map.fitBounds(local.referenceBounds, { padding: [20, 20], maxZoom: 16, animate: false });
    renderRentMarkers();
    byId("map-origin-name").textContent = `Starting point: ${local.origin.name}`;
    document.dispatchEvent(new CustomEvent("urban-atlas-origin", { detail: local.origin }));
    loadNearby();
  }
  function setOrigin(point) {
    const select = byId("map-area-focus");
    select.querySelector('option[value="custom"]')?.remove();
    const option = node("option", `Custom start: ${point.name}`);
    option.value = "custom";
    select.append(option);
    select.value = "custom";
    byId("map-area-note").textContent = `Showing places near your custom starting point. Select Back to selected area to see places near ${local.rentalArea}.`;
    showPoints([point]);
  }
  function showAreaFocus() {
    const value = byId("map-area-focus").value;
    if (value === "custom") return;
    const mapping = local.registry.areas[local.rentalArea];
    const points = value === "all" ? local.references : [local.references[Number(value)]];
    let note = mapping.kind === "regional_references"
      ? "The map searches around the listed towns or points along the corridor."
      : "The circles show the search radius around each Vicmap reference point.";
    if (local.rentalArea === "Yarra Ranges") note = "The map covers the parts of Yarra Ranges near Yarra Glen, Healesville, Warburton and Belgrave.";
    note += points.length > 1
      ? " Distances use the nearest reference point. Directions start at the first point by default. Choose a different point from the menu."
      : " Directions start from the marked point. Select a location on the map to change it.";
    byId("map-area-note").textContent = note;
    showPoints(points);
  }
  async function locateArea(area) {
    const areaId = ++local.areaId;
    local.rentalArea = area;
    ++local.searchId;
    byId("place-search-button").disabled = false;
    byId("place-search-results").hidden = true;
    byId("nearby-name-filter").value = "";
    byId("address-search-button").disabled = false;
    byId("address-search-results").hidden = true;
    local.origin = null;
    local.points = [];
    clearPlaces();
    if (local.referenceLayer) local.referenceLayer.clearLayers();
    byId("map-origin-name").textContent = `Locating ${area}…`;
    byId("map-rental-context").textContent = `Rental area: ${area}`;
    byId("map-area-focus").disabled = true;
    byId("nearby-status").textContent = "Finding reference points for the selected area…";
    try {
      await ensureMap();
      if (areaId !== local.areaId) return;
      const mapping = local.registry.areas[area];
      if (!mapping) throw new Error("This area has no verified map reference. Rebuild the area location registry.");
      local.references = mapping.anchors;
      const select = byId("map-area-focus");
      select.replaceChildren();
      if (local.references.length > 1) {
        const all = node("option", `All reference points (${local.references.length})`);
        all.value = "all";
        select.append(all);
      }
      local.references.forEach((point, index) => {
        const option = node("option", point.name);
        option.value = String(index);
        select.append(option);
      });
      select.disabled = false;
      byId("map-area-coverage").textContent = `${Object.keys(local.registry.areas).length} / 146 rental areas mapped`;
      local.map.invalidateSize();
      showAreaFocus();
    } catch (error) {
      if (areaId !== local.areaId) return;
      byId("map-origin-name").textContent = `Could not locate ${area}`;
      byId("nearby-status").textContent = error.message;
      byId("nearby-total").textContent = "Unavailable";
      byId("nearby-list").replaceChildren(node("p", error.message, "nearby-empty"));
    }
  }
  async function searchPlaces(query, purpose) {
    const searchId = ++local.searchId;
    const results = byId("place-search-results");
    results.hidden = false;
    results.replaceChildren(node("p", "Searching for places in Victoria…"));
    byId("place-search-button").disabled = true;
    try {
      const response = await fetch("/api/places/search?" + new URLSearchParams({ q: query }));
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Place search is temporarily unavailable.");
      if (searchId !== local.searchId) return;
      results.replaceChildren();
      if (!payload.results.length) {
        results.append(node("p", "No matching places. Try a specific shop or station name, or choose a point on the map."));
      }
      payload.results.forEach(place => {
        const button = node("button", undefined, "place-search-result");
        button.type = "button";
        button.append(node("strong", place.name), node("small", [place.osm_value, place.address].filter(Boolean).join(" · ")));
        button.addEventListener("click", () => {
          results.hidden = true;
          if (purpose === "origin") setOrigin(place);
          else selectPlace(place);
        });
        results.append(button);
      });
    } catch (error) {
      if (searchId === local.searchId) results.replaceChildren(node("p", error.message));
    } finally {
      if (searchId === local.searchId) byId("place-search-button").disabled = false;
    }
  }

  function syncAreaToPoint(lat, lon) {
    // Keep the whole page in sync: switch the selected rental area to the
    // nearest one, so metrics, summary and trends follow the map.
    let nearest = null;
    let nearestGap = Infinity;
    for (const area of state.areas) {
      const anchor = local.registry.areas[area.name]?.anchors[0];
      if (!anchor) continue;
      const gap = local.map.distance([lat, lon], [anchor.lat, anchor.lon]);
      if (gap < nearestGap) { nearestGap = gap; nearest = area.name; }
    }
    if (nearest && nearest !== state.area) {
      local.rentalArea = nearest;
      byId("map-rental-context").textContent = `Rental area: ${nearest}`;
      document.dispatchEvent(new CustomEvent("urban-atlas-preview-select", { detail: { area: nearest, showTrends: false } }));
    }
  }
  async function ensureMap() {
    if (local.ready) return local.ready;
    local.ready = (async () => {
      if (typeof L === "undefined") throw new Error("Could not load the map. Refresh the page to try again.");
      const [response, registryResponse] = await Promise.all([fetch("/api/places/config"), fetch("/api/areas")]);
      if (!response.ok || !registryResponse.ok) throw new Error("Map settings are unavailable. Restart the local dashboard.");
      const config = await response.json();
      local.registry = await registryResponse.json();
      local.map = L.map("neighbourhood-map", {
        scrollWheelZoom: false, zoomSnap: 0.5,
        attributionControl: true, minZoom: 7,
        maxBounds: [[-39.2, 140.8], [-33.7, 150.2]], maxBoundsViscosity: 1.0
      })
        .setView([-37, 145], 7);
      local.map.zoomControl.setPosition("bottomright");
      // Trackpad: two-finger swipe pans the map; pinch (ctrl+wheel) zooms.
      local.map.getContainer().addEventListener("wheel", (event) => {
        event.preventDefault();
        if (event.ctrlKey) {
          const point = local.map.mouseEventToContainerPoint(event);
          const zoom = local.map.getZoom() + (event.deltaY < 0 ? 0.5 : -0.5);
          local.map.setZoomAround(point, zoom);
        } else {
          local.map.panBy([event.deltaX, event.deltaY], { animate: false });
        }
      }, { passive: false });
      L.tileLayer(config.tile_url, {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
      }).addTo(local.map);
      local.markers = L.layerGroup().addTo(local.map);
      local.rentLayer = L.layerGroup().addTo(local.map);
      local.referenceLayer = L.layerGroup().addTo(local.map);
      local.map.on("moveend", renderRentMarkers);
      local.map.on("zoomend", renderPlaces);
      let clickTimer = null;
      local.map.on("dblclick", () => { if (clickTimer) { clearTimeout(clickTimer); clickTimer = null; } });
      local.map.on("click", (event) => {
        if (clickTimer) clearTimeout(clickTimer);
        clickTimer = setTimeout(() => { clickTimer = null; showPointPopup(event); }, 260);
      });
      function showPointPopup(event) {
        const popup = node("div", undefined, "place-popup");
        popup.append(node("strong", "Selected map point"));
        const button = node("button", "Start here and find nearby places");
        button.type = "button";
        button.addEventListener("click", () => {
          button.disabled = true;
          button.textContent = "Loading nearby places…";
          local.map.closePopup();
          setOrigin({ name: "Selected map point", lat: event.latlng.lat, lon: event.latlng.lng });
          syncAreaToPoint(event.latlng.lat, event.latlng.lng);
        });
        popup.append(button);
        L.popup().setLatLng(event.latlng).setContent(popup).openOn(local.map);
      }
    })().catch(error => { local.ready = null; throw error; });
    return local.ready;
  }
  document.addEventListener("urban-atlas-area-change", (event) => {
    const area = event.detail.area;
    if (document.body.dataset.view !== "map" || local.rentalArea === area) return;
    locateArea(area);
  });
  document.addEventListener("urban-atlas-area-reset", (event) => locateArea(event.detail.area));
  document.addEventListener("urban-atlas-preview-rents", renderRentMarkers);
  document.addEventListener("urban-atlas-preview-view", () => {
    if (document.body.dataset.view !== "map") return;
    if (state.records.length && local.rentalArea !== state.area) {
      locateArea(state.area);
      return;
    }
    requestAnimationFrame(() => {
      if (local.map && local.map.getContainer().clientWidth) {
        local.map.invalidateSize({ pan: false });
        renderRentMarkers();
        renderPlaces();
      }
    });
  });

  async function searchAddress() {
    const query = byId("address-query").value.trim();
    const results = byId("address-search-results");
    if (!query) { byId("address-query").focus(); return; }
    try { await ensureMap(); }
    catch (error) {
      results.hidden = false;
      results.replaceChildren(node("p", error.message));
      return;
    }
    const searchId = ++local.searchId;
    results.hidden = false;
    results.replaceChildren(node("p", "Searching for that address…"));
    byId("address-search-button").disabled = true;
    try {
      const response = await fetch("/api/places/search?" + new URLSearchParams({ q: query }));
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || "Address search is temporarily unavailable.");
      if (searchId !== local.searchId) return;
      results.replaceChildren();
      const areaMatches = state.areas.filter(area =>
        area.name.toLocaleLowerCase().includes(query.toLocaleLowerCase())).slice(0, 5);
      areaMatches.forEach(area => {
        const button = node("button", undefined, "place-search-result");
        button.type = "button";
        button.append(node("strong", area.name), node("small", "Rental area · " + area.region));
        button.addEventListener("click", () => {
          results.hidden = true;
          document.dispatchEvent(new CustomEvent("urban-atlas-preview-select", { detail: { area: area.name, showTrends: false } }));
        });
        results.append(button);
      });
      if (!payload.results.length && !areaMatches.length) {
        results.append(node("p", "No matching area or address. Try adding the suburb, e.g. “100 Swanston St Melbourne”."));
      }
      payload.results.forEach(place => {
        const button = node("button", undefined, "place-search-result");
        button.type = "button";
        button.append(node("strong", place.name), node("small", [place.osm_value, place.address].filter(Boolean).join(" · ")));
        button.addEventListener("click", () => {
          results.hidden = true;
          setOrigin(place);
          syncAreaToPoint(place.lat, place.lon);
          local.map.setView([place.lat, place.lon], Math.max(local.map.getZoom(), 16));
        });
        results.append(button);
      });
    } catch (error) {
      if (searchId === local.searchId) results.replaceChildren(node("p", error.message));
    } finally {
      if (searchId === local.searchId) byId("address-search-button").disabled = false;
    }
  }
  byId("address-search-button").addEventListener("click", searchAddress);
  byId("address-query").addEventListener("keydown", (event) => {
    if (event.key === "Enter") searchAddress();
  });
  byId("place-search-button").addEventListener("click", () => searchPlaces(byId("place-query").value.trim(), byId("place-purpose").value));
  byId("place-query").addEventListener("keydown", (event) => {
    if (event.key === "Enter") searchPlaces(event.target.value.trim(), byId("place-purpose").value);
  });
  byId("map-area-locate").addEventListener("click", () => {
    locateArea(local.rentalArea);
  });
  byId("map-area-focus").addEventListener("change", showAreaFocus);
  byId("nearby-radius").addEventListener("change", (event) => {
    local.radius = Number(event.target.value);
    if (local.points.length) showPoints(local.points);
  });
  byId("nearby-name-filter").addEventListener("input", renderPlaces);
  byId("map-return-origin").addEventListener("click", () => {
    if (local.referenceBounds && local.points.length) local.map.fitBounds(local.referenceBounds, { padding: [20, 20] });
  });
  byId("map-use-centre").addEventListener("click", () => {
    if (!local.map) return;
    const centre = local.map.getCenter();
    setOrigin({ name: "Map centre", lat: centre.lat, lon: centre.lng });
  });
  document.querySelectorAll("[data-landmark]").forEach(button => {
    button.addEventListener("click", () => {
      byId("place-query").value = button.dataset.landmark;
      byId("place-purpose").value = "destination";
      searchPlaces(button.dataset.landmark, "destination");
      byId("place-search-results").scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  });
})();
