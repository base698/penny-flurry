import Foundation

enum Jar: String, CaseIterable, Identifiable {
    case spend = "Spend", grow = "Grow", give = "Give"
    var id: Self { self }
    var icon: String { switch self { case .spend: "bag"; case .grow: "leaf"; case .give: "heart" } }
    var rate: Int { switch self { case .spend: 2; case .grow: 6; case .give: 8 } }
    var rule: String { switch self { case .spend: "Anytime"; case .grow: "Every 30 days"; case .give: "For donations" } }
}

enum Action: String, Identifiable {
    case deposit = "Deposit", withdraw = "Withdraw"
    var id: Self { self }
}

func money(_ cents: Int) -> String {
    String(format: "$%d.%02d", cents / 100, cents % 100)
}

struct Ticket: Identifiable, Equatable {
    let id = UUID()
    let child: Int
    let jar: Jar
    let action: Action
    let amount: Int
    let before: Int
    let expiry: Date
    var after: Int { before + (action == .deposit ? amount : -amount) }
}

struct Demo {
    private(set) var amounts: [[Jar: Int]] = [
        [.spend: 4250, .grow: 8000, .give: 750],
        [.spend: 1825, .grow: 6500, .give: 1000]
    ]
    private(set) var nextGrow: [Int: Date] = [:]
    private(set) var pending: Ticket?
    private(set) var receipt: Ticket?
    private(set) var last: Ticket?

    func problem(child: Int, jar: Jar, action: Action, cents: Int, now: Date) -> String? {
        if pending != nil || receipt != nil { return "Finish the previous exchange first." }
        guard amounts.indices.contains(child), cents > 0 && cents <= 999999 else { return "Enter an amount from $0.01 to $9,999.99." }
        if action == .withdraw {
            if cents > amounts[child][jar, default: 0] { return "There isn’t enough in " + jar.rawValue + "." }
            if jar == .grow, let date = nextGrow[child], date > now {
                return "Grow unlocks " + date.formatted(date: .abbreviated, time: .shortened) + "."
            }
        }
        return nil
    }

    mutating func receive(child: Int, jar: Jar, cents: Int, now: Date) {
        guard problem(child: child, jar: jar, action: .deposit, cents: cents, now: now) == nil else { return }
        let deposit = Ticket(child: child, jar: jar, action: .deposit, amount: cents,
                             before: amounts[child][jar, default: 0], expiry: now)
        amounts[child][jar] = deposit.after
        last = deposit
    }

    mutating func start(child: Int, jar: Jar, action: Action, cents: Int, now: Date) {
        guard action == .withdraw else { return }
        guard problem(child: child, jar: jar, action: action, cents: cents, now: now) == nil else { return }
        pending = Ticket(child: child, jar: jar, action: action, amount: cents,
                         before: amounts[child][jar, default: 0], expiry: now.addingTimeInterval(90))
    }

    mutating func cancel() { pending = nil }
    mutating func approve(_ id: UUID, now: Date) {
        guard let t = pending, t.id == id else { return }
        pending = nil
        guard now < t.expiry else { return }
        amounts[t.child][t.jar] = t.after
        if t.jar == .grow && t.action == .withdraw { nextGrow[t.child] = now.addingTimeInterval(30 * 86400) }
        receipt = t
        last = t
    }
    mutating func exchanged() { receipt = nil }
}
