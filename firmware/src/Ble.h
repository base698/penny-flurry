#pragma once
#include "CardWire.h"

namespace ble {
// Optional Bluetooth relay for the parent iPhone app. It carries the same signed
// PF-1 envelopes as the USB relay; the phone can read and forward them but cannot
// forge or alter a decision. Only the main loop touches the card and session.
bool begin();
// Advertise only while the card is unlocked; locking drops any phone link.
void awake(bool active);
// A phone is connected and subscribed to requests.
bool linked();
// Queue one request frame for the phone. Chunks go out from tick().
bool submit(const pf::Bytes &frame);
// A complete reply from the phone. An empty frame means the phone gave up.
bool reply(pf::Bytes &frame);
void tick();
} // namespace ble
