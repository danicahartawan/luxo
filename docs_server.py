#!/usr/bin/env python3
"""
Luxo Project Documentation Server
Serves the wiring guide, setup instructions, and firmware reference.
"""
import http.server, os, json

PORT = int(os.environ.get("PORT", 3000))

HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Luxo — ME100 SP26</title>
<style>
:root{--bg:#0d0d0d;--card:#161616;--border:#222;--accent:#ffe066;--text:#e0e0e0;--dim:#666}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:900px;margin:0 auto;padding:24px 16px}
h1{font-size:28px;font-weight:700;color:#fff;margin-bottom:4px}
.sub{color:var(--dim);font-size:14px;margin-bottom:32px}
h2{font-size:16px;color:var(--accent);text-transform:uppercase;letter-spacing:1.5px;font-weight:600;margin-bottom:16px}
h3{font-size:15px;color:#ccc;margin:20px 0 8px}
.card{background:var(--card);border:1px solid var(--border);border-radius:16px;padding:24px;margin-bottom:20px}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;color:var(--dim);font-weight:500;padding:6px 10px;border-bottom:1px solid var(--border)}
td{padding:7px 10px;border-bottom:1px solid #1a1a1a;color:var(--text)}
code{background:#111;border:1px solid var(--border);border-radius:5px;padding:1px 6px;font-size:12px;color:#7ef8ff;font-family:'SF Mono','Fira Code',monospace}
pre{background:#111;border:1px solid var(--border);border-radius:10px;padding:16px;font-size:12px;color:#ccc;overflow-x:auto;font-family:'SF Mono','Fira Code',monospace;line-height:1.6}
.pill{display:inline-block;padding:2px 10px;border-radius:20px;font-size:11px;font-weight:600;background:#1a2a1a;color:#50e070;border:1px solid #2a4a2a;margin:2px}
.pill.sense{background:#1a1a2a;color:#70a0ff;border-color:#2a2a5a}
.pill.act{background:#2a1a1a;color:#ff8070;border-color:#5a2a2a}
.pill.comm{background:#2a2a1a;color:#e0c060;border-color:#5a5a2a}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media(max-width:600px){.grid{grid-template-columns:1fr}}
.badge{background:var(--accent);color:#000;border-radius:6px;padding:2px 8px;font-size:11px;font-weight:700;margin-left:8px}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.iot{display:flex;gap:12px;flex-wrap:wrap;margin-top:12px}
.iot-box{flex:1;min-width:120px;background:#111;border:1px solid var(--border);border-radius:10px;padding:14px;text-align:center}
.iot-icon{font-size:24px;margin-bottom:6px}
.iot-label{font-size:11px;color:var(--dim);text-transform:uppercase;letter-spacing:1px}
.iot-desc{font-size:12px;color:#bbb;margin-top:4px}
</style></head><body>

<h1>&#x1F4A1; Luxo <span class="badge">ME100 SP26</span></h1>
<p class="sub">ELEGNT Expressive Robot Lamp &nbsp;·&nbsp; Danica Hartawan &nbsp;·&nbsp;
<a href="https://github.com/danicahartawan/luxo" target="_blank">GitHub</a> &nbsp;·&nbsp;
<a href="https://arxiv.org/abs/2501.12493" target="_blank">ELEGNT Paper</a></p>

<div class="card">
<h2>IoT Requirements</h2>
<div class="iot">
  <div class="iot-box">
    <div class="iot-icon">&#x1F4E1;</div>
    <div class="iot-label">Sensing</div>
    <div class="iot-desc">Ultrasonic proximity + IMU tap detection</div>
  </div>
  <div class="iot-box">
    <div class="iot-icon">&#x2699;</div>
    <div class="iot-label">Actuation</div>
    <div class="iot-desc">3× ST3215 servos + WS2812B LED matrix + speaker</div>
  </div>
  <div class="iot-box">
    <div class="iot-icon">&#x1F9E0;</div>
    <div class="iot-label">Computing</div>
    <div class="iot-desc">Spring physics · ELEGNT gestures · MicroPython on ESP32</div>
  </div>
  <div class="iot-box">
    <div class="iot-icon">&#x1F4F6;</div>
    <div class="iot-label">Communication</div>
    <div class="iot-desc">WiFi web controller with live status feed</div>
  </div>
</div>
</div>

<div class="grid">
<div class="card">
<h2>Parts List</h2>
<table>
<tr><th>Component</th><th>Qty</th></tr>
<tr><td>Adafruit ESP32 Feather V2</td><td>1</td></tr>
<tr><td>Feetech ST3215 Smart Servo</td><td>5 (3 used)</td></tr>
<tr><td>Waveshare TTL Servo Driver</td><td>1</td></tr>
<tr><td>WS2812B 8×5 LED Matrix</td><td>1</td></tr>
<tr><td>HC-SR04 Ultrasonic Sensor</td><td>1</td></tr>
<tr><td>LSM6DSO IMU</td><td>1</td></tr>
<tr><td>Passive Buzzer</td><td>1</td></tr>
<tr><td>Analog Joystick</td><td>1</td></tr>
<tr><td>5V 2A Power Supply</td><td>1</td></tr>
<tr><td>LeLamp 3D-printed body</td><td>1 set</td></tr>
</table>
</div>

<div class="card">
<h2>Firmware Files</h2>
<p style="font-size:13px;color:var(--dim);margin-bottom:12px">Upload all 3 to ESP32 via Thonny</p>
<table>
<tr><th>File</th><th>Purpose</th></tr>
<tr><td><code>main.py</code></td><td>Full firmware</td></tr>
<tr><td><code>config.py</code></td><td>WiFi + pin config</td></tr>
</table>
<h3>Required Libraries</h3>
<pre>neopixel    ← built into MicroPython
network     ← built into MicroPython
machine     ← built into MicroPython
(no pip installs needed)</pre>
</div>
</div>

<div class="card">
<h2>Wiring — Servo Driver (UART)</h2>
<p style="font-size:13px;color:var(--dim);margin-bottom:12px">
ST3215 servos use serial protocol (not PWM). Connect via Waveshare TTL board.</p>
<table>
<tr><th>Signal</th><th>ESP32 Pin</th><th>Notes</th></tr>
<tr><td>UART TX</td><td><code>GPIO 17</code></td><td>To driver board TX-in</td></tr>
<tr><td>UART RX</td><td><code>GPIO 16</code></td><td>To driver board RX-out</td></tr>
<tr><td>Servo power</td><td>5V supply</td><td>NOT from ESP32 — use external 5V 2A</td></tr>
<tr><td>Common GND</td><td>GND</td><td>Share between ESP32 + supply</td></tr>
</table>
<h3>Servo IDs</h3>
<table>
<tr><th>ID</th><th>Joint</th><th>Motion</th></tr>
<tr><td><code>1</code></td><td>Base</td><td>Pan left / right</td></tr>
<tr><td><code>2</code></td><td>Body</td><td>Tilt forward / back</td></tr>
<tr><td><code>3</code></td><td>Head</td><td>Nod up / down</td></tr>
</table>
<p style="font-size:12px;color:var(--dim);margin-top:10px">Set IDs using Feetech Serial Servo Debugger software before first use.</p>
</div>

<div class="card">
<h2>Wiring — LED Matrix (WS2812B)</h2>
<table>
<tr><th>Matrix Pin</th><th>Connect to</th></tr>
<tr><td>VCC</td><td>5V</td></tr>
<tr><td>GND</td><td>GND</td></tr>
<tr><td>DIN (data)</td><td><code>GPIO 5</code></td></tr>
</table>
<p style="font-size:12px;color:var(--dim);margin-top:10px">
8×5 = 40 LEDs. Serpentine layout (rows alternate direction). Adjust <code>NEOPIXEL_SERPENTINE</code> in config.py if colors appear in wrong positions.</p>
</div>

<div class="card">
<h2>Wiring — Sensors &amp; Input</h2>
<table>
<tr><th>Component</th><th>Pin</th><th>ESP32 GPIO</th></tr>
<tr><td>Ultrasonic TRIG</td><td>–</td><td><code>GPIO 32</code></td></tr>
<tr><td>Ultrasonic ECHO</td><td>–</td><td><code>GPIO 35</code> (input-only)</td></tr>
<tr><td>IMU SDA</td><td>–</td><td><code>GPIO 23</code></td></tr>
<tr><td>IMU SCL</td><td>–</td><td><code>GPIO 22</code></td></tr>
<tr><td>IMU INT1</td><td>–</td><td><code>GPIO 34</code> (input-only)</td></tr>
<tr><td>Joystick VRx</td><td>–</td><td><code>GPIO 26</code></td></tr>
<tr><td>Joystick VRy</td><td>–</td><td><code>GPIO 25</code></td></tr>
<tr><td>Joystick SW</td><td>–</td><td><code>GPIO 33</code></td></tr>
<tr><td>Speaker +</td><td>–</td><td><code>GPIO 14</code></td></tr>
</table>
</div>

<div class="card">
<h2>Gestures Reference</h2>
<table>
<tr><th>Name</th><th>Trigger</th><th>Laban Quality</th><th>LED Color</th></tr>
<tr><td>GREET</td><td>Person approaches &lt;30cm</td><td>Sustained, direct</td><td>Yellow</td></tr>
<tr><td>HAPPY_DANCE</td><td>Double desk tap</td><td>Free, light, sudden</td><td>Yellow</td></tr>
<tr><td>CURIOUS</td><td>Web / auto-idle</td><td>Sustained, indirect</td><td>Cyan</td></tr>
<tr><td>THINKING</td><td>Web button</td><td>Sustained, indirect</td><td>Purple</td></tr>
<tr><td>STARTLED</td><td>Single desk tap</td><td>Sudden, bound</td><td>Red</td></tr>
<tr><td>NOD</td><td>Web button</td><td>Direct, moderate</td><td>Yellow</td></tr>
<tr><td>SHAKE_NO</td><td>Web button</td><td>Indirect, moderate</td><td>White</td></tr>
<tr><td>DROOP</td><td>Web button</td><td>Sustained, strong</td><td>Dim blue</td></tr>
<tr><td>STRETCH</td><td>Web button</td><td>Sustained, light</td><td>Cyan</td></tr>
<tr><td>ATTENTION</td><td>Person enters 70cm</td><td>Sudden, direct</td><td>Red</td></tr>
</table>
</div>

<div class="card">
<h2>Quick Start</h2>
<pre>1. Set servo IDs to 1, 2, 3 using Feetech Servo Debugger
2. Edit config.py → set WIFI_SSID and WIFI_PASS
3. Open Thonny → Tools > Options > Interpreter > MicroPython (ESP32)
4. Flash MicroPython: Install or update MicroPython (esptool)
5. Upload: main.py and config.py → File > Save As > MicroPython device
6. Run main.py → watch Shell for IP address
7. Open IP in browser on same WiFi network</pre>
</div>

<footer style="text-align:center;color:var(--dim);font-size:12px;margin-top:32px;padding:16px">
Luxo · ME100 Spring 2026 · Based on ELEGNT (arXiv:2501.12493) + LeLamp hardware
</footer>
</body></html>"""

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(HTML.encode())

print(f"Luxo docs running at http://0.0.0.0:{PORT}")
http.server.HTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
