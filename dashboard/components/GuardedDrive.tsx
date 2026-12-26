"use client";

import { useState } from "react";
import { getApiBaseUrl } from "../lib/config";
import { explain } from "./SafetyBoard";

export default function GuardedDrive({ enabled, observation }: { enabled: boolean; observation: unknown }) {
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const value = observation && typeof observation === "object" && "minimum" in observation ?
    observation.minimum : null;
  const valid = typeof value === "number" && Number.isFinite(value) && value >= 0;
  const disabled = !enabled || pending || !valid || value < 1;
  async function request() {
    if (disabled) return;
    setMessage("");
    setPending(true);
    try {
      const res = await fetch(getApiBaseUrl() + "/drive", {
        method: "POST", headers: { "Content-Type": "application/json" }, redirect: "error",
        body: JSON.stringify({linear: 0.04, angular: 0, duration: 0.04})
      });
      if (!res.ok) throw new Error();
      const result = await res.json();
      setMessage(result.status === "completed" ? "Request complete. Check odometry for movement." :
        explain(result.reason) || "Outcome unconfirmed. Check the decision log.");
    } catch {
      setMessage("Outcome unconfirmed. Check the decision log.");
    } finally {
      setPending(false);
    }
  }
  return <section className="panel" aria-label="Monitored drive">
    <div className="section-head"><h2>Proximity monitor</h2><span>Forward only</span></div>
    <p>Last scan · <strong>{valid ? (value < 1 && value >= .9995 ? "<1.000" : value.toFixed(3)) + " m" : "Unavailable"}</strong></p>
    <button type="button" className="mt-3 w-full" disabled={disabled} onClick={request}>
      {pending ? "Checking request…" : "Request forward · 0.04 m/s for 40 ms"}
    </button>
    {message && <p role="status" className="mt-2">{message}</p>}
  </section>;
}
