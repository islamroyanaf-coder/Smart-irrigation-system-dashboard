/**
 * Smart Irrigation & Crop Manager - Interactive Dashboard
 * Connects Tailwind UI with Flask Backend & ThingSpeak IoT Telemetry
 */

// Global State
let refreshCountdown = 15;
let countdownTimer = null;
let cooldownInterval = null;
let charts = {};
let currentActivePlant = null;
let allPlants = [];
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

document.addEventListener('DOMContentLoaded', () => {
  // Initialize Lucide icons
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // Initialize Charts & Telemetry
  initCharts();
  loadConfig();
  loadPlants();
  loadHistory();
  fetchStatus();
  startCountdown();

  // Bind Header & UI Action Listeners
  bindEventListeners();
});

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

  // Toggle Read API Key visibility
  const toggleReadKeyBtn = document.getElementById('toggleReadKeyVisibility');
  const inputReadKey = document.getElementById('inputReadKey');
  if (toggleReadKeyBtn && inputReadKey) {
    toggleReadKeyBtn.addEventListener('click', () => {
      togglePasswordVisibility(inputReadKey, toggleReadKeyBtn);
    });
  }

  // Toggle Write API Key visibility
  const toggleWriteKeyBtn = document.getElementById('toggleWriteKeyVisibility');
  const inputWriteKey = document.getElementById('inputWriteKey');
  if (toggleWriteKeyBtn && inputWriteKey) {
    toggleWriteKeyBtn.addEventListener('click', () => {
      togglePasswordVisibility(inputWriteKey, toggleWriteKeyBtn);
    });
  }

  // Add Tree Modal Controls
  const openAddTreeBtn = document.getElementById('openAddTreeBtn');
  if (openAddTreeBtn) {
    openAddTreeBtn.addEventListener('click', () => {
      const alertBox = document.getElementById('addTreeAlert');
      if (alertBox) alertBox.classList.add('hidden');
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
      const factor = parseFloat(newCropFactor.value) || 5.88;
      const pulses = Math.round(dose * factor);
      const preview = document.getElementById('newCropPulsesPreview');
      if (preview) {
        preview.innerText = `${pulses} pulses`;
      }
    };
    newCropDose.addEventListener('input', updatePreview);
    newCropFactor.addEventListener('input', updatePreview);
  }

  // Crop & Stage Dropdown Changes
  const cropSelect = document.getElementById('cropSelect');
  if (cropSelect) {
    cropSelect.addEventListener('change', onCropSelectChanged);
  }
  const stageSelect = document.getElementById('stageSelect');
  if (stageSelect) {
    stageSelect.addEventListener('change', onStageSelectChanged);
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

  // Close modals on overlay background click
  ['addTreeModal', 'settingsModal', 'clearLogsModal'].forEach(id => {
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

/**
 * Initialize Chart.js Instances with Clean Light Aesthetic
 */
function initCharts() {
  const commonOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { intersect: false, mode: 'index' },
    plugins: {
      legend: {
        position: 'top',
        align: 'end',
        labels: {
          color: CHART_COLORS.text,
          font: { family: 'Inter', size: 11, weight: '500' },
          boxWidth: 12,
          usePointStyle: true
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
              backgroundColor: context.dataset.borderColor
            };
          }
        }
      }
    },
    scales: {
      x: {
        grid: { color: CHART_COLORS.grid, drawBorder: false },
        ticks: { color: CHART_COLORS.text, maxTicksLimit: 7, font: { family: 'Inter', size: 10 } }
      },
      y: {
        grid: { color: CHART_COLORS.grid, drawBorder: false },
        ticks: { color: CHART_COLORS.text, font: { family: 'Inter', size: 10 } }
      }
    }
  };

  // 1. Soil Moisture vs Pump Activity
  const ctxMoisture = document.getElementById('moisturePumpChart');
  if (ctxMoisture) {
    charts.moisture = new Chart(ctxMoisture.getContext('2d'), {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Soil Moisture (%)',
            data: [],
            borderColor: CHART_COLORS.emerald,
            backgroundColor: CHART_COLORS.emeraldFill,
            fill: true,
            tension: 0.35,
            borderWidth: 2,
            yAxisID: 'y'
          },
          {
            label: 'Pump Relay (1=ON, 0=OFF)',
            data: [],
            borderColor: CHART_COLORS.rose,
            backgroundColor: CHART_COLORS.roseFill,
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
            title: { display: true, text: 'Moisture %', color: CHART_COLORS.text, font: { size: 10 } }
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
  }

  // 2. Water Flow Dynamics
  const ctxFlow = document.getElementById('waterFlowChart');
  if (ctxFlow) {
    charts.flow = new Chart(ctxFlow.getContext('2d'), {
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Flow Rate (L/min)',
            data: [],
            borderColor: CHART_COLORS.sky,
            backgroundColor: CHART_COLORS.skyFill,
            fill: true,
            tension: 0.3,
            borderWidth: 2,
            yAxisID: 'y'
          },
          {
            label: 'Total Water (L)',
            data: [],
            borderColor: CHART_COLORS.indigo,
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
      type: 'line',
      data: {
        labels: [],
        datasets: [
          {
            label: 'Temperature (°C)',
            data: [],
            borderColor: CHART_COLORS.amber,
            backgroundColor: CHART_COLORS.amberFill,
            tension: 0.3,
            borderWidth: 2
          },
          {
            label: 'Humidity (%)',
            data: [],
            borderColor: CHART_COLORS.cyan,
            backgroundColor: CHART_COLORS.cyanFill,
            tension: 0.3,
            borderWidth: 2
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

    const inputChannel = document.getElementById('inputChannelId');
    const inputReadKey = document.getElementById('inputReadKey');
    const inputWriteKey = document.getElementById('inputWriteKey');
    const channelBadge = document.getElementById('channelBadge');

    if (inputChannel && data.channel_id) {
      inputChannel.value = data.channel_id;
      if (channelBadge) channelBadge.innerText = 'Channel: #' + data.channel_id;
    }
    if (inputReadKey && data.read_api_key) {
      inputReadKey.value = data.read_api_key;
    }
    if (inputWriteKey && data.write_api_key) {
      inputWriteKey.value = data.write_api_key;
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
  const channelId = document.getElementById('inputChannelId').value.trim();
  const readKey = document.getElementById('inputReadKey').value.trim();
  const writeKey = document.getElementById('inputWriteKey').value.trim();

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
      if (alertBox) {
        alertBox.className = 'text-xs text-emerald-600 font-medium';
        alertBox.innerText = 'Configuration saved successfully! Refreshing...';
        alertBox.classList.remove('hidden');
      }
      const channelBadge = document.getElementById('channelBadge');
      if (channelBadge && channelId) channelBadge.innerText = 'Channel: #' + channelId;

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
      currentActivePlant = data.active_plant || (allPlants.length > 0 ? allPlants[0] : null);

      populateCropDropdown(allPlants, currentActivePlant);
      populateStageDropdown(allPlants, currentActivePlant);
      updateCropDisplay(currentActivePlant);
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
 * Populate the Stage Selector (<select id="stageSelect">) for the selected crop
 */
function populateStageDropdown(plants, activePlant) {
  const stageSelect = document.getElementById('stageSelect');
  if (!stageSelect || !activePlant) return;

  stageSelect.innerHTML = '';

  // Filter all stages for this crop
  const stagesForCrop = plants.filter(p => p.name.toLowerCase() === activePlant.name.toLowerCase());
  const stages = stagesForCrop.length > 0 ? stagesForCrop : [activePlant];

  stages.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.id;
    opt.textContent = `${p.stage} (${p.target_ml} mL / ${p.max_pulses} p)`;
    if (p.id === activePlant.id) {
      opt.selected = true;
    }
    stageSelect.appendChild(opt);
  });
}

/**
 * Update Command Center Header Text & Dose Button
 */
function updateCropDisplay(plant) {
  if (!plant) return;

  const selectedCropName = document.getElementById('selectedCropName');
  if (selectedCropName) selectedCropName.innerText = plant.name;

  const targetDoseText = document.getElementById('targetDoseText');
  if (targetDoseText) targetDoseText.innerText = `${plant.target_ml} mL`;

  const maxPulsesText = document.getElementById('maxPulsesText');
  if (maxPulsesText) maxPulsesText.innerText = `${plant.max_pulses} pulses`;

  const doseBtnLabel = document.getElementById('doseBtnLabel');
  if (doseBtnLabel) doseBtnLabel.innerText = `Dose ${plant.target_ml} mL (${plant.max_pulses} p)`;
}

/**
 * When User Selects a Different Crop Name
 */
async function onCropSelectChanged() {
  const cropSelect = document.getElementById('cropSelect');
  if (!cropSelect) return;

  const selectedName = cropSelect.value;
  // Find first stage for this crop
  const match = allPlants.find(p => p.name.toLowerCase() === selectedName.toLowerCase());
  if (match) {
    await selectActiveCrop(match.id);
  }
}

/**
 * When User Selects a Different Growth Stage
 */
async function onStageSelectChanged() {
  const stageSelect = document.getElementById('stageSelect');
  if (!stageSelect) return;

  const selectedPlantId = stageSelect.value;
  await selectActiveCrop(selectedPlantId);
}

/**
 * Switch Active Crop on Backend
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
      currentActivePlant = allPlants.find(p => p.id === plantId) || currentActivePlant;
      populateStageDropdown(allPlants, currentActivePlant);
      updateCropDisplay(currentActivePlant);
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
  const selectStage = document.getElementById('newCropStage').value;
  const customStage = document.getElementById('customCropStageInput').value.trim();
  const stage = (selectStage === 'custom') ? customStage : selectStage;
  const dose = parseFloat(document.getElementById('newCropDose').value);
  const factor = parseFloat(document.getElementById('newCropFactor').value) || 5.88;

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
 * Handle 15s ThingSpeak Transmission Cooldown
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
 * 15-second Polling Countdown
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
  refreshCountdown = 15;
  const el = document.getElementById('syncCountdown');
  if (el) el.innerText = '15s';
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
      if (data.needs_api_key) {
        showOfflineBanner(data.error);
      } else {
        showToast(data.error || 'Failed to fetch ThingSpeak data', 'error');
      }
      return;
    }

    // Hardware Online / Offline Status
    const isLive = data.device && data.device.online;
    const statusText = data.device ? data.device.status_text : 'Offline';
    updateBoardConnection(isLive, statusText);

    if (isLive) {
      hideOfflineBanner();
    } else {
      const lastSeen = data.device ? data.device.last_seen : 'unknown';
      showOfflineBanner(`Notice: ESP32 board is currently offline (Last active: ${lastSeen}). Displaying last recorded session.`);
    }

    // Update KPI Metric Cards
    updateTelemetryKPIs(data.latest, data.mode);

    // Update Charts
    updateCharts(data.history);

  } catch (err) {
    console.error('Fetch error:', err);
    updateBoardConnection(false, 'Network Error');
  }
}

/**
 * Update Header Board Status Pill
 */
function updateBoardConnection(isLive, text) {
  const btn = document.getElementById('boardStatusBtn');
  const dot = document.getElementById('boardStatusDot');
  const txt = document.getElementById('boardStatusText');

  if (!btn || !dot || !txt) return;

  txt.innerText = text;

  if (isLive) {
    btn.className = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 hover:bg-emerald-100 transition-colors';
    dot.className = 'w-2 h-2 rounded-full bg-emerald-500 animate-pulse';
  } else {
    btn.className = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 transition-colors';
    dot.className = 'w-2 h-2 rounded-full bg-rose-500';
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
function updateTelemetryKPIs(latest, currentMode) {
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
      if (roundedSm < 30) kpiMoistureBar.className = 'h-full bg-rose-500 rounded-full transition-all duration-500';
      else if (roundedSm <= 65) kpiMoistureBar.className = 'h-full bg-emerald-500 rounded-full transition-all duration-500';
      else kpiMoistureBar.className = 'h-full bg-sky-500 rounded-full transition-all duration-500';
    }
    if (kpiMoistureBadge) {
      if (roundedSm < 30) {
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
 * Update Chart.js Series Data
 */
function updateCharts(history) {
  if (!history || !history.timestamps || history.timestamps.length === 0) return;

  const labels = history.timestamps.map(ts => {
    const d = new Date(ts);
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  });

  // Moisture & Pump Chart
  if (charts.moisture) {
    charts.moisture.data.labels = labels;
    charts.moisture.data.datasets[0].data = history.soil_moisture;
    charts.moisture.data.datasets[1].data = history.pump_status;
    charts.moisture.update('none');
  }

  // Water Flow Chart
  if (charts.flow) {
    charts.flow.data.labels = labels;
    charts.flow.data.datasets[0].data = history.water_flow;
    charts.flow.data.datasets[1].data = history.water_used;
    charts.flow.update('none');
  }

  // Weather Chart
  if (charts.weather) {
    charts.weather.data.labels = labels;
    charts.weather.data.datasets[0].data = history.temperature;
    charts.weather.data.datasets[1].data = history.humidity;
    charts.weather.update('none');
  }
}

/**
 * Load Irrigation History Logs
 */
async function loadHistory() {
  try {
    const res = await fetch('/api/history');
    const data = await res.json();
    if (!data.success) return;

    cachedHistory = data.history || [];

    const tbody = document.getElementById('logsTableBody');
    const sessionCountBadge = document.getElementById('sessionCountBadge');
    const logTotalBadge = document.getElementById('logTotalBadge');

    if (sessionCountBadge) sessionCountBadge.innerText = `${cachedHistory.length} Sessions`;
    if (logTotalBadge && data.summary) {
      logTotalBadge.innerText = `Total: ${data.summary.total_water_liters} L`;
    }

    if (!tbody) return;

    if (cachedHistory.length === 0) {
      tbody.innerHTML = `
        <tr>
          <td colspan="7" class="py-8 px-5 text-center text-xs text-slate-500">
            No irrigation sessions recorded yet. Click <strong>Dose</strong> above to dispatch a watering cycle.
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = '';
    cachedHistory.forEach(item => {
      const d = new Date(item.timestamp);
      const timeStr = d.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' +
                      d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });

      const tr = document.createElement('tr');
      tr.className = 'hover:bg-slate-50/70 transition-colors';

      const isAuto = item.trigger && item.trigger.includes('AUTO');
      const triggerBadgeClass = isAuto
        ? 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200'
        : 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-slate-100 text-slate-600 border border-slate-200';

      tr.innerHTML = `
        <td class="py-3 px-5 text-xs text-slate-500 tabular-nums">${timeStr}</td>
        <td class="py-3 px-4 font-semibold text-slate-900">${item.crop_name || 'Crop'}</td>
        <td class="py-3 px-4 text-xs">
          <span class="inline-flex items-center px-2 py-0.5 rounded-md bg-slate-100 text-slate-700 border border-slate-200">
            ${item.stage || 'General'}
          </span>
        </td>
        <td class="py-3 px-4 text-xs font-semibold text-sky-700 tabular-nums">${item.target_ml} mL</td>
        <td class="py-3 px-4 text-xs font-semibold text-emerald-700 tabular-nums">${item.target_pulses} p</td>
        <td class="py-3 px-4 text-xs">
          <span class="${triggerBadgeClass}">${item.trigger || 'Manual'}</span>
        </td>
        <td class="py-3 px-5 text-right text-xs">
          <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-medium bg-emerald-50 text-emerald-700 border border-emerald-200">
            <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i>
            ${item.status || 'Dispatched'}
          </span>
        </td>
      `;
      tbody.appendChild(tr);
    });

    if (window.lucide) window.lucide.createIcons();

  } catch (err) {
    console.error('Failed to load history:', err);
  }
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
      loadHistory();
    } else {
      showToast('Failed to clear logs: ' + (result.error || 'Unknown error'), 'error');
    }
  } catch (err) {
    showToast('Failed to clear history: ' + err.message, 'error');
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
  csvContent += 'Timestamp,Crop Name,Growth Stage,Target Dose (mL),Target Pulses (YFS401),Trigger Mode,Status\n';

  cachedHistory.forEach(row => {
    const time = `"${row.timestamp}"`;
    const crop = `"${row.crop_name || ''}"`;
    const stage = `"${row.stage || ''}"`;
    const ml = row.target_ml || 0;
    const pulses = row.target_pulses || 0;
    const trigger = `"${row.trigger || ''}"`;
    const status = `"${row.status || ''}"`;
    csvContent += [time, crop, stage, ml, pulses, trigger, status].join(',') + '\n';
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
