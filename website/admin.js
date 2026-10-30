(() => {
  "use strict";
  const API = String(window.ADVANCE_API_URL || "https://advance-iom8.onrender.com").replace(/\/+$/, "");
  const TOKEN_KEY = "advance_session_token";
  const $ = (id) => document.getElementById(id);
  const state = { admin: null, view: "overview", users: [], servers: [], broadcasts: [], reports: [], query: "", media: null, loading: false, usersOffset: 0, usersTotal: 0, usersLimit: 100, userAction: null };
  const titles = { overview: "Overview", users: "Users", servers: "Servers", broadcasts: "Global ads", reports: "Ad reports" };

  function esc(v) { return String(v ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c])); }
  function token() { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ""; }
  function saveToken(value) { sessionStorage.setItem(TOKEN_KEY, value); localStorage.setItem(TOKEN_KEY, value); }
  function toast(message, kind = "") {
    const box = document.createElement("div"); box.className = `toast ${kind}`; box.textContent = message; $("toast-region").appendChild(box);
    window.setTimeout(() => box.remove(), 4800);
  }
  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    const bodyIsForm = options.body instanceof FormData;
    if (!bodyIsForm && options.body != null && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    if (token()) headers.set("Authorization", `Bearer ${token()}`);
    let response;
    try { response = await fetch(`${API}${path}`, { credentials: "include", ...options, headers }); }
    catch { throw new Error("The AdVance API could not be reached. Check Render service status."); }
    const type = response.headers.get("content-type") || "";
    const data = type.includes("application/json") ? await response.json().catch(() => null) : null;
    if (!response.ok) {
      const error = new Error(data?.detail || `Request failed (HTTP ${response.status}).`);
      error.status = response.status; throw error;
    }
    return data;
  }
  function showAuth(title, copy, hint) {
    $("admin-app").hidden = true; $("admin-auth").hidden = false;
    $("auth-title").textContent = title || "AdVance Control";
    $("auth-copy").textContent = copy || "Sign in with the Discord account authorized for administration.";
    $("auth-hint").textContent = hint || "Admin access is allowlisted on the server. Browser-only roles are never trusted.";
    $("admin-login").onclick = () => { location.href = `${API}/auth/login?next=%2Fadmin.html`; };
  }
  function showApp() { $("admin-auth").hidden = true; $("admin-app").hidden = false; $("admin-username").textContent = state.admin.username || "Admin"; $("admin-id").textContent = `Discord ID ${state.admin.id}`; }
  function statusClass(v) { const k = String(v || "inactive").toLowerCase(); return ["sent","active","good","partial","sending","queued","failed","suspended","disabled","skipped","inactive","open","reviewed","dismissed"].includes(k) ? k : "inactive"; }
  function pill(status, label = status) { return `<span class="status-pill ${statusClass(status)}">${esc(label)}</span>`; }
  function date(value) { if (!value) return "—"; const d = new Date(value); return Number.isNaN(d.valueOf()) ? esc(value) : d.toLocaleString(undefined,{month:"short",day:"numeric",year:"numeric",hour:"2-digit",minute:"2-digit"}); }
  function setView(name) {
    if (!titles[name]) name = "overview"; state.view = name;
    document.querySelectorAll(".nav-item[data-view]").forEach(el => el.classList.toggle("active", el.dataset.view === name));
    document.querySelectorAll(".view").forEach(el => el.classList.toggle("active", el.id === `view-${name}`));
    $("view-title").textContent = titles[name];
    if (name === "overview") loadOverview();
    if (name === "users") loadUsers();
    if (name === "servers") loadServers();
    if (name === "broadcasts") loadBroadcasts();
    if (name === "reports") loadReports();
  }
  async function loadOverview() {
    $("overview-metrics").innerHTML = Array.from({length:6},()=>'<div class="skeleton metric"></div>').join("");
    try {
      const data = await api("/api/admin/overview");
      const metrics = [
        ["Registered users",data.users,"Across known accounts","♙"],
        ["Suspended accounts",data.suspended_users,"Temporary or lifetime access restrictions","⊘"],
        ["Eligible servers",data.eligible_servers,"Configured public ad channels","◫"],
        ["Campaign records",data.campaigns, data.bot_ready ? `${data.bot_guild_count} Discord servers connected` : "Discord bot is not ready","↗"],
        ["Aggregate reachable audience",data.network_reachable_members,"Members across eligible opted-in servers; audience can overlap","◎"],
        ["Members online now",data.online_members,data.presence_enabled ? "Live online / idle / DND users (deduplicated)" : "Enable Discord Members + Presence intents to measure online users","◉"],
      ];
      $("overview-metrics").innerHTML = metrics.map(m=>`<article class="metric"><div class="metric-top"><span>${esc(m[0])}</span><span class="metric-icon">${esc(m[3])}</span></div><div class="metric-value">${m[1]===null||m[1]===undefined?"—":Number(m[1]).toLocaleString()}</div><div class="metric-sub">${esc(m[2])}</div></article>`).join("");
      $("nav-user-count").textContent = data.users;
      const list = data.recent_broadcasts || [];
      $("overview-broadcasts").innerHTML = list.length ? list.map(b=>`<div class="activity-item"><div class="activity-copy"><b>${esc(b.title)}</b><small>#${b.id} · ${date(b.created_at)} · ${Number(b.success_count||0)} delivered${Number(b.failure_count||0) ? ` · ${Number(b.failure_count)} failed` : ""}</small></div>${pill(b.status,String(b.status||"queued").toUpperCase())}</div>`).join("") : '<div class="empty">No global broadcasts yet.</div>';
    } catch (e) { $("overview-metrics").innerHTML = `<div class="empty">${esc(e.message)}</div>`; toast(e.message,"error"); }
  }
  async function loadUsers(query = $("user-search").value, resetOffset = false) {
    state.query = query || ""; if (resetOffset) state.usersOffset = 0;
    $("users-table").innerHTML = '<tr><td colspan="5" class="empty">Loading users…</td></tr>';
    try {
      const data = await api(`/api/admin/users?q=${encodeURIComponent(state.query)}&limit=${state.usersLimit}&offset=${state.usersOffset}`); state.users = data.users || []; state.usersTotal = Number(data.total || 0);
      $("users-result-count").textContent = `${state.users.length ? state.usersOffset + 1 : 0}–${state.usersOffset + state.users.length} of ${data.total} users`;
      $("users-prev").disabled = state.usersOffset <= 0;
      $("users-next").disabled = state.usersOffset + state.users.length >= state.usersTotal;
      $("nav-user-count").textContent = data.total;
      $("users-table").innerHTML = state.users.length ? state.users.map(u=>{
        const plan = String(u.plan||"free").toLowerCase();
        const initials = (u.username||u.discord_user_id||"U").trim().split(/\s+/).slice(0,2).map(s=>s[0]).join("").toUpperCase();
        const privateValue = u.email ? String(u.email) : `Discord ID ${String(u.discord_user_id||"")}`;
        const detail = `<span class="private-value-text" data-private-display>Private data hidden</span> <button class="privacy-toggle" type="button" data-private-toggle data-private-value="${esc(privateValue)}" data-revealed="false" aria-label="Reveal private data" title="Reveal private data">◉</button>`;
        const isPaid = ["active","trialing"].includes(String(u.subscription_status||"").toLowerCase()) && plan !== "free";
        const sub = isPaid ? `${String(u.subscription_source||"stripe").toLowerCase()==="admin" ? "ADMIN GRANT" : String(u.subscription_status).toUpperCase()} · ${u.subscription_expires_at ? `until ${date(u.subscription_expires_at)}` : "lifetime"}` : "No active subscription";
        const suspended = Boolean(u.suspended);
        const suspensionDetail = suspended ? `<small class="muted" style="display:block;max-width:220px;white-space:normal;margin-top:5px">${esc(u.suspension_reason||"Access suspended")}${u.suspended_until ? ` · until ${esc(date(u.suspended_until))}` : " · lifetime"}</small>` : "";
        const userId = esc(u.discord_user_id);
        const username = esc(u.username||u.discord_user_id);
        return `<tr><td><div class="user-cell"><div class="user-avatar">${esc(initials)}</div><div class="user-detail"><b>${username}</b><small class="private-detail">${detail}</small></div></div></td><td><span class="plan-label ${esc(plan)}">${esc(plan.toUpperCase())}</span><small class="muted" style="display:block;margin-top:5px">${esc(sub)}</small></td><td>${Number(u.campaign_count||0)} ads <span class="muted">·</span> ${Number(u.private_order_count||0)} Private Ads</td><td>${suspended ? pill("suspended","SUSPENDED") : pill("active","ACTIVE")}${suspensionDetail}</td><td><div class="row-actions"><button class="button small" data-grant-sub="${userId}" data-name="${username}" data-plan="${esc(plan)}">Grant plan</button>${suspended ? `<button class="button small" data-unsuspend="${userId}" data-name="${username}">Unsuspend</button>` : `<button class="button danger small" data-suspend="${userId}" data-name="${username}">Suspend</button>`}</div></td></tr>`;
      }).join("") : '<tr><td colspan="5" class="empty">No users matched this search.</td></tr>';
    } catch (e) { $("users-table").innerHTML = `<tr><td colspan="5" class="empty">${esc(e.message)}</td></tr>`; if (e.status === 401 || e.status === 403) showAuth("Admin access required", e.message, "Make sure your Discord user ID is listed in ADMIN_DISCORD_IDS in Render."); }
  }
  async function loadServers(query = $("server-search").value) {
    const scanPanel = $("network-scan");
    const startedAt = Date.now();
    if (scanPanel) { scanPanel.hidden = false; const copy=$("network-scan-copy"); if(copy)copy.textContent="Checking live bot connections, configured ad channels, member minimums and permissions."; }
    $("servers-table").innerHTML = '<tr><td colspan="5" class="empty"><span class="spinner"></span> Scanning connected servers…</td></tr>';
    try {
      const data = await api("/api/admin/servers"); state.servers = (data.servers||[]).filter(s => !query || `${s.name} ${s.id} ${s.ad_channel_name||""}`.toLowerCase().includes(query.toLowerCase()));
      $("servers-result-count").textContent = `${state.servers.length} servers shown`;
      $("servers-table").innerHTML = state.servers.length ? state.servers.map(s=>`<tr><td><div class="user-detail"><b>${esc(s.name)}</b><small>ID ${esc(s.id)}</small></div></td><td>${Number(s.member_count||0).toLocaleString()}</td><td>${esc(s.ad_channel_name||"Not configured")}<small class="muted" style="display:block;margin-top:3px">${esc(s.ad_channel_id||"")}</small></td><td>${s.bot_connected?pill("active","CONNECTED"):pill("failed","DISCONNECTED")}</td><td>${s.eligible?pill("active","ELIGIBLE"):pill("skipped","EXCLUDED")}${!s.eligible&&s.eligibility_reason?`<small class="muted" style="display:block;max-width:260px;white-space:normal;margin-top:5px">${esc(s.eligibility_reason)}</small>`:""}</td></tr>`).join("") : '<tr><td colspan="5" class="empty">No servers matched this search.</td></tr>';
    } catch (e) { $("servers-table").innerHTML = `<tr><td colspan="5" class="empty">${esc(e.message)}</td></tr>`; }
    finally {
      const remaining = Math.max(0, 750 - (Date.now()-startedAt));
      window.setTimeout(()=>{ if(scanPanel)scanPanel.hidden=true; }, remaining);
      if (state.view === "overview") await loadOverview();
    }
  }
  async function loadBroadcasts() {
    $("broadcast-history").innerHTML = '<div class="empty">Loading broadcasts…</div>';
    try {
      const data = await api("/api/admin/broadcasts"); state.broadcasts = data.broadcasts || [];
      $("broadcast-history").innerHTML = state.broadcasts.length ? state.broadcasts.map(b=>`<article class="history-item"><div class="history-top"><b>${esc(b.title)}</b>${pill(b.status,String(b.status||"queued").toUpperCase())}</div><div class="history-meta"><span>#${b.id}</span><span>${date(b.created_at)}</span><span>${Number(b.success_count||0)}/${Number(b.target_count||0)} delivered</span><span>${Number(b.failure_count||0)} failures</span></div><div class="history-actions"><button class="button ghost small" data-deliveries="${b.id}">Delivery details</button></div></article>`).join("") : '<div class="empty">No global broadcasts have been created.</div>';
      const sending = state.broadcasts.some(b=>["queued","sending"].includes(String(b.status)));
      if (sending && state.view === "broadcasts") window.setTimeout(loadBroadcasts, 3000);
    } catch (e) { $("broadcast-history").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }
  async function showDeliveries(id) {
    const box = $("delivery-details"); box.hidden = false; box.innerHTML = '<div class="empty">Loading per-server delivery status…</div>';
    try {
      const data = await api(`/api/admin/broadcasts/${id}/deliveries`); const items = data.deliveries || [];
      box.innerHTML = `<h4>Broadcast #${id} · server results</h4>${items.length?items.map(item=>`<div class="delivery-row"><div><b>${esc(item.guild_name)}</b><small>${esc(item.error||item.channel_id||"No extra detail")}</small></div>${pill(item.status,String(item.status||"").toUpperCase())}</div>`).join(""):'<div class="empty">Delivery results have not been recorded yet.</div>'}`;
    } catch (e) { box.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
  }
  async function submitBroadcast(event) {
    event.preventDefault(); if (state.loading) return;
    const title = $("broadcast-title").value.trim(), description = $("broadcast-description").value.trim();
    const label = $("broadcast-cta-label").value.trim(), url = $("broadcast-cta-url").value.trim();
    if (!!label !== !!url) { toast("Enter both the button label and URL, or leave both blank.","error"); return; }
    if (!title || !description) { toast("Headline and message are required.","error"); return; }
    if (!window.confirm("Publish this message to every eligible, opted-in AdVance server? This cannot be automatically undone.")) return;
    state.loading = true; const button = $("broadcast-submit"); button.disabled = true; button.innerHTML = '<span class="spinner"></span> Preparing broadcast…'; $("broadcast-form-status").textContent = ""; $("broadcast-form-status").className = "form-status";
    try {
      let media_filename = null; const file = $("broadcast-media").files?.[0];
      if (file) {
        $("broadcast-form-status").textContent = "Uploading media securely…";
        const form = new FormData(); form.append("upload", file);
        const upload = await api("/api/admin/media", { method:"POST", body:form }); media_filename = upload.filename;
      }
      $("broadcast-form-status").textContent = "Queueing broadcast…";
      const result = await api("/api/admin/broadcasts", { method:"POST", body:JSON.stringify({ title, description, media_filename, cta_label:label||null, cta_url:url||null }) });
      $("broadcast-form-status").className = "form-status good"; $("broadcast-form-status").textContent = `Broadcast #${result.broadcast_id} queued. Delivery status will appear below.`;
      toast(`Broadcast #${result.broadcast_id} queued.`,"good"); $("broadcast-form").reset(); state.media = null; $("media-preview").hidden = true; $("media-file-info").textContent = "PNG, JPG, WEBP, GIF, MP4, WEBM or MOV. Discord server upload limits may be lower."; await loadBroadcasts(); await loadOverview();
    } catch (e) { $("broadcast-form-status").className = "form-status error"; $("broadcast-form-status").textContent = e.message; toast(e.message,"error"); }
    finally { state.loading = false; button.disabled = false; button.innerHTML = 'Review & publish <span aria-hidden="true">↗</span>'; }
  }
  function openUserAction(mode, id, name, currentPlan = "free") {
    const modal = $("user-admin-modal");
    if (!modal) return;
    state.userAction = { mode, id, name, duration: mode === "suspend" ? "24h" : "1m" };
    $("user-action-title").textContent = mode === "suspend" ? "Suspend account" : "Grant subscription";
    $("user-action-user").textContent = `${name} · Discord ID ${id}`;
    $("user-action-copy").textContent = mode === "suspend"
      ? "Choose how long this account should be unable to sign in. Existing sessions are revoked immediately."
      : "Grant a paid AdVance tier without going through Stripe. The access period is stored in the persistent database.";
    $("suspend-action-fields").hidden = mode !== "suspend";
    $("grant-action-fields").hidden = mode !== "grant";
    $("grant-plan").value = ["gold","diamond","max"].includes(currentPlan) ? currentPlan : "gold";
    $("user-action-reason").value = mode === "suspend" ? "Violation of AdVance rules." : "";
    $("user-action-reason-wrap").hidden = mode !== "suspend";
    $("user-action-submit").textContent = mode === "suspend" ? "Confirm suspension" : "Grant subscription";
    $("user-action-submit").classList.toggle("danger", mode === "suspend");
    $("user-action-submit").classList.toggle("primary", mode === "grant");
    renderDurationOptions(mode);
    $("user-action-status").textContent = "";
    modal.hidden = false;
    document.body.classList.add("admin-modal-open");
    $("user-action-close").focus();
  }
  function renderDurationOptions(mode) {
    const values = mode === "suspend"
      ? [["1h","1 hour"],["24h","24 hours"],["1m","1 month"],["1y","1 year"],["lifetime","No expiry"]]
      : [["1m","1 month"],["1y","1 year"],["lifetime","No expiry"]];
    const selected = state.userAction?.duration;
    $("user-action-durations").innerHTML = values.map(([value,label]) => `<button type="button" class="duration-choice ${selected===value?"selected":""}" data-duration="${value}" aria-label="${value === "lifetime" ? "Lifetime" : `${value}, ${label}`}" title="${label}" aria-pressed="${selected===value}"><strong>${value}</strong><small>${label}</small></button>`).join("");
  }
  function closeUserAction() {
    const modal = $("user-admin-modal");
    if (modal) modal.hidden = true;
    document.body.classList.remove("admin-modal-open");
    state.userAction = null;
  }
  async function submitUserAction() {
    const action = state.userAction;
    if (!action) return;
    const button = $("user-action-submit");
    const status = $("user-action-status");
    button.disabled = true;
    button.innerHTML = '<span class="spinner"></span> Saving…';
    status.textContent = "";
    try {
      if (action.mode === "suspend") {
        const reason = $("user-action-reason").value.trim() || "Violation of AdVance rules.";
        const result = await api(`/api/admin/users/${encodeURIComponent(action.id)}/suspend`, {method:"POST", body:JSON.stringify({reason, duration:action.duration})});
        toast(`${action.name} suspended. ${Number(result.stopped_campaigns||0)} active campaigns stopped.`, "good");
      } else {
        const plan = $("grant-plan").value;
        const result = await api(`/api/admin/users/${encodeURIComponent(action.id)}/subscription`, {method:"POST", body:JSON.stringify({plan, duration:action.duration})});
        toast(`${action.name} received ${plan.toUpperCase()} access${result.expires_at ? ` until ${date(result.expires_at)}` : " for lifetime"}.`, "good");
      }
      closeUserAction();
      await loadUsers();
      await loadOverview();
    } catch (e) {
      status.textContent = e.message;
      toast(e.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = action.mode === "suspend" ? "Confirm suspension" : "Grant subscription";
    }
  }
  async function handleTableAction(event) {
    const privacyButton = event.target.closest("[data-private-toggle]");
    if (privacyButton) {
      const revealed = privacyButton.dataset.revealed === "true";
      const valueNode = privacyButton.closest(".private-detail")?.querySelector("[data-private-display]");
      if (valueNode) valueNode.textContent = revealed ? "Private data hidden" : (privacyButton.dataset.privateValue || "Private data unavailable");
      privacyButton.dataset.revealed = revealed ? "false" : "true";
      privacyButton.textContent = revealed ? "◉" : "◎";
      privacyButton.title = revealed ? "Reveal private data" : "Hide private data";
      privacyButton.setAttribute("aria-label", privacyButton.title);
      return;
    }
    const grant = event.target.closest("[data-grant-sub]");
    const suspend = event.target.closest("[data-suspend]");
    const unsuspend = event.target.closest("[data-unsuspend]");
    if (grant) openUserAction("grant", grant.dataset.grantSub, grant.dataset.name || grant.dataset.grantSub, grant.dataset.plan || "free");
    if (suspend) openUserAction("suspend", suspend.dataset.suspend, suspend.dataset.name || suspend.dataset.suspend);
    if (unsuspend) {
      const id = unsuspend.dataset.unsuspend;
      if (!window.confirm(`Remove the suspension for ${unsuspend.dataset.name || id}?`)) return;
      try { await api(`/api/admin/users/${encodeURIComponent(id)}/unsuspend`, {method:"POST", body:JSON.stringify({})}); toast("Account suspension removed.", "good"); await loadUsers(); await loadOverview(); }
      catch (e) { toast(e.message, "error"); }
    }
  }
  async function handleHistoryAction(event) { const button = event.target.closest("[data-deliveries]"); if (button) await showDeliveries(button.dataset.deliveries); }
  async function loadReports() {
    const host = $("reports-list"); if (!host) return;
    host.innerHTML = '<div class="empty"><span class="spinner"></span> Loading reports securely…</div>';
    try {
      const status = $("reports-filter")?.value || "open";
      const data = await api(`/api/admin/reports?status=${encodeURIComponent(status)}&limit=200&offset=0`);
      state.reports = data.reports || [];
      const counts = data.counts || {};
      const open = Number(counts.open || 0), reviewed = Number(counts.reviewed || 0), dismissed = Number(counts.dismissed || 0);
      if ($("nav-report-count")) $("nav-report-count").textContent = String(open);
      if ($("reports-summary")) $("reports-summary").innerHTML = `<span>${open} open</span><span>${reviewed} reviewed</span><span>${dismissed} dismissed</span>`;
      host.innerHTML = state.reports.length ? state.reports.map(r => {
        let images = [];
        try { images = Array.isArray(r.image_urls) ? r.image_urls : JSON.parse(r.image_urls || "[]"); } catch { images = []; }
        if (!images.length && r.image_url) images = [r.image_url];
        const imageLinks = images.slice(0, 5).map((url, i) => {
          const safeUrl = /^https?:\/\//i.test(String(url || "")) ? String(url) : "";
          return safeUrl ? `<a href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">Image ${i + 1} ↗</a>` : `Image ${i + 1} (invalid URL)`;
        }).join(" · ");
        const sourceText = `${r.ad_kind === "private" ? "Private Ad" : "Network Ad"} · ${(r.ad_plan || "free").toUpperCase()} · Campaign #${r.campaign_id}`;
        const targetText = `${r.target_server_name || r.target_guild_id || "Unknown server"} / ${r.target_channel_name || r.target_channel_id || "Unknown channel"}`;
        return `<article class="report-card"><div class="report-top"><div><div class="report-kicker">REPORT #${Number(r.report_id)} · ${esc(date(r.reported_at))}</div><h3>${esc(r.ad_title || "Untitled ad")}</h3><div class="report-subtitle">${esc(sourceText)} · ${esc(targetText)}</div></div>${pill(r.report_status, String(r.report_status || "open").toUpperCase())}</div><div class="report-reason"><b>Reason submitted</b><p>${esc(r.reason)}</p></div><div class="report-details"><div><b>Creator</b><span>${esc(r.creator_name || "Unknown")} · ${esc(r.creator_user_id || "—")}</span></div><div><b>Reporter</b><span>${esc(r.reporter_name || "Unknown")} · ${esc(r.reporter_id || "—")}</span></div><div><b>Placement</b><span>Message ${esc(r.message_id || "—")} · Channel ${esc(r.target_channel_id || "—")} · Server ${esc(r.target_guild_id || "—")}</span></div><div><b>Ad created / posted</b><span>${esc(date(r.ad_created_at))} / ${esc(date(r.posted_at))}</span></div><div><b>Destination</b><span>${r.destination_url ? `${/^https?:\/\//i.test(String(r.destination_url || "")) ? `<a href="${esc(r.destination_url)}" target="_blank" rel="noopener noreferrer">Open target ↗</a>` : "Invalid URL stored"}` : "No direct target saved"}</span></div><div><b>Images</b><span>${imageLinks || "No images attached"}</span></div></div><details class="report-ad-content"><summary>Full ad text</summary><p><b>${esc(r.ad_title || "")}</b></p><p>${esc(r.ad_description || "")}</p></details>${r.report_status === "open" ? `<div class="report-actions"><button type="button" class="button primary small" data-report-action="reviewed" data-report-id="${Number(r.report_id)}">Mark reviewed</button><button type="button" class="button danger small" data-report-action="dismissed" data-report-id="${Number(r.report_id)}">Dismiss report</button></div>` : `<div class="report-reviewed-note">${esc(r.report_status)}${r.reviewed_by ? ` by ${esc(r.reviewed_by)}` : ""}${r.reviewed_at ? ` · ${esc(date(r.reviewed_at))}` : ""}</div>`}</article>`;
      }).join("") : '<div class="empty">No reports match this filter.</div>';
    } catch (e) { host.innerHTML = `<div class="empty">${esc(e.message)}</div>`; if (e.status === 401 || e.status === 403) showAuth("Admin access required", e.message, "Make sure your Discord user ID is listed in ADMIN_DISCORD_IDS in Render."); }
  }
  async function handleReportAction(event) {
    const button = event.target.closest("[data-report-action]"); if (!button || button.disabled) return;
    const id = Number(button.dataset.reportId), status = button.dataset.reportAction;
    if (!Number.isInteger(id) || !["reviewed", "dismissed"].includes(status)) return;
    if (!window.confirm(status === "dismissed" ? `Dismiss report #${id}?` : `Mark report #${id} as reviewed?`)) return;
    button.disabled = true;
    try { await api(`/api/admin/reports/${id}/review`, { method:"POST", body:JSON.stringify({status}) }); toast(`Report #${id} ${status}.`, "good"); await loadReports(); }
    catch (e) { button.disabled = false; toast(e.message, "error"); }
  }

  async function signout() {
    try { await api("/auth/logout",{method:"POST",body:JSON.stringify({})}); } catch {}
    sessionStorage.removeItem(TOKEN_KEY); localStorage.removeItem(TOKEN_KEY); state.admin = null; showAuth("Signed out", "Your AdVance admin session has ended.", "Sign in again with an account allowlisted by ADMIN_DISCORD_IDS.");
  }
  async function init() {
    const params = new URLSearchParams(location.search); const ticket = params.get("ticket");
    if (ticket) {
      try {
        const response = await fetch(`${API}/auth/exchange`, { method:"POST", credentials:"include", headers:{"Content-Type":"application/json"}, body:JSON.stringify({ticket}) });
        const data = await response.json().catch(()=>null);
        if (!response.ok || !data?.token) throw new Error(data?.detail || "Discord sign-in could not be completed.");
        saveToken(data.token); history.replaceState({},"",location.pathname);
      } catch (e) { history.replaceState({},"",location.pathname); showAuth("Sign-in failed", e.message, "Try the Discord sign-in again. If this repeats, check the configured OAuth redirect URL."); return; }
    }
    try {
      state.admin = await api("/api/admin/me"); showApp();
      document.querySelectorAll("[data-view]").forEach(el=>el.addEventListener("click",()=>setView(el.dataset.view)));
      document.querySelectorAll("[data-goto]").forEach(el=>el.addEventListener("click",()=>setView(el.dataset.goto)));
      $("admin-signout").addEventListener("click",signout); $("refresh-current").addEventListener("click",()=>setView(state.view));
      $("users-refresh").addEventListener("click",()=>loadUsers()); $("users-prev").addEventListener("click",()=>{state.usersOffset=Math.max(0,state.usersOffset-state.usersLimit);loadUsers();}); $("users-next").addEventListener("click",()=>{state.usersOffset+=state.usersLimit;loadUsers();}); $("servers-refresh").addEventListener("click",()=>loadServers()); $("scan-network")?.addEventListener("click",async()=>{await loadServers("");}); $("broadcasts-refresh").addEventListener("click",loadBroadcasts);
      $("users-table").addEventListener("click",handleTableAction); $("servers-table").addEventListener("click",handleTableAction); $("broadcast-history").addEventListener("click",handleHistoryAction);
      $("user-action-submit")?.addEventListener("click",submitUserAction);
      $("user-action-close")?.addEventListener("click",closeUserAction);
      $("user-action-cancel")?.addEventListener("click",closeUserAction);
      $("user-action-durations")?.addEventListener("click",(event)=>{const choice=event.target.closest("[data-duration]");if(!choice||!state.userAction)return;state.userAction.duration=choice.dataset.duration;renderDurationOptions(state.userAction.mode);});
      $("user-admin-modal")?.addEventListener("click",(event)=>{if(event.target.id==="user-admin-modal")closeUserAction();});
      document.addEventListener("keydown",(event)=>{if(event.key==="Escape"&&!$("user-admin-modal")?.hidden)closeUserAction();});
      $("reports-list")?.addEventListener("click",handleReportAction); $("reports-refresh")?.addEventListener("click",loadReports); $("reports-filter")?.addEventListener("change",loadReports);
      $("broadcast-form").addEventListener("submit",submitBroadcast);
      let userTimer, serverTimer;
      $("user-search").addEventListener("input",()=>{clearTimeout(userTimer);userTimer=setTimeout(()=>loadUsers($("user-search").value,true),220);});
      $("server-search").addEventListener("input",()=>{clearTimeout(serverTimer);serverTimer=setTimeout(()=>loadServers(),220);});
      $("broadcast-media").addEventListener("change",()=>{
        const file=$("broadcast-media").files?.[0]; const box=$("media-preview"); box.replaceChildren();
        if(!file){box.hidden=true;$("media-file-info").textContent="PNG, JPG, WEBP, GIF, MP4, WEBM or MOV. Discord server upload limits may be lower.";return;}
        $("media-file-info").textContent=`${file.name} · ${(file.size/1024/1024).toFixed(2)} MB`;
        if(file.size>24*1024*1024){toast("This file is larger than the 24 MB limit.","error");}
        if(file.type.startsWith("image/")){const img=document.createElement("img");img.src=URL.createObjectURL(file);img.alt="Upload preview";box.appendChild(img);}
        else if(file.type.startsWith("video/")){const video=document.createElement("video");video.src=URL.createObjectURL(file);video.controls=true;video.muted=true;box.appendChild(video);}
        const meta=document.createElement("div");meta.textContent=file.name;box.appendChild(meta);box.hidden=false;
      });
      setView("overview");
    } catch (e) {
      if (e.status === 403) { sessionStorage.removeItem(TOKEN_KEY); localStorage.removeItem(TOKEN_KEY); showAuth("Admin access required", e.message, "Set ADMIN_DISCORD_IDS in the Render environment to the Discord user ID(s) that should administer AdVance, then redeploy."); }
      else if (e.status === 401) showAuth("AdVance Control", "Sign in with the Discord account authorized for administration.");
      else showAuth("Admin service unavailable", e.message, "Check whether the AdVance API is awake on Render and try again.");
    }
  }
  document.addEventListener("DOMContentLoaded", init);
})();
