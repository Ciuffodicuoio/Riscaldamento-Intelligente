"""La card viene servita dall'integrazione e caricata nel frontend senza risorse manuali."""

from pathlib import Path

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.ghisa_climate.const import CARD_VERSION, FRONTEND_CARD_FILE, FRONTEND_URL_PATH

from tests.test_integration import _setup_full

CARD_JS = Path(__file__).parent.parent / "custom_components/ghisa_climate/frontend" / FRONTEND_CARD_FILE


async def test_card_is_served_and_registered(hass: HomeAssistant, hass_client, freezer):
    freezer.move_to("2026-11-04 09:00:00+00:00")
    assert await async_setup_component(hass, "http", {})  # http prima dell'integrazione, come in HA
    client = await hass_client()
    urls = set()
    hass.data["frontend_extra_module_url"] = urls  # al posto del frontend completo
    await _setup_full(hass)

    resp = await client.get(f"{FRONTEND_URL_PATH}/{FRONTEND_CARD_FILE}")
    assert resp.status == 200
    body = await resp.text()
    assert "ghisa-climate-card" in body and f'CARD_VERSION = "{CARD_VERSION}"' in body
    assert urls == {f"{FRONTEND_URL_PATH}/{FRONTEND_CARD_FILE}?v={CARD_VERSION}"}


async def test_setup_without_frontend_does_not_fail(hass: HomeAssistant, freezer):
    freezer.move_to("2026-11-04 09:00:00+00:00")
    entry = await _setup_full(hass)  # nessun http/frontend: la card non si registra e non è un errore
    assert entry.state.value == "loaded"


def test_card_version_matches_manifest():
    import json

    manifest = json.loads((CARD_JS.parent.parent / "manifest.json").read_text())
    assert manifest["version"] == CARD_VERSION
    assert f'const CARD_VERSION = "{CARD_VERSION}";' in CARD_JS.read_text()
