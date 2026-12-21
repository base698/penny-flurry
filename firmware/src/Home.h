#pragma once
#include "CardWire.h"

namespace home {
// Optional. Only the main loop touches the card, ledger session and screen.
bool valid(const std::string &config);
bool begin(const std::string &config);
bool configured();
void awake(bool active);
bool submit(const pf::Bytes &frame);
bool reply(pf::Bytes &frame);
} // namespace home
