import LocalAuthentication
import SwiftUI

private final class NoRedirects: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession, task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) { completionHandler(nil) }
}

@MainActor final class LedgerClient: ObservableObject {
    let endpoint: Endpoint
    private let vault: Vault
    private let browser = PasskeyBrowser()
    private let http: URLSession
    private var access: String?
    private var expires = Date.distantPast
    private var locked = false
    @Published private(set) var saved: Bool
    @Published private(set) var family: Family?
    @Published private(set) var details: [String: Details] = [:]
    @Published private(set) var synced: Date?
    @Published private(set) var online: Bool?
    @Published private(set) var busy = false
    @Published private(set) var depositReceipt: CashDeposit.Receipt?
    @Published var message: String?

    init(endpoint: Endpoint) {
        self.endpoint = endpoint
        vault = Vault(endpoint: endpoint)
        saved = vault.load() != nil
        let config = URLSessionConfiguration.ephemeral
        config.httpCookieStorage = nil
        config.httpShouldSetCookies = false
        config.urlCache = nil
        config.timeoutIntervalForRequest = 10
        http = URLSession(configuration: config, delegate: NoRedirects(), delegateQueue: nil)
    }

    private func send(_ path: String, body: [String: Any]? = nil, method: String? = nil) async throws -> Data
    {
        let url = endpoint.dashboard.appendingPathComponent(path)
        var request = URLRequest(url: url)
        request.httpMethod = method ?? (body == nil ? "GET" : "POST")
        endpoint.authorize(&request)
        if path.hasPrefix("api/v1/") {
            guard let access, !locked else { throw CancellationError() }
            request.setValue("Bearer " + access, forHTTPHeaderField: "Authorization")
            if request.httpMethod != "GET" {
                request.setValue(UUID().uuidString.lowercased(), forHTTPHeaderField: "Idempotency-Key")
            }
        }
        if let body {
            request.httpBody = try JSONSerialization.data(withJSONObject: body)
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        let (data, reply) = try await http.data(for: request)
        guard let response = reply as? HTTPURLResponse, response.url == url else {
            throw LoginIssue.verification
        }
        if response.statusCode == 401 { throw LoginIssue.expired }
        guard (200...299).contains(response.statusCode) else {
            struct Problem: Decodable { let detail: String }
            if let p = try? JSONDecoder().decode(Problem.self, from: data) {
                throw LoginIssue.server(p.detail)
            }
            throw LoginIssue.unavailable
        }
        return data
    }

    private func read<T: Decodable>(_ path: String, body: [String: Any]? = nil) async throws -> T {
        let data = try await send(path, body: body)
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        return try decoder.decode(T.self, from: data)
    }

    func health() async {
        do {
            let s: [String: String] = try await read("health")
            online = s["service"] == "penny-flurry" && s["protocol"] == "PF-1"
        } catch { online = false }
    }

    func lock() {
        locked = true
        family = nil
        details = [:]
        access = nil
        depositReceipt = nil
        synced = nil
        message = nil
    }

    private func logoutLocal() {
        lock()
        vault.forget()
        saved = false
    }

    private func perform(_ block: () async throws -> Void) async {
        guard !busy else { return }
        message = nil
        busy = true
        defer { busy = false }
        do { try await block() } catch is CancellationError {} catch LoginIssue.expired {
            logoutLocal()
            message = LoginIssue.expired.localizedDescription
        } catch is URLError {
            online = false
            message = LoginIssue.unavailable.localizedDescription
        } catch {
            message = error.localizedDescription
        }
    }

    private func save(_ tokens: Tokens, actor: String) throws {
        try vault.save(.init(refresh: tokens.refresh_token, session: tokens.sessionId, actor: actor))
        saved = true
        guard !locked else { throw CancellationError() }
        access = tokens.access_token
        expires = Date().addingTimeInterval(TimeInterval(tokens.expires_in - 45))
    }

    private func renew() async throws {
        guard !locked else { throw CancellationError() }
        if access != nil && expires > Date() { return }
        guard let saved = vault.load() else { throw LoginIssue.expired }
        let tokens: Tokens = try await read(
            "token",
            body: [
                "grant_type": "refresh_token", "client_id": ParentLogin.client,
                "refresh_token": saved.refresh,
            ])
        guard tokens.sessionId == saved.session else { throw LoginIssue.verification }
        try save(tokens, actor: saved.actor)
    }

    private func fetch() async throws {
        try await renew()
        let f: Family = try await read("api/v1/family")
        guard f.actorId == vault.load()?.actor else { throw LoginIssue.verification }
        var extra: [String: Details] = [:]
        for child in f.children {
            let d: Details = try await read("api/v1/children/\(child.id)/details")
            guard d.rehearsal else { throw LoginIssue.verification }
            extra[child.id] = d
        }
        guard !locked else { return }
        details = extra
        family = f
        synced = Date()
        online = true
    }

    func login() async {
        await perform {
            let flow = try ParentLogin()
            let url = try await browser.open(flow.authorize(endpoint))
            let tokens: Tokens = try await read("token", body: flow.grant(url))
            let actor = try flow.verify(tokens, endpoint: endpoint)
            locked = UIApplication.shared.applicationState == .background
            try save(tokens, actor: actor)
            try await fetch()
        }
    }

    func unlock() async {
        await perform {
            let context = LAContext()
            guard
                try await context.evaluatePolicy(
                    .deviceOwnerAuthentication,
                    localizedReason: "View your family's ledger.")
            else { return }
            guard UIApplication.shared.applicationState != .background else { return }
            locked = false
            try await fetch()
        }
    }

    func refresh() async { await perform { try await fetch() } }

    /// Relay one signed PF-1 card envelope. The phone cannot read or alter the
    /// decision inside; the stick and the Pi verify each other's signatures.
    func cardExchange(_ frame: Data) async throws -> Data {
        guard !frame.isEmpty, frame.count <= 4096 else { throw LoginIssue.verification }
        try await renew()
        guard let access, !locked else { throw CancellationError() }
        let url = endpoint.dashboard.appendingPathComponent("api/v1/card/exchange")
        var request = URLRequest(url: url)
        request.httpMethod = "POST"
        endpoint.authorize(&request)
        request.setValue("Bearer " + access, forHTTPHeaderField: "Authorization")
        request.setValue("application/cose", forHTTPHeaderField: "Content-Type")
        request.httpBody = frame
        let (data, reply) = try await http.data(for: request)
        guard let response = reply as? HTTPURLResponse, response.url == url else {
            throw LoginIssue.verification
        }
        if response.statusCode == 401 { throw LoginIssue.expired }
        guard response.statusCode == 200,
            response.value(forHTTPHeaderField: "Content-Type") == "application/cose",
            !data.isEmpty, data.count <= 4096
        else { throw LoginIssue.unavailable }
        return data
    }

    func signOut() async {
        await perform {
            try await renew()
            guard let saved = vault.load() else { throw LoginIssue.expired }
            _ = try await send("api/v1/sessions/" + saved.session, body: [:], method: "DELETE")
            logoutLocal()
        }
    }

    private func change(_ path: String, _ body: [String: Any]) async {
        await perform {
            try await renew()
            do { _ = try await send("api/v1/requests" + path, body: body) } catch {
                // Never repeat an uncertain POST. Recover the single unresolved request.
                try? await fetch()
                throw error
            }
            try await fetch()
        }
    }
    func deposit(_ deposit: CashDeposit) async {
        await perform {
            depositReceipt = nil
            try await renew()
            do {
                let receipt: CashDeposit.Receipt = try await read(deposit.path, body: deposit.body)
                guard deposit.matches(receipt) else { throw LoginIssue.verification }
                guard !locked else { return }
                depositReceipt = receipt
            } catch LoginIssue.expired {
                throw LoginIssue.expired
            } catch {
                // Never resubmit after an uncertain response. Reload the immutable activity.
                try? await fetch()
                guard !locked else { return }
                if case LoginIssue.server(let reason) = error {
                    message = reason
                } else {
                    message = "Couldn’t verify the entry. Refresh and check recent activity before trying again."
                }
                return
            }
            try await fetch()
        }
    }

    func withdraw(_ child: Child, jar: Account, cents: Int) async {
        guard details[child.id]?.cardId != nil else { return }
        await change(
            "",
            [
                "childId": child.id, "account": jar.account,
                "direction": "withdraw", "amountCents": cents,
            ])
    }
    func cancel(_ q: LedgerExchange) async { await change("/\(q.requestId)/cancel", [:]) }
    func acknowledge(_ q: LedgerExchange) async { await change("/\(q.requestId)/exchange", [:]) }
}
