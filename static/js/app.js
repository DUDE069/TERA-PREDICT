/**
 * TERA-PREDICT — Route Ahead Assistant Web Application
 * Client-Side Application Core (ES Module)
 */

// Application State
const state = {
  origin: null,       // { name, display_name, lon, lat }
  destination: null,  // { name, display_name, lon, lat }
  routePayload: null, // Full prediction response from backend
  currentDistanceM: 0,
  totalDistanceM: 0,
  isPlaying: false,
  playSpeed: 1,       // 1x, 5x, 10x
  animFrameId: null,
  lastAnimTime: 0,
};

// Global Leaflet and Chart.js references
let map = null;
let routePolylines = [];
let originMarker = null;
let destMarker = null;
let carMarker = null;
let elevationChart = null;
let powerSocChart = null;

// DOM Elements Cache
const elements = {
  originInput: document.getElementById('originInput'),
  destInput: document.getElementById('destInput'),
  clearOriginBtn: document.getElementById('clearOriginBtn'),
  clearDestBtn: document.getElementById('clearDestBtn'),
  originSuggestions: document.getElementById('originSuggestions'),
  destSuggestions: document.getElementById('destSuggestions'),
  swapBtn: document.getElementById('swapBtn'),
  presetSelect: document.getElementById('presetSelect'),
  socSlider: document.getElementById('socSlider'),
  socVal: document.getElementById('socVal'),
  speedInput: document.getElementById('speedInput'),
  predictBtn: document.getElementById('predictBtn'),
  demoMenuBtn: document.getElementById('demoMenuBtn'),
  demoMenu: document.getElementById('demoMenu'),
  sourceBadge: document.getElementById('sourceBadge'),
  modeBadge: document.getElementById('modeBadge'),
  statusBanner: document.getElementById('statusBanner'),
  bannerMessage: document.getElementById('bannerMessage'),
  bannerClose: document.getElementById('bannerClose'),
  routeWarningsContainer: document.getElementById('routeWarningsContainer'),
  // Scrubber controls
  distanceScrubber: document.getElementById('distanceScrubber'),
  playPauseBtn: document.getElementById('playPauseBtn'),
  resetScrubBtn: document.getElementById('resetScrubBtn'),
  speedButtons: document.querySelectorAll('.btn-speed'),
  scrubDistVal: document.getElementById('scrubDistVal'),
  scrubTotalDist: document.getElementById('scrubTotalDist'),
  scrubElevVal: document.getElementById('scrubElevVal'),
  scrubSocVal: document.getElementById('scrubSocVal'),
  // KPIs
  kpiTerrainEnergy: document.getElementById('kpiTerrainEnergy'),
  kpiArrivalSoc: document.getElementById('kpiArrivalSoc'),
  kpiDeltaEnergy: document.getElementById('kpiDeltaEnergy'),
  kpiFlatEnergy: document.getElementById('kpiFlatEnergy'),
  kpiDeltaPct: document.getElementById('kpiDeltaPct'),
  kpiElevationAscent: document.getElementById('kpiElevationAscent'),
  kpiElevationDescent: document.getElementById('kpiElevationDescent'),
  kpiMaxGrade: document.getElementById('kpiMaxGrade'),
  kpiTotalRegen: document.getElementById('kpiTotalRegen'),
  kpiWhPerKm: document.getElementById('kpiWhPerKm'),
  // Advice card
  activeAdviceCard: document.getElementById('activeAdviceCard'),
  adviceTitle: document.getElementById('adviceTitle'),
  adviceText: document.getElementById('adviceText'),
  // Hardware
  toggleHardwareBtn: document.getElementById('toggleHardwareBtn'),
  hardwareDrawer: document.getElementById('hardwareDrawer'),
  closeHardwareDrawer: document.getElementById('closeHardwareDrawer'),
};

// ====================================================================
// Initialization
// ====================================================================
document.addEventListener('DOMContentLoaded', () => {
  initMap();
  initCharts();
  setupEventListeners();
  checkUrlParams();

  // Load default demo route on first visit for instant demonstration
  loadDemoRoute('hilly');
});

// ====================================================================
// Interactive Map (Leaflet.js)
// ====================================================================
function initMap() {
  // Center initially near Guwahati / Shillong corridor
  map = L.map('map', {
    zoomControl: true,
    attributionControl: false,
  }).setView([25.85, 91.85], 9);

  // High-contrast Dark Tiles (CartoDB dark-matter)
  L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
    maxZoom: 19,
    subdomains: 'abcd',
  }).addTo(map);

  // Custom Car Marker Icon (SVG glowing vehicle dot)
  const carIcon = L.divIcon({
    className: 'custom-car-marker',
    html: `
      <div style="
        width: 24px;
        height: 24px;
        background: #00e5ff;
        border: 2px solid #ffffff;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 12px;
        box-shadow: 0 0 14px #00e5ff, 0 0 4px #ffffff;
      ">🚗</div>
    `,
    iconSize: [24, 24],
    iconAnchor: [12, 12],
  });

  carMarker = L.marker([25.85, 91.85], { icon: carIcon, zIndexOffset: 1000 }).addTo(map);
}

function clearMapLayers() {
  routePolylines.forEach(layer => map.removeLayer(layer));
  routePolylines = [];
  if (originMarker) map.removeLayer(originMarker);
  if (destMarker) map.removeLayer(destMarker);
}

function renderRouteOnMap(payload) {
  clearMapLayers();

  const coords = payload.coordinates; // [[lon, lat], ...]
  const grads = payload.gradients_pct;
  const latLngs = coords.map(c => [c[1], c[0]]);

  if (latLngs.length < 2) return;

  // Segment-by-segment color coding by road slope
  for (let i = 0; i < latLngs.length - 1; i++) {
    const p1 = latLngs[i];
    const p2 = latLngs[i + 1];
    const grad = grads[i + 1] || 0;

    let segColor = '#00e5ff'; // Flat (neutral cyan)
    if (grad < -1.5) {
      segColor = '#00e676';   // Downhill / Regen (green)
    } else if (grad >= 6.0) {
      segColor = '#ff3d00';   // Steep climb (bright red)
    } else if (grad >= 2.5) {
      segColor = '#ffb300';   // Moderate climb (amber)
    }

    const poly = L.polyline([p1, p2], {
      color: segColor,
      weight: 5,
      opacity: 0.9,
    }).addTo(map);

    routePolylines.push(poly);
  }

  // Origin pin (green)
  originMarker = L.circleMarker(latLngs[0], {
    radius: 7,
    fillColor: '#00e676',
    color: '#ffffff',
    weight: 2,
    opacity: 1,
    fillOpacity: 1,
  }).addTo(map).bindPopup(`<b>Origin:</b> ${payload.meta.origin_name}`);

  // Destination pin (checkered / red)
  destMarker = L.circleMarker(latLngs[latLngs.length - 1], {
    radius: 7,
    fillColor: '#ff3d00',
    color: '#ffffff',
    weight: 2,
    opacity: 1,
    fillOpacity: 1,
  }).addTo(map).bindPopup(`<b>Destination:</b> ${payload.meta.destination_name}`);

  // Position car at start
  carMarker.setLatLng(latLngs[0]);

  // Fit view to entire route
  const bounds = L.latLngBounds(latLngs);
  map.fitBounds(bounds, { padding: [30, 30] });
}

// ====================================================================
// Interactive Synchronized Charts (Chart.js)
// ====================================================================
function initCharts() {
  const chartDefaults = {
    responsive: true,
    maintainAspectRatio: false,
    animation: false,
    plugins: {
      legend: {
        labels: {
          color: '#8b9bb4',
          font: { family: 'Space Grotesk', size: 11 },
          boxWidth: 12,
        },
      },
      tooltip: {
        mode: 'index',
        intersect: false,
        backgroundColor: '#161b22',
        titleColor: '#00e5ff',
        bodyColor: '#f0f6fc',
        borderColor: '#263242',
        borderWidth: 1,
      },
    },
    scales: {
      x: {
        grid: { color: '#1e2633' },
        ticks: { color: '#8b9bb4', font: { family: 'JetBrains Mono', size: 10 } },
        title: { display: true, text: 'Distance (km)', color: '#8b9bb4', font: { size: 10 } },
      },
      y: {
        grid: { color: '#1e2633' },
        ticks: { color: '#8b9bb4', font: { family: 'JetBrains Mono', size: 10 } },
      },
    },
  };

  // Chart 1: Elevation Profile
  const ctxElev = document.getElementById('elevationChart').getContext('2d');
  elevationChart = new Chart(ctxElev, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Elevation (m)',
          data: [],
          borderColor: '#00e5ff',
          backgroundColor: 'rgba(0, 229, 255, 0.1)',
          fill: true,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.1,
        },
      ],
    },
    options: {
      ...chartDefaults,
      scales: {
        ...chartDefaults.scales,
        y: {
          ...chartDefaults.scales.y,
          title: { display: true, text: 'Elevation (m)', color: '#8b9bb4', font: { size: 10 } },
        },
      },
    },
  });

  // Chart 2: Power Demand (kW) & Battery SoC (%)
  const ctxPower = document.getElementById('powerSocChart').getContext('2d');
  powerSocChart = new Chart(ctxPower, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Terrain SoC (%)',
          data: [],
          borderColor: '#00e676',
          borderWidth: 2,
          pointRadius: 0,
          yAxisID: 'ySoC',
        },
        {
          label: 'Flat Baseline SoC (%)',
          data: [],
          borderColor: '#8b9bb4',
          borderWidth: 1.5,
          borderDash: [4, 4],
          pointRadius: 0,
          yAxisID: 'ySoC',
        },
        {
          label: 'Motor Power (kW)',
          data: [],
          borderColor: '#ffb300',
          backgroundColor: 'rgba(255, 179, 0, 0.08)',
          fill: true,
          borderWidth: 1.5,
          pointRadius: 0,
          yAxisID: 'yPower',
        },
      ],
    },
    options: {
      ...chartDefaults,
      scales: {
        ...chartDefaults.scales,
        yPower: {
          type: 'linear',
          position: 'left',
          grid: { color: '#1e2633' },
          ticks: { color: '#ffb300', font: { family: 'JetBrains Mono', size: 10 } },
          title: { display: true, text: 'Power (kW)', color: '#ffb300', font: { size: 10 } },
        },
        ySoC: {
          type: 'linear',
          position: 'right',
          min: 0,
          max: 100,
          grid: { drawOnChartArea: false },
          ticks: { color: '#00e676', font: { family: 'JetBrains Mono', size: 10 } },
          title: { display: true, text: 'SoC (%)', color: '#00e676', font: { size: 10 } },
        },
      },
    },
  });
}

function updateCharts(payload) {
  const dists = payload.distances_km;
  const elevs = payload.elevations_m;
  const soc = payload.physics.soc_pct;
  const flatSoc = payload.physics.flat_soc_pct;
  const power = payload.physics.power_kw;

  // Elevation Chart
  elevationChart.data.labels = dists;
  elevationChart.data.datasets[0].data = elevs;
  elevationChart.update();

  // Power & SoC Chart
  powerSocChart.data.labels = dists;
  powerSocChart.data.datasets[0].data = soc;
  powerSocChart.data.datasets[1].data = flatSoc;
  powerSocChart.data.datasets[2].data = power;
  powerSocChart.update();
}

// ====================================================================
// Scrubber & Real-Time Lookahead Simulation
// ====================================================================
function updateScrubberPosition(distanceM) {
  if (!state.routePayload) return;

  const totalM = state.totalDistanceM;
  state.currentDistanceM = Math.max(0, Math.min(distanceM, totalM));

  // Update slider UI without triggering recursive change events
  const pct = totalM > 0 ? (state.currentDistanceM / totalM) * 100 : 0;
  elements.distanceScrubber.value = pct;

  // Move vehicle marker on Leaflet Map
  const dArr = state.routePayload.distances_km.map(d => d * 1000);
  const coords = state.routePayload.coordinates;
  const currIdx = findNearestIndex(dArr, state.currentDistanceM);
  const coord = coords[currIdx];
  if (coord) {
    carMarker.setLatLng([coord[1], coord[0]]);
  }

  // Client-side instant telemetry interpolation
  const currElev = interpolateValue(dArr, state.routePayload.elevations_m, state.currentDistanceM);
  const currSoc = interpolateValue(dArr, state.routePayload.physics.soc_pct, state.currentDistanceM);
  const currDistKm = (state.currentDistanceM / 1000).toFixed(2);

  elements.scrubDistVal.textContent = `${currDistKm} km`;
  elements.scrubElevVal.textContent = `${Math.round(currElev)} m`;
  elements.scrubSocVal.textContent = `${currSoc.toFixed(1)}%`;

  // Compute Lookahead Windows (250m, 500m, 1km)
  updateLookaheadCards(state.currentDistanceM);
}

function updateLookaheadCards(currentM) {
  const dArr = state.routePayload.distances_km.map(d => d * 1000);
  const hArr = state.routePayload.elevations_m;
  const pArr = state.routePayload.physics.power_kw;
  const rArr = state.routePayload.physics.regen_kw;
  const maxMotorKw = state.routePayload.physics.summary.vehicle.max_motor_power_kw || 105;

  const w250 = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 250);
  const w500 = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 500);
  const w1km = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 1000);

  // Render cards
  renderWindowCard('w250', w250);
  renderWindowCard('w500', w500);
  renderWindowCard('w1km', w1km);

  // Active advice card is prioritized by imminent window (250m if warning/positive, else 500m)
  const activeWin = (w250.severity === 'warning' || w250.severity === 'positive') ? w250 : w500;
  elements.adviceTitle.textContent = activeWin.title;
  elements.adviceText.textContent = activeWin.text;

  // Apply card theme
  elements.activeAdviceCard.className = `advice-card ${activeWin.severity}`;
}

function computeWindowMetrics(dArr, hArr, pArr, rArr, maxKw, startM, windowM) {
  const totalM = dArr[dArr.length - 1];
  const endM = Math.min(totalM, startM + windowM);
  const sliceDist = endM - startM;

  if (sliceDist <= 1) {
    return {
      title: 'Destination Reached',
      text: 'You have arrived at your destination.',
      severity: 'info',
      type: 'Destination',
      elevChange: 0,
      grade: 0,
      load: 0,
      regenWh: 0,
    };
  }

  const startH = interpolateValue(dArr, hArr, startM);
  const endH = interpolateValue(dArr, hArr, endM);
  const netDeltaH = endH - startH;
  const avgGrade = (netDeltaH / sliceDist) * 100;

  // Find peak power and regen in slice
  let peakP = 0;
  let peakR = 0;
  for (let i = 0; i < dArr.length; i++) {
    if (dArr[i] >= startM && dArr[i] <= endM) {
      if (pArr[i] > peakP) peakP = pArr[i];
      if (rArr[i] > peakR) peakR = rArr[i];
    }
  }

  const motorLoad = Math.min(100, Math.round((peakP / maxKw) * 100));
  const windowDurationH = (sliceDist / 1000) / 60;
  const regenWh = Math.round(peakR * 0.7 * windowDurationH * 1000);

  let type = 'Level Road';
  let severity = 'info';
  let title = `Flat Terrain Ahead (${windowM}m)`;
  let text = `Steady level cruising. Low motor power (~${Math.round(peakP)} kW). Optimal battery efficiency.`;

  if (avgGrade >= 5.0) {
    type = 'Steep Climb';
    severity = 'warning';
    title = `Steep Climb Ahead (+${Math.round(netDeltaH)}m)`;
    text = `Steep ${avgGrade.toFixed(1)}% incline ahead. High motor load (~${Math.round(peakP)} kW, ${motorLoad}% capacity). Maintain smooth throttle.`;
  } else if (avgGrade >= 2.0) {
    type = 'Ascent';
    severity = 'caution';
    title = `Moderate Climb (+${Math.round(netDeltaH)}m)`;
    text = `Ascending ${avgGrade.toFixed(1)}% grade. Estimated power demand ~${Math.round(peakP)} kW (${motorLoad}% capacity).`;
  } else if (avgGrade <= -4.0) {
    type = 'Steep Descent';
    severity = 'positive';
    title = `Steep Descent Ahead (${windowM}m)`;
    text = `Steep ${Math.abs(avgGrade).toFixed(1)}% downhill. High regen recovery available (~${Math.round(peakR)} kW, ~${regenWh} Wh). Ease off accelerator.`;
  } else if (avgGrade <= -1.5) {
    type = 'Descent';
    severity = 'positive';
    title = `Gentle Descent (${windowM}m)`;
    text = `Gentle downhill (${avgGrade.toFixed(1)}%). Moderate regenerative braking available (~${Math.round(peakR)} kW).`;
  }

  return {
    title,
    text,
    severity,
    type,
    elevChange: Math.round(netDeltaH),
    grade: avgGrade.toFixed(1),
    load: motorLoad,
    regenWh,
  };
}

function renderWindowCard(prefix, data) {
  const typeEl = document.getElementById(`${prefix}Type`);
  const elevEl = document.getElementById(`${prefix}Elev`);
  const gradeEl = document.getElementById(`${prefix}Grade`);
  const loadEl = document.getElementById(`${prefix}Load`);
  const regenEl = document.getElementById(`${prefix}Regen`);

  if (typeEl) typeEl.textContent = data.type;
  if (elevEl) elevEl.textContent = `${data.elevChange > 0 ? '+' : ''}${data.elevChange} m`;
  if (gradeEl) gradeEl.textContent = `${data.grade}%`;
  if (loadEl) loadEl.textContent = `${data.load}%`;
  if (regenEl) regenEl.textContent = `${data.regenWh} Wh`;
}

// Playback Simulation Loop
function startSimulation() {
  if (state.isPlaying) return;
  state.isPlaying = true;
  elements.playPauseBtn.textContent = '⏸ Pause';
  state.lastAnimTime = performance.now();

  function step(time) {
    if (!state.isPlaying) return;
    const dt = (time - state.lastAnimTime) / 1000;
    state.lastAnimTime = time;

    // Base speed: 60 km/h = 16.67 m/s * multiplier
    const speedMs = (60 / 3.6) * state.playSpeed;
    const newDist = state.currentDistanceM + speedMs * dt;

    if (newDist >= state.totalDistanceM) {
      updateScrubberPosition(state.totalDistanceM);
      pauseSimulation();
      return;
    }

    updateScrubberPosition(newDist);
    state.animFrameId = requestAnimationFrame(step);
  }

  state.animFrameId = requestAnimationFrame(step);
}

function pauseSimulation() {
  state.isPlaying = false;
  elements.playPauseBtn.textContent = '▶ Play';
  if (state.animFrameId) {
    cancelAnimationFrame(state.animFrameId);
    state.animFrameId = null;
  }
}

// ====================================================================
// API Calls & Route Prediction
// ====================================================================
async function runPrediction(params = {}) {
  showBanner(null); // Clear previous banner
  elements.predictBtn.disabled = true;
  elements.predictBtn.innerHTML = '<span class="btn-icon">⏳</span> Computing...';

  try {
    const isDemo = params.is_demo || false;
    const demoType = params.demo_type || 'hilly';
    const presetId = elements.presetSelect.value;
    const initialSoc = parseFloat(elements.socSlider.value) || 90;
    const cruiseSpeed = parseFloat(elements.speedInput.value) || 70;

    let payloadBody = {
      preset_id: presetId,
      initial_soc_pct: initialSoc,
      cruise_speed_kmh: cruiseSpeed,
    };

    if (isDemo) {
      payloadBody.is_demo = true;
      payloadBody.demo_type = demoType;
    } else {
      if (!state.origin || !state.destination) {
        showBanner('Please select valid origin and destination locations from the suggestions list.', 'warning');
        return;
      }
      payloadBody.origin_lon = state.origin.lon;
      payloadBody.origin_lat = state.origin.lat;
      payloadBody.dest_lon = state.destination.lon;
      payloadBody.dest_lat = state.destination.lat;
      payloadBody.origin_name = state.origin.name;
      payloadBody.dest_name = state.destination.name;
    }

    const response = await fetch('/api/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payloadBody),
    });

    const data = await response.json();

    if (!response.ok || data.error) {
      throw new Error(data.error || 'Failed to predict route energy');
    }

    // Update state with valid route payload
    state.routePayload = data;
    state.totalDistanceM = data.distances_km[data.distances_km.length - 1] * 1000;
    state.currentDistanceM = 0;

    // Synchronize UI
    renderRouteOnMap(data);
    updateCharts(data);
    populateKPIs(data);
    renderRouteWarnings(data);

    // Update scrubber bounds and reset position
    elements.scrubTotalDist.textContent = `${data.meta.total_distance_km} km`;
    updateScrubberPosition(0);

    // Update badges
    elements.sourceBadge.textContent = data.meta.source_badge;
    if (data.meta.is_offline_demo) {
      elements.sourceBadge.className = 'badge badge-demo';
    } else if (data.meta.from_cache) {
      elements.sourceBadge.className = 'badge badge-cached';
    } else {
      elements.sourceBadge.className = 'badge badge-live';
    }

    // Set input values to route names if loading demo
    if (isDemo) {
      elements.originInput.value = data.meta.origin_name;
      elements.destInput.value = data.meta.destination_name;
      elements.clearOriginBtn.classList.remove('hidden');
      elements.clearDestBtn.classList.remove('hidden');
    }

    if (data.meta.fallback_warning) {
      showBanner(data.meta.fallback_warning, 'warning');
    }

  } catch (err) {
    console.error('Prediction error:', err);
    showBanner(err.message, 'error');
  } finally {
    elements.predictBtn.disabled = false;
    elements.predictBtn.innerHTML = '<span class="btn-icon">⚡</span> Predict Energy';
  }
}

function populateKPIs(payload) {
  const summary = payload.physics.summary;

  elements.kpiTerrainEnergy.textContent = summary.terrain_energy_kwh.toFixed(1);
  elements.kpiArrivalSoc.textContent = `${summary.arrival_soc_pct.toFixed(1)}%`;

  const delta = summary.terrain_delta_kwh;
  elements.kpiDeltaEnergy.textContent = `${delta > 0 ? '+' : ''}${delta.toFixed(2)}`;
  elements.kpiFlatEnergy.textContent = summary.flat_energy_kwh.toFixed(1);
  elements.kpiDeltaPct.textContent = `${summary.terrain_delta_pct > 0 ? '+' : ''}${summary.terrain_delta_pct.toFixed(1)}%`;

  elements.kpiElevationAscent.textContent = `+${Math.round(summary.total_ascent_m)}`;
  elements.kpiElevationDescent.textContent = `${Math.round(summary.total_descent_m)} m`;
  elements.kpiMaxGrade.textContent = `${summary.max_gradient_pct.toFixed(1)}%`;

  elements.kpiTotalRegen.textContent = summary.total_regen_kwh.toFixed(2);
  elements.kpiWhPerKm.textContent = `${Math.round(summary.consumption_wh_per_km)} Wh/km`;
}

function renderRouteWarnings(payload) {
  const container = elements.routeWarningsContainer;
  container.innerHTML = '';

  const soc = payload.physics.soc_pct;
  const dists = payload.distances_km;
  const grads = payload.gradients_pct;
  const elevs = payload.elevations_m;

  const warnings = [];

  // Low SoC / Depletion
  const depletedIdx = soc.findIndex(s => s <= 0);
  if (depletedIdx !== -1) {
    warnings.push({
      severity: 'danger',
      icon: '🚨',
      title: 'CRITICAL BATTERY DEPLETION',
      message: `Projected battery exhaustion at km ${dists[depletedIdx].toFixed(1)}. Fast-charging stop required.`,
    });
  } else if (soc[soc.length - 1] < 15.0) {
    warnings.push({
      severity: 'warning',
      icon: '⚠️',
      title: 'Low Arrival Battery Warning',
      message: `Projected arrival State of Charge is only ${soc[soc.length - 1].toFixed(1)}% (< 15%).`,
    });
  }

  // Steepest Climb Hotspot
  const maxGrad = Math.max(...grads);
  if (maxGrad >= 6.0) {
    const idx = grads.indexOf(maxGrad);
    warnings.push({
      severity: 'caution',
      icon: '⛰️',
      title: `Steep Climb Hotspot: ${maxGrad.toFixed(1)}% Grade`,
      message: `Peak road grade near km ${dists[idx].toFixed(1)} (Altitude ${Math.round(elevs[idx])}m). Anticipate peak motor load.`,
    });
  }

  if (warnings.length === 0) {
    container.classList.add('hidden');
    return;
  }

  container.classList.remove('hidden');
  warnings.forEach(w => {
    const div = document.createElement('div');
    div.className = `warning-item ${w.severity}`;
    div.innerHTML = `<span>${w.icon}</span> <strong>${w.title}:</strong> <span>${w.message}</span>`;
    container.appendChild(div);
  });
}

function loadDemoRoute(type) {
  elements.demoMenu.classList.add('hidden');
  runPrediction({ is_demo: true, demo_type: type });
}

// ====================================================================
// Autocomplete & Place Search (Photon & Nominatim)
// ====================================================================
function setupAutocomplete(inputEl, suggestionsEl, clearBtn, stateKey) {
  let debounceTimeout = null;

  inputEl.addEventListener('input', () => {
    const query = inputEl.value.trim();
    if (query.length > 0) {
      clearBtn.classList.remove('hidden');
    } else {
      clearBtn.classList.add('hidden');
      suggestionsEl.classList.add('hidden');
      state[stateKey] = null;
      return;
    }

    clearTimeout(debounceTimeout);
    debounceTimeout = setTimeout(async () => {
      if (query.length < 2) return;
      try {
        const res = await fetch(`/api/geocode?q=${encodeURIComponent(query)}&limit=5`);
        if (!res.ok) return;
        const places = await res.json();
        renderSuggestions(places, suggestionsEl, inputEl, stateKey);
      } catch (e) {
        console.warn('Geocode autocomplete error:', e);
      }
    }, 300);
  });

  clearBtn.addEventListener('click', () => {
    inputEl.value = '';
    clearBtn.classList.add('hidden');
    suggestionsEl.classList.add('hidden');
    state[stateKey] = null;
  });
}

function renderSuggestions(places, suggestionsEl, inputEl, stateKey) {
  suggestionsEl.innerHTML = '';
  if (!places || places.length === 0) {
    suggestionsEl.classList.add('hidden');
    return;
  }

  places.forEach(place => {
    const div = document.createElement('div');
    div.className = 'suggestion-item';
    div.innerHTML = `
      <span class="suggestion-name">${escapeHtml(place.name)}</span>
      <span class="suggestion-details">${escapeHtml(place.display_name)}</span>
    `;
    div.addEventListener('click', () => {
      inputEl.value = place.display_name;
      state[stateKey] = place;
      suggestionsEl.classList.add('hidden');
    });
    suggestionsEl.appendChild(div);
  });

  suggestionsEl.classList.remove('hidden');
}

// Close autocomplete dropdowns when clicking outside
document.addEventListener('click', (e) => {
  if (!e.target.closest('.autocomplete-container')) {
    elements.originSuggestions.classList.add('hidden');
    elements.destSuggestions.classList.add('hidden');
  }
  if (!e.target.closest('.dropdown-container')) {
    elements.demoMenu.classList.add('hidden');
  }
});

// ====================================================================
// Event Listeners & Hardware Drawer Setup
// ====================================================================
function setupEventListeners() {
  // Autocomplete setup
  setupAutocomplete(elements.originInput, elements.originSuggestions, elements.clearOriginBtn, 'origin');
  setupAutocomplete(elements.destInput, elements.destSuggestions, elements.clearDestBtn, 'destination');

  // Swap Button
  elements.swapBtn.addEventListener('click', () => {
    const tempText = elements.originInput.value;
    elements.originInput.value = elements.destInput.value;
    elements.destInput.value = tempText;

    const tempState = state.origin;
    state.origin = state.destination;
    state.destination = tempState;
  });

  // SoC Slider
  elements.socSlider.addEventListener('input', (e) => {
    elements.socVal.textContent = `${e.target.value}%`;
  });

  // Predict Button
  elements.predictBtn.addEventListener('click', () => runPrediction());

  // Demo Menu
  elements.demoMenuBtn.addEventListener('click', () => {
    elements.demoMenu.classList.toggle('hidden');
  });

  document.querySelectorAll('.dropdown-item').forEach(item => {
    item.addEventListener('click', (e) => {
      const demoType = e.currentTarget.getAttribute('data-demo');
      loadDemoRoute(demoType);
    });
  });

  // Scrubber controls
  elements.distanceScrubber.addEventListener('input', (e) => {
    pauseSimulation();
    const pct = parseFloat(e.target.value);
    const targetM = (pct / 100) * state.totalDistanceM;
    updateScrubberPosition(targetM);
  });

  elements.playPauseBtn.addEventListener('click', () => {
    if (state.isPlaying) {
      pauseSimulation();
    } else {
      startSimulation();
    }
  });

  elements.resetScrubBtn.addEventListener('click', () => {
    pauseSimulation();
    updateScrubberPosition(0);
  });

  elements.speedButtons.forEach(btn => {
    btn.addEventListener('click', (e) => {
      elements.speedButtons.forEach(b => b.classList.remove('active'));
      e.currentTarget.classList.add('active');
      state.playSpeed = parseFloat(e.currentTarget.getAttribute('data-speed')) || 1;
    });
  });

  // Banner close
  elements.bannerClose.addEventListener('click', () => {
    showBanner(null);
  });

  // Hardware drawer shortcuts & buttons
  elements.toggleHardwareBtn.addEventListener('click', toggleHardwareDrawer);
  elements.closeHardwareDrawer.addEventListener('click', toggleHardwareDrawer);

  window.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === 'h') {
      e.preventDefault();
      toggleHardwareDrawer();
    }
  });
}

function toggleHardwareDrawer() {
  elements.hardwareDrawer.classList.toggle('hidden');
  elements.toggleHardwareBtn.classList.remove('hidden');

  // Dynamically import hardware plugin module on first reveal (Phase 5)
  if (!elements.hardwareDrawer.classList.contains('hidden') && !window.hardwarePluginLoaded) {
    import('./hardware_plugin.js')
      .then(mod => {
        window.hardwarePluginLoaded = true;
        if (mod.initHardwarePlugin) mod.initHardwarePlugin();
      })
      .catch(err => console.warn('Hardware plugin loader:', err));
  }
}

function checkUrlParams() {
  const urlParams = new URLSearchParams(window.location.search);
  if (urlParams.get('hardware') === '1' || urlParams.get('hardware') === 'true') {
    elements.toggleHardwareBtn.classList.remove('hidden');
    elements.hardwareDrawer.classList.remove('hidden');
  }
}

function showBanner(message, type = 'info') {
  if (!message) {
    elements.statusBanner.classList.add('hidden');
    return;
  }
  elements.bannerMessage.textContent = message;
  elements.statusBanner.className = `status-banner ${type}`;
  elements.statusBanner.classList.remove('hidden');
}

// ====================================================================
// Mathematics & Utility Helpers
// ====================================================================
function findNearestIndex(arr, val) {
  let low = 0;
  let high = arr.length - 1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (arr[mid] === val) return mid;
    if (arr[mid] < val) low = mid + 1;
    else high = mid - 1;
  }
  return Math.min(Math.max(0, low), arr.length - 1);
}

function interpolateValue(xArr, yArr, xTarget) {
  const n = xArr.length;
  if (n === 0) return 0;
  if (n === 1 || xTarget <= xArr[0]) return yArr[0];
  if (xTarget >= xArr[n - 1]) return yArr[n - 1];

  let i = 0;
  while (i < n - 1 && xArr[i + 1] < xTarget) i++;

  const x0 = xArr[i];
  const x1 = xArr[i + 1];
  const y0 = yArr[i];
  const y1 = yArr[i + 1];

  const dx = x1 - x0;
  if (dx <= 0.0001) return y0;
  const ratio = (xTarget - x0) / dx;
  return y0 + ratio * (y1 - y0);
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
