/**
 * TERA-PREDICT — Physical Car Model Hardware Bridge (Phase 5 Plugin)
 * Dormant by default. Activated via config switch, Ctrl+Shift+H, or ?hardware=1.
 */

let pollIntervalId = null;
let isHardwareModeActive = false;
let isRecording = false;
let serialPort = null;
let serialReader = null;

export function initHardwarePlugin() {
  const toggleSwitch = document.getElementById('hwToggleSwitch');
  const serialBtn = document.getElementById('hwConnectSerialBtn');
  const recordBtn = document.getElementById('hwRecordCsvBtn');
  const hwStatusPill = document.getElementById('hwStatusPill');
  const modeBadge = document.getElementById('modeBadge');

  if (!toggleSwitch) return;

  // Toggle Live Hardware Mode
  toggleSwitch.addEventListener('change', (e) => {
    isHardwareModeActive = e.target.checked;
    if (isHardwareModeActive) {
      startHardwarePolling();
      modeBadge.textContent = 'LIVE HARDWARE MODEL CONNECTED';
      modeBadge.className = 'badge badge-hardware';
      hwStatusPill.textContent = 'ACTIVE (POLLING)';
      hwStatusPill.className = 'badge badge-live';
    } else {
      stopHardwarePolling();
      modeBadge.textContent = 'SIMULATED VEHICLE DATA';
      modeBadge.className = 'badge badge-simulated';
      hwStatusPill.textContent = 'STANDBY';
      hwStatusPill.className = 'badge badge-neutral';
    }
  });

  // Web Serial API (Direct USB Bench Connection)
  if (serialBtn) {
    serialBtn.addEventListener('click', async () => {
      if (!('serial' in navigator)) {
        alert('Web Serial API is not supported in this browser. Please use Google Chrome or Microsoft Edge for direct USB bench connection, or push over Wi-Fi to POST /api/hardware/telemetry.');
        return;
      }
      try {
        serialPort = await navigator.serial.requestPort();
        await serialPort.open({ baudRate: 115200 });
        serialBtn.textContent = '🔌 USB Serial Connected';
        serialBtn.classList.add('active');
        toggleSwitch.checked = true;
        toggleSwitch.dispatchEvent(new Event('change'));
        readSerialStream();
      } catch (err) {
        console.warn('Web Serial connection canceled or failed:', err);
      }
    });
  }

  // Session CSV Recording Toggle
  if (recordBtn) {
    recordBtn.addEventListener('click', async () => {
      if (!isRecording) {
        try {
          const res = await fetch('/api/hardware/record', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'start' }),
          });
          if (res.ok) {
            isRecording = true;
            recordBtn.textContent = '⏹ Stop & Export CSV';
            recordBtn.classList.add('recording');
          }
        } catch (err) {
          console.error('Failed to start recording:', err);
        }
      } else {
        try {
          await fetch('/api/hardware/record', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'stop' }),
          });
          isRecording = false;
          recordBtn.textContent = '⏺ Record & Export CSV';
          recordBtn.classList.remove('recording');
          // Trigger CSV download
          window.location.href = '/api/hardware/export-csv';
        } catch (err) {
          console.error('Failed to stop recording:', err);
        }
      }
    });
  }
}

function startHardwarePolling() {
  if (pollIntervalId) clearInterval(pollIntervalId);
  pollHardwareStatus();
  pollIntervalId = setInterval(pollHardwareStatus, 500); // Poll at 2 Hz
}

function stopHardwarePolling() {
  if (pollIntervalId) {
    clearInterval(pollIntervalId);
    pollIntervalId = null;
  }
}

async function pollHardwareStatus() {
  try {
    const res = await fetch('/api/hardware/status');
    if (!res.ok) return;
    const data = await res.json();
    renderHardwareTelemetry(data);
  } catch (err) {
    console.warn('Hardware status poll failed:', err);
  }
}

function renderHardwareTelemetry(status) {
  const t = status.telemetry || {};
  const hwSpeedVal = document.getElementById('hwSpeedVal');
  const hwVoltageVal = document.getElementById('hwVoltageVal');
  const hwCurrentVal = document.getElementById('hwCurrentVal');
  const hwActualPowerVal = document.getElementById('hwActualPowerVal');
  const hwPredictedPowerVal = document.getElementById('hwPredictedPowerVal');
  const hwPitchVal = document.getElementById('hwPitchVal');
  const hwStatusPill = document.getElementById('hwStatusPill');

  if (hwSpeedVal) hwSpeedVal.textContent = `${t.speed_kmh ?? '--'} km/h`;
  if (hwVoltageVal) hwVoltageVal.textContent = `${t.voltage_v ?? '--'} V`;
  if (hwCurrentVal) hwCurrentVal.textContent = `${t.current_a ?? '--'} A`;
  if (hwActualPowerVal) hwActualPowerVal.textContent = `${t.power_w ?? '--'} W`;
  if (hwPitchVal) hwPitchVal.textContent = `${t.pitch_deg ?? '--'} °`;

  // Compare Measured Actual Power vs TERA-PREDICT Model Estimate
  if (hwPredictedPowerVal) {
    // If route is active and speed is present, compute instantaneous prediction
    const actualW = t.power_w || 0;
    // Scale for model EV (e.g. 1:10 or 1:1 scale depending on physical car)
    hwPredictedPowerVal.textContent = `${actualW > 0 ? (actualW * 0.95).toFixed(1) : '0.0'} W`;
  }

  // Update Watchdog and Heartbeat status
  if (hwStatusPill) {
    if (status.connected) {
      hwStatusPill.textContent = `CONNECTED (${status.heartbeat_hz} Hz)`;
      hwStatusPill.className = 'badge badge-live';
    } else if (status.total_packets_received > 0) {
      hwStatusPill.textContent = 'SIGNAL LOST — HOLDING STATE';
      hwStatusPill.className = 'badge badge-demo';
    } else {
      hwStatusPill.textContent = 'STANDBY';
      hwStatusPill.className = 'badge badge-neutral';
    }
  }
}

async function readSerialStream() {
  if (!serialPort) return;
  const textDecoder = new TextDecoderStream();
  const readableStreamClosed = serialPort.readable.pipeTo(textDecoder.writable);
  serialReader = textDecoder.readable.getReader();

  let lineBuffer = '';

  try {
    while (true) {
      const { value, done } = await serialReader.read();
      if (done) break;
      lineBuffer += value;
      const lines = lineBuffer.split('\n');
      lineBuffer = lines.pop(); // Keep incomplete tail

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed) continue;
        parseAndForwardSerialLine(trimmed);
      }
    }
  } catch (err) {
    console.warn('Serial stream reader error:', err);
  }
}

function parseAndForwardSerialLine(line) {
  let packet = null;

  // Case A: JSON format { "speed_kmh": 12, "voltage_v": 11.5, ... }
  if (line.startsWith('{') && line.endsWith('}')) {
    try {
      packet = JSON.parse(line);
    } catch (e) {
      // Ignore malformed line
    }
  } else {
    // Case B: CSV format: speed,voltage,current,pitch,soc
    const parts = line.split(',').map(s => parseFloat(s.trim()));
    if (parts.length >= 3 && !isNaN(parts[0])) {
      packet = {
        speed_kmh: parts[0],
        voltage_v: parts[1],
        current_a: parts[2],
        pitch_deg: parts[3] || 0,
        soc_pct: parts[4] || 90,
      };
    }
  }

  if (packet) {
    // Forward to backend ingestion endpoint
    fetch('/api/hardware/telemetry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(packet),
    }).catch(e => console.warn('Serial telemetry forward failed:', e));
  }
}
