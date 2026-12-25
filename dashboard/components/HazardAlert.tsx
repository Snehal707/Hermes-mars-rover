"use client";

import { useState } from "react";
import { operatorAction } from "../lib/api";
import type { SafetyState } from "../lib/types";

type Props = { safety?: SafetyState; connectionHealthy: boolean; onDismiss: () => void };

export default function HazardAlert({ safety, connectionHealthy, onDismiss }: Props) {
  const [token, setToken] = useState("");
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const incident = safety?.incident_id;
  const disabled = !token || pending || !connectionHealthy;
  async function act(action: "ack" | "rearm") {
    if (!incident || disabled) return;
    setPending(true);
    try {
      const result = await operatorAction(action, incident, token);
      setMessage(result.status === "blocked" ? "Refused — " + result.reason : "");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Operator request failed");
    } finally {
      setToken("");
      setPending(false);
    }
  }
  if (!safety?.operator_required || !incident) {
    return <div role="alert" className="mb-4 p-4 bg-red-950">
      Safety unavailable or hazard detected. <button onClick={onDismiss}>Dismiss</button>
    </div>;
  }
  return (
    <section role="alert" data-incident={incident} className="bg-red-950 border border-red-600 text-white px-4 py-3 mb-4 rounded-lg space-y-2">
      <h2 className="font-bold">Motion locked · Incident {incident.slice(0, 8)} · {safety.reason?.replaceAll("_", " ")}</h2>
      <p className="text-sm">{safety.zero_command_published ? "Zero commands published." : "Stop publication unconfirmed."} {safety.stationary_observed ? "Stationary odometry observed." : "Stationary state unverified."}</p>
      <p className="text-sm">{!connectionHealthy ? "Connection lost. Recovery disabled." :
        safety.current_risk ? "Active hazard — " + safety.current_risk.replaceAll("_", " ") :
        "Inspect the path and sensors before rearming. A new drive request will be required."}</p>
      <p className="font-semibold">{safety.acknowledged ? "Acknowledged · still locked. Rearm within 15 seconds or acknowledge again." : "Waiting for operator acknowledgement"}</p>
      <div className="flex flex-wrap items-center gap-2">
        <input type="password" autoComplete="off" aria-label="Safety operator token" placeholder="Operator token" value={token} onChange={(e) => setToken(e.target.value)} className="rounded bg-black/30 px-3 py-2 text-sm" />
        <button type="button" disabled={disabled || safety.acknowledged} onClick={() => act("ack")} className="px-3 py-2 bg-white text-black rounded text-sm disabled:opacity-50">Acknowledge</button>
        <button type="button" disabled={disabled || !safety.acknowledged || !!safety.current_risk || !safety.stationary_observed || safety.motion_active} onClick={() => act("rearm")} className="px-3 py-2 bg-white text-black rounded text-sm disabled:opacity-50">Rearm</button>
        {message && <p role="status" className="text-sm">{message}</p>}
      </div>
    </section>
  );
}
