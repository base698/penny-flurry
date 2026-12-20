// Drives the app's real PKCE and token checks against a disposable WebAuthn household.
import Foundation

let decoder = JSONDecoder()
decoder.dateDecodingStrategy = .iso8601
func receive<T: Decodable>() throws -> T {
    guard let line = readLine() else { throw LoginIssue.verification }
    return try decoder.decode(T.self, from: Data(line.utf8))
}
func output(_ line: String) {
    print(line)
    fflush(stdout)
}

let config: Endpoint = try receive()
let flow = try ParentLogin()
output(try flow.authorize(config).absoluteString)
let callback: URL = try receive()
let wrong = try ParentLogin()
precondition((try? wrong.grant(callback)) == nil)
let grant = try flow.grant(callback)
output(String(decoding: try JSONEncoder().encode(grant), as: UTF8.self))
let tokens: Tokens = try receive()
let actor = try flow.verify(tokens, endpoint: config)
precondition((try? wrong.verify(tokens, endpoint: config)) == nil)
let family: Family = try receive()
precondition(family.actorId == actor && family.children.count == 2)
for child in family.children {
    let details: Details = try receive()
    precondition(child.total == 3750 && details.cardId == nil && details.rehearsal)
    precondition(!details.history.isEmpty)
}
let child = family.children[1]
let deposit = CashDeposit(child: child, jar: child.accounts[1], cents: 125, note: "Practice prize")
output(String(decoding: try JSONSerialization.data(withJSONObject: deposit.body), as: UTF8.self))
let receipt: CashDeposit.Receipt = try receive()
precondition(deposit.matches(receipt))
output("ok")
