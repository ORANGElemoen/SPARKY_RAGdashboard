// Does the INMP441's data line (SD on GPIO 35) swing all the way to 3.3 V? The mic is clocked by I2S as usual
// (SCK 32, WS 25), and GPIO 35 is sampled with the ADC thousands of times a second; the highest and lowest
// voltages seen are printed twice a second. A healthy mic shows highs near 3.0-3.3 V; a damaged output that
// never gets above ~1.5 V cannot be read as data by the ESP32. Amplifier held off (no screech).
#include <driver/i2s.h>
#include <driver/adc.h>        // legacy ADC API: the new one refuses to run beside the legacy I2S driver

constexpr int PIN_MIC_SCK = 32, PIN_MIC_WS = 25, PIN_MIC_SD = 35;
constexpr int PIN_AMP_BCLK = 27, PIN_AMP_LRC = 26, PIN_AMP_DIN = 22, PIN_AMP_SD = 21;

void setup() {
  for (int pin : {PIN_AMP_SD, PIN_AMP_BCLK, PIN_AMP_LRC, PIN_AMP_DIN}) {
    pinMode(pin, OUTPUT);
    digitalWrite(pin, LOW);
  }
  Serial.begin(115200);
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
  pins.data_in_num = I2S_PIN_NO_CHANGE;          // SD is measured by the ADC instead of read by I2S
  i2s_driver_install(I2S_NUM_0, &cfg, 0, nullptr);
  i2s_set_pin(I2S_NUM_0, &pins);
  adc1_config_width(ADC_WIDTH_BIT_12);
  adc1_config_channel_atten(ADC1_CHANNEL_7, ADC_ATTEN_DB_11);   // GPIO 35, about 0-3.1 V
  Serial.println("[sd-swing] clocks running; measuring the voltage on SD (GPIO 35)");
}

void loop() {
  static int32_t frames[256];
  size_t got;
  int lo = 4095, hi = 0;
  uint32_t n = 0, above = 0;
  uint32_t start = millis();
  while (millis() - start < 500) {
    i2s_read(I2S_NUM_0, frames, sizeof(frames), &got, 0);    // keep the DMA drained, clocks running
    for (int k = 0; k < 200; k++) {
      int v = adc1_get_raw(ADC1_CHANNEL_7) * 3100 / 4095;   // approximate millivolts
      if (v < lo) lo = v;
      if (v > hi) hi = v;
      if (v > 2400) above++;
      n++;
    }
  }
  Serial.printf("SD min %4d mV  max %4d mV  above 2.4 V in %lu of %lu samples\n", lo, hi,
                (unsigned long)above, (unsigned long)n);
}
