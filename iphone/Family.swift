import Foundation

struct Family: Decodable {
    let actorId: String
    let children: [Child]
}
struct Child: Decodable, Identifiable {
    let childId, displayName: String
    let revision: Int
    let accounts: [Account]
    let unresolved: LedgerExchange?
    var id: String { childId }
    var total: Int { accounts.reduce(0) { $0 + $1.balanceCents } }
}
struct Account: Decodable, Identifiable {
    let account: String
    let balanceCents, annualBps, windowSeconds: Int
    let donationsOnly: Bool
    let nextWithdrawalAt: Date?
    var id: String { account }
    var rule: String {
        if let date = nextWithdrawalAt {
            return "Available " + date.formatted(date: .abbreviated, time: .shortened)
        }
        if donationsOnly { return "For donations" }
        return windowSeconds > 0 ? "Every \(windowSeconds / 86400) days" : "Anytime"
    }
}
struct Details: Decodable {
    struct Profile: Decodable {
        struct Snapshot: Decodable {
            let balanceCents: Int
            let asOf: String
        }
        let species: String
        let external: Snapshot?
    }
    let profile: Profile
    struct Entry: Decodable {
        let kind, account, day, reason: String
        let cents: Double
    }
    let history: [Entry]
    let rehearsal: Bool
    let cardId: String?
    var pet: Int { profile.species == "dragon" ? 2 : profile.species == "frog" ? 1 : 0 }
}
/// Cash a parent already received (deposit) or handed over (withdrawal, no card needed).
struct CashDeposit {
    let child: Child
    let jar: Account
    let cents: Int
    let note: String
    var withdraw = false

    var path: String { withdraw ? "api/v1/withdrawals" : "api/v1/deposits" }
    var after: Int { jar.balanceCents + (withdraw ? -cents : cents) }

    var body: [String: Any] {
        [
            "childId": child.id, "account": jar.id, "amountCents": cents,
            "revision": child.revision, withdraw ? "cashGiven" : "cashReceived": true, "note": note,
        ]
    }

    struct Receipt: Decodable {
        let receiptId, childId, account, direction, state: String
        let amountCents, afterCents: Int
    }

    func matches(_ receipt: Receipt) -> Bool {
        receipt.childId == child.id && receipt.account == jar.id && receipt.amountCents == cents
            && receipt.direction == (withdraw ? "withdraw" : "deposit") && receipt.state == "exchanged"
            && receipt.afterCents == after
    }
}
struct LedgerExchange: Decodable {
    let requestId, initiatorId, account, direction, state: String
    let amountCents: Int
    let expiresAt: Date
}
