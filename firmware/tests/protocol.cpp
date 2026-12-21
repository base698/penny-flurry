#include "Session.h"
#include <cassert>
#include <cstdlib>
#include <iostream>
#include <sstream>
#include <cstring>

using namespace pf;
namespace {
uint32_t savedRev;
std::string savedId;
bool persist(uint32_t r, const std::string &id) {
  savedId = id;
  savedRev = r;
  return true;
}
int randomBytes(void *, uint8_t *p, size_t len) {
  arc4random_buf(p, len);
  return 0;
}
Bytes receive() {
  std::string text;
  if (!(std::cin >> text))
    std::abort();
  assert(text.size() % 2 == 0);
  Bytes v;
  for (size_t i = 0; i < text.size(); i += 2)
    v.push_back(std::stoi(text.substr(i, 2), nullptr, 16));
  return v;
}
void send(const Bytes &v) {
  assert(!v.empty());
  std::cout << hex(v) << std::endl;
}
bool hasParent = false, hasPin = false;
uint8_t code[PinLength];
} // namespace
namespace pf {
namespace pin {
bool parentConfigured() { return hasParent; }
bool generateParent(uint8_t *p) {
  for (int i = 0; i < ParentLength; i++)
    p[i] = i;
  return true;
}
bool saveParent(const uint8_t *) {
  hasParent = true;
  return true;
}
bool matchesParent(const uint8_t *) { return false; }
bool cooldown() { return false; }
bool setCooldown(bool) { return true; }
bool configured() { return hasPin; }
int attempts() { return 0; }
bool record(int) { return true; }
bool create(const uint8_t *p) {
  memcpy(code, p, sizeof code);
  hasPin = true;
  return true;
}
bool matches(const uint8_t *p) { return !memcmp(p, code, sizeof code); }
} // namespace pin
} // namespace pf
int main() {
  Key device, server, firstBoot;
  assert(firstBoot.generate(randomBytes));
  assert(device.load(firstBoot.der(true), true));
  send(device.der());
  assert(server.load(receive(), false));
  Wire wire(device, server, randomBytes);
  auto grant = receive();
  send(wire.enrollment(grant));
  assert(wire.configure(Bytes(grant.begin(), grant.begin() + 16)));
  Card ui;
  Session link(ui, wire, persist);
  ui.start(0);
  ui.tick(1, false, false);
  ui.tick(2, true, false);
  ui.tick(3, false, false);
  assert(ui.view == View::Reveal);
  ui.tick(4, true, false);
  ui.tick(2005, true, false);
  ui.tick(2006, false, false);
  assert(ui.view == View::Choose);
  for (int i = 0; i < 6; i++) {
    ui.tick(2100 + i * 100, true, false);
    ui.tick(2150 + i * 100, false, false);
  }
  assert(ui.view == View::Wallet);
  send(link.poll(3000));
  auto snapshot = receive();
  assert(link.receive(snapshot, 3200));
  assert(ui.synced && ui.accounts[0].cents == 4250 && ui.accounts[1].bps == 600);
  send(link.poll(5300));
  assert(!link.receive(snapshot, 5350)); // stale nonce
  auto offer = receive();
  auto broken = offer;
  broken.back() ^= 1;
  assert(!link.receive(broken, 5380));
  assert(link.receive(offer, 5400) && ui.view == View::Review);
  ui.tick(5500, false, false);
  ui.tick(5600, true, false);
  ui.tick(7600, true, false);
  auto approval = link.poll(7600);
  assert(!savedId.empty());
  send(approval);
  // Simulate loss of power after the ledger commits and before the receipt arrives.
  Card next;
  Session restarted(next, wire, persist);
  restarted.restore(savedRev, savedId);
  next.start(0);
  next.tick(1, false, false);
  for (int i = 0; i < 4; i++) {
    next.tick(100 + i * 100, true, false);
    next.tick(150 + i * 100, false, false);
  }
  assert(next.view == View::CheckReceipt);
  send(restarted.poll(500));
  assert(restarted.receive(receive(), 600));
  assert(next.view == View::Receipt && next.offer.after == 3750 && savedId.empty());
  assert(next.chime); // Both sides agreed. The adapter plays the jingle once.
  next.chime = false;
  next.tick(5700, false, false);
  next.tick(5800, false, false);
  send(restarted.poll(5900));
  assert(restarted.receive(receive(), 6000) && next.accounts[0].cents == 3750);
  send(restarted.poll(8100));
  assert(restarted.receive(receive(), 8200));
  next.tick(8300, false, false);
  next.tick(8400, false, true);
  send(restarted.poll(8400));
  assert(restarted.receive(receive(), 8500));
  assert(next.view == View::Declined && savedId.empty());
  std::cout << "ok" << std::endl;
}
