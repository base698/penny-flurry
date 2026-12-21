#pragma once
#include "CardWire.h"

namespace pf {
// One outstanding message, one durable pending ID. No retry path signs a decision.
class Session {
  Card &ui;
  Wire &wire;
  using Persist = bool (*)(uint32_t, const std::string &);
  Persist persist;
  uint32_t revision = 0, started = 0, waitAt = 0, backoff = 0;
  bool waiting = false;
  std::string pending, completed, child;
  Reply review;
  bool save(uint32_t rev, const std::string &rid);

public:
  Session(Card &ui, Wire &wire, Persist persist) : ui(ui), wire(wire), persist(persist) {}
  void restore(uint32_t rev, const std::string &rid);
  Bytes poll(uint32_t now);
  bool receive(const Bytes &frame, uint32_t now);
  void disconnect(uint32_t now);
};
} // namespace pf
