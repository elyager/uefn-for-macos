import AppKit

enum RuntimeProfile: Int, CaseIterable {
    case rosetta, appleSilicon

    var title: String {
        switch self {
        case .rosetta: return "Rosetta 2 — MetalSharp"
        case .appleSilicon: return "Apple Silicon — Experimental"
        }
    }

    var launcher: String {
        self == .rosetta ? "run-metalsharp-rosetta.sh" : "run-native-uefn.sh"
    }

    var description: String {
        switch self {
        case .rosetta: return "MetalSharp Wine x86_64 with D3DMetal. Uses its own Wine profile and the installed Fortnite files."
        case .appleSilicon: return "ARM64 Wine + FEX with Madeira D3D12 → Metal. Earlier tests showed a black window; editor usability remains unverified."
        }
    }

    func command(for action: String) -> [String]? {
        switch action {
        case "Check": return [launcher, "--check"]
        case "Launch": return [launcher]
        default: return nil
        }
    }
}

func pruneManagerLogs(in directory: URL, keeping current: URL) throws {
    let manager = FileManager.default
    let keys: Set<URLResourceKey> = [.isRegularFileKey, .isSymbolicLinkKey, .contentModificationDateKey]
    let entries = try manager.contentsOfDirectory(at: directory, includingPropertiesForKeys: Array(keys))
    var previous: [(url: URL, date: Date)] = []
    for url in entries where url.lastPathComponent != current.lastPathComponent && url.lastPathComponent.hasPrefix("manager-") && url.pathExtension == "log" {
        let values = try url.resourceValues(forKeys: keys)
        guard values.isRegularFile == true, values.isSymbolicLink != true else { continue }
        previous.append((url, values.contentModificationDate ?? .distantPast))
    }
    for entry in previous.sorted(by: { $0.date > $1.date }).dropFirst(2) {
        try manager.removeItem(at: entry.url)
    }
}

final class Manager: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    let output = NSTextView()
    let status = NSTextField(labelWithString: "Ready")
    let profiles = NSPopUpButton(frame: .zero, pullsDown: false)
    let profileDescription = NSTextField(wrappingLabelWithString: "")
    var buttons: [NSButton] = []
    var busy = false
    let root = URL(fileURLWithPath: Bundle.main.object(forInfoDictionaryKey: "UEFNWorkspace") as? String ?? "")

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let item = NSMenuItem()
        menu.addItem(item)
        item.submenu = NSMenu()
        item.submenu!.addItem(withTitle: "Quit UEFN Manager", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = menu
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 740, height: 480), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "UEFN Manager"
        window.minSize = NSSize(width: 650, height: 400)
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 14
        stack.translatesAutoresizingMaskIntoConstraints = false
        let view = window.contentView!
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 20),
            stack.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -20),
            stack.topAnchor.constraint(equalTo: view.topAnchor, constant: 20),
            stack.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -20)
        ])
        let heading = NSTextField(labelWithString: "UEFN on macOS")
        heading.font = .boldSystemFont(ofSize: 24)
        stack.addArrangedSubview(heading)
        stack.addArrangedSubview(NSTextField(wrappingLabelWithString: "Choose a prepared runtime, check its installation, then launch UEFN with D3D12. Close the editor before switching runtimes."))
        let selection = NSStackView()
        selection.spacing = 8
        selection.addArrangedSubview(NSTextField(labelWithString: "Runtime:"))
        profiles.addItems(withTitles: RuntimeProfile.allCases.map { $0.title })
        profiles.target = self
        profiles.action = #selector(profileChanged(_:))
        selection.addArrangedSubview(profiles)
        stack.addArrangedSubview(selection)
        stack.addArrangedSubview(profileDescription)
        profileChanged(profiles)
        let row = NSStackView()
        row.spacing = 8
        for title in ["Check", "Launch", "View Logs"] {
            let button = NSButton(title: title, target: self, action: #selector(action(_:)))
            button.bezelStyle = .rounded
            row.addArrangedSubview(button)
            if title != "View Logs" { buttons.append(button) }
        }
        stack.addArrangedSubview(row)
        stack.addArrangedSubview(status)
        let scroll = NSScrollView()
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        output.isEditable = false
        output.font = .monospacedSystemFont(ofSize: 12, weight: .regular)
        output.textColor = .textColor
        output.backgroundColor = .textBackgroundColor
        output.autoresizingMask = [.width]
        output.isVerticallyResizable = true
        output.textContainer!.widthTracksTextView = true
        scroll.documentView = output
        stack.addArrangedSubview(scroll)
        scroll.widthAnchor.constraint(equalTo: stack.widthAnchor).isActive = true
        append("Workspace: \(root.path)\n\nUse Check before Launch. Both options use the installed Fortnite and UEFN files with D3D12. Review the editor and logs to confirm startup and usability.\n")
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func append(_ text: String) {
        output.textStorage?.append(NSAttributedString(string: text, attributes: [
            .foregroundColor: NSColor.textColor,
            .font: output.font ?? NSFont.monospacedSystemFont(ofSize: 12, weight: .regular)
        ]))
        if output.string.count > 200_000 { output.string = String(output.string.suffix(150_000)) }
        output.scrollToEndOfDocument(nil)
    }

    @objc func profileChanged(_ sender: NSPopUpButton) {
        guard let profile = RuntimeProfile(rawValue: sender.indexOfSelectedItem) else { return }
        profileDescription.stringValue = profile.description
        status.stringValue = "\(profile.title) ready"
    }

    @objc func action(_ sender: NSButton) {
        let title = sender.title
        if title == "View Logs" {
            do {
                let logs = root.appendingPathComponent("logs")
                try FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
                NSWorkspace.shared.open(logs)
            } catch { append("Cannot open logs: \(error.localizedDescription)\n") }
            return
        }
        guard !busy else { return }
        guard let profile = RuntimeProfile(rawValue: profiles.indexOfSelectedItem),
              let command = profile.command(for: title) else { return }
        let commands = [command]
        busy = true
        profiles.isEnabled = false
        buttons.forEach { $0.isEnabled = false }
        status.stringValue = "\(profile.title): \(title) running…"
        append("\n— \(profile.title): \(title) —\n")
        DispatchQueue.global(qos: .userInitiated).async { [self] in
            var failure: String?
            do {
                let logs = root.appendingPathComponent("logs")
                try FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
                let url = logs.appendingPathComponent("manager-\(UUID().uuidString).log")
                guard FileManager.default.createFile(atPath: url.path, contents: nil, attributes: [.posixPermissions: 0o600]) else {
                    throw NSError(domain: "UEFNManager", code: 1, userInfo: [NSLocalizedDescriptionKey: "Cannot create operation log."])
                }
                let log = try FileHandle(forWritingTo: url)
                defer {
                    try? log.close()
                    do { try pruneManagerLogs(in: logs, keeping: url) }
                    catch {
                        let warning = "Cannot prune manager logs: \(error.localizedDescription)\n"
                        DispatchQueue.main.async { self.append(warning) }
                    }
                }
                for command in commands {
                    let process = Process()
                    process.executableURL = URL(fileURLWithPath: "/bin/bash")
                    process.arguments = [root.appendingPathComponent("bin").appendingPathComponent(command[0]).path] + Array(command.dropFirst())
                    process.currentDirectoryURL = root
                    var env = ProcessInfo.processInfo.environment
                    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
                    env["PYTHONUNBUFFERED"] = "1"
                    process.environment = env
                    process.standardInput = FileHandle.nullDevice
                    let pipe = Pipe()
                    process.standardOutput = pipe
                    process.standardError = pipe
                    let header = "Running bin/\(command.joined(separator: " "))\n"
                    try log.write(contentsOf: Data(header.utf8))
                    DispatchQueue.main.async { self.append(header) }
                    try process.run()
                    try? pipe.fileHandleForWriting.close()
                    var pending = Data()
                    // Drain output before waiting, so verbose scripts cannot fill the pipe and stall.
                    while true {
                        let data = pipe.fileHandleForReading.availableData
                        if data.isEmpty { break }
                        // Keep draining even if persisting output fails, preserving process ownership.
                        do { try log.write(contentsOf: data) } catch { failure = "Could not save all output: \(error.localizedDescription)" }
                        pending.append(data)
                        if let text = String(data: pending, encoding: .utf8) {
                            pending.removeAll(keepingCapacity: true)
                            DispatchQueue.main.async { self.append(text) }
                        } else if pending.count > 8192 {
                            let text = String(decoding: pending, as: UTF8.self)
                            pending.removeAll(keepingCapacity: true)
                            DispatchQueue.main.async { self.append(text) }
                        }
                    }
                    if !pending.isEmpty {
                        let text = String(decoding: pending, as: UTF8.self)
                        DispatchQueue.main.async { self.append(text) }
                    }
                    process.waitUntilExit()
                    try log.write(contentsOf: Data("Exit code: \(process.terminationStatus)\n".utf8))
                    if process.terminationStatus != 0 {
                        failure = "\(command[0]) failed (exit \(process.terminationStatus)). See logs."
                    }
                    if failure != nil { break }
                }
            } catch { failure = error.localizedDescription }
            let message = failure ?? (title == "Launch" ? "\(profile.title) launcher exited. Review logs to confirm editor status." : "\(profile.title): \(title) completed.")
            DispatchQueue.main.async {
                self.busy = false
                self.profiles.isEnabled = true
                self.buttons.forEach { $0.isEnabled = true }
                self.status.stringValue = message
                self.append(message + "\n")
            }
        }
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard busy else { return .terminateNow }
        let alert = NSAlert()
        alert.messageText = "An operation is still running"
        alert.informativeText = "Wait for the check to finish, or close UEFN normally before quitting the manager."
        alert.runModal()
        return .terminateCancel
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { !busy }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }
}
let app = NSApplication.shared
let delegate = Manager()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
