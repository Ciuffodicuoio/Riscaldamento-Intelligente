# Riscaldamento Intelligente

> ## ⚠️ Progetto sperimentale, in sviluppo
> Questa integrazione è **in fase sperimentale** e non è terminata né validata su larga scala:
> il comportamento, i nomi delle entità e le impostazioni possono cambiare tra una versione e l'altra,
> senza compatibilità garantita. Pilota un relè collegato a una **caldaia**: usala solo se sai cosa
> stai facendo, tieni sempre a portata di mano il comando manuale dell'impianto e **non fare
> affidamento su di essa come unica protezione antigelo**. Viene fornita "così com'è", senza garanzie.
> È sviluppata e provata su un solo impianto (termosifoni in ghisa, due zone, Shelly 1): su altri
> impianti non è stata testata.

Integrazione per Home Assistant: termostato per zone con schedule settimanale, ferie, boost e
algoritmo intelligente (modo predittivo in arrivo) pensato per impianti a termosifoni in ghisa (alta inerzia termica).

> **Stato: v0.4.1, fase sperimentale.** Controller classico (isteresi per la ghisa, tempi
> minimi, preriscaldo, antigelo, ripiego senza sensori) che pilota i relè, più, in sola osservazione:
> modello termico appreso (guadagno °C/h per zona, sensore `…_modello_guadagno`) ed esportazione
> dello storico in CSV dalla card (scheda Registro). Lo storico registra anche umidità della zona,
> umidità esterna, radiazione solare e vento (entità facoltative in Opzioni → Generale; solo
> registrazione, non cambiano il comportamento). **Novità opzionale, spenta di default:**
> compensazione climatica del target (Opzioni → Parametri avanzati: °C in più per ogni °C sotto il
> riferimento esterno, con tetto). Parte in modalità "Solo simulazione" finché non spegni
> `switch.riscaldamento_simulazione`. Il modo predittivo arriva nelle parti successive.

## Installazione

### Con HACS (repository personalizzato)
1. HACS → menu ⋮ in alto a destra → **Repository personalizzati**.
2. Incolla l'URL di questo repository, categoria **Integrazione**, poi **Aggiungi**.
3. Cerca "Riscaldamento Intelligente" → **Scarica** → riavvia Home Assistant.

### Manuale
Copia la cartella `custom_components/ghisa_climate` in `/config/custom_components/` e riavvia Home Assistant.

## Configurazione
1. Impostazioni → Dispositivi e servizi → **Aggiungi integrazione** → "Riscaldamento Intelligente".
2. Inserisci le impostazioni generali (persone per la presenza, sensore esterno, entità meteo).
3. Apri **Configura** sull'integrazione e aggiungi le zone (relè, sensori di temperatura con pesi,
   umidità, finestre). Le modifiche valgono dopo **Salva ed esci**.

## Come decide il target (modalità AUTO)
override a tempo (boost o regolazione manuale) > ferie > fascia di schedule (ridotta ad "assenza"
se nessuno è in casa, salvo zone che ignorano la presenza) > preset di default.
L'antigelo è sempre il minimo. HEAT mantiene un preset; OFF lascia solo l'antigelo.

## La card
Si carica da sola (l'integrazione la serve e la registra nel frontend): dopo il riavvio aggiorna il
browser con un ricaricamento forzato, poi **Aggiungi card → Riscaldamento Intelligente**. In YAML:

```yaml
type: custom:ghisa-climate-card
entity: climate.riscaldamento_giorno   # una card per zona
```
Opzioni (anche dall'editor visuale): `name`, `show_humidity`, `show_window`, `show_outdoor`,
`show_presence`, `show_simulation`. Dall'icona calendario si apre la finestra con **fasce
settimanali**, **ferie** e **registro delle decisioni**; salvare richiede un utente amministratore.
Se la card non compare, aggiungi a mano la risorsa Lovelace (tipo *Modulo JavaScript*):
`/ghisa_climate_static/ghisa-climate-card.js`.

## Controllo e sicurezza
- **Simulazione** (predefinita): il controller calcola `richiesta_calore` e `decisione` per ogni zona e
  scrive il registro, senza toccare i relè. Spegnerla passa al comando reale; riaccenderla spegne i relè
  che aveva acceso lui.
- Modalità reale: comanda il relè con `homeassistant.turn_on/turn_off`, ritenta se fallisce e rinvia il
  comando ogni 15 minuti (configurabile). **Se usi un timer auto-off sullo Shelly, il rinvio deve essere
  più breve del timer**; uno scatto del timer è indistinguibile da un pulsante premuto.
- Pulsante fisico o app Shelly: il relè cambiato a mano dà "mano libera" fino al prossimo cambio di
  fascia (massimo la durata massima di override). L'antigelo ha sempre la precedenza.
- Preriscaldo: anticipo proporzionale al salto da recuperare (parametro iniziale 40 min/K, poi appreso),
  disattivabile per zona con `switch.riscaldamento_<zona>_preriscaldo`.
- Storico a intervalli di 5 minuti per l'apprendimento (30 giorni), registro delle ultime 200 decisioni.

## Servizi (sulle entità climate)
- `ghisa_climate.boost`: `duration` (ore), `until_next_change`, `temperature` oppure `preset` (default comfort, 2 h)
- `ghisa_climate.cancel_override`
- `ghisa_climate.set_schedule`: `{mon: [{start: "06:30", end: "08:30", preset: comfort}], ...}`
  (fasce dentro lo stesso giorno, fine fino a `24:00`; preset ammessi: comfort, assenza, notte)
- `climate.set_temperature`: regolazione manuale fino al prossimo cambio di fascia

## API WebSocket (per la card)
`ghisa_climate/info`, `schedule/get`, `schedule/set`, `holidays/get`, `holidays/set`, `log` (le scritture richiedono un amministratore).

## Test
    pip install pytest-homeassistant-custom-component
    pytest
