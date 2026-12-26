"use client";

import { useEffect, useRef, useState } from "react";
import styles from "./OperatorSignal.module.css";

// A brief double pulse. No network, credentials, or command channel.
function signal(ctx: AudioContext) {
  const tone = ctx.createOscillator();
  const level = ctx.createGain();
  const start = ctx.currentTime + 0.01;
  tone.frequency.value = 740;
  for (const t of [start, start + 0.20]) {
    level.gain.setValueAtTime(0, t);
    level.gain.linearRampToValueAtTime(0.055, t + 0.012);
    level.gain.linearRampToValueAtTime(0, t + 0.145);
  }
  tone.connect(level).connect(ctx.destination);
  tone.start(start);
  tone.stop(start + 0.35);
}

type Props = {
  online: boolean;
  ready: boolean;
  active: boolean;
  incident?: string | null;
  acknowledged?: boolean;
};

export default function OperatorSignal({ online, ready, active, incident, acknowledged }: Props) {
  const context = useRef<AudioContext | null>(null);
  const previous = useRef<string | null>(null);
  const [mode, setMode] = useState<"off" | "starting" | "on" | "unavailable">("off");
  const key = !online ? "offline" : ready ? null : incident || "fault";
  const label = !online ? "Offline" : ready ? (active ? "Driving" : "Ready") : incident ?
    (acknowledged ? "Locked · acknowledged" : "Locked · review") : "Inhibited";

  function close() {
    const ctx = context.current;
    context.current = null;
    if (ctx) {
      ctx.onstatechange = null;
      void ctx.close().catch(() => {});
    }
  }

  useEffect(() => close, []);

  async function toggle() {
    if (context.current) {
      close();
      setMode("off");
      return;
    }
    try {
      setMode("starting");
      const ctx = new AudioContext();
      context.current = ctx;
      await ctx.resume();
      if (context.current !== ctx) return;
      if (ctx.state !== "running") throw new Error("Sound blocked");
      ctx.onstatechange = () => {
        if (ctx.state !== "running" && context.current === ctx) {
          close();
          setMode("unavailable");
        }
      };
      signal(ctx); // Explicit test when enabled, even if an alert is already visible.
      setMode("on");
    } catch {
      close();
      setMode("unavailable");
    }
  }

  useEffect(() => {
    const changed = key !== previous.current;
    previous.current = key;
    if (!changed || !key || !context.current || mode !== "on") return;
    try {
      signal(context.current);
    } catch {
      close();
      setMode("unavailable");
    }
  }, [key, mode]);

  return <div className={styles.signal}>
    <span className={styles.state} data-warning={!!key} role="status" aria-atomic="true">
      <small>{online ? "Live · Gazebo" : "Gazebo"}</small>
      <strong>{label}</strong>
    </span>
    <button className={styles.sound} type="button" aria-pressed={mode === "on"}
      title={mode === "on" ? "Mute operator alerts" : "Enable alerts and play a test sound"}
      onClick={toggle}>
      {mode === "unavailable" ? "Retry sound" : mode === "starting" ? "Cancel" : "Sound " + mode}
    </button>
  </div>;
}
