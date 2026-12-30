#include "Card.h"
namespace pf {
namespace {
constexpr uint16_t rgb(int r, int g, int b) {
  return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3);
}
constexpr uint16_t ink = rgb(9, 39, 47), pine = rgb(12, 69, 73), deep = rgb(14, 48, 64),
                   snowcap = rgb(246, 255, 239), ice = rgb(155, 224, 220),
                   lime = rgb(219, 251, 140), ember = rgb(255, 126, 49), berry = rgb(255, 141, 137),
                   sky = rgb(33, 96, 111);
constexpr char letters[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789$.%:-+/!? ";
// Five columns, low bit at the top of each glyph.
const uint8_t glyph[][5] = {
    {126, 9, 9, 9, 126},   {127, 73, 73, 73, 54}, {62, 65, 65, 65, 34},   {127, 65, 65, 34, 28},
    {127, 73, 73, 73, 65}, {127, 9, 9, 9, 1},     {62, 65, 73, 73, 122},  {127, 8, 8, 8, 127},
    {65, 65, 127, 65, 65}, {32, 64, 65, 63, 1},   {127, 8, 20, 34, 65},   {127, 64, 64, 64, 64},
    {127, 2, 12, 2, 127},  {127, 4, 8, 16, 127},  {62, 65, 65, 65, 62},   {127, 9, 9, 9, 6},
    {62, 65, 81, 33, 94},  {127, 9, 25, 41, 70},  {70, 73, 73, 73, 49},   {1, 1, 127, 1, 1},
    {63, 64, 64, 64, 63},  {31, 32, 64, 32, 31},  {127, 32, 24, 32, 127}, {99, 20, 8, 20, 99},
    {3, 4, 120, 4, 3},     {97, 81, 73, 69, 67},  {62, 81, 73, 69, 62},   {0, 66, 127, 64, 0},
    {98, 81, 73, 73, 70},  {34, 65, 73, 73, 54},  {24, 20, 18, 127, 16},  {39, 69, 69, 69, 57},
    {62, 73, 73, 73, 50},  {1, 113, 9, 5, 3},     {54, 73, 73, 73, 54},   {38, 73, 73, 73, 62},
    {36, 42, 127, 42, 18}, {0, 96, 96, 0, 0},     {99, 19, 8, 100, 99},   {0, 54, 54, 0, 0},
    {8, 8, 8, 8, 8},       {8, 8, 62, 8, 8},      {96, 16, 8, 4, 3},      {0, 0, 95, 0, 0},
    {2, 1, 81, 9, 6},      {0, 0, 0, 0, 0}};
const char *jars[] = {"SPEND", "GROW", "GIVE"};
int length(const char *s) {
  int n = 0;
  while (s[n])
    ++n;
  return n;
}
int fit(const char *s, int w, int preferred) {
  int scale = w / (length(s) * 6);
  return scale < preferred ? scale : preferred;
}
struct Amount {
  char buf[16];
  const char *s;
  Amount(uint32_t n) {
    char *p = buf + sizeof(buf);
    *--p = 0;
    *--p = '0' + n % 10;
    *--p = '0' + n / 10 % 10;
    *--p = '.';
    n /= 100;
    do {
      *--p = '0' + n % 10;
      n /= 10;
    } while (n);
    *--p = '$';
    s = p;
  }
};
int clamp(int v, int lo, int hi) { return v < lo ? lo : v > hi ? hi : v; }
} // namespace
void Screen::rect(int x, int y, int w, int h, uint16_t color) {
  int right = clamp(x + w, 0, W), bottom = clamp(y + h, 0, H);
  x = clamp(x, 0, W);
  for (int j = clamp(y, 0, H); j < bottom; j++)
    for (int i = x; i < right; i++)
      pixels[j * W + i] = color;
}
void Screen::disc(int x, int y, int r, uint16_t color) {
  int half = 0;
  for (int j = r; j >= 0; --j) {
    while ((half + 1) * (half + 1) + j * j <= r * r)
      ++half;
    rect(x - half, y - j, half * 2 + 1, 1, color);
    rect(x - half, y + j, half * 2 + 1, 1, color);
  }
}
void Screen::text(int x, int y, const char *s, int scale, uint16_t color) {
  for (; *s; ++s, x += scale * 6) {
    int n = 0;
    while (letters[n] && letters[n] != *s)
      ++n;
    if (!letters[n])
      continue;
    for (int i = 0; i < 5; i++)
      for (int j = 0; j < 7; j++)
        if (glyph[n][i] & (1 << j))
          rect(x + i * scale, y + j * scale, scale, scale, color);
  }
}
void Screen::center(int y, const char *s, int scale, uint16_t color) {
  text((W - (length(s) * 6 - 1) * scale) / 2, y, s, scale, color);
}
int Screen::random(int max) {
  seed = seed * 1664525u + 1013904223u;
  return (seed >> 8) % max;
}
int Screen::settled() const {
  int count = 0;
  for (auto &f : snow)
    if (f.settled)
      count++;
  return count;
}
void Screen::weather(uint32_t now, int tilt, bool shake) {
  // Integer sixteenths of a pixel, fixed 32 ms steps on the LCD and in Wasm.
  if (now - last < 32 && !shake && started)
    return;
  last = now;
  tilt = clamp(tilt, -100, 100);
  bool shift = tilt - lastTilt > 30 || lastTilt - tilt > 30;
  if (shift)
    lastTilt = tilt;
  int depth[27] = {};
  for (auto &f : snow) {
    if (!started) {
      f.x = (100 + random(41)) * 16;
      f.y = (25 + random(50)) * 16;
      f.vx = random(35) - 17;
      f.vy = 2 + random(8);
    }
    if (shake || shift) {
      f.settled = false;
      if (shake) {
        f.vx = random(139) - 69;
        f.vy = -65 - random(96);
      } else {
        f.vx = tilt / 3;
        f.vy = -random(16);
      }
    }
    if (f.settled)
      depth[(f.x / 16 - 80) / 3] += 2;
  }
  started = true;
  for (auto &f : snow) {
    if (f.settled)
      continue;
    f.vx += (tilt / 4 - f.vx) / 13;
    f.vy = clamp(f.vy + 2, -160, 17);
    f.y += f.vy;
    f.x += f.vx;
    // Reflect off the inside of the glass, then collect in columns on the snowbank.
    int dx = f.x - 120 * 16, dy = f.y - 58 * 16;
    constexpr int radius = 43 * 16;
    if (dx * dx + dy * dy > radius * radius) {
      int dot = dx * f.vx + dy * f.vy;
      if (dot > 0) {
        f.vx -= dx * dot / (radius * radius) * 3 / 2;
        f.vy -= dy * dot / (radius * radius) * 3 / 2;
      }
      while (dx * dx + dy * dy > radius * radius) {
        dx = dx * 98 / 100;
        dy = dy * 98 / 100;
      }
      f.x = 120 * 16 + dx;
      f.y = 58 * 16 + dy;
    }
    f.x = clamp(f.x, 80 * 16, 159 * 16);
    int bin = (f.x / 16 - 80) / 3;
    int x = f.x / 16 - 120;
    int floor = 91 - x * x / 86 - depth[bin];
    if (f.y >= floor * 16 && f.vy >= 0) {
      f.y = floor * 16;
      f.vx = f.vy = 0;
      f.settled = true;
      depth[bin] += 2;
    }
  }
}
void Screen::animal(int x, int y, int size, Pet pet, uint32_t now) {
  static const char *fox[] = {".##..........##.", ".#o#........#o#.", ".#wo#......#ow#.",
                              ".#wwo######oww#.", ".#oooooooooooo#.", "#oooooooooooooo#",
                              "#oooEooooooEooo#", "#woobooooooboow#", ".#wwwww##wwwww#.",
                              "..#wwwwwwwwww#..", "...##########...", "...#rrrrrrrr#...",
                              "...#oo#ww#oo#...", "...####ww####...", "....########...."};
  static const char *frog[] = {"................", "..####....####..", ".#wwww#..#wwww#.",
                               "#wwEEww##wwEEww#", "#wwEEwwwwwwEEww#", "#oooooooooooooo#",
                               "#obb#oooooo#bbo#", "#oooo######oooo#", ".#oooooooooooo#.",
                               "..#oooooooooo#..", "...##########...", "...#rrrrrrrr#...",
                               "..#ooo#ww#ooo#..", "..#####ww#####..", "....########...."};
  static const char *dragon[] = {"..#...#..#...#..", "..##.#o##o#.##..", "..#w#oooooo#w#..",
                                 "..#oooooooooo#..", "##oooooooooooo##", "#ooEooooooooEoo#",
                                 ".#obwwwwwwwwbo#.", "..#ww#wwww#ww#..", "..#wwwwwwwwww#..",
                                 "...#wwwwwwww#...", "...##########...", "...#rrrrrrrr#...",
                                 "..#ooo#ww#ooo#..", "..#####ww#####..", "....########...."};
  auto sprite = pet == Pet::Frog ? frog : pet == Pet::Dragon ? dragon : fox;
  uint16_t fur = pet == Pet::Frog ? lime : pet == Pet::Dragon ? rgb(167, 156, 255) : ember;
  bool blink = now % 3400 < 125;
  y -= ((now / 800) % 2) * size / 2;
  for (int row = 0; row < 15; row++)
    for (int col = 0; col < 16; col++) {
      char p = sprite[row][col];
      if (p == '.')
        continue;
      uint16_t color = p == 'o'   ? fur
                       : p == 'b' ? berry
                       : p == 'w' ? snowcap
                       : p == 'r' ? rgb(228, 61, 64)
                                  : ink;
      rect(x + col * size, y + row * size, size, size, color);
      if (p == 'E' && blink)
        rect(x + col * size, y + row * size, size, size - 1, pet == Pet::Frog ? snowcap : fur);
    }
}
// 8 x 8 solid pixel icons at double size: a shopping cart, a sprout in a pot, a heart.
void Screen::jarIcon(int x, int y, int jar) {
  static const char *icons[3][8] = {
      {"w.......", "ww......", ".woooooo", ".woooooo", "..wooooo", "..wwwwww", "........", "..ww..ww"},
      {"oo....oo", "ooo..ooo", ".oooooo.", "...oo...", "...oo...", "bbbbbbbb", ".bbbbbb.", ".bbbbbb."},
      {".oo..oo.", "oooooooo", "oooooooo", "oooooooo", ".oooooo.", "..oooo..", "...oo...", "........"}};
  uint16_t fill = jar == 2 ? berry : lime;
  for (int row = 0; row < 8; row++)
    for (int col = 0; col < 8; col++) {
      char p = icons[jar][row][col];
      if (p != '.')
        rect(x + col * 2, y + row * 2, 2, 2, p == 'o' ? fill : p == 'b' ? ember : snowcap);
    }
}
void Screen::battery(int x, int y, int percent, bool charging) {
  percent = clamp(percent, 0, 100);
  uint16_t level = charging ? lime : percent <= 15 ? berry : percent <= 35 ? ember : ice;
  rect(x, y, 20, 10, snowcap);
  rect(x + 1, y + 1, 18, 8, ink);
  rect(x + 20, y + 3, 2, 4, snowcap);
  rect(x + 2, y + 2, (16 * percent + 99) / 100, 6, level);
  if (charging)
    for (int i = 0; i < 4; i++) // A small lightning bolt across the gauge.
      rect(x + 11 - i, y + 1 + i * 2, 2, 2, ink);
  char label[5] = {}, *p = label;
  if (percent >= 100)
    *p++ = '1';
  if (percent >= 10)
    *p++ = char('0' + percent / 10 % 10);
  *p++ = char('0' + percent % 10);
  *p = '%';
  text(x + 25, y + 2, label, 1, ice);
}
void Screen::landscape(uint32_t now, Pet pet) {
  for (int y = 0; y < H; y++)
    rect(0, y, W, 1, rgb(13 + y / 4, 49 + y, 76 + y * 3 / 4));
  disc(197, 29, 13, rgb(255, 244, 182));
  disc(203, 24, 11, deep);
  auto tree = [&](int x, int y, int n, uint16_t col) {
    rect(x - 2, y - 12, 4, 14, col);
    for (int tier = 0; tier < 3; tier++)
      for (int i = 0; i < n + tier * 2; i++)
        rect(x - i, y - 4 * n + tier * n + i * 2, i * 2 + 1, 2, col);
  };
  for (int i = 0; i < 21; i++)
    tree((i * 97) % 246, 97 + (i % 4) * 3, 6 + (i * 5) % 8, sky);
  for (int i = 0; i < 14; i++)
    tree((i * 73) % 250, 111 + (i % 4) * 3, 7 + (i * 7) % 10, ink);
  for (int i = 0; i < W; i += 4)
    rect(i, 99 + ((i - 120) * (i - 120)) / 1300, 4, 40, ice);
  disc(120, 58, 50, ice);
  disc(120, 58, 48, sky);
  disc(120, 58, 45, deep);
  for (int i = -39; i <= 39; i++) {
    int y = 93 - i * i / 86;
    int bottom = 103 - i * i / 72;
    if (bottom > y)
      rect(120 + i, y, 1, bottom - y, ice);
  }
  for (int i = 0; i < 7; i++)
    rect(82 + i * 2, 36 - i * 2, 3, 4, snowcap);
  for (int i = 0; i < 37; i++) {
    int x = (i * 71) % W, y = (i * i * 37) % 89;
    if (x > 66 && x < 174)
      continue;
    rect(x, y, 2, 2, snowcap);
    if (i % 5 == 0) {
      rect(x - 2, y, 6, 2, ice);
      rect(x, y - 2, 2, 6, ice);
    }
  }
  animal(88, 27, 4, pet, now);
  for (int i = 0; i < 56; i++) {
    auto &f = snow[i];
    int x = f.x / 16, y = f.y / 16;
    rect(x, y, f.settled ? 3 : 2, 2, i % 4 ? snowcap : ice);
    if (!f.settled && i % 9 == 0) {
      rect(x - 1, y, 4, 2, ice);
      rect(x, y - 1, 2, 4, ice);
    }
  }
  rect(83, 97, 74, 8, ink);
  rect(78, 103, 84, 5, ink);
  rect(87, 98, 66, 3, lime);
  rect(0, 110, W, 25, ink);
  center(116, "A UNLOCK", 2, lime);
}
void Screen::fingerprint(const char *hex, bool approve) {
  rect(0, 0, W, H, ink);
  center(5, approve ? "VERIFY PI KEY" : "CARD KEY", 2, ice);
  for (int i = 0; i < 4; i++) {
    char row[17] = {};
    for (int j = 0; j < 16; j++)
      row[j] = hex[i * 16 + j];
    center(27 + i * 20, row, 2, snowcap);
  }
  center(116, approve ? "B CANCEL    A PAIR" : "USB SETUP / B EXIT", 2, lime);
}
void Screen::render(const Card &c, uint32_t now, int tilt, bool shake) {
  weather(now, tilt, shake);
  rect(0, 0, W, H, ink);
  if (c.blank(now)) {
    rect(0, 0, W, H, 0);
    return;
  }
  switch (c.view) {
  case View::Globe:
    landscape(now, c.pet);
    break;
  case View::Reveal: {
    char code[ParentLength + 1];
    c.showSetupCode(code);
    center(9, "PARENT RESET CODE", 2, ice);
    center(38, code, 4, lime);
    center(83, "SAVE PRIVATELY", 2, snowcap);
    center(111, "SAVED? HOLD A 2S", 2, ice);
    break;
  }
  case View::Wait:
    center(44, "PLEASE WAIT", 2, berry);
    center(80, "TRY AGAIN IN 30S", 2, snowcap);
    break;
  case View::Parent:
  case View::Unlock:
  case View::Choose:
  case View::Repeat: {
    center(9,
           c.view == View::Parent   ? "PARENT CODE"
           : c.wrong                ? (c.view == View::Choose ? "PINS DIFFER" : "TRY AGAIN")
           : c.view == View::Unlock ? "ENTER PIN"
           : c.view == View::Choose ? "CHOOSE PIN"
                                    : "REPEAT PIN",
           2, c.wrong ? berry : ice);
    int count = c.digitCount(), step = count == ParentLength ? 28 : 52;
    for (int i = 0; i < count; i++) {
      int x = (W - count * step) / 2 + step * i + step / 2;
      rect(x - step / 2 + 2, 34, step - 4, 49, i == c.cursor ? lime : sky);
      if (i < c.cursor)
        disc(x, 58, 5, snowcap);
      if (i == c.cursor) {
        char s[] = {char('0' + c.digit), 0};
        int scale = count == ParentLength ? 4 : 5;
        text(x - 5 * scale / 2, 59 - 7 * scale / 2, s, scale, ink);
      }
    }
    center(92, "B NEXT   A SET", 2, snowcap);
    center(117, "HOLD B TO GO BACK", 1, ice);
    break;
  }
  case View::Wallet: {
    rect(0, 0, W, 24, pine);
    jarIcon(6, 4, c.jar);
    text(28, 5, jars[c.jar], 2, lime);
    if (c.battery >= 0)
      battery(128, 7, c.battery, c.charging);
    text(196, 9, c.connected ? "ONLINE" : "OFFLINE", 1, ice);
    if (c.synced) {
      Amount m(c.accounts[c.jar].cents);
      int scale = fit(m.s, 155, 4);
      text(10, 55 - scale * 3, m.s, scale, snowcap);
      uint32_t bps = c.accounts[c.jar].bps;
      char rate[] = {char('0' + bps / 10000),
                     char('0' + bps / 1000 % 10),
                     char('0' + bps / 100 % 10),
                     '.',
                     char('0' + bps / 10 % 10),
                     char('0' + bps % 10),
                     '%',
                     0};
      text(11, 81, rate + (bps < 1000 ? 2 : bps < 10000 ? 1 : 0), 1, ice);
      text(59, 81,
           c.jar == 2                         ? "FOR DONATIONS"
           : c.accounts[c.jar].nextWithdrawal ? "TIME LOCK"
                                              : "YEARLY",
           1, ice);
    } else
      text(12, 53, "WAITING...", 2, ice);
    animal(171, 34, 4, c.pet, now);
    rect(0, 106, W, 29, pine);
    center(114, "B NEXT   A LOCK", 2, lime);
    break;
  }
  case View::Review: {
    auto &q = c.offer;
    int sec = (c.remaining(now) + 999) / 1000;
    char t[] = {char('0' + sec / 10), char('0' + sec % 10), 'S', 0};
    text(6, 5, q.deposit ? "PUT IN" : "TAKE OUT", 2, lime);
    jarIcon(112, 4, q.jar);
    text(132, 5, jars[q.jar], 2, ice);
    text(199, 5, t, 2, berry);
    Amount amount(q.amount), before(q.before), after(q.after);
    center(28, amount.s, fit(amount.s, 230, 4), snowcap);
    int scale = length(before.s) + length(after.s) > 16 ? 1 : 2;
    text(5, 67, before.s, scale, ice);
    rect(111, 73, 15, 2, lime);
    for (int i = 0; i < 5; i++)
      rect(126 - i, 73 - i, 2, 2 + i * 2, lime);
    text(236 - (length(after.s) * 6 - 1) * scale, 67, after.s, scale, snowcap);
    rect(6, 91, 228, 7, sky);
    if (c.holding)
      rect(6, 91, (now - c.holdSince) * 228 / 2000, 7, lime);
    center(109, "B NO   HOLD A 2S", 2, lime);
    break;
  }
  case View::Receipt: {
    center(12, c.offer.deposit ? "DEPOSIT" : "APPROVED", 2, lime);
    Amount m(c.offer.after);
    center(43, m.s, fit(m.s, 226, 4), snowcap);
    center(84, "NEW BALANCE", 1, ice);
    center(111, "A DONE", 2, lime);
    break;
  }
  default: {
    const char *title = "CHECK RECEIPT", *sub = "A LOCK";
    switch (c.view) {
    case View::Checking:
      title = "SENDING...";
      sub = "WAIT FOR RECEIPT";
      break;
    case View::Declined:
      title = "DECLINED";
      sub = "A DONE";
      break;
    case View::Expired:
      title = "OFFER ENDED";
      sub = "A DONE";
      break;
    case View::Blocked:
      title = "PIN LOCKED";
      sub = "ASK A PARENT";
      break;
    case View::StorageError:
      title = "STORAGE ERROR";
      sub = "ASK A PARENT";
      break;
    case View::Reversed:
      title = "REVERSED";
      sub = "A DONE";
      break;
    default:
      break;
    }
    center(40, title, 2, berry);
    center(82, sub, 2, ice);
    break;
  }
  }
}
} // namespace pf
