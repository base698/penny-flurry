import CoreBluetooth
import SwiftUI

// Foreground only. A scan starts solely after an explicit user tap.
final class Radio: NSObject, ObservableObject, CBCentralManagerDelegate, CBPeripheralDelegate {
    @Published var message = "Start PocketBeacon on your Mac, then send a test."
    @Published var busy = false
    @Published var passed = false
    private var manager: CBCentralManager?
    private var peer: CBPeripheral?
    private var channel: CBCharacteristic?
    private var sent: Data?
    private var started: Date?
    private var timer: Timer?
    private let serviceID = CBUUID(string: Probe.service)
    private let channelID = CBUUID(string: Probe.channel)

    func send() {
        guard !busy else { return }
        passed = false
        busy = true
        message = "Waiting for Bluetooth…"
        timer = Timer.scheduledTimer(withTimeInterval: 25, repeats: false) { [weak self] _ in
            self?.end("Timed out. Check that PocketBeacon is running nearby.")
        }
        if let manager { centralManagerDidUpdateState(manager) }
        else { manager = CBCentralManager(delegate: self, queue: .main) }
    }
    func end(_ info: String, success: Bool = false) {
        guard busy else { return }
        timer?.invalidate()
        timer = nil
        busy = false
        message = info
        passed = success
        if manager?.isScanning == true { manager?.stopScan() }
        if let peer {
            peer.delegate = nil
            manager?.cancelPeripheralConnection(peer)
        }
        peer = nil
        sent = nil
        channel = nil
        started = nil
    }
    func centralManagerDidUpdateState(_ central: CBCentralManager) {
        guard busy else { return }
        switch central.state {
        case .poweredOn:
            guard peer == nil else { return }
            message = "Looking for the test card…"
            central.scanForPeripherals(withServices: [serviceID])
        case .unauthorized: end("Allow Bluetooth for Pocket Bank in Settings.")
        case .unsupported: end("Bluetooth needs a physical iPhone. You can still try the cash demo.")
        case .poweredOff: end("Turn on Bluetooth to run the test.")
        default: break
        }
    }
    func centralManager(_ central: CBCentralManager, didDiscover p: CBPeripheral, advertisementData: [String: Any], rssi RSSI: NSNumber) {
        guard busy, peer == nil else { return }
        central.stopScan()
        peer = p
        p.delegate = self
        message = "Connecting to the test card…"
        central.connect(p)
    }
    func centralManager(_ central: CBCentralManager, didConnect p: CBPeripheral) {
        guard p === peer else { return }
        p.discoverServices([serviceID])
    }
    func centralManager(_ central: CBCentralManager, didFailToConnect p: CBPeripheral, error: Error?) {
        if p === peer { end("Couldn’t connect. Try again near the Mac.") }
    }
    func centralManager(_ central: CBCentralManager, didDisconnectPeripheral p: CBPeripheral, error: Error?) {
        if p === peer { end("Disconnected before the reply. Please retry.") }
    }
    func peripheral(_ p: CBPeripheral, didDiscoverServices error: Error?) {
        guard p === peer else { return }
        guard error == nil, let s = p.services?.first(where: { $0.uuid == serviceID }) else { return end("Missing test service.") }
        p.discoverCharacteristics([channelID], for: s)
    }
    func peripheral(_ p: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        guard p === peer else { return }
        guard error == nil, let c = service.characteristics?.first(where: { $0.uuid == channelID }),
              c.properties.contains([.write, .notify]) else { return end("Incompatible test channel.") }
        channel = c
        p.setNotifyValue(true, for: c)
    }
    func peripheral(_ p: CBPeripheral, didUpdateNotificationStateFor c: CBCharacteristic, error: Error?) {
        guard p === peer, c === channel, sent == nil else { return }
        guard c.isNotifying, error == nil else { return end("The card did not enable replies.") }
        let packet = Probe.ping()
        guard p.maximumWriteValueLength(for: .withResponse) >= packet.count else { return end("Packet size unsupported.") }
        sent = packet
        message = "Sending test " + Probe.tag(packet) + "…"
        started = Date()
        p.writeValue(packet, for: c, type: .withResponse)
    }
    func peripheral(_ p: CBPeripheral, didWriteValueFor c: CBCharacteristic, error: Error?) {
        if p === peer && c === channel && error != nil { end("Write failed. Try again.") }
    }
    func peripheral(_ p: CBPeripheral, didUpdateValueFor c: CBCharacteristic, error: Error?) {
        guard p === peer, c === channel, let sent, let started else { return }
        guard error == nil, let data = c.value, data == Probe.pong(sent) else { return end("Reply mismatch. Test failed.") }
        let ms = Int(Date().timeIntervalSince(started) * 1000)
        end("Echo " + Probe.tag(data) + " verified · " + String(ms) + " ms", success: true)
    }
}
