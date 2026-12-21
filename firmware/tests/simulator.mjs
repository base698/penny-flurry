import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const module = new WebAssembly.Module(
  readFileSync(new URL("../../.build/stick/card.wasm", import.meta.url)),
);
assert.equal(WebAssembly.Module.imports(module).length, 0);
const s = new WebAssembly.Instance(module).exports;
s.__wasm_call_ctors();
let now = 0;
function tick(button = 0, dt = 40, shake = 0, tilt = 0) {
  s.frame((now += dt), button, tilt, shake);
}
function press(button, hold = 60) {
  tick(button);
  tick(button, hold);
  tick();
}
function digits(value) {
  for (const d of value) {
    for (let i = 0; i < Number(d); i++) press(2);
    press(1);
  }
}
function unlock(pin = "123") {
  press(1);
  digits(pin);
  tick();
}
function state(value) {
  assert.equal(s.state(), value);
}
s.reset(now);
state(0);
for (let i = 0; i < 140; i++) tick();
assert.equal(s.settled(), 56);
for (const tilt of [0, -100, 100, 0]) {
  tick(0, 40, 1, tilt);
  assert.equal(s.settled(), 0);
  for (let i = 0; i < 250; i++) tick(0, 36, 0, tilt);
  assert.equal(s.settled(), 56);
}
for (let n = 1; n <= 5; n++) {
  if (n === 1) press(1);
  digits("000");
  assert.equal(s.tries(), n);
}
state(4);
press(1);
state(4);
press(2, 3001);
state(16);
digits("11111111");
state(17);
tick(0, 30001);
state(4);
tick();
press(2, 3001);
state(16);
digits("24681357");
state(2);
digits("742");
state(3);
digits("702");
state(2);
digits("742");
digits("742");
state(5);
assert.equal(s.tries(), 0);
press(1);
state(0);
tick();
unlock();
state(1);
digits("742");
state(5);
tick(0, 30001);
state(0);
s.reset(now);
assert.equal(s.request(now, 0, 500, 0, 0), 1);
tick();
state(0);
unlock();
state(6);
tick(0, 50, 1);
state(6);
press(1, 1999);
state(6);
press(2);
state(7);
tick(0, 401);
state(9);
assert.equal(s.balance(0), 4250);
tick(0, 5100);
tick();
state(5);
assert.equal(s.request(now, 0, 500, 0, 1), 1);
tick(1);
tick(1, 2300);
state(6);
tick();
press(1, 2000);
state(7);
tick(0, 600);
state(11);
tick(0, 3500);
state(8);
assert.equal(s.balance(0), 3750);
tick(0, 5500);
tick();
state(5);
assert.equal(s.request(now, 2, 25, 1, 0), 1);
assert.equal(s.balance(2), 775);
assert.equal(s.request(now, 2, 800, 0, 0), -1);
assert.equal(s.request(now, 0, 300, 0, 0), 1);
tick();
tick();
tick(1, 89000);
tick(1, 2000);
state(10);
assert.equal(s.balance(0), 3750);
console.log(
  "PASS Wasm: snow settles, lockout, shared-code reset, PIN replacement, expiry, short and fresh holds, lost receipt, parent deposit.",
);
