# GenixGreen Battery for Home Assistant

Reads GenixGreen LiFePO4 batteries (Bluetooth names starting with `QDT`) directly over Bluetooth.
Each battery becomes its own device.

Unofficial, not affiliated with GenixGreen.

**Read-only.** The only command it sends is a status request. It cannot change battery settings.

## Install

1. HACS > menu > Custom repositories > add this repository as type **Integration**, then download it.
2. Restart Home Assistant.
3. Settings > Devices & services. Batteries in range show up as discovered. Add each one.

It needs a Bluetooth receiver near the batteries: an adapter on the Home Assistant machine, or an
ESPHome Bluetooth proxy with active connections.

## Good to know

- Batteries are read one at a time, once a minute, and disconnected after each reading.
- After two missed readings the last values stay. On the third, the sensors become unavailable.
- Runtime is the time to 0% at the present current. It is unknown while charging or idle.
- Status code is not decoded yet. It is all zeros in normal use. If it changes, note what the
  battery was doing.
- Stored energy uses the nominal 3.2 V per cell.
- Negative current and power mean the battery is discharging.
- The GenixGreen app may fail to connect during a reading. Try it again.

## Tests

`pip install pytest-homeassistant-custom-component`, then `pytest`.

## Credits

The protocol comes from [aiobmsble](https://github.com/patman15/aiobmsble) by Patrick Loschmidt,
Apache-2.0. This project uses the same licence.
