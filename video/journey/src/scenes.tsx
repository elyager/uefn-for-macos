import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, Easing } from "remotion";
import { C, MONO, FONT } from "./theme";
import { clamp, CountUp, LedChart, Panel, Pilot, Title, Type, useAppear } from "./components";

export type SceneProps = { L: number[]; dur: number; gf: number };

const Content: React.FC<{ children: React.ReactNode; style?: React.CSSProperties }> = ({ children, style }) => (
  <div
    style={{
      position: "absolute",
      top: 150,
      bottom: 200,
      left: 110,
      right: 110,
      display: "flex",
      flexDirection: "column",
      ...style,
    }}
  >
    {children}
  </div>
);

const Kick: React.FC<{ children: React.ReactNode; color?: string; delay?: number }> = ({
  children,
  color = C.cyan,
  delay = 0,
}) => {
  const p = useAppear(delay);
  return (
    <div
      style={{
        fontFamily: MONO,
        fontWeight: 800,
        fontSize: 24,
        letterSpacing: 6,
        color,
        opacity: p,
        marginBottom: 18,
      }}
    >
      {children}
    </div>
  );
};

const Stamp: React.FC<{ text: string; color: string; at: number; rotate?: number; style?: React.CSSProperties }> = ({
  text,
  color,
  at,
  rotate = -8,
  style,
}) => {
  const frame = useCurrentFrame();
  const p = interpolate(frame, [at, at + 6], [0, 1], { ...clamp, easing: Easing.out(Easing.back(2)) });
  if (frame < at) return null;
  return (
    <div
      style={{
        fontFamily: MONO,
        fontWeight: 900,
        fontSize: 30,
        letterSpacing: 3,
        color,
        border: `4px solid ${color}`,
        padding: "4px 14px",
        transform: `rotate(${rotate}deg) scale(${2 - p})`,
        opacity: p,
        textShadow: `0 0 12px ${color}88`,
        boxShadow: `0 0 18px ${color}55, inset 0 0 12px ${color}33`,
        background: "rgba(0,0,0,0.35)",
        whiteSpace: "nowrap",
        ...style,
      }}
    >
      {text}
    </div>
  );
};

const Row: React.FC<{ ok: boolean | null; text: string; at: number; size?: number }> = ({ ok, text, at, size = 30 }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame, [at, at + 8], [0, 1], clamp);
  const icon = ok === null ? "◆" : ok ? "✔" : "✖";
  const col = ok === null ? C.goldBright : ok ? C.sageBright : C.crimsonGlow;
  return (
    <div
      style={{
        fontFamily: MONO,
        fontSize: size,
        fontWeight: 700,
        color: C.text,
        opacity: o,
        transform: `translateX(${(1 - o) * 20}px)`,
        margin: "12px 0",
        display: "flex",
        gap: 18,
      }}
    >
      <span style={{ color: col, width: 34 }}>{icon}</span>
      <span>{text}</span>
    </div>
  );
};

// ───────────────────────── HOOK
export const Hook: React.FC<SceneProps> = ({ L, gf }) => {
  const frame = useCurrentFrame();
  return (
    <>
      <Pilot frame={gf} height={960} x={1160} y={118} opacity={interpolate(frame, [0, 20], [0, 1], clamp)} />
      <Content style={{ right: 760, justifyContent: "center" }}>
        <Kick delay={4}>► MISSION BRIEFING</Kick>
        <Title size={44} delay={L[0]} color={C.goldBright}>
          SEPTEMBER 2026
        </Title>
        <div style={{ height: 26 }} />
        <div
          style={{
            fontFamily: MONO,
            fontWeight: 900,
            fontSize: 92,
            lineHeight: 1.05,
            color: C.text,
            textShadow: `4px 4px 0 #000, 0 0 30px ${C.crimsonGlow}55`,
            minHeight: 300,
          }}
        >
          <Type text={"CAN UEFN RUN\nON A MAC?"} start={L[1]} cps={16} style={{ whiteSpace: "pre-line" }} />
        </div>
        <div style={{ display: "flex", gap: 16, marginTop: 30, flexWrap: "wrap" }}>
          {["WINDOWS x64 ONLY", "DIRECTX 12", "APPLE SILICON"].map((t, i) => (
            <Stamp key={t} text={t} color={[C.crimsonGlow, C.cyan, C.sageBright][i]} at={L[1] + 40 + i * 14} rotate={0} />
          ))}
        </div>
      </Content>
    </>
  );
};

// ───────────────────────── START
export const Start: React.FC<SceneProps> = ({ L }) => (
  <Content style={{ flexDirection: "row", gap: 70, alignItems: "center", justifyContent: "center" }}>
    <Panel title="ROUTE 0 // ROSETTA 2 + D3DMETAL" border={C.sage} delay={L[0] - 4} style={{ width: 760, padding: 40 }}>
      <Row ok text="Epic sign-in" at={L[0] + 4} />
      <Row ok text="Project opens" at={L[0] + 10} />
      <Row ok text="Verse compiles" at={L[0] + 16} />
      <Row ok text="PS5 playtest session" at={L[0] + 22} />
      <div style={{ marginTop: 26 }}>
        <Stamp text="IT WORKS... UNDER EMULATION" color={C.sageBright} at={L[0] + 30} rotate={-3} />
      </div>
    </Panel>
    <Panel title="NEW RULES" border={C.crimson} delay={L[1] - 4} style={{ width: 760, padding: 40 }}>
      <Row ok={null} text="Native ARM64" at={L[1] + 6} size={38} />
      <Row ok={false} text="No Rosetta" at={L[1] + 30} size={38} />
      <Row ok={false} text="No CrossOver" at={L[1] + 50} size={38} />
      <Row ok={null} text="DirectX 12 only" at={L[1] + 72} size={38} />
    </Panel>
  </Content>
);

// ───────────────────────── PATHS
const routes = [
  { name: "VKD3D → MOLTENVK", sub: "Vulkan translation", y: 0, verdict: "✖ NO SM 6.6", color: C.crimsonGlow },
  { name: "MADEIRA", sub: "D3D12 → Metal direct", y: 1, verdict: "◆ SLOW BUT ALIVE", color: C.goldBright },
  { name: "FEX ARM64EC", sub: "x64 JIT inside ARM64 Wine", y: 2, verdict: "✔ KEEP", color: C.sageBright },
];
export const Paths: React.FC<SceneProps> = ({ L }) => {
  const frame = useCurrentFrame();
  const sx = 520;
  const nodeX = 820;
  const rowY = (i: number) => 90 + i * 215;
  const startY = rowY(1) + 50;
  const appearAt = [L[1] - 6, L[2] - 6, L[2] + 50];
  const verdictAt = [L[1] + 30, L[2] + 40, L[2] + 85];
  return (
    <Content>
      <Kick delay={L[0]}>► ROUTE MAP // EXPLORED PATHS</Kick>
      <svg width={1700} height={760} style={{ position: "absolute", top: 50, left: 0 }}>
        {routes.map((r, i) => {
          const p = interpolate(frame, [appearAt[i], appearAt[i] + 14], [0, 1], clamp);
          const y = rowY(i) + 50;
          const path = `M ${sx} ${startY} C ${sx + 160} ${startY}, ${nodeX - 160} ${y}, ${nodeX} ${y}`;
          return (
            <path
              key={i}
              d={path}
              stroke={r.color}
              strokeWidth={4}
              fill="none"
              strokeDasharray="600"
              strokeDashoffset={600 * (1 - p)}
              style={{ filter: `drop-shadow(0 0 6px ${r.color})` }}
            />
          );
        })}
      </svg>
      <div style={{ position: "absolute", top: 50 + startY - 70, left: 40 }}>
        <Panel border={C.cyan} delay={L[0]} style={{ width: 470, padding: "24px 28px" }}>
          <div style={{ fontFamily: MONO, fontSize: 34, fontWeight: 900, color: C.text }}>UEFN.exe</div>
          <div style={{ fontFamily: MONO, fontSize: 20, color: C.muted, marginTop: 6 }}>Windows x64 • D3D12 • SM6</div>
        </Panel>
      </div>
      {routes.map((r, i) => {
        const o = interpolate(frame, [appearAt[i] + 8, appearAt[i] + 18], [0, 1], clamp);
        return (
          <div
            key={i}
            style={{ position: "absolute", top: 50 + rowY(i), left: nodeX, display: "flex", alignItems: "center", gap: 30, opacity: o }}
          >
            <div
              style={{
                width: 500,
                padding: "18px 24px",
                background: C.bgConsole,
                border: `2px solid ${r.color}aa`,
              }}
            >
              <div style={{ fontFamily: MONO, fontSize: 32, fontWeight: 900, color: C.text }}>{r.name}</div>
              <div style={{ fontFamily: MONO, fontSize: 20, color: C.muted, marginTop: 4 }}>{r.sub}</div>
            </div>
            <Stamp text={r.verdict} color={r.color} at={verdictAt[i]} rotate={-4} />
          </div>
        );
      })}
    </Content>
  );
};

// ───────────────────────── WALL
const logLines: { t: string; c: string; at: (L: number[]) => number }[] = [
  { t: "> sep 13  run 11/11 .... VALKYRIE LOGIN STALL", c: C.crimsonGlow, at: (L) => L[0] },
  { t: "> oct 02  madeira ...... WHITE WINDOW", c: C.text, at: (L) => L[0] + 18 },
  { t: "> oct 03  madeira ...... BLACK WINDOW", c: C.text, at: (L) => L[0] + 34 },
  { t: "> oct 04  fex callback rbp fix ... applied", c: C.cyan, at: (L) => L[1] + 8 },
  { t: "> oct 04  MAP ON SCREEN  ✔", c: C.sageBright, at: (L) => L[1] + 50 },
];
export const Wall: React.FC<SceneProps> = ({ L }) => {
  const stats = [
    { big: "11 MIN", small: "engine init (666 s)", at: L[2] + 12 },
    { big: "43 GiB", small: "peak memory", at: L[2] + 40 },
    { big: "5,234", small: "RHI graphics errors", at: L[2] + 60 },
    { big: "MINUTES", small: "per click — UI unusable", at: L[2] + 80 },
  ];
  return (
    <Content style={{ flexDirection: "row", gap: 60 }}>
      <Panel title="UEFN.log // tail -f" border={C.gold} delay={0} style={{ width: 860, height: 560, padding: 36 }}>
        {logLines.map((l, i) => (
          <div key={i} style={{ fontFamily: MONO, fontSize: 27, fontWeight: 700, color: l.c, margin: "18px 0", minHeight: 36 }}>
            <Type text={l.t} start={l.at(L)} cps={60} cursor={false} />
          </div>
        ))}
      </Panel>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 26, flex: 1, alignContent: "center" }}>
        {stats.map((s, i) => (
          <Panel key={i} border={C.crimson} delay={s.at} style={{ padding: "26px 22px", height: 210 }}>
            <div
              style={{
                fontFamily: MONO,
                fontSize: 62,
                fontWeight: 900,
                color: C.crimsonGlow,
                textShadow: `3px 3px 0 #000, 0 0 20px ${C.crimson}66`,
              }}
            >
              {s.big}
            </div>
            <div style={{ fontFamily: MONO, fontSize: 22, color: C.muted, marginTop: 10 }}>{s.small}</div>
          </Panel>
        ))}
      </div>
    </Content>
  );
};

// ───────────────────────── FIXES
const patches = [
  { k: "BC1/BC7 MIPS", d: "4×4 block footprints + copy clamp", at: 1, color: C.cyan },
  { k: "LORE QUIC // WINSOCK", d: "ECN + V6ONLY stubs → upload in 5.09 s", at: 2, color: C.goldBright },
  { k: "NOV 9 // FIRST SAVED EDIT", d: "Spawn Pad duplicated → 24,611-byte actor on disk", at: 3, color: C.sageBright },
];
export const Fixes: React.FC<SceneProps> = ({ L }) => (
  <Content style={{ flexDirection: "row", gap: 70, alignItems: "center" }}>
    <div style={{ width: 760 }}>
      <Kick delay={L[0]} color={C.goldBright}>
        ► BUG HUNT
      </Kick>
      {patches.map((p, i) => (
        <Panel key={i} border={p.color} delay={L[p.at] - 2} style={{ marginBottom: 30, padding: "22px 28px" }}>
          <div style={{ fontFamily: MONO, fontSize: 30, fontWeight: 900, color: p.color }}>✔ {p.k}</div>
          <div style={{ fontFamily: MONO, fontSize: 21, color: C.muted, marginTop: 8 }}>{p.d}</div>
        </Panel>
      ))}
    </div>
    <div>
      <LedChart
        title="RHI GRAPHICS ERRORS"
        max={5234}
        delay={L[1] + 4}
        stagger={26}
        width={880}
        labelWidth={230}
        segments={24}
        barHeight={70}
        bars={[
          { label: "BEFORE", sub: "Oct 22", value: 5234, display: "5,234", color: C.crimsonGlow },
          { label: "AFTER", sub: "Nov 8", value: 0, display: "0", color: C.sageBright },
        ]}
      />
    </div>
  </Content>
);

// ───────────────────────── PIVOT
export const Pivot: React.FC<SceneProps> = ({ L }) => {
  const tiles = [
    { k: "PROJECT OPEN", from: "95 s", to: "17 s", at: L[2] + 4 },
    { k: "VIEWPORT", from: "frozen", to: "56 FPS", at: L[2] + 40 },
    { k: "MEMORY", from: "43 GiB", to: "14 GiB", at: L[2] + 60 },
    { k: "RHI ERRORS", from: "5,234", to: "0", at: L[2] + 76 },
  ];
  return (
    <Content style={{ flexDirection: "row", gap: 60 }}>
      <div style={{ width: 1050 }}>
        <Kick delay={L[0]} color={C.sageBright}>
          ► METALSHARP WINE + MULLION  //  D3D12 → METAL
        </Kick>
        <div style={{ height: 20 }} />
        <LedChart
          title="ENGINE INIT  (seconds, lower is better)"
          max={1016}
          delay={L[1] - 10}
          stagger={18}
          width={1050}
          labelWidth={280}
          segments={34}
          barHeight={52}
          bars={[
            { label: "SEP 14", sub: "VKD3D + MoltenVK", value: 820, display: "820 s", color: C.crimsonGlow },
            { label: "OCT 4", sub: "Madeira", value: 666, display: "666 s", color: C.crimsonGlow },
            { label: "NOV 9", sub: "Madeira", value: 1016, display: "1,016 s", color: C.crimsonGlow },
            { label: "DEC 2", sub: "MetalSharp + Mullion", value: 65, display: "65 s", color: C.sageBright },
          ]}
        />
      </div>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 20, justifyContent: "center" }}>
        {tiles.map((t, i) => (
          <Panel key={i} border={C.sage} delay={t.at} style={{ padding: "16px 22px" }}>
            <div style={{ fontFamily: MONO, fontSize: 18, color: C.goldBright, letterSpacing: 2 }}>{t.k}</div>
            <div style={{ fontFamily: MONO, fontSize: 38, fontWeight: 900, color: C.text, marginTop: 4 }}>
              <span style={{ color: C.muted, textDecoration: "line-through", fontSize: 28 }}>{t.from}</span>
              <span style={{ color: C.gold }}> → </span>
              <span style={{ color: C.sageBright }}>{t.to}</span>
            </div>
          </Panel>
        ))}
      </div>
    </Content>
  );
};

// ───────────────────────── BENCH
export const Bench: React.FC<SceneProps> = ({ L }) => {
  const chips = ["FSEVENTS WATCHER", "16K PAGES", "FEX PROFILES", "CEF GPU OFF", "0 ORPHANS"];
  const frame = useCurrentFrame();
  return (
    <Content style={{ flexDirection: "row", gap: 50 }}>
      <div style={{ width: 520, display: "flex", flexDirection: "column", justifyContent: "center" }}>
        <Kick delay={0}>► BENCHMARK HARNESS</Kick>
        <Panel border={C.cyan} delay={L[0] + 4} style={{ padding: "26px 28px" }}>
          <div style={{ fontFamily: MONO, fontSize: 92, fontWeight: 900, color: C.cyan, textShadow: "3px 3px 0 #000" }}>
            <CountUp from={0} to={13} start={L[0] + 6} duration={40} />
          </div>
          <div style={{ fontFamily: MONO, fontSize: 22, color: C.muted }}>benchmark sessions in one day</div>
          <div style={{ fontFamily: MONO, fontSize: 18, color: C.muted, marginTop: 8 }}>
            scripts/benchmark.py • 1,050 lines
          </div>
        </Panel>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 12, marginTop: 30 }}>
          {chips.map((c, i) => {
            const at = L[1] + i * 18;
            const o = interpolate(frame, [at, at + 8], [0, 1], clamp);
            return (
              <div
                key={c}
                style={{
                  fontFamily: MONO,
                  fontWeight: 800,
                  fontSize: 21,
                  color: C.bgDeep,
                  background: [C.cyan, C.sageBright, C.goldBright, C.crimsonGlow, C.sage][i],
                  padding: "8px 14px",
                  opacity: o,
                  transform: `scale(${0.8 + 0.2 * o})`,
                }}
              >
                {c}
              </div>
            );
          })}
        </div>
      </div>
      <div style={{ flex: 1, display: "flex", flexDirection: "column", gap: 50, justifyContent: "center" }}>
        <LedChart
          title="LAUNCH → EDITOR READY  (s)"
          max={95}
          delay={L[2] - 6}
          stagger={20}
          width={1150}
          labelWidth={300}
          segments={30}
          barHeight={54}
          bars={[
            { label: "DEC 8 AM", sub: "default, cold", value: 94.4, display: "94 s", color: C.crimsonGlow },
            { label: "DEC 8 PM", sub: "FSEvents + tuned, warm", value: 54.3, display: "54 s", color: C.sageBright },
          ]}
        />
        <LedChart
          title="WINESERVER CPU  (% of a core)"
          max={24}
          delay={L[3] - 6}
          stagger={20}
          width={1150}
          labelWidth={300}
          segments={30}
          barHeight={54}
          bars={[
            { label: "POLLING", sub: "500 ms dir scan", value: 23.5, display: "24 %", color: C.crimsonGlow },
            { label: "FSEVENTS", sub: "native macOS events", value: 5.5, display: "5 %", color: C.sageBright },
          ]}
        />
      </div>
    </Content>
  );
};

// ───────────────────────── POLISH
const polishItems = [
  ["SUBMENU FOCUS", "winemac.drv"],
  ["TOOLTIP CLIPPING", "CAShapeLayer mask"],
  ["CLEAN SHUTDOWN", "monitor + wineserver -k9"],
  ["CEF GPU OFF", "Engine.ini migration"],
  ["VP8 STREAMING", "no HW-encoder warning"],
  ["40% VIEWPORT", "UI tick p95 22.9 → 17.2 ms"],
];
export const Polish: React.FC<SceneProps> = ({ L }) => (
  <Content style={{ justifyContent: "center" }}>
    <Kick delay={0} color={C.goldBright}>
      ► PATCH NOTES // v0.1.11 → v0.1.14
    </Kick>
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 26, marginTop: 10 }}>
      {polishItems.map(([k, d], i) => (
        <Panel key={k} border={[C.cyan, C.sage, C.gold][i % 3]} delay={L[0] + i * 9} style={{ padding: "26px 26px", height: 170 }}>
          <div style={{ fontFamily: MONO, fontSize: 30, fontWeight: 900, color: C.text }}>
            <span style={{ color: C.sageBright }}>✔ </span>
            {k}
          </div>
          <div style={{ fontFamily: MONO, fontSize: 21, color: C.muted, marginTop: 12 }}>{d}</div>
        </Panel>
      ))}
    </div>
  </Content>
);

// ───────────────────────── STACK
const layers = [
  { k: "APPLE SILICON + macOS", d: "M-series GPU • Metal • 16 GB", c: C.text, line: 0 },
  { k: "WINE  //  native ARM64", d: "MetalSharp Wine • FSEvents • Winsock fix", c: C.sageBright, line: 1 },
  { k: "FEX  //  ARM64EC JIT", d: "x64 → ARM64 inside the Wine process • no Rosetta", c: C.cyan, line: 2 },
  { k: "MULLION  //  D3D12 → METAL", d: "DXMT fork • SM6 • persistent shader cache", c: C.goldBright, line: 3 },
  { k: "UEFN.exe", d: "the unmodified Windows x64 editor", c: C.crimsonGlow, line: 2 },
];
export const Stack: React.FC<SceneProps> = ({ L, gf }) => {
  const frame = useCurrentFrame();
  const W = 1040;
  const H = 108;
  return (
    <>
      <Pilot frame={gf} height={760} x={1330} y={190} opacity={0.55} tag="[ STACK // v0.1.14 ]" />
      <Content style={{ flexDirection: "row", gap: 40 }}>
        <div style={{ position: "relative", width: W, height: 760 }}>
          {layers.map((l, i) => {
            const at = l.line === 2 && i === 4 ? L[2] + 30 : L[l.line] - 4;
            const p = interpolate(frame, [at, at + 12], [0, 1], { ...clamp, easing: Easing.out(Easing.back(1.4)) });
            const y = 760 - (i + 1) * (H + 18);
            return (
              <div
                key={i}
                style={{
                  position: "absolute",
                  left: 0,
                  top: y - (1 - p) * 120,
                  width: W,
                  height: H,
                  opacity: p,
                  background: C.bgConsole,
                  border: `2px solid ${l.c}`,
                  boxShadow: `0 0 22px ${l.c}33, inset 0 0 30px ${l.c}14`,
                  display: "flex",
                  alignItems: "center",
                  padding: "0 30px",
                  gap: 26,
                }}
              >
                <div style={{ width: 14, height: 60, background: l.c }} />
                <div>
                  <div style={{ fontFamily: MONO, fontSize: 34, fontWeight: 900, color: l.c }}>{l.k}</div>
                  <div style={{ fontFamily: MONO, fontSize: 20, color: C.muted, marginTop: 4 }}>{l.d}</div>
                </div>
              </div>
            );
          })}
        </div>
        {(() => {
          const at = L[4] - 4;
          const p = interpolate(frame, [at, at + 12], [0, 1], clamp);
          return (
            <div
              style={{
                width: 190,
                height: 5 * (H + 18) - 18,
                marginTop: 760 - 5 * (H + 18),
                opacity: p,
                transform: `translateX(${(1 - p) * 60}px)`,
                background: `linear-gradient(180deg, ${C.crimsonDark}cc, ${C.bgConsole})`,
                border: `2px solid ${C.goldBright}`,
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                justifyContent: "center",
                gap: 14,
                fontFamily: MONO,
                textAlign: "center",
              }}
            >
              <div style={{ fontSize: 28, fontWeight: 900, color: C.goldBright, writingMode: "vertical-rl", letterSpacing: 6 }}>
                LAUNCHER
              </div>
              <div style={{ fontSize: 16, color: C.text, lineHeight: 1.5 }}>
                profiles
                <br />
                defaults
                <br />
                updates
              </div>
            </div>
          );
        })()}
      </Content>
    </>
  );
};

// ───────────────────────── OUTRO
export const Outro: React.FC<SceneProps> = ({ L, gf, dur }) => {
  const frame = useCurrentFrame();
  const chips = ["NOTARIZED DMG • 13 MB", "AUTO-UPDATES", "YOUR EPIC ACCOUNT", "16 GB MACBOOK AIR"];
  const big = interpolate(frame, [L[1], L[1] + 40], [666, 43], { ...clamp, easing: Easing.out(Easing.cubic) });
  const gameOn = interpolate(frame, [L[2] - 2, L[2] + 8], [0, 1], { ...clamp, easing: Easing.out(Easing.back(2)) });
  const fadeOut = interpolate(frame, [dur - 30, dur], [1, 0], clamp);
  return (
    <AbsoluteFill style={{ opacity: fadeOut }}>
      <Pilot frame={gf} height={960} x={1180} y={118} />
      <Content style={{ right: 760 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 14 }}>
          {chips.map((c, i) => (
            <Stamp key={c} text={c} color={[C.sageBright, C.cyan, C.goldBright, C.crimsonGlow][i]} at={L[0] + i * 22} rotate={0} />
          ))}
        </div>
        <div style={{ marginTop: 50, fontFamily: MONO, fontSize: 26, color: C.goldBright, letterSpacing: 4, opacity: interpolate(frame, [L[1], L[1] + 8], [0, 1], clamp) }}>
          ENGINE INIT
        </div>
        <div
          style={{
            fontFamily: MONO,
            fontWeight: 900,
            fontSize: 150,
            color: big < 100 ? C.sageBright : C.crimsonGlow,
            textShadow: "5px 5px 0 #000",
            opacity: interpolate(frame, [L[1], L[1] + 8], [0, 1], clamp),
          }}
        >
          {Math.round(big)} s
        </div>
        <div
          style={{
            marginTop: 20,
            fontFamily: MONO,
            fontWeight: 900,
            fontSize: 120,
            color: C.goldBright,
            opacity: gameOn,
            transform: `scale(${0.6 + 0.4 * gameOn})`,
            transformOrigin: "left center",
            textShadow: `5px 5px 0 #000, 0 0 40px ${C.crimsonGlow}aa`,
          }}
        >
          GAME ON.
        </div>
        <div style={{ fontFamily: MONO, fontSize: 22, color: C.cyan, marginTop: 10, opacity: gameOn, letterSpacing: 3 }}>
          UEFN FOR APPLE SILICON • v0.1.14
        </div>
        <div style={{ fontFamily: MONO, fontSize: 18, color: C.muted, marginTop: 34, opacity: gameOn }}>
          engine init: 666 s (Oct 4, Madeira) → 43 s (Dec 8, warm) • Apple M3 • 16 GB
        </div>
      </Content>
    </AbsoluteFill>
  );
};
