import Foundation

let instant = Date(timeIntervalSince1970: 1000)
var demo = Demo()
func offer(_ n: Int, _ j: Jar, _ action: Action, _ amount: Int) {
    demo.start(child: n, jar: j, action: action, cents: amount, now: instant)
}
let initial = demo.amounts
offer(0, .spend, .withdraw, 4251)
precondition(demo.pending == nil)
offer(0, .spend, .deposit, 0)
precondition(demo.pending == nil)
offer(0, .grow, .withdraw, 500)
demo.cancel()
precondition(demo.amounts == initial && demo.nextGrow.isEmpty)
offer(1, .spend, .deposit, 100)
demo.approve(demo.pending!.id, now: instant.addingTimeInterval(90))
precondition(demo.amounts == initial && demo.receipt == nil)
offer(0, .grow, .withdraw, 500)
let ticket = demo.pending!
demo.approve(UUID(), now: instant)
precondition(demo.pending == ticket)
demo.approve(ticket.id, now: instant)
demo.approve(ticket.id, now: instant)
precondition(demo.receipt?.after == 7500 && demo.amounts[0][.grow] == 7500 && demo.amounts[1] == initial[1])
offer(1, .give, .deposit, 123)
precondition(demo.pending == nil)
demo.exchanged()
let unlock = instant.addingTimeInterval(30 * 86400)
precondition(demo.problem(child: 0, jar: .grow, action: .withdraw, cents: 1, now: unlock.addingTimeInterval(-1)) != nil)
precondition(demo.problem(child: 0, jar: .grow, action: .withdraw, cents: 1, now: unlock) == nil)
precondition(demo.problem(child: 1, jar: .grow, action: .withdraw, cents: 1, now: instant) == nil)
offer(1, .give, .deposit, 123)
demo.approve(demo.pending!.id, now: instant)
precondition(money(demo.receipt!.after) == "$11.23")
print("PASS demo: invalid, cancel, expiry, wrong ID, replay, unresolved cash, isolation, Grow boundary, deposit")
for _ in 0..<100 {
    let ping = Probe.ping()
    let pong = Probe.pong(ping)!
    precondition(pong.count == 20 && ping.dropFirst(4) == pong.dropFirst(4))
    precondition(Probe.pong(pong) == nil && Probe.pong(ping.dropLast()) == nil)
    precondition(Probe.pong(ping + Data([0])) == nil && Probe.pong(Probe.ping()) != pong)
}
print("PASS diagnostic: 100 random echo round trips in memory, with malformed and replay checks")
