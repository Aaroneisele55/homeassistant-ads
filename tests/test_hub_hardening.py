"""Tests for hub shutdown idempotence and the service hub lookup."""

from __future__ import annotations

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
