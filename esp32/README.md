# ESP32 desk display

**Warning: this has not been tested on real hardware. Use it at your own risk.**

A tiny screen showing where the flight is. It needs a tracker running on your network
(Unraid, Docker or the Raspberry Pi version); the display only reads from it.

## Parts
- ESP32 board (classic ESP32, ESP32-S3 or ESP32-C3)
- 0.96 inch SSD1306 OLED, 128x64, I2C

## Wiring
| Screen | ESP32 | ESP32-S3 | ESP32-C3 |
|---|---|---|---|
| VCC | 3V3 | 3V3 | 3V3 |
| GND | GND | GND | GND |
| SDA | GPIO 21 | GPIO 8 | GPIO 5 |
| SCL | GPIO 22 | GPIO 9 | GPIO 6 |

## Load the code (Arduino IDE)
1. Boards Manager: install **esp32** by Espressif.
2. Library Manager: install **U8g2**, **ArduinoJson** and **WiFiManager** (by tzapu).
3. Open `flight_display/flight_display.ino`, pick your board and port, and upload.

On an ESP32-C3, set **Tools > Partition Scheme > Huge APP** first, or the sketch won't fit.

## Or use ESPHome (Home Assistant)
1. In the ESPHome dashboard, make a new device and replace its YAML with
   [esphome/flight-display.yaml](esphome/flight-display.yaml).
2. Set `tracker` to your tracker's address and port, and the board and pins if yours differ.
3. Make sure `wifi_ssid` and `wifi_password` are in your ESPHome secrets, then **Install**
   (by USB the first time).

Home Assistant also gets two sensors: the flight and its status. The sections below are for
the Arduino version.

## Set it up
1. The screen shows a Wi-Fi name and password. Join it from your phone.
2. Choose **Configure WiFi**, pick your home network, and enter the tracker address
   with its port, for example `192.168.1.20:8099`. Use the numbers, not a `.local` name.
3. To change it later, hold the **BOOT** button for three seconds.
