import React from "react";
import { AbsoluteFill, Audio, Sequence, interpolate, staticFile, useCurrentFrame } from "remotion";
import timeline from "./timeline.json";
import { C, MONO } from "./theme";
import { Backdrop, FrameOverlay, Header, Marquee, clamp } from "./components";
import { Bench, Fixes, Hook, Outro, Paths, Pivot, Polish, Stack, Start, Wall, SceneProps } from "./scenes";

const SCENES: Record<string, React.FC<SceneProps>> = {
  hook: Hook,
  start: Start,
  paths: Paths,
  wall: Wall,
  fixes: Fixes,
  pivot: Pivot,
  bench: Bench,
  polish: Polish,
  stack: Stack,
  outro: Outro,
};

const Captions: React.FC<{ frame: number }> = ({ frame }) => {
  let current: { text: string; from: number; to: number } | null = null;
  for (const s of timeline.scenes) {
    for (const l of s.lines) {
      if (frame >= l.from - 3 && frame <= l.to + 6) current = l;
    }
  }
  if (!current) return null;
  const o = interpolate(frame, [current.from - 3, current.from + 3, current.to, current.to + 6], [0, 1, 1, 0], clamp);
  return (
    <div
      style={{
        position: "absolute",
        left: 0,
        right: 0,
        bottom: 84,
        display: "flex",
        justifyContent: "center",
        opacity: o,
      }}
    >
      <div
        style={{
          maxWidth: 1500,
          textAlign: "center",
          fontFamily: MONO,
          fontWeight: 700,
          fontSize: 30,
          lineHeight: 1.35,
          color: C.text,
          background: "rgba(8,13,21,0.82)",
          border: `1px solid ${C.goldDark}`,
          padding: "10px 24px",
          textShadow: "2px 2px 0 #000",
        }}
      >
        {current.text}
      </div>
    </div>
  );
};

/** Short horizontal glitch bars on scene changes. */
const Glitch: React.FC<{ frame: number }> = ({ frame }) => {
  const cut = timeline.scenes.find((s) => frame >= s.from && frame < s.from + 6 && s.from > 0);
  if (!cut) return null;
  const k = frame - cut.from;
  const bars = [0.18, 0.42, 0.63, 0.81];
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {bars.map((y, i) => (
        <div
          key={i}
          style={{
            position: "absolute",
            left: ((k * 97 + i * 211) % 400) - 100,
            right: ((k * 53 + i * 131) % 300) - 50,
            top: `${y * 100}%`,
            height: 6 + ((k + i) % 3) * 6,
            background: [C.crimsonGlow, C.cyan, C.goldBright, C.sageBright][i],
            opacity: 0.55 * (1 - k / 6),
            mixBlendMode: "screen",
          }}
        />
      ))}
    </AbsoluteFill>
  );
};

export const Journey: React.FC = () => {
  const frame = useCurrentFrame();
  const scene = timeline.scenes.find((s) => frame >= s.from && frame < s.to) ?? timeline.scenes[timeline.scenes.length - 1];
  return (
    <AbsoluteFill style={{ background: C.bgDeep }}>
      <Audio src={staticFile("soundtrack.wav")} />
      <Backdrop frame={frame} />
      {timeline.scenes.map((s) => {
        const Comp = SCENES[s.id];
        const dur = s.to - s.from;
        const L = s.lines.map((l) => l.from - s.from);
        return (
          <Sequence key={s.id} from={s.from} durationInFrames={dur} name={s.id}>
            <SceneWrap dur={dur}>
              <Comp L={L} dur={dur} gf={frame} />
            </SceneWrap>
          </Sequence>
        );
      })}
      <Header chapter={scene.chapter} frame={frame} />
      <Captions frame={frame} />
      <Marquee frame={frame} />
      <Glitch frame={frame} />
      <FrameOverlay />
    </AbsoluteFill>
  );
};

const SceneWrap: React.FC<{ children: React.ReactNode; dur: number }> = ({ children, dur }) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 7, dur - 7, dur], [0, 1, 1, 0], clamp);
  const x = interpolate(f, [0, 7], [24, 0], clamp);
  return <AbsoluteFill style={{ opacity: o, transform: `translateX(${x}px)` }}>{children}</AbsoluteFill>;
};
