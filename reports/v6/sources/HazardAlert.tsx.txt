"use client";

import { useState } from "react";
import { hasCurrentSensors } from "../lib/health";
import { operatorAction } from "../lib/api";
import type { SafetyState } from "../lib/types";
import { explain } from "./SafetyBoard";

type Props = { safety: SafetyState; connectionHealthy: boolean };

export default function HazardAlert({ safety, connectionHealthy }: Props) {
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const incident = safety.incident_id;
  const disabled = !token.trim() || pending || !connectionHealthy || !incident;
  const blocked = !hasCurrentSensors(safety) || !!safety.current_risk || !safety.stationary_observed || safety.motion_active || !safety.zero_command_published;
  async function act(action: "ack" | "rearm") {
    if (!incident || disabled || (action === "rearm" && (blocked || !safety.acknowledged))) return;
    setPending(true);
    setMessage("");
    try {
      const result = await operatorAction(action, incident, token);
      if (result.status === "blocked") setMessage("Refused — " + explain(result.reason));
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Operator request failed");
    } finally {
      setToken("");
      setPending(false);
    }
  }

  return <section className="panel recovery" aria-label="Operator handoff">
    <div role="alert" data-incident={incident || undefined}>
      <div className="section-head"><h2>Motion locked</h2><span>Incident {incident?.slice(0,8) || "pending"}</span></div>
      <p className="reason">{explain(safety.reason)}</p>
    </div>
    <div className="proof">
      <span data-bad={!safety.zero_command_published}>{safety.zero_command_published ? "Zeros published" : "Stop unconfirmed"}</span>
      <span data-bad={!safety.stationary_observed}>{safety.stationary_observed ? "Stationary observed" : "Rest unverified"}</span>
    </div>
    <p>{safety.current_risk ? "Resolve the active fault and inspect the path. Rearm is disabled." :
      "Inspect the path before rearming. A fresh drive request is required."}</p>
    <p className="ack">{safety.acknowledged
      ? "Acknowledged · still locked. " + Math.ceil(safety.ack_remaining_s || 0) + " s to rearm"
      : "Acknowledge first. Rearm separately."}</p>
    <div className="recovery-controls">
      <input type="password" autoComplete="off" aria-label="Safety operator token" placeholder="Operator token"
        value={token} onChange={e => setToken(e.target.value)} />
      <button type="button" disabled={disabled || safety.acknowledged} onClick={() => act("ack")}>Acknowledge</button>
      <button type="button" disabled={disabled || !safety.acknowledged || blocked} onClick={() => act("rearm")}>Rearm</button>
    </div>
    {message && <p role="status" className="warn">{message}</p>}
  </section>;
}
