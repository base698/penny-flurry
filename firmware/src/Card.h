#pragma once
#include <stdint.h>

namespace pf {
// The board uses NVS. The browser and host tests supply isolated RAM implementations.
constexpr int PinLength = 3, ParentLength = 8;
namespace pin {
bool parentConfigured();
bool generateParent(uint8_t *digits);
bool saveParent(const uint8_t *digits);
bool matchesParent(const uint8_t *digits);
bool cooldown();
bool setCooldown(bool on);
bool configured();
int attempts();
bool record(int attempts);
bool create(const uint8_t digits[PinLength]);
bool matches(const uint8_t digits[PinLength]);
} // namespace pin

enum class View : uint8_t {
  Globe,
  Unlock,
  Choose,
  Repeat,
  Blocked,
  Wallet,
  Review,
  Checking,
  Receipt,
  Declined,
  Expired,
  CheckReceipt,
  StorageError,
  Pairing,
  Reversed,
  Reveal,
  Parent,
  Wait
};
enum class Decision : uint8_t { None, Accept, Decline };
enum class Pet : uint8_t { Fox, Frog, Dragon };
struct Account {
  uint32_t cents, bps, nextWithdrawal;
};
struct Offer {
  int jar;
  uint32_t amount, before, after;
  bool deposit;
};

struct Card {
  View view = View::Globe;
  Account accounts[3] = {};
  Pet pet = Pet::Fox;
  bool synced = false;
  bool connected = false;
  bool pending = false;
  int jar = 0;
  Offer offer = {};
  uint32_t shownAt = 0, expiresIn = 0, touched = 0, holdSince = 0;
  bool holding = false;
  int cursor = 0, digit = 0, failures = 0;
  bool wrong = false;
  // Set once when the server posts an approval the card signed. The adapter plays it.
  bool chime = false;
  // Battery percent from the power chip, or -1 when unknown (simulator).
  int battery = -1;
  bool charging = false;

  void start(uint32_t now);
  void lock(uint32_t now);
  void tick(uint32_t now, bool a, bool b);
  bool review(const Offer &q, uint32_t life, uint32_t now);
  Decision takeDecision();
  int digitCount() const { return view == View::Parent ? ParentLength : PinLength; }
  void showSetupCode(char *out) const;
  bool canReset(uint32_t now) const { return !cooling || now - coolSince >= 30000; }
  void result(View outcome, uint32_t now);
  uint32_t remaining(uint32_t now) const;
  bool awake() const;
  bool blank(uint32_t now) const;

private:
  bool prevA = false, prevB = false, armed = false;
  uint32_t bSince = 0;
  uint8_t digits[ParentLength] = {}, first[PinLength] = {};
  bool cooling = false, parentHold = false;
  uint32_t coolSince = 0;
  Decision choice = Decision::None;
  void acceptDigit(uint32_t now);
  void clearPin();
};

constexpr int W = 240, H = 135;
struct Screen {
  uint16_t pixels[W * H];
  void render(const Card &c, uint32_t now, int tilt, bool shake);
  int settled() const;
  void fingerprint(const char *hex, bool approve);

private:
  struct Flake {
    int x, y, vx, vy;
    bool settled;
  };
  Flake snow[56] = {};
  bool started = false;
  int lastTilt = 0;
  uint32_t seed = 37, last = 0;
  int random(int max);
  void weather(uint32_t now, int tilt, bool shake);
  void rect(int x, int y, int w, int h, uint16_t color);
  void disc(int x, int y, int r, uint16_t color);
  void text(int x, int y, const char *s, int scale, uint16_t color);
  void center(int y, const char *s, int scale, uint16_t color);
  void animal(int x, int y, int size, Pet pet, uint32_t now);
  void jarIcon(int x, int y, int jar);
  void battery(int x, int y, int percent, bool charging);
  void landscape(uint32_t now, Pet pet);
};
} // namespace pf
