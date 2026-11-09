"""Fixture comuni: abilita le integrazioni custom nell'ambiente di test di HA."""

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Rende visibile custom_components/ghisa_climate a ogni test."""
    yield
