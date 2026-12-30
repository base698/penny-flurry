import CoreBluetooth
import SwiftUI

/// Relays a nearby StickS3's signed PF-1 envelopes to the Pi, like the dashboard's
/// USB relay. Foreground only; scanning starts solely after an explicit tap and
/// stops when the app leaves the foreground. The stick advertises only while a
/// child has it unlocked.
///
/// Wire format on both characteristics: one flags byte (first = 1, last = 2), then
/// a slice of the frame. A lone chunk with both flags and no payload tells the
/// stick the relay failed.
@MainActor final class CardRelay: NSObject, ObservableObject {
    enum Phase: Equatable { case off, waiting, looking, connected, failed(String) }
    @Published private(set) var phase = Phase.off
    @Published private(set) var syncs = 0

    static let service = CBUUID(string: "5D876C63-4158-4D09-A872-CE7EEF523EF7")
    static let requestID = CBUUID(string: "8A78793E-5681-4FCB-8F29-7A07D80360B1")
    static let replyID = CBUUID(string: "5E9B8532-6557-40FD-AC65-A3C4A11EEF72")

    private var manager: CBCentralManager?
    private var peer: CBPeripheral?
    private var requestChar: CBCharacteristic?
    private var replyChar: CBCharacteristic?
    private var incoming = Data()
    private var outgoing: [Data] = []
    private var exchanging = false
    private var exchange: ((Data) async throws -> Data)?
    var onSynced: (() -> Void)?

    var active: Bool { phase != .off }

    func start(_ exchange: @escaping (Data) async throws -> Data) {
        self.exchange = exchange
        syncs = 0
        phase = .waiting
        if let manager { centralManagerDidUpdateState(manager) } else {
            manager = CBCentralManager(delegate: self, queue: .main)
        }
    }

    func stop() {
        guard phase != .off else { return }
        let hadSyncs = syncs > 0
        teardown()
        phase = .off
        exchange = nil
        if hadSyncs { onSynced?() }
    }

    private func teardown() {
        if manager?.isScanning == true { manager?.stopScan() }
        if let peer {
            peer.delegate = nil
            manager?.cancelPeripheralConnection(peer)
        }
        peer = nil
        requestChar = nil
        replyChar = nil
        incoming = Data()
        outgoing = []
        exchanging = false
    }

    private func fail(_ why: String) {
        teardown()
        phase = .failed(why)
        exchange = nil
    }

    private func scan() {
        guard let manager, manager.state == .poweredOn, phase != .off else { return }
        teardown()
        phase = .looking
        manager.scanForPeripherals(withServices: [Self.service])
    }

    private func relay(_ frame: Data) {
        guard let exchange, !exchanging else { return }
        exchanging = true
        Task { @MainActor in
            var reply = Data()
            do { reply = try await exchange(frame) } catch is CancellationError {
                return stop()
            } catch LoginIssue.expired {
                return fail(LoginIssue.expired.localizedDescription)
            } catch {}
            guard exchanging, let peer, let replyChar else { return }
            exchanging = false
            if !reply.isEmpty { syncs += 1 }
            // Write chunks one at a time, with response, so order and delivery hold.
            let room = max(20, peer.maximumWriteValueLength(for: .withoutResponse) - 1)
            outgoing = []
            var offset = 0
            repeat {
                let end = min(offset + room, reply.count)
                var flags: UInt8 = offset == 0 ? 1 : 0
                if end == reply.count { flags |= 2 }
                outgoing.append(Data([flags]) + reply[offset..<end])
                offset = end
            } while offset < reply.count
            peer.writeValue(outgoing.removeFirst(), for: replyChar, type: .withResponse)
        }
    }
}

extension CardRelay: CBCentralManagerDelegate, CBPeripheralDelegate {
    nonisolated func centralManagerDidUpdateState(_ central: CBCentralManager) {
        MainActor.assumeIsolated {
            guard phase != .off else { return }
            switch central.state {
            case .poweredOn: if peer == nil { scan() }
            case .unauthorized: fail("Allow Bluetooth for Penny Flurry in Settings.")
            case .unsupported: fail("This device has no Bluetooth.")
            case .poweredOff: fail("Turn on Bluetooth to sync a card.")
            default: break
            }
        }
    }

    nonisolated func centralManager(
        _ central: CBCentralManager, didDiscover p: CBPeripheral,
        advertisementData: [String: Any], rssi: NSNumber
    ) {
        MainActor.assumeIsolated {
            guard phase == .looking, peer == nil else { return }
            central.stopScan()
            peer = p
            p.delegate = self
            central.connect(p)
        }
    }

    nonisolated func centralManager(_ central: CBCentralManager, didConnect p: CBPeripheral) {
        MainActor.assumeIsolated {
            guard p === peer else { return }
            p.discoverServices([Self.service])
        }
    }

    nonisolated func centralManager(
        _ central: CBCentralManager, didFailToConnect p: CBPeripheral, error: Error?
    ) {
        MainActor.assumeIsolated { if p === peer { scan() } }
    }

    nonisolated func centralManager(
        _ central: CBCentralManager, didDisconnectPeripheral p: CBPeripheral, error: Error?
    ) {
        // The child locked the card or walked away. Keep looking while the sheet is open.
        MainActor.assumeIsolated {
            guard p === peer else { return }
            if syncs > 0 { onSynced?() }
            scan()
        }
    }

    nonisolated func peripheral(_ p: CBPeripheral, didDiscoverServices error: Error?) {
        MainActor.assumeIsolated {
            guard p === peer else { return }
            guard error == nil, let s = p.services?.first(where: { $0.uuid == Self.service }) else {
                return scan()
            }
            p.discoverCharacteristics([Self.requestID, Self.replyID], for: s)
        }
    }

    nonisolated func peripheral(
        _ p: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?
    ) {
        MainActor.assumeIsolated {
            guard p === peer else { return }
            let chars = service.characteristics ?? []
            guard error == nil,
                let req = chars.first(where: { $0.uuid == Self.requestID && $0.properties.contains(.notify) }),
                let rep = chars.first(where: { $0.uuid == Self.replyID && $0.properties.contains(.write) })
            else { return fail("That card runs older firmware.") }
            requestChar = req
            replyChar = rep
            p.setNotifyValue(true, for: req)
        }
    }

    nonisolated func peripheral(
        _ p: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?
    ) {
        MainActor.assumeIsolated {
            guard p === peer, c === requestChar else { return }
            if error == nil && c.isNotifying { phase = .connected } else { scan() }
        }
    }

    nonisolated func peripheral(_ p: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
        MainActor.assumeIsolated {
            guard p === peer, c === requestChar, error == nil, let chunk = c.value, let flags = chunk.first
            else { return }
            if flags & 1 != 0 { incoming = Data() }
            incoming.append(chunk.dropFirst())
            if incoming.count > 4096 { incoming = Data() }
            if flags & 2 != 0, !incoming.isEmpty {
                let frame = incoming
                incoming = Data()
                relay(frame)
            }
        }
    }

    nonisolated func peripheral(_ p: CBPeripheral, didWriteValueFor c: CBCharacteristic, error: Error?) {
        MainActor.assumeIsolated {
            guard p === peer, c === replyChar else { return }
            if error != nil {
                outgoing = []
                return
            }
            if !outgoing.isEmpty { p.writeValue(outgoing.removeFirst(), for: c, type: .withResponse) }
        }
    }
}
