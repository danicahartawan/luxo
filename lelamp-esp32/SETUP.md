# Flashing the ESP32 Firmware

## What you need on your computer
- Arduino IDE 2.x (free download: https://www.arduino.cc/en/software)

---

## Step 1 — Add ESP32 board support to Arduino

1. Open Arduino IDE
2. Go to **File > Preferences**
3. In "Additional boards manager URLs" paste:
   ```
   https://raw.githubusercontent.com/espressif/arduino-esp32/gh-pages/package_esp32_index.json
   ```
4. Click OK
5. Go to **Tools > Board > Boards Manager**
6. Search "esp32" and install **esp32 by Espressif Systems**

---

## Step 2 — Install required libraries

Go to **Tools > Manage Libraries** and install these (search by name):

| Library | Author |
|---|---|
| ESP32Servo           | Kevin Harrington |
| Adafruit SSD1306     | Adafruit |
| Adafruit GFX Library | Adafruit |
| Adafruit LSM6DS      | Adafruit |
| ArduinoJson          | Benoit Blanchon |

> Adafruit LSM6DS covers the LSM6DSO chip (Sparkfun SEN-18020). Search exactly "Adafruit LSM6DS" — there are several similar names.

---

## Step 3 — Configure the firmware

Open `lelamp_firmware/lelamp_firmware.ino` in Arduino IDE.

At the top of the file, fill in your WiFi details:
```cpp
const char* WIFI_SSID = "YOUR_WIFI_SSID";   // <-- your network name
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD"; // <-- your password
```

Also check the pin numbers match how you wired your breadboard (see WIRING.md).

---

## Step 4 — Select the right board

1. Go to **Tools > Board > esp32 > Adafruit ESP32 Feather V2**
2. **Tools > Port** — select the COM port that appears when you plug in the Feather

---

## Step 5 — Upload

Click the **Upload** button (right arrow). The IDE will compile and flash the firmware.
Takes about 30-60 seconds.

Open the Serial Monitor (**Tools > Serial Monitor**, set baud to 115200) to watch the boot output.
When it connects to WiFi it will print the IP address like:
```
Connected! Open http://192.168.1.42 in your browser
```

---

## Step 6 — Open the web controller

On any device connected to the same WiFi network, open that IP address in a browser.
You'll see the LeLamp control page with servo sliders, expression buttons, and mode controls.

---

## Joystick Controls (physical)

| Action | Result |
|---|---|
| Push stick left/right | Pan base servo |
| Push stick forward/back | Tilt body servo |
| Press stick button | Cycle mode: Manual → Idle → Record → Replay |

---

## Modes

| Mode | What it does |
|---|---|
| **Manual** | Joystick controls servos directly |
| **Auto Idle** | Lamp gently shifts between poses on its own |
| **Recording** | Joystick moves are recorded (up to ~25 seconds) |
| **Replaying** | Plays back the recorded movement on loop |
