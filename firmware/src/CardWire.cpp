#include "CardWire.h"
#include <algorithm>
#include <cstring>
#include <mbedtls/ecdsa.h>
#include <mbedtls/sha256.h>

namespace pf {
Bytes hash256(const Bytes &in) {
  Bytes digest(32);
  if (mbedtls_sha256_ret(in.data(), in.size(), digest.data(), 0))
    return {};
  return digest;
}
std::string hex(const Bytes &v) {
  const char *digits = "0123456789abcdef";
  std::string s;
  for (auto byte : v) {
    s += digits[byte >> 4];
    s += digits[byte & 15];
  }
  return s;
}
bool Key::generate(Random rng) {
  return !mbedtls_pk_setup(&key, mbedtls_pk_info_from_type(MBEDTLS_PK_ECKEY)) &&
         !mbedtls_ecp_gen_key(MBEDTLS_ECP_DP_SECP256R1, mbedtls_pk_ec(key), rng, nullptr);
}
bool Key::load(const Bytes &data, bool secret) {
  if (data.empty() || data.size() > 256)
    return false;
  int err = secret ? mbedtls_pk_parse_key(&key, data.data(), data.size(), nullptr, 0)
                   : mbedtls_pk_parse_public_key(&key, data.data(), data.size());
  return !err && mbedtls_pk_can_do(&key, MBEDTLS_PK_ECDSA) &&
         mbedtls_pk_ec(key)->grp.id == MBEDTLS_ECP_DP_SECP256R1 &&
         !mbedtls_ecp_check_pubkey(&mbedtls_pk_ec(key)->grp, &mbedtls_pk_ec(key)->Q) &&
         der(secret) == data;
}
Bytes Key::der(bool secret) {
  uint8_t buf[256];
  int n = secret ? mbedtls_pk_write_key_der(&key, buf, sizeof buf)
                 : mbedtls_pk_write_pubkey_der(&key, buf, sizeof buf);
  if (n <= 0)
    return {};
  return Bytes(buf + sizeof buf - n, buf + sizeof buf);
}
Bytes Key::sign(const Bytes &message, Random rng) {
  auto ec = mbedtls_pk_ec(key);
  Bytes digest = hash256(message), signature(64);
  if (!ec || digest.size() != 32)
    return {};
  mbedtls_mpi r, s;
  mbedtls_mpi_init(&r);
  mbedtls_mpi_init(&s);
  int err = mbedtls_ecdsa_sign(&ec->grp, &r, &s, &ec->d, digest.data(), 32, rng, nullptr) ||
            mbedtls_mpi_write_binary(&r, signature.data(), 32) ||
            mbedtls_mpi_write_binary(&s, signature.data() + 32, 32);
  mbedtls_mpi_free(&r);
  mbedtls_mpi_free(&s);
  return err ? Bytes{} : signature;
}
bool Key::verify(const Bytes &message, const Bytes &signature) {
  auto ec = mbedtls_pk_ec(key);
  Bytes digest = hash256(message);
  if (!ec || signature.size() != 64 || digest.size() != 32)
    return false;
  mbedtls_mpi r, s;
  mbedtls_mpi_init(&r);
  mbedtls_mpi_init(&s);
  int err = mbedtls_mpi_read_binary(&r, signature.data(), 32) ||
            mbedtls_mpi_read_binary(&s, signature.data() + 32, 32) ||
            mbedtls_ecdsa_verify(&ec->grp, digest.data(), 32, &ec->Q, &r, &s);
  mbedtls_mpi_free(&r);
  mbedtls_mpi_free(&s);
  return !err;
}
namespace {
// PF-1 uses a small, fixed-order subset of deterministic CBOR. Every map is
// consumed in full, in canonical field order, with definite sizes.
struct Writer {
  Bytes buf;
  void head(uint8_t major, uint32_t n) {
    if (n < 24) {
      buf.push_back(major + n);
      return;
    }
    int count = n < 256 ? 1 : n < 65536 ? 2 : 4;
    buf.push_back(major + (count == 1 ? 24 : count == 2 ? 25 : 26));
    while (count)
      buf.push_back(n >> (8 * --count));
  }
  void text(const std::string &s) {
    head(0x60, s.size());
    buf.insert(buf.end(), s.begin(), s.end());
  }
  void bytes(const Bytes &v) {
    head(0x40, v.size());
    buf.insert(buf.end(), v.begin(), v.end());
  }
  void common(int count, const char *kind, const Bytes &nonce, const std::string &card) {
    head(0xa0, count);
    text("v");
    head(0, 1);
    text("kind");
    text(kind);
    text("nonce");
    bytes(nonce);
    text("cardId");
    text(card);
  }
};
Bytes headers(const Bytes &id) {
  Writer w;
  w.buf = {0xa2, 1, 0x26, 4};
  w.bytes(id);
  return w.buf;
}
Bytes signingInput(const Bytes &h, const Bytes &p) {
  Writer w;
  w.buf = {0x84};
  w.text("Signature1");
  w.bytes(h);
  w.bytes({});
  w.bytes(p);
  return w.buf;
}
bool validUuid(const std::string &s) {
  if (s.size() != 36)
    return false;
  for (size_t i = 0; i < s.size(); i++) {
    char c = s[i];
    if (i == 8 || i == 13 || i == 18 || i == 23) {
      if (c != '-')
        return false;
    } else if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f'))
      return false;
  }
  return true;
}
struct Reader {
  const Bytes &data;
  size_t i = 0;
  bool ok = true;
  explicit Reader(const Bytes &b) : data(b) {}
  uint8_t take() {
    if (!ok || i >= data.size()) {
      ok = false;
      return 0;
    }
    return data[i++];
  }
  bool match(uint8_t v) { return ok && i < data.size() && data[i] == v; }
  uint32_t head(uint8_t major) {
    uint8_t t = take(), n = t & 31;
    if ((t & 0xe0) != major || n > 26) {
      ok = false;
      return 0;
    }
    if (n < 24)
      return n;
    int len = 1 << (n - 24);
    uint32_t v = 0;
    while (len--)
      v = (v << 8) | take();
    if (v < (n == 24 ? 24u : n == 25 ? 256u : 65536u))
      ok = false;
    return v;
  }
  uint32_t number(uint32_t limit = 0xffffffffu) {
    auto n = head(0);
    if (n > limit)
      ok = false;
    return n;
  }
  Bytes bytes() {
    uint32_t n = head(0x40);
    if (!ok || n > data.size() - i) {
      ok = false;
      return {};
    }
    i += n;
    return Bytes(data.begin() + i - n, data.begin() + i);
  }
  std::string text() {
    uint32_t n = head(0x60);
    if (!ok || n > data.size() - i || n > 128) {
      ok = false;
      return "";
    }
    i += n;
    return std::string(data.begin() + i - n, data.begin() + i);
  }
  void field(const char *name) {
    if (text() != name)
      ok = false;
  }
  std::string id() {
    auto v = text();
    if (!validUuid(v))
      ok = false;
    return v;
  }
  int jar() {
    auto j = text();
    if (j == "spend")
      return 0;
    if (j == "grow")
      return 1;
    if (j != "give")
      ok = false;
    return 2;
  }
  bool done() { return ok && i == data.size(); }
};
bool decode(const Bytes &payload, const Bytes &nonce, const std::string &card, Reply &out) {
  Reader r(payload);
  auto size = r.head(0xa0);
  r.field("v");
  if (r.number() != 1)
    return false;
  bool snapshot = size == 9 || size == 10, status = size == 8;
  if (snapshot) {
    r.field("pet");
    if (r.head(0xa0) != 4)
      return false;
    r.field("color");
    r.text();
    r.field("species");
    auto p = r.text();
    if (p == "frog")
      out.pet = Pet::Frog;
    else if (p == "dragon")
      out.pet = Pet::Dragon;
    else if (p != "fox")
      return false;
    r.field("nickname");
    r.text();
    r.field("accessory");
    r.text();
  }
  std::string code;
  if (status) {
    r.field("code");
    code = r.text();
  }
  r.field("kind");
  auto kind = r.text();
  r.field("nonce");
  if (r.bytes() != nonce)
    return false;
  if (status || size == 15) {
    r.field("state");
    out.state = r.text();
  }
  r.field("cardId");
  if (r.id() != card)
    return false;
  if (snapshot && kind == "snapshot") {
    r.field("childId");
    out.child = r.id();
    r.field("accounts");
    if (r.head(0x80) != 3)
      return false;
    int seen = 0;
    for (int k = 0; k < 3; k++) {
      if (r.head(0xa0) != 4)
        return false;
      r.field("account");
      int jar = r.jar();
      seen |= 1 << jar;
      auto &a = out.accounts[jar];
      r.field("annualBps");
      a.bps = r.number(10000);
      r.field("balanceCents");
      a.cents = r.number(999999999);
      r.field("nextWithdrawalAt");
      if (r.match(0xf6))
        r.take();
      else
        a.nextWithdrawal = r.number();
    }
    if (seen != 7)
      return false;
    if (size == 10) {
      r.field("external");
      if (r.head(0xa0) != 2)
        return false;
      r.field("asOf");
      r.text();
      r.field("balanceCents");
      r.number(999999999);
    }
    r.field("revision");
    out.revision = r.number();
    r.field("serverTime");
    r.number();
    out.kind = Reply::Snapshot;
  } else if (status && kind == "status") {
    r.field("requestId");
    out.request = r.id();
    r.field("serverTime");
    r.number();
    if (out.state == "posted" ? code != "recover" : code != out.state)
      return false;
    out.kind = Reply::Status;
  } else {
    bool review = size == 16 && kind == "offer";
    if (!review && !(size == 15 && kind == "receipt"))
      return false;
    auto &q = out.offer;
    r.field("account");
    q.jar = r.jar();
    r.field("childId");
    out.child = r.id();
    if (!review) {
      r.field("postedAt");
      r.number();
    }
    r.field("revision");
    out.revision = r.number();
    if (review) {
      r.field("challenge");
      out.challenge = r.bytes();
      if (out.challenge.size() != 16)
        return false;
    }
    r.field("direction");
    auto d = r.text();
    if (d != "withdraw" && d != "deposit")
      return false;
    q.deposit = d == "deposit";
    uint32_t expiry = 0;
    if (review) {
      r.field("expiresAt");
      expiry = r.number();
    } else {
      r.field("receiptId");
      r.id();
    }
    r.field("requestId");
    out.request = r.id();
    r.field("afterCents");
    q.after = r.number(999999999);
    r.field("serverTime");
    auto now = r.number();
    r.field("amountCents");
    q.amount = r.number(999999);
    if (!q.amount)
      return false;
    if (review) {
      r.field("beforeCents");
      q.before = r.number(999999999);
      r.field("policyVersion");
      if (r.number() != out.revision)
        return false;
      if (expiry <= now || expiry - now > 90)
        return false;
      out.seconds = expiry - now;
      out.kind = Reply::Review;
    } else
      out.kind = Reply::Receipt;
  }
  return r.done();
}
} // namespace
bool Wire::configure(const Bytes &cardId) {
  if (cardId.size() != 16)
    return false;
  id = cardId;
  auto h = hex(id);
  uuid = h.substr(0, 8) + "-" + h.substr(8, 4) + "-" + h.substr(12, 4) + "-" + h.substr(16, 4) +
         "-" + h.substr(20);
  auto pub = server.der();
  if (pub.empty())
    return false;
  serverId = hash256(pub);
  if (serverId.size() != 32)
    return false;
  serverId.resize(16);
  return true;
}
Bytes Wire::enrollment(const Bytes &grant) {
  if (grant.size() != 48)
    return {};
  const char domain[] = "PF-1 enrollment";
  Bytes message(domain, domain + sizeof domain);
  message.insert(message.end(), grant.begin(), grant.end());
  return device.sign(message, rng);
}
Bytes Wire::wrap(const Bytes &payload) {
  if (id.size() != 16)
    return {};
  auto h = headers(id), sig = device.sign(signingInput(h, payload), rng);
  if (sig.size() != 64)
    return {};
  Writer w;
  w.buf = {0xd2, 0x84};
  w.bytes(h);
  w.buf.push_back(0xa0);
  w.bytes(payload);
  w.bytes(sig);
  return w.buf;
}
Bytes Wire::sync(uint32_t revision) {
  nonce.resize(16);
  if (rng(nullptr, nonce.data(), 16))
    return {};
  Writer w;
  w.common(5, "sync", nonce, uuid);
  w.text("lastRevision");
  w.head(0, revision);
  return wrap(w.buf);
}
Bytes Wire::decide(const Reply &r, Decision d) {
  if (r.kind != Reply::Review || d == Decision::None || !validUuid(r.request) ||
      r.digest.size() != 32 || r.challenge.size() != 16)
    return {};
  nonce.resize(16);
  if (rng(nullptr, nonce.data(), 16))
    return {};
  Writer w;
  w.common(8, "decide", nonce, uuid);
  w.text("digest");
  w.bytes(r.digest);
  w.text("decision");
  w.text(d == Decision::Accept ? "accept" : "decline");
  w.text("challenge");
  w.bytes(r.challenge);
  w.text("requestId");
  w.text(r.request);
  return wrap(w.buf);
}
Bytes Wire::recover(const std::string &request) {
  if (!validUuid(request))
    return {};
  nonce.resize(16);
  if (rng(nullptr, nonce.data(), 16))
    return {};
  Writer w;
  w.common(5, "recover", nonce, uuid);
  w.text("requestId");
  w.text(request);
  return wrap(w.buf);
}
bool Wire::read(const Bytes &raw, Reply &out) {
  if (raw.empty() || raw.size() > 4096 || nonce.size() != 16)
    return false;
  Reader r(raw);
  if (r.take() != 0xd2 || r.take() != 0x84)
    return false;
  auto h = r.bytes();
  if (h != headers(serverId) || r.take() != 0xa0)
    return false;
  auto payload = r.bytes(), sig = r.bytes();
  if (!r.done() || !server.verify(signingInput(h, payload), sig))
    return false;
  Reply decoded;
  if (!decode(payload, nonce, uuid, decoded))
    return false;
  if (decoded.kind == Reply::Review)
    decoded.digest = hash256(raw);
  nonce.clear();
  out = decoded;
  return true;
}
} // namespace pf
