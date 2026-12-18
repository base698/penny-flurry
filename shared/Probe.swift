import Foundation

/// Diagnostic only. The test service has no production opcodes or link to the ledger.
enum Probe {
    static let service = "74002B9D-FFAB-46F4-9788-03F4D67B8101"
    static let channel = "74002B9D-FFAB-46F4-9788-03F4D67B8102"

    static func ping() -> Data {
        var id = UUID().uuid
        return Data([0x50, 0x42, 0x01, 0x01]) + withUnsafeBytes(of: &id) { Data($0) }
    }
    static func pong(_ packet: Data) -> Data? {
        guard packet.count == 20, packet.starts(with: [0x50, 0x42, 0x01, 0x01]) else { return nil }
        return Data([0x50, 0x42, 0x01, 0x02]) + packet.dropFirst(4)
    }
    static func tag(_ packet: Data) -> String {
        packet.suffix(3).map { String(format: "%02X", $0) }.joined()
    }
}
