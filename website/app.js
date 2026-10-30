const API = String(window.ADVANCE_API_URL || "https://advance-iom8.onrender.com").replace(/\/+$/, "");
const state = {
  me: null,
  config: null,
  servers: [],
  campaigns: [],
  activeAds: [],
  privateQuote: null,
  route: "home",
};
const tokenKey = "advance_session_token";
const CREATIVE_LAYOUT_DEFAULTS = {
  avatar:{x:3.3,y:3.3,w:4.4,h:8,visible:true,font_scale:1}, advertiser:{x:8.6,y:4.2,w:62,h:6,visible:true,font_scale:1},
  tier_badge:{x:88,y:4.4,w:8.5,h:5.8,visible:true,font_scale:1}, custom_badge:{x:73,y:4.4,w:13.5,h:5.8,visible:true,font_scale:1},
  accent_line:{x:3.3,y:12.7,w:16,h:1.1,visible:true,font_scale:1}, images:{x:3.3,y:16.1,w:39.9,h:69,visible:true,font_scale:1},
  title:{x:47,y:17,w:49,h:20,visible:true,font_scale:1}, description:{x:47,y:38,w:49,h:46,visible:true,font_scale:1},
  reach:{x:3.3,y:91,w:48,h:5,visible:true,font_scale:1}, watermark:{x:61,y:91,w:35.5,h:5,visible:true,font_scale:1},
  cta_art:{x:5,y:76,w:36.5,h:7,visible:false,font_scale:1}
};
const CREATIVE_LAYOUT_LABELS = {avatar:"Discord avatar",advertiser:"Name",tier_badge:"Plan badge",custom_badge:"Custom badge",accent_line:"Accent line",images:"Image gallery",title:"Headline",description:"Ad text",reach:"Reach label",watermark:"Free-plan watermark"};
let activeCreativeLayout = JSON.parse(JSON.stringify(CREATIVE_LAYOUT_DEFAULTS));
let activeLayoutElement = "title";
let layoutDragState = null;
function defaultCreativeLayout(preset="classic") {
  const l=JSON.parse(JSON.stringify(CREATIVE_LAYOUT_DEFAULTS));
  if(preset==="split") {Object.assign(l.images,{x:3.3,y:16,w:93.4,h:39});Object.assign(l.title,{x:3.3,y:57,w:93.4,h:12});Object.assign(l.description,{x:3.3,y:70,w:93.4,h:17});Object.assign(l.cta_art,{x:72,y:42,w:21,h:8});}
  if(preset==="editorial") {Object.assign(l.images,{x:62,y:17,w:34,h:69});Object.assign(l.title,{x:3.3,y:19,w:55,h:25});Object.assign(l.description,{x:3.3,y:47,w:55,h:37});Object.assign(l.cta_art,{x:64,y:76,w:30,h:7});}
  return l;
}
function layoutStyle(key){const q=activeCreativeLayout[key]||CREATIVE_LAYOUT_DEFAULTS[key];return `left:${q.x}%;top:${q.y}%;width:${q.w}%;height:${q.h}%;--element-font-scale:${Number(q.font_scale||1)};${q.visible?"":"display:none;"}`;}
function layoutEditorMarkup(plan,prefix="create") {
  const full=["diamond","max"].includes(plan);
  if(!full) return `<section class="layout-editor-panel full layout-locked"><div class="layout-editor-heading"><div><span class="eyebrow">CREATIVE LAYOUT</span><h3>Position every element</h3></div><span class="plan-lock">DIAMOND+</span></div><p>Gold includes custom branding, bold keywords and basic text sizing. Diamond unlocks free positioning, resizing and per-element visibility; MAX keeps every creative control plus target URLs and auto-publish.</p></section>`;
  return `<section class="layout-editor-panel full"><div class="layout-editor-heading"><div><span class="eyebrow">POSTER LAYOUT EDITOR</span><h3>Arrange every element</h3></div><span class="plan-lock">${plan.toUpperCase()} UNLOCKED</span></div><p>Drag any element in the Discord preview. Resize with the handle. Hide any element you don't want. Positions are saved and used by the actual Discord image renderer.</p><div class="layout-controls"><label class="field"><span>Selected element</span><select id="${prefix}LayoutElement">${Object.entries(CREATIVE_LAYOUT_LABELS).map(([id,label])=>`<option value="${id}">${label}</option>`).join("")}</select></label><label class="field layout-visibility-field"><span>Visibility</span><button class="btn btn-secondary compact" type="button" id="${prefix}LayoutVisibility">Hide element</button></label><label class="field"><span>X position <b id="${prefix}LayoutXValue">47%</b></span><input id="${prefix}LayoutX" type="range" min="0" max="96" step="0.5" value="47"></label><label class="field"><span>Y position <b id="${prefix}LayoutYValue">17%</b></span><input id="${prefix}LayoutY" type="range" min="0" max="96" step="0.5" value="17"></label><label class="field"><span>Width <b id="${prefix}LayoutWValue">49%</b></span><input id="${prefix}LayoutW" type="range" min="2" max="100" step="0.5" value="49"></label><label class="field"><span>Height <b id="${prefix}LayoutHValue">20%</b></span><input id="${prefix}LayoutH" type="range" min="0.5" max="100" step="0.5" value="20"></label><label class="field"><span>Element font size <b id="${prefix}LayoutFontValue">100%</b></span><input id="${prefix}LayoutFont" type="range" min="0.5" max="2" step="0.05" value="1"></label><button class="btn btn-secondary compact" type="button" id="${prefix}LayoutReset">Reset layout</button><span class="layout-help">Drag any element to move it, use the corner handle to resize, and set individual text sizes. Positions are saved as percentages of the 16:9 poster.</span></div></section>`;
}
function syncLayoutEditorControls(prefix="create") {
  const item=activeCreativeLayout[activeLayoutElement]; if(!item)return;
  for(const axis of ["x","y","w","h"]){const input=document.getElementById(`${prefix}Layout${axis.toUpperCase()}`);const output=document.getElementById(`${prefix}Layout${axis.toUpperCase()}Value`);if(input)input.value=item[axis];if(output)output.textContent=`${Math.round(item[axis]*10)/10}%`;}
  const scalableElements=new Set(["advertiser","tier_badge","custom_badge","title","description","reach","watermark","cta_art"]);const fontInput=document.getElementById(`${prefix}LayoutFont`);if(fontInput){fontInput.value=item.font_scale||1;fontInput.disabled=!scalableElements.has(activeLayoutElement);}const fontOut=document.getElementById(`${prefix}LayoutFontValue`);if(fontOut)fontOut.textContent=scalableElements.has(activeLayoutElement)?`${Math.round(Number(item.font_scale||1)*100)}%`:"n/a";
  const picker=document.getElementById(`${prefix}LayoutElement`);if(picker)picker.value=activeLayoutElement;
  const toggle=document.getElementById(`${prefix}LayoutVisibility`);if(toggle)toggle.textContent=item.visible?"Hide element":"Show element";
}
function setLayoutValue(prefix,axis,value){if(!["diamond","max"].includes(state.me?.plan||"free"))return;const item=activeCreativeLayout[activeLayoutElement];if(!item)return;item[axis]=Number(value);if(axis==="font_scale")item.font_scale=Math.max(.5,Math.min(2,Number(value)));if(axis==="x")item.x=Math.min(item.x,100-item.w);if(axis==="y")item.y=Math.min(item.y,100-item.h);if(axis==="w"){item.w=Math.max(2,Math.min(100,item.w));item.x=Math.min(item.x,100-item.w);}if(axis==="h"){item.h=Math.max(.5,Math.min(100,item.h));item.y=Math.min(item.y,100-item.h);}renderLayoutPreviewForActive();syncLayoutEditorControls(prefix);}
function selectLayoutElement(prefix,value){activeLayoutElement=value;syncLayoutEditorControls(prefix);document.querySelectorAll(".ad-layout-item").forEach(el=>el.classList.toggle("layout-selected",el.dataset.layoutElement===value));}
function toggleLayoutVisibility(prefix){const item=activeCreativeLayout[activeLayoutElement];if(!item)return;item.visible=!item.visible;renderLayoutPreviewForActive();syncLayoutEditorControls(prefix);}
function resetCreativeLayout(prefix){activeCreativeLayout=defaultCreativeLayout("classic");renderLayoutPreviewForActive();syncLayoutEditorControls(prefix);}
function layoutItemMarkup(key,content,extraClass="",editable=false){
  const showHandle=editable?`<span class="layout-move-handle" data-layout-handle="${key}" title="Drag to move">⠿</span><span class="layout-resize-handle" data-layout-resize="${key}" title="Drag to resize"></span>`:"";
  return `<div class="ad-layout-item ${extraClass}" data-layout-element="${key}" style="${layoutStyle(key)}">${content}${showHandle}</div>`;
}
function buildLayoutPoster({prefix,plan,title,text,badge,reach,accent,buttonColor,textScale,boldWords,italicWords,files,username,editable}) {
  const goldPlus=["gold","diamond","max"].includes(plan), diamondPlus=["diamond","max"].includes(plan);
  const boldSet=(boldWords||[]).map(x=>String(x).toLocaleLowerCase()); const italicSet=(italicWords||[]).map(x=>String(x).toLocaleLowerCase());
  const styledText=String(text||"").split(/(\s+)/).map(part=>{const key=part.toLocaleLowerCase().replace(/[^\p{L}\p{N}-]/gu,"");if(!key)return part;let r=esc(part);if(goldPlus&&boldSet.includes(key))r=`<strong>${r}</strong>`;if(diamondPlus&&italicSet.includes(key))r=`<em>${r}</em>`;return r;}).join("");
  const images=(files||[]).map(f=>{const src=typeof f==="string"?f:URL.createObjectURL(f);return `<button type="button" class="gallery-image-open" data-image-url="${esc(src)}" aria-label="Open image"><img src="${esc(src)}" alt="Ad image"></button>`;}).join("");
  const tierBadge=plan==="free"?"":`<span class="ad-badge plan-preview-badge ${esc(plan)}">${plan.toUpperCase()}</span>`;
  const customBadge=badge?`<span class="ad-badge">${esc(String(badge).toUpperCase())}</span>`:"";
  const watermark=plan==="free"?"This ad was created free with AdVance.":"";
  return `<div class="ad-card-ui ${editable?"creative-editable":""}" style="--ad-accent:${esc(accent)};--ad-text-scale:${Number(textScale||1)}">
    ${layoutItemMarkup("accent_line",`<span class="ad-accent-line" style="background:${esc(accent)}"></span>`)}
    ${layoutItemMarkup("avatar",`<div class="ad-avatar">${avatar()}</div>`,``,editable)}
    ${layoutItemMarkup("advertiser",`<div class="ad-advertiser"><b>${esc(username||"Discord User")}</b></div>`,``,editable)}
    ${layoutItemMarkup("tier_badge",tierBadge,``,editable)}
    ${layoutItemMarkup("custom_badge",customBadge,``,editable)}
    ${layoutItemMarkup("images",images?`<div class="ad-preview-images">${images}</div>`:"",`layout-images ${images?"has-images":"no-images"}`,editable)}
    ${layoutItemMarkup("title",`<h3>${esc(title||"Your headline appears here")}</h3>`,`layout-title`,editable)}
    ${layoutItemMarkup("description",`<p>${styledText||"Your ad text will appear here"}</p>`,`layout-description`,editable)}
    ${layoutItemMarkup("reach",`<b>Reach: ${Number(reach||1).toLocaleString("en-US")}</b>`,`layout-reach`,editable)}
    ${layoutItemMarkup("watermark",`<small>${watermark}</small>`,`layout-watermark`,editable)}
  </div>`;
}
function renderLayoutPreviewForActive(){if(document.getElementById("discordAdPreview"))renderAdPreview();else if(document.getElementById("privateDiscordAdPreview"))renderPrivatePreview();}
function initLayoutEditor(prefix,hostId,fullEditor){
  const picker=document.getElementById(`${prefix}LayoutElement`); if(!picker||!fullEditor)return;
  picker.addEventListener("change",()=>selectLayoutElement(prefix,picker.value));
  document.getElementById(`${prefix}LayoutVisibility`)?.addEventListener("click",()=>toggleLayoutVisibility(prefix));
  document.getElementById(`${prefix}LayoutReset`)?.addEventListener("click",()=>resetCreativeLayout(prefix));
  for(const axis of ["x","y","w","h"])document.getElementById(`${prefix}Layout${axis.toUpperCase()}`)?.addEventListener("input",e=>setLayoutValue(prefix,axis,e.target.value));
  document.getElementById(`${prefix}LayoutFont`)?.addEventListener("input",e=>setLayoutValue(prefix,"font_scale",e.target.value));
  const host=document.getElementById(hostId);if(!host||host.dataset.layoutBound)return;host.dataset.layoutBound="1";
  host.addEventListener("pointerdown",e=>{
    if(!["diamond","max"].includes(state.me?.plan||"free"))return;
    const el=e.target.closest("[data-layout-element]");if(!el)return;
    if(e.target.closest(".gallery-image-open")&&!e.target.closest("[data-layout-handle]"))return;
    const key=el.dataset.layoutElement;activeLayoutElement=key;
    const resize=Boolean(e.target.closest("[data-layout-resize]"));
    if(!resize&&!e.target.closest("[data-layout-handle]")&&e.target.closest("button"))return;
    layoutDragState={key,resize,startX:e.clientX,startY:e.clientY,initial:{...activeCreativeLayout[key]},rect:host.querySelector(".ad-card-ui")?.getBoundingClientRect()};
    selectLayoutElement(prefix,key);e.preventDefault();
    try{el.setPointerCapture(e.pointerId)}catch{}
  });
  host.addEventListener("pointermove",e=>{
    if(!layoutDragState||!layoutDragState.rect)return;const d=layoutDragState,rc=d.rect;const dx=(e.clientX-d.startX)/rc.width*100,dy=(e.clientY-d.startY)/rc.height*100;const item=activeCreativeLayout[d.key];
    if(d.resize){item.w=Math.max(2,Math.min(100-d.initial.x,d.initial.w+dx));item.h=Math.max(2,Math.min(100-d.initial.y,d.initial.h+dy));}
    else{item.x=Math.max(0,Math.min(100-item.w,d.initial.x+dx));item.y=Math.max(0,Math.min(100-item.h,d.initial.y+dy));}
    const target=host.querySelector(`[data-layout-element="${d.key}"]`);if(target){target.style.left=`${item.x}%`;target.style.top=`${item.y}%`;target.style.width=`${item.w}%`;target.style.height=`${item.h}%`;}
    syncLayoutEditorControls(prefix);
  });
  const finish=()=>{if(layoutDragState){layoutDragState=null;syncLayoutEditorControls(prefix);}};host.addEventListener("pointerup",finish);host.addEventListener("pointercancel",finish);
}
// Public Cloudflare Turnstile sitekey. The matching secret is server-side only on Render.
const TURNSTILE_SITE_KEY = "0x4AAAAAAFgyAqzBlrhoQ24O";
const TURNSTILE_SESSION_KEY = "advance_turnstile_verified";
let turnstileVerified = sessionStorage.getItem(TURNSTILE_SESSION_KEY) === "1";
let turnstileGateOpen = false;
let turnstileWidgetId = null;
let turnstileScriptPromise = null;

// Keep the public pricing UI usable while the free backend wakes up or if its
// config endpoint is temporarily unreachable. The API values override these
// defaults, but the four tiers are never dropped from the UI.
const DEFAULT_PLAN_CATALOG = [
  { id: "free", name: "Free", price_cents: 0, max_multiplier: 2, private_ads: 0, cooldown_minutes: 180, max_images: 1, daily_push_limit: 3, features: ["Fair Trades", "2× reach", "Manual push every 3 hours", "1 image", "Standard embed", "Standard buttons", "No automated push", "No free Private Ads"] },
  { id: "gold", name: "Gold", price_cents: 299, max_multiplier: 2.5, private_ads: 2, cooldown_minutes: 120, max_images: 2, daily_push_limit: 10, features: ["2.5× reach", "Manual push every 2 hours", "2 images", "Custom badge and accent color", "Bold keywords + 90–120% text size", "Standard buttons", "No automated push", "2 free Private Ads"] },
  { id: "diamond", name: "Diamond", price_cents: 599, max_multiplier: 3, private_ads: 5, cooldown_minutes: 90, max_images: 5, daily_push_limit: 20, features: ["3× reach", "Manual push every 1.5 hours", "5 images", "All Gold features", "Free positioning, resizing, per-element font sizing and hide/show for every poster element", "Bold/italic text formatting", "Custom CTA color on ad artwork", "5 free Private Ads"] },
  { id: "max", name: "MAX", price_cents: 799, max_multiplier: 3.5, private_ads: 5, cooldown_minutes: 60, max_images: 5, daily_push_limit: 30, features: ["3.5× reach", "Manual push every hour", "5 images", "All Diamond creative controls", "Fully custom positioning, per-element font sizing and visibility", "Individual custom button target URLs", "Automatic republish every 3 hours", "5 free Private Ads"] },
];
const DEFAULT_PUBLIC_CONFIG = {
  name: "AdVance", min_members: 50,
  plans: DEFAULT_PLAN_CATALOG,
  private_pricing: { base_cents: 49, per_100_cents: 25, currency: "eur" },
  bot_invite_url: "https://discord.com/oauth2/authorize?client_id=1555231607432945806&permissions=2147601409&integration_type=0&scope=bot%20applications.commands",
};
function normalizePublicConfig(config) {
  const received = Array.isArray(config?.plans) ? config.plans : [];
  const plans = DEFAULT_PLAN_CATALOG.map((fallback) => {
    const incoming = received.find((candidate) => String(candidate?.id || "").toLowerCase() === fallback.id) || {};
    const plan = { ...fallback, ...incoming, id: fallback.id };
    if (!Array.isArray(incoming.features) || !incoming.features.length) plan.features = fallback.features;
    if (!Number.isFinite(Number(plan.max_multiplier)) || Number(plan.max_multiplier) <= 0) plan.max_multiplier = fallback.max_multiplier;
    if (!Number.isFinite(Number(plan.price_cents))) plan.price_cents = fallback.price_cents;
    return plan;
  });
  return {
    ...DEFAULT_PUBLIC_CONFIG, ...(config || {}), plans,
    private_pricing: { ...DEFAULT_PUBLIC_CONFIG.private_pricing, ...(config?.private_pricing || {}) },
    bot_invite_url: config?.bot_invite_url || window.ADVANCE_BOT_INVITE_URL || DEFAULT_PUBLIC_CONFIG.bot_invite_url,
  };
}

const icon = {
  grid: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>',
  server: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7 8h10M7 12h6M7 16h10"/></svg>',
  megaphone: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 14.5V9.5l11-4v13z"/><path d="M15 8.5l4-1.5v10l-4-1.5"/><path d="M7 14.5l1.5 5h3L10 15.5"/></svg>',
  spark: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m12 2 1.8 6.2L20 10l-6.2 1.8L12 18l-1.8-6.2L4 10l6.2-1.8z"/><path d="m19 17 .8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20z"/></svg>',
  chart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 19V5M4 19h16"/><path d="m7 15 3-4 3 2 4-6"/></svg>',
  shield: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 20 6v5c0 5.2-3.3 8.7-8 10-4.7-1.3-8-4.8-8-10V6z"/><path d="m8 12 2.5 2.5L16 9"/></svg>',
  heart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.8 4.9a5.5 5.5 0 0 0-7.8 0L12 5.9l-1-1a5.5 5.5 0 0 0-7.8 7.8l1 1L12 21l7.8-7.3 1-1a5.5 5.5 0 0 0 0-7.8Z"/></svg>',
  settings: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z"/><path d="m19 13 1.5 1-2 3-1.7-.7a7.6 7.6 0 0 1-2 1.2L14.5 20h-5l-.3-2.5a7.6 7.6 0 0 1-2-1.2l-1.7.7-2-3L5 13a7 7 0 0 1 0-2L3.5 10l2-3 1.7.7a7.6 7.6 0 0 1 2-1.2L9.5 4h5l.3 2.5a7.6 7.6 0 0 1 2 1.2l1.7-.7 2 3-1.5 1a7 7 0 0 1 0 2Z"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  check: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>',
  copy: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg>',
  logout: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 5H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h4M14 16l4-4-4-4M9 12h9"/></svg>',
  close: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7 10 10M17 7 7 17"/></svg>',
  external: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9"/><path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5"/></svg>',
};

async function api(path, options = {}) {
  if (!API) throw new Error("The AdVance API is not configured.");
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  const token = sessionStorage.getItem(tokenKey) || localStorage.getItem(tokenKey);
  if (token) headers.Authorization = `Bearer ${token}`;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), Number(options.timeout || 12000));
  try {
    const response = await fetch(`${API}${path}`, { credentials: "include", ...options, headers, signal: controller.signal });
    const contentType = response.headers.get("content-type") || "";
    const data = contentType.includes("application/json") ? await response.json().catch(() => null) : null;
    if (!response.ok) {
      if (response.status === 401 && path !== "/auth/exchange") {
        const authError = new Error("Your Discord login session is missing or expired. Sign in again. If this keeps happening after Render sleeps, configure the Supabase database connection (SUPABASE_DB_URL) so the session is not lost.");
        authError.status = 401;
        throw authError;
      }
      const requestError = new Error(data?.detail || `Request failed (${response.status})`);
      requestError.status = response.status;
      throw requestError;
    }
    return data;
  } catch (error) {
    if (error?.name === "AbortError") throw new Error("The AdVance API is waking up. Please try again in a moment.");
    throw error;
  } finally {
    clearTimeout(timer);
  }
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function money(cents) {
  const currency = (state.config?.private_pricing?.currency || "eur").toUpperCase();
  return new Intl.NumberFormat("en-US", { style: "currency", currency }).format((Number(cents) || 0) / 100);
}

function planById(id) {
  return (state.config?.plans || []).find((p) => p.id === id) || state.config?.plans?.[0];
}

function maxReach(server, planId = "free") {
  return Number(server?.member_count || 0) * Number(planById(planId)?.max_multiplier || 2);
}

function pushCooldownMinutes(){ return Number(planById(state.me?.plan || "free")?.cooldown_minutes || 180); }
function pushCooldownRemaining(campaign){ const stamp=campaign?.global_last_manual_push_at||campaign?.last_manual_push_at||campaign?.started_at; if(!stamp) return 0; const elapsed=Date.now()-new Date(stamp).getTime(); return Math.max(0,pushCooldownMinutes()*60000-elapsed); }

function planName(plan) {
  return plan === "max" ? "MAX" : plan === "diamond" ? "Diamond" : plan === "gold" ? "Gold" : "Free";
}

function planBadge(plan) {
  const safe = plan || "free";
  return `<span class="badge badge-${safe}">${esc(planName(safe))}</span>`;
}

function statusBadge(kind, label) {
  return `<span class="status status-${kind}">${esc(label)}</span>`;
}

const SUPPORT_LINKS = [
  { url: "https://developers.cloudflare.com/support/troubleshooting/http-status-codes/cloudflare-1xxx-errors/error-1015/", label: "Cloudflare Error 1015 help" },
  { url: "https://discord.com/developers/docs/topics/rate-limits", label: "Discord API rate-limit guide" },
  { url: "https://dis.gd/rate-limit", label: "Discord rate-limit support" },
  { url: "https://support.discord.com/hc/en-us/requests/new", label: "Discord Support" },
];
function toastMessageHtml(message) {
  // Discord uses <https://…> to keep help links clickable without generating
  // huge preview embeds. Remove that wrapper for the website's toast renderer.
  const normalized = String(message).replace(/<(https:\/\/[^>]+)>/g, "$1");
  let html = esc(normalized);
  for (const item of SUPPORT_LINKS) {
    const safeUrl = esc(item.url);
    const anchor = `<a class="toast-help-link" href="${safeUrl}" target="_blank" rel="noopener noreferrer">${esc(item.label)}</a>`;
    html = html.split(safeUrl).join(anchor);
  }
  return html;
}
function showToast(message, type = "info") {
  const host = document.getElementById("toastHost");
  if (!host) return;
  const item = document.createElement("div");
  item.className = `toast ${type}`;
  item.innerHTML = `<span class="toast-dot"></span><span class="toast-message">${toastMessageHtml(message)}</span>`;
  host.appendChild(item);
  requestAnimationFrame(() => item.classList.add("show"));
  const containsHelp = SUPPORT_LINKS.some((support) => String(message).includes(support.url));
  setTimeout(() => { item.classList.remove("show"); setTimeout(() => item.remove(), 220); }, containsHelp ? 10000 : 3800);
}

let billingOverlayActive = false;
function sleep(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }
function showBillingOverlay(status = "loading", title = "Processing your purchase…", detail = "Please keep this window open while we contact Stripe.") {
  let overlay = document.getElementById("billingStatusOverlay");
  if (!overlay) {
    overlay = document.createElement("div");
    overlay.id = "billingStatusOverlay";
    overlay.className = "billing-status-backdrop";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-live", "assertive");
    document.body.appendChild(overlay);
  }
  const busy = status === "loading" || status === "pending";
  billingOverlayActive = busy;
  // Block pointer, keyboard and assistive-technology interaction behind the overlay until the server reports a terminal state.
  document.getElementById("app")?.setAttribute("inert", "");
  document.body.classList.toggle("billing-status-open", busy);
  const graphic = busy
    ? `<div class="billing-status-spinner" aria-hidden="true"></div>`
    : `<div class="billing-status-result ${status === "success" ? "is-success" : status === "info" ? "is-info" : "is-error"}" aria-hidden="true"><svg viewBox="0 0 72 72"><circle class="result-circle" cx="36" cy="36" r="30"></circle>${status === "success" ? '<path class="result-check" d="M20 37 L31 47 L52 25"></path>' : status === "info" ? '<path class="result-check" d="M22 36 L32 36 M40 36 L50 36"></path>' : '<path class="result-cross" d="M25 25 L47 47 M47 25 L25 47"></path>'}</svg></div>`;
  const outcome = status === "success" ? "Verified by Stripe" : status === "info" ? "No change made" : status === "pending" ? "Waiting for Stripe confirmation" : "Payment not confirmed";
  overlay.innerHTML = `<section class="billing-status-card"><div class="billing-status-mark">${graphic}</div><span class="eyebrow">ADVANCE BILLING</span><h2>${esc(title)}</h2><p>${esc(detail)}</p>${busy ? `<div class="billing-status-progress"><span></span></div>` : `<span class="billing-status-outcome ${status === "success" ? "good" : status === "info" ? "info" : "bad"}">${outcome}</span>`}</section>`;
  return overlay;
}
function hideBillingOverlay() {
  billingOverlayActive = false;
  document.body.classList.remove("billing-status-open");
  document.getElementById("app")?.removeAttribute("inert");
  document.getElementById("billingStatusOverlay")?.remove();
}

let appLoadingActive = false;
function showAppLoading(title = "Loading your workspace…", detail = "Please wait while AdVance securely loads the next screen.", eyebrow = "ADVANCE WORKSPACE") {
  if (billingOverlayActive) return;
  let overlay = document.getElementById("appLoadingOverlay");
  if (!overlay) {
    overlay = document.createElement("div");
    overlay.id = "appLoadingOverlay";
    overlay.className = "app-loading-backdrop";
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-live", "polite");
    document.body.appendChild(overlay);
  }
  appLoadingActive = true;
  document.getElementById("app")?.setAttribute("inert", "");
  document.body.classList.add("app-loading-open");
  overlay.innerHTML = `<section class="app-loading-card"><div class="app-loading-spinner" aria-hidden="true"></div><span class="eyebrow">${esc(eyebrow)}</span><h2>${esc(title)}</h2><p>${esc(detail)}</p><div class="app-loading-progress"><span></span></div></section>`;
}
function hideAppLoading() {
  appLoadingActive = false;
  document.body.classList.remove("app-loading-open");
  document.getElementById("app")?.removeAttribute("inert");
  document.getElementById("appLoadingOverlay")?.remove();
}
async function showBillingReturnFromStripe(hash) {
  if (window.__advanceBillingReturnHandled) return;
  const returnRoute = (hash.split("?")[0] || "").trim();
  if (!new Set(["#/upgrade", "#/private"]).has(returnRoute)) return;
  const params = new URLSearchParams((hash.split("?")[1] || "").replace(/^\?/, ""));
  const success = params.get("success") === "1";
  const cancelled = params.get("cancelled") === "1";
  const portalReturn = params.get("billing_return") === "1";
  if (!success && !cancelled && !portalReturn) return;
  window.__advanceBillingReturnHandled = true;
  const sessionId = params.get("session_id") || "";
  const targetPlan = (params.get("target_plan") || "").toLowerCase();
  history.replaceState(null, "", `${location.pathname}${location.search}${returnRoute}`);
  const isPrivateAd = returnRoute === "#/private";
  if (portalReturn) {
    showBillingOverlay("loading", "Verifying plan change with Stripe…", "AdVance checks the current Stripe subscription before changing account permissions.");
    let verified = false;
    for (let attempt = 0; attempt < 12; attempt += 1) {
      try {
        const result = await api("/api/subscription/refresh", { method: "POST", timeout: 20000, body: JSON.stringify({}) });
        await loadSession();
        const expected = targetPlan || result.subscription_plan || result.plan;
        if (result.confirmed && result.status && ["active", "trialing"].includes(String(result.status).toLowerCase()) && state.me && String(state.me.plan || "free").toLowerCase() === expected) {
          verified = true;
          showBillingOverlay("success", "Plan change confirmed by Stripe", `${planName(expected)} is active. AdVance has refreshed your server-side permissions.`);
          await sleep(1500);
          hideBillingOverlay();
          return;
        }
        showBillingOverlay("pending", "Waiting for Stripe confirmation…", "Your plan is not changed in AdVance until Stripe reports the selected tier as active.");
      } catch (error) {
        showBillingOverlay("pending", "Checking subscription status…", `${error.message || "Stripe status is not available yet."} No plan is activated from the return URL alone.`);
      }
      await sleep(1800);
    }
    if (!verified) {
      showBillingOverlay("pending", "Stripe update is still processing", "No browser-side plan change was made. Open Plans & Billing again shortly; AdVance will use the confirmed Stripe subscription status.");
      await sleep(2600);
      hideBillingOverlay();
    }
    return;
  }
  if (cancelled) {
    showBillingOverlay("error", isPrivateAd ? "Private Ad checkout cancelled" : "Purchase cancelled", "Stripe returned without completing the purchase. No new AdVance access or campaign has been activated.");
    await sleep(2100);
    hideBillingOverlay();
    return;
  }
  if (!sessionId) {
    showBillingOverlay("error", "Checkout session missing", "AdVance cannot verify this purchase without the Stripe Checkout Session ID. No entitlement or paid campaign was activated.");
    await sleep(2600);
    hideBillingOverlay();
    return;
  }

  const endpoint = isPrivateAd ? "/api/private-ads/confirm" : "/api/upgrade/confirm";
  const retryDelays = [1200, 2200, 3500, 5000, 8000, 12000, 16000, 20000];
  let attempt = 0;
  let confirmed = null;
  showBillingOverlay("loading", "Verifying your payment…", "AdVance checks the Checkout Session with Stripe. A return URL alone never activates a plan or publishes an ad.");
  while (!confirmed) {
    try {
      const result = await api(endpoint, { method: "POST", timeout: 20000, body: JSON.stringify({ session_id: sessionId }) });
      if (result?.confirmed) {
        confirmed = result;
        break;
      }
      if (result?.failed) {
        showBillingOverlay("error", isPrivateAd ? "Private Ad payment failed" : "Subscription payment failed", result.message || "Stripe confirmed that this payment did not succeed. No premium plan or paid campaign has been activated.");
        await sleep(2400);
        hideBillingOverlay();
        return;
      }
      showBillingOverlay("pending", "Payment is still processing…", `${result?.message || "Stripe has not finalised the payment yet."} AdVance will keep checking. No premium features or paid campaign will be unlocked until confirmation arrives.`);
    } catch (error) {
      // A bad/expired login must be corrected by the user. Network and server
      // errors remain pending so they can recover without falsely failing a paid order.
      if ([400, 401, 403, 404].includes(Number(error?.status))) {
        showBillingOverlay("error", "Payment could not be verified", `${error.message || "AdVance could not verify this Checkout Session."} No entitlement was granted from the return URL alone. If Stripe charged you, the signed webhook can still synchronize it.`);
        await sleep(3000);
        hideBillingOverlay();
        return;
      }
      showBillingOverlay("pending", "Waiting for AdVance to verify Stripe…", `${error?.message || "The backend is temporarily unavailable."} The app remains locked while payment status is unknown; AdVance will retry automatically.`);
    }
    const delay = retryDelays[Math.min(attempt, retryDelays.length - 1)];
    attempt += 1;
    await sleep(delay);
  }

  await loadSession();
  if (isPrivateAd) {
    showBillingOverlay("success", "Private Ad payment confirmed", `Stripe confirmed payment. Private Ad #${confirmed.campaign_id} is queued for network distribution; it will be published after the bot's distribution checks pass.`);
  } else {
    showBillingOverlay("success", "Subscription activated", `Stripe confirmed your ${planName(confirmed.plan)} subscription as ${confirmed.status}. The server synchronized your plan before unlocking its features.`);
  }
  await sleep(1900);
  hideBillingOverlay();
  if (isPrivateAd) {
    location.hash = "/ads";
  }
}
function setApp(html) {
  document.getElementById("app").innerHTML = html;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function brand() {
  return `<a class="brand" href="#/" aria-label="A V | AdVance"><span class="brand-mark"><span>A</span><i>V</i></span><span class="brand-separator" aria-hidden="true">|</span><span class="brand-word">AdVance</span></a>`;
}

function avatar() {
  if (!state.me) return "A";
  return esc((state.me.username || "A").trim().slice(0, 1).toUpperCase());
}

function publicNav() {
  const cta = state.me
    ? `<a class="btn btn-primary compact" href="#/dashboard">Workspace ${icon.arrow}</a>`
    : `<button class="btn btn-primary compact" onclick="login()">Start with Discord ${icon.arrow}</button>`;
  return `<header class="marketing-header"><div class="shell header-inner">${brand()}<nav class="marketing-nav"><a href="#how">How it works</a><a href="#algorithm">Distribution</a><a href="#plans">Plans</a><a href="#commands">Commands</a></nav><div class="header-actions"><span class="cloudflare-secured" title="Dashboard access is protected by Cloudflare Turnstile">${icon.shield}<span>Secured by Cloudflare</span></span><button class="theme-toggle" onclick="toggleTheme()" aria-label="Toggle light or dark mode" title="Toggle theme"><span>☼</span></button>${cta}</div></div></header>`;
}

function landing() {
  const minMembers = state.config?.min_members || 50;
  const free = state.config?.plans?.find((p) => p.id === "free");
  const gold = state.config?.plans?.find((p) => p.id === "gold");
  const diamond = state.config?.plans?.find((p) => p.id === "diamond");
  const max = state.config?.plans?.find((p) => p.id === "max");
  const invite = state.config?.bot_invite_url || window.ADVANCE_BOT_INVITE_URL || "#";
  setApp(`${publicNav()}<main class="marketing">
    <section class="hero shell">
      <div class="hero-copy reveal">
        <div class="eyebrow"><span class="eyebrow-dot"></span> DISCORD AD NETWORK</div><span class="cloudflare-secured mobile-cloudflare">${icon.shield}<span>Secured by Cloudflare</span></span>
        <h1>Scale your reach.<br><span class="gradient-text">Zero cost.</span></h1>
        <p class="hero-lead">AdVance connects Discord servers into a controlled advertising network. Configure your ad channel, set your desired reach, and let our backend handle verified distribution automatically.</p>
        <div class="hero-actions"><button class="btn btn-primary" onclick="login()">${state.me ? "Configure Ad" : "Sign in with Discord"} ${icon.arrow}</button><a class="btn btn-secondary" href="#how">How it works</a></div>
      </div>
      <div class="hero-control reveal-delay">
        <div class="control-window"><div class="window-top"><div class="window-brand"><span class="status-dot"></span>${brand()}</div><span class="window-label">UI-PREVIEW</span></div>
          <div class="control-heading"><span>AdVance Workspace</span><b>PREVIEW</b></div>
          <div class="control-list">
            <div class="control-row"><div class="control-icon">${icon.server}</div><div><b>Connect server</b><small>Discord permissions and minimum size are checked instantly.</small></div><span class="control-state">SETUP</span></div>
            <div class="control-row"><div class="control-icon">${icon.megaphone}</div><div><b>Configure Ad</b><small>Control your reach, headlines, and premium creative options.</small></div><span class="control-state active">READY</span></div>
            <div class="control-row"><div class="control-icon">${icon.chart}</div><div><b>Track distribution</b><small>Monitor placements, delivered reach, and clicks from a single shared database.</small></div><span class="control-state">TRACKING</span></div>
          </div>
          <div class="control-footer"><span>${icon.shield} No fake metrics — live data only.</span><span>API ↔ Discord ↔ Website.</span></div>
        </div>
      </div>
    </section>

    <section class="proof-strip" aria-label="Quick metrics"><div class="shell proof-grid proof-grid-3"><div><small>MINIMUM SIZE</small><strong>${Number(minMembers).toLocaleString("en-US")}+</strong><span>Server members minimum size</span></div><div><small>FREE</small><strong>${Number(free?.max_multiplier || 2)}×</strong><span>Free reach limit</span></div><div><small>VALIDATION</small><strong>Server-side</strong><span>validation</span></div></div></section>

    <section id="how" class="marketing-section shell"><div class="section-intro"><span class="eyebrow">HOW IT WORKS</span><h2>A clear workflow instead of hidden magic.</h2><p>The bot handles Discord. The website keeps your settings, ads, and plans crystal clear. Critical permissions are enforced directly by the backend.</p></div><div class="process-grid">
      <article class="process-step"><span>01</span><div class="process-icon">${icon.settings}</div><h3>Configure server</h3><p>Set your ad channel and optional AdVance admin role. The channel must be visible to @everyone.</p></article>
      <article class="process-step"><span>02</span><div class="process-icon">${icon.megaphone}</div><h3>Create ad</h3><p>Set your reach, headline, text, and images in Discord or the workspace. Premium features are protected server-side.</p></article>
      <article class="process-step"><span>03</span><div class="process-icon">${icon.spark}</div><h3>Distribute reach</h3><p>Only eligible partner servers are used. Missing permissions or hidden ad channels are excluded automatically.</p></article>
      <article class="process-step"><span>04</span><div class="process-icon">${icon.chart}</div><h3>Track delivery</h3><p>Campaigns, placements, reach, and clicks come straight from the shared AdVance database.</p></article>
    </div></section>

    <section id="algorithm" class="marketing-section alt"><div class="shell algorithm-layout"><div class="algorithm-copy"><span class="eyebrow">DISTRIBUTION</span><h2>Reach is distributed intelligently — not blindly at random.</h2><p>AdVance checks current network capacity and selects suitable partners. Delivery may slightly exceed the target when it optimizes network capacity efficiently.</p><div class="rule-list"><div><span>01</span><b>Eligibility</b><small>Minimum size, active ad channel, visible channel, and required bot permissions.</small></div><div><span>02</span><b>Capacity</b><small>Available partners must provide enough audience for your requested reach.</small></div><div><span>03</span><b>Allocation</b><small>Multiple placements can be combined instead of unnecessarily excluding a suitable server.</small></div></div></div><div class="network-diagram"><div class="diagram-head"><span>EXAMPLE STRUCTURE</span><small>Logic illustration only — no live data.</small></div><div class="diagram-line"><div class="diagram-node source">S1<div>Source</div></div><span class="diagram-arrow">→</span><div class="diagram-node">S2<div>Partner</div></div><div class="diagram-node">S3<div>Partner</div></div><div class="diagram-node">S4<div>Partner</div></div></div><div class="diagram-caption">The actual servers, reach, and placements come only from your connected Discord servers.</div></div></div></section>

    <section id="plans" class="marketing-section shell"><div class="section-intro"><span class="eyebrow">PLANS</span><h2>More control as your network grows.</h2><p>Prices and features come directly from the AdVance configuration. Premium features are enforced server-side, not by the browser.</p></div><div class="plan-grid" id="marketingPlans"></div></section>

    <section class="marketing-section shell support-project-section">${supportProjectCard("landing")}</section>

    <section class="marketing-section shell private-feature"><div class="private-copy"><span class="eyebrow">PRIVATE ADS</span><h2>Direct reach at a simple, low entry price.</h2><p>Private Ads run exclusively through the website. Start at ${state.config ? money(Number(state.config.private_pricing.base_cents || 0) + Number(state.config.private_pricing.per_100_cents || 0)) : "€0.74"} per 100 reach. Active Gold, Diamond, and MAX plans can use included credits.</p><a class="btn btn-secondary" href="${state.me ? "#/private" : "#/"}" onclick="${state.me ? "" : "login();return false;"}">${state.me ? "Open Private Ad" : "Start with Discord"} ${icon.arrow}</a></div><div class="private-preview"><div class="preview-ribbon">LIVE CALCULATOR</div><div class="preview-line"><span>Base price</span><strong>${state.config ? money(state.config.private_pricing.base_cents) : "—"}</strong></div><div class="preview-line"><span>Reach share</span><strong>${state.config ? money(state.config.private_pricing.per_100_cents) : "—"}</strong></div><div class="preview-total"><span>Your reach</span><strong>Calculated after sign-in</strong></div></div></section>

    <section id="max-promo" class="marketing-section shell max-promo"><div class="max-promo-panel"><div class="max-promo-copy"><span class="eyebrow">👑 ADVANCE MAX</span><h2>Less manual work. More consistent reach.</h2><p>MAX combines a 3.5× reach multiplier, one-hour manual push cooldowns, custom CTA destination links, and automatic republishing every three hours.</p><div class="max-promo-points"><span>${icon.check} Automatic republishing</span><span>${icon.check} Custom destination links</span><span>${icon.check} Five images per ad</span></div><a class="btn btn-primary" href="${state.me ? "#/upgrade" : "#plans"}" ${state.me ? "" : "onclick=\"login();return false;\""}>Explore MAX · €7.99/month ${icon.arrow}</a></div><div class="max-promo-stamp"><span>MAX</span><b>3.5×</b><small>REACH MULTIPLIER</small><i>Auto-publish · 3h</i></div></div></section>

    <section id="commands" class="marketing-section shell"><div class="section-intro"><span class="eyebrow">DISCORD COMMANDS</span><h2>The interface stays focused. The commands stay clear.</h2></div><div class="command-grid">${[
      ["/ad-adchannel", "Set the public ad channel and verify permissions."],
      ["/ad-adminrole", "Choose the role allowed to create ads."],
      ["/ad-create", "Open the Discord ad creation window."],
      ["/advance-botinfo", "View features, requirements, and the website link."],
      ["/ad-upgrade", "Compare Free, Gold, Diamond, and MAX tiers instantly."],
      ["/ad-push", "Republish an active ad after your plan's cooldown."],
      ["/autopublish", "MAX only · Automatically republish every 3 hours."],
      ["/ad-private", "Open website-only Private Ads."],
    ].map(([cmd, desc]) => `<div class="command-item"><code>${cmd}</code><span>${desc}</span></div>`).join("")}</div></section>

    <footer class="marketing-footer"><div class="shell footer-grid"><div class="footer-brand">${brand()}<p>Discord advertising infrastructure with clear rules, controlled distribution, and one shared data source.</p></div><div><b>Product</b><a href="#how">How it works</a><a href="#algorithm">Distribution</a><a href="#plans">Plans</a></div><div><b>Workspace</b><a href="#/dashboard">Dashboard</a><a href="#/servers">Server</a><a href="#/create">Configure Ad</a></div><div><b>Discord</b><a href="${esc(invite)}" target="_blank" rel="noopener">Add bot ${icon.external}</a></div><div><b>Legal</b><a href="#/terms">Terms of Service</a><a href="#/imprint">Impressum</a><a href="#/privacy">Privacy</a><span>© 2026 AdVance</span></div></div></footer>
  </main><div id="toastHost" class="toast-host"></div>`);
  renderMarketingPlans();
  initLandingMotion();
}

// Visual-only intersection reveals for the public landing page. No business
// state, routing, API requests, feature gates, or Stripe handlers are changed.
function initLandingMotion() {
  const root = document.querySelector(".marketing");
  if (!root) return;
  if (window.__advanceLandingMotionObserver) {
    window.__advanceLandingMotionObserver.disconnect();
    window.__advanceLandingMotionObserver = null;
  }
  const selector = [
    ".hero-copy", ".hero-control", ".proof-grid > div", ".section-intro",
    ".process-step", ".algorithm-copy", ".network-diagram", ".plan-card", ".support-project-card",
    ".private-copy", ".private-preview", ".max-promo-panel", ".command-item",
    ".marketing-footer .footer-grid > div"
  ].join(",");
  const items = Array.from(root.querySelectorAll(selector));
  if (!items.length) return;
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduceMotion || !("IntersectionObserver" in window)) {
    items.forEach((item) => item.classList.add("av-motion-visible"));
    return;
  }
  const perParent = new Map();
  items.forEach((item) => {
    item.classList.add("av-motion-item");
    const parent = item.parentElement;
    const index = perParent.get(parent) || 0;
    perParent.set(parent, index + 1);
    item.style.setProperty("--av-motion-delay", `${Math.min(index * 75, 300)}ms`);
  });
  document.body.classList.add("av-motion-ready");
  const observer = new IntersectionObserver((entries) => {
    entries.forEach((entry) => {
      if (!entry.isIntersecting) return;
      entry.target.classList.add("av-motion-visible");
      observer.unobserve(entry.target);
    });
  }, { root: null, rootMargin: "0px 0px -7% 0px", threshold: 0.12 });
  window.__advanceLandingMotionObserver = observer;
  items.forEach((item) => observer.observe(item));
}

function planCooldownLabel(minutes) {
  const value = Math.max(1, Number(minutes || 180));
  if (value === 60) return "every hour";
  if (value === 90) return "every 90 minutes";
  if (value % 60 === 0) return `every ${value / 60} ${value / 60 === 1 ? "hour" : "hours"}`;
  return `every ${value} minutes`;
}

function planCardDescription(id) {
  return ({
    free: "Start fair",
    gold: "For growing servers",
    diamond: "More creative control",
    max: "Full automation",
  })[id] || "Choose your plan";
}

function renderPlanCard(plan, context = "landing") {
  const billing = context === "billing";
  const current = Boolean(state.me) && String(state.me?.plan || "free") === plan.id;
  const price = Number(plan.price_cents || 0);
  const multiplier = Number(plan.max_multiplier || 2);
  const daily = Math.max(0, Number(plan.daily_push_limit ?? 3));
  const images = Math.max(1, Number(plan.max_images || 1));
  const cooldown = planCooldownLabel(plan.cooldown_minutes);
  const details = Array.isArray(plan.features) ? plan.features : [];
  // Keep the card's feature bullets aligned to the public backend catalog. Reach,
  // cooldown, daily limit and image count are shown in the summary rather than twice.
  const features = details.filter((item) => {
    const text = String(item || "");
    return !/^\s*\d+(?:\.\d+)?×\s*reach/i.test(text)
      && !/manual push every/i.test(text)
      && !/^\s*\d+\s+images?\b/i.test(text);
  });
  let action = "login()";
  let label = plan.id === "free" ? "Start Free" : "Start with Discord";
  let disabled = false;
  if (billing && current) {
    label = "Current plan";
    disabled = true;
  } else if (!billing && current) {
    label = "Open workspace";
    action = "location.hash='/dashboard'";
  } else if (billing && plan.id === "free" && state.me && state.me.plan !== "free") {
    label = "Manage downgrade";
    action = "openBillingPortal()";
  } else if (state.me && plan.id !== "free") {
    action = `startUpgrade('${plan.id}')`;
    label = `Choose ${plan.name}`;
  } else if (state.me && plan.id === "free") {
    label = "Open workspace";
    action = "location.hash='/dashboard'";
  }
  const isMax = plan.id === "max";
  const buttonClass = isMax ? "btn-max" : plan.id === "diamond" ? "btn-primary btn-diamond" : plan.id === "gold" ? "btn-primary btn-gold" : "btn-secondary";
  return `<article class="plan-card ${esc(plan.id)} ${current ? "current" : ""}" data-plan-card="${esc(plan.id)}">
    <div class="plan-topline"><span>${esc(plan.id === "max" ? "PREMIUM AUTOMATION" : plan.id === "diamond" ? "CREATIVE CONTROL" : plan.id === "gold" ? "GROWING COMMUNITIES" : "FAIR TRADES")}</span>${current ? '<span class="current-plan-pill">CURRENT</span>' : planBadge(plan.id)}</div>
    <h3>${esc(plan.name || planName(plan.id))}</h3><p class="plan-description">${esc(planCardDescription(plan.id))}</p>
    <div class="plan-price">${price === 0 ? "€0" : money(price)}<small>/ month</small></div>
    <div class="plan-summary-grid"><div><span>Reach</span><b>${multiplier.toLocaleString("en-US", { maximumFractionDigits: 2 })}×</b></div><div><span>Manual pushes</span><b>${daily} / 24h</b></div><div><span>Cooldown</span><b>${esc(cooldown)}</b></div><div><span>Images per ad</span><b>${images}</b></div></div>
    <ul class="plan-features">${features.map((feature) => `<li>${icon.check}<span>${esc(feature)}</span></li>`).join("")}</ul>
    <button class="btn ${buttonClass} plan-action" onclick="${action}" ${disabled ? 'disabled aria-disabled="true"' : ""}>${esc(label)} ${disabled ? "" : icon.arrow}</button>
  </article>`;
}

function renderPlanCards(context = "landing") {
  const id = context === "billing" ? "billingPlans" : "marketingPlans";
  const box = document.getElementById(id);
  if (!box) return;
  const plans = state.config?.plans?.length ? state.config.plans : DEFAULT_PLAN_CATALOG;
  box.innerHTML = plans.map((plan) => renderPlanCard(plan, context)).join("");
}

function renderMarketingPlans() { renderPlanCards("landing"); }

function supportProjectCard(context = "landing") {
  const billing = context === "billing";
  return `<section class="support-project-card ${billing ? "support-project-billing" : ""}" id="${billing ? "billingSupportProject" : "supportProject"}">
    <div class="support-project-icon">${icon.heart}</div>
    <div class="support-project-copy"><span class="eyebrow">BUILT WITH THE COMMUNITY</span><h3>Help support the project.</h3><p>Paid plans help cover hosting and ongoing development. You can also support AdVance by inviting the bot to a server and sharing the network with other communities.</p></div>
    <div class="support-project-actions"><a class="btn btn-secondary" href="${billing ? "#/upgrade" : "#plans"}" onclick="${billing ? "window.scrollTo({top:0,behavior:'smooth'})" : "document.getElementById('plans')?.scrollIntoView({behavior:'smooth',block:'start'});return false;"}">Explore plans ${icon.arrow}</a><a class="support-project-link" href="${esc(state.config?.bot_invite_url || window.ADVANCE_BOT_INVITE_URL || DEFAULT_PUBLIC_CONFIG.bot_invite_url)}" target="_blank" rel="noopener noreferrer">Invite AdVance ${icon.external}</a></div>
  </section>`;
}


function legalPage(type) {
  const pages = {
    terms: { title: "Terms of Service", eyebrow: "TERMS", sections: [
      ["1. Service", "AdVance helps eligible Discord communities prepare and distribute advertising campaigns to participating partner servers. Delivery depends on partner availability, permissions and available reach; a specific number of impressions or results is not guaranteed."],
      ["2. Accounts and content", "You must control the Discord account and servers you use. You are responsible for submitted images, links and copy, and must not submit illegal, deceptive, harmful, infringing or spam content. AdVance may reject or stop campaigns that violate these rules."],
      ["3. Plans and billing", "Paid plans are billed monthly through Stripe. Features and limits are determined by the plan shown on the website at the time of use. Changes to a plan may be prorated by Stripe. A cancellation normally stops the next renewal; paid access can remain active through the current paid period."],
      ["4. Availability and liability", "The service is provided on an as-available basis. Network delivery may be delayed or unavailable due to Discord, hosting, payment-provider or partner-server issues. Nothing in these terms limits liability where applicable law does not permit that limitation."],
      ["5. Contact and changes", "Questions about these terms: [Add the operator's contact email]. The operator may update these terms; the effective date below must be updated when material changes are made."]
    ] },
    imprint: { title: "Impressum", eyebrow: "LEGAL NOTICE", sections: [
      ["Information pursuant to § 5 DDG", "Operator responsible for this website:"],
      ["Operator", "[Full legal name or registered business name]<br>[Street and house number]<br>[Postcode and city]<br>[Country]"],
      ["Contact", "Email: [Contact email]<br>Telephone: [Telephone number, if provided]"],
      ["Responsible for content", "[Name and address of the person responsible for content, where legally required]"],
      ["Notice", "The bracketed fields above are placeholders and must be replaced with the actual operator and contact details before the public site is relied on as a legal imprint."]
    ] },
    privacy: { title: "Privacy Notice", eyebrow: "DATA PROTECTION", sections: [
      ["Controller", "[Full legal name and contact details of the operator] is responsible for processing personal data through AdVance."],
      ["Data processed", "When you sign in with Discord, AdVance processes your Discord user identifier, username, avatar, managed-server information and, where requested and returned by Discord OAuth, email address. AdVance stores campaign settings, ad placements, subscription status and billing identifiers needed to provide the service. Ordinary ad images are temporarily processed and then referenced through the Discord attachments created at publication; AdVance deletes its temporary copies after a successful publish. Source image bytes are retained only for active MAX AutoPublish campaigns. Private Ad checkout uploads are temporary and removed after the first successful publication, or no later than seven days after upload; failed and abandoned checkouts are cleaned up earlier."],
      ["Service providers and retention", "Discord provides authentication and community services; Stripe processes subscription payments. Hosting and database providers operate the application. Records are retained for as long as needed to run the service, comply with legal obligations and resolve disputes. [Add precise retention periods and processor details.]"],
      ["Your rights and contact", "Depending on applicable law, you may have rights to access, rectify, erase, restrict or object to processing, and to lodge a complaint with a supervisory authority. Contact: [Privacy contact email]. This notice must be completed and checked against the live implementation before publication."]
    ] }
  };
  const page = pages[type] || pages.terms;
  setApp(`${publicNav()}<main class="legal-page shell"><a href="#/" class="legal-back">← Back to AdVance</a><span class="eyebrow">${page.eyebrow}</span><h1>${page.title}</h1><p class="legal-updated">Effective date: 21 October 2026</p>${page.sections.map(([heading,body])=>`<section class="legal-section"><h2>${heading}</h2><p>${body}</p></section>`).join("")}<a class="btn btn-secondary" href="#/">Return to website ${icon.arrow}</a></main><footer class="legal-footer"><div class="shell"><span>© 2026 AdVance</span><a href="#/terms">Terms of Service</a><a href="#/imprint">Impressum</a><a href="#/privacy">Privacy</a></div></footer><div id="toastHost" class="toast-host"></div>`);
}

function initTheme() { document.body.classList.toggle("theme-dark", localStorage.getItem("advance_theme") === "dark"); }
function toggleTheme() { const dark=!document.body.classList.contains("theme-dark"); document.body.classList.toggle("theme-dark",dark); localStorage.setItem("advance_theme",dark?"dark":"light"); }
function dashboardShell(active, body) {
  const nav = [
    ["dashboard", "Overview", icon.grid],
    ["servers", "Server", icon.server],
    ["create", "Configure Ad", icon.megaphone],
    ["ads", "Ads", icon.chart],
    ["private", "Private Ads", icon.spark],
    ["upgrade", "Plans & Billing", icon.spark],
  ];
  return `<div class="dashboard-app"><aside class="sidebar"><div class="sidebar-top">${brand()}<button class="mobile-close" onclick="toggleSidebar(false)">${icon.close}</button></div><div class="sidebar-label">WORKSPACE</div><nav class="side-nav">${nav.map(([id, label, ico]) => `<a class="${active === id ? "active" : ""}" href="#/${id}">${ico}<span>${label}</span></a>`).join("")}</nav><div class="sidebar-label spaced">ACCOUNT</div><nav class="side-nav"><a class="${active === "settings" ? "active" : ""}" href="#/settings">${icon.settings}<span>Settings</span></a><a href="#/">${icon.arrow}<span>Website</span></a></nav><div class="sidebar-bottom"><div class="sidebar-live"><span class="status-dot"></span><div><b>AdVance</b><small>Backend connected</small></div></div><button class="btn btn-secondary sidebar-logout" onclick="logout()">Sign out ${icon.logout}</button></div></aside><div class="dashboard-main"><header class="dashboard-topbar"><button class="mobile-menu" onclick="toggleSidebar(true)">${icon.grid}</button><div class="crumb"><span>AdVance</span><i>/</i><b>${esc(active === "create" ? "Configure Ad" : active === "upgrade" ? "Plans & Billing" : active === "settings" ? "Settings" : active === "dashboard" ? "Overview" : active[0].toUpperCase() + active.slice(1))}</b></div><div class="account-menu"><button class="theme-toggle" onclick="toggleTheme()" aria-label="Toggle theme"><span>☼</span></button><span class="account-plan">${planBadge(state.me?.plan || "free")}</span><div class="user-pill"><span class="avatar">${avatar()}</span><div><b>${esc(state.me?.username || "Discord User")}</b><small>Discord account</small></div></div></div></header><main class="dashboard-content">${body}</main></div></div><div id="toastHost" class="toast-host"></div>`;
}

function emptyState(title, text, buttonText, href) {
  return `<div class="empty-state"><div class="empty-icon">${icon.spark}</div><h3>${esc(title)}</h3><p>${esc(text)}</p>${buttonText ? `<a class="btn btn-primary compact" href="${href}">${esc(buttonText)} ${icon.arrow}</a>` : ""}</div>`;
}

async function dashboard() {
  setApp(dashboardShell("dashboard", `<div class="page-head"><div><span class="eyebrow">WORKSPACE</span><h1>Your AdVance workspace.</h1><p>Manage connected Discord servers, ads, reach and plans from one workspace.</p></div><div class="page-actions"><a class="btn btn-primary compact" href="#/create">Configure Ad ${icon.arrow}</a><a class="btn btn-secondary compact" href="#/servers">Check server</a></div></div><div id="dashboardBody" class="loading-panel">Loading live data…</div>`));
  try {
    const [servers, campaigns, activeAds, privateQuote] = await Promise.all([
      api("/api/servers"), api("/api/campaigns"), api("/api/network/active-ads"),
      api("/api/private-ads/quote", { method: "POST", body: JSON.stringify({ requested_reach: 1 }) }).catch(() => null)
    ]);
    state.servers = servers; state.campaigns = campaigns; state.activeAds = activeAds; state.privateQuote = privateQuote;
    renderDashboardBody();
  } catch (error) {
    document.getElementById("dashboardBody").innerHTML = emptyState("Workspace unavailable", error.message, "Back to website", "#/ ");
  }
}

function dashboardReachChart() {
  const rows = state.campaigns.filter((c) => c.created_at).slice(0, 8).reverse();
  if (rows.length < 2) {
    const message = rows.length === 1
      ? "One campaign is recorded. Launch another campaign to reveal a useful trend."
      : "Once campaigns deliver reach, the recorded results will appear here.";
    return `<div class="chart-empty"><div><b>${rows.length ? "Your trend is getting started" : "No delivery trend yet"}</b>${esc(message)}</div></div>`;
  }
  const width = 560, height = 178, left = 18, right = 18, top = 14, bottom = 22;
  const values = rows.map((row) => Math.max(0, Number(row.delivered_reach || 0)));
  const max = Math.max(...values, 1);
  const usableW = width - left - right, usableH = height - top - bottom;
  const points = values.map((value, i) => ({
    x: left + usableW * i / (values.length - 1),
    y: top + usableH - (value / max) * usableH,
    value,
    label: new Date(rows[i].created_at).toLocaleDateString("en-US", { month: "short", day: "numeric" })
  }));
  const line = points.map((point, i) => `${i ? "L" : "M"}${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(" ");
  const area = `${line} L${points[points.length - 1].x.toFixed(1)},${(height-bottom).toFixed(1)} L${points[0].x.toFixed(1)},${(height-bottom).toFixed(1)} Z`;
  const grid = [0, .5, 1].map((part) => {
    const y = top + usableH * part;
    return `<line class="chart-grid" x1="${left}" y1="${y}" x2="${width-right}" y2="${y}" />`;
  }).join("");
  const circles = points.map((point) => `<circle class="chart-point" cx="${point.x.toFixed(1)}" cy="${point.y.toFixed(1)}" r="4"><title>${point.label}: ${point.value.toLocaleString("en-US")} delivered reach</title></circle>`).join("");
  const labels = [points[0], points[Math.floor((points.length - 1) / 2)], points[points.length - 1]]
    .map((point) => `<span>${esc(point.label)}</span>`).join("");
  const latest = values[values.length - 1].toLocaleString("en-US");
  return `<div class="chart-summary"><strong>${latest}</strong><span>delivered reach · latest campaign</span></div><svg class="reach-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Recorded delivered reach for recent campaigns"><defs><linearGradient id="advanceChartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stop-color="var(--accent)" stop-opacity=".22"/><stop offset="100%" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>${grid}<path class="chart-area" d="${area}"/><path class="chart-line" d="${line}"/>${circles}</svg><div class="chart-caption-row">${labels}</div>`;
}

function renderDashboardBody() {
  const active = state.campaigns.filter((c) => c.status === "active").length;
  const delivered = state.campaigns.reduce((sum, c) => sum + Number(c.delivered_reach || 0), 0);
  const clicks = state.campaigns.reduce((sum, c) => sum + Number(c.clicks || 0), 0);
  const ready = state.servers.filter((s) => s.ad_channel_ready && s.eligible && s.bot_installed && s.enabled).length;
  const recent = state.campaigns.slice(0, 5);
  const attention = state.servers.filter((s) => !s.ad_channel_ready || !s.eligible || !s.bot_installed || !s.enabled);
  document.getElementById("dashboardBody").innerHTML = `<div class="kpi-grid"><div class="kpi"><span>Connected servers</span><strong>${state.servers.length}</strong><small>${ready} ready for ads</small></div><div class="kpi"><span>Active ads</span><strong>${active}</strong><small>Currently live</small></div><div class="kpi"><span>Delivered reach</span><strong>${delivered.toLocaleString("en-US")}</strong><small>From stored placements</small></div><div class="kpi"><span>Clicks</span><strong>${clicks.toLocaleString("en-US")}</strong><small>Measured by AdVance</small></div></div>
    <div class="insights-grid"><section class="insight-panel"><div class="insight-heading"><div><span class="eyebrow">PERFORMANCE</span><h2>Delivered reach by campaign</h2><p>Recorded placements only · no estimated or sample metrics</p></div><span class="insight-pill">LIVE DATA</span></div>${dashboardReachChart()}</section><section class="insight-panel wallet-panel"><span class="eyebrow">PRIVATE AD WALLET</span><h2 style="font:700 18px Manrope,sans-serif;margin:8px 0 0">Included credits</h2><div class="wallet-value">${state.privateQuote && Number.isFinite(Number(state.privateQuote.free_credits_remaining)) ? Number(state.privateQuote.free_credits_remaining) : "—"}</div><div class="wallet-label">Unused Private Ad credits on your current subscription.</div><div class="wallet-plan"><span>${esc(planName(state.me?.plan || "free"))} plan</span>${planBadge(state.me?.plan || "free")}</div><a class="wallet-link" href="#/private">Create a Private Ad ${icon.arrow}</a></section></div>
    ${attention.length ? `<section class="attention-panel"><div><span class="eyebrow">ATTENTION</span><h2>${attention.length} server${attention.length === 1 ? "" : "s"} still needs attention.</h2><p>AdVance blocks ads until minimum size, bot permissions and channel visibility pass the live check.</p></div><a class="btn btn-secondary compact" href="#/servers">Review issues ${icon.arrow}</a></section>` : ""}
    <div class="dash-two-col"><section class="panel"><div class="panel-header"><div><span class="eyebrow">SERVER</span><h2>Your communities</h2></div><a class="text-link" href="#/servers">View all ${icon.arrow}</a></div><div class="server-list">${state.servers.length ? state.servers.slice(0, 5).map(serverRow).join("") : emptyState("No managed server yet", "Install AdVance on a Discord server you manage.", "Add bot", state.config?.bot_invite_url || "#")}</div></section>
    <section class="panel"><div class="panel-header"><div><span class="eyebrow">ADS</span><h2>Recent activity</h2></div><a class="text-link" href="#/ads">All ads ${icon.arrow}</a></div><div class="activity-list activity-ticker">${recent.length ? recent.map(campaignRowCompact).join("") : emptyState("No ads yet", "Create your first network ad.", "Configure Ad", "#/create")}</div></section></div>
    <section class="panel"><div class="panel-header"><div><span class="eyebrow">NETWORK FEED</span><h2>Active placements</h2></div><span class="subtle">${state.activeAds.length} live</span></div><div class="placement-list">${state.activeAds.length ? state.activeAds.slice(0, 8).map(placementRow).join("") : `<div class="compact-empty">No active placements stored.</div>`}</div></section>`;
}

function serverRow(s) {
  const ready = Boolean(s.ad_channel_ready && s.eligible && s.bot_installed && s.enabled);
  const label = !s.bot_installed ? "Bot missing" : !s.eligible ? `Below ${Number(state.config?.min_members || 50).toLocaleString("en-US")}` : !s.ad_channel_ready ? "Check pending" : !s.enabled ? "Not active" : "Ready";
  const tone = ready ? "good" : !s.bot_installed ? "warn" : "muted";
  return `<div class="list-row"><div class="list-icon server-icon">${icon.server}</div><div class="row-main"><b>${esc(s.name)}</b><small>${Number(s.member_count).toLocaleString("en-US")} members · ${s.ad_channel_name ? `#${esc(s.ad_channel_name)}` : "No ad channel"}</small></div>${statusBadge(tone, label)}<button class="icon-button" onclick="openReadiness('${esc(s.id)}')" aria-label="Check server">${icon.arrow}</button></div>`;
}

function campaignRowCompact(c) {
  const delivered = Number(c.delivered_reach || 0);
  const requested = Number(c.requested_reach || 0);
  const percent = requested ? Math.min(100, Math.round((delivered / requested) * 100)) : 0;
  return `<div class="activity-item"><div><b>#${Number(c.id)} · ${esc(c.title)}</b><small>${esc(c.guild_name)} · ${esc(c.kind)} · ${esc(c.status)}</small></div><div class="activity-metric"><span>${delivered.toLocaleString("en-US")} / ${requested.toLocaleString("en-US")}</span><div class="mini-progress"><i style="width:${percent}%"></i></div></div></div>`;
}

function placementRow(p) {
  return `<div class="placement"><div class="placement-dot"></div><div class="row-main"><b>${esc(p.title)}</b><small>${esc(p.source_name)} → ${esc(p.target_name)} · #${esc(p.target_channel_name || "ad-channel")}</small></div><div class="placement-meta"><strong>${Number(p.target_audience || 0).toLocaleString("en-US")}</strong><span>${p.posted_at ? new Date(p.posted_at).toLocaleDateString("en-US") : "—"}</span></div></div>`;
}

async function serversPage() {
  state.servers = await api("/api/servers").catch(() => []);
  const min = Number(state.config?.min_members || 50);
  setApp(dashboardShell("servers", `<div class="page-head"><div><span class="eyebrow">SERVER</span><h1>Your Discord servers.</h1><p>Every server gets a readiness check. Ads cannot start until all requirements are met.</p></div><div class="page-actions"><a class="btn btn-primary compact" href="#/create">Configure Ad ${icon.arrow}</a><a class="btn btn-secondary compact" href="${esc(state.config?.bot_invite_url || "#")}" target="_blank" rel="noopener">Add bot ${icon.external}</a></div></div><div class="notice-bar">${icon.shield}<div><b>Current rules: ${min.toLocaleString("en-US")}+ members</b><small>The ad channel must allow View Channel, Send Messages, Embed Links and Create Invite. @everyone must be able to see it.</small></div></div><section class="panel"><div class="panel-header"><div><span class="eyebrow">READINESS</span><h2>${state.servers.length} Server</h2></div><button class="text-button" onclick="reloadServers()">Recheck ${icon.arrow}</button></div><div class="server-cards">${state.servers.length ? state.servers.map(serverCard).join("") : emptyState("No managed servers", "Sign in with Discord and install AdVance on a server you manage.", "Add bot", state.config?.bot_invite_url || "#")}</div></section>`));
}

function serverCard(s) {
  const ready = Boolean(s.ad_channel_ready && s.eligible && s.bot_installed && s.enabled);
  let stateText = ready ? "READY" : !s.bot_installed ? "BOT MISSING" : !s.eligible ? "TOO SMALL" : !s.enabled ? "NOT ACTIVE" : "CHECKING";
  const detail = s.readiness_problems?.length ? s.readiness_problems[0] : !s.eligible ? `At least ${Number(state.config?.min_members || 50).toLocaleString("en-US")} members are required.` : ready ? "All checks passed." : "Further checks required.";
  const invite = state.config?.bot_invite_url || window.ADVANCE_BOT_INVITE_URL || "#";
  return `<article class="server-card ${ready ? "ready" : "attention"}"><div class="server-card-top"><div class="server-mark">${icon.server}</div><div><h3>${esc(s.name)}</h3><span>${Number(s.member_count).toLocaleString("en-US")} members</span></div>${statusBadge(ready ? "good" : "warn", stateText)}</div><div class="server-card-grid"><div><small>Ad channel</small><b>${s.ad_channel_name ? `#${esc(s.ad_channel_name)}` : "Not configured"}</b></div><div><small>Admin role</small><b>${s.admin_role_name ? `@${esc(s.admin_role_name)}` : "Admins only"}</b></div><div><small>Max. reach</small><b>${maxReach(s, state.me?.plan || "free").toLocaleString("en-US")}</b></div></div><div class="server-card-note ${ready ? "ok" : "issue"}">${icon.shield}<span>${esc(detail)}</span></div><div class="server-card-actions"><button class="btn btn-secondary compact" onclick="openChannelSetup('${esc(s.id)}')">Ad channel</button><button class="btn btn-secondary compact" onclick="openRoleSetup('${esc(s.id)}')">Admin role</button><button class="btn btn-ghost compact" onclick="openReadiness('${esc(s.id)}')">Check ${icon.arrow}</button>${!s.bot_installed ? `<a class="btn btn-primary compact" href="${esc(invite)}" target="_blank" rel="noopener">Add bot ${icon.external}</a>` : ready ? `<a class="btn btn-primary compact" href="#/create">Configure Ad ${icon.arrow}</a>` : ""}</div></article>`;
}

async function reloadServers() {
  state.servers = await api("/api/servers").catch(() => []);
  showToast("Server check updated.", "success");
  serversPage();
}

async function openReadiness(guildId) {
  try {
    let result;
    try {
      result = await api(`/api/servers/${guildId}/readiness`, { timeout: 8000 });
    } catch (error) {
      // Older live API revisions did not expose /readiness. Build the same audit
      // from the already-supported /api/servers response instead of showing 404.
      if (!String(error.message || "").includes("(404)")) throw error;
      const server = state.servers.find((item) => item.id === guildId) || (await api("/api/servers")).find((item) => item.id === guildId);
      if (!server) throw error;
      const problems = [...(server.readiness_problems || [])];
      if (!server.bot_installed) problems.unshift("AdVance is not installed on this server.");
      if (!server.eligible) problems.push(`This server needs at least ${Number(state.config?.min_members || 50).toLocaleString("en-US")} members.`);
      if (!server.enabled) problems.push("AdVance setup is not enabled yet.");
      result = {
        guild_name: server.name,
        member_count: server.member_count,
        min_members: Number(state.config?.min_members || 50),
        ad_channel_name: server.ad_channel_name,
        ready: Boolean(server.ad_channel_ready && server.eligible && server.bot_installed && server.enabled),
        publicly_visible: Boolean(server.publicly_visible),
        missing_bot_permissions: server.missing_bot_permissions || [],
        problems,
      };
    }
    const permissions = result.missing_bot_permissions?.length ? result.missing_bot_permissions.map((x) => `<li>${esc(x)}</li>`).join("") : `<li>No missing bot permissions</li>`;
    const problems = result.problems?.length ? result.problems.map((x) => `<li>${esc(x)}</li>`).join("") : `<li>No problems found.</li>`;
    const publicState = result.publicly_visible ? statusBadge("good", "Publicly visible") : statusBadge("danger", "Hidden from @everyone");
    openModal(`<span class="eyebrow">SERVER CHECK</span><h2>${esc(result.guild_name)}</h2><p>This check comes live from Discord and determines whether AdVance can use the server for ads.</p><div class="audit-grid"><div><small>members</small><strong>${Number(result.member_count).toLocaleString("en-US")}</strong></div><div><small>Minimum size</small><strong>${Number(result.min_members).toLocaleString("en-US")}</strong></div><div><small>Ad channel</small><strong>${esc(result.ad_channel_name ? `#${result.ad_channel_name}` : "Not set")}</strong></div><div><small>Status</small><strong>${result.ready ? "READY" : "NOT READY"}</strong></div></div><div class="audit-section"><div class="audit-title"><b>Channel visibility</b>${publicState}</div><p>${result.publicly_visible ? "@everyone can see the ad channel." : "@everyone cannot see the ad channel. Open channel permissions and enable View Channel for @everyone."}</p></div><div class="audit-section"><div class="audit-title"><b>Missing bot permissions</b></div><ul class="audit-list">${permissions}</ul></div><div class="audit-section"><div class="audit-title"><b>Other issues</b></div><ul class="audit-list">${problems}</ul></div><div class="modal-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
  } catch (e) { showToast(e.message, "error"); }
}

async function openChannelSetup(guildId) {
  try {
    const channels = await api(`/api/servers/${guildId}/channels`);
    const ready = channels.filter((c) => c.ready);
    const options = channels.map((c) => `<option value="${c.id}" ${c.ready ? "" : "disabled"}>#${esc(c.name)}${c.ready ? "" : " — NOT READY"}</option>`).join("");
    const issues = channels.filter((c) => !c.ready).slice(0, 6).map((c) => `<div class="channel-issue"><b>#${esc(c.name)}</b><small>${esc((c.problems || []).join(" "))}</small></div>`).join("");
    openModal(`<span class="eyebrow">SERVER CONFIGURATION</span><h2>Choose ad channel</h2><p>The selected channel must be visible to @everyone and provide all required bot permissions.</p><label class="field"><span>Advertising Channel</span><select id="modalChannel" ${ready.length ? "" : "disabled"}>${ready.length ? options : `<option>No ready channel found</option>`}</select></label>${issues ? `<div class="modal-subsection"><small>Why other channels are not selectable</small>${issues}</div>` : ""}<div class="modal-actions"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>${ready.length ? `<button class="btn btn-primary" onclick="submitChannelSetup('${esc(guildId)}')">Save channel ${icon.check}</button>` : `<button class="btn btn-secondary" onclick="closeModal()">Check permissions</button>`}</div>`);
  } catch (e) { showToast(e.message, "error"); }
}

async function submitChannelSetup(guildId) {
  const channelId = document.getElementById("modalChannel")?.value;
  if (!channelId) return;
  try { await api(`/api/servers/${guildId}/setup-channel`, { method: "POST", body: JSON.stringify({ channel_id: channelId }) }); closeModal(); showToast("Ad channel saved. The live check will update immediately.", "success"); await reloadServers(); }
  catch (e) { showToast(e.message, "error"); }
}

async function openRoleSetup(guildId) {
  try {
    const roles = await api(`/api/servers/${guildId}/roles`);
    openModal(`<span class="eyebrow">PERMISSIONS</span><h2>AdVance-Admin role</h2><p>The role controls who can create ads. The server owner and administrators always remain allowed.</p><label class="field"><span>Role</span><select id="modalRole">${roles.map((r) => `<option value="${r.id}">@${esc(r.name)}</option>`).join("") || `<option disabled>No suitable role available</option>`}</select></label><div class="modal-actions"><button class="btn btn-secondary" onclick="closeModal()">Cancel</button>${roles.length ? `<button class="btn btn-primary" onclick="submitRoleSetup('${esc(guildId)}')">Save role ${icon.check}</button>` : ""}</div>`);
  } catch (e) { showToast(e.message, "error"); }
}

async function submitRoleSetup(guildId) {
  const roleId = document.getElementById("modalRole")?.value;
  if (!roleId) return;
  try { await api(`/api/servers/${guildId}/setup-role`, { method: "POST", body: JSON.stringify({ role_id: roleId }) }); closeModal(); showToast("AdVance admin role saved.", "success"); await reloadServers(); }
  catch (e) { showToast(e.message, "error"); }
}

async function createPage() {
  activeCreativeLayout = defaultCreativeLayout("classic"); activeLayoutElement = "title";
  state.servers = await api("/api/servers").catch(() => []);
  const ready = state.servers.filter((s) => s.ad_channel_ready && s.eligible && s.bot_installed && s.enabled);
  const plan = state.me?.plan || "free";
  const maxImages = Math.max(1, Number(planById(plan)?.max_images || (plan === "free" ? 1 : plan === "gold" ? 2 : 5)));
  const premium = plan !== "free";
  const diamondPlus = ["diamond", "max"].includes(plan);
  const maxPlan = plan === "max";
  const defaultAccent = plan === "gold" ? "#D6A64F" : diamondPlus ? "#6EA8FF" : "#635BFF";
    setApp(dashboardShell("create", `
    <div class="page-head"><div><span class="eyebrow">CONFIGURE AD</span><h1>Build an ad people can actually see.</h1><p>Create a large Discord-native ad card with real images, clear branding and a live preview.</p></div><a class="btn btn-secondary compact" href="#/servers">Manage servers ${icon.arrow}</a></div>
    ${!ready.length ? `<section class="attention-panel strong"><div><span class="eyebrow">NOT READY</span><h2>No approved server is available.</h2><p>Check minimum size, ad-channel visibility and bot permissions in Servers.</p></div><a class="btn btn-primary compact" href="#/servers">Check server ${icon.arrow}</a></section>` : ""}
    <div class="builder-grid builder-grid-premium">
      <section class="builder-main panel">
        <div class="panel-header"><div><span class="eyebrow">01 · CONTENT</span><h2>Ad content</h2></div>${planBadge(plan)}</div>
        <form id="createForm" class="form-grid">
          <label class="field"><span>Server</span><select id="createGuild" ${ready.length ? "" : "disabled"}>${ready.length ? ready.map((s) => `<option value="${s.id}">${esc(s.name)} · ${Number(s.member_count).toLocaleString("en-US")} members</option>`).join("") : "<option>No ready server</option>"}</select></label>
          <label class="field"><span>Requested reach</span><input id="createReach" type="number" min="1" step="1" value="${ready[0] ? Math.min(100, maxReach(ready[0], plan)) : 1}" ${ready.length ? "" : "disabled"} required><small id="createLimit">${ready[0] ? `Maximum: ${maxReach(ready[0], plan).toLocaleString("en-US")}` : "—"}</small></label>
          <label class="field full"><span>Headline</span><input id="createTitle" maxlength="80" placeholder="What should people notice first?" required></label>
          <label class="field full"><span>Ad text</span><textarea id="createText" maxlength="1000" rows="5" placeholder="Explain why your community is worth joining." required></textarea></label>
          <div class="field full"><span>Images <strong class="image-count" id="imageCount">0 / ${maxImages}</strong></span>
            <div class="upload-zone" id="uploadZone" tabindex="0"><input id="createImages" type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple ${ready.length ? "" : "disabled"}><div class="upload-icon">${icon.megaphone}</div><b>Drop images here</b><small>or click to browse · up to ${maxImages} images · 8 MB each</small><div class="upload-hint">No URLs. Just drag your files in.</div></div>
            <div id="imagePreviewList" class="image-preview-list"></div>
          </div>
          <div class="premium-box full ${premium ? "" : "locked"}">
            <div class="premium-box-head"><div><span class="eyebrow">PREMIUM CREATIVE</span><h3>Design controls by plan</h3></div>${planBadge(plan)}</div>
            <section class="creative-tier creative-tier-gold">
              <div class="creative-tier-heading"><span class="creative-tier-pill gold-pill">GOLD</span><div><b>Brand your ad</b><small>Custom badge and custom embed/accent color.</small></div></div>
              <div class="form-grid premium-grid">
                <label class="field"><span>Custom badge ${!premium ? "<em>Gold+</em>" : ""}</span><input id="createBadge" maxlength="32" placeholder="e.g. VERIFIED COMMUNITY" ${premium ? "" : "disabled"}></label>
                <label class="field"><span>Embed/accent color ${!premium ? "<em>Gold+</em>" : ""}</span><input id="createAccent" type="color" value="${defaultAccent}" ${premium ? "" : "disabled"}></label>
                <label class="field"><span>Bold keywords <em>Gold+</em></span><input id="createBoldWords" maxlength="240" placeholder="e.g. events, giveaways" ${premium ? "" : "disabled"}><small>Comma-separated words appear in bold.</small></label>
                <label class="field"><span>Basic text size <em>Gold+</em></span><input id="createTextScale" type="range" min="0.9" max="1.2" step="0.05" value="1" ${premium ? "" : "disabled"}><small>Scale: <b id="createTextScaleValue">100%</b></small></label>
              </div>
            </section>
            <section class="creative-tier creative-tier-max ${maxPlan ? "" : "tier-locked"}">
              <div class="creative-tier-heading"><span class="creative-tier-pill max-pill">MAX EXCLUSIVE</span><div><b>Automation &amp; destination links</b><small>Individual target URL and automatic republishing every 3 hours.</small></div>${maxPlan ? "" : "<em>MAX only</em>"}</div>
              <div class="form-grid premium-grid">
                <label class="field"><span>Visit Server target <em>MAX</em></span><input id="createVisitServerUrl" type="url" placeholder="Default: your server invite" ${maxPlan ? "" : "disabled"}><small>Custom target for the first button. Leave empty to use your configured server invite.</small></label>
                <label class="field"><span>Main action target <em>MAX</em></span><input id="createCtaUrl" type="url" placeholder="https://example.com/join" ${maxPlan ? "" : "disabled"}><small>Custom target for the main Join Server button. Leave empty to use tracked AdVance routing.</small></label>
                <label class="field full"><span>Add Friend target <em>MAX</em></span><input id="createAddFriendUrl" type="url" placeholder="Default: your Discord profile" ${maxPlan ? "" : "disabled"}><small>Custom target for the third button. Leave empty to use the ad creator's Discord profile.</small></label>
                <label class="field full creative-auto-publish"><span><input id="createAutoPublish" type="checkbox" ${maxPlan ? "" : "disabled"}> Enable automatic republishing every 3 hours</span><small>MAX only. A manual push cooldown still applies to manual pushes.</small></label>
              </div>
            </section>
            <div class="premium-feature-line">${icon.check}<span>Free: standard design, 1 image and Discord user avatar. Gold adds badge, accent color, bold keywords, 90–120% text size and a 2-image gallery. Diamond unlocks the poster editor for positioning, resizing, per-element font size, hide/show and up to 5 clickable gallery images. MAX adds individual button target URLs and automatic republishing every 3 hours.</span></div>
          </div>
          <div class="form-footer full"><span class="form-hint">Your browser uploads the actual image files to AdVance. The same plan cooldown applies to new launches and manual pushes; the backend checks it before publishing.</span><button class="btn btn-primary" type="submit" ${ready.length ? "" : "disabled"}>Create & launch ad ${icon.arrow}</button></div>
        </form>
      </section>
      <aside class="builder-side builder-side-preview">
        <div class="preview-panel preview-panel-large"><div class="preview-label">LIVE DISCORD PREVIEW · DRAG ELEMENTS ON DIAMOND/MAX</div><div id="discordAdPreview" class="discord-ad-preview"></div></div>
        ${layoutEditorMarkup(plan,"create")}
        <div class="side-info"><span class="eyebrow">YOUR LIMIT</span><strong id="sideLimit">${ready[0] ? maxReach(ready[0], plan).toLocaleString("en-US") : "—"}</strong><small>Maximum requested reach for the selected server and plan.</small></div>
        <div class="side-info"><span class="eyebrow">IMAGE LIMIT</span><strong>${maxImages}</strong><small>${plan === "free" ? "Free plan: 1 image." : plan === "gold" ? "Gold plan: up to 2 images." : "Diamond and MAX: up to 5 images."}</small></div>
      </aside>
    </div>`));
  if (!ready.length) return;
  document.getElementById("createGuild").addEventListener("change", updateCreateLimits);
  document.getElementById("createReach").addEventListener("input", renderAdPreview);
  document.getElementById("createTitle").addEventListener("input", renderAdPreview);
  document.getElementById("createText").addEventListener("input", renderAdPreview);
  document.getElementById("createBadge")?.addEventListener("input", renderAdPreview);
  document.getElementById("createAccent")?.addEventListener("input", renderAdPreview);
  document.getElementById("createCtaUrl")?.addEventListener("input", renderAdPreview);
  const updateTextScale=()=>{const scale=document.getElementById("createTextScale");const out=document.getElementById("createTextScaleValue");if(out&&scale)out.textContent=`${Math.round(Number(scale.value)*100)}%`;renderAdPreview();};
  document.getElementById("createTextScale")?.addEventListener("input", updateTextScale);
  document.getElementById("createBoldWords")?.addEventListener("input", renderAdPreview);
  const fileInput=document.getElementById("createImages"), zone=document.getElementById("uploadZone");
  const syncFiles=(files)=>{ const selected=Array.from(files).filter(f=>f.type.startsWith("image/")).slice(0,maxImages); const dt=new DataTransfer(); selected.forEach(f=>dt.items.add(f)); fileInput.files=dt.files; renderImageList(); renderAdPreview(); if(files.length>maxImages) showToast(`Your ${planName(plan)} plan allows ${maxImages} images per ad.`,"error"); };
  fileInput.addEventListener("change",()=>syncFiles(fileInput.files));
  ["dragenter","dragover"].forEach(evt=>zone.addEventListener(evt,e=>{e.preventDefault();zone.classList.add("dragging");}));
  ["dragleave","drop"].forEach(evt=>zone.addEventListener(evt,e=>{e.preventDefault();zone.classList.remove("dragging");}));
  zone.addEventListener("drop",e=>syncFiles(e.dataTransfer.files));
  document.getElementById("createForm").addEventListener("submit", submitCreate);
  document.getElementById("discordAdPreview")?.addEventListener("click", (event)=>{const target=event.target.closest(".gallery-image-open");if(!target)return;const url=target.dataset.imageUrl;if(!url)return;let modal=document.getElementById("adGalleryLightbox");if(!modal){modal=document.createElement("div");modal.id="adGalleryLightbox";modal.className="ad-gallery-lightbox";modal.innerHTML='<button type="button" class="ad-gallery-close" aria-label="Close image">×</button><img alt="Ad image enlarged">';document.body.appendChild(modal);modal.addEventListener("click",e=>{if(e.target===modal||e.target.closest(".ad-gallery-close"))modal.classList.remove("open");});}modal.querySelector("img").src=url;modal.classList.add("open");});
  renderImageList(); updateCreateLimits(); renderAdPreview();
  initLayoutEditor("create","discordAdPreview",diamondPlus); syncLayoutEditorControls("create");
}

function getCreateFiles(){ return Array.from(document.getElementById("createImages")?.files || []); }
function renderImageList(){ const host=document.getElementById("imagePreviewList"); if(!host) return; const files=getCreateFiles(); const count=document.getElementById("imageCount"); if(count) { const p=state.me?.plan||"free"; count.textContent=`${files.length} / ${Number(planById(p)?.max_images || (p==="free"?1:p==="gold"?2:5))}`; } host.innerHTML=files.map((file,i)=>`<div class="image-preview-item"><img src="${URL.createObjectURL(file)}" alt="Selected image ${i+1}"><span>${esc(file.name)}</span><button type="button" onclick="removeCreateImage(${i})">×</button></div>`).join(""); }
function removeCreateImage(index){ const input=document.getElementById("createImages"); if(!input) return; const dt=new DataTransfer(); getCreateFiles().forEach((f,i)=>{if(i!==index)dt.items.add(f)}); input.files=dt.files; renderImageList(); renderAdPreview(); }


function updateCreateLimits() {
  const server=state.servers.find(x=>x.id===document.getElementById("createGuild")?.value), plan=state.me?.plan||"free", limit=maxReach(server,plan);
  const reach=document.getElementById("createReach"); if(reach) reach.max=limit||1;
  if(document.getElementById("createLimit")) document.getElementById("createLimit").textContent=`Maximum: ${limit.toLocaleString("en-US")}`;
  if(document.getElementById("sideLimit")) document.getElementById("sideLimit").textContent=limit.toLocaleString("en-US"); renderAdPreview();
}
function renderAdPreview(){
  const host=document.getElementById("discordAdPreview");if(!host)return;
  const plan=state.me?.plan||"free";const files=getCreateFiles();
  const title=document.getElementById("createTitle")?.value||"Your headline appears here";
  const textValue=document.getElementById("createText")?.value||"Your ad text will appear here";
  const badgeValue=(document.getElementById("createBadge")?.value||"").trim();
  const reach=Number(document.getElementById("createReach")?.value||1);
  const accent=document.getElementById("createAccent")?.value||"#635BFF";
  const buttonColor=accent;
  const textScale=Number(document.getElementById("createTextScale")?.value||1);
  const boldWords=(document.getElementById("createBoldWords")?.value||"").split(",").map(w=>w.trim()).filter(Boolean);
  const italicWords=[];
  const previewLayout=JSON.parse(JSON.stringify(activeCreativeLayout));
  if(!files.length){
    const visualScale=Number(textScale||1)*Number(previewLayout.title?.font_scale||1);
    const charsPerLine=Math.max(22,Math.floor(48/Math.max(.6,visualScale)));
    const titleLines=Math.max(1,Math.min(4,Math.ceil(Math.max(1,title.length)/charsPerLine)));
    const titleHeight=Math.max(8,Math.min(30,titleLines*8));
    const descriptionY=Math.min(62,17+titleHeight+2);
    for(const [key,rect] of [["title",{x:3.3,y:17,w:93.4,h:titleHeight}], ["description",{x:3.3,y:descriptionY,w:93.4,h:Math.max(18,88-descriptionY)}]]){
      const current=previewLayout[key]||{}; const base=defaultCreativeLayout("classic")[key];
      if(base && ["x","y","w","h"].every(axis=>Math.abs(Number(current[axis])-Number(base[axis]))<0.02)) Object.assign(current,rect);
    }
    if(previewLayout.images)previewLayout.images.visible=false;
    if(previewLayout.cta_art)previewLayout.cta_art.visible=false;
    const accentLine=previewLayout.accent_line||{}; const baseAccent=defaultCreativeLayout("classic").accent_line;
    if(baseAccent && ["x","y","w","h"].every(axis=>Math.abs(Number(accentLine[axis])-Number(baseAccent[axis]))<0.02)) accentLine.visible=false;
  }
  const liveLayout=activeCreativeLayout;
  activeCreativeLayout=previewLayout;
  host.innerHTML=buildLayoutPoster({prefix:"create",plan,title,text:textValue,badge:badgeValue,reach,accent,buttonColor,textScale,boldWords,italicWords,files,username:state.me?.username||"Discord User",editable:["diamond","max"].includes(plan)});
  activeCreativeLayout=liveLayout;
  const canvas=host.querySelector(".ad-card-ui");if(canvas&&["diamond","max"].includes(plan))canvas.classList.add("creative-editable");
  host.querySelectorAll(".ad-layout-item").forEach(el=>el.classList.toggle("layout-selected",el.dataset.layoutElement===activeLayoutElement));
}

async function uploadCreateImages(autoPublish=false){
  const files=getCreateFiles(); if(!files.length) return []; const form=new FormData(); form.append("purpose","network-ad"); form.append("auto_publish",autoPublish?"true":"false"); files.forEach(file=>form.append("files",file,file.name)); const headers={}; const token=sessionStorage.getItem(tokenKey)||localStorage.getItem(tokenKey); if(token) headers.Authorization=`Bearer ${token}`;
  const response=await fetch(`${API}/api/uploads`,{method:"POST",credentials:"include",headers,body:form}); const data=await response.json().catch(()=>null); if(!response.ok) throw new Error(data?.detail||`Image upload failed (${response.status})`); return data.images||[];
}
async function submitCreate(event){
  event.preventDefault(); const button=event.submitter||document.querySelector('#createForm button[type="submit"]'); if(button){button.disabled=true;button.innerHTML='<span class="spinner"></span> Checking cooldown…';}
  try{
    const publishStatus=await api("/api/campaigns/cooldown");
    if(!publishStatus.allowed){throw new Error(publishStatus.message || "Your plan cooldown is active. Please try again later.");}
    if(button)button.innerHTML='<span class="spinner"></span> Uploading & launching…';
    const activePlan=state.me?.plan||"free";const diamondPlus=["diamond","max"].includes(activePlan);const goldPlus=activePlan!=="free";const maxPlan=activePlan==="max";const autoPublish=maxPlan&&Boolean(document.getElementById("createAutoPublish")?.checked);const imageUrls=await uploadCreateImages(autoPublish);const selectedScale=Number(document.getElementById("createTextScale")?.value||1);const body={guild_id:document.getElementById("createGuild").value,requested_reach:Number(document.getElementById("createReach").value),badge:document.getElementById("createBadge")?.value||null,image_urls:imageUrls,image_url:imageUrls[0]||null,title:document.getElementById("createTitle").value,description:document.getElementById("createText").value,accent_color:document.getElementById("createAccent")?.value||null,button_color:"#635BFF",cta_label:"Join Server",cta_url:maxPlan?(document.getElementById("createCtaUrl")?.value||null):null,visit_server_url:maxPlan?(document.getElementById("createVisitServerUrl")?.value||null):null,add_friend_url:maxPlan?(document.getElementById("createAddFriendUrl")?.value||null):null,auto_publish:autoPublish,ad_layout:"classic",text_scale:goldPlus?selectedScale:1,bold_words:goldPlus?(document.getElementById("createBoldWords")?.value||"").split(",").map(w=>w.trim()).filter(Boolean):[],italic_words:[],creative_layout:diamondPlus?activeCreativeLayout:{}}; const result=await api("/api/campaigns",{method:"POST",body:JSON.stringify(body)}); showToast(`Ad #${result.id} launched across ${result.partner_count} partner servers.`,"success"); setTimeout(()=>{location.hash="/ads";},700);}catch(e){showToast(e.message,"error"); if(button){button.disabled=false;button.innerHTML=`Create & launch ad ${icon.arrow}`;}}
}

async function adsPage() {
  state.campaigns = await api("/api/campaigns").catch(() => []);
  const rows = state.campaigns.map((c) => { const remaining = pushCooldownRemaining(c); const dailyBlocked = Number(c.global_daily_used||0) >= Number(c.global_daily_limit||Infinity); const pushLabel = dailyBlocked ? "Daily limit reached" : remaining > 0 ? `Push in ${Math.ceil(remaining/60000)}m` : "Push"; const disabled = remaining>0 || dailyBlocked; return `<div class="campaign-table-row"><div><b>#${Number(c.id)} · ${esc(c.title)}</b><small>${esc(c.guild_name)} · ${esc(c.kind)} · ${esc(planName(c.plan))}</small></div><span>${statusBadge(c.status === "active" ? "good" : c.status === "stopped" ? "muted" : "warn", c.status)}</span><strong>${Number(c.requested_reach).toLocaleString("en-US")}</strong><strong>${Number(c.delivered_reach || 0).toLocaleString("en-US")}</strong><strong>${Number(c.clicks || 0).toLocaleString("en-US")}</strong><div class="campaign-actions">${c.status === "active" ? `<button class="btn btn-secondary compact" onclick="pushCampaign(${Number(c.id)})" ${disabled?"disabled":""} title="${dailyBlocked?"Daily push limit reached":"Plan cooldown applies"}">${pushLabel}</button><button class="btn btn-danger compact" onclick="stopCampaign(${Number(c.id)})">Stop</button>` : ""}<button class="btn btn-ghost compact" onclick="deleteCampaign(${Number(c.id)})">Delete</button></div></div>`; }).join("");
  setApp(dashboardShell("ads", `<div class="page-head"><div><span class="eyebrow">ADS</span><h1>Your campaigns.</h1><p>All values come from the shared AdVance database.</p></div><a class="btn btn-primary compact" href="#/create">Configure Ad ${icon.arrow}</a></div><section class="panel"><div class="campaign-table"><div class="campaign-table-head"><span>Campaign</span><span>Status</span><span>Requested</span><span>Delivered</span><span>Clicks</span><span></span></div>${rows || `<div class="compact-empty">No campaigns yet. <a href="#/create">Configure your first ad.</a></div>`}</div></section><div class="tip-card">${icon.chart}<div><b>Distribution is not simulated.</b><span>An ad goes live only when current network capacity and target-server checks pass.</span></div></div>`));
}

async function pushCampaign(id) {
  try { const result = await api("/api/campaigns/push", { method: "POST", body: JSON.stringify({ campaign_id: id }) }); showToast(`Ad pushed to ${result.partner_count} partner servers.`, "success"); adsPage(); }
  catch (e) { showToast(e.message, "error"); }
}

async function stopCampaign(id) {
  try { await api("/api/campaigns/stop", { method: "POST", body: JSON.stringify({ campaign_id: id }) }); showToast("Ad stopped. Live placements and retained source media were removed.", "success"); adsPage(); }
  catch (e) { showToast(e.message, "error"); }
}

async function deleteCampaign(id) {
  if (!window.confirm(`Permanently delete Ad #${id}? This removes its Discord placements, reports, push history and AdVance-stored media. This cannot be undone.`)) return;
  try { await api(`/api/campaigns/${id}`, { method: "DELETE" }); showToast(`Ad #${id} and its associated data were deleted.`, "success"); await adsPage(); }
  catch (e) { showToast(e.message, "error"); }
}

async function upgrade() {
  setApp(dashboardShell("upgrade", `<div class="page-head"><div><span class="eyebrow">PLANS & BILLING</span><h1>Choose your plan.</h1><p>Compare the four AdVance plans at a glance. Changes to active paid subscriptions are confirmed with Stripe before the selected plan is synchronized.</p></div>${state.me?.plan !== "free" ? `<button class="btn btn-secondary compact" onclick="openBillingPortal()">Manage subscription ${icon.arrow}</button>` : ""}</div><div class="upgrade-grid" id="billingPlans"></div><div class="plan-callout">${icon.shield}<div><b>Plan security stays server-side.</b><span>Prices, reach, cooldowns, image count and creative permissions are verified by the backend. A clicked button alone never unlocks a paid feature.</span></div></div>${supportProjectCard("billing")}`));
  renderPlanCards("billing");
}

async function startUpgrade(plan) {
  if (billingOverlayActive) return;
  showBillingOverlay("loading", `Switching to ${planName(plan)}…`, "Please keep this window open while AdVance prepares the secure Stripe checkout.");
  try {
    const result = await api("/api/upgrade/checkout", { method: "POST", body: JSON.stringify({ plan }) });
    if (result.switched) {
      if (result.unchanged) {
        showBillingOverlay("info", `You're already on ${planName(result.plan)}.`, "No plan change was made and no new Stripe invoice was requested.");
        await sleep(1400);
        hideBillingOverlay();
        await loadSession();
        await upgrade();
        return;
      }
      showBillingOverlay("success", "Plan change confirmed", `Stripe accepted the ${planName(result.plan)} subscription update. AdVance is synchronizing the confirmed plan and its permissions.`);
      await sleep(1500);
      await loadSession();
      hideBillingOverlay();
      await upgrade();
      showToast(`Your subscription was updated to ${planName(result.plan)} by Stripe.`, "success");
      return;
    }
    if (!result.url) throw new Error("Stripe returned no checkout URL.");
    showBillingOverlay("loading", result.portal ? "Confirm plan change in Stripe…" : "Opening secure checkout…", result.portal ? "Review the price and confirm the subscription update on Stripe. AdVance will synchronize access only after Stripe confirms the change." : "You are being redirected to Stripe. Keep this tab open until checkout finishes.");
    window.location.assign(result.url);
  } catch (e) {
    showBillingOverlay("error", "Purchase could not be started", e.message || "Stripe could not create the checkout session.");
    await sleep(2100);
    hideBillingOverlay();
  }
}

async function openBillingPortal() {
  if (billingOverlayActive) return;
  showBillingOverlay("loading", "Opening billing portal…", "Connecting securely to Stripe.");
  try {
    const result = await api("/api/billing/portal", { method: "POST" });
    if (!result.url) throw new Error("Stripe returned no portal URL.");
    window.location.assign(result.url);
  } catch (e) {
    showBillingOverlay("error", "Billing portal unavailable", e.message || "Stripe could not open the portal.");
    await sleep(2100);
    hideBillingOverlay();
  }
}

async function privatePage() {
  activeCreativeLayout = defaultCreativeLayout("classic"); activeLayoutElement = "title";
  const plan = state.me?.plan || "free";
  const maxImages = Math.max(1, Number(planById(plan)?.max_images || (plan === "free" ? 1 : plan === "gold" ? 2 : 5)));
  const goldPlus = ["gold", "diamond", "max"].includes(plan);
  const diamondPlus = ["diamond", "max"].includes(plan);
  const maxPlan = plan === "max";
  const defaultAccent = plan === "gold" ? "#D6A64F" : diamondPlus ? "#6EA8FF" : "#635BFF";
  const credits = Math.max(0, Number(planById(plan)?.private_ads ?? (diamondPlus ? 5 : plan === "gold" ? 2 : 0)));
  setApp(dashboardShell("private", `<div class="page-head"><div><span class="eyebrow">PRIVATE ADS</span><h1>Promote a person, not your server.</h1><p>Private Ads are distributed across randomly selected eligible partner servers. Payment is verified by Stripe before a paid campaign is queued.</p></div></div><div class="private-grid"><section class="panel"><div class="panel-header"><div><span class="eyebrow">01 · PRIVATE CAMPAIGN</span><h2>Create Private Ad</h2></div>${planBadge(plan)}</div><form id="privateForm" class="form-grid">
  <label class="field"><span>Requested reach</span><input id="privateReach" type="number" min="1" step="1" value="100" required><small id="privateLimit">Checking available network capacity…</small></label>
  <label class="field"><span>Server invite <em>Optional</em></span><input id="privateInvite" maxlength="100" placeholder="https://discord.gg/your-server"><small>If supplied, this is the Visit Server destination. Without an invite, the main action opens your Discord profile instead of the internal distribution server.</small></label>
  <label class="field full"><span>Headline</span><input id="privateTitle" maxlength="80" placeholder="Introduce yourself or your community project" required></label>
  <label class="field full"><span>Text</span><textarea id="privateText" maxlength="1000" rows="6" placeholder="Tell people why they should connect with you." required></textarea></label>
  <div class="field full"><span>Images <strong class="image-count" id="privateImageCount">0 / ${maxImages}</strong></span><div class="upload-zone" id="privateUploadZone" tabindex="0"><input id="privateImages" type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple><div class="upload-icon">${icon.megaphone}</div><b>Drop images here</b><small>or click to browse · up to ${maxImages} images · 8 MB each</small></div><div id="privateImagePreviewList" class="image-preview-list"></div></div>
  <div class="premium-box full ${goldPlus ? "" : "locked"}"><div class="premium-box-head"><div><span class="eyebrow">PREMIUM CREATIVE</span><h3>Creative controls for ${esc(planName(plan))}</h3></div>${planBadge(plan)}</div><div class="form-grid premium-grid">
    <label class="field"><span>Badge ${!goldPlus ? "<em>Gold+</em>" : ""}</span><input id="privateBadge" maxlength="32" placeholder="e.g. VERIFIED PERSON" ${goldPlus ? "" : "disabled"}></label>
    <label class="field"><span>Accent / embed color ${!goldPlus ? "<em>Gold+</em>" : ""}</span><input id="privateAccent" type="color" value="${defaultAccent}" ${goldPlus ? "" : "disabled"}><small>Gold and above.</small></label>
    <label class="field"><span>Action button</span><input id="privateCta" value="Join Server" readonly><small>The default action is shown unless no server invite is supplied, in which case the ad links to your profile.</small></label>
    <label class="field"><span>Basic text size <em>Gold+</em></span><input id="privateTextScale" type="range" min="0.9" max="1.2" step="0.05" value="1" ${goldPlus ? "" : "disabled"}><small>Scale: <b id="privateTextScaleValue">100%</b>. Diamond/MAX can additionally size each element in the poster editor.</small></label>
    <label class="field"><span>Bold selected words ${goldPlus ? "" : "<em>Gold+</em>"}</span><input id="privateBoldWords" maxlength="240" placeholder="e.g. friendly, events, giveaways" ${goldPlus ? "" : "disabled"}><small>Comma-separated words are rendered in bold.</small></label>
  </div>
  <div class="premium-feature-line">${icon.check}<span>Gold: custom badge and accent color, bold keywords, 90–120% text size, up to 2 gallery images and 2 included Private Ads.</span></div>
  <div class="premium-feature-line">${icon.check}<span>Diamond: Gold creative features plus the poster editor for positioning, resizing, per-element font size and hide/show. No separate Diamond creative options. Up to 5 clickable gallery images.</span></div>
  <section class="creative-tier creative-tier-max ${maxPlan ? "" : "tier-locked"}"><div class="creative-tier-heading"><span class="creative-tier-pill max-pill">MAX EXCLUSIVE</span><div><b>Private Ad destination links &amp; automation</b><small>Every option is validated again by the server.</small></div>${maxPlan ? "" : "<em>MAX only</em>"}</div><div class="form-grid premium-grid">
    <label class="field"><span>Visit Server target <em>MAX</em></span><input id="privateVisitTarget" type="url" placeholder="Defaults to your server invite" ${maxPlan ? "" : "disabled"}><small>Leave blank to use the server invite above.</small></label>
    <label class="field"><span>Main action target <em>MAX</em></span><input id="privateCtaUrl" type="url" placeholder="https://example.com/join" ${maxPlan ? "" : "disabled"}><small>Leave blank for standard tracking / profile fallback.</small></label>
    <label class="field full"><span>Add Friend target <em>MAX</em></span><input id="privateAddFriendUrl" type="url" placeholder="Defaults to your Discord profile" ${maxPlan ? "" : "disabled"}></label>
    <label class="field full creative-auto-publish"><span><input id="privateAutoPublish" type="checkbox" ${maxPlan ? "" : "disabled"}> Enable automatic republishing every 3 hours <em>MAX only</em></span><small>This is opt-in. It starts only after the ad has been successfully queued and first published.</small></label>
  </div></section>
  <section class="private-creative-workspace full">
    <div class="preview-panel preview-panel-large"><div class="preview-label">LIVE DISCORD AD PREVIEW · SAME RENDERER</div><div id="privateDiscordAdPreview" class="discord-ad-preview"></div><small class="private-editor-note">Diamond and MAX can drag, resize, reposition and hide individual elements. Gold keeps its included branding and text controls.</small></div>
    ${layoutEditorMarkup(plan,"private")}
  </section>
  ${!goldPlus ? `<div class="locked-note">${icon.shield}<div><b>Premium creative tools are locked</b><span>Free includes 1 image and standard buttons.</span></div></div>` : ""}</div>
  <div class="form-footer full"><div class="price-box"><span>Current price</span><strong id="privatePrice">—</strong><small id="privateCredit">Calculating…</small></div><button class="btn btn-primary" id="privateSubmitButton" type="submit">Continue to checkout ${icon.arrow}</button></div>
</form></section><aside class="private-side"><div class="price-breakdown panel"><span class="eyebrow">LIVE PRICE</span><div class="price-big" id="privatePriceBig">—</div><div class="price-rule"><span>Base</span><b>${money(state.config.private_pricing.base_cents)}</b></div><div class="price-rule"><span>Per 100 reach</span><b>${money(state.config.private_pricing.per_100_cents)}</b></div><div class="credit-card"><div class="credit-symbol">${icon.spark}</div><div><b>${credits} included Private Ads</b><small>Active plan allowance</small></div></div></div><div class="private-rule"><span class="eyebrow">DISTRIBUTION</span><div>${icon.check}<span>AdVance selects eligible servers at random.</span></div><div>${icon.check}<span>Paid campaigns are queued only after Stripe confirms payment.</span></div><div>${icon.check}<span>Private Ads are retried while no eligible network slot is available.</span></div><div>${icon.check}<span>MAX automation republishes every 3 hours when enabled.</span></div></div></aside></div>`));
  document.getElementById("privateReach").addEventListener("input",()=>{quotePrivate();renderPrivatePreview();});
  ["privateTitle","privateText","privateBadge","privateAccent","privateCta","privateTextScale","privateBoldWords","privateVisitTarget","privateCtaUrl","privateAddFriendUrl","privateAutoPublish"].forEach(id=>document.getElementById(id)?.addEventListener("input", renderPrivatePreview));
  document.getElementById("privateTextScale")?.addEventListener("input",()=>{const v=document.getElementById("privateTextScale")?.value;const out=document.getElementById("privateTextScaleValue");if(v&&out)out.textContent=`${Math.round(Number(v)*100)}%`;});
  const fileInput=document.getElementById("privateImages"), zone=document.getElementById("privateUploadZone");
  const syncFiles=(files)=>{ const selected=Array.from(files).filter(f=>f.type.startsWith("image/")).slice(0,maxImages); const dt=new DataTransfer(); selected.forEach(f=>dt.items.add(f)); fileInput.files=dt.files; renderPrivateImageList(); renderPrivatePreview(); if(files.length>maxImages) showToast(`Your ${planName(plan)} plan allows ${maxImages} images per ad.`,"error"); };
  fileInput.addEventListener("change",()=>{syncFiles(fileInput.files);renderPrivatePreview();});
  ["dragenter","dragover"].forEach(evt=>zone.addEventListener(evt,e=>{e.preventDefault();zone.classList.add("dragging");}));
  ["dragleave","drop"].forEach(evt=>zone.addEventListener(evt,e=>{e.preventDefault();zone.classList.remove("dragging");}));
  zone.addEventListener("drop",e=>{syncFiles(e.dataTransfer.files);renderPrivatePreview();});
  document.getElementById("privateForm").addEventListener("submit", submitPrivate);
  renderPrivateImageList(); renderPrivatePreview(); quotePrivate();
  initLayoutEditor("private","privateDiscordAdPreview",diamondPlus); syncLayoutEditorControls("private");
}

function getPrivateFiles(){ return Array.from(document.getElementById("privateImages")?.files || []); }
function renderPrivateImageList(){ const host=document.getElementById("privateImagePreviewList"); if(!host) return; const files=getPrivateFiles(); const count=document.getElementById("privateImageCount"); if(count) { const p=state.me?.plan||"free"; count.textContent=`${files.length} / ${Number(planById(p)?.max_images || (p==="free"?1:p==="gold"?2:5))}`; } host.innerHTML=files.map((file,i)=>`<div class="image-preview-item"><img src="${URL.createObjectURL(file)}" alt="Selected image ${i+1}"><span>${esc(file.name)}</span></div>`).join(""); }
function renderPrivatePreview(){
  const host=document.getElementById("privateDiscordAdPreview");if(!host)return;
  const plan=state.me?.plan||"free";const files=getPrivateFiles();
  host.innerHTML=buildLayoutPoster({prefix:"private",plan,title:document.getElementById("privateTitle")?.value||"Your headline appears here",text:document.getElementById("privateText")?.value||"Your ad text will appear here",badge:(document.getElementById("privateBadge")?.value||"").trim(),reach:Number(document.getElementById("privateReach")?.value||100),accent:document.getElementById("privateAccent")?.value||"#635BFF",buttonColor:"#635BFF",textScale:Number(document.getElementById("privateTextScale")?.value||1),boldWords:(document.getElementById("privateBoldWords")?.value||"").split(",").map(w=>w.trim()).filter(Boolean),italicWords:[],files,username:state.me?.username||"Discord User",editable:["diamond","max"].includes(plan)});
  host.querySelectorAll(".ad-layout-item").forEach(el=>el.classList.toggle("layout-selected",el.dataset.layoutElement===activeLayoutElement));
}

async function quotePrivate() {
  const reach = Number(document.getElementById("privateReach")?.value || 0);
  if (!reach) return;
  try {
    const quote = await api("/api/private-ads/quote", { method: "POST", body: JSON.stringify({ requested_reach: reach }) });
    const hasCredit = Number(quote.free_credits_remaining || 0) > 0;
    const amount = money(hasCredit ? 0 : quote.price_cents);
    const price = document.getElementById("privatePrice");
    const priceBig = document.getElementById("privatePriceBig");
    const limit = document.getElementById("privateLimit");
    const credit = document.getElementById("privateCredit");
    if (price) price.textContent = amount;
    if (priceBig) priceBig.textContent = amount;
    if (limit) limit.textContent = quote.network_capacity ? `Available network capacity: ${Number(quote.network_capacity).toLocaleString("en-US")}` : "Network capacity could not be confirmed yet.";
    if (credit) credit.textContent = hasCredit ? `Included credit will be used; ${Number(quote.free_credits_remaining) - 1} remain after this ad.` : "No free credit — Stripe will be used.";
  } catch (e) { showToast(e.message, "error"); }
}

let privateSubmitInProgress = false;
async function submitPrivate(event) {
  event.preventDefault();
  if (privateSubmitInProgress || billingOverlayActive) return;
  privateSubmitInProgress = true;
  const button = document.getElementById("privateSubmitButton");
  const plan = state.me?.plan || "free";
  const goldPlus = ["gold", "diamond", "max"].includes(plan);
  const diamondPlus = ["diamond", "max"].includes(plan);
  const maxPlan = plan === "max";
  if (button) { button.disabled = true; button.textContent = "Preparing Private Ad…"; }
  showBillingOverlay("loading", "Preparing your Private Ad…", "AdVance saves the creative and validates the active plan before starting checkout or consuming an included credit.");
  try {
    const files=getPrivateFiles(); const form=new FormData(); form.append("purpose","private-ad"); form.append("auto_publish",maxPlan&&Boolean(document.getElementById("privateAutoPublish")?.checked)?"true":"false"); files.forEach(file=>form.append("files",file,file.name));
    let imageUrls=[];
    if(files.length){ const headers={}; const token=sessionStorage.getItem(tokenKey)||localStorage.getItem(tokenKey); if(token) headers.Authorization=`Bearer ${token}`; const response=await fetch(`${API}/api/uploads`,{method:"POST",credentials:"include",headers,body:form}); const data=await response.json().catch(()=>null); if(!response.ok) throw new Error(data?.detail||`Image upload failed (${response.status})`); imageUrls=data.images||[]; }
    const body={
      requested_reach:Number(document.getElementById("privateReach").value),
      badge:document.getElementById("privateBadge")?.value||null,
      image_urls:imageUrls,image_url:imageUrls[0]||null,
      title:document.getElementById("privateTitle").value,
      description:document.getElementById("privateText").value,
      accent_color:document.getElementById("privateAccent")?.value||null,
      button_color:"#635BFF",
      cta_label:"Join Server",
      ad_layout:"classic",
      text_scale:goldPlus?Number(document.getElementById("privateTextScale")?.value||1):1,
      bold_words:goldPlus?(document.getElementById("privateBoldWords")?.value||"").split(",").map(w=>w.trim()).filter(Boolean):[],
      italic_words:[],
      creative_layout:diamondPlus?activeCreativeLayout:{},
      cta_url:maxPlan?(document.getElementById("privateCtaUrl")?.value||null):null,
      visit_server_url:maxPlan?(document.getElementById("privateVisitTarget")?.value||null):null,
      add_friend_url:maxPlan?(document.getElementById("privateAddFriendUrl")?.value||null):null,
      auto_publish:maxPlan&&Boolean(document.getElementById("privateAutoPublish")?.checked),
      server_invite_url:document.getElementById("privateInvite")?.value||null
    };
    const result=await api("/api/private-ads/checkout",{method:"POST",body:JSON.stringify(body)});
    if(result.free){
      showBillingOverlay("success", "Private Ad queued", `Included Private Ad credit applied successfully. Ad #${result.campaign_id} is queued for network distribution.`);
      await sleep(1800); hideBillingOverlay(); privateSubmitInProgress = false; location.hash="/ads";
    } else {
      if(!result.url) throw new Error("Stripe returned no Private Ad Checkout URL.");
      showBillingOverlay("loading", "Opening secure checkout…", "Your Private Ad order is saved. No ad will be queued until Stripe confirms the payment.");
      window.location.assign(result.url);
    }
  } catch(e){
    showBillingOverlay("error", "Private Ad could not be started", e.message || "AdVance could not prepare the purchase.");
    await sleep(2200); hideBillingOverlay();
    showToast(e.message, "error");
    privateSubmitInProgress = false;
    if(button){button.disabled=false;button.innerHTML=`Continue to checkout ${icon.arrow}`;}
  }
}

async function settingsPage() {
  setApp(dashboardShell("settings", `<div class="page-head"><div><span class="eyebrow">SETTINGS</span><h1>Account & connection.</h1><p>Your Discord account is connected to AdVance. The website and bot use the same data source.</p></div></div><div class="settings-grid"><section class="panel"><div class="panel-header"><div><span class="eyebrow">DISCORD ACCOUNT</span><h2>${esc(state.me?.username || "Discord User")}</h2></div>${planBadge(state.me?.plan || "free")}</div><div class="profile-card"><div class="profile-avatar">${avatar()}</div><div><b>${esc(state.me?.username || "Discord User")}</b><small>Discord ID linked to AdVance</small></div></div><div class="setting-row"><div><b>Session</b><small>HTTP-only cookie plus a rolling 30-day session, refreshed during active use.</small></div>${statusBadge("good", "ACTIVE")}</div><div class="setting-row"><div><b>Website ↔ Discord</b><small>Plans, Private Ads and permissions are synchronized through the shared backend.</small></div>${statusBadge("good", "CONNECTED")}</div><div class="setting-row"><div><b>Subscription</b><small>Current plan: ${esc(planName(state.me?.plan||"free"))}. Manage cancellation or billing in Stripe. A cancelled paid plan stays active until the paid period ends. Plan changes open Stripe for explicit confirmation; AdVance updates access only after Stripe confirms the change.</small></div><button class="btn btn-secondary compact" onclick="openBillingPortal()">Manage / cancel</button></div></section><section class="panel"><div class="panel-header"><div><span class="eyebrow">QUICK LINKS</span><h2>Quick access</h2></div></div><div class="link-stack"><a href="#/create"><span>${icon.megaphone}<div><b>Configure Ad</b><small>Edit reach and content.</small></div></span>${icon.arrow}</a><a href="#/servers"><span>${icon.server}<div><b>Check server</b><small>Check channel and bot permissions.</small></div></span>${icon.arrow}</a><a href="#/upgrade"><span>${icon.spark}<div><b>Plans & Billing</b><small>Choose a plan or manage Stripe.</small></div></span>${icon.arrow}</a></div><button class="btn btn-danger full-width" onclick="logout()">Sign out ${icon.logout}</button></section></div>`));
}

function openModal(body) {
  closeModal();
  document.body.insertAdjacentHTML("beforeend", `<div class="modal-backdrop" id="modalBackdrop" onclick="backdropClose(event)"><div class="modal" onclick="event.stopPropagation()"><button class="modal-close" onclick="closeModal()">${icon.close}</button>${body}</div></div>`);
}
function backdropClose(event) { if (event.target.id === "modalBackdrop") closeModal(); }
function closeModal() { document.getElementById("modalBackdrop")?.remove(); }
function toggleSidebar(show) { document.querySelector(".sidebar")?.classList.toggle("mobile-open", show); }

async function login() {
  if (billingOverlayActive || appLoadingActive) return;
  // The header's primary CTA becomes "Configure Ad" for returning users. Reuse
  // their stored session instead of sending them through Discord OAuth again.
  if (state.me) {
    if (location.hash !== "#/dashboard") location.hash = "#/dashboard";
    else await route();
    return;
  }
  if (!API) return showToast("The AdVance API is not configured.", "error");
  showAppLoading("Connecting to Discord…", "Opening secure sign-in and preparing your workspace.", "SECURE SIGN-IN");
  location.href = `${API}/auth/login`;
}

async function logout() {
  await api("/auth/logout", { method: "POST" }).catch(() => {});
  sessionStorage.removeItem(tokenKey); localStorage.removeItem(tokenKey); state.me = null; state.route = "home"; history.replaceState({}, "", location.pathname); location.hash = "/"; landing();
}

async function handleAuthTicket() {
  const params = new URLSearchParams(location.search);
  const ticket = params.get("ticket");
  if (!ticket) return false;
  try { const result = await api("/auth/exchange", { method: "POST", body: JSON.stringify({ ticket }) }); if (result?.token) { sessionStorage.setItem(tokenKey, result.token); localStorage.setItem(tokenKey, result.token); } hideAppLoading(); history.replaceState({}, "", location.pathname); location.hash = "/dashboard"; return true; }
  catch (e) { hideAppLoading(); history.replaceState({}, "", location.pathname); showToast(`Sign-in could not be completed: ${e.message}`, "error"); return false; }
}

function showAuthErrorFromUrl() {
  const params = new URLSearchParams(location.search);
  const error = params.get("error");
  if (!error) return;
  history.replaceState({}, "", location.pathname);
  if (error === "account_suspended") {
    const reason = params.get("reason") || "Violation of AdVance rules.";
    const rawUntil = params.get("until");
    const expiry = rawUntil ? new Date(rawUntil) : null;
    const untilText = expiry && !Number.isNaN(expiry.valueOf()) ? `Your suspension ends on ${expiry.toLocaleString(undefined,{dateStyle:"long",timeStyle:"short"})}.` : "This is a lifetime suspension.";
    const overlay = document.createElement("div");
    overlay.className = "suspension-notice-backdrop";
    overlay.id = "suspensionNotice";
    overlay.innerHTML = `<section class="suspension-notice" role="dialog" aria-modal="true" aria-labelledby="suspensionNoticeTitle"><div class="suspension-notice-icon" aria-hidden="true">!</div><span class="eyebrow">ACCOUNT ACCESS</span><h2 id="suspensionNoticeTitle">Your account is suspended</h2><p>Sign-in is temporarily unavailable for this AdVance account.</p><div class="suspension-notice-detail"><b>Reason</b><span>${esc(reason)}</span></div><div class="suspension-notice-detail"><b>Duration</b><span>${esc(untilText)}</span></div><p class="suspension-notice-help">Need help? Contact AdVance support and include your Discord account ID.</p><button class="btn btn-primary" type="button" onclick="document.getElementById('suspensionNotice')?.remove()">Back to AdVance</button></section>`;
    document.body.appendChild(overlay);
    return;
  }
  const map = { discord_denied: "Discord sign-in was cancelled.", invalid_state: "The OAuth session expired. Start sign-in again.", discord_api_error: "Discord could not complete sign-in. Check client ID, secret and redirect URI.", missing_oauth_data: "Discord returned no OAuth data." };
  showToast(map[error] || `Discord login error: ${error}`, "error");
}

async function loadSession() {
  try { state.me = await api("/api/me"); }
  catch (error) {
    state.me = null;
    if (error?.status === 401) {
      sessionStorage.removeItem(tokenKey);
      localStorage.removeItem(tokenKey);
    }
  }
}

async function route() {
  const hash = location.hash || "#/";
  const routePath = hash.split("?", 1)[0];
  const dashboardRoutes = ["#/dashboard", "#/servers", "#/create", "#/ads", "#/private", "#/upgrade", "#/settings"];
  const wantsDashboard = dashboardRoutes.some((routePrefix) => routePath === routePrefix || routePath.startsWith(`${routePrefix}/`));
  if (wantsDashboard && !turnstileVerified) {
    state.route = "home";
    hideAppLoading();
    // Always leave a real landing page behind the overlay, including direct deep links.
    landing();
    showTurnstileGate();
    return;
  }
  const query = new URLSearchParams((hash.split("?")[1] || "").replace(/^\?/, ""));
  const isStripeReturn = ["#/upgrade", "#/private"].includes(routePath) && (query.has("success") || query.has("cancelled") || query.has("billing_return"));
  const routeNeedsLoader = wantsDashboard && !isStripeReturn;
  if (routeNeedsLoader) showAppLoading("Loading your workspace…", "Fetching your account, plan and dashboard data securely.", routePath === "#/upgrade" ? "PLANS & BILLING" : "ADVANCE WORKSPACE");
  try {
    await showBillingReturnFromStripe(hash);
    if (routePath.startsWith("#/dashboard")) { state.route = "dashboard"; await dashboard(); return; }
    if (routePath.startsWith("#/servers")) { state.route = "servers"; await serversPage(); return; }
    if (routePath.startsWith("#/create")) { state.route = "create"; await createPage(); return; }
    if (routePath.startsWith("#/ads")) { state.route = "ads"; await adsPage(); return; }
    if (routePath.startsWith("#/private")) { state.route = "private"; await privatePage(); return; }
    if (routePath.startsWith("#/upgrade")) { state.route = "upgrade"; await upgrade(); return; }
    if (routePath.startsWith("#/settings")) { state.route = "settings"; await settingsPage(); return; }
    if (routePath.startsWith("#/terms")) { state.route = "terms"; legalPage("terms"); return; }
    if (routePath.startsWith("#/imprint")) { state.route = "imprint"; legalPage("imprint"); return; }
    if (routePath.startsWith("#/privacy")) { state.route = "privacy"; legalPage("privacy"); return; }
    state.route = "home"; landing();
  } catch (error) {
    console.error("AdVance route failed to render.", error);
    showToast(error?.message || "This page could not be loaded. Please retry.", "error");
    if (!document.getElementById("app")?.innerHTML) landing();
  } finally {
    if (routeNeedsLoader) hideAppLoading();
  }
}

function loadTurnstileScript() {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (turnstileScriptPromise) return turnstileScriptPromise;
  turnstileScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[data-advance-turnstile="1"]');
    const script = existing || document.createElement("script");
    script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    script.async = true;
    script.defer = true;
    script.dataset.advanceTurnstile = "1";
    script.onload = () => window.turnstile ? resolve(window.turnstile) : reject(new Error("Cloudflare Turnstile did not load."));
    script.onerror = () => reject(new Error("Cloudflare Turnstile could not load."));
    if (!existing) document.head.appendChild(script);
  });
  return turnstileScriptPromise;
}

function dismissTurnstileGate(message = "") {
  turnstileGateOpen = false;
  const gate = document.getElementById("turnstileGate");
  if (gate) gate.remove();
  document.body.classList.remove("turnstile-gate-open");
  if (window.turnstile && turnstileWidgetId !== null) {
    try { window.turnstile.remove(turnstileWidgetId); } catch (_) {}
  }
  turnstileWidgetId = null;
  turnstileVerified = false;
  sessionStorage.removeItem(TURNSTILE_SESSION_KEY);
  if (location.hash !== "#/") location.hash = "/";
  else landing();
  if (message) setTimeout(() => showToast(message, "error"), 50);
}

function supportProjectFromGate() {
  dismissTurnstileGate();
  window.setTimeout(() => document.getElementById("supportProject")?.scrollIntoView({ behavior: "smooth", block: "center" }), 180);
}

function showTurnstileGate() {
  if (turnstileGateOpen || turnstileVerified) return;
  turnstileGateOpen = true;
  const gate = document.createElement("div");
  gate.id = "turnstileGate";
  gate.className = "turnstile-gate-backdrop";
  gate.setAttribute("role", "presentation");
  gate.innerHTML = `<section class="turnstile-gate-card" role="dialog" aria-modal="true" aria-labelledby="turnstileGateTitle">
    <button class="turnstile-gate-close" type="button" aria-label="Back to landing page" onclick="dismissTurnstileGate()">${icon.close}</button>
    <div class="turnstile-gate-mark">${icon.shield}</div>
    <span class="eyebrow">CLOUDFLARE SECURITY CHECK</span>
    <h2 id="turnstileGateTitle">Are you human?</h2>
    <p>Complete this quick security check to open your AdVance dashboard.</p>
    <div id="turnstileWidget" class="turnstile-widget-slot"></div>
    <div id="turnstileStatus" class="turnstile-status is-loading" aria-live="polite"><span class="turnstile-status-spinner" aria-hidden="true"></span><span>Loading secure verification…</span></div>
    <div class="turnstile-gate-foot">${icon.shield}<span>Secured by Cloudflare Turnstile</span></div>
    <button class="security-support-link" type="button" onclick="supportProjectFromGate()">${icon.heart}<span>Help support the project</span>${icon.arrow}</button>
    <button class="btn btn-secondary turnstile-back-btn" type="button" onclick="dismissTurnstileGate()">Back to landing page</button>
  </section>`;
  document.body.appendChild(gate);
  document.body.classList.add("turnstile-gate-open");

  loadTurnstileScript().then((turnstile) => {
    if (!turnstileGateOpen || !document.getElementById("turnstileWidget")) return;
    turnstileWidgetId = turnstile.render("#turnstileWidget", {
      sitekey: TURNSTILE_SITE_KEY,
      action: "dashboard_access",
      theme: "light",
      appearance: "always",
      callback: async (token) => {
        if (!turnstileGateOpen) return;
        const status = document.getElementById("turnstileStatus");
        if (status) status.innerHTML = `<span class="turnstile-status-spinner" aria-hidden="true"></span><span>Checking verification securely…</span>`;
        try {
          const result = await api("/api/turnstile/verify", {
            method: "POST",
            timeout: 10000,
            body: JSON.stringify({ token, action: "dashboard_access" }),
          });
          if (!result?.ok) throw new Error("Cloudflare could not verify this check.");
          if (!turnstileGateOpen) return;
          turnstileVerified = true;
          sessionStorage.setItem(TURNSTILE_SESSION_KEY, "1");
          turnstileGateOpen = false;
          document.body.classList.remove("turnstile-gate-open");
          document.getElementById("turnstileGate")?.remove();
          turnstileWidgetId = null;
          await route();
        } catch (error) {
          console.warn("Cloudflare Turnstile verification failed.", error);
          dismissTurnstileGate("Verification was not completed. You have been returned to the landing page.");
        }
      },
      "error-callback": () => { if (turnstileGateOpen) dismissTurnstileGate("Cloudflare verification failed. Please try again from the landing page."); },
      "expired-callback": () => { if (turnstileGateOpen) dismissTurnstileGate("The security check expired. Please open the dashboard again."); },
      "timeout-callback": () => { if (turnstileGateOpen) dismissTurnstileGate("The security check timed out. Please try again."); },
    });
    const status = document.getElementById("turnstileStatus");
    if (status) { status.classList.remove("is-loading"); status.innerHTML = `<span class="turnstile-status-ready" aria-hidden="true">✓</span><span>Complete the Cloudflare security check below.</span>`; }
  }).catch((error) => {
    console.warn("Cloudflare Turnstile did not initialize.", error);
    dismissTurnstileGate("Cloudflare security check could not load. Please try again later.");
  });
}


async function bootstrap() {
  initTheme();
  // Render the public shell immediately. Render's free web service can cold-start;
  // the user should never stare at a blank page while /api/public/config wakes up.
  state.config = normalizePublicConfig(null);
  if (!location.hash || location.hash === "#/") landing();
  showAuthErrorFromUrl();
  const configPromise = api("/api/public/config", { timeout: 9000 })
    .then((config) => { state.config = normalizePublicConfig(config); })
    .catch((error) => {
      console.warn("AdVance public config is unavailable; rendering the built-in four-plan catalog.", error);
      state.config = normalizePublicConfig(state.config);
    });
  const ticketHandled = await handleAuthTicket();
  await loadSession();
  await configPromise;
  if (ticketHandled) { await route(); return; }
  await route();
}

window.login = login;
window.logout = logout;
window.dismissTurnstileGate = dismissTurnstileGate;
window.supportProjectFromGate = supportProjectFromGate;
window.startUpgrade = startUpgrade;
window.openBillingPortal = openBillingPortal;
window.openChannelSetup = openChannelSetup;
window.openRoleSetup = openRoleSetup;
window.submitChannelSetup = submitChannelSetup;
window.submitRoleSetup = submitRoleSetup;
window.reloadServers = reloadServers;
window.stopCampaign = stopCampaign;
window.deleteCampaign = deleteCampaign;
window.pushCampaign = pushCampaign;
window.openReadiness = openReadiness;
window.toggleSidebar = toggleSidebar;
window.toggleTheme = toggleTheme;
window.openModal = openModal;
window.removeCreateImage = removeCreateImage;
window.closeModal = closeModal;
window.backdropClose = backdropClose;

window.addEventListener("hashchange", route);
window.addEventListener("keydown", (event) => { if (event.key === "Escape") closeModal(); });

bootstrap();
