#include "Session.h"
namespace pf {
void Session::restore(uint32_t rev, const std::string &rid) {
  revision = rev;
  pending = rid;
  ui.pending = !pending.empty();
}
bool Session::save(uint32_t rev, const std::string &rid) {
  if (rev < revision)
    return false;
  if ((revision != rev || pending != rid) && !persist(rev, rid)) {
    ui.view = View::StorageError;
    return false;
  }
  restore(rev, rid);
  return true;
}
void Session::disconnect(uint32_t now) {
  ui.connected = false;
  waiting = false;
  if (!pending.empty() && ui.view == View::Checking)
    ui.result(View::CheckReceipt, now);
  waitAt = now;
  backoff = backoff < 2000 ? 2000 : backoff < 16000 ? backoff * 2 : 16000;
}
Bytes Session::poll(uint32_t now) {
  if (!ui.awake() || ui.view == View::Pairing) {
    waiting = false;
    return {};
  }
  if (waiting) {
    if (now - started > 8500)
      disconnect(now);
    return {};
  }
  auto d = ui.takeDecision();
  Bytes packet;
  if (d != Decision::None) {
    if (review.kind != Reply::Review || !ui.remaining(now)) {
      ui.result(View::Expired, now);
      return {};
    }
    if (!save(revision, review.request))
      return {};
    packet = wire.decide(review, d);
  } else {
    if ((ui.view != View::Wallet && ui.view != View::CheckReceipt) || now - waitAt < backoff)
      return {};
    packet = pending.empty() ? wire.sync(revision) : wire.recover(pending);
  }
  if (packet.empty()) {
    disconnect(now);
    return {};
  }
  waiting = true;
  started = now;
  return packet;
}
bool Session::receive(const Bytes &frame, uint32_t now) {
  if (!ui.awake() || !waiting || now - started > 8500)
    return false;
  Reply r;
  if (!wire.read(frame, r))
    return false;
  waiting = false;
  waitAt = now;
  backoff = 2000;
  if (!r.child.empty() && !child.empty() && child != r.child)
    return false;
  if (r.revision && r.revision < revision)
    return false;
  if (!pending.empty() && r.request != pending)
    return false;
  if (r.kind == Reply::Snapshot) {
    if (!pending.empty() || !save(r.revision, ""))
      return false;
    child = r.child;
    for (int i = 0; i < 3; i++)
      ui.accounts[i] = r.accounts[i];
    ui.synced = true;
    ui.pet = r.pet;
    completed.clear();
  } else if (r.kind == Reply::Review) {
    // Subtract the full round trip. A slow link must never extend a quote.
    uint32_t life = r.seconds * 1000, elapsed = now - started;
    if (!pending.empty() || life <= elapsed || !save(r.revision, ""))
      return false;
    if (!ui.review(r.offer, life - elapsed, now))
      return false;
    child = r.child;
    review = r;
  } else if (r.kind == Reply::Receipt) {
    if (pending.empty() || (r.state != "posted" && r.state != "exchanged" && r.state != "reversed"))
      return false;
    if (review.request == pending &&
        (r.offer.amount != review.offer.amount || r.offer.jar != review.offer.jar ||
         r.offer.after != review.offer.after || r.offer.deposit != review.offer.deposit))
      return false;
    if (!save(r.revision, ""))
      return false;
    if (r.state != "reversed" && r.request != completed)
      ui.chime = true; // Both sides agreed: the card signed and the ledger posted.
    completed = r.request;
    ui.offer = r.offer;
    if (r.state == "reversed")
      ui.synced = false;
    else
      ui.accounts[r.offer.jar].cents = r.offer.after;
    ui.result(r.state == "reversed" ? View::Reversed : View::Receipt, now);
    backoff = 0;
  } else if (r.kind == Reply::Status) {
    if (r.state == "posted") {
      if (r.request != completed) {
        if (!save(revision, r.request))
          return false;
        ui.result(View::CheckReceipt, now);
        backoff = 0;
      }
    } else if (!pending.empty() && r.state == "requested") {
      // The server hasn't seen the decision. Wait for a terminal result.
      if (ui.view != View::CheckReceipt)
        ui.result(View::CheckReceipt, now);
    } else if (!pending.empty() && (r.state == "declined" || r.state == "cancelled" ||
                                    r.state == "stale" || r.state == "expired")) {
      if (!save(revision, ""))
        return false;
      ui.result(r.state == "declined" ? View::Declined : View::Expired, now);
    } else
      return false;
  } else
    return false;
  ui.connected = true;
  return true;
}
} // namespace pf
