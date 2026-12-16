// GrievEase frontend logic - handles student, staff and admin dashboards

// API_BASE: window.__API_BASE__ set karo HTML mein production ke liye
// Local dev ke liye http://127.0.0.1:8000 use hoga
const API_BASE = window.__API_BASE__ || "http://127.0.0.1:8000";

const COLORS = ["#2563eb","#16a34a","#d97706","#dc2626","#7c3aed","#0891b2","#be185d","#15803d","#c2410c","#1d4ed8"];
const COLORS_ALPHA = ["rgba(37,99,235,.7)","rgba(22,163,74,.7)","rgba(217,119,6,.7)","rgba(220,38,38,.7)","rgba(124,58,237,.7)","rgba(8,145,178,.7)","rgba(190,24,93,.7)","rgba(21,128,61,.7)","rgba(194,65,12,.7)","rgba(29,78,216,.7)"];

const API = {
  login:               `${API_BASE}/api/users/login`,
  studentLogin:        `${API_BASE}/api/users/student/login`,
  studentRegister:     `${API_BASE}/api/users/student/register`,
  studentSetupPassword:`${API_BASE}/api/users/student/setup-password`,
  issueSetupToken:     (id) => `${API_BASE}/api/users/student/${id}/setup-token`,
  adminLogin:          `${API_BASE}/api/users/admin/login`,
  staffLogin:          `${API_BASE}/api/users/authority/login`,
  me:                  `${API_BASE}/api/users/me`,
  complaints:          `${API_BASE}/api/complaints/`,
  complaintsJson:      `${API_BASE}/api/complaints/json`,
  stats:               `${API_BASE}/api/complaints/stats`,
  myStats:             `${API_BASE}/api/complaints/my-stats`,
  analytics:           `${API_BASE}/api/complaints/analytics`,
  clearAll:            `${API_BASE}/api/complaints/clear-all`,
  predict:             `${API_BASE}/api/complaints/predict-category`,
  bulkUpdate:          `${API_BASE}/api/complaints/bulk-update`,
  staff:               `${API_BASE}/api/staff/`,
  staffDashboard:      `${API_BASE}/api/staff/dashboard/me`,
  staffComplaints:     `${API_BASE}/api/staff/dashboard/complaints`,
  adminUsers:          `${API_BASE}/api/admin/users`,
  adminUserStatus:     (id) => `${API_BASE}/api/admin/users/${id}/status`,
  departments:         `${API_BASE}/api/admin/departments`,
  auditLogs:           `${API_BASE}/api/admin/audit-logs`,
  exportCsv:           `${API_BASE}/api/admin/reports/complaints/csv`,
  exportAnalyticsJson: `${API_BASE}/api/admin/reports/analytics/json`,
  backup:              `${API_BASE}/api/admin/backup`,
  escalation:          `${API_BASE}/api/admin/run-escalation`,
  notifications:       `${API_BASE}/api/notifications/`,
  notifCount:          `${API_BASE}/api/notifications/unread-count`,
  notifMarkRead:       `${API_BASE}/api/notifications/mark-read`,
};

// Expose on window so staff-dashboard.html overrides can access them
window.API          = API;
window.apiRequest   = apiRequest;
window.getToken     = getToken;
window.getUser      = getUser;
window.setSession   = setSession;
window.showToast    = showToast;
window.fmtDate      = fmtDate;
window.timeAgo      = timeAgo;
window.statusBadge  = statusBadge;
window.priorityBadge= priorityBadge;
window.logout       = logout;

const TOKEN_KEY = "grievease_token";
const USER_KEY  = "grievease_user";

// Session
function getToken() { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY); }
function getUser()  {
  try { const u = sessionStorage.getItem(USER_KEY) || localStorage.getItem(USER_KEY); return u ? JSON.parse(u) : null; }
  catch { return null; }
}
function setSession(token, user) {
  sessionStorage.setItem(TOKEN_KEY, token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(user));
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}
function logout(redirect) {
  sessionStorage.clear();
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
  window.location.href = redirect;
}

function escapeHtml(val) {
  return String(val ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function parseApiError(err, fallback = "Request failed") {
  if (!err || !err.detail) return fallback;
  if (typeof err.detail === "string") return err.detail;
  if (Array.isArray(err.detail)) {
    return err.detail.map(item => (item && item.msg ? item.msg : JSON.stringify(item))).join("; ");
  }
  if (typeof err.detail === "object" && err.detail.message) return err.detail.message;
  return JSON.stringify(err.detail);
}

// API
async function apiRequest(url, opts = {}) {
  try {
    const headers = { "Content-Type": "application/json" };
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
    const res = await fetch(url, { ...opts, headers });
    if (res.status === 401) {
      const p = window.location.pathname;
      if (!p.includes("login")) {
        showToast("Session expired. Logging out…", "error");
        setTimeout(() => { if (p.includes("admin")) logout("admin-login.html"); else if (p.includes("staff")) logout("staff-login.html"); else logout("student-login.html"); }, 1500);
      }
      return null;
    }
    if (res.status === 204) return null;
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Unknown error" }));
      throw new Error(parseApiError(err, "Unknown error"));
    }
    return await res.json();
  } catch (e) { console.error("API:", e.message); throw e; }
}

async function apiForm(url, formData) {
  try {
    const token = getToken();
    const res = await fetch(url, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      body: formData,
    });
    if (res.status === 401) {
      const p = window.location.pathname;
      if (!p.includes("login")) {
        showToast("Session expired. Logging out…", "error");
        setTimeout(() => logout("student-login.html"), 1500);
      }
      return null;
    }
    if (!res.ok) {
      const e = await res.json().catch(() => ({ detail: "Error" }));
      throw new Error(parseApiError(e, "Submission failed"));
    }
    return await res.json();
  } catch (e) { console.error("Form API:", e.message); throw e; }
}

async function downloadWithAuth(url, fallbackFilename) {
  const token = getToken();
  if (!token) { showToast("Authentication required", "error"); return; }
  try {
    const res = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
    if (res.status === 401) {
      showToast("Session expired. Logging out…", "error");
      const p = window.location.pathname;
      setTimeout(() => logout(p.includes("admin") ? "admin-login.html" : "staff-login.html"), 1200);
      return;
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: "Download failed" }));
      throw new Error(parseApiError(err, "Download failed"));
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = fallbackFilename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  } catch (e) { showToast(e.message || "Download failed", "error"); }
}

// Toast
function showToast(msg, type = "info") {
  let container = document.getElementById("toast-container");
  if (!container) {
    container = document.createElement("div");
    container.id = "toast-container";
    document.body.appendChild(container);
  }
  const toast = document.createElement("div");
  toast.className = `toast ${type}`;
  toast.textContent = msg;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

// Status / Priority Badges
function statusBadge(s) {
  const cls = { "Pending": "yellow", "Assigned": "secondary", "In Progress": "info", "Escalated": "danger", "Resolved": "success", "Closed": "neutral" };
  return `<span class="badge ${cls[s] || "neutral"}">${s}</span>`;
}
function priorityBadge(p) {
  return `<span class="badge priority-${p}">${p}</span>`;
}
function priorityDot(p) {
  return `<span class="priority-dot ${p}">${p}</span>`;
}
function slaTag(c) {
  if (!c.sla_deadline) return "";
  if (["Resolved", "Closed"].includes(c.status)) {
    return `<span class="badge success">Completed</span>`;
  }
  const diffMs = new Date(c.sla_deadline) - new Date();
  const hours = Math.round(Math.abs(diffMs) / 3600000);
  const days = Math.ceil(diffMs / 86400000);
  if (c.sla_breached || diffMs < 0) {
    const overdueTxt = hours >= 24 ? `${Math.floor(hours / 24)}d` : `${Math.max(1, hours)}h`;
    return `<span class="badge danger">Overdue (${overdueTxt})</span>`;
  }
  if (days === 0) return `<span class="badge warning">Due Today</span>`;
  return `<span class="badge info">${days}d left</span>`;
}

async function loadDuplicateSuggestions(complaintId, containerId, sectionId, onRefresh) {
  const sec = document.getElementById(sectionId);
  const box = document.getElementById(containerId);
  if (!sec || !box) return;
  sec.classList.add("hidden");
  box.innerHTML = "";
  try {
    const dupes = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/duplicates`);
    if (!dupes || !dupes.length) return;
    sec.classList.remove("hidden");
    box.innerHTML = dupes.map(d => {
      const pct = Math.round((d.similarity_score || 0) * 100);
      return `
      <div style="border:1px solid #cbd5e1;border-radius:10px;padding:.75rem;margin-bottom:.6rem;background:#fff;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <div>
            <code>${escapeHtml(d.complaint_id)}</code>
            <strong style="margin-left:6px;">${escapeHtml(d.title)}</strong>
          </div>
          <span class="badge warning">${pct}% similar</span>
        </div>
        <div style="font-size:.78rem;color:#64748b;margin:.35rem 0 .6rem;">
          Status: ${escapeHtml(d.status)} · Student: ${escapeHtml(d.student_name)} (${escapeHtml(d.admission_number)})
        </div>
        <div style="display:flex;gap:.5rem;flex-wrap:wrap;">
          <button type="button" class="btn primary small" onclick="confirmDuplicateMerge('${escapeHtml(complaintId)}','${escapeHtml(d.complaint_id)}','${containerId}','${sectionId}')">Merge into ${escapeHtml(d.complaint_id)}</button>
          <button type="button" class="btn ghost small" onclick="rejectDuplicateSuggestion('${escapeHtml(complaintId)}','${escapeHtml(d.complaint_id)}','${containerId}','${sectionId}')">Reject Suggestion</button>
        </div>
      </div>`;
    }).join("");
    window._dupRefreshCallback = onRefresh;
  } catch {}
}

async function confirmDuplicateMerge(complaintId, primaryId, containerId, sectionId) {
  if (!confirm(`Confirm merging ${complaintId} as a duplicate into ${primaryId}?`)) return;
  try {
    await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/duplicates/merge`, {
      method: "POST",
      body: JSON.stringify({ primary_complaint_id: primaryId }),
    });
    showToast(`Merged ${complaintId} into ${primaryId}`, "success");
    if (typeof window._dupRefreshCallback === "function") window._dupRefreshCallback();
    document.getElementById(sectionId)?.classList.add("hidden");
  } catch (e) { showToast(e.message, "error"); }
}

async function rejectDuplicateSuggestion(complaintId, candidateId, containerId, sectionId) {
  try {
    await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/duplicates/reject`, {
      method: "POST",
      body: JSON.stringify({ candidate_complaint_id: candidateId }),
    });
    showToast("Duplicate suggestion rejected", "info");
    loadDuplicateSuggestions(complaintId, containerId, sectionId, window._dupRefreshCallback);
  } catch (e) { showToast(e.message, "error"); }
}
function fmtDate(d) {
  if (!d) return "—";
  return new Date(d).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}
function fmtDurationHours(hours) {
  const h = Number(hours || 0);
  if (!h) return "0h";
  if (h >= 24) return `${(h / 24).toFixed(1)}d`;
  return `${h.toFixed(1)}h`;
}
function timeAgo(d) {
  if (!d) return "";
  const diff = Date.now() - new Date(d).getTime();
  const m = Math.floor(diff / 60000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

// Subcategory Map (6 primary categories + legacy compatibility)
const SUBCATEGORIES = {
  Hostel:         ["Room Allotment", "Mess/Food", "Water/Electricity", "Cleanliness", "Warden Issue", "Other"],
  Infrastructure: ["Classroom", "Furniture", "Projector", "WiFi/Lab Hardware", "Water/Electricity", "Building Issue", "Other"],
  Academics:      ["Marks/Grades", "Attendance", "Faculty Issue", "Syllabus", "Examination", "Library", "Other"],
  Transport:      ["Bus Route", "Bus Timing", "Driver Issue", "Overcrowding", "Bus Pass", "Other"],
  Canteen:        ["Food Hygiene", "Food Quality", "Overcharging/Billing", "Seating/Water", "Timing", "Other"],
  Other:          ["Certificates/Documents", "Fees/Refund", "Security/Lost Item", "Administration", "General"],
  Academic:       ["Marks/Grades", "Attendance", "Faculty Issue", "Assignment", "Syllabus", "Other"],
  Administration: ["Documents", "Certificate", "Policy Issue", "Office Staff", "Other"],
  Examination:    ["Result", "Re-evaluation", "Hall Ticket", "Supplementary", "Other"],
  Fees:           ["Fee Structure", "Refund", "Scholarship", "Receipt Issue", "Other"],
  "IT Support":   ["Portal Login", "WiFi/Network", "ERP Issue", "Email", "Hardware", "Other"],
  Library:        ["Book Issue", "Fine", "Digital Resources", "Timing", "Other"],
  Security:       ["Lost Item", "Ragging", "Gate Access", "CCTV", "Parking", "Other"],
};

// AI Predict (debounced)
let aiTimer = null;
function debounceAiPredict() {
  clearTimeout(aiTimer);
  aiTimer = setTimeout(aiPredict, 900);
}
async function aiPredict() {
  const title = document.getElementById("complaintTitle")?.value || "";
  const desc  = document.getElementById("complaintDescription")?.value || "";
  const text  = `${title} ${desc}`.trim();
  if (text.length < 10) return;
  try {
    const data = await apiRequest(`${API.predict}?text=${encodeURIComponent(text)}`);
    if (!data) return;
    const box  = document.getElementById("aiSuggestionBox");
    const span = document.getElementById("aiSuggestionText");
    if (box && span) {
      const catConf = Math.round((data.confidence ?? 0) * 100);
      const priConf = Math.round((data.priority_confidence ?? 0) * 100);
      const fallbackNote = data.category_low_confidence ? " (low confidence fallback — please verify)" : "";
      const factors = Array.isArray(data.top_factors) && data.top_factors.length
        ? ` | Key terms: ${data.top_factors.join(", ")}`
        : "";
      span.textContent = `Suggested Category: ${data.predicted_category} (${catConf}%)${fallbackNote} | Suggested Priority: ${data.predicted_priority} (${priConf}%)${factors}`;
      box.hidden = false;
    }
    // Suggest category only if user has not manually chosen one and confidence is sufficient
    const catSel = document.getElementById("complaintCategory");
    if (catSel && !catSel.value && !data.category_low_confidence) {
      catSel.value = data.predicted_category;
      updateSubcategories(data.predicted_category);
    }
  } catch {}
}

// Subcategory Update
function updateSubcategories(category) {
  const sel = document.getElementById("complaintSubcategory");
  if (!sel) return;
  sel.innerHTML = '<option value="">— Select subcategory —</option>';
  (SUBCATEGORIES[category] || []).forEach(sub => {
    const opt = document.createElement("option");
    opt.value = sub; opt.textContent = sub;
    sel.appendChild(opt);
  });
}

// Notifications
async function loadNotifCount() {
  try {
    const data = await apiRequest(API.notifCount);
    if (!data) return;
    const ids = ["adminNotifCount", "staffNotifCount", "studentNotifCount"];
    ids.forEach(id => {
      const el = document.getElementById(id);
      if (el) { el.textContent = data.count; el.hidden = data.count === 0; }
    });
  } catch {}
}

async function openNotifications() {
  const panel = document.getElementById("notifPanel");
  if (!panel) return;
  panel.classList.toggle("hidden");
  if (!panel.classList.contains("hidden")) {
    const data = await apiRequest(API.notifications) || [];
    const list = document.getElementById("notifList");
    if (!list) return;
    if (!data.length) { list.innerHTML = '<p class="text-muted" style="padding:1rem">No notifications yet.</p>'; return; }
    list.innerHTML = data.map(n => `
      <div class="notif-item ${n.is_read ? "" : "unread"}">
        <div class="notif-title">${escapeHtml(n.title)}</div>
        <div class="notif-message">${escapeHtml(n.message)}</div>
        <div class="notif-time">${timeAgo(n.created_at)}</div>
      </div>`).join("");
  }
}
function closeNotifications() {
  const p = document.getElementById("notifPanel");
  if (p) p.classList.add("hidden");
}
async function markAllRead() {
  await apiRequest(API.notifMarkRead, { method: "POST" });
  loadNotifCount();
  closeNotifications();
  showToast("Notifications marked as read");
}

/* ══════════════════════════════════════════════════════════════
   STUDENT DASHBOARD
══════════════════════════════════════════════════════════════ */
let currentRating = 0;
let currentRatingComplaintId = "";

async function initStudentDashboard() {
  const token = getToken();
  const user = getUser();
  if (!token || !user || user.type !== "student") { logout("student-login.html"); return; }

  try {
    const me = await apiRequest(API.me);
    if (!me || (me.role || me.type) !== "student") {
      logout("student-login.html");
      return;
    }
    setSession(token, { ...user, ...me, type: "student" });
    document.getElementById("welcomeMessage").textContent = `Welcome, ${me.name || user.name}`;
  } catch {
    logout("student-login.html");
    return;
  }

  document.getElementById("studentLogout")?.addEventListener("click", () => logout("student-login.html"));
  document.getElementById("refreshComplaints")?.addEventListener("click", loadStudentComplaints);
  document.getElementById("complaintCategory")?.addEventListener("change", function() { updateSubcategories(this.value); });
  document.getElementById("complaintTitle")?.addEventListener("input", debounceAiPredict);

  // Star rating
  document.querySelectorAll(".star").forEach(star => {
    star.addEventListener("click", () => {
      currentRating = +star.dataset.val;
      document.querySelectorAll(".star").forEach((s, i) => s.classList.toggle("active", i < currentRating));
    });
  });

  document.getElementById("complaintForm")?.addEventListener("submit", submitComplaint);
  loadStudentComplaints();
  loadNotifCount();
  setInterval(loadNotifCount, 30000);
}

async function submitComplaint(e) {
  e.preventDefault();
  const user        = getUser() || {};
  const title       = document.getElementById("complaintTitle").value.trim();
  const desc        = document.getElementById("complaintDescription").value.trim();
  const category    = document.getElementById("complaintCategory").value;
  const sub         = document.getElementById("complaintSubcategory").value;
  const file        = document.getElementById("complaintFile")?.files[0];
  const isAnonymous = !!document.getElementById("complaintAnonymous")?.checked;

  const dupWarn = document.getElementById("duplicateWarning");
  if (dupWarn) dupWarn.hidden = true;

  if (title.length < 5) { showToast("Title must be at least 5 characters", "error"); return; }
  if (desc.length < 10) { showToast("Description must be at least 10 characters", "error"); return; }

  const btn = e.target.querySelector("button[type=submit]");
  btn.disabled = true; btn.textContent = "Submitting…";

  try {
    let result;
    if (file) {
      const fd = new FormData();
      if (user.name) fd.append("student_name", user.name);
      if (user.email) fd.append("student_email", user.email);
      if (user.admission_number) fd.append("admission_number", user.admission_number);
      fd.append("title", title);
      fd.append("description", desc);
      fd.append("is_anonymous", isAnonymous ? "true" : "false");
      if (category) fd.append("category", category);
      if (sub) fd.append("subcategory", sub);
      fd.append("file", file);
      result = await apiForm(API.complaints, fd);
    } else {
      result = await apiRequest(API.complaintsJson, {
        method: "POST",
        body: JSON.stringify({
          title,
          description: desc,
          category: category || null,
          subcategory: sub || null,
          is_anonymous: isAnonymous,
        }),
      });
    }
    if (result) {
      showToast(`✅ Complaint ${result.complaint_id} submitted! Category: ${result.category}`, "success");
      e.target.reset();
      document.getElementById("aiSuggestionBox").hidden = true;
      loadStudentComplaints();
    }
  } catch (err) {
    if (err.message.includes("Similar complaint")) {
      if (dupWarn) dupWarn.hidden = false;
      showToast("⚠️ Similar complaint already exists!", "warning");
    } else {
      showToast(err.message || "Submission failed", "error");
    }
  } finally {
    btn.disabled = false; btn.textContent = "Submit Complaint";
  }
}

async function loadStudentComplaints() {
  try {
    const [complaintsRes, myStats] = await Promise.all([
      apiRequest(API.complaints),
      apiRequest(API.myStats).catch(() => null),
    ]);
    const complaints = complaintsRes || [];
    const tbody = document.querySelector("#studentComplaintsTable tbody");
    if (!tbody) return;

    // Real-time DB counts from /api/complaints/my-stats (fallback derived strictly from rows)
    const total      = myStats ? myStats.total : complaints.length;
    const pending    = myStats ? myStats.pending : complaints.filter(c => ["Pending", "Assigned"].includes(c.status)).length;
    const inProgress = myStats ? myStats.in_progress : complaints.filter(c => c.status === "In Progress").length;
    const resolved   = myStats ? myStats.resolved : complaints.filter(c => c.status === "Resolved").length;
    const reopened   = myStats ? myStats.reopened : complaints.filter(c => c.is_reopened && !["Resolved", "Closed"].includes(c.status)).length;
    const resPct     = myStats ? myStats.resolution_percentage : (total ? Math.round((resolved / total) * 1000) / 10 : 0);

    document.getElementById("totalComplaintsCard").textContent = total;
    document.getElementById("pendingComplaintsCard").textContent = pending;
    const ipEl = document.getElementById("inProgressComplaintsCard");
    if (ipEl) ipEl.textContent = inProgress;
    document.getElementById("resolvedComplaintsCard").textContent = resolved;
    const reopEl = document.getElementById("reopenedComplaintsCard");
    if (reopEl) reopEl.textContent = reopened;
    const rateEl = document.getElementById("studentResolutionRateCard");
    if (rateEl) rateEl.textContent = `${resPct}%`;

    if (!complaints.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="empty">No complaints yet. Submit your first grievance above.</td></tr>';
      return;
    }

    tbody.innerHTML = complaints.map(c => {
      const safeTitle = escapeHtml(c.title.substring(0, 45)) + (c.title.length > 45 ? "…" : "");
      const anonTag   = c.is_anonymous ? ' <span class="badge neutral" title="Identity hidden from authorities">🔒 Anonymous</span>' : "";
      const reopTag   = c.is_reopened ? ' <span class="badge danger" title="Reopened by student">🔄 Reopened</span>' : "";
      return `
      <tr class="status-row-${escapeHtml(c.status.replace(' ',''))}">
        <td><code style="font-size:.78rem">${escapeHtml(c.complaint_id)}</code></td>
        <td>${safeTitle}${anonTag}${reopTag}</td>
        <td><span class="badge neutral">${escapeHtml(c.category)}</span></td>
        <td>${priorityDot(escapeHtml(c.priority))}</td>
        <td>${statusBadge(escapeHtml(c.status))}</td>
        <td>${c.assigned_to ? escapeHtml(c.assigned_to) : '<span class="text-muted">—</span>'}</td>
        <td>${slaTag(c)}</td>
        <td>${fmtDate(c.created_at)}</td>
        <td>
          <button class="btn-view" onclick="openStudentComplaintModal('${escapeHtml(c.complaint_id)}')">👁 View</button>
          ${c.status === "Resolved" && !c.rating ? `<button class="btn-rate" onclick="openRating('${escapeHtml(c.complaint_id)}')">★ Rate</button>` : ""}
          ${c.rating ? `<span class="text-muted" style="font-size:.78rem">★ ${c.rating}/5</span>` : ""}
        </td>
      </tr>`;
    }).join("");
  } catch (err) { showToast("Failed to load complaints", "error"); }
}

async function openStudentComplaintModal(complaintId) {
  const c = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}`);
  if (!c) return;

  document.getElementById("studentModalTitle").textContent = c.complaint_id;
  const remarks = c.resolution_remarks || c.admin_remarks;

  // Detail grid (never renders internal_notes)
  document.getElementById("studentComplaintDetail").innerHTML = `
    <div class="detail-row"><span class="detail-label">ID</span><span class="detail-value">${escapeHtml(c.complaint_id)}</span></div>
    <div class="detail-row"><span class="detail-label">Status</span><span class="detail-value">${statusBadge(escapeHtml(c.status))}</span></div>
    <div class="detail-row"><span class="detail-label">Category</span><span class="detail-value">${escapeHtml(c.category)}</span></div>
    <div class="detail-row"><span class="detail-label">Priority</span><span class="detail-value">${priorityBadge(escapeHtml(c.priority))}</span></div>
    <div class="detail-row"><span class="detail-label">Privacy</span><span class="detail-value">${c.is_anonymous ? "🔒 Anonymous (Identity hidden from authorities)" : "Standard"}</span></div>
    <div class="detail-row"><span class="detail-label">Department</span><span class="detail-value">${escapeHtml(c.assigned_department || "—")}</span></div>
    <div class="detail-row"><span class="detail-label">Assigned To</span><span class="detail-value">${escapeHtml(c.assigned_to || "—")}</span></div>
    <div class="detail-row"><span class="detail-label">Submitted</span><span class="detail-value">${fmtDate(c.created_at)}</span></div>
    <div class="detail-row full"><span class="detail-label">Title</span><span class="detail-value">${escapeHtml(c.title)}</span></div>
    <div class="detail-row full"><span class="detail-label">Description</span><span class="detail-value">${escapeHtml(c.description)}</span></div>
    ${remarks ? `<div class="detail-row full"><span class="detail-label">Authority Resolution Remarks</span><span class="detail-value">${escapeHtml(remarks)}</span></div>` : ""}
    ${c.reopen_reason ? `<div class="detail-row full"><span class="detail-label">Reopen Reason (Count: ${c.reopen_count || 1})</span><span class="detail-value">${escapeHtml(c.reopen_reason)}</span></div>` : ""}
    ${c.resolved_at ? `<div class="detail-row"><span class="detail-label">Resolved</span><span class="detail-value">${fmtDate(c.resolved_at)}</span></div>` : ""}
    ${c.resolution_time_hours !== null && c.resolution_time_hours !== undefined ? `<div class="detail-row"><span class="detail-label">Resolution Time</span><span class="detail-value">${fmtDurationHours(c.resolution_time_hours)}</span></div>` : ""}
  `;

  // SLA
  const slaBox = document.getElementById("slaCountdown");
  if (c.sla_deadline) {
    const diff = new Date(c.sla_deadline) - new Date();
    const days = Math.ceil(diff / 86400000);
    const breached = c.sla_breached || days < 0;
    slaBox.className = `sla-box ${breached ? "breached" : "ok"}`;
    slaBox.innerHTML = `<span class="sla-label">⏱ SLA Deadline:</span> <span class="sla-countdown">${breached ? "Breached" : `${days} day(s) remaining`}</span> <span class="text-muted">(${fmtDate(c.sla_deadline)})</span>`;
    slaBox.hidden = false;
  } else { slaBox.hidden = true; }

  // Timeline
  const timeline = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/timeline`) || c.timeline || [];
  renderTimeline("studentTimeline", timeline);

  // Comments
  const comments = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/comments`) || c.comments || [];
  renderComments("studentComments", comments);
  document.getElementById("studentCommentText").value = "";
  window._studentModalComplaintId = complaintId;

  // Rating section
  const ratingSection = document.getElementById("ratingSection");
  if (c.status === "Resolved" && !c.rating) {
    ratingSection.classList.remove("hidden");
    currentRatingComplaintId = complaintId;
    currentRating = 0;
    document.querySelectorAll(".star").forEach(s => s.classList.remove("active"));
  } else {
    ratingSection.classList.add("hidden");
  }

  // Reopen section (only when Resolved)
  const reopenSection = document.getElementById("reopenSection");
  if (reopenSection) {
    if (c.status === "Resolved") {
      reopenSection.classList.remove("hidden");
      const reasonEl = document.getElementById("reopenReasonText");
      if (reasonEl) reasonEl.value = "";
    } else {
      reopenSection.classList.add("hidden");
    }
  }

  document.getElementById("studentComplaintModal").classList.remove("hidden");
}

async function submitReopenComplaint() {
  const id = window._studentModalComplaintId;
  const reason = (document.getElementById("reopenReasonText")?.value || "").trim();
  if (reason.length < 5) {
    showToast("Please provide a reason (at least 5 characters) to reopen", "warning");
    return;
  }
  try {
    await apiRequest(`${API.complaints}${encodeURIComponent(id)}/reopen`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
    showToast("Complaint reopened for further review", "success");
    closeStudentModal();
    loadStudentComplaints();
  } catch (e) { showToast(e.message, "error"); }
}

function closeStudentModal() { document.getElementById("studentComplaintModal").classList.add("hidden"); }

function openRating(complaintId) {
  openStudentComplaintModal(complaintId);
}

async function submitRating() {
  if (!currentRating) { showToast("Please select a star rating", "warning"); return; }
  const feedback = document.getElementById("ratingFeedback")?.value || "";
  try {
    await apiRequest(`${API.complaints}${currentRatingComplaintId}/rate`, {
      method: "POST",
      body: JSON.stringify({ rating: currentRating, rating_feedback: feedback }),
    });
    showToast("✅ Rating submitted! Thank you.", "success");
    document.getElementById("ratingSection").classList.add("hidden");
    loadStudentComplaints();
  } catch (e) { showToast(e.message, "error"); }
}

async function submitStudentComment() {
  const text = document.getElementById("studentCommentText").value.trim();
  if (!text) return;
  const id = window._studentModalComplaintId;
  try {
    await apiRequest(`${API.complaints}${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ comment_text: text, is_internal: false }),
    });
    showToast("Comment posted");
    document.getElementById("studentCommentText").value = "";
    const comments = await apiRequest(`${API.complaints}${id}/comments`) || [];
    renderComments("studentComments", comments);
  } catch (e) { showToast(e.message, "error"); }
}

// Timeline & Comment Renderers
function renderTimeline(containerId, timeline) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!timeline.length) { el.innerHTML = '<p class="text-muted">No timeline entries yet.</p>'; return; }
  el.innerHTML = timeline.map(t => `
    <div class="timeline-item ${escapeHtml((t.event || "").replace(" ", "-"))}">
      <div class="timeline-event">${escapeHtml(t.event)}</div>
      ${t.description ? `<div class="timeline-desc">${escapeHtml(t.description)}</div>` : ""}
      <div class="timeline-meta">By ${escapeHtml(t.performed_by || "System")} · ${timeAgo(t.created_at)}</div>
    </div>`).join("");
}

function renderComments(containerId, comments) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (!comments.length) { el.innerHTML = '<p class="text-muted">No comments yet.</p>'; return; }
  el.innerHTML = comments.map(c => `
    <div class="comment-item ${c.is_internal ? "internal" : ""}">
      <span class="comment-author">${escapeHtml(c.author_name)}</span>
      <span class="comment-role">${escapeHtml(c.author_role)}${c.is_internal ? " · 🔒 Internal" : ""}</span>
      <div class="comment-text">${escapeHtml(c.comment_text)}</div>
      <div class="comment-time">${timeAgo(c.created_at)}</div>
    </div>`).join("");
}

/* ══════════════════════════════════════════════════════════════
   ADMIN DASHBOARD
══════════════════════════════════════════════════════════════ */
let allComplaints = [];
let chartInstances = {};

async function initAdminDashboard() {
  const token = getToken();
  const user = getUser();
  if (!token || !user || !["admin","super_admin"].includes(user.type)) { logout("admin-login.html"); return; }

  try {
    const me = await apiRequest(API.me);
    if (!me || (me.role || me.type) !== "admin") {
      logout("admin-login.html");
      return;
    }
    setSession(token, { ...user, ...me, type: "admin", role: "admin" });
  } catch {
    logout("admin-login.html");
    return;
  }

  document.getElementById("adminLogout")?.addEventListener("click", () => logout("admin-login.html"));
  document.getElementById("refreshAdminComplaints")?.addEventListener("click", loadAdminComplaints);
  document.getElementById("exportCsv")?.addEventListener("click", () => downloadWithAuth(API.exportCsv, "grievease_complaints.csv"));
  document.getElementById("backupDb")?.addEventListener("click", () => downloadWithAuth(API.backup, "grievease_backup.json"));
  document.getElementById("clearAllComplaints")?.addEventListener("click", clearAll);
  document.getElementById("loadSampleData")?.addEventListener("click", loadSampleData);
  document.getElementById("runEscalation")?.addEventListener("click", runEscalation);

  // Sidebar nav
  document.querySelectorAll(".nav-link[data-section]").forEach(link => {
    link.addEventListener("click", (e) => {
      e.preventDefault();
      document.querySelectorAll(".nav-link").forEach(l => l.classList.remove("active"));
      link.classList.add("active");
      document.getElementById(link.dataset.section)?.scrollIntoView({ behavior: "smooth" });
    });
  });

  loadAdminComplaints();
  loadAnalytics();
  loadUsersTable();
  loadStaffTable();
  loadDepartments();
  loadAuditLog();
  loadNotifCount();
  setInterval(loadNotifCount, 30000);
}

function downloadAnalyticsJson() {
  downloadWithAuth(API.exportAnalyticsJson, "grievease_analytics.json");
}

async function loadAdminComplaints() {
  try {
    allComplaints = await apiRequest(API.complaints) || [];
    const stats = await apiRequest(API.stats);
    if (stats) {
      document.getElementById("totalComplaintsAdmin").textContent     = stats.total;
      document.getElementById("pendingComplaintsAdmin").textContent   = stats.pending;
      document.getElementById("inProgressComplaintsAdmin").textContent= stats.in_progress;
      document.getElementById("resolvedComplaintsAdmin").textContent  = stats.resolved;
      const reopEl = document.getElementById("reopenedComplaintsAdmin");
      if (reopEl) reopEl.textContent = stats.reopened || 0;
      const overEl = document.getElementById("overdueComplaintsAdmin");
      if (overEl) overEl.textContent = stats.overdue || 0;
      document.getElementById("escalatedComplaintsAdmin").textContent = stats.escalated || 0;
      document.getElementById("closedComplaintsAdmin").textContent    = stats.closed || 0;
    }
    renderAdminTable(allComplaints);
  } catch (e) { showToast("Failed to load complaints", "error"); }
}

function renderAdminTable(complaints) {
  const tbody = document.querySelector("#adminComplaintsTable tbody");
  if (!tbody) return;
  if (!complaints.length) {
    tbody.innerHTML = '<tr><td colspan="11" class="empty">No complaints found.</td></tr>';
    return;
  }
  tbody.innerHTML = complaints.map(c => `
    <tr class="status-row-${escapeHtml(c.status.replace(' ',''))}">
      <td><input type="checkbox" class="complaint-cb" value="${escapeHtml(c.complaint_id)}" onchange="updateBulkBar()"/></td>
      <td><code style="font-size:.75rem">${escapeHtml(c.complaint_id)}</code></td>
      <td>
        <div style="font-weight:600;font-size:.85rem">${escapeHtml(c.student_name)}</div>
        <div style="font-size:.75rem;color:var(--text3)">${escapeHtml(c.student_email)}</div>
      </td>
      <td style="max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(c.title)}">
        ${escapeHtml(c.title)}
        ${c.potential_duplicate_count > 0 ? `<span class="badge warning" style="margin-left:4px;">🔍 ${c.potential_duplicate_count} dup</span>` : ""}
        ${c.merged_into_id ? `<span class="badge neutral" style="margin-left:4px;">Merged</span>` : ""}
      </td>
      <td><span class="badge neutral">${escapeHtml(c.category)}</span></td>
      <td>${priorityBadge(escapeHtml(c.priority))}</td>
      <td>${statusBadge(escapeHtml(c.status))}</td>
      <td>${c.assigned_to ? `<span style="font-size:.8rem">${escapeHtml(c.assigned_to)}</span>` : '<span class="text-muted">—</span>'}</td>
      <td>${slaTag(c)}</td>
      <td>${fmtDate(c.created_at)}</td>
      <td>
        <button class="btn ghost small" onclick="openAdminComplaintModal('${escapeHtml(c.complaint_id)}')">View</button>
      </td>
    </tr>`).join("");
}

function filterComplaints() {
  const statusF   = document.getElementById("filterStatus")?.value;
  const categoryF = document.getElementById("filterCategory")?.value;
  const priorityF = document.getElementById("filterPriority")?.value;
  const searchF   = document.getElementById("filterSearch")?.value.toLowerCase();

  let filtered = allComplaints;
  if (statusF)   filtered = filtered.filter(c => c.status === statusF);
  if (categoryF) filtered = filtered.filter(c => c.category === categoryF);
  if (priorityF) filtered = filtered.filter(c => c.priority === priorityF);
  if (searchF)   filtered = filtered.filter(c =>
    c.complaint_id.toLowerCase().includes(searchF) ||
    c.student_name.toLowerCase().includes(searchF) ||
    c.title.toLowerCase().includes(searchF) ||
    c.admission_number.toLowerCase().includes(searchF)
  );
  renderAdminTable(filtered);
}

function clearFilters() {
  ["filterStatus","filterCategory","filterPriority","filterSearch"].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.value = "";
  });
  renderAdminTable(allComplaints);
}

// Bulk
function toggleSelectAll(cb) {
  document.querySelectorAll(".complaint-cb").forEach(c => c.checked = cb.checked);
  updateBulkBar();
}
function updateBulkBar() {
  const checked = document.querySelectorAll(".complaint-cb:checked");
  const bar = document.getElementById("bulkBar");
  if (!bar) return;
  if (checked.length > 0) {
    bar.classList.remove("hidden");
    document.getElementById("bulkCount").textContent = `${checked.length} selected`;
  } else {
    bar.classList.add("hidden");
  }
}
function clearSelection() {
  document.querySelectorAll(".complaint-cb").forEach(c => c.checked = false);
  const all = document.getElementById("selectAll");
  if (all) all.checked = false;
  const bar = document.getElementById("bulkBar");
  if (bar) bar.classList.add("hidden");
}
async function doBulkUpdate() {
  const ids    = [...document.querySelectorAll(".complaint-cb:checked")].map(c => c.value);
  const status = document.getElementById("bulkStatus").value;
  if (!ids.length || !status) { showToast("Select complaints and a status", "warning"); return; }
  try {
    const result = await apiRequest(API.bulkUpdate, {
      method: "POST",
      body: JSON.stringify({ complaint_ids: ids, new_status: status }),
    });
    showToast(`✅ ${result.updated} complaints updated to "${status}"`, "success");
    clearSelection();
    loadAdminComplaints();
    loadAnalytics();
  } catch (e) { showToast(e.message, "error"); }
}

// Admin Complaint Modal
async function openAdminComplaintModal(complaintId) {
  const c = await apiRequest(`${API.complaints}${complaintId}`);
  if (!c) return;

  document.getElementById("adminUpdateComplaintId").value = complaintId;
  document.getElementById("adminUpdateStatus").value   = c.status;
  document.getElementById("adminUpdatePriority").value = c.priority;
  document.getElementById("adminUpdateRemarks").value  = c.admin_remarks || "";
  document.getElementById("adminUpdateNotes").value    = c.internal_notes || "";

  document.getElementById("adminComplaintDetail").innerHTML = `
    <div class="detail-row"><span class="detail-label">ID</span><span class="detail-value">${escapeHtml(c.complaint_id)}</span></div>
    <div class="detail-row"><span class="detail-label">Status</span><span class="detail-value">${statusBadge(escapeHtml(c.status))}</span></div>
    <div class="detail-row"><span class="detail-label">Category</span><span class="detail-value">${escapeHtml(c.category)}</span></div>
    <div class="detail-row"><span class="detail-label">Priority</span><span class="detail-value">${priorityBadge(escapeHtml(c.priority))}</span></div>
    <div class="detail-row"><span class="detail-label">Student</span><span class="detail-value">${escapeHtml(c.student_name)} (${escapeHtml(c.admission_number)})</span></div>
    <div class="detail-row"><span class="detail-label">Email</span><span class="detail-value">${escapeHtml(c.student_email)}</span></div>
    <div class="detail-row full"><span class="detail-label">Title</span><span class="detail-value">${escapeHtml(c.title)}</span></div>
    <div class="detail-row full"><span class="detail-label">Description</span><span class="detail-value">${escapeHtml(c.description)}</span></div>
    <div class="detail-row"><span class="detail-label">Department</span><span class="detail-value">${escapeHtml(c.assigned_department || "—")}</span></div>
    <div class="detail-row"><span class="detail-label">SLA</span><span class="detail-value">${slaTag(c) || "No SLA"}</span></div>
    ${c.escalation_level ? `<div class="detail-row"><span class="detail-label">Escalation</span><span class="detail-value"><span class="badge danger">Level ${c.escalation_level}</span></span></div>` : ""}
    ${c.reopen_reason ? `<div class="detail-row full"><span class="detail-label">Reopen Reason (Count: ${c.reopen_count || 1})</span><span class="detail-value">${escapeHtml(c.reopen_reason)}</span></div>` : ""}
    ${c.rating ? `<div class="detail-row"><span class="detail-label">Student Rating</span><span class="detail-value">${"★".repeat(c.rating)}${"☆".repeat(5-c.rating)} ${c.rating}/5</span></div>` : ""}
    <div class="detail-row"><span class="detail-label">Submitted</span><span class="detail-value">${fmtDate(c.created_at)}</span></div>
    ${c.resolution_time_hours !== null && c.resolution_time_hours !== undefined ? `<div class="detail-row"><span class="detail-label">Resolution Time</span><span class="detail-value">${fmtDurationHours(c.resolution_time_hours)}</span></div>` : ""}
  `;

  const staffSel = document.getElementById("adminAssignStaff");
  if (staffSel) {
    staffSel.innerHTML = '<option value="">— Select authority —</option>';
    const staffList = await apiRequest(API.staff) || [];
    staffList.forEach(s => {
      const opt = document.createElement("option");
      opt.value = s.id;
      opt.textContent = `${s.name} [${s.role}] (${s.department || "All"})`;
      if (c.assigned_staff_id === s.id) opt.selected = true;
      staffSel.appendChild(opt);
    });
  }

  // Timeline & Comments
  const timeline = await apiRequest(`${API.complaints}${complaintId}/timeline`) || [];
  renderTimeline("adminTimeline", timeline);
  const comments = await apiRequest(`${API.complaints}${complaintId}/comments`) || [];
  renderComments("adminComments", comments);
  document.getElementById("adminCommentText").value = "";
  window._adminModalComplaintId = complaintId;

  loadDuplicateSuggestions(complaintId, "adminDuplicatesList", "adminDuplicatesSection", () => {
    closeAdminModal();
    loadAdminComplaints();
  });

  document.getElementById("adminComplaintModal").classList.remove("hidden");
}

function closeAdminModal() { document.getElementById("adminComplaintModal").classList.add("hidden"); }

async function submitAdminUpdate() {
  const id       = document.getElementById("adminUpdateComplaintId").value;
  const status   = document.getElementById("adminUpdateStatus").value;
  const priority = document.getElementById("adminUpdatePriority").value;
  const remarks  = document.getElementById("adminUpdateRemarks").value;
  const notes    = document.getElementById("adminUpdateNotes").value;
  const staffSel = document.getElementById("adminAssignStaff");
  const staffId  = staffSel ? parseInt(staffSel.value) || null : null;
  const staffName= staffSel ? staffSel.options[staffSel.selectedIndex]?.text.split(" (")[0] : null;

  try {
    await apiRequest(`${API.complaints}${id}`, {
      method: "PUT",
      body: JSON.stringify({
        status, priority, admin_remarks: remarks, internal_notes: notes,
        assigned_staff_id: staffId,
        assigned_to: staffId ? staffName : undefined,
      }),
    });
    showToast(`✅ Complaint ${id} updated`, "success");
    closeAdminModal();
    loadAdminComplaints();
    loadAnalytics();
  } catch (e) { showToast(e.message, "error"); }
}

async function submitAdminComment() {
  const text     = document.getElementById("adminCommentText").value.trim();
  const internal = document.getElementById("adminCommentInternal")?.checked;
  const id       = window._adminModalComplaintId;
  if (!text) return;
  try {
    await apiRequest(`${API.complaints}${id}/comments`, {
      method: "POST",
      body: JSON.stringify({ comment_text: text, is_internal: !!internal }),
    });
    showToast("Comment posted");
    document.getElementById("adminCommentText").value = "";
    const comments = await apiRequest(`${API.complaints}${id}/comments`) || [];
    renderComments("adminComments", comments);
  } catch (e) { showToast(e.message, "error"); }
}

// Analytics
async function loadAnalytics() {
  try {
    const data = await apiRequest(API.analytics);
    if (!data) return;

    // KPI row
    const kpiEl = document.getElementById("analyticsKpis");
    if (kpiEl) {
      const avgTimeTxt = fmtDurationHours(data.avg_resolution_hours);
      kpiEl.innerHTML = `
        <div class="kpi-card"><div class="kpi-value">${data.resolution_percentage ?? data.resolution_rate}%</div><div class="kpi-label">Resolution Rate</div></div>
        <div class="kpi-card"><div class="kpi-value">${avgTimeTxt}</div><div class="kpi-label">Avg Resolution Time</div></div>
        <div class="kpi-card"><div class="kpi-value">${data.avg_rating || "N/A"}</div><div class="kpi-label">Avg Student Rating</div></div>
        <div class="kpi-card"><div class="kpi-value">${data.overdue ?? 0}</div><div class="kpi-label">Overdue</div></div>
        <div class="kpi-card"><div class="kpi-value">${data.reopened ?? 0}</div><div class="kpi-label">Reopened</div></div>
        <div class="kpi-card"><div class="kpi-value">${data.sla_breached}</div><div class="kpi-label">SLA Breached</div></div>
        <div class="kpi-card"><div class="kpi-value">${data.escalated}</div><div class="kpi-label">Escalated</div></div>
      `;
    }

    renderChart("categoryChart", "doughnut",
      data.by_category.map(d => d.category),
      data.by_category.map(d => d.count),
      "Complaints by Category"
    );
    renderChart("statusChart", "pie",
      data.by_status.map(d => d.status),
      data.by_status.map(d => d.count),
      "Complaints by Status"
    );
    renderChart("priorityChart", "bar",
      data.by_priority.map(d => d.priority),
      data.by_priority.map(d => d.count),
      "Complaints by Priority"
    );
    renderChart("monthlyChart", "line",
      data.monthly_trend.map(d => d.month),
      data.monthly_trend.map(d => d.count),
      "Submitted", {
        datasets2: [{
          label: "Resolved",
          data: data.monthly_trend.map(d => d.resolved ?? 0),
          backgroundColor: "rgba(22,163,74,.12)",
          borderColor: "#16a34a",
          borderWidth: 2,
          fill: false,
          tension: .4,
        }]
      }
    );
    if (data.department_performance?.length) {
      renderChart("deptChart", "bar",
        data.department_performance.map(d => d.department),
        data.department_performance.map(d => d.total),
        "Dept Total", {
          datasets2: [{ label: "Resolved", data: data.department_performance.map(d => d.resolved), backgroundColor: "rgba(22,163,74,.7)" }]
        }
      );
      const deptTbody = document.querySelector("#adminDeptPerfTable tbody");
      if (deptTbody) {
        deptTbody.innerHTML = data.department_performance.map(d => `
          <tr>
            <td><strong>${escapeHtml(d.department)}</strong></td>
            <td>${d.total}</td>
            <td>${d.pending ?? 0}</td>
            <td>${d.in_progress ?? 0}</td>
            <td>${d.resolved}</td>
            <td>${d.reopened ?? 0}</td>
            <td>${d.overdue ?? 0}</td>
            <td><span class="badge ${d.resolution_rate >= 70 ? "success" : d.resolution_rate >= 40 ? "warning" : "neutral"}">${d.resolution_rate}%</span></td>
            <td>${fmtDurationHours(d.avg_resolution_hours)}</td>
          </tr>`).join("");
      }
    }
    if (data.staff_performance?.length) {
      renderChart("staffPerfChart", "bar",
        data.staff_performance.map(d => d.staff),
        data.staff_performance.map(d => d.total),
        "Staff Total"
      );
    }
  } catch (e) { console.error("Analytics:", e); }
}


function renderChart(canvasId, type, labels, data, label, extra = {}) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  if (chartInstances[canvasId]) { chartInstances[canvasId].destroy(); }
  const bgColors = type === "line" ? "rgba(37,99,235,.15)" : type === "bar" ? COLORS_ALPHA : COLORS;
  const bdColors = type === "line" ? "#2563eb" : COLORS;
  const datasets = [{
    label, data,
    backgroundColor: bgColors,
    borderColor: bdColors,
    borderWidth: type === "bar" ? 0 : 2,
    borderRadius: type === "bar" ? 4 : 0,
    fill: type === "line", tension: .4,
    ...(extra.dataset1 || {})
  }];
  if (extra.datasets2) datasets.push(...extra.datasets2);
  chartInstances[canvasId] = new Chart(canvas, {
    type,
    data: { labels, datasets },
    options: {
      responsive: true, maintainAspectRatio: true,
      plugins: { legend: { position: "bottom", labels: { font: { size: 11 } } } },
      scales: ["bar","line"].includes(type) ? { y: { beginAtZero: true, ticks: { stepSize: 1 } } } : undefined,
    }
  });
}

// User Management (Admin)
async function loadUsersTable() {
  const tbody = document.querySelector("#usersTable tbody");
  if (!tbody) return;
  const roleFilter = document.getElementById("filterUserRole")?.value || "";
  const url = roleFilter ? `${API.adminUsers}?role=${encodeURIComponent(roleFilter)}` : API.adminUsers;
  try {
    const users = await apiRequest(url) || [];
    if (!users.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="empty">No users found.</td></tr>';
      return;
    }
    tbody.innerHTML = users.map(u => {
      const deptOrAdmn = u.role === "student" ? (u.admission_number || "—") : (u.department || "All Departments");
      const setupCol = u.role === "student"
        ? (u.password_setup_required ? '<span class="badge warning">Setup Pending</span>' : '<span class="badge success">Set</span>')
        : '<span class="text-muted">—</span>';
      const toggleBtn = u.role !== "admin"
        ? `<button class="btn ghost small" onclick="toggleUserStatus(${u.id}, ${!u.is_active})">${u.is_active ? "Deactivate" : "Activate"}</button>`
        : "";
      const tokenBtn = u.role === "student" && u.is_active
        ? `<button class="btn secondary small" onclick="issueSetupToken(${u.id})">🔑 Setup Token</button>`
        : "";
      return `
      <tr>
        <td>${u.id}</td>
        <td><strong>${escapeHtml(u.name)}</strong></td>
        <td>${escapeHtml(u.email)}</td>
        <td><span class="badge info">${escapeHtml(u.role)}</span></td>
        <td>${escapeHtml(deptOrAdmn)}</td>
        <td>${setupCol}</td>
        <td>${u.is_active ? '<span class="badge success">Active</span>' : '<span class="badge neutral">Inactive</span>'}</td>
        <td style="display:flex;gap:6px;flex-wrap:wrap;">${tokenBtn}${toggleBtn}</td>
      </tr>`;
    }).join("");
  } catch {
    tbody.innerHTML = '<tr><td colspan="8" class="empty">Failed to load users.</td></tr>';
  }
}

async function toggleUserStatus(userId, activate) {
  const action = activate ? "activate" : "deactivate";
  if (!confirm(`Are you sure you want to ${action} user #${userId}?`)) return;
  try {
    await apiRequest(API.adminUserStatus(userId), {
      method: "PATCH",
      body: JSON.stringify({ is_active: !!activate }),
    });
    showToast(`User #${userId} ${activate ? "activated" : "deactivated"}`, "success");
    loadUsersTable();
    loadStaffTable();
  } catch (e) { showToast(e.message, "error"); }
}

async function issueSetupToken(userId) {
  try {
    const res = await apiRequest(API.issueSetupToken(userId), {
      method: "POST",
      body: JSON.stringify({ expires_hours: 24 }),
    });
    if (!res || !res.setup_token) return;
    const infoEl = document.getElementById("setupTokenStudentInfo");
    const valEl  = document.getElementById("issuedSetupTokenValue");
    if (infoEl) {
      infoEl.textContent = `Student: ${res.email} (${res.admission_number || "N/A"}) — Expires: ${fmtDate(res.expires_at)}`;
    }
    if (valEl) valEl.value = res.setup_token;
    document.getElementById("setupTokenModal")?.classList.remove("hidden");
  } catch (e) { showToast(e.message, "error"); }
}

function closeSetupTokenModal() {
  const valEl = document.getElementById("issuedSetupTokenValue");
  const infoEl = document.getElementById("setupTokenStudentInfo");
  if (valEl) valEl.value = "";
  if (infoEl) infoEl.textContent = "";
  document.getElementById("setupTokenModal")?.classList.add("hidden");
}

function copyIssuedSetupToken() {
  const valEl = document.getElementById("issuedSetupTokenValue");
  if (!valEl || !valEl.value) return;
  navigator.clipboard?.writeText(valEl.value).then(
    () => showToast("Setup token copied", "success"),
    () => { valEl.select(); showToast("Select and copy the token manually", "info"); }
  );
}

// Staff / Authority Management
async function loadStaffTable() {
  const tbody = document.querySelector("#staffTable tbody");
  if (!tbody) return;
  try {
    const staff = await apiRequest(API.staff + "?active_only=false") || [];
    if (!staff.length) { tbody.innerHTML = '<tr><td colspan="8" class="empty">No authorities yet.</td></tr>'; return; }
    tbody.innerHTML = staff.map(s => `
      <tr>
        <td>${s.id}</td>
        <td><strong>${escapeHtml(s.name)}</strong> <span class="badge info">${escapeHtml(s.role)}</span></td>
        <td>${escapeHtml(s.email)}</td>
        <td><span class="badge neutral">${escapeHtml(s.department || "All Departments")}</span></td>
        <td>${escapeHtml(s.designation || "—")}</td>
        <td>${escapeHtml(s.phone || "—")}</td>
        <td>${s.is_active ? '<span class="badge success">Active</span>' : '<span class="badge neutral">Inactive</span>'}</td>
        <td>
          ${s.is_active
            ? `<button class="btn-danger-sm" onclick="toggleUserStatus(${s.id}, false)">Deactivate</button>`
            : `<button class="btn ghost small" onclick="toggleUserStatus(${s.id}, true)">Activate</button>`}
        </td>
      </tr>`).join("");
  } catch (e) { tbody.innerHTML = '<tr><td colspan="8" class="empty">Failed to load authorities.</td></tr>'; }
}

function openAddStaffModal()  { toggleAddStaffDepartment(); document.getElementById("addStaffModal").classList.remove("hidden"); }
function closeAddStaffModal() { document.getElementById("addStaffModal").classList.add("hidden"); }

function toggleAddStaffDepartment() {
  const role = document.getElementById("newStaffRole")?.value || "authority";
  const wrap = document.getElementById("newStaffDeptWrap");
  if (wrap) wrap.style.display = role === "principal" ? "none" : "";
}

async function submitAddStaff() {
  const name        = document.getElementById("newStaffName").value.trim();
  const email       = document.getElementById("newStaffEmail").value.trim();
  const password    = document.getElementById("newStaffPassword").value;
  const role        = document.getElementById("newStaffRole")?.value || "authority";
  const department  = role === "principal" ? null : document.getElementById("newStaffDepartment").value;
  const designation = document.getElementById("newStaffDesignation").value;
  const phone       = document.getElementById("newStaffPhone").value;
  if (!name || !email || !password || (role !== "principal" && !department)) {
    showToast("Please fill in all required fields", "warning");
    return;
  }
  try {
    await apiRequest(API.staff, {
      method: "POST",
      body: JSON.stringify({ name, email, password, role, department, designation, phone }),
    });
    showToast("✅ Account added successfully", "success");
    closeAddStaffModal();
    loadStaffTable();
    loadUsersTable();
  } catch (e) { showToast(e.message, "error"); }
}

async function deactivateStaff(id, name) {
  if (!confirm(`Deactivate authority member: ${name}?`)) return;
  try {
    await apiRequest(`${API.staff}${id}`, { method: "DELETE" });
    showToast(`${name} deactivated`, "success");
    loadStaffTable();
    loadUsersTable();
  } catch (e) { showToast(e.message, "error"); }
}

// Departments
function openAddDeptModal()  { document.getElementById("addDeptModal")?.classList.remove("hidden"); }
function closeAddDeptModal() { document.getElementById("addDeptModal")?.classList.add("hidden"); }

async function submitAddDept() {
  const name = document.getElementById("newDeptName")?.value.trim();
  const code = document.getElementById("newDeptCode")?.value.trim().toUpperCase();
  const handles_category = document.getElementById("newDeptCategory")?.value.trim();
  const head_name = document.getElementById("newDeptHeadName")?.value.trim() || null;
  const deadline_hours = parseInt(document.getElementById("newDeptDeadlineHours")?.value || "72", 10);
  if (!name || !code || !handles_category) { showToast("Name, code, and category are required", "warning"); return; }
  try {
    await apiRequest(API.departments, {
      method: "POST",
      body: JSON.stringify({ name, code, handles_category, head_name, deadline_hours }),
    });
    showToast("Department created", "success");
    closeAddDeptModal();
    loadDepartments();
  } catch (e) { showToast(e.message, "error"); }
}

async function loadDepartments() {
  const grid = document.getElementById("deptGrid");
  if (!grid) return;
  try {
    const depts = await apiRequest(API.departments) || [];
    if (!depts.length) { grid.innerHTML = '<p class="empty">No departments loaded.</p>'; return; }
    grid.innerHTML = depts.map(d => `
      <div class="dept-card">
        <div class="dept-name">${escapeHtml(d.name)} <small style="color:var(--text3)">(${escapeHtml(d.code)})</small></div>
        <div class="dept-category">Category: ${escapeHtml(d.handles_category || "—")} · SLA: ${d.deadline_hours || 72}h</div>
        <div class="dept-head">👤 ${escapeHtml(d.head_name || "No head assigned")}</div>
        ${d.head_email ? `<div style="font-size:.78rem;color:var(--text3)">${escapeHtml(d.head_email)}</div>` : ""}
        <div style="margin-top:.5rem">${d.is_active ? '<span class="badge success">Active</span>' : '<span class="badge neutral">Inactive</span>'}</div>
      </div>`).join("");
  } catch { grid.innerHTML = '<p class="empty">Failed to load departments.</p>'; }
}

// Audit Log
async function loadAuditLog() {
  const tbody = document.querySelector("#auditTable tbody");
  if (!tbody) return;
  try {
    const logs = await apiRequest(API.auditLogs) || [];
    if (!logs.length) { tbody.innerHTML = '<tr><td colspan="6" class="empty">No audit entries yet.</td></tr>'; return; }
    tbody.innerHTML = logs.map(l => `
      <tr>
        <td style="white-space:nowrap;font-size:.78rem">${fmtDate(l.created_at)}</td>
        <td><span class="badge neutral">${escapeHtml(l.action)}</span></td>
        <td>${escapeHtml(l.performed_by)}</td>
        <td><span class="badge info">${escapeHtml(l.performed_by_role)}</span></td>
        <td>${escapeHtml(l.target_type ? `${l.target_type}: ${l.target_id}` : "—")}</td>
        <td style="font-size:.78rem;max-width:200px;overflow:hidden;text-overflow:ellipsis">${escapeHtml(l.details || "—")}</td>
      </tr>`).join("");
  } catch { tbody.innerHTML = '<tr><td colspan="6" class="empty">Failed to load audit log.</td></tr>'; }
}

// Escalation
async function runEscalation() {
  const btn = document.getElementById("runEscalation");
  if (btn) { btn.disabled = true; btn.textContent = "Running…"; }
  try {
    const result = await apiRequest(API.escalation, { method: "POST" });
    showToast(`✅ Escalation complete: ${result.total_escalated} complaints escalated`, "success");
    loadAdminComplaints();
    loadAnalytics();
  } catch (e) { showToast(e.message, "error"); }
  finally { if (btn) { btn.disabled = false; btn.textContent = "⚡ Run Escalation"; } }
}

// Clear All
async function clearAll() {
  if (!confirm("Delete ALL complaints? This cannot be undone.")) return;
  try {
    await apiRequest(API.clearAll, { method: "DELETE" });
    showToast("All complaints deleted", "success");
    loadAdminComplaints();
    loadAnalytics();
  } catch (e) { showToast(e.message, "error"); }
}

// Sample Data
async function loadSampleData() {
  const SAMPLES = [
    { name: "Aarav Sharma",   email: "aarav@test.com",   admn: "2024CS001", title: "Marks not updated in portal",          desc: "My semester 4 marks are not showing in the ERP portal even after 2 weeks of result declaration.",    category: "Academic",       priority: "High"   },
    { name: "Priya Singh",    email: "priya@test.com",   admn: "2024EC002", title: "Hostel mess food quality very poor",   desc: "The mess food quality has been very bad for the past 2 weeks. Unhygienic and undercooked items.",        category: "Hostel",         priority: "High"   },
    { name: "Rahul Verma",    email: "rahul@test.com",   admn: "2024ME003", title: "College bus always late by 45 min",   desc: "Bus route 3 from Sector 12 is always 30-45 minutes late every morning causing us to miss first class.",  category: "Transport",      priority: "Medium" },
    { name: "Sneha Patel",    email: "sneha@test.com",   admn: "2024CS004", title: "Unable to login to student portal",   desc: "Getting invalid credentials error on ERP portal. Password reset link not working via email.",            category: "IT Support",     priority: "High"   },
    { name: "Arjun Kumar",    email: "arjun@test.com",   admn: "2024CE005", title: "Classroom projector not working",     desc: "The projector in Room 205 block B has been broken for 3 weeks. Teachers unable to teach properly.",      category: "Infrastructure", priority: "Medium" },
    { name: "Kavya Nair",     email: "kavya@test.com",   admn: "2024IT006", title: "Fee receipt not generated",          desc: "I paid my semester fee on 15th Jan but no receipt was generated. Showing pending in portal.",           category: "Fees",           priority: "High"   },
    { name: "Rohan Gupta",    email: "rohan@test.com",   admn: "2024CS007", title: "Re-evaluation result not updated",   desc: "Applied for re-evaluation in December. Result still not updated after 6 weeks.",                       category: "Examination",    priority: "High"   },
    { name: "Ananya Joshi",   email: "ananya@test.com",  admn: "2024EC008", title: "Reference books not available",      desc: "Required reference books for 5th semester not available in library. Request to procure urgently.",     category: "Library",        priority: "Low"    },
    { name: "Vikram Yadav",   email: "vikram@test.com",  admn: "2024ME009", title: "Lost laptop in campus",             desc: "My laptop was stolen from the mechanical engineering lab. Need CCTV footage review urgently.",           category: "Security",       priority: "Critical"},
    { name: "Pooja Sharma",   email: "pooja@test.com",   admn: "2024CS010", title: "Bonafide certificate pending 3 wks",desc: "Applied for bonafide certificate 3 weeks ago for bank loan. Still not issued from admin office.",      category: "Administration", priority: "Medium" },
  ];

  let success = 0;
  for (const s of SAMPLES) {
    try {
      await apiRequest(API.complaintsJson, {
        method: "POST",
        body: JSON.stringify({
          student_name: s.name, student_email: s.email, admission_number: s.admn,
          title: s.title, description: s.desc, category: s.category, priority: s.priority,
        }),
      });
      success++;
    } catch {}
  }
  showToast(`✅ ${success} sample complaints loaded`, "success");
  loadAdminComplaints();
  loadAnalytics();
}

/* ══════════════════════════════════════════════════════════════
   AUTHORITY / HOD / PRINCIPAL DASHBOARD
══════════════════════════════════════════════════════════════ */
let authorityComplaintsCache = [];
let authorityCurrentRole = "authority";

async function initStaffDashboard() {
  const token = getToken();
  const user = getUser();
  const allowedRoles = ["staff", "authority", "hod", "principal"];
  if (!token || !user || !allowedRoles.includes(user.role || user.type)) {
    logout("staff-login.html");
    return;
  }

  try {
    const me = await apiRequest(API.me);
    const role = me ? (me.role || me.type) : "";
    if (!me || !["authority", "hod", "principal"].includes(role)) {
      logout("staff-login.html");
      return;
    }
    authorityCurrentRole = role;
    setSession(token, { ...user, ...me, type: role, role });

    const roleTitles = {
      authority: "Department Authority",
      hod: "Head of Department (HOD)",
      principal: "Campus Principal",
    };
    document.getElementById("staffWelcome").textContent = `Welcome, ${me.name}`;
    document.getElementById("staffNameSidebar").textContent = me.name;
    document.getElementById("staffDeptSidebar").textContent = me.department || "All Departments";
    document.getElementById("staffDeptHeader").textContent = me.department ? `Department: ${me.department}` : "All Escalated Campus Complaints";
    const badgeEl = document.getElementById("staffRoleBadge");
    if (badgeEl) badgeEl.textContent = roleTitles[role] || role;
    const labelEl = document.getElementById("staffPortalLabel");
    if (labelEl) labelEl.textContent = roleTitles[role] || "Authority Portal";

    const scopeSel = document.getElementById("staffFilterScope");
    if (role === "principal") {
      document.getElementById("staffQueueTitle").textContent = "Escalated Complaints Queue";
      document.getElementById("staffQueueSub").textContent = "Monitor escalated complaints while viewing university-wide statistics.";
      document.getElementById("staffTotalLabel").textContent = "University Total";
      if (scopeSel) scopeSel.classList.add("hidden");
    } else if (role === "hod") {
      document.getElementById("staffQueueTitle").textContent = "Department Grievance Queue (HOD)";
      document.getElementById("staffQueueSub").textContent = "Monitor department statistics, assign authorities, and manage escalations.";
      document.getElementById("staffTotalLabel").textContent = "Department Total";
      if (scopeSel) scopeSel.classList.add("hidden");
    } else {
      document.getElementById("staffQueueTitle").textContent = "Assigned & Department Complaints";
      document.getElementById("staffQueueSub").textContent = "Track complaints assigned to you, update status, and resolve with remarks.";
      document.getElementById("staffTotalLabel").textContent = "Assigned to Me";
      if (scopeSel) {
        scopeSel.classList.remove("hidden");
        scopeSel.value = "assigned";
      }
    }

    const escBtn = document.getElementById("authorityRunEscalation");
    if (escBtn) {
      if (["hod", "principal"].includes(role)) escBtn.classList.remove("hidden");
      else escBtn.classList.add("hidden");
    }
  } catch {
    logout("staff-login.html");
    return;
  }

  document.getElementById("staffLogout")?.addEventListener("click", () => logout("staff-login.html"));
  document.getElementById("refreshStaffComplaints")?.addEventListener("click", () => {
    loadStaffDashboard();
    loadStaffComplaints();
  });

  loadStaffDashboard();
  loadStaffComplaints();
  loadNotifCount();
  setInterval(loadNotifCount, 30000);
}

async function loadStaffDashboard() {
  try {
    const data = await apiRequest(API.staffDashboard);
    if (!data) return;
    const s = data.stats;
    document.getElementById("staffTotal").textContent      = s.total ?? 0;
    document.getElementById("staffPending").textContent    = s.pending ?? 0;
    document.getElementById("staffInProgress").textContent = s.in_progress ?? 0;
    document.getElementById("staffResolved").textContent   = s.resolved ?? 0;
    document.getElementById("staffEscalated").textContent  = s.escalated ?? 0;
    const reopEl = document.getElementById("staffReopened");
    if (reopEl) reopEl.textContent = s.reopened ?? 0;
    const overEl = document.getElementById("staffOverdue");
    if (overEl) overEl.textContent = s.overdue ?? 0;
    const rateEl = document.getElementById("staffResolutionRate");
    if (rateEl) rateEl.textContent = `${s.resolution_percentage ?? s.resolution_rate ?? 0}%`;
    const avgEl = document.getElementById("staffAvgResolution");
    if (avgEl) avgEl.textContent = fmtDurationHours(s.avg_resolution_hours);

    const sumTitle = document.getElementById("authoritySummaryTitle");
    const sumSub   = document.getElementById("authoritySummarySub");
    if (sumTitle && sumSub) {
      if (data.scope === "university") {
        sumTitle.textContent = "University-Wide Statistics & Trends";
        sumSub.textContent   = `Campus-wide real-time metrics across all departments (${data.escalated_queue_count ?? 0} in your escalated queue).`;
      } else if (data.scope === "department") {
        sumTitle.textContent = `Department Statistics — ${data.department}`;
        sumSub.textContent   = "Real-time department-level metrics, resolution rate, and monthly trends.";
      } else {
        const qTotal = data.department_queue_stats ? data.department_queue_stats.total : s.total;
        sumTitle.textContent = "My Assigned Workload Summary";
        sumSub.textContent   = `Metrics for complaints assigned to you (Department queue total: ${qTotal}).`;
      }
    }

    const bd = document.getElementById("authorityBreakdown");
    if (bd) {
      const renderDict = (title, obj) => {
        const entries = Object.entries(obj || {});
        const rows = entries.length
          ? entries.map(([k, v]) => `<div class="breakdown-row"><span>${escapeHtml(k)}</span><strong>${v}</strong></div>`).join("")
          : '<p class="text-muted">No records</p>';
        return `<div class="breakdown-box"><h4>${escapeHtml(title)}</h4>${rows}</div>`;
      };
      bd.innerHTML =
        renderDict("By Status", data.by_status) +
        renderDict("By Priority", data.by_priority) +
        renderDict("By Category", data.by_category);
    }

    const deptSec  = document.getElementById("authorityDeptSection");
    const deptBody = document.getElementById("authorityDeptTableBody");
    const deptTitle= document.getElementById("authorityDeptTitle");
    if (deptSec && deptBody) {
      const depts = data.department_performance || [];
      if ((data.scope === "university" || data.scope === "department") && depts.length) {
        deptSec.classList.remove("hidden");
        if (deptTitle) {
          deptTitle.textContent = data.scope === "university"
            ? "Department-Wise University Statistics & Resolution Rates"
            : "Department Performance & Resolution Rate";
        }
        deptBody.innerHTML = depts.map(d => `
          <tr>
            <td><strong>${escapeHtml(d.department)}</strong></td>
            <td>${d.total}</td>
            <td>${d.pending ?? 0}</td>
            <td>${d.in_progress ?? 0}</td>
            <td>${d.resolved}</td>
            <td>${d.reopened ?? 0}</td>
            <td>${d.overdue ?? 0}</td>
            <td><span class="badge ${d.resolution_rate >= 70 ? "success" : d.resolution_rate >= 40 ? "warning" : "neutral"}">${d.resolution_rate}%</span></td>
            <td>${fmtDurationHours(d.avg_resolution_hours)}</td>
          </tr>`).join("");
      } else {
        deptSec.classList.add("hidden");
      }
    }

    const monthlyBody = document.getElementById("authorityMonthlyBody");
    if (monthlyBody) {
      const months = data.monthly_trend || [];
      monthlyBody.innerHTML = months.length
        ? months.map(m => `
            <tr>
              <td><strong>${escapeHtml(m.month)}</strong></td>
              <td>${m.count}</td>
              <td>${m.resolved ?? 0}</td>
              <td>${m.reopened ?? 0}</td>
            </tr>`).join("")
        : '<tr><td colspan="4" class="empty">No monthly trend data yet.</td></tr>';
    }
  } catch {}
}

async function loadStaffComplaints() {
  const tbody = document.querySelector("#staffComplaintsTable tbody");
  if (!tbody) return;
  try {
    authorityComplaintsCache = await apiRequest(API.staffComplaints) || [];
    filterStaffComplaints();
  } catch (e) {
    tbody.innerHTML = '<tr><td colspan="11" class="empty">Failed to load complaints.</td></tr>';
  }
}

function filterStaffComplaints() {
  const tbody = document.querySelector("#staffComplaintsTable tbody");
  if (!tbody) return;
  const me      = getUser() || {};
  const scope   = document.getElementById("staffFilterScope")?.value || "all";
  const st      = document.getElementById("staffFilterStatus")?.value || "";
  const escOnly = !!document.getElementById("staffFilterEscalated")?.checked;
  let rows = authorityComplaintsCache;
  if (authorityCurrentRole === "authority" && scope === "assigned" && me.id) {
    rows = rows.filter(c => c.assigned_authority_id === me.id || c.assigned_staff_id === me.id);
  }
  if (st) rows = rows.filter(c => c.status === st);
  if (escOnly) rows = rows.filter(c => c.is_escalated || c.status === "Escalated");

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="11" class="empty">No matching complaints in your authorized queue.</td></tr>';
    return;
  }
  tbody.innerHTML = rows.map(c => `
    <tr class="status-row-${escapeHtml(c.status.replace(' ',''))}">
      <td class="td-id">${escapeHtml(c.complaint_id)}</td>
      <td>
        <div style="font-weight:600;font-size:.85rem">${escapeHtml(c.student_name)}</div>
        <div style="font-size:.75rem;color:var(--text3)">${escapeHtml(c.admission_number)}</div>
      </td>
      <td class="td-title" title="${escapeHtml(c.title)}">
        ${escapeHtml(c.title)}
        ${c.potential_duplicate_count > 0 ? `<span class="badge warning" style="margin-left:4px;">🔍 ${c.potential_duplicate_count} dup</span>` : ""}
        ${c.merged_into_id ? `<span class="badge neutral" style="margin-left:4px;">Merged</span>` : ""}
      </td>
      <td><span class="badge neutral">${escapeHtml(c.category)}</span></td>
      <td>${priorityBadge(escapeHtml(c.priority))}</td>
      <td>${statusBadge(escapeHtml(c.status))}</td>
      <td>${c.assigned_to ? escapeHtml(c.assigned_to) : '<span class="text-muted">Unassigned</span>'}</td>
      <td>${c.is_escalated ? `<span class="badge danger">Level ${c.escalation_level || 1}</span>` : '<span class="text-muted">—</span>'}</td>
      <td>${slaTag(c)}</td>
      <td>${fmtDate(c.created_at)}</td>
      <td><button class="btn-update" onclick="openStaffComplaintModal('${escapeHtml(c.complaint_id)}')">✏️ Update</button></td>
    </tr>`).join("");
}

async function openStaffComplaintModal(complaintId) {
  const c = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}`);
  if (!c) return;

  document.getElementById("staffModalTitle").textContent = `Complaint ${c.complaint_id}`;
  document.getElementById("staffUpdateComplaintId").value = complaintId;
  document.getElementById("staffUpdateStatus").value   = c.status;
  document.getElementById("staffUpdatePriority").value = "";
  document.getElementById("staffUpdateRemarks").value  = c.resolution_remarks || c.admin_remarks || "";
  document.getElementById("staffUpdateNotes").value    = c.internal_notes || "";

  document.getElementById("staffComplaintDetail").innerHTML = `
    <div class="drow"><span class="dlabel">Complaint ID</span><span class="dval">${escapeHtml(c.complaint_id)}</span></div>
    <div class="drow"><span class="dlabel">Status</span><span class="dval">${statusBadge(escapeHtml(c.status))}</span></div>
    <div class="drow"><span class="dlabel">Category</span><span class="dval">${escapeHtml(c.category)}</span></div>
    <div class="drow"><span class="dlabel">Priority</span><span class="dval">${priorityBadge(escapeHtml(c.priority))}</span></div>
    <div class="drow"><span class="dlabel">Student</span><span class="dval">${escapeHtml(c.student_name)} (${escapeHtml(c.admission_number)})</span></div>
    <div class="drow"><span class="dlabel">Email</span><span class="dval">${escapeHtml(c.student_email)}</span></div>
    <div class="drow"><span class="dlabel">Department</span><span class="dval">${escapeHtml(c.assigned_department || "—")}</span></div>
    <div class="drow"><span class="dlabel">Assigned Authority</span><span class="dval">${escapeHtml(c.assigned_to || "Unassigned")}</span></div>
    <div class="drow"><span class="dlabel">Escalation</span><span class="dval">${c.is_escalated ? `Level ${c.escalation_level || 1} (${fmtDate(c.escalated_at)})` : "None"}</span></div>
    <div class="drow"><span class="dlabel">SLA</span><span class="dval">${slaTag(c) || "No SLA"}</span></div>
    <div class="drow full"><span class="dlabel">Title</span><span class="dval">${escapeHtml(c.title)}</span></div>
    <div class="drow full"><span class="dlabel">Description</span><span class="dval">${escapeHtml(c.description)}</span></div>
    ${c.reopen_reason ? `<div class="drow full"><span class="dlabel">Student Reopen Reason (Count: ${c.reopen_count || 1})</span><span class="dval">${escapeHtml(c.reopen_reason)}</span></div>` : ""}
    <div class="drow"><span class="dlabel">Submitted</span><span class="dval">${fmtDate(c.created_at)}</span></div>
    ${c.resolution_time_hours !== null && c.resolution_time_hours !== undefined ? `<div class="drow"><span class="dlabel">Resolution Time</span><span class="dval">${fmtDurationHours(c.resolution_time_hours)}</span></div>` : ""}
  `;

  // HOD department assignment dropdown
  const assignWrap = document.getElementById("staffAssignAuthorityWrap");
  const assignSel  = document.getElementById("staffAssignAuthority");
  if (assignWrap && assignSel) {
    if (authorityCurrentRole === "hod") {
      assignWrap.classList.remove("hidden");
      assignSel.innerHTML = '<option value="">— Keep current assignee —</option>';
      const deptStaff = await apiRequest(API.staff).catch(() => []) || [];
      deptStaff.forEach(s => {
        const opt = document.createElement("option");
        opt.value = s.id;
        opt.textContent = `${s.name} (${s.role})`;
        if (c.assigned_staff_id === s.id) opt.selected = true;
        assignSel.appendChild(opt);
      });
    } else {
      assignWrap.classList.add("hidden");
    }
  }

  const timeline = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/timeline`) || [];
  renderTimeline("staffTimeline", timeline);
  const comments = await apiRequest(`${API.complaints}${encodeURIComponent(complaintId)}/comments`) || [];
  renderComments("staffComments", comments);
  document.getElementById("staffCommentText").value = "";
  window._staffModalComplaintId = complaintId;

  loadDuplicateSuggestions(complaintId, "staffDuplicatesList", "staffDuplicatesSection", () => {
    closeStaffModal();
    loadStaffComplaints();
    loadStaffDashboard();
  });

  document.getElementById("staffUpdateModal").classList.remove("hidden");
}

function closeStaffModal() { document.getElementById("staffUpdateModal").classList.add("hidden"); }

async function submitStaffUpdate() {
  const id       = document.getElementById("staffUpdateComplaintId").value;
  const status   = document.getElementById("staffUpdateStatus").value;
  const priority = document.getElementById("staffUpdatePriority")?.value || "";
  const remarks  = document.getElementById("staffUpdateRemarks").value;
  const notes    = document.getElementById("staffUpdateNotes").value;
  const assignId = authorityCurrentRole === "hod"
    ? (parseInt(document.getElementById("staffAssignAuthority")?.value || "", 10) || null)
    : null;

  if (status === "Resolved" && !remarks.trim()) {
    showToast("Resolution remarks are required before resolving a complaint", "warning");
    return;
  }

  const payload = { status, resolution_remarks: remarks, internal_notes: notes };
  if (priority) payload.priority = priority;
  if (assignId) payload.assigned_authority_id = assignId;

  try {
    await apiRequest(`${API.complaints}${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    showToast(`✅ Complaint ${id} updated to "${status}"`, "success");
    closeStaffModal();
    loadStaffComplaints();
    loadStaffDashboard();
  } catch (e) { showToast(e.message, "error"); }
}

async function runAuthorityEscalation() {
  const btn = document.getElementById("authorityRunEscalation");
  if (btn) { btn.disabled = true; btn.textContent = "Running…"; }
  try {
    const result = await apiRequest(API.escalation, { method: "POST" });
    if (result) {
      showToast(`Escalation check complete: ${result.total_escalated} complaint(s) escalated`, "success");
      loadStaffComplaints();
      loadStaffDashboard();
    }
  } catch (e) { showToast(e.message, "error"); }
  finally { if (btn) { btn.disabled = false; btn.textContent = "⚡ Run Escalation"; } }
}

async function submitStaffComment() {
  const text     = document.getElementById("staffCommentText").value.trim();
  const internal = document.getElementById("staffCommentInternal")?.checked;
  const id       = window._staffModalComplaintId;
  if (!text) return;
  try {
    await apiRequest(`${API.complaints}${encodeURIComponent(id)}/comments`, {
      method: "POST",
      body: JSON.stringify({ comment_text: text, is_internal: !!internal }),
    });
    showToast("Comment posted");
    document.getElementById("staffCommentText").value = "";
    const comments = await apiRequest(`${API.complaints}${encodeURIComponent(id)}/comments`) || [];
    renderComments("staffComments", comments);
  } catch (e) { showToast(e.message, "error"); }
}

// Router
const page = window.location.pathname;

if (page.includes("student-dashboard")) {
  document.addEventListener("DOMContentLoaded", initStudentDashboard);
} else if (page.includes("admin-dashboard")) {
  document.addEventListener("DOMContentLoaded", initAdminDashboard);
} else if (page.includes("staff-dashboard")) {
  document.addEventListener("DOMContentLoaded", initStaffDashboard);
}

// Login page helpers
document.addEventListener("DOMContentLoaded", () => {

  const ROLE_REDIRECTS = {
    student: "student-dashboard.html",
    authority: "staff-dashboard.html",
    hod: "staff-dashboard.html",
    principal: "staff-dashboard.html",
    admin: "admin-dashboard.html",
  };

  async function finalizeUserSession(accessToken, redirectOverride = null) {
    const meRes = await fetch(API.me, { headers: { Authorization: "Bearer " + accessToken } });
    if (!meRes.ok) throw new Error("Failed to verify account profile");
    const me = await meRes.json();
    const role = me.role || me.type;
    const targetUrl = redirectOverride || ROLE_REDIRECTS[role];
    if (!targetUrl) throw new Error("Unsupported account role");
    setSession(accessToken, { ...me, type: role, role });
    window.location.href = targetUrl;
  }

  async function performUnifiedLogin({
    identifier,
    password,
    errorEl,
    buttonEl,
    defaultBtnText = "Sign In",
    onSetupRequired = null,
  }) {
    if (errorEl) errorEl.style.display = "none";
    const ident = (identifier || "").trim();
    if (!ident || !password) {
      if (errorEl) {
        errorEl.textContent = "❌ Please enter your email or admission number and password.";
        errorEl.style.display = "block";
      }
      return;
    }
    if (buttonEl) {
      buttonEl.disabled = true;
      buttonEl.textContent = "Logging in…";
    }
    try {
      const res = await fetch(API.login, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier: ident, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        const msg = parseApiError(data, "Invalid email/admission number or password");
        if (res.status === 403 && msg.toLowerCase().includes("setup") && typeof onSetupRequired === "function") {
          onSetupRequired();
        }
        throw new Error(msg);
      }
      await finalizeUserSession(data.access_token, data.redirect_url);
    } catch (err) {
      const msg = err.message.includes("fetch")
        ? "❌ Cannot connect to server. Is it running on port 8000?"
        : "❌ " + err.message;
      if (errorEl) {
        errorEl.textContent = msg;
        errorEl.style.display = "block";
      } else {
        alert(msg);
      }
    } finally {
      if (buttonEl) {
        buttonEl.disabled = false;
        buttonEl.textContent = defaultBtnText;
      }
    }
  }

  /* ---------- UNIFIED LOGIN PAGE (login.html) ---------- */
  const uForm = document.getElementById("unifiedLoginForm");
  if (uForm) {
    uForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await performUnifiedLogin({
        identifier: document.getElementById("unifiedIdentifier")?.value,
        password: document.getElementById("unifiedPassword")?.value || "",
        errorEl: document.getElementById("unifiedLoginError"),
        buttonEl: document.getElementById("unifiedLoginBtn"),
        defaultBtnText: "Sign In",
      });
    });
  }

  /* ---------- STUDENT AUTH (LOGIN / REGISTER / SETUP TOKEN) ---------- */
  const studentTabs = document.querySelectorAll(".auth-tab[data-tab]");
  const studentPanels = document.querySelectorAll(".auth-panel[data-panel]");
  const sErrEl = document.getElementById("studentLoginError");
  const sOkEl  = document.getElementById("studentLoginSuccess");

  function switchStudentTab(tabName) {
    studentTabs.forEach(t => t.classList.toggle("active", t.dataset.tab === tabName));
    studentPanels.forEach(p => p.classList.toggle("active", p.dataset.panel === tabName));
    if (sErrEl) sErrEl.style.display = "none";
    if (sOkEl)  sOkEl.style.display  = "none";
    const h = document.getElementById("studentAuthHeading");
    const sub = document.getElementById("studentAuthSub");
    if (h && sub) {
      if (tabName === "register") {
        h.textContent = "Student Registration";
        sub.textContent = "Create your password-protected student grievance account.";
      } else if (tabName === "setup") {
        h.textContent = "First-Time Password Setup";
        sub.textContent = "Use your single-use admin-issued setup token to activate login.";
      } else {
        h.textContent = "Student Login";
        sub.textContent = "Sign in with your registered email or admission number and password.";
      }
    }
  }

  studentTabs.forEach(tab => {
    tab.addEventListener("click", () => switchStudentTab(tab.dataset.tab));
  });

  if (studentTabs.length) {
    const initialTab = new URLSearchParams(window.location.search).get("tab");
    if (["login", "register", "setup"].includes(initialTab)) {
      switchStudentTab(initialTab);
    }
  }

  function showStudentAuthError(msg) {
    if (sOkEl) sOkEl.style.display = "none";
    if (sErrEl) { sErrEl.textContent = msg; sErrEl.style.display = "block"; }
  }

  function validatePasswordClient(pw) {
    if (!pw || pw.length < 8) return "Password must be at least 8 characters long.";
    if (!/[A-Za-z]/.test(pw)) return "Password must contain at least one letter.";
    if (!/\d/.test(pw)) return "Password must contain at least one number.";
    return null;
  }

  const sForm = document.getElementById("studentLoginForm");
  if (sForm) {
    sForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await performUnifiedLogin({
        identifier: document.getElementById("studentIdentifier")?.value,
        password: document.getElementById("studentLoginPassword")?.value || "",
        errorEl: sErrEl,
        buttonEl: document.getElementById("studentLoginBtn"),
        defaultBtnText: "Login to Student Portal",
        onSetupRequired: () => switchStudentTab("setup"),
      });
    });
  }

  const sRegForm = document.getElementById("studentRegisterForm");
  if (sRegForm) {
    sRegForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const name     = (document.getElementById("regName")?.value || "").trim();
      const email    = (document.getElementById("regEmail")?.value || "").trim();
      const admn     = (document.getElementById("regAdmission")?.value || "").trim();
      const password = document.getElementById("regPassword")?.value || "";
      const confirm  = document.getElementById("regConfirmPassword")?.value || "";
      const btn      = document.getElementById("studentRegisterBtn");
      if (sErrEl) sErrEl.style.display = "none";

      if (name.length < 2 || !email || admn.length < 3) {
        showStudentAuthError("❌ Please fill in valid name, email, and admission number.");
        return;
      }
      const pwErr = validatePasswordClient(password);
      if (pwErr) { showStudentAuthError("❌ " + pwErr); return; }
      if (password !== confirm) { showStudentAuthError("❌ Passwords do not match."); return; }

      if (btn) { btn.disabled = true; btn.textContent = "Creating Account…"; }
      try {
        const res = await fetch(API.studentRegister, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, email, admission_number: admn, password }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(parseApiError(data, "Registration failed"));
        await finalizeUserSession(data.access_token, data.redirect_url);
      } catch (err) {
        const msg = err.message.includes("fetch") ? "❌ Cannot connect to server. Is it running on port 8000?" : "❌ " + err.message;
        showStudentAuthError(msg);
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = "Create Student Account"; }
      }
    });
  }

  const sSetupForm = document.getElementById("studentSetupForm");
  if (sSetupForm) {
    sSetupForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const tokenEl  = document.getElementById("setupTokenInput");
      const token    = (tokenEl?.value || "").trim();
      const password = document.getElementById("setupNewPassword")?.value || "";
      const confirm  = document.getElementById("setupConfirmPassword")?.value || "";
      const btn      = document.getElementById("studentSetupBtn");
      if (sErrEl) sErrEl.style.display = "none";

      if (token.length < 16) {
        showStudentAuthError("❌ Please enter a valid admin-issued setup token.");
        return;
      }
      const pwErr = validatePasswordClient(password);
      if (pwErr) { showStudentAuthError("❌ " + pwErr); return; }
      if (password !== confirm) { showStudentAuthError("❌ Passwords do not match."); return; }

      if (btn) { btn.disabled = true; btn.textContent = "Verifying Token…"; }
      try {
        const res = await fetch(API.studentSetupPassword, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token, new_password: password }),
        });
        if (tokenEl) tokenEl.value = "";
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(parseApiError(data, "Invalid or expired setup token"));
        await finalizeUserSession(data.access_token, data.redirect_url);
      } catch (err) {
        const msg = err.message.includes("fetch") ? "❌ Cannot connect to server. Is it running on port 8000?" : "❌ " + err.message;
        showStudentAuthError(msg);
      } finally {
        if (btn) { btn.disabled = false; btn.textContent = "Set Password & Sign In"; }
      }
    });
  }

  /* ---------- ADMIN FALLBACK LOGIN (uses unified flow) ---------- */
  const aForm = document.getElementById("adminLoginForm");
  if (aForm) {
    aForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await performUnifiedLogin({
        identifier: document.getElementById("adminUsername")?.value,
        password: document.getElementById("adminPassword")?.value || "",
        errorEl: document.getElementById("adminLoginError"),
        buttonEl: document.getElementById("adminLoginBtn"),
        defaultBtnText: "Login to Admin Panel",
      });
    });
  }

  /* ---------- AUTHORITY / HOD / PRINCIPAL FALLBACK LOGIN (uses unified flow) ---------- */
  const sfForm = document.getElementById("staffLoginForm");
  if (sfForm) {
    sfForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await performUnifiedLogin({
        identifier: document.getElementById("staffEmail")?.value,
        password: document.getElementById("staffPassword")?.value || "",
        errorEl: document.getElementById("staffLoginError"),
        buttonEl: document.getElementById("staffLoginBtn"),
        defaultBtnText: "Login to Authority Portal",
      });
    });
  }

  /* ---------- LANDING PAGE STATS ---------- */
  const landingTotal    = document.getElementById("landingTotal");
  const landingResolved = document.getElementById("landingResolved");
  if (landingTotal || landingResolved) {
    fetch(API.stats)
      .then(r => r.json())
      .then(d => {
        if (landingTotal)    landingTotal.textContent    = d.total    || 0;
        if (landingResolved) landingResolved.textContent = d.resolved || 0;
      }).catch(() => {
        if (landingTotal)    landingTotal.textContent    = "—";
        if (landingResolved) landingResolved.textContent = "—";
      });
  }

  /* ---------- DARK MODE INIT ---------- */
  if (typeof initDarkMode  === "function") initDarkMode();

});

// Dark Mode
function initDarkMode() {
  const savedTheme = localStorage.getItem("grievease_theme") || "light";
  if (savedTheme === "dark") document.body.classList.add("dark-mode");

  // Add toggle button if a toggle element exists
  const toggleEl = document.getElementById("darkModeToggle");
  if (toggleEl) {
    toggleEl.textContent = savedTheme === "dark" ? "☀️" : "🌙";
    toggleEl.addEventListener("click", () => {
      document.body.classList.toggle("dark-mode");
      const isDark = document.body.classList.contains("dark-mode");
      localStorage.setItem("grievease_theme", isDark ? "dark" : "light");
      toggleEl.textContent = isDark ? "☀️" : "🌙";
    });
  }
}