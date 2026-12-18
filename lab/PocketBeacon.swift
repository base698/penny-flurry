import SwiftUI
import CoreBluetooth

final class Beacon: NSObject, ObservableObject, CBPeripheralManagerDelegate {
    @Published var status = "Waiting to start" {
        didSet {
            // Local, non-sensitive test status for a paired-device smoke test.
            let file = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
                .appendingPathComponent("PocketBeacon-status.txt")
            try? (Date().ISO8601Format() + " " + status).write(to: file, atomically: true, encoding: .utf8)
        }
    }
    @Published var echoes = 0
    private var manager: CBPeripheralManager?
    private let channel = CBMutableCharacteristic(type: CBUUID(string: Probe.channel),
        properties: [.notify, .write], value: nil, permissions: [.writeable])
    private var queued: (Data, CBCentral)?
    func start() {
        guard manager == nil else { return }
        manager = CBPeripheralManager(delegate: self, queue: .main)
    }
    func peripheralManagerDidUpdateState(_ m: CBPeripheralManager) {
        queued = nil
        guard m.state == .poweredOn else {
            status = m.state == .unauthorized ? "Allow Bluetooth in System Settings" : "Waiting for Bluetooth"
            return
        }
        let service = CBMutableService(type: CBUUID(string: Probe.service), primary: true)
        service.characteristics = [channel]
        m.add(service)
    }
    func peripheralManager(_ m: CBPeripheralManager, didAdd service: CBService, error: Error?) {
        if let error { status = error.localizedDescription; return }
        m.startAdvertising([CBAdvertisementDataServiceUUIDsKey: [service.uuid], CBAdvertisementDataLocalNameKey: "Pocket Lab"])
    }
    func peripheralManagerDidStartAdvertising(_ m: CBPeripheralManager, error: Error?) {
        status = error?.localizedDescription ?? "Ready for a test from Penny Flurry"
    }
    func peripheralManager(_ m: CBPeripheralManager, didReceiveWrite requests: [CBATTRequest]) {
        guard let r = requests.first else { return }
        guard requests.count == 1, r.offset == 0, r.characteristic.uuid == channel.uuid,
              let ping = r.value, let data = Probe.pong(ping), queued == nil,
              channel.subscribedCentrals?.contains(where: { $0.identifier == r.central.identifier }) == true else {
            m.respond(to: r, withResult: .requestNotSupported)
            return
        }
        m.respond(to: r, withResult: .success)
        queued = (data, r.central)
        flush(m)
    }
    func flush(_ m: CBPeripheralManager) {
        guard let (data, target) = queued,
              m.updateValue(data, for: channel, onSubscribedCentrals: [target]) else { return }
        queued = nil
        status = "Sent echo " + Probe.tag(data)
        echoes += 1
    }
    func peripheralManagerIsReady(toUpdateSubscribers m: CBPeripheralManager) { flush(m) }
    func peripheralManager(_ m: CBPeripheralManager, central: CBCentral, didUnsubscribeFrom characteristic: CBCharacteristic) {
        if queued?.1.identifier == central.identifier { queued = nil }
    }
}

@main struct PocketBeaconApp: App {
    @StateObject private var beacon = Beacon()
    var body: some Scene {
        Window("Penny Flurry • Test card", id: "card") {
            VStack(spacing: 16) {
                Image(systemName: "antenna.radiowaves.left.and.right").font(.largeTitle).foregroundStyle(.teal)
                Text(beacon.status).font(.headline)
                Text("Bluetooth test replies: " + String(beacon.echoes)).monospacedDigit()
                Text("On iPhone, open Penny Flurry → Bluetooth → Send test.\nOnly random test packets are exchanged.")
                    .multilineTextAlignment(.center).foregroundStyle(.secondary)
                Button("Stop and quit") { NSApplication.shared.terminate(nil) }
            }.frame(width: 395, height: 245).onAppear { beacon.start() }
              .onDisappear { NSApplication.shared.terminate(nil) }
        }.windowResizability(.contentSize)
    }
}
