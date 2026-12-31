"""Support for Automation Device Specification (ADS)."""

from __future__ import annotations

from collections import namedtuple
import ctypes
import logging
import struct
import threading

import pyads

_LOGGER = logging.getLogger(__name__)

# Tuple to hold data needed for notification
NotificationItem = namedtuple(  # noqa: PYI024
    "NotificationItem", "hnotify huser name plc_datatype callback subscription_id"
)


# struct formats for the PLC types delivered through device notifications.
# Built once at import time: the notification callback is a hot path.
_UNPACK_FORMATS = {
    pyads.PLCTYPE_BYTE: "<B",  # BYTE is unsigned (0-255)
    pyads.PLCTYPE_INT: "<h",
    pyads.PLCTYPE_UINT: "<H",
    pyads.PLCTYPE_SINT: "<b",  # SINT is signed (-128 to 127)
    pyads.PLCTYPE_USINT: "<B",
    pyads.PLCTYPE_DINT: "<i",
    pyads.PLCTYPE_UDINT: "<I",
    pyads.PLCTYPE_WORD: "<H",
    pyads.PLCTYPE_DWORD: "<I",
    pyads.PLCTYPE_LREAL: "<d",
    pyads.PLCTYPE_REAL: "<f",
    pyads.PLCTYPE_TOD: "<i",  # Treat as DINT
    pyads.PLCTYPE_DATE: "<i",  # Treat as DINT
    pyads.PLCTYPE_DT: "<i",  # Treat as DINT
    pyads.PLCTYPE_TIME: "<i",  # Treat as DINT
}


class AdsHub:
    """Representation of an ADS connection."""

    def __init__(self, ads_client):
        """Initialize the ADS hub."""
        self._client = ads_client
        self._client.open()

        # All ADS devices are registered here
        self._devices = []
        self._notification_items = {}
        self._notification_subscriptions = {}
        self._next_subscription_id = 1
        self._lock = threading.Lock()
        # Guards the handle -> item mapping and the delivery of values. It is
        # never held during an ADS call, so the pyads notification thread can
        # take it without stalling. Reentrant in case a callback ends up here.
        self._notification_lock = threading.RLock()
        # Set while a registration is in flight (registrations are serialized
        # by self._lock). The PLC sends the current value right away, which can
        # arrive before the new handle is known to us.
        self._registering = False
        self._early_notifications = {}
        self._closed = False

    def shutdown(self, *args, **kwargs):
        """Shutdown ADS connection (idempotent)."""

        if self._closed:
            return
        self._closed = True

        _LOGGER.debug("Shutting down ADS")
        for notification_item in list(self._notification_items.values()):
            _LOGGER.debug(
                "Deleting device notification %d, %d",
                notification_item.hnotify,
                notification_item.huser,
            )
            try:
                self._client.del_device_notification(
                    notification_item.hnotify, notification_item.huser
                )
            except pyads.ADSError as err:
                _LOGGER.error(err)
        self._notification_items.clear()
        self._notification_subscriptions.clear()
        try:
            self._client.close()
        except pyads.ADSError as err:
            _LOGGER.error(err)

    def _register_notification_locked(
        self, subscription_id, name, plc_datatype, callback
    ):
        """Register a notification while lock is held."""
        attr = pyads.NotificationAttrib(ctypes.sizeof(plc_datatype))
        with self._notification_lock:
            self._registering = True
        try:
            hnotify, huser = self._client.add_device_notification(
                name, attr, self._device_notification_callback
            )
            hnotify = int(hnotify)
            item = NotificationItem(
                hnotify, huser, name, plc_datatype, callback, subscription_id
            )
            with self._notification_lock:
                self._notification_items[hnotify] = item
                # Delivered under the lock so that a newer value from the
                # notification thread cannot overtake this one.
                data = self._early_notifications.pop(hnotify, None)
                if data is not None:
                    self._dispatch_notification(item, data)
        finally:
            with self._notification_lock:
                self._registering = False
                self._early_notifications.clear()
        _LOGGER.debug("Added device notification %d for variable %s", hnotify, name)

    def _reconnect_locked(self):
        """Reconnect ADS client and restore notifications while lock is held."""
        if self._closed:
            # Never resurrect a connection that was shut down on purpose.
            return False
        _LOGGER.warning("ADS connection lost; attempting reconnect")
        try:
            self._client.close()
        except pyads.ADSError as err:
            _LOGGER.debug("Error closing ADS connection during reconnect: %s", err)

        try:
            self._client.open()
        except pyads.ADSError as err:
            _LOGGER.error("Failed to reconnect ADS client: %s", err)
            return False

        with self._notification_lock:
            self._notification_items.clear()
        for (
            subscription_id,
            (name, plc_datatype, callback),
        ) in self._notification_subscriptions.items():
            try:
                self._register_notification_locked(
                    subscription_id, name, plc_datatype, callback
                )
            except pyads.ADSError as err:
                _LOGGER.error(
                    "Error restoring notification for %s after reconnect: %s",
                    name,
                    err,
                )
        _LOGGER.info(
            "ADS reconnect succeeded; restored %d notification subscriptions",
            len(self._notification_items),
        )
        return True

    def register_device(self, device):
        """Register a new device."""
        self._devices.append(device)

    def write_by_name(self, name, value, plc_datatype):
        """Write a value to the device."""

        with self._lock:
            try:
                return self._client.write_by_name(name, value, plc_datatype)
            except pyads.ADSError as err:
                _LOGGER.error("Error writing %s: %s", name, err)
                if not self._reconnect_locked():
                    return None
                try:
                    return self._client.write_by_name(name, value, plc_datatype)
                except pyads.ADSError as retry_err:
                    _LOGGER.error(
                        "Error writing %s after ADS reconnect: %s", name, retry_err
                    )
                    return None

    def read_by_name(self, name, plc_datatype):
        """Read a value from the device."""

        with self._lock:
            try:
                return self._client.read_by_name(name, plc_datatype)
            except pyads.ADSError as err:
                _LOGGER.error("Error reading %s: %s", name, err)
                if not self._reconnect_locked():
                    return None
                try:
                    return self._client.read_by_name(name, plc_datatype)
                except pyads.ADSError as retry_err:
                    _LOGGER.error(
                        "Error reading %s after ADS reconnect: %s", name, retry_err
                    )
                    return None

    def add_device_notification(self, name, plc_datatype, callback):
        """Add a notification to the ADS devices."""

        with self._lock:
            subscription_id = self._next_subscription_id
            self._next_subscription_id += 1
            self._notification_subscriptions[subscription_id] = (
                name,
                plc_datatype,
                callback,
            )
            try:
                self._register_notification_locked(
                    subscription_id, name, plc_datatype, callback
                )
            except pyads.ADSError as err:
                _LOGGER.error("Error subscribing to %s: %s", name, err)
                self._reconnect_locked()

    def _device_notification_callback(self, notification, name):
        """Handle device notifications."""
        contents = notification.contents
        hnotify = int(contents.hNotification)
        _LOGGER.debug("Received notification %d", hnotify)

        # Get dynamically sized data array
        data_size = contents.cbSampleSize
        data_address = (
            ctypes.addressof(contents)
            + pyads.structs.SAdsNotificationHeader.data.offset
        )
        # Copy: the buffer is only valid for the duration of this callback.
        data = ctypes.string_at(data_address, data_size)

        with self._notification_lock:
            notification_item = self._notification_items.get(hnotify)
            if notification_item:
                self._dispatch_notification(notification_item, data)
            elif self._registering:
                self._early_notifications[hnotify] = data
            else:
                # E.g. a late notification for a handle dropped by a reconnect.
                _LOGGER.debug("Unknown device notification handle: %d", hnotify)

    def _dispatch_notification(self, notification_item, data):
        """Parse the raw data and hand the value to the subscriber."""
        # Data parsing based on PLC data type
        plc_datatype = notification_item.plc_datatype

        if plc_datatype == pyads.PLCTYPE_BOOL:
            value = bool(struct.unpack("<?", bytearray(data))[0])
        elif plc_datatype == pyads.PLCTYPE_STRING:
            value = (
                bytearray(data).split(b"\x00", 1)[0].decode("utf-8", errors="ignore")
            )
        elif plc_datatype in _UNPACK_FORMATS:
            value = struct.unpack(_UNPACK_FORMATS[plc_datatype], bytearray(data))[0]
        else:
            value = bytearray(data)
            _LOGGER.warning("No callback available for this datatype")

        notification_item.callback(notification_item.name, value)
