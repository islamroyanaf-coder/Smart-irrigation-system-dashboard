/**
 * Smart Irrigation & Crop Manager - Interactive Dashboard
 * Direct Real-Time SQLite Database Hub with ESP32 REST Sync
 */

// Global State
let refreshCountdown = 3;
let refreshIntervalSeconds = 3;
let currentBackendMode = 'DIRECT';
let countdownTimer = null;
let cooldownInterval = null;
let charts = {};
let currentActivePlant = null;
let allPlants = [];
let plantingDatesMap = {};
let currentPlantingDate = '';
let currentDaysOld = 0;
let cachedHistory = [];

// Chart Color Palette (Tailwind / Slate / Light Surface Friendly)
const CHART_COLORS = {
  emerald: '#059669',
  emeraldFill: 'rgba(5, 150, 105, 0.08)',
  rose: '#e11d48',
  roseFill: 'rgba(225, 29, 72, 0.08)',
  sky: '#0284c7',
  skyFill: 'rgba(2, 132, 199, 0.08)',
  indigo: '#6366f1',
  indigoFill: 'rgba(99, 102, 241, 0.08)',
  amber: '#d97706',
  amberFill: 'rgba(217, 119, 6, 0.08)',
  cyan: '#0891b2',
  cyanFill: 'rgba(8, 145, 178, 0.08)',
  grid: '#f1f5f9',
  border: '#e2e8f0',
  text: '#64748b'
};

function initDashboard() {
  // Initialize Lucide icons if available
  try {
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
  } catch (err) {
    console.warn('Lucide icons initialization skipped:', err);
  }

  // Initialize Charts & Telemetry (each in safe isolated blocks)
  try { initCharts(); } catch (err) { console.warn('initCharts error:', err); }
  try { loadConfig(); } catch (err) { console.warn('loadConfig error:', err); }
  try { loadPlants(); } catch (err) { console.warn('loadPlants error:', err); }
  try { loadHistory(); } catch (err) { console.warn('loadHistory error:', err); }
  try { fetchStatus(); } catch (err) { console.warn('fetchStatus error:', err); }
  try { startCountdown(); } catch (err) { console.warn('startCountdown error:', err); }

  // Bind Header & UI Action Listeners
  try { bindEventListeners(); } catch (err) { console.warn('bindEventListeners error:', err); }

  // Register PWA Service Worker & Install Prompt
  try { initPWA(); } catch (err) { console.warn('initPWA error:', err); }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initDashboard);
} else {
  initDashboard();
}

/**
 * Bind All DOM Event Listeners
 */
function bindEventListeners() {
  // Refresh Button
  const refreshBtn = document.getElementById('refreshBtn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', () => {
      fetchStatus();
      loadHistory();
      resetCountdown();
      showToast('Refreshing telemetry...', 'info');
    });
  }

  // Banner Configure Key Button
  const bannerConfigureBtn = document.getElementById('bannerConfigureBtn');
  if (bannerConfigureBtn) {
    bannerConfigureBtn.addEventListener('click', () => openModal('settingsModal'));
  }

  // Settings Modal Controls
  const openSettingsBtn = document.getElementById('openSettingsBtn');
  if (openSettingsBtn) {
    openSettingsBtn.addEventListener('click', () => openModal('settingsModal'));
  }
  const alertsBellBtn = document.getElementById('alertsBellBtn');
  if (alertsBellBtn) {
    alertsBellBtn.addEventListener('click', openAlertsModal);
  }
  const bannerViewAlertsBtn = document.getElementById('bannerViewAlertsBtn');
  if (bannerViewAlertsBtn) {
    bannerViewAlertsBtn.addEventListener('click', openAlertsModal);
  }
  const closeAlertsModal = document.getElementById('closeAlertsModal');
  if (closeAlertsModal) {
    closeAlertsModal.addEventListener('click', () => closeModal('alertsModal'));
  }
  const ackAlertsBtn = document.getElementById('ackAlertsBtn');
  if (ackAlertsBtn) {
    ackAlertsBtn.addEventListener('click', handleAcknowledgeAlerts);
  }
  const clearAlertsBtn = document.getElementById('clearAlertsBtn');
  if (clearAlertsBtn) {
    clearAlertsBtn.addEventListener('click', handleClearAlerts);
  }
  const testNtfyBtn = document.getElementById('testNtfyBtn');
  if (testNtfyBtn) {
    testNtfyBtn.addEventListener('click', handleTestNtfy);
  }
  const copyNtfyBtn = document.getElementById('copyNtfyBtn');
  if (copyNtfyBtn) {
    copyNtfyBtn.addEventListener('click', () => {
      const topic = document.getElementById('inputNtfyTopic')?.value.trim();
      if (topic && navigator.clipboard) {
        navigator.clipboard.writeText(topic);
        showToast(`Copied ntfy topic: ${topic}`, 'success');
      }
    });
  }
  const boardStatusBtn = document.getElementById('boardStatusBtn');
  if (boardStatusBtn) {
    boardStatusBtn.addEventListener('click', () => openModal('settingsModal'));
  }
  const closeSettingsModal = document.getElementById('closeSettingsModal');
  if (closeSettingsModal) {
    closeSettingsModal.addEventListener('click', () => closeModal('settingsModal'));
  }
  const cancelSettingsBtn = document.getElementById('cancelSettingsBtn');
  if (cancelSettingsBtn) {
    cancelSettingsBtn.addEventListener('click', () => closeModal('settingsModal'));
  }
  const settingsForm = document.getElementById('settingsForm');
  if (settingsForm) {
    settingsForm.addEventListener('submit', handleSettingsSubmit);
  }



  // Add Tree Modal Controls
  const openAddTreeBtn = document.getElementById('openAddTreeBtn');
  if (openAddTreeBtn) {
    openAddTreeBtn.addEventListener('click', () => {
      const alertBox = document.getElementById('addTreeAlert');
      if (alertBox) alertBox.classList.add('hidden');
      const newDateInput = document.getElementById('newCropPlantingDate');
      if (newDateInput) {
        const todayStr = new Date().toISOString().slice(0, 10);
        newDateInput.max = todayStr;
        if (!newDateInput.value) newDateInput.value = todayStr;
      }
      openModal('addTreeModal');
    });
  }
  const closeAddTreeModal = document.getElementById('closeAddTreeModal');
  if (closeAddTreeModal) {
    closeAddTreeModal.addEventListener('click', () => closeModal('addTreeModal'));
  }
  const cancelAddTreeBtn = document.getElementById('cancelAddTreeBtn');
  if (cancelAddTreeBtn) {
    cancelAddTreeBtn.addEventListener('click', () => closeModal('addTreeModal'));
  }
  const addTreeForm = document.getElementById('addTreeForm');
  if (addTreeForm) {
    addTreeForm.addEventListener('submit', handleAddTreeSubmit);
  }

  // Add Tree Form Live Calculations
  const newCropStage = document.getElementById('newCropStage');
  const customCropStageInput = document.getElementById('customCropStageInput');
  if (newCropStage && customCropStageInput) {
    newCropStage.addEventListener('change', () => {
      if (newCropStage.value === 'custom') {
        customCropStageInput.classList.remove('hidden');
        customCropStageInput.focus();
      } else {
        customCropStageInput.classList.add('hidden');
      }
    });
  }

  const newCropDose = document.getElementById('newCropDose');
  const newCropFactor = document.getElementById('newCropFactor');
  if (newCropDose && newCropFactor) {
    const updatePreview = () => {
      const dose = parseFloat(newCropDose.value) || 0;
      const factor = parseFloat(newCropFactor.value) || 21.82;
      const pulses = Math.round(dose * factor);
      const preview = document.getElementById('newCropPulsesPreview');
      if (preview) {
        preview.innerText = `${pulses} pulses`;
      }
    };
    newCropDose.addEventListener('input', updatePreview);
    newCropFactor.addEventListener('input', updatePreview);
  }

  // Crop & Planting Date Changes
  const cropSelect = document.getElementById('cropSelect');
  if (cropSelect) {
    cropSelect.addEventListener('change', onCropSelectChanged);
  }
  const plantingDateInput = document.getElementById('plantingDateInput');
  if (plantingDateInput) {
    plantingDateInput.max = new Date().toISOString().slice(0, 10);
    plantingDateInput.addEventListener('change', onPlantingDateChanged);
  }

  // Dose Button
  const doseNowBtn = document.getElementById('doseNowBtn');
  if (doseNowBtn) {
    doseNowBtn.addEventListener('click', triggerActiveDose);
  }

  // Relay Manual Control Buttons
  const continuousOnBtn = document.getElementById('continuousOnBtn');
  if (continuousOnBtn) {
    continuousOnBtn.addEventListener('click', () => sendPumpCommand(1));
  }
  const forceOffBtn = document.getElementById('forceOffBtn');
  if (forceOffBtn) {
    forceOffBtn.addEventListener('click', () => sendPumpCommand(0));
  }
  const resumeAutoBtn = document.getElementById('resumeAutoBtn');
  if (resumeAutoBtn) {
    resumeAutoBtn.addEventListener('click', () => sendPumpCommand(2));
  }

  // Reset Total Water Button
  const resetTotalWaterBtn = document.getElementById('resetTotalWaterBtn');
  if (resetTotalWaterBtn) {
    resetTotalWaterBtn.addEventListener('click', handleResetTotalWater);
  }

  // Clear Logs Modal Controls
  const clearLogsBtn = document.getElementById('clearLogsBtn');
  if (clearLogsBtn) {
    clearLogsBtn.addEventListener('click', () => openModal('clearLogsModal'));
  }
  const cancelClearLogsBtn = document.getElementById('cancelClearLogsBtn');
  if (cancelClearLogsBtn) {
    cancelClearLogsBtn.addEventListener('click', () => closeModal('clearLogsModal'));
  }
  const confirmClearLogsBtn = document.getElementById('confirmClearLogsBtn');
  if (confirmClearLogsBtn) {
    confirmClearLogsBtn.addEventListener('click', handleClearLogsConfirm);
  }

  // Export CSV Button
  const exportCsvBtn = document.getElementById('exportCsvBtn');
  if (exportCsvBtn) {
    exportCsvBtn.addEventListener('click', exportLogsToCsv);
  }

  // History Pagination Controls (Top & Bottom)
  const topHistoryPrevBtn = document.getElementById('topHistoryPrevBtn');
  if (topHistoryPrevBtn) {
    topHistoryPrevBtn.addEventListener('click', () => {
      if (historyCurrentPage > 1) {
        renderHistoryTable(historyCurrentPage - 1);
      }
    });
  }
  const topHistoryNextBtn = document.getElementById('topHistoryNextBtn');
  if (topHistoryNextBtn) {
    topHistoryNextBtn.addEventListener('click', () => {
      const totalPages = Math.ceil(cachedHistory.length / HISTORY_PAGE_SIZE);
      if (historyCurrentPage < totalPages) {
        renderHistoryTable(historyCurrentPage + 1);
      }
    });
  }
  const topHistoryForwardBtn = document.getElementById('topHistoryForwardBtn');
  if (topHistoryForwardBtn) {
    topHistoryForwardBtn.addEventListener('click', () => {
      const totalPages = Math.ceil(cachedHistory.length / HISTORY_PAGE_SIZE);
      renderHistoryTable(totalPages);
    });
  }

  const historyFirstBtn = document.getElementById('historyFirstBtn');
  if (historyFirstBtn) {
    historyFirstBtn.addEventListener('click', () => {
      renderHistoryTable(1);
    });
  }
  const historyPrevBtn = document.getElementById('historyPrevBtn');
  if (historyPrevBtn) {
    historyPrevBtn.addEventListener('click', () => {
      if (historyCurrentPage > 1) {
        renderHistoryTable(historyCurrentPage - 1);
      }
    });
  }
  const historyNextBtn = document.getElementById('historyNextBtn');
  if (historyNextBtn) {
    historyNextBtn.addEventListener('click', () => {
      const totalPages = Math.ceil(cachedHistory.length / HISTORY_PAGE_SIZE);
      if (historyCurrentPage < totalPages) {
        renderHistoryTable(historyCurrentPage + 1);
      }
    });
  }
  const historyForwardBtn = document.getElementById('historyForwardBtn');
  if (historyForwardBtn) {
    historyForwardBtn.addEventListener('click', () => {
      const totalPages = Math.ceil(cachedHistory.length / HISTORY_PAGE_SIZE);
      renderHistoryTable(totalPages);
    });
  }

  // Chart Type Toggles [Bar | Line]
  setupChartToggles();

  // Close modals on overlay background click
  ['addTreeModal', 'settingsModal', 'clearLogsModal', 'alertsModal'].forEach(id => {
    const modal = document.getElementById(id);
    if (modal) {
      modal.addEventListener('click', (e) => {
        if (e.target === modal) {
          closeModal(id);
        }
      });
    }
  });

  // Close on Escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      ['addTreeModal', 'settingsModal', 'clearLogsModal'].forEach(id => closeModal(id));
    }
  });
}

/**
 * Toggle input type and icon for password visibility
 */
function togglePasswordVisibility(inputEl, btnEl) {
  if (inputEl.type === 'password') {
    inputEl.type = 'text';
    btnEl.innerHTML = '<i data-lucide="eye-off" class="w-4 h-4"></i>';
  } else {
    inputEl.type = 'password';
    btnEl.innerHTML = '<i data-lucide="eye" class="w-4 h-4"></i>';
  }
  if (window.lucide) window.lucide.createIcons();
}

/**
 * Modal helpers
 */
function openModal(id) {
  const el = document.getElementById(id);
  if (el) {
    el.classList.remove('hidden');
    el.classList.add('flex');
    if (window.lucide) window.lucide.createIcons();
  }
}

function closeModal(id) {
  const el = document.getElementById(id);
  if (el) {
    el.classList.add('hidden');
    el.classList.remove('flex');
  }
}

// Active Chart Type Tracking ('bar' matching Picture 1 by default, toggleable to 'line')
const chartTypes = {
  moisture: 'bar',
  flow: 'bar',
  weather: 'bar'
};

// Custom Chart.js Plugin: Draw exact values floating directly above each bar (matching Picture 1 & Weight of Pet reference)
const topDataLabelsPlugin = {
  id: 'topDataLabels',
  afterDatasetsDraw(chart) {
    if (chart.config.type !== 'bar') return;
    const { ctx } = chart;
    ctx.save();
    ctx.font = 'bold 10px Inter, system-ui, -apple-system, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'bottom';

    chart.data.datasets.forEach((dataset, datasetIndex) => {
      if (!chart.isDatasetVisible(datasetIndex)) return;
      const meta = chart.getDatasetMeta(datasetIndex);
      meta.data.forEach((bar, index) => {
        const val = dataset.data[index];
        if (val !== null && val !== undefined && !isNaN(val)) {
          ctx.fillStyle = dataset.borderColor || dataset.backgroundColor || '#334155';
          let text = typeof val === 'number' ? (Number.isInteger(val) ? val.toString() : val.toFixed(1)) : val;
          ctx.fillText(text, bar.x, bar.y - 4);
        }
      });
    });
    ctx.restore();
  }
};

/**
 * Initialize Chart.js Instances with Clean Light Aesthetic (Defaulting to Picture 1 Bar Graph)
 */
function initCharts() {
  if (typeof Chart === 'undefined') {
    console.warn('Chart.js library is not loaded. Charts will be skipped.');
    return;
  }

  // Register floating top-value label renderer
  try {
    if (!Chart.registry.plugins.get('topDataLabels')) {
      Chart.register(topDataLabelsPlugin);
    }
  } catch (e) {
    console.warn('topDataLabels registration:', e);
  }

  const commonOptions = {
    responsive: true,
    maintainAspectRatio: false,
    layout: { padding: { top: 22 } },
    interaction: { intersect: false, mode: 'index' },
    plugins: {
      legend: {
        position: 'bottom',
        align: 'center',
        labels: {
          color: CHART_COLORS.text,
          font: { family: 'Inter', size: 11, weight: '500' },
          boxWidth: 12,
          boxHeight: 12,
          borderRadius: 2,
          usePointStyle: false
        }
      },
      tooltip: {
        backgroundColor: '#ffffff',
        titleColor: '#0f172a',
        bodyColor: '#334155',
        borderColor: '#e2e8f0',
        borderWidth: 1,
        padding: 10,
        boxPadding: 4,
        usePointStyle: true,
        callbacks: {
          labelColor: function(context) {
            return {
              borderColor: context.dataset.borderColor,
              backgroundColor: context.dataset.backgroundColor || context.dataset.borderColor
            };
          }
        }
      }
    },
    scales: {
      x: {
        grid: { display: false, drawBorder: false },
        ticks: { color: CHART_COLORS.text, maxTicksLimit: 12, font: { family: 'Inter', size: 10 } }
      },
      y: {
        grace: '20%',
        grid: { color: CHART_COLORS.grid, drawBorder: false },
        ticks: { color: CHART_COLORS.text, font: { family: 'Inter', size: 10 } }
      }
    }
  };

  // 1. Soil Moisture vs Pump Activity
  const ctxMoisture = document.getElementById('moisturePumpChart');
  if (ctxMoisture) {
    charts.moisture = new Chart(ctxMoisture.getContext('2d'), {
      type: chartTypes.moisture,
      data: {
        labels: [],
        datasets: [
          {
            label: 'Soil Moisture (%)',
            data: [],
            borderColor: CHART_COLORS.emerald,
            backgroundColor: '#10b981',
            borderRadius: 4,
            borderWidth: 1,
            yAxisID: 'y'
          },
          {
            label: 'Pump Relay (1=ON, 0=OFF)',
            data: [],
            borderColor: CHART_COLORS.rose,
            backgroundColor: '#ef4444',
            borderRadius: 4,
            borderWidth: 1,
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
            max: 105,
            title: { display: true, text: 'Moisture %', color: CHART_COLORS.text, font: { size: 10 } }
          },
          y1: {
            position: 'right',
            min: 0,
            max: 1.35,
            ticks: {
              stepSize: 1,
              callback: (v) => (v === 1 ? 'ON' : (v === 0 ? 'OFF' : ''))
            },
            grid: { drawOnChartArea: false }
          }
        }
      }
    });
  }

  // 2. Water Flow Dynamics (Picture 1 style with vibrant sky blue)
  const ctxFlow = document.getElementById('waterFlowChart');
  if (ctxFlow) {
    charts.flow = new Chart(ctxFlow.getContext('2d'), {
      type: chartTypes.flow,
      data: {
        labels: [],
        datasets: [
          {
            label: 'Flow Rate (L/min)',
            data: [],
            borderColor: '#0284c7',
            backgroundColor: '#0284c7',
            borderRadius: 4,
            borderWidth: 1,
            yAxisID: 'y'
          },
          {
            label: 'Total Water (L)',
            data: [],
            borderColor: '#4f46e5',
            backgroundColor: '#6366f1',
            borderRadius: 4,
            borderWidth: 1,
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
            title: { display: true, text: 'L/min', color: CHART_COLORS.text, font: { size: 10 } }
          },
          y1: {
            position: 'right',
            beginAtZero: true,
            title: { display: true, text: 'Total L', color: CHART_COLORS.text, font: { size: 10 } },
            grid: { drawOnChartArea: false }
          }
        }
      }
    });
  }

  // 3. Microclimate: Temperature & Humidity
  const ctxWeather = document.getElementById('microclimateChart');
  if (ctxWeather) {
    charts.weather = new Chart(ctxWeather.getContext('2d'), {
      type: chartTypes.weather,
      data: {
        labels: [],
        datasets: [
          {
            label: 'Temperature (°C)',
            data: [],
            borderColor: '#d97706',
            backgroundColor: '#f59e0b',
            borderRadius: 4,
            borderWidth: 1
          },
          {
            label: 'Humidity (%)',
            data: [],
            borderColor: '#0891b2',
            backgroundColor: '#06b6d4',
            borderRadius: 4,
            borderWidth: 1
          }
        ]
      },
      options: commonOptions
    });
  }
}


/**
 * Fetch Current Configuration & Populate Settings Form
 */
async function loadConfig() {
  try {
    const res = await fetch('/api/config');
    const data = await res.json();

    const inputDeviceToken = document.getElementById('inputDeviceToken');
    const inputSyncInterval = document.getElementById('inputSyncInterval');
    const inputNtfyEnabled = document.getElementById('inputNtfyEnabled');
    const inputNtfyTopic = document.getElementById('inputNtfyTopic');
    const channelBadge = document.getElementById('channelBadge');

    if (data.sync_interval_seconds) {
      refreshIntervalSeconds = Math.max(1, data.sync_interval_seconds);
      refreshCountdown = refreshIntervalSeconds;
    }

    if (inputDeviceToken && data.device_token) {
      inputDeviceToken.value = data.device_token;
    }

    if (inputSyncInterval && data.sync_interval_seconds) {
      inputSyncInterval.value = data.sync_interval_seconds;
    }

    if (inputNtfyEnabled) {
      inputNtfyEnabled.checked = data.ntfy_enabled !== false;
    }
    if (inputNtfyTopic && data.ntfy_topic !== undefined) {
      inputNtfyTopic.value = data.ntfy_topic;
    }

    if (channelBadge) {
      channelBadge.innerText = 'Database Engine (SQLite)';
    }
  } catch (err) {
    console.error('Failed to load config:', err);
  }
}

/**
 * Save Configuration Settings
 */
async function handleSettingsSubmit(e) {
  e.preventDefault();
  const alertBox = document.getElementById('settingsAlert');
  const deviceToken = document.getElementById('inputDeviceToken') ? document.getElementById('inputDeviceToken').value.trim() : '';
  const syncInterval = document.getElementById('inputSyncInterval') ? parseInt(document.getElementById('inputSyncInterval').value, 10) : 3;
  const ntfyEnabledEl = document.getElementById('inputNtfyEnabled');
  const ntfyTopicEl = document.getElementById('inputNtfyTopic');
  const ntfyEnabled = ntfyEnabledEl ? ntfyEnabledEl.checked : true;
  const ntfyTopic = ntfyTopicEl ? ntfyTopicEl.value.trim() : '';

  try {
    const res = await fetch('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        device_token: deviceToken,
        sync_interval_seconds: syncInterval,
        ntfy_enabled: ntfyEnabled,
        ntfy_topic: ntfyTopic
      })
    });
    const result = await res.json();

    if (result.success) {
      if (alertBox) {
        alertBox.className = 'text-xs text-emerald-600 font-medium';
        alertBox.innerText = 'Configuration saved successfully! Refreshing...';
        alertBox.classList.remove('hidden');
      }
      refreshIntervalSeconds = Math.max(1, syncInterval || 3);
      resetCountdown();

      showToast('Settings saved successfully', 'success');
      setTimeout(() => {
        closeModal('settingsModal');
        if (alertBox) alertBox.classList.add('hidden');
        fetchStatus();
      }, 700);
    } else {
      if (alertBox) {
        alertBox.className = 'text-xs text-rose-600 font-medium';
        alertBox.innerText = result.error || 'Failed to save configuration';
        alertBox.classList.remove('hidden');
      }
    }
  } catch (err) {
    if (alertBox) {
      alertBox.className = 'text-xs text-rose-600 font-medium';
      alertBox.innerText = 'Error: ' + err.message;
      alertBox.classList.remove('hidden');
    }
  }
}

/**
 * Load Crop / Tree Profiles
 */
async function loadPlants() {
  try {
    const res = await fetch('/api/plants');
    const data = await res.json();
    if (data.success) {
      allPlants = data.plants || [];
      plantingDatesMap = data.planting_dates || {};
      currentActivePlant = data.active_plant || (allPlants.length > 0 ? allPlants[0] : null);
      currentPlantingDate = data.planting_date || new Date().toISOString().slice(0, 10);
      currentDaysOld = data.days_old !== undefined ? data.days_old : 0;

      populateCropDropdown(allPlants, currentActivePlant);
      updateCropDisplay(currentActivePlant, currentPlantingDate, currentDaysOld);
    }
  } catch (err) {
    console.error('Failed to load plants:', err);
  }
}

/**
 * Populate the Crop Selector (<select id="cropSelect">)
 */
function populateCropDropdown(plants, activePlant) {
  const cropSelect = document.getElementById('cropSelect');
  if (!cropSelect) return;

  cropSelect.innerHTML = '';

  // Extract unique crop names
  const uniqueNames = [];
  plants.forEach(p => {
    if (!uniqueNames.includes(p.name)) {
      uniqueNames.push(p.name);
    }
  });

  uniqueNames.forEach(name => {
    const opt = document.createElement('option');
    opt.value = name;
    opt.textContent = `🌱 ${name}`;
    if (activePlant && activePlant.name === name) {
      opt.selected = true;
    }
    cropSelect.appendChild(opt);
  });
}

/**
 * Update Command Center Header Text, Computed Stage Badge, Planting Date & Dose Button
 */
function updateCropDisplay(plant, plantingDate, daysOld) {
  if (!plant) return;

  const selectedCropName = document.getElementById('selectedCropName');
  if (selectedCropName) selectedCropName.innerText = plant.name;

  const computedStageText = document.getElementById('computedStageText');
  if (computedStageText) {
    const dayLabel = (daysOld !== undefined && daysOld !== null) ? `Day ${daysOld} • ` : '';
    computedStageText.innerText = `${dayLabel}${plant.stage}`;
  }

  const plantingDateInput = document.getElementById('plantingDateInput');
  if (plantingDateInput && plantingDate) {
    plantingDateInput.max = new Date().toISOString().slice(0, 10);
    plantingDateInput.value = plantingDate;
  }

  const targetDoseText = document.getElementById('targetDoseText');
  if (targetDoseText) targetDoseText.innerText = `${plant.target_ml} mL`;

  const maxPulsesText = document.getElementById('maxPulsesText');
  if (maxPulsesText) maxPulsesText.innerText = `${plant.max_pulses} pulses`;

  const doseBtnLabel = document.getElementById('doseBtnLabel');
  if (doseBtnLabel) doseBtnLabel.innerText = `Dose ${plant.target_ml} mL (${plant.max_pulses} p)`;

  const scheduleHint = document.getElementById('cropStageScheduleHint');
  if (scheduleHint) {
    const stages = allPlants.filter(p => p.name.toLowerCase() === plant.name.toLowerCase() && p.min_day !== undefined);
    if (stages.length > 0) {
      scheduleHint.innerText = 'Auto-stage schedule: ' + stages.map(s => {
        const range = (s.max_day !== null && s.max_day !== undefined)
          ? `Day ${s.min_day}–${s.max_day}`
          : `Day ${s.min_day}+`;
        return `${range}: ${s.stage} (${s.target_ml} mL)`;
      }).join(' • ');
    } else {
      scheduleHint.innerText = '';
    }
  }
}

/**
 * When User Selects a Different Crop Name -> Backend auto-resolves stage from that crop's planting date
 */
async function onCropSelectChanged() {
  const cropSelect = document.getElementById('cropSelect');
  if (!cropSelect) return;

  const selectedName = cropSelect.value;
  try {
    const res = await fetch('/api/plants/active', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ crop_name: selectedName })
    });
    const result = await res.json();
    if (result.success) {
      currentActivePlant = result.active_plant || allPlants.find(p => p.id === result.active_plant_id) || currentActivePlant;
      currentPlantingDate = result.planting_date || plantingDatesMap[selectedName] || new Date().toISOString().slice(0, 10);
      currentDaysOld = result.days_old !== undefined ? result.days_old : 0;
      plantingDatesMap[currentActivePlant.name] = currentPlantingDate;
      updateCropDisplay(currentActivePlant, currentPlantingDate, currentDaysOld);
      showToast(`Selected ${currentActivePlant.name} (Day ${currentDaysOld}: ${currentActivePlant.stage} — ${currentActivePlant.target_ml} mL)`, 'info');
    }
  } catch (err) {
    showToast('Failed to change crop: ' + err.message, 'error');
  }
}

/**
 * When Farmer Changes Planting Date -> Auto-calculate stage & update water target
 */
async function onPlantingDateChanged() {
  const input = document.getElementById('plantingDateInput');
  if (!input || !input.value) return;

  const cropName = currentActivePlant ? currentActivePlant.name : 'Tomato';
  try {
    const res = await fetch('/api/plants/planting-date', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        crop_name: cropName,
        planting_date: input.value
      })
    });
    const result = await res.json();
    if (res.ok && result.success) {
      currentActivePlant = result.active_plant || allPlants.find(p => p.id === result.active_plant_id) || currentActivePlant;
      currentPlantingDate = result.planting_date;
      currentDaysOld = result.days_old;
      if (currentActivePlant) {
        plantingDatesMap[currentActivePlant.name] = currentPlantingDate;
      }
      updateCropDisplay(currentActivePlant, currentPlantingDate, currentDaysOld);
      showToast(result.message || `Stage updated to ${currentActivePlant.stage}`, 'success');
    } else {
      showToast(result.error || 'Invalid planting date', 'error');
      if (currentPlantingDate) input.value = currentPlantingDate;
    }
  } catch (err) {
    showToast('Failed to update planting date: ' + err.message, 'error');
  }
}

/**
 * Switch Active Crop on Backend by ID (e.g. after adding a new tree)
 */
async function selectActiveCrop(plantId) {
  try {
    const res = await fetch('/api/plants/active', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plant_id: plantId })
    });
    const result = await res.json();
    if (result.success) {
      currentActivePlant = result.active_plant || allPlants.find(p => p.id === plantId) || currentActivePlant;
      currentPlantingDate = result.planting_date || currentPlantingDate;
      currentDaysOld = result.days_old !== undefined ? result.days_old : 0;
      updateCropDisplay(currentActivePlant, currentPlantingDate, currentDaysOld);
      showToast(`Selected: ${currentActivePlant.name} (${currentActivePlant.stage})`, 'info');
    }
  } catch (err) {
    showToast('Failed to change crop: ' + err.message, 'error');
  }
}

/**
 * Add New Tree / Crop Profile Submit
 */
async function handleAddTreeSubmit(e) {
  e.preventDefault();
  const alertBox = document.getElementById('addTreeAlert');
  const name = document.getElementById('newCropName').value.trim();
  const plantingDateEl = document.getElementById('newCropPlantingDate');
  const plantingDateVal = plantingDateEl ? plantingDateEl.value : '';
  const selectStage = document.getElementById('newCropStage').value;
  const customStage = document.getElementById('customCropStageInput').value.trim();
  const stage = (selectStage === 'custom') ? customStage : selectStage;
  const dose = parseFloat(document.getElementById('newCropDose').value);
  const factor = parseFloat(document.getElementById('newCropFactor').value) || 21.82;

  if (!name || !stage || !dose || dose <= 0) {
    if (alertBox) {
      alertBox.innerText = 'Please provide Crop Name, Growth Stage, and a valid positive Target Dose (mL).';
      alertBox.classList.remove('hidden');
    }
    return;
  }

  try {
    const res = await fetch('/api/plants', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: name,
        stage: stage,
        planting_date: plantingDateVal,
        target_ml: dose,
        pulses_per_ml: factor
      })
    });
    const result = await res.json();

    if (result.success) {
      showToast(`Crop profile "${name}" added!`, 'success');
      closeModal('addTreeModal');
      document.getElementById('addTreeForm').reset();
      document.getElementById('customCropStageInput').classList.add('hidden');
      if (alertBox) alertBox.classList.add('hidden');

      // Reload plants and activate newly added plant
      await loadPlants();
      if (result.plant && result.plant.id) {
        await selectActiveCrop(result.plant.id);
      }
    } else {
      if (alertBox) {
        alertBox.innerText = result.error || 'Failed to add crop profile';
        alertBox.classList.remove('hidden');
      }
    }
  } catch (err) {
    if (alertBox) {
      alertBox.innerText = 'Error: ' + err.message;
      alertBox.classList.remove('hidden');
    }
  }
}

/**
 * Trigger Precision Targeted Dose (Field 8)
 */
async function triggerActiveDose() {
  if (!currentActivePlant) {
    showToast('Please select a tree / crop first', 'warning');
    return;
  }

  const doseBtn = document.getElementById('doseNowBtn');
  if (doseBtn) doseBtn.disabled = true;

  showToast(`Dispatching precision dose (${currentActivePlant.target_ml} mL / ${currentActivePlant.max_pulses} pulses)...`, 'info');

  try {
    const res = await fetch('/api/plants/dose', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ plant_id: currentActivePlant.id })
    });
    const result = await res.json();

    if (res.ok && result.success) {
      showToast(result.message, 'success');
      startCooldown(result.cooldown_seconds || 15);
      loadHistory();
      fetchStatus();
    } else {
      showToast(result.error || 'Failed to dispatch dose', 'error');
      if (result.cooldown) {
        startCooldown(result.cooldown_remaining || 15);
      } else {
        if (doseBtn) doseBtn.disabled = false;
      }
    }
  } catch (err) {
    showToast('Network error while dispatching dose: ' + err.message, 'error');
    if (doseBtn) doseBtn.disabled = false;
  }
}

/**
 * Send Pump Actuation Command (Field 8: 1=ON, 0=OFF, 2=AUTO)
 */
async function sendPumpCommand(cmd) {
  const buttons = [
    document.getElementById('continuousOnBtn'),
    document.getElementById('forceOffBtn'),
    document.getElementById('resumeAutoBtn'),
    document.getElementById('doseNowBtn')
  ].filter(Boolean);

  buttons.forEach(b => b.disabled = true);

  const commandLabels = { 1: 'Turn Pump ON (MANUAL)', 0: 'Turn Pump OFF (MANUAL)', 2: 'Resume AUTO Mode' };
  showToast(`Transmitting: ${commandLabels[cmd]}...`, 'info');

  const payload = { command: cmd };
  if (cmd === 2 && currentActivePlant) {
    payload.plant_id = currentActivePlant.id;
    payload.target_pulses = currentActivePlant.max_pulses;
    payload.target_ml = currentActivePlant.target_ml;
  }

  try {
    const res = await fetch('/api/pump', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
    const result = await res.json();

    if (res.ok && result.success) {
      showToast(result.message, 'success');
      startCooldown(result.cooldown_seconds || 15);
      loadHistory();
      fetchStatus();
    } else {
      showToast(result.error || 'Failed to send command', 'error');
      if (result.cooldown) {
        startCooldown(result.cooldown_remaining || 15);
      } else {
        buttons.forEach(b => b.disabled = false);
      }
    }
  } catch (err) {
    showToast('Network error: ' + err.message, 'error');
    buttons.forEach(b => b.disabled = false);
  }
}

/**
 * Handle Hardware Transmission Cooldown (Relay Guard)
 */
function startCooldown(seconds) {
  const container = document.getElementById('cooldownContainer');
  const timer = document.getElementById('cooldownTimer');
  const bar = document.getElementById('cooldownBar');
  const buttons = [
    document.getElementById('continuousOnBtn'),
    document.getElementById('forceOffBtn'),
    document.getElementById('resumeAutoBtn'),
    document.getElementById('doseNowBtn')
  ].filter(Boolean);

  buttons.forEach(b => b.disabled = true);
  if (container) container.classList.remove('hidden');

  let remaining = seconds;
  const total = seconds;

  if (cooldownInterval) clearInterval(cooldownInterval);

  cooldownInterval = setInterval(() => {
    remaining -= 0.5;
    if (remaining <= 0) {
      clearInterval(cooldownInterval);
      if (container) container.classList.add('hidden');
      buttons.forEach(b => b.disabled = false);
      fetchStatus();
    } else {
      if (timer) timer.innerText = Math.ceil(remaining) + 's';
      if (bar) {
        const pct = (remaining / total) * 100;
        bar.style.width = pct + '%';
      }
    }
  }, 500);
}

/**
 * Live Polling Countdown
 */
function startCountdown() {
  if (countdownTimer) clearInterval(countdownTimer);
  countdownTimer = setInterval(() => {
    refreshCountdown--;
    const el = document.getElementById('syncCountdown');
    if (el) el.innerText = refreshCountdown + 's';

    if (refreshCountdown <= 0) {
      resetCountdown();
      fetchStatus();
      loadHistory();
    }
  }, 1000);
}

function resetCountdown() {
  refreshCountdown = refreshIntervalSeconds || 3;
  const el = document.getElementById('syncCountdown');
  if (el) el.innerText = refreshCountdown + 's';
}

/**
 * Fetch Live Telemetry from Backend
 */
async function fetchStatus() {
  try {
    const res = await fetch('/api/status');
    const data = await res.json();

    if (!res.ok || !data.success) {
      updateBoardConnection(false, 'Sync Error');
      showToast(data.error || 'Failed to fetch telemetry data', 'error');
      return;
    }

    // Hardware Online / Offline Status
    const isLive = data.device && data.device.online;
    const statusText = data.device ? data.device.status_text : 'Offline';
    updateBoardConnection(isLive, statusText, data.device);

    if (isLive) {
      hideOfflineBanner();
    } else {
      const lastSeen = data.device ? data.device.last_seen : 'unknown';
      showOfflineBanner(`Notice: ESP32 board is currently offline (Last active: ${lastSeen}). Displaying last recorded session.`);
    }

    // Update KPI Metric Cards
    updateTelemetryKPIs(data.latest, data.mode, data.sensor_health);

    // Refresh history immediately if pump turned ON or OFF
    const isPumpRunning = Boolean(data.latest && (data.latest.pump_status === 1 || data.latest.pump_status === 1.0));
    if (window._prevPumpRunning !== undefined && window._prevPumpRunning !== isPumpRunning) {
      loadHistory();
    }
    window._prevPumpRunning = isPumpRunning;

    // Sync active crop / auto-resolved stage if backend advanced day/stage
    if (data.crop_info && allPlants.length > 0) {
      const resolved = allPlants.find(p => p.id === data.crop_info.id);
      if (resolved && (!currentActivePlant || currentActivePlant.id !== resolved.id || currentDaysOld !== data.crop_info.days_old)) {
        currentActivePlant = resolved;
        currentPlantingDate = data.crop_info.planting_date || currentPlantingDate;
        currentDaysOld = data.crop_info.days_old !== undefined ? data.crop_info.days_old : currentDaysOld;
        updateCropDisplay(currentActivePlant, currentPlantingDate, currentDaysOld);
      }
    }

    // Update Charts
    updateCharts(data.history);

    // Update Sensor Damage Alerts & Mobile Notifications
    updateSensorAlertsUI(data);

    // Update AI Field Advisor Card
    if (data.ai_advisor) {
      updateAIAdvisorUI(data.ai_advisor);
    }

  } catch (err) {
    console.error('Fetch error:', err);
    updateBoardConnection(false, 'Network Error');
  }
}

/**
 * Update AI Field Advisor Card (ML Microclimate Stress + Dry-Down ETA + Stage Care)
 */
function updateAIAdvisorUI(advisor) {
  if (!advisor) return;
  const badge = document.getElementById('aiStressBadge');
  const conf = document.getElementById('aiConfidenceBadge');
  const etaText = document.getElementById('aiNextEtaText');
  const actionEl = document.getElementById('aiFieldActionText');
  const tipEl = document.getElementById('aiStageTipText');
  const iconWrap = document.getElementById('aiAdvisorIconWrap');

  const sev = advisor.severity || 'optimal';
  const styleMap = {
    high: {
      badge: 'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-xs font-bold bg-rose-50 text-rose-700 border border-rose-200',
      icon: 'w-9 h-9 rounded-xl bg-rose-50 border border-rose-200 flex items-center justify-center shrink-0'
    },
    medium: {
      badge: 'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-xs font-bold bg-sky-50 text-sky-700 border border-sky-200',
      icon: 'w-9 h-9 rounded-xl bg-sky-50 border border-sky-200 flex items-center justify-center shrink-0'
    },
    advisory: {
      badge: 'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-xs font-bold bg-amber-50 text-amber-800 border border-amber-200',
      icon: 'w-9 h-9 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center shrink-0'
    },
    optimal: {
      badge: 'inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-xs font-bold bg-emerald-50 text-emerald-700 border border-emerald-200',
      icon: 'w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center shrink-0'
    }
  };
  const chosen = styleMap[sev] || styleMap.optimal;

  if (badge) {
    badge.className = chosen.badge;
    badge.innerText = advisor.stress_label || 'Optimal Field Climate';
  }
  if (iconWrap) {
    iconWrap.className = chosen.icon;
  }
  if (conf && advisor.confidence_pct !== undefined) {
    const accStr = advisor.real_test_accuracy ? ` • ${(advisor.real_test_accuracy * 100).toFixed(1)}% Real Acc.` : '';
    conf.innerText = `Confidence: ${Number(advisor.confidence_pct).toFixed(1)}%${accStr}`;
  }
  if (etaText) {
    etaText.innerText = advisor.next_irrigation_eta || '--';
  }
  if (actionEl && advisor.field_action) {
    actionEl.innerText = advisor.field_action;
  }
  if (tipEl && advisor.stage_care_tip) {
    tipEl.innerText = advisor.stage_care_tip;
  }
}

/**
 * Update Header Board Status Pill
 */
function updateBoardConnection(isLive, text, device) {
  const btn = document.getElementById('boardStatusBtn');
  const dot = document.getElementById('boardStatusDot');
  const txt = document.getElementById('boardStatusText');

  if (!btn || !dot || !txt) return;

  const devIp = (device && device.ip) ? device.ip : '192.168.0.103';
  const hubIp = (device && device.hub_ip) ? device.hub_ip : (window.location.hostname || '192.168.0.101');
  const hubMdnsUrl = (device && device.hub_mdns_url) ? device.hub_mdns_url : 'http://Royanas-MacBook-Pro.local:5050';

  if (isLive) {
    txt.innerText = `Online (${devIp})`;
    btn.title = `ESP32 Board IP: http://${devIp}\nMac Hub Server: http://${hubIp}:5050\nMobile PWA URL: ${hubMdnsUrl}\nClick to view network settings`;
    btn.className = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100 transition-colors cursor-pointer';
    dot.className = 'w-2 h-2 rounded-full bg-emerald-500 animate-pulse';
  } else {
    txt.innerText = text;
    btn.title = `ESP32 is Offline. Expected Device IP: http://${devIp}\nMac Hub Server: http://${hubIp}:5050\nMobile PWA URL: ${hubMdnsUrl}\nClick to view network settings`;
    btn.className = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 transition-colors cursor-pointer';
    dot.className = 'w-2 h-2 rounded-full bg-rose-500';
  }

  // Update Settings Modal IP displays
  const displayHub = document.getElementById('displayHubIp');
  const displayMdns = document.getElementById('displayHubMdns');
  const displayDev = document.getElementById('displayDeviceIp');
  if (displayHub) {
    displayHub.innerText = `http://${hubIp}:5050`;
  }
  if (displayMdns) {
    displayMdns.innerText = hubMdnsUrl;
  }
  if (displayDev) {
    displayDev.innerText = `http://${devIp} ↗`;
    displayDev.href = `http://${devIp}`;
  }
}

/**
 * Show / Hide Offline Notice Banner
 */
function showOfflineBanner(msg) {
  const banner = document.getElementById('offlineBanner');
  const text = document.getElementById('bannerText');
  if (banner && text) {
    text.innerText = msg;
    banner.classList.remove('hidden');
  }
}

function hideOfflineBanner() {
  const banner = document.getElementById('offlineBanner');
  if (banner) {
    banner.classList.add('hidden');
  }
}

/**
 * Update KPI Metric Cards on the Dashboard
 */
function updateTelemetryKPIs(latest, currentMode, sensorHealth) {
  if (!latest) return;

  // Mode Badge in Command Center
  const pumpModeBadge = document.getElementById('pumpModeBadge');
  if (pumpModeBadge && currentMode) {
    pumpModeBadge.innerText = 'Mode: ' + currentMode;
    if (currentMode.includes('MANUAL')) {
      pumpModeBadge.className = 'inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold bg-amber-50 text-amber-700 border border-amber-200';
    } else if (currentMode.includes('DOSING')) {
      pumpModeBadge.className = 'inline-flex items-center px-2.5 py-1 rounded-md text-xs font-bold bg-cyan-50 text-cyan-700 border border-cyan-200';
    } else {
      pumpModeBadge.className = 'inline-flex items-center px-2.5 py-1 rounded-md text-xs font-semibold bg-sky-50 text-sky-700 border border-sky-200';
    }
  }

  // Rain Sensor (GPIO 25) Badge
  const rainBadge = document.getElementById('rainStateBadge');
  const rainText = document.getElementById('rainStateText');
  const rainFault = Boolean(sensorHealth && sensorHealth.rain_fault);
  const isRaining = Number(latest.rain || 0) === 1;
  if (rainBadge && rainText) {
    if (rainFault) {
      rainBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200';
      rainText.innerText = 'Rain (25): Fault';
    } else if (isRaining) {
      rainBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold bg-sky-50 text-sky-700 border border-sky-200 animate-pulse';
      rainText.innerText = 'Rain (25): RAINING (Veto)';
    } else {
      rainBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-slate-100 text-slate-700 border border-slate-200';
      rainText.innerText = 'Rain (25): Dry';
    }
  }

  // Dynamic Romanenko ET0 Badge & ET-Adjusted Dose Hint
  const et0 = Number(latest.et0 !== undefined && latest.et0 !== null ? latest.et0 : 6.0);
  const etFactor = Number(latest.et_factor !== undefined && latest.et_factor !== null ? latest.et_factor : 1.0);
  const effThr = Number(latest.effective_threshold !== undefined && latest.effective_threshold !== null ? latest.effective_threshold : 30);
  const autoReason = String(latest.auto_reason || '');
  const et0Badge = document.getElementById('et0StateBadge');
  const et0Text = document.getElementById('et0StateText');
  if (et0Badge && et0Text) {
    const pct = Math.round((etFactor - 1.0) * 100);
    const pctStr = pct > 0 ? `+${pct}%` : `${pct}%`;
    et0Text.innerText = `ET₀: ${et0.toFixed(2)} mm/d (${etFactor.toFixed(2)}x${pct !== 0 ? ' ' + pctStr : ''})`;
    if (isRaining) {
      et0Badge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-sky-50 text-sky-700 border border-sky-200 tabular-nums';
    } else if (etFactor >= 1.08) {
      et0Badge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 tabular-nums';
    } else if (etFactor <= 0.92) {
      et0Badge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-cyan-50 text-cyan-800 border border-cyan-200 tabular-nums';
    } else {
      et0Badge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 tabular-nums';
    }
  }

  const effHint = document.getElementById('effectiveDoseHint');
  if (effHint) {
    const baseMl = currentActivePlant ? Number(currentActivePlant.target_ml || 150) : 150;
    const basePulses = currentActivePlant ? Number(currentActivePlant.max_pulses || 3273) : 3273;
    const adjMl = Math.round(baseMl * etFactor);
    const adjPulses = Math.round(basePulses * etFactor);
    const reasonLabels = {
      SKIPPED_RAIN: 'Rain Veto Active (Dose Skipped)',
      PAUSED_RAIN: 'Rain Veto Stopped Pump',
      SOAK_COOLDOWN: '3-Min Soak Cooldown',
      DHT_FALLBACK_MONITOR: 'DHT Fault Fallback (1.00x)',
      DOSING_FALLBACK: 'Dosing (DHT Fallback 1.00x)',
      DOSING_ET_SCALED: 'Dosing (ET0 Scaled)',
      BLOCKED_SOIL_FAULT: 'Blocked (Soil Sensor Fault)',
      STOPPED_SOIL_WET: 'Emergency Flood Stop (Soil >= 90%)'
    };
    const parts = [];
    if (Math.abs(etFactor - 1.0) >= 0.01) {
      parts.push(`ET₀ Effective: ${adjMl} mL (${adjPulses} p)`);
    }
    if (reasonLabels[autoReason]) {
      parts.push(reasonLabels[autoReason]);
    }
    if (parts.length > 0) {
      effHint.innerText = '• ' + parts.join(' • ');
      effHint.classList.remove('hidden');
    } else {
      effHint.classList.add('hidden');
    }
  }

  const kpiThresholdLabel = document.getElementById('kpiThresholdLabel');
  if (kpiThresholdLabel) {
    kpiThresholdLabel.innerText = `Dose ≤ ${effThr}%`;
  }

  // Field 1: Soil Moisture
  const sm = latest.soil_moisture;
  const kpiMoistureVal = document.getElementById('kpiMoistureVal');
  const kpiMoistureBar = document.getElementById('kpiMoistureBar');
  const kpiMoistureBadge = document.getElementById('kpiMoistureBadge');

  if (sm !== null && sm !== undefined) {
    const roundedSm = Math.round(sm);
    if (kpiMoistureVal) kpiMoistureVal.innerText = roundedSm;
    if (kpiMoistureBar) {
      kpiMoistureBar.style.width = Math.min(100, Math.max(0, roundedSm)) + '%';
      if (roundedSm <= effThr) kpiMoistureBar.className = 'h-full bg-rose-500 rounded-full transition-all duration-500';
      else if (roundedSm <= 65) kpiMoistureBar.className = 'h-full bg-emerald-500 rounded-full transition-all duration-500';
      else kpiMoistureBar.className = 'h-full bg-sky-500 rounded-full transition-all duration-500';
    }
    if (kpiMoistureBadge) {
      if (roundedSm <= effThr) {
        kpiMoistureBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-rose-50 text-rose-700 border border-rose-200';
        kpiMoistureBadge.innerText = 'DRY (Watering Needed)';
      } else if (roundedSm <= 65) {
        kpiMoistureBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200';
        kpiMoistureBadge.innerText = 'OPTIMAL MOISTURE';
      } else {
        kpiMoistureBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200';
        kpiMoistureBadge.innerText = 'SATURATED / WET';
      }
    }
  }

  // Field 2: Temperature
  const temp = latest.temperature;
  const kpiTempVal = document.getElementById('kpiTempVal');
  const kpiTempF = document.getElementById('kpiTempF');
  if (temp !== null && temp !== undefined) {
    if (kpiTempVal) kpiTempVal.innerText = temp.toFixed(1);
    const fahr = (temp * 9 / 5) + 32;
    if (kpiTempF) kpiTempF.innerText = fahr.toFixed(1) + ' °F';
  }

  // Field 3: Humidity
  const hum = latest.humidity;
  const kpiHumidityVal = document.getElementById('kpiHumidityVal');
  const kpiHumidityNote = document.getElementById('kpiHumidityNote');
  if (hum !== null && hum !== undefined) {
    if (kpiHumidityVal) kpiHumidityVal.innerText = hum.toFixed(1);
    if (kpiHumidityNote) {
      if (hum < 40) kpiHumidityNote.innerText = 'Dry Air';
      else if (hum <= 75) kpiHumidityNote.innerText = 'Optimal Comfort';
      else kpiHumidityNote.innerText = 'High Humidity';
    }
  }

  // Field 4: Water Flow
  const flow = latest.water_flow;
  const kpiFlowVal = document.getElementById('kpiFlowVal');
  const kpiFlowBadge = document.getElementById('kpiFlowBadge');
  if (flow !== null && flow !== undefined) {
    if (kpiFlowVal) kpiFlowVal.innerText = flow.toFixed(2);
    if (kpiFlowBadge) {
      if (flow > 0.05) {
        kpiFlowBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200 tabular-nums animate-pulse';
        kpiFlowBadge.innerText = 'Active Flowing 💦';
      } else {
        kpiFlowBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-medium bg-slate-100 text-slate-700 border border-slate-200 tabular-nums';
        kpiFlowBadge.innerText = 'Idle (0.00 L/min)';
      }
    }
  }

  // Field 5: Cumulative Water Used
  const used = latest.water_used;
  const kpiTotalWaterVal = document.getElementById('kpiTotalWaterVal');
  const kpiTotalWaterGal = document.getElementById('kpiTotalWaterGal');
  if (used !== null && used !== undefined) {
    if (kpiTotalWaterVal) kpiTotalWaterVal.innerText = used.toFixed(2);
    if (kpiTotalWaterGal) kpiTotalWaterGal.innerText = (used * 0.264172).toFixed(2) + ' Gal';
  }

  // Field 6: Pump Status & Command Center Relay Indicator
  const pump = latest.pump_status;
  const isPumpOn = (pump === 1 || pump === 1.0);
  const kpiPumpVal = document.getElementById('kpiPumpVal');
  const kpiPumpBadge = document.getElementById('kpiPumpBadge');
  const relayStateBadge = document.getElementById('relayStateBadge');
  const relayPulseDot = document.getElementById('relayPulseDot');
  const relayStateText = document.getElementById('relayStateText');

  if (kpiPumpVal) kpiPumpVal.innerText = isPumpOn ? '1.0' : '0.0';

  if (isPumpOn) {
    if (kpiPumpBadge) {
      kpiPumpBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200';
      kpiPumpBadge.innerText = 'PUMP ACTIVE 💦';
    }
    if (relayStateBadge) {
      relayStateBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold tracking-wide bg-emerald-50 text-emerald-700 border border-emerald-200';
    }
    if (relayPulseDot) {
      relayPulseDot.className = 'w-2 h-2 rounded-full bg-emerald-500 animate-pulse';
    }
    if (relayStateText) {
      relayStateText.innerText = 'RUNNING 💦';
    }
  } else {
    if (kpiPumpBadge) {
      kpiPumpBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-slate-100 text-slate-600 border border-slate-200';
      kpiPumpBadge.innerText = 'PUMP STANDBY';
    }
    if (relayStateBadge) {
      relayStateBadge.className = 'inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-bold tracking-wide bg-slate-100 text-slate-700 border border-slate-200';
    }
    if (relayPulseDot) {
      relayPulseDot.className = 'w-2 h-2 rounded-full bg-slate-400';
    }
    if (relayStateText) {
      relayStateText.innerText = 'STANDBY';
    }
  }

  // Field 7: Soil Sensor Raw ADC or Irrigation Status
  const adc = latest.irrigation_status;
  const kpiAdcTitle = document.getElementById('kpiAdcTitle');
  const kpiAdcVal = document.getElementById('kpiAdcVal');
  const kpiAdcBadge = document.getElementById('kpiAdcBadge');
  const kpiAdcTime = document.getElementById('kpiAdcTime');

  if (adc !== null && adc !== undefined) {
    const num = parseFloat(adc);
    if (!isNaN(num) && num > 100) {
      // Analog Raw ADC value from ESP32 (e.g. 2650 dry, 1172 wet)
      if (kpiAdcTitle) kpiAdcTitle.innerText = 'Soil Raw ADC (Field 7)';
      if (kpiAdcVal) kpiAdcVal.innerText = Math.round(num);
      if (kpiAdcBadge) {
        kpiAdcBadge.innerText = 'Soil Sensor Raw ADC';
        kpiAdcBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200';
      }
    } else if (num === 0 || adc === '0') {
      // Mode / Irrigation Status = 0 (MANUAL)
      if (kpiAdcTitle) kpiAdcTitle.innerText = 'Irrigation Status (Field 7)';
      if (kpiAdcVal) kpiAdcVal.innerText = '0 (MANUAL)';
      if (kpiAdcBadge) {
        kpiAdcBadge.innerText = 'Mode: Manual (0)';
        kpiAdcBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-amber-50 text-amber-700 border border-amber-200';
      }
    } else if (num === 1 || adc === '1') {
      // Mode / Irrigation Status = 1 (AUTO)
      if (kpiAdcTitle) kpiAdcTitle.innerText = 'Irrigation Status (Field 7)';
      if (kpiAdcVal) kpiAdcVal.innerText = '1 (AUTO)';
      if (kpiAdcBadge) {
        kpiAdcBadge.innerText = 'Mode: Auto (1)';
        kpiAdcBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium bg-sky-50 text-sky-700 border border-sky-200';
      }
    } else {
      if (kpiAdcVal) kpiAdcVal.innerText = adc;
    }
  }
  if (latest.sensor_timestamp && kpiAdcTime) {
    const d = new Date(latest.sensor_timestamp);
    kpiAdcTime.innerText = 'Synced ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  }
}

/**
 * Update Chart.js Series Data (Respects [Bar | Line] active modes)
 */
function updateCharts(history) {
  if (typeof Chart === 'undefined') return;
  if (!history || !history.timestamps || history.timestamps.length === 0) return;

  // In bar mode, display latest 12 points for wide, spacious bars with clear floating top value labels (matching Picture 1)
  const isAnyBar = (chartTypes.moisture === 'bar' || chartTypes.flow === 'bar' || chartTypes.weather === 'bar');
  const sliceCount = isAnyBar ? 12 : 35;

  const rawTimestamps = history.timestamps.slice(-sliceCount);
  const labels = rawTimestamps.map(ts => {
    const d = new Date(ts);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  });

  // Moisture & Pump Chart
  if (charts.moisture) {
    charts.moisture.data.labels = labels;
    charts.moisture.data.datasets[0].data = history.soil_moisture.slice(-sliceCount);
    charts.moisture.data.datasets[1].data = history.pump_status.slice(-sliceCount);
    charts.moisture.update('none');
  }

  // Water Flow Chart
  if (charts.flow) {
    charts.flow.data.labels = labels;
    charts.flow.data.datasets[0].data = history.water_flow.slice(-sliceCount);
    charts.flow.data.datasets[1].data = history.water_used.slice(-sliceCount);
    charts.flow.update('none');
  }

  // Weather Chart
  if (charts.weather) {
    charts.weather.data.labels = labels;
    charts.weather.data.datasets[0].data = history.temperature.slice(-sliceCount);
    charts.weather.data.datasets[1].data = history.humidity.slice(-sliceCount);
    charts.weather.update('none');
  }
}

/**
 * Setup [Bar | Line] chart type toggles for each chart card
 */
function setupChartToggles() {
  document.querySelectorAll('.chart-type-toggle').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const chartKey = btn.getAttribute('data-chart');
      const targetType = btn.getAttribute('data-type');
      if (!chartKey || !targetType || !charts[chartKey]) return;

      chartTypes[chartKey] = targetType;

      // Update active toggle styling
      const parent = btn.parentElement;
      if (parent) {
        parent.querySelectorAll('.chart-type-toggle').forEach(b => {
          if (b === btn) {
            b.className = 'chart-type-toggle px-2 py-0.5 rounded-md font-semibold text-slate-800 bg-white shadow-xs';
          } else {
            b.className = 'chart-type-toggle px-2 py-0.5 rounded-md font-medium text-slate-500 hover:text-slate-700';
          }
        });
      }

      const chart = charts[chartKey];
      chart.config.type = targetType;

      // Adjust visual styling per type
      chart.data.datasets.forEach(ds => {
        if (targetType === 'bar') {
          ds.borderRadius = 4;
          ds.borderWidth = 1;
          ds.fill = false;
        } else {
          ds.tension = 0.3;
          ds.borderWidth = 2;
          ds.borderRadius = 0;
          ds.fill = (ds.label.includes('Moisture') || ds.label.includes('Flow') || ds.label.includes('Temp') || ds.label.includes('Humidity'));
        }
      });

      chart.update();
    });
  });
}

/**
 * Format motor run time duration cleanly (e.g. 12.4s, 1m 20s)
 */
function formatDuration(sec) {
  if (sec === null || sec === undefined || isNaN(sec) || sec <= 0) return '--';
  if (sec < 60) return `${Number(sec).toFixed(1)}s`;
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  return `${m}m ${s}s`;
}

// Pagination state for Tree Irrigation History & Logs
const HISTORY_PAGE_SIZE = 10;
let historyCurrentPage = 1;

/**
 * Load Irrigation History Logs
 */
async function loadHistory() {
  try {
    const res = await fetch('/api/history');
    const data = await res.json();
    if (!data.success) return;

    cachedHistory = data.history || [];

    const logTotalBadge = document.getElementById('logTotalBadge');
    if (logTotalBadge && data.summary) {
      logTotalBadge.innerText = `Total: ${data.summary.total_water_liters} L`;
    }

    renderHistoryTable();

  } catch (err) {
    console.error('Failed to load history:', err);
  }
}

/**
 * Render Paginated Irrigation History Table (10 items per page)
 */
function renderHistoryTable(page = historyCurrentPage) {
  const tbody = document.getElementById('logsTableBody');
  const sessionCountBadge = document.getElementById('sessionCountBadge');
  const pageRangeEl = document.getElementById('historyPageRange');
  const totalCountEl = document.getElementById('historyTotalCount');
  const prevBtn = document.getElementById('historyPrevBtn');
  const nextBtn = document.getElementById('historyNextBtn');
  const firstBtn = document.getElementById('historyFirstBtn');
  const fwdBtn = document.getElementById('historyForwardBtn');
  const topPrevBtn = document.getElementById('topHistoryPrevBtn');
  const topNextBtn = document.getElementById('topHistoryNextBtn');
  const topFwdBtn = document.getElementById('topHistoryForwardBtn');
  const topPageIndicator = document.getElementById('topHistoryPageIndicator');
  const pageNumbersContainer = document.getElementById('historyPageNumbers');

  if (sessionCountBadge) {
    sessionCountBadge.innerText = `${cachedHistory.length} Sessions`;
  }

  if (!tbody) return;

  const totalItems = cachedHistory.length;
  if (totalItems === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="py-8 px-5 text-center text-xs text-slate-500">
          No irrigation sessions recorded yet. Click <strong>Dose</strong> above to dispatch a watering cycle.
        </td>
      </tr>
    `;
    if (pageRangeEl) pageRangeEl.innerText = '0–0';
    if (totalCountEl) totalCountEl.innerText = '0';
    if (topPageIndicator) topPageIndicator.innerText = 'Page 0 of 0';
    if (prevBtn) prevBtn.disabled = true;
    if (nextBtn) nextBtn.disabled = true;
    if (firstBtn) firstBtn.disabled = true;
    if (fwdBtn) fwdBtn.disabled = true;
    if (topPrevBtn) topPrevBtn.disabled = true;
    if (topNextBtn) topNextBtn.disabled = true;
    if (topFwdBtn) topFwdBtn.disabled = true;
    if (pageNumbersContainer) pageNumbersContainer.innerHTML = '';
    return;
  }

  const totalPages = Math.max(1, Math.ceil(totalItems / HISTORY_PAGE_SIZE));
  historyCurrentPage = Math.min(Math.max(1, page), totalPages);

  const startIndex = (historyCurrentPage - 1) * HISTORY_PAGE_SIZE;
  const endIndex = Math.min(startIndex + HISTORY_PAGE_SIZE, totalItems);
  const pageItems = cachedHistory.slice(startIndex, endIndex);

  if (pageRangeEl) pageRangeEl.innerText = `${startIndex + 1}–${endIndex}`;
  if (totalCountEl) totalCountEl.innerText = `${totalItems}`;
  if (topPageIndicator) topPageIndicator.innerText = `Page ${historyCurrentPage} of ${totalPages}`;

  const isFirst = (historyCurrentPage <= 1);
  const isLast = (historyCurrentPage >= totalPages);

  if (prevBtn) prevBtn.disabled = isFirst;
  if (firstBtn) firstBtn.disabled = isFirst;
  if (topPrevBtn) topPrevBtn.disabled = isFirst;

  if (nextBtn) nextBtn.disabled = isLast;
  if (fwdBtn) fwdBtn.disabled = isLast;
  if (topNextBtn) topNextBtn.disabled = isLast;
  if (topFwdBtn) topFwdBtn.disabled = isLast;

  // Render Page Number Pills
  if (pageNumbersContainer) {
    pageNumbersContainer.innerHTML = '';
    
    const pagesToShow = [];
    if (totalPages <= 7) {
      for (let i = 1; i <= totalPages; i++) pagesToShow.push(i);
    } else {
      pagesToShow.push(1);
      if (historyCurrentPage > 3) pagesToShow.push('...');
      const start = Math.max(2, historyCurrentPage - 1);
      const end = Math.min(totalPages - 1, historyCurrentPage + 1);
      for (let i = start; i <= end; i++) {
        if (!pagesToShow.includes(i)) pagesToShow.push(i);
      }
      if (historyCurrentPage < totalPages - 2) pagesToShow.push('...');
      if (!pagesToShow.includes(totalPages)) pagesToShow.push(totalPages);
    }

    pagesToShow.forEach(p => {
      if (p === '...') {
        const span = document.createElement('span');
        span.className = 'px-1.5 text-slate-400 select-none';
        span.innerText = '…';
        pageNumbersContainer.appendChild(span);
      } else {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.innerText = p;
        if (p === historyCurrentPage) {
          btn.className = 'min-w-[28px] h-7 px-2 rounded-md text-xs font-semibold bg-emerald-600 text-white shadow-2xs';
        } else {
          btn.className = 'min-w-[28px] h-7 px-2 rounded-md text-xs font-medium bg-white text-slate-700 hover:bg-slate-100 border border-slate-200 transition-colors cursor-pointer';
          btn.addEventListener('click', () => {
            renderHistoryTable(p);
          });
        }
        pageNumbersContainer.appendChild(btn);
      }
    });
  }

  // Populate Table Rows (10 per page)
  tbody.innerHTML = '';
  pageItems.forEach(item => {
    const d = new Date(item.timestamp);
    const timeStr = d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' +
                    d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

    const tr = document.createElement('tr');
    tr.className = 'hover:bg-slate-50/70 transition-colors';

    const isAuto = item.trigger && item.trigger.includes('AUTO');
    const isOverride = item.trigger && item.trigger.includes('OVERRIDE');
    const triggerBadgeClass = isAuto
      ? 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200'
      : (isOverride
          ? 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-amber-50 text-amber-700 border border-amber-200'
          : 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-100 text-slate-600 border border-slate-200');

    const triggerLabel = isAuto ? 'Auto Threshold' : (isOverride ? 'Manual Override' : (item.trigger || 'Manual'));

    const isRunning = (item.status === 'RUNNING' || item.status === 'PUMPING');
    const isDispatched = (item.status === 'DISPATCHED');
    const isActual = Boolean(item.actual_duration_seconds);

    const durationSec = (item.duration_seconds !== null && item.duration_seconds !== undefined)
      ? item.duration_seconds
      : (item.target_pulses ? (item.target_pulses / 98.0) : 0);
    const durationText = formatDuration(durationSec);

    let durationBadge = '';
    if (isRunning) {
      durationBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 animate-pulse" title="Motor currently running"><i data-lucide="timer" class="w-3 h-3 text-emerald-600"></i>Active</span>`;
    } else if (isActual) {
      durationBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 tabular-nums" title="Actual motor run time"><i data-lucide="timer" class="w-3 h-3 text-emerald-600"></i>${durationText}</span>`;
    } else {
      durationBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200 tabular-nums" title="Estimated duration (~1.0 L/min flow)"><i data-lucide="timer" class="w-3 h-3 text-slate-400"></i>~${durationText}</span>`;
    }

    let statusBadge = '';
    if (isRunning) {
      statusBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold text-xs bg-emerald-50 text-emerald-700 border border-emerald-200 animate-pulse"><i data-lucide="droplet" class="w-3 h-3 text-emerald-600"></i>Pumping 💦</span>`;
    } else if (isDispatched) {
      statusBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-medium text-xs bg-sky-50 text-sky-700 border border-sky-200"><i data-lucide="clock" class="w-3 h-3 text-sky-600"></i>Dispatched</span>`;
    } else {
      statusBadge = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-medium text-xs bg-emerald-50 text-emerald-700 border border-emerald-200"><i data-lucide="check" class="w-3 h-3 text-emerald-600"></i>Completed</span>`;
    }

    const mlText = (item.target_ml && item.target_ml > 0)
      ? `${item.target_ml} mL`
      : (isRunning ? '<span class="text-emerald-600 italic">Pumping...</span>' : '--');

    const pulsesText = (item.target_pulses && item.target_pulses > 0)
      ? `${item.target_pulses} p`
      : (isRunning ? '<span class="text-emerald-600 italic">Counting...</span>' : '--');

    tr.innerHTML = `
      <td class="py-3 px-5 text-xs text-slate-500 tabular-nums">${timeStr}</td>
      <td class="py-3 px-4 font-semibold text-slate-900">${item.crop_name || 'Crop'}</td>
      <td class="py-3 px-4 text-xs">
        <span class="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200">
          ${item.stage || 'General'}
        </span>
      </td>
      <td class="py-3 px-4 text-xs font-semibold text-sky-700 tabular-nums">${mlText}</td>
      <td class="py-3 px-4 text-xs font-semibold text-emerald-700 tabular-nums">${pulsesText}</td>
      <td class="py-3 px-4 text-xs">${durationBadge}</td>
      <td class="py-3 px-4 text-xs">
        <span class="${triggerBadgeClass}">${triggerLabel}</span>
      </td>
      <td class="py-3 px-5 text-right text-xs">
        ${statusBadge}
      </td>
    `;
    tbody.appendChild(tr);
  });

  if (window.lucide) window.lucide.createIcons();
}

/**
 * Clear Logs Confirmation
 */
async function handleClearLogsConfirm() {
  try {
    const res = await fetch('/api/history', { method: 'DELETE' });
    const result = await res.json();
    if (result.success) {
      showToast('Irrigation history cleared successfully!', 'info');
      closeModal('clearLogsModal');
      historyCurrentPage = 1;
      loadHistory();
    } else {
      showToast('Failed to clear logs: ' + (result.error || 'Unknown error'), 'error');
    }
  } catch (err) {
    showToast('Failed to clear history: ' + err.message, 'error');
  }
}

/**
 * Reset Cumulative Water Totalizer
 */
async function handleResetTotalWater() {
  if (!confirm('Are you sure you want to reset the cumulative water meter to 0.00 L?')) {
    return;
  }

  showToast('Resetting cumulative water meter...', 'info');

  try {
    const res = await fetch('/api/water/reset', { method: 'POST' });
    const result = await res.json();

    if (res.ok && result.success) {
      showToast(result.message, 'success');
      const kpiTotalWaterVal = document.getElementById('kpiTotalWaterVal');
      const kpiTotalWaterGal = document.getElementById('kpiTotalWaterGal');
      if (kpiTotalWaterVal) kpiTotalWaterVal.innerText = '0.00';
      if (kpiTotalWaterGal) kpiTotalWaterGal.innerText = '0.00 Gal';
      fetchStatus();
    } else {
      showToast(result.error || 'Failed to reset water meter', 'error');
    }
  } catch (err) {
    showToast('Network error while resetting water meter: ' + err.message, 'error');
  }
}

/**
 * Export Logs as CSV
 */
function exportLogsToCsv() {
  if (!cachedHistory || cachedHistory.length === 0) {
    showToast('No logs available to export', 'warning');
    return;
  }

  let csvContent = 'data:text/csv;charset=utf-8,';
  csvContent += 'Timestamp,Crop Name,Growth Stage,Target Dose (mL),Target Pulses (YFS401),Motor Run Time (s),Trigger Mode,Status\n';

  cachedHistory.forEach(row => {
    const time = `"${row.timestamp}"`;
    const crop = `"${row.crop_name || ''}"`;
    const stage = `"${row.stage || ''}"`;
    const ml = row.target_ml || 0;
    const pulses = row.target_pulses || 0;
    const durSec = (row.duration_seconds !== null && row.duration_seconds !== undefined)
      ? Number(row.duration_seconds).toFixed(1)
      : (row.target_pulses ? (row.target_pulses / 98.0).toFixed(1) : '');
    const trigger = `"${row.trigger || ''}"`;
    const status = `"${row.status || ''}"`;
    csvContent += [time, crop, stage, ml, pulses, durSec, trigger, status].join(',') + '\n';
  });

  const encodedUri = encodeURI(csvContent);
  const link = document.createElement('a');
  link.setAttribute('href', encodedUri);
  link.setAttribute('download', `irrigation_history_${new Date().toISOString().slice(0, 10)}.csv`);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  showToast('Exported irrigation logs to CSV', 'success');
}

/**
 * Toast Notification System
 */
function showToast(message, type = 'info') {
  const container = document.getElementById('toastContainer');
  if (!container) return;

  const toast = document.createElement('div');
  toast.className = 'pointer-events-auto flex items-center gap-3 px-4 py-3 rounded-xl border shadow-lg bg-white transition-all transform duration-300 translate-y-2 opacity-0 max-w-sm';

  let iconHtml = '<i data-lucide="info" class="w-4 h-4 text-sky-600"></i>';
  let borderClass = 'border-slate-200';

  if (type === 'success') {
    iconHtml = '<i data-lucide="check-circle" class="w-4 h-4 text-emerald-600"></i>';
    borderClass = 'border-emerald-200';
  } else if (type === 'error' || type === 'danger') {
    iconHtml = '<i data-lucide="alert-circle" class="w-4 h-4 text-rose-600"></i>';
    borderClass = 'border-rose-200';
  } else if (type === 'warning') {
    iconHtml = '<i data-lucide="alert-triangle" class="w-4 h-4 text-amber-600"></i>';
    borderClass = 'border-amber-200';
  }

  toast.classList.add(borderClass);
  toast.innerHTML = `
    <div class="shrink-0">${iconHtml}</div>
    <div class="text-xs text-slate-800 leading-snug flex-1 font-medium">${message}</div>
    <button type="button" class="text-slate-400 hover:text-slate-600 shrink-0">
      <i data-lucide="x" class="w-3.5 h-3.5"></i>
    </button>
  `;

  const closeBtn = toast.querySelector('button');
  closeBtn.addEventListener('click', () => {
    toast.classList.add('opacity-0', 'translate-y-2');
    setTimeout(() => toast.remove(), 300);
  });

  container.appendChild(toast);
  if (window.lucide) window.lucide.createIcons();

  // Animate in
  requestAnimationFrame(() => {
    toast.classList.remove('opacity-0', 'translate-y-2');
  });

  // Auto remove after 4.5 seconds
  setTimeout(() => {
    if (toast.parentElement) {
      toast.classList.add('opacity-0', 'translate-y-2');
      setTimeout(() => toast.remove(), 300);
    }
  }, 4500);
}

/**
 * Initialize Progressive Web App (Service Worker + Install Button)
 */
let deferredInstallPrompt = null;

function initPWA() {
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch((err) => {
      console.warn('Service worker registration skipped:', err);
    });
  }

  const installBtn = document.getElementById('installAppBtn');
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    deferredInstallPrompt = e;
    if (installBtn) {
      installBtn.classList.remove('hidden');
    }
  });

  if (installBtn) {
    installBtn.addEventListener('click', async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      const choice = await deferredInstallPrompt.userChoice;
      if (choice && choice.outcome === 'accepted') {
        installBtn.classList.add('hidden');
      }
      deferredInstallPrompt = null;
    });
  }

  window.addEventListener('appinstalled', () => {
    if (installBtn) installBtn.classList.add('hidden');
    deferredInstallPrompt = null;
    showToast('Smart Irrigation installed as an App!', 'success');
  });
}

// ==========================================
// SENSOR DAMAGE ALERTS & NTFY PUSH UI
// ==========================================
let lastSeenAlertId = null;

function updateSensorAlertsUI(data) {
  const activeAlerts = data.active_alerts || [];
  const allAlerts = data.alerts || [];
  const unread = data.unread_alerts_count || 0;

  // 1. Update Notification Bell Badge
  const badge = document.getElementById('alertsUnreadBadge');
  if (badge) {
    if (unread > 0) {
      badge.innerText = unread > 9 ? '9+' : String(unread);
      badge.classList.remove('hidden');
    } else {
      badge.classList.add('hidden');
    }
  }

  // 2. Top Red Sensor Damage Alert Banner
  const banner = document.getElementById('sensorFaultBanner');
  const bannerText = document.getElementById('sensorFaultBannerText');
  if (banner && bannerText) {
    if (activeAlerts.length > 0) {
      bannerText.innerText = activeAlerts.map(a => a.message).join(' | ');
      banner.classList.remove('hidden');
    } else {
      banner.classList.add('hidden');
    }
  }

  // 3. Highlight faulty KPI badges
  const health = data.sensor_health || {};
  const soilBadge = document.getElementById('kpiMoistureBadge');
  if (soilBadge && health.soil_fault) {
    soilBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-rose-600 text-white';
    soilBadge.innerText = 'SENSOR FAULT';
  }
  const flowBadge = document.getElementById('kpiFlowBadge');
  if (flowBadge && health.flow_fault) {
    flowBadge.className = 'inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-bold bg-rose-600 text-white';
    flowBadge.innerText = 'NO FLOW FAULT';
  }

  // 4. Toast alert on brand new sensor fault
  if (allAlerts.length > 0) {
    const newest = allAlerts[0];
    if (lastSeenAlertId !== null && newest.id > lastSeenAlertId && newest.severity !== 'resolved') {
      showToast(`${newest.sensor_name}: ${newest.message}`, 'error');
    }
    lastSeenAlertId = newest.id;
  } else if (lastSeenAlertId === null) {
    lastSeenAlertId = 0;
  }

  renderAlertsList(activeAlerts, allAlerts);
}

function renderAlertsList(activeAlerts, allAlerts) {
  const container = document.getElementById('alertsListContainer');
  if (!container) return;

  if ((!activeAlerts || activeAlerts.length === 0) && (!allAlerts || allAlerts.length === 0)) {
    container.innerHTML = '<p class="text-xs text-slate-500 text-center py-6">All sensors are operating normally.</p>';
    return;
  }

  const itemsHtml = [];

  if (activeAlerts && activeAlerts.length > 0) {
    itemsHtml.push('<div class="text-[11px] font-bold uppercase tracking-wider text-rose-700 px-1">Active Faults Now</div>');
    activeAlerts.forEach(a => {
      itemsHtml.push(`
        <div class="p-3 rounded-xl bg-rose-50 border border-rose-200 flex items-start gap-2.5">
          <span class="w-2 h-2 rounded-full bg-rose-600 mt-1.5 shrink-0 animate-pulse"></span>
          <div class="text-xs space-y-0.5">
            <div class="font-bold text-rose-900">${a.sensor_name}</div>
            <div class="text-rose-800">${a.message}</div>
          </div>
        </div>
      `);
    });
  }

  if (allAlerts && allAlerts.length > 0) {
    itemsHtml.push('<div class="text-[11px] font-bold uppercase tracking-wider text-slate-500 px-1 pt-2">Alert Log History</div>');
    allAlerts.forEach(a => {
      const isResolved = a.severity === 'resolved';
      const cardClass = isResolved
        ? 'bg-emerald-50/70 border-emerald-200 text-emerald-900'
        : (a.severity === 'warning' ? 'bg-amber-50/80 border-amber-200 text-amber-900' : 'bg-white border-rose-200 text-slate-800');
      const badgeClass = isResolved
        ? 'bg-emerald-100 text-emerald-800'
        : (a.severity === 'warning' ? 'bg-amber-100 text-amber-800' : 'bg-rose-100 text-rose-800');
      itemsHtml.push(`
        <div class="p-3 rounded-xl border ${cardClass} space-y-1">
          <div class="flex items-center justify-between gap-2 text-xs">
            <span class="font-semibold">${a.sensor_name}</span>
            <span class="px-1.5 py-0.5 rounded text-[10px] font-bold uppercase ${badgeClass}">${a.severity}</span>
          </div>
          <p class="text-[11px] opacity-90">${a.message}</p>
          <div class="text-[10px] text-slate-400 font-mono">${a.timestamp || ''}</div>
        </div>
      `);
    });
  }

  container.innerHTML = itemsHtml.join('');
}

async function openAlertsModal() {
  openModal('alertsModal');
  try {
    const res = await fetch('/api/alerts');
    const data = await res.json();
    if (data.success) {
      renderAlertsList(data.active_alerts || [], data.alerts || []);
    }
  } catch (err) {
    console.error('Failed to load alerts:', err);
  }
}

async function handleAcknowledgeAlerts() {
  try {
    const res = await fetch('/api/alerts/ack', { method: 'POST' });
    const data = await res.json();
    if (data.success) {
      showToast('All alerts marked as read', 'success');
      fetchStatus();
    }
  } catch (err) {
    showToast('Failed to acknowledge alerts', 'error');
  }
}

async function handleClearAlerts() {
  try {
    const res = await fetch('/api/alerts/clear', { method: 'DELETE' });
    const data = await res.json();
    if (data.success) {
      showToast('Alert history cleared', 'info');
      fetchStatus();
    }
  } catch (err) {
    showToast('Failed to clear alert history', 'error');
  }
}

async function handleTestNtfy() {
  const topic = document.getElementById('inputNtfyTopic')?.value.trim() || '';
  const btn = document.getElementById('testNtfyBtn');
  if (btn) btn.disabled = true;
  try {
    const res = await fetch('/api/alerts/test-ntfy', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ntfy_topic: topic })
    });
    const data = await res.json();
    if (res.ok && data.success) {
      showToast(data.message, 'success');
    } else {
      showToast(data.error || 'Failed to send test push', 'error');
    }
  } catch (err) {
    showToast('Network error sending ntfy test: ' + err.message, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}
