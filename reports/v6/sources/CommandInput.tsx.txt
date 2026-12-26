"use client";

import { useEffect, useState } from "react";
import { sendCommand, safetyStop } from "../lib/api";
import type { CommandResponse } from "../lib/types";

type Entry = { text: string; response: CommandResponse };

export function EmergencyStop() {
  const [stopping, setStopping] = useState(false);
  const [stopMessage, setStopMessage] = useState("");

  useEffect(() => {
    if (!stopMessage) return;
    const timer = setTimeout(() => setStopMessage(""), 6000);
    return () => clearTimeout(timer);
  }, [stopMessage]);

  async function handleEmergencyStop() {
    setStopMessage("");
    setStopping(true);
    try {
      const result = await safetyStop();
      setStopMessage(result.status === "stopped" ? "Last stop request confirmed. Check current gate state." : "Stop publication not confirmed. Check safety status.");
    } catch {
      setStopMessage("Stop publication not confirmed. Check safety status.");
    } finally {
      setStopping(false);
    }
  }

  return <div className="emergency">
    <button type="button" onClick={handleEmergencyStop} disabled={stopping}>
      <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M8 2h8l6 6v8l-6 6H8l-6-6V8Z" stroke="currentColor" fill="none" strokeWidth="2"/><path fill="currentColor" d="M8 8h8v8H8z"/></svg>
      {stopping ? "Requesting stop…" : "Emergency stop"}
    </button>
    {stopMessage && <p role="status">{stopMessage}</p>}
  </div>;
}

export default function CommandInput({ enabled }: { enabled: boolean }) {
  const [text, setText] = useState("");
  const [history, setHistory] = useState<Entry[]>([]);
  const [loading, setLoading] = useState(false);
  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!enabled || !text.trim() || loading) return;
    setLoading(true);
    try {
      const res = await sendCommand(text.trim());
      setHistory((prev) => [...prev, { text: text.trim(), response: res }].slice(-5));
      setText("");
    } catch (err) {
      setHistory((prev) => [...prev, { text: text.trim(), response: { response: String(err), status: "error" } }].slice(-5));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="panel command">
      <div className="section-head"><h2>Drive command</h2><span>{enabled ? "Available" : "Inhibited"}</span></div>
      <form onSubmit={handleSubmit} className="flex gap-2">
        <input
          type="text"
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Drive command" placeholder="Enter command..."
          className="flex-1 bg-stone-800 border border-stone-700 rounded px-3 py-2 text-amber-100 placeholder-stone-500 text-sm"
          disabled={loading || !enabled}
          suppressHydrationWarning
        />
        <button
          type="submit"
          className="px-4 py-2 bg-red-500/20 text-red-400 rounded hover:bg-red-500/30 text-sm font-medium"
          disabled={loading || !enabled}
          suppressHydrationWarning
        >
          Send
        </button>
      </form>
      {history.length > 0 && (
        <div className="mt-3 space-y-2 font-mono text-sm">
          {history.slice().reverse().map((h, i) => (
            <div key={i} className="border-l-2 border-stone-700 pl-2">
              <div className="text-amber-100">{h.text}</div>
              <div className="text-stone-400 text-xs">{h.response.response}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
