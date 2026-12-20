import SwiftUI

let paper = Color(red: 0.97, green: 0.966, blue: 0.933)
let ink = Color(red: 0.07, green: 0.19, blue: 0.17)
let pine = Color(red: 0.055, green: 0.285, blue: 0.25)
let lime = Color(red: 0.85, green: 0.97, blue: 0.58)
private let names = ["Maple", "River"]

@main struct PocketBank: App {
    var body: some Scene {
        WindowGroup {
            Group {
                if let endpoint = Endpoint.bundled, !CommandLine.arguments.contains("--demo") {
                    FamilyHome(endpoint: endpoint)
                } else {
                    Home()
                }
            }.preferredColorScheme(.light).tint(pine)
        }
    }
}

struct Pet: View {
    let index: Int
    var body: some View {
        Canvas { context, size in
            let fox = [".xx........xx.",".xox......xox.",".xoox....xoox.",".xwooxxxxoowx.",".xoooooooooox.","xoooooooooooox","xoooxooooxooox","xwooxooooxoowx",".xwwoxxxxowwx.","..xwwwxxwwwx..","...xxwwwwxx...",".....xxxx....."]
            let frog = ["..xxxx..xxxx..",".xggggxxggggx.",".xgwwggggwwgx.",".xgwxggggxwgx.","xggggggggggggx","xgppggggggppgx","xgggxxxxxxgggx",".xggwwwwwwggx.","..xwwwwwwwwx..","...xxxxxxxx..."]
            let dragon = ["..xx....xx....",".xggx..xggx.x.","xgggggggggggx.","xggwxggggwxggx","xggggggggggggx","xgggggggggggx.",".xwwwwwwwwxx..","..xxxxxxxx...."]
            let rows = index == 0 ? fox : index == 1 ? frog : dragon
            let d = floor(min(size.width / 14, size.height / CGFloat(rows.count)))
            let colors: [Character: Color] = ["x": ink, "o": Color(red:1,green:0.55,blue:0.25), "g": index == 2 ? Color(red:0.66,green:0.72,blue:1) : lime, "p": .pink, "w": paper]
            for (y, row) in rows.enumerated() {
                for (x, key) in row.enumerated() {
                    if let color = colors[key] {
                        let rect = CGRect(x: (size.width - 14*d)/2 + CGFloat(x)*d,
                                          y: (size.height - CGFloat(rows.count)*d)/2 + CGFloat(y)*d, width: d, height: d)
                        context.fill(Path(rect), with: .color(color))
                    }
                }
            }
        }.accessibilityHidden(true)
    }
}

struct BigButton: ButtonStyle {
    var dark = true
    func makeBody(configuration: Configuration) -> some View {
        configuration.label.font(.headline).foregroundStyle(dark ? Color.white : ink)
            .frame(maxWidth: .infinity, minHeight: 54)
            .background(dark ? pine : lime, in: RoundedRectangle(cornerRadius: 16))
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}

struct Home: View {
    @State private var demo = Demo()
    @State private var child = 0
    @State private var jar = Jar.spend
    @State private var selection: Action?
    @State private var showRadio = false
    @StateObject private var radio = Radio()
    var body: some View {
        ScrollView {
            VStack(spacing: 21) {
                HStack(spacing: 10) {
                    Text("Penny Flurry").font(.system(.title2, design: .rounded, weight: .black))
                    Text("DEMO").font(.caption2.bold()).tracking(1).padding(6).background(lime, in: Capsule())
                    Spacer()
                    Button { showRadio = true } label: {
                        Image(systemName: "antenna.radiowaves.left.and.right").font(.title3.bold())
                            .frame(width: 44, height: 44).background(.white, in: Circle())
                    }.accessibilityLabel("Bluetooth")
                }
                HStack {
                    ForEach(0..<2) { id in
                        Button { child = id } label: {
                            HStack {
                                Pet(index: id).frame(width: 32, height: 30)
                                Text(names[id]).font(.headline)
                            }.frame(maxWidth: .infinity, minHeight: 48)
                            .background(child == id ? .white : Color.clear, in: Capsule())
                        }.accessibilityAddTraits(child == id ? .isSelected : [])
                    }
                }.padding(4).background(ink.opacity(0.065), in: Capsule())
                VStack(alignment: .leading, spacing: 12) {
                    HStack {
                        Label(jar.rawValue, systemImage: jar.icon).font(.headline)
                        Spacer()
                        Text(String(jar.rate) + "% yearly").font(.subheadline.bold()).foregroundStyle(lime)
                    }
                    Text(money(demo.amounts[child][jar, default: 0]))
                        .font(.system(size: 52, weight: .bold, design: .rounded)).minimumScaleFactor(0.55).lineLimit(1)
                    HStack(alignment: .bottom) {
                        Text(jar == .grow && demo.nextGrow[child] != nil
                            ? "Next withdrawal " + demo.nextGrow[child]!.formatted(date:.abbreviated,time:.omitted)
                            : jar.rule).font(.subheadline.weight(.medium))
                        Spacer()
                        Pet(index: child).frame(width: 75, height: 60)
                    }
                }.padding(23).foregroundStyle(.white).background(pine, in: RoundedRectangle(cornerRadius: 26))
                HStack(spacing: 8) {
                    ForEach(Jar.allCases) { account in
                        Button { jar = account } label: {
                            VStack(alignment: .leading, spacing: 8) {
                                Text(account.rawValue).font(.subheadline.weight(.medium))
                                Text(money(demo.amounts[child][account, default: 0])).font(.system(.headline,design: .rounded)).lineLimit(1).minimumScaleFactor(0.65)
                            }.padding(.horizontal, 12).frame(maxWidth: .infinity, minHeight: 77, alignment: .leading)
                                .background(jar == account ? lime : .white, in: RoundedRectangle(cornerRadius: 15))
                        }.accessibilityLabel(account.rawValue).accessibilityValue(money(demo.amounts[child][account, default: 0]))
                    }
                }
                HStack(spacing: 10) {
                    Button { selection = .deposit } label: { Label("Deposit", systemImage: "plus") }.buttonStyle(BigButton())
                    Button { selection = .withdraw } label: { Label("Withdraw", systemImage: "minus") }.buttonStyle(BigButton(dark: false))
                }
                if let t = demo.last {
                    Label(names[t.child] + " · " + t.action.rawValue + " " + money(t.amount) + " · " + t.jar.rawValue, systemImage: "checkmark.circle")
                        .font(.subheadline.weight(.medium))
                }
                Button { showRadio = true } label: {
                    HStack {
                        Image(systemName: "antenna.radiowaves.left.and.right")
                        Text(radio.passed ? "Bluetooth echo verified" : "Bluetooth test")
                        Spacer()
                        Image(systemName: "chevron.right")
                    }.padding(16).background(.white, in: RoundedRectangle(cornerRadius: 16))
                }.font(.subheadline.bold())
                Text("Practice balances only. No real money moves.").font(.footnote).foregroundStyle(.secondary)
                if demo.last != nil { Button("Reset demo") { demo = Demo() }.font(.subheadline.bold()) }
            }.padding(.horizontal, 20).padding(.vertical, 12)
        }.background(paper.ignoresSafeArea()).foregroundStyle(ink)
            .sheet(item: $selection, onDismiss: { demo.cancel() }) { action in
                if action == .deposit {
                    PreviewExchange(child: previewChild, paired: false, action: .deposit,
                                    account: jar.rawValue.lowercased()) { entry in
                        guard case .deposit(let deposit) = entry,
                              let target = Jar(rawValue: deposit.jar.id.capitalized) else { return }
                        demo.receive(child: child, jar: target, cents: deposit.cents, now: Date())
                        jar = target
                        selection = nil
                    }
                } else {
                    Withdrawal(demo: $demo, child: child, jar: jar).interactiveDismissDisabled()
                }
            }.sheet(isPresented: $showRadio) {
                RadioPanel(radio: radio).presentationDetents([.medium, .large])
            }
    }

    private var previewChild: Child {
        let accounts = Jar.allCases.map { item in
            Account(account: item.rawValue.lowercased(), balanceCents: demo.amounts[child][item, default: 0],
                    annualBps: item.rate * 100, windowSeconds: item == .grow ? 30 * 86400 : 0,
                    donationsOnly: item == .give, nextWithdrawalAt: nil)
        }
        return Child(childId: String(child), displayName: names[child], revision: 1,
                     accounts: accounts, unresolved: nil)
    }
}

private struct RadioPanel: View {
    @ObservedObject var radio: Radio
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: radio.passed ? "checkmark.circle.fill" : "antenna.radiowaves.left.and.right")
                .font(.system(size: 38)).foregroundStyle(pine)
            Text("Bluetooth test").font(.title2.bold())
            Text(radio.message).font(.body).multilineTextAlignment(.center).frame(minHeight: 50)
            Text("20-byte test packet · No account data").font(.footnote).foregroundStyle(.secondary)
            Button(radio.busy ? "Stop test" : "Send test") {
                if radio.busy { radio.end("Test stopped.") } else { radio.send() }
            }.buttonStyle(BigButton())
            Button("Done") { dismiss() }
        }.padding(24).onDisappear { radio.end("Test stopped.") }
    }
}

private struct Withdrawal: View {
    @Binding var demo: Demo
    let child: Int
    let jar: Jar
    let action = Action.withdraw
    @State private var cents = 0
    @State private var clock = Date()
    @State private var held: Date?
    @State private var expired = false
    @Environment(\.dismiss) var dismiss
    @Environment(\.scenePhase) var scene
    var body: some View {
        ScrollView {
            VStack(spacing: 22) {
                HStack {
                    Text(names[child] + " · " + jar.rawValue).bold()
                    Spacer()
                    if demo.receipt == nil { Button("Cancel") { demo.cancel(); dismiss() } }
                }
                if let t = demo.receipt {
                    Image(systemName: "checkmark.seal.fill").font(.largeTitle).foregroundStyle(pine)
                    Text("Practice receipt").font(.title.bold())
                    Text("Give " + money(t.amount)).font(.largeTitle.bold())
                    Text("New " + jar.rawValue + " balance · " + money(t.after))
                    Text("Demo only. Skip the actual cash.").foregroundStyle(.secondary)
                    Button("Cash exchanged") { demo.exchanged(); dismiss() }.buttonStyle(BigButton())
                } else if let t = demo.pending {
                    Pet(index: child).frame(width: 84, height: 72)
                    Text("SIMULATED CARD").font(.caption.bold()).tracking(2)
                    Text("Take out " + money(t.amount) + "?")
                        .font(.largeTitle.bold()).minimumScaleFactor(0.6).lineLimit(1)
                    Text(money(t.before) + " → " + money(t.after)).font(.title2.monospacedDigit())
                    Text("Expires in " + String(max(0, Int(ceil(t.expiry.timeIntervalSince(clock))))) + "s").foregroundStyle(.secondary)
                    ZStack(alignment: .leading) {
                        RoundedRectangle(cornerRadius: 16).fill(pine)
                        GeometryReader { geo in
                            Rectangle().fill(.white.opacity(0.26))
                                .frame(width: geo.size.width * min(1, max(0, clock.timeIntervalSince(held ?? clock) / 2)))
                        }
                        Text("Hold for 2 seconds").font(.headline).frame(maxWidth: .infinity).foregroundStyle(.white)
                    }.frame(height: 66).clipShape(RoundedRectangle(cornerRadius: 16))
                        .contentShape(Rectangle()).accessibilityIdentifier("hold")
                        .onLongPressGesture(minimumDuration: 2, maximumDistance: 30) {
                            guard scene == .active else { return }
                            demo.approve(t.id, now: Date())
                            held = nil
                        } onPressingChanged: { down in held = down ? Date() : nil }
                } else {
                    Text(action.rawValue).font(.title.bold())
                    Text(money(cents)).font(.system(size: 46, weight: .bold, design: .rounded)).lineLimit(1).minimumScaleFactor(0.7)
                    HStack {
                        ForEach([1, 5, 10, 20], id: \.self) { n in
                            Button("$" + String(n)) { cents = n * 100 }.font(.headline)
                                .frame(maxWidth: .infinity, minHeight: 44).background(lime, in: Capsule())
                        }
                    }
                    LazyVGrid(columns: Array(repeating: GridItem(.flexible()), count: 3), spacing: 8) {
                        ForEach([1,2,3,4,5,6,7,8,9,-1,0,-2], id: \.self) { n in
                            Button {
                                if n == -2 { cents /= 10 } else if n == -1 { cents = 0 }
                                else if cents < 100000 { cents = cents * 10 + n }
                            } label: {
                                Text(n == -1 ? "Clear" : n == -2 ? "⌫" : String(n)).font(n == -1 ? .body.bold() : .title2.bold())
                                    .frame(maxWidth: .infinity, minHeight: 51).background(.white, in: RoundedRectangle(cornerRadius: 12))
                            }
                        }
                    }
                    let issue = demo.problem(child: child, jar: jar, action: action, cents: cents, now: clock)
                    Text(expired ? "Expired. Nothing changed." : (issue ?? "New balance · " + money(demo.amounts[child][jar, default:0] - cents)))
                        .font(.subheadline).multilineTextAlignment(.center)
                    Button("Preview on card") {
                        expired = false
                        clock = Date()
                        demo.start(child: child, jar: jar, action: action, cents: cents, now: clock)
                    }.buttonStyle(BigButton()).disabled(issue != nil).opacity(issue == nil ? 1 : 0.42)
                }
            }.padding(24)
        }.background(paper.ignoresSafeArea()).foregroundStyle(ink)
            .onChange(of: scene) { _, phase in if phase != .active { held = nil } }
            .onReceive(Timer.publish(every: 0.08, on: .main, in: .common).autoconnect()) { tick in
                guard let t = demo.pending else { return }
                clock = tick
                if t.expiry <= tick { demo.cancel(); expired = true; held = nil }
            }
    }
}
