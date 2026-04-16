# LeLamp ESP32 Wiring Guide

## Components
- Adafruit ESP32 Feather V2
- 3x FEETECH FS90 micro servos
- SSD1306 OLED display (128x64, I2C / QWIIC)
- HC-SR04 ultrasonic distance sensor (Adafruit 4007)
- LSM6DSO IMU (Sparkfun SEN-18020) — tap detection
- Small speaker (8 ohm)
- Analog joystick module
- Breadboard + jumper wires
- 5V power supply

---

## Servo Wiring

Each FS90 servo has 3 wires:
| Servo Wire | Color (usually) | Connect to |
|---|---|---|
| Power       | Red             | 5V (from power supply or Feather 3V3 for testing) |
| Ground      | Brown/Black     | GND |
| Signal      | Orange/Yellow   | GPIO pin (see below) |

| Servo          | Signal pin |
|---|---|
| Base Pan  (left/right) | GPIO 13 |
| Body Tilt (forward/back) | GPIO 12 |
| Head Nod  (up/down) | GPIO 27 |

> NOTE: Power servos from the 5V rail if possible. Running 3 servos off the Feather's 3V3 pin may
> cause brownouts. Use your 5V power supply for servo power and just share GND with the Feather.

---

## SSD1306 Display Wiring (I2C / QWIIC)

| Display Pin | Connect to (ESP32 Feather V2) |
|---|---|
| VCC         | 3V3 |
| GND         | GND |
| SDA         | SDA (GPIO 23) |
| SCL         | SCL (GPIO 22) |

If your display has a QWIIC connector, you can use your QWIIC cable directly to the
QWIIC port on the Feather V2 — no extra wiring needed.

---

## Joystick Wiring

| Joystick Pin | Connect to |
|---|---|
| VCC    | 3V3 |
| GND    | GND |
| VRx    | A0 (GPIO 26) |
| VRy    | A1 (GPIO 25) |
| SW     | GPIO 33 |

The joystick button (SW) uses INPUT_PULLUP in the firmware, so connect it directly
to the GPIO pin — no resistor needed.

---

## Speaker Wiring

Connect the small speaker between GPIO 14 and GND.
For better volume, add a 100 ohm resistor in series.

| Speaker Wire | Connect to |
|---|---|
| + | GPIO 14 |
| - | GND |

---

## Power

- The ESP32 Feather V2 is powered via USB-C during development
- The 3 servos draw ~200-500mA total when moving — use your 5V bench supply for servo power
- Share a common GND between the Feather and the servo power supply

---

## Ultrasonic Sensor Wiring (HC-SR04 / Adafruit 4007)

| HC-SR04 Pin | Connect to |
|---|---|
| VCC  | 5V |
| GND  | GND |
| TRIG | GPIO 32 |
| ECHO | GPIO 35 (input-only) |

> The HC-SR04 outputs 5V on ECHO. GPIO 35 on the ESP32 is 5V-tolerant input-only — safe to connect directly.
> Point the sensor outward from the front of the lamp to detect approaching people.

---

## IMU Wiring (LSM6DSO — Sparkfun SEN-18020, I2C)

| IMU Pin | Connect to |
|---|---|
| VCC  | 3V3 |
| GND  | GND |
| SDA  | SDA (same bus as display) |
| SCL  | SCL (same bus as display) |
| INT1 | GPIO 34 (input-only) |

The IMU and display share the I2C bus — they have different addresses (IMU=0x6A, display=0x3C) so no conflict.
INT1 fires a pulse when a tap is detected, which the firmware reads to trigger gestures.

Mount the IMU flat on the breadboard or lamp body so it can feel desk vibrations.

---

## Quick Breadboard Layout

```
[5V supply]
    5V -----> Servo VCC (all 3), Ultrasonic VCC
   GND -----> Common GND rail

[ESP32 Feather V2]
   3V3 -----> Display VCC, IMU VCC, Joystick VCC
   GND -----> Common GND rail
   SDA -----> Display SDA + IMU SDA (shared bus)
   SCL -----> Display SCL + IMU SCL (shared bus)
   A0  -----> Joystick VRx
   A1  -----> Joystick VRy
   G13 -----> Servo 1 signal (Base Pan)
   G12 -----> Servo 2 signal (Body Tilt)
   G27 -----> Servo 3 signal (Head Nod)
   G32 -----> Ultrasonic TRIG
   G35 -----> Ultrasonic ECHO
   G34 -----> IMU INT1
   G33 -----> Joystick SW button
   G14 -----> Speaker +
```
