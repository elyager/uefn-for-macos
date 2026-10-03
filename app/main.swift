import AppKit

final class Manager: NSObject, NSApplicationDelegate {
    var window: NSWindow!
    let output = NSTextView()
    let status = NSTextField(labelWithString: "Ready")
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
        stack.addArrangedSubview(NSTextField(wrappingLabelWithString: "Prepare UEFN from a local Fortnite folder, check the installation, or launch with D3D12. Preparation does not update or repair existing game files. Close UEFN before preparation."))
        let row = NSStackView()
        row.spacing = 8
        for title in ["Prepare", "Check", "Launch", "View Logs"] {
            let button = NSButton(title: title, target: self, action: #selector(action(_:)))
            button.bezelStyle = .rounded
            if title == "Prepare" {
                button.toolTip = "Copies game files into an absent native game folder. Existing files are preserved; this does not repair partial installations."
            }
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
        output.autoresizingMask = [.width]
        output.isVerticallyResizable = true
        output.textContainer!.widthTracksTextView = true
        scroll.documentView = output
        stack.addArrangedSubview(scroll)
        scroll.widthAnchor.constraint(equalTo: stack.widthAnchor).isActive = true
        append("Workspace: \(root.path)\n\nARM64/FEX runtime with D3D12. Use Check before Launch. Review logs and the editor to confirm startup and usability.\n")
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func append(_ text: String) {
        output.textStorage?.append(NSAttributedString(string: text))
        if output.string.count > 200_000 { output.string = String(output.string.suffix(150_000)) }
        output.scrollToEndOfDocument(nil)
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
        let commands: [[String]]
        switch title {
        case "Prepare":
            let panel = NSOpenPanel()
            panel.title = "Choose a working Fortnite folder"
            panel.message = "Select the Fortnite folder containing FortniteGame. Only game files are cloned."
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.allowsMultipleSelection = false
            guard panel.runModal() == .OK, let source = panel.url else { return }
            commands = [["run-native-uefn.sh", "--macos", "26", "--prepare", "--source", source.path]]
        case "Check": commands = [["run-native-uefn.sh", "--macos", "26", "--check"]]
        case "Launch": commands = [["run-native-uefn.sh", "--macos", "26", "--rhi", "d3d12"]]
        default: return
        }
        busy = true
        buttons.forEach { $0.isEnabled = false }
        status.stringValue = "\(title) running…"
        append("\n— \(title) —\n")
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
                defer { try? log.close() }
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
            let message = failure ?? (title == "Launch" ? "Launcher exited. Review logs to confirm editor status." : "\(title) completed.")
            DispatchQueue.main.async {
                self.busy = false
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
        alert.informativeText = "Wait for maintenance to finish, or close UEFN normally before quitting the manager."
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
