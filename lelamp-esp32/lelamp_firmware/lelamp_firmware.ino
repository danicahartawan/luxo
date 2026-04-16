// =====================================================
//  LeLamp ESP32 Firmware
//  Based on ELEGNT paper (arXiv:2501.12493) and
//  LeLamp / BoxBots runtime design
//
//  Key concept from ELEGNT: movements should have
//  EXPRESSIVE utility, not just functional utility.
//  Inspired by Luxo Jr. (Pixar) and Laban Movement Analysis:
//    - Time:  sudden vs. sustained
//    - Space: direct vs. indirect
//    - Weight: light vs. strong
//    - Flow:  bound vs. free
//
//  Hardware: Adafruit ESP32 Feather V2
//  Servos:   3x FEETECH FS90 (PWM)
//  Display:  SSD1306 128x64 (I2C / QWIIC)
//  Sensing:  HC-SR04 ultrasonic (proximity) + LSM6DSO IMU (tap)
//  Input:    Analog joystick + button
//  Audio:    Passive speaker/buzzer
// =====================================================

#include <ESP32Servo.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Adafruit_LSM6DS.h>
#include <Adafruit_LSM6DSO.h>
#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoJson.h>
#include <math.h>

// =====================================================
//  PIN CONFIGURATION — change to match your wiring
// =====================================================
#define SERVO_BASE_PAN   13   // Base rotation (left/right yaw)
#define SERVO_BODY_TILT  12   // Body tilt (forward/back pitch)
#define SERVO_HEAD_NOD   27   // Head nod (up/down pitch)

#define JOYSTICK_X       26   // Analog A0 — horizontal
#define JOYSTICK_Y       25   // Analog A1 — vertical
#define JOYSTICK_BTN     33   // Button — press to cycle modes

#define SPEAKER_PIN      14   // Passive buzzer / speaker

// Ultrasonic sensor (HC-SR04)
#define ULTRASONIC_TRIG  32   // Trigger pulse out
#define ULTRASONIC_ECHO  35   // Echo pulse in (input-only GPIO on ESP32)

// IMU tap interrupt (LSM6DSO via I2C, INT1 pin)
#define IMU_INT1_PIN     34   // Input-only GPIO — wired to IMU INT1

// =====================================================
//  WIFI
// =====================================================
const char* WIFI_SSID = "YOUR_WIFI_SSID";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";

// =====================================================
//  DISPLAY
// =====================================================
#define SCREEN_W     128
#define SCREEN_H      64
#define OLED_RESET    -1
#define SCREEN_ADDR 0x3C
Adafruit_SSD1306 display(SCREEN_W, SCREEN_H, &Wire, OLED_RESET);
bool displayOk = false;

// =====================================================
//  IMU (LSM6DSO — tap detection via I2C)
// =====================================================
Adafruit_LSM6DSO imu;
bool imuOk = false;

// =====================================================
//  PROXIMITY SENSING (HC-SR04)
//  proximityState tracks the lamp's awareness level:
//    0 = nobody nearby   (> FAR_CM)
//    1 = person noticed  (< FAR_CM, plays ATTENTION)
//    2 = person close    (< NEAR_CM, plays GREET)
// =====================================================
#define FAR_CM       70    // detection boundary in cm
#define NEAR_CM      30    // "close" boundary in cm
#define PROX_INTERVAL_MS 400  // how often to ping (ms)

int   proximityState    = 0;
float currentDistanceCm = 999;
unsigned long lastProxCheck = 0;
unsigned long lastProxGesture = 0;
#define PROX_GESTURE_COOLDOWN_MS 5000  // min gap between proximity gestures

// =====================================================
//  SERVOS
//  Index 0 = Base Pan, 1 = Body Tilt, 2 = Head Nod
// =====================================================
Servo  servos[3];
int    servoPins[3] = { SERVO_BASE_PAN, SERVO_BODY_TILT, SERVO_HEAD_NOD };
float  servoPos[3]  = { 90, 90, 90 };   // current position (float for smooth interpolation)
float  servoTgt[3]  = { 90, 90, 90 };   // animation target
float  servoVel[3]  = {  0,  0,  0 };   // spring velocity
int    servoMin[3]  = { 30, 45, 45 };
int    servoMax[3]  = {150,135,135 };

// =====================================================
//  SPRING ANIMATION SYSTEM
//
//  Every servo movement goes through a spring/damper
//  system so motion feels organic, not robotic.
//  Stiffness and damping control Laban "time" and "flow":
//    - High stiffness + low damping  = sudden, snappy (alert)
//    - Low stiffness  + high damping = sustained, heavy (sad)
//    - Low stiffness  + low damping  = free, bouncy (happy)
// =====================================================
float springStiffness = 8.0f;   // default: moderate
float springDamping   = 4.5f;

void updateSprings(float dt) {
  for (int i = 0; i < 3; i++) {
    float error  = servoTgt[i] - servoPos[i];
    float force  = springStiffness * error - springDamping * servoVel[i];
    servoVel[i] += force * dt;
    servoPos[i] += servoVel[i] * dt;
    servoPos[i]  = constrain(servoPos[i], servoMin[i], servoMax[i]);
    servos[i].write((int)servoPos[i]);
  }
}

void setTarget(float pan, float tilt, float nod) {
  servoTgt[0] = constrain(pan,  servoMin[0], servoMax[0]);
  servoTgt[1] = constrain(tilt, servoMin[1], servoMax[1]);
  servoTgt[2] = constrain(nod,  servoMin[2], servoMax[2]);
}

void setSpringParams(float stiffness, float damping) {
  springStiffness = stiffness;
  springDamping   = damping;
}

// =====================================================
//  MODES
// =====================================================
enum Mode { MANUAL, AUTO_IDLE, RECORDING, REPLAYING, GESTURE };
Mode currentMode = MANUAL;

// =====================================================
//  GESTURE SYSTEM
//  Based on ELEGNT expressive primitives:
//    ATTENTION   — orient toward / focus
//    INTENTION   — anticipatory lean before action
//    EMOTION     — character-expressing movement
//    ATTITUDE    — posture expressing disposition
//  Each gesture sets spring params + a keyframe sequence
// =====================================================
struct Keyframe {
  float pan, tilt, nod;
  unsigned long holdMs;
  float stiffness, damping;
};

enum GestureID {
  G_NONE,
  G_GREET,         // bow then rise — attention + greeting intention
  G_HAPPY_DANCE,   // bouncy oscillation — free flow, light weight
  G_CURIOUS,       // lean in, slight tilt, hold — direct space
  G_THINKING,      // gentle side sway — indirect space, sustained
  G_STARTLED,      // sharp retract then slow recover — sudden, bound
  G_NOD,           // agreement nod — direct, moderate
  G_SHAKE_NO,      // side-to-side — indirect, moderate
  G_DROOP,         // slow sink — sustained, heavy weight
  G_STRETCH,       // reach up, anticipatory — intention
  G_ATTENTION,     // snap orient toward center — direct, sudden
};

struct GestureSequence {
  GestureID   id;
  Keyframe    frames[8];
  int         frameCount;
};

GestureSequence gestures[] = {

  // GREET: bow forward (intention), pause, rise with energy (attention)
  { G_GREET, {
    { 90, 110, 75,  300, 12.0f, 3.0f },  // bow down fast
    { 90, 110, 75,  400,  6.0f, 2.5f },  // hold at bow
    { 90,  75, 95,  250, 14.0f, 3.5f },  // rise with energy
    { 90,  80, 92,  300,  8.0f, 4.0f },  // settle
    { 90,  90, 90,  500,  6.0f, 5.0f },  // return neutral
  }, 5 },

  // HAPPY_DANCE: free-flow bouncy oscillation, low damping
  { G_HAPPY_DANCE, {
    { 90,  80, 100, 200, 12.0f, 1.5f },
    { 90, 100,  80, 200, 12.0f, 1.5f },
    { 95,  80, 100, 200, 12.0f, 1.5f },
    { 85, 100,  80, 200, 12.0f, 1.5f },
    { 90,  80, 100, 200, 12.0f, 1.5f },
    { 90, 100,  80, 200, 12.0f, 1.5f },
    { 90,  90,  90, 400,  7.0f, 5.0f },  // settle
  }, 7 },

  // CURIOUS: slow lean toward, slight head tilt — sustained, direct
  { G_CURIOUS, {
    { 90, 100,  80,  600,  4.0f, 3.5f },  // lean in slowly
    { 93, 102,  78,  800,  3.0f, 3.0f },  // slight tilt, hold
    { 90,  90,  90,  700,  5.0f, 5.0f },  // withdraw back
  }, 3 },

  // THINKING: gentle lateral sway — indirect space, sustained
  { G_THINKING, {
    {100,  88, 88,  500,  3.5f, 3.0f },
    { 80,  88, 88,  500,  3.5f, 3.0f },
    {100,  88, 88,  500,  3.5f, 3.0f },
    { 80,  88, 88,  500,  3.5f, 3.0f },
    { 90,  90, 90,  600,  5.0f, 5.0f },
  }, 5 },

  // STARTLED: sharp sudden retract (bound flow), then slow recovery
  { G_STARTLED, {
    { 90,  60,  60,   80, 30.0f, 2.0f },  // sudden snap back
    { 90,  60,  60,  300,  5.0f, 5.0f },  // hold (frozen, bound)
    { 90,  75,  75,  400,  6.0f, 4.0f },  // cautious recovery
    { 90,  90,  90,  600,  5.0f, 5.5f },  // return neutral
  }, 4 },

  // NOD: agreement — direct, moderate
  { G_NOD, {
    { 90,  90, 110,  200, 14.0f, 3.5f },
    { 90,  90,  75,  200, 14.0f, 3.5f },
    { 90,  90, 110,  200, 12.0f, 3.5f },
    { 90,  90,  90,  300,  7.0f, 5.0f },
  }, 4 },

  // SHAKE_NO: side-to-side — indirect
  { G_SHAKE_NO, {
    { 75,  90, 90,  200, 14.0f, 3.0f },
    {105,  90, 90,  200, 14.0f, 3.0f },
    { 75,  90, 90,  200, 14.0f, 3.0f },
    {105,  90, 90,  200, 14.0f, 3.0f },
    { 90,  90, 90,  300,  7.0f, 5.0f },
  }, 5 },

  // DROOP: slow heavy sink — sustained, strong weight
  { G_DROOP, {
    { 90, 105,  75, 1200,  2.5f, 4.0f },  // slow heavy droop
    { 90, 110,  70,  800,  2.0f, 4.5f },  // sink further
    { 90,  90,  90, 1500,  3.0f, 5.0f },  // slow rise back
  }, 3 },

  // STRETCH: upward reach, anticipatory — intention
  { G_STRETCH, {
    { 90,  70,  95,  400,  5.0f, 3.5f },  // rise up
    { 90,  65, 100,  500,  4.0f, 3.0f },  // reach higher
    { 90,  65, 100,  300,  4.0f, 3.0f },  // hold
    { 90,  90,  90,  700,  6.0f, 5.0f },  // return
  }, 4 },

  // ATTENTION: snap to center, alert — direct, sudden
  { G_ATTENTION, {
    { 90,  90,  90,  100, 25.0f, 3.0f },  // snap to center
    { 90,  82,  95,  300, 10.0f, 3.5f },  // slight upward alert
    { 90,  90,  90,  400,  7.0f, 5.0f },  // settle
  }, 3 },
};
int gestureCount = 9;

// Active gesture state
GestureID  activeGesture   = G_NONE;
int        gestureFrame     = 0;
unsigned long gestureFrameStart = 0;
Mode       modeBeforeGesture = MANUAL;

// =====================================================
//  RECORD / REPLAY (30fps = ~33ms per frame)
// =====================================================
#define MAX_FRAMES  900   // 30s at 30fps
#define FRAME_MS     33
float  recordedFrames[MAX_FRAMES][3];
int    recordingLength = 0;
int    replayIndex     = 0;
unsigned long lastFrameTime = 0;

// =====================================================
//  EXPRESSIONS
// =====================================================
enum Expression {
  EXPR_NEUTRAL, EXPR_HAPPY, EXPR_CURIOUS,
  EXPR_SLEEPY,  EXPR_ALERT, EXPR_SURPRISED, EXPR_THINKING
};
Expression currentExpression = EXPR_NEUTRAL;
unsigned long lastBlinkTime = 0;
unsigned long nextBlink     = 4000;
bool blinking = false;

// =====================================================
//  WEB SERVER
// =====================================================
WebServer server(80);

// =====================================================
//  TIMING
// =====================================================
unsigned long lastLoop = 0;

// =====================================================
//  SETUP
// =====================================================
void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n=== LeLamp ESP32 ELEGNT Edition ===");

  for (int i = 0; i < 3; i++) {
    servos[i].attach(servoPins[i]);
    servos[i].write(90);
  }
  delay(500);

  displayOk = display.begin(SSD1306_SWITCHCAPVCC, SCREEN_ADDR);
  if (!displayOk) Serial.println("WARNING: SSD1306 not found");
  else {
    display.clearDisplay();
    showText("LeLamp", "ELEGNT");
  }

  // Ultrasonic
  pinMode(ULTRASONIC_TRIG, OUTPUT);
  pinMode(ULTRASONIC_ECHO, INPUT);
  digitalWrite(ULTRASONIC_TRIG, LOW);
  Serial.println("Ultrasonic ready");

  // IMU — tap detection
  if (imu.begin_I2C()) {
    imuOk = true;
    // Configure single-tap detection on LSM6DSO
    imu.enableWakeup(true, 1, 1);       // enable activity interrupts
    // Route single-tap interrupt to INT1
    imu.setInt1Drdy(true);
    Serial.println("IMU ready — tap detection active");
  } else {
    Serial.println("WARNING: LSM6DSO IMU not found");
  }
  pinMode(IMU_INT1_PIN, INPUT);

  pinMode(JOYSTICK_BTN, INPUT_PULLUP);

  connectWiFi();
  setupWebServer();
  server.begin();

  playStartupSound();
  drawExpression(EXPR_HAPPY);
  delay(800);
  playGesture(G_GREET);

  lastLoop = millis();
  Serial.println("Ready.");
}

// =====================================================
//  LOOP
// =====================================================
void loop() {
  server.handleClient();

  unsigned long now = millis();
  float dt = (now - lastLoop) / 1000.0f;
  if (dt > 0.1f) dt = 0.1f; // cap delta time
  lastLoop = now;

  // Update spring physics every loop
  updateSprings(dt);

  // Gesture sequencer
  handleGestureSequencer(now);

  // Mode logic (only when not in a gesture)
  if (activeGesture == G_NONE) {
    switch (currentMode) {
      case MANUAL:
        handleJoystick();
        break;
      case AUTO_IDLE:
        handleIdleAnimation(now);
        break;
      case RECORDING:
        handleJoystick();
        if (now - lastFrameTime >= FRAME_MS && recordingLength < MAX_FRAMES) {
          for (int i = 0; i < 3; i++) recordedFrames[recordingLength][i] = servoPos[i];
          recordingLength++;
          lastFrameTime = now;
        }
        break;
      case REPLAYING:
        if (now - lastFrameTime >= FRAME_MS) {
          if (replayIndex < recordingLength) {
            for (int i = 0; i < 3; i++) servoTgt[i] = recordedFrames[replayIndex][i];
            replayIndex++;
          } else {
            replayIndex = 0;
          }
          lastFrameTime = now;
        }
        break;
      case GESTURE:
        break;
    }
  }

  // Sensors
  handleProximity(now);
  handleTapDetection(now);

  // Blink
  handleBlink(now);

  // Joystick button — cycle modes
  static bool lastBtn = HIGH;
  bool btn = digitalRead(JOYSTICK_BTN);
  if (lastBtn == HIGH && btn == LOW) {
    delay(40);
    cycleMode();
  }
  lastBtn = btn;
}

// =====================================================
//  GESTURE SEQUENCER
// =====================================================
void playGesture(GestureID id) {
  activeGesture       = id;
  gestureFrame        = 0;
  gestureFrameStart   = millis();
  modeBeforeGesture   = currentMode;
  currentMode         = GESTURE;

  // Apply first keyframe immediately
  applyGestureFrame(id, 0);
}

void applyGestureFrame(GestureID id, int frameIdx) {
  // Find the gesture
  for (int g = 0; g < gestureCount; g++) {
    if (gestures[g].id == id) {
      Keyframe& kf = gestures[g].frames[frameIdx];
      setSpringParams(kf.stiffness, kf.damping);
      setTarget(kf.pan, kf.tilt, kf.nod);
      return;
    }
  }
}

int getGestureFrameCount(GestureID id) {
  for (int g = 0; g < gestureCount; g++) {
    if (gestures[g].id == id) return gestures[g].frameCount;
  }
  return 0;
}

unsigned long getGestureFrameHold(GestureID id, int frameIdx) {
  for (int g = 0; g < gestureCount; g++) {
    if (gestures[g].id == id) return gestures[g].frames[frameIdx].holdMs;
  }
  return 500;
}

void handleGestureSequencer(unsigned long now) {
  if (activeGesture == G_NONE) return;

  unsigned long elapsed = now - gestureFrameStart;
  unsigned long holdMs  = getGestureFrameHold(activeGesture, gestureFrame);

  if (elapsed >= holdMs) {
    gestureFrame++;
    if (gestureFrame >= getGestureFrameCount(activeGesture)) {
      // Gesture complete
      activeGesture = G_NONE;
      currentMode   = modeBeforeGesture;
      setSpringParams(8.0f, 4.5f);
      setTarget(90, 90, 90);
    } else {
      applyGestureFrame(activeGesture, gestureFrame);
      gestureFrameStart = now;
    }
  }
}

// =====================================================
//  JOYSTICK
// =====================================================
void handleJoystick() {
  int jx = analogRead(JOYSTICK_X);
  int jy = analogRead(JOYSTICK_Y);
  int center = 2048, dz = 400;

  if (abs(jx - center) > dz) {
    float delta = map(jx, 0, 4095, -3, 3);
    servoTgt[0] = constrain(servoTgt[0] + delta, servoMin[0], servoMax[0]);
  }
  if (abs(jy - center) > dz) {
    float delta = map(jy, 0, 4095, 3, -3);
    servoTgt[1] = constrain(servoTgt[1] + delta, servoMin[1], servoMax[1]);
  }
}

// =====================================================
//  PROXIMITY SENSING
//  HC-SR04: sends 10µs pulse, measures echo time → distance
//  Lamp reacts to approaching humans like the real LeLamp does
//  with its camera — but using ultrasonic range instead.
// =====================================================
float readDistanceCm() {
  digitalWrite(ULTRASONIC_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(ULTRASONIC_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(ULTRASONIC_TRIG, LOW);

  long duration = pulseIn(ULTRASONIC_ECHO, HIGH, 25000); // 25ms timeout
  if (duration == 0) return 999; // no echo = nothing in range
  return duration * 0.0343f / 2.0f;
}

void handleProximity(unsigned long now) {
  if (now - lastProxCheck < PROX_INTERVAL_MS) return;
  lastProxCheck = now;

  float dist = readDistanceCm();
  currentDistanceCm = dist;

  // Only react if not already mid-gesture and cooldown passed
  bool canReact = (activeGesture == G_NONE) &&
                  (now - lastProxGesture > PROX_GESTURE_COOLDOWN_MS);

  if (dist < NEAR_CM) {
    // Someone is very close
    if (proximityState < 2 && canReact) {
      proximityState = 2;
      lastProxGesture = now;
      Serial.printf("Proximity: CLOSE (%.1fcm) — greeting\n", dist);
      drawExpression(EXPR_HAPPY);
      playTone(523, 60);
      playGesture(G_GREET);
    }
  } else if (dist < FAR_CM) {
    // Someone entered detection zone
    if (proximityState == 0 && canReact) {
      proximityState = 1;
      lastProxGesture = now;
      Serial.printf("Proximity: NOTICED (%.1fcm) — attention\n", dist);
      drawExpression(EXPR_CURIOUS);
      playGesture(G_ATTENTION);
    }
  } else {
    // Nobody nearby — reset
    if (proximityState > 0) {
      proximityState = 0;
      Serial.println("Proximity: CLEAR");
      drawExpression(EXPR_NEUTRAL);
    }
  }
}

// =====================================================
//  TAP DETECTION (IMU LSM6DSO)
//  Single tap on the desk → STARTLED (sudden, bound flow)
//  Double tap on the desk → HAPPY_DANCE (free, light flow)
//  This maps directly to ELEGNT "sudden" vs "free" qualities
// =====================================================
void handleTapDetection(unsigned long now) {
  if (!imuOk) return;

  // Check INT1 pin — goes HIGH when tap interrupt fires
  static bool lastInt = LOW;
  static unsigned long firstTapTime = 0;
  static int tapCount = 0;

  bool intNow = digitalRead(IMU_INT1_PIN);

  if (intNow == HIGH && lastInt == LOW) {
    // Rising edge — tap detected
    tapCount++;
    if (tapCount == 1) {
      firstTapTime = now;
    }
  }
  lastInt = intNow;

  // Evaluate after 400ms window
  if (tapCount > 0 && (now - firstTapTime > 400)) {
    if (activeGesture == G_NONE) {
      if (tapCount >= 2) {
        Serial.println("Double tap — HAPPY_DANCE");
        drawExpression(EXPR_HAPPY);
        playGesture(G_HAPPY_DANCE);
        playGestureSound(G_HAPPY_DANCE);
      } else {
        Serial.println("Single tap — STARTLED");
        drawExpression(EXPR_ALERT);
        playGesture(G_STARTLED);
        playGestureSound(G_STARTLED);
      }
    }
    tapCount = 0;
    firstTapTime = 0;
  }
}

// =====================================================
//  IDLE ANIMATION
//  Gentle ambient motion — "the lamp is alive but resting"
//  Uses low stiffness for slow, organic movement
// =====================================================
void handleIdleAnimation(unsigned long now) {
  static unsigned long lastMove = 0;
  static int phase = 0;
  if (now - lastMove < 3000) return;
  lastMove = now;

  const float seq[][3] = {
    { 90,  90,  90 },
    { 98,  85,  94 },
    { 82,  92,  86 },
    { 90,  82,  93 },
    { 94,  88,  97 },
    { 86,  86,  87 },
  };
  int seqLen = 6;

  setSpringParams(3.0f, 3.5f); // slow, sustained
  setTarget(seq[phase % seqLen][0], seq[phase % seqLen][1], seq[phase % seqLen][2]);
  phase++;

  // Occasionally express
  if (phase % 3 == 0) {
    Expression idleExprs[] = { EXPR_NEUTRAL, EXPR_CURIOUS, EXPR_SLEEPY, EXPR_THINKING };
    drawExpression(idleExprs[(phase / 3) % 4]);
  }
}

// =====================================================
//  MODE CYCLING
// =====================================================
void cycleMode() {
  switch (currentMode) {
    case MANUAL:
      currentMode = AUTO_IDLE;
      showText("Mode", "IDLE"); playTone(440, 100);
      break;
    case AUTO_IDLE:
      currentMode = RECORDING; recordingLength = 0;
      showText("Mode", "RECORD"); playTone(880, 200);
      drawExpression(EXPR_ALERT);
      break;
    case RECORDING:
      currentMode = REPLAYING; replayIndex = 0;
      showText("Mode", "REPLAY"); playTone(660, 100);
      break;
    case REPLAYING:
      currentMode = MANUAL;
      showText("Mode", "MANUAL"); playTone(330, 100);
      break;
    default:
      break;
  }
  delay(900);
  drawExpression(currentExpression);
}

// =====================================================
//  SOUND
// =====================================================
void playTone(int freq, int duration) {
  tone(SPEAKER_PIN, freq, duration);
}

void playStartupSound() {
  int notes[] = { 262, 330, 392, 523 };
  for (int i = 0; i < 4; i++) { tone(SPEAKER_PIN, notes[i], 80); delay(100); }
}

void playGestureSound(GestureID id) {
  switch (id) {
    case G_GREET:       tone(SPEAKER_PIN, 523, 80); delay(100); tone(SPEAKER_PIN, 659, 100); break;
    case G_HAPPY_DANCE: for(int i=0;i<3;i++){tone(SPEAKER_PIN,440+i*110,60);delay(80);} break;
    case G_STARTLED:    tone(SPEAKER_PIN, 880, 40); break;
    case G_NOD:         tone(SPEAKER_PIN, 494, 60); break;
    case G_SHAKE_NO:    tone(SPEAKER_PIN, 330, 60); break;
    default: break;
  }
}

// =====================================================
//  DISPLAY EXPRESSIONS
//  Each expression also sets matching spring personality
//  so the body language matches the face
// =====================================================
void drawExpression(Expression expr) {
  if (!displayOk) return;
  display.clearDisplay();
  currentExpression = expr;

  switch (expr) {
    case EXPR_NEUTRAL:
      display.fillRoundRect(20, 20, 36, 24, 8, SSD1306_WHITE);
      display.fillRoundRect(72, 20, 36, 24, 8, SSD1306_WHITE);
      display.fillCircle(35, 32, 7, SSD1306_BLACK);
      display.fillCircle(87, 32, 7, SSD1306_BLACK);
      break;

    case EXPR_HAPPY:
      // Happy squinting arc eyes — free flow
      for (int x = 0; x < 36; x++) {
        int y = 30 - (int)(10.0 * sin(x * M_PI / 36.0));
        display.drawPixel(20+x, y,   SSD1306_WHITE);
        display.drawPixel(20+x, y+1, SSD1306_WHITE);
        display.drawPixel(72+x, y,   SSD1306_WHITE);
        display.drawPixel(72+x, y+1, SSD1306_WHITE);
      }
      display.drawFastHLine(20, 30, 36, SSD1306_WHITE);
      display.drawFastHLine(72, 30, 36, SSD1306_WHITE);
      // Smile
      for (int x = 0; x < 24; x++) {
        int y = 50 + (int)(5.0 * sin(x * M_PI / 24.0));
        display.drawPixel(52+x, y, SSD1306_WHITE);
      }
      break;

    case EXPR_CURIOUS:
      // One eye wide (right), one normal — asymmetry = curiosity
      display.fillRoundRect(20, 22, 36, 20, 6, SSD1306_WHITE);
      display.fillCircle(34, 32, 6, SSD1306_BLACK);
      display.fillCircle(34, 32, 2, SSD1306_WHITE); // glint
      display.fillRoundRect(72, 14, 36, 32, 10, SSD1306_WHITE);
      display.fillCircle(88, 30, 9, SSD1306_BLACK);
      display.fillCircle(88, 28, 3, SSD1306_WHITE); // glint
      break;

    case EXPR_SLEEPY:
      // Half-closed heavy eyes — sustained, strong weight
      display.fillRoundRect(20, 30, 36, 16, 6, SSD1306_WHITE);
      display.fillRoundRect(72, 30, 36, 16, 6, SSD1306_WHITE);
      // Eyelid top flatten
      display.fillRect(20, 29, 36, 6, SSD1306_BLACK);
      display.fillRect(72, 29, 36, 6, SSD1306_BLACK);
      // ZZZ
      display.setTextSize(1); display.setCursor(105, 10);
      display.print("z"); display.setCursor(110, 4); display.print("z");
      break;

    case EXPR_ALERT:
      // Wide open, pupils contracted — sudden, direct
      display.fillCircle(38, 32, 18, SSD1306_WHITE);
      display.fillCircle(90, 32, 18, SSD1306_WHITE);
      display.fillCircle(38, 32, 7,  SSD1306_BLACK);
      display.fillCircle(90, 32, 7,  SSD1306_BLACK);
      display.fillCircle(36, 30, 2,  SSD1306_WHITE); // glints
      display.fillCircle(88, 30, 2,  SSD1306_WHITE);
      break;

    case EXPR_SURPRISED:
      // Round O-eyes, small pupils
      display.drawCircle(38, 32, 16, SSD1306_WHITE);
      display.drawCircle(38, 32, 15, SSD1306_WHITE);
      display.drawCircle(90, 32, 16, SSD1306_WHITE);
      display.drawCircle(90, 32, 15, SSD1306_WHITE);
      display.fillCircle(38, 32, 4,  SSD1306_WHITE);
      display.fillCircle(90, 32, 4,  SSD1306_WHITE);
      // O-mouth
      display.drawCircle(64, 55, 5, SSD1306_WHITE);
      break;

    case EXPR_THINKING:
      // Neutral eyes, one slightly raised brow — indirect space
      display.fillRoundRect(20, 22, 36, 20, 6, SSD1306_WHITE);
      display.fillCircle(34, 32, 6, SSD1306_BLACK);
      display.fillRoundRect(72, 26, 36, 20, 6, SSD1306_WHITE); // raised
      display.fillCircle(88, 36, 6, SSD1306_BLACK);
      // Thought dots
      display.fillCircle(100, 10, 2, SSD1306_WHITE);
      display.fillCircle(107,  6, 3, SSD1306_WHITE);
      display.fillCircle(116,  3, 4, SSD1306_WHITE);
      break;
  }

  display.display();
}

void handleBlink(unsigned long now) {
  if (!displayOk) return;
  if (now - lastBlinkTime < nextBlink) return;
  if (!blinking) {
    display.clearDisplay();
    display.fillRoundRect(20, 32, 36, 5, 3, SSD1306_WHITE);
    display.fillRoundRect(72, 32, 36, 5, 3, SSD1306_WHITE);
    display.display();
    blinking = true;
    lastBlinkTime = now;
    nextBlink = 100;
  } else {
    drawExpression(currentExpression);
    blinking = false;
    lastBlinkTime = now;
    nextBlink = random(3500, 8000);
  }
}

void showText(const char* line1, const char* line2) {
  if (!displayOk) return;
  display.clearDisplay();
  display.setTextColor(SSD1306_WHITE);
  display.setTextSize(1); display.setCursor(0, 16); display.println(line1);
  display.setTextSize(2); display.setCursor(0, 30); display.println(line2);
  display.display();
}

// =====================================================
//  WIFI
// =====================================================
void connectWiFi() {
  showText("WiFi", "Connecting");
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries++ < 20) delay(500);
  if (WiFi.status() == WL_CONNECTED) {
    String ip = WiFi.localIP().toString();
    Serial.println("WiFi connected: http://" + ip);
    showText("Connected", ip.c_str());
    delay(2500);
  } else {
    Serial.println("WiFi failed — offline mode");
    showText("WiFi", "Offline");
    delay(1500);
  }
}

// =====================================================
//  WEB SERVER
// =====================================================
void setupWebServer() {
  server.on("/",           HTTP_GET,  handleRoot);
  server.on("/move",       HTTP_POST, handleMove);
  server.on("/gesture",    HTTP_POST, handleGestureReq);
  server.on("/expression", HTTP_POST, handleExpressionReq);
  server.on("/mode",       HTTP_POST, handleModeReq);
  server.on("/center",     HTTP_POST, handleCenter);
  server.on("/status",     HTTP_GET,  handleStatus);
}

void handleRoot() {
  server.send(200, "text/html", R"rawhtml(
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LeLamp</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#0d0d0d;color:#e8e8e8;padding:16px;max-width:500px;margin:0 auto;min-height:100vh}
h1{font-size:20px;font-weight:700;color:#fff;margin-bottom:2px;letter-spacing:-0.5px}
.sub{font-size:12px;color:#555;margin-bottom:18px}
.card{background:#161616;border:1px solid #2a2a2a;border-radius:16px;padding:18px;margin:10px 0}
.card-title{font-size:11px;color:#555;text-transform:uppercase;letter-spacing:1.2px;margin-bottom:14px;font-weight:600}
.row{display:flex;flex-wrap:wrap;gap:8px}
label{display:flex;justify-content:space-between;align-items:center;font-size:13px;color:#999;margin:8px 0 4px}
label b{color:#7ef8ff;font-weight:700;font-size:14px}
input[type=range]{width:100%;-webkit-appearance:none;height:4px;border-radius:2px;background:#2a2a2a;outline:none}
input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:18px;height:18px;border-radius:50%;background:#7ef8ff;cursor:pointer;box-shadow:0 0 8px rgba(126,248,255,0.4)}
btn,button{display:inline-flex;align-items:center;justify-content:center;background:#1e1e1e;color:#ccc;border:1px solid #2e2e2e;padding:9px 14px;border-radius:10px;cursor:pointer;font-size:13px;font-weight:500;transition:all .15s;gap:6px;font-family:inherit}
button:hover,button.active{background:#7ef8ff;color:#000;border-color:#7ef8ff;box-shadow:0 0 12px rgba(126,248,255,0.25)}
.gesture-btn{width:auto;flex:1;min-width:80px;flex-direction:column;gap:3px;padding:10px 8px;font-size:12px}
.gesture-btn .icon{font-size:22px}
.expr-btn{width:52px;height:52px;border-radius:50%;font-size:22px;padding:0;flex:none}
.status{background:#0a0a0a;border:1px solid #1e1e1e;border-radius:8px;padding:10px 14px;font-size:11px;color:#444;font-family:'SF Mono',monospace;margin-top:14px;line-height:1.6}
.status span{color:#666}
.mode-chip{display:inline-block;padding:3px 10px;border-radius:20px;font-size:11px;font-weight:600;border:1px solid #2a2a2a;margin-left:8px;vertical-align:middle}
.mode-chip.MANUAL{color:#aaa;border-color:#333}
.mode-chip.AUTO_IDLE{color:#7ef8ff;border-color:#7ef8ff30}
.mode-chip.RECORDING{color:#ff6b6b;border-color:#ff6b6b40;animation:pulse 1s infinite}
.mode-chip.REPLAYING{color:#7bff7b;border-color:#7bff7b40}
.mode-chip.GESTURE{color:#ffdd7b;border-color:#ffdd7b40}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.5}}
</style>
</head>
<body>
<h1>&#x1F4A1; LeLamp <span id="modeChip" class="mode-chip MANUAL">MANUAL</span></h1>
<p class="sub">ELEGNT · Expressive Robot Controller</p>

<div class="card">
  <div class="card-title">Mode</div>
  <div class="row">
    <button id="btn-MANUAL"    onclick="setMode('MANUAL')">Manual</button>
    <button id="btn-AUTO_IDLE" onclick="setMode('AUTO_IDLE')">&#x2728; Idle</button>
    <button id="btn-RECORDING" onclick="setMode('RECORDING')">&#x23FA; Record</button>
    <button id="btn-REPLAYING" onclick="setMode('REPLAYING')">&#x25B6; Replay</button>
  </div>
</div>

<div class="card">
  <div class="card-title">Servos</div>
  <label>Base Pan <b id="v0">90</b>&deg;</label>
  <input type="range" min="30"  max="150" value="90" id="s0" oninput="lbl(0);move()">
  <label>Body Tilt <b id="v1">90</b>&deg;</label>
  <input type="range" min="45"  max="135" value="90" id="s1" oninput="lbl(1);move()">
  <label>Head Nod  <b id="v2">90</b>&deg;</label>
  <input type="range" min="45"  max="135" value="90" id="s2" oninput="lbl(2);move()">
  <div class="row" style="margin-top:12px">
    <button onclick="center()">Center</button>
  </div>
</div>

<div class="card">
  <div class="card-title">Gestures — ELEGNT Expressive Primitives</div>
  <div class="row">
    <button class="gesture-btn" onclick="gesture('GREET')"><span class="icon">&#x1F44B;</span>Greet</button>
    <button class="gesture-btn" onclick="gesture('HAPPY_DANCE')"><span class="icon">&#x1F483;</span>Happy</button>
    <button class="gesture-btn" onclick="gesture('CURIOUS')"><span class="icon">&#x1F9D0;</span>Curious</button>
    <button class="gesture-btn" onclick="gesture('THINKING')"><span class="icon">&#x1F914;</span>Think</button>
    <button class="gesture-btn" onclick="gesture('STARTLED')"><span class="icon">&#x1F628;</span>Startle</button>
    <button class="gesture-btn" onclick="gesture('NOD')"><span class="icon">&#x2705;</span>Nod</button>
    <button class="gesture-btn" onclick="gesture('SHAKE_NO')"><span class="icon">&#x274C;</span>No</button>
    <button class="gesture-btn" onclick="gesture('DROOP')"><span class="icon">&#x1F614;</span>Droop</button>
    <button class="gesture-btn" onclick="gesture('STRETCH')"><span class="icon">&#x1F4A1;</span>Stretch</button>
    <button class="gesture-btn" onclick="gesture('ATTENTION')"><span class="icon">&#x1F440;</span>Alert</button>
  </div>
</div>

<div class="card">
  <div class="card-title">Expression</div>
  <div class="row">
    <button class="expr-btn" onclick="expr('NEUTRAL')"   title="Neutral">&#x1F610;</button>
    <button class="expr-btn" onclick="expr('HAPPY')"     title="Happy">&#x1F604;</button>
    <button class="expr-btn" onclick="expr('CURIOUS')"   title="Curious">&#x1F9D0;</button>
    <button class="expr-btn" onclick="expr('SLEEPY')"    title="Sleepy">&#x1F634;</button>
    <button class="expr-btn" onclick="expr('ALERT')"     title="Alert">&#x1F62E;</button>
    <button class="expr-btn" onclick="expr('SURPRISED')" title="Surprised">&#x1F632;</button>
    <button class="expr-btn" onclick="expr('THINKING')"  title="Thinking">&#x1F914;</button>
  </div>
</div>

<div class="status" id="st">Connecting...</div>

<script>
const SI=['s0','s1','s2'],VI=['v0','v1','v2'];
function lbl(i){document.getElementById(VI[i]).textContent=document.getElementById(SI[i]).value}
function post(u,d){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)}).catch(()=>{})}
function move(){post('/move',{pan:+document.getElementById('s0').value,tilt:+document.getElementById('s1').value,nod:+document.getElementById('s2').value})}
function center(){SI.forEach((s,i)=>{document.getElementById(s).value=90;document.getElementById(VI[i]).textContent=90});fetch('/center',{method:'POST'}).catch(()=>{})}
function gesture(g){post('/gesture',{gesture:g})}
function expr(e){post('/expression',{expression:e})}
function setMode(m){
  post('/mode',{mode:m}).then(()=>{
    document.querySelectorAll('[id^=btn-]').forEach(b=>b.classList.remove('active'));
    const b=document.getElementById('btn-'+m);if(b)b.classList.add('active');
  });
}
setInterval(()=>{
  fetch('/status').then(r=>r.json()).then(d=>{
    SI.forEach((s,i)=>{const sl=document.getElementById(s);if(Math.abs(sl.value-[d.pan,d.tilt,d.nod][i])>2){sl.value=[d.pan,d.tilt,d.nod][i];document.getElementById(VI[i]).textContent=[d.pan,d.tilt,d.nod][i]}});
    const chip=document.getElementById('modeChip');chip.textContent=d.mode;chip.className='mode-chip '+d.mode;
    document.querySelectorAll('[id^=btn-]').forEach(b=>b.classList.remove('active'));
    const b=document.getElementById('btn-'+d.mode);if(b)b.classList.add('active');
    const proxLabel=['clear','noticed','close'][d.proxState]||'?';
    const distStr=d.dist>500?'—':d.dist.toFixed(1)+'cm';
    document.getElementById('st').innerHTML=`<span>Pan</span> ${d.pan}&deg; &nbsp;<span>Tilt</span> ${d.tilt}&deg; &nbsp;<span>Nod</span> ${d.nod}&deg; &nbsp;&nbsp;<span>Dist</span> ${distStr} <span>(${proxLabel})</span> &nbsp;&nbsp;<span>Frames</span> ${d.frames} &nbsp;&nbsp;<span>IP</span> ${d.ip}`;
  }).catch(()=>{document.getElementById('st').textContent='Connection lost'});
},700);
</script>
</body>
</html>
)rawhtml");
}

void handleMove() {
  if (!server.hasArg("plain")) { server.send(400); return; }
  StaticJsonDocument<128> doc;
  if (deserializeJson(doc, server.arg("plain"))) { server.send(400); return; }
  setSpringParams(10.0f, 5.0f);
  if (doc.containsKey("pan"))  servoTgt[0] = constrain((float)doc["pan"], servoMin[0], servoMax[0]);
  if (doc.containsKey("tilt")) servoTgt[1] = constrain((float)doc["tilt"], servoMin[1], servoMax[1]);
  if (doc.containsKey("nod"))  servoTgt[2] = constrain((float)doc["nod"], servoMin[2], servoMax[2]);
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleGestureReq() {
  if (!server.hasArg("plain")) { server.send(400); return; }
  StaticJsonDocument<64> doc;
  if (deserializeJson(doc, server.arg("plain"))) { server.send(400); return; }
  String g = doc["gesture"] | "";
  GestureID id = G_NONE;
  if      (g=="GREET")       { id=G_GREET;       drawExpression(EXPR_HAPPY);    }
  else if (g=="HAPPY_DANCE") { id=G_HAPPY_DANCE;  drawExpression(EXPR_HAPPY);    }
  else if (g=="CURIOUS")     { id=G_CURIOUS;      drawExpression(EXPR_CURIOUS);  }
  else if (g=="THINKING")    { id=G_THINKING;     drawExpression(EXPR_THINKING); }
  else if (g=="STARTLED")    { id=G_STARTLED;     drawExpression(EXPR_ALERT);    }
  else if (g=="NOD")         { id=G_NOD;          drawExpression(EXPR_HAPPY);    }
  else if (g=="SHAKE_NO")    { id=G_SHAKE_NO;     drawExpression(EXPR_NEUTRAL);  }
  else if (g=="DROOP")       { id=G_DROOP;        drawExpression(EXPR_SLEEPY);   }
  else if (g=="STRETCH")     { id=G_STRETCH;      drawExpression(EXPR_CURIOUS);  }
  else if (g=="ATTENTION")   { id=G_ATTENTION;    drawExpression(EXPR_ALERT);    }
  if (id != G_NONE) { playGestureSound(id); playGesture(id); }
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleExpressionReq() {
  if (!server.hasArg("plain")) { server.send(400); return; }
  StaticJsonDocument<64> doc;
  if (deserializeJson(doc, server.arg("plain"))) { server.send(400); return; }
  String e = doc["expression"] | "NEUTRAL";
  if      (e=="HAPPY")     drawExpression(EXPR_HAPPY);
  else if (e=="CURIOUS")   drawExpression(EXPR_CURIOUS);
  else if (e=="SLEEPY")    drawExpression(EXPR_SLEEPY);
  else if (e=="ALERT")     drawExpression(EXPR_ALERT);
  else if (e=="SURPRISED") drawExpression(EXPR_SURPRISED);
  else if (e=="THINKING")  drawExpression(EXPR_THINKING);
  else                     drawExpression(EXPR_NEUTRAL);
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleModeReq() {
  if (!server.hasArg("plain")) { server.send(400); return; }
  StaticJsonDocument<64> doc;
  if (deserializeJson(doc, server.arg("plain"))) { server.send(400); return; }
  String m = doc["mode"] | "MANUAL";
  if      (m=="AUTO_IDLE") currentMode = AUTO_IDLE;
  else if (m=="RECORDING") { currentMode = RECORDING; recordingLength = 0; drawExpression(EXPR_ALERT); }
  else if (m=="REPLAYING") { currentMode = REPLAYING; replayIndex = 0; }
  else                     { currentMode = MANUAL; setSpringParams(8.0f, 4.5f); }
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleCenter() {
  setSpringParams(8.0f, 4.5f);
  setTarget(90, 90, 90);
  server.send(200, "application/json", "{\"ok\":true}");
}

void handleStatus() {
  const char* modeStr = "MANUAL";
  if      (currentMode == AUTO_IDLE) modeStr = "AUTO_IDLE";
  else if (currentMode == RECORDING) modeStr = "RECORDING";
  else if (currentMode == REPLAYING) modeStr = "REPLAYING";
  else if (currentMode == GESTURE)   modeStr = "GESTURE";

  char ipBuf[20] = "offline";
  if (WiFi.status() == WL_CONNECTED) WiFi.localIP().toString().toCharArray(ipBuf, 20);

  char buf[256];
  snprintf(buf, sizeof(buf),
    "{\"pan\":%d,\"tilt\":%d,\"nod\":%d,\"mode\":\"%s\",\"frames\":%d,\"ip\":\"%s\",\"dist\":%.1f,\"proxState\":%d}",
    (int)servoPos[0], (int)servoPos[1], (int)servoPos[2],
    modeStr, recordingLength, ipBuf, currentDistanceCm, proximityState);
  server.send(200, "application/json", buf);
}
