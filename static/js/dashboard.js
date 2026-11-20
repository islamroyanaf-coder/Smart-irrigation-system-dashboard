/**
 * Smart Irrigation Dashboard - Client Interactivity & Charts
 */

// Global State
let refreshCountdown = 15;
let countdownTimer = null;
let cooldownInterval = null;
let charts = {};

// Chart Color Palette
const COLORS = {
  emerald: '#10b981',
  emeraldAlpha: 'rgba(16, 185, 129, 0.15)',
  crimson: '#ef4444',
  crimsonAlpha: 'rgba(239, 68, 68, 0.15)',
  cyan: '#06b6d4',
  cyanAlpha: 'rgba(6, 182, 212, 0.15)',
  sky: '#0ea5e9',
  skyAlpha: 'rgba(14, 165, 233, 0.15)',
  amber: '#f59e0b',
  amberAlpha: 'rgba(245, 158, 11, 0.15)',
  gridLine: 'rgba(255, 255, 255, 0.05)',
  textMuted: '#9ca3af'
};

document.addEventListener('DOMContentLoaded', () => {
  initCharts();
  loadConfig();
  fetchStatus();
  startCountdown();

  // Attach manual refresh
  const refreshBtn = document.getElementById('refreshBtn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', () => {
      fetchStatus();
      resetCountdown();
    });
  }

  // Toggle Read API Key visibility
  const toggleReadBtn = document.getElementById('toggleKeyVisibility');
  const inputReadKey = document.getElementById('inputReadKey');
  if (toggleReadBtn && inputReadKey) {
    toggleReadBtn.addEventListener('click', () => {
      if (inputReadKey.type === 'password') {
        inputReadKey.type = 'text';
        toggleReadBtn.innerHTML = '<i class="fa-solid fa-eye-slash"></i>';
      } else {
        inputReadKey.type = 'password';
        toggleReadBtn.innerHTML = '<i class="fa-solid fa-eye"></i>';
      }
    });
  }

  // Toggle Write API Key visibility
  const toggleWriteBtn = document.getElementById('toggleWriteKeyVisibility');
  const inputWriteKey = document.getElementById('inputWriteKey');
  if (toggleWriteBtn && inputWriteKey) {
    toggleWriteBtn.addEventListener('click', () => {
      if (inputWriteKey.type === 'password') {
        inputWriteKey.type = 'text';
        toggleWriteBtn.innerHTML = '<i class="fa-solid fa-eye-slash"></i>';
      } else {
        inputWriteKey.type = 'password';
        toggleWriteBtn.innerHTML = '<i class="fa-solid fa-eye"></i>';
      }
    });
  }
});

/**
 * Initialize Chart.js Instances
 */
function initCharts() {
  const commonOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: 'index' },
    plugins: {
      legend: {
        labels: { color: COLORS.textMuted, font: { family: 'Plus Jakarta Sans', size: 11 } }
      },
      tooltip: {
        backgroundColor: '#1f2937',
        titleColor: '#f9fafb',
        bodyColor: '#e5e7eb',
        borderColor: '#374151',
        borderWidth: 1,
        padding: 10,
        boxPadding: 4
      }
    },
    scales: {
      x: {
        grid: { color: COLORS.gridLine },
        ticks: { color: COLORS.textMuted, maxTicksLimit: 8, font: { size: 10 } }
      },
      y: {
        grid: { color: COLORS.gridLine },
        ticks: { color: COLORS.textMuted, font: { size: 10 } }
      }
    }
  };

  // Chart 1: Soil Moisture & Pump Activity
  const ctxMoisture = document.getElementById('moisturePumpChart').getContext('2d');
  charts.moisture = new Chart(ctxMoisture, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Soil Moisture (%)',
          data: [],
          borderColor: COLORS.emerald,
          backgroundColor: COLORS.emeraldAlpha,
          fill: true,
          tension: 0.35,
          borderWidth: 2,
          yAxisID: 'y'
        },
        {
          label: 'Pump Status (1=ON, 0=OFF)',
          data: [],
          borderColor: COLORS.crimson,
          backgroundColor: COLORS.crimsonAlpha,
          stepped: true,
          borderWidth: 2,
          yAxisID: 'y1'
        }
      ]
    },
    options: {
      ...commonOptions,
      scales: {
        ...commonOptions.scales,
        y: {
          ...commonOptions.scales.y,
          min: 0,
          max: 100,
          title: { display: true, text: 'Moisture %', color: COLORS.textMuted }
        },
        y1: {
          position: 'right',
          min: 0,
          max: 1.2,
          ticks: {
            stepSize: 1,
            callback: (v) => (v === 1 ? 'ON' : (v === 0 ? 'OFF' : ''))
          },
          grid: { drawOnChartArea: false }
        }
      }
    }
  });

  // Chart 2: Flow Rate Dynamics
  const ctxFlow = document.getElementById('flowChart').getContext('2d');
  charts.flow = new Chart(ctxFlow, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Flow Rate (L/min)',
          data: [],
          borderColor: COLORS.cyan,
          backgroundColor: COLORS.cyanAlpha,
          fill: true,
          tension: 0.3,
          borderWidth: 2,
          yAxisID: 'y'
        },
        {
          label: 'Total Water (L)',
          data: [],
          borderColor: COLORS.sky,
          backgroundColor: 'transparent',
          borderDash: [4, 4],
          tension: 0.2,
          borderWidth: 2,
          yAxisID: 'y1'
        }
      ]
    },
    options: {
      ...commonOptions,
      scales: {
        ...commonOptions.scales,
        y: {
          ...commonOptions.scales.y,
          beginAtZero: true,
          title: { display: true, text: 'L/min', color: COLORS.textMuted }
        },
        y1: {
          position: 'right',
          beginAtZero: true,
          title: { display: true, text: 'Total L', color: COLORS.textMuted },
          grid: { drawOnChartArea: false }
        }
      }
    }
  });

  // Chart 3: Temperature & Humidity
  const ctxWeather = document.getElementById('weatherChart').getContext('2d');
  charts.weather = new Chart(ctxWeather, {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {
          label: 'Temperature (°C)',
          data: [],
          borderColor: COLORS.amber,
          backgroundColor: COLORS.amberAlpha,
          tension: 0.3,
          borderWidth: 2
        },
        {
          label: 'Humidity (%)',
          data: [],
          borderColor: COLORS.sky,
          backgroundColor: COLORS.skyAlpha,
          tension: 0.3,
          borderWidth: 2
        }
      ]
    },
    options: commonOptions
  });
}

/**
 * Fetch Current Configuration & Check Keys
 */
async function loadConfig() {
  try {
    const res = await fetch('/api/config');
    const data = await res.json();

    const inputChannel = document.getElementById('inputChannelId');
    const inputReadKey = document.getElementById('inputReadKey');
    const inputWriteKey = document.getElementById('inputWriteKey');
    const navBadge = document.getElementById('navChannelBadge');

    if (inputChannel && data.channel_id) {
      inputChannel.value = data.channel_id;
      if (navBadge) navBadge.innerText = 'Channel: #' + data.channel_id;
    }
    if (inputReadKey && data.read_api_key) {
      inputReadKey.value = data.read_api_key;
    }
    if (inputWriteKey && data.write_api_key) {
      inputWriteKey.value = data.write_api_key;
    }
  } catch (e) {
    console.error('Failed to load config:', e);
  }
}

/**
 * Save Configuration from Settings Modal (Channel ID, Read Key, Write Key)
 */
async function saveSettings() {
  const inputChannel = document.getElementById('inputChannelId');
  const inputReadKey = document.getElementById('inputReadKey');
  const inputWriteKey = document.getElementById('inputWriteKey');
  const alertBox = document.getElementById('settingsAlert');

  const channelId = inputChannel ? inputChannel.value.trim() : '';
  const readKey = inputReadKey ? inputReadKey.value.trim() : '';
  const writeKey = inputWriteKey ? inputWriteKey.value.trim() : '';

  try {
    const res = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        channel_id: channelId,
        read_api_key: readKey,
        write_api_key: writeKey
      })
    });
    const result = await res.json();

    if (result.success) {
      alertBox.className = 'alert alert-success py-2 px-3 small';
      alertBox.innerText = 'Configuration saved! Refreshing telemetry...';
      alertBox.classList.remove('d-none');

      const navBadge = document.getElementById('navChannelBadge');
      if (navBadge && channelId) navBadge.innerText = 'Channel: #' + channelId;

      setTimeout(() => {
        const modal = bootstrap.Modal.getInstance(document.getElementById('settingsModal'));
        if (modal) modal.hide();
        alertBox.classList.add('d-none');
        document.getElementById('alertBanner').classList.add('d-none');
        fetchStatus();
      }, 1000);
    }
  } catch (err) {
    alertBox.className = 'alert alert-danger py-2 px-3 small';
    alertBox.innerText = 'Error saving settings: ' + err.message;
    alertBox.classList.remove('d-none');
  }
}

/**
 * Fetch Real-Time Data from Backend
 */
async function fetchStatus() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();

    if (!res.ok || !data.success) {
      if (data.needs_api_key) {
        showBanner(data.error);
        setConnectionStatus('offline', 'Private Channel');
      } else {
        setConnectionStatus('offline', 'Sync Error');
        showToast(data.error || 'Failed to fetch status from ThingSpeak', 'danger');
      }
      return;
    }

    // Check device online state
    if (data.device && data.device.online) {
      setConnectionStatus('live', 'ESP32 Live');
      document.getElementById('alertBanner').classList.add('d-none');
    } else {
      setConnectionStatus('offline', data.device ? data.device.status_text : 'ESP32 Offline');
      showBanner(`Notice: ESP32 board is currently offline (Last active: ${data.device ? data.device.last_seen : 'unknown'}). Displaying last recorded telemetry session.`);
    }

    // Update UI Cards & Active Mode
    updateMetricCards(data.latest, data.mode);

    // Update Charts
    updateCharts(data.history);

  } catch (err) {
    console.error('Fetch error:', err);
    setConnectionStatus('offline', 'Network Error');
  }
}

/**
 * Update Metric Cards on the Dashboard
 */
function updateMetricCards(latest, currentMode) {
  if (!latest) return;

  // Mode Badge in Banner
  const irrigModeBadge = document.getElementById('irrigationModeBadge');
  if (irrigModeBadge && currentMode) {
    irrigModeBadge.innerText = 'Mode: ' + currentMode;
    if (currentMode.includes('MANUAL')) {
      irrigModeBadge.className = 'badge bg-warning text-dark border';
    } else {
      irrigModeBadge.className = 'badge bg-primary border';
    }
  }

  // Field 1: Soil Moisture
  const sm = latest.soil_moisture;
  const valMoisture = document.getElementById('valSoilMoisture');
  const badgeMoisture = document.getElementById('badgeSoilState');
  if (sm !== null && sm !== undefined) {
    valMoisture.innerText = Math.round(sm);
    if (sm < 30) {
      badgeMoisture.className = 'badge bg-danger';
      badgeMoisture.innerText = 'DRY (Watering Needed)';
    } else if (sm <= 65) {
      badgeMoisture.className = 'badge bg-success';
      badgeMoisture.innerText = 'OPTIMAL MOISTURE';
    } else {
      badgeMoisture.className = 'badge bg-info text-dark';
      badgeMoisture.innerText = 'WET / SATURATED';
    }
  }

  // Field 2: Temperature
  const temp = latest.temperature;
  const valTemp = document.getElementById('valTemperature');
  const tempF = document.getElementById('tempFahrenheit');
  if (temp !== null && temp !== undefined) {
    valTemp.innerText = temp.toFixed(1);
    const fahr = (temp * 9 / 5) + 32;
    tempF.innerText = fahr.toFixed(1) + ' °F';
  }

  // Field 3: Humidity
  const hum = latest.humidity;
  const valHum = document.getElementById('valHumidity');
  const humState = document.getElementById('humidityState');
  if (hum !== null && hum !== undefined) {
    valHum.innerText = hum.toFixed(1);
    if (hum < 40) humState.innerText = 'Dry Air';
    else if (hum <= 75) humState.innerText = 'Optimal Comfort';
    else humState.innerText = 'High Humidity';
  }

  // Field 4: Water Flow
  const flow = latest.water_flow;
  const valFlow = document.getElementById('valWaterFlow');
  const flowBadge = document.getElementById('flowStateBadge');
  if (flow !== null && flow !== undefined) {
    valFlow.innerText = flow.toFixed(2);
    if (flow > 0.05) {
      flowBadge.className = 'badge bg-cyan text-dark';
      flowBadge.innerText = 'Active Flowing 💦';
    } else {
      flowBadge.className = 'badge bg-dark-subtle text-light border border-secondary';
      flowBadge.innerText = 'Idle (0.00 L/min)';
    }
  }

  // Field 5: Water Used
  const used = latest.water_used;
  const valUsed = document.getElementById('valWaterUsed');
  const valGal = document.getElementById('waterGallons');
  if (used !== null && used !== undefined) {
    valUsed.innerText = used.toFixed(2);
    valGal.innerText = (used * 0.264172).toFixed(2) + ' Gal';
  }

  // Field 6: Pump Status
  const pump = latest.pump_status;
  const isPumpOn = (pump === 1 || pump === 1.0);
  const pumpVal = document.getElementById('valPumpStatus');
  const pumpBadge = document.getElementById('pumpStatusBadge');
  const pumpDetail = document.getElementById('pumpDetailBadge');
  const pumpAvatar = document.getElementById('pumpMasterIcon');

  pumpVal.innerText = isPumpOn ? '1.0' : '0.0';
  if (isPumpOn) {
    pumpBadge.className = 'badge bg-success';
    pumpBadge.innerText = 'RUNNING 💦';
    pumpDetail.className = 'badge bg-success';
    pumpDetail.innerText = 'PUMP IS ACTIVE';
    pumpAvatar.className = 'pump-avatar pump-avatar-running';
  } else {
    pumpBadge.className = 'badge bg-secondary';
    pumpBadge.innerText = 'OFF / IDLE';
    pumpDetail.className = 'badge bg-secondary';
    pumpDetail.innerText = 'PUMP IS IDLE';
    pumpAvatar.className = 'pump-avatar pump-avatar-idle';
  }

  // Field 7: Irrigation / Sensor Status
  const irrig = latest.irrigation_status;
  const valIrrig = document.getElementById('valIrrigationStatus');
  const irrigDetail = document.getElementById('irrigationDetailBadge');

  if (irrig !== null && irrig !== undefined) {
    // If it's a number like 2649, label it as raw ADC reading
    if (!isNaN(irrig)) {
      valIrrig.innerText = irrig;
      irrigDetail.className = 'badge bg-secondary';
      irrigDetail.innerText = 'Soil Sensor Raw ADC';
    } else {
      valIrrig.innerText = irrig.toUpperCase();
      irrigDetail.className = 'badge bg-success';
      irrigDetail.innerText = 'Irrigation Telemetry';
    }
  }

  // Timestamp
  if (latest.sensor_timestamp) {
    const d = new Date(latest.sensor_timestamp);
    document.getElementById('lastUpdatedTime').innerText = 'Recorded ' + d.toLocaleTimeString();
  }
}

/**
 * Update Chart.js Series Data
 */
function updateCharts(history) {
  if (!history || !history.timestamps || history.timestamps.length === 0) return;

  const labels = history.timestamps.map(ts => {
    const d = new Date(ts);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  });

  // Moisture & Pump
  if (charts.moisture) {
    charts.moisture.data.labels = labels;
    charts.moisture.data.datasets[0].data = history.soil_moisture;
    charts.moisture.data.datasets[1].data = history.pump_status;
    charts.moisture.update('none');
  }

  // Flow & Water Used
  if (charts.flow) {
    charts.flow.data.labels = labels;
    charts.flow.data.datasets[0].data = history.water_flow;
    charts.flow.data.datasets[1].data = history.water_used;
    charts.flow.update('none');
  }

  // Weather: Temp & Humidity
  if (charts.weather) {
    charts.weather.data.labels = labels;
    charts.weather.data.datasets[0].data = history.temperature;
    charts.weather.data.datasets[1].data = history.humidity;
    charts.weather.update('none');
  }
}

/**
 * Send Pump Actuation Command (Field 8)
 * @param {number} cmd 1 = ON, 0 = OFF, 2 = AUTO
 */
async function sendPumpCommand(cmd) {
  const buttons = [
    document.getElementById('btnPumpOn'),
    document.getElementById('btnPumpOff'),
    document.getElementById('btnPumpAuto')
  ];

  // Disable buttons immediately
  buttons.forEach(b => b.disabled = true);

  const labels = { 1: 'Turn Pump ON (MANUAL)', 0: 'Turn Pump OFF (MANUAL)', 2: 'Resume AUTO Mode' };
  showToast(`Sending command: ${labels[cmd]}...`, 'info');

  try {
    const res = await fetch('/api/pump', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ command: cmd })
    });
    const result = await res.json();

    if (res.ok && result.success) {
      showToast(result.message, 'success');
      startCooldown(result.cooldown_seconds || 15);
    } else {
      showToast(result.error || 'Failed to send command', 'danger');
      if (result.cooldown) {
        startCooldown(result.cooldown_remaining || 15);
      } else {
        buttons.forEach(b => b.disabled = false);
      }
    }
  } catch (err) {
    showToast('Network error while dispatching command: ' + err.message, 'danger');
    buttons.forEach(b => b.disabled = false);
  }
}

/**
 * Handle 15s ThingSpeak Cooldown
 */
function startCooldown(seconds) {
  const container = document.getElementById('cooldownContainer');
  const timer = document.getElementById('cooldownTimer');
  const bar = document.getElementById('cooldownBar');
  const buttons = [
    document.getElementById('btnPumpOn'),
    document.getElementById('btnPumpOff'),
    document.getElementById('btnPumpAuto')
  ];

  container.classList.remove('d-none');
  let remaining = seconds;
  const total = seconds;

  if (cooldownInterval) clearInterval(cooldownInterval);

  cooldownInterval = setInterval(() => {
    remaining -= 0.5;
    if (remaining <= 0) {
      clearInterval(cooldownInterval);
      container.classList.add('d-none');
      buttons.forEach(b => b.disabled = false);
      fetchStatus();
    } else {
      timer.innerText = Math.ceil(remaining) + 's';
      const pct = (remaining / total) * 100;
      bar.style.width = pct + '%';
    }
  }, 500);
}

/**
 * Countdown Timer for 15s Polling
 */
function startCountdown() {
  if (countdownTimer) clearInterval(countdownTimer);
  countdownTimer = setInterval(() => {
    refreshCountdown--;
    const el = document.getElementById('countdown');
    if (el) el.innerText = refreshCountdown;

    if (refreshCountdown <= 0) {
      resetCountdown();
      fetchStatus();
    }
  }, 1000);
}

function resetCountdown() {
  refreshCountdown = 15;
  const el = document.getElementById('countdown');
  if (el) el.innerText = refreshCountdown;
}

/**
 * Helper: UI Status Pill
 */
function setConnectionStatus(type, text) {
  const el = document.getElementById('connectionStatus');
  const txt = document.getElementById('connectionText');
  el.className = 'status-pill status-' + type;
  txt.innerText = text;
}

/**
 * Helper: Alert Banner
 */
function showBanner(msg) {
  const banner = document.getElementById('alertBanner');
  const message = document.getElementById('alertMessage');
  message.innerText = msg;
  banner.classList.remove('d-none');
}

/**
 * Helper: Toast Notification
 */
function showToast(msg, type = 'info') {
  const toastEl = document.getElementById('statusToast');
  const toastMsg = document.getElementById('toastMessage');

  toastEl.className = `toast align-items-center text-bg-${type === 'info' ? 'primary' : type} border-0 shadow`;
  toastMsg.innerText = msg;

  const toast = new bootstrap.Toast(toastEl, { delay: 4000 });
  toast.show();
}
