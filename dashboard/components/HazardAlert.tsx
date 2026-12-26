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

  const checks = [
    [safety.zero_command_published, "Zero command published", "Stop unconfirmed"],
    [safety.stationary_observed, "Stationary observed", "Rest unverified"],
    [hasCurrentSensors(safety) && !safety.current_risk && !safety.motion_active, "Sensors clear · no active drive",
      safety.current_risk ? "Active fault · rearm blocked" : safety.motion_active ? "Drive still active" : "Check sensor health"],
  ] as const;
  return <section className="panel recovery" aria-label="Operator handoff">
    <div role="alert" data-incident={incident || undefined}>
      <div className="section-head"><h2>Operator recovery</h2><span>Incident {incident?.slice(0,8) || "pending"}</span></div>
      {safety.reason && safety.reason !== safety.current_risk &&
        <p className="reason">Initial trigger · <b>{explain(safety.reason)}</b></p>}
    </div>
    <ul className="proof">
      {checks.map(([ok,pass,fail]) =>
        <li key={pass} data-bad={!ok}><span aria-hidden>{ok ? "✓" : "!"}</span>{ok ? pass : fail}</li>)}
    </ul>
    <p className="ack">{safety.acknowledged
      ? "Acknowledged · still locked. " + Math.ceil(safety.ack_remaining_s || 0) + " s to rearm"
      : "Acknowledge first. Rearm separately."}</p>
    <p>{blocked ? "Resolve pending checks and inspect the path before rearm." :
      "Inspect the path before rearm. A fresh drive request is required."}</p>
    <div className="recovery-controls">
      <input type="password" autoComplete="off" aria-label="Safety operator token" placeholder="Operator token"
        value={token} onChange={e => setToken(e.target.value)} />
      <button type="button" disabled={disabled || safety.acknowledged} onClick={() => act("ack")}>Acknowledge</button>
      <button type="button" disabled={disabled || !safety.acknowledged || blocked} onClick={() => act("rearm")}>Rearm</button>
    </div>
    {message && <p role="status" className="warn">{message}</p>}
  </section>;
}
