// The only adapter containing sample accounts and a demonstration PIN.
#include "Card.h"
using namespace pf;
namespace {
Card card;
Screen screen;
int failures;
bool wait;
uint8_t code[PinLength];
bool queued, dropped;
uint32_t queuedAt, sentAt;
Offer next;
Decision sent;
} // namespace
namespace pf {
namespace pin {
bool configured() { return true; }
int attempts() { return failures; }
bool record(int n) {
  failures = n;
  return true;
}
bool create(const uint8_t *d) {
  for (int i = 0; i < PinLength; i++)
    code[i] = d[i];
  return true;
}
bool parentConfigured() { return true; }
bool generateParent(uint8_t *) { return false; }
bool saveParent(const uint8_t *) { return false; }
bool matchesParent(const uint8_t *d) {
  for (int i = 0; i < ParentLength; i++)
    if (d[i] != "24681357"[i] - '0')
      return false;
  return true;
}
bool cooldown() { return wait; }
bool setCooldown(bool on) {
  wait = on;
  return true;
}
bool matches(const uint8_t *digits) {
  for (int i = 0; i < PinLength; ++i)
    if (digits[i] != code[i])
      return false;
  return true;
}
} // namespace pin
} // namespace pf
extern "C" {
void reset(uint32_t now) {
  failures = 0;
  wait = false;
  for (int i = 0; i < PinLength; i++)
    code[i] = i + 1;
  card = Card();
  card.start(now);
  card.tick(now, false, false);
  card.accounts[0] = {4250, 200, 0};
  card.accounts[1] = {8000, 600, 0};
  card.accounts[2] = {750, 800, 0};
  card.synced = card.connected = true;
  queued = dropped = false;
  sent = Decision::None;
}
void pet(int index) {
  if (index >= 0 && index < 3)
    card.pet = Pet(index);
}
int state() { return int(card.view); }
int digit() { return card.cursor * 10 + card.digit; }
int settled() { return screen.settled(); }
int tries() { return failures; }
int balance(int jar) { return jar >= 0 && jar < 3 ? card.accounts[jar].cents : 0; }
int request(uint32_t now, int jar, uint32_t amount, int deposit, int loseReply) {
  if (queued || sent != Decision::None || card.pending || card.view == View::Blocked || jar < 0 ||
      jar > 2 || !amount || amount > 999999)
    return 0;
  uint32_t before = card.accounts[jar].cents;
  if (deposit) {
    if (before + amount > 999999999)
      return 0;
    card.accounts[jar].cents += amount;
    return 1;
  }
  if (amount > before)
    return -1;
  queued = true;
  queuedAt = now;
  dropped = loseReply;
  next = {jar, amount, before, before - amount, false};
  return 1;
}
int chime() {
  bool on = card.chime;
  card.chime = false;
  return on;
}
int pending() {
  return queued || sent != Decision::None || card.pending || card.view == View::Review;
}
uint16_t *frame(uint32_t now, int buttons, int tilt, int shake) {
  card.tick(now, buttons & 1, buttons & 2);
  if (queued) {
    uint32_t wait = now - queuedAt;
    if (wait >= 90000)
      queued = false;
    else if (card.review(next, 90000 - wait, now))
      queued = false;
  }
  auto choice = card.takeDecision();
  if (choice != Decision::None) {
    sent = choice;
    sentAt = now;
    if (choice == Decision::Accept)
      card.accounts[next.jar].cents = next.after;
  }
  if (sent != Decision::None && now - sentAt >= 400) {
    if (dropped && now - sentAt < 3600) {
      if (card.view == View::Checking)
        card.result(View::CheckReceipt, now);
    } else {
      card.result(sent == Decision::Accept ? View::Receipt : View::Declined, now);
      card.chime = sent == Decision::Accept;
      sent = Decision::None;
    }
  }
  // The browser has no backlight to conserve while the globe is on display.
  if (card.blank(now))
    card.touched = now;
  screen.render(card, now, tilt, shake);
  return screen.pixels;
}
}
