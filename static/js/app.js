/**
 * Tuya Local IR Otomasyon Merkezi - Dinamik İstemci Mantığı
 * Tamamen internetsiz çalışır (Harici CDN bağımlılığı yoktur).
 */

// Global Durum
let currentDeviceIdForLearning = null;
let learningCountdownTimer = null;
let selectedDays = ["mon", "tue", "wed", "thu", "fri"];
let devicesCache = [];
let holidaysCache = null;

// DOM Yüklendiğinde Başlat
document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  initDaySelectors();
  initEventListeners();
  
  // İlk veri yüklemeleri
  refreshAllData();
  
  // Canlı saat ve durum güncellemesi (Her 15 saniyede bir)
  setInterval(loadHealth, 15000);
  setInterval(() => {
    if (document.getElementById("tab-dashboard")?.classList.contains("active")) {
      loadDevices();
    }
  }, 15000);
});

// -----------------------------------------------------------------------------
// SEKME (TAB) YÖNETİMİ
// -----------------------------------------------------------------------------
function initTabs() {
  const tabBtns = document.querySelectorAll(".tab-btn");
  tabBtns.forEach(btn => {
    btn.addEventListener("click", () => {
      const targetTab = btn.getAttribute("data-tab");
      switchTab(targetTab);
    });
  });
}

function switchTab(tabId) {
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
  document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));

  const targetBtn = document.querySelector(`.tab-btn[data-tab="${tabId}"]`);
  const targetContent = document.getElementById(tabId);

  if (targetBtn) targetBtn.classList.add("active");
  if (targetContent) targetContent.classList.add("active");

  // Sekmeye özel veri tazeleme
  if (tabId === "tab-dashboard") loadDevices();
  if (tabId === "tab-schedules") { loadDevices(); loadSchedules(); }
  if (tabId === "tab-holidays") loadHolidays();
  if (tabId === "tab-logs") loadLogs();
}

// -----------------------------------------------------------------------------
// VERİ GETİRME VE YENİLEME
// -----------------------------------------------------------------------------
async function refreshAllData() {
  await Promise.all([
    loadHealth(),
    loadDevices(),
    loadSchedules(),
    loadHolidays(),
    loadLogs()
  ]);
}

// Sağlık ve Sistem Durumu
async function loadHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.parseJsonSafe();
    if (!data) return;

    // Sunucu saati
    const clockEl = document.getElementById("server-time");
    if (clockEl && data.server_time) {
      const d = new Date(data.server_time);
      clockEl.textContent = d.toLocaleTimeString("tr-TR", { hour: '2-digit', minute: '2-digit', second: '2-digit' });
    }

    // Tatil Filtresi Rozeti
    const holPill = document.getElementById("holiday-status-pill");
    if (holPill) {
      if (data.today_is_holiday) {
        holPill.className = "status-badge holiday-pill active";
        holPill.textContent = "Tatil: " + (data.holiday_status || "İstisna");
        holPill.title = "Bugün tatil/istisna günü olarak tanımlı. Zamanlayıcılar atlanacak.";
      } else {
        holPill.className = "status-badge holiday-pill inactive";
        holPill.textContent = "Tatil Yok (Normal Gün)";
        holPill.title = "Bugün normal iş günü.";
      }
    }

    // İstatistik sayaçları
    const devCount = document.getElementById("stat-device-count");
    if (devCount && data.counts) devCount.textContent = data.counts.devices || 0;

    const schedCount = document.getElementById("stat-sched-count");
    if (schedCount && data.counts) schedCount.textContent = data.counts.active_schedules || 0;

  } catch (err) {
    console.warn("Health kontrolü alınamadı:", err);
  }
}

// Cihazları ve Komutları Getir
async function loadDevices() {
  try {
    const res = await fetch("/api/devices");
    const data = await res.parseJsonSafe();
    if (!data || !data.success) return;

    devicesCache = data.devices || [];
    renderDashboard(devicesCache);
    renderDeviceManagementList(devicesCache);
    populateDeviceSelects(devicesCache);
  } catch (err) {
    console.error("Cihazlar yüklenemedi:", err);
  }
}

// Yerel Ağda Kapsamlı Cihaz ve IP Taraması
async function scanNetworkDevices(btnEl) {
  const originalText = btnEl ? btnEl.textContent : "";
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = "Taranıyor...";
  }
  showToast("Yerel ağda Tuya cihazları (UDP + 6668 + MAC) taranıyor...", "info");

  try {
    const res = await fetch("/api/devices/scan", { method: "POST" });
    const data = await res.parseJsonSafe();
    if (data && data.success) {
      devicesCache = data.devices || [];
      renderDashboard(devicesCache);
      renderDeviceManagementList(devicesCache);
      populateDeviceSelects(devicesCache);
      showToast(data.message || "Ağ taraması tamamlandı.", data.online_count > 0 ? "success" : "warning");
      loadLogs();
    } else {
      showToast((data && data.error) || "Ağ taraması başarısız oldu.", "error");
    }
  } catch (err) {
    showToast(`Tarama hatası: ${err.message}`, "error");
  } finally {
    if (btnEl) {
      btnEl.disabled = false;
      btnEl.textContent = originalText || "Ağda Tara & IP Güncelle";
    }
  }
}

// Kontrol Paneli Kartlarını Çiz
function renderDashboard(devices) {
  const container = document.getElementById("dashboard-devices-grid");
  if (!container) return;

  if (!devices || devices.length === 0) {
    container.innerHTML = `
      <div class="card" style="grid-column: 1 / -1; text-align: center; padding: 40px;">
        <p style="color: var(--text-muted); font-size: 1.1rem; margin-bottom: 12px;">Henüz kayıtlı bir Tuya IR cihazı bulunmuyor.</p>
        <button class="btn" style="width: auto; margin: 0 auto;" onclick="switchTab('tab-devices')">Yeni Cihaz Tanımla</button>
      </div>`;
    return;
  }

  container.innerHTML = devices.map(dev => {
    const isOnline = dev.online !== false;
    const commands = dev.commands || {};
    const cmdKeys = Object.keys(commands);

    const commandButtonsHtml = cmdKeys.length > 0 ? cmdKeys.map(k => {
      const cmd = commands[k];
      const isPower = k.toLowerCase().includes("power") || k.toLowerCase().includes("on") || k.toLowerCase().includes("off");
      const offlineClass = isOnline ? "" : "offline";
      const disabledAttr = isOnline ? "" : `disabled title="Cihaz çevrimdışı olduğu için komut gönderilemez"`;
      return `
        <button class="cmd-btn ${isPower ? 'power' : ''} ${offlineClass}" ${disabledAttr} onclick="triggerSendCommand('${dev.id}', '${k}', '${escapeHtml(cmd.label)}')">
          <svg viewBox="0 0 24 24"><path d="M13 3h-2v10h2V3zm4.83 2.17l-1.42 1.42A7.92 7.92 0 0 1 20 12c0 4.41-3.59 8-8 8s-8-3.59-8-8c0-2.45 1.1-4.64 2.85-6.13L5.43 4.45A9.94 9.94 0 0 0 2 12c0 5.52 4.48 10 10 10s10-4.48 10-10c0-2.98-1.3-5.65-3.35-7.48l-.82.65z"/></svg>
          <span>${escapeHtml(cmd.label || k)}</span>
        </button>
      `;
    }).join("") : `
      <p style="color: var(--text-dim); font-size: 0.85rem; grid-column: 1 / -1; padding: 10px 0;">
        Bu cihaza henüz komut tanımlanmamış. "Cihaz & Komut Yönetimi" sekmesinden yeni komutlar ekleyebilirsiniz.
      </p>
    `;

    return `
      <div class="card ${isOnline ? '' : 'device-offline'}">
        <div class="card-header">
          <div class="device-info">
            <h3>${escapeHtml(dev.name)}</h3>
            <div class="device-meta" style="flex-wrap: wrap;">
              <span class="device-status-badge ${isOnline ? 'online' : 'offline'}">${isOnline ? '● Çevrimiçi' : '● Çevrimdışı'}</span>
              <span class="device-badge">${escapeHtml(dev.ip)}</span>
              <span class="device-badge">${dev.model || 'S16'} (v${dev.version || 3.5})</span>
            </div>
          </div>
          <button class="btn btn-secondary btn-sm" onclick="quickAddCommandToDevice('${dev.id}')" title="Hızlı Komut Ekle">
            + Komut
          </button>
        </div>
        <div class="commands-grid">
          ${commandButtonsHtml}
        </div>
      </div>
    `;
  }).join("");
}

// Cihaz & Komut Yönetimi Listesini Çiz
function renderDeviceManagementList(devices) {
  const container = document.getElementById("device-management-list");
  if (!container) return;

  if (!devices || devices.length === 0) {
    container.innerHTML = `<p style="color: var(--text-muted);">Kayıtlı cihaz yok.</p>`;
    return;
  }

  container.innerHTML = devices.map(dev => {
    const isOnline = dev.online !== false;
    const commands = dev.commands || {};
    const cmdList = Object.entries(commands).map(([key, item]) => `
      <div class="device-cmd-item">
        <div class="cmd-info">
          <div>
            <strong style="color: #fff;">${escapeHtml(item.label || key)}</strong>
            <span style="font-size: 0.75rem; color: var(--text-dim); margin-left: 6px;">(${key})</span>
          </div>
          <div class="cmd-code-text" title="${escapeHtml(item.code || '')}">
            Kod: ${escapeHtml(item.code || '')}
          </div>
        </div>
        <div class="cmd-actions">
          <button class="btn btn-secondary btn-sm" ${isOnline ? '' : 'disabled style="opacity:0.45; cursor:not-allowed;" title="Cihaz çevrimdışı"'} onclick="triggerSendCommand('${dev.id}', '${key}', '${escapeHtml(item.label)}')">Test Et</button>
          <button class="btn btn-danger btn-sm" onclick="deleteCommand('${dev.id}', '${key}')">Sil</button>
        </div>
      </div>
    `).join("") || '<p style="color: var(--text-dim); font-size: 0.85rem;">Henüz kayıtlı komut yok.</p>';

    return `
      <div class="card ${isOnline ? '' : 'device-offline'}" style="margin-bottom: 16px;">
        <div class="card-header">
          <div style="flex: 1; min-width: 180px;">
            <h3>${escapeHtml(dev.name)}</h3>
            <div class="device-meta" style="flex-wrap: wrap; margin-top: 6px; gap: 4px;">
              <span class="device-status-badge ${isOnline ? 'online' : 'offline'}">${isOnline ? '● Çevrimiçi' : '● Çevrimdışı'}</span>
              <span class="device-badge">ID: ${escapeHtml(dev.id)}</span>
              <span class="device-badge">IP: ${escapeHtml(dev.ip)}</span>
              ${dev.mac ? `<span class="device-badge">MAC: ${escapeHtml(dev.mac)}</span>` : ''}
              <span class="device-badge">Key: ${escapeHtml(dev.local_key ? dev.local_key.substring(0, 4) + '...' : '')}</span>
            </div>
          </div>
          <button class="btn btn-danger btn-sm" onclick="deleteDevice('${dev.id}', '${escapeHtml(dev.name)}')">Cihazı Sil</button>
        </div>

        <div>
          <h4 style="font-size: 0.95rem; margin-bottom: 8px; color: var(--text-muted);">Tanımlı Komutlar (${Object.keys(commands).length}):</h4>
          <div style="max-height: 250px; overflow-y: auto;">
            ${cmdList}
          </div>
        </div>
      </div>
    `;
  }).join("");
}

// Cihaz Seçim Kutularını Doldur
function populateDeviceSelects(devices) {
  const selects = [
    document.getElementById("sched-device-select"),
    document.getElementById("cmd-device-select")
  ];

  selects.forEach(sel => {
    if (!sel) return;
    const currentVal = sel.value;
    sel.innerHTML = `<option value="">-- Cihaz Seçiniz --</option>` + 
      devices.map(d => `<option value="${d.id}">${escapeHtml(d.name)} (${d.ip})</option>`).join("");
    if (currentVal) sel.value = currentVal;
  });

  // Zamanlayıcı için komut listesini güncelle
  updateScheduleCommandOptions();
}

// Zamanlayıcı Formundaki Komut Seçeneğini Güncelle
function updateScheduleCommandOptions() {
  const devSelect = document.getElementById("sched-device-select");
  const cmdSelect = document.getElementById("sched-command-select");
  if (!devSelect || !cmdSelect) return;

  const devId = devSelect.value;
  if (!devId) {
    cmdSelect.innerHTML = `<option value="">Önce cihaz seçiniz</option>`;
    return;
  }

  fetch(`/api/devices/${devId}`)
    .then(r => r.json())
    .then(data => {
      if (!data.success || !data.device) return;
      const cmds = data.device.commands || {};
      const keys = Object.keys(cmds);
      if (keys.length === 0) {
        cmdSelect.innerHTML = `<option value="">Bu cihaza ait komut bulunamadı</option>`;
      } else {
        cmdSelect.innerHTML = keys.map(k => `<option value="${k}">${escapeHtml(cmds[k].label || k)} (${k})</option>`).join("");
      }
    });
}

// -----------------------------------------------------------------------------
// IR GÖNDERME VE ÖĞRENME
// -----------------------------------------------------------------------------
async function triggerSendCommand(deviceId, commandKey, label) {
  const dev = (devicesCache || []).find(d => d.id === deviceId);
  if (dev && dev.online === false) {
    showToast(`Hata: '${dev.name}' cihazı şu an çevrimdışı (offline). Komut gönderilemez.`, "error");
    return;
  }

  showToast(`'${label}' komutu gönderiliyor...`, "info");
  try {
    const res = await fetch(`/api/devices/${deviceId}/send`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command_key: commandKey })
    });
    const data = await res.parseJsonSafe();
    if (res.ok && data && data.success) {
      showToast(`'${label}' başarıyla iletildi!`, "success");
    } else {
      const errMsg = (data && (data.message || data.error)) || `Komut iletilemedi (${res.status})`;
      showToast(`Hata: ${errMsg}`, "error");
    }
  } catch (err) {
    showToast(`Bağlantı hatası: ${err.message}`, "error");
  }
  loadLogs();
}

// Hızlı Komut Ekleme Yardımcısı
function quickAddCommandToDevice(deviceId) {
  switchTab("tab-devices");
  const devSelect = document.getElementById("cmd-device-select");
  if (devSelect) {
    devSelect.value = deviceId;
  }
  const formCard = document.getElementById("form-add-command");
  if (formCard) {
    formCard.scrollIntoView({ behavior: "smooth", block: "center" });
  }
  const dev = (devicesCache || []).find(d => d.id === deviceId);
  const devName = dev ? dev.name : "Seçili Cihaz";
  showToast(`'${devName}' için komut formu hazırlandı.`, "info");
  document.getElementById("cmd-label")?.focus();
}

// 25 Saniyelik IR Öğrenme Modalı
function startIrLearnFlow() {
  const devSelect = document.getElementById("cmd-device-select");
  const deviceId = devSelect ? devSelect.value : null;

  if (!deviceId) {
    showToast("Lütfen önce sinyali yakalayacak Tuya IR cihazını seçin.", "error");
    devSelect?.focus();
    return;
  }

  const dev = (devicesCache || []).find(d => d.id === deviceId);
  const devName = dev ? dev.name : "Tuya IR Cihazı";
  const devIp = dev ? dev.ip : "";

  currentDeviceIdForLearning = deviceId;
  const modal = document.getElementById("learn-modal");
  const countdownEl = document.getElementById("learn-countdown");
  const modalText = document.getElementById("learn-modal-status");

  if (!modal || !countdownEl) return;

  modal.classList.add("active");
  let timeLeft = 25;
  countdownEl.textContent = timeLeft;
  modalText.innerHTML = `<strong>${escapeHtml(devName)} (${devIp})</strong> öğrenme moduna alınıyor...<br><span style="color:var(--warning);">Lütfen bekleyin...</span>`;

  // Geri sayım sayacı
  clearInterval(learningCountdownTimer);
  learningCountdownTimer = setInterval(() => {
    timeLeft -= 1;
    if (timeLeft >= 0) {
      countdownEl.textContent = timeLeft;
    }
    if (timeLeft === 23) {
      modalText.innerHTML = `<strong>${escapeHtml(devName)}</strong> hazır!<br><span style="color:#4ade80; font-size:1.05rem; font-weight:700;">👉 ŞİMDİ KUMANDAYI CİHAZA DOĞRULTUP TUŞA BASIN!</span>`;
    }
    if (timeLeft <= 0) {
      clearInterval(learningCountdownTimer);
      modalText.textContent = "Sinyal işleniyor, lütfen bekleyin...";
    }
  }, 1000);

  // Arka plandaki Tuya API çağrısı (timeout 25 sn)
  fetch(`/api/devices/${deviceId}/learn`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ timeout: 25 })
  })
  .then(r => r.parseJsonSafe())
  .then(data => {
    clearInterval(learningCountdownTimer);
    modal.classList.remove("active");

    if (data && data.success && data.code) {
      const codeInput = document.getElementById("cmd-code");
      if (codeInput) {
        codeInput.value = data.code;
        codeInput.style.borderColor = "var(--success)";
        codeInput.style.backgroundColor = "rgba(16, 185, 129, 0.15)";
        codeInput.scrollIntoView({ behavior: "smooth", block: "center" });
        setTimeout(() => {
          codeInput.style.backgroundColor = "";
        }, 2000);
      }
      showToast("IR Sinyali Başarıyla Yakalandı! Şimdi komutu kaydedebilirsiniz.", "success");
    } else {
      const errText = (data && (data.message || data.error)) || "Sinyal yakalanamadı veya zaman aşımı oluştu.";
      showToast(errText, "error");
    }
    loadLogs();
  })
  .catch(err => {
    clearInterval(learningCountdownTimer);
    modal.classList.remove("active");
    showToast(`Öğrenme hatası: ${err.message}`, "error");
  });
}

function cancelIrLearn() {
  clearInterval(learningCountdownTimer);
  const modal = document.getElementById("learn-modal");
  if (modal) modal.classList.remove("active");
  showToast("Öğrenme işlemi iptal edildi.", "info");
}

// -----------------------------------------------------------------------------
// ZAMANLAMA KURALLARI
// -----------------------------------------------------------------------------
function initDaySelectors() {
  const chips = document.querySelectorAll(".day-chip");
  chips.forEach(chip => {
    chip.addEventListener("click", () => {
      chip.classList.toggle("selected");
      updateSelectedDaysArray();
    });
  });
}

function updateSelectedDaysArray() {
  const chips = document.querySelectorAll(".day-chip.selected");
  selectedDays = Array.from(chips).map(c => c.getAttribute("data-day"));
}

async function loadSchedules() {
  try {
    const res = await fetch("/api/schedules");
    const data = await res.parseJsonSafe();
    if (!data || !data.success) return;

    renderSchedulesTable(data.schedules);
  } catch (err) {
    console.error("Zamanlayıcılar alınamadı:", err);
  }
}

function renderSchedulesTable(schedules) {
  const tbody = document.getElementById("schedules-tbody");
  if (!tbody) return;

  if (!schedules || schedules.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-muted); padding: 24px;">Henüz aktif veya pasif zamanlama kuralı bulunmuyor.</td></tr>`;
    return;
  }

  tbody.innerHTML = schedules.map(s => {
    const daysStr = Array.isArray(s.days) ? s.days.map(formatDayName).join(", ") : s.days;
    const dev = devicesCache.find(d => d.id === s.device_id);
    const devName = dev ? dev.name : "Bilinmeyen Cihaz";
    const cmdInfo = (dev && dev.commands && dev.commands[s.command_key]) ? dev.commands[s.command_key] : null;
    const cmdLabel = cmdInfo ? (cmdInfo.label || s.command_key) : s.command_key;

    return `
      <tr>
        <td>
          <strong style="color: #fff;">${escapeHtml(s.name || 'İsimsiz Görev')}</strong>
        </td>
        <td>
          <span style="font-weight: 700; color: #60a5fa; font-size: 1.05rem;">${s.time}</span>
          <div style="font-size: 0.75rem; color: var(--text-muted);">${daysStr}</div>
        </td>
        <td>
          <strong style="color: #fff; font-size: 0.95rem;">${escapeHtml(devName)}</strong>
          <div style="margin-top: 2px;"><span class="badge badge-info">${escapeHtml(cmdLabel)}</span></div>
        </td>
        <td>
          ${s.check_holidays ? '<span class="badge badge-success">Tatilde Atla</span>' : '<span class="badge badge-skipped">Her Zaman Çalış</span>'}
        </td>
        <td>
          <label class="switch">
            <input type="checkbox" ${s.enabled ? 'checked' : ''} onchange="toggleSchedule('${s.id}', this.checked)">
            <span class="slider"></span>
          </label>
        </td>
        <td style="text-align: right;">
          <button class="btn btn-secondary btn-sm" onclick="runScheduleNow('${s.id}')" title="Test Amaçlı Hemen Çalıştır">Hemen Çalıştır</button>
          <button class="btn btn-danger btn-sm" onclick="deleteSchedule('${s.id}')">Sil</button>
        </td>
      </tr>
    `;
  }).join("");
}

function formatDayName(d) {
  const map = { "mon": "Pzt", "tue": "Sal", "wed": "Çar", "thu": "Per", "fri": "Cum", "sat": "Cmt", "sun": "Paz" };
  return map[d] || d;
}

async function runScheduleNow(id) {
  try {
    const res = await fetch(`/api/schedules/${id}/run`, { method: "POST" });
    const data = await res.parseJsonSafe();
    if (res.ok && data.success) {
      showToast("Görev tetiklendi!", "success");
    } else {
      showToast(`Tetikleme hatası: ${data.message || ''}`, "error");
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
  loadLogs();
}

async function toggleSchedule(id, enabled) {
  try {
    await fetch(`/api/schedules/${id}/toggle`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: enabled })
    });
    showToast(`Kural ${enabled ? 'aktif' : 'pasif'} yapıldı.`, "info");
    loadHealth();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function deleteSchedule(id) {
  if (!confirm("Bu zamanlama kuralını silmek istediğinize emin misiniz?")) return;
  try {
    const res = await fetch(`/api/schedules/${id}`, { method: "DELETE" });
    if (res.ok) {
      showToast("Zamanlama kuralı silindi.", "success");
      loadSchedules();
      loadHealth();
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

// -----------------------------------------------------------------------------
// TAKVİM VE İSTİSNA YÖNETİMİ
// -----------------------------------------------------------------------------
async function loadHolidays() {
  try {
    const res = await fetch("/api/holidays");
    const data = await res.parseJsonSafe();
    if (!data || !data.success) return;

    const cfg = data.config || {};
    holidaysCache = cfg;
    
    // Genel Tatil Filtresi Anahtarı
    const globalToggle = document.getElementById("holiday-global-toggle");
    if (globalToggle) {
      globalToggle.checked = !!cfg.enabled;
    }

    // Hafta Sonu Tatili (Cumartesi / Pazar) Anahtarı
    const weekendToggle = document.getElementById("holiday-weekends-toggle");
    if (weekendToggle) {
      weekendToggle.checked = cfg.include_weekends !== false;
    }

    // Dinamik Hazır Şablonlar Butonları
    renderPresetsList(cfg.presets || {}, cfg.active_presets || []);

    // Özel Tatil Listesi (küçük kart içi)
    renderCustomHolidaysList(cfg.custom_holidays || []);

    // 3 KUTUNUN ALTINDAKİ TÜM TATİLLERİN YATAY ÖZET TABLOSU
    renderAllHolidaysSummary(cfg);

  } catch (err) {
    console.error("Tatil yapılandırması alınamadı:", err);
  }
}

function renderAllHolidaysSummary(cfg) {
  const tbody = document.getElementById("all-holidays-summary-tbody");
  if (!tbody) return;

  const rows = [];
  const activePresets = new Set(cfg.active_presets || []);
  const presets = cfg.presets || {};

  // 1. Hafta Sonu Satırı
  if (cfg.include_weekends !== false) {
    rows.push(`
      <tr>
        <td><strong style="color: #fff;">Hafta Sonu Koruması (Cumartesi & Pazar)</strong></td>
        <td><span class="badge badge-info">Sistem Kuralı</span></td>
        <td><span style="color: var(--text-muted); font-family: monospace;">Tüm Yıl Boyunca</span></td>
        <td>Haftalık 2 Gün</td>
        <td><span class="badge badge-success">Aktif</span></td>
        <td style="text-align: right; color: var(--text-dim); font-size: 0.8rem;">Üstteki anahtardan yönetilir</td>
      </tr>
    `);
  }

  // 2. Özel Tatiller
  (cfg.custom_holidays || []).forEach(h => {
    const diffDays = calculateDaysBetween(h.start, h.end);
    rows.push(`
      <tr>
        <td><strong style="color: #fff;">${escapeHtml(h.name)}</strong></td>
        <td><span class="badge" style="background: rgba(59, 130, 246, 0.15); color: #60a5fa; border: 1px solid rgba(59, 130, 246, 0.3);">Özel Tatil</span></td>
        <td style="font-family: monospace; color: var(--text-main);">${h.start} ile ${h.end}</td>
        <td>${diffDays} Gün</td>
        <td><span class="badge badge-success">Aktif</span></td>
        <td style="text-align: right;">
          <button class="btn btn-secondary btn-sm" onclick="openEditHolidayModal('${h.id}', '${escapeHtml(h.name)}', '${h.start}', '${h.end}')">Düzenle</button>
          <button class="btn btn-danger btn-sm" onclick="deleteCustomHoliday('${h.id}')">Sil</button>
        </td>
      </tr>
    `);
  });

  // 3. Şablon Tatilleri
  Object.keys(presets).forEach(key => {
    const p = presets[key];
    const isPresetActive = activePresets.has(key);
    (p.ranges || []).forEach(r => {
      const diffDays = calculateDaysBetween(r.start, r.end);
      rows.push(`
        <tr>
          <td>
            <strong style="color: ${isPresetActive ? '#fff' : 'var(--text-dim)'};">${escapeHtml(r.name)}</strong>
          </td>
          <td>
            <span class="badge" style="background: rgba(139, 92, 246, 0.15); color: #a78bfa; border: 1px solid rgba(139, 92, 246, 0.3);">${escapeHtml(p.name)}</span>
          </td>
          <td style="font-family: monospace; color: ${isPresetActive ? 'var(--text-main)' : 'var(--text-dim)'};">
            ${r.start} ile ${r.end}
          </td>
          <td>${diffDays} Gün</td>
          <td>
            ${isPresetActive ? '<span class="badge badge-success">Aktif</span>' : '<span class="badge badge-skipped">Şablon Pasif</span>'}
          </td>
          <td style="text-align: right;">
            <button class="btn ${isPresetActive ? 'btn-secondary' : 'btn-success'} btn-sm" onclick="togglePreset('${key}')">
              ${isPresetActive ? 'Şablonu Kaldır' : 'Şablonu Uygula'}
            </button>
          </td>
        </tr>
      `);
    });
  });

  if (rows.length === 0) {
    tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: var(--text-dim); padding: 24px;">Henüz aktif bir tatil veya şablon kaydı bulunmuyor.</td></tr>`;
  } else {
    tbody.innerHTML = rows.join("");
  }
}

function calculateDaysBetween(startStr, endStr) {
  try {
    const s = new Date(startStr);
    const e = new Date(endStr);
    const diff = Math.round((e - s) / (1000 * 60 * 60 * 24)) + 1;
    return diff > 0 ? diff : 1;
  } catch {
    return 1;
  }
}

function onHolidayStartChanged() {
  const startInput = document.getElementById("holiday-start");
  const endInput = document.getElementById("holiday-end");
  if (startInput && endInput && startInput.value) {
    endInput.min = startInput.value;
    if (endInput.value && endInput.value < startInput.value) {
      endInput.value = startInput.value;
    }
  }
}

function onEditHolidayStartChanged() {
  const startInput = document.getElementById("edit-holiday-start");
  const endInput = document.getElementById("edit-holiday-end");
  if (startInput && endInput && startInput.value) {
    endInput.min = startInput.value;
    if (endInput.value && endInput.value < startInput.value) {
      endInput.value = startInput.value;
    }
  }
}

function openEditHolidayModal(id, name, start, end) {
  const modal = document.getElementById("edit-holiday-modal");
  if (!modal) return;
  document.getElementById("edit-holiday-id").value = id;
  document.getElementById("edit-holiday-name").value = name;
  document.getElementById("edit-holiday-start").value = start;
  document.getElementById("edit-holiday-end").value = end;
  document.getElementById("edit-holiday-end").min = start;
  modal.classList.add("active");
}

function closeEditHolidayModal() {
  const modal = document.getElementById("edit-holiday-modal");
  if (modal) modal.classList.remove("active");
}

function renderPresetsList(presets, activePresetsList) {
  const container = document.getElementById("presets-container");
  if (!container) return;

  const activeSet = new Set(activePresetsList);
  const keys = Object.keys(presets);

  if (keys.length === 0) {
    container.innerHTML = `<p style="color: var(--text-dim); font-size: 0.85rem;">Henüz kayıtlı şablon yok.</p>`;
    return;
  }

  container.innerHTML = keys.map(key => {
    const p = presets[key];
    const isActive = activeSet.has(key);
    const isCustom = !!p.custom_imported;

    return `
      <div style="display: flex; gap: 6px; align-items: center;">
        <button class="btn ${isActive ? 'btn-success' : 'btn-secondary'}" style="flex: 1; justify-content: flex-start; text-align: left; padding: 10px 14px;" onclick="togglePreset('${key}')">
          <span>${isActive ? '✓ ' : ''}${escapeHtml(p.name)}</span>
          <span style="font-size: 0.75rem; opacity: 0.8; margin-left: 6px;">(${p.ranges ? p.ranges.length : 0} Dönem)</span>
        </button>
        ${isCustom ? `<button class="btn btn-danger btn-sm" onclick="deletePreset('${key}', '${escapeHtml(p.name)}')" title="Şablonu Sil" style="padding: 10px 12px;">Sil</button>` : ''}
      </div>
    `;
  }).join("");
}

function renderCustomHolidaysList(holidays) {
  const container = document.getElementById("custom-holidays-list");
  if (!container) return;

  if (holidays.length === 0) {
    container.innerHTML = `<p style="color: var(--text-dim); font-size: 0.9rem;">Tanımlanmış özel tatil/istisna günü yok.</p>`;
    return;
  }

  container.innerHTML = holidays.map(h => `
    <div style="display: flex; justify-content: space-between; align-items: center; background: var(--bg-input); padding: 10px 14px; border-radius: var(--radius-sm); margin-bottom: 8px; border: 1px solid var(--border-color);">
      <div>
        <strong style="color: #fff;">${escapeHtml(h.name)}</strong>
        <div style="font-size: 0.8rem; color: var(--text-muted);">${h.start} ile ${h.end} arası</div>
      </div>
      <button class="btn btn-danger btn-sm" onclick="deleteCustomHoliday('${h.id}')">Sil</button>
    </div>
  `).join("");
}

async function toggleGlobalHolidays(enabled) {
  try {
    await fetch("/api/holidays/toggle-global", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: enabled })
    });
    showToast(`Tatil filtreleme ${enabled ? 'etkinleştirildi' : 'devre dışı bırakıldı'}.`, "info");
    loadHealth();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function toggleWeekendHolidays(enabled) {
  try {
    await fetch("/api/holidays/toggle-weekends", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: enabled })
    });
    showToast(`Hafta sonu tatili (Cumartesi-Pazar) ${enabled ? 'etkinleştirildi' : 'devre dışı bırakıldı'}.`, "info");
    loadHealth();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function loadSampleTemplateIntoInput() {
  try {
    const res = await fetch("/api/holidays/sample-template");
    const data = await res.parseJsonSafe();
    if (res.ok && data.success && data.sample) {
      const textarea = document.getElementById("import-preset-json");
      if (textarea) {
        textarea.value = JSON.stringify(data.sample, null, 2);
        textarea.style.borderColor = "var(--primary)";
        showToast("Örnek şablon başarıyla alana yüklendi!", "success");
      }
    } else {
      showToast("Örnek şablon verisi alınamadı.", "error");
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function deletePreset(key, name) {
  if (!confirm(`'${name || key}' şablonunu silmek istediğinize emin misiniz?`)) return;
  try {
    const res = await fetch(`/api/holidays/presets/${key}`, { method: "DELETE" });
    const data = await res.parseJsonSafe();
    if (res.ok && data.success) {
      showToast(`'${name}' şablonu silindi.`, "success");
      loadHolidays();
      loadHealth();
    } else {
      showToast(`Hata: ${data.error || 'Şablon silinemedi'}`, "error");
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function togglePreset(presetKey) {
  try {
    // Mevcut durumu öğren
    const res = await fetch("/api/holidays");
    const data = await res.json();
    const active = new Set(data.config?.active_presets || []);
    const willEnable = !active.has(presetKey);

    await fetch("/api/holidays/toggle-preset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset_key: presetKey, enable: willEnable })
    });

    showToast(`Şablon ${willEnable ? 'aktif edildi' : 'kaldırıldı'}.`, "success");
    loadHolidays();
    loadHealth();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function deleteCustomHoliday(id) {
  try {
    await fetch(`/api/holidays/custom/${id}`, { method: "DELETE" });
    showToast("Özel tatil silindi.", "success");
    loadHolidays();
    loadHealth();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

async function checkDateHoliday() {
  const dateInput = document.getElementById("check-holiday-date");
  const resultDiv = document.getElementById("check-holiday-result");
  const dateVal = dateInput ? dateInput.value : null;

  if (!dateVal) {
    showToast("Lütfen sorgulamak için bir tarih seçiniz.", "error");
    return;
  }

  try {
    const res = await fetch(`/api/holidays/check?date=${dateVal}`);
    const data = await res.parseJsonSafe();
    if (resultDiv) {
      if (data.is_holiday) {
        resultDiv.innerHTML = `<div class="badge badge-success" style="font-size: 0.95rem; padding: 8px 12px;">TATİL GÜNÜ: ${escapeHtml(data.reason)}</div>`;
      } else {
        resultDiv.innerHTML = `<div class="badge badge-skipped" style="font-size: 0.95rem; padding: 8px 12px;">NORMAL İŞ GÜNÜ: ${escapeHtml(data.reason)}</div>`;
      }
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

// -----------------------------------------------------------------------------
// CANLI İŞLEM GEÇMİŞİ (LOGLAR)
// -----------------------------------------------------------------------------
async function loadLogs() {
  try {
    const res = await fetch("/api/logs?limit=50");
    const data = await res.parseJsonSafe();
    if (!data || !data.success) return;

    renderLogsTable(data.logs);
  } catch (err) {
    console.error("Loglar alınamadı:", err);
  }
}

function renderLogsTable(logs) {
  const tbody = document.getElementById("logs-tbody");
  if (!tbody) return;

  if (!logs || logs.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--text-dim); padding: 24px;">Henüz kayıtlı bir işlem geçmişi bulunmuyor.</td></tr>`;
    return;
  }

  tbody.innerHTML = logs.map(l => {
    let badgeClass = "badge-info";
    let statusLabel = l.status;
    if (l.status === "SUCCESS") { badgeClass = "badge-success"; statusLabel = "BAŞARILI"; }
    else if (l.status === "ERROR") { badgeClass = "badge-error"; statusLabel = "HATA"; }
    else if (l.status === "SKIPPED_HOLIDAY") { badgeClass = "badge-skipped"; statusLabel = "TATİLDE ATLANDI"; }

    const timeStr = l.timestamp ? new Date(l.timestamp).toLocaleString("tr-TR") : "-";

    return `
      <tr>
        <td style="font-family: monospace; font-size: 0.8rem; color: var(--text-muted); white-space: nowrap;">${timeStr}</td>
        <td style="white-space: nowrap;"><span class="badge ${badgeClass}">${statusLabel}</span></td>
        <td style="white-space: nowrap;"><strong>${escapeHtml(l.device_name || l.device_id || '-')}</strong></td>
        <td style="white-space: nowrap;">${escapeHtml(l.command_label || l.command_key || '-')}</td>
        <td style="color: var(--text-main); font-size: 0.85rem; min-width: 220px; word-break: break-word; white-space: normal;">${escapeHtml(l.message || '')}</td>
      </tr>
    `;
  }).join("");
}

async function clearAllLogs() {
  if (!confirm("Tüm işlem kayıtlarını silmek istediğinize emin misiniz?")) return;
  try {
    await fetch("/api/logs", { method: "DELETE" });
    showToast("Tüm loglar temizlendi.", "info");
    loadLogs();
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

// -----------------------------------------------------------------------------
// FORM ETKİNLİKLERİ VE YARDIMCILAR
// -----------------------------------------------------------------------------
function initEventListeners() {
  // Yeni Cihaz Formu
  const formAddDevice = document.getElementById("form-add-device");
  if (formAddDevice) {
    formAddDevice.addEventListener("submit", async (e) => {
      e.preventDefault();
      const newDev = {
        name: document.getElementById("dev-name").value.trim(),
        id: document.getElementById("dev-id").value.trim(),
        local_key: document.getElementById("dev-key").value.trim(),
        ip: document.getElementById("dev-ip").value.trim(),
        model: document.getElementById("dev-model").value.trim() || "S16",
        version: 3.5,
        control_type: 1
      };

      try {
        const res = await fetch("/api/devices", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(newDev)
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast(`'${newDev.name}' başarıyla eklendi!`, "success");
          formAddDevice.reset();
          loadDevices();
          loadHealth();
        } else {
          showToast(`Hata: ${data.error || 'Cihaz eklenemedi'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }

  // Yeni Komut Ekleme Formu
  const formAddCommand = document.getElementById("form-add-command");
  if (formAddCommand) {
    formAddCommand.addEventListener("submit", async (e) => {
      e.preventDefault();
      const devId = document.getElementById("cmd-device-select").value;
      const key = document.getElementById("cmd-key").value.trim();
      const label = document.getElementById("cmd-label").value.trim() || key;
      const code = document.getElementById("cmd-code").value.trim();

      if (!devId) { showToast("Lütfen bir cihaz seçin.", "error"); return; }
      if (!code) { showToast("Lütfen Base64 IR kodunu girin veya 'IR Sinyali Yakala' butonunu kullanın.", "error"); return; }

      try {
        const res = await fetch(`/api/devices/${devId}/commands`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ key, label, code })
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast(`'${label}' komutu başarıyla kaydedildi!`, "success");
          document.getElementById("cmd-key").value = "";
          document.getElementById("cmd-label").value = "";
          document.getElementById("cmd-code").value = "";
          loadDevices();
        } else {
          showToast(`Hata: ${data.error || 'Komut kaydedilemedi'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }

  // Yeni Zamanlayıcı Formu
  const formAddSchedule = document.getElementById("form-add-schedule");
  if (formAddSchedule) {
    formAddSchedule.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (selectedDays.length === 0) {
        showToast("Lütfen en az bir gün seçiniz.", "error");
        return;
      }

      const scheduleData = {
        name: document.getElementById("sched-name").value.trim(),
        device_id: document.getElementById("sched-device-select").value,
        command_key: document.getElementById("sched-command-select").value,
        time: document.getElementById("sched-time").value,
        days: selectedDays,
        check_holidays: document.getElementById("sched-check-holidays").checked,
        enabled: true
      };

      try {
        const res = await fetch("/api/schedules", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(scheduleData)
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast(`'${scheduleData.name}' kuralı oluşturuldu!`, "success");
          formAddSchedule.reset();
          loadSchedules();
          loadHealth();
        } else {
          showToast(`Hata: ${data.error || 'Kural eklenemedi'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }

  // Özel Tatil Formu
  const formAddHoliday = document.getElementById("form-add-holiday");
  if (formAddHoliday) {
    formAddHoliday.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name = document.getElementById("holiday-name").value.trim();
      const start = document.getElementById("holiday-start").value;
      const end = document.getElementById("holiday-end").value;

      if (end < start) {
        showToast("Hata: Bitiş tarihi başlangıç tarihinden önce olamaz!", "error");
        document.getElementById("holiday-end").focus();
        return;
      }

      const holData = { name, start, end };

      try {
        const res = await fetch("/api/holidays/custom", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(holData)
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast("Özel tatil başarıyla eklendi!", "success");
          formAddHoliday.reset();
          document.getElementById("holiday-end").removeAttribute("min");
          loadHolidays();
          loadHealth();
        } else {
          showToast(`Hata: ${data.error || 'Tatil eklenemedi'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }

  // Özel Tatil Düzenleme Formu
  const formEditHoliday = document.getElementById("form-edit-holiday");
  if (formEditHoliday) {
    formEditHoliday.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = document.getElementById("edit-holiday-id").value;
      const name = document.getElementById("edit-holiday-name").value.trim();
      const start = document.getElementById("edit-holiday-start").value;
      const end = document.getElementById("edit-holiday-end").value;

      if (end < start) {
        showToast("Hata: Bitiş tarihi başlangıç tarihinden önce olamaz!", "error");
        document.getElementById("edit-holiday-end").focus();
        return;
      }

      try {
        const res = await fetch(`/api/holidays/custom/${id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, start, end })
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast("Özel tatil başarıyla güncellendi!", "success");
          closeEditHolidayModal();
          loadHolidays();
          loadHealth();
        } else {
          showToast(`Hata: ${data.error || 'Güncelleme yapılamadı'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }

  // Yeni Şablon Yükleme (JSON İçe Aktar) Formu
  const formImportPreset = document.getElementById("form-import-preset");
  if (formImportPreset) {
    formImportPreset.addEventListener("submit", async (e) => {
      e.preventDefault();
      const rawJson = document.getElementById("import-preset-json").value.trim();
      if (!rawJson) {
        showToast("Lütfen şablon JSON içeriğini giriniz.", "error");
        return;
      }

      let parsedData;
      try {
        parsedData = JSON.parse(rawJson);
      } catch (err) {
        showToast(`Geçersiz JSON formatı: ${err.message}`, "error");
        return;
      }

      if (!parsedData.key || !parsedData.name || !Array.isArray(parsedData.ranges)) {
        showToast("Eksik alan! Şablon 'key', 'name' ve 'ranges' alanlarını içermelidir.", "error");
        return;
      }

      try {
        const res = await fetch("/api/holidays/presets", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(parsedData)
        });
        const data = await res.parseJsonSafe();
        if (res.ok && data.success) {
          showToast(`'${parsedData.name}' şablonu başarıyla yüklendi ve aktif edildi!`, "success");
          document.getElementById("import-preset-json").value = "";
          loadHolidays();
          loadHealth();
        } else {
          showToast(`Hata: ${data.error || 'Şablon yüklenemedi'}`, "error");
        }
      } catch (err) {
        showToast(`Hata: ${err.message}`, "error");
      }
    });
  }
}

// Cihaz Silme
async function deleteDevice(devId, devName) {
  if (!confirm(`'${devName}' cihazını ve tüm komutlarını silmek istediğinize emin misiniz?`)) return;
  try {
    const res = await fetch(`/api/devices/${devId}`, { method: "DELETE" });
    if (res.ok) {
      showToast(`'${devName}' silindi.`, "success");
      loadDevices();
      loadHealth();
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

// Komut Silme
async function deleteCommand(devId, cmdKey) {
  if (!confirm(`'${cmdKey}' komutunu silmek istediğinize emin misiniz?`)) return;
  try {
    const res = await fetch(`/api/devices/${devId}/commands/${cmdKey}`, { method: "DELETE" });
    if (res.ok) {
      showToast("Komut silindi.", "success");
      loadDevices();
    }
  } catch (err) {
    showToast(`Hata: ${err.message}`, "error");
  }
}

// Toast Bildirimi Göster
function showToast(message, type = "info") {
  const container = document.getElementById("toast-container");
  if (!container) return;

  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.innerHTML = `
    <span>${escapeHtml(message)}</span>
    <button style="background: none; border: none; color: var(--text-dim); cursor: pointer; font-size: 1.1rem;" onclick="this.parentElement.remove()">&times;</button>
  `;

  container.appendChild(toast);
  setTimeout(() => {
    if (toast.parentElement) toast.remove();
  }, 4000);
}

// HTML Kaçış Yardımcısı
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

// Güvenli JSON parse prototipi
Response.prototype.parseJsonSafe = async function() {
  try {
    return await this.json();
  } catch (e) {
    return null;
  }
};

// =============================================================================
// LUBUNTU SUNUCU GÜÇ YÖNETİMİ VE WEB TERMİNAL
// =============================================================================
let terminalHistory = [];
let terminalHistoryIndex = -1;
let terminalCwd = "~";
let terminalUser = "nahita";
let terminalHost = "lubuntu";
let pendingPowerAction = null;

// Terminal modalını aç
async function openTerminalModal() {
  const modal = document.getElementById("terminal-modal");
  if (!modal) return;
  modal.classList.add("active");

  try {
    const res = await fetch("/api/system/info");
    const data = await res.parseJsonSafe();
    if (data && data.success) {
      terminalCwd = data.cwd || "~";
      terminalUser = data.user || "nahita";
      terminalHost = data.hostname || "lubuntu";
      updateTerminalPrompt();
    }
  } catch (e) {
    console.error("Sistem bilgisi alınamadı:", e);
  }

  const input = document.getElementById("terminal-input");
  if (input) {
    input.focus();
    setupTerminalInputKeyEvents(input);
  }
  scrollTerminalToBottom();
}

// Terminal modalını kapat
function closeTerminalModal() {
  const modal = document.getElementById("terminal-modal");
  if (modal) modal.classList.remove("active");
}

// Prompt etiketlerini güncelle
function updateTerminalPrompt() {
  const promptEl = document.getElementById("terminal-prompt-label");
  const hostTitle = document.getElementById("terminal-host-title");
  
  let displayCwd = terminalCwd;
  if (displayCwd.startsWith("/home/" + terminalUser)) {
    displayCwd = "~" + displayCwd.substring(("/home/" + terminalUser).length);
  }

  const fullPrompt = `${terminalUser}@${terminalHost}:${displayCwd}$`;
  if (promptEl) promptEl.textContent = fullPrompt;
  if (hostTitle) hostTitle.textContent = `${terminalUser}@${terminalHost}: ${displayCwd}`;
}

// Komut satırı Yukarı/Aşağı ok tuşları dinleyicisi
let terminalKeyEventsAttached = false;
function setupTerminalInputKeyEvents(inputEl) {
  if (terminalKeyEventsAttached) return;
  terminalKeyEventsAttached = true;

  inputEl.addEventListener("keydown", (e) => {
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (terminalHistory.length === 0) return;
      if (terminalHistoryIndex > 0) {
        terminalHistoryIndex--;
      } else if (terminalHistoryIndex === -1) {
        terminalHistoryIndex = terminalHistory.length - 1;
      }
      inputEl.value = terminalHistory[terminalHistoryIndex] || "";
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (terminalHistory.length === 0) return;
      if (terminalHistoryIndex < terminalHistory.length - 1 && terminalHistoryIndex !== -1) {
        terminalHistoryIndex++;
        inputEl.value = terminalHistory[terminalHistoryIndex] || "";
      } else {
        terminalHistoryIndex = -1;
        inputEl.value = "";
      }
    }
  });
}

// Form gönderildiğinde komut yürüt
function handleTerminalSubmit(e) {
  e.preventDefault();
  const input = document.getElementById("terminal-input");
  if (!input) return;
  const cmd = input.value.trim();
  if (!cmd) return;

  terminalHistory.push(cmd);
  terminalHistoryIndex = -1;
  input.value = "";

  executeTerminalCommand(cmd);
}

// Hızlı komut çalıştır
function runQuickCmd(cmd) {
  const input = document.getElementById("terminal-input");
  if (input) input.value = "";
  executeTerminalCommand(cmd);
}

// Konsol çıktısını temizle
function clearTerminalOutput() {
  const historyContainer = document.getElementById("terminal-history");
  if (historyContainer) {
    historyContainer.innerHTML = "";
  }
}

// Komutu arka uçta çalıştırıp sonucu ekrana bas
async function executeTerminalCommand(cmd) {
  if (cmd.toLowerCase() === "clear") {
    clearTerminalOutput();
    return;
  }

  const historyContainer = document.getElementById("terminal-history");
  if (!historyContainer) return;

  const entryDiv = document.createElement("div");
  entryDiv.className = "terminal-entry";

  entryDiv.innerHTML = `
    <div class="terminal-entry-header">
      <span class="terminal-cmd-display">$ ${escapeHtml(cmd)}</span>
      <span class="terminal-cmd-meta" style="color: #38bdf8;">⏳ Yürütülüyor...</span>
    </div>
  `;
  historyContainer.appendChild(entryDiv);
  scrollTerminalToBottom();

  const runBtn = document.getElementById("terminal-run-btn");
  if (runBtn) runBtn.disabled = true;

  try {
    const res = await fetch("/api/system/terminal", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command: cmd })
    });
    const data = await res.parseJsonSafe();

    if (data) {
      if (data.cwd) {
        terminalCwd = data.cwd;
        updateTerminalPrompt();
      }

      const metaText = `Exit: ${data.exit_code} (${data.duration}s)`;
      const metaColor = data.exit_code === 0 ? "#10b981" : "#ef4444";

      let outputHtml = `
        <div class="terminal-entry-header">
          <span class="terminal-cmd-display">$ ${escapeHtml(cmd)}</span>
          <span class="terminal-cmd-meta" style="color: ${metaColor};">${metaText}</span>
        </div>
      `;

      if (data.stdout && data.stdout.trim()) {
        outputHtml += `<pre class="terminal-stdout">${escapeHtml(data.stdout)}</pre>`;
      }
      if (data.stderr && data.stderr.trim()) {
        outputHtml += `<pre class="terminal-stderr">${escapeHtml(data.stderr)}</pre>`;
      }
      if (!data.stdout && !data.stderr && data.exit_code === 0) {
        outputHtml += `<div style="font-size: 0.75rem; color: #64748b; font-style: italic; margin-top: 2px;">(Çıktı yok - Başarılı)</div>`;
      }

      entryDiv.innerHTML = outputHtml;
    } else {
      entryDiv.innerHTML += `<pre class="terminal-stderr">Sunucudan geçersiz yanıt alındı.</pre>`;
    }
  } catch (err) {
    entryDiv.innerHTML += `<pre class="terminal-stderr">Bağlantı Hatası: ${escapeHtml(err.message)}</pre>`;
  } finally {
    if (runBtn) runBtn.disabled = false;
    scrollTerminalToBottom();
    const input = document.getElementById("terminal-input");
    if (input) input.focus();
  }
}

// Konsol ekranını en alta kaydır
function scrollTerminalToBottom() {
  const screen = document.getElementById("terminal-screen");
  if (screen) {
    screen.scrollTop = screen.scrollHeight;
  }
}

// Güç İşlemi Onay Modalı
function confirmPowerAction(action) {
  pendingPowerAction = action;
  const modal = document.getElementById("power-confirm-modal");
  const title = document.getElementById("power-confirm-title");
  const desc = document.getElementById("power-confirm-desc");
  const icon = document.getElementById("power-confirm-icon");
  const btn = document.getElementById("power-confirm-btn");

  if (!modal) return;

  if (action === "reboot") {
    icon.textContent = "🔄";
    title.textContent = "Sunucuyu Yeniden Başlat?";
    desc.innerHTML = `Lubuntu sunucusu <strong>yeniden başlatılacaktır</strong>.<br>Yeniden açılana kadar (yaklaşık 1-2 dakika) bu arayüze erişilemeyecektir.`;
    btn.className = "btn btn-warning";
    btn.textContent = "Evet, Yeniden Başlat";
  } else if (action === "shutdown") {
    icon.textContent = "🛑";
    title.textContent = "Sunucuyu Kapat (Poweroff)?";
    desc.innerHTML = `Lubuntu sunucusunun <strong>tüm gücü kapatılacaktır</strong>.<br><span style="color: #ef4444;">Dikkat:</span> Cihazı tekrar açmak için fiziksel güç düğmesine basmanız gerekecektir.`;
    btn.className = "btn btn-danger";
    btn.textContent = "Evet, Sunucuyu Kapat";
  } else if (action === "restart_service") {
    icon.textContent = "⚡";
    title.textContent = "Tuya Servisini Yenile?";
    desc.innerHTML = `Lubuntu sunucusu kapanmaz, yalnızca <strong>Tuya Local IR Python web servisi</strong> yeniden başlatılır.`;
    btn.className = "btn btn-primary";
    btn.textContent = "Evet, Servisi Yenile";
  }

  modal.classList.add("active");
}

function closePowerConfirmModal() {
  const modal = document.getElementById("power-confirm-modal");
  if (modal) modal.classList.remove("active");
  pendingPowerAction = null;
}

// Onaylanan Güç İşlemini Yürüt
async function executeConfirmedPowerAction() {
  if (!pendingPowerAction) return;
  const action = pendingPowerAction;
  closePowerConfirmModal();

  if (action === "shutdown") {
    showToast("Sunucu kapatma komutu iletiliyor... Sunucu kapanacaktır.", "warning");
  } else if (action === "reboot") {
    showToast("Sunucu yeniden başlatma komutu iletiliyor...", "info");
  } else {
    showToast("Tuya servisi yeniden başlatılıyor...", "info");
  }

  try {
    const res = await fetch("/api/system/power", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: action })
    });
    const data = await res.parseJsonSafe();

    if (res.ok && data && data.success) {
      showToast(data.message, "success");

      // Terminal ekranına da bilgi ekle
      const historyContainer = document.getElementById("terminal-history");
      if (historyContainer) {
        const noticeDiv = document.createElement("div");
        noticeDiv.className = "terminal-entry";
        noticeDiv.innerHTML = `
          <div style="background: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; border-radius: 4px; padding: 10px; margin-top: 8px;">
            <strong style="color: #f87171;">⚠️ ${escapeHtml(data.message)}</strong>
          </div>
        `;
        historyContainer.appendChild(noticeDiv);
        scrollTerminalToBottom();
      }

      if (action === "restart_service") {
        setTimeout(() => {
          window.location.reload();
        }, 3500);
      }
    } else {
      const errMsg = (data && (data.error || data.message)) || `İşlem hatası (${res.status})`;
      showToast(`Hata: ${errMsg}`, "error");
    }
  } catch (err) {
    if (action === "shutdown") {
      showToast("Sunucu kapatma komutu işlendi. Sunucu kapatıldı (Bağlantı kesildi).", "info");
    } else if (action === "reboot") {
      showToast("Sunucu yeniden başlatılıyor (Bağlantı kesildi).", "info");
    } else {
      showToast(`Bağlantı hatası: ${err.message}`, "error");
    }
  }
}

