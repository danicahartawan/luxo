# =====================================================
#  Luxo Config — ST3215 + WS2812B version
# =====================================================

WIFI_SSID = "YOUR_WIFI_SSID"
WIFI_PASS = "YOUR_WIFI_PASSWORD"

# ---- SERVO DRIVER (Waveshare TTL board via UART1) ----
SERVO_UART_ID   = 1
SERVO_TX_PIN    = 17
SERVO_RX_PIN    = 16
SERVO_BAUD      = 1_000_000   # ST3215 default: 1Mbps

# ---- SERVO IDs (set in Feetech software before first use) ----
SERVO_PAN_ID    = 1           # Base rotation left/right
SERVO_TILT_ID   = 2           # Body tilt forward/back
SERVO_NOD_ID    = 3           # Head nod up/down

# ---- ST3215 POSITION RANGE (0-4095 = 0°-360°) ----
# Angle 0-180 in firmware maps to this position range
# Center = 2048. Adjust offsets if a servo is mounted backwards.
PAN_CENTER  = 2048;  PAN_RANGE  = 1800   # ±1800 counts from center
TILT_CENTER = 2048;  TILT_RANGE = 1200
NOD_CENTER  = 2048;  NOD_RANGE  = 1200

# ---- SERVO SPEED (counts/sec, max ~3000) ----
SERVO_SPEED_DEFAULT = 500
SERVO_SPEED_FAST    = 1500
SERVO_SPEED_SLOW    = 200

# ---- WS2812B LED MATRIX (8 wide × 5 tall = 40 LEDs) ----
NEOPIXEL_PIN  = 5
NEOPIXEL_COLS = 8
NEOPIXEL_ROWS = 5
NEOPIXEL_NUM  = NEOPIXEL_COLS * NEOPIXEL_ROWS   # 40
NEOPIXEL_SERPENTINE = True    # True if alternating row direction

# ---- BRIGHTNESS (0.0 - 1.0) ----
BRIGHTNESS = 0.35

# ---- SENSOR PINS ----
ULTRASONIC_TRIG = 32
ULTRASONIC_ECHO = 35          # input-only GPIO

IMU_SDA  = 23
IMU_SCL  = 22
IMU_INT1 = 34                 # input-only GPIO

JOYSTICK_X_PIN = 26
JOYSTICK_Y_PIN = 25
JOYSTICK_BTN   = 33

SPEAKER_PIN = 14

# ---- PROXIMITY THRESHOLDS (cm) ----
PROX_FAR  = 70
PROX_NEAR = 30
