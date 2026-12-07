// SPARKY hardware self-test: every part in turn, repeating, with plain-words results on the serial port
// (115200 baud). Pins and set-up as firmware/sparky (config.h, faces.cpp, voice.cpp, mic.cpp).
//
//   1. SCREEN   all dots on, then each of the 4 matrix modules in turn (left to right)
//   2. LED      the chest accent LED blinks 3 times
//   3. SPEAKER  three rising beeps
//   4. BUTTON   press it any time: each press is reported, and counted for the summary
//   5. MIC      4 s of levels from the INMP441 (SD on GPIO 35): talk, then be quiet
//
//   arduino-cli compile --fqbn esp32:esp32:esp32:PartitionScheme=no_ota firmware/tools/self_test
//   arduino-cli upload  --fqbn esp32:esp32:esp32:PartitionScheme=no_ota -p COM3 firmware/tools/self_test
// Touches no flash storage, so Sparky's voice lines are kept. Flash firmware/sparky again afterwards.
#include <MD_MAX72xx.h>
#include <driver/i2s.h>
#include <math.h>

constexpr int PIN_AMP_BCLK = 27, PIN_AMP_LRC = 26, PIN_AMP_DIN = 22, PIN_AMP_SD = 21;
constexpr int PIN_MATRIX_CS = 5, MATRIX_DEVICES = 4;
constexpr int PIN_BUTTON = 14, PIN_LED = 4;            // LED wired 3V3 -> 47R -> LED -> GPIO 4: LOW = on
constexpr int PIN_MIC_SCK = 32, PIN_MIC_WS = 25, PIN_MIC_SD = 35;
constexpr int MIC_SHIFT = 14;

static MD_MAX72XX mx(MD_MAX72XX::FC16_HW, PIN_MATRIX_CS, MATRIX_DEVICES);
static volatile uint32_t presses = 0;
static volatile uint32_t lastPress = 0;

void IRAM_ATTR onButton() {
  uint32_t now = millis();
  if (now - lastPress > 150) presses++;               // ignore contact bounce
  lastPress = now;
}

void showAll(bool on) {
  for (int c = 0; c < MATRIX_DEVICES * 8; c++) mx.setColumn(c, on ? 0xFF : 0x00);
}

void beep(float hz, int ms) {
  static int16_t buf[512];                              // 256 stereo frames
  const int frames = 16000 * ms / 1000;
  for (int done = 0; done < frames; done += 256) {
    for (int i = 0; i < 256; i++) {
      int16_t v = (int16_t)(5000 * sinf(2 * M_PI * hz * (done + i) / 16000.0f));
      buf[2 * i] = buf[2 * i + 1] = v;
    }
    size_t w;
    i2s_write(I2S_NUM_1, buf, sizeof(buf), &w, portMAX_DELAY);
  }
}

void setup() {
  Serial.begin(115200);
  delay(300);
  pinMode(PIN_AMP_SD, OUTPUT);
  digitalWrite(PIN_AMP_SD, LOW);                       // amp off unless beeping (else it screeches)
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, HIGH);
  pinMode(PIN_BUTTON, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_BUTTON), onButton, FALLING);

  mx.begin();
  mx.control(MD_MAX72XX::INTENSITY, 2);
  mx.clear();

  i2s_config_t tx = {};                                 // speaker: I2S port 1, as voice.cpp
  tx.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  tx.sample_rate = 16000;
  tx.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  tx.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  tx.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  tx.dma_desc_num = 8;
  tx.dma_frame_num = 256;
  tx.tx_desc_auto_clear = true;
  i2s_pin_config_t tp = {};
  tp.mck_io_num = I2S_PIN_NO_CHANGE;
  tp.bck_io_num = PIN_AMP_BCLK;
  tp.ws_io_num = PIN_AMP_LRC;
  tp.data_out_num = PIN_AMP_DIN;
  tp.data_in_num = I2S_PIN_NO_CHANGE;
  i2s_driver_install(I2S_NUM_1, &tx, 0, nullptr);
  i2s_set_pin(I2S_NUM_1, &tp);

  i2s_config_t rx = {};                                 // microphone: I2S port 0, as mic.cpp
  rx.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  rx.sample_rate = 16000;
  rx.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  rx.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  rx.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  rx.dma_desc_num = 8;
  rx.dma_frame_num = 256;
  i2s_pin_config_t rp = {};
  rp.mck_io_num = I2S_PIN_NO_CHANGE;
  rp.bck_io_num = PIN_MIC_SCK;
  rp.ws_io_num = PIN_MIC_WS;
  rp.data_out_num = I2S_PIN_NO_CHANGE;
  rp.data_in_num = PIN_MIC_SD;
  i2s_driver_install(I2S_NUM_0, &rx, 0, nullptr);
  i2s_set_pin(I2S_NUM_0, &rp);

  Serial.println("[self-test] started. Watch the face and chest light, listen for beeps, press the button.");
}

void loop() {
  static uint32_t cycle = 0, lastSeen = 0;
  cycle++;
  Serial.printf("\n===== cycle %lu =====\n", (unsigned long)cycle);

  // 1. screen
  Serial.println("[screen] ALL dots on for 2 s: every dot of all 4 panels should light");
  showAll(true);
  delay(2000);
  showAll(false);
  for (int d = 0; d < MATRIX_DEVICES; d++) {
    Serial.printf("[screen] panel %d of 4 on\n", d + 1);
    for (int c = 0; c < 8; c++) mx.setColumn(d * 8 + c, 0xFF);
    delay(700);
    for (int c = 0; c < 8; c++) mx.setColumn(d * 8 + c, 0x00);
  }

  // 2. accent LED
  Serial.println("[led] chest light blinks 3 times");
  for (int i = 0; i < 3; i++) {
    digitalWrite(PIN_LED, LOW);
    delay(300);
    digitalWrite(PIN_LED, HIGH);
    delay(300);
  }

  // 3. speaker
  Serial.println("[speaker] three rising beeps");
  digitalWrite(PIN_AMP_SD, HIGH);
  delay(20);
  beep(523, 250); beep(659, 250); beep(784, 350);
  beep(0, 100);                                         // a little silence so the end is clean
  digitalWrite(PIN_AMP_SD, LOW);

  // 4. button (counted all the time by the interrupt)
  if (presses != lastSeen) {
    Serial.printf("[button] OK: %lu press(es) seen since the last cycle\n", (unsigned long)(presses - lastSeen));
    lastSeen = presses;
  } else {
    Serial.println("[button] no presses seen this cycle (press it now to test)");
  }
  Serial.printf("[button] right now: %s\n", digitalRead(PIN_BUTTON) == LOW ? "HELD" : "released");

  // 5. microphone
  Serial.println("[mic] 4 s: talk, then be quiet");
  static int32_t frames[512];
  uint32_t okBlocks = 0, zeroBlocks = 0, onesBlocks = 0, total = 0;
  int32_t loudest = 0, quietest = INT32_MAX;
  i2s_zero_dma_buffer(I2S_NUM_0);
  uint32_t start = millis();
  while (millis() - start < 4000) {
    uint32_t sliceStart = millis();
    int32_t peak[2] = {0, 0};
    uint32_t nz[2] = {0, 0}, ones[2] = {0, 0}, n = 0;
    while (millis() - sliceStart < 500) {
      size_t got;
      i2s_read(I2S_NUM_0, frames, sizeof(frames), &got, portMAX_DELAY);
      for (size_t j = 0; j < got / 8; j++, n++)
        for (int s = 0; s < 2; s++) {
          int32_t raw = frames[2 * j + s];
          int32_t v = abs(raw >> MIC_SHIFT);
          if (v > peak[s]) peak[s] = v;
          if (raw != 0) nz[s]++;
          if (raw == -1) ones[s]++;
        }
    }
    int s = nz[1] > nz[0] ? 1 : 0;
    const char* state;
    if (ones[0] > n * 9 / 10 || ones[1] > n * 9 / 10) { state = "NOT HEARING (data stuck high)"; onesBlocks++; }
    else if (nz[s] < n / 2) { state = "NOT HEARING (no data)"; zeroBlocks++; }
    else {
      state = "HEARING";
      okBlocks++;
      if (peak[s] > loudest) loudest = peak[s];
      if (peak[s] < quietest) quietest = peak[s];
    }
    Serial.printf("[mic] %-30s level %6ld (%s slot)\n", state, (long)peak[s], s ? "right" : "left");
    total++;
  }

  // summary
  Serial.println("----- summary -----");
  Serial.println("SCREEN : did all 4 panels light fully? (you judge)");
  Serial.println("LED    : did the chest light blink 3 times? (you judge)");
  Serial.println("SPEAKER: did you hear 3 rising beeps? (you judge)");
  Serial.printf("BUTTON : %s\n", presses ? "OK, presses detected" : "no press detected yet");
  if (okBlocks == total)
    Serial.printf("MIC    : OK, heard every slice (quiet %ld, loudest %ld)\n", (long)quietest, (long)loudest);
  else if (okBlocks)
    Serial.printf("MIC    : UNSTABLE, heard %lu of %lu slices (loose connection?)\n",
                  (unsigned long)okBlocks, (unsigned long)total);
  else
    Serial.printf("MIC    : FAULT, nothing heard (%s)\n", onesBlocks ? "data stuck high" : "no data");
  delay(1500);
}
