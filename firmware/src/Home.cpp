#include "Home.h"
#include <Arduino.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <mbedtls/base64.h>
#include <ctime>
#include <algorithm>

namespace home {
namespace {
struct Settings {
  std::string host, ssid, password, ca, pin;
  bool parse(const std::string &line) {
    if (line.empty() || line.size() > 4000)
      return false;
    size_t start = 0;
    for (auto *field : {&host, &ssid, &password, &ca}) {
      auto end = line.find(' ', start);
      if (end == std::string::npos || end == start)
        return false;
      std::string input = line.substr(start, end - start);
      pf::Bytes decoded(input.size());
      size_t n = 0;
      if (mbedtls_base64_decode(decoded.data(), decoded.size(), &n, (const uint8_t *)input.data(),
                                input.size()) ||
          !n)
        return false;
      field->assign(decoded.begin(), decoded.begin() + n);
      if (field->find('\0') != std::string::npos)
        return false;
      start = end + 1;
    }
    pin = line.substr(start);
    return pin.size() == 64 && pin.find_first_not_of("0123456789abcdef") == std::string::npos &&
           host.size() <= 128 &&
           host.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789.-") == std::string::npos &&
           ssid.size() <= 32 && password.size() >= 8 && password.size() <= 63 &&
           ca.find("-----BEGIN CERTIFICATE-----") == 0;
  }
};
Settings net;
QueueHandle_t outgoing = nullptr, incoming = nullptr;
EventGroupHandle_t state = nullptr;
constexpr EventBits_t enabled = 1;
bool active() { return xEventGroupGetBits(state) & enabled; }

// Exclusive TLS connection. Verify the supplied trust anchor, hostname and leaf
// before sending any bytes of the signed application message. No redirects.
bool post(pf::Bytes &payload) {
  if (!WiFi.isConnected() || time(nullptr) < 1700000000)
    return false;
  WiFiClientSecure client;
  client.setCACert(net.ca.c_str());
  client.setHandshakeTimeout(5);
  client.setTimeout(3);
  if (!client.connect(net.host.c_str(), 443, 3500) ||
      !client.verify(net.pin.c_str(), net.host.c_str()) || !active())
    return false;
  client.printf("POST /v1/card/exchange HTTP/1.1\r\nHost: %s\r\nConnection: close\r\nContent-Type: "
                "application/cose\r\nContent-Length: %u\r\n\r\n",
                net.host.c_str(), unsigned(payload.size()));
  if (client.write(payload.data(), payload.size()) != payload.size())
    return false;
  uint32_t started = millis();
  int len = 0;
  bool cose = false, complete = false;
  for (int i = 0; i < 32 && millis() - started < 4500; i++) {
    char line[513];
    auto n = client.readBytesUntil('\n', line, 512);
    if (!n || n >= 512 || line[n - 1] != '\r')
      return false;
    line[n - 1] = 0;
    if (!i) {
      if (strncmp(line, "HTTP/1.1 200 ", 13))
        return false;
    } else if (n == 1) {
      complete = true;
      break;
    } else if (!strncasecmp(line, "Content-Length:", 15)) {
      if (len)
        return false;
      char *end;
      long size = strtol(line + 15, &end, 10);
      if (*end || size < 1 || size > 4096)
        return false;
      len = int(size);
    } else if (!strcasecmp(line, "Content-Type: application/cose"))
      cose = true;
    else if (!strncasecmp(line, "Transfer-Encoding:", 18))
      return false;
  }
  if (!len || !cose || !complete || !active())
    return false;
  payload.resize(len);
  return client.readBytes(payload.data(), len) == size_t(len);
}
void networkTask(void *) {
  WiFi.persistent(false);
  bool online = false;
  for (;;) {
    bool on = active();
    if (on != online) {
      if (on) {
        WiFi.mode(WIFI_STA);
        WiFi.begin(net.ssid.c_str(), net.password.c_str());
        configTime(0, 0, "pool.ntp.org", "time.cloudflare.com");
      } else
        WiFi.disconnect(true);
      online = on;
    }
    pf::Bytes *frame = nullptr;
    if (xQueueReceive(outgoing, &frame, pdMS_TO_TICKS(200))) {
      if (!active() || !post(*frame))
        frame->clear();
      if (!xQueueSend(incoming, &frame, 0))
        delete frame;
    }
  }
}
} // namespace
bool valid(const std::string &line) {
  Settings check;
  return check.parse(line);
}
bool begin(const std::string &line) {
  if (!net.parse(line))
    return false;
  outgoing = xQueueCreate(1, sizeof(pf::Bytes *));
  incoming = xQueueCreate(1, sizeof(pf::Bytes *));
  state = xEventGroupCreate();
  return outgoing && incoming && state &&
         xTaskCreate(networkTask, "home", 16384, nullptr, 1, nullptr) == pdPASS;
}
bool configured() { return state != nullptr; }
void awake(bool on) {
  if (on)
    xEventGroupSetBits(state, enabled);
  else
    xEventGroupClearBits(state, enabled);
}
bool submit(const pf::Bytes &frame) {
  auto *request = new pf::Bytes(frame);
  if (xQueueSend(outgoing, &request, 0))
    return true;
  delete request;
  return false;
}
bool reply(pf::Bytes &frame) {
  pf::Bytes *packet = nullptr;
  if (!xQueueReceive(incoming, &packet, 0))
    return false;
  frame.swap(*packet);
  delete packet;
  return true;
}
} // namespace home
