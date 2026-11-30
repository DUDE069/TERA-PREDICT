/**
 * TERA-PREDICT — Dynamic EV Energy & Terrain Telemetry Engine
 * Client-Side Application Core (ES Module)
 */

// ====================================================================
// Terra Predict Deep Telemetry Console Logger
// ====================================================================
const LOG_PREFIX = '[TERRA-PREDICT]';

function appLog(section, message, data = null) {
  const time = new Date().toISOString().substring(11, 23);
  const tag = `${LOG_PREFIX} [${time}] [${section}]`;
  const style = 'color: #00e5ff; font-weight: bold; background: #061124; padding: 2px 6px; border-radius: 3px;';
  if (data !== null && data !== undefined) {
    console.log(`%c${tag}`, style, message, data);
  } else {
    console.log(`%c${tag}`, style, message);
  }
}

function appWarn(section, message, data = null) {
  const time = new Date().toISOString().substring(11, 23);
  const tag = `${LOG_PREFIX} [${time}] [${section}] ⚠️`;
  const style = 'color: #f59e0b; font-weight: bold; background: #261501; padding: 2px 6px; border-radius: 3px;';
  if (data !== null && data !== undefined) {
    console.warn(`%c${tag}`, style, message, data);
  } else {
    console.warn(`%c${tag}`, style, message);
  }
}

function appError(section, message, error = null) {
  const time = new Date().toISOString().substring(11, 23);
  const tag = `${LOG_PREFIX} [${time}] [${section}] ❌`;
  const style = 'color: #ef4444; font-weight: bold; background: #290404; padding: 2px 6px; border-radius: 3px;';
  if (error !== null && error !== undefined) {
    console.error(`%c${tag}`, style, message, error);
  } else {
    console.error(`%c${tag}`, style, message);
  }
}

// Window Lifecycle & Error Listeners
window.addEventListener('beforeunload', () => {
  appLog('LIFECYCLE', 'Tab is closing or reloading. Tearing down background handlers...');
  if (state.isLiveGpsTracking) stopLiveGpsTracking();
  if (state.isPlaying) pauseSimulation();
});

window.addEventListener('error', (event) => {
  appError('WINDOW-ERROR', `Uncaught exception: ${event.message} at ${event.filename}:${event.lineno}`, event.error);
});

window.addEventListener('unhandledrejection', (event) => {
  appError('PROMISE-REJECTION', `Unhandled promise rejection: ${event.reason}`, event.reason);
});

// Application State
const state = {
  origin: null,           // { name, display_name, lon, lat }
  destination: null,      // { name, display_name, lon, lat }
  routePayload: null,     // Full prediction response from backend
  currentDistanceM: 0,
  totalDistanceM: 0,
  isPlaying: false,
  playSpeed: 1,           // 1x, 5x, 20x
  animFrameId: null,
  lastAnimTime: 0,
  isLiveGpsTracking: false,
  gpsWatchId: null,
  activeProvider: 'free_keyless', // 'free_keyless' or 'google'
  googleMapsApiKey: '',
  mapEngine: 'leaflet',   // 'leaflet' or 'google'
};

// Global Map and Chart references
let leafletMap = null;
let leafletRoutePolylines = [];
let leafletOriginMarker = null;
let leafletDestMarker = null;
let leafletCarMarker = null;

let googleMap = null;
let googleRoutePolylines = [];
let googleOriginMarker = null;
let googleDestMarker = null;
let googleCarMarker = null;

let energyRegenChart = null;
let elevationChart = null;

// DOM Elements Cache
const elements = {
  // Origin & Destination control box
  originInput: document.getElementById('originInput'),
  destInput: document.getElementById('destInput'),
  clearOriginBtn: document.getElementById('clearOriginBtn'),
  clearDestBtn: document.getElementById('clearDestBtn'),
  useMyGpsBtn: document.getElementById('useMyGpsBtn'),
  swapBtn: document.getElementById('swapBtn'),
  originSuggestions: document.getElementById('originSuggestions'),
  destSuggestions: document.getElementById('destSuggestions'),
  destStatusNote: document.getElementById('destStatusNote'),
  selectionStatusDot: document.getElementById('selectionStatusDot'),
  selectionStatusText: document.getElementById('selectionStatusText'),
  predictBtn: document.getElementById('predictBtn'),
  controlBoxProviderStatus: document.getElementById('controlBoxProviderStatus'),
  activeProviderBadge: document.getElementById('activeProviderBadge'),
  mapEngineBadge: document.getElementById('mapEngineBadge'),
  openSettingsBtn: document.getElementById('openSettingsBtn'),

  // Vehicle Parameters
  toggleParamsBtn: document.getElementById('toggleParamsBtn'),
  paramsDrawer: document.getElementById('paramsDrawer'),
  paramsToggleArrow: document.getElementById('paramsToggleArrow'),
  presetSelect: document.getElementById('presetSelect'),
  paramMass: document.getElementById('paramMass'),
  paramCapacity: document.getElementById('paramCapacity'),
  socSlider: document.getElementById('socSlider'),
  socVal: document.getElementById('socVal'),
  paramRegenEff: document.getElementById('paramRegenEff'),
  regenEffVal: document.getElementById('regenEffVal'),
  speedInput: document.getElementById('speedInput'),

  // Telemetry HUD
  telemetryHud: document.getElementById('telemetryHud'),
  hudTrackingMode: document.getElementById('hudTrackingMode'),
  trackGpsBtn: document.getElementById('trackGpsBtn'),
  hudPositionDist: document.getElementById('hudPositionDist'),
  hudTotalDist: document.getElementById('hudTotalDist'),
  hudProgressPct: document.getElementById('hudProgressPct'),
  hudCoords: document.getElementById('hudCoords'),
  hudTerrainBadge: document.getElementById('hudTerrainBadge'),
  hudRoadGrade: document.getElementById('hudRoadGrade'),
  hudAltitude: document.getElementById('hudAltitude'),
  hudInverterStatus: document.getElementById('hudInverterStatus'),
  hudInverterText: document.getElementById('hudInverterText'),
  hudPowerKw: document.getElementById('hudPowerKw'),
  hudPowerW: document.getElementById('hudPowerW'),
  hudConsumedKwh: document.getElementById('hudConsumedKwh'),
  hudRegenKwh: document.getElementById('hudRegenKwh'),
  hudNetEnergyWh: document.getElementById('hudNetEnergyWh'),
  hudSocPct: document.getElementById('hudSocPct'),
  hudSocBar: document.getElementById('hudSocBar'),
  hudArrivalSocEst: document.getElementById('hudArrivalSocEst'),
  segmentInspector: document.getElementById('segmentInspector'),
  inspDist: document.getElementById('inspDist'),
  inspElev: document.getElementById('inspElev'),
  inspGrade: document.getElementById('inspGrade'),
  inspType: document.getElementById('inspType'),
  inspDelta: document.getElementById('inspDelta'),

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

  // Advice Card & Warnings
  activeAdviceCard: document.getElementById('activeAdviceCard'),
  adviceTitle: document.getElementById('adviceTitle'),
  adviceText: document.getElementById('adviceText'),
  routeWarningsContainer: document.getElementById('routeWarningsContainer'),
  statusBanner: document.getElementById('statusBanner'),
  bannerMessage: document.getElementById('bannerMessage'),
  bannerClose: document.getElementById('bannerClose'),

  // Settings Modal
  settingsModal: document.getElementById('settingsModal'),
  closeSettingsBtn: document.getElementById('closeSettingsBtn'),
  cancelSettingsBtn: document.getElementById('cancelSettingsBtn'),
  testAndSaveSettingsBtn: document.getElementById('testAndSaveSettingsBtn'),
  googleMapsApiKeyInput: document.getElementById('googleMapsApiKeyInput'),
  toggleKeyVisibility: document.getElementById('toggleKeyVisibility'),
  modalStatusMsg: document.getElementById('modalStatusMsg'),
  providerRadios: document.querySelectorAll('input[name="providerOption"]'),
  googleKeyInputGroup: document.getElementById('googleKeyInputGroup'),

  // Hardware Plugin
  toggleHardwareBtn: document.getElementById('toggleHardwareBtn'),
  hardwareDrawer: document.getElementById('hardwareDrawer'),
  closeHardwareDrawer: document.getElementById('closeHardwareDrawer'),
};

// ====================================================================
// Initialization
// ====================================================================
document.addEventListener('DOMContentLoaded', async () => {
  appLog('INIT', 'DOM fully loaded. Bootstrapping Terra Predict frontend...');
  // Read initial configuration from body dataset or config endpoint
  state.activeProvider = document.body.dataset.provider || 'free_keyless';
  state.googleMapsApiKey = document.body.dataset.googleKey || '';
  appLog('INIT', `Initial dataset parsed: provider=${state.activeProvider}, hasGoogleKey=${Boolean(state.googleMapsApiKey)}`);

  await loadServerConfig();
  initMapSystem();
  initCharts();
  setupEventListeners();
  checkUrlParams();

  updateProviderUI();
  updateConfirmButtonState();
  appLog('INIT', 'Terra Predict core initialization complete and ready for route input.');
});

// Load runtime config from server
async function loadServerConfig() {
  appLog('CONFIG', 'Fetching runtime provider configuration from /api/config...');
  try {
    const res = await fetch('/api/config');
    if (res.ok) {
      const data = await res.json();
      state.activeProvider = data.provider || 'free_keyless';
      state.googleMapsApiKey = data.google_api_key || '';
      appLog('CONFIG', `Server config loaded successfully: activeProvider=${state.activeProvider}, keyPresent=${Boolean(state.googleMapsApiKey)}`);
    } else {
      appWarn('CONFIG', `Failed to load /api/config: HTTP ${res.status}`);
    }
  } catch (e) {
    appError('CONFIG', 'Network error fetching server config:', e);
  }
}

function updateProviderUI() {
  const isGoogle = state.activeProvider === 'google' && Boolean(state.googleMapsApiKey);
  appLog('PROVIDER', `Updating provider badge UI. isGoogle=${isGoogle}, provider=${state.activeProvider}`);
  
  if (isGoogle) {
    elements.activeProviderBadge.textContent = 'Provider: Google Maps Platform';
    elements.activeProviderBadge.className = 'badge badge-live';
    elements.controlBoxProviderStatus.textContent = 'Google Maps Platform Active';
    elements.controlBoxProviderStatus.style.borderColor = '#00e5ff';
    elements.controlBoxProviderStatus.style.color = '#00e5ff';
    elements.mapEngineBadge.textContent = 'Engine: Google Maps JS (Routes API)';
  } else {
    elements.activeProviderBadge.textContent = 'Provider: Zero-Key Open APIs';
    elements.activeProviderBadge.className = 'badge badge-neutral';
    elements.controlBoxProviderStatus.textContent = 'Free Open APIs (OSRM + Open-Meteo)';
    elements.controlBoxProviderStatus.style.borderColor = '#00e676';
    elements.controlBoxProviderStatus.style.color = '#00e676';
    elements.mapEngineBadge.textContent = 'Engine: Leaflet (OpenStreetMap Dark)';
  }
}

// ====================================================================
// Map System: Dual Leaflet & Google Maps Embedded Engines
// ====================================================================
function initMapSystem() {
  appLog('MAP', `Initializing map system. Provider=${state.activeProvider}, GoogleKey=${Boolean(state.googleMapsApiKey)}`);
  if (state.activeProvider === 'google' && state.googleMapsApiKey) {
    loadGoogleMapsApi(() => {
      initGoogleMap();
    });
  } else {
    initLeafletMap();
  }
}

function initLeafletMap() {
  state.mapEngine = 'leaflet';
  const container = document.getElementById('map');
  container.innerHTML = ''; // Clear any previous instance

  appLog('MAP-LEAFLET', 'Mounting Leaflet embedded map on #map container...');
  leafletMap = L.map('map', {
    zoomControl: true,
    attributionControl: false,
  }).setView([25.85, 91.85], 9);

  // OpenStreetMap Standard Tiles (100% Free, Zero Key, No Watermark)
  // Styled with dark telemetry filter via CSS (.leaflet-tile-pane .leaflet-tile)
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a> contributors',
  }).addTo(leafletMap);

  // Custom Car Marker Icon
  const carIcon = L.divIcon({
    className: 'custom-car-marker',
    html: `
      <div style="
        width: 28px;
        height: 28px;
        background: #00e5ff;
        border: 2px solid #ffffff;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 14px;
        box-shadow: 0 0 16px #00e5ff, 0 0 6px #ffffff;
      ">🚗</div>
    `,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  });

  leafletCarMarker = L.marker([25.85, 91.85], { icon: carIcon, zIndexOffset: 1000 }).addTo(leafletMap);
  appLog('MAP-LEAFLET', 'Leaflet map initialized successfully with OpenStreetMap Dark Tiles at [25.85, 91.85].');
}

function loadGoogleMapsApi(callback) {
  if (window.google && window.google.maps) {
    appLog('MAP-GOOGLE', 'Google Maps JS API already loaded in window.');
    callback();
    return;
  }
  appLog('MAP-GOOGLE', 'Injecting Google Maps JavaScript API script tag...');
  const script = document.createElement('script');
  script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(state.googleMapsApiKey)}&libraries=places,geometry`;
  script.async = true;
  script.defer = true;
  script.onload = () => {
    appLog('MAP-GOOGLE', 'Google Maps JS SDK loaded successfully.');
    callback();
  };
  script.onerror = () => {
    appWarn('MAP-GOOGLE', 'Google Maps JS API failed to load; falling back to OpenStreetMap Leaflet.');
    showBanner('Google Maps JS API load failed. Reverting to zero-key open-source Leaflet map.', 'warning');
    initLeafletMap();
  };
  document.head.appendChild(script);
}

function initGoogleMap() {
  state.mapEngine = 'google';
  const container = document.getElementById('map');
  container.innerHTML = '';

  const mapOptions = {
    zoom: 9,
    center: { lat: 25.85, lng: 91.85 },
    mapTypeId: 'roadmap',
    disableDefaultUI: false,
    zoomControl: true,
    mapTypeControl: false,
    streetViewControl: false,
    fullscreenControl: false,
    styles: [
      { elementType: 'geometry', stylers: [{ color: '#161d28' }] },
      { elementType: 'labels.text.stroke', stylers: [{ color: '#161d28' }] },
      { elementType: 'labels.text.fill', stylers: [{ color: '#8b9bb4' }] },
      { featureType: 'administrative.locality', elementType: 'labels.text.fill', stylers: [{ color: '#00e5ff' }] },
      { featureType: 'road', elementType: 'geometry', stylers: [{ color: '#263242' }] },
      { featureType: 'road', elementType: 'geometry.stroke', stylers: [{ color: '#1e2633' }] },
      { featureType: 'road', elementType: 'labels.text.fill', stylers: [{ color: '#9ca3af' }] },
      { featureType: 'road.highway', elementType: 'geometry', stylers: [{ color: '#374151' }] },
      { featureType: 'water', elementType: 'geometry', stylers: [{ color: '#0d131a' }] },
    ],
  };

  googleMap = new google.maps.Map(container, mapOptions);

  googleCarMarker = new google.maps.Marker({
    position: { lat: 25.85, lng: 91.85 },
    map: googleMap,
    title: 'Current Vehicle Position',
    icon: {
      url: 'data:image/svg+xml;charset=UTF-8,' + encodeURIComponent(`
        <svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
          <circle cx="16" cy="16" r="14" fill="#00e5ff" stroke="#ffffff" stroke-width="2"/>
          <text x="16" y="21" font-size="14" text-anchor="middle" fill="#000">🚗</text>
        </svg>
      `),
      scaledSize: new google.maps.Size(32, 32),
      anchor: new google.maps.Point(16, 16),
    },
    zIndex: 1000,
  });
}

function clearMapLayers() {
  if (state.mapEngine === 'leaflet' && leafletMap) {
    leafletRoutePolylines.forEach(layer => leafletMap.removeLayer(layer));
    leafletRoutePolylines = [];
    if (leafletOriginMarker) leafletMap.removeLayer(leafletOriginMarker);
    if (leafletDestMarker) leafletMap.removeLayer(leafletDestMarker);
  } else if (state.mapEngine === 'google' && googleMap) {
    googleRoutePolylines.forEach(poly => poly.setMap(null));
    googleRoutePolylines = [];
    if (googleOriginMarker) googleOriginMarker.setMap(null);
    if (googleDestMarker) googleDestMarker.setMap(null);
  }
}

function renderRouteOnMap(payload) {
  clearMapLayers();

  const coords = payload.coordinates; // [[lon, lat], ...]
  const grads = payload.gradients_pct;
  const dists = payload.distances_km;
  const elevs = payload.elevations_m;
  const segments = payload.physics.segment_details || [];

  if (coords.length < 2) return;

  if (state.mapEngine === 'google' && googleMap) {
    renderRouteOnGoogleMap(coords, grads, dists, elevs, segments, payload.meta);
  } else {
    renderRouteOnLeafletMap(coords, grads, dists, elevs, segments, payload.meta);
  }
}

function getTerrainColorByGrade(grad) {
  if (grad < -1.5) {
    return '#00e676'; // Downhill / Regen (Green)
  } else if (grad > 5.0) {
    return '#ef4444'; // Steep climb (Red)
  } else if (grad >= 1.5) {
    return '#f59e0b'; // Climb (Orange)
  }
  return '#38bdf8';   // Flat (Slate/Cyan/Blue)
}

function renderRouteOnLeafletMap(coords, grads, dists, elevs, segments, meta) {
  const latLngs = coords.map(c => [c[1], c[0]]);

  // Render colored segment polylines with hover/click inspection
  for (let i = 0; i < latLngs.length - 1; i++) {
    const p1 = latLngs[i];
    const p2 = latLngs[i + 1];
    const grad = grads[i + 1] !== undefined ? grads[i + 1] : 0;
    const segColor = getTerrainColorByGrade(grad);
    const segData = segments[i] || {};

    const poly = L.polyline([p1, p2], {
      color: segColor,
      weight: 6,
      opacity: 0.9,
    }).addTo(leafletMap);

    const tooltipContent = `
      <div style="font-family:'Space Grotesk',sans-serif;font-size:12px;line-height:1.4;">
        <strong style="color:${segColor};">${segData.terrain_classification || 'Segment ' + (i+1)}</strong><br/>
        Distance: <b>${(dists[i+1] || 0).toFixed(2)} km</b><br/>
        Altitude: <b>${Math.round(elevs[i+1] || 0)} m</b><br/>
        Slope: <b>${grad > 0 ? '+' : ''}${grad.toFixed(1)}%</b><br/>
        Status: <b>${segData.inverter_status || (grad < -1.5 ? 'CHARGING' : 'CONSUMING')}</b><br/>
        Energy Delta: <b>${segData.net_energy_wh !== undefined ? segData.net_energy_wh + ' Wh' : '--'}</b>
      </div>
    `;

    poly.bindTooltip(tooltipContent, { sticky: true, className: 'custom-map-tooltip' });

    poly.on('click', () => {
      const dM = (dists[i + 1] || 0) * 1000;
      updateScrubberPosition(dM);
    });

    leafletRoutePolylines.push(poly);
  }

  // Origin pin (green dot)
  leafletOriginMarker = L.circleMarker(latLngs[0], {
    radius: 8,
    fillColor: '#00e676',
    color: '#ffffff',
    weight: 2,
    opacity: 1,
    fillOpacity: 1,
  }).addTo(leafletMap).bindPopup(`<b>🟢 Origin:</b> ${escapeHtml(meta.origin_name)}`);

  // Destination pin (red dot)
  leafletDestMarker = L.circleMarker(latLngs[latLngs.length - 1], {
    radius: 8,
    fillColor: '#ef4444',
    color: '#ffffff',
    weight: 2,
    opacity: 1,
    fillOpacity: 1,
  }).addTo(leafletMap).bindPopup(`<b>🏁 Destination:</b> ${escapeHtml(meta.destination_name)}`);

  // Set car position at start
  leafletCarMarker.setLatLng(latLngs[0]);

  // Fit bounds smoothly inside page
  const bounds = L.latLngBounds(latLngs);
  leafletMap.fitBounds(bounds, { padding: [35, 35] });
}

function renderRouteOnGoogleMap(coords, grads, dists, elevs, segments, meta) {
  const gLatLngs = coords.map(c => new google.maps.LatLng(c[1], c[0]));
  const infoWindow = new google.maps.InfoWindow();

  for (let i = 0; i < gLatLngs.length - 1; i++) {
    const p1 = gLatLngs[i];
    const p2 = gLatLngs[i + 1];
    const grad = grads[i + 1] !== undefined ? grads[i + 1] : 0;
    const segColor = getTerrainColorByGrade(grad);
    const segData = segments[i] || {};

    const poly = new google.maps.Polyline({
      path: [p1, p2],
      strokeColor: segColor,
      strokeOpacity: 0.9,
      strokeWeight: 6,
      map: googleMap,
    });

    poly.addListener('mouseover', (e) => {
      const content = `
        <div style="font-family:'Space Grotesk',sans-serif;font-size:12px;color:#111;padding:4px;">
          <strong style="color:${segColor === '#38bdf8' ? '#0077b6' : segColor};">${segData.terrain_classification || 'Segment ' + (i+1)}</strong><br/>
          Dist: <b>${(dists[i+1] || 0).toFixed(2)} km</b> | Alt: <b>${Math.round(elevs[i+1] || 0)} m</b><br/>
          Grade: <b>${grad > 0 ? '+' : ''}${grad.toFixed(1)}%</b><br/>
          Status: <b>${segData.inverter_status || (grad < -1.5 ? 'CHARGING' : 'CONSUMING')}</b><br/>
          Energy: <b>${segData.net_energy_wh !== undefined ? segData.net_energy_wh + ' Wh' : '--'}</b>
        </div>
      `;
      infoWindow.setContent(content);
      infoWindow.setPosition(e.latLng);
      infoWindow.open(googleMap);
    });

    poly.addListener('mouseout', () => {
      infoWindow.close();
    });

    poly.addListener('click', () => {
      const dM = (dists[i + 1] || 0) * 1000;
      updateScrubberPosition(dM);
    });

    googleRoutePolylines.push(poly);
  }

  // Origin Marker
  googleOriginMarker = new google.maps.Marker({
    position: gLatLngs[0],
    map: googleMap,
    title: `Origin: ${meta.origin_name}`,
    icon: {
      path: google.maps.SymbolPath.CIRCLE,
      scale: 8,
      fillColor: '#00e676',
      fillOpacity: 1,
      strokeColor: '#ffffff',
      strokeWeight: 2,
    },
  });

  // Destination Marker
  googleDestMarker = new google.maps.Marker({
    position: gLatLngs[gLatLngs.length - 1],
    map: googleMap,
    title: `Destination: ${meta.destination_name}`,
    icon: {
      path: google.maps.SymbolPath.CIRCLE,
      scale: 8,
      fillColor: '#ef4444',
      fillOpacity: 1,
      strokeColor: '#ffffff',
      strokeWeight: 2,
    },
  });

  googleCarMarker.setPosition(gLatLngs[0]);

  const bounds = new google.maps.LatLngBounds();
  gLatLngs.forEach(pt => bounds.extend(pt));
  googleMap.fitBounds(bounds, { top: 35, right: 35, bottom: 35, left: 35 });
}

function updateCarMarkerPosition(lat, lon) {
  if (state.mapEngine === 'google' && googleCarMarker) {
    googleCarMarker.setPosition(new google.maps.LatLng(lat, lon));
  } else if (leafletCarMarker) {
    leafletCarMarker.setLatLng([lat, lon]);
  }
}

// ====================================================================
// Real-Time Synchronized Analytical Graphs (Chart.js)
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
        backgroundColor: '#151d28',
        titleColor: '#00e5ff',
        bodyColor: '#f0f6fc',
        borderColor: '#2d3f54',
        borderWidth: 1,
      },
    },
    scales: {
      x: {
        grid: { color: '#1e2633' },
        ticks: { color: '#8b9bb4', font: { family: 'JetBrains Mono', size: 10 } },
        title: { display: true, text: 'Distance along route (km)', color: '#8b9bb4', font: { size: 10 } },
      },
      y: {
        grid: { color: '#1e2633' },
        ticks: { color: '#8b9bb4', font: { family: 'JetBrains Mono', size: 10 } },
      },
    },
  };

  // Chart 1: Energy Consumption vs. Energy Regeneration (Wh)
  const ctxEnergy = document.getElementById('energyRegenChart').getContext('2d');
  energyRegenChart = new Chart(ctxEnergy, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Power Draw (Wh)',
          data: [],
          borderColor: '#f59e0b',
          backgroundColor: 'rgba(245, 158, 11, 0.12)',
          fill: true,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.1,
          yAxisID: 'yWh',
        },
        {
          label: 'Regen Recovery (Wh)',
          data: [],
          borderColor: '#00e676',
          backgroundColor: 'rgba(0, 230, 118, 0.15)',
          fill: true,
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.1,
          yAxisID: 'yWh',
        },
      ],
    },
    options: {
      ...chartDefaults,
      onClick: (e) => handleChartClick(e, energyRegenChart),
      scales: {
        ...chartDefaults.scales,
        yWh: {
          type: 'linear',
          position: 'left',
          grid: { color: '#1e2633' },
          ticks: { color: '#f59e0b', font: { family: 'JetBrains Mono', size: 10 } },
          title: { display: true, text: 'Segment Energy (Wh)', color: '#f59e0b', font: { size: 10 } },
        },
      },
    },
  });

  // Chart 2: Elevation Profile & Battery SoC (%)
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
          yAxisID: 'yElev',
        },
        {
          label: 'Battery SoC (%)',
          data: [],
          borderColor: '#10b981',
          borderWidth: 2,
          pointRadius: 0,
          tension: 0.1,
          yAxisID: 'ySoC',
        },
      ],
    },
    options: {
      ...chartDefaults,
      onClick: (e) => handleChartClick(e, elevationChart),
      scales: {
        ...chartDefaults.scales,
        yElev: {
          type: 'linear',
          position: 'left',
          grid: { color: '#1e2633' },
          ticks: { color: '#00e5ff', font: { family: 'JetBrains Mono', size: 10 } },
          title: { display: true, text: 'Elevation (m)', color: '#00e5ff', font: { size: 10 } },
        },
        ySoC: {
          type: 'linear',
          position: 'right',
          min: 0,
          max: 100,
          grid: { drawOnChartArea: false },
          ticks: { color: '#10b981', font: { family: 'JetBrains Mono', size: 10 } },
          title: { display: true, text: 'Battery SoC (%)', color: '#10b981', font: { size: 10 } },
        },
      },
    },
  });
}

function handleChartClick(event, chartInstance) {
  if (!state.routePayload || !chartInstance) return;
  const points = chartInstance.getElementsAtEventForMode(event, 'index', { intersect: false }, true);
  if (points.length > 0) {
    const idx = points[0].index;
    const distKm = state.routePayload.distances_km[idx] || 0;
    updateScrubberPosition(distKm * 1000);
  }
}

function updateCharts(payload) {
  const dists = payload.distances_km;
  const elevs = payload.elevations_m;
  const soc = payload.physics.soc_pct;
  const segments = payload.physics.segment_details || [];

  // Align energy Wh series for Chart 1 (length N)
  const consumedWhSeries = [0];
  const regenWhSeries = [0];

  segments.forEach(seg => {
    const wh = seg.energy_wh || 0;
    const rWh = seg.regen_wh || 0;
    consumedWhSeries.push(wh > 0 ? wh : 0);
    regenWhSeries.push(rWh > 0 ? rWh : 0);
  });

  // Update Energy Consumption vs Regen Chart
  energyRegenChart.data.labels = dists;
  energyRegenChart.data.datasets[0].data = consumedWhSeries;
  energyRegenChart.data.datasets[1].data = regenWhSeries;
  energyRegenChart.update();

  // Update Elevation & Battery SoC Chart
  elevationChart.data.labels = dists;
  elevationChart.data.datasets[0].data = elevs;
  elevationChart.data.datasets[1].data = soc;
  elevationChart.update();
}

// ====================================================================
// Telemetry HUD & Scrubber Synchronization
// ====================================================================
function updateScrubberPosition(distanceM) {
  if (!state.routePayload) return;

  const totalM = state.totalDistanceM;
  state.currentDistanceM = Math.max(0, Math.min(distanceM, totalM));

  // Sync range slider
  const pct = totalM > 0 ? (state.currentDistanceM / totalM) * 100 : 0;
  elements.distanceScrubber.value = pct;

  // Move vehicle marker on Map
  const dArr = state.routePayload.distances_km.map(d => d * 1000);
  const coords = state.routePayload.coordinates;
  const currIdx = findNearestIndex(dArr, state.currentDistanceM);
  const coord = coords[currIdx];
  if (coord) {
    updateCarMarkerPosition(coord[1], coord[0]);
  }

  // Sync HUD telemetry
  updateHudTelemetry(state.currentDistanceM, currIdx);

  // Sync lookahead cards
  updateLookaheadCards(state.currentDistanceM);
}

function updateHudTelemetry(currentM, pointIdx) {
  const payload = state.routePayload;
  if (!payload) return;

  const dArr = payload.distances_km.map(d => d * 1000);
  const totalM = state.totalDistanceM;
  const progressPct = totalM > 0 ? ((currentM / totalM) * 100).toFixed(1) : '0.0';
  const currDistKm = (currentM / 1000).toFixed(2);

  // Readouts
  elements.hudPositionDist.textContent = currDistKm;
  elements.hudTotalDist.textContent = `/ ${(totalM / 1000).toFixed(1)} km`;
  elements.hudProgressPct.textContent = `${progressPct}%`;

  const coords = payload.coordinates;
  const c = coords[pointIdx] || [0, 0];
  elements.hudCoords.textContent = `${c[1].toFixed(4)}, ${c[0].toFixed(4)}`;

  const currElev = interpolateValue(dArr, payload.elevations_m, currentM);
  elements.hudAltitude.textContent = `${Math.round(currElev)} m`;

  // Segment index corresponds to max(0, pointIdx - 1)
  const segIdx = Math.max(0, Math.min(pointIdx - 1, (payload.physics.segment_details || []).length - 1));
  const seg = (payload.physics.segment_details || [])[segIdx] || {};

  const grad = seg.gradient_pct !== undefined ? seg.gradient_pct : (payload.gradients_pct[pointIdx] || 0);
  elements.hudRoadGrade.textContent = `${grad > 0 ? '+' : ''}${grad.toFixed(1)}%`;

  // Dynamic Terrain Classification
  const terrainClass = seg.terrain_classification || classifyTerrain(grad);
  elements.hudTerrainBadge.textContent = terrainClass;
  elements.hudTerrainBadge.className = `terrain-pill terrain-${terrainClass.toLowerCase().replace(/\s+/g, '-')}`;

  // Live Inverter Status (CHARGING vs CONSUMING)
  const pBattKw = seg.battery_power_kw !== undefined ? seg.battery_power_kw : (payload.physics.power_kw[pointIdx] || 0);
  const isCharging = seg.inverter_status === 'CHARGING / REGENERATING' || pBattKw < 0;

  if (isCharging) {
    elements.hudInverterStatus.className = 'inverter-pill inverter-charging';
    elements.hudInverterText.textContent = 'CHARGING / REGENERATING';
  } else {
    elements.hudInverterStatus.className = 'inverter-pill inverter-consuming';
    elements.hudInverterText.textContent = 'CONSUMING / DISCHARGING';
  }

  // Power rate
  elements.hudPowerKw.textContent = `${Math.abs(pBattKw).toFixed(1)} kW`;
  elements.hudPowerW.textContent = `${Math.round(Math.abs(pBattKw) * 1000)} W`;

  // Cumulative energy
  const cumEnergyKwh = seg.cumulative_energy_kwh || 0;
  const cumRegenKwh = seg.cumulative_regen_kwh || 0;
  elements.hudConsumedKwh.textContent = cumEnergyKwh > 0 ? cumEnergyKwh.toFixed(2) : '0.00';
  elements.hudRegenKwh.textContent = cumRegenKwh.toFixed(2);
  elements.hudNetEnergyWh.textContent = `${Math.round((cumEnergyKwh - cumRegenKwh) * 1000)} Wh`;

  // Battery SoC
  const currSoc = interpolateValue(dArr, payload.physics.soc_pct, currentM);
  elements.hudSocPct.textContent = `${currSoc.toFixed(1)}%`;
  elements.hudSocBar.style.width = `${Math.max(0, Math.min(100, currSoc))}%`;
  elements.hudArrivalSocEst.textContent = `${payload.physics.summary.arrival_soc_pct.toFixed(1)}%`;

  // Scrubber readouts
  elements.scrubDistVal.textContent = `${currDistKm} km`;
  elements.scrubElevVal.textContent = `${Math.round(currElev)} m`;
  elements.scrubSocVal.textContent = `${currSoc.toFixed(1)}%`;

  // Segment Inspector
  elements.segmentInspector.classList.remove('hidden');
  elements.inspDist.textContent = `${currDistKm} km`;
  elements.inspElev.textContent = `${Math.round(currElev)} m`;
  elements.inspGrade.textContent = `${grad > 0 ? '+' : ''}${grad.toFixed(1)}%`;
  elements.inspType.textContent = terrainClass;
  elements.inspDelta.textContent = `${seg.net_energy_wh !== undefined ? seg.net_energy_wh : 0} Wh`;
}

function classifyTerrain(grad) {
  if (grad > 5.0) return 'Steep Climb';
  if (grad >= 1.5) return 'Climb';
  if (grad >= -1.5) return 'Flat';
  if (grad >= -5.0) return 'Downhill';
  return 'Steep Downhill';
}

function updateLookaheadCards(currentM) {
  const payload = state.routePayload;
  if (!payload) return;

  const dArr = payload.distances_km.map(d => d * 1000);
  const hArr = payload.elevations_m;
  const pArr = payload.physics.power_kw;
  const rArr = payload.physics.regen_kw;
  const maxMotorKw = payload.physics.summary.vehicle.max_motor_power_kw || 105;

  const w250 = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 250);
  const w500 = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 500);
  const w1km = computeWindowMetrics(dArr, hArr, pArr, rArr, maxMotorKw, currentM, 1000);

  renderWindowCard('w250', w250);
  renderWindowCard('w500', w500);
  renderWindowCard('w1km', w1km);

  const activeWin = (w250.severity === 'warning' || w250.severity === 'positive') ? w250 : w500;
  elements.adviceTitle.textContent = activeWin.title;
  elements.adviceText.textContent = activeWin.text;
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

  let type = 'Flat';
  let severity = 'info';
  let title = `Flat Terrain Ahead (${windowM}m)`;
  let text = `Steady level road ahead. Low motor power (~${Math.round(peakP)} kW). Optimal battery cruising range.`;

  if (avgGrade > 5.0) {
    type = 'Steep Climb';
    severity = 'warning';
    title = `Steep Climb Ahead (+${Math.round(netDeltaH)}m)`;
    text = `Steep ${avgGrade.toFixed(1)}% grade ahead. Peak motor demand (~${Math.round(peakP)} kW, ${motorLoad}% load). Maintain steady throttle.`;
  } else if (avgGrade >= 1.5) {
    type = 'Climb';
    severity = 'caution';
    title = `Moderate Climb Ahead (+${Math.round(netDeltaH)}m)`;
    text = `Ascending ${avgGrade.toFixed(1)}% incline. Estimated power ~${Math.round(peakP)} kW (${motorLoad}% capacity).`;
  } else if (avgGrade < -5.0) {
    type = 'Steep Downhill';
    severity = 'positive';
    title = `Steep Downhill Ahead (${windowM}m)`;
    text = `Steep ${Math.abs(avgGrade).toFixed(1)}% downhill. High regenerative braking potential (~${Math.round(peakR)} kW, ~${regenWh} Wh). Ease accelerator to recharge.`;
  } else if (avgGrade <= -1.5) {
    type = 'Downhill';
    severity = 'positive';
    title = `Downhill Descent (${windowM}m)`;
    text = `Descent (${avgGrade.toFixed(1)}%). Moderate regenerative braking available (~${Math.round(peakR)} kW).`;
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

// ====================================================================
// Playback Simulation Loop
// ====================================================================
function startSimulation() {
  if (!state.routePayload) {
    appWarn('SIMULATOR', 'Cannot start simulation: no route is currently analyzed.');
    showBanner('Please analyze a route first before starting the driving simulator.', 'warning');
    return;
  }
  if (state.isPlaying) return;
  state.isPlaying = true;
  appLog('SIMULATOR', `Driving simulation started at speed ${state.playSpeed}x.`);
  elements.playPauseBtn.textContent = '⏸ Pause';
  elements.hudTrackingMode.textContent = `SIMULATOR RUNNING (${state.playSpeed}x)`;
  elements.hudTrackingMode.className = 'badge badge-live';
  state.lastAnimTime = performance.now();

  function step(time) {
    if (!state.isPlaying) return;
    const dt = (time - state.lastAnimTime) / 1000;
    state.lastAnimTime = time;

    // Base speed: 60 km/h = 16.67 m/s * speed multiplier
    const speedMs = (60 / 3.6) * state.playSpeed;
    const newDist = state.currentDistanceM + speedMs * dt;

    if (newDist >= state.totalDistanceM) {
      appLog('SIMULATOR', 'Simulation reached destination milestone (100%). Simulation finished.');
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
  if (state.isPlaying) {
    appLog('SIMULATOR', `Simulation paused at ${(state.currentDistanceM / 1000).toFixed(2)} km.`);
  }
  state.isPlaying = false;
  elements.playPauseBtn.textContent = '▶ Play';
  elements.hudTrackingMode.textContent = 'SIMULATOR READY';
  elements.hudTrackingMode.className = 'badge badge-simulated';
  if (state.animFrameId) {
    cancelAnimationFrame(state.animFrameId);
    state.animFrameId = null;
  }
}

// ====================================================================
// Live GPS Tracking Mode
// ====================================================================
function toggleLiveGpsTracking() {
  appLog('GPS-LIVE', `Toggle live GPS clicked. Currently active: ${state.isLiveGpsTracking}`);
  if (state.isLiveGpsTracking) {
    // Stop tracking
    if (state.gpsWatchId !== null) {
      navigator.geolocation.clearWatch(state.gpsWatchId);
      state.gpsWatchId = null;
    }
    state.isLiveGpsTracking = false;
    elements.trackGpsBtn.classList.remove('active');
    elements.trackGpsBtn.innerHTML = '<span class="gps-pulse"></span> 📍 Track My Live GPS';
    elements.hudTrackingMode.textContent = 'SIMULATOR READY';
    elements.hudTrackingMode.className = 'badge badge-simulated';
    appLog('GPS-LIVE', 'Live GPS tracking stopped.');
    showBanner('Live GPS tracking stopped. Returned to simulator mode.', 'info');
  } else {
    // Start tracking
    if (!navigator.geolocation) {
      appWarn('GPS-LIVE', 'Geolocation API not supported by browser.');
      showBanner('Geolocation is not supported by your browser.', 'error');
      return;
    }

    if (!state.routePayload) {
      appWarn('GPS-LIVE', 'Cannot start live GPS tracking without an active route.');
      showBanner('Please analyze a route first before starting live GPS tracking.', 'warning');
      return;
    }

    pauseSimulation();
    appLog('GPS-LIVE', 'Starting watchPosition with highAccuracy=true...');
    showBanner('Requesting device GPS position...', 'info');

    state.gpsWatchId = navigator.geolocation.watchPosition(
      (pos) => {
        state.isLiveGpsTracking = true;
        elements.trackGpsBtn.classList.add('active');
        elements.trackGpsBtn.innerHTML = '<span class="gps-pulse active"></span> 🟢 Live GPS Active';
        elements.hudTrackingMode.textContent = 'LIVE GPS CONNECTED';
        elements.hudTrackingMode.className = 'badge badge-live';

        const lat = pos.coords.latitude;
        const lon = pos.coords.longitude;
        const speed = pos.coords.speed !== null ? (pos.coords.speed * 3.6).toFixed(1) : '0.0';

        // Snap GPS coordinate to nearest point on route
        const snappedDistanceM = findNearestRouteDistance(lon, lat);
        appLog('GPS-LIVE', `Position fix: lat=${lat.toFixed(5)}, lon=${lon.toFixed(5)}, speed=${speed} km/h -> Snapped to ${(snappedDistanceM/1000).toFixed(2)} km`);
        updateScrubberPosition(snappedDistanceM);
        showBanner(null);
      },
      (err) => {
        appError('GPS-LIVE', `GPS Watch error: ${err.message}`, err);
        state.isLiveGpsTracking = false;
        elements.trackGpsBtn.classList.remove('active');
        elements.trackGpsBtn.innerHTML = '<span class="gps-pulse"></span> 📍 Track My Live GPS';
        showBanner(`GPS error: ${err.message}. Ensure location permissions are granted.`, 'error');
      },
      {
        enableHighAccuracy: true,
        maximumAge: 1000,
        timeout: 10000,
      }
    );
  }
}

function findNearestRouteDistance(targetLon, targetLat) {
  if (!state.routePayload) return 0;
  const coords = state.routePayload.coordinates;
  const dArr = state.routePayload.distances_km.map(d => d * 1000);

  let minDistSq = Infinity;
  let bestIdx = 0;

  for (let i = 0; i < coords.length; i++) {
    const dLon = coords[i][0] - targetLon;
    const dLat = coords[i][1] - targetLat;
    const distSq = dLon * dLon + dLat * dLat;
    if (distSq < minDistSq) {
      minDistSq = distSq;
      bestIdx = i;
    }
  }

  return dArr[bestIdx] || 0;
}

// ====================================================================
// "Use My GPS" Origin Quick-Fill
// ====================================================================
function handleUseMyGps() {
  appLog('GPS', '"Use My GPS" clicked by user.');
  if (!navigator.geolocation) {
    appWarn('GPS', 'Geolocation API not supported by browser.');
    showBanner('Geolocation is not supported by your browser.', 'error');
    return;
  }

  elements.useMyGpsBtn.disabled = true;
  elements.useMyGpsBtn.innerHTML = '<span class="gps-icon">⏳</span> Locating...';
  appLog('GPS', 'Requesting device position via navigator.geolocation.getCurrentPosition (highAccuracy=true)...');

  navigator.geolocation.getCurrentPosition(
    async (pos) => {
      const lat = pos.coords.latitude;
      const lon = pos.coords.longitude;
      const accuracy = pos.coords.accuracy;
      appLog('GPS', `Position acquired: lat=${lat.toFixed(5)}, lon=${lon.toFixed(5)}, accuracy=${accuracy}m`);

      try {
        appLog('GPS', `Reverse geocoding coordinates (${lat}, ${lon}) via /api/reverse-geocode...`);
        const res = await fetch(`/api/reverse-geocode?lat=${lat}&lon=${lon}`);
        let placeName = `GPS (${lat.toFixed(4)}, ${lon.toFixed(4)})`;
        if (res.ok) {
          const data = await res.json();
          placeName = data.display_name || data.name || placeName;
          appLog('GPS', `Reverse geocoded location name: "${placeName}"`);
        } else {
          appWarn('GPS', `Reverse geocode returned HTTP ${res.status}`);
        }

        elements.originInput.value = placeName;
        elements.clearOriginBtn.classList.remove('hidden');

        state.origin = {
          name: placeName.split(',')[0],
          display_name: placeName,
          lat: lat,
          lon: lon,
        };
        appLog('GPS', 'Origin state set to GPS position:', state.origin);
        showBanner(`Origin set to your GPS location: ${placeName}`, 'info');
      } catch (e) {
        appError('GPS', 'Reverse geocode fetch failed:', e);
        elements.originInput.value = `Current Location (${lat.toFixed(4)}, ${lon.toFixed(4)})`;
        state.origin = {
          name: 'My GPS Location',
          display_name: `Current Location (${lat.toFixed(4)}, ${lon.toFixed(4)})`,
          lat: lat,
          lon: lon,
        };
      } finally {
        elements.useMyGpsBtn.disabled = false;
        elements.useMyGpsBtn.innerHTML = '<span class="gps-icon">🎯</span> Use My GPS';
        updateConfirmButtonState();
      }
    },
    (err) => {
      appError('GPS', `Geolocation error (${err.code}): ${err.message}`, err);
      elements.useMyGpsBtn.disabled = false;
      elements.useMyGpsBtn.innerHTML = '<span class="gps-icon">🎯</span> Use My GPS';
      showBanner(`GPS Location denied or unavailable: ${err.message}`, 'warning');
    },
    { enableHighAccuracy: true, timeout: 8000 }
  );
}

// ====================================================================
// Autocomplete & Place Search (300ms Debounced)
// ====================================================================
function setupAutocomplete(inputEl, suggestionsEl, clearBtn, stateKey) {
  let debounceTimeout = null;

  inputEl.addEventListener('input', () => {
    const query = inputEl.value.trim();
    appLog('AUTOCOMPLETE', `User typing on ${stateKey}: "${query}"`);
    if (query.length > 0) {
      clearBtn.classList.remove('hidden');
    } else {
      clearBtn.classList.add('hidden');
      suggestionsEl.classList.add('hidden');
      state[stateKey] = null;
      appLog('AUTOCOMPLETE', `Cleared ${stateKey} state.`);
      updateConfirmButtonState();
      return;
    }

    clearTimeout(debounceTimeout);
    debounceTimeout = setTimeout(async () => {
      if (query.length < 2) return;
      appLog('AUTOCOMPLETE', `Debounced 300ms trigger: Querying /api/geocode for "${query}"...`);
      try {
        const res = await fetch(`/api/geocode?q=${encodeURIComponent(query)}&limit=5`);
        if (!res.ok) {
          appWarn('AUTOCOMPLETE', `Geocode returned HTTP ${res.status}`);
          return;
        }
        const places = await res.json();
        appLog('AUTOCOMPLETE', `Received ${places.length} places for "${query}":`, places);
        renderSuggestions(places, suggestionsEl, inputEl, stateKey);
      } catch (e) {
        appError('AUTOCOMPLETE', 'Geocode autocomplete error:', e);
      }
    }, 300);
  });

  clearBtn.addEventListener('click', () => {
    appLog('AUTOCOMPLETE', `Clear button clicked for ${stateKey}.`);
    inputEl.value = '';
    clearBtn.classList.add('hidden');
    suggestionsEl.classList.add('hidden');
    state[stateKey] = null;
    updateConfirmButtonState();
  });
}

function renderSuggestions(places, suggestionsEl, inputEl, stateKey) {
  suggestionsEl.innerHTML = '';
  if (!places || places.length === 0) {
    appLog('AUTOCOMPLETE', `No suggestion items to render for ${stateKey}.`);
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
      appLog('AUTOCOMPLETE', `Place selected for ${stateKey}: "${place.display_name}" [lon: ${place.lon}, lat: ${place.lat}]`);
      inputEl.value = place.display_name;
      state[stateKey] = place;
      suggestionsEl.classList.add('hidden');
      updateConfirmButtonState();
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
});

function updateConfirmButtonState() {
  const hasOrigin = state.origin && state.origin.lat !== undefined && state.origin.lon !== undefined;
  const hasDest = state.destination && state.destination.lat !== undefined && state.destination.lon !== undefined;

  if (hasOrigin && hasDest) {
    elements.predictBtn.disabled = false;
    elements.selectionStatusDot.className = 'status-dot-ready';
    elements.selectionStatusText.textContent = `Ready: ${state.origin.name} ➔ ${state.destination.name}`;
  } else {
    elements.predictBtn.disabled = true;
    elements.selectionStatusDot.className = 'status-dot-pending';
    if (!hasOrigin && !hasDest) {
      elements.selectionStatusText.textContent = 'Select both Origin and Destination to unlock analysis.';
    } else if (!hasOrigin) {
      elements.selectionStatusText.textContent = 'Please select Origin location or click "Use My GPS".';
    } else {
      elements.selectionStatusText.textContent = 'Please select Destination location.';
    }
  }
}

// ====================================================================
// Route Prediction Pipeline
// ====================================================================
async function runPrediction(params = {}) {
  appLog('PREDICT', 'Initiating route prediction pipeline with params:', params);
  const startTime = performance.now();
  showBanner(null);
  elements.predictBtn.disabled = true;
  elements.predictBtn.innerHTML = '<span class="btn-icon">⏳</span> Computing Dynamics...';

  try {
    const isDemo = params.is_demo || false;
    const demoType = params.demo_type || 'hilly';

    const presetId = elements.presetSelect.value;
    const massKg = parseFloat(elements.paramMass.value) || 1475;
    const batteryCapacity = parseFloat(elements.paramCapacity.value) || 40.5;
    const initialSoc = parseFloat(elements.socSlider.value) || 90;
    const regenEfficiency = parseFloat(elements.paramRegenEff.value) || 65;
    const cruiseSpeed = parseFloat(elements.speedInput.value) || 70;

    let payloadBody = {
      preset_id: presetId,
      custom_mass_kg: massKg,
      custom_battery_capacity_kwh: batteryCapacity,
      initial_soc_pct: initialSoc,
      custom_regen_efficiency: regenEfficiency,
      cruise_speed_kmh: cruiseSpeed,
    };

    if (isDemo) {
      payloadBody.is_demo = true;
      payloadBody.demo_type = demoType;
      appLog('PREDICT', `Using offline demo route preset: "${demoType}"`);
    } else {
      if (!state.origin || !state.destination) {
        appWarn('PREDICT', 'Prediction blocked: Origin or Destination missing.', { origin: state.origin, destination: state.destination });
        showBanner('Please select valid origin and destination locations.', 'warning');
        return;
      }
      payloadBody.origin_lon = state.origin.lon;
      payloadBody.origin_lat = state.origin.lat;
      payloadBody.dest_lon = state.destination.lon;
      payloadBody.dest_lat = state.destination.lat;
      payloadBody.origin_name = state.origin.name;
      payloadBody.dest_name = state.destination.name;
      appLog('PREDICT', `Routing from "${state.origin.display_name}" (${state.origin.lat}, ${state.origin.lon}) to "${state.destination.display_name}" (${state.destination.lat}, ${state.destination.lon})`);
    }

    appLog('PREDICT', 'POST /api/predict dispatching payload:', payloadBody);
    const response = await fetch('/api/predict', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payloadBody),
    });

    appLog('PREDICT', `HTTP ${response.status} response received. Parsing JSON...`);
    const data = await response.json();

    if (!response.ok || data.error) {
      throw new Error(data.error || 'Failed to predict route energy');
    }

    const elapsed = ((performance.now() - startTime) / 1000).toFixed(2);
    appLog('PREDICT', `Route prediction calculated in ${elapsed}s! Summary:`, {
      distance_km: data.meta.total_distance_km,
      waypoints: data.elevations_m.length,
      net_energy_kwh: data.physics.summary.terrain_energy_kwh,
      regen_kwh: data.physics.summary.total_regen_kwh,
      arrival_soc: `${data.physics.summary.arrival_soc_pct}%`,
      ascent_m: data.physics.summary.total_ascent_m,
      descent_m: data.physics.summary.total_descent_m,
    });

    state.routePayload = data;
    state.totalDistanceM = data.distances_km[data.distances_km.length - 1] * 1000;
    state.currentDistanceM = 0;

    // Pause any prior simulation loop
    pauseSimulation();

    // Render components
    appLog('PREDICT', 'Rendering route polylines on map...');
    renderRouteOnMap(data);
    appLog('PREDICT', 'Updating dual synchronized analytical charts...');
    updateCharts(data);
    appLog('PREDICT', 'Populating engineering KPIs...');
    populateKPIs(data);
    appLog('PREDICT', 'Evaluating route safety warnings...');
    renderRouteWarnings(data);

    // Update scrubber bounds and reset position
    elements.scrubTotalDist.textContent = `${data.meta.total_distance_km} km`;
    updateScrubberPosition(0);

    // Active provider update
    updateProviderUI();

    if (data.meta.fallback_warning) {
      appWarn('PREDICT', 'Provider fallback warning:', data.meta.fallback_warning);
      showBanner(data.meta.fallback_warning, 'warning');
    }
    appLog('PREDICT', 'Route analysis pipeline complete! All views ready.');

  } catch (err) {
    appError('PREDICT', 'Error during route energy prediction:', err);
    showBanner(err.message, 'error');
  } finally {
    elements.predictBtn.disabled = false;
    elements.predictBtn.innerHTML = '<span class="btn-icon">⚡</span> Confirm & Analyze Route';
    updateConfirmButtonState();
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
      message: `Projected battery exhaustion at km ${dists[depletedIdx].toFixed(1)}. En-route DC fast-charging required.`,
    });
  } else if (soc[soc.length - 1] < 15.0) {
    warnings.push({
      severity: 'warning',
      icon: '⚠️',
      title: 'Low Arrival Battery Warning',
      message: `Projected arrival SoC is ${soc[soc.length - 1].toFixed(1)}% (< 15%). Plan for destination charging.`,
    });
  }

  // Steepest Climb Hotspot
  const maxGrad = Math.max(...grads);
  if (maxGrad >= 5.0) {
    const idx = grads.indexOf(maxGrad);
    warnings.push({
      severity: 'caution',
      icon: '⛰️',
      title: `Steep Climb Hotspot: ${maxGrad.toFixed(1)}% Grade`,
      message: `Peak incline near km ${dists[idx].toFixed(1)} (Altitude ${Math.round(elevs[idx])}m). High tractive load.`,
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

// ====================================================================
// Event Listeners & UI Controls
// ====================================================================
function setupEventListeners() {
  // Autocomplete
  setupAutocomplete(elements.originInput, elements.originSuggestions, elements.clearOriginBtn, 'origin');
  setupAutocomplete(elements.destInput, elements.destSuggestions, elements.clearDestBtn, 'destination');

  // "Use My GPS"
  elements.useMyGpsBtn.addEventListener('click', handleUseMyGps);

  // Swap button
  elements.swapBtn.addEventListener('click', () => {
    appLog('CONTROL', 'Swap Origin/Destination clicked.');
    const tempText = elements.originInput.value;
    elements.originInput.value = elements.destInput.value;
    elements.destInput.value = tempText;

    const tempState = state.origin;
    state.origin = state.destination;
    state.destination = tempState;

    if (elements.originInput.value) elements.clearOriginBtn.classList.remove('hidden');
    else elements.clearOriginBtn.classList.add('hidden');

    if (elements.destInput.value) elements.clearDestBtn.classList.remove('hidden');
    else elements.clearDestBtn.classList.add('hidden');

    appLog('CONTROL', 'Swapped Origin and Destination:', { origin: state.origin, destination: state.destination });
    updateConfirmButtonState();
  });

  // Quick Corridor buttons
  document.querySelectorAll('.btn-corridor').forEach(btn => {
    btn.addEventListener('click', (e) => {
      const orig = e.currentTarget.getAttribute('data-orig');
      const origLat = parseFloat(e.currentTarget.getAttribute('data-orig-lat'));
      const origLon = parseFloat(e.currentTarget.getAttribute('data-orig-lon'));
      const dest = e.currentTarget.getAttribute('data-dest');
      const destLat = parseFloat(e.currentTarget.getAttribute('data-dest-lat'));
      const destLon = parseFloat(e.currentTarget.getAttribute('data-dest-lon'));
      appLog('CONTROL', `Quick Corridor selected: "${orig}" ➔ "${dest}"`);

      elements.originInput.value = orig;
      elements.destInput.value = dest;
      elements.clearOriginBtn.classList.remove('hidden');
      elements.clearDestBtn.classList.remove('hidden');

      state.origin = { name: orig.split(',')[0], display_name: orig, lat: origLat, lon: origLon };
      state.destination = { name: dest.split(',')[0], display_name: dest, lat: destLat, lon: destLon };

      updateConfirmButtonState();
      runPrediction();
    });
  });

  // Toggle vehicle params drawer
  elements.toggleParamsBtn.addEventListener('click', () => {
    const isHidden = elements.paramsDrawer.classList.toggle('hidden');
    elements.paramsToggleArrow.style.transform = isHidden ? 'rotate(-90deg)' : 'rotate(0deg)';
    appLog('CONTROL', `Vehicle parameters drawer toggled: open=${!isHidden}`);
  });

  // Preset selector auto-updates default values
  elements.presetSelect.addEventListener('change', async (e) => {
    const selectedId = e.target.value;
    appLog('VEHICLE', `Preset selector changed to: "${selectedId}"`);
    try {
      const res = await fetch('/api/vehicle-presets');
      if (res.ok) {
        const data = await res.json();
        const p = data.presets.find(x => x.id === selectedId);
        if (p) {
          elements.paramMass.value = p.mass_kg;
          elements.paramCapacity.value = p.battery_capacity_kwh;
          elements.speedInput.value = p.default_cruise_speed_kmh;
          elements.paramRegenEff.value = Math.round(p.regen_efficiency * 100);
          elements.regenEffVal.textContent = `${Math.round(p.regen_efficiency * 100)}%`;
          appLog('VEHICLE', `Applied preset specs:`, p);
        }
      }
    } catch (err) {
      appError('VEHICLE', 'Error loading preset specs:', err);
    }
  });

  // Sliders readouts
  elements.socSlider.addEventListener('input', (e) => {
    elements.socVal.textContent = `${e.target.value}%`;
    appLog('VEHICLE', `Starting SoC adjusted to: ${e.target.value}%`);
  });

  elements.paramRegenEff.addEventListener('input', (e) => {
    elements.regenEffVal.textContent = `${e.target.value}%`;
    appLog('VEHICLE', `Regen efficiency adjusted to: ${e.target.value}%`);
  });

  // Confirm Route button
  elements.predictBtn.addEventListener('click', () => {
    appLog('CONTROL', 'User clicked "Confirm & Analyze Route" button.');
    runPrediction();
  });

  // GPS Tracking Toggle
  elements.trackGpsBtn.addEventListener('click', toggleLiveGpsTracking);

  // Scrubber controls
  elements.distanceScrubber.addEventListener('input', (e) => {
    pauseSimulation();
    const pct = parseFloat(e.target.value);
    const targetM = (pct / 100) * state.totalDistanceM;
    appLog('SCRUBBER', `User dragged distance scrubber to ${pct.toFixed(1)}% (${(targetM / 1000).toFixed(2)} km)`);
    updateScrubberPosition(targetM);
  });

  elements.playPauseBtn.addEventListener('click', () => {
    appLog('SIMULATOR', `Play/Pause button clicked. Currently playing: ${state.isPlaying}`);
    if (state.isPlaying) {
      pauseSimulation();
    } else {
      startSimulation();
    }
  });

  elements.resetScrubBtn.addEventListener('click', () => {
    appLog('SIMULATOR', 'Reset scrubber button clicked.');
    pauseSimulation();
    updateScrubberPosition(0);
  });

  elements.speedButtons.forEach(btn => {
    btn.addEventListener('click', (e) => {
      elements.speedButtons.forEach(b => b.classList.remove('active'));
      e.currentTarget.classList.add('active');
      state.playSpeed = parseFloat(e.currentTarget.getAttribute('data-speed')) || 1;
      appLog('SIMULATOR', `Playback speed multiplier set to: ${state.playSpeed}x`);
      if (state.isPlaying) {
        elements.hudTrackingMode.textContent = `SIMULATOR RUNNING (${state.playSpeed}x)`;
      }
    });
  });

  // Banner close
  elements.bannerClose.addEventListener('click', () => {
    showBanner(null);
  });

  // Settings Modal controls
  elements.openSettingsBtn.addEventListener('click', openSettingsModal);
  elements.closeSettingsBtn.addEventListener('click', closeSettingsModal);
  elements.cancelSettingsBtn.addEventListener('click', closeSettingsModal);
  elements.toggleKeyVisibility.addEventListener('click', () => {
    const type = elements.googleMapsApiKeyInput.type === 'password' ? 'text' : 'password';
    elements.googleMapsApiKeyInput.type = type;
  });

  elements.providerRadios.forEach(radio => {
    radio.addEventListener('change', (e) => {
      if (e.target.value === 'google') {
        elements.googleKeyInputGroup.classList.remove('hidden');
      } else {
        elements.googleKeyInputGroup.classList.add('hidden');
      }
    });
  });

  elements.testAndSaveSettingsBtn.addEventListener('click', saveAndApplySettings);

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

function openSettingsModal() {
  appLog('SETTINGS', 'Settings modal opened.');
  elements.settingsModal.classList.remove('hidden');
  elements.modalStatusMsg.classList.add('hidden');
  elements.googleMapsApiKeyInput.value = state.googleMapsApiKey || '';

  const targetRadio = document.querySelector(`input[name="providerOption"][value="${state.activeProvider}"]`);
  if (targetRadio) targetRadio.checked = true;

  if (state.activeProvider === 'google') {
    elements.googleKeyInputGroup.classList.remove('hidden');
  } else {
    elements.googleKeyInputGroup.classList.add('hidden');
  }
}

function closeSettingsModal() {
  appLog('SETTINGS', 'Settings modal closed.');
  elements.settingsModal.classList.add('hidden');
}

async function saveAndApplySettings() {
  const selectedProvider = document.querySelector('input[name="providerOption"]:checked').value;
  const key = elements.googleMapsApiKeyInput.value.trim();
  appLog('SETTINGS', `Save & Apply clicked: provider=${selectedProvider}, keyLength=${key.length}`);

  if (selectedProvider === 'google' && !key) {
    appWarn('SETTINGS', 'Google mode selected but API key was empty.');
    elements.modalStatusMsg.textContent = 'Please enter a valid Google Maps API Key to enable Google Maps Mode.';
    elements.modalStatusMsg.className = 'modal-status error';
    elements.modalStatusMsg.classList.remove('hidden');
    return;
  }

  elements.testAndSaveSettingsBtn.disabled = true;
  elements.testAndSaveSettingsBtn.textContent = 'Saving & Verifying...';

  try {
    appLog('SETTINGS', 'Sending POST /api/config to persist provider settings...');
    const res = await fetch('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider: selectedProvider,
        google_api_key: key,
      }),
    });

    const data = await res.json();
    if (res.ok) {
      state.activeProvider = data.provider;
      state.googleMapsApiKey = data.google_api_key || key;
      appLog('SETTINGS', `Provider updated successfully: ${state.activeProvider}`);

      elements.modalStatusMsg.textContent = `Provider saved: ${state.activeProvider === 'google' ? 'Google Maps Platform' : 'Zero-Key Open APIs'}.`;
      elements.modalStatusMsg.className = 'modal-status success';
      elements.modalStatusMsg.classList.remove('hidden');

      updateProviderUI();

      // Reload map system with new engine
      initMapSystem();

      setTimeout(() => {
        closeSettingsModal();
        if (state.routePayload) {
          renderRouteOnMap(state.routePayload);
        }
      }, 1000);
    } else {
      throw new Error(data.error || 'Failed to update settings');
    }
  } catch (err) {
    appError('SETTINGS', 'Failed to save provider settings:', err);
    elements.modalStatusMsg.textContent = `Error: ${err.message}`;
    elements.modalStatusMsg.className = 'modal-status error';
    elements.modalStatusMsg.classList.remove('hidden');
  } finally {
    elements.testAndSaveSettingsBtn.disabled = false;
    elements.testAndSaveSettingsBtn.textContent = 'Save & Apply Provider';
  }
}

function toggleHardwareDrawer() {
  elements.hardwareDrawer.classList.toggle('hidden');
  elements.toggleHardwareBtn.classList.remove('hidden');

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

// Mathematics & Utility Helpers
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
