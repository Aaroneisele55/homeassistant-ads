"""Tests for hub shutdown idempotence and the service hub lookup."""

from __future__ import annotations

import ctypes

import pyads
from unittest.mock import MagicMock

from custom_components.ads_custom import _get_loaded_hub
from custom_components.ads_custom.const import DOMAIN
from custom_components.ads_custom.hub import AdsHub


def test_shutdown_is_idempotent(ads_hub, mock_ads_client):
    ads_hub.add_device_notification("GVL.x", pyads.PLCTYPE_BOOL, lambda n, v: None)
    ads_hub.shutdown()
    ads_hub.shutdown()
    assert mock_ads_client.close.call_count == 1
    assert mock_ads_client.del_device_notification.call_count == 1


def test_no_reconnect_after_shutdown(ads_hub, mock_ads_client):
    ads_hub.shutdown()
    mock_ads_client.open.reset_mock()
    mock_ads_client.write_by_name.side_effect = pyads.ADSError()
    assert ads_hub.write_by_name("GVL.x", 1, pyads.PLCTYPE_INT) is None
    mock_ads_client.open.assert_not_called()


def test_get_loaded_hub_prefers_connection_then_any_hub(ads_hub):
    hass = MagicMock()
    hass.data = {DOMAIN: {"_other": object(), "entry1": ads_hub}}
    assert _get_loaded_hub(hass) is ads_hub
    hass.data = {DOMAIN: {"connection": ads_hub, "entry1": MagicMock(spec=AdsHub)}}
    assert _get_loaded_hub(hass) is ads_hub
    hass.data = {DOMAIN: {}}
    assert _get_loaded_hub(hass) is None


def _notification(handle, value):
    """Build a fake BOOL notification."""
    offset = pyads.structs.SAdsNotificationHeader.data.offset
    buf = ctypes.create_string_buffer(offset + 1)
    header = pyads.structs.SAdsNotificationHeader.from_buffer(buf)
    header.hNotification = handle
    header.cbSampleSize = 1
    buf[offset] = bytes([value])
    notification = MagicMock()
    notification.contents = header
    return notification


def test_notification_arriving_during_registration_is_delivered(
    ads_hub, mock_ads_client
):
    """The initial value must not be lost if it beats the handle registration."""
    callback = MagicMock()

    def add(name, attr, hub_callback):
        hub_callback(_notification(7, True), name)
        callback.assert_not_called()
        return (7, 1)

    mock_ads_client.add_device_notification.side_effect = add
    ads_hub.add_device_notification("GVL.var", pyads.PLCTYPE_BOOL, callback)

    callback.assert_called_once_with("GVL.var", True)
    assert not ads_hub._early_notifications


def test_unknown_handle_outside_registration_is_not_buffered(ads_hub):
    """Stale handles must not be kept around or logged as errors."""
    ads_hub._device_notification_callback(_notification(99, True), "x")

    assert not ads_hub._early_notifications
