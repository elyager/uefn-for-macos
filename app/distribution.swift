import AppKit

#if SPARKLE_UPDATES
import Sparkle

private final class LauncherUpdateDriver: SPUStandardUserDriver {
    var installOnCheck = false

    override func showUserInitiatedUpdateCheck(cancellation: @escaping () -> Void) {
        if !installOnCheck {
            super.showUserInitiatedUpdateCheck(cancellation: cancellation)
        }
    }

    override func showUpdateFound(with appcastItem: SUAppcastItem, state: SPUUserUpdateState,
                                  reply: @escaping (SPUUserUpdateChoice) -> Void) {
        if installOnCheck && state.userInitiated && !appcastItem.isInformationOnlyUpdate && !appcastItem.isMajorUpgrade {
            reply(.install)
        } else {
            super.showUpdateFound(with: appcastItem, state: state, reply: reply)
        }
    }

    override func showReadyToInstallAndRelaunch() async -> SPUUserUpdateChoice {
        // The user already requested installation.
        .install
    }
}
#endif

final class DistributionController: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let state = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/UEFN MetalSharp")
    private let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 620, height: 410),
        styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered,
        defer: false
    )
    private let status = NSTextField(wrappingLabelWithString: "")
    private let spinner: NSProgressIndicator = {
        let indicator = NSProgressIndicator()
        indicator.style = .spinning
        indicator.controlSize = .small
        indicator.isDisplayedWhenStopped = false
        return indicator
    }()
    private let log = NSTextView.scrollableTextView()
    private var process: Process?
    private var activeOperation: String?
    private var activeStatus: String?
    private var signInSheet: NSAlert?
    private var existing: String?
    private var installingLauncherUpdate = false
    #if SPARKLE_UPDATES
    private let launcherUpdateDriver = LauncherUpdateDriver(hostBundle: .main, delegate: nil)
    private var launcherUpdater: SPUUpdater?
    private var launcherUpdateObservations: [NSKeyValueObservation] = []
    private var resumeLauncherUpdate: (() -> Void)?
    private lazy var updateLauncher = NSButton(
        title: "Update Launcher", target: self, action: #selector(installLauncherUpdate)
    )
    #endif

    private lazy var signIn = NSButton(title: "Sign In to Epic", target: self, action: #selector(beginSignIn))
    private lazy var install = NSButton(title: "", target: self, action: #selector(installContent))
    private lazy var launch = NSButton(title: "Launch UEFN", target: self, action: #selector(launchEditor))
    private lazy var repair = NSButton(title: "Repair Download", target: self, action: #selector(repairContent))
    private lazy var choose = NSButton(title: "Use Existing Files…", target: self, action: #selector(chooseFiles))
    private let renderer = NSPopUpButton(frame: .zero, pullsDown: false)
    private var selectedRenderer: String {
        renderer.selectedItem?.representedObject as? String ?? "d3d12"
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        existing = UserDefaults.standard.string(forKey: "ExistingFortniteFolder")
        window.title = "UEFN for Apple Silicon"
        window.minSize = NSSize(width: 580, height: 360)
        window.isReleasedWhenClosed = false
        window.delegate = self
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        #if SPARKLE_UPDATES
        let checkUpdate = appMenu.addItem(withTitle: "Check for Launcher Updates…", action: #selector(checkForLauncherUpdates), keyEquivalent: "")
        checkUpdate.target = self
        appMenu.addItem(.separator())
        #endif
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

        for (title, value) in [("DX12 / SM6", "d3d12"), ("DX11 / SM5", "d3d11")] {
            renderer.addItem(withTitle: title)
            renderer.item(withTitle: title)?.representedObject = value
        }
        if let saved = UserDefaults.standard.string(forKey: "EditorRenderer"),
           let item = renderer.itemArray.first(where: { ($0.representedObject as? String) == saved }) {
            renderer.select(item)
        }
        renderer.target = self
        renderer.action = #selector(changeRenderer)
        renderer.setAccessibilityLabel("Renderer")
        renderer.toolTip = "DX11 / SM5 can make editing smoother. Use DX12 / SM6 for high-end rendering previews."
        let rendererRow = NSStackView(views: [NSTextField(labelWithString: "Renderer"), renderer])
        rendererRow.spacing = 8

        let actions = NSStackView(views: [signIn, install, launch])
        let more = NSStackView(views: [
            choose, repair,
            NSButton(title: "Show Data Folder", target: self, action: #selector(showData)),
        ])
        let text = log.documentView as? NSTextView
        text?.isEditable = false
        text?.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        log.hasVerticalScroller = true

        let statusRow = NSStackView(views: [spinner, status])
        statusRow.alignment = .centerY
        statusRow.spacing = 8

        var layoutViews: [NSView] = [statusRow, rendererRow, actions, more]
        #if SPARKLE_UPDATES
        updateLauncher.toolTip = "Download an available launcher update and reopen the app."
        layoutViews.append(NSStackView(views: [updateLauncher]))
        #endif
        layoutViews.append(log)
        let layout = NSStackView(views: layoutViews)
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
            statusRow.widthAnchor.constraint(equalTo: layout.widthAnchor),
        ])
        refresh()
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        #if SPARKLE_UPDATES
        startLauncherUpdater()
        #endif
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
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
        let managed = state.appendingPathComponent("Content/Fortnite", isDirectory: true)
        let game = existing.map { URL(fileURLWithPath: $0, isDirectory: true) } ?? managed
        let pending = FileManager.default.fileExists(atPath: game.appendingPathComponent(".uefn-update-pending").path)
        install.title = existing != nil || build != nil ? "Update Fortnite + UEFN" : "Install Fortnite + UEFN"
        if pending { install.title = "Resume Download" }
        let idle = process == nil && !installingLauncherUpdate
        #if SPARKLE_UPDATES
        updateLauncher.isEnabled = idle && launcherUpdater?.canCheckForUpdates == true
            && launcherUpdater?.sessionInProgress == false
        #endif
        signIn.isEnabled = idle
        install.isEnabled = idle
        launch.isEnabled = idle && !pending && (build != nil || existing != nil)
        choose.isEnabled = idle
        renderer.isEnabled = idle
        repair.isEnabled = idle && existing == nil && FileManager.default.fileExists(atPath: managed.path)
        if idle {
            spinner.stopAnimation(nil)
        } else {
            spinner.startAnimation(nil)
        }
        if let activeStatus, !idle {
            status.stringValue = activeStatus
        } else if installingLauncherUpdate {
            status.stringValue = "Updating launcher…"
        } else if pending {
            status.stringValue = "Download incomplete"
        } else if let existing {
            status.stringValue = "Folder: \((existing as NSString).lastPathComponent)"
        } else if let build {
            status.stringValue = "Installed \(build)"
        } else {
            status.stringValue = "Install Fortnite + UEFN or choose an existing folder."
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

    private func updateStatus(from message: String) {
        guard activeOperation == "launch" else { return }
        if message.contains("Closing UEFN") || message.contains("Stopping Wine background processes") {
            activeStatus = "Closing UEFN…"
            status.stringValue = "Closing UEFN…"
        } else if message.contains("Launching UEFN with ") {
            activeStatus = "UEFN is running…"
            status.stringValue = "UEFN is running…"
        }
    }

    @discardableResult
    private func run(_ arguments: [String], input: Pipe? = nil) -> Bool {
        guard process == nil, !installingLauncherUpdate, let resources = Bundle.main.resourceURL else { return false }
        let operation = arguments.first
        let initialStatus: String
        switch operation {
        case "launch": initialStatus = "Launching UEFN…"
        case "sign-in": initialStatus = "Signing in to Epic…"
        case "install": initialStatus = "Installing or updating Fortnite + UEFN…"
        case "repair": initialStatus = "Repairing Fortnite + UEFN…"
        default: initialStatus = "Working…"
        }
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
                DispatchQueue.main.async {
                    self?.append(message)
                    self?.updateStatus(from: message)
                }
            }
        }
        task.terminationHandler = { [weak self] task in
            let result = task.terminationStatus
            DispatchQueue.main.async {
                guard let self else { return }
                if let sheet = self.signInSheet {
                    self.window.endSheet(sheet.window, returnCode: .cancel)
                }
                self.process = nil
                self.activeOperation = nil
                self.activeStatus = nil
                self.refresh()
                if result != 0 { self.append("\nOperation ended with status \(result).\n") }
                #if SPARKLE_UPDATES
                let resumeUpdate = self.resumeLauncherUpdate
                self.resumeLauncherUpdate = nil
                resumeUpdate?()
                #endif
            }
        }
        do {
            try task.run()
            process = task
            activeOperation = operation
            activeStatus = initialStatus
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
        sheet.informativeText = "After signing in, paste the authorization code or JSON response."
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
        guard let existing else {
            run(["install"])
            return
        }
        let game = URL(fileURLWithPath: existing, isDirectory: true)
        if FileManager.default.fileExists(atPath: game.appendingPathComponent(".uefn-builds.json").path) {
            run(["install", existing])
            return
        }
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Choose the folder with the Fortnite and UEFN Epic manifests."
        panel.prompt = "Update"
        let epicStore = game.appendingPathComponent(".egstore", isDirectory: true)
        panel.directoryURL = FileManager.default.fileExists(atPath: epicStore.path)
            ? epicStore : game.deletingLastPathComponent()
        panel.beginSheetModal(for: window) { [weak self] response in
            guard response == .OK, let folder = panel.url else { return }
            self?.run(["install", existing, "--manifests", folder.path])
        }
    }

    @objc private func launchEditor() {
        run(["launch", "--renderer", selectedRenderer] + (existing.map { [$0] } ?? []))
    }

    @objc private func changeRenderer() {
        UserDefaults.standard.set(selectedRenderer, forKey: "EditorRenderer")
    }

    @objc private func repairContent() {
        let alert = NSAlert()
        alert.messageText = "Re-download Fortnite and UEFN?"
        alert.informativeText = "Replaces and verifies the downloaded game files."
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
        panel.message = "Choose the Windows Fortnite folder containing FortniteGame."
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

#if SPARKLE_UPDATES
extension DistributionController: SPUUpdaterDelegate, NSMenuItemValidation {
    private func startLauncherUpdater() {
        let updater = SPUUpdater(hostBundle: .main, applicationBundle: .main, userDriver: launcherUpdateDriver, delegate: self)
        do {
            try updater.start()
            launcherUpdater = updater
            launcherUpdateObservations = [\SPUUpdater.canCheckForUpdates, \SPUUpdater.sessionInProgress].map { keyPath in
                updater.observe(keyPath, options: [.new]) { [weak self] _, _ in
                    DispatchQueue.main.async { self?.refresh() }
                }
            }
            refresh()
        } catch {
            append("Could not start launcher updates. \(error.localizedDescription)\n")
        }
    }

    @objc private func checkForLauncherUpdates() {
        launcherUpdater?.checkForUpdates()
    }

    @objc private func installLauncherUpdate() {
        guard updateLauncher.isEnabled, let launcherUpdater else { return }
        launcherUpdateDriver.installOnCheck = true
        installingLauncherUpdate = true
        append("\nChecking for a launcher update…\n")
        refresh()
        launcherUpdater.checkForUpdates()
    }

    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        menuItem.action != #selector(checkForLauncherUpdates) || launcherUpdater?.canCheckForUpdates == true
    }

    func updater(_ updater: SPUUpdater, userDidMake choice: SPUUserUpdateChoice,
                 forUpdate item: SUAppcastItem, state: SPUUserUpdateState) {
        if choice == .install {
            installingLauncherUpdate = true
            refresh()
        }
    }

    func updater(_ updater: SPUUpdater, shouldDownloadReleaseNotesForUpdate item: SUAppcastItem) -> Bool {
        !launcherUpdateDriver.installOnCheck
    }

    func updater(_ updater: SPUUpdater, shouldPostponeRelaunchForUpdate item: SUAppcastItem,
                 untilInvokingBlock installHandler: @escaping () -> Void) -> Bool {
        guard process != nil else { return false }
        append("\nLauncher update ready. Close UEFN or wait for the current operation to finish.\n")
        resumeLauncherUpdate = installHandler
        return true
    }

    func updater(_ updater: SPUUpdater, didFinishUpdateCycleFor updateCheck: SPUUpdateCheck, error: (any Error)?) {
        launcherUpdateDriver.installOnCheck = false
        guard installingLauncherUpdate else { return }
        resumeLauncherUpdate = nil
        installingLauncherUpdate = false
        refresh()
    }
}
#endif

let application = NSApplication.shared
let controller = DistributionController()
application.setActivationPolicy(.regular)
application.delegate = controller
application.run()
