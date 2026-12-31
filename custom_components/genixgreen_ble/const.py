"""Constants for the GenixGreen Battery integration."""

from datetime import timedelta

DOMAIN = "genixgreen_ble"
SERVICE_UUID = "0000564b-0000-1000-8000-00805f9b34fb"
NOTIFY_UUID = "0000ffe4-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000ffe9-0000-1000-8000-00805f9b34fb"
NAME_PREFIX = "QDT"

SCAN_INTERVAL = timedelta(seconds=60)
REPLY_TIMEOUT = 8
# A weak Bluetooth link misses a poll now and then. Keep the last reading for this many misses.
MAX_MISSED_POLLS = 2
