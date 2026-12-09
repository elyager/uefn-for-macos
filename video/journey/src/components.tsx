import React from "react";
import {
  AbsoluteFill,
  Img,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
  Easing,
} from "remotion";
import { C, FONT, MONO, BEAT_FRAMES } from "./theme";

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;

export const useAppear = (delay = 0, damping = 200) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({ frame: frame - delay, fps, config: { damping } });
};

/** 0..1 pulse on every kick (quarter note @136 BPM), like the launcher's visor glow. */
export const useBeat = (globalFrame: number) => {
  const p = (globalFrame % BEAT_FRAMES) / BEAT_FRAMES;
  return Math.exp(-p * 6);
};

// deterministic pseudo-random
const rand = (seed: number) => {
  const x = Math.sin(seed * 12.9898) * 43758.5453;
  return x - Math.floor(x);
};
const STARS = Array.from({ length: 140 }, (_, i) => {
  const depth = rand(i + 1.7);
  const palette = [C.text, C.cyan, C.sageBright, C.goldBright];
  return {
    x: rand(i + 0.3),
    y: rand(i + 9.1),
    speed: 0.0007 + depth * 0.0022,
    size: depth > 0.7 ? 4 : 2.5,
    color: palette[i % 4],
    alpha: 0.32 + depth * 0.55,
  };
});

/** Cracktro backdrop: navy gradient, sage grid, parallax pixel starfield, copper bars. */
export const Backdrop: React.FC<{ frame: number }> = ({ frame }) => {
  const phase = (frame / 30) * 3.1;
  return (
    <AbsoluteFill style={{ background: `linear-gradient(115deg, ${C.bgDeep}, ${C.bgMid} 50%, ${C.bgDeep})` }}>
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${C.sage}14 1px, transparent 1px), linear-gradient(90deg, ${C.sage}14 1px, transparent 1px)`,
          backgroundSize: "56px 56px",
        }}
      />
      {STARS.map((s, i) => {
        let x = (s.x - s.speed * frame * 2) % 1;
        if (x < 0) x += 1;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: x * 1920,
              top: s.y * 1080,
              width: s.size,
              height: s.size,
              background: s.color,
              opacity: s.alpha,
            }}
          />
        );
      })}
      {/* copper bars at the top */}
      <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 110, overflow: "hidden" }}>
        {[C.sage, C.cyan, C.gold, C.crimson].map((c, i) => {
          const off = Math.sin(phase * 0.9 + i * 1.15) * 28;
          return (
            <div
              key={i}
              style={{
                position: "absolute",
                left: 0,
                right: 0,
                top: 50 + off - 10,
                height: 20,
                background: `linear-gradient(180deg, transparent, ${c}44, transparent)`,
              }}
            />
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

/** Header strip like the launcher: logo + version + chapter. */
export const Header: React.FC<{ chapter: string; frame: number }> = ({ chapter, frame }) => {
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: 0, height: 110 }}>
      <div
        style={{
          position: "absolute",
          left: 60,
          top: 30,
          fontFamily: MONO,
          fontWeight: 900,
          fontSize: 34,
          letterSpacing: 4,
          color: C.goldBright,
          textShadow: `0 0 18px ${C.crimsonGlow}88, 2px 2px 0 #000`,
        }}
      >
        METALSHARP // UEFN
      </div>
      <div
        style={{
          position: "absolute",
          left: 62,
          top: 74,
          fontFamily: MONO,
          fontWeight: 700,
          fontSize: 18,
          letterSpacing: 3,
          color: C.cyan,
        }}
      >
        APPLE SILICON • THE JOURNEY
      </div>
      <div
        style={{
          position: "absolute",
          right: 60,
          top: 38,
          fontFamily: MONO,
          fontWeight: 800,
          fontSize: 22,
          letterSpacing: 3,
          color: C.goldBright,
          padding: "8px 16px",
          border: `1px solid ${C.goldDark}`,
          background: C.bgConsole,
        }}
      >
        {chapter}
      </div>
      <div style={{ position: "absolute", left: 4, right: 4, top: 108, height: 2, background: `${C.gold}d9` }} />
      <div style={{ position: "absolute", left: 4, width: "44%", top: 111, height: 4, background: C.crimson }} />
    </div>
  );
};

const MARQUEE =
  "   *** METALSHARP // UEFN FOR APPLE SILICON ***   ARM64 WINE :: FEX ARM64EC :: MULLION D3D12 -> METAL :: FSEVENTS :: 16K PAGES :: GREETZ TO ALL APPLE SILICON CREATORS ***   ";

/** Bottom sine-wave pixel scroller (classic cracktro marquee). */
export const Marquee: React.FC<{ frame: number }> = ({ frame }) => {
  const phase = (frame / 30) * 3.1;
  const scrollX = (frame / 30) * 170;
  const step = 19;
  const chars = Array.from(MARQUEE);
  const total = chars.length * step;
  const base = scrollX % total;
  const colors = [C.sageBright, C.cyan, C.goldBright, C.crimsonGlow];
  const items: React.ReactNode[] = [];
  for (let pass = 0; pass < 2; pass++) {
    const startX = -base + pass * total;
    chars.forEach((ch, i) => {
      const x = startX + i * step;
      if (x < -30 || x > 1950) return;
      const y = Math.sin(x * 0.016 + phase * 1.8) * 7;
      const ci = Math.floor(Math.abs(x * 0.006 + phase * 0.6)) % 4;
      items.push(
        <span
          key={`${pass}-${i}`}
          style={{
            position: "absolute",
            left: x,
            top: 14 + y,
            color: colors[ci],
            textShadow: "2px 2px 0 #000",
          }}
        >
          {ch}
        </span>,
      );
    });
  }
  return (
    <div
      style={{
        position: "absolute",
        left: 4,
        right: 4,
        bottom: 4,
        height: 58,
        background: C.bgConsole,
        borderTop: `2px solid ${C.goldDark}`,
        overflow: "hidden",
        fontFamily: MONO,
        fontWeight: 900,
        fontSize: 28,
      }}
    >
      {items}
    </div>
  );
};

/** Gold bevel frame + corner brackets + CRT scanlines over everything. */
export const FrameOverlay: React.FC = () => (
  <AbsoluteFill style={{ pointerEvents: "none" }}>
    <AbsoluteFill
      style={{
        backgroundImage: "repeating-linear-gradient(0deg, rgba(0,0,0,0.16) 0px, rgba(0,0,0,0.16) 1px, transparent 1px, transparent 3px)",
      }}
    />
    <AbsoluteFill style={{ border: "4px solid #000" }} />
    <AbsoluteFill style={{ border: `2px solid ${C.gold}bf`, margin: 4 }} />
    {[
      { left: 4, top: 4 },
      { right: 4, top: 4 },
      { left: 4, bottom: 4 },
      { right: 4, bottom: 4 },
    ].map((p, i) => (
      <div key={i} style={{ position: "absolute", ...p, width: 34, height: 34 }}>
        <div
          style={{
            position: "absolute",
            [p.top !== undefined ? "top" : "bottom"]: 0,
            [p.left !== undefined ? "left" : "right"]: 0,
            width: 34,
            height: 5,
            background: C.goldBright,
          }}
        />
        <div
          style={{
            position: "absolute",
            [p.top !== undefined ? "top" : "bottom"]: 0,
            [p.left !== undefined ? "left" : "right"]: 0,
            width: 5,
            height: 34,
            background: C.goldBright,
          }}
        />
      </div>
    ))}
    <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, transparent 60%, rgba(0,0,0,0.45) 100%)" }} />
  </AbsoluteFill>
);

/** Anime pilot portrait with masked edges and crimson visor glow pulsing to the kick. */
export const Pilot: React.FC<{
  frame: number;
  height?: number;
  x?: number;
  y?: number;
  opacity?: number;
  tag?: string;
}> = ({ frame, height = 900, x = 1220, y = 120, opacity = 1, tag = "[ PILOT // SAGE ]" }) => {
  const width = (height * 516) / 762;
  const beat = useBeat(frame);
  const idle = 0.5 + 0.5 * Math.sin((frame / 30) * 3.1 * 0.7);
  const intensity = 0.1 + 0.1 * idle + 0.32 * beat;
  const vx = 0.39 * width;
  const vy = 0.264 * height;
  const r = 0.17 * width * 1.25;
  return (
    <div style={{ position: "absolute", left: x, top: y, width, height, opacity }}>
      <Img
        src={staticFile("character.png")}
        style={{
          width,
          height,
          maskImage:
            "linear-gradient(90deg, transparent 3%, black 12%, black 88%, transparent 98%), linear-gradient(180deg, transparent 0%, black 6%, black 66%, transparent 100%)",
          maskComposite: "intersect",
          WebkitMaskImage:
            "linear-gradient(90deg, transparent 3%, black 12%, black 88%, transparent 98%), linear-gradient(180deg, transparent 0%, black 6%, black 66%, transparent 100%)",
          WebkitMaskComposite: "source-in",
          filter: "saturate(1.05) contrast(1.05)",
        }}
      />
      <div
        style={{
          position: "absolute",
          left: vx - r,
          top: vy - r,
          width: r * 2,
          height: r * 2,
          borderRadius: "50%",
          background: `radial-gradient(circle, ${C.crimsonGlow}${Math.round(Math.min(1, intensity) * 255)
            .toString(16)
            .padStart(2, "0")} 0%, ${C.crimson}${Math.round(Math.min(1, intensity * 0.35) * 255)
            .toString(16)
            .padStart(2, "0")} 45%, transparent 100%)`,
          mixBlendMode: "screen",
        }}
      />
      {/* gold HUD brackets */}
      {[
        [0, 0],
        [1, 0],
        [0, 1],
        [1, 1],
      ].map(([cx, cy], i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: cx ? width - 40 : 10,
            top: cy ? height * 0.62 : 10,
            width: 30,
            height: 30,
            borderLeft: cx ? "none" : `2px solid ${C.gold}99`,
            borderRight: cx ? `2px solid ${C.gold}99` : "none",
            borderTop: cy ? "none" : `2px solid ${C.gold}99`,
            borderBottom: cy ? `2px solid ${C.gold}99` : "none",
          }}
        />
      ))}
      <div
        style={{
          position: "absolute",
          right: 44,
          top: height * 0.62 - 6,
          fontFamily: MONO,
          fontWeight: 800,
          fontSize: 18,
          color: `${C.goldBright}d9`,
          letterSpacing: 2,
        }}
      >
        {tag}
      </div>
    </div>
  );
};

/** Typewriter text. */
export const Type: React.FC<{
  text: string;
  start?: number;
  cps?: number;
  style?: React.CSSProperties;
  cursor?: boolean;
}> = ({ text, start = 0, cps = 40, style, cursor = true }) => {
  const frame = useCurrentFrame();
  const n = Math.max(0, Math.floor(((frame - start) / 30) * cps));
  const shown = text.slice(0, n);
  const done = n >= text.length;
  const blink = Math.floor(frame / 10) % 2 === 0;
  return (
    <span style={style}>
      {shown}
      {cursor && (!done || blink) && frame >= start ? <span style={{ color: C.crimsonGlow }}>█</span> : null}
    </span>
  );
};

/** Panel with gold border, console fill. */
export const Panel: React.FC<{
  children: React.ReactNode;
  delay?: number;
  border?: string;
  style?: React.CSSProperties;
  title?: string;
}> = ({ children, delay = 0, border = C.gold, style, title }) => {
  const p = useAppear(delay, 16);
  return (
    <div
      style={{
        position: "relative",
        background: C.bgConsole,
        border: `2px solid ${border}aa`,
        boxShadow: `inset 0 0 0 1px #000, 0 0 30px ${border}22`,
        padding: "22px 26px",
        opacity: interpolate(p, [0, 1], [0, 1], clamp),
        transform: `translateY(${(1 - p) * 30}px)`,
        ...style,
      }}
    >
      {title ? (
        <div
          style={{
            position: "absolute",
            top: -16,
            left: 18,
            padding: "2px 10px",
            background: C.bgDeep,
            fontFamily: MONO,
            fontWeight: 800,
            fontSize: 18,
            letterSpacing: 2,
            color: border,
          }}
        >
          {title}
        </div>
      ) : null}
      {children}
    </div>
  );
};

export type LedBar = { label: string; value: number; display: string; color: string; sub?: string };

/** Segmented LED bar chart (like the launcher's progress bar / equalizer). */
export const LedChart: React.FC<{
  title: string;
  bars: LedBar[];
  max: number;
  delay?: number;
  stagger?: number;
  width?: number;
  segments?: number;
  labelWidth?: number;
  barHeight?: number;
}> = ({ title, bars, max, delay = 0, stagger = 12, width = 1000, segments = 40, labelWidth = 300, barHeight = 46 }) => {
  const frame = useCurrentFrame();
  const trackW = width - labelWidth - 200;
  const gap = 3;
  const segW = (trackW - (segments - 1) * gap) / segments;
  return (
    <div style={{ width, fontFamily: MONO }}>
      <div
        style={{
          fontSize: 24,
          fontWeight: 800,
          letterSpacing: 2,
          color: C.goldBright,
          marginBottom: 22,
          opacity: interpolate(frame, [delay, delay + 8], [0, 1], clamp),
        }}
      >
        {title}
      </div>
      {bars.map((b, i) => {
        const d = delay + 6 + i * stagger;
        const prog = interpolate(frame, [d, d + 22], [0, 1], { ...clamp, easing: Easing.out(Easing.cubic) });
        const lit = Math.max(1, Math.round((b.value / max) * segments * prog));
        const labelO = interpolate(frame, [d, d + 6], [0, 1], clamp);
        return (
          <div key={i} style={{ display: "flex", alignItems: "center", marginBottom: 18 }}>
            <div style={{ width: labelWidth, paddingRight: 20, textAlign: "right", opacity: labelO }}>
              <div style={{ fontSize: 24, fontWeight: 800, color: C.text }}>{b.label}</div>
              {b.sub ? <div style={{ fontSize: 16, color: C.muted, marginTop: 3 }}>{b.sub}</div> : null}
            </div>
            <div
              style={{
                display: "flex",
                gap,
                padding: 4,
                background: C.bgConsole,
                border: `1px solid ${C.goldDark}`,
              }}
            >
              {Array.from({ length: segments }, (_, s) => (
                <div
                  key={s}
                  style={{
                    width: segW,
                    height: barHeight,
                    background: s < lit ? b.color : `${C.sageDark}38`,
                    boxShadow: s < lit ? `0 0 8px ${b.color}88` : "none",
                    opacity: s < lit && s === lit - 1 && prog < 1 ? 0.6 : 1,
                  }}
                />
              ))}
            </div>
            <div
              style={{
                marginLeft: 20,
                fontSize: 34,
                fontWeight: 900,
                color: b.color,
                textShadow: "2px 2px 0 #000",
                opacity: labelO,
                whiteSpace: "nowrap",
              }}
            >
              {b.display}
            </div>
          </div>
        );
      })}
    </div>
  );
};

/** Count-up number. */
export const CountUp: React.FC<{
  from: number;
  to: number;
  start: number;
  duration: number;
  decimals?: number;
  suffix?: string;
  style?: React.CSSProperties;
}> = ({ from, to, start, duration, decimals = 0, suffix = "", style }) => {
  const frame = useCurrentFrame();
  const v = interpolate(frame, [start, start + duration], [from, to], { ...clamp, easing: Easing.out(Easing.cubic) });
  return (
    <span style={style}>
      {v.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}
      {suffix}
    </span>
  );
};

export const Title: React.FC<{
  children: React.ReactNode;
  size?: number;
  delay?: number;
  color?: string;
  style?: React.CSSProperties;
}> = ({ children, size = 76, delay = 0, color = C.text, style }) => {
  const p = useAppear(delay);
  return (
    <div
      style={{
        fontFamily: MONO,
        fontWeight: 900,
        fontSize: size,
        lineHeight: 1.1,
        color,
        letterSpacing: -1,
        textShadow: `3px 3px 0 #000, 0 0 24px ${C.crimsonGlow}33`,
        opacity: p,
        transform: `translateX(${(1 - p) * -40}px)`,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

export const SceneFade: React.FC<{ children: React.ReactNode; duration: number; fade?: number }> = ({
  children,
  duration,
  fade = 8,
}) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame, [0, fade, duration - fade, duration], [0, 1, 1, 0], clamp);
  // quick glitch slide on entry
  const gx = interpolate(frame, [0, fade], [30, 0], clamp);
  return <AbsoluteFill style={{ opacity: o, transform: `translateX(${gx}px)` }}>{children}</AbsoluteFill>;
};

export { FONT, MONO, C };
