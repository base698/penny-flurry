import SwiftUI

private struct SnowScene: View {
    var second = false
    var body: some View {
        Canvas { ctx, size in
            let w = size.width
            let h = size.height
            for i in 1...78 {
                let d: CGFloat = i.isMultiple(of: 5) ? 3.5 : 2.2
                let x: CGFloat = w * CGFloat((i * 73) % 103) / 103
                let y: CGFloat = h * CGFloat((i * i * 13) % 107) / 107
                let point = CGRect(x: x, y: y, width: d, height: d)
                ctx.fill(
                    Path(ellipseIn: point), with: .color(.white.opacity(i.isMultiple(of: 3) ? 0.85 : 0.42)))
            }
            for i in 0..<9 {
                let x = CGFloat(i) * w / 8
                let height = CGFloat([0.32, 0.55, 0.4, 0.25, 0.39, 0.3, 0.5, 0.61, 0.33][i]) * h
                for tier in 0...2 {
                    let y = h - height + CGFloat(tier) * height * 0.24
                    let radius = height * (0.19 + 0.055 * CGFloat(tier))
                    var tree = Path()
                    tree.move(to: CGPoint(x: x, y: y))
                    tree.addLine(to: CGPoint(x: x - radius, y: y + height * 0.49))
                    tree.addLine(to: CGPoint(x: x + radius, y: y + height * 0.49))
                    ctx.fill(tree, with: .color((second ? Color.cyan : Color.mint).opacity(0.18)))
                }
            }
            for i in 0...1 {
                let y = h - CGFloat(22 - i * 10)
                var snow = Path()
                snow.move(to: CGPoint(x: 0, y: y))
                snow.addCurve(
                    to: CGPoint(x: w, y: y - 4), control1: CGPoint(x: w * 0.27, y: y + 24),
                    control2: CGPoint(x: w * 0.7, y: y - 28))
                snow.addLine(to: CGPoint(x: w, y: h))
                snow.addLine(to: CGPoint(x: 0, y: h))
                ctx.fill(snow, with: .color(i == 0 ? Color(red: 0.73, green: 0.86, blue: 0.85) : .white))
            }
        }.background(second ? Color(red: 0.14, green: 0.27, blue: 0.39) : pine).accessibilityHidden(true)
    }
}

struct FamilyHome: View {
    @StateObject private var client: LedgerClient
    @Environment(\.scenePhase) private var phase
    @State private var demo = false
    @State private var selected: String?
    @State private var action: Action?
    @State private var confirm: LedgerExchange?
    @StateObject private var relay = CardRelay()

    init(endpoint: Endpoint) {
        _client = StateObject(wrappedValue: LedgerClient(endpoint: endpoint))
    }

    var body: some View {
        ScrollView {
            VStack(spacing: 20) {
                HStack {
                    Image(systemName: "snowflake").font(.title2.bold()).foregroundStyle(lime)
                        .frame(width: 40, height: 40).background(pine, in: RoundedRectangle(cornerRadius: 13))
                    Text("Penny Flurry").font(.system(.title2, design: .rounded, weight: .black))
                    Spacer()
                    if client.busy {
                        ProgressView()
                    } else if client.family != nil {
                        Button {
                            Task { await client.refresh() }
                        } label: {
                            Image(systemName: "arrow.clockwise").frame(width: 44, height: 44).background(
                                .white, in: Circle())
                        }.accessibilityLabel("Refresh balances")
                    }
                }
                if let message = client.message {
                    Text(message).font(.subheadline).foregroundStyle(.red).frame(
                        maxWidth: .infinity, alignment: .leading)
                }
                if let family = client.family,
                    let child = family.children.first(where: { $0.id == selected }) ?? family.children.first,
                    let details = client.details[child.id]
                {
                    book(family, child, details)
                    cardSync
                } else {
                    gate
                }
                HStack {
                    Button {
                        demo = true
                    } label: {
                        Label("Bluetooth demo", systemImage: "antenna.radiowaves.left.and.right")
                    }
                    Spacer()
                    Link(destination: client.endpoint.dashboard) {
                        Label("Dashboard", systemImage: "arrow.up.right.square")
                    }
                }.font(.subheadline.bold()).padding(.vertical, 8)
            }.padding(20).disabled(client.busy)
        }.background(paper.ignoresSafeArea()).foregroundStyle(ink)
            .refreshable { if client.family == nil { await client.health() } else { await client.refresh() } }
            .sheet(isPresented: $demo) {
                NavigationStack {
                    Home().toolbar { Button("Done") { demo = false } }
                }
            }
            .overlay {
                if phase != .active {
                    paper.ignoresSafeArea().overlay(Image(systemName: "lock.fill").font(.largeTitle))
                }
            }
            .onChange(of: phase) { _, next in
                if next == .background {
                    relay.stop()
                    action = nil
                    confirm = nil
                    selected = nil
                    client.lock()
                }
                if next == .active && client.family == nil { Task { await client.health() } }
            }
            .task { await client.health() }
            .task(id: client.family?.children.compactMap { $0.unresolved?.requestId }) {
                while client.family?.children.contains(where: { $0.unresolved?.state == "requested" }) == true
                {
                    do { try await Task.sleep(for: .seconds(4)) } catch { break }
                    if !Task.isCancelled { await client.refresh() }
                }
            }
    }

    private var cardSync: some View {
        HStack(spacing: 12) {
            Image(systemName: relay.phase == .connected ? "dot.radiowaves.left.and.right" : "wave.3.right")
                .font(.title3.bold()).foregroundStyle(pine).frame(width: 40, height: 40)
                .background(lime, in: Circle())
            VStack(alignment: .leading, spacing: 2) {
                Text("Card sync").font(.headline)
                Text(syncStatus).font(.subheadline).foregroundStyle(.secondary)
            }
            Spacer()
            Button(relay.active ? "Stop" : "Start") {
                if relay.active {
                    relay.stop()
                } else {
                    relay.onSynced = { Task { await client.refresh() } }
                    relay.start { [client] frame in try await client.cardExchange(frame) }
                }
            }.font(.subheadline.bold()).padding(.horizontal, 16).frame(minHeight: 40)
                .background(.white, in: Capsule())
        }.padding(14).background(.white.opacity(0.6), in: RoundedRectangle(cornerRadius: 18))
            .accessibilityElement(children: .combine)
    }

    private var syncStatus: String {
        switch relay.phase {
        case .off: return "Relay a nearby card's sync over Bluetooth."
        case .waiting: return "Waiting for Bluetooth…"
        case .looking: return "Unlock the card to connect."
        case .connected:
            return relay.syncs == 0 ? "Connected. Syncing…" : "Connected · \(relay.syncs) synced"
        case .failed(let why): return why
        }
    }

    private var gate: some View {
        VStack(alignment: .leading, spacing: 20) {
            ZStack(alignment: .bottom) {
                SnowScene()
                HStack(alignment: .bottom, spacing: 22) {
                    Pet(index: 0).frame(width: 92, height: 88)
                    Pet(index: 1).frame(width: 78, height: 65)
                }.padding(.bottom, 19)
            }.frame(height: 188)
            VStack(alignment: .leading, spacing: 14) {
                Label(
                    client.online == nil
                        ? "Checking home Pi"
                        : client.online == true ? "Home Pi connected" : "Home Pi offline",
                    systemImage: client.online == true ? "checkmark.circle.fill" : "network"
                )
                .font(.subheadline.bold()).foregroundStyle(pine)
                Text("Family ledger").font(.system(.largeTitle, design: .rounded, weight: .black))
                Text(
                    client.online == false
                        ? "Connect to the internet to reach your family’s accounts."
                        : client.saved
                            ? "Unlock to check balances, record a deposit or request a withdrawal."
                            : "Use your parent passkey to see both kids’ accounts. You can create one when you sign in."
                )
                .font(.body).foregroundStyle(ink.opacity(0.8)).fixedSize(horizontal: false, vertical: true)
                if client.online == false {
                    Button("Try again") { Task { await client.health() } }.buttonStyle(BigButton())
                } else if client.saved {
                    Button {
                        Task { await client.unlock() }
                    } label: {
                        Label("Unlock ledger", systemImage: "faceid")
                    }.buttonStyle(BigButton())
                    Button("Sign in with passkey") { Task { await client.login() } }.frame(
                        maxWidth: .infinity)
                } else {
                    Button {
                        Task { await client.login() }
                    } label: {
                        Label("Sign in with passkey", systemImage: "person.badge.key")
                    }.buttonStyle(BigButton())
                }
            }.padding(.horizontal, 22).padding(.bottom, 25)
        }.background(.white, in: RoundedRectangle(cornerRadius: 26)).clipShape(
            RoundedRectangle(cornerRadius: 26))
    }

    @ViewBuilder private func book(_ family: Family, _ child: Child, _ details: Details) -> some View {
        balances(family, child, details)
        actions(family, child, details)
        if let r = client.depositReceipt, r.childId == child.id {
            let verb = r.direction == "withdraw" ? "Took out" : "Deposited"
            let place = r.direction == "withdraw" ? " from " : " in "
            let summary = verb + " \(money(r.amountCents))" + place + "\(r.account.capitalized) · Receipt \(r.receiptId.prefix(8))"
            Label(summary, systemImage: "checkmark.circle.fill")
                .font(.subheadline.bold()).foregroundStyle(pine)
        }
        RecentActivity(entries: details.history)
        HStack {
            if let date = client.synced { Text("Synced " + date.formatted(date: .omitted, time: .shortened)) }
            Spacer()
            Button("Sign out") { Task { await client.signOut() } }
        }.font(.footnote.weight(.medium))
    }

    @ViewBuilder private func balances(_ family: Family, _ child: Child, _ details: Details) -> some View {
        HStack {
            ForEach(family.children) { kid in
                Button {
                    selected = kid.id
                } label: {
                    HStack {
                        Pet(index: client.details[kid.id]?.pet ?? 0).frame(width: 32, height: 30)
                        Text(kid.displayName).font(.headline)
                    }.frame(maxWidth: .infinity, minHeight: 48)
                        .background(kid.id == child.id ? .white : Color.clear, in: Capsule())
                }.accessibilityAddTraits(kid.id == child.id ? .isSelected : [])
            }
        }.padding(4).background(ink.opacity(0.065), in: Capsule())
        VStack(spacing: 0) {
            ZStack(alignment: .bottomTrailing) {
                SnowScene(second: family.children.first?.id != child.id)
                HStack(alignment: .bottom) {
                    VStack(alignment: .leading, spacing: 5) {
                        Text("TOTAL").tracking(1).font(.caption.bold()).foregroundStyle(lime)
                        Text(money(child.total)).font(.system(size: 44, weight: .bold, design: .rounded))
                            .lineLimit(1).minimumScaleFactor(0.6)
                    }.foregroundStyle(.white)
                    Spacer()
                    Pet(index: details.pet).frame(width: 76, height: 63)
                }.padding(.horizontal, 20).padding(.bottom, 36)
            }.frame(height: 143)
            ForEach(child.accounts) { jar in
                HStack(spacing: 13) {
                    Image(systemName: Jar(rawValue: jar.id.capitalized)?.icon ?? "star")
                        .font(.headline).frame(width: 38, height: 38)
                        .background(
                            jar.id == "spend"
                                ? lime
                                : jar.id == "grow" ? Color.cyan.opacity(0.18) : Color.orange.opacity(0.23),
                            in: Circle())
                    VStack(alignment: .leading, spacing: 4) {
                        Text(jar.id.capitalized).font(.headline)
                        Text("\((Double(jar.annualBps)/100).formatted())% yearly · " + jar.rule).font(
                            .caption
                        ).foregroundStyle(.secondary)
                    }
                    Spacer()
                    Text(money(jar.balanceCents)).font(.system(.title3, design: .rounded, weight: .bold))
                }.padding(.horizontal, 17).padding(.vertical, 12)
            }
            if let other = details.profile.external {
                Text("External · " + other.asOf + " · " + money(other.balanceCents)).font(.footnote).padding(
                    8)
            }
            Divider()
            Label(
                details.cardId == nil ? "No card yet · cash entries only" : "Card paired",
                systemImage: "rectangle.connected.to.line.below"
            )
            .font(.footnote.bold()).padding(14)
        }.background(.white).clipShape(RoundedRectangle(cornerRadius: 25))
    }

    @ViewBuilder private func actions(_ family: Family, _ child: Child, _ details: Details) -> some View {
        if let q = child.unresolved {
            VStack(spacing: 10) {
                Text(q.direction.capitalized + " " + money(q.amountCents) + " · " + q.account.capitalized)
                    .font(.headline)
                if q.state == "requested" {
                    Text(
                        "Waiting for the card until " + q.expiresAt.formatted(date: .omitted, time: .standard)
                    )
                    if q.initiatorId == family.actorId {
                        Button("Cancel request") { Task { await client.cancel(q) } }
                    }
                } else if q.initiatorId == family.actorId {
                    Text("Check whether this exchange was completed before you mark it done.")
                    Button("Check receipt") { confirm = q }
                } else {
                    Text("The other parent has this receipt.")
                }
            }.confirmationDialog(
                "Already completed this exchange?",
                isPresented: Binding(get: { confirm != nil }, set: { if !$0 { confirm = nil } }),
                titleVisibility: .visible, presenting: confirm
            ) { item in
                Button("Yes, mark complete") { Task { await client.acknowledge(item) } }
            }
        } else {
            HStack(spacing: 10) {
                Button {
                    action = .deposit
                } label: {
                    Label("Deposit", systemImage: "plus")
                }.buttonStyle(BigButton())
                Button {
                    action = .withdraw
                } label: {
                    Label("Withdraw", systemImage: "minus")
                }.buttonStyle(BigButton(dark: false))
            }.sheet(item: $action) { choice in
                PreviewExchange(child: child, paired: details.cardId != nil, action: choice) { entry in
                    action = nil
                    Task {
                        switch entry {
                        case .deposit(let deposit): await client.deposit(deposit)
                        case .withdraw(let jar, let cents): await client.withdraw(child, jar: jar, cents: cents)
                        }
                    }
                }
            }
        }
    }
}

private struct RecentActivity: View {
    let entries: [Details.Entry]
    @State private var showInterest = false

    private var label: [String: String] {
        ["opening": "Opening balance", "deposit": "Deposit", "withdraw": "Withdrawal",
         "reversal": "Reversal", "interest correction": "Interest correction"]
    }
    private var shown: [Details.Entry] {
        Array(entries.filter { showInterest || $0.kind != "interest" }.prefix(showInterest ? 40 : 12))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Recent activity").font(.headline)
                Spacer()
                Toggle("Interest", isOn: $showInterest).toggleStyle(.button).font(.caption)
            }
            ForEach(shown.indices, id: \.self) { index in
                let row = shown[index]
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text((label[row.kind] ?? row.kind.capitalized) + " · " + row.account.capitalized)
                        Text(row.day).font(.caption).foregroundStyle(.secondary)
                        if !row.reason.isEmpty && row.kind != "opening" {
                            Text(row.reason).font(.footnote).foregroundStyle(pine)
                        }
                    }
                    Spacer()
                    Text(row.kind.hasPrefix("interest")
                        ? row.cents.formatted(.number.precision(.fractionLength(0...4))) + "¢"
                        : (row.cents < 0 ? "−" : "") + money(Int(abs(row.cents))))
                        .monospacedDigit().bold()
                }.font(.subheadline)
            }
            Text("Daily interest carries forward, including fractions of a cent.")
                .font(.caption).foregroundStyle(.secondary)
        }.padding(18).background(.white, in: RoundedRectangle(cornerRadius: 22))
    }
}

struct PreviewExchange: View {
    enum Submission {
        case deposit(CashDeposit)
        case withdraw(Account, Int)
    }
    let child: Child
    let paired: Bool
    let action: Action
    let submit: (Submission) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var selected: String
    @State private var amount = ""
    @State private var note = ""
    @State private var review: CashDeposit?

    init(child: Child, paired: Bool, action: Action, account: String = "spend",
         submit: @escaping (Submission) -> Void) {
        self.child = child
        self.paired = paired
        self.action = action
        self.submit = submit
        _selected = State(initialValue: account)
    }

    private var cents: Int? {
        let input = amount.replacingOccurrences(of: ",", with: ".")
        guard input.wholeMatch(of: #/[0-9]{1,4}(\.[0-9]{1,2})?/#) != nil,
            let d = Decimal(string: input, locale: Locale(identifier: "en_US_POSIX")), d > 0
        else { return nil }
        return NSDecimalNumber(decimal: d * 100).intValue
    }
    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    Text(child.displayName).font(.headline)
                    Picker("Account", selection: $selected) {
                        ForEach(child.accounts) { jar in Text(jar.id.capitalized).tag(jar.id) }
                    }.pickerStyle(.segmented)
                    HStack {
                        Text("$")
                        TextField("0.00", text: $amount).keyboardType(.decimalPad).accessibilityLabel(
                            "Dollar amount")
                    }.font(.system(.largeTitle, design: .rounded, weight: .bold)).padding().background(
                        .white, in: RoundedRectangle(cornerRadius: 15))
                    HStack {
                        ForEach([1, 5, 10, 20], id: \.self) { n in
                            Button("$" + String(n)) { amount = String(n) }
                                .frame(maxWidth: .infinity, minHeight: 44).background(.white, in: Capsule())
                        }
                    }.font(.headline)
                    if let jar = child.accounts.first(where: { $0.id == selected }), let cents {
                        let after = jar.balanceCents + (action == .deposit ? cents : -cents)
                        if action == .withdraw && jar.nextWithdrawalAt != nil {
                            Text(jar.rule)
                        } else if after < 0 {
                            Text("Only " + money(jar.balanceCents) + " available.")
                        } else {
                            VStack(alignment: .leading, spacing: 10) {
                                Text(jar.id.capitalized + " · " + jar.rule).font(.subheadline)
                                    .foregroundStyle(lime)
                                Text(money(jar.balanceCents) + " → " + money(after))
                                    .font(.system(.title, design: .rounded, weight: .bold)).lineLimit(1)
                                    .minimumScaleFactor(0.56)
                            }.padding(20).frame(maxWidth: .infinity, alignment: .leading).foregroundStyle(
                                .white
                            ).background(pine, in: RoundedRectangle(cornerRadius: 18))
                            TextField(action == .deposit ? "Note (optional)" : "What was it for? (optional)",
                                text: $note).textFieldStyle(.roundedBorder)
                            if note.unicodeScalars.count > 160 {
                                Text("Use up to 160 characters.").font(.footnote).foregroundStyle(.red)
                            }
                            let tooLong = note.unicodeScalars.count > 160
                            let entry = CashDeposit(child: child, jar: jar, cents: cents,
                                note: note.trimmingCharacters(in: .whitespacesAndNewlines),
                                withdraw: action == .withdraw)
                            if action == .deposit {
                                Button("Review deposit") { review = entry }
                                    .buttonStyle(BigButton()).disabled(tooLong)
                            } else {
                                if paired {
                                    Button("Request card approval") { submit(.withdraw(jar, cents)) }
                                        .buttonStyle(BigButton())
                                }
                                Button("Record cash withdrawal") { review = entry }
                                    .buttonStyle(BigButton(dark: !paired)).disabled(tooLong)
                            }
                        }
                    } else {
                        Text("Enter $0.01 to $9,999.99.")
                    }
                }.padding(20)
            }.scrollDismissesKeyboard(.interactively).background(paper.ignoresSafeArea()).foregroundStyle(ink)
                .navigationTitle(action.rawValue).toolbar { Button("Done") { dismiss() } }
                .alert(
                    review?.withdraw == true ? "Confirm cash handed over" : "Confirm cash received",
                    isPresented: Binding(get: { review != nil }, set: { if !$0 { review = nil } }),
                    presenting: review
                ) { deposit in
                    Button((deposit.withdraw ? "I gave " : "I received ") + money(deposit.cents)) {
                        submit(.deposit(deposit))
                    }
                    Button("Cancel", role: .cancel) {}
                } message: { deposit in
                    Text(deposit.withdraw
                        ? "Take " + money(deposit.cents) + " out of " + deposit.child.displayName
                            + " · " + deposit.jar.id.capitalized + " now? No card needed."
                        : "Add " + money(deposit.cents) + " to " + deposit.child.displayName
                            + " · " + deposit.jar.id.capitalized + " immediately?")
                }
        }
    }
}
