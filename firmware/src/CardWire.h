#pragma once
#include "Card.h"
#include <string>
#include <vector>
#include <mbedtls/pk.h>

namespace pf {
using Bytes = std::vector<uint8_t>;
using Random = int (*)(void *, unsigned char *, size_t);
Bytes hash256(const Bytes &in);
std::string hex(const Bytes &in);

class Key {
  mbedtls_pk_context key;

public:
  Key() { mbedtls_pk_init(&key); }
  ~Key() { mbedtls_pk_free(&key); }
  Key(const Key &) = delete;
  Key &operator=(const Key &) = delete;
  bool generate(Random rng);
  bool load(const Bytes &der, bool secret);
  Bytes der(bool secret = false);
  Bytes sign(const Bytes &message, Random rng);
  bool verify(const Bytes &message, const Bytes &signature);
};

struct Reply {
  enum Kind { Invalid, Snapshot, Review, Receipt, Status } kind = Invalid;
  std::string child, request, state;
  Account accounts[3] = {};
  Pet pet = Pet::Fox;
  Offer offer = {};
  uint32_t revision = 0, seconds = 0;
  Bytes digest, challenge;
};

// One active request. A transport timeout always leads to a new nonce.
class Wire {
  Key &device, &server;
  Random rng;
  Bytes id, serverId, nonce;
  std::string uuid;
  Bytes wrap(const Bytes &payload);

public:
  Wire(Key &device, Key &server, Random rng) : device(device), server(server), rng(rng) {}
  bool configure(const Bytes &cardId);
  Bytes enrollment(const Bytes &grant);
  Bytes sync(uint32_t revision);
  Bytes decide(const Reply &review, Decision d);
  Bytes recover(const std::string &request);
  bool read(const Bytes &raw, Reply &out);
};
} // namespace pf
