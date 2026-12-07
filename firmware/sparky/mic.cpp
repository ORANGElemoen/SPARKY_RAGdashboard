// INMP441 on I2S port 0 (legacy driver, same as the speaker on port 1). Reads both stereo
// slots and keeps the one the mic talks on - which slot "left" lands in differs between
// driver versions, so it is picked from the signal instead of trusted.
#include "mic.h"
#include "config.h"
#include <driver/i2s.h>

void micBegin() {
  i2s_config_t cfg = {};
  cfg.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX);
  cfg.sample_rate = 16000;
  cfg.bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT;   // 24-bit samples in 32-bit slots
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
  i2s_stop(I2S_NUM_0);                             // only clock the mic while recording
}

// G.711 mu-law: half the upload for the slow internet route, and speech recognition copes fine.
static inline uint8_t mulawEncode(int16_t sample) {
  int s = sample, sign = s < 0 ? 0x80 : 0;
  if (sign) s = -s;
  if (s > 32635) s = 32635;
  s += 0x84;
  int exponent = 7;
  for (int mask = 0x4000; !(s & mask) && exponent > 0; mask >>= 1) exponent--;
  return ~(sign | exponent << 4 | ((s >> (exponent + 3)) & 0x0F));
}

size_t micRecord(File& out, uint32_t maxMs, bool (*keepGoing)(), bool mulaw) {
  static int32_t frames[512];                      // 256 stereo frames
  static int16_t pcm[256];
  size_t got, samples = 0;
  // The mic talks on one I2S slot; the other reads exact zeros (the board's pull-down on SD). Which slot
  // "left" lands in differs between driver versions, so every 16 ms block simply uses the slot that has
  // the sound. (Picking once from the first 64 ms failed when the mic was still waking up then, and
  // remembering a pick failed when a wake-up burst landed on the empty slot: both gave silent questions.)
  i2s_start(I2S_NUM_0);
  for (int i = 0; i < 4; i++) i2s_read(I2S_NUM_0, frames, sizeof(frames), &got, portMAX_DELAY);   // settle
  uint32_t start = millis(), blocks = 0, rightBlocks = 0, silentBlocks = 0;
  while (millis() - start < maxMs && keepGoing()) {
    i2s_read(I2S_NUM_0, frames, sizeof(frames), &got, portMAX_DELAY);
    size_t n = got / 8;
    int64_t sumL = 0, sumR = 0;
    for (size_t j = 0; j < n; j++) {
      sumL += abs(frames[2 * j] >> 16);
      sumR += abs(frames[2 * j + 1] >> 16);
    }
    int slot = sumR > sumL ? 1 : 0;
    blocks++;
    rightBlocks += slot;
    if (sumL == 0 && sumR == 0) silentBlocks++;
    for (size_t j = 0; j < n; j++) pcm[j] = constrain(frames[2 * j + slot] >> MIC_SHIFT, -32768, 32767);
    if (mulaw) {
      static uint8_t coded[256];
      for (size_t j = 0; j < n; j++) coded[j] = mulawEncode(pcm[j]);
      out.write(coded, n);
    } else {
      out.write((const uint8_t*)pcm, n * 2);
    }
    samples += n;
  }
  i2s_stop(I2S_NUM_0);
  Serial.printf("[mic] %lu blocks: right slot in %lu, no data at all in %lu\n", (unsigned long)blocks,
                (unsigned long)rightBlocks, (unsigned long)silentBlocks);
  return samples;
}
