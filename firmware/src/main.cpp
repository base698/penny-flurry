#include <M5Unified.h>
#include <Preferences.h>
#include <bootloader_random.h>
#include <mbedtls/base64.h>
extern "C" {
#include <mbedtls/constant_time.h>
}
#include <mbedtls/ctr_drbg.h>
#include <mbedtls/pkcs5.h>
#include <mbedtls/platform_util.h>
#include "Session.h"
#include "Home.h"
#include "Ble.h"

using namespace pf;
SET_LOOP_TASK_STACK_SIZE(16384);
namespace {
Preferences nvs;
Card card;
Screen screen;
Key device, server;
mbedtls_ctr_drbg_context drbg;
int seed(void *, unsigned char *out, size_t n) {
  esp_fill_random(out, n);
  return 0;
}
int randomBytes(void *, unsigned char *out, size_t n) {
  return mbedtls_ctr_drbg_random(&drbg, out, n);
}
pf::Wire wire(device, server, randomBytes);
bool usbRelay = false, paired = false, ready = false, confirmPair = false, buttonsUp = false;
Bytes grant, serverDer;
std::string fingerprint;
uint32_t lastPaint = 0;
Bytes load(const char *name) {
  if (!nvs.isKey(name))
    return {};
  Bytes data(nvs.getBytesLength(name));
  if (data.empty() || nvs.getBytes(name, data.data(), data.size()) != data.size())
    return {};
  return data;
}
bool store(const char *name, const Bytes &data) {
  return !data.empty() && nvs.putBytes(name, data.data(), data.size()) == data.size();
}
bool persist(uint32_t revision, const std::string &rid) {
  Bytes v(4);
  memcpy(v.data(), &revision, 4);
  v.insert(v.end(), rid.begin(), rid.end());
  return store("progress", v);
}
Session session(card, wire, persist);
std::string b64(const Bytes &data, bool url = true) {
  Bytes buf(4 * ((data.size() + 2) / 3) + 1);
  size_t size;
  if (mbedtls_base64_encode(buf.data(), buf.size(), &size, data.data(), data.size()))
    return "";
  std::string s(buf.begin(), buf.begin() + size);
  if (url) {
    while (!s.empty() && s.back() == '=')
      s.pop_back();
    for (char &c : s) {
      if (c == '+')
        c = '-';
      else if (c == '/')
        c = '_';
    }
  }
  return s;
}
Bytes un64(std::string s) {
  for (char &c : s) {
    if (c == '-')
      c = '+';
    else if (c == '_')
      c = '/';
  }
  while (s.size() % 4)
    s += '=';
  Bytes data(s.size() * 3 / 4);
  size_t n;
  if (s.empty() ||
      mbedtls_base64_decode(data.data(), data.size(), &n, (const uint8_t *)s.data(), s.size()))
    return {};
  data.resize(n);
  return data;
}
bool derive(const uint8_t *digits, int count, Bytes &v) {
  if (v.size() != 48)
    return false;
  uint8_t input[6 + ParentLength] = {};
  if (esp_efuse_mac_get_default(input) != ESP_OK)
    return false;
  memcpy(input + 6, digits, count);
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  int err =
      mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1) ||
      mbedtls_pkcs5_pbkdf2_hmac(&ctx, input, 6 + count, v.data(), 16, 20000, 32, v.data() + 16);
  mbedtls_md_free(&ctx);
  mbedtls_platform_zeroize(input, sizeof input);
  return !err;
}
bool initialize() {
  mbedtls_ctr_drbg_init(&drbg);
  bootloader_random_enable();
  int failed = mbedtls_ctr_drbg_seed(&drbg, seed, nullptr, nullptr, 0);
  bootloader_random_disable();
  if (failed || !nvs.begin("flurry", false))
    return false;
  if (!nvs.isKey("device")) {
    if (nvs.isKey("anchor") || nvs.isKey("pin") || !device.generate(randomBytes))
      return false;
    auto secret = device.der(true);
    bool written = store("device", secret);
    mbedtls_platform_zeroize(secret.data(), secret.size());
    if (!written)
      return false;
  } else {
    auto secret = load("device");
    bool ok = device.load(secret, true);
    mbedtls_platform_zeroize(secret.data(), secret.size());
    if (!ok)
      return false;
  }
  if (nvs.isKey("pin") && !nvs.isKey("parent"))
    return false;
  if (nvs.isKey("anchor")) {
    Bytes v = load("anchor");
    if (v.size() != 107 || !nvs.isKey("pin") ||
        !server.load(Bytes(v.begin() + 16, v.end()), false) ||
        !wire.configure(Bytes(v.begin(), v.begin() + 16)))
      return false;
    paired = true;
    if (!ble::begin())
      return false;
    if (nvs.isKey("network")) {
      auto bytes = load("network");
      if (!home::begin(std::string(bytes.begin(), bytes.end())))
        return false;
    }
  }
  if (nvs.isKey("progress")) {
    auto v = load("progress");
    uint32_t rev;
    if (!paired || (v.size() != 4 && v.size() != 40))
      return false;
    memcpy(&rev, v.data(), 4);
    session.restore(rev, std::string(v.begin() + 4, v.end()));
  }
  return true;
}
void displayKey(const Bytes &key, bool approve) {
  fingerprint = hex(hash256(key));
  if (fingerprint.size() != 64) {
    card.view = View::StorageError;
    return;
  }
  for (auto &c : fingerprint)
    c = toupper(c);
  card.view = View::Pairing;
  card.touched = millis();
  buttonsUp = false;
  confirmPair = approve;
}
void enroll() {
  // Store the binding before releasing the proof. Never export the private key.
  auto proof = wire.enrollment(grant);
  Bytes binding(grant.begin(), grant.begin() + 16);
  binding.insert(binding.end(), serverDer.begin(), serverDer.end());
  if (proof.size() != 64 || !server.load(serverDer, false) ||
      !wire.configure(Bytes(grant.begin(), grant.begin() + 16)) || !store("anchor", binding)) {
    card.view = View::StorageError;
    return;
  }
  paired = true;
  ble::begin();
  Serial.printf("PROOF %s\n", b64(proof).c_str());
  card.lock(millis());
}
void serialLine(const std::string &s) {
  if (s == "USB") {
    usbRelay = true;
    return;
  }
  if (s == "END") {
    usbRelay = false;
    return;
  }
  if (paired) {
    if (usbRelay && s.compare(0, 2, "R ") == 0)
      session.receive(un64(s.substr(2)), millis());
    return;
  }
  if (!card.awake() || confirmPair)
    return;
  if (s.compare(0, 4, "NET ") == 0) {
    if (home::valid(s.substr(4)) && store("network", Bytes(s.begin() + 4, s.end())))
      Serial.println("NET OK");
  } else if (s == "KEY") {
    auto pub = device.der();
    displayKey(pub, false);
    Serial.printf("KEY %s %s\n", b64(pub, false).c_str(), hex(hash256(pub)).c_str());
  } else if (s.compare(0, 5, "PAIR ") == 0) {
    auto sep = s.find(' ', 5);
    if (sep == std::string::npos)
      return;
    serverDer = un64(s.substr(5, sep - 5));
    grant = un64(s.substr(sep + 1));
    Key check;
    if (serverDer.size() == 91 && grant.size() == 48 && check.load(serverDer, false))
      displayKey(serverDer, true);
  }
}
void usb() {
  static std::string line;
  static bool overflow = false;
  for (int i = 0; i < 512 && Serial.available(); i++) {
    int ch = Serial.read();
    if (ch == '\n') {
      if (!overflow)
        serialLine(line);
      line.clear();
      overflow = false;
    } else if (ch >= 32 && ch < 127 && line.size() < 5500)
      line += char(ch);
    else if (ch != '\r')
      overflow = true;
  }
}
} // namespace
namespace pf {
namespace pin {
bool configured() { return nvs.isKey("pin"); }
int attempts() { return configured() ? nvs.getUChar("tries", 5) : 0; }
bool record(int n) { return nvs.putUChar("tries", n) == 1; }
bool saveCode(const char *name, const uint8_t *digits, int count) {
  Bytes value(48);
  return !randomBytes(nullptr, value.data(), 16) && derive(digits, count, value) &&
         store(name, value);
}
bool checkCode(const char *name, const uint8_t *digits, int count) {
  auto saved = load(name), candidate = saved;
  return derive(digits, count, candidate) &&
         mbedtls_ct_memcmp(saved.data() + 16, candidate.data() + 16, 32) == 0;
}
bool create(const uint8_t *digits) { return saveCode("pin", digits, PinLength); }
bool matches(const uint8_t *digits) { return checkCode("pin", digits, PinLength); }
bool parentConfigured() { return nvs.isKey("parent"); }
bool generateParent(uint8_t *digits) {
  for (int i = 0; i < ParentLength; ++i) {
    uint8_t n;
    do {
      if (randomBytes(nullptr, &n, 1))
        return false;
    } while (n >= 250);
    digits[i] = n % 10;
  }
  return true;
}
bool saveParent(const uint8_t *digits) {
  return !parentConfigured() && saveCode("parent", digits, ParentLength);
}
bool matchesParent(const uint8_t *digits) { return checkCode("parent", digits, ParentLength); }
bool cooldown() { return nvs.getBool("cooldown", false); }
bool setCooldown(bool on) { return nvs.putBool("cooldown", on) == 1; }
} // namespace pin
} // namespace pf
// A short rising jingle for a posted approval. Notes play from loop() without blocking.
namespace jingle {
struct Note {
  uint16_t hz, ms;
};
constexpr Note song[] = {{1047, 90}, {1319, 90}, {1568, 90}, {2093, 220}, {0, 60}, {1568, 80}, {2093, 260}};
int next = -1;
uint32_t at = 0;
void start(uint32_t now) {
  if (!M5.Speaker.isEnabled() && !M5.Speaker.begin())
    return;
  M5.Speaker.setVolume(160);
  next = 0;
  at = now;
}
void tick(uint32_t now) {
  if (next < 0 || int32_t(now - at) < 0)
    return;
  if (next == int(sizeof(song) / sizeof(song[0]))) {
    if (!M5.Speaker.isPlaying()) {
      M5.Speaker.end(); // Keep the amplifier off between songs.
      next = -1;
    }
    return;
  }
  const Note &n = song[next++];
  if (n.hz)
    M5.Speaker.tone(n.hz, n.ms);
  at = now + n.ms;
}
} // namespace jingle
void setup() {
  ready = initialize();
  auto cfg = M5.config();
  cfg.fallback_board = m5::board_t::board_M5StickS3;
  cfg.internal_spk = true;
  cfg.internal_mic = false;
  cfg.internal_imu = true;
  M5.begin(cfg);
  // Pi replies relayed over USB are ~700 characters; the 256-byte default drops
  // the overflow and the stick then rejects the truncated reply.
  Serial.setRxBufferSize(8192);
  Serial.begin(115200);
  M5.Display.setRotation(1);
  M5.Display.setSwapBytes(true);
  M5.Display.setBrightness(100);
  M5.Speaker.end(); // Powered up only while the jingle plays.
  if (ready)
    card.start(millis());
  else
    card.view = View::StorageError;
}
void loop() {
  M5.update();
  uint32_t now = millis();
  bool a = M5.BtnA.isPressed(), b = M5.BtnB.isPressed();
  if (ready) {
    card.tick(now, a, b);
    if (card.view == View::Pairing) {
      if (!a && !b)
        buttonsUp = true;
      if (buttonsUp && b)
        card.lock(now);
      else if (confirmPair && buttonsUp && a)
        enroll();
    } else
      confirmPair = false;
    usb();
    if (paired) {
      // The CDC "connected" flag flickers while the host is attached, so only
      // leave relay mode after the host has been gone for three seconds.
      static uint32_t hostGoneAt = 0;
      if (Serial)
        hostGoneAt = 0;
      else if (!hostGoneAt)
        hostGoneAt = now | 1;
      else if (now - hostGoneAt > 3000)
        usbRelay = false;
      // One relay at a time: USB, then a phone over Bluetooth, then home Wi-Fi.
      ble::awake(!usbRelay && card.awake());
      ble::tick();
      bool phone = !usbRelay && ble::linked();
      Bytes response;
      if (ble::reply(response) && phone) {
        if (response.empty())
          session.disconnect(millis());
        else
          session.receive(response, millis());
      }
      if (home::configured()) {
        home::awake(!usbRelay && !phone && card.awake());
        if (home::reply(response) && !usbRelay && !phone) {
          if (response.empty())
            session.disconnect(millis());
          else
            session.receive(response, millis());
        }
      }
      if (usbRelay || phone || home::configured()) {
        auto request = session.poll(millis());
        if (!request.empty()) {
          if (usbRelay)
            Serial.printf("Q %s\n", b64(request).c_str());
          else if (phone ? !ble::submit(request) : !home::submit(request))
            session.disconnect(millis());
        }
      } else if (card.connected || card.view == View::Checking)
        session.disconnect(millis());
    }
  }
  // The 250 mAh cell lasts hours with the CPU running, weeks switched off. After ten
  // idle minutes locked, cut power; one press of the power button starts it again.
  // Pairing, PIN and progress live in NVS, so nothing is lost.
  if (ready && (card.view == View::Globe || card.view == View::Blocked) &&
      now - card.touched > 10 * 60 * 1000 && jingle::next < 0) {
    M5.Display.setBrightness(0);
    M5.Power.powerOff();
  }
  if (card.chime) {
    card.chime = false;
    jingle::start(now);
  }
  jingle::tick(now);
  static uint32_t batteryAt = 0;
  if (!batteryAt || now - batteryAt > 10000) {
    batteryAt = now | 1;
    card.battery = M5.Power.getBatteryLevel();
    card.charging = M5.Power.isCharging() == m5::Power_Class::is_charging;
  }
  if (now - lastPaint >= 33) {
    lastPaint = now;
    static bool dark = false;
    bool sleep = card.blank(now);
    if (dark != sleep) {
      dark = sleep;
      M5.Display.setBrightness(dark ? 0 : 100);
    }
    if (!dark) {
      float x = 0, y = 0, z = 0;
      if (M5.Imu.isEnabled())
        M5.Imu.getAccel(&x, &y, &z);
      if (card.view == View::Pairing)
        screen.fingerprint(fingerprint.c_str(), confirmPair);
      else
        screen.render(card, millis(), int(y * 100), x * x + y * y + z * z > 3.2f);
      M5.Display.pushImage(0, 0, W, H, screen.pixels);
    }
  }
  delay(4);
}
