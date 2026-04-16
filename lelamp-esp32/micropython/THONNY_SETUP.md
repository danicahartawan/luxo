# Thonny Setup Guide — LeLamp MicroPython

## What you need
- Thonny IDE (already installed)
- USB cable (data cable, not charge-only)
- ESP32 Feather V2

---

## Step 1 — Flash MicroPython onto the ESP32

You only need to do this once.

1. Open Thonny
2. Go to **Tools > Options > Interpreter**
3. Select **MicroPython (ESP32)** from the dropdown
4. Click **Install or update MicroPython (esptool)**
5. Select your USB port from the list
6. Leave the MicroPython version on the latest stable
7. Click **Install** — wait ~30 seconds
8. Click **OK**

> If you don't see the USB port, install the CP2104 driver:
> https://www.silabs.com/developers/usb-to-uart-bridge-vcp-drivers

---

## Step 2 — Edit config.py with your WiFi credentials

Open `config.py` in Thonny and change:

```python
WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASS = "YOUR_WIFI_PASSWORD"
```

Save the file locally first.

---

## Step 3 — Upload the 3 files to the ESP32

Upload them one at a time:

1. Open `ssd1306.py` in Thonny
   - **File > Save As**
   - Choose **MicroPython device**
   - Filename: `ssd1306.py`

2. Open `config.py` in Thonny
   - **File > Save As > MicroPython device**
   - Filename: `config.py`

3. Open `main.py` in Thonny
   - **File > Save As > MicroPython device**
   - Filename: `main.py`

> Make sure all 3 are on the device. You can verify by opening
> **View > Files** — they should appear under "MicroPython device".

---

## Step 4 — Run it

Press the **green Run button** (or F5) in Thonny while `main.py` is open.

Watch the **Shell** panel at the bottom — you should see:

```
=== LeLamp MicroPython ELEGNT Edition ===
IMU LSM6DSO ready
WiFi connected: http://192.168.X.X
Running. Open web controller in your browser.
```

Open that IP address in a browser on the same WiFi network.

---

## Step 5 — Making it run on power-up (no laptop needed)

Once everything works:

1. In Thonny, rename `main.py` to `boot.py` when saving to the device,
   OR just leave it as `main.py` — MicroPython auto-runs `main.py` on boot.
2. Plug the ESP32 into a USB power bank or 5V supply.
3. It will start automatically in a few seconds.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| "No module named ssd1306" | Upload ssd1306.py to the device (Step 3) |
| Display shows nothing | Check SDA/SCL wires; I2C address may be 0x3D — change in main.py |
| Servos not moving | Power them from 5V, not 3.3V; share common GND |
| WiFi fails | Check SSID/password in config.py; 2.4GHz networks only |
| IMU not found | Normal if not wired — tap detection simply won't work |
| Web page doesn't load | Make sure laptop/phone is on same WiFi network |
| Thonny can't find port | Try a different USB cable (many are charge-only) |
