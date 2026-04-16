# =====================================================
#  Luxo MicroPython Firmware — ST3215 + WS2812B Edition
#
#  Hardware changes from original:
#    Servos:  FS90 PWM  →  ST3215 serial bus (UART)
#    Display: SSD1306 OLED  →  8×5 WS2812B LED matrix
#    Driver:  direct PWM  →  Waveshare TTL servo board
#
#  Everything else (spring physics, ELEGNT gestures,
#  proximity, tap detection, WiFi, record/replay) unchanged.
# =====================================================

import time
import math
import network
import socket
import json
import neopixel
import machine
from machine import Pin, SoftI2C, ADC, UART, time_pulse_us
import config

# =====================================================
#  ST3215 SERIAL SERVO DRIVER
#  Protocol: Feetech SC series, half-duplex UART @ 1Mbps
#  Waveshare driver board handles direction control.
#
#  Packet: 0xFF 0xFF [ID] [LEN] [INST] [PARAMS...] [CHK]
#  CHK = ~(ID + LEN + INST + sum(PARAMS)) & 0xFF
#
#  Position range: 0–4095 (full 360°)
#  Each servo needs a unique ID set in Feetech software.
# =====================================================
_uart = UART(
    config.SERVO_UART_ID,
    baudrate=config.SERVO_BAUD,
    tx=Pin(config.SERVO_TX_PIN),
    rx=Pin(config.SERVO_RX_PIN),
)

REG_GOAL_POS   = 42   # 2 bytes: goal position
REG_GOAL_TIME  = 44   # 2 bytes: move time  (0 = use speed)
REG_GOAL_SPEED = 46   # 2 bytes: move speed

def _sc_checksum(data):
    return (~sum(data)) & 0xFF

def servo_move(sid, position, speed=config.SERVO_SPEED_DEFAULT):
    """Send a position command to one ST3215 servo."""
    position = max(0, min(4095, int(position)))
    speed    = max(0, min(3000, int(speed)))
    params = bytes([
        REG_GOAL_POS,           # starting register
        position & 0xFF,        # PosL
        (position >> 8) & 0xFF, # PosH
        0, 0,                   # Time (0 = speed-controlled)
        speed & 0xFF,           # SpeedL
        (speed >> 8) & 0xFF,    # SpeedH
    ])
    length  = len(params) + 2   # params + instruction + checksum
    chk     = _sc_checksum([sid, length, 0x03] + list(params))
    packet  = bytes([0xFF, 0xFF, sid, length, 0x03]) + params + bytes([chk])
    _uart.write(packet)
    time.sleep_us(200)          # settle time for half-duplex turnaround

def angle_to_pos(angle, center, span):
    """Map firmware angle (0–180°) to servo position (0–4095)."""
    norm = (angle - 90) / 90.0  # -1.0 to +1.0
    return int(center + norm * span)

# Servo write shorthand
def write_servo(idx, angle):
    angle = max(_limits[idx][0], min(_limits[idx][1], angle))
    cfg   = [(config.SERVO_PAN_ID,  config.PAN_CENTER,  config.PAN_RANGE),
             (config.SERVO_TILT_ID, config.TILT_CENTER, config.TILT_RANGE),
             (config.SERVO_NOD_ID,  config.NOD_CENTER,  config.NOD_RANGE)][idx]
    servo_move(cfg[0], angle_to_pos(angle, cfg[1], cfg[2]), _servo_speed)

_servo_speed = config.SERVO_SPEED_DEFAULT

# Center all servos on boot
_limits = [(30, 150), (45, 135), (45, 135)]
for i in range(3):
    write_servo(i, 90)

# =====================================================
#  SPRING PHYSICS
#  Identical to original firmware — output feeds the
#  ST3215 position commands instead of PWM duty.
# =====================================================
pos = [90.0, 90.0, 90.0]
tgt = [90.0, 90.0, 90.0]
vel = [0.0,  0.0,  0.0]
stiffness = 8.0
damping   = 4.5

def set_spring(k, d):
    global stiffness, damping
    stiffness, damping = k, d

def set_target(pan, tilt, nod):
    tgt[0] = max(_limits[0][0], min(_limits[0][1], pan))
    tgt[1] = max(_limits[1][0], min(_limits[1][1], tilt))
    tgt[2] = max(_limits[2][0], min(_limits[2][1], nod))

def update_springs(dt):
    for i in range(3):
        err   = tgt[i] - pos[i]
        force = stiffness * err - damping * vel[i]
        vel[i] += force * dt
        pos[i] += vel[i] * dt
        pos[i]  = max(_limits[i][0], min(_limits[i][1], pos[i]))
        write_servo(i, pos[i])

# =====================================================
#  WS2812B LED MATRIX DISPLAY (8 × 5)
#  Replaces SSD1306. Full RGB color per LED.
#  Pixel index: serpentine layout
#    row 0 (top): left→right  (index 0–7)
#    row 1:       right→left  (index 15–8)
#    row 2:       left→right  (index 16–23)  etc.
#  Set NEOPIXEL_SERPENTINE=False in config for simple layout.
# =====================================================
np = neopixel.NeoPixel(Pin(config.NEOPIXEL_PIN), config.NEOPIXEL_NUM)
BR = config.BRIGHTNESS

def _dim(r, g, b):
    return (int(r * BR), int(g * BR), int(b * BR))

def _px_index(x, y):
    if config.NEOPIXEL_SERPENTINE and y % 2 == 1:
        x = config.NEOPIXEL_COLS - 1 - x
    return y * config.NEOPIXEL_COLS + x

def np_clear():
    for i in range(config.NEOPIXEL_NUM):
        np[i] = (0, 0, 0)

def np_set(x, y, r, g, b):
    if 0 <= x < config.NEOPIXEL_COLS and 0 <= y < config.NEOPIXEL_ROWS:
        np[_px_index(x, y)] = _dim(r, g, b)

def np_show():
    np.write()

# ---- Expression bitmaps ----
# Each entry: list of (x, y) coords + a color tuple.
# Multiple layers allowed: [(coords, color), ...]
# 8 columns (x 0-7), 5 rows (y 0-4), top-left origin.

def _draw_layers(layers):
    np_clear()
    for coords, color in layers:
        for x, y in coords:
            np_set(x, y, *color)
    np_show()

# Colors
C_YELLOW  = (255, 200,   0)
C_ORANGE  = (255, 100,   0)
C_WHITE   = (220, 220, 220)
C_CYAN    = (  0, 200, 220)
C_RED     = (255,  30,   0)
C_BLUE    = ( 30,  60, 255)
C_GREEN   = ( 50, 220,  80)
C_PURPLE  = (180,   0, 255)
C_DIM     = ( 40,  40,  60)

EXPR_NEUTRAL   = 0
EXPR_HAPPY     = 1
EXPR_CURIOUS   = 2
EXPR_SLEEPY    = 3
EXPR_ALERT     = 4
EXPR_SURPRISED = 5
EXPR_THINKING  = 6

current_expr = EXPR_NEUTRAL

EXPRESSIONS = {
    EXPR_NEUTRAL: [
        ([(2,0),(3,0),(2,1),(3,1),(4,0),(5,0),(4,1),(5,1)],  C_WHITE),   # eyes
        ([(1,4),(2,4),(3,4),(4,4),(5,4),(6,4)],               C_DIM),     # flat mouth
    ],
    EXPR_HAPPY: [
        ([(2,0),(3,0),(2,1),(3,1),(4,0),(5,0),(4,1),(5,1)],  C_YELLOW),  # eyes
        ([(1,3),(6,3),(2,4),(3,4),(4,4),(5,4)],               C_ORANGE),  # smile arc
    ],
    EXPR_CURIOUS: [
        ([(1,0),(2,0),(1,1),(2,1)],                           C_WHITE),   # left eye (small)
        ([(4,0),(5,0),(6,0),(4,1),(5,1),(6,1),(4,2),(5,2),(6,2)], C_CYAN),# right eye (big)
        ([(1,4),(2,4),(3,4),(4,4)],                           C_DIM),     # half-mouth
    ],
    EXPR_SLEEPY: [
        # half-closed eyes — just bottom half
        ([(2,1),(3,1),(4,1),(5,1)],                           _dim(60,60,140)),
        ([(2,2),(5,2)],                                       _dim(30,30,80)),  # droopy lids
        ([(2,4),(3,4),(4,4),(5,4)],                           _dim(40,40,80)),  # neutral mouth
    ],
    EXPR_ALERT: [
        ([(1,0),(2,0),(3,0),(1,1),(2,1),(3,1),(1,2),(2,2),(3,2)],  C_RED),  # big left eye
        ([(4,0),(5,0),(6,0),(4,1),(5,1),(6,1),(4,2),(5,2),(6,2)],  C_RED),  # big right eye
        ([(2,3),(3,3),(4,3),(5,3)],                                 C_ORANGE), # open mouth
    ],
    EXPR_SURPRISED: [
        ([(2,0),(3,0),(2,1),(3,1),(2,2),(3,2),(4,0),(5,0),(4,1),(5,1),(4,2),(5,2)], C_WHITE),  # round eyes
        ([(3,3),(4,3),(3,4),(4,4)],                                                 C_WHITE),   # O-mouth
    ],
    EXPR_THINKING: [
        ([(2,0),(3,0),(2,1),(3,1)],                             C_WHITE),         # normal left eye
        ([(4,1),(5,1),(6,1),(4,2),(5,2),(6,2)],                 C_PURPLE),        # raised right eye
        ([(1,4),(2,4),(3,4)],                                   C_DIM),           # offset mouth
        ([(6,0),(7,1),(6,2)],                                   _dim(60,0,80)),   # thought dots
    ],
}

def draw_expression(expr):
    global current_expr
    current_expr = expr
    layers = EXPRESSIONS.get(expr, EXPRESSIONS[EXPR_NEUTRAL])
    _draw_layers(layers)

# Blink
_last_blink  = time.ticks_ms()
_next_blink  = 4000
_blink_phase = False

def handle_blink():
    global _last_blink, _next_blink, _blink_phase
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_blink) < _next_blink: return
    if not _blink_phase:
        # Close eyes — just draw bottom row of eyes dimly
        np_clear()
        for x in range(2, 6):
            np_set(x, 1, *_dim(20, 20, 20))
        np_show()
        _blink_phase = True
        _last_blink  = now
        _next_blink  = 100
    else:
        draw_expression(current_expr)
        _blink_phase = False
        _last_blink  = now
        _next_blink  = 3500 + (time.ticks_ms() % 4000)

# =====================================================
#  GESTURE SYSTEM  (unchanged from original)
#  Keyframe: (pan, tilt, nod, hold_ms, stiffness, damping)
# =====================================================
GESTURES = {
    "GREET": [
        (90, 110,  75,  300, 12.0, 3.0),
        (90, 110,  75,  400,  6.0, 2.5),
        (90,  75,  95,  250, 14.0, 3.5),
        (90,  80,  92,  300,  8.0, 4.0),
        (90,  90,  90,  500,  6.0, 5.0),
    ],
    "HAPPY_DANCE": [
        (90,  80, 100, 180, 14.0, 1.2),
        (90, 100,  80, 180, 14.0, 1.2),
        (95,  80, 100, 180, 14.0, 1.2),
        (85, 100,  80, 180, 14.0, 1.2),
        (90,  80, 100, 180, 14.0, 1.2),
        (90, 100,  80, 180, 14.0, 1.2),
        (90,  90,  90, 400,  7.0, 5.0),
    ],
    "CURIOUS": [
        (90, 100,  80, 600, 4.0, 3.5),
        (93, 102,  78, 800, 3.0, 3.0),
        (90,  90,  90, 700, 5.0, 5.0),
    ],
    "THINKING": [
        (100, 88, 88, 500, 3.5, 3.0),
        ( 80, 88, 88, 500, 3.5, 3.0),
        (100, 88, 88, 500, 3.5, 3.0),
        ( 80, 88, 88, 500, 3.5, 3.0),
        ( 90, 90, 90, 600, 5.0, 5.0),
    ],
    "STARTLED": [
        (90, 60, 60,  60, 32.0, 1.8),
        (90, 60, 60, 300,  5.0, 5.0),
        (90, 75, 75, 400,  6.0, 4.0),
        (90, 90, 90, 600,  5.0, 5.5),
    ],
    "NOD": [
        (90, 90, 110, 200, 14.0, 3.5),
        (90, 90,  75, 200, 14.0, 3.5),
        (90, 90, 110, 180, 12.0, 3.5),
        (90, 90,  90, 300,  7.0, 5.0),
    ],
    "SHAKE_NO": [
        ( 75, 90, 90, 200, 14.0, 3.0),
        (105, 90, 90, 200, 14.0, 3.0),
        ( 75, 90, 90, 200, 14.0, 3.0),
        (105, 90, 90, 200, 14.0, 3.0),
        ( 90, 90, 90, 300,  7.0, 5.0),
    ],
    "DROOP": [
        (90, 105,  75, 1200, 2.5, 4.0),
        (90, 110,  70,  800, 2.0, 4.5),
        (90,  90,  90, 1500, 3.0, 5.0),
    ],
    "STRETCH": [
        (90,  70,  95, 400, 5.0, 3.5),
        (90,  65, 100, 500, 4.0, 3.0),
        (90,  65, 100, 300, 4.0, 3.0),
        (90,  90,  90, 700, 6.0, 5.0),
    ],
    "ATTENTION": [
        (90, 90, 90,  100, 28.0, 3.0),
        (90, 82, 95,  300, 10.0, 3.5),
        (90, 90, 90,  400,  7.0, 5.0),
    ],
}

GESTURE_EXPRS = {
    "GREET": EXPR_HAPPY,     "HAPPY_DANCE": EXPR_HAPPY,
    "CURIOUS": EXPR_CURIOUS, "THINKING": EXPR_THINKING,
    "STARTLED": EXPR_ALERT,  "NOD": EXPR_HAPPY,
    "SHAKE_NO": EXPR_NEUTRAL,"DROOP": EXPR_SLEEPY,
    "STRETCH": EXPR_CURIOUS, "ATTENTION": EXPR_ALERT,
}

_active_gesture   = None
_gesture_frame    = 0
_gesture_frame_t  = 0
_mode_before_gest = "MANUAL"
mode = "MANUAL"

def play_gesture(name):
    global _active_gesture, _gesture_frame, _gesture_frame_t, _mode_before_gest, mode
    if name not in GESTURES: return
    _active_gesture   = name
    _gesture_frame    = 0
    _gesture_frame_t  = time.ticks_ms()
    _mode_before_gest = mode
    mode = "GESTURE"
    _apply_gesture_frame()
    if name in GESTURE_EXPRS:
        draw_expression(GESTURE_EXPRS[name])

def _apply_gesture_frame():
    kf = GESTURES[_active_gesture][_gesture_frame]
    set_spring(kf[4], kf[5])
    set_target(kf[0], kf[1], kf[2])

def handle_gesture_sequencer():
    global _active_gesture, _gesture_frame, _gesture_frame_t, mode
    if _active_gesture is None: return
    now     = time.ticks_ms()
    hold_ms = GESTURES[_active_gesture][_gesture_frame][3]
    if time.ticks_diff(now, _gesture_frame_t) >= hold_ms:
        _gesture_frame += 1
        if _gesture_frame >= len(GESTURES[_active_gesture]):
            _active_gesture = None
            mode = _mode_before_gest
            set_spring(8.0, 4.5)
            set_target(90, 90, 90)
        else:
            _apply_gesture_frame()
            _gesture_frame_t = now

# =====================================================
#  OPERATING MODES
# =====================================================
MODE_ORDER = ["MANUAL", "AUTO_IDLE", "RECORDING", "REPLAYING"]

# ---- Record / replay ----
MAX_FRAMES      = 900
FRAME_MS        = 33
recorded_frames = []
replay_index    = 0
last_frame_t    = 0

# ---- Joystick ----
joy_x   = ADC(Pin(config.JOYSTICK_X_PIN)); joy_x.atten(ADC.ATTN_11DB)
joy_y   = ADC(Pin(config.JOYSTICK_Y_PIN)); joy_y.atten(ADC.ATTN_11DB)
joy_btn = Pin(config.JOYSTICK_BTN, Pin.IN, Pin.PULL_UP)
_last_btn = 1

def handle_joystick():
    jx = joy_x.read(); jy = joy_y.read()
    center, dz = 2048, 400
    if abs(jx - center) > dz:
        tgt[0] = max(_limits[0][0], min(_limits[0][1], tgt[0] + (jx - center) / center * 3))
    if abs(jy - center) > dz:
        tgt[1] = max(_limits[1][0], min(_limits[1][1], tgt[1] - (jy - center) / center * 3))

def cycle_mode():
    global mode, recorded_frames, replay_index
    if mode == "GESTURE": return
    idx  = MODE_ORDER.index(mode) if mode in MODE_ORDER else 0
    mode = MODE_ORDER[(idx + 1) % len(MODE_ORDER)]
    if mode == "RECORDING": recorded_frames = []
    elif mode == "REPLAYING": replay_index = 0
    draw_expression([EXPR_NEUTRAL, EXPR_CURIOUS, EXPR_ALERT, EXPR_HAPPY][MODE_ORDER.index(mode)])
    play_tone([440, 880, 660, 330][MODE_ORDER.index(mode)], 120)

def handle_btn():
    global _last_btn
    cur = joy_btn.value()
    if _last_btn == 1 and cur == 0:
        time.sleep_ms(40)
        cycle_mode()
    _last_btn = cur

# ---- Idle animation ----
IDLE_POSES   = [(90,90,90),(98,85,94),(82,92,86),(90,82,93),(94,88,97),(86,86,87)]
IDLE_EXPRS   = [EXPR_NEUTRAL, EXPR_CURIOUS, EXPR_SLEEPY, EXPR_THINKING]
_idle_phase  = 0
_last_idle_t = 0

def handle_idle():
    global _idle_phase, _last_idle_t
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_idle_t) < 3000: return
    _last_idle_t = now
    p = IDLE_POSES[_idle_phase % len(IDLE_POSES)]
    set_spring(3.0, 3.5); set_target(p[0], p[1], p[2])
    _idle_phase += 1
    if _idle_phase % 3 == 0:
        draw_expression(IDLE_EXPRS[(_idle_phase // 3) % len(IDLE_EXPRS)])

# =====================================================
#  ULTRASONIC PROXIMITY
# =====================================================
trig_pin = Pin(config.ULTRASONIC_TRIG, Pin.OUT)
echo_pin = Pin(config.ULTRASONIC_ECHO, Pin.IN)
current_dist = 999.0
prox_state   = 0
_last_prox_t = 0
_last_prox_gesture_t = 0

def read_distance():
    trig_pin.off(); time.sleep_us(2)
    trig_pin.on();  time.sleep_us(10); trig_pin.off()
    dur = time_pulse_us(echo_pin, 1, 25000)
    return 999.0 if dur < 0 else dur * 0.0343 / 2.0

def handle_proximity():
    global current_dist, prox_state, _last_prox_t, _last_prox_gesture_t
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_prox_t) < 400: return
    _last_prox_t = now
    current_dist = read_distance()
    can_react = (_active_gesture is None and
                 time.ticks_diff(now, _last_prox_gesture_t) > 5000)
    if current_dist < config.PROX_NEAR:
        if prox_state < 2 and can_react:
            prox_state = 2; _last_prox_gesture_t = now
            draw_expression(EXPR_HAPPY); play_gesture("GREET")
    elif current_dist < config.PROX_FAR:
        if prox_state == 0 and can_react:
            prox_state = 1; _last_prox_gesture_t = now
            draw_expression(EXPR_CURIOUS); play_gesture("ATTENTION")
    else:
        if prox_state > 0:
            prox_state = 0; draw_expression(EXPR_NEUTRAL)

# =====================================================
#  IMU TAP DETECTION
# =====================================================
IMU_ADDR   = 0x6A
imu_ok     = False

try:
    i2c = SoftI2C(scl=Pin(config.IMU_SCL), sda=Pin(config.IMU_SDA), freq=400_000)
    who = i2c.readfrom_mem(IMU_ADDR, 0x0F, 1)[0]
    if who == 0x6C:
        i2c.writeto_mem(IMU_ADDR, 0x10, bytes([0x40]))  # accel 104Hz ±2g
        imu_ok = True
        print("IMU ready")
    else:
        print(f"IMU WHO_AM_I: 0x{who:02X}")
except Exception as e:
    print("IMU:", e)

def read_accel_g():
    try:
        raw = i2c.readfrom_mem(IMU_ADDR, 0x28, 6)
        def s16(lo, hi):
            v = (hi << 8) | lo
            return v - 65536 if v > 32767 else v
        ax = s16(raw[0], raw[1]); ay = s16(raw[2], raw[3]); az = s16(raw[4], raw[5])
        return math.sqrt(ax*ax + ay*ay + az*az) / 16384.0
    except: return 1.0

TAP_THRESHOLD = 2.2
_tap_count    = 0
_first_tap_t  = 0
_last_accel_g = 1.0
_last_imu_t   = 0

def handle_tap_detection():
    global _tap_count, _first_tap_t, _last_accel_g, _last_imu_t
    if not imu_ok: return
    now = time.ticks_ms()
    if time.ticks_diff(now, _last_imu_t) < 30: return
    _last_imu_t = now
    g = read_accel_g()
    if _last_accel_g < TAP_THRESHOLD <= g:
        _tap_count += 1
        if _tap_count == 1: _first_tap_t = now
    _last_accel_g = g
    if _tap_count > 0 and time.ticks_diff(now, _first_tap_t) > 400:
        if _active_gesture is None:
            if _tap_count >= 2:
                draw_expression(EXPR_HAPPY); play_gesture("HAPPY_DANCE")
            else:
                draw_expression(EXPR_ALERT); play_gesture("STARTLED")
        _tap_count = 0; _first_tap_t = 0

# =====================================================
#  SOUND
# =====================================================
speaker = machine.PWM(Pin(config.SPEAKER_PIN))
speaker.duty(0)

def play_tone(freq, duration_ms):
    speaker.freq(freq); speaker.duty(512)
    time.sleep_ms(duration_ms); speaker.duty(0)

def play_startup_sound():
    for f in [262, 330, 392, 523]: play_tone(f, 80); time.sleep_ms(30)

# =====================================================
#  WIFI + WEB SERVER
# =====================================================
wlan = network.WLAN(network.STA_IF)

def connect_wifi():
    np_clear()
    for x in range(8): np_set(x, 2, *_dim(0, 50, 200)); np_show(); time.sleep_ms(80)
    wlan.active(True); wlan.connect(config.WIFI_SSID, config.WIFI_PASS)
    for _ in range(20):
        if wlan.isconnected(): break
        time.sleep(0.5)
    if wlan.isconnected():
        ip = wlan.ifconfig()[0]
        print(f"WiFi: http://{ip}")
        np_clear()
        for x in range(8): np_set(x, 2, *_dim(0, 200, 0)); np_show()
        time.sleep(1)
    else:
        print("WiFi failed")
        np_clear()
        for x in range(8): np_set(x, 2, *_dim(200, 0, 0)); np_show()
        time.sleep(1)

HTML_PAGE = """\
HTTP/1.0 200 OK\r\nContent-Type: text/html\r\nConnection: close\r\n\r\n
<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Luxo</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,sans-serif;background:#0d0d0d;color:#e8e8e8;padding:16px;max-width:500px;margin:0 auto}
h1{font-size:20px;color:#fff;margin-bottom:2px}.sub{font-size:12px;color:#555;margin-bottom:16px}
.card{background:#161616;border:1px solid #2a2a2a;border-radius:14px;padding:16px;margin:10px 0}
.ct{font-size:11px;color:#555;text-transform:uppercase;letter-spacing:1px;margin-bottom:12px;font-weight:600}
.row{display:flex;flex-wrap:wrap;gap:8px}
label{display:flex;justify-content:space-between;font-size:13px;color:#999;margin:8px 0 4px}
label b{color:#ffe066;font-weight:700}
input[type=range]{width:100%;accent-color:#ffe066;height:4px}
button{background:#1e1e1e;color:#ccc;border:1px solid #2e2e2e;padding:9px 14px;border-radius:10px;cursor:pointer;font-size:13px;font-weight:500;transition:all .15s;font-family:inherit}
button:hover,button.active{background:#ffe066;color:#000;border-color:#ffe066}
.gb{flex:1;min-width:80px;flex-direction:column;gap:3px;padding:10px 8px;font-size:12px;display:flex;align-items:center}
.gi{font-size:20px}.eb{width:50px;height:50px;border-radius:50%;font-size:20px;padding:0}
.st{background:#0a0a0a;border:1px solid #1e1e1e;border-radius:8px;padding:10px;font-size:11px;color:#555;font-family:monospace;margin-top:12px}
.mc{display:inline-block;padding:2px 10px;border-radius:20px;font-size:11px;font-weight:600;border:1px solid #333;margin-left:8px}
</style></head><body>
<h1>&#x1F4A1; Luxo <span id="mc" class="mc">MANUAL</span></h1>
<p class="sub">ELEGNT Expressive Robot — ST3215 Edition</p>
<div class="card"><div class="ct">Mode</div><div class="row">
<button id="bMANUAL" onclick="sm('MANUAL')">Manual</button>
<button id="bAUTO_IDLE" onclick="sm('AUTO_IDLE')">&#x2728; Idle</button>
<button id="bRECORDING" onclick="sm('RECORDING')">&#x23FA; Record</button>
<button id="bREPLAYING" onclick="sm('REPLAYING')">&#x25B6; Replay</button>
</div></div>
<div class="card"><div class="ct">Servos</div>
<label>Base Pan <b id="v0">90</b>&deg;</label>
<input type="range" min="30" max="150" value="90" id="s0" oninput="lb(0);mv()">
<label>Body Tilt <b id="v1">90</b>&deg;</label>
<input type="range" min="45" max="135" value="90" id="s1" oninput="lb(1);mv()">
<label>Head Nod <b id="v2">90</b>&deg;</label>
<input type="range" min="45" max="135" value="90" id="s2" oninput="lb(2);mv()">
<div class="row" style="margin-top:10px">
<button onclick="ctr()">Center</button>
<button onclick="spd('slow')">Slow</button>
<button onclick="spd('fast')">Fast</button>
</div></div>
<div class="card"><div class="ct">Gestures</div><div class="row">
<button class="gb" onclick="g('GREET')"><span class="gi">&#x1F44B;</span>Greet</button>
<button class="gb" onclick="g('HAPPY_DANCE')"><span class="gi">&#x1F483;</span>Happy</button>
<button class="gb" onclick="g('CURIOUS')"><span class="gi">&#x1F9D0;</span>Curious</button>
<button class="gb" onclick="g('THINKING')"><span class="gi">&#x1F914;</span>Think</button>
<button class="gb" onclick="g('STARTLED')"><span class="gi">&#x1F628;</span>Startle</button>
<button class="gb" onclick="g('NOD')"><span class="gi">&#x2705;</span>Nod</button>
<button class="gb" onclick="g('SHAKE_NO')"><span class="gi">&#x274C;</span>No</button>
<button class="gb" onclick="g('DROOP')"><span class="gi">&#x1F614;</span>Droop</button>
<button class="gb" onclick="g('STRETCH')"><span class="gi">&#x1F4A1;</span>Stretch</button>
<button class="gb" onclick="g('ATTENTION')"><span class="gi">&#x1F440;</span>Alert</button>
</div></div>
<div class="card"><div class="ct">LED Expression</div><div class="row">
<button class="eb" onclick="ex('NEUTRAL')">&#x1F610;</button>
<button class="eb" onclick="ex('HAPPY')">&#x1F604;</button>
<button class="eb" onclick="ex('CURIOUS')">&#x1F9D0;</button>
<button class="eb" onclick="ex('SLEEPY')">&#x1F634;</button>
<button class="eb" onclick="ex('ALERT')">&#x1F62E;</button>
<button class="eb" onclick="ex('SURPRISED')">&#x1F632;</button>
<button class="eb" onclick="ex('THINKING')">&#x1F914;</button>
</div></div>
<div class="st" id="st">Connecting...</div>
<script>
const SI=['s0','s1','s2'],VI=['v0','v1','v2'];
function lb(i){document.getElementById(VI[i]).textContent=document.getElementById(SI[i]).value}
function p(u,d){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)}).catch(()=>{})}
function mv(){p('/move',{pan:+document.getElementById('s0').value,tilt:+document.getElementById('s1').value,nod:+document.getElementById('s2').value})}
function ctr(){SI.forEach((s,i)=>{document.getElementById(s).value=90;document.getElementById(VI[i]).textContent=90});fetch('/center',{method:'POST'}).catch(()=>{})}
function g(n){p('/gesture',{gesture:n})}
function ex(e){p('/expression',{expression:e})}
function sm(m){p('/mode',{mode:m})}
function spd(s){p('/speed',{speed:s})}
setInterval(()=>{fetch('/status').then(r=>r.json()).then(d=>{
  ['pan','tilt','nod'].forEach((k,i)=>{document.getElementById(SI[i]).value=d[k];document.getElementById(VI[i]).textContent=d[k]});
  document.getElementById('mc').textContent=d.mode;
  document.querySelectorAll('[id^=b]').forEach(b=>b.classList.remove('active'));
  const b=document.getElementById('b'+d.mode);if(b)b.classList.add('active');
  const ds=d.dist>500?'—':d.dist.toFixed(1)+'cm';
  document.getElementById('st').innerHTML='<span style=color:#444>Pan</span> '+d.pan+'&deg; <span style=color:#444>Tilt</span> '+d.tilt+'&deg; <span style=color:#444>Nod</span> '+d.nod+'&deg; &nbsp;<span style=color:#444>Dist</span> '+ds+' &nbsp;<span style=color:#444>Frames</span> '+d.frames;
}).catch(()=>{document.getElementById('st').textContent='Connection lost'})},800);
</script></body></html>"""

def handle_request(conn):
    global mode, recorded_frames, replay_index, _servo_speed
    try:
        conn.settimeout(2.0)
        req = b""
        while True:
            chunk = conn.recv(1024)
            if not chunk: break
            req += chunk
            if b"\r\n\r\n" in req: break
        req_str = req.decode("utf-8", "ignore")
        first   = req_str.split("\r\n")[0]
        body    = {}
        if "\r\n\r\n" in req_str:
            bs = req_str.split("\r\n\r\n", 1)[1].strip()
            if bs:
                try: body = json.loads(bs)
                except: pass

        if "GET / " in first:
            conn.send(HTML_PAGE.encode())
        elif "POST /move" in first:
            if "pan"  in body: tgt[0] = max(30,  min(150, float(body["pan"])))
            if "tilt" in body: tgt[1] = max(45,  min(135, float(body["tilt"])))
            if "nod"  in body: tgt[2] = max(45,  min(135, float(body["nod"])))
            set_spring(10.0, 5.0)
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "POST /gesture" in first:
            n = body.get("gesture", "")
            if n in GESTURES: play_gesture(n)
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "POST /expression" in first:
            em = {"NEUTRAL":EXPR_NEUTRAL,"HAPPY":EXPR_HAPPY,"CURIOUS":EXPR_CURIOUS,
                  "SLEEPY":EXPR_SLEEPY,"ALERT":EXPR_ALERT,"SURPRISED":EXPR_SURPRISED,"THINKING":EXPR_THINKING}
            draw_expression(em.get(body.get("expression","NEUTRAL"), EXPR_NEUTRAL))
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "POST /mode" in first:
            m = body.get("mode","MANUAL")
            if m in MODE_ORDER:
                mode = m
                if m == "RECORDING": recorded_frames = []
                elif m == "REPLAYING": replay_index = 0
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "POST /speed" in first:
            s = body.get("speed","")
            _servo_speed = {"slow": config.SERVO_SPEED_SLOW,
                            "fast": config.SERVO_SPEED_FAST}.get(s, config.SERVO_SPEED_DEFAULT)
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "POST /center" in first:
            set_spring(8.0, 4.5); set_target(90, 90, 90)
            conn.send(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n{\"ok\":true}")
        elif "GET /status" in first:
            ip   = wlan.ifconfig()[0] if wlan.isconnected() else "offline"
            resp = json.dumps({"pan":int(pos[0]),"tilt":int(pos[1]),"nod":int(pos[2]),
                               "mode":mode,"frames":len(recorded_frames),
                               "dist":current_dist,"prox":prox_state,"ip":ip})
            conn.send(("HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n\r\n"+resp).encode())
        else:
            conn.send(b"HTTP/1.0 404 Not Found\r\n\r\n")
    except: pass
    finally: conn.close()

# =====================================================
#  MAIN
# =====================================================
def main():
    global last_frame_t, replay_index

    print("\n=== Luxo ST3215 + WS2812B Edition ===")

    connect_wifi()

    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("", 80)); srv.listen(2); srv.setblocking(False)

    play_startup_sound()
    draw_expression(EXPR_HAPPY)
    time.sleep_ms(300)
    play_gesture("GREET")

    last_time = time.ticks_ms()
    print("Running.")

    while True:
        now = time.ticks_ms()
        dt  = time.ticks_diff(now, last_time) / 1000.0
        if dt > 0.1: dt = 0.1
        last_time = now

        update_springs(dt)
        handle_gesture_sequencer()

        if _active_gesture is None:
            if mode == "MANUAL":                handle_joystick()
            elif mode == "AUTO_IDLE":           handle_idle()
            elif mode == "RECORDING":
                handle_joystick()
                if time.ticks_diff(now, last_frame_t) >= FRAME_MS and len(recorded_frames) < MAX_FRAMES:
                    recorded_frames.append((pos[0], pos[1], pos[2]))
                    last_frame_t = now
            elif mode == "REPLAYING":
                if time.ticks_diff(now, last_frame_t) >= FRAME_MS:
                    if replay_index < len(recorded_frames):
                        f = recorded_frames[replay_index]; set_target(f[0],f[1],f[2]); replay_index += 1
                    else: replay_index = 0
                    last_frame_t = now

        handle_proximity()
        handle_tap_detection()
        handle_blink()
        handle_btn()

        try:
            conn, _ = srv.accept(); handle_request(conn)
        except OSError: pass

        time.sleep_ms(10)

main()
