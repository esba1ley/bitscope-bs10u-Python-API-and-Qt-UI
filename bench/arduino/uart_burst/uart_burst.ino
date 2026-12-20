// UART burst fixture for an Arduino Uno (16 MHz ATmega328P), for testing
// bitscope's UART decoder (D-0028; PLAN Phase 9).
//
// Commands arrive on USB at 115200 8N1, one per line:
//     SEND <baud> <config> <first> <count> <delay_ms>
// with <config> one of 8N1, 8E1, 8N2. The sketch replies "OK", switches the
// hardware UART to <baud>/<config>, keeps TX idle high for <delay_ms> while
// the host arms its capture, writes the bytes first, first+1, ... (mod 256),
// switches back to 115200 8N1 and prints "DONE". Anything else gets "ERR".
//
// The Uno has one hardware UART, and its TX (D1) is also the line to the USB
// bridge, so the burst reaches the host's port too, at the wrong baud; the
// host discards everything between "OK" and "DONE". SoftwareSerial is not
// used: it is 8N1 only and its timing is poor at 115200.
//
// D1 is held driven high across every Serial.end()/begin(): between them the
// UART releases the pin, and a floating TX read low by the BitScope's input
// pull-down is a falling edge after a quiet line --- exactly what the capture
// triggers on.
//
// Wiring: D1 (TX) through 1 kohm to BitScope L4; GND to BitScope GND.

static const long kCommandBaud = 115200;

static void switchSerial(long baud, uint8_t config) {
  Serial.flush();
  digitalWrite(1, HIGH);
  pinMode(1, OUTPUT);  // hold the line high while the UART lets go of it
  Serial.end();
  Serial.begin(baud, config);
}

static bool parseConfig(const String &name, uint8_t *config) {
  if (name == "8N1") { *config = SERIAL_8N1; return true; }
  if (name == "8E1") { *config = SERIAL_8E1; return true; }
  if (name == "8N2") { *config = SERIAL_8N2; return true; }
  return false;
}

void setup() {
  digitalWrite(1, HIGH);
  Serial.begin(kCommandBaud);
  Serial.println(F("BITSCOPE-UART v1"));
}

void loop() {
  if (!Serial.available()) return;
  String line = Serial.readStringUntil('\n');
  line.trim();

  char verb[8], config_name[8];
  long baud;
  int first, count;
  long delay_ms;
  int fields = sscanf(line.c_str(), "%7s %ld %7s %d %d %ld",
                      verb, &baud, config_name, &first, &count, &delay_ms);
  uint8_t config;
  // The host driver enforces the same limits. Below ~245 baud the 12-bit
  // UBRR divisor overflows; a negative delay would wrap to ~49 days.
  if (fields != 6 || String(verb) != "SEND" || baud < 300 || baud > 1000000 ||
      first < 0 || first > 255 || count < 0 || count > 4096 ||
      delay_ms < 0 || delay_ms > 60000 ||
      !parseConfig(String(config_name), &config)) {
    Serial.println(F("ERR"));
    return;
  }

  Serial.println(F("OK"));
  switchSerial(baud, config);
  delay(delay_ms);
  for (int k = 0; k < count; ++k) {
    Serial.write(static_cast<uint8_t>((first + k) & 0xFF));
  }
  switchSerial(kCommandBaud, SERIAL_8N1);
  Serial.println(F("DONE"));
}
