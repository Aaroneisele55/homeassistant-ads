"""Support for Automation Device Specification (ADS)."""

from __future__ import annotations

import logging
import uuid
from types import MappingProxyType

import pyads
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_DEVICE,
    CONF_DEVICE_CLASS,
    CONF_IP_ADDRESS,
    CONF_NAME,
    CONF_PORT,
    CONF_UNIQUE_ID,
    CONF_UNIT_OF_MEASUREMENT,
    EVENT_HOMEASSISTANT_STOP,
)
from homeassistant.core import Event, HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED

from .device_registry_compat import (
    async_ensure_device_subentry,
    async_get_device_by_identifier,
)
from .device_groups import (
    async_add_entity_to_single_subentry,
    get_single_entities_subentry,
    iter_entity_configs,
    with_entity_configs,
)
from homeassistant.helpers.typing import ConfigType

from .const import (
    CONF_ADS_VAR,
    CONF_ENTITY_DEVICE_ID,
    CONF_ENTITY_DEVICE_NAME,
    DOMAIN,
    AdsType,
    SINGLE_SUBENTRY_UNIQUE_ID,
    SUBENTRY_TYPE_ENTITY,
)
from .hub import AdsHub

_LOGGER = logging.getLogger(__name__)

# Helper constant for entity configuration
CONF_ENTITY_TYPE = "entity_type"

# Old migration constants (kept for backward compatibility during migration)
CONF_ENTRY_TYPE = "entry_type"
CONF_PARENT_ENTRY_ID = "parent_entry_id"
ENTRY_TYPE_HUB = "hub"
ENTRY_TYPE_ENTITY = "entity"

# Config schema for YAML configuration
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_DEVICE): vol.Coerce(str),
                vol.Optional(CONF_IP_ADDRESS): vol.Coerce(str),
                vol.Optional(CONF_PORT, default=48898): vol.Coerce(int),
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

ADS_TYPEMAP = {
    AdsType.BOOL: pyads.PLCTYPE_BOOL,
    AdsType.BYTE: pyads.PLCTYPE_BYTE,
    AdsType.INT: pyads.PLCTYPE_INT,
    AdsType.UINT: pyads.PLCTYPE_UINT,
    AdsType.SINT: pyads.PLCTYPE_SINT,
    AdsType.USINT: pyads.PLCTYPE_USINT,
    AdsType.DINT: pyads.PLCTYPE_DINT,
    AdsType.UDINT: pyads.PLCTYPE_UDINT,
    AdsType.WORD: pyads.PLCTYPE_WORD,
    AdsType.DWORD: pyads.PLCTYPE_DWORD,
    AdsType.REAL: pyads.PLCTYPE_REAL,
    AdsType.LREAL: pyads.PLCTYPE_LREAL,
    AdsType.STRING: pyads.PLCTYPE_STRING,
    AdsType.TIME: pyads.PLCTYPE_TIME,
    AdsType.DATE: pyads.PLCTYPE_DATE,
    AdsType.DATE_AND_TIME: pyads.PLCTYPE_DT,
    AdsType.TOD: pyads.PLCTYPE_TOD,
}

CONF_ADS_FACTOR = "factor"
CONF_ADS_TYPE = "adstype"
CONF_ADS_VALUE = "value"
DEFAULT_MIGRATED_DEVICE_NAME = "Default ADS Device"
LEGACY_DEFAULT_DEVICE_SUFFIX = "default-device"

# All platforms supported by this integration
PLATFORMS = [
    "binary_sensor",
    "sensor",
    "switch",
    "light",
    "cover",
    "valve",
    "select",
]

# Platform YAML keys to scan for entity migration (same as PLATFORMS)
_PLATFORM_KEYS = PLATFORMS

# Keys to copy per entity type when migrating from YAML
_ENTITY_KEYS: dict[str, list[str]] = {
    "sensor": [
        CONF_ADS_VAR, CONF_ADS_TYPE, CONF_ADS_FACTOR, CONF_NAME,
        CONF_DEVICE_CLASS, "state_class", CONF_UNIT_OF_MEASUREMENT, CONF_UNIQUE_ID,
    ],
    "binary_sensor": [
        CONF_ADS_VAR, CONF_ADS_TYPE, CONF_NAME, CONF_DEVICE_CLASS, CONF_UNIQUE_ID,
    ],
    "switch": [CONF_ADS_VAR, CONF_NAME, CONF_UNIQUE_ID],
    "light": [
        CONF_ADS_VAR, "adsvar_brightness", "adsvar_brightness_scale",
        "adsvar_brightness_type", CONF_NAME, CONF_UNIQUE_ID,
    ],
    "cover": [
        CONF_ADS_VAR, "adsvar_position", "adsvar_position_type",
        "adsvar_set_position", "adsvar_open", "adsvar_close", "adsvar_stop",
        "inverted", CONF_NAME, CONF_DEVICE_CLASS, CONF_UNIQUE_ID,
    ],
    "valve": [CONF_ADS_VAR, CONF_NAME, CONF_DEVICE_CLASS, CONF_UNIQUE_ID],
    "select": [CONF_ADS_VAR, CONF_NAME, "options", CONF_UNIQUE_ID],
}


def _collect_yaml_entities(config: ConfigType) -> list[dict]:
    """Collect entity configurations from YAML platform sections."""
    entities: list[dict] = []

    for platform_key in _PLATFORM_KEYS:
        platform_configs = config.get(platform_key, [])
        if not isinstance(platform_configs, list):
            platform_configs = [platform_configs]

        for pcfg in platform_configs:
            if not isinstance(pcfg, dict):
                continue
            if pcfg.get("platform") != DOMAIN:
                continue

            entity: dict = {CONF_ENTITY_TYPE: platform_key}
            allowed_keys = _ENTITY_KEYS.get(platform_key, [])
            for key in allowed_keys:
                if key in pcfg:
                    value = pcfg[key]
                    # Convert enum values to strings for JSON serialization
                    if hasattr(value, "value"):
                        value = value.value
                    entity[key] = value

            # Ensure every migrated entity has a unique_id
            if not entity.get(CONF_UNIQUE_ID):
                entity[CONF_UNIQUE_ID] = uuid.uuid4().hex

            entities.append(entity)

    return entities


SERVICE_WRITE_DATA_BY_NAME = "write_data_by_name"

SCHEMA_SERVICE_WRITE_DATA_BY_NAME = vol.Schema(
    {
        vol.Required(CONF_ADS_TYPE): vol.Coerce(AdsType),
        vol.Required(CONF_ADS_VALUE): vol.Coerce(int),
        vol.Required(CONF_ADS_VAR): str,
    }
)


def _open_hub(net_id: str, port: int, ip_address: str | None) -> AdsHub:
    """Create the pyads client and open the hub (blocking, run in executor)."""
    return AdsHub(pyads.Connection(net_id, port, ip_address))


async def _async_setup_connection(
    hass: HomeAssistant,
    config_data: dict,
    storage_key: str,
    entry: ConfigEntry | None = None,
) -> bool:
    """Set up an ADS connection from configuration data."""
    net_id = config_data[CONF_DEVICE]
    ip_address = config_data.get(CONF_IP_ADDRESS)
    port = config_data.get(CONF_PORT, 48898)

    try:
        # Opening the ADS connection is blocking network I/O.
        ads = await hass.async_add_executor_job(_open_hub, net_id, port, ip_address)
    except pyads.ADSError as err:
        _LOGGER.error(
            "Could not connect to ADS host (netid=%s, ip=%s, port=%s): %s",
            net_id,
            ip_address,
            port,
            err,
        )
        return False

    # Store the ADS hub
    hass.data[DOMAIN][storage_key] = ads

    async def async_shutdown_handler(event):
        """Shutdown ADS connection."""
        await hass.async_add_executor_job(ads.shutdown)

    unsub_stop = hass.bus.async_listen_once(
        EVENT_HOMEASSISTANT_STOP, async_shutdown_handler
    )
    if entry is not None:
        # Drop the listener together with the entry so reloads do not pile up
        # listeners that keep old (already closed) hubs alive.
        entry.async_on_unload(unsub_stop)

    _async_register_services(hass)

    return True


async def _async_migrate_to_subentries(hass: HomeAssistant) -> None:
    """Migrate old entity config entries and hub options entities to subentries."""
    entries = hass.config_entries.async_entries(DOMAIN)

    # Separate hub and entity entries
    hub_entries: dict[str, ConfigEntry] = {}
    entity_entries: list[ConfigEntry] = []

    for entry in entries:
        entry_type = entry.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_HUB)
        if entry_type == ENTRY_TYPE_ENTITY:
            entity_entries.append(entry)
        else:
            hub_entries[entry.entry_id] = entry

    # 1) Migrate old entity config entries to subentries on their parent hub
    for entity_entry in entity_entries:
        parent_id = entity_entry.data.get(CONF_PARENT_ENTRY_ID)
        parent_hub = hub_entries.get(parent_id)

        if parent_hub is None:
            _LOGGER.warning(
                "Orphan entity config entry '%s' has no parent hub, removing",
                entity_entry.title,
            )
            await hass.config_entries.async_remove(entity_entry.entry_id)
            continue

        # Build entity data (strip migration-only keys)
        entity_data = dict(entity_entry.data)
        entity_data.pop(CONF_ENTRY_TYPE, None)
        entity_data.pop(CONF_PARENT_ENTRY_ID, None)

        entity_unique_id = entity_data.get(CONF_UNIQUE_ID) or entity_data.get("unique_id")
        if not entity_unique_id:
            entity_unique_id = uuid.uuid4().hex
        entity_data[CONF_UNIQUE_ID] = entity_unique_id

        existing_unique_ids = _existing_entity_unique_ids(parent_hub)
        if entity_unique_id in existing_unique_ids:
            _LOGGER.debug(
                "Entity '%s' already migrated, removing old entry",
                entity_entry.title,
            )
        else:
            async_add_entity_to_single_subentry(hass, parent_hub, entity_data)
            _LOGGER.info(
                "Migrated entity config entry '%s' into the single entities "
                "subentry on hub '%s'",
                entity_entry.title,
                parent_hub.title,
            )

        await hass.config_entries.async_remove(entity_entry.entry_id)

    # 2) Migrate hub options entities list into the single entities subentry
    for hub_entry in hub_entries.values():
        entities_in_options = hub_entry.options.get("entities", [])
        if not entities_in_options:
            continue

        # Also strip old entry_type from hub data if present
        hub_data = dict(hub_entry.data)
        needs_data_update = False
        if CONF_ENTRY_TYPE in hub_data:
            hub_data.pop(CONF_ENTRY_TYPE)
            needs_data_update = True

        existing_unique_ids = _existing_entity_unique_ids(hub_entry)

        for entity_config in entities_in_options:
            entity_unique_id = entity_config.get(CONF_UNIQUE_ID) or entity_config.get("unique_id")

            # Ensure unique_id exists
            if not entity_unique_id:
                entity_unique_id = uuid.uuid4().hex
                entity_config = dict(entity_config)
                entity_config[CONF_UNIQUE_ID] = entity_unique_id

            if entity_unique_id in existing_unique_ids:
                continue

            entity_name = entity_config.get(CONF_NAME, "Entity")

            async_add_entity_to_single_subentry(hass, hub_entry, dict(entity_config))
            existing_unique_ids.add(entity_unique_id)
            _LOGGER.info(
                "Migrated options entity '%s' into the single entities "
                "subentry on hub '%s'",
                entity_name,
                hub_entry.title,
            )

        # Clear entities from options and optionally update data
        if needs_data_update:
            hass.config_entries.async_update_entry(
                hub_entry,
                data=hub_data,
                options={},
            )
        else:
            hass.config_entries.async_update_entry(
                hub_entry,
                options={},
            )

    # 3) Consolidate any pre-existing per-device/per-entity subentries (from
    # older versions of this integration) into the single entities subentry.
    for hub_entry in hass.config_entries.async_entries(DOMAIN):
        await _async_consolidate_entity_subentries(hass, hub_entry)


def _existing_entity_unique_ids(hub_entry: ConfigEntry) -> set[str]:
    """Return the unique_ids of all entities already stored on a hub."""
    ids: set[str] = set()
    single_subentry = get_single_entities_subentry(hub_entry)
    if single_subentry is not None:
        for entity_config in iter_entity_configs(dict(single_subentry.data)):
            uid = entity_config.get(CONF_UNIQUE_ID) or entity_config.get("unique_id")
            if uid:
                ids.add(uid)
    return ids


async def _async_consolidate_entity_subentries(hass: HomeAssistant, hub_entry: ConfigEntry) -> None:
    """Merge legacy per-device/per-entity subentries into the single subentry.

    Older versions of this integration created one ``SUBENTRY_TYPE_ENTITY``
    subentry per device (or per entity). This folds any such leftover
    subentries into the single "Entities" subentry and removes them.
    """
    legacy_subentries = [
        (subentry_id, subentry)
        for subentry_id, subentry in hub_entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_TYPE_ENTITY
        and subentry.unique_id != SINGLE_SUBENTRY_UNIQUE_ID
    ]
    if not legacy_subentries:
        return

    existing_unique_ids = _existing_entity_unique_ids(hub_entry)

    for subentry_id, subentry in legacy_subentries:
        device_id = subentry.data.get(CONF_ENTITY_DEVICE_ID) or subentry.unique_id
        device_name = subentry.data.get(CONF_ENTITY_DEVICE_NAME) or subentry.data.get(CONF_NAME)

        for entity_config in iter_entity_configs(dict(subentry.data)):
            entity_unique_id = entity_config.get(CONF_UNIQUE_ID) or entity_config.get("unique_id")
            if not entity_unique_id:
                entity_unique_id = uuid.uuid4().hex
            if entity_unique_id in existing_unique_ids:
                continue

            new_entity = dict(entity_config)
            new_entity[CONF_UNIQUE_ID] = entity_unique_id
            if device_id and not new_entity.get(CONF_ENTITY_DEVICE_ID):
                new_entity[CONF_ENTITY_DEVICE_ID] = device_id
            if device_name and not new_entity.get(CONF_ENTITY_DEVICE_NAME):
                new_entity[CONF_ENTITY_DEVICE_NAME] = device_name

            async_add_entity_to_single_subentry(hass, hub_entry, new_entity)
            existing_unique_ids.add(entity_unique_id)

        _LOGGER.info(
            "Consolidated legacy subentry '%s' into the single entities "
            "subentry on hub '%s'",
            subentry.title,
            hub_entry.title,
        )
        hass.config_entries.async_remove_subentry(hub_entry, subentry_id)


async def _async_migrate_entity_config_entries(hass: HomeAssistant) -> None:
    """Migrate entity registry entries to have proper config_entry_id."""
    entries = hass.config_entries.async_entries(DOMAIN)

    # Only process hub entries (not old entity entries)
    hub_entries = [e for e in entries if e.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_HUB) == ENTRY_TYPE_HUB]

    for hub_entry in hub_entries:
        await _async_migrate_entity_config_entries_for_hub(hass, hub_entry)


async def _async_migrate_entity_config_entries_for_hub(hass: HomeAssistant, hub_entry: ConfigEntry) -> None:
    """Migrate entity and device registry entries for a hub to have proper subentry associations."""
    entity_registry = er.async_get(hass)
    device_registry = dr.async_get(hass)

    # All entities for this hub live under the single entities subentry.
    subentry = get_single_entities_subentry(hub_entry)
    if subentry is None:
        return

    subentry_id = None
    for sid, sub in hub_entry.subentries.items():
        if sub is subentry:
            subentry_id = sid
            break
    if subentry_id is None:
        return

    entity_configs = iter_entity_configs(dict(subentry.data))

    # Ensure every device referenced by an entity is associated with the
    # single entities subentry. Since Home Assistant 2026.8 a device belongs
    # to a single config entry and at most one subentry (not one device per
    # entity), so many devices can share this one subentry.
    seen_device_ids: set[str] = set()
    for entity_config in entity_configs:
        device_id = entity_config.get(CONF_ENTITY_DEVICE_ID)
        if not device_id or device_id in seen_device_ids:
            continue
        seen_device_ids.add(device_id)

        device = async_get_device_by_identifier(
            device_registry, DOMAIN, device_id, hub_entry.entry_id
        )
        if device is not None:
            _LOGGER.debug(
                "Ensuring device '%s' is associated with the entities "
                "subentry on hub '%s'",
                device.name,
                hub_entry.title,
            )
            async_ensure_device_subentry(device_registry, device, hub_entry.entry_id, subentry_id)

    # Migrate entity: associate existing entities with the single subentry
    for entity_config in entity_configs:
        entity_unique_id = entity_config.get(CONF_UNIQUE_ID) or entity_config.get("unique_id")
        if not entity_unique_id:
            continue

        entity_entry = None
        for platform in PLATFORMS:
            entity_id = entity_registry.async_get_entity_id(
                platform,
                DOMAIN,
                entity_unique_id,
            )
            if entity_id:
                entity_entry = entity_registry.entities.get(entity_id)
                break

        if entity_entry is None:
            continue

        needs_update = False
        update_kwargs: dict[str, str] = {}

        if entity_entry.config_entry_id != hub_entry.entry_id:
            update_kwargs["config_entry_id"] = hub_entry.entry_id
            needs_update = True

        if entity_entry.config_subentry_id != subentry_id:
            update_kwargs["config_subentry_id"] = subentry_id
            needs_update = True

        if needs_update:
            _LOGGER.info(
                "Migrating entity '%s' (unique_id: %s) to the entities "
                "subentry on hub '%s'",
                entity_entry.entity_id,
                entity_unique_id,
                hub_entry.title,
            )
            entity_registry.async_update_entity(
                entity_entry.entity_id,
                **update_kwargs,
            )


async def _async_migrate_legacy_unassigned_entities_to_default_device(
    hass: HomeAssistant,
) -> None:
    """Assign legacy unassigned entities to one shared default device per hub."""
    entries = hass.config_entries.async_entries(DOMAIN)
    hub_entries = [e for e in entries if e.data.get(CONF_ENTRY_TYPE, ENTRY_TYPE_HUB) == ENTRY_TYPE_HUB]

    for hub_entry in hub_entries:
        subentry = get_single_entities_subentry(hub_entry)
        if subentry is None:
            continue

        entities = iter_entity_configs(dict(subentry.data))
        legacy_indices = [
            index
            for index, entity in enumerate(entities)
            if not entity.get(CONF_ENTITY_DEVICE_ID)
        ]
        if not legacy_indices:
            continue

        default_device_id = f"{hub_entry.entry_id}-{LEGACY_DEFAULT_DEVICE_SUFFIX}"

        for index in legacy_indices:
            entity = dict(entities[index])
            entity[CONF_ENTITY_DEVICE_ID] = default_device_id
            if not entity.get(CONF_ENTITY_DEVICE_NAME):
                entity[CONF_ENTITY_DEVICE_NAME] = DEFAULT_MIGRATED_DEVICE_NAME
            entities[index] = entity

        new_data = with_entity_configs(dict(subentry.data), entities)
        hass.config_entries.async_update_subentry(
            hub_entry,
            subentry,
            data=MappingProxyType(new_data),
        )

        _LOGGER.info(
            "Assigned %d legacy entities on hub '%s' to shared default device '%s'",
            len(legacy_indices),
            hub_entry.title,
            default_device_id,
        )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the ADS component from YAML configuration."""
    # Initialize data storage once
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = {}

    # Migrate old entity config entries / hub options to subentries
    await _async_migrate_to_subentries(hass)
    await _async_migrate_legacy_unassigned_entities_to_default_device(hass)

    # Migrate entity registry entries to have proper config_entry_id
    await _async_migrate_entity_config_entries(hass)

    if DOMAIN not in config:
        # No YAML configuration, but config entries may exist
        _LOGGER.debug("No YAML configuration found, waiting for config entries")
        return True

    conf = config[DOMAIN]

    # Collect entity configs from platform YAML sections
    entities = _collect_yaml_entities(config)

    # Trigger import flow to create a config entry from YAML
    _LOGGER.info(
        "YAML configuration detected for %s, migrating to config entry", DOMAIN
    )
    hass.async_create_task(
        hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_IMPORT},
            data={**conf, "entities": entities},
        )
    )

    # Still set up the YAML connection for backward compatibility
    # (platforms using setup_platform need it until YAML is removed)
    return await _async_setup_connection(hass, conf, "connection")


async def _async_handle_device_registry_update(
    hass: HomeAssistant, entry: ConfigEntry, event: Event
) -> None:
    """Handle device registry updates to sync device renames to subentries."""
    event_data = event.data

    # Only handle update events, not create or remove
    if event_data.get("action") != "update":
        return

    # Check if the device name was changed
    changes = event_data.get("changes", {})
    if "name" not in changes and "name_by_user" not in changes:
        return

    device_id = event_data.get("device_id")
    if not device_id:
        return

    # Get the device registry and find the device
    device_registry = dr.async_get(hass)
    device = device_registry.async_get(device_id)

    if not device:
        return

    # Check if this device belongs to our integration
    device_identifiers = device.identifiers
    our_identifier = None
    for identifier in device_identifiers:
        if identifier[0] == DOMAIN:
            our_identifier = identifier[1]
            break

    if not our_identifier:
        return

    # All entities live in the single entities subentry; find any entities
    # assigned to this device and keep their stored device name in sync.
    subentry = get_single_entities_subentry(entry)
    if subentry is None:
        return

    entities = iter_entity_configs(dict(subentry.data))
    new_device_name = device.name_by_user or device.name
    if not new_device_name:
        return

    changed = False
    for index, entity_config in enumerate(entities):
        if entity_config.get(CONF_ENTITY_DEVICE_ID) != our_identifier:
            continue
        if entity_config.get(CONF_ENTITY_DEVICE_NAME) == new_device_name:
            continue
        updated = dict(entity_config)
        updated[CONF_ENTITY_DEVICE_NAME] = new_device_name
        entities[index] = updated
        changed = True

    if not changed:
        return

    _LOGGER.info(
        "Device renamed to '%s', updating assigned entities on hub '%s'",
        new_device_name,
        entry.title,
    )

    new_data = with_entity_configs(dict(subentry.data), entities)
    hass.config_entries.async_update_subentry(
        entry,
        subentry,
        data=MappingProxyType(new_data),
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up ADS from a config entry (hub only)."""
    # Initialize data storage
    if DOMAIN not in hass.data:
        hass.data[DOMAIN] = {}

    # Safety check: old entity entries should have been migrated in async_setup
    if entry.data.get(CONF_ENTRY_TYPE) == ENTRY_TYPE_ENTITY:
        _LOGGER.warning(
            "Unexpected entity config entry '%s' found; it should have been "
            "migrated to a subentry. Skipping setup.",
            entry.title,
        )
        return False

    _LOGGER.debug("Setting up hub config entry: %s", entry.title)

    # Migrate entity registry entries for this hub (if not already done)
    await _async_migrate_entity_config_entries_for_hub(hass, entry)

    # Set up the ADS connection
    success = await _async_setup_connection(
        hass, entry.data, entry.entry_id, entry
    )
    if not success:
        return False

    # Also store as "connection" for backward compatibility with YAML platforms
    if "connection" not in hass.data[DOMAIN]:
        hass.data[DOMAIN]["connection"] = hass.data[DOMAIN][entry.entry_id]

    # Forward all platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Reload when config entry is updated (e.g. subentry added/removed)
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    # Listen for device registry updates to sync device renames to subentries
    async def device_registry_updated(event: Event) -> None:
        """Handle device registry update events."""
        await _async_handle_device_registry_update(hass, entry, event)

    entry.async_on_unload(
        hass.bus.async_listen(EVENT_DEVICE_REGISTRY_UPDATED, device_registry_updated)
    )

    return True


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options or subentries change."""
    _LOGGER.debug("Reloading config entry due to update")
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading config entry: %s", entry.title)

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

    if not unload_ok:
        _LOGGER.error("Failed to unload some platforms")
        return False

    ads_hub = hass.data[DOMAIN].get(entry.entry_id)
    if ads_hub:
        await hass.async_add_executor_job(ads_hub.shutdown)
        hass.data[DOMAIN].pop(entry.entry_id, None)

    # Clean up "connection" if it points to this hub
    if hass.data[DOMAIN].get("connection") is ads_hub:
        hass.data[DOMAIN].pop("connection", None)

    return True


def _get_loaded_hub(hass: HomeAssistant) -> AdsHub | None:
    """Return a currently loaded hub, preferring the legacy "connection" one."""
    domain_data = hass.data.get(DOMAIN, {})
    hub = domain_data.get("connection")
    if isinstance(hub, AdsHub):
        return hub
    return next((v for v in domain_data.values() if isinstance(v, AdsHub)), None)


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    """Register the ADS services once.

    The handler looks up the hub when it is called instead of capturing the
    hub that happened to be set up first, so it keeps working after that hub
    was reloaded or removed.
    """
    if hass.services.has_service(DOMAIN, SERVICE_WRITE_DATA_BY_NAME):
        return

    async def handle_write_data_by_name(call: ServiceCall) -> None:
        """Write a value to the connected ADS device."""
        ads = _get_loaded_hub(hass)
        if ads is None:
            raise HomeAssistantError("No ADS connection is currently loaded")

        ads_var: str = call.data[CONF_ADS_VAR]
        ads_type: AdsType = call.data[CONF_ADS_TYPE]
        value: int = call.data[CONF_ADS_VALUE]

        # write_by_name is blocking network I/O and logs ADS errors itself.
        await hass.async_add_executor_job(
            ads.write_by_name, ads_var, value, ADS_TYPEMAP[ads_type]
        )

    hass.services.async_register(
        DOMAIN,
        SERVICE_WRITE_DATA_BY_NAME,
        handle_write_data_by_name,
        schema=SCHEMA_SERVICE_WRITE_DATA_BY_NAME,
    )


# Ensure config_flow is imported so subentry flow handler is registered
try:
    import custom_components.ads_custom.config_flow
except ImportError:
    _LOGGER.warning("Could not import config_flow; entity options menu may not work.")
