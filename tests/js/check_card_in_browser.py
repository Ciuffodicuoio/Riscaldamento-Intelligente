"""Test della card in Chromium headless con un `hass` simulato.

Esecuzione:  python3 tests/js/check_card_in_browser.py [cartella_screenshot]
Verifica: rendering, comandi, trascinamento dell'anello, editor delle fasce,
ferie, registro, layout a 360/768/1280 px, editor visuale ed errori in console.
"""
import json, math, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
JS = ROOT / "custom_components/ghisa_climate/frontend/ghisa-climate-card.js"
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else None
if SHOTS: SHOTS.mkdir(parents=True, exist_ok=True)

PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--primary-color:#e8a317;--text-primary-color:#1b1b1b;--primary-text-color:#e6e6e6;--secondary-text-color:#9aa0a6;
--card-background-color:#1c1c1e;--secondary-background-color:#2a2a2d;--divider-color:#3d3d40;--error-color:#ef5350;
--warning-color:#ffa600;--state-climate-heat-color:#ff7a1a;--info-color:#4a90d9;--disabled-text-color:#777}
body{margin:0;padding:12px;background:#101012;color:#e6e6e6;font-family:Roboto,Arial,sans-serif}
ha-card{display:block;background:var(--card-background-color);border-radius:16px;box-shadow:0 1px 3px #0008}
#host{max-width:var(--w,100%);margin:0 auto}
</style></head><body><div id="host"></div></body></html>"""

_TICK = [0]

def make_hass(now_iso, sim=True, **over):
    _TICK[0] += 1  # in HA last_updated cambia a ogni modifica di stato o attributi
    A = {"zone_id":"giorno","current_temperature":20.4,"temperature":21.0,"hvac_action":"idle","reason":"schedule",
         "next_change":now_iso,"next_preset":"comfort","present":True,"humidity":48,"window_suspended":False,
         "override_active":False,"relay_on":False,"target_effective":21.0}
    A.update(over.pop("attrs", {}))
    st = lambda s, a=None: {"state": s, "attributes": a or {}, "last_updated": f"t{_TICK[0]}"}
    states = {
        "climate.riscaldamento_giorno": st(over.pop("mode","auto"), A),
        "climate.riscaldamento_notte": st("auto", {"zone_id":"notte","current_temperature":19.0,"temperature":19.0}),
        "sensor.g_dec": st("idle"), "sensor.g_hum": st("48"), "binary_sensor.g_win": st("off"),
        "number.g_comfort": st("21"), "number.g_assenza": st("19"), "number.g_notte": st("19"),
        "number.g_ferie": st("17"), "number.g_antigelo": st("7"),
        "sensor.out": st("8.3"), "binary_sensor.presence": st("on"), "select.pmode": st("auto"),
        "switch.sim": st("on" if sim else "off"),
    }
    info = {"zones":[{"id":"giorno","name":"Giorno","ignore_presence":False,"entities":{
                "climate":"climate.riscaldamento_giorno","decision":"sensor.g_dec","humidity":"sensor.g_hum",
                "window_suspended":"binary_sensor.g_win","preset_comfort":"number.g_comfort","preset_assenza":"number.g_assenza",
                "preset_notte":"number.g_notte","preset_ferie":"number.g_ferie","preset_antigelo":"number.g_antigelo"}},
               {"id":"notte","name":"Notte","ignore_presence":True,"entities":{}}],
            "global_entities":{"outdoor_temperature":"sensor.out","presence":"binary_sensor.presence","presence_mode":"select.pmode","simulation":"switch.sim"},
            "presets":["comfort","assenza","notte","ferie","antigelo"],"slot_presets":["comfort","assenza","notte"],
            "holiday_presets":["ferie","antigelo"],"days":["mon","tue","wed","thu","fri","sat","sun"],
            "max_slots_per_day":12,"target_range":[5.0,30.0],"max_override_hours":8,"boost_duration_hours":2,"simulation":sim}
    return states, info

MOCK = """
window.__calls = []; window.__ws = [];
class HaCardShim extends HTMLElement { constructor(){ super(); this.attachShadow({mode:'open'}).innerHTML =
  '<style>:host{display:block;background:var(--card-background-color);border-radius:16px;box-shadow:0 1px 3px #0008}</style><slot></slot>'; } }
customElements.define('ha-card', HaCardShim);
window.__mkhass = (states, info, opts) => ({
  states, language: "it", locale: {language: "it"},
  callService: (d, s, data) => { window.__calls.push([d, s, data]); return Promise.resolve(); },
  callWS: (msg) => { window.__ws.push(msg);
    if (opts.failWS && msg.type.endsWith("/set")) return Promise.reject({code: opts.failWS, message: "boom"});
    if (msg.type === "ghisa_climate/info") return Promise.resolve(info);
    if (msg.type === "ghisa_climate/schedule/get") return Promise.resolve({week: opts.week});
    if (msg.type === "ghisa_climate/schedule/set") return Promise.resolve({week: msg.week});
    if (msg.type === "ghisa_climate/holidays/get") return Promise.resolve({holidays: opts.holidays});
    if (msg.type === "ghisa_climate/holidays/set") return Promise.resolve({holidays: msg.holidays.map((h,i)=>({...h,id:h.id||"id"+i}))});
    if (msg.type === "ghisa_climate/log") return Promise.resolve({events: opts.log});
    if (msg.type === "ghisa_climate/history") return Promise.resolve({columns: ["a","b"], zones: {giorno: [[1, 20.5], [2, null]]}});
    return Promise.reject({message: "?"}); },
});
"""

failures = []
def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond: failures.append(msg)

def week():
    w = {d: [] for d in ["mon","tue","wed","thu","fri","sat","sun"]}
    w["mon"] = [{"start":"06:30","end":"08:30","preset":"comfort"},{"start":"17:30","end":"23:00","preset":"comfort"}]
    return w

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width":1280,"height":900}, device_scale_factor=1)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content(PAGE)
    page.add_script_tag(content=MOCK)
    page.add_script_tag(path=str(JS))

    from datetime import datetime, timedelta
    nxt = (datetime.now() + timedelta(hours=2)).astimezone().isoformat()
    states, info = make_hass(nxt)
    opts = {"week": week(), "holidays": [], "log": [
        {"ts": nxt, "zone":"giorno","heat":True,"reason":"heating","temp":18.2,"target":19.0,"outdoor":7.0,"sim":True}]}
    page.evaluate("""([states, info, opts]) => {
        window.__states = states; window.__info = info; window.__opts = opts;
        const el = document.createElement('ghisa-climate-card');
        el.setConfig({entity: 'climate.riscaldamento_giorno'});
        document.getElementById('host').appendChild(el);
        el.hass = window.__mkhass(states, info, opts);
        window.__el = el; }""", [states, info, opts])
    page.wait_for_timeout(300)
    q = lambda sel: page.evaluate("(s) => { const e = window.__el.shadowRoot.querySelector(s); return e ? e.textContent.trim() : null }", sel)
    def shot(name):
        if SHOTS: page.screenshot(path=str(SHOTS / f"{name}.png"))
    def set_hass(**kw):
        s, i = make_hass(nxt, **kw)
        page.evaluate("([s,i,o]) => { window.__el.hass = window.__mkhass(s,i,o) }", [s, i, opts])
        page.wait_for_timeout(100)

    # ---- rendering base
    check(q("#title") == "Giorno", "titolo = nome zona")
    check("20,4" in (q("#bigtemp") or ""), "temperatura attuale 20,4")
    check("21,0" in (q("#sub") or ""), "target 21,0")
    check(q("#status") == "In attesa", "stato: In attesa")
    check(page.evaluate("() => !window.__el.shadowRoot.getElementById('banner').hidden"), "banner simulazione visibile")
    check("Comfort 21,0" in (q("#next") or ""), "prossimo cambio con preset e temperatura")
    info_txt = q("#info") or ""
    check("48 %" in info_txt and "8,3" in info_txt and "In casa" in info_txt and "Finestre chiuse" in info_txt, f"chip informativi ({info_txt!r})")
    check(page.evaluate("() => window.__el.shadowRoot.querySelector('.modes button[data-mode=auto]').getAttribute('aria-pressed')") == "true", "modalità Auto evidenziata")
    shot("desktop_auto_sim")

    set_hass(sim=False)
    check(page.evaluate("() => window.__el.shadowRoot.getElementById('banner').hidden"), "banner nascosto con simulazione spenta")
    set_hass(attrs={"hvac_action":"heating","relay_on":True})
    check(page.evaluate("() => window.__el.shadowRoot.getElementById('ringbox').classList.contains('heating')"), "anello 'heating' con hvac_action heating")
    set_hass(attrs={"window_suspended":True})
    check("Finestra aperta" in (q("#info") or ""), "avviso finestra aperta")
    set_hass(attrs={"present":False})
    check("Comfort 19,0" not in (q("#next") or "") and "Assenza 19,0" in (q("#next") or ""), "in assenza il comfort mostra Assenza 19,0")
    set_hass(attrs={"override_active":True,"override_until":nxt})
    check("Annulla" in (q("#actions") or ""), "pulsante annulla override")
    shot("desktop_override")

    # ---- comandi
    page.evaluate("window.__calls.length = 0")
    set_hass()
    page.evaluate("() => window.__el.shadowRoot.querySelector('.modes button[data-mode=heat]').click()")
    page.evaluate("() => window.__el.shadowRoot.querySelector('[data-act=boost]').click()")
    calls = page.evaluate("window.__calls")
    check(["climate","set_hvac_mode",{"entity_id":"climate.riscaldamento_giorno","hvac_mode":"heat"}] in calls, "click Manuale → set_hvac_mode heat")
    check(["ghisa_climate","boost",{"entity_id":"climate.riscaldamento_giorno"}] in calls, "click Boost → servizio boost")
    set_hass(attrs={"override_active":True,"override_until":nxt})
    page.evaluate("window.__calls.length = 0")
    page.evaluate("() => window.__el.shadowRoot.querySelector('[data-act=cancel]').click()")
    check(["ghisa_climate","cancel_override",{"entity_id":"climate.riscaldamento_giorno"}] in page.evaluate("window.__calls"), "click Annulla → cancel_override")

    set_hass()
    page.evaluate("window.__calls.length = 0")
    for _ in range(2): page.evaluate("() => window.__el.shadowRoot.getElementById('plus').click()")
    check("22,0" in (q("#sub") or ""), "due click + mostrano 22,0 subito")
    page.wait_for_timeout(900)
    temps = [c[2]["temperature"] for c in page.evaluate("window.__calls") if c[1] == "set_temperature"]
    check(temps == [22.0], f"i click ravvicinati diventano UNA chiamata set_temperature(22.0): {temps}")

    # ---- relè manuale: pulsante per riprendere il controllo
    s_m, i_m = make_hass(nxt)
    s_m["sensor.g_dec"]["state"] = "manual_relay"
    page.evaluate("([s,i,o]) => { window.__el.hass = window.__mkhass(s,i,o) }", [s_m, i_m, opts])
    page.wait_for_timeout(100)
    check("Riprendi il controllo" in (q("#actions") or ""), "relè manuale → pulsante 'Riprendi il controllo'")
    check("Relè manuale" in (q("#status") or ""), "relè manuale mostrato al centro")
    page.evaluate("window.__calls.length = 0")
    page.evaluate("() => window.__el.shadowRoot.querySelector('[data-act=cancel]').click()")
    check(["ghisa_climate","cancel_override",{"entity_id":"climate.riscaldamento_giorno"}] in page.evaluate("window.__calls"), "'Riprendi' → cancel_override")
    set_hass()
    check("Riprendi" not in (q("#actions") or ""), "pulsante 'Riprendi' assente in stato normale")

    # ---- trascinamento
    set_hass()
    page.evaluate("window.__calls.length = 0")
    box = page.evaluate("() => { const r = window.__el.shadowRoot.getElementById('ringbox').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
    cx, cy, R = box[0] + box[2]/2, box[1] + box[3]/2, 80 * box[2] / 200
    def at(deg):  # angolo SVG (0=est, orario)
        a = math.radians(deg); return cx + R*math.cos(a), cy + R*math.sin(a)
    def drag(deg_from, deg_to):
        x0,y0 = at(deg_from); page.mouse.move(x0,y0); page.mouse.down()
        x1,y1 = at(deg_to); page.mouse.move(x1,y1, steps=4); page.mouse.up()
    drag(135+270*(21-5)/25, 135+270*(24-5)/25)   # trascinamento: nessun effetto
    check(page.evaluate("window.__calls.length") == 0, "trascinare l'anello non cambia il target")
    page.mouse.click(*at(135+270*(24-5)/25))       # tocco sull'arco: nessun effetto
    check(page.evaluate("window.__calls.length") == 0, "toccare l'anello non cambia il target")
    page.mouse.move(cx, cy); page.mouse.down(); page.mouse.up()   # click al centro
    check(page.evaluate("window.__calls.length") == 0, "click al centro dell'anello non cambia il target")
    page.click("#plus") if False else page.evaluate("() => window.__el.shadowRoot.getElementById('plus').click()")
    page.wait_for_timeout(800)
    t = [c[2]["temperature"] for c in page.evaluate("window.__calls") if c[1]=="set_temperature"]
    check(len(t) == 1, f"il pulsante + imposta una sola volta il target → {t}")
    page.evaluate("window.__calls.length = 0")
    set_hass(mode="off")
    page.evaluate("() => window.__el.shadowRoot.getElementById('plus').click()")
    page.wait_for_timeout(800)
    check(page.evaluate("window.__calls.length") == 0, "con zona spenta il target non è modificabile")
    shot("desktop_off")
    set_hass()

    # ---- finestra programmazione
    page.evaluate("() => window.__el.shadowRoot.getElementById('open-sched').click()")
    page.wait_for_timeout(300)
    sr = lambda js: page.evaluate("(js) => { const r = window.__el.shadowRoot; return eval(js) }", js)
    check(sr("r.querySelectorAll('.overlay .row').length") in (0, 2), "finestra aperta")
    day = sr("r.querySelector('.days button[aria-pressed=true]').textContent")
    # seleziona lunedì
    sr("r.querySelector('.days button[data-day=mon]').click()")
    check(sr("r.querySelectorAll('.overlay .row').length") == 2, "lunedì mostra 2 fasce")
    check(sr("r.querySelectorAll('.timeline .seg').length") == 2, "timeline con 2 segmenti")
    check(sr("r.querySelector('[data-a=save]').disabled") is True, "Salva disabilitato senza modifiche")
    shot("desktop_dialog_mon")

    # aggiunge fascia sovrapposta → errore, Salva disabilitato
    sr("r.querySelector('[data-a=add]').click()")
    check(sr("r.querySelectorAll('.overlay .row').length") == 3, "aggiunta fascia")
    sr("(() => { const i = r.querySelectorAll('.row[data-i=\"2\"] input[type=time]')[0]; i.value='07:00'; i.dispatchEvent(new Event('change')); })()")
    check("sovrappongono" in sr("r.querySelector('footer span').textContent") and sr("r.querySelector('[data-a=save]').disabled") is True, "sovrapposizione → errore e Salva disabilitato")
    # sistema: 12:00–13:00
    sr("(() => { const i = r.querySelectorAll('.row[data-i=\"2\"] input[type=time]'); i[0].value='12:00'; i[0].dispatchEvent(new Event('change')); })()")
    sr("(() => { const i = r.querySelectorAll('.row[data-i=\"2\"] input[type=time]'); i[1].value='13:00'; i[1].dispatchEvent(new Event('change')); })()")
    check(sr("r.querySelector('[data-a=save]').disabled") is False, "fascia valida → Salva attivo")
    # ultima fascia fino a mezzanotte
    sr("(() => { const c = r.querySelector('.row[data-i=\"1\"] input[data-f=mid]'); c.checked=true; c.dispatchEvent(new Event('change')); })()")
    # copia lunedì su martedì
    sr("r.querySelector('[data-copy=tue]').click()")
    sr("r.querySelector('[data-a=copy]').click()")
    # le copie sono indipendenti: cambiare lunedì non deve cambiare martedì
    sr("(() => { const s = r.querySelector('.row[data-i=\"0\"] select[data-f=preset]'); s.value='notte'; s.dispatchEvent(new Event('change')); })()")
    sr("r.querySelector('.days button[data-day=tue]').click()")
    check(sr("r.querySelector('.row[data-i=\"0\"] select[data-f=preset]').value") == "comfort", "martedì copiato resta indipendente da lunedì")
    sr("r.querySelector('.days button[data-day=mon]').click()")
    sr("r.querySelector('[data-a=save]').click()")
    page.wait_for_timeout(300)
    sent = [m for m in page.evaluate("window.__ws") if m["type"] == "ghisa_climate/schedule/set"]
    check(len(sent) == 1 and sent[0]["zone_id"] == "giorno", "salvataggio → schedule/set della zona")
    if sent:
        w = sent[0]["week"]
        check([s["start"] for s in w["mon"]] == ["06:30","12:00","17:30"], f"fasce ordinate: {[s['start'] for s in w['mon']]}")
        check(w["mon"][2]["end"] == "24:00", "fine a mezzanotte salvata come 24:00")
        check(w["tue"][1:] == w["mon"][1:] and w["tue"][0]["preset"] == "comfort" and w["mon"][0]["preset"] == "notte", "copia su martedì")
        check(all(set(s) == {"start","end","preset"} for d in w.values() for s in d), "nessun campo extra inviato")
    check("Salvato" in sr("r.querySelector('footer span').textContent"), "conferma 'Salvato'")

    # ferie
    sr("r.querySelector('[data-tab=holidays]').click()")
    sr("r.querySelector('[data-a=addh]').click()")
    sr("(() => { const i = r.querySelector('.row[data-h=\"0\"] input[data-f=end_date]'); i.value='2000-01-01'; i.dispatchEvent(new Event('change')); })()")
    check("data di fine" in sr("r.querySelector('footer span').textContent"), "ferie con fine prima dell'inizio → errore")
    sr("(() => { const s = r.querySelector('.row[data-h=\"0\"] input[data-f=start_date]'); const e = r.querySelector('.row[data-h=\"0\"] input[data-f=end_date]'); s.value='2026-12-24'; s.dispatchEvent(new Event('change')); const e2 = r.querySelector('.row[data-h=\"0\"] input[data-f=end_date]'); e2.value='2026-12-30'; e2.dispatchEvent(new Event('change')); })()")
    sr("(() => { const z = r.querySelector('.row[data-h=\"0\"] select[data-f=zones]'); z.value='giorno'; z.dispatchEvent(new Event('change')); })()")
    sr("r.querySelector('[data-a=save]').click()")
    page.wait_for_timeout(300)
    hs = [m for m in page.evaluate("window.__ws") if m["type"] == "ghisa_climate/holidays/set"]
    check(len(hs) == 1 and hs[0]["holidays"][0]["zones"] == ["giorno"] and hs[0]["holidays"][0]["start_date"] == "2026-12-24", f"ferie salvate: {hs[0]['holidays'] if hs else None}")
    shot("desktop_dialog_holidays")

    # registro
    sr("r.querySelector('[data-tab=log]').click()")
    page.wait_for_timeout(300)
    check("Sta riscaldando" in sr("r.querySelector('.content').textContent") and "18,2" in sr("r.querySelector('.content').textContent"), "registro con evento")
    shot("desktop_dialog_log")
    check(sr("!!r.querySelector('[data-a=export]')"), "pulsante 'Esporta storico' presente nel Registro")
    page.evaluate("() => { window.__dl = null; const o = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { window.__dl = this.download; }; }")
    sr("r.querySelector('[data-a=export]').click()")
    page.wait_for_timeout(300)
    hq = [m for m in page.evaluate("window.__ws") if m["type"] == "ghisa_climate/history"]
    check(len(hq) == 1 and hq[0].get("zone_id") == "giorno", f"esportazione chiede lo storico della zona: {hq}")
    check(page.evaluate("window.__dl") == "storico_giorno.csv", f"file scaricato: {page.evaluate('window.__dl')}")
    # Escape chiude
    page.keyboard.press("Escape")
    sr("r.querySelector('.overlay') && r.querySelector('.overlay').dispatchEvent(new KeyboardEvent('keydown', {key:'Escape', bubbles:true}))")
    check(sr("r.querySelector('.overlay')") is None, "Esc chiude la finestra")

    # errore di permessi
    opts["failWS"] = "unauthorized"
    set_hass()
    page.evaluate("() => window.__el.shadowRoot.getElementById('open-sched').click()")
    page.wait_for_timeout(300)
    sr("r.querySelector('[data-a=add]').click()")
    sr("r.querySelector('[data-a=save]').click()")
    page.wait_for_timeout(300)
    check("amministratore" in sr("r.querySelector('footer span').textContent"), "utente non admin → messaggio chiaro")
    sr("r.querySelector('[data-a=close]').click()")
    del opts["failWS"]
    set_hass()

    # ---- layout responsivo
    for w, h in ((360, 800), (768, 1024), (1280, 900)):
        page.set_viewport_size({"width": w, "height": h})
        page.wait_for_timeout(150)
        overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
        check(overflow <= 0, f"nessuno scorrimento orizzontale a {w}px (eccesso {overflow})")
        cols = page.evaluate("() => getComputedStyle(window.__el.shadowRoot.querySelector('.body')).gridTemplateColumns.split(' ').length")
        if w == 360: check(cols == 1, "telefono: una colonna")
        if w == 1280: check(cols == 2, "ampio: due colonne")
        shot(f"layout_{w}")
    page.set_viewport_size({"width": 360, "height": 800})
    page.evaluate("() => window.__el.shadowRoot.getElementById('open-sched').click()")
    page.wait_for_timeout(300)
    sr("r.querySelector('.days button[data-day=mon]').click()")
    ov = page.evaluate("() => { const s = window.__el.shadowRoot.querySelector('.sheet'); return s.scrollWidth - s.clientWidth }")
    check(ov <= 0, f"finestra fasce senza scorrimento orizzontale a 360px ({ov})")
    shot("phone_dialog")
    sr("r.querySelector('[data-a=close]').click()")

    # ---- editor visuale
    page.evaluate("""() => {
      const ed = document.createElement('ghisa-climate-card-editor'); window.__ed = ed;
      window.__cfg = null; ed.addEventListener('config-changed', (e) => { window.__cfg = e.detail.config; });
      document.body.appendChild(ed); ed.hass = window.__mkhass(window.__states, window.__info, window.__opts); ed.setConfig({entity: 'climate.riscaldamento_giorno'}); }""")
    check(page.evaluate("() => !!window.__ed.querySelector('select[data-k=entity]')"), "editor di ripiego mostra la lista delle zone")
    page.evaluate("() => { const c = window.__ed.querySelector('input[data-k=show_outdoor]'); c.checked = false; c.dispatchEvent(new Event('change')); }")
    cfg = page.evaluate("window.__cfg")
    check(cfg and cfg["show_outdoor"] is False and cfg["entity"] == "climate.riscaldamento_giorno", f"editor emette config-changed: {cfg}")
    # con ha-form
    page.evaluate("""() => { class F extends HTMLElement {} customElements.define('ha-form', F);
      const ed = document.createElement('ghisa-climate-card-editor'); window.__ed2 = ed; document.body.appendChild(ed);
      ed.addEventListener('config-changed', (e) => { window.__cfg = e.detail.config; });
      ed.hass = window.__mkhass(window.__states, window.__info, window.__opts); ed.setConfig({entity: 'climate.riscaldamento_giorno', name: 'Zona X'}); }""")
    schema = page.evaluate("() => window.__ed2.querySelector('ha-form').schema.map(s => s.name)")
    check(schema == ["entity","name","show_humidity","show_window","show_outdoor","show_presence","show_simulation"], f"schema ha-form: {schema}")
    page.evaluate("() => { const f = window.__ed2.querySelector('ha-form'); f.dispatchEvent(new CustomEvent('value-changed', {detail: {value: {...f.data, name: 'Nuovo'}}})); }")
    check(page.evaluate("window.__cfg.name") == "Nuovo", "ha-form value-changed → config-changed")
    check(page.evaluate("() => window.__ed2.querySelector('ha-form').computeLabel({name:'show_window'})") == "Mostra finestre", "etichette in italiano nell'editor")

    # ---- stub config e stati degenerati
    stub = page.evaluate("() => customElements.get('ghisa-climate-card').getStubConfig(window.__mkhass(window.__states, window.__info, window.__opts))")
    check(stub == {"entity": "climate.riscaldamento_giorno"}, f"getStubConfig sceglie la zona Ghisa: {stub}")
    page.evaluate("""() => { const el = document.createElement('ghisa-climate-card'); window.__e3 = el; document.body.appendChild(el);
       el.setConfig({entity: 'climate.inesistente'}); el.hass = window.__mkhass(window.__states, window.__info, window.__opts); }""")
    page.wait_for_timeout(200)
    check("Non disponibile" in page.evaluate("() => window.__e3.shadowRoot.textContent"), "entità inesistente → messaggio, nessun errore")
    page.evaluate("""() => { const el = document.createElement('ghisa-climate-card'); window.__e4 = el; document.body.appendChild(el);
       el.setConfig({entity: 'climate.riscaldamento_giorno'});
       const h = window.__mkhass(window.__states, window.__info, window.__opts); h.callWS = () => Promise.reject({message: 'not_loaded'}); el.hass = h; }""")
    page.wait_for_timeout(200)
    check("non è attivo" in page.evaluate("() => window.__e4.shadowRoot.textContent"), "integrazione non caricata → messaggio")
    # XSS: nome zona con markup
    s2, i2 = make_hass(nxt); i2["zones"][0]["name"] = "<img src=x onerror=window.__xss=1>"
    page.evaluate("([s,i,o]) => { const el = document.createElement('ghisa-climate-card'); document.body.appendChild(el); el.setConfig({entity:'climate.riscaldamento_giorno'}); el.hass = window.__mkhass(s,i,o); window.__e5 = el; }", [s2, i2, opts])
    page.wait_for_timeout(200)
    page.evaluate("() => window.__e5.shadowRoot.getElementById('open-sched').click()")
    page.wait_for_timeout(300)
    check(page.evaluate("() => window.__xss") is None, "nome con markup non viene eseguito")

    check(errors == [], f"nessun errore in console: {errors}")
    b.close()

print("\nFALLITI:", len(failures))
sys.exit(1 if failures else 0)
