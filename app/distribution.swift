import AppKit

final class DistributionController: NSObject, NSApplicationDelegate {
    private let state = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/UEFN MetalSharp")
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 620, height: 410),
        styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered,
        defer: false
    )
    private let status = NSTextField(wrappingLabelWithString: "")
    private let log = NSTextView.scrollableTextView()
    private var process: Process?
    private var signInSheet: NSAlert?
    private var existing: String?

    private lazy var signIn = NSButton(title: "Sign In to Epic", target: self, action: #selector(beginSignIn))
    private lazy var install = NSButton(title: "", target: self, action: #selector(installContent))
    private lazy var launch = NSButton(title: "Launch UEFN", target: self, action: #selector(launchEditor))
    private lazy var repair = NSButton(title: "Repair Download", target: self, action: #selector(repairContent))
    private lazy var choose = NSButton(title: "Use Existing Files…", target: self, action: #selector(chooseFiles))

    func applicationDidFinishLaunching(_ notification: Notification) {
        existing = UserDefaults.standard.string(forKey: "ExistingFortniteFolder")
        window.title = "UEFN for Apple Silicon"
        window.minSize = NSSize(width: 580, height: 360)
        window.isReleasedWhenClosed = false
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Quit UEFN for Apple Silicon", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        menu.addItem(appItem)
        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        menu.addItem(editItem)
        NSApp.mainMenu = menu

        let title = NSTextField(labelWithString: "UEFN for Apple Silicon")
        title.font = .systemFont(ofSize: 25, weight: .semibold)
        let subtitle = NSTextField(labelWithString: "Apple Silicon · D3D12 through Mullion · Test build")
        subtitle.textColor = .secondaryLabelColor
        let actions = NSStackView(views: [signIn, install, launch])
        let more = NSStackView(views: [
            choose, repair,
            NSButton(title: "Show Data Folder", target: self, action: #selector(showData)),
        ])
        let text = log.documentView as? NSTextView
        text?.isEditable = false
        text?.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        log.hasVerticalScroller = true

        let layout = NSStackView(views: [title, subtitle, status, actions, more, log])
        layout.orientation = .vertical
        layout.alignment = .leading
        layout.spacing = 12
        layout.translatesAutoresizingMaskIntoConstraints = false
        guard let content = window.contentView else { return }
        content.addSubview(layout)
        NSLayoutConstraint.activate([
            layout.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 20),
            layout.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -20),
            layout.topAnchor.constraint(equalTo: content.topAnchor, constant: 18),
            layout.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -18),
            log.widthAnchor.constraint(equalTo: layout.widthAnchor),
            status.widthAnchor.constraint(equalTo: layout.widthAnchor),
        ])
        refresh()
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard process == nil else {
            append("\nClose UEFN or wait for the current operation to finish before quitting.\n")
            return .terminateCancel
        }
        return .terminateNow
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }

    private func refresh() {
        let ready = state.appendingPathComponent("Content/build.txt")
        let build = (try? String(contentsOf: ready, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        install.title = build == nil ? "Install Fortnite + UEFN" : "Update Fortnite + UEFN"
        let idle = process == nil
        signIn.isEnabled = idle
        install.isEnabled = idle
        launch.isEnabled = idle && (build != nil || existing != nil)
        choose.isEnabled = idle
        repair.isEnabled = idle && FileManager.default.fileExists(atPath: state.appendingPathComponent("Content/Fortnite").path)
        if let existing {
            status.stringValue = "Using existing files in \((existing as NSString).lastPathComponent)"
        } else if let build {
            status.stringValue = "Installed \(build)"
        } else {
            status.stringValue = "Sign in to Epic to install both titles, or select an existing Windows installation."
        }
    }

    private func append(_ message: String) {
        guard let text = log.documentView as? NSTextView else { return }
        let storage = text.textStorage
        storage?.append(NSAttributedString(string: message, attributes: [
            .font: NSFont.monospacedSystemFont(ofSize: 11, weight: .regular),
            .foregroundColor: NSColor.labelColor,
        ]))
        if let storage, storage.length > 36_000 {
            storage.deleteCharacters(in: NSRange(location: 0, length: storage.length - 24_000))
        }
        text.scrollToEndOfDocument(nil)
    }

    @discardableResult
    private func run(_ arguments: [String], input: Pipe? = nil) -> Bool {
        guard process == nil, let resources = Bundle.main.resourceURL else { return false }
        let task = Process()
        let output = Pipe()
        task.executableURL = resources.appendingPathComponent("Tool/uefn-tool")
        task.arguments = arguments
        task.standardOutput = output
        task.standardError = output
        task.standardInput = (input as Any?) ?? FileHandle.nullDevice
        output.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let data = handle.availableData
            if data.isEmpty {
                handle.readabilityHandler = nil
            } else {
                let message = String(decoding: data, as: UTF8.self)
                DispatchQueue.main.async { self?.append(message) }
            }
        }
        task.terminationHandler = { [weak self] task in
            let result = task.terminationStatus
            DispatchQueue.main.async {
                guard let self else { return }
                if let sheet = self.signInSheet {
                    self.window.endSheet(sheet.window, returnCode: .cancel)
                }
                if result == 0 && arguments[0] == "install" {
                    self.existing = nil
                    UserDefaults.standard.removeObject(forKey: "ExistingFortniteFolder")
                }
                self.process = nil
                self.refresh()
                if result != 0 { self.append("\nOperation ended with status \(result).\n") }
            }
        }
        do {
            try task.run()
            process = task
            refresh()
            return true
        } catch {
            output.fileHandleForReading.readabilityHandler = nil
            append("Could not start launcher. \(error.localizedDescription)\n")
            return false
        }
    }

    @objc private func beginSignIn() {
        let input = Pipe()
        guard run(["sign-in"], input: input) else { return }
        let sheet = NSAlert()
        sheet.messageText = "Sign in to Epic"
        sheet.informativeText = "Epic sign-in opens in your browser. Paste the one-time authorization code or the JSON response shown after sign-in."
        sheet.addButton(withTitle: "Continue")
        sheet.addButton(withTitle: "Cancel")
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 360, height: 24))
        field.placeholderString = "Authorization code"
        sheet.accessoryView = field
        sheet.window.initialFirstResponder = field
        signInSheet = sheet
        sheet.beginSheetModal(for: window) { [weak self] response in
            defer {
                try? input.fileHandleForWriting.close()
                self?.signInSheet = nil
            }
            guard response == .alertFirstButtonReturn else { return }
            let value = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            let json = (try? JSONSerialization.jsonObject(with: Data(value.utf8))) as? [String: Any]
            let code = (json?["authorizationCode"] as? String) ?? value
            field.stringValue = ""
            try? input.fileHandleForWriting.write(contentsOf: Data((code + "\n").utf8))
        }
    }

    @objc private func installContent() {
        run(["install"])
    }

    @objc private func launchEditor() {
        run(["launch"] + (existing.map { [$0] } ?? []))
    }

    @objc private func repairContent() {
        let alert = NSAlert()
        alert.messageText = "Re-download Fortnite and UEFN?"
        alert.informativeText = "Repair replaces the managed Epic files and verifies them after download. Your projects and Wine settings stay in place."
        alert.addButton(withTitle: "Re-download")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { [weak self] response in
            if response == .alertFirstButtonReturn { self?.run(["repair"]) }
        }
    }

    @objc private func chooseFiles() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Choose the Windows Fortnite folder that contains FortniteGame and the UEFN editor."
        panel.prompt = "Use Folder"
        panel.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let self, let folder = panel.url else { return }
            let editor = folder.appendingPathComponent(
                "FortniteGame/Binaries/Win64/UnrealEditorFortnite-Win64-Shipping.exe"
            )
            guard FileManager.default.fileExists(atPath: editor.path) else {
                self.append("The selected folder does not contain the Windows UEFN editor.\n")
                return
            }
            self.existing = folder.path
            UserDefaults.standard.set(folder.path, forKey: "ExistingFortniteFolder")
            self.refresh()
        }
    }

    @objc private func showData() {
        do {
            try FileManager.default.createDirectory(at: state, withIntermediateDirectories: true)
            NSWorkspace.shared.open(state)
        } catch {
            append("Could not open data folder. \(error.localizedDescription)\n")
        }
    }
}

let application = NSApplication.shared
let controller = DistributionController()
application.setActivationPolicy(.regular)
application.delegate = controller
application.run()
