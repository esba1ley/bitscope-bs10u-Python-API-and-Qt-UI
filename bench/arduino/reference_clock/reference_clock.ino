// Reconstructed 2026-11-14 from ARCHITECTURE 'Primary clock, measured'; the original was never committed.
//
// Reference-clock fixture for an Arduino Uno (16 MHz ATmega328P).
//
// Timer1 runs in CTC mode, prescale 1, OCR1A = 799, with OC1A (D9) set to
// toggle on compare match. Compares occur every 800 cycles = 20 kHz, and the
// pin toggles on each, so D9 is a 10 kHz square wave:
//     f(D9) = 16e6 / (2 * (1 + OCR1A)) = 10 kHz.
// Every 20 000 compares (1 s nominal) the loop prints "MARK <seq>" at 115200.
// The Uno's crystal is NOT trusted: clock_transfer.py measures it against the
// host's NTP-disciplined clock (it ran +635 ppm on the first unit).

#include <avr/interrupt.h>

static const uint16_t kOcr1a = 799;
static const uint16_t kComparesPerMark = 20000;

static volatile uint16_t g_compares = 0;
static volatile uint32_t g_pending_seq = 0;  // marks raised by the ISR
static uint32_t g_printed_seq = 0;           // marks already printed

ISR(TIMER1_COMPA_vect) {
  if (++g_compares >= kComparesPerMark) {
    g_compares = 0;
    ++g_pending_seq;
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(9, OUTPUT);
  Serial.println(F("BITSCOPE-REFCLK v1"));

  noInterrupts();
  TCCR1A = _BV(COM1A0);              // toggle OC1A on compare match
  TCCR1B = _BV(WGM12) | _BV(CS10);   // CTC (TOP = OCR1A), prescale 1
  TCNT1 = 0;
  OCR1A = kOcr1a;
  TIMSK1 = _BV(OCIE1A);
  interrupts();
}

void loop() {
  uint32_t pending;
  noInterrupts();  // 32-bit read is not atomic on AVR
  pending = g_pending_seq;
  interrupts();

  while (g_printed_seq < pending) {
    ++g_printed_seq;
    Serial.print(F("MARK "));
    Serial.println(g_printed_seq);
  }
}
