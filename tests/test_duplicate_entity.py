"""Tests for duplicating an ADS entity through the entities subentry flow."""

from __future__ import annotations

from types import MappingProxyType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.ads_custom.config_flow import (
    CONF_DELETE_ENTITY,
    CONF_DUPLICATE_ENTITY,
    CONF_SELECTED_ENTITY_UNIQUE_ID,
    AdsEntitySubentryFlowHandler,
)
from custom_components.ads_custom.device_groups import build_duplicate_entity_config

SOURCE = {
    "entity_type": "select",
    "unique_id": "orig-uid",
    "name": "Mode",
    "adsvar": "GVL.mode",
    "options": ["a", "b"],
    "entity_device_id": "dev-1",
    "entity_device_name": "Pump",
}


class TestBuildDuplicateEntityConfig:
    def test_drops_unique_id_and_marks_name(self):
        dup = build_duplicate_entity_config(SOURCE, " (copy)")
        assert "unique_id" not in dup
        assert dup["name"] == "Mode (copy)"
        assert dup["adsvar"] == "GVL.mode"
        assert dup["entity_device_id"] == "dev-1"

    def test_does_not_modify_or_share_source(self):
        dup = build_duplicate_entity_config(SOURCE)
        dup["options"].append("c")
        assert SOURCE["options"] == ["a", "b"]
        assert SOURCE["unique_id"] == "orig-uid"
        assert SOURCE["name"] == "Mode"

    def test_entity_without_name(self):
        dup = build_duplicate_entity_config({"adsvar": "GVL.x", "unique_id": "u"})
        assert dup == {"adsvar": "GVL.x"}


def _make_flow(language: str = "en"):
    """Build a subentry flow with a mocked hass and one stored entity."""
    flow = AdsEntitySubentryFlowHandler()
    flow.hass = MagicMock()
    flow.hass.config.language = language
    subentry = SimpleNamespace(
        data=MappingProxyType({"entities": [dict(SOURCE)]}),
        subentry_type="entity",
        unique_id="entities",
    )
    entry = SimpleNamespace(entry_id="hub", title="ADS", subentries={"s1": subentry})
    AdsEntitySubentryFlowHandler.entry = property(lambda self: entry)  # type: ignore[assignment]
    # The conftest shim's ConfigSubentryFlow is an empty stand-in.
    flow.add_suggested_values_to_schema = lambda schema, suggested: schema
    flow.async_show_form = lambda **kw: {"type": "form", **kw}
    flow.async_abort = lambda **kw: {"type": "abort", **kw}
    return flow


@pytest.fixture(autouse=True)
def _restore_entry_property():
    original = AdsEntitySubentryFlowHandler.__dict__["entry"]
    yield
    AdsEntitySubentryFlowHandler.entry = original  # type: ignore[assignment]


class TestDuplicateFlow:
    async def test_duplicate_opens_prefilled_form_for_new_entity(self):
        flow = _make_flow()
        flow._get_device_assignment_options = lambda: [
            {"label": "Pump", "value": "dev-1"},
            {"label": "Create new device", "value": "__create_new__"},
        ]
        result = await flow.async_step_select_entity(
            {CONF_SELECTED_ENTITY_UNIQUE_ID: "orig-uid", CONF_DUPLICATE_ENTITY: True}
        )
        assert result["type"] == "form"
        assert result["step_id"] == "configure_select"
        assert flow._editing_unique_id is None  # saved as a NEW entity
        assert flow._duplicating is True
        assert flow._entity_data["name"] == "Mode (copy)"
        assert "unique_id" not in flow._entity_data

    async def test_german_suffix(self):
        flow = _make_flow("de")
        assert flow._duplicate_name_suffix() == " (Kopie)"

    async def test_save_creates_new_unique_id_and_keeps_original(self, monkeypatch):
        flow = _make_flow()
        added = []
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.async_add_entity_to_single_subentry",
            lambda hass, entry, data: added.append(data),
        )
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.async_get_or_create_single_entities_subentry",
            lambda hass, entry: None,
        )
        flow._get_device_assignment_options = lambda: [
            {"label": "Pump", "value": "dev-1"}
        ]
        flow._duplicating = True
        flow._editing_unique_id = None
        result = flow._save_entity(
            entity_type="select",
            user_input={
                "name": "Mode (copy)",
                "adsvar": "GVL.mode2",
                "options": "a, b",
                "selected_device_id": "dev-1",
            },
            extra_data={"options": ["a", "b"]},
        )
        assert result == {"type": "abort", "reason": "entity_duplicated"}
        assert len(added) == 1
        assert added[0]["unique_id"] not in ("orig-uid", None)
        assert added[0]["entity_device_id"] == "dev-1"
        assert added[0]["adsvar"] == "GVL.mode2"

    async def test_duplicate_and_delete_together_is_an_error(self):
        flow = _make_flow()
        result = await flow.async_step_select_entity(
            {
                CONF_SELECTED_ENTITY_UNIQUE_ID: "orig-uid",
                CONF_DUPLICATE_ENTITY: True,
                CONF_DELETE_ENTITY: True,
            }
        )
        assert result["type"] == "form"
        assert result["errors"] == {"base": "conflicting_actions"}
