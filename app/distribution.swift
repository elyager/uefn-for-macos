import AppKit
import AVFoundation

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

// MARK: - 90s Keygen Theme (Derived from Character Palette)

private enum KeygenTheme {
    // Deep industrial slate navy (backdrop & visor base)
    static let bgDeep      = NSColor(srgbRed: 0.055, green: 0.082, blue: 0.125, alpha: 1.0)
    static let bgMid       = NSColor(srgbRed: 0.086, green: 0.129, blue: 0.192, alpha: 1.0)
    static let bgPanel     = NSColor(srgbRed: 0.070, green: 0.106, blue: 0.160, alpha: 0.74)
    static let bgConsole   = NSColor(srgbRed: 0.032, green: 0.050, blue: 0.082, alpha: 0.72)

    // Character outfit sage / seafoam green
    static let sage        = NSColor(srgbRed: 0.435, green: 0.655, blue: 0.545, alpha: 1.0)
    static let sageBright  = NSColor(srgbRed: 0.560, green: 0.788, blue: 0.670, alpha: 1.0)
    static let sageDark    = NSColor(srgbRed: 0.200, green: 0.360, blue: 0.295, alpha: 1.0)

    // Glowing visor crimson / coral-red
    static let crimson     = NSColor(srgbRed: 0.945, green: 0.245, blue: 0.310, alpha: 1.0)
    static let crimsonGlow = NSColor(srgbRed: 1.000, green: 0.360, blue: 0.415, alpha: 1.0)
    static let crimsonDark = NSColor(srgbRed: 0.520, green: 0.115, blue: 0.175, alpha: 1.0)

    // Antique gold / bronze armor trim
    static let gold        = NSColor(srgbRed: 0.788, green: 0.648, blue: 0.395, alpha: 1.0)
    static let goldBright  = NSColor(srgbRed: 0.925, green: 0.815, blue: 0.565, alpha: 1.0)
    static let goldDark    = NSColor(srgbRed: 0.440, green: 0.345, blue: 0.190, alpha: 1.0)

    // Ice cyan / aqua ear & gem accents
    static let cyan        = NSColor(srgbRed: 0.415, green: 0.875, blue: 1.000, alpha: 1.0)
    static let cyanDark    = NSColor(srgbRed: 0.180, green: 0.470, blue: 0.585, alpha: 1.0)

    // Crisp off-white armor & muted telemetry text
    static let textLight   = NSColor(srgbRed: 0.920, green: 0.945, blue: 0.960, alpha: 1.0)
    static let textMuted   = NSColor(srgbRed: 0.585, green: 0.700, blue: 0.725, alpha: 1.0)

    static func mono(_ size: CGFloat, weight: NSFont.Weight = .bold) -> NSFont {
        NSFont.monospacedSystemFont(ofSize: size, weight: weight)
    }

    /// Menlo ships full box-drawing and block-element glyphs, so NFO-style ASCII art stays aligned.
    static func nfo(_ size: CGFloat, bold: Bool = false) -> NSFont {
        NSFont(name: bold ? "Menlo-Bold" : "Menlo-Regular", size: size) ?? mono(size, weight: bold ? .bold : .regular)
    }

    static var appVersion: String {
        Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "dev"
    }

    /// Visor location inside character.png (normalized, origin top-left), measured from the red visor pixels.
    static let visorCenter = CGPoint(x: 0.39, y: 0.264)
    static let visorRadius: CGFloat = 0.17
    /// Vertical space reserved at the top (header + hero portrait showcase) before the lower control stack.
    static let heroReserve: CGFloat = 286

    static func loadCharacterImage() -> NSImage? {
        if let url = Bundle.main.url(forResource: "character", withExtension: "png"),
           let img = NSImage(contentsOf: url) {
            return img
        }
        let exeDir = URL(fileURLWithPath: CommandLine.arguments[0]).deletingLastPathComponent()
        let fallbacks = [
            exeDir.appendingPathComponent("character.png"),
            exeDir.appendingPathComponent("../Resources/character.png"),
            URL(fileURLWithPath: FileManager.default.currentDirectoryPath).appendingPathComponent("app/character.png"),
        ]
        for url in fallbacks {
            if let img = NSImage(contentsOf: url) {
                return img
            }
        }
        return nil
    }
}

// MARK: - Real-Time 8-Bit Chiptune Synthesizer (4-Channel Tracker Engine)

private final class ChiptuneEngine {
    private let engine = AVAudioEngine()
    private var sourceNode: AVAudioSourceNode?
    private let lock = NSLock()
    private var bandLevels = [Float](repeating: 0, count: 16)
    private(set) var isPlaying = false

    // Synth state (accessed on audio render thread)
    private var sampleIndex: UInt64 = 0
    private var phaseLead: Double = 0
    private var phaseArp: Double = 0
    private var phaseBass: Double = 0
    private var phaseKick: Double = 0
    private var lfsr: UInt16 = 0xACE1
    private var lpState: Float = 0

    // 136 BPM, 16th-note grid, 64 steps (4 bars x 2 variations = 128 steps)
    // Classic minor-key heroic demoscene progression: Am - F - C - G | Am - F - Dm - E7
    private static let leadPattern: [Int] = [
        // Bar 1 (Am)
        69, 0, 72, 0, 76, 0, 72, 74, 76, 0, 79, 0, 76, 0, 72, 0,
        // Bar 2 (F)
        77, 0, 76, 0, 72, 0, 69, 0, 72, 0, 74, 0, 76, 0, 72, 0,
        // Bar 3 (C)
        79, 0, 76, 0, 72, 0, 76, 79, 81, 0, 79, 0, 76, 0, 72, 0,
        // Bar 4 (G)
        74, 0, 79, 0, 74, 0, 71, 0, 74, 0, 76, 0, 74, 71, 67, 0,
        // Bar 5 (Am variation)
        69, 0, 72, 76, 81, 0, 79, 0, 76, 0, 72, 74, 76, 0, 0, 0,
        // Bar 6 (F variation)
        77, 0, 81, 0, 79, 0, 77, 0, 76, 0, 72, 0, 69, 0, 72, 0,
        // Bar 7 (Dm)
        74, 0, 77, 0, 81, 0, 77, 0, 74, 0, 72, 0, 74, 0, 77, 0,
        // Bar 8 (E7 turnaround)
        76, 0, 74, 0, 71, 0, 68, 0, 71, 0, 76, 0, 79, 76, 71, 0,
    ]

    private static let chords: [[Int]] = [
        [57, 60, 64], // Am
        [53, 57, 60], // F
        [60, 64, 67], // C
        [55, 59, 62], // G
        [57, 60, 64], // Am
        [53, 57, 60], // F
        [50, 53, 57], // Dm
        [52, 56, 59], // E
    ]

    private static let bassRoots: [Int] = [45, 41, 48, 43, 45, 41, 38, 40]

    private static func midiToHz(_ midi: Int) -> Double {
        440.0 * pow(2.0, Double(midi - 69) / 12.0)
    }

    func start() {
        guard !isPlaying else { return }
        let outputFormat = engine.outputNode.inputFormat(forBus: 0)
        let sampleRate = outputFormat.sampleRate > 0 ? outputFormat.sampleRate : 44100.0
        guard let format = AVAudioFormat(standardFormatWithSampleRate: sampleRate, channels: 2) else { return }

        let stepsPerSecond = (136.0 / 60.0) * 4.0 // 16th notes at 136 BPM
        let samplesPerStep = sampleRate / stepsPerSecond

        let node = AVAudioSourceNode(format: format) { [weak self] _, _, frameCount, audioBufferList -> OSStatus in
            guard let self else { return noErr }
            let abl = UnsafeMutableAudioBufferListPointer(audioBufferList)
            let left = abl[0].mData?.assumingMemoryBound(to: Float.self)
            let right = abl.count > 1 ? abl[1].mData?.assumingMemoryBound(to: Float.self) : nil

            var peakBass: Float = 0
            var peakArp: Float = 0
            var peakLead: Float = 0
            var peakPerc: Float = 0

            for frame in 0..<Int(frameCount) {
                let idx = self.sampleIndex
                self.sampleIndex &+= 1

                let stepFloat = Double(idx) / samplesPerStep
                let step = Int(stepFloat) % 128
                let stepPos = stepFloat - floor(stepFloat) // 0.0 ..< 1.0 within 16th note
                let bar = step / 16
                let stepInBar = step % 16

                // 1. Lead Channel (25% pulse wave + gentle vibrato)
                var leadSample: Float = 0
                let leadMidi = Self.leadPattern[step]
                if leadMidi > 0 {
                    let vib = 1.0 + 0.004 * sin(Double(idx) * 2.0 * .pi * 6.0 / sampleRate)
                    let freq = Self.midiToHz(leadMidi) * vib
                    self.phaseLead += freq / sampleRate
                    if self.phaseLead >= 1.0 { self.phaseLead -= floor(self.phaseLead) }
                    let env = Float(max(0.0, 1.0 - stepPos * 0.72))
                    let raw: Float = self.phaseLead < 0.25 ? 1.0 : -1.0
                    leadSample = raw * env * 0.24
                    peakLead = max(peakLead, abs(leadSample))
                }

                // 2. Classic Keygen Arpeggio Channel (12.5% pulse wave)
                let chord = Self.chords[bar]
                let arpNote = chord[(step * 2 + (stepPos > 0.5 ? 1 : 0)) % chord.count] + (stepInBar >= 8 ? 12 : 0)
                let arpFreq = Self.midiToHz(arpNote)
                self.phaseArp += arpFreq / sampleRate
                if self.phaseArp >= 1.0 { self.phaseArp -= floor(self.phaseArp) }
                let arpSubPos = (stepPos * 2.0) - floor(stepPos * 2.0)
                let arpEnv = Float(max(0.0, 1.0 - arpSubPos * 0.85))
                let arpRaw: Float = self.phaseArp < 0.15 ? 1.0 : -1.0
                let arpSample = arpRaw * arpEnv * 0.14
                peakArp = max(peakArp, abs(arpSample))

                // 3. Driving Octave Bass (NES Triangle + soft square)
                let bassMidi = Self.bassRoots[bar] + (stepInBar % 2 == 1 ? 12 : 0)
                let bassFreq = Self.midiToHz(bassMidi)
                self.phaseBass += bassFreq / sampleRate
                if self.phaseBass >= 1.0 { self.phaseBass -= floor(self.phaseBass) }
                let tri = Float(4.0 * abs(self.phaseBass - 0.5) - 1.0)
                let bassEnv = Float(max(0.0, 1.0 - stepPos * 0.55))
                let bassSample = tri * bassEnv * 0.34
                peakBass = max(peakBass, abs(bassSample))

                // 4. 8-Bit Percussion (Kick + LFSR Noise Snare / Hat)
                var percSample: Float = 0
                if stepInBar % 4 == 0 && stepPos < 0.55 {
                    let kickFreq = 155.0 * exp(-stepPos * 9.5) + 42.0
                    self.phaseKick += kickFreq / sampleRate
                    if self.phaseKick >= 1.0 { self.phaseKick -= floor(self.phaseKick) }
                    let kickEnv = Float(exp(-stepPos * 6.0))
                    percSample += Float(sin(self.phaseKick * 2.0 * .pi)) * kickEnv * 0.38
                }
                // Advance 15-bit LFSR every few samples for crunchy 8-bit noise
                if idx & 3 == 0 {
                    let bit = ((self.lfsr >> 0) ^ (self.lfsr >> 1)) & 1
                    self.lfsr = (self.lfsr >> 1) | (bit << 14)
                }
                let noise: Float = (self.lfsr & 1) == 1 ? 1.0 : -1.0
                if (stepInBar == 4 || stepInBar == 12) && stepPos < 0.45 {
                    let snareEnv = Float(exp(-stepPos * 8.0))
                    percSample += noise * snareEnv * 0.22
                } else if stepInBar % 2 == 1 && stepPos < 0.22 {
                    let hatEnv = Float(exp(-stepPos * 18.0))
                    percSample += noise * hatEnv * 0.085
                }
                peakPerc = max(peakPerc, abs(percSample))

                // Mix + gentle warm low-pass filter so square waves feel musical
                let mix = (leadSample + arpSample + bassSample + percSample) * 0.28
                self.lpState += 0.34 * (mix - self.lpState)
                let out = max(-0.85, min(0.85, self.lpState))

                left?[frame] = out
                right?[frame] = out
            }

            // Update 16-band LED spectrum snapshot
            let stepNow = Int(Double(self.sampleIndex) / samplesPerStep) % 128
            self.lock.lock()
            for i in 0..<16 {
                let target: Float
                switch i {
                case 0...3:
                    let w = 1.0 - Float(i) * 0.14
                    target = min(1.0, (peakBass * 2.4 + peakPerc * 1.1) * w)
                case 4...7:
                    let wobble = 0.72 + 0.28 * sinf(Float(stepNow + i * 2) * 0.85)
                    target = min(1.0, (peakBass * 1.1 + peakArp * 3.8) * wobble)
                case 8...11:
                    let wobble = 0.68 + 0.32 * cosf(Float(stepNow + i) * 1.15)
                    target = min(1.0, (peakLead * 3.1 + peakArp * 2.2) * wobble)
                default:
                    let wobble = 0.65 + 0.35 * sinf(Float(stepNow * 2 + i) * 1.4)
                    target = min(1.0, (peakPerc * 2.5 + peakLead * 1.6) * wobble)
                }
                self.bandLevels[i] = max(target, self.bandLevels[i] * 0.82)
            }
            self.lock.unlock()

            return noErr
        }

        sourceNode = node
        engine.attach(node)
        engine.connect(node, to: engine.mainMixerNode, format: format)
        engine.mainMixerNode.outputVolume = 0.85
        do {
            try engine.start()
            isPlaying = true
        } catch {
            stop()
        }
    }

    func stop() {
        if let node = sourceNode {
            engine.stop()
            engine.detach(node)
            sourceNode = nil
        }
        isPlaying = false
        lock.lock()
        for i in 0..<bandLevels.count { bandLevels[i] = 0 }
        lock.unlock()
    }

    func snapshotLevels() -> [Float] {
        lock.lock()
        let copy = bandLevels
        lock.unlock()
        return copy
    }
}

// MARK: - Borderless Custom-Skinned Keygen Window

private final class KeygenWindow: NSWindow {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { true }
}

// MARK: - Animated 90s Cracktro Backdrop + Blended Anime Character + Sine Scroller

private final class KeygenBackdropView: NSView {
    private struct Star {
        var x: CGFloat
        var y: CGFloat
        var speed: CGFloat
        var size: CGFloat
        var tint: NSColor
    }

    private var stars: [Star] = []
    private var phase: CGFloat = 0
    private var scrollX: CGFloat = 0
    private var blendedCharacter: CGImage?
    private let marqueeText = "   *** METALSHARP // UEFN FOR APPLE SILICON ***   ARM64 NATIVE LAUNCHER :: DX12/SM6 & DX11/SM5 :: POWER MODE CONTROL :: CLICK [LAUNCH UEFN] TO ENTER THE GRID :: 8-BIT CHIPTUNE MUSIC [CMD+M] :: GREETZ TO ALL APPLE SILICON CREATORS ***   "
    /// 0...1 pulse driven by the music (kick drum), used for the visor glow.
    var beat: CGFloat = 0

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
        seedStars()
        if let img = KeygenTheme.loadCharacterImage() {
            blendedCharacter = Self.buildMaskedCharacter(from: img)
        }
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    private func seedStars() {
        var rng: UInt64 = 0x5EED9059
        func nextUnit() -> CGFloat {
            rng = rng &* 6364136223846793005 &+ 1442695040888963407
            return CGFloat((rng >> 33) & 0xFFFF) / 65535.0
        }
        let palette = [KeygenTheme.textLight, KeygenTheme.cyan, KeygenTheme.sageBright, KeygenTheme.goldBright]
        stars = (0..<56).map { i in
            let depth = nextUnit()
            return Star(
                x: nextUnit(),
                y: nextUnit(),
                speed: 0.0007 + depth * 0.0022,
                size: depth > 0.7 ? 2.0 : 1.2,
                tint: palette[i % palette.count].withAlphaComponent(0.32 + depth * 0.55)
            )
        }
    }

    /// Pre-masks the anime character so its outer edges and lower torso dissolve seamlessly
    /// into the vertical 9:16 keygen canvas while keeping the helmet, glowing visor, and poncho sharp.
    private static func buildMaskedCharacter(from image: NSImage) -> CGImage? {
        var rect = NSRect(origin: .zero, size: image.size)
        guard let cg = image.cgImage(forProposedRect: &rect, context: nil, hints: nil) else { return nil }
        let width = cg.width
        let height = cg.height
        guard let ctx = CGContext(
            data: nil,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return cg }

        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))

        // Multiply alpha across outer edges and bottom so the portrait melts into the industrial navy backdrop
        if let data = ctx.data {
            let ptr = data.bindMemory(to: UInt8.self, capacity: width * height * 4)
            let fadeLeftStart = Int(Double(width) * 0.03)
            let fadeLeftEnd = Int(Double(width) * 0.10)
            let fadeRightStart = Int(Double(width) * 0.91)
            let fadeRightEnd = Int(Double(width) * 0.98)
            let fadeBottom = Int(Double(height) * 0.28)
            let fadeTop = Int(Double(height) * 0.05)

            for y in 0..<height {
                // In CGBitmapContext, y=0 is top row in memory
                var alphaY = 1.0
                if y < fadeTop {
                    alphaY = Double(y) / Double(max(1, fadeTop))
                } else if y > height - fadeBottom {
                    let t = Double(height - y) / Double(max(1, fadeBottom))
                    alphaY = t * t * (3.0 - 2.0 * t)
                }
                // Subtle CRT scanline modulation baked into the artwork
                let scanMul = (y % 3 == 0) ? 0.90 : 1.0

                for x in 0..<width {
                    var alphaX = 1.0
                    if x <= fadeLeftStart {
                        alphaX = 0.0
                    } else if x < fadeLeftEnd {
                        let t = Double(x - fadeLeftStart) / Double(max(1, fadeLeftEnd - fadeLeftStart))
                        alphaX = t * t * (3.0 - 2.0 * t)
                    } else if x >= fadeRightEnd {
                        alphaX = 0.0
                    } else if x > fadeRightStart {
                        let t = Double(fadeRightEnd - x) / Double(max(1, fadeRightEnd - fadeRightStart))
                        alphaX = t * t * (3.0 - 2.0 * t)
                    }
                    let factor = alphaX * alphaY * scanMul * 0.94
                    let offset = (y * width + x) * 4
                    ptr[offset]     = UInt8(min(255.0, Double(ptr[offset]) * factor))
                    ptr[offset + 1] = UInt8(min(255.0, Double(ptr[offset + 1]) * factor))
                    ptr[offset + 2] = UInt8(min(255.0, Double(ptr[offset + 2]) * factor))
                    ptr[offset + 3] = UInt8(min(255.0, Double(ptr[offset + 3]) * factor))
                }
            }
        }
        return ctx.makeImage()
    }

    func tick(dt: CGFloat) {
        phase += dt * 3.1
        scrollX += dt * 66.0
        for i in 0..<stars.count {
            stars[i].x -= stars[i].speed * (dt * 60.0)
            if stars[i].x < 0 {
                stars[i].x += 1.0
            }
        }
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds

        // 1. Deep industrial slate-navy gradient backdrop
        if let grad = NSGradient(colors: [KeygenTheme.bgDeep, KeygenTheme.bgMid, KeygenTheme.bgDeep]) {
            grad.draw(in: b, angle: -25)
        }

        // 2. Subtle cyber grid lines
        ctx.saveGState()
        ctx.setStrokeColor(KeygenTheme.sage.withAlphaComponent(0.055).cgColor)
        ctx.setLineWidth(1)
        let gridStep: CGFloat = 28
        var gx: CGFloat = 0
        while gx < b.width {
            ctx.move(to: CGPoint(x: gx, y: 0))
            ctx.addLine(to: CGPoint(x: gx, y: b.height))
            gx += gridStep
        }
        var gy: CGFloat = 0
        while gy < b.height {
            ctx.move(to: CGPoint(x: 0, y: gy))
            ctx.addLine(to: CGPoint(x: b.width, y: gy))
            gy += gridStep
        }
        ctx.strokePath()
        ctx.restoreGState()

        // 3. Parallax pixel starfield
        for star in stars {
            ctx.setFillColor(star.tint.cgColor)
            ctx.fill(CGRect(x: star.x * b.width, y: star.y * b.height, width: star.size, height: star.size))
        }

        // 4. Blended Anime Character Hero Portrait across the vertical 9:16 canvas
        let headerH: CGFloat = 74
        if let charImg = blendedCharacter {
            let aspect = CGFloat(charImg.width) / CGFloat(max(1, charImg.height))
            let targetW = b.width * 1.06
            let targetH = targetW / aspect
            let drawRect = CGRect(
                x: (b.width - targetW) / 2 - 4,
                y: b.height - headerH - targetH + 6,
                width: targetW,
                height: targetH
            )
            ctx.saveGState()
            ctx.interpolationQuality = .high
            ctx.draw(charImg, in: drawRect)
            ctx.restoreGState()

            // Pulsing visor glow (screen blend) that breathes with the kick drum
            let visor = CGPoint(
                x: drawRect.minX + KeygenTheme.visorCenter.x * drawRect.width,
                y: drawRect.maxY - KeygenTheme.visorCenter.y * drawRect.height
            )
            let radius = KeygenTheme.visorRadius * drawRect.width
            let idle = 0.5 + 0.5 * sin(phase * 0.7)
            let intensity = 0.10 + 0.10 * idle + 0.28 * beat
            let glowColors = [
                KeygenTheme.crimsonGlow.withAlphaComponent(intensity).cgColor,
                KeygenTheme.crimson.withAlphaComponent(intensity * 0.35).cgColor,
                KeygenTheme.crimson.withAlphaComponent(0).cgColor,
            ] as CFArray
            if let glow = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: glowColors, locations: [0, 0.45, 1]) {
                ctx.saveGState()
                ctx.setBlendMode(.screen)
                ctx.drawRadialGradient(glow, startCenter: visor, startRadius: 0, endCenter: visor, endRadius: radius, options: [])
                ctx.restoreGState()
            }

            // Soft bottom-to-top vignette so lower controls & terminal stay ultra-legible while hero art shines above
            if let bottomFade = NSGradient(colors: [
                KeygenTheme.bgDeep.withAlphaComponent(0.92),
                KeygenTheme.bgDeep.withAlphaComponent(0.68),
                KeygenTheme.bgDeep.withAlphaComponent(0.14),
                NSColor.clear,
            ]) {
                bottomFade.draw(in: CGRect(x: 0, y: 26, width: b.width, height: b.height * 0.68), angle: 90)
            }

            // Thin gold HUD brackets framing the upper hero showcase zone
            let frame = CGRect(
                x: 14,
                y: b.height - KeygenTheme.heroReserve + 8,
                width: b.width - 28,
                height: max(80, KeygenTheme.heroReserve - headerH - 18)
            )
            let arm: CGFloat = 14
            ctx.setFillColor(KeygenTheme.gold.withAlphaComponent(0.55).cgColor)
            for corner in [CGPoint(x: frame.minX, y: frame.minY), CGPoint(x: frame.maxX - arm, y: frame.minY),
                           CGPoint(x: frame.minX, y: frame.maxY - 1), CGPoint(x: frame.maxX - arm, y: frame.maxY - 1)] {
                ctx.fill(CGRect(x: corner.x, y: corner.y, width: arm, height: 1))
            }
            for corner in [CGPoint(x: frame.minX, y: frame.minY), CGPoint(x: frame.maxX - 1, y: frame.minY),
                           CGPoint(x: frame.minX, y: frame.maxY - arm), CGPoint(x: frame.maxX - 1, y: frame.maxY - arm)] {
                ctx.fill(CGRect(x: corner.x, y: corner.y, width: 1, height: arm))
            }
            let tag = "[ PILOT // SAGE ]"
            let tagAttrs: [NSAttributedString.Key: Any] = [
                .font: KeygenTheme.mono(8.5, weight: .heavy),
                .foregroundColor: KeygenTheme.goldBright.withAlphaComponent(0.85),
            ]
            let tagSize = tag.size(withAttributes: tagAttrs)
            tag.draw(at: NSPoint(x: frame.maxX - tagSize.width - 4, y: frame.minY + 4), withAttributes: tagAttrs)
        }

        // 5. Classic Amiga Copper / Raster Bars behind the top header strip
        let headerRect = CGRect(x: 2, y: b.height - headerH - 2, width: b.width - 4, height: headerH)
        ctx.saveGState()
        ctx.clip(to: headerRect)
        ctx.setFillColor(KeygenTheme.bgDeep.withAlphaComponent(0.84).cgColor)
        ctx.fill(headerRect)

        let barColors: [NSColor] = [KeygenTheme.sage, KeygenTheme.cyan, KeygenTheme.gold, KeygenTheme.crimson]
        for (idx, color) in barColors.enumerated() {
            let offset = sin(phase * 0.9 + CGFloat(idx) * 1.15) * 16.0
            let barY = headerRect.midY + offset - 5
            let barRect = CGRect(x: headerRect.minX, y: barY, width: headerRect.width, height: 10)
            if let barGrad = NSGradient(colors: [
                color.withAlphaComponent(0.0),
                color.withAlphaComponent(0.28),
                color.withAlphaComponent(0.0),
            ]) {
                barGrad.draw(in: barRect, angle: 90)
            }
        }
        ctx.restoreGState()

        // Glowing crimson & gold accent divider under header
        ctx.setFillColor(KeygenTheme.gold.withAlphaComponent(0.85).cgColor)
        ctx.fill(CGRect(x: 2, y: headerRect.minY, width: b.width - 4, height: 1))
        ctx.setFillColor(KeygenTheme.crimson.withAlphaComponent(0.95).cgColor)
        ctx.fill(CGRect(x: 2, y: headerRect.minY - 2, width: b.width * 0.44, height: 2))

        // 6. Bottom Sine-Wave Pixel Scroller (Classic Cracktro Marquee)
        let marqueeH: CGFloat = 26
        let marqueeRect = CGRect(x: 2, y: 2, width: b.width - 4, height: marqueeH)
        ctx.saveGState()
        ctx.setFillColor(KeygenTheme.bgConsole.withAlphaComponent(0.94).cgColor)
        ctx.fill(marqueeRect)
        ctx.setFillColor(KeygenTheme.goldDark.cgColor)
        ctx.fill(CGRect(x: marqueeRect.minX, y: marqueeRect.maxY, width: marqueeRect.width, height: 1))
        ctx.clip(to: marqueeRect)

        let font = KeygenTheme.mono(11, weight: .heavy)
        let charStep: CGFloat = 7.4
        let chars = Array(marqueeText)
        let totalW = CGFloat(chars.count) * charStep
        let baseOffset = scrollX.truncatingRemainder(dividingBy: max(1, totalW))
        let cycleColors = [KeygenTheme.sageBright, KeygenTheme.cyan, KeygenTheme.goldBright, KeygenTheme.crimsonGlow]

        for pass in 0...1 {
            let startX = -baseOffset + CGFloat(pass) * totalW
            for (i, ch) in chars.enumerated() {
                let x = startX + CGFloat(i) * charStep
                if x < -12 || x > marqueeRect.maxX + 12 { continue }
                let waveY = sin(x * 0.042 + phase * 1.8) * 3.2
                let colorIdx = Int(abs(x * 0.015 + phase * 0.6)) % cycleColors.count
                let attrs: [NSAttributedString.Key: Any] = [
                    .font: font,
                    .foregroundColor: cycleColors[colorIdx],
                ]
                let shadowAttrs: [NSAttributedString.Key: Any] = [
                    .font: font,
                    .foregroundColor: NSColor.black.withAlphaComponent(0.9),
                ]
                let glyph = String(ch)
                glyph.draw(at: NSPoint(x: x + 1, y: marqueeRect.minY + 5 + waveY), withAttributes: shadowAttrs)
                glyph.draw(at: NSPoint(x: x, y: marqueeRect.minY + 6 + waveY), withAttributes: attrs)
            }
        }
        ctx.restoreGState()

        // 7. Outer 90s Metallic Gold & Black Bevel Window Border + Corner Brackets
        ctx.setStrokeColor(NSColor.black.cgColor)
        ctx.setLineWidth(2)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))

        ctx.setStrokeColor(KeygenTheme.gold.withAlphaComponent(0.75).cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 1.5, dy: 1.5))

        // Corner tech brackets in bright gold
        ctx.setFillColor(KeygenTheme.goldBright.cgColor)
        let cs: CGFloat = 10
        // Top-left
        ctx.fill(CGRect(x: 2, y: b.height - 4, width: cs, height: 2))
        ctx.fill(CGRect(x: 2, y: b.height - cs - 2, width: 2, height: cs))
        // Top-right
        ctx.fill(CGRect(x: b.width - cs - 2, y: b.height - 4, width: cs, height: 2))
        ctx.fill(CGRect(x: b.width - 4, y: b.height - cs - 2, width: 2, height: cs))
        // Bottom-left
        ctx.fill(CGRect(x: 2, y: 2, width: cs, height: 2))
        ctx.fill(CGRect(x: 2, y: 2, width: 2, height: cs))
        // Bottom-right
        ctx.fill(CGRect(x: b.width - cs - 2, y: 2, width: cs, height: 2))
        ctx.fill(CGRect(x: b.width - 4, y: 2, width: 2, height: cs))
    }
}

// MARK: - Real-Time 16-Band Segmented LED Equalizer

private final class KeygenEqualizerView: NSView {
    private var levels = [Float](repeating: 0, count: 16)
    private var peaks = [Float](repeating: 0, count: 16)

    override var intrinsicContentSize: NSSize { NSSize(width: 92, height: 22) }

    func update(levels newLevels: [Float], active: Bool) {
        for i in 0..<min(levels.count, newLevels.count) {
            let target = active ? newLevels[i] : 0.04
            levels[i] = levels[i] * 0.52 + target * 0.48
            if levels[i] >= peaks[i] {
                peaks[i] = levels[i]
            } else {
                peaks[i] = max(levels[i], peaks[i] - 0.025)
            }
        }
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds

        ctx.setFillColor(KeygenTheme.bgConsole.withAlphaComponent(0.9).cgColor)
        ctx.fill(b)
        ctx.setStrokeColor(KeygenTheme.goldDark.cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))

        let pad: CGFloat = 2
        let count = levels.count
        let gap: CGFloat = 2
        let colW = floor((b.width - pad * 2 - CGFloat(count - 1) * gap) / CGFloat(count))
        let segments = 6
        let segGap: CGFloat = 1
        let segH = floor((b.height - pad * 2 - CGFloat(segments - 1) * segGap) / CGFloat(segments))

        for i in 0..<count {
            let x = pad + CGFloat(i) * (colW + gap)
            let lit = Int(round(levels[i] * Float(segments)))
            let peakSeg = min(segments - 1, Int(round(peaks[i] * Float(segments - 1))))

            for s in 0..<segments {
                let y = pad + CGFloat(s) * (segH + segGap)
                let rect = CGRect(x: x, y: y, width: colW, height: segH)
                if s < lit {
                    let color: NSColor
                    switch s {
                    case 0...1: color = KeygenTheme.sage
                    case 2...3: color = KeygenTheme.cyan
                    case 4:     color = KeygenTheme.goldBright
                    default:    color = KeygenTheme.crimsonGlow
                    }
                    ctx.setFillColor(color.cgColor)
                } else if s == peakSeg && peaks[i] > 0.12 {
                    ctx.setFillColor(KeygenTheme.crimsonGlow.withAlphaComponent(0.9).cgColor)
                } else {
                    ctx.setFillColor(KeygenTheme.sageDark.withAlphaComponent(0.22).cgColor)
                }
                ctx.fill(rect)
            }
        }
    }
}

// MARK: - Blended 90s Keygen Beveled Button

private final class KeygenButton: NSButton {
    enum Style {
        case primary       // Glowing visor-crimson + gold trim (LAUNCH UEFN)
        case accent        // Sage green + cyan/gold trim (SIGN IN, INSTALL)
        case subtle        // Translucent dark slate so anime art blends through
        case windowControl // Compact titlebar [_] / [X] / [BGM]
    }

    var keygenStyle: Style = .subtle { didSet { needsDisplay = true } }
    /// 0...1 "attract mode" pulse for the primary button.
    var glow: CGFloat = 0 { didSet { if abs(glow - oldValue) > 0.01 { needsDisplay = true } } }
    private var isHovered = false
    private var tracking: NSTrackingArea?

    convenience init(title: String, style: Style, target: AnyObject?, action: Selector?) {
        self.init(frame: .zero)
        self.title = title
        self.keygenStyle = style
        self.target = target
        self.action = action
        isBordered = false
        setButtonType(.momentaryPushIn)
        font = KeygenTheme.mono(style == .primary ? 12 : (style == .windowControl ? 10 : (style == .subtle ? 10.5 : 11)), weight: .bold)
    }

    override var intrinsicContentSize: NSSize {
        let base = super.intrinsicContentSize
        switch keygenStyle {
        case .primary:
            return NSSize(width: max(152, base.width + 28), height: 34)
        case .accent:
            return NSSize(width: max(110, base.width + 20), height: 30)
        case .subtle:
            return NSSize(width: max(84, base.width + 14), height: 26)
        case .windowControl:
            return NSSize(width: max(24, base.width + 10), height: 20)
        }
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(
            rect: bounds,
            options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect],
            owner: self,
            userInfo: nil
        )
        addTrackingArea(area)
        tracking = area
    }

    override func mouseEntered(with event: NSEvent) {
        isHovered = true
        needsDisplay = true
    }

    override func mouseExited(with event: NSEvent) {
        isHovered = false
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        let pressed = isHighlighted && isEnabled

        // Translucent fills so the anime character artwork subtly blends through the buttons!
        let fillTop: NSColor
        let fillBot: NSColor
        let bevelHi: NSColor
        let bevelLo: NSColor
        let textColor: NSColor
        let ledColor: NSColor?

        switch keygenStyle {
        case .primary:
            fillTop = isHovered ? KeygenTheme.crimson.withAlphaComponent(0.92) : KeygenTheme.crimsonDark.withAlphaComponent(0.86)
            fillBot = KeygenTheme.bgDeep.withAlphaComponent(0.90)
            bevelHi = isHovered ? KeygenTheme.goldBright : KeygenTheme.crimsonGlow
            bevelLo = NSColor.black.withAlphaComponent(0.85)
            textColor = KeygenTheme.textLight
            ledColor = KeygenTheme.crimsonGlow
        case .accent:
            fillTop = isHovered ? KeygenTheme.sage.withAlphaComponent(0.76) : KeygenTheme.sageDark.withAlphaComponent(0.74)
            fillBot = KeygenTheme.bgDeep.withAlphaComponent(0.82)
            bevelHi = isHovered ? KeygenTheme.cyan : KeygenTheme.sageBright
            bevelLo = NSColor.black.withAlphaComponent(0.8)
            textColor = KeygenTheme.textLight
            ledColor = KeygenTheme.cyan
        case .subtle:
            fillTop = isHovered ? KeygenTheme.bgMid.withAlphaComponent(0.82) : KeygenTheme.bgPanel.withAlphaComponent(0.68)
            fillBot = KeygenTheme.bgDeep.withAlphaComponent(0.78)
            bevelHi = isHovered ? KeygenTheme.goldBright : KeygenTheme.gold.withAlphaComponent(0.65)
            bevelLo = NSColor.black.withAlphaComponent(0.8)
            textColor = isHovered ? KeygenTheme.goldBright : KeygenTheme.textLight
            ledColor = nil
        case .windowControl:
            fillTop = isHovered ? KeygenTheme.crimsonDark.withAlphaComponent(0.85) : KeygenTheme.bgPanel.withAlphaComponent(0.78)
            fillBot = KeygenTheme.bgDeep.withAlphaComponent(0.88)
            bevelHi = isHovered ? KeygenTheme.goldBright : KeygenTheme.gold.withAlphaComponent(0.7)
            bevelLo = NSColor.black.withAlphaComponent(0.85)
            textColor = isHovered ? KeygenTheme.textLight : KeygenTheme.goldBright
            ledColor = nil
        }

        let alphaMul: CGFloat = isEnabled ? 1.0 : 0.5
        ctx.saveGState()
        ctx.setAlpha(alphaMul)

        // Vertical retro bevel gradient fill (lighter at the top edge)
        let inner = b.insetBy(dx: 1, dy: 1)
        if let grad = NSGradient(starting: pressed ? fillBot : fillTop, ending: pressed ? fillTop : fillBot) {
            grad.draw(in: inner, angle: isFlipped ? 90 : -90)
        }

        // Outer 1px black pixel frame
        ctx.setStrokeColor(NSColor.black.cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))

        // Classic 90s 3D pixel bevel (top/left highlight, bottom/right shadow); NSButton is flipped
        let topCol = pressed ? bevelLo : bevelHi
        let botCol = pressed ? bevelHi : bevelLo
        let topY: CGFloat = isFlipped ? 1 : b.height - 2
        let bottomY: CGFloat = isFlipped ? b.height - 2 : 1

        ctx.setFillColor(topCol.cgColor)
        ctx.fill(CGRect(x: 1, y: topY, width: b.width - 2, height: 1))
        ctx.fill(CGRect(x: 1, y: 1, width: 1, height: b.height - 2))

        ctx.setFillColor(botCol.cgColor)
        ctx.fill(CGRect(x: 1, y: bottomY, width: b.width - 2, height: 1))
        ctx.fill(CGRect(x: b.width - 2, y: 1, width: 1, height: b.height - 2))

        // Pulsing inner gold rim on the primary button when it is ready to click
        if keygenStyle == .primary && isEnabled && !pressed {
            ctx.setStrokeColor(KeygenTheme.goldBright.withAlphaComponent(0.15 + 0.6 * glow).cgColor)
            ctx.setLineWidth(1)
            ctx.stroke(b.insetBy(dx: 2.5, dy: 2.5))
        }

        // Tiny glowing LED indicator dot on primary/accent buttons
        let shift: CGFloat = pressed ? 1.0 : 0.0
        let down: CGFloat = isFlipped ? shift : -shift
        var textOffsetX: CGFloat = 0
        if let ledColor {
            let ledRect = CGRect(x: 9 + shift, y: floor((b.height - 5) / 2) + down, width: 5, height: 5)
            let lit = keygenStyle == .primary && isEnabled
                ? (ledColor.blended(withFraction: 1 - glow, of: KeygenTheme.crimsonDark) ?? ledColor)
                : ledColor
            ctx.setFillColor(lit.cgColor)
            ctx.fill(ledRect)
            textOffsetX = 6
        }

        // Crisp uppercase monospaced label with 1px dark drop shadow
        let label = title.uppercased()
        let paragraph = NSMutableParagraphStyle()
        paragraph.lineBreakMode = .byTruncatingTail
        let attrs: [NSAttributedString.Key: Any] = [
            .font: font ?? KeygenTheme.mono(11, weight: .bold),
            .foregroundColor: textColor,
            .paragraphStyle: paragraph,
        ]
        let shadowAttrs: [NSAttributedString.Key: Any] = [
            .font: font ?? KeygenTheme.mono(11, weight: .bold),
            .foregroundColor: NSColor.black.withAlphaComponent(0.85),
            .paragraphStyle: paragraph,
        ]
        let size = label.size(withAttributes: attrs)
        let leftPad: CGFloat = ledColor != nil ? 19 : 6
        let rightPad: CGFloat = 6
        let availWidth = max(0, b.width - leftPad - rightPad)
        let drawWidth = min(ceil(size.width), availWidth)
        let tx: CGFloat
        if ceil(size.width) <= availWidth {
            tx = max(leftPad + shift, floor((b.width - size.width) / 2 + textOffsetX + shift))
        } else {
            tx = leftPad + shift
        }
        let ty = floor((b.height - size.height) / 2 + down)
        let shadowDy: CGFloat = isFlipped ? 1 : -1
        let drawRect = NSRect(x: tx, y: ty, width: drawWidth, height: ceil(size.height))
        let shadowRect = NSRect(x: tx + 1, y: ty + shadowDy, width: drawWidth, height: ceil(size.height))
        (label as NSString).draw(in: shadowRect, withAttributes: shadowAttrs)
        (label as NSString).draw(in: drawRect, withAttributes: attrs)

        ctx.restoreGState()
    }
}

// MARK: - Chrome Cracktro Logo (gradient-filled text + crimson glow + shine sweep)

private final class KeygenLogoView: NSView {
    private let text: String
    private let font: NSFont
    private var mask: CGImage?
    private var maskKey: NSSize = .zero
    private var phase: CGFloat = 0

    init(text: String, font: NSFont) {
        self.text = text
        self.font = font
        super.init(frame: .zero)
    }

    required init?(coder: NSCoder) {
        fatalError("init(coder:) has not been implemented")
    }

    override var intrinsicContentSize: NSSize {
        let size = (text as NSString).size(withAttributes: [.font: font])
        return NSSize(width: ceil(size.width) + 6, height: ceil(size.height) + 6)
    }

    func tick(dt: CGFloat) {
        phase += dt
        needsDisplay = true
    }

    private func buildMask(scale: CGFloat) -> CGImage? {
        let width = Int(ceil(bounds.width * scale))
        let height = Int(ceil(bounds.height * scale))
        guard width > 0, height > 0, let ctx = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue
        ) else { return nil }
        ctx.scaleBy(x: scale, y: scale)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: ctx, flipped: false)
        (text as NSString).draw(at: NSPoint(x: 2, y: 4), withAttributes: [.font: font, .foregroundColor: NSColor.white])
        NSGraphicsContext.restoreGraphicsState()
        return ctx.makeImage()
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        let scale = window?.backingScaleFactor ?? 2
        let key = NSSize(width: b.width * scale, height: b.height * scale)
        if mask == nil || maskKey != key {
            mask = buildMask(scale: scale)
            maskKey = key
        }
        guard let mask else { return }
        let srgb = CGColorSpace(name: CGColorSpace.sRGB)

        // Hard black drop shadow (classic pixel logo depth)
        ctx.saveGState()
        ctx.clip(to: b.offsetBy(dx: 2, dy: -2), mask: mask)
        ctx.setFillColor(NSColor.black.withAlphaComponent(0.9).cgColor)
        ctx.fill(b)
        ctx.restoreGState()

        // Chrome gradient fill with a crimson visor-colored glow around the letters
        ctx.saveGState()
        let pulse = 0.45 + 0.25 * sin(phase * 2.2)
        ctx.setShadow(offset: .zero, blur: 7, color: KeygenTheme.crimsonGlow.withAlphaComponent(pulse).cgColor)
        ctx.beginTransparencyLayer(auxiliaryInfo: nil)
        ctx.saveGState()
        ctx.clip(to: b, mask: mask)
        let chrome = [
            KeygenTheme.textLight, KeygenTheme.cyan, KeygenTheme.cyanDark,
            KeygenTheme.goldDark, KeygenTheme.goldBright, KeygenTheme.gold,
        ].map(\.cgColor) as CFArray
        if let gradient = CGGradient(colorsSpace: srgb, colors: chrome, locations: [0.22, 0.42, 0.47, 0.48, 0.56, 0.74]) {
            ctx.drawLinearGradient(gradient, start: CGPoint(x: 0, y: b.maxY), end: CGPoint(x: 0, y: b.minY), options: [.drawsBeforeStartLocation, .drawsAfterEndLocation])
        }
        // Diagonal shine sweep every few seconds
        let period: CGFloat = 4.5
        let t = phase.truncatingRemainder(dividingBy: period) / period
        let sweepX = -30 + t * (b.width * 2.2)
        let shineColors = [
            NSColor.white.withAlphaComponent(0).cgColor,
            NSColor.white.withAlphaComponent(0.9).cgColor,
            NSColor.white.withAlphaComponent(0).cgColor,
        ] as CFArray
        if let shine = CGGradient(colorsSpace: srgb, colors: shineColors, locations: [0, 0.5, 1]) {
            ctx.drawLinearGradient(shine, start: CGPoint(x: sweepX - 12, y: b.midY - 6), end: CGPoint(x: sweepX + 12, y: b.midY + 6), options: [])
        }
        ctx.restoreGState()
        ctx.endTransparencyLayer()
        ctx.restoreGState()
    }
}

// MARK: - Keygen-Skinned Drop-Down (keeps native NSPopUpButton menu behavior)

private final class KeygenPopUpButton: NSPopUpButton {
    private var isHovered = false
    private var tracking: NSTrackingArea?

    override var wantsUpdateLayer: Bool { false }

    override var intrinsicContentSize: NSSize {
        let font = self.font ?? KeygenTheme.mono(10.5)
        let widest = itemArray.map { ($0.title.uppercased() as NSString).size(withAttributes: [.font: font]).width }.max() ?? 60
        return NSSize(width: ceil(widest) + 34, height: 22)
    }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracking { removeTrackingArea(tracking) }
        let area = NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self, userInfo: nil)
        addTrackingArea(area)
        tracking = area
    }

    override func mouseEntered(with event: NSEvent) { isHovered = true; needsDisplay = true }
    override func mouseExited(with event: NSEvent) { isHovered = false; needsDisplay = true }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        ctx.saveGState()
        ctx.setAlpha(isEnabled ? 1 : 0.5)

        ctx.setFillColor(KeygenTheme.bgConsole.withAlphaComponent(0.92).cgColor)
        ctx.fill(b.insetBy(dx: 1, dy: 1))
        ctx.setStrokeColor(NSColor.black.cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))
        // Inset (sunken) bevel: dark top-left, bright bottom-right (controls are flipped)
        let topY: CGFloat = isFlipped ? 1 : b.height - 2
        let bottomY: CGFloat = isFlipped ? b.height - 2 : 1
        let rim = isHovered && isEnabled ? KeygenTheme.cyan : KeygenTheme.sage.withAlphaComponent(0.7)
        ctx.setFillColor(NSColor.black.withAlphaComponent(0.8).cgColor)
        ctx.fill(CGRect(x: 1, y: topY, width: b.width - 2, height: 1))
        ctx.fill(CGRect(x: 1, y: 1, width: 1, height: b.height - 2))
        ctx.setFillColor(rim.cgColor)
        ctx.fill(CGRect(x: 1, y: bottomY, width: b.width - 2, height: 1))
        ctx.fill(CGRect(x: b.width - 2, y: 1, width: 1, height: b.height - 2))

        // Arrow well with a downward-pointing gold triangle
        let well = CGRect(x: b.width - 18, y: 2, width: 16, height: b.height - 4)
        ctx.setFillColor(KeygenTheme.sageDark.withAlphaComponent(0.55).cgColor)
        ctx.fill(well)
        ctx.setFillColor(KeygenTheme.goldBright.cgColor)
        let cx = well.midX, cy = well.midY
        let up: CGFloat = isFlipped ? -1 : 1
        ctx.move(to: CGPoint(x: cx - 4, y: cy + 2 * up))
        ctx.addLine(to: CGPoint(x: cx + 4, y: cy + 2 * up))
        ctx.addLine(to: CGPoint(x: cx, y: cy - 3 * up))
        ctx.closePath()
        ctx.fillPath()

        let title = (selectedItem?.title ?? "").uppercased()
        let attrs: [NSAttributedString.Key: Any] = [
            .font: font ?? KeygenTheme.mono(10.5),
            .foregroundColor: isHovered && isEnabled ? KeygenTheme.cyan : KeygenTheme.textLight,
        ]
        let size = title.size(withAttributes: attrs)
        title.draw(at: NSPoint(x: 8, y: floor((b.height - size.height) / 2)), withAttributes: attrs)
        ctx.restoreGState()
    }
}

// MARK: - CRT Scanline + Vignette Overlay (click-through)

private final class KeygenScanlineOverlay: NSView {
    override func hitTest(_ point: NSPoint) -> NSView? { nil }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        ctx.setFillColor(NSColor.black.withAlphaComponent(0.08).cgColor)
        var y = floor(dirtyRect.minY / 3) * 3
        while y < dirtyRect.maxY {
            ctx.fill(CGRect(x: dirtyRect.minX, y: y, width: dirtyRect.width, height: 1))
            y += 3
        }
        let center = CGPoint(x: b.midX, y: b.midY)
        let radius = hypot(b.width, b.height) / 2
        let colors = [NSColor.black.withAlphaComponent(0).cgColor, NSColor.black.withAlphaComponent(0.22).cgColor] as CFArray
        if let vignette = CGGradient(colorsSpace: CGColorSpace(name: CGColorSpace.sRGB), colors: colors, locations: [0.72, 1]) {
            ctx.drawRadialGradient(vignette, startCenter: center, startRadius: 0, endCenter: center, endRadius: radius, options: [])
        }
    }
}

// MARK: - Translucent Beveled Panel Container

private final class KeygenPanelView: NSView {
    var borderColor: NSColor = KeygenTheme.gold.withAlphaComponent(0.55)
    var fillColor: NSColor = KeygenTheme.bgPanel

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        ctx.setFillColor(fillColor.cgColor)
        ctx.fill(b)
        ctx.setStrokeColor(NSColor.black.withAlphaComponent(0.85).cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))
        ctx.setStrokeColor(borderColor.cgColor)
        ctx.stroke(b.insetBy(dx: 1.5, dy: 1.5))
    }
}

// MARK: - Retro Blinking Activity Bar (Replaces Standard macOS Spinner)

private final class KeygenActivityBar: NSView {
    private var active = false
    private var step = 0

    override var intrinsicContentSize: NSSize { NSSize(width: 54, height: 12) }

    func setActive(_ isActive: Bool) {
        active = isActive
        needsDisplay = true
    }

    func tick() {
        guard active else { return }
        step = (step + 1) % 12
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        ctx.setFillColor(KeygenTheme.bgConsole.cgColor)
        ctx.fill(b)
        ctx.setStrokeColor(KeygenTheme.goldDark.cgColor)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))

        let blocks = 6
        let pad: CGFloat = 2
        let gap: CGFloat = 2
        let bw = floor((b.width - pad * 2 - CGFloat(blocks - 1) * gap) / CGFloat(blocks))
        let bh = b.height - pad * 2
        let pos = step < blocks ? step : (blocks * 2 - 2 - step)

        for i in 0..<blocks {
            let x = pad + CGFloat(i) * (bw + gap)
            let color: NSColor
            if active {
                if i == pos {
                    color = KeygenTheme.crimsonGlow
                } else if abs(i - pos) == 1 {
                    color = KeygenTheme.goldBright
                } else {
                    color = KeygenTheme.sageDark.withAlphaComponent(0.45)
                }
            } else {
                color = i == 0 ? KeygenTheme.sageBright : KeygenTheme.sageDark.withAlphaComponent(0.25)
            }
            ctx.setFillColor(color.cgColor)
            ctx.fill(CGRect(x: x, y: pad, width: bw, height: bh))
        }
    }
}

// MARK: - Retro Segmented LED Download Progress Bar (Anime Theme)

private final class KeygenProgressBar: NSView {
    private var fraction: Double = 0
    private var indeterminate: Bool = true
    private var phase: CGFloat = 0

    override var intrinsicContentSize: NSSize {
        NSSize(width: NSView.noIntrinsicMetric, height: 14)
    }

    func update(fraction: Double, indeterminate: Bool) {
        let clamped = max(0.0, min(1.0, fraction))
        if abs(self.fraction - clamped) > 0.0005 || self.indeterminate != indeterminate {
            self.fraction = clamped
            self.indeterminate = indeterminate
            needsDisplay = true
        }
    }

    func tick(dt: CGFloat) {
        guard !isHidden, indeterminate else { return }
        phase += dt * 2.4
        needsDisplay = true
    }

    override func draw(_ dirtyRect: NSRect) {
        guard let ctx = NSGraphicsContext.current?.cgContext else { return }
        let b = bounds
        ctx.setFillColor(KeygenTheme.bgConsole.withAlphaComponent(0.95).cgColor)
        ctx.fill(b)
        ctx.setStrokeColor(NSColor.black.cgColor)
        ctx.setLineWidth(1)
        ctx.stroke(b.insetBy(dx: 0.5, dy: 0.5))
        ctx.setStrokeColor(KeygenTheme.goldDark.cgColor)
        ctx.stroke(b.insetBy(dx: 1.5, dy: 1.5))

        let pad: CGFloat = 3
        let gap: CGFloat = 2
        let targetBlockW: CGFloat = 6
        let innerW = max(0, b.width - pad * 2)
        let innerH = max(0, b.height - pad * 2)
        let blocks = max(8, Int(floor((innerW + gap) / (targetBlockW + gap))))
        let bw = (innerW - CGFloat(blocks - 1) * gap) / CGFloat(blocks)

        if indeterminate {
            let sweep = 0.5 - 0.5 * cos(phase)
            let center = sweep * CGFloat(blocks - 1)
            for i in 0..<blocks {
                let x = pad + CGFloat(i) * (bw + gap)
                let dist = abs(CGFloat(i) - center)
                let color: NSColor
                if dist < 1.0 {
                    color = KeygenTheme.crimsonGlow
                } else if dist < 2.2 {
                    color = KeygenTheme.goldBright
                } else if dist < 3.6 {
                    color = KeygenTheme.cyan.withAlphaComponent(0.75)
                } else {
                    color = KeygenTheme.sageDark.withAlphaComponent(0.22)
                }
                ctx.setFillColor(color.cgColor)
                ctx.fill(CGRect(x: x, y: pad, width: bw, height: innerH))
            }
            return
        }

        let rawLit = Int(round(fraction * Double(blocks)))
        let lit = fraction > 0.001 ? max(1, min(blocks, rawLit)) : 0
        for i in 0..<blocks {
            let x = pad + CGFloat(i) * (bw + gap)
            let color: NSColor
            if i < lit {
                if i == lit - 1 && fraction < 0.999 {
                    color = KeygenTheme.crimsonGlow
                } else {
                    let t = Double(i) / Double(max(1, blocks - 1))
                    if t < 0.45 {
                        color = KeygenTheme.sageBright
                    } else if t < 0.80 {
                        color = KeygenTheme.cyan
                    } else {
                        color = KeygenTheme.goldBright
                    }
                }
            } else {
                color = KeygenTheme.sageDark.withAlphaComponent(0.22)
            }
            ctx.setFillColor(color.cgColor)
            ctx.fill(CGRect(x: x, y: pad, width: bw, height: innerH))
        }
    }
}

// MARK: - Download / Update Progress State & Parser

private struct DownloadProgressState: Equatable {
    var visible: Bool = false
    var indeterminate: Bool = true
    var fraction: Double = 0
    var title: String = ""
    var detail: String = ""
}

private struct DownloadProgressParser {
    private static let titleRegex = try! NSRegularExpression(
        pattern: #"^(Fortnite|UEFN):\s+\+\+Fortnite\+[^\s]+(?:\s+(\(\d+/\d+\)))?$"#
    )
    private static let downloadSizeRegex = try! NSRegularExpression(
        pattern: #"Download size:\s*([0-9]+(?:\.[0-9]+)?\s*[KMG]?i?B)"#
    )
    private static let progressRegex = try! NSRegularExpression(
        pattern: #"Progress:\s*([0-9]+(?:\.[0-9]+)?)%"#
    )
    private static let etaRegex = try! NSRegularExpression(
        pattern: #"ETA:\s*([0-9]{2}:[0-9]{2}:[0-9]{2})"#
    )
    private static let speedRegex = try! NSRegularExpression(
        pattern: #"\+\s*Download\s*-\s*([0-9]+(?:\.[0-9]+)?\s*[KMG]?i?B/s)"#
    )
    private static let verifyStartRegex = try! NSRegularExpression(
        pattern: #"^Verifying (Fortnite|UEFN) files…$"#
    )
    private static let verifyProgressRegex = try! NSRegularExpression(
        pattern: #"^Verifying (Fortnite|UEFN) files:\s*([0-9]+)%\s*\(([0-9]+/[0-9]+)\)$"#
    )
    private static let repairMissingRegex = try! NSRegularExpression(
        pattern: #"^Downloading ([0-9]+) missing or modified (Fortnite|UEFN) files…$"#
    )

    private(set) var state = DownloadProgressState()
    private var currentTitle = ""
    private var currentSpeed: String?
    private var currentETA: String?
    private var currentDownloadSize: String?
    private var hasPercent = false

    mutating func begin(operation: String) {
        currentTitle = operation == "repair" ? "Preparing repair…" : "Preparing download…"
        currentSpeed = nil
        currentETA = nil
        currentDownloadSize = nil
        hasPercent = false
        state = DownloadProgressState(
            visible: true,
            indeterminate: true,
            fraction: 0,
            title: currentTitle,
            detail: ""
        )
    }

    mutating func reset() {
        currentTitle = ""
        currentSpeed = nil
        currentETA = nil
        currentDownloadSize = nil
        hasPercent = false
        state = DownloadProgressState()
    }

    @discardableResult
    mutating func consume(line rawLine: String) -> Bool {
        guard state.visible else { return false }
        let line = rawLine.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !line.isEmpty else { return false }
        let previous = state

        if line.contains("Downloading Epic download support") {
            currentTitle = "Downloading Epic tools…"
            state.indeterminate = true
            state.fraction = 0
            state.title = currentTitle
            state.detail = ""
        } else if line.contains("Preparing download manifests") {
            currentTitle = "Checking Epic manifests…"
            state.indeterminate = true
            state.fraction = 0
            state.title = currentTitle
            state.detail = ""
        } else if let match = firstMatch(Self.titleRegex, in: line),
                  let name = capture(match, group: 1, in: line) {
            let step = capture(match, group: 2, in: line).map { " \($0)" } ?? ""
            currentTitle = "Downloading \(name)\(step)"
            currentSpeed = nil
            currentETA = nil
            currentDownloadSize = nil
            hasPercent = false
            state.indeterminate = true
            state.fraction = 0
            state.title = currentTitle
            state.detail = "Preparing…"
        } else if let match = firstMatch(Self.repairMissingRegex, in: line),
                  let count = capture(match, group: 1, in: line),
                  let name = capture(match, group: 2, in: line) {
            currentTitle = "Repairing \(name) files"
            currentSpeed = nil
            currentETA = nil
            currentDownloadSize = nil
            hasPercent = false
            state.indeterminate = true
            state.fraction = 0
            state.title = currentTitle
            state.detail = "\(count) files"
        } else if let match = firstMatch(Self.downloadSizeRegex, in: line),
                  let size = capture(match, group: 1, in: line) {
            currentDownloadSize = size
            if !hasPercent {
                state.detail = size
            }
        } else if let match = firstMatch(Self.progressRegex, in: line),
                  let pctStr = capture(match, group: 1, in: line),
                  let pct = Double(pctStr) {
            hasPercent = true
            state.indeterminate = false
            state.fraction = max(0.0, min(1.0, pct / 100.0))
            if let etaMatch = firstMatch(Self.etaRegex, in: line),
               let rawETA = capture(etaMatch, group: 1, in: line) {
                currentETA = Self.formatETA(rawETA)
            }
            if state.title.isEmpty {
                state.title = "Downloading…"
            }
            state.detail = buildDownloadDetail(percent: pct)
        } else if let match = firstMatch(Self.speedRegex, in: line),
                  let speed = capture(match, group: 1, in: line) {
            currentSpeed = speed
            if hasPercent {
                state.detail = buildDownloadDetail(percent: state.fraction * 100.0)
            }
        } else if line.contains("All done! Download manager quitting") {
            hasPercent = true
            state.indeterminate = false
            state.fraction = 1.0
            state.detail = "100%"
        } else if let match = firstMatch(Self.verifyStartRegex, in: line),
                  let name = capture(match, group: 1, in: line) {
            currentTitle = "Verifying \(name) files…"
            hasPercent = false
            state.indeterminate = true
            state.fraction = 0
            state.title = currentTitle
            state.detail = ""
        } else if let match = firstMatch(Self.verifyProgressRegex, in: line),
                  let name = capture(match, group: 1, in: line),
                  let pctStr = capture(match, group: 2, in: line),
                  let counts = capture(match, group: 3, in: line),
                  let pct = Double(pctStr) {
            hasPercent = true
            state.indeterminate = false
            state.fraction = max(0.0, min(1.0, pct / 100.0))
            state.title = "Verifying \(name) files"
            state.detail = "\(Int(pct))% (\(counts))"
        } else if line.contains("Fortnite and UEFN are ready.") || line.hasPrefix("Already installed:") {
            hasPercent = true
            state.indeterminate = false
            state.fraction = 1.0
            state.title = "Complete"
            state.detail = "100%"
        }

        return state != previous
    }

    private func buildDownloadDetail(percent: Double) -> String {
        var parts = [String(format: "%.1f%%", percent)]
        if let speed = currentSpeed, !speed.hasPrefix("0.00 ") {
            parts.append(speed)
        } else if let size = currentDownloadSize {
            parts.append(size)
        }
        if let eta = currentETA, percent < 99.95 {
            parts.append("ETA \(eta)")
        }
        return parts.joined(separator: " • ")
    }

    private static func formatETA(_ raw: String) -> String? {
        guard raw != "00:00:00" else { return nil }
        let parts = raw.split(separator: ":")
        guard parts.count == 3 else { return raw }
        if parts[0] == "00" {
            return "\(parts[1]):\(parts[2])"
        }
        if let hours = Int(parts[0]) {
            return "\(hours):\(parts[1]):\(parts[2])"
        }
        return raw
    }

    private func firstMatch(_ regex: NSRegularExpression, in text: String) -> NSTextCheckingResult? {
        let range = NSRange(text.startIndex..<text.endIndex, in: text)
        return regex.firstMatch(in: text, options: [], range: range)
    }

    private func capture(_ match: NSTextCheckingResult, group: Int, in text: String) -> String? {
        guard group < match.numberOfRanges else { return nil }
        let nsRange = match.range(at: group)
        guard nsRange.location != NSNotFound, let range = Range(nsRange, in: text) else { return nil }
        return String(text[range])
    }
}

// MARK: - Launcher Themes (Add New Themes Here)

private enum LauncherTheme: String, CaseIterable {
    case apple
    case anime

    static let defaultTheme: LauncherTheme = .anime
    static let defaultsKey = "LauncherTheme"

    var shortName: String {
        switch self {
        case .apple: return "Apple"
        case .anime: return "Anime"
        }
    }

    var supportsMusic: Bool {
        switch self {
        case .apple: return false
        case .anime: return true
        }
    }

    var isBorderless: Bool {
        switch self {
        case .apple: return false
        case .anime: return true
        }
    }

    var defaultSize: NSSize {
        switch self {
        case .apple: return NSSize(width: 640, height: 430)
        case .anime: return NSSize(width: 428, height: 760)
        }
    }

    var minSize: NSSize {
        switch self {
        case .apple: return NSSize(width: 600, height: 370)
        case .anime: return NSSize(width: 396, height: 704)
        }
    }
}

private enum StatusTone {
    case normal
    case active
    case warning
    case ready
    case info
}

private enum LogTone {
    case normal
    case error
    case warning
    case info
}

private struct ThemeWidgets {
    let contentView: NSView
    let themePicker: NSPopUpButton
    let status: NSTextField
    let log: NSScrollView
    let signIn: NSButton
    let install: NSButton
    let launch: NSButton
    let repair: NSButton
    let choose: NSButton
    let dataFolder: NSButton
    let renderer: NSPopUpButton
    let powerMode: NSPopUpButton
    let updateLauncher: NSButton?
    let setActivity: (Bool) -> Void
    let updateStatusText: (String, StatusTone) -> Void
    let updateProgress: (DownloadProgressState) -> Void
}

// MARK: - Main Distribution Controller

final class DistributionController: NSObject, NSApplicationDelegate, NSWindowDelegate, NSMenuItemValidation {
    private static let rendererOptions: [(String, String)] = [
        ("DX12 / SM6", "d3d12"),
        ("DX11 / SM5", "d3d11"),
    ]
    private static let powerModeOptions: [(String, String)] = [
        ("Auto (Perf AC / Batt Saver)", "auto"),
        ("Performance (60 FPS, P-Core)", "performance"),
        ("Balanced (45 FPS, 60% Scale)", "balanced"),
        ("Battery Saver (30 FPS, 40% Low)", "battery"),
        ("Lite (30 FPS, Low GPU, Active BG)", "lite"),
    ]

    private let state = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/UEFN MetalSharp")
    private let window = KeygenWindow(
        contentRect: NSRect(origin: .zero, size: LauncherTheme.defaultTheme.defaultSize),
        styleMask: LauncherTheme.defaultTheme.isBorderless
            ? [.borderless, .miniaturizable, .resizable]
            : [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered,
        defer: false
    )
    private var currentTheme: LauncherTheme = .defaultTheme
    private var widgets: ThemeWidgets!

    // Anime theme animation & music state (inactive in themes without music/animation)
    private let chiptune = ChiptuneEngine()
    private var animTimer: Timer?
    private var animClock: CGFloat = 0
    private var animTickCount = 0
    private var bgmUserEnabled = true
    private var animeBackdrop: KeygenBackdropView?
    private var animeLogo: KeygenLogoView?
    private var animeEqualizer: KeygenEqualizerView?
    private var animeActivityBar: KeygenActivityBar?
    private var animeProgressBar: KeygenProgressBar?
    private var animeBgmToggle: KeygenButton?
    private var animeLaunch: KeygenButton?

    // Theme-independent state
    private var logEntries: [(text: String, tone: LogTone)] = []
    private var logCharCount = 0
    private var outputLineBuffer = ""
    private var downloadProgress = DownloadProgressParser()
    private var process: Process?
    private var updateCheckProcess: Process?
    private var activeOperation: String?
    private var activeStatus: String?
    private var signInSheet: NSAlert?
    private var signInCancelled = false
    private var pendingPreviousUserData: Data?
    private var existing: String?
    private var installingLauncherUpdate = false
    private var selectedRendererValue = "d3d12"
    private var selectedPowerModeValue = "auto"

    #if SPARKLE_UPDATES
    private let launcherUpdateDriver = LauncherUpdateDriver(hostBundle: .main, delegate: nil)
    private var launcherUpdater: SPUUpdater?
    private var launcherUpdateObservations: [NSKeyValueObservation] = []
    private var resumeLauncherUpdate: (() -> Void)?
    #endif

    private var selectedRenderer: String {
        selectedRendererValue
    }
    private var selectedPowerMode: String {
        selectedPowerModeValue
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        existing = UserDefaults.standard.string(forKey: "ExistingFortniteFolder")
        if UserDefaults.standard.object(forKey: "KeygenBGMEnabled") != nil {
            bgmUserEnabled = UserDefaults.standard.bool(forKey: "KeygenBGMEnabled")
        }
        if let saved = UserDefaults.standard.string(forKey: "EditorRenderer"),
           Self.rendererOptions.contains(where: { $0.1 == saved }) {
            selectedRendererValue = saved
        }
        if let saved = UserDefaults.standard.string(forKey: "EditorPowerMode"),
           Self.powerModeOptions.contains(where: { $0.1 == saved }) {
            selectedPowerModeValue = saved
        }
        if let savedTheme = UserDefaults.standard.string(forKey: LauncherTheme.defaultsKey),
           let parsedTheme = LauncherTheme(rawValue: savedTheme) {
            currentTheme = parsedTheme
        } else {
            currentTheme = .defaultTheme
        }

        window.title = "UEFN for Apple Silicon"
        window.isReleasedWhenClosed = false
        window.hasShadow = true
        window.delegate = self

        setupMainMenu()
        applyTheme(currentTheme, initial: true)
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)

        #if SPARKLE_UPDATES
        startLauncherUpdater()
        #endif
    }

    private func setupMainMenu() {
        let menu = NSMenu()
        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        #if SPARKLE_UPDATES
        let checkUpdate = appMenu.addItem(withTitle: "Check for Launcher Updates…", action: #selector(checkForLauncherUpdates), keyEquivalent: "")
        checkUpdate.target = self
        appMenu.addItem(.separator())
        #endif

        let themeMenuItem = NSMenuItem(title: "Theme", action: nil, keyEquivalent: "")
        let themeSubmenu = NSMenu(title: "Theme")
        for theme in LauncherTheme.allCases {
            let item = themeSubmenu.addItem(withTitle: theme.shortName, action: #selector(selectThemeFromMenu(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = theme.rawValue
        }
        themeMenuItem.submenu = themeSubmenu
        appMenu.addItem(themeMenuItem)

        let bgmMenu = appMenu.addItem(withTitle: "Toggle 8-Bit Chiptune Music", action: #selector(toggleBGM), keyEquivalent: "m")
        bgmMenu.target = self
        appMenu.addItem(.separator())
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
    }

    private func configureThemePicker(_ picker: NSPopUpButton) {
        picker.removeAllItems()
        for theme in LauncherTheme.allCases {
            picker.addItem(withTitle: theme.shortName)
            picker.item(withTitle: theme.shortName)?.representedObject = theme.rawValue
        }
        if let item = picker.itemArray.first(where: { ($0.representedObject as? String) == currentTheme.rawValue }) {
            picker.select(item)
        }
        picker.target = self
        picker.action = #selector(changeTheme(_:))
        picker.setAccessibilityLabel("Theme")
        picker.toolTip = "Switch launcher theme"
    }

    private func configureRendererPicker(_ picker: NSPopUpButton) {
        picker.removeAllItems()
        for (title, value) in Self.rendererOptions {
            picker.addItem(withTitle: title)
            picker.item(withTitle: title)?.representedObject = value
        }
        if let item = picker.itemArray.first(where: { ($0.representedObject as? String) == selectedRendererValue }) {
            picker.select(item)
        }
        picker.target = self
        picker.action = #selector(changeRenderer(_:))
        picker.setAccessibilityLabel("Renderer")
        picker.toolTip = "DX11 / SM5 can make editing smoother. Use DX12 / SM6 for high-end rendering previews."
    }

    private func configurePowerModePicker(_ picker: NSPopUpButton) {
        picker.removeAllItems()
        for (title, value) in Self.powerModeOptions {
            picker.addItem(withTitle: title)
            picker.item(withTitle: title)?.representedObject = value
        }
        if let item = picker.itemArray.first(where: { ($0.representedObject as? String) == selectedPowerModeValue }) {
            picker.select(item)
        }
        picker.target = self
        picker.action = #selector(changePowerMode(_:))
        picker.setAccessibilityLabel("Power Mode")
        picker.toolTip = "Auto switches between Performance on AC and Battery Saver (30 FPS, 40% Low GPU, relaxed QoS) on battery. Balanced uses 45 FPS / 60% scale. Lite keeps 30 FPS / 40% Low GPU with active background execution."
    }

    private func applyTheme(_ theme: LauncherTheme, initial: Bool = false) {
        animTimer?.invalidate()
        animTimer = nil
        animeBackdrop = nil
        animeLogo = nil
        animeEqualizer = nil
        animeActivityBar = nil
        animeProgressBar = nil
        animeBgmToggle = nil
        animeLaunch = nil

        currentTheme = theme
        if !theme.supportsMusic {
            chiptune.stop()
        }

        let oldCenter = NSPoint(x: window.frame.midX, y: window.frame.midY)
        window.styleMask = theme.isBorderless
            ? [.borderless, .miniaturizable, .resizable]
            : [.titled, .closable, .miniaturizable, .resizable]
        window.title = "UEFN for Apple Silicon"
        window.minSize = theme.minSize
        window.isMovableByWindowBackground = theme.isBorderless
        window.appearance = theme.isBorderless ? NSAppearance(named: .darkAqua) : nil
        window.backgroundColor = theme.isBorderless ? KeygenTheme.bgDeep : .windowBackgroundColor

        let targetFrame = window.frameRect(forContentRect: NSRect(origin: .zero, size: theme.defaultSize))
        if initial {
            window.setFrame(targetFrame, display: false)
        } else {
            var newOrigin = NSPoint(
                x: round(oldCenter.x - targetFrame.width / 2),
                y: round(oldCenter.y - targetFrame.height / 2)
            )
            if let visible = window.screen?.visibleFrame {
                newOrigin.x = max(visible.minX, min(newOrigin.x, visible.maxX - targetFrame.width))
                newOrigin.y = max(visible.minY, min(newOrigin.y, visible.maxY - targetFrame.height))
            }
            window.setFrame(NSRect(origin: newOrigin, size: targetFrame.size), display: true, animate: false)
        }

        switch theme {
        case .apple:
            widgets = buildAppleWidgets()
        case .anime:
            widgets = buildAnimeWidgets()
        }

        let contentSize = window.contentRect(forFrameRect: window.frame).size
        widgets.contentView.frame = NSRect(origin: .zero, size: contentSize)
        widgets.contentView.autoresizingMask = [.width, .height]
        window.contentView = widgets.contentView

        rebuildLog()
        refresh()

        updateAnimationLoopState()
        if !initial {
            window.makeKeyAndOrderFront(nil)
        }
    }

    // MARK: - Apple Theme (Native macOS, No Music)

    private func buildAppleWidgets() -> ThemeWidgets {
        let root = NSView(frame: NSRect(origin: .zero, size: LauncherTheme.apple.defaultSize))

        let themePicker = NSPopUpButton(frame: .zero, pullsDown: false)
        configureThemePicker(themePicker)
        themePicker.setContentHuggingPriority(.required, for: .horizontal)

        let themeLabel = NSTextField(labelWithString: "Theme")
        themeLabel.textColor = .secondaryLabelColor
        themeLabel.setContentHuggingPriority(.required, for: .horizontal)

        let themeGroup = NSStackView(views: [themeLabel, themePicker])
        themeGroup.alignment = .centerY
        themeGroup.spacing = 6

        let spinner = NSProgressIndicator()
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false

        let status = NSTextField(wrappingLabelWithString: "")
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        let statusLeft = NSStackView(views: [spinner, status])
        statusLeft.alignment = .centerY
        statusLeft.spacing = 8

        let topSpacer = NSView()
        topSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)

        let topRow = NSStackView(views: [statusLeft, topSpacer, themeGroup])
        topRow.alignment = .centerY
        topRow.distribution = .fill
        topRow.spacing = 12

        let renderer = NSPopUpButton(frame: .zero, pullsDown: false)
        configureRendererPicker(renderer)

        let powerMode = NSPopUpButton(frame: .zero, pullsDown: false)
        configurePowerModePicker(powerMode)

        let optionsRow = NSStackView(views: [
            NSTextField(labelWithString: "Renderer"), renderer,
            NSTextField(labelWithString: "Power"), powerMode,
        ])
        optionsRow.alignment = .centerY
        optionsRow.spacing = 8

        let signIn = NSButton(title: "Sign In to Epic", target: self, action: #selector(beginSignIn))
        let install = NSButton(title: "", target: self, action: #selector(installContent))
        let launch = NSButton(title: "Launch UEFN", target: self, action: #selector(launchEditor))
        launch.keyEquivalent = "\r"
        let repair = NSButton(title: "Repair Download", target: self, action: #selector(repairContent))
        let choose = NSButton(title: "Use Existing Files…", target: self, action: #selector(chooseFiles))
        let dataFolder = NSButton(title: "Show Data Folder", target: self, action: #selector(showData))

        let actions = NSStackView(views: [signIn, install, launch])
        actions.spacing = 8

        var secondaryButtons: [NSView] = [choose, repair, dataFolder]
        var updateLauncherButton: NSButton?
        #if SPARKLE_UPDATES
        let updateLauncher = NSButton(title: "Update Launcher", target: self, action: #selector(installLauncherUpdate))
        updateLauncher.toolTip = "Download an available launcher update and reopen the app."
        secondaryButtons.append(updateLauncher)
        updateLauncherButton = updateLauncher
        #endif
        let more = NSStackView(views: secondaryButtons)
        more.spacing = 8

        let progressTitle = NSTextField(labelWithString: "")
        progressTitle.font = .systemFont(ofSize: 11, weight: .medium)
        progressTitle.textColor = .labelColor
        progressTitle.lineBreakMode = .byTruncatingTail
        progressTitle.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        let progressDetail = NSTextField(labelWithString: "")
        progressDetail.font = .monospacedDigitSystemFont(ofSize: 11, weight: .regular)
        progressDetail.textColor = .secondaryLabelColor
        progressDetail.alignment = .right
        progressDetail.setContentHuggingPriority(.required, for: .horizontal)

        let progressSpacer = NSView()
        progressSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)

        let progressHeader = NSStackView(views: [progressTitle, progressSpacer, progressDetail])
        progressHeader.alignment = .centerY
        progressHeader.distribution = .fill
        progressHeader.spacing = 8

        let progressBar = NSProgressIndicator()
        progressBar.style = .bar
        progressBar.minValue = 0
        progressBar.maxValue = 1
        progressBar.isIndeterminate = true
        progressBar.controlSize = .regular

        let progressContainer = NSStackView(views: [progressHeader, progressBar])
        progressContainer.orientation = .vertical
        progressContainer.alignment = .leading
        progressContainer.spacing = 4
        progressContainer.isHidden = true

        let log = NSTextView.scrollableTextView()
        let text = log.documentView as? NSTextView
        text?.isEditable = false
        text?.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        log.hasVerticalScroller = true

        let layout = NSStackView(views: [topRow, optionsRow, actions, more, progressContainer, log])
        layout.orientation = .vertical
        layout.alignment = .leading
        layout.spacing = 12
        layout.translatesAutoresizingMaskIntoConstraints = false
        root.addSubview(layout)

        NSLayoutConstraint.activate([
            layout.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 20),
            layout.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -20),
            layout.topAnchor.constraint(equalTo: root.topAnchor, constant: 16),
            layout.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -18),
            topRow.widthAnchor.constraint(equalTo: layout.widthAnchor),
            progressContainer.widthAnchor.constraint(equalTo: layout.widthAnchor),
            progressHeader.widthAnchor.constraint(equalTo: progressContainer.widthAnchor),
            progressBar.widthAnchor.constraint(equalTo: progressContainer.widthAnchor),
            log.widthAnchor.constraint(equalTo: layout.widthAnchor),
            log.heightAnchor.constraint(greaterThanOrEqualToConstant: 150),
        ])

        return ThemeWidgets(
            contentView: root,
            themePicker: themePicker,
            status: status,
            log: log,
            signIn: signIn,
            install: install,
            launch: launch,
            repair: repair,
            choose: choose,
            dataFolder: dataFolder,
            renderer: renderer,
            powerMode: powerMode,
            updateLauncher: updateLauncherButton,
            setActivity: { active in
                if active {
                    spinner.startAnimation(nil)
                } else {
                    spinner.stopAnimation(nil)
                }
            },
            updateStatusText: { message, _ in
                status.stringValue = message
                status.textColor = .labelColor
            },
            updateProgress: { state in
                progressContainer.isHidden = !state.visible
                if !state.visible {
                    progressBar.stopAnimation(nil)
                    return
                }
                progressTitle.stringValue = state.title
                progressDetail.stringValue = state.detail
                if progressBar.isIndeterminate != state.indeterminate {
                    progressBar.isIndeterminate = state.indeterminate
                }
                if state.indeterminate {
                    progressBar.startAnimation(nil)
                } else {
                    progressBar.stopAnimation(nil)
                    progressBar.doubleValue = state.fraction
                }
            }
        )
    }

    // MARK: - Anime Theme (90s Keygen Style + Chiptune Music)

    private func buildAnimeWidgets() -> ThemeWidgets {
        let backdrop = KeygenBackdropView(frame: NSRect(origin: .zero, size: LauncherTheme.anime.defaultSize))
        let scanlines = KeygenScanlineOverlay(frame: backdrop.bounds)
        let logo = KeygenLogoView(text: "METALSHARP // UEFN", font: KeygenTheme.mono(16, weight: .black))
        let equalizer = KeygenEqualizerView(frame: .zero)
        let activityBar = KeygenActivityBar(frame: .zero)

        let themePicker = KeygenPopUpButton(frame: .zero, pullsDown: false)
        configureThemePicker(themePicker)
        themePicker.font = KeygenTheme.mono(9.5, weight: .bold)
        themePicker.invalidateIntrinsicContentSize()

        let bgmToggle = KeygenButton(title: "♪ MUSIC: ON", style: .windowControl, target: self, action: #selector(toggleBGM))
        let minButton = KeygenButton(title: "_", style: .windowControl, target: self, action: #selector(minimizeWindow))
        let closeButton = KeygenButton(title: "X", style: .windowControl, target: self, action: #selector(closeWindow))

        let signIn = KeygenButton(title: "Sign In", style: .accent, target: self, action: #selector(beginSignIn))
        let install = KeygenButton(title: "", style: .accent, target: self, action: #selector(installContent))
        let launch = KeygenButton(title: "▶ Launch UEFN", style: .primary, target: self, action: #selector(launchEditor))
        let repair = KeygenButton(title: "Repair", style: .subtle, target: self, action: #selector(repairContent))
        let choose = KeygenButton(title: "Use Existing…", style: .subtle, target: self, action: #selector(chooseFiles))
        let dataFolder = KeygenButton(title: "Data Folder", style: .subtle, target: self, action: #selector(showData))

        var updateLauncherButton: NSButton?
        #if SPARKLE_UPDATES
        let updateLauncher = KeygenButton(title: "Update Launcher", style: .subtle, target: self, action: #selector(installLauncherUpdate))
        updateLauncher.toolTip = "Download an available launcher update and reopen the app."
        updateLauncherButton = updateLauncher
        #endif

        // Header Banner (2-Row Compact Portrait Layout: Chrome Logo + Theme + Window Controls / Subtitle + EQ + Music)
        let winControls = NSStackView(views: [themePicker, minButton, closeButton])
        winControls.alignment = .centerY
        winControls.spacing = 5

        let topSpacer = NSView()
        topSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let headerTopRow = NSStackView(views: [logo, topSpacer, winControls])
        headerTopRow.alignment = .centerY
        headerTopRow.distribution = .fill

        let subLabel = NSTextField(labelWithString: "APPLE SILICON • v\(KeygenTheme.appVersion)")
        subLabel.font = KeygenTheme.mono(9, weight: .bold)
        subLabel.textColor = KeygenTheme.cyan

        let audioControls = NSStackView(views: [equalizer, bgmToggle])
        audioControls.alignment = .centerY
        audioControls.spacing = 6

        let bottomSpacer = NSView()
        bottomSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)
        let headerBottomRow = NSStackView(views: [subLabel, bottomSpacer, audioControls])
        headerBottomRow.alignment = .centerY
        headerBottomRow.distribution = .fill

        let headerStack = NSStackView(views: [headerTopRow, headerBottomRow])
        headerStack.orientation = .vertical
        headerStack.alignment = .leading
        headerStack.spacing = 4
        headerStack.translatesAutoresizingMaskIntoConstraints = false

        // Status Strip Panel
        let status = NSTextField(wrappingLabelWithString: "")
        status.font = KeygenTheme.mono(11, weight: .bold)
        status.textColor = KeygenTheme.sageBright
        status.lineBreakMode = .byTruncatingTail

        let statusBadge = NSTextField(labelWithString: "SYS:")
        statusBadge.font = KeygenTheme.mono(10.5, weight: .heavy)
        statusBadge.textColor = KeygenTheme.goldBright

        let statusPanel = KeygenPanelView()
        statusPanel.borderColor = KeygenTheme.sage.withAlphaComponent(0.6)
        statusPanel.translatesAutoresizingMaskIntoConstraints = false
        let statusInner = NSStackView(views: [activityBar, statusBadge, status])
        statusInner.alignment = .centerY
        statusInner.spacing = 8
        statusInner.translatesAutoresizingMaskIntoConstraints = false
        statusPanel.addSubview(statusInner)

        // Renderer & Power Selectors
        let renderer = KeygenPopUpButton(frame: .zero, pullsDown: false)
        configureRendererPicker(renderer)
        renderer.font = KeygenTheme.mono(10.5, weight: .bold)
        renderer.invalidateIntrinsicContentSize()

        let powerMode = KeygenPopUpButton(frame: .zero, pullsDown: false)
        configurePowerModePicker(powerMode)
        powerMode.font = KeygenTheme.mono(10.5, weight: .bold)
        powerMode.invalidateIntrinsicContentSize()

        let rendererLabel = NSTextField(labelWithString: "GFX:")
        rendererLabel.font = KeygenTheme.mono(10.5, weight: .heavy)
        rendererLabel.textColor = KeygenTheme.goldBright
        let powerLabel = NSTextField(labelWithString: "PWR:")
        powerLabel.font = KeygenTheme.mono(10.5, weight: .heavy)
        powerLabel.textColor = KeygenTheme.goldBright

        let optionsPanel = KeygenPanelView()
        optionsPanel.borderColor = KeygenTheme.gold.withAlphaComponent(0.5)
        optionsPanel.translatesAutoresizingMaskIntoConstraints = false
        let gfxRow = NSStackView(views: [rendererLabel, renderer])
        gfxRow.alignment = .centerY
        gfxRow.spacing = 8
        let pwrRow = NSStackView(views: [powerLabel, powerMode])
        pwrRow.alignment = .centerY
        pwrRow.spacing = 8
        let optionsStack = NSStackView(views: [gfxRow, pwrRow])
        optionsStack.orientation = .vertical
        optionsStack.alignment = .leading
        optionsStack.spacing = 6
        optionsStack.translatesAutoresizingMaskIntoConstraints = false
        optionsPanel.addSubview(optionsStack)

        // Action Button Rows (Full-Width Portrait Stack over Blended Anime Art)
        let actions = NSStackView(views: [install, signIn])
        actions.distribution = .fillEqually
        actions.spacing = 8

        let more = NSStackView(views: [choose, repair, dataFolder])
        more.distribution = .fillEqually
        more.spacing = 6

        // Download / Update Progress Panel (shown during install/update/repair)
        let progressPanel = KeygenPanelView()
        progressPanel.borderColor = KeygenTheme.cyan.withAlphaComponent(0.65)
        progressPanel.translatesAutoresizingMaskIntoConstraints = false
        progressPanel.isHidden = true

        let progressTitle = NSTextField(labelWithString: "")
        progressTitle.font = KeygenTheme.mono(9.5, weight: .heavy)
        progressTitle.textColor = KeygenTheme.goldBright
        progressTitle.lineBreakMode = .byTruncatingTail
        progressTitle.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)

        let progressDetail = NSTextField(labelWithString: "")
        progressDetail.font = KeygenTheme.mono(9.5, weight: .bold)
        progressDetail.textColor = KeygenTheme.cyan
        progressDetail.alignment = .right
        progressDetail.setContentHuggingPriority(.required, for: .horizontal)

        let progressSpacer = NSView()
        progressSpacer.setContentHuggingPriority(.defaultLow, for: .horizontal)

        let progressHeader = NSStackView(views: [progressTitle, progressSpacer, progressDetail])
        progressHeader.alignment = .centerY
        progressHeader.distribution = .fill
        progressHeader.spacing = 6

        let progressBar = KeygenProgressBar(frame: .zero)
        let progressInner = NSStackView(views: [progressHeader, progressBar])
        progressInner.orientation = .vertical
        progressInner.alignment = .leading
        progressInner.spacing = 5
        progressInner.translatesAutoresizingMaskIntoConstraints = false
        progressPanel.addSubview(progressInner)

        // Retro Keygen Terminal Log
        let logContainer = KeygenPanelView()
        logContainer.fillColor = KeygenTheme.bgConsole
        logContainer.borderColor = KeygenTheme.sage.withAlphaComponent(0.55)
        logContainer.translatesAutoresizingMaskIntoConstraints = false

        let log = NSTextView.scrollableTextView()
        let text = log.documentView as? NSTextView
        text?.isEditable = false
        text?.drawsBackground = false
        text?.textColor = KeygenTheme.sageBright
        text?.font = KeygenTheme.mono(10.5, weight: .regular)
        log.drawsBackground = false
        log.borderType = .noBorder
        log.hasVerticalScroller = true
        log.translatesAutoresizingMaskIntoConstraints = false
        logContainer.addSubview(log)

        var bodyViews: [NSView] = [statusPanel, optionsPanel, launch, actions, more]
        #if SPARKLE_UPDATES
        bodyViews.append(updateLauncher)
        #endif
        bodyViews.append(progressPanel)
        bodyViews.append(logContainer)

        let bodyLayout = NSStackView(views: bodyViews)
        bodyLayout.orientation = .vertical
        bodyLayout.alignment = .leading
        bodyLayout.spacing = 8
        bodyLayout.translatesAutoresizingMaskIntoConstraints = false

        backdrop.addSubview(headerStack)
        backdrop.addSubview(bodyLayout)
        scanlines.autoresizingMask = [.width, .height]
        backdrop.addSubview(scanlines)

        var constraints: [NSLayoutConstraint] = [
            headerStack.leadingAnchor.constraint(equalTo: backdrop.leadingAnchor, constant: 14),
            headerStack.trailingAnchor.constraint(equalTo: backdrop.trailingAnchor, constant: -14),
            headerStack.topAnchor.constraint(equalTo: backdrop.topAnchor, constant: 8),
            headerTopRow.widthAnchor.constraint(equalTo: headerStack.widthAnchor),
            headerBottomRow.widthAnchor.constraint(equalTo: headerStack.widthAnchor),

            bodyLayout.leadingAnchor.constraint(equalTo: backdrop.leadingAnchor, constant: 14),
            bodyLayout.trailingAnchor.constraint(equalTo: backdrop.trailingAnchor, constant: -14),
            bodyLayout.topAnchor.constraint(equalTo: backdrop.topAnchor, constant: KeygenTheme.heroReserve),
            bodyLayout.bottomAnchor.constraint(equalTo: backdrop.bottomAnchor, constant: -36),

            statusInner.leadingAnchor.constraint(equalTo: statusPanel.leadingAnchor, constant: 10),
            statusInner.trailingAnchor.constraint(equalTo: statusPanel.trailingAnchor, constant: -10),
            statusInner.topAnchor.constraint(equalTo: statusPanel.topAnchor, constant: 7),
            statusInner.bottomAnchor.constraint(equalTo: statusPanel.bottomAnchor, constant: -7),
            statusPanel.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),

            optionsStack.leadingAnchor.constraint(equalTo: optionsPanel.leadingAnchor, constant: 10),
            optionsStack.trailingAnchor.constraint(equalTo: optionsPanel.trailingAnchor, constant: -10),
            optionsStack.topAnchor.constraint(equalTo: optionsPanel.topAnchor, constant: 7),
            optionsStack.bottomAnchor.constraint(equalTo: optionsPanel.bottomAnchor, constant: -7),
            optionsPanel.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),
            gfxRow.widthAnchor.constraint(equalTo: optionsStack.widthAnchor),
            pwrRow.widthAnchor.constraint(equalTo: optionsStack.widthAnchor),
            rendererLabel.widthAnchor.constraint(equalToConstant: 34),
            powerLabel.widthAnchor.constraint(equalToConstant: 34),

            launch.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),
            actions.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),
            more.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),

            progressPanel.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),
            progressInner.leadingAnchor.constraint(equalTo: progressPanel.leadingAnchor, constant: 10),
            progressInner.trailingAnchor.constraint(equalTo: progressPanel.trailingAnchor, constant: -10),
            progressInner.topAnchor.constraint(equalTo: progressPanel.topAnchor, constant: 7),
            progressInner.bottomAnchor.constraint(equalTo: progressPanel.bottomAnchor, constant: -7),
            progressHeader.widthAnchor.constraint(equalTo: progressInner.widthAnchor),
            progressBar.widthAnchor.constraint(equalTo: progressInner.widthAnchor),

            logContainer.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor),
            logContainer.heightAnchor.constraint(greaterThanOrEqualToConstant: 120),
            log.leadingAnchor.constraint(equalTo: logContainer.leadingAnchor, constant: 6),
            log.trailingAnchor.constraint(equalTo: logContainer.trailingAnchor, constant: -6),
            log.topAnchor.constraint(equalTo: logContainer.topAnchor, constant: 6),
            log.bottomAnchor.constraint(equalTo: logContainer.bottomAnchor, constant: -6),
        ]
        #if SPARKLE_UPDATES
        constraints.append(updateLauncher.widthAnchor.constraint(equalTo: bodyLayout.widthAnchor))
        #endif
        NSLayoutConstraint.activate(constraints)

        animeBackdrop = backdrop
        animeLogo = logo
        animeEqualizer = equalizer
        animeActivityBar = activityBar
        animeProgressBar = progressBar
        animeBgmToggle = bgmToggle
        animeLaunch = launch

        return ThemeWidgets(
            contentView: backdrop,
            themePicker: themePicker,
            status: status,
            log: log,
            signIn: signIn,
            install: install,
            launch: launch,
            repair: repair,
            choose: choose,
            dataFolder: dataFolder,
            renderer: renderer,
            powerMode: powerMode,
            updateLauncher: updateLauncherButton,
            setActivity: { active in
                activityBar.setActive(active)
            },
            updateStatusText: { message, tone in
                status.stringValue = message.uppercased()
                switch tone {
                case .active:  status.textColor = KeygenTheme.crimsonGlow
                case .warning: status.textColor = KeygenTheme.goldBright
                case .ready:   status.textColor = KeygenTheme.sageBright
                case .info:    status.textColor = KeygenTheme.cyan
                case .normal:  status.textColor = KeygenTheme.sageBright
                }
            },
            updateProgress: { state in
                progressPanel.isHidden = !state.visible
                guard state.visible else { return }
                progressTitle.stringValue = state.title.uppercased()
                progressDetail.stringValue = state.detail.uppercased()
                progressBar.update(fraction: state.fraction, indeterminate: state.indeterminate)
            }
        )
    }

    private func renderAnimeBanner(into storage: NSTextStorage) {
        let width = 46
        let gold = KeygenTheme.goldBright
        func row(_ content: String, _ color: NSColor) -> [(String, NSColor)] {
            [("  " + content + "\n", color)]
        }
        let rendererTitle = widgets.renderer.selectedItem?.title ?? "-"
        let powerTitle = widgets.powerMode.selectedItem?.title ?? "-"
        let lines: [[(String, NSColor)]] = [
            [("▄▄" + String(repeating: "▀", count: width - 4) + "▄▄\n", gold)],
            row("░▒▓ M E T A L S H A R P  //  U E F N ▓▒░", KeygenTheme.crimsonGlow),
            [("  " + String(repeating: "─", count: width - 4) + "\n", KeygenTheme.goldDark)],
            row("RELEASE ..... v\(KeygenTheme.appVersion) • ARM64 NATIVE", KeygenTheme.cyan),
            row("RENDERER .... \(rendererTitle)", KeygenTheme.sageBright),
            row("POWER ....... \(powerTitle)", KeygenTheme.sageBright),
            row("MCP ......... 127.0.0.1:8000", KeygenTheme.sageBright),
            row("MUSIC ....... 4-CH 8-BIT SYNTH [CMD+M]", KeygenTheme.sageBright),
            [("▀▀" + String(repeating: "▄", count: width - 4) + "▀▀\n", gold)],
        ]
        let nfoFont = KeygenTheme.nfo(10.5, bold: true)
        let tight = NSMutableParagraphStyle()
        let lineHeight = nfoFont.ascender - nfoFont.descender
        tight.minimumLineHeight = lineHeight
        tight.maximumLineHeight = lineHeight
        for line in lines {
            for (text, color) in line {
                storage.append(NSAttributedString(string: text, attributes: [
                    .font: nfoFont,
                    .foregroundColor: color,
                    .paragraphStyle: tight,
                ]))
            }
        }
        storage.append(NSAttributedString(string: ">> READY. SELECT AN ACTION ABOVE.\n", attributes: [
            .font: KeygenTheme.mono(10.5, weight: .regular),
            .foregroundColor: KeygenTheme.cyan,
        ]))
    }

    private var shouldRunAnimationLoop: Bool {
        currentTheme == .anime
            && activeOperation != "launch"
            && NSApp.isActive
            && window.isVisible
            && !window.isMiniaturized
            && window.occlusionState.contains(.visible)
    }

    private func updateAnimationLoopState() {
        if shouldRunAnimationLoop {
            if animTimer == nil {
                startAnimationLoop()
            }
        } else {
            animTimer?.invalidate()
            animTimer = nil
        }
    }

    private func startAnimationLoop() {
        animTimer?.invalidate()
        animTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 30.0, repeats: true) { [weak self] _ in
            guard let self, self.shouldRunAnimationLoop else {
                self?.updateAnimationLoopState()
                return
            }
            let dt: CGFloat = 1.0 / 30.0
            self.animClock += dt
            let levels = self.chiptune.snapshotLevels()
            self.animeBackdrop?.beat = self.chiptune.isPlaying ? CGFloat(levels.first ?? 0) : 0
            self.animeBackdrop?.tick(dt: dt)
            self.animeLogo?.tick(dt: dt)
            self.animeEqualizer?.update(levels: levels, active: self.chiptune.isPlaying)
            self.animeProgressBar?.tick(dt: dt)
            if let launch = self.animeLaunch {
                launch.glow = launch.isEnabled ? 0.5 + 0.5 * sin(self.animClock * 4) : 0
            }
            self.animTickCount += 1
            if self.animTickCount % 3 == 0 {
                self.animeActivityBar?.tick()
            }
        }
    }

    private func syncBGMState() {
        updateAnimationLoopState()
        guard currentTheme.supportsMusic else {
            chiptune.stop()
            return
        }
        let shouldPlay = bgmUserEnabled && activeOperation != "launch"
        if shouldPlay {
            chiptune.start()
        } else {
            chiptune.stop()
        }
        animeBgmToggle?.title = bgmUserEnabled ? (chiptune.isPlaying ? "♪ MUSIC: ON" : "♪ MUSIC: PAUSED") : "✕ MUSIC: OFF"
        animeBgmToggle?.invalidateIntrinsicContentSize()
    }

    @objc private func toggleBGM() {
        guard currentTheme.supportsMusic else { return }
        bgmUserEnabled.toggle()
        UserDefaults.standard.set(bgmUserEnabled, forKey: "KeygenBGMEnabled")
        syncBGMState()
    }

    @objc private func changeTheme(_ sender: NSPopUpButton) {
        guard let raw = sender.selectedItem?.representedObject as? String,
              let theme = LauncherTheme(rawValue: raw),
              theme != currentTheme else { return }
        UserDefaults.standard.set(theme.rawValue, forKey: LauncherTheme.defaultsKey)
        applyTheme(theme)
    }

    @objc private func selectThemeFromMenu(_ sender: NSMenuItem) {
        guard let raw = sender.representedObject as? String,
              let theme = LauncherTheme(rawValue: raw),
              theme != currentTheme else { return }
        UserDefaults.standard.set(theme.rawValue, forKey: LauncherTheme.defaultsKey)
        applyTheme(theme)
    }

    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        if menuItem.action == #selector(toggleBGM) {
            return currentTheme.supportsMusic
        }
        if menuItem.action == #selector(selectThemeFromMenu(_:)) {
            menuItem.state = (menuItem.representedObject as? String) == currentTheme.rawValue ? .on : .off
            return true
        }
        #if SPARKLE_UPDATES
        if menuItem.action == #selector(checkForLauncherUpdates) {
            return launcherUpdater?.canCheckForUpdates == true
        }
        #endif
        return true
    }

    @objc private func minimizeWindow() {
        window.miniaturize(nil)
    }

    @objc private func closeWindow() {
        if windowShouldClose(window) {
            window.close()
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        NSApp.terminate(nil)
        return false
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        updateAnimationLoopState()
    }

    func applicationDidResignActive(_ notification: Notification) {
        updateAnimationLoopState()
    }

    func windowDidMiniaturize(_ notification: Notification) {
        updateAnimationLoopState()
    }

    func windowDidDeminiaturize(_ notification: Notification) {
        updateAnimationLoopState()
    }

    func windowDidChangeOcclusionState(_ notification: Notification) {
        updateAnimationLoopState()
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if let check = updateCheckProcess {
            check.terminate()
            updateCheckProcess = nil
        }
        guard process == nil else {
            append("\nClose UEFN or wait for the current operation to finish before quitting.\n", tone: .error)
            return .terminateCancel
        }
        animTimer?.invalidate()
        animTimer = nil
        chiptune.stop()
        return .terminateNow
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }

    private static let iso8601WithFractional: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return formatter
    }()

    private static let iso8601Standard: ISO8601DateFormatter = {
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime]
        return formatter
    }()

    private func signedInDisplayName() -> String? {
        let userFile = state.appendingPathComponent("Epic/user.json")
        guard let data = try? Data(contentsOf: userFile),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let rawName = json["displayName"] as? String else {
            return nil
        }
        let name = rawName.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return nil }
        let hasToken = [json["refresh_token"], json["access_token"]]
            .compactMap { ($0 as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) }
            .contains { !$0.isEmpty }
        guard hasToken else { return nil }
        if let refreshExpiry = json["refresh_expires_at"] as? String,
           let expiryDate = Self.iso8601WithFractional.date(from: refreshExpiry)
               ?? Self.iso8601Standard.date(from: refreshExpiry),
           expiryDate <= Date() {
            return nil
        }
        return name
    }

    private func refresh() {
        guard widgets != nil else { return }
        let ready = state.appendingPathComponent("Content/build.txt")
        let build = (try? String(contentsOf: ready, encoding: .utf8))?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let managed = state.appendingPathComponent("Content/Fortnite", isDirectory: true)
        let game = existing.map { URL(fileURLWithPath: $0, isDirectory: true) } ?? managed
        let pending = FileManager.default.fileExists(atPath: game.appendingPathComponent(".uefn-update-pending").path)
        let isApple = currentTheme == .apple
        if pending {
            widgets.install.title = "Resume Download"
        } else if existing != nil || build != nil {
            widgets.install.title = isApple ? "Update Fortnite + UEFN" : "Update UEFN"
        } else {
            widgets.install.title = isApple ? "Install Fortnite + UEFN" : "Install UEFN"
        }
        if let displayName = signedInDisplayName() {
            widgets.signIn.title = displayName
            widgets.signIn.toolTip = "Signed in to Epic as \(displayName). Click to sign in again or switch accounts."
        } else {
            widgets.signIn.title = isApple ? "Sign In to Epic" : "Sign In"
            widgets.signIn.toolTip = nil
        }
        widgets.signIn.invalidateIntrinsicContentSize()
        widgets.signIn.needsDisplay = true
        let idle = process == nil && updateCheckProcess == nil && !installingLauncherUpdate
        #if SPARKLE_UPDATES
        widgets.updateLauncher?.isEnabled = idle && launcherUpdater?.canCheckForUpdates == true
            && launcherUpdater?.sessionInProgress == false
        #endif
        widgets.signIn.isEnabled = idle
        widgets.install.isEnabled = idle
        widgets.launch.isEnabled = idle && !pending && (build != nil || existing != nil)
        widgets.choose.isEnabled = idle
        widgets.renderer.isEnabled = idle
        widgets.powerMode.isEnabled = idle
        widgets.repair.isEnabled = idle && existing == nil && FileManager.default.fileExists(atPath: managed.path)
        widgets.setActivity(!idle)
        widgets.updateProgress(downloadProgress.state)
        if let activeStatus, !idle {
            widgets.updateStatusText(activeStatus, .active)
        } else if installingLauncherUpdate {
            widgets.updateStatusText("Updating launcher…", .warning)
        } else if pending {
            widgets.updateStatusText("Download incomplete", .active)
        } else if let existing {
            widgets.updateStatusText("Folder: \((existing as NSString).lastPathComponent)", .ready)
        } else if let build {
            widgets.updateStatusText("Installed \(build)", .ready)
        } else {
            widgets.updateStatusText("Install Fortnite + UEFN or choose an existing folder.", .info)
        }
        syncBGMState()
    }

    private func logAttributes(for tone: LogTone) -> [NSAttributedString.Key: Any] {
        switch currentTheme {
        case .apple:
            return [
                .font: NSFont.monospacedSystemFont(ofSize: 11, weight: .regular),
                .foregroundColor: NSColor.labelColor,
            ]
        case .anime:
            let color: NSColor
            switch tone {
            case .error:   color = KeygenTheme.crimsonGlow
            case .warning: color = KeygenTheme.goldBright
            case .info:    color = KeygenTheme.cyan
            case .normal:  color = KeygenTheme.sageBright
            }
            return [
                .font: KeygenTheme.mono(10.5, weight: .regular),
                .foregroundColor: color,
            ]
        }
    }

    private func rebuildLog() {
        guard let text = widgets?.log.documentView as? NSTextView,
              let storage = text.textStorage else { return }
        storage.setAttributedString(NSAttributedString())
        if currentTheme == .anime {
            renderAnimeBanner(into: storage)
        }
        for entry in logEntries {
            storage.append(NSAttributedString(string: entry.text, attributes: logAttributes(for: entry.tone)))
        }
        text.scrollToEndOfDocument(nil)
    }

    private func append(_ message: String, tone: LogTone = .normal) {
        logEntries.append((message, tone))
        logCharCount += message.count
        if logCharCount > 36_000 {
            while logCharCount > 24_000, !logEntries.isEmpty {
                logCharCount -= logEntries.removeFirst().text.count
            }
        }
        guard let text = widgets?.log.documentView as? NSTextView else { return }
        let storage = text.textStorage
        storage?.append(NSAttributedString(string: message, attributes: logAttributes(for: tone)))
        if let storage, storage.length > 36_000 {
            storage.deleteCharacters(in: NSRange(location: 0, length: storage.length - 24_000))
        }
        text.scrollToEndOfDocument(nil)
    }

    /// Colors launcher output line by line so errors, progress, and success stand out in themed consoles.
    private func appendProcessOutput(_ message: String) {
        let parts = message.components(separatedBy: "\n")
        for (index, part) in parts.enumerated() {
            let chunk = index < parts.count - 1 ? part + "\n" : part
            guard !chunk.isEmpty else { continue }
            append(chunk, tone: logTone(for: part))
        }
    }

    private func logTone(for line: String) -> LogTone {
        let lower = line.lowercased()
        if ["error", "fail", "could not", "cannot", "mismatch", "traceback"].contains(where: lower.contains) {
            return .error
        }
        if ["warning", "launching", "update", "download", "battery saver"].contains(where: lower.contains) {
            return .warning
        }
        if ["ready", "installed", "verifying", "closed", "signed in"].contains(where: lower.contains) {
            return .info
        }
        return .normal
    }

    private func handleProcessOutputChunk(_ message: String) {
        outputLineBuffer.append(message)
        let normalized = outputLineBuffer.replacingOccurrences(of: "\r\n", with: "\n")
            .replacingOccurrences(of: "\r", with: "\n")
        var parts = normalized.components(separatedBy: "\n")
        outputLineBuffer = parts.popLast() ?? ""
        for line in parts {
            handleProcessLine(line)
        }
    }

    private func flushProcessOutputBuffer() {
        guard !outputLineBuffer.isEmpty else { return }
        let remaining = outputLineBuffer
        outputLineBuffer = ""
        handleProcessLine(remaining)
    }

    private func handleProcessLine(_ line: String) {
        if activeOperation == "launch" {
            if line.contains("Closing UEFN") || line.contains("Stopping Wine background processes") {
                activeStatus = "Closing UEFN…"
                widgets.updateStatusText("Closing UEFN…", .active)
            } else if line.contains("Launching UEFN with ") {
                activeStatus = "UEFN is running…"
                widgets.updateStatusText("UEFN is running…", .active)
            }
        } else if activeOperation == "install" || activeOperation == "repair" {
            if downloadProgress.consume(line: line) {
                widgets.updateProgress(downloadProgress.state)
            }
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
                    self?.appendProcessOutput(message)
                    self?.handleProcessOutputChunk(message)
                }
            }
        }
        task.terminationHandler = { [weak self] task in
            let result = task.terminationStatus
            DispatchQueue.main.async {
                guard let self else { return }
                let wasSignIn = self.activeOperation == "sign-in"
                let cancelled = self.signInCancelled
                self.signInCancelled = false
                if let sheet = self.signInSheet {
                    self.window.endSheet(sheet.window, returnCode: .cancel)
                }
                if wasSignIn, let previousData = self.pendingPreviousUserData {
                    self.pendingPreviousUserData = nil
                    let userFile = self.state.appendingPathComponent("Epic/user.json")
                    if cancelled || result != 0 || !FileManager.default.fileExists(atPath: userFile.path) {
                        try? previousData.write(to: userFile, options: .atomic)
                    }
                }
                self.flushProcessOutputBuffer()
                self.process = nil
                self.activeOperation = nil
                self.activeStatus = nil
                self.outputLineBuffer = ""
                self.downloadProgress.reset()
                self.refresh()
                if wasSignIn && cancelled {
                    self.append("Epic sign-in cancelled.\n", tone: .info)
                } else if result != 0 {
                    let detail: String
                    switch result {
                    case 143, 241:
                        detail = " (terminated by SIGTERM)"
                    case 3:
                        detail = " (UEFN fatal/abort exit; see launch log and CrashContext for details)"
                    default:
                        detail = ""
                    }
                    self.append("\nOperation ended with status \(result)\(detail).\n", tone: .error)
                }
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
            outputLineBuffer = ""
            if operation == "install" || operation == "repair" {
                downloadProgress.begin(operation: operation ?? "install")
            } else {
                downloadProgress.reset()
            }
            refresh()
            return true
        } catch {
            output.fileHandleForReading.readabilityHandler = nil
            append("Could not start launcher. \(error.localizedDescription)\n", tone: .error)
            return false
        }
    }

    @objc private func beginSignIn() {
        if let displayName = signedInDisplayName() {
            let alert = NSAlert()
            alert.messageText = "Signed in as \(displayName)"
            alert.informativeText = "You are already signed in to Epic Games. Would you like to sign in with a different account or sign out?"
            alert.addButton(withTitle: "Switch Account")
            alert.addButton(withTitle: "Sign Out")
            alert.addButton(withTitle: "Go Back")
            alert.beginSheetModal(for: window) { [weak self] response in
                guard let self else { return }
                let userFile = self.state.appendingPathComponent("Epic/user.json")
                switch response {
                case .alertFirstButtonReturn:
                    let previousData = try? Data(contentsOf: userFile)
                    try? FileManager.default.removeItem(at: userFile)
                    self.refresh()
                    DispatchQueue.main.async {
                        self.startSignInFlow(previousUserData: previousData)
                    }
                case .alertSecondButtonReturn:
                    try? FileManager.default.removeItem(at: userFile)
                    self.append("Signed out of Epic.\n", tone: .info)
                    self.refresh()
                default:
                    break
                }
            }
            return
        }
        let userFile = state.appendingPathComponent("Epic/user.json")
        if FileManager.default.fileExists(atPath: userFile.path) {
            try? FileManager.default.removeItem(at: userFile)
        }
        startSignInFlow(previousUserData: nil)
    }

    private func startSignInFlow(previousUserData: Data?) {
        pendingPreviousUserData = previousUserData
        signInCancelled = false
        let input = Pipe()
        guard run(["sign-in"], input: input) else {
            if let previousData = pendingPreviousUserData {
                pendingPreviousUserData = nil
                let userFile = state.appendingPathComponent("Epic/user.json")
                try? previousData.write(to: userFile, options: .atomic)
                refresh()
            }
            return
        }
        let sheet = NSAlert()
        sheet.messageText = "Sign in to Epic"
        sheet.informativeText = "After signing in, paste the authorization code or JSON response."
        sheet.addButton(withTitle: "Continue")
        sheet.addButton(withTitle: "Cancel")
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24))
        field.placeholderString = "Authorization code"
        sheet.accessoryView = field
        sheet.window.initialFirstResponder = field
        signInSheet = sheet
        sheet.beginSheetModal(for: window) { [weak self] response in
            defer {
                try? input.fileHandleForWriting.close()
                self?.signInSheet = nil
            }
            guard response == .alertFirstButtonReturn else {
                self?.signInCancelled = true
                return
            }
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

    private func startEditorLaunch() {
        run(["launch", "--renderer", selectedRenderer, "--power-mode", selectedPowerMode] + (existing.map { [$0] } ?? []))
    }

    private func formatBuildLabel(_ version: String?) -> String {
        guard let version, !version.isEmpty else { return "Unknown" }
        return version
            .replacingOccurrences(of: "++Fortnite+Release-", with: "v")
            .replacingOccurrences(of: "-Windows", with: "")
    }

    @objc private func launchEditor() {
        guard process == nil, updateCheckProcess == nil, !installingLauncherUpdate,
              let resources = Bundle.main.resourceURL else { return }
        let task = Process()
        let output = Pipe()
        task.executableURL = resources.appendingPathComponent("Tool/uefn-tool")
        task.arguments = ["check-update"] + (existing.map { [$0] } ?? [])
        task.standardOutput = output
        task.standardError = FileHandle.nullDevice
        task.standardInput = FileHandle.nullDevice
        do {
            try task.run()
        } catch {
            startEditorLaunch()
            return
        }
        updateCheckProcess = task
        activeStatus = "Checking for Fortnite + UEFN updates…"
        refresh()

        let timeout = DispatchWorkItem { [weak self, weak task] in
            guard let self, let task, self.updateCheckProcess === task, task.isRunning else { return }
            task.terminate()
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: timeout)

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let data = output.fileHandleForReading.readDataToEndOfFile()
            task.waitUntilExit()
            DispatchQueue.main.async {
                timeout.cancel()
                guard let self, self.updateCheckProcess === task else { return }
                self.updateCheckProcess = nil
                self.activeStatus = nil
                self.refresh()
                guard task.terminationStatus == 0,
                      let payload = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let updateAvailable = payload["update_available"] as? Bool else {
                    self.append("Could not check for Fortnite + UEFN updates; launching installed build.\n", tone: .warning)
                    self.startEditorLaunch()
                    return
                }
                guard updateAvailable else {
                    self.startEditorLaunch()
                    return
                }
                let installed = payload["installed"] as? [String: String]
                let latest = payload["latest"] as? [String: String]
                let currentLabel = self.formatBuildLabel(installed?["Fortnite_Studio"] ?? installed?["Fortnite"])
                let latestLabel = self.formatBuildLabel(latest?["Fortnite_Studio"] ?? latest?["Fortnite"])
                let alert = NSAlert()
                alert.messageText = "An update for Fortnite + UEFN is available"
                alert.informativeText = "Installed: \(currentLabel)\nAvailable: \(latestLabel)\n\nDo you want to update now or continue launching UEFN?"
                alert.addButton(withTitle: "Update Now")
                alert.addButton(withTitle: "Launch Anyway")
                alert.addButton(withTitle: "Cancel")
                alert.beginSheetModal(for: self.window) { [weak self] response in
                    guard let self else { return }
                    switch response {
                    case .alertFirstButtonReturn:
                        self.installContent()
                    case .alertSecondButtonReturn:
                        self.startEditorLaunch()
                    default:
                        break
                    }
                }
            }
        }
    }

    @objc private func changeRenderer(_ sender: NSPopUpButton) {
        if let value = sender.selectedItem?.representedObject as? String {
            selectedRendererValue = value
            UserDefaults.standard.set(value, forKey: "EditorRenderer")
        }
    }

    @objc private func changePowerMode(_ sender: NSPopUpButton) {
        if let value = sender.selectedItem?.representedObject as? String {
            selectedPowerModeValue = value
            UserDefaults.standard.set(value, forKey: "EditorPowerMode")
        }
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
                self.append("The selected folder does not contain the Windows UEFN editor.\n", tone: .error)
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
            append("Could not open data folder. \(error.localizedDescription)\n", tone: .error)
        }
    }
}

#if SPARKLE_UPDATES
extension DistributionController: SPUUpdaterDelegate {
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
            append("Could not start launcher updates. \(error.localizedDescription)\n", tone: .error)
        }
    }

    @objc private func checkForLauncherUpdates() {
        launcherUpdater?.checkForUpdates()
    }

    @objc private func installLauncherUpdate() {
        guard widgets.updateLauncher?.isEnabled == true, let launcherUpdater else { return }
        launcherUpdateDriver.installOnCheck = true
        installingLauncherUpdate = true
        append("\nChecking for a launcher update…\n", tone: .warning)
        refresh()
        launcherUpdater.checkForUpdates()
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
        append("\nLauncher update ready. Close UEFN or wait for the current operation to finish.\n", tone: .warning)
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
