"use client";

import { useEffect, useState } from "react";
import { WebSocketManager } from "../lib/websocket";
import { getHazards, getStatus } from "../lib/api";
import { hasCurrentSensors } from "../lib/health";
import { getWsStreamUrl } from "../lib/config";
import type { RoverTelemetry, Hazard } from "../lib/types";
import MapView from "../components/MapView";
import { Activity, Sensors, explain } from "../components/SafetyBoard";
import CommandInput, { EmergencyStop } from "../components/CommandInput";
import SessionTimeline from "../components/SessionTimeline";
import HazardAlert from "../components/HazardAlert";

export default function Dashboard() {
  const [telemetry, setTelemetry] = useState<RoverTelemetry | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [hazards, setHazards] = useState<Hazard[]>([]);
  const [positionHistory, setPositionHistory] = useState<{ x: number; y: number }[]>([]);


  useEffect(() => {
    const pushPosition = (px: number, py: number) => {
      setPositionHistory((prev) => {
        const last = prev[prev.length - 1];
        const same =
          last !== undefined &&
          Math.abs(last.x - px) < 1e-4 &&
          Math.abs(last.y - py) < 1e-4;
        if (same) return prev;
        const next = [...prev, { x: px, y: py }];
        return next.slice(-500);
      });
    };

    const ws = new WebSocketManager();
    let watchdog: ReturnType<typeof setTimeout> | undefined;
    let receivedStream = false;
    ws.onState((connected) => {
      if (!connected) setWsConnected(false);
    });
    ws.onMessage((data) => {
      receivedStream = true;
      setWsConnected(true);
      clearTimeout(watchdog);
      watchdog = setTimeout(() => setWsConnected(false), 3000);
      setTelemetry(data);
      if (data.sim_connected && data.safety?.sensor_health?.odometry && data.position) {
        const px = data.position?.x ?? 0;
        const py = data.position?.y ?? 0;
        pushPosition(px, py);
      }
    });
    ws.connect(getWsStreamUrl());

    getStatus()
      .then((data) => {
        if (receivedStream) return;
        setTelemetry(data);
        if (data.sim_connected && data.safety?.sensor_health?.odometry && data.position) {
          pushPosition(data.position.x ?? 0, data.position.y ?? 0);
        }
      })
      .catch(() => {});

    getHazards()
      .then((r) => setHazards(r.hazards))
      .catch(() => {});

    return () => {
      clearTimeout(watchdog);
      ws.disconnect();
    };
  }, []);

  const s = telemetry?.safety;
  const online = Boolean(wsConnected && telemetry?.sim_connected && s && s.current_risk !== "bridge_unavailable");
  const healthy = hasCurrentSensors(s);
  const ready = Boolean(online && healthy && s?.ready && !s.latched && !s.operator_required
    && !s.current_risk && !telemetry?.hazard_detected);
  const active = online && s?.motion_active;
  const title = !online ? "Telemetry disconnected" : !ready ? "Motion inhibited" : active ? "Command active" : "Motion ready";
  const detail = !online ? "Live state unavailable. Drive and recovery disabled." :
    s?.current_risk ? explain(s.current_risk) :
    s?.latched ? "The stop is retained until authorized rearm." :
    !ready ? "Check the bridge and sensors." :
    active ? "The supervisor checks each command before publishing." : "Each new request must pass a fresh safety check.";
  const pose = online && s?.sensor_health?.odometry ? telemetry?.position : null;
  const heading = online && s?.sensor_health?.imu ? telemetry?.orientation?.yaw : undefined;

  return <main className="mission" data-state={!online ? "offline" : ready ? "ready" : "inhibited"}>
    <header className="mast">
      <div className="wrap mast-inner">
        <div className="brand">
          <svg width="40" height="40" viewBox="0 0 40 40" fill="none" aria-hidden="true">
            <circle cx="20" cy="20" r="16" stroke="currentColor" strokeWidth="2.4"/>
            <path d="M1 27L14 15L19 21L25 12L39 27L1 27Z" fill="currentColor"/>
            <circle cx="14" cy="11" r="2" fill="currentColor"/>
          </svg>
          <div><h1>HERMES</h1><span>Mars rover</span></div>
        </div>
        <span className="source">Gazebo simulation</span>
        <a href="/review.html" target="_blank" rel="noreferrer">Review trials ↗</a>
        <EmergencyStop />
      </div>
    </header>
    <div className="wrap mission-body">
      <section className="summary" aria-label="Motion gate">
        <div>
          <div className="eyebrow"><i/>{online ? "Live telemetry" : "Stream unavailable"}</div>
          <h2 role="status">{title}</h2>
          <p>{detail}</p>
        </div>
        <dl>
          <div><dt>Minimum clearance</dt><dd>1.00 <small>m</small></dd></div>
          <div><dt>Heading</dt><dd>{typeof heading === "number" ? ((heading * 180 / Math.PI + 360) % 360).toFixed(1) + "°" : "—"}</dd></div>
          <div><dt>Position X / Y · m</dt><dd>{pose ? [pose.x, pose.y].map(v => Number(v?.toFixed(3))).join(" / ") : "—"}</dd></div>
        </dl>
      </section>
      <div className="board">
        <Sensors data={telemetry} online={online}/>
        <aside>
          {online && s?.operator_required ?
            <HazardAlert key={s.incident_id} safety={s} connectionHealthy={online}/> :
            <section className="panel instructions">
              <div className="section-head"><h2>Operator control</h2><span>{ready ? "Armed" : "Locked"}</span></div>
              <p>{ready ? "Emergency stop cancels movement and locks the gate. Acknowledging the incident alone cannot restart motion." : detail}</p>
            </section>}
          <CommandInput enabled={Boolean(ready && !active)}/>
        </aside>
        <Activity safety={s} online={online}/>
        <div className="lower">
          <details><summary>Route map <span>{pose ? "Local coordinates" : "Position unavailable"}</span></summary>
            {pose ? <MapView telemetry={telemetry} hazards={hazards} positionHistory={positionHistory}/> : <p>Waiting for live odometry.</p>}
          </details>
          <details><summary>Vehicle telemetry <span>Attitude and uptime</span></summary>
            <dl className="vehicle">
              {(["roll", "pitch", "yaw"] as const).map(key => <div key={key}><dt>{key}</dt>
                <dd>{online && s?.sensor_health?.imu && typeof telemetry?.orientation?.[key] === "number" ?
                  (telemetry.orientation[key] * 180 / Math.PI).toFixed(2) + "°" : "—"}</dd></div>)}
              <div><dt>Uptime</dt><dd>{online && telemetry ? Math.floor(telemetry.uptime_seconds) + " s" : "—"}</dd></div>
            </dl>
          </details>
          <details><summary>Session history <span>Saved missions</span></summary><SessionTimeline/></details>
          <p>Simulation only. A zero command and observed rest are separate checks.</p>
        </div>
      </div>
    </div>
  </main>;
}
