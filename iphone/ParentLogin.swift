import AuthenticationServices
import CryptoKit
import Security

struct Endpoint: Decodable {
    let base: String
    let issuerKey: String
    /// Cloudflare Access service token for the app's own requests (private config only).
    var accessClientId: String? = nil
    var accessClientSecret: String? = nil
    var dashboard: URL { URL(string: base + "/")! }

    func authorize(_ request: inout URLRequest) {
        if let id = accessClientId, let secret = accessClientSecret {
            request.setValue(id, forHTTPHeaderField: "CF-Access-Client-Id")
            request.setValue(secret, forHTTPHeaderField: "CF-Access-Client-Secret")
        }
    }

    static let bundled: Endpoint? = {
        guard let url = Bundle.main.url(forResource: "PrivateEndpoint", withExtension: "json"),
            let data = try? Data(contentsOf: url),
            let config = try? JSONDecoder().decode(Endpoint.self, from: data),
            let parts = URLComponents(string: config.base), parts.scheme == "https",
            let host = parts.host, config.base == "https://" + host + "/bank",
            parts.url != nil
        else { return nil }
        return config
    }()
}

enum LoginIssue: LocalizedError {
    case verification, storage, expired, unavailable
    case server(String)
    var errorDescription: String? {
        switch self {
        case .verification: "Couldn’t verify the sign-in response. Try again."
        case .storage: "Your session could not be saved to the iPhone Keychain."
        case .expired: "Session ended. Sign in again with your passkey."
        case .unavailable: "Can’t reach the family bank. Check your connection and try again."
        case .server(let reason): reason
        }
    }
}

extension Data {
    fileprivate var url64: String {
        base64EncodedString().replacingOccurrences(of: "=", with: "")
            .replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_")
    }
    fileprivate init(url64: String) throws {
        let raw = url64.replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        guard let bytes = Data(base64Encoded: raw + String(repeating: "=", count: (4 - raw.count % 4) % 4)),
            bytes.url64 == url64
        else { throw LoginIssue.verification }
        self = bytes
    }
}

struct Tokens: Decodable {
    let sessionId, access_token, refresh_token: String
    let id_token: String?
    let expires_in: Int
}

struct ParentLogin {
    static let client = "penny-flurry-ios"
    static let callback = "org.pennyflurry.mobile:/signed-in"
    let state, nonce, verifier: String

    init() throws {
        func random() throws -> String {
            var bytes = [UInt8](repeating: 0, count: 32)
            guard SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes) == errSecSuccess else {
                throw LoginIssue.verification
            }
            return Data(bytes).url64
        }
        state = try random()
        nonce = try random()
        verifier = try random()
    }

    func authorize(_ endpoint: Endpoint) throws -> URL {
        var parts = URLComponents(
            url: endpoint.dashboard.appendingPathComponent("authorize"), resolvingAgainstBaseURL: false)!
        parts.queryItems = [
            "client_id": Self.client, "redirect_uri": Self.callback, "scope": "openid",
            "state": state, "nonce": nonce, "response_type": "code", "code_challenge_method": "S256",
            "code_challenge": Data(SHA256.hash(data: Data(verifier.utf8))).url64,
        ].map { URLQueryItem(name: $0.key, value: $0.value) }
        guard let url = parts.url else { throw LoginIssue.verification }
        return url
    }

    func grant(_ url: URL) throws -> [String: String] {
        guard var parts = URLComponents(url: url, resolvingAgainstBaseURL: false),
            let items = parts.queryItems, items.count == 2,
            items.first(where: { $0.name == "state" })?.value == state,
            let code = items.first(where: { $0.name == "code" })?.value,
            try Data(url64: code).count == 32
        else { throw LoginIssue.verification }
        parts.query = nil
        guard parts.string == Self.callback else { throw LoginIssue.verification }
        return [
            "grant_type": "authorization_code", "client_id": Self.client, "code": code,
            "code_verifier": verifier, "redirect_uri": Self.callback,
        ]
    }

    func verify(_ pair: Tokens, endpoint: Endpoint) throws -> String {
        struct Header: Decodable { let alg: String }
        struct Claims: Decodable {
            let iss, sub, aud, nonce, sid, at_hash: String
            let exp, iat: Int
        }
        let segments = pair.id_token?.components(separatedBy: ".") ?? []
        guard segments.count == 3 else { throw LoginIssue.verification }
        let key = try P256.Signing.PublicKey(x963Representation: Data(url64: endpoint.issuerKey))
        let signature = try P256.Signing.ECDSASignature(rawRepresentation: Data(url64: segments[2]))
        let signed = Data(segments.prefix(2).joined(separator: ".").utf8)
        let decoder = JSONDecoder()
        guard key.isValidSignature(signature, for: signed),
            try decoder.decode(Header.self, from: Data(url64: segments[0])).alg == "ES256"
        else {
            throw LoginIssue.verification
        }
        let c = try decoder.decode(Claims.self, from: Data(url64: segments[1]))
        let now = Int(Date().timeIntervalSince1970)
        let hash = Data(SHA256.hash(data: Data(pair.access_token.utf8)).prefix(16)).url64
        guard c.iss == endpoint.base, c.aud == Self.client, c.sid == pair.sessionId,
            UUID(uuidString: c.sub) != nil, c.at_hash == hash, c.nonce == nonce,
            c.iat <= now + 30, c.exp > now, c.exp - c.iat == 120
        else { throw LoginIssue.verification }
        return c.sub
    }
}

struct SavedLogin: Codable {
    let refresh, session, actor: String
}

struct Vault {
    let endpoint: Endpoint
    private var query: [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "org.pennyflurry.parent",
            kSecAttrAccount as String: endpoint.base + "/" + endpoint.issuerKey,
        ]
    }

    func load() -> SavedLogin? {
        var result: CFTypeRef?
        var find = query
        find[kSecReturnData as String] = true
        guard SecItemCopyMatching(find as CFDictionary, &result) == errSecSuccess,
            let data = result as? Data
        else { return nil }
        return try? JSONDecoder().decode(SavedLogin.self, from: data)
    }

    func save(_ item: SavedLogin) throws {
        let attrs: [String: Any] = [
            kSecValueData as String: try JSONEncoder().encode(item),
            kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
        ]
        var status = SecItemUpdate(query as CFDictionary, attrs as CFDictionary)
        if status == errSecItemNotFound {
            status = SecItemAdd(query.merging(attrs) { _, v in v } as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw LoginIssue.storage }
    }

    func forget() { SecItemDelete(query as CFDictionary) }
}

#if os(iOS)
    @MainActor final class PasskeyBrowser: NSObject, ASWebAuthenticationPresentationContextProviding {
        private var session: ASWebAuthenticationSession?
        private var anchor: ASPresentationAnchor?

        func open(_ url: URL) async throws -> URL {
            anchor =
                UIApplication.shared.connectedScenes.compactMap { ($0 as? UIWindowScene)?.keyWindow }.first
            guard anchor != nil else { throw LoginIssue.unavailable }
            defer {
                session = nil
                anchor = nil
            }
            return try await withCheckedThrowingContinuation { continuation in
                let auth = ASWebAuthenticationSession(url: url, callbackURLScheme: "org.pennyflurry.mobile") {
                    url, error in
                    if let url {
                        continuation.resume(returning: url)
                    } else {
                        continuation.resume(throwing: error ?? LoginIssue.verification)
                    }
                }
                auth.presentationContextProvider = self
                session = auth
                if !auth.start() { continuation.resume(throwing: LoginIssue.unavailable) }
            }
        }

        func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
            anchor!
        }
    }
#endif
