// Microphone bench test for SPARKY: the INMP441 runs non-stop and its level is printed 4 times a second,
// for both I2S slots, so a bad wire shows up the moment it is touched. Same pins and I2S set-up as
// firmware/sparky (mic.cpp, config.h). Touches no flash storage, so Sparky's voice lines are left alone.
//
//   arduino-cli compile --fqbn esp32:esp32:esp32:PartitionScheme=no_ota firmware/tools/mic_test
//   arduino-cli upload  --fqbn esp32:esp32:esp32:PartitionScheme=no_ota -p COM3 firmware/tools/mic_test
//   then flash firmware/sparky again the same way.
//
// Each line:  L peak P avg A nonzero N% | R peak P avg A nonzero N% | verdict
//   peak/avg are in the same 16-bit units the server receives (MIC_SHIFT 14); quiet room avg ~5-50,
//   talking at arm's length peak in the thousands. "nonzero" is the share of samples that are not 0.
#include <driver/i2s.h>

constexpr int PIN_MIC_SCK = 32, PIN_MIC_WS = 25, PIN_MIC_SD = 35;   // SD moved from 33 on 2026-11-25
constexpr int MIC_SHIFT = 14;

// The amplifier is not used here: hold it in shutdown and its I2S inputs low, or its floating inputs are
// amplified into a loud screech (Sparky's real firmware does the same when it is not talking).
constexpr int PIN_AMP_BCLK = 27, PIN_AMP_LRC = 26, PIN_AMP_DIN = 22, PIN_AMP_SD = 21;

void setup() {
  for (int pin : {PIN_AMP_SD, PIN_AMP_BCLK, PIN_AMP_LRC, PIN_AMP_DIN}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  Serial.begin(115200);
  delay(300);
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = 16000;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;
  cfg.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  cfg.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  cfg.dma_desc_num = 8;
  cfg.dma_frame_num = 256;
  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = PIN_MIC_SCK;
  pins.ws_io_num = PIN_MIC_WS;
  pins.data_out_num = I2S_PIN_NO_CHANGE;
  pins.data_in_num = PIN_MIC_SD;
  i2s_driver_install(I2S_NUM_0, &cfg, 0, nullptr);
  i2s_set_pin(I2S_NUM_0, &pins);
  // No pull-up on SD (as in the real firmware): the INMP441 board's own 100k pull-down holds the line low
  // in the slot the mic does not use. A pull-up here fights that resistor and turns that slot into noise.
  Serial.println("[mic-test] started: SCK 32, WS 25, SD 35. Speak, then touch one wire at a time.");
}

void loop() {
  static int32_t frames[512];                     // 256 stereo frames = 16 ms
  int32_t peak[2] = {0, 0};
  int64_t sum[2] = {0, 0};
  uint32_t nonzero[2] = {0, 0}, ones[2] = {0, 0}, n = 0;
  int32_t first = 0;
  uint32_t start = millis();
  while (millis() - start < 250) {
    size_t got = 0;
    i2s_read(I2S_NUM_0, frames, sizeof(frames), &got, portMAX_DELAY);
    for (size_t j = 0; j < got / 8; j++) {
      for (int s = 0; s < 2; s++) {
        int32_t raw = frames[2 * j + s];
        if (n == 0 && s == 0) first = raw;
        if (raw == -1 || raw == (int32_t)0xFFFFFF00) ones[s]++;
        int32_t v = abs(raw >> MIC_SHIFT);
        if (v > peak[s]) peak[s] = v;
        sum[s] += v;
        if (raw != 0) nonzero[s]++;
      }
      n++;
    }
  }
  const char* verdict;
  bool l = nonzero[0] > n / 2, r = nonzero[1] > n / 2;
  if (ones[0] > n * 9 / 10 && ones[1] > n * 9 / 10)
    verdict = "ALL ONES: SD floats, the mic is not driving it (dead mic, or SCK/WS swapped)";
  else if (!l && !r) verdict = "ALL ZERO: SD is held LOW (short to GND, or the mic holds it low)";
  else if (l && r) verdict = "both slots active: L/R pin may be floating (should be on GND)";
  else verdict = l ? "OK, mic on LEFT slot" : "OK, mic on RIGHT slot";
  Serial.printf("raw %08lx  ", (unsigned long)first);
  Serial.printf("L peak %5ld avg %4ld nonzero %3lu%% | R peak %5ld avg %4ld nonzero %3lu%% | %s\n",
                (long)peak[0], (long)(n ? sum[0] / n : 0), (unsigned long)(n ? nonzero[0] * 100 / n : 0),
                (long)peak[1], (long)(n ? sum[1] / n : 0), (unsigned long)(n ? nonzero[1] * 100 / n : 0),
                verdict);
}
