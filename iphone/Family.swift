import Foundation

struct Family: Decodable {
    let actorId: String
    let children: [Child]
}
struct Child: Decodable, Identifiable {
    let childId, displayName: String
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
    let rehearsal: Bool
    let cardId: String?
    var pet: Int { profile.species == "dragon" ? 2 : profile.species == "frog" ? 1 : 0 }
}
struct LedgerExchange: Decodable {
    let requestId, initiatorId, account, direction, state: String
    let amountCents: Int
    let expiresAt: Date
}
