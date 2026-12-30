"""Test the config flow for the ADS Custom integration."""

from __future__ import annotations

import ast
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.ads_custom.config_flow import (
    AdsConfigFlow,
    AdsEntitySubentryFlowHandler,
    AdsOptionsFlowHandler,
    DEFAULT_NEW_DEVICE_NAME,
    DEVICE_OPTION_CREATE_NEW,
)
import custom_components.ads_custom.device_registry_compat as compat
from custom_components.ads_custom.const import SINGLE_SUBENTRY_UNIQUE_ID
from custom_components.ads_custom.entity import resolve_device_name, to_suggested_object_id


class TestDeviceClassLists:
    """Tests for device class lists."""

    def test_binary_sensor_device_classes_includes_none_option(self):
        """Test that binary sensor device classes list includes (None) option as first element."""
        config_flow_path = Path(__file__).parent.parent / "custom_components" / "ads_custom" / "config_flow.py"
        with open(config_flow_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        # Find the BINARY_SENSOR_DEVICE_CLASSES assignment
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "BINARY_SENSOR_DEVICE_CLASSES":
                        # Get the first element
                        if isinstance(node.value, ast.List):
                            first_elem = node.value.elts[0]
                            # Should be a dict with "label" and "value" keys
                            assert isinstance(first_elem, ast.Dict)
                            # Extract keys and values
                            keys = [k.value for k in first_elem.keys if isinstance(k, ast.Constant)]
                            values = [v.value for v in first_elem.values if isinstance(v, ast.Constant)]
                            assert "label" in keys
                            assert "value" in keys
                            label_idx = keys.index("label")
                            value_idx = keys.index("value")
                            assert values[label_idx] == "(None)"
                            assert values[value_idx] == ""
                            return
        pytest.fail("BINARY_SENSOR_DEVICE_CLASSES not found in config_flow.py")

    def test_sensor_device_classes_includes_none_option(self):
        """Test that sensor device classes list includes (None) option as first element."""
        config_flow_path = Path(__file__).parent.parent / "custom_components" / "ads_custom" / "config_flow.py"
        with open(config_flow_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "SENSOR_DEVICE_CLASSES":
                        if isinstance(node.value, ast.List):
                            first_elem = node.value.elts[0]
                            assert isinstance(first_elem, ast.Dict)
                            keys = [k.value for k in first_elem.keys if isinstance(k, ast.Constant)]
                            values = [v.value for v in first_elem.values if isinstance(v, ast.Constant)]
                            assert "label" in keys
                            assert "value" in keys
                            label_idx = keys.index("label")
                            value_idx = keys.index("value")
                            assert values[label_idx] == "(None)"
                            assert values[value_idx] == ""
                            return
        pytest.fail("SENSOR_DEVICE_CLASSES not found in config_flow.py")

    def test_cover_device_classes_includes_none_option(self):
        """Test that cover device classes list includes (None) option as first element."""
        config_flow_path = Path(__file__).parent.parent / "custom_components" / "ads_custom" / "config_flow.py"
        with open(config_flow_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "COVER_DEVICE_CLASSES":
                        if isinstance(node.value, ast.List):
                            first_elem = node.value.elts[0]
                            assert isinstance(first_elem, ast.Dict)
                            keys = [k.value for k in first_elem.keys if isinstance(k, ast.Constant)]
                            values = [v.value for v in first_elem.values if isinstance(v, ast.Constant)]
                            assert "label" in keys
                            assert "value" in keys
                            label_idx = keys.index("label")
                            value_idx = keys.index("value")
                            assert values[label_idx] == "(None)"
                            assert values[value_idx] == ""
                            return
        pytest.fail("COVER_DEVICE_CLASSES not found in config_flow.py")

    def test_valve_device_classes_includes_none_option(self):
        """Test that valve device classes list includes (None) option as first element."""
        config_flow_path = Path(__file__).parent.parent / "custom_components" / "ads_custom" / "config_flow.py"
        with open(config_flow_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "VALVE_DEVICE_CLASSES":
                        if isinstance(node.value, ast.List):
                            first_elem = node.value.elts[0]
                            assert isinstance(first_elem, ast.Dict)
                            keys = [k.value for k in first_elem.keys if isinstance(k, ast.Constant)]
                            values = [v.value for v in first_elem.values if isinstance(v, ast.Constant)]
                            assert "label" in keys
                            assert "value" in keys
                            label_idx = keys.index("label")
                            value_idx = keys.index("value")
                            assert values[label_idx] == "(None)"
                            assert values[value_idx] == ""
                            return
        pytest.fail("VALVE_DEVICE_CLASSES not found in config_flow.py")

    @pytest.mark.parametrize(
        "constant_name",
        [
            "BINARY_SENSOR_DEVICE_CLASSES",
            "SENSOR_DEVICE_CLASSES",
            "COVER_DEVICE_CLASSES",
            "VALVE_DEVICE_CLASSES",
        ],
    )
    def test_all_device_class_options_are_dicts(self, constant_name: str):
        """Test that all device class options are in dict format for proper SelectSelector validation."""
        config_flow_path = Path(__file__).parent.parent / "custom_components" / "ads_custom" / "config_flow.py"
        with open(config_flow_path, "r", encoding="utf-8") as f:
            tree = ast.parse(f.read())

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == constant_name:
                        if isinstance(node.value, ast.List):
                            # Check all elements are dicts
                            for elem in node.value.elts:
                                assert isinstance(elem, ast.Dict), f"All options in {constant_name} must be dicts"
                            return
        pytest.fail(f"{constant_name} not found in config_flow.py")


class TestRemoveEmptyOptionalFields:
    """Tests for _remove_empty_optional_fields helper method."""

    _remove_empty_optional_fields = staticmethod(
        AdsEntitySubentryFlowHandler._remove_empty_optional_fields
    )

    def test_removes_none_value(self):
        """Test that None values are removed."""
        data = {"field1": "value", "field2": None, "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" not in data
        assert data == {"field1": "value", "field3": "other"}

    def test_removes_empty_string(self):
        """Test that empty strings are removed."""
        data = {"field1": "value", "field2": "", "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" not in data
        assert data == {"field1": "value", "field3": "other"}

    def test_removes_whitespace_only_string(self):
        """Test that whitespace-only strings are removed."""
        data = {"field1": "value", "field2": "   ", "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" not in data
        assert data == {"field1": "value", "field3": "other"}

    def test_removes_empty_list(self):
        """Test that empty lists are removed."""
        data = {"field1": "value", "field2": [], "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" not in data
        assert data == {"field1": "value", "field3": "other"}

    def test_removes_empty_dict(self):
        """Test that empty dicts are removed."""
        data = {"field1": "value", "field2": {}, "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" not in data
        assert data == {"field1": "value", "field3": "other"}

    def test_preserves_zero(self):
        """Test that zero (0) values are preserved."""
        data = {"field1": "value", "field2": 0, "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" in data
        assert data["field2"] == 0

    def test_preserves_false(self):
        """Test that False values are preserved."""
        data = {"field1": "value", "field2": False, "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" in data
        assert data["field2"] is False

    def test_preserves_valid_string(self):
        """Test that non-empty strings are preserved."""
        data = {"field1": "value", "field2": "temperature", "field3": "other"}
        self._remove_empty_optional_fields(data, "field2")
        assert "field2" in data
        assert data["field2"] == "temperature"

    def test_handles_missing_field(self):
        """Test that missing fields are handled gracefully."""
        data = {"field1": "value", "field3": "other"}
        # Should not raise an error
        self._remove_empty_optional_fields(data, "field2")
        assert data == {"field1": "value", "field3": "other"}

    def test_handles_multiple_fields(self):
        """Test that multiple fields can be processed at once."""
        data = {
            "field1": "value",
            "field2": "",
            "field3": None,
            "field4": "other",
            "field5": "  ",
        }
        self._remove_empty_optional_fields(
            data, "field2", "field3", "field5"
        )
        assert data == {"field1": "value", "field4": "other"}


class TestRemoveClearedOptionalFields:
    """Tests for _remove_cleared_optional_fields helper method."""

    _remove_cleared_optional_fields = staticmethod(
        AdsEntitySubentryFlowHandler._remove_cleared_optional_fields
    )

    def test_removes_old_value_when_absent_from_user_input(self):
        """Test that old device_class is removed when user selects (None)."""
        old_data = {"adsvar": "GVL.Sensor", "name": "Test", "device_class": "battery"}
        user_input = {"adsvar": "GVL.Sensor", "name": "Test"}
        merged = dict(old_data)
        merged.update(user_input)
        self._remove_cleared_optional_fields(merged, user_input, "device_class")
        assert "device_class" not in merged

    def test_preserves_value_when_present_in_user_input(self):
        """Test that device_class is preserved when user selects a new value."""
        old_data = {"adsvar": "GVL.Sensor", "name": "Test", "device_class": "battery"}
        user_input = {"adsvar": "GVL.Sensor", "name": "Test", "device_class": "door"}
        merged = dict(old_data)
        merged.update(user_input)
        self._remove_cleared_optional_fields(merged, user_input, "device_class")
        assert merged["device_class"] == "door"

    def test_no_error_when_field_not_in_old_data(self):
        """Test that missing fields in old data are handled gracefully."""
        old_data = {"adsvar": "GVL.Sensor", "name": "Test"}
        user_input = {"adsvar": "GVL.Sensor", "name": "Test"}
        merged = dict(old_data)
        merged.update(user_input)
        self._remove_cleared_optional_fields(merged, user_input, "device_class")
        assert "device_class" not in merged

    def test_handles_multiple_fields(self):
        """Test that multiple optional fields can be cleared at once."""
        old_data = {
            "name": "Test",
            "device_class": "battery",
            "state_class": "measurement",
        }
        user_input = {"name": "Test"}
        merged = dict(old_data)
        merged.update(user_input)
        self._remove_cleared_optional_fields(
            merged, user_input, "device_class", "state_class"
        )
        assert "device_class" not in merged
        assert "state_class" not in merged

    def test_clears_only_absent_fields(self):
        """Test that only absent fields are cleared, present ones preserved."""
        old_data = {
            "name": "Test",
            "device_class": "battery",
            "state_class": "measurement",
        }
        user_input = {"name": "Test", "state_class": "total"}
        merged = dict(old_data)
        merged.update(user_input)
        self._remove_cleared_optional_fields(
            merged, user_input, "device_class", "state_class"
        )
        assert "device_class" not in merged
        assert merged["state_class"] == "total"


class TestReconfigureForms:
    """Regression tests for reconfigure forms to ensure clearable fields work correctly.
    
    These tests verify that optional clearable fields (device_class, state_class) do NOT
    have default= parameters in vol.Optional(), and that suggested_values is used instead.
    This prevents the bug where defaults would prevent clearing fields.
    """

    @staticmethod
    def _get_config_flow_tree() -> ast.Module:
        """Load and parse the config_flow.py file."""
        config_flow_path = (
            Path(__file__).parent.parent
            / "custom_components"
            / "ads_custom"
            / "config_flow.py"
        )
        with open(config_flow_path, "r", encoding="utf-8") as f:
            return ast.parse(f.read())

    @staticmethod
    def _get_function_node(tree: ast.Module, function_name: str) -> ast.AsyncFunctionDef | ast.FunctionDef | None:
        """Find a function definition by name in the AST, including async methods."""
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function_name:
                return node
        return None

    @staticmethod
    def _find_optional_field_in_function(
        func_node: ast.AsyncFunctionDef | ast.FunctionDef, field_name: str
    ) -> tuple[bool, bool]:
        """Check if a field is defined with vol.Optional and if it has a default.
        
        Returns:
            Tuple of (field_found, has_default)
        """
        for node in ast.walk(func_node):
            candidate_calls: list[ast.Call] = []

            # Look for subscript assignments like schema_dict[vol.Optional(...)]
            if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Call):
                candidate_calls.append(node.slice)

            # Also look for dict keys like {vol.Optional(...): selector.SelectSelector(...)}
            if isinstance(node, ast.Dict):
                for key in node.keys:
                    if isinstance(key, ast.Call):
                        candidate_calls.append(key)

            for call in candidate_calls:
                # Check if this is vol.Optional
                if (
                    isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "vol"
                    and call.func.attr == "Optional"
                ):
                    # Check if first argument is the field we're looking for
                    if call.args:
                        first_arg = call.args[0]
                        field_matches = False

                        # Handle both Name nodes (CONF_DEVICE_CLASS) and string literals
                        if isinstance(first_arg, ast.Name) and first_arg.id == field_name:
                            field_matches = True
                        elif isinstance(first_arg, ast.Constant) and first_arg.value == field_name:
                            field_matches = True

                        if field_matches:
                            # Check if there's a default= keyword argument
                            has_default = any(
                                kw.arg == "default" for kw in call.keywords
                            )
                            return True, has_default
        return False, False

    def test_reconfigure_sensor_device_class_has_no_default(self):
        """Test that device_class in configure_sensor has no default parameter."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, "async_step_configure_sensor")
        assert func is not None, "async_step_configure_sensor not found"

        found, has_default = self._find_optional_field_in_function(
            func, "CONF_DEVICE_CLASS"
        )
        assert found, "CONF_DEVICE_CLASS not found in async_step_configure_sensor"
        assert not has_default, (
            "CONF_DEVICE_CLASS must not have default= parameter in "
            "async_step_configure_sensor (breaks clearing functionality)"
        )

    def test_reconfigure_sensor_state_class_has_no_default(self):
        """Test that state_class in configure_sensor has no default parameter."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, "async_step_configure_sensor")
        assert func is not None, "async_step_configure_sensor not found"

        found, has_default = self._find_optional_field_in_function(
            func, "CONF_STATE_CLASS"
        )
        assert found, "CONF_STATE_CLASS not found in async_step_configure_sensor"
        assert not has_default, (
            "CONF_STATE_CLASS must not have default= parameter in "
            "async_step_configure_sensor (breaks clearing functionality)"
        )

    def test_reconfigure_binary_sensor_device_class_has_no_default(self):
        """Test that device_class in configure_binary_sensor has no default parameter."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, "async_step_configure_binary_sensor")
        assert func is not None, "async_step_configure_binary_sensor not found"

        found, has_default = self._find_optional_field_in_function(
            func, "CONF_DEVICE_CLASS"
        )
        assert found, "CONF_DEVICE_CLASS not found in async_step_configure_binary_sensor"
        assert not has_default, (
            "CONF_DEVICE_CLASS must not have default= parameter in "
            "async_step_configure_binary_sensor (breaks clearing functionality)"
        )

    def test_reconfigure_cover_device_class_has_no_default(self):
        """Test that device_class in configure_cover has no default parameter."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, "async_step_configure_cover")
        assert func is not None, "async_step_configure_cover not found"

        found, has_default = self._find_optional_field_in_function(
            func, "CONF_DEVICE_CLASS"
        )
        assert found, "CONF_DEVICE_CLASS not found in async_step_configure_cover"
        assert not has_default, (
            "CONF_DEVICE_CLASS must not have default= parameter in "
            "async_step_configure_cover (breaks clearing functionality)"
        )

    def test_reconfigure_valve_device_class_has_no_default(self):
        """Test that device_class in configure_valve has no default parameter."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, "async_step_configure_valve")
        assert func is not None, "async_step_configure_valve not found"

        found, has_default = self._find_optional_field_in_function(
            func, "CONF_DEVICE_CLASS"
        )
        assert found, "CONF_DEVICE_CLASS not found in async_step_configure_valve"
        assert not has_default, (
            "CONF_DEVICE_CLASS must not have default= parameter in "
            "async_step_configure_valve (breaks clearing functionality)"
        )


class TestDeviceAssignmentSupport:
    """Tests for configurable entity-to-device assignment support."""

    _config_flow_ast_cache: ast.Module | None = None

    @classmethod
    def _get_config_flow_tree(cls) -> ast.Module:
        """Load and parse config_flow.py once and reuse the AST."""
        if cls._config_flow_ast_cache is None:
            config_flow_path = (
                Path(__file__).parent.parent
                / "custom_components"
                / "ads_custom"
                / "config_flow.py"
            )
            with open(config_flow_path, "r", encoding="utf-8") as file:
                cls._config_flow_ast_cache = ast.parse(file.read())
        return cls._config_flow_ast_cache

    @staticmethod
    def _get_function_node(tree: ast.Module, function_name: str) -> ast.AsyncFunctionDef | None:
        """Find an async function definition by name."""
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == function_name:
                return node
        return None

    @staticmethod
    def _function_references_name(func_node: ast.AsyncFunctionDef, name: str) -> bool:
        """Return True if function references a given variable name."""
        return any(
            (isinstance(node, ast.Name) and node.id == name)
            or (isinstance(node, ast.Attribute) and node.attr == name)
            for node in ast.walk(func_node)
        )

    @pytest.mark.parametrize(
        "function_name",
        [
            "async_step_configure_switch",
            "async_step_configure_sensor",
            "async_step_configure_binary_sensor",
            "async_step_configure_light",
            "async_step_configure_cover",
            "async_step_configure_valve",
            "async_step_configure_select",
            "async_step_configure_switch",
            "async_step_configure_sensor",
            "async_step_configure_binary_sensor",
            "async_step_configure_light",
            "async_step_configure_cover",
            "async_step_configure_valve",
            "async_step_configure_select",
        ],
    )
    def test_device_assignment_fields_used_in_entity_forms(self, function_name: str):
        """Ensure each add/reconfigure form uses device assignment fields."""
        tree = self._get_config_flow_tree()
        func = self._get_function_node(tree, function_name)
        assert func is not None, f"{function_name} not found"
        assert self._function_references_name(func, "_device_assignment_schema"), (
            f"{function_name} should include device assignment schema"
        )


class _Flow(AdsEntitySubentryFlowHandler):
    """Subentry flow bound to a fake hub entry, without a running HA."""

    def __init__(self, entry, language: str = "en") -> None:
        super().__init__()
        self._test_entry = entry
        self.hass = MagicMock()
        self.hass.config.language = language
        # The conftest shim's ConfigSubentryFlow is an empty stand-in.
        self.add_suggested_values_to_schema = lambda schema, suggested: schema
        self.async_show_form = lambda **kw: {"type": "form", **kw}
        self.async_abort = lambda **kw: {"type": "abort", **kw}

    @property
    def entry(self):
        return self._test_entry


class _OptionsFlow(AdsOptionsFlowHandler):
    """Options flow bound to a fake hub entry."""

    def __init__(self, entry) -> None:
        self._test_entry = entry
        self.hass = MagicMock()
        self.async_show_form = lambda **kw: {"type": "form", **kw}
        self.async_abort = lambda **kw: {"type": "abort", **kw}
        self.async_create_entry = lambda **kw: {"type": "create_entry", **kw}

    @property
    def entry(self):
        return self._test_entry


def _entry(entities, entry_id="entry-id"):
    """Fake hub entry holding one "entities" subentry."""
    subentry = SimpleNamespace(
        data=MappingProxyType({"entities": entities}),
        subentry_type="entity",
        unique_id=SINGLE_SUBENTRY_UNIQUE_ID,
    )
    return SimpleNamespace(
        entry_id=entry_id, title="ADS (hub)", subentries={"sub-1": subentry}
    )


def _device(registry_id, identifier, entry_id, name="Device", *, subentry_ids=()):
    """Fake device registry entry usable in both device models."""
    device = MagicMock()
    device.id = registry_id
    device.identifiers = {("ads_custom", identifier)}
    device.name_by_user = None
    device.name = name
    # 2026.8+ model: one owning entry (and optionally subentry)
    device.config_entry_id = entry_id
    # pre-2026.8 model: direct and/or subentry associations
    device.config_entries = {entry_id} if not subentry_ids else set()
    device.config_entries_subentries = (
        {entry_id: set(subentry_ids)} if subentry_ids else {}
    )
    return device


def _registry(*devices):
    registry = MagicMock()
    registry.devices = {d.id: d for d in devices}
    by_identifiers = {frozenset(d.identifiers): d for d in devices}
    registry.async_get_device.side_effect = (
        lambda identifiers: by_identifiers.get(frozenset(identifiers))
    )
    registry.async_get_device_by_identifier.side_effect = (
        lambda identifier, entry_id: next(
            (
                d
                for d in devices
                if identifier in d.identifiers and d.config_entry_id == entry_id
            ),
            None,
        )
    )
    return registry


class TestResolveDeviceAssignment:
    """Tests for _resolve_device_assignment helper behavior."""

    def _flow(self):
        flow = _Flow(_entry([]))
        flow._get_device_assignment_options = lambda: [
            {"label": "Pump", "value": "dev-1"},
            {"label": "Create new device", "value": DEVICE_OPTION_CREATE_NEW},
        ]
        return flow

    def test_create_new_uses_typed_device_name(self):
        user_input = {
            "name": "Temperature",
            "selected_device_id": DEVICE_OPTION_CREATE_NEW,
            "entity_device_name": "  Boiler ",
        }
        device_id, device_name = self._flow()._resolve_device_assignment(user_input)

        assert device_id and device_id != DEVICE_OPTION_CREATE_NEW
        assert device_name == "Boiler"
        # selection fields are consumed so they are not stored on the entity
        assert "selected_device_id" not in user_input
        assert "entity_device_name" not in user_input

    def test_create_new_falls_back_to_entity_name_then_default(self):
        flow = self._flow()
        _, name = flow._resolve_device_assignment(
            {"name": "Temperature", "selected_device_id": DEVICE_OPTION_CREATE_NEW}
        )
        assert name == "Temperature"
        _, name = flow._resolve_device_assignment({})
        assert name == DEFAULT_NEW_DEVICE_NAME

    def test_each_new_device_gets_a_distinct_id(self):
        flow = self._flow()
        first, _ = flow._resolve_device_assignment({})
        second, _ = flow._resolve_device_assignment({})
        assert first != second

    def test_existing_device_uses_registry_label_or_typed_name(self):
        flow = self._flow()
        assert flow._resolve_device_assignment({"selected_device_id": "dev-1"}) == (
            "dev-1",
            "Pump",
        )
        assert flow._resolve_device_assignment(
            {"selected_device_id": "dev-1", "entity_device_name": "Renamed"}
        ) == ("dev-1", "Renamed")


class TestDeviceRegistryMembershipHandling:
    """Tests for device registry lookups scoped to this hub."""

    def test_device_options_include_subentry_linked_devices_pre_2026_8(self, monkeypatch):
        """Devices linked only through a subentry must appear in the picker."""
        monkeypatch.setattr(compat, "SINGLE_CONFIG_ENTRY_DEVICES", False)
        flow = _Flow(_entry([]))
        registry = _registry(
            _device("r1", "direct-device", "entry-id"),
            _device("r2", "subentry-device", "entry-id", subentry_ids={"sub-1"}),
            _device("r3", "foreign-device", "other-entry"),
        )
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.dr.async_get", lambda hass: registry
        )

        values = {o["value"] for o in flow._get_device_assignment_options()}

        assert {"direct-device", "subentry-device", DEVICE_OPTION_CREATE_NEW} <= values
        assert "foreign-device" not in values

    def test_device_options_scoped_to_owning_entry_2026_8(self, monkeypatch):
        monkeypatch.setattr(compat, "SINGLE_CONFIG_ENTRY_DEVICES", True)
        flow = _Flow(_entry([]))
        registry = _registry(
            _device("r1", "mine", "entry-id", name="Zeta"),
            _device("r2", "mine-too", "entry-id", name="Alpha"),
            _device("r3", "foreign", "other-entry"),
        )
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.dr.async_get", lambda hass: registry
        )

        options = flow._get_device_assignment_options()

        # sorted by label, "create new" always last
        assert [o["value"] for o in options] == ["mine-too", "mine", DEVICE_OPTION_CREATE_NEW]

    def test_resolve_device_name_prefers_existing_registry_name(self, monkeypatch):
        """Existing devices should keep their registry name instead of the fallback."""
        device = MagicMock()
        device.name_by_user = None
        device.name = "Existing device"

        registry = MagicMock()
        registry.async_get_device.return_value = device

        monkeypatch.setattr("custom_components.ads_custom.entity.dr.async_get", lambda hass: registry)

        resolved_name = resolve_device_name(MagicMock(), "device-id", "Fallback name", "entry-id")

        assert resolved_name == "Existing device"

    def test_to_suggested_object_id_transliterates_umlauts(self):
        """Umlauts should be transliterated before slugification."""
        assert to_suggested_object_id("Kühlung ein") == "kuehlung_ein"

    def test_to_suggested_object_id_transliterates_sharp_s(self):
        """ß should be transliterated to ss before slugification."""
        assert to_suggested_object_id("Straße") == "strasse"


class TestDeleteEmptyDevices:
    """Bulk deletion of devices that no entity is assigned to."""

    ENTITIES = [{"unique_id": "e1", "name": "E1", "entity_device_id": "assigned-device"}]

    def _setup(self, monkeypatch, single_entry_model):
        monkeypatch.setattr(compat, "SINGLE_CONFIG_ENTRY_DEVICES", single_entry_model)
        flow = _OptionsFlow(_entry(self.ENTITIES))
        assigned = _device("r-assigned", "assigned-device", "entry-id")
        empty = _device("r-empty", "empty-device", "entry-id", name="Empty one")
        other = _device("r-other", "other-device", "other-entry")
        registry = _registry(assigned, empty, other)
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.dr.async_get", lambda hass: registry
        )
        return flow, registry, empty

    def test_lists_only_unassigned_devices_of_this_hub(self, monkeypatch):
        flow, _, _ = self._setup(monkeypatch, True)
        assert flow._empty_device_ids() == ["empty-device"]
        assert flow._empty_device_names() == ["Empty one"]

    def test_delete_removes_device_2026_8(self, monkeypatch):
        flow, registry, empty = self._setup(monkeypatch, True)

        assert flow._delete_empty_devices() == 1

        registry.async_remove_device.assert_called_once_with(empty.id)

    def test_delete_detaches_entry_pre_2026_8(self, monkeypatch):
        flow, registry, empty = self._setup(monkeypatch, False)

        assert flow._delete_empty_devices() == 1

        registry.async_update_device.assert_called_once_with(
            empty.id, remove_config_entry_id="entry-id"
        )

    async def test_options_flow_deletes_when_requested(self, monkeypatch):
        flow, registry, empty = self._setup(monkeypatch, True)
        result = await flow.async_step_init({"delete_empty_devices": True})
        assert result == {"type": "abort", "reason": "empty_devices_deleted"}
        registry.async_remove_device.assert_called_once_with(empty.id)

    async def test_options_flow_reports_nothing_to_delete(self, monkeypatch):
        monkeypatch.setattr(compat, "SINGLE_CONFIG_ENTRY_DEVICES", True)
        flow = _OptionsFlow(_entry(self.ENTITIES))
        registry = _registry(_device("r1", "assigned-device", "entry-id"))
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.dr.async_get", lambda hass: registry
        )
        result = await flow.async_step_init({"delete_empty_devices": True})
        assert result["type"] == "form"
        assert result["errors"] == {"base": "no_empty_devices"}

    async def test_options_flow_shows_device_tree(self, monkeypatch):
        flow, _, _ = self._setup(monkeypatch, True)
        result = await flow.async_step_init()
        assert result["step_id"] == "init"
        tree = result["description_placeholders"]["device_map"]
        assert "ADS (hub)" in tree and "E1" in tree


class TestSelectEntityStep:
    """The "manage entities" step: edit and delete."""

    ENTITIES = [
        {"unique_id": "u-b", "name": "Beta", "entity_type": "switch", "adsvar": "GVL.b",
         "entity_device_id": "dev-1"},
        {"unique_id": "u-a", "name": "Alpha", "entity_type": "sensor", "adsvar": "GVL.a",
         "entity_device_id": "dev-1"},
    ]

    def _flow(self, entities=None):
        flow = _Flow(_entry(self.ENTITIES if entities is None else entities))
        flow._get_device_assignment_options = lambda: [
            {"label": "Pump", "value": "dev-1"},
            {"label": "Create new device", "value": DEVICE_OPTION_CREATE_NEW},
        ]
        return flow

    async def test_reconfigure_entry_point_lists_entities(self):
        result = await self._flow().async_step_reconfigure()
        assert result["step_id"] == "select_entity"

    async def test_no_entities_aborts(self):
        result = await self._flow([]).async_step_select_entity()
        assert result == {"type": "abort", "reason": "no_entities"}

    async def test_missing_selection_is_an_error(self):
        result = await self._flow().async_step_select_entity({})
        assert result["errors"] == {"base": "no_entity_selected"}

    async def test_unknown_entity_is_an_error(self):
        result = await self._flow().async_step_select_entity(
            {"selected_entity_unique_id": "nope"}
        )
        assert result["errors"] == {"base": "entity_not_found"}

    async def test_edit_opens_form_for_entity_type_and_keeps_unique_id(self):
        flow = self._flow()
        result = await flow.async_step_select_entity(
            {"selected_entity_unique_id": "u-b"}
        )
        assert result["step_id"] == "configure_switch"
        assert flow._editing_unique_id == "u-b"
        assert flow._duplicating is False
        assert flow._entity_data["name"] == "Beta"

    async def test_delete_removes_entity(self, monkeypatch):
        removed = []
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.async_remove_entity_from_single_subentry",
            lambda hass, entry, uid: removed.append(uid),
        )
        result = await self._flow().async_step_select_entity(
            {"selected_entity_unique_id": "u-a", "delete_entity": True}
        )
        assert result == {"type": "abort", "reason": "entity_deleted"}
        assert removed == ["u-a"]

    async def test_unsupported_entity_type_aborts(self):
        flow = self._flow([{"unique_id": "x", "name": "X", "entity_type": "weird"}])
        result = await flow.async_step_select_entity({"selected_entity_unique_id": "x"})
        assert result == {"type": "abort", "reason": "entity_type_not_supported"}

    async def test_options_are_sorted_by_name_with_type(self):
        result = await self._flow().async_step_select_entity()
        schema = result["data_schema"].schema
        selector_obj = next(v for k, v in schema.items() if k == "selected_entity_unique_id")
        labels = [o["label"] for o in selector_obj.config["options"]]
        assert labels == ["Alpha (Sensor)", "Beta (Switch)"]

    async def test_edit_save_replaces_entity_in_place(self, monkeypatch):
        flow = self._flow()
        replaced = []
        monkeypatch.setattr(
            "custom_components.ads_custom.config_flow.async_replace_entity_in_single_subentry",
            lambda hass, entry, uid, data: replaced.append((uid, data)),
        )
        flow._editing_unique_id = "u-b"
        result = flow._save_entity(
            entity_type="switch",
            user_input={"name": "Beta2", "adsvar": "GVL.b", "selected_device_id": "dev-1"},
        )
        assert result == {"type": "abort", "reason": "reconfigure_successful"}
        uid, data = replaced[0]
        assert uid == "u-b" and data["unique_id"] == "u-b"
        assert data["name"] == "Beta2" and data["entity_device_id"] == "dev-1"


class TestHubOptionsFlowSupport:
    def test_config_flow_returns_hub_options_flow_handler(self):
        flow = AdsConfigFlow.async_get_options_flow(MagicMock())
        assert isinstance(flow, AdsOptionsFlowHandler)
