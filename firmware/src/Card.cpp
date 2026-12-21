#include "Card.h"
namespace pf {
void Card::clearPin() {
  for (auto &d : digits)
    d = 0;
  for (auto &d : first)
    d = 0;
  parentHold = false;
  cursor = digit = 0;
  wrong = false;
}
void Card::start(uint32_t now) {
  failures = pin::attempts();
  coolSince = now;
  cooling = pin::cooldown();
  lock(now);
}
void Card::lock(uint32_t now) {
  clearPin();
  holding = armed = false;
  choice = Decision::None;
  touched = now;
  view = failures >= 5 ? View::Blocked : View::Globe;
}
bool Card::awake() const {
  return view == View::Wallet || view == View::Review || view == View::Checking ||
         view == View::CheckReceipt || view == View::Receipt || view == View::Declined ||
         view == View::Expired || view == View::Reversed || view == View::Pairing;
}
bool Card::blank(uint32_t now) const {
  return (view == View::Globe || view == View::Blocked) && now - touched >= 60000;
}
void Card::showSetupCode(char *out) const {
  for (int i = 0; i < ParentLength; i++)
    out[i] = view == View::Reveal ? char('0' + digits[i]) : ' ';
  out[ParentLength] = 0;
}
void Card::acceptDigit(uint32_t now) {
  digits[cursor++] = digit;
  digit = 0;
  if (cursor != digitCount())
    return;
  cursor = 0;
  if (view == View::Parent) {
    // Persist before checking. Rebooting during a cooldown starts a full wait.
    if (!pin::setCooldown(true)) {
      clearPin();
      view = View::StorageError;
      return;
    }
    cooling = true;
    coolSince = now;
    bool ok = pin::matchesParent(digits);
    clearPin();
    if (!ok) {
      view = View::Wait;
      return;
    }
    if (!pin::setCooldown(false)) {
      view = View::StorageError;
      return;
    }
    cooling = false;
    view = View::Choose;
    return;
  }
  if (view == View::Choose) {
    for (int i = 0; i < PinLength; ++i) {
      first[i] = digits[i];
      digits[i] = 0;
    }
    view = View::Repeat;
    return;
  }
  if (view == View::Repeat) {
    bool same = true;
    for (int i = 0; i < PinLength; ++i)
      same &= first[i] == digits[i];
    if (!same) {
      clearPin();
      wrong = true;
      view = View::Choose;
      return;
    }
    if (!pin::create(digits)) {
      clearPin();
      view = View::StorageError;
      return;
    }
  } else {
    // Charge the attempt before checking so a reboot cannot erase a failed try.
    if (!pin::record(++failures)) {
      clearPin();
      view = View::StorageError;
      return;
    }
    if (!pin::matches(digits)) {
      clearPin();
      wrong = true;
      if (failures >= 5)
        view = View::Blocked;
      return;
    }
  }
  clearPin();
  if (!pin::record(0)) {
    view = View::StorageError;
    return;
  }
  failures = 0;
  touched = now;
  view = pending ? View::CheckReceipt : View::Wallet;
}
bool Card::review(const Offer &q, uint32_t life, uint32_t now) {
  if (view != View::Wallet || pending || !life || life > 90000 || q.jar < 0 || q.jar >= 3 ||
      !q.amount || q.amount > 999999 || q.before > 999999999 || q.after > 999999999 ||
      (q.deposit ? q.before + q.amount != q.after : q.after + q.amount != q.before))
    return false;
  offer = q;
  view = View::Review;
  jar = q.jar;
  holding = armed = false; // require both buttons up after the offer arrives
  shownAt = touched = now;
  expiresIn = life;
  return true;
}
uint32_t Card::remaining(uint32_t now) const {
  uint32_t elapsed = now - shownAt;
  return elapsed >= expiresIn ? 0 : expiresIn - elapsed;
}
Decision Card::takeDecision() {
  auto d = choice;
  choice = Decision::None;
  return d;
}
void Card::result(View outcome, uint32_t now) {
  pending = outcome == View::CheckReceipt;
  if (awake()) {
    view = outcome;
    touched = now;
    armed = holding = false;
  }
}
void Card::tick(uint32_t now, bool a, bool b) {
  bool aDown = a && !prevA, bDown = b && !prevB, bUp = !b && prevB;
  prevA = a;
  prevB = b;
  if (view == View::StorageError)
    return;
  if (view == View::Wait && canReset(now)) {
    lock(now);
    return;
  }
  if (view == View::Review && !remaining(now)) {
    result(View::Expired, now);
    return;
  }
  if (view != View::Globe && view != View::Blocked && view != View::Review &&
      now - touched >= 30000) {
    lock(now);
    return;
  }
  if (aDown || bDown)
    touched = now;
  if (!armed) {
    if (!a && !b)
      armed = true;
    return;
  }
  if (a && b) {
    parentHold = armed = holding = false;
    return;
  }
  if (bDown)
    bSince = now;
  switch (view) {
  case View::Blocked:
  case View::Globe:
    if (bDown)
      parentHold = true;
    if (!b)
      parentHold = false;
    if (b && parentHold && now - bSince >= 3000 && pin::parentConfigured()) {
      clearPin();
      view = canReset(now) ? View::Parent : View::Wait;
      touched = now;
      armed = false;
    } else if (aDown && view == View::Globe) {
      if (!pin::parentConfigured()) {
        view = pin::generateParent(digits) ? View::Reveal : View::StorageError;
      } else
        view = pin::configured() ? View::Unlock : View::Choose;
      armed = false;
    }
    break;
  case View::Reveal:
    if (aDown) {
      holding = true;
      holdSince = now;
    }
    if (!a)
      holding = false;
    if (holding && now - holdSince >= 2000) {
      bool ok = pin::saveParent(digits);
      clearPin();
      armed = holding = false;
      view = ok ? View::Choose : View::StorageError;
    }
    break;
  case View::Parent:
  case View::Unlock:
  case View::Choose:
  case View::Repeat:
    if (bUp) {
      wrong = false;
      if (now - bSince >= 650) {
        if (!cursor)
          lock(now);
        else {
          digit = digits[--cursor];
          digits[cursor] = 0;
        }
      } else
        digit = (digit + 1) % 10;
    }
    if (aDown && !bUp) {
      wrong = false;
      acceptDigit(now);
      armed = false;
    }
    break;
  case View::Wallet:
    if (bDown)
      jar = (jar + 1) % 3;
    if (aDown)
      lock(now);
    break;
  case View::Review:
    if (bDown)
      choice = Decision::Decline;
    if (aDown) {
      holding = true;
      holdSince = now;
    }
    if (!a)
      holding = false;
    if (holding && now - holdSince >= 2000)
      choice = Decision::Accept;
    if (choice != Decision::None) {
      armed = holding = false;
      pending = true;
      view = View::Checking;
      touched = now;
    }
    break;
  case View::Receipt:
  case View::Declined:
  case View::Expired:
  case View::Reversed:
    if (aDown || bDown || now - touched >= 5000) {
      view = View::Wallet;
      armed = false;
    }
    break;
  case View::CheckReceipt:
    if (aDown)
      lock(now);
    break;
  default:
    break;
  }
}
} // namespace pf
