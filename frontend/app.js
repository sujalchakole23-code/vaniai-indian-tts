let authToken = localStorage.getItem("vaniai_token") || null;
let currentUser = null;
let allLanguages = [];
let allVoices = [];
let selectedVoiceId = null;

// ------------- Utilities -------------

function showToast(msg, type = "info") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = "show " + (type === "error" ? "error" : type === "success" ? "success" : "");
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => { el.className = ""; }, 4200);
}

async function apiFetch(url, options = {}) {
  const headers = options.headers ? { ...options.headers } : {};
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;
  if (options.body && typeof options.body === "object" && !(options.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(options.body);
  }
  const resp = await fetch(url, { ...options, headers });
  const contentType = resp.headers.get("content-type") || "";
  if (!resp.ok) {
    let errMsg = `Request failed (${resp.status})`;
    if (contentType.includes("application/json")) {
      const data = await resp.json().catch(() => ({}));
      errMsg = data.detail || data.message || errMsg;
    }
    throw new Error(errMsg);
  }
  if (contentType.includes("application/json")) return resp.json();
  return resp;
}

function escapeHtml(str) {
  return String(str || "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function formatDate(iso) {
  try {
    return new Date(iso).toLocaleString("en-IN", {
      day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    });
  } catch { return iso; }
}

// ------------- Navigation -------------

function updateNav() {
  const loggedIn = !!currentUser;
  const isAdmin = currentUser?.role === "admin";
  document.querySelectorAll(".auth-only").forEach(el => {
    el.style.display = loggedIn ? "inline-flex" : "none";
  });
  document.querySelectorAll(".guest-only").forEach(el => {
    el.style.display = loggedIn ? "none" : "inline-flex";
  });
  document.querySelectorAll(".admin-only").forEach(el => {
    el.style.display = isAdmin ? "inline-flex" : "none";
  });
}

function showView(viewName) {
  if (["dashboard", "studio", "history", "cloning", "account", "admin"].includes(viewName) && !currentUser) {
    showAuth("login");
    return;
  }
  if (viewName === "admin" && currentUser?.role !== "admin") {
    showToast("Admin access required.", "error");
    return;
  }
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  const target = document.getElementById(`view-${viewName}`);
  if (target) target.classList.add("active");

  document.querySelectorAll(".nav-btn").forEach(b => {
    b.classList.toggle("active", b.dataset.view === viewName);
  });

  if (viewName === "dashboard") loadDashboard();
  if (viewName === "studio") loadStudioData();
  if (viewName === "history") loadHistory();
  if (viewName === "account") loadAccount();
  if (viewName === "admin") loadAdminData();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function openAdminAccess() {
  if (currentUser && currentUser.role === "admin") {
    showView("admin");
    return;
  }
  showAuth("login");
  const emailEl = document.getElementById("loginEmail");
  if (emailEl && !emailEl.value) emailEl.value = "admin@vaniai.in";
  showToast("Admin email और password से login करें।", "info");
}

function showAuth(mode) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  document.getElementById("view-auth").classList.add("active");

  const loginF = document.getElementById("loginForm");
  const signupF = document.getElementById("signupForm");
  const forgotF = document.getElementById("forgotForm");
  loginF.style.display = mode === "login" ? "block" : "none";
  signupF.style.display = mode === "signup" ? "block" : "none";
  forgotF.style.display = mode === "forgot" ? "block" : "none";

  const titles = {
    login: ["Welcome Back", "Log in to access your VaniAI studio and free credits."],
    signup: ["Create Free Account", "Get 3 free AI audio generations immediately — no payment required."],
    forgot: ["Reset Password", "Enter your registered email to generate a reset token."],
  };
  document.getElementById("authTitle").textContent = titles[mode][0];
  document.getElementById("authSub").textContent = titles[mode][1];
}

// ------------- Auth Actions -------------

async function handleLogin(e) {
  e.preventDefault();
  try {
    const data = await apiFetch("/api/auth/login", {
      method: "POST",
      body: {
        email: document.getElementById("loginEmail").value,
        password: document.getElementById("loginPassword").value,
      },
    });
    authToken = data.token;
    currentUser = data.user;
    localStorage.setItem("vaniai_token", authToken);
    updateNav();
    showToast(`Welcome back, ${currentUser.name}!`, "success");
    showView("dashboard");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleSignup(e) {
  e.preventDefault();
  try {
    const data = await apiFetch("/api/auth/signup", {
      method: "POST",
      body: {
        name: document.getElementById("signupName").value,
        email: document.getElementById("signupEmail").value,
        password: document.getElementById("signupPassword").value,
      },
    });
    authToken = data.token;
    currentUser = data.user;
    localStorage.setItem("vaniai_token", authToken);
    updateNav();
    showToast("Account created! You have 3 free audio generations.", "success");
    showView("studio");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleGoogleInfo() {
  try {
    const data = await apiFetch("/api/auth/google/status", { method: "POST" });
    showToast(data.message, data.configured ? "info" : "error");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleForgotPassword(e) {
  e.preventDefault();
  try {
    const data = await apiFetch("/api/auth/forgot-password", {
      method: "POST",
      body: { email: document.getElementById("forgotEmail").value },
    });
    showToast(data.message, "success");
    if (data.dev_reset_token) {
      document.getElementById("resetTokenBox").style.display = "block";
      document.getElementById("resetTokenInput").value = data.dev_reset_token;
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleResetPassword() {
  try {
    const data = await apiFetch("/api/auth/reset-password", {
      method: "POST",
      body: {
        token: document.getElementById("resetTokenInput").value,
        new_password: document.getElementById("resetNewPassword").value,
      },
    });
    showToast(data.message, "success");
    showAuth("login");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleLogout() {
  try { await apiFetch("/api/auth/logout", { method: "POST" }); } catch {}
  authToken = null;
  currentUser = null;
  localStorage.removeItem("vaniai_token");
  updateNav();
  showToast("Logged out securely.", "info");
  showView("home");
}

// ------------- Dashboard -------------

async function loadDashboard() {
  try {
    const [meData, langData, voiceData, histData] = await Promise.all([
      apiFetch("/api/auth/me"),
      apiFetch("/api/languages"),
      apiFetch("/api/voices"),
      apiFetch("/api/audio/history"),
    ]);
    currentUser = meData.user;
    const isAdmin = currentUser.role === "admin";
    document.getElementById("dashUserName").textContent = isAdmin ? "SUJAL CHAKOLE" : currentUser.name;
    document.getElementById("dashCredits").textContent = isAdmin
      ? "∞ Unlimited"
      : `${currentUser.free_credits} / ${currentUser.max_free_credits}`;
    const subEl = document.getElementById("dashCreditSub");
    if (subEl) subEl.textContent = isAdmin ? "No duration limit (Admin)" : "Max 1 min per audio";
    document.getElementById("dashLangCount").textContent = langData.languages.length;
    document.getElementById("dashVoiceCount").textContent = voiceData.voices.length;
    document.getElementById("dashAudioCount").textContent = meData.total_generated;

    const recent = histData.history.slice(0, 5);
    const listEl = document.getElementById("dashRecentList");
    if (!recent.length) {
      listEl.innerHTML = `<p class="text-muted">No audios generated yet. Open Text-to-Speech to create your first voiceover!</p>`;
    } else {
      listEl.innerHTML = recent.map(item => `
        <div class="voice-card" style="cursor:default">
          <div>
            <strong>${escapeHtml(item.voice_name)} (${escapeHtml(item.language_name)})</strong>
            <div class="voice-meta">${escapeHtml(item.text.slice(0, 80))}${item.text.length > 80 ? "..." : ""}</div>
            <div class="voice-meta">${formatDate(item.created_at)} • ${item.duration_seconds}s</div>
          </div>
          ${item.status === "completed"
            ? `<a class="btn btn-green btn-sm" href="${item.download_url}?token=${encodeURIComponent(authToken)}">⬇ MP3</a>`
            : `<span class="text-muted">Failed</span>`}
        </div>
      `).join("");
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------- TTS Studio -------------

async function loadStudioData() {
  const isAdmin = currentUser && currentUser.role === "admin";
  document.getElementById("studioCredits").textContent =
    isAdmin ? "∞ Unlimited (Admin)" : (currentUser ? currentUser.free_credits : 0);
  const scriptEl = document.getElementById("scriptInput");
  const limitEl = document.getElementById("charLimitLabel");
  if (scriptEl) scriptEl.maxLength = isAdmin ? 20000 : 900;
  if (limitEl) limitEl.textContent = isAdmin ? "20000" : "900";
  try {
    const [langData, voiceData] = await Promise.all([
      apiFetch("/api/languages"),
      apiFetch("/api/voices"),
    ]);
    allLanguages = langData.languages;
    allVoices = voiceData.voices;

    const langSelect = document.getElementById("languageSelect");
    const prev = langSelect.value;
    langSelect.innerHTML = allLanguages
      .map(l => `<option value="${l.code}">${escapeHtml(l.native_name)} — ${escapeHtml(l.name)}</option>`)
      .join("");
    if (prev && allLanguages.some(l => l.code === prev)) {
      langSelect.value = prev;
    } else if (allLanguages.some(l => l.code === "hi-IN")) {
      langSelect.value = "hi-IN";
    }
    renderVoicesForLanguage();
  } catch (err) {
    showToast(err.message, "error");
  }
}

function renderVoicesForLanguage() {
  const code = document.getElementById("languageSelect").value;
  const voices = allVoices.filter(v => v.language_code === code);
  const container = document.getElementById("voiceList");
  if (!voices.length) {
    container.innerHTML = `<p class="text-muted">No voices available for this language.</p>`;
    selectedVoiceId = null;
    return;
  }
  if (!voices.some(v => v.id === selectedVoiceId)) {
    selectedVoiceId = voices[0].id;
  }
  container.innerHTML = voices.map(v => `
    <div class="voice-card ${v.id === selectedVoiceId ? "selected" : ""}" onclick="selectVoice('${v.id}')">
      <div>
        <strong>${escapeHtml(v.name)}</strong>
        <span class="voice-meta"> • ${escapeHtml(v.gender)} • ${escapeHtml(v.age_group)}</span>
        <div class="voice-meta">${escapeHtml(v.style)}</div>
      </div>
      <button type="button" class="btn btn-secondary btn-sm" onclick="event.stopPropagation(); previewVoice('${v.id}', '${v.language_code}', this)">
        ▶ Preview
      </button>
    </div>
  `).join("");
}

function selectVoice(id) {
  selectedVoiceId = id;
  renderVoicesForLanguage();
}

async function previewVoice(voiceId, languageCode, btn) {
  const oldText = btn.textContent;
  btn.textContent = "Loading...";
  btn.disabled = true;
  try {
    const resp = await fetch("/api/tts/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ voice_id: voiceId, language_code: languageCode }),
    });
    if (!resp.ok) throw new Error("Preview unavailable.");
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const audio = document.getElementById("previewAudio");
    audio.src = url;
    await audio.play();
    showToast("Playing real AI voice preview!", "info");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.textContent = oldText;
    btn.disabled = false;
  }
}

function clearScript() {
  document.getElementById("scriptInput").value = "";
  document.getElementById("charCount").textContent = "0";
}

async function handleGenerateAudio() {
  const text = document.getElementById("scriptInput").value.trim();
  if (!text) {
    showToast("Please paste or type your script first.", "error");
    return;
  }
  if (!selectedVoiceId) {
    showToast("Please select a voice.", "error");
    return;
  }

  const btn = document.getElementById("generateBtn");
  const prog = document.getElementById("genProgress");
  btn.disabled = true;
  prog.style.display = "block";

  try {
    const data = await apiFetch("/api/tts/generate", {
      method: "POST",
      body: {
        text,
        language_code: document.getElementById("languageSelect").value,
        voice_id: selectedVoiceId,
        speed: parseFloat(document.getElementById("speedSlider").value),
        pitch: parseInt(document.getElementById("pitchSlider").value, 10),
        style: document.getElementById("styleSelect").value,
      },
    });

    currentUser.free_credits = data.remaining_credits;
    document.getElementById("studioCredits").textContent =
      currentUser.role === "admin" ? "∞ Unlimited (Admin)" : data.remaining_credits;

    const a = data.audio;
    document.getElementById("resultTitle").textContent = `${a.voice_name} — ${a.language_name}`;
    document.getElementById("resultMeta").textContent = `Duration: ${a.duration_seconds}s • Provider: ${a.provider} • Ready to download`;
    const audioEl = document.getElementById("resultAudio");
    audioEl.src = `${a.play_url}?token=${encodeURIComponent(authToken)}`;
    document.getElementById("resultDownloadBtn").href = `${a.download_url}?token=${encodeURIComponent(authToken)}`;
    document.getElementById("resultPlayer").style.display = "block";
    audioEl.play().catch(() => {});

    showToast("Audio generated successfully!", "success");
  } catch (err) {
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
    prog.style.display = "none";
  }
}

// ------------- History -------------

async function loadHistory() {
  const container = document.getElementById("historyContainer");
  try {
    const data = await apiFetch("/api/audio/history");
    if (!data.history.length) {
      container.innerHTML = `<p class="text-muted">You haven't generated any audio yet.</p>`;
      return;
    }
    container.innerHTML = data.history.map(item => `
      <div class="card mt-2" style="background:rgba(6,9,24,0.55)">
        <div class="flex-between">
          <div>
            <strong>${escapeHtml(item.voice_name)} • ${escapeHtml(item.language_name)}</strong>
            <div class="voice-meta">${formatDate(item.created_at)} • ${item.duration_seconds}s • Speed ${item.speed}x</div>
          </div>
          <div style="display:flex;gap:8px">
            ${item.status === "completed"
              ? `<a class="btn btn-green btn-sm" href="${item.download_url}?token=${encodeURIComponent(authToken)}">⬇ Download MP3</a>`
              : `<span class="text-muted">Failed</span>`}
            <button class="btn btn-danger btn-sm" onclick="deleteHistoryItem(${item.id})">Delete</button>
          </div>
        </div>
        <p class="mt-1 text-muted">${escapeHtml(item.text)}</p>
        ${item.status === "completed"
          ? `<audio controls preload="none" src="${item.play_url}?token=${encodeURIComponent(authToken)}"></audio>`
          : `<p class="text-muted mt-1" style="color:#fca5a5">${escapeHtml(item.error_message || "")}</p>`}
      </div>
    `).join("");
  } catch (err) {
    container.innerHTML = `<p class="text-muted">${escapeHtml(err.message)}</p>`;
  }
}

async function deleteHistoryItem(id) {
  if (!confirm("Delete this audio permanently?")) return;
  try {
    await apiFetch(`/api/audio/${id}`, { method: "DELETE" });
    showToast("Audio deleted.", "success");
    loadHistory();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------- Account -------------

function loadAccount() {
  if (!currentUser) return;
  document.getElementById("accName").value = currentUser.name;
  document.getElementById("accEmail").value = currentUser.email;
  document.getElementById("accCredits").value =
    currentUser.role === "admin"
      ? "∞ Unlimited (Admin — no credit deduction)"
      : `${currentUser.free_credits} / ${currentUser.max_free_credits} free generations remaining`;
}

async function handleUpdateProfile(e) {
  e.preventDefault();
  try {
    const data = await apiFetch("/api/auth/profile", {
      method: "PUT",
      body: { name: document.getElementById("accName").value },
    });
    currentUser = data.user;
    showToast("Profile updated!", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function handleChangePassword(e) {
  e.preventDefault();
  try {
    const data = await apiFetch("/api/auth/change-password", {
      method: "POST",
      body: {
        current_password: document.getElementById("currPass").value,
        new_password: document.getElementById("newPass").value,
      },
    });
    document.getElementById("currPass").value = "";
    document.getElementById("newPass").value = "";
    showToast(data.message, "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------- Admin -------------

async function loadAdminData() {
  try {
    const [overview, usersData, voicesData, plansData] = await Promise.all([
      apiFetch("/api/admin/overview"),
      apiFetch("/api/admin/users"),
      apiFetch("/api/admin/voices"),
      apiFetch("/api/plans"),
    ]);

    const s = overview.stats;
    document.getElementById("adminStatsGrid").innerHTML = `
      <div class="card"><div class="stat-label">Total Users</div><div class="stat-value stat-saffron">${s.total_users}</div><div class="text-muted">Emails saved for offers</div></div>
      <div class="card"><div class="stat-label">Paid Users</div><div class="stat-value stat-green">0</div><div class="text-muted">Payments disabled (Free Mode)</div></div>
      <div class="card"><div class="stat-label">Renewal Pending</div><div class="stat-value" style="color:#fda4af">0</div><div class="text-muted">Did not re-pay</div></div>
      <div class="card"><div class="stat-label">Completed Audios</div><div class="stat-value stat-purple">${s.completed_audios}</div><div class="text-muted">${s.total_characters_synthesized} chars total</div></div>
    `;

    document.getElementById("adminUsersTable").innerHTML = `
      <table>
        <thead><tr><th>ID</th><th>Name</th><th>Email</th><th>Role</th><th>Credits</th><th>Status</th></tr></thead>
        <tbody>
          ${usersData.users.map(u => `
            <tr>
              <td>${u.id}</td>
              <td>${escapeHtml(u.name)}</td>
              <td>${escapeHtml(u.email)}</td>
              <td>${u.role}</td>
              <td>${u.free_credits} / ${u.max_free_credits}</td>
              <td>${u.is_active ? "Active" : "Suspended"}</td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    document.getElementById("adminVoicesTable").innerHTML = `
      <table>
        <thead><tr><th>Voice</th><th>Language</th><th>Gender</th><th>Style</th><th>Provider</th><th>Enabled</th></tr></thead>
        <tbody>
          ${voicesData.voices.map(v => `
            <tr>
              <td>${escapeHtml(v.name)}</td>
              <td>${escapeHtml(v.language)}</td>
              <td>${escapeHtml(v.gender)}</td>
              <td>${escapeHtml(v.style)}</td>
              <td>${escapeHtml(v.provider)}</td>
              <td>
                <button class="btn btn-sm ${v.enabled ? "btn-green" : "btn-secondary"}"
                  onclick="toggleAdminVoice('${v.id}', ${!v.enabled})">
                  ${v.enabled ? "Enabled" : "Disabled"}
                </button>
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>
    `;

    document.getElementById("adminPlansGrid").innerHTML = plansData.plans.map(p => `
      <div class="card" style="background:rgba(6,9,24,0.6)">
        <div class="flex-between">
          <strong>${escapeHtml(p.name)}</strong>
          <span class="badge-free" style="color:var(--text-muted);border-color:var(--border);background:transparent">Inactive</span>
        </div>
        <div class="stat-value stat-saffron mt-1">₹${p.price_inr}<span class="text-muted" style="font-size:0.9rem">/mo</span></div>
        <ul class="text-muted mt-1" style="padding-left:18px">
          ${p.features.map(f => `<li>${escapeHtml(f)}</li>`).join("")}
        </ul>
      </div>
    `).join("");

    document.getElementById("adminLogsTable").innerHTML = overview.logs.length
      ? `<table>
          <thead><tr><th>Time</th><th>Provider</th><th>Action</th><th>Chars</th><th>Status</th><th>Error</th></tr></thead>
          <tbody>
            ${overview.logs.map(l => `
              <tr>
                <td>${formatDate(l.created_at)}</td>
                <td>${escapeHtml(l.provider)}</td>
                <td>${escapeHtml(l.action)}</td>
                <td>${l.chars_count}</td>
                <td>${escapeHtml(l.status)}</td>
                <td>${escapeHtml(l.error_message || "-")}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>`
      : `<p class="text-muted">No API logs recorded yet.</p>`;
  } catch (err) {
    showToast(err.message, "error");
  }
}

function switchAdminTab(tab) {
  document.querySelectorAll(".admin-tab-panel").forEach(p => {
    p.style.display = p.id === `admin-panel-${tab}` ? "block" : "none";
  });
  document.querySelectorAll(".admin-tab-btn").forEach(btn => {
    const active = btn.dataset.tab === tab;
    btn.classList.toggle("btn-primary", active);
    btn.classList.toggle("btn-secondary", !active);
  });
}

async function toggleAdminVoice(voiceId, enabled) {
  try {
    await apiFetch(`/api/admin/voices/${voiceId}`, {
      method: "PATCH",
      body: { enabled },
    });
    showToast(`Voice ${enabled ? "enabled" : "disabled"}.`, "success");
    loadAdminData();
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ------------- Init -------------

document.getElementById("scriptInput").addEventListener("input", (e) => {
  document.getElementById("charCount").textContent = e.target.value.length;
});

async function initApp() {
  if (authToken) {
    try {
      const data = await apiFetch("/api/auth/me");
      currentUser = data.user;
    } catch {
      authToken = null;
      localStorage.removeItem("vaniai_token");
    }
  }
  updateNav();
  showView(currentUser ? "dashboard" : "home");
}

initApp();

// ------------- Auto-Rotating Hero Background Banner -------------
let currentSlide = 0;
const heroSlides = [
  {
    badge: "🎄 Christmas Special: 10 Days Free For Everyone!",
    title: "Ho Ho Ho! Free AI Voices For 10 Days 🎅",
    sub: "Celebrate Christmas with VaniAI! Create Hindi, Marathi & regional AI voiceovers totally free for the next 10 days — zero card, zero UPI.",
    cta: "Claim Free Christmas Access",
  },
  {
    badge: "⚡ Built for Gen-Z Indian Creators",
    title: "10+ Indian Languages. 20 Neural Voices.",
    sub: "Turn your Reels, YouTube Shorts, and podcast scripts into crisp, natural MP3 audio in seconds.",
    cta: "Get Started Now →",
  },
  {
    badge: "★★★★★ Loved by Creators Across India",
    title: "“Best free Indian AI voice studio!”",
    sub: "“Super clean UI, natural Hindi & Marathi voices, and instant MP3 downloads.” — Rohan Deshmukh, Pune",
    cta: "Get Started Now →",
  },
];

function goToSlide(index) {
  currentSlide = ((index % heroSlides.length) + heroSlides.length) % heroSlides.length;
  document.querySelectorAll(".hero-bg-slide").forEach((el, i) => {
    el.classList.toggle("active", i === currentSlide);
  });
  document.querySelectorAll("#carouselDots .dot").forEach((dot, i) => {
    dot.classList.toggle("active", i === currentSlide);
  });
  const badge = document.getElementById("heroSlideBadge");
  const title = document.getElementById("heroSlideTitle");
  const sub = document.getElementById("heroSlideSub");
  const cta = document.getElementById("heroSlideCta");
  if (badge) badge.textContent = heroSlides[currentSlide].badge;
  if (title) title.textContent = heroSlides[currentSlide].title;
  if (sub) sub.textContent = heroSlides[currentSlide].sub;
  if (cta) cta.textContent = heroSlides[currentSlide].cta;
}

// ------------- Voice Cloning (Self-Hosted XTTS-v2) -------------
async function handleVoiceClone(e) {
  e.preventDefault();
  const fileInput = document.getElementById("cloneSampleFile");
  const text = document.getElementById("cloneText").value.trim();
  const language = document.getElementById("cloneLanguage").value;
  const consent = document.getElementById("cloneConsent").checked;
  const statusEl = document.getElementById("cloneStatus");
  const btn = document.getElementById("cloneBtn");

  if (!fileInput.files.length) {
    showToast("Please upload a 6–15 second voice sample.", "error");
    return;
  }
  if (!text) {
    showToast("Please enter the script to speak.", "error");
    return;
  }
  if (!consent) {
    showToast("Please confirm voice ownership/consent.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("speaker_wav", fileInput.files[0]);
  formData.append("text", text);
  formData.append("language", language);

  btn.disabled = true;
  statusEl.style.display = "block";
  statusEl.textContent = "Connecting to self-hosted XTTS-v2 cloning service...";

  try {
    const resp = await fetch("/api/voice-cloning/synthesize", {
      method: "POST",
      headers: authToken ? { Authorization: `Bearer ${authToken}` } : {},
      body: formData,
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      throw new Error(err.detail || `Cloning failed (${resp.status})`);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const audio = document.getElementById("cloneAudio");
    audio.src = url;
    document.getElementById("cloneDownloadBtn").href = url;
    document.getElementById("cloneResultPlayer").style.display = "block";
    statusEl.textContent = "Cloned voice generated successfully!";
    showToast("Cloned audio ready!", "success");
  } catch (err) {
    statusEl.textContent = err.message;
    showToast(err.message, "error");
  } finally {
    btn.disabled = false;
  }
}
