/*
 * Riscaldamento Intelligente - card di zona
 * Componente web senza dipendenze: anello del termostato, comandi, editor delle
 * fasce settimanali, ferie e registro delle decisioni.
 */
const CARD_VERSION = "0.3.2";
const CARD_TAG = "ghisa-climate-card";
const EDITOR_TAG = "ghisa-climate-card-editor";

/* ---------- Testi (solo italiano; aggiungere una lingua = aggiungere un oggetto) ---------- */
const STRINGS = {
  it: {
    auto: "Auto",
    heat: "Manuale",
    off: "Spento",
    boost: "Boost",
    cancel_override: "Annulla",
    override_until: "Fino alle {time}",
    target: "Target",
    current: "Attuale",
    next_change: "Prossimo cambio",
    next_none: "Nessun cambio programmato",
    today: "oggi",
    tomorrow: "domani",
    simulation: "Solo simulazione: i relè non vengono comandati",
    window_open: "Finestra aperta",
    window_closed: "Finestre chiuse",
    humidity: "Umidità",
    outdoor: "Esterna",
    present: "In casa",
    absent: "Assenza",
    forced: "forzata",
    schedule: "Programmazione",
    close: "Chiudi",
    save: "Salva",
    cancel: "Annulla",
    saved: "Salvato",
    tab_slots: "Fasce",
    tab_holidays: "Ferie",
    tab_log: "Registro",
    add_slot: "Aggiungi fascia",
    no_slots: "Nessuna fascia: tutto il giorno vale il preset Assenza.",
    copy_day: "Copia questo giorno su",
    copy: "Copia",
    midnight: "24:00",
    add_holiday: "Aggiungi periodo",
    no_holidays: "Nessun periodo di ferie.",
    all_zones: "Tutte le zone",
    several_zones: "Più zone",
    from: "Dal",
    to: "al",
    no_log: "Nessuna decisione registrata.",
    unavailable: "Non disponibile",
    loading: "Caricamento…",
    not_loaded: "Riscaldamento Intelligente non è attivo",
    choose_entity: "Seleziona una zona nell'editor della card",
    admin_needed: "Servono i permessi di amministratore per salvare",
    err_order: "L'inizio deve precedere la fine",
    err_overlap: "Le fasce si sovrappongono",
    err_max: "Troppe fasce in questo giorno",
    err_dates: "La data di fine precede l'inizio",
    config_entity: "Zona (entità climate)",
    config_name: "Nome (facoltativo)",
    config_humidity: "Mostra umidità",
    config_window: "Mostra finestre",
    config_outdoor: "Mostra temperatura esterna",
    config_presence: "Mostra presenza",
    config_simulation: "Mostra avviso simulazione",
    days: { mon: "Lun", tue: "Mar", wed: "Mer", thu: "Gio", fri: "Ven", sat: "Sab", sun: "Dom" },
    presets: {
      comfort: "Comfort", assenza: "Assenza", notte: "Notte", ferie: "Ferie", antigelo: "Antigelo",
    },
    reasons: {
      schedule: "Da programmazione", no_schedule: "Nessuna fascia", absence: "Assenza",
      manual: "Manuale", holiday: "Ferie", window: "Finestra aperta", preheat: "Preriscaldo",
      condensation: "Condensa", fallback: "Emergenza", off: "Spento", frost: "Antigelo",
    },
    decisions: {
      heating: "Sta riscaldando", preheat: "Preriscaldo", idle: "In attesa",
      window: "Sospeso: finestra aperta", frost: "Antigelo", off: "Spento",
      fallback: "Modalità di emergenza", min_time: "Tempo minimo", manual_relay: "Relè manuale",
    },
  },
};

function currentLang(hass) {
  const l = (hass && (hass.language || (hass.locale && hass.locale.language))) || "it";
  return STRINGS[l] ? l : STRINGS[String(l).split("-")[0]] ? String(l).split("-")[0] : "it";
}
function tr(hass, key, vars) {
  const dict = STRINGS[currentLang(hass)] || STRINGS.it;
  let text = key.split(".").reduce((o, k) => (o && o[k] !== undefined ? o[k] : undefined), dict);
  if (text === undefined) text = key.split(".").reduce((o, k) => (o && o[k] !== undefined ? o[k] : undefined), STRINGS.it);
  if (text === undefined) return key;
  if (vars) for (const [k, v] of Object.entries(vars)) text = text.replace(`{${k}}`, v);
  return text;
}

/* ---------- Utilità ---------- */
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

function toMinutes(hhmm) {
  if (hhmm === "24:00") return 1440;
  const m = /^(\d{2}):(\d{2})$/.exec(hhmm || "");
  return m ? Number(m[1]) * 60 + Number(m[2]) : NaN;
}
function fromMinutes(min) {
  if (min >= 1440) return "24:00";
  const h = Math.floor(min / 60), m = min % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}
function num(state) {
  const v = parseFloat(state);
  return Number.isFinite(v) ? v : null;
}
function fmtTemp(v, digits = 1) {
  return v === null || v === undefined ? "–" : Number(v).toFixed(digits).replace(".", ",");
}

const RING = { cx: 100, cy: 100, r: 80, start: 135, sweep: 270 };
function polar(deg, r = RING.r) {
  const a = (deg * Math.PI) / 180;
  return [RING.cx + r * Math.cos(a), RING.cy + r * Math.sin(a)];
}
function arcPath(fromDeg, toDeg, r = RING.r) {
  const [x1, y1] = polar(fromDeg, r), [x2, y2] = polar(toDeg, r);
  const large = toDeg - fromDeg > 180 ? 1 : 0;
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${r} ${r} 0 ${large} 1 ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

/* ---------- Stile ---------- */
const STYLE = `
:host { display:block; }
* { box-sizing:border-box; }
ha-card { display:block; position:relative; overflow:hidden; container-type:inline-size; }
.wrap { padding:16px; display:grid; gap:12px; }
.top { display:flex; align-items:center; justify-content:space-between; gap:8px; }
.title { font-size:1.1rem; font-weight:500; color:var(--primary-text-color); overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.iconbtn { border:0; background:transparent; color:var(--secondary-text-color); cursor:pointer; padding:8px; border-radius:50%; min-width:44px; min-height:44px; font-size:1.2rem; line-height:1; }
.iconbtn:hover, .iconbtn:focus-visible { background:var(--secondary-background-color); color:var(--primary-text-color); outline:none; }
.banner { background:color-mix(in srgb, var(--warning-color, #ffa600) 20%, transparent); color:var(--primary-text-color); border-left:4px solid var(--warning-color, #ffa600); border-radius:8px; padding:8px 12px; font-size:.85rem; }
.body { display:grid; gap:12px; grid-template-columns:1fr; align-items:center; }
@container (min-width: 560px) { .body { grid-template-columns:minmax(220px,340px) 1fr; gap:24px; } }
.ringbox { border-radius:50%; outline-offset:-6px; position:relative; width:100%; max-width:340px; margin:0 auto; aspect-ratio:1; touch-action:none; user-select:none; -webkit-user-select:none; }
svg { width:100%; height:100%; display:block; }
.track { fill:none; stroke:var(--divider-color, #444); stroke-width:12; stroke-linecap:round; }
.fill { fill:none; stroke:var(--ghisa-accent, var(--primary-color)); stroke-width:12; stroke-linecap:round; transition:stroke .3s; }
.heating .fill { stroke:var(--state-climate-heat-color, #ff8100); }
.off .fill { stroke:var(--disabled-text-color, #888); }
.thumb { fill:var(--card-background-color, #fff); stroke:var(--ghisa-accent, var(--primary-color)); stroke-width:4; cursor:grab; }
.heating .thumb { stroke:var(--state-climate-heat-color, #ff8100); }
.off .thumb { stroke:var(--disabled-text-color, #888); }
.cur { fill:var(--primary-text-color); opacity:.85; }
.center { position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; pointer-events:none; text-align:center; }
.bigtemp { font-size:clamp(2.2rem, 14cqw, 3.4rem); font-weight:300; line-height:1; color:var(--primary-text-color); }
.bigtemp small { font-size:.45em; opacity:.7; margin-left:2px; }
.sub { margin-top:6px; color:var(--secondary-text-color); font-size:.95rem; }
.status { margin-top:4px; font-size:.8rem; color:var(--secondary-text-color); }
.heating .status { color:var(--state-climate-heat-color, #ff8100); font-weight:500; }
.stepper { position:absolute; left:0; right:0; bottom:6%; display:flex; justify-content:center; gap:36%; }
.stepper button { pointer-events:auto; width:44px; height:44px; border-radius:50%; border:1px solid var(--divider-color); background:var(--card-background-color); color:var(--primary-text-color); font-size:1.4rem; cursor:pointer; }
.stepper button:disabled { opacity:.35; cursor:default; }
.side { display:grid; gap:12px; }
.modes { display:grid; grid-template-columns:repeat(3,1fr); border:1px solid var(--divider-color); border-radius:12px; overflow:hidden; }
.modes button { border:0; background:transparent; color:var(--primary-text-color); padding:12px 4px; min-height:44px; cursor:pointer; font:inherit; }
.modes button + button { border-left:1px solid var(--divider-color); }
.modes button[aria-pressed="true"] { background:var(--ghisa-accent, var(--primary-color)); color:var(--text-primary-color, #fff); }
.chips { display:flex; flex-wrap:wrap; gap:8px; }
.chip { display:inline-flex; align-items:center; gap:6px; padding:6px 12px; border-radius:16px; background:var(--secondary-background-color); color:var(--primary-text-color); font-size:.85rem; border:0; font-family:inherit; }
button.chip { cursor:pointer; min-height:36px; }
.chip.warn { background:color-mix(in srgb, var(--warning-color, #ffa600) 25%, transparent); }
.chip.accent { background:var(--ghisa-accent, var(--primary-color)); color:var(--text-primary-color, #fff); }
.next { color:var(--secondary-text-color); font-size:.9rem; }
.next b { color:var(--primary-text-color); font-weight:500; }
.msg { padding:24px 16px; text-align:center; color:var(--secondary-text-color); }
button:focus-visible, input:focus-visible, select:focus-visible { outline:2px solid var(--ghisa-accent, var(--primary-color)); outline-offset:2px; }
/* ---- finestra di programmazione ---- */
.overlay { position:fixed; inset:0; z-index:9999; background:rgba(0,0,0,.55); display:flex; align-items:stretch; justify-content:center; }
.sheet { background:var(--card-background-color, #fff); color:var(--primary-text-color); width:100%; max-width:760px; display:flex; flex-direction:column; max-height:100dvh; }
@media (min-width: 800px) { .overlay { align-items:center; } .sheet { border-radius:16px; max-height:90dvh; } }
.sheet header { display:flex; align-items:center; justify-content:space-between; padding:12px 16px; border-bottom:1px solid var(--divider-color); }
.sheet h2 { margin:0; font-size:1.15rem; font-weight:500; }
.tabs { display:flex; border-bottom:1px solid var(--divider-color); }
.tabs button { flex:1; border:0; background:transparent; color:var(--secondary-text-color); padding:12px 4px; min-height:44px; cursor:pointer; font:inherit; border-bottom:3px solid transparent; }
.tabs button[aria-selected="true"] { color:var(--primary-text-color); border-bottom-color:var(--ghisa-accent, var(--primary-color)); }
.content { padding:16px; overflow:auto; flex:1; display:grid; gap:14px; align-content:start; }
.days { display:grid; grid-template-columns:repeat(7,1fr); gap:4px; }
.days button { border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); padding:10px 0; border-radius:8px; cursor:pointer; font:inherit; min-height:44px; }
.days button[aria-pressed="true"] { background:var(--ghisa-accent, var(--primary-color)); color:var(--text-primary-color, #fff); border-color:transparent; }
.timeline { position:relative; height:28px; border-radius:6px; background:var(--secondary-background-color); overflow:hidden; }
.seg { position:absolute; top:0; bottom:0; opacity:.9; }
.seg.comfort { background:var(--state-climate-heat-color, #ff8100); }
.seg.assenza { background:var(--info-color, #4a90d9); }
.seg.notte { background:#7e57c2; }
.ticks { display:flex; justify-content:space-between; font-size:.7rem; color:var(--secondary-text-color); margin-top:2px; }
.legend { display:flex; flex-wrap:wrap; gap:12px; font-size:.8rem; color:var(--secondary-text-color); }
.dot { display:inline-block; width:10px; height:10px; border-radius:50%; margin-right:4px; }
.row { display:grid; grid-template-columns:1fr 1fr; gap:8px; align-items:center; padding:10px; border:1px solid var(--divider-color); border-radius:10px; }
.row .full { grid-column:1 / -1; display:flex; gap:8px; align-items:center; }
.row .full select { flex:1; min-width:0; }
.row .full label.copy { display:inline-flex; flex-wrap:nowrap; white-space:nowrap; gap:4px; align-items:center; }
label.f { display:grid; gap:2px; font-size:.75rem; color:var(--secondary-text-color); }
input[type=time], input[type=date], select { font:inherit; font-size:1rem; padding:8px; min-height:44px; border:1px solid var(--divider-color); border-radius:8px; background:var(--card-background-color); color:var(--primary-text-color); width:100%; }
input[type=checkbox] { width:20px; height:20px; }
.btn { font:inherit; padding:10px 16px; min-height:44px; border-radius:10px; border:1px solid var(--divider-color); background:transparent; color:var(--primary-text-color); cursor:pointer; }
.btn.primary { background:var(--ghisa-accent, var(--primary-color)); color:var(--text-primary-color, #fff); border-color:transparent; }
.btn:disabled { opacity:.4; cursor:default; }
.sheet footer { display:flex; align-items:center; gap:8px; justify-content:flex-end; padding:12px 16px; border-top:1px solid var(--divider-color); }
.err { color:var(--error-color, #d32f2f); font-size:.85rem; margin-right:auto; }
.ok { color:var(--success-color, #2e7d32); font-size:.85rem; margin-right:auto; }
.copy { display:flex; flex-wrap:wrap; gap:8px; align-items:center; font-size:.85rem; color:var(--secondary-text-color); }
.copy label { display:inline-flex; gap:4px; align-items:center; color:var(--primary-text-color); }
table { width:100%; border-collapse:collapse; font-size:.85rem; }
td, th { padding:6px 4px; text-align:left; border-bottom:1px solid var(--divider-color); }
.empty { color:var(--secondary-text-color); font-size:.9rem; }
`;

/* ============================================================================ */
class GhisaClimateCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._info = null;
    this._infoError = null;
    this._infoPending = false;
    this._sig = "";
    this._drag = null; // {value}
    this._pendingTarget = null;
    this._built = false;
    this._dialog = null;
  }

  static getConfigElement() { return document.createElement(EDITOR_TAG); }
  static getStubConfig(hass, entities) {
    const list = entities || Object.keys((hass && hass.states) || {});
    const pick = list.find((e) => e.startsWith("climate.") && hass.states[e] && hass.states[e].attributes.zone_id !== undefined);
    return { entity: pick || "" };
  }
  getCardSize() { return 6; }
  getGridOptions() { return { columns: 6, rows: 6, min_columns: 4, min_rows: 5 }; }

  setConfig(config) {
    if (!config || typeof config !== "object") throw new Error("Configurazione non valida");
    this._config = {
      show_humidity: true, show_window: true, show_outdoor: true, show_presence: true, show_simulation: true,
      ...config,
    };
    this._built = false;
    this._sig = "";
    if (this._hass) this._render();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._info && !this._infoPending) this._loadInfo();
    const sig = this._signature();
    if (sig === this._sig && this._built) return;
    this._sig = sig;
    this._render();
  }

  async _loadInfo() {
    this._infoPending = true;
    try {
      this._info = await this._hass.callWS({ type: "ghisa_climate/info" });
      this._infoError = null;
    } catch (err) {
      this._infoError = (err && err.message) || String(err);
    }
    this._infoPending = false;
    this._sig = "";
    this._render();
  }

  /* ---- dati di zona ---- */
  _zone() {
    if (!this._info || !this._config || !this._hass) return null;
    const st = this._hass.states[this._config.entity];
    const zoneId = st && st.attributes.zone_id;
    return this._info.zones.find((z) => z.id === zoneId) || null;
  }
  _stateOf(entityId) { return entityId && this._hass ? this._hass.states[entityId] : undefined; }
  _relevantEntities() {
    const ids = [this._config && this._config.entity];
    const zone = this._zone();
    if (zone) {
      ids.push(...Object.values(zone.entities));
      ids.push(...Object.values(this._info.global_entities));
    }
    return ids.filter(Boolean);
  }
  _signature() {
    if (!this._config || !this._hass) return "";
    return this._relevantEntities()
      .map((id) => { const s = this._hass.states[id]; return s ? `${id}:${s.last_updated}:${s.state}` : `${id}:-`; })
      .join("|") + `|${this._info ? 1 : 0}|${this._infoError || ""}|${currentLang(this._hass)}`;
  }
  _t(key, vars) { return tr(this._hass, key, vars); }

  /* ---- costruzione ---- */
  _render() {
    if (!this._hass || !this._config) return;
    const root = this.shadowRoot;
    const climate = this._stateOf(this._config.entity);
    if (!this._config.entity) return this._message(this._t("choose_entity"));
    if (this._infoError) return this._message(this._infoError === "not_loaded" ? this._t("not_loaded") : this._infoError);
    if (!climate) return this._message(`${this._t("unavailable")}: ${esc(this._config.entity)}`);
    if (!this._info) return this._message(this._t("loading"));
    if (!this._zone()) return this._message(this._t("unavailable"));
    if (!this._built) this._build();
    this._update();
    void root;
  }

  _message(text) {
    this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card><div class="msg">${text}</div></ha-card>`;
    this._built = false;
  }

  _build() {
    const root = this.shadowRoot;
    const [tmin, tmax] = this._info.target_range;
    this._tmin = tmin; this._tmax = tmax;
    const [sx, sy] = polar(RING.start), [ex, ey] = polar(RING.start + RING.sweep);
    root.innerHTML = `
      <style>${STYLE}</style>
      <ha-card>
        <div class="wrap">
          <div class="top">
            <div class="title" id="title"></div>
            <button class="iconbtn" id="open-sched" aria-label="${esc(this._t("schedule"))}" title="${esc(this._t("schedule"))}">
              <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path fill="currentColor" d="M19 4h-1V2h-2v2H8V2H6v2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm0 16H5V10h14v10zM5 8V6h14v2H5z"/></svg>
            </button>
          </div>
          <div class="banner" id="banner" hidden></div>
          <div class="body">
            <div class="ringbox" id="ringbox" role="slider" tabindex="0"
                 aria-valuemin="${tmin}" aria-valuemax="${tmax}">
              <svg viewBox="0 0 200 200" aria-hidden="true">
                <path class="track" d="M ${sx.toFixed(2)} ${sy.toFixed(2)} A ${RING.r} ${RING.r} 0 1 1 ${ex.toFixed(2)} ${ey.toFixed(2)}"/>
                <path class="fill" id="fill" d=""/>
                <circle class="cur" id="cur" r="4" cx="0" cy="0"/>
                <circle class="thumb" id="thumb" r="9" cx="0" cy="0"/>
              </svg>
              <div class="center">
                <div class="bigtemp" id="bigtemp"></div>
                <div class="sub" id="sub"></div>
                <div class="status" id="status"></div>
              </div>
              <div class="stepper">
                <button id="minus" aria-label="−0,5">−</button>
                <button id="plus" aria-label="+0,5">+</button>
              </div>
            </div>
            <div class="side">
              <div class="modes" role="group">
                <button data-mode="auto">${esc(this._t("auto"))}</button>
                <button data-mode="heat">${esc(this._t("heat"))}</button>
                <button data-mode="off">${esc(this._t("off"))}</button>
              </div>
              <div class="chips" id="actions"></div>
              <div class="next" id="next"></div>
              <div class="chips" id="info"></div>
            </div>
          </div>
        </div>
      </ha-card>`;
    this._bind();
    this._built = true;
  }

  _bind() {
    const root = this.shadowRoot;
    root.getElementById("open-sched").addEventListener("click", () => this._openDialog());
    root.querySelectorAll(".modes button").forEach((b) =>
      b.addEventListener("click", () =>
        this._hass.callService("climate", "set_hvac_mode", { entity_id: this._config.entity, hvac_mode: b.dataset.mode })));
    root.getElementById("minus").addEventListener("click", () => this._step(-0.5));
    root.getElementById("plus").addEventListener("click", () => this._step(0.5));
    const box = root.getElementById("ringbox");
    box.addEventListener("pointerdown", (e) => this._dragStart(e));
    box.addEventListener("pointermove", (e) => this._dragMove(e));
    box.addEventListener("pointerup", (e) => this._dragEnd(e));
    box.addEventListener("pointercancel", () => { this._drag = null; this._update(); });
    box.addEventListener("keydown", (e) => {
      if (e.key === "ArrowUp" || e.key === "ArrowRight") { e.preventDefault(); this._step(0.5); }
      if (e.key === "ArrowDown" || e.key === "ArrowLeft") { e.preventDefault(); this._step(-0.5); }
    });
    root.getElementById("actions").addEventListener("click", (e) => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      const entity_id = this._config.entity;
      if (b.dataset.act === "boost") this._hass.callService("ghisa_climate", "boost", { entity_id });
      if (b.dataset.act === "cancel") this._hass.callService("ghisa_climate", "cancel_override", { entity_id });
    });
  }

  /* ---- target: trascinamento e passi ---- */
  _angleToValue(e) {
    const rect = this.shadowRoot.getElementById("ringbox").getBoundingClientRect();
    const dx = e.clientX - (rect.left + rect.width / 2), dy = e.clientY - (rect.top + rect.height / 2);
    let a = ((Math.atan2(dy, dx) * 180) / Math.PI - RING.start + 360) % 360;
    if (a > RING.sweep) a = a > RING.sweep + (360 - RING.sweep) / 2 ? 0 : RING.sweep;
    const raw = this._tmin + (a / RING.sweep) * (this._tmax - this._tmin);
    return clamp(Math.round(raw * 2) / 2, this._tmin, this._tmax);
  }
  _editable() {
    const c = this._stateOf(this._config.entity);
    return c && c.state !== "off" && c.state !== "unavailable";
  }
  _dragStart(e) {
    if (!this._editable()) return;
    const box = this.shadowRoot.getElementById("ringbox");
    // l'anello è sensibile solo vicino alla traccia, non sui pulsanti/centro
    if (e.target.closest(".stepper button")) return;
    const rect = box.getBoundingClientRect();
    const dist = Math.hypot(e.clientX - (rect.left + rect.width / 2), e.clientY - (rect.top + rect.height / 2)) / (rect.width / 200);
    if (dist < RING.r - 28) return;
    box.setPointerCapture && box.setPointerCapture(e.pointerId);
    this._drag = { value: this._angleToValue(e) };
    this._update();
  }
  _dragMove(e) {
    if (!this._drag) return;
    this._drag.value = this._angleToValue(e);
    this._update();
  }
  _dragEnd(e) {
    if (!this._drag) return;
    const value = this._drag.value;
    this._drag = null;
    this._commitTarget(value);
    void e;
  }
  _currentTarget() {
    const c = this._stateOf(this._config.entity);
    const a = (c && c.attributes) || {};
    return num(a.temperature) ?? num(a.target_effective);
  }
  _step(delta) {
    if (!this._editable()) return;
    const base = this._pendingTarget ?? this._currentTarget() ?? 20;
    const value = clamp(Math.round((base + delta) * 2) / 2, this._tmin, this._tmax);
    this._pendingTarget = value;
    this._update();
    clearTimeout(this._stepTimer);
    this._stepTimer = setTimeout(() => this._commitTarget(value), 600);
  }
  _commitTarget(value) {
    this._pendingTarget = value;
    this._hass.callService("climate", "set_temperature", { entity_id: this._config.entity, temperature: value });
    clearTimeout(this._pendingClear);
    this._pendingClear = setTimeout(() => { this._pendingTarget = null; this._update(); }, 2500);
    this._update();
  }

  /* ---- aggiornamento della vista ---- */
  _update() {
    if (!this._built) return;
    const root = this.shadowRoot, zone = this._zone();
    if (!zone) return;
    const climate = this._stateOf(this._config.entity), a = climate.attributes;
    const ent = (k) => this._stateOf(zone.entities[k]);
    const gl = (k) => this._stateOf(this._info.global_entities[k]);
    const mode = climate.state;
    const current = num(a.current_temperature);
    const target = this._drag ? this._drag.value : this._pendingTarget ?? this._currentTarget();
    const heating = a.hvac_action === "heating" || (ent("decision") && ["heating", "preheat", "frost"].includes(ent("decision").state) && a.relay_on === true);
    const off = mode === "off";

    root.getElementById("title").textContent = this._config.name || zone.name;
    const box = root.getElementById("ringbox");
    box.classList.toggle("heating", !!heating && !off);
    box.classList.toggle("off", off);
    box.setAttribute("aria-valuenow", target ?? "");
    box.setAttribute("aria-valuetext", `${fmtTemp(target)} °C`);
    box.setAttribute("aria-label", `${zone.name}: ${this._t("target")}`);

    const range = this._tmax - this._tmin;
    const deg = (v) => RING.start + (clamp(v, this._tmin, this._tmax) - this._tmin) / range * RING.sweep;
    const fill = root.getElementById("fill");
    if (target !== null && !off) {
      const end = deg(target);
      fill.setAttribute("d", end - RING.start < 0.5 ? "" : arcPath(RING.start, end));
      const [tx, ty] = polar(end);
      const th = root.getElementById("thumb");
      th.setAttribute("cx", tx); th.setAttribute("cy", ty); th.style.display = "";
    } else {
      fill.setAttribute("d", "");
      root.getElementById("thumb").style.display = "none";
    }
    const cur = root.getElementById("cur");
    if (current !== null) {
      const [cx, cy] = polar(deg(current), RING.r);
      cur.setAttribute("cx", cx); cur.setAttribute("cy", cy); cur.style.display = "";
    } else cur.style.display = "none";

    root.getElementById("bigtemp").innerHTML = `${fmtTemp(current)}<small>°C</small>`;
    root.getElementById("sub").textContent = off ? this._t("off") : `${this._t("target")} ${fmtTemp(target)} °C`;
    const decision = ent("decision");
    const decText = decision && this._t(`decisions.${decision.state}`);
    root.getElementById("status").textContent = off ? "" : (decText && decText !== `decisions.${decision.state}` ? decText : (heating ? this._t("decisions.heating") : this._t("decisions.idle")));
    const can = this._editable();
    root.getElementById("minus").disabled = !can || (target ?? 0) <= this._tmin;
    root.getElementById("plus").disabled = !can || (target ?? 0) >= this._tmax;

    root.querySelectorAll(".modes button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.mode === mode)));

    // banner simulazione
    const sim = gl("simulation");
    const banner = root.getElementById("banner");
    const showSim = this._config.show_simulation && sim && sim.state === "on";
    banner.hidden = !showSim;
    banner.textContent = showSim ? this._t("simulation") : "";

    // azioni: boost / annulla override
    const actions = root.getElementById("actions");
    let html = `<button class="chip accent" data-act="boost">🔥 ${esc(this._t("boost"))}</button>`;
    if (a.override_active) {
      const until = a.override_until ? new Date(a.override_until) : null;
      const time = until ? until.toLocaleTimeString(this._locale(), { hour: "2-digit", minute: "2-digit" }) : "";
      html += `<button class="chip" data-act="cancel">✕ ${esc(this._t("cancel_override"))}${time ? ` · ${esc(this._t("override_until", { time }))}` : ""}</button>`;
    }
    actions.innerHTML = html;

    // reason + prossimo cambio
    const reason = a.reason ? this._t(`reasons.${a.reason}`) : "";
    root.getElementById("next").innerHTML = this._nextHtml(a, zone, reason);

    // info
    const info = [];
    const hum = num((ent("humidity") || {}).state) ?? num(a.humidity);
    if (this._config.show_humidity && hum !== null) info.push(`<span class="chip">💧 ${fmtTemp(hum, 0)} %</span>`);
    if (this._config.show_window) {
      const wsp = a.window_suspended === true;
      info.push(`<span class="chip ${wsp ? "warn" : ""}">🪟 ${esc(this._t(wsp ? "window_open" : "window_closed"))}</span>`);
    }
    const out = gl("outdoor_temperature");
    if (this._config.show_outdoor && out && num(out.state) !== null) info.push(`<span class="chip">🌡 ${esc(this._t("outdoor"))} ${fmtTemp(num(out.state))} °C</span>`);
    const pres = gl("presence"), pmode = gl("presence_mode");
    if (this._config.show_presence && pres) {
      const forced = pmode && pmode.state !== "auto";
      info.push(`<span class="chip">👤 ${esc(this._t(pres.state === "on" ? "present" : "absent"))}${forced ? ` (${esc(this._t("forced"))})` : ""}</span>`);
    }
    root.getElementById("info").innerHTML = info.join("");
  }

  _locale() { return (this._hass.locale && this._hass.locale.language) || this._hass.language || "it"; }

  _nextHtml(a, zone, reason) {
    const parts = [];
    if (reason) parts.push(`<b>${esc(reason)}</b>`);
    if (a.next_change) {
      const d = new Date(a.next_change), now = new Date();
      const day0 = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
      const diff = Math.round((day0(d) - day0(now)) / 864e5);
      const time = d.toLocaleTimeString(this._locale(), { hour: "2-digit", minute: "2-digit" });
      const when = diff === 0 ? this._t("today") : diff === 1 ? this._t("tomorrow") : d.toLocaleDateString(this._locale(), { weekday: "short" });
      let preset = a.next_preset;
      if (preset === "comfort" && a.present === false && !zone.ignore_presence) preset = "assenza";
      const tempState = preset && this._stateOf(zone.entities[`preset_${preset}`]);
      const t = tempState && num(tempState.state);
      const label = preset ? `${this._t(`presets.${preset}`)}${t !== null && t !== undefined ? ` ${fmtTemp(t)} °C` : ""}` : "";
      parts.push(`${esc(this._t("next_change"))}: ${esc(when)} ${esc(time)}${label ? ` → ${esc(label)}` : ""}`);
    } else {
      parts.push(esc(this._t("next_none")));
    }
    return parts.join("<br>");
  }

  /* ====================== finestra di programmazione ====================== */
  async _openDialog() {
    const zone = this._zone();
    if (!zone) return;
    const dlg = (this._dialog = {
      zone, tab: "slots", day: DAY_ORDER[(new Date().getDay() + 6) % 7],
      week: null, holidays: null, origWeek: "", origHolidays: "", log: null,
      error: "", ok: "", busy: false,
    });
    this._mountDialog();
    try {
      const [w, h] = await Promise.all([
        this._hass.callWS({ type: "ghisa_climate/schedule/get", zone_id: zone.id }),
        this._hass.callWS({ type: "ghisa_climate/holidays/get" }),
      ]);
      dlg.week = JSON.parse(JSON.stringify(w.week));
      dlg.holidays = JSON.parse(JSON.stringify(h.holidays));
      dlg.origWeek = JSON.stringify(dlg.week);
      dlg.origHolidays = JSON.stringify(dlg.holidays);
    } catch (err) {
      dlg.error = (err && err.message) || String(err);
    }
    this._renderDialog();
  }

  _mountDialog() {
    this._closeDialogEl();
    const el = document.createElement("div");
    el.className = "overlay";
    el.innerHTML = `<div class="sheet" role="dialog" aria-modal="true"></div>`;
    el.addEventListener("click", (e) => { if (e.target === el) this._closeDialog(); });
    el.addEventListener("keydown", (e) => { if (e.key === "Escape") this._closeDialog(); });
    this.shadowRoot.appendChild(el);
    this._dialogEl = el;
    this._renderDialog();
  }
  _closeDialogEl() { if (this._dialogEl) { this._dialogEl.remove(); this._dialogEl = null; } }
  _closeDialog() { this._closeDialogEl(); this._dialog = null; }

  _dirty() {
    const d = this._dialog;
    return !!d && !!d.week && (JSON.stringify(d.week) !== d.origWeek || JSON.stringify(d.holidays) !== d.origHolidays);
  }

  _validateDay(slots) {
    const max = this._info.max_slots_per_day;
    if (slots.length > max) return this._t("err_max");
    const items = slots.map((s) => [toMinutes(s.start), toMinutes(s.end)]);
    for (const [a, b] of items) if (!(a < b)) return this._t("err_order");
    const sorted = [...items].sort((x, y) => x[0] - y[0]);
    for (let i = 1; i < sorted.length; i++) if (sorted[i][0] < sorted[i - 1][1]) return this._t("err_overlap");
    return "";
  }
  _validateAll() {
    const d = this._dialog;
    for (const day of DAY_ORDER) {
      const e = this._validateDay(d.week[day] || []);
      if (e) return `${this._t(`days.${day}`)}: ${e}`;
    }
    for (const h of d.holidays || []) if (h.end_date < h.start_date) return this._t("err_dates");
    return "";
  }

  _renderDialog() {
    const el = this._dialogEl, d = this._dialog;
    if (!el || !d) return;
    const sheet = el.querySelector(".sheet");
    const tabs = ["slots", "holidays", "log"];
    const validation = d.week ? this._validateAll() : "";
    sheet.innerHTML = `
      <header><h2>${esc(this._config.name || d.zone.name)} · ${esc(this._t("schedule"))}</h2>
        <button class="iconbtn" data-a="close" aria-label="${esc(this._t("close"))}">✕</button></header>
      <div class="tabs" role="tablist">${tabs.map((k) =>
        `<button role="tab" data-tab="${k}" aria-selected="${d.tab === k}">${esc(this._t(`tab_${k === "slots" ? "slots" : k}`))}</button>`).join("")}</div>
      <div class="content">${d.week || d.tab === "log" ? this._tabHtml() : `<div class="empty">${esc(d.error || this._t("loading"))}</div>`}</div>
      <footer>
        <span class="${d.error ? "err" : "ok"}" role="status">${esc(d.error || validation || d.ok)}</span>
        <button class="btn" data-a="close">${esc(this._t("cancel"))}</button>
        <button class="btn primary" data-a="save" ${!d.week || !this._dirty() || validation || d.busy ? "disabled" : ""}>${esc(this._t("save"))}</button>
      </footer>`;
    this._bindDialog(sheet);
  }

  _presetOptions(list, selected) {
    return list.map((p) => `<option value="${p}" ${p === selected ? "selected" : ""}>${esc(this._t(`presets.${p}`))}</option>`).join("");
  }

  _tabHtml() {
    const d = this._dialog;
    if (d.tab === "slots") return this._slotsHtml();
    if (d.tab === "holidays") return this._holidaysHtml();
    return this._logHtml();
  }

  _slotsHtml() {
    const d = this._dialog, slots = d.week[d.day] || [];
    const segs = slots.map((s) => {
      const a = toMinutes(s.start), b = toMinutes(s.end);
      if (!(a < b)) return "";
      return `<div class="seg ${esc(s.preset)}" style="left:${(a / 14.4).toFixed(2)}%;width:${((b - a) / 14.4).toFixed(2)}%"></div>`;
    }).join("");
    const legend = this._info.slot_presets.map((p) => {
      const st = this._stateOf(d.zone.entities[`preset_${p}`]);
      const v = st && num(st.state);
      return `<span><span class="dot seg ${p}" style="position:static"></span>${esc(this._t(`presets.${p}`))}${v !== null && v !== undefined ? ` ${fmtTemp(v)} °`: ""}</span>`;
    }).join("");
    const rows = slots.map((s, i) => {
      const mid = s.end === "24:00";
      return `<div class="row" data-i="${i}">
        <label class="f">${esc(this._t("from"))}<input type="time" data-f="start" value="${esc(s.start)}" step="300"></label>
        <label class="f">${esc(this._t("to"))}<input type="time" data-f="end" value="${mid ? "00:00" : esc(s.end)}" step="300" ${mid ? "disabled" : ""}></label>
        <div class="full">
          <select data-f="preset" aria-label="Preset">${this._presetOptions(this._info.slot_presets, s.preset)}</select>
          <label class="copy"><input type="checkbox" data-f="mid" ${mid ? "checked" : ""}>${esc(this._t("midnight"))}</label>
          <button class="iconbtn" data-a="del" aria-label="Elimina">🗑</button>
        </div></div>`;
    }).join("");
    const dayErr = this._validateDay(slots);
    return `
      <div class="days" role="group">${DAY_ORDER.map((k) =>
        `<button data-day="${k}" aria-pressed="${k === d.day}">${esc(this._t(`days.${k}`))}</button>`).join("")}</div>
      <div><div class="timeline">${segs}</div>
        <div class="ticks"><span>0</span><span>6</span><span>12</span><span>18</span><span>24</span></div></div>
      <div class="legend">${legend}</div>
      ${rows || `<div class="empty">${esc(this._t("no_slots"))}</div>`}
      ${dayErr ? `<div class="err">${esc(dayErr)}</div>` : ""}
      <div><button class="btn" data-a="add" ${slots.length >= this._info.max_slots_per_day ? "disabled" : ""}>+ ${esc(this._t("add_slot"))}</button></div>
      <div class="copy">${esc(this._t("copy_day"))}
        ${DAY_ORDER.filter((k) => k !== d.day).map((k) => `<label><input type="checkbox" data-copy="${k}">${esc(this._t(`days.${k}`))}</label>`).join("")}
        <button class="btn" data-a="copy">${esc(this._t("copy"))}</button></div>`;
  }

  _holidaysHtml() {
    const d = this._dialog, zones = this._info.zones;
    const rows = (d.holidays || []).map((h, i) => {
      const sel = h.zones.length === 0 ? "all" : h.zones.length === 1 ? h.zones[0] : "custom";
      return `<div class="row" data-h="${i}">
        <label class="f">${esc(this._t("from"))}<input type="date" data-f="start_date" value="${esc(h.start_date)}"></label>
        <label class="f">${esc(this._t("to"))}<input type="date" data-f="end_date" value="${esc(h.end_date)}"></label>
        <div class="full">
          <select data-f="preset" aria-label="Preset">${this._presetOptions(this._info.holiday_presets, h.preset)}</select>
          <select data-f="zones" aria-label="Zone">
            <option value="all" ${sel === "all" ? "selected" : ""}>${esc(this._t("all_zones"))}</option>
            ${zones.map((z) => `<option value="${esc(z.id)}" ${sel === z.id ? "selected" : ""}>${esc(z.name)}</option>`).join("")}
            ${sel === "custom" ? `<option value="custom" selected>${esc(this._t("several_zones"))}</option>` : ""}
          </select>
          <button class="iconbtn" data-a="delh" aria-label="Elimina">🗑</button>
        </div></div>`;
    }).join("");
    return `${rows || `<div class="empty">${esc(this._t("no_holidays"))}</div>`}
      <div><button class="btn" data-a="addh">+ ${esc(this._t("add_holiday"))}</button></div>`;
  }

  _logHtml() {
    const d = this._dialog;
    if (d.log === null) {
      d.log = "loading";
      this._hass.callWS({ type: "ghisa_climate/log", zone_id: d.zone.id, limit: 50 })
        .then((r) => { d.log = r.events; this._renderDialog(); })
        .catch((e) => { d.log = []; d.error = (e && e.message) || String(e); this._renderDialog(); });
      return `<div class="empty">${esc(this._t("loading"))}</div>`;
    }
    if (d.log === "loading") return `<div class="empty">${esc(this._t("loading"))}</div>`;
    if (!d.log.length) return `<div class="empty">${esc(this._t("no_log"))}</div>`;
    const rows = d.log.map((e) => {
      const when = new Date(e.ts).toLocaleString(this._locale(), { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
      const txt = this._t(`decisions.${e.reason}`);
      return `<tr><td>${esc(when)}</td><td>${e.heat ? "🔥" : "·"} ${esc(txt)}${e.sim ? " ⓢ" : ""}</td><td>${fmtTemp(e.temp)}</td><td>${fmtTemp(e.target)}</td></tr>`;
    }).join("");
    return `<table><thead><tr><th></th><th></th><th>${esc(this._t("current"))}</th><th>${esc(this._t("target"))}</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  _bindDialog(sheet) {
    const d = this._dialog;
    sheet.querySelectorAll("[data-tab]").forEach((b) => b.addEventListener("click", () => { d.tab = b.dataset.tab; d.error = ""; d.ok = ""; this._renderDialog(); }));
    sheet.querySelectorAll("[data-a=close]").forEach((b) => b.addEventListener("click", () => this._closeDialog()));
    const save = sheet.querySelector("[data-a=save]");
    if (save) save.addEventListener("click", () => this._save());
    if (!d.week) return;
    sheet.querySelectorAll("[data-day]").forEach((b) => b.addEventListener("click", () => { d.day = b.dataset.day; this._renderDialog(); }));
    const add = sheet.querySelector("[data-a=add]");
    if (add) add.addEventListener("click", () => {
      const slots = d.week[d.day] = d.week[d.day] || [];
      const last = slots.reduce((m, s) => Math.max(m, toMinutes(s.end)), 360);
      const start = Math.min(last, 1380), end = Math.min(start + 120, 1440);
      slots.push({ start: fromMinutes(start), end: fromMinutes(end), preset: this._info.slot_presets[0] });
      this._renderDialog();
    });
    sheet.querySelectorAll(".row[data-i]").forEach((row) => {
      const i = Number(row.dataset.i);
      const slot = d.week[d.day][i];
      row.querySelectorAll("[data-f]").forEach((inp) => inp.addEventListener("change", () => {
        const f = inp.dataset.f;
        if (f === "mid") slot.end = inp.checked ? "24:00" : fromMinutes(Math.min(toMinutes(slot.start) + 60, 1439));
        else if (f === "end") slot.end = inp.value || slot.end;
        else if (f === "start") slot.start = inp.value || slot.start;
        else slot[f] = inp.value;
        this._renderDialog();
      }));
      const del = row.querySelector("[data-a=del]");
      del.addEventListener("click", () => { d.week[d.day].splice(i, 1); this._renderDialog(); });
    });
    const copy = sheet.querySelector("[data-a=copy]");
    if (copy) copy.addEventListener("click", () => {
      sheet.querySelectorAll("[data-copy]").forEach((c) => {
        if (c.checked) d.week[c.dataset.copy] = JSON.parse(JSON.stringify(d.week[d.day] || []));
      });
      this._renderDialog();
    });
    // ferie
    const addh = sheet.querySelector("[data-a=addh]");
    if (addh) addh.addEventListener("click", () => {
      const today = new Date().toISOString().slice(0, 10);
      d.holidays.push({ id: "", start_date: today, end_date: today, preset: this._info.holiday_presets[0], zones: [] });
      this._renderDialog();
    });
    sheet.querySelectorAll(".row[data-h]").forEach((row) => {
      const i = Number(row.dataset.h), h = d.holidays[i];
      row.querySelectorAll("[data-f]").forEach((inp) => inp.addEventListener("change", () => {
        const f = inp.dataset.f;
        if (f === "zones") { if (inp.value === "all") h.zones = []; else if (inp.value !== "custom") h.zones = [inp.value]; }
        else h[f] = inp.value;
        this._renderDialog();
      }));
      row.querySelector("[data-a=delh]").addEventListener("click", () => { d.holidays.splice(i, 1); this._renderDialog(); });
    });
  }

  async _save() {
    const d = this._dialog;
    if (!d || d.busy) return;
    d.busy = true; d.error = ""; d.ok = "";
    this._renderDialog();
    try {
      if (JSON.stringify(d.week) !== d.origWeek) {
        const week = {};
        for (const day of DAY_ORDER) {
          week[day] = [...(d.week[day] || [])].sort((a, b) => toMinutes(a.start) - toMinutes(b.start))
            .map((s) => ({ start: s.start, end: s.end, preset: s.preset }));
        }
        const r = await this._hass.callWS({ type: "ghisa_climate/schedule/set", zone_id: d.zone.id, week });
        d.week = JSON.parse(JSON.stringify(r.week));
        d.origWeek = JSON.stringify(d.week);
      }
      if (JSON.stringify(d.holidays) !== d.origHolidays) {
        const r = await this._hass.callWS({ type: "ghisa_climate/holidays/set", holidays: d.holidays });
        d.holidays = JSON.parse(JSON.stringify(r.holidays));
        d.origHolidays = JSON.stringify(d.holidays);
      }
      d.ok = this._t("saved");
    } catch (err) {
      const code = err && err.code;
      d.error = code === "unauthorized" ? this._t("admin_needed") : (err && err.message) || String(err);
    }
    d.busy = false;
    this._renderDialog();
  }

  disconnectedCallback() { clearTimeout(this._stepTimer); clearTimeout(this._pendingClear); }
}

/* ============================== editor visuale ============================== */
class GhisaClimateCardEditor extends HTMLElement {
  constructor() { super(); this._config = {}; this._hass = null; }
  setConfig(config) { this._config = { ...config }; this._render(); }
  set hass(hass) { this._hass = hass; if (this._form) this._form.hass = hass; else this._render(); }

  _schema() {
    return [
      { name: "entity", required: true, selector: { entity: { integration: "ghisa_climate", domain: "climate" } } },
      { name: "name", selector: { text: {} } },
      { name: "show_humidity", selector: { boolean: {} } },
      { name: "show_window", selector: { boolean: {} } },
      { name: "show_outdoor", selector: { boolean: {} } },
      { name: "show_presence", selector: { boolean: {} } },
      { name: "show_simulation", selector: { boolean: {} } },
    ];
  }
  _label(name) {
    const map = { entity: "config_entity", name: "config_name", show_humidity: "config_humidity", show_window: "config_window",
      show_outdoor: "config_outdoor", show_presence: "config_presence", show_simulation: "config_simulation" };
    return tr(this._hass, map[name] || name);
  }
  _data() {
    return { show_humidity: true, show_window: true, show_outdoor: true, show_presence: true, show_simulation: true, ...this._config };
  }
  _emit(config) {
    this._config = config;
    this.dispatchEvent(new CustomEvent("config-changed", { detail: { config }, bubbles: true, composed: true }));
  }
  _render() {
    if (!this._hass) return;
    if (customElements.get("ha-form")) {
      if (!this._form) {
        this.innerHTML = "";
        this._form = document.createElement("ha-form");
        this._form.computeLabel = (s) => this._label(s.name);
        this._form.addEventListener("value-changed", (e) => this._emit(e.detail.value));
        this.appendChild(this._form);
      }
      this._form.hass = this._hass;
      this._form.schema = this._schema();
      this._form.data = this._data();
      return;
    }
    // ripiego senza ha-form: campi nativi
    const data = this._data();
    const climates = Object.keys(this._hass.states).filter((e) => e.startsWith("climate.") && this._hass.states[e].attributes.zone_id !== undefined);
    this.innerHTML = `<div style="display:grid;gap:12px;padding:8px">
      <label>${esc(this._label("entity"))}<select data-k="entity">${climates.map((e) => `<option value="${esc(e)}" ${e === data.entity ? "selected" : ""}>${esc(e)}</option>`).join("")}</select></label>
      <label>${esc(this._label("name"))}<input data-k="name" value="${esc(data.name || "")}"></label>
      ${["show_humidity", "show_window", "show_outdoor", "show_presence", "show_simulation"].map((k) =>
        `<label><input type="checkbox" data-k="${k}" ${data[k] ? "checked" : ""}> ${esc(this._label(k))}</label>`).join("")}
    </div>`;
    this.querySelectorAll("[data-k]").forEach((el) => el.addEventListener("change", () => {
      const cfg = { ...this._data() };
      cfg[el.dataset.k] = el.type === "checkbox" ? el.checked : el.value;
      if (el.dataset.k === "name" && !el.value) delete cfg.name;
      this._emit(cfg);
    }));
  }
}

if (!customElements.get(CARD_TAG)) customElements.define(CARD_TAG, GhisaClimateCard);
if (!customElements.get(EDITOR_TAG)) customElements.define(EDITOR_TAG, GhisaClimateCardEditor);
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === CARD_TAG)) {
  window.customCards.push({
    type: CARD_TAG,
    name: "Riscaldamento Intelligente",
    description: "Card di zona: anello del termostato, comandi, fasce settimanali, ferie e registro.",
    preview: true,
  });
}
console.info(`%c RISCALDAMENTO INTELLIGENTE %c ${CARD_VERSION} `, "color:#fff;background:#d46b00;font-weight:700", "color:#d46b00");
