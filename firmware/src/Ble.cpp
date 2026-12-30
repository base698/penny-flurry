#include "Ble.h"
#include <Arduino.h>
#include <NimBLEDevice.h>
#include <atomic>

// GATT mailbox. Each characteristic value is one chunk: a flags byte (First = 1,
// Last = 2) and up to MTU - 4 bytes of the frame. The stick notifies requests on
// Request; the phone writes replies, with response, to Reply. A lone chunk with
// both flags and no payload is an empty frame: "the relay failed".
namespace ble {
namespace {
constexpr const char *Service = "5D876C63-4158-4D09-A872-CE7EEF523EF7";
constexpr const char *Request = "8A78793E-5681-4FCB-8F29-7A07D80360B1";
constexpr const char *Reply = "5E9B8532-6557-40FD-AC65-A3C4A11EEF72";
constexpr uint8_t First = 1, Last = 2;
constexpr size_t Limit = 4096;

NimBLEServer *server = nullptr;
NimBLECharacteristic *request = nullptr;
std::atomic<bool> subscribed{false}, enabled{false};
std::atomic<uint16_t> mtu{23};
QueueHandle_t incoming = nullptr;
pf::Bytes assembling; // NimBLE host task only
bool overflow = false;
pf::Bytes outgoing; // main loop only
size_t sent = 0;
uint32_t lastChunk = 0;

void deliver(pf::Bytes *frame) {
  pf::Bytes *stale = nullptr;
  if (xQueueReceive(incoming, &stale, 0)) // Keep only the newest reply.
    delete stale;
  if (!xQueueSend(incoming, &frame, 0))
    delete frame;
}

struct Link : NimBLEServerCallbacks {
  void onConnect(NimBLEServer *s, ble_gap_conn_desc *desc) override {
    // One phone at a time, and only while the card is unlocked.
    if (!enabled || s->getConnectedCount() > 1)
      s->disconnect(desc->conn_handle);
    else
      s->updateConnParams(desc->conn_handle, 12, 24, 0, 400);
  }
  void onDisconnect(NimBLEServer *, ble_gap_conn_desc *) override {
    subscribed = false;
    mtu = 23;
  }
  void onMTUChange(uint16_t size, ble_gap_conn_desc *) override { mtu = size; }
};

struct Requests : NimBLECharacteristicCallbacks {
  void onSubscribe(NimBLECharacteristic *, ble_gap_conn_desc *, uint16_t value) override {
    subscribed = value & 1;
  }
};

struct Replies : NimBLECharacteristicCallbacks {
  void onWrite(NimBLECharacteristic *c) override {
    auto value = c->getValue();
    const uint8_t *data = value.data();
    size_t n = value.length();
    if (!n)
      return;
    uint8_t flags = data[0];
    if (flags & First) {
      assembling.clear();
      overflow = false;
    }
    if (assembling.size() + n - 1 > Limit)
      overflow = true;
    else
      assembling.insert(assembling.end(), data + 1, data + n);
    if (flags & Last) {
      if (!overflow)
        deliver(new pf::Bytes(std::move(assembling)));
      assembling.clear();
      overflow = false;
    }
  }
};
} // namespace

bool begin() {
  if (server)
    return true;
  incoming = xQueueCreate(1, sizeof(pf::Bytes *));
  if (!incoming)
    return false;
  NimBLEDevice::init("Penny Flurry");
  NimBLEDevice::setMTU(247);
  server = NimBLEDevice::createServer();
  server->setCallbacks(new Link());
  server->advertiseOnDisconnect(false);
  auto *service = server->createService(Service);
  request = service->createCharacteristic(Request, NIMBLE_PROPERTY::NOTIFY);
  request->setCallbacks(new Requests());
  auto *reply = service->createCharacteristic(Reply, NIMBLE_PROPERTY::WRITE);
  reply->setCallbacks(new Replies());
  service->start();
  auto *adv = NimBLEDevice::getAdvertising();
  adv->addServiceUUID(Service);
  adv->setScanResponse(true);
  return true;
}

void awake(bool on) {
  if (!server || on == enabled)
    return;
  enabled = on;
  auto *adv = NimBLEDevice::getAdvertising();
  if (on) {
    adv->start();
    return;
  }
  adv->stop();
  for (auto handle : server->getPeerDevices())
    server->disconnect(handle);
  outgoing.clear();
}

bool linked() { return server && enabled && subscribed && server->getConnectedCount() > 0; }

bool submit(const pf::Bytes &frame) {
  if (!linked() || frame.empty() || frame.size() > Limit || !outgoing.empty())
    return false;
  outgoing = frame;
  sent = 0;
  return true;
}

bool reply(pf::Bytes &frame) {
  pf::Bytes *packet = nullptr;
  if (!incoming || !xQueueReceive(incoming, &packet, 0))
    return false;
  frame.swap(*packet);
  delete packet;
  return true;
}

void tick() {
  if (!server)
    return;
  if (enabled && !server->getConnectedCount() && !NimBLEDevice::getAdvertising()->isAdvertising())
    NimBLEDevice::getAdvertising()->start(); // The phone left; let it find us again.
  if (outgoing.empty())
    return;
  if (!linked()) {
    outgoing.clear();
    return;
  }
  // One chunk per pass so the controller's transmit buffers never overflow.
  uint32_t now = millis();
  if (now - lastChunk < 8)
    return;
  lastChunk = now;
  size_t room = std::min<int>(255, std::max<int>(20, int(mtu) - 4));
  size_t n = std::min(room, outgoing.size() - sent);
  uint8_t chunk[256];
  chunk[0] = (sent == 0 ? First : 0) | (sent + n == outgoing.size() ? Last : 0);
  memcpy(chunk + 1, outgoing.data() + sent, n);
  request->notify(chunk, n + 1);
  sent += n;
  if (sent == outgoing.size())
    outgoing.clear();
}
} // namespace ble
