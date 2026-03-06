/* Plan Your Race — frontend logic */

let map = null;
let elevationChart = null;
let lastAnalysis = null;
let highlightLayer = null;
let windLayer = null;
let baseRouteLayer = null;
let activeStepEl = null;
let routePoints = [];
let _planKeyHandler = null;

// File picker label
document.getElementById('gpx-file').addEventListener('change', (e) => {
  const name = e.target.files[0]?.name || '';
  document.getElementById('gpx-filename').textContent = name;
  if (name) {
    document.getElementById('route-url').value = '';
  }
});

// Back button
document.getElementById('back-btn').addEventListener('click', () => {
  document.getElementById('results-section').classList.add('hidden');
  document.getElementById('input-section').classList.remove('hidden');
});

// --- BikeReg category loading ---
const bikeregInput = document.getElementById('bikereg-url');
const loadCatBtn = document.getElementById('load-categories-btn');
const catWrap = document.getElementById('bikereg-category-wrap');
const catSelect = document.getElementById('bikereg-category');
const catError = document.getElementById('bikereg-category-error');

bikeregInput.addEventListener('input', () => {
  const val = bikeregInput.value.trim();
  if (val && val.includes('bikereg')) {
    loadCatBtn.classList.remove('hidden');
  } else {
    loadCatBtn.classList.add('hidden');
    catWrap.classList.add('hidden');
    catError.classList.add('hidden');
  }
});

loadCatBtn.addEventListener('click', async () => {
  const url = bikeregInput.value.trim();
  if (!url) return;

  loadCatBtn.disabled = true;
  loadCatBtn.textContent = 'Loading...';
  catError.classList.add('hidden');
  catWrap.classList.add('hidden');

  const body = new FormData();
  body.append('bikereg_url', url);

  try {
    const resp = await fetch('/api/bikereg/categories', { method: 'POST', body });
    const data = await resp.json();

    if (!resp.ok || data.error) {
      throw new Error(data.error || 'Failed to load categories');
    }

    const cats = data.categories || [];
    if (!cats.length) {
      throw new Error('No categories found for this event.');
    }

    catSelect.innerHTML = '<option value="">Select your category...</option>';
    cats.forEach(c => {
      const opt = document.createElement('option');
      opt.value = c.id;
      opt.textContent = `${c.name} (${c.entry_count} entries)`;
      catSelect.appendChild(opt);
    });

    catWrap.classList.remove('hidden');
  } catch (err) {
    catError.textContent = err.message;
    catError.classList.remove('hidden');
  } finally {
    loadCatBtn.disabled = false;
    loadCatBtn.textContent = 'Load categories';
  }
});

// Form submit
document.getElementById('analyze-form').addEventListener('submit', async (e) => {
  e.preventDefault();

  const form = e.target;
  const submitBtn = document.getElementById('submit-btn');
  const loading = document.getElementById('loading');
  const errorDiv = document.getElementById('error-msg');

  errorDiv.classList.add('hidden');
  submitBtn.disabled = true;
  loading.classList.remove('hidden');

  const formData = new FormData(form);

  try {
    const resp = await fetch('/api/analyze', { method: 'POST', body: formData });
    const data = await resp.json();

    if (!resp.ok) {
      throw new Error(data.error || 'Analysis failed');
    }

    renderResults(data);
  } catch (err) {
    errorDiv.classList.remove('hidden');
    errorDiv.querySelector('div').textContent = err.message;
  } finally {
    submitBtn.disabled = false;
    loading.classList.add('hidden');
  }
});

function renderResults(data) {
  lastAnalysis = data;
  routePoints = data.route.points || [];
  document.getElementById('input-section').classList.add('hidden');
  document.getElementById('results-section').classList.remove('hidden');

  renderRouteStats(data);
  renderMap(data);
  renderElevation(data);
  renderClimbs(data);
  renderWeather(data);
  renderTactics(data);
  syncPlanHeight();
  window.addEventListener('resize', syncPlanHeight);
}

function syncPlanHeight() {
  const left = document.querySelector('#map-plan-row > :first-child');
  const right = document.getElementById('race-plan-col');
  if (!left || !right) return;
  if (window.innerWidth < 1024) {
    right.style.height = '';
    return;
  }
  right.style.height = left.offsetHeight + 'px';
}

/* ---- Route stats ---- */
function renderRouteStats(data) {
  const route = data.route;
  const laps = data.laps || 1;
  const distMi = (route.total_distance_km * 0.621371).toFixed(1);
  const gainFt = Math.round(route.total_elevation_gain_m * 3.28084);
  const climbs = route.climbs?.length || 0;

  let distLabel, gainLabel;
  if (laps > 1) {
    const totalMi = (distMi * laps).toFixed(1);
    const totalGain = gainFt * laps;
    distLabel = `${distMi} mi/lap &times; ${laps} = ${totalMi} mi`;
    gainLabel = `${gainFt} ft/lap &times; ${laps} = ${totalGain.toLocaleString()} ft`;
  } else {
    distLabel = `${distMi} mi`;
    gainLabel = `${gainFt.toLocaleString()} ft`;
  }

  const stats = [
    { label: 'Distance', value: distLabel },
    { label: 'Elevation Gain', value: gainLabel },
    { label: 'Climbs', value: climbs },
    { label: 'Laps', value: laps },
  ];

  document.getElementById('route-stats').innerHTML = stats.map(s =>
    `<div class="bg-base-800/60 rounded-md p-3">
      <div class="text-xs text-base-400 mb-1">${s.label}</div>
      <div class="text-sm font-semibold text-base-100">${s.value}</div>
    </div>`
  ).join('');
}

/* ---- Map ---- */
function renderMap(data) {
  if (map) { map.remove(); map = null; }

  map = L.map('map', { zoomControl: true, attributionControl: false });
  L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
    maxZoom: 19,
  }).addTo(map);

  baseRouteLayer = L.layerGroup().addTo(map);
  windLayer = L.layerGroup();
  highlightLayer = L.layerGroup().addTo(map);

  const points = data.route.points;
  if (!points.length) return;

  const coords = points.map(p => [p.lat, p.lon]);

  // Neutral route line
  L.polyline(coords, { color: '#7b8298', weight: 3, opacity: 0.5 }).addTo(baseRouteLayer);

  // Wind-colored layer (toggled) — muted earth tones
  const segments = data.wind_analysis?.segments;
  const hasWind = segments && segments.length > 0;

  if (hasWind) {
    let currentType = null;
    let currentCoords = [];
    const colors = {
      tailwind: '#8a9a72',
      headwind: '#b07058',
      crosswind: '#bfa67a',
      quartering_tailwind: '#7a8e65',
      quartering_headwind: '#7e8d9a',
    };

    for (let i = 0; i < segments.length; i++) {
      const seg = segments[i];
      const wt = seg.wind_type;
      if (wt !== currentType) {
        if (currentCoords.length > 1) {
          L.polyline(currentCoords, { color: colors[currentType] || '#5c637d', weight: 5, opacity: 0.85 }).addTo(windLayer);
        }
        currentType = wt;
        currentCoords = currentCoords.length > 0 ? [currentCoords[currentCoords.length - 1]] : [];
      }
      currentCoords.push([seg.lat, seg.lon]);
    }
    if (currentCoords.length > 1) {
      L.polyline(currentCoords, { color: colors[currentType] || '#5c637d', weight: 5, opacity: 0.85 }).addTo(windLayer);
    }

    (data.wind_analysis?.notable_zones || []).forEach(z => {
      const c = z.type === 'crosswind' ? '#bfa67a' : '#b07058';
      L.circleMarker([z.start_lat, z.start_lon], {
        radius: 5, color: c, fillColor: c, fillOpacity: 0.7, weight: 0
      }).bindPopup(
        `<b>${z.type.charAt(0).toUpperCase() + z.type.slice(1)}</b><br>${z.length_km} km stretch`
      ).addTo(windLayer);
    });

    const toggleWrap = document.getElementById('wind-toggle-wrap');
    toggleWrap.classList.remove('hidden');
    toggleWrap.classList.add('flex');

    const toggle = document.getElementById('wind-toggle');
    const legend = document.getElementById('wind-legend');
    toggle.checked = false;

    toggle.onchange = () => {
      if (toggle.checked) {
        windLayer.addTo(map);
        highlightLayer.bringToFront();
        legend.style.display = 'flex';
      } else {
        map.removeLayer(windLayer);
        legend.style.display = 'none';
      }
    };
  } else {
    document.getElementById('wind-toggle-wrap').classList.add('hidden');
    document.getElementById('wind-toggle-wrap').classList.remove('flex');
    document.getElementById('wind-legend').classList.add('hidden');
    document.getElementById('wind-legend').classList.remove('flex');
  }

  // Climb markers — muted sand
  (data.route.climbs || []).forEach(c => {
    const pt = points[c.start_index];
    if (pt) {
      L.circleMarker([pt.lat, pt.lon], {
        radius: 6, color: '#bfa67a', fillColor: '#bfa67a', fillOpacity: 0.8, weight: 0
      }).bindPopup(
        `<b>Climb</b><br>${c.avg_gradient}% avg, ${c.length_km} km<br>${Math.round(c.elevation_gain_m * 3.28084)} ft gain`
      ).addTo(baseRouteLayer);
    }
  });

  // Start/finish markers
  const start = points[0];
  const end = points[points.length - 1];
  L.circleMarker([start.lat, start.lon], {
    radius: 7, color: '#8a9a72', fillColor: '#8a9a72', fillOpacity: 1, weight: 2
  }).bindPopup('Start').addTo(baseRouteLayer);
  L.circleMarker([end.lat, end.lon], {
    radius: 7, color: '#b07058', fillColor: '#b07058', fillOpacity: 1, weight: 2
  }).bindPopup('Finish').addTo(baseRouteLayer);

  const bounds = points.map(p => [p.lat, p.lon]);
  map.fitBounds(bounds, { padding: [30, 30] });
}

/* ---- Elevation chart ---- */
function renderElevation(data) {
  if (elevationChart) { elevationChart.destroy(); elevationChart = null; }

  const points = data.route.points;

  const step = Math.max(1, Math.floor(points.length / 300));
  const labels = [];
  const elevData = [];

  for (let i = 0; i < points.length; i += step) {
    const mi = (points[i].distance_from_start / 1000 * 0.621371).toFixed(1);
    labels.push(mi);
    elevData.push(Math.round(points[i].elevation * 3.28084));
  }

  const ctx = document.getElementById('elevation-chart').getContext('2d');
  elevationChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels,
      datasets: [{
        data: elevData,
        fill: true,
        backgroundColor: 'rgba(191, 166, 122, 0.15)',
        borderColor: 'rgba(191, 166, 122, 0.5)',
        borderWidth: 1.5,
        pointRadius: 0,
        tension: 0.3,
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: '#1c2236',
          titleColor: '#c8ccd6',
          bodyColor: '#c8ccd6',
          borderColor: '#2a3148',
          borderWidth: 1,
          callbacks: {
            title: (items) => `Mile ${items[0].label}`,
            label: (item) => `${item.raw.toLocaleString()} ft`,
          }
        }
      },
      scales: {
        x: {
          title: { display: true, text: 'Miles', color: '#7b8298', font: { size: 11 } },
          ticks: { color: '#5c637d', font: { size: 10 }, maxTicksLimit: 12 },
          grid: { color: 'rgba(123, 130, 152, 0.08)' },
        },
        y: {
          title: { display: true, text: 'Elevation (ft)', color: '#7b8298', font: { size: 11 } },
          ticks: { color: '#5c637d', font: { size: 10 } },
          grid: { color: 'rgba(123, 130, 152, 0.08)' },
        }
      }
    }
  });
}

/* ---- Climbs ---- */
function renderClimbs(data) {
  const card = document.getElementById('climbs-card');
  const content = document.getElementById('climbs-content');
  const toggle = document.getElementById('climbs-toggle');
  const countEl = document.getElementById('climbs-count');
  const climbs = data.route.climbs || [];

  if (!climbs.length) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');
  countEl.textContent = `${climbs.length} climb${climbs.length !== 1 ? 's' : ''} detected`;

  const sorted = [...climbs].sort((a, b) => b.elevation_gain_m - a.elevation_gain_m);
  const INITIAL = 5;
  let expanded = false;

  function renderList(items) {
    return items.map(c => {
      const mi = (c.start_distance_km * 0.621371).toFixed(1);
      const lenMi = (c.length_km * 0.621371).toFixed(2);
      const gainFt = Math.round(c.elevation_gain_m * 3.28084);
      return `
        <div class="flex items-center justify-between py-2 px-3 rounded-md bg-base-800/50 text-sm">
          <div>
            <span class="font-medium text-base-100">Mile ${mi}</span>
            <span class="text-base-400 ml-2">${lenMi} mi, ${c.avg_gradient}% avg</span>
          </div>
          <span class="text-sand-400 font-semibold text-xs">${gainFt} ft</span>
        </div>`;
    }).join('');
  }

  content.innerHTML = '<div class="space-y-1.5">' + renderList(sorted.slice(0, INITIAL)) + '</div>';

  if (sorted.length > INITIAL) {
    toggle.classList.remove('hidden');
    toggle.textContent = `Show all ${sorted.length} climbs`;

    toggle.onclick = () => {
      expanded = !expanded;
      if (expanded) {
        content.innerHTML = '<div class="space-y-1.5">' + renderList(sorted) + '</div>';
        toggle.textContent = 'Show fewer';
      } else {
        content.innerHTML = '<div class="space-y-1.5">' + renderList(sorted.slice(0, INITIAL)) + '</div>';
        toggle.textContent = `Show all ${sorted.length} climbs`;
      }
    };
  } else {
    toggle.classList.add('hidden');
  }
}

/* ---- Weather ---- */
function renderWeather(data) {
  const card = document.getElementById('weather-card');
  const content = document.getElementById('weather-content');

  if (!data.wind_data) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');

  const wd = data.wind_data;
  const raceTime = parseInt(document.getElementById('race-time').value.split(':')[0]) || 9;

  const relevantHours = wd.hours.filter(h => h.hour >= raceTime - 1 && h.hour <= raceTime + 4);

  let html = '<div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-3">';
  relevantHours.forEach(h => {
    const timeStr = h.hour === 0 ? '12 AM' : h.hour < 12 ? `${h.hour} AM` : h.hour === 12 ? '12 PM' : `${h.hour - 12} PM`;
    const arrow = windArrow(h.wind_direction_deg);
    html += `
      <div class="bg-base-800/50 rounded-md p-3 text-center">
        <div class="text-xs text-base-400 mb-2">${timeStr}</div>
        <div class="text-2xl mb-1 text-base-200" title="Wind from ${Math.round(h.wind_direction_deg)}°">${arrow}</div>
        <div class="text-sm font-semibold text-base-100">${Math.round(h.wind_speed_mph)} mph</div>
        <div class="text-xs text-base-400">gusts ${Math.round(h.wind_gusts_mph)}</div>
        <div class="text-xs text-base-400 mt-1">${Math.round(h.temperature_f)}°F</div>
      </div>`;
  });
  html += '</div>';

  if (data.wind_analysis?.exposure_pct) {
    const pct = data.wind_analysis.exposure_pct;
    html += `<div class="mt-4 flex flex-wrap gap-3 text-xs">
      <span class="px-2 py-1 rounded-md bg-clay-600/15 text-clay-300">${pct.headwind}% headwind</span>
      <span class="px-2 py-1 rounded-md bg-sand-600/15 text-sand-300">${pct.crosswind}% crosswind</span>
      <span class="px-2 py-1 rounded-md bg-sage-600/15 text-sage-300">${pct.tailwind}% tailwind</span>
    </div>`;
  }

  content.innerHTML = html;
}

function windArrow(deg) {
  const going = (deg + 180) % 360;
  const arrows = ['↑','↗','→','↘','↓','↙','←','↖'];
  const idx = Math.round(going / 45) % 8;
  return arrows[idx];
}


/* ---- Mile lookup & map highlighting ---- */

function parseMileRange(milesStr) {
  if (!milesStr) return null;
  const cleaned = milesStr.replace(/laps?\s*[\d–\-]+,?\s*/i, '').replace(/mi\s*/i, '');
  const parts = cleaned.split(/[–\-]/);
  const start = parseFloat(parts[0]);
  const end = parts.length > 1 ? parseFloat(parts[1]) : start;
  if (isNaN(start)) return null;
  return { start, end: isNaN(end) ? start : end };
}

function getPointsInMileRange(startMi, endMi) {
  const startM = startMi / 0.621371 * 1000;
  const endM = endMi / 0.621371 * 1000;
  const pts = [];
  for (const p of routePoints) {
    if (p.distance_from_start >= startM && p.distance_from_start <= endM) {
      pts.push(p);
    }
  }
  if (pts.length < 2) {
    let closest = null;
    let closestDist = Infinity;
    for (let i = 0; i < routePoints.length; i++) {
      const d = Math.abs(routePoints[i].distance_from_start - startM);
      if (d < closestDist) { closestDist = d; closest = i; }
    }
    if (closest !== null) {
      const lo = Math.max(0, closest - 5);
      const hi = Math.min(routePoints.length - 1, closest + 5);
      return routePoints.slice(lo, hi + 1);
    }
  }
  return pts;
}

function highlightMileRange(startMi, endMi) {
  if (!highlightLayer || !map) return;
  highlightLayer.clearLayers();

  const pts = getPointsInMileRange(startMi, endMi);
  if (!pts.length) return;

  const coords = pts.map(p => [p.lat, p.lon]);

  // Glow
  L.polyline(coords, {
    color: '#d4c09e', weight: 10, opacity: 0.15,
  }).addTo(highlightLayer);

  // Main highlight — warm sand
  L.polyline(coords, {
    color: '#d4c09e', weight: 5, opacity: 0.85,
  }).addTo(highlightLayer);

  L.circleMarker(coords[0], {
    radius: 7, color: '#d4c09e', fillColor: '#d4c09e', fillOpacity: 1, weight: 2,
  }).addTo(highlightLayer);

  if (coords.length > 2) {
    L.circleMarker(coords[coords.length - 1], {
      radius: 5, color: '#d4c09e', fillColor: '#d4c09e', fillOpacity: 0.6, weight: 1,
    }).addTo(highlightLayer);
  }

  const bounds = L.latLngBounds(coords);
  map.fitBounds(bounds, { padding: [50, 50], maxZoom: 15, animate: true, duration: 0.4 });
}

function clearHighlight() {
  if (highlightLayer) highlightLayer.clearLayers();
}

/* ---- Tactics ---- */
function renderTactics(data) {
  const summaryEl = document.getElementById('tactics-summary');
  const planEl = document.getElementById('tactics-plan');
  const detailWrap = document.getElementById('tactics-detailed-wrap');
  const detailToggle = document.getElementById('tactics-detail-toggle');
  const detailEl = document.getElementById('tactics-detailed');

  const tactics = data.tactics;

  if (typeof tactics === 'string') {
    summaryEl.textContent = '';
    planEl.innerHTML = `<div class="text-sm text-base-200">${markdownToHtml(tactics)}</div>`;
    detailWrap.classList.add('hidden');
    return;
  }

  if (!tactics || (!tactics.plan?.length && !tactics.summary && !tactics.detailed)) {
    planEl.innerHTML = '<p class="text-base-400">No tactical analysis available.</p>';
    return;
  }

  document.getElementById('print-cue-btn').classList.remove('hidden');

  summaryEl.textContent = tactics.summary || '';

  // Earthy accent chips on dark UI
  const actionStyle = {
    conserve:    { border: 'border-base-600/40', chip: 'bg-base-700/60 text-base-300', label: 'Conserve' },
    position:    { border: 'border-sand-500/40',  chip: 'bg-sand-600/15 text-sand-400', label: 'Position' },
    opportunity: { border: 'border-sage-500/40',  chip: 'bg-sage-600/15 text-sage-400', label: 'Opportunity' },
    recover:     { border: 'border-base-600/40', chip: 'bg-base-700/60 text-base-300', label: 'Recover' },
  };

  if (tactics.plan && tactics.plan.length) {
    planEl.innerHTML = tactics.plan.map((step, i) => {
      const s = actionStyle[step.action] || actionStyle.conserve;
      const range = parseMileRange(step.miles);
      const startMi = range ? range.start : '';
      const endMi = range ? range.end : '';
      const watchTeams = step.watch && step.watch.length ? step.watch : [];
      const watchHtml = watchTeams.length
        ? `<div class="flex flex-wrap gap-1.5 mt-1.5">${watchTeams.map(t =>
            `<span class="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-clay-600/10 text-clay-300 border border-clay-500/20">
              <svg class="w-2.5 h-2.5 opacity-60" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
              ${t}</span>`
          ).join('')}</div>`
        : '';
      return `
        <div class="plan-step border-l-2 ${s.border} pl-4 py-2" data-step="${i}" data-start-mi="${startMi}" data-end-mi="${endMi}">
          <div class="flex items-center gap-2 mb-1">
            <span class="text-[11px] font-medium px-2 py-0.5 rounded-md ${s.chip}">${s.label}</span>
            <span class="text-xs text-base-400">${step.miles}</span>
          </div>
          <div class="text-sm text-base-200">${step.detail}</div>
          ${watchHtml}
        </div>`;
    }).join('');

    const allSteps = Array.from(planEl.querySelectorAll('.plan-step'));

    function selectStep(el) {
      if (activeStepEl) activeStepEl.classList.remove('active');
      el.classList.add('active');
      activeStepEl = el;
      el.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
      const s = parseFloat(el.dataset.startMi);
      const e = parseFloat(el.dataset.endMi);
      if (!isNaN(s)) highlightMileRange(s, e);
    }

    function deselectStep() {
      if (activeStepEl) activeStepEl.classList.remove('active');
      activeStepEl = null;
      clearHighlight();
      if (routePoints.length) {
        const allCoords = routePoints.map(p => [p.lat, p.lon]);
        map.fitBounds(allCoords, { padding: [30, 30], animate: true, duration: 0.4 });
      }
    }

    allSteps.forEach(el => {
      const startMi = parseFloat(el.dataset.startMi);
      const endMi = parseFloat(el.dataset.endMi);
      if (isNaN(startMi)) return;

      el.addEventListener('mouseenter', () => {
        if (!activeStepEl) highlightMileRange(startMi, endMi);
      });

      el.addEventListener('mouseleave', () => {
        if (!activeStepEl) {
          clearHighlight();
          if (routePoints.length) {
            const allCoords = routePoints.map(p => [p.lat, p.lon]);
            map.fitBounds(allCoords, { padding: [30, 30], animate: true, duration: 0.4 });
          }
        }
      });

      el.addEventListener('click', () => {
        if (activeStepEl === el) {
          deselectStep();
        } else {
          selectStep(el);
        }
      });
    });

    if (_planKeyHandler) document.removeEventListener('keydown', _planKeyHandler);
    function handlePlanKeyboard(e) {
      if (!activeStepEl) return;
      const idx = allSteps.indexOf(activeStepEl);
      if (e.key === 'ArrowDown' || e.key === 'j') {
        e.preventDefault();
        const next = allSteps[idx + 1];
        if (next) selectStep(next);
      } else if (e.key === 'ArrowUp' || e.key === 'k') {
        e.preventDefault();
        const prev = allSteps[idx - 1];
        if (prev) selectStep(prev);
      } else if (e.key === 'Escape') {
        e.preventDefault();
        deselectStep();
      }
    }
    _planKeyHandler = handlePlanKeyboard;
    document.addEventListener('keydown', _planKeyHandler);
  } else {
    planEl.innerHTML = '';
  }

  if (tactics.detailed) {
    detailWrap.classList.remove('hidden');
    detailEl.innerHTML = markdownToHtml(tactics.detailed);
    detailEl.classList.add('hidden');

    let expanded = false;
    detailToggle.onclick = () => {
      expanded = !expanded;
      detailEl.classList.toggle('hidden', !expanded);
      detailToggle.textContent = expanded ? 'Hide full analysis' : 'Show full analysis';
    };
  } else {
    detailWrap.classList.add('hidden');
  }
}

function markdownToHtml(md) {
  let html = md
    .replace(/^### (.+)$/gm, '<h4 class="text-base font-semibold mt-5 mb-2 text-base-50">$1</h4>')
    .replace(/^## (.+)$/gm, '<h3 class="text-lg font-semibold mt-6 mb-2 text-base-50">$1</h3>')
    .replace(/\*\*(.+?)\*\*/g, '<strong class="text-base-50">$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/^- (.+)$/gm, '<li class="ml-4 list-disc">$1</li>')
    .replace(/^(\d+)\. (.+)$/gm, '<li class="ml-4 list-decimal">$2</li>')
    .replace(/\n\n/g, '</p><p class="mb-3">')
    .replace(/\n/g, '<br>');
  return `<p class="mb-3">${html}</p>`;
}

/* ---- Printable Top Tube Cue Sheet ---- */
document.getElementById('print-cue-btn').addEventListener('click', () => {
  if (!lastAnalysis) return;
  openCueSheet(lastAnalysis);
});

function openCueSheet(data) {
  const route = data.route;
  const tactics = data.tactics;
  const laps = data.laps || 1;
  const wind = data.wind_analysis;
  const climbs = route.climbs || [];

  const distMi = (route.total_distance_km * 0.621371).toFixed(1);
  const totalMi = laps > 1 ? (distMi * laps).toFixed(1) : distMi;
  const gainFt = Math.round(route.total_elevation_gain_m * 3.28084);

  const pts = route.points;
  const sparkStep = Math.max(1, Math.floor(pts.length / 40));
  const sparkPoints = [];
  let minEle = Infinity, maxEle = -Infinity;
  for (let i = 0; i < pts.length; i += sparkStep) {
    const e = pts[i].elevation * 3.28084;
    minEle = Math.min(minEle, e);
    maxEle = Math.max(maxEle, e);
    sparkPoints.push({ dist: pts[i].distance_from_start / 1000 * 0.621371, ele: e });
  }
  const eleRange = maxEle - minEle || 1;

  const cueItems = [];

  if (tactics && tactics.plan) {
    tactics.plan.forEach(step => {
      const symbols = { conserve: '\u25CB', position: '\u25B2', opportunity: '\u2605', recover: '\u25CB' };
      const labels = { conserve: 'CONSERVE', position: 'POSITION', opportunity: 'OPPORTUNITY', recover: 'RECOVER' };
      const watchTeams = step.watch && step.watch.length ? step.watch : [];
      cueItems.push({
        miles: step.miles,
        sort: parseFloat(step.miles) || 0,
        label: labels[step.action] || step.action.toUpperCase(),
        symbol: symbols[step.action] || '',
        text: step.detail.split('.')[0] + '.',
        type: step.action,
        watch: watchTeams,
      });
    });
  }

  const topClimbs = [...climbs].sort((a, b) => b.elevation_gain_m - a.elevation_gain_m).slice(0, 5);
  topClimbs.sort((a, b) => a.start_distance_km - b.start_distance_km);
  topClimbs.forEach(c => {
    const mi = (c.start_distance_km * 0.621371).toFixed(1);
    cueItems.push({
      miles: `mi ${mi}`,
      sort: parseFloat(mi),
      label: 'CLIMB',
      symbol: '\u25B3',
      text: `${c.avg_gradient}%, ${Math.round(c.elevation_gain_m * 3.28084)} ft`,
      type: 'climb',
    });
  });

  if (wind && wind.notable_zones) {
    wind.notable_zones.filter(z => z.type === 'crosswind').slice(0, 3).forEach(z => {
      const mi = (z.start_km * 0.621371).toFixed(1);
      cueItems.push({
        miles: `mi ${mi}`,
        sort: parseFloat(mi),
        label: 'WIND',
        symbol: '\u2192',
        text: `Crosswind ${z.length_km} km`,
        type: 'wind',
      });
    });
  }

  cueItems.sort((a, b) => a.sort - b.sort);

  let windLine = '';
  if (wind && !wind.error) {
    const dir = Math.round(wind.wind_from_deg);
    const compass = ['N','NE','E','SE','S','SW','W','NW'][Math.round(dir / 45) % 8];
    windLine = `Wind ${Math.round(wind.wind_speed_mph)} mph from ${compass} (${dir}\u00B0), gusts ${Math.round(wind.wind_gusts_mph)}`;
  }

  const sparkW = 140;
  const sparkH = 50;
  let svgPath = '';
  sparkPoints.forEach((p, i) => {
    const x = (p.dist / parseFloat(totalMi)) * sparkW;
    const y = sparkH - ((p.ele - minEle) / eleRange) * (sparkH - 4) - 2;
    svgPath += (i === 0 ? 'M' : 'L') + `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const fillPath = svgPath + `L${sparkW},${sparkH}L0,${sparkH}Z`;

  const html = `<!DOCTYPE html>
<html><head>
<meta charset="UTF-8">
<title>Race Cue Sheet</title>
<style>
  @page {
    size: 2.2in auto;
    margin: 0.1in;
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: 'DM Sans', -apple-system, 'Helvetica Neue', Arial, sans-serif;
    width: 2in;
    max-width: 2in;
    padding: 6px;
    color: #1a1a1a;
    font-size: 7px;
    line-height: 1.3;
    background: #fff;
  }
  .header {
    text-align: center;
    border-bottom: 1.5px solid #222;
    padding-bottom: 4px;
    margin-bottom: 4px;
  }
  .header .title {
    font-size: 9px;
    font-weight: 700;
    letter-spacing: 0.3px;
    text-transform: uppercase;
  }
  .header .meta {
    font-size: 6.5px;
    color: #555;
    margin-top: 1px;
  }
  .spark {
    display: block;
    margin: 3px auto;
    width: ${sparkW}px;
    height: ${sparkH}px;
  }
  .wind-bar {
    text-align: center;
    font-size: 6.5px;
    color: #444;
    padding: 2px 0 3px;
    border-bottom: 1px solid #ddd;
    margin-bottom: 3px;
  }
  .cue {
    display: flex;
    align-items: flex-start;
    gap: 4px;
    padding: 3px 0;
    border-bottom: 0.5px solid #e0e0e0;
  }
  .cue:last-child { border-bottom: none; }
  .cue-mile {
    width: 36px;
    flex-shrink: 0;
    font-size: 7px;
    font-weight: 700;
    text-align: right;
    padding-right: 4px;
    color: #000;
  }
  .cue-body {
    flex: 1;
    min-width: 0;
  }
  .cue-label {
    display: inline-block;
    font-size: 5.5px;
    font-weight: 700;
    letter-spacing: 0.5px;
    text-transform: uppercase;
    padding: 0.5px 3px;
    border-radius: 2px;
    margin-bottom: 1px;
  }
  .cue-label.conserve { background: #eee; color: #555; }
  .cue-label.position { background: #f5ead4; color: #7a5c30; }
  .cue-label.opportunity { background: #e4eedd; color: #4a5e3a; }
  .cue-label.recover { background: #eee; color: #555; }
  .cue-label.climb { background: #f5e0d4; color: #7a4636; }
  .cue-label.wind { background: #f5ead4; color: #7a5c30; }
  .cue-text {
    font-size: 6.5px;
    color: #444;
    line-height: 1.3;
  }
  .cue-watch {
    font-size: 5.5px;
    color: #7a4636;
    font-weight: 600;
    margin-top: 1px;
  }
  .footer {
    text-align: center;
    font-size: 5.5px;
    color: #999;
    margin-top: 4px;
    padding-top: 3px;
    border-top: 1px solid #ddd;
  }
  @media print {
    body { width: 2in; max-width: 2in; }
  }
  @media screen {
    body {
      margin: 20px auto;
      border: 1px solid #ddd;
      box-shadow: 0 2px 8px rgba(0,0,0,0.1);
      padding: 8px;
    }
  }
</style>
</head><body>
  <div class="header">
    <div class="title">Race Tactics</div>
    <div class="meta">${totalMi} mi${laps > 1 ? ` (${distMi} mi × ${laps} laps)` : ''} &middot; ${gainFt.toLocaleString()} ft</div>
  </div>
  <svg class="spark" viewBox="0 0 ${sparkW} ${sparkH}" preserveAspectRatio="none">
    <path d="${fillPath}" fill="#e8e0d4" />
    <path d="${svgPath}" fill="none" stroke="#8a7a60" stroke-width="1" />
  </svg>
  ${windLine ? `<div class="wind-bar">${windLine}</div>` : ''}
  ${cueItems.map(item => `
    <div class="cue">
      <div class="cue-mile">${item.miles}</div>
      <div class="cue-body">
        <span class="cue-label ${item.type}">${item.label}</span>
        <div class="cue-text">${item.text}</div>
        ${item.watch && item.watch.length ? `<div class="cue-watch">\u25C9 ${item.watch.join(', ')}</div>` : ''}
      </div>
    </div>
  `).join('')}
  <div class="footer">FINISH &middot; ${totalMi} mi</div>
</body></html>`;

  const win = window.open('', '_blank', 'width=280,height=700');
  win.document.write(html);
  win.document.close();
}
