"use client";

import { useEffect, useState } from "react";
import { WebSocketManager } from "../lib/websocket";
import { getHazards, getStatus } from "../lib/api";
import { hasCurrentSensors } from "../lib/health";
import { getWsStreamUrl } from "../lib/config";
import type { RoverTelemetry, Hazard } from "../lib/types";
import { monitorOK, type FlightState } from "../components/Flight";
import GuardedDrive from "../components/GuardedDrive";
import MapView from "../components/MapView";
import { Activity, Clearance, Sensors, explain } from "../components/SafetyBoard";
import CommandInput, { EmergencyStop } from "../components/CommandInput";
import SessionTimeline from "../components/SessionTimeline";
import OperatorSignal from "../components/OperatorSignal";
import HazardAlert from "../components/HazardAlert";

function positionLabel(value: number) {
  return Number.isFinite(value) ? value.toFixed(3).replace(/^-0[.]000$/, "0.000") : "—";
}

export default function Dashboard() {
  const [telemetry, setTelemetry] = useState<RoverTelemetry | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [view, setView] = useState("Decision log");
  const [samples, setSamples] = useState<{time:number; min:number}[]>([]);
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
    const disconnect = () => {
      setWsConnected(false);
      setSamples([]);
      setPositionHistory([]);
    };
    ws.onState((connected) => {
      if (!connected) disconnect();
    });
    ws.onMessage((data) => {
      receivedStream = true;
      setWsConnected(true);
      clearTimeout(watchdog);
      watchdog = setTimeout(disconnect, 3000);
      const state = data.safety;
      if (!data.sim_connected || !state || state.current_risk === "bridge_unavailable") {
        disconnect();
      } else {
        const values = [state.lidar_min_m, state.depth_min_m, state.lower_min_m];
        const flight: FlightState = state;
        if ("proximity" in flight) {
          const age = flight.proximity?.age_s;
          values.push("witness" in flight && !(typeof age === "number" && age >= 0 && age <= .5) ?
            null : flight.proximity?.minimum ?? null);
        }
        const current = state.sensor_health?.lidar && state.sensor_health.depth && state.sensor_health.lower;
        if (current && values.every((v): v is number => typeof v === "number" && Number.isFinite(v))) {
          const point = {time: performance.now(), min: Math.min(...values)};
          setSamples(prev => [...prev.filter(p => point.time - p.time <= 30000), point].slice(-300));
        } else {
          setSamples([]);
        }
      }
      setTelemetry(data);
      if (data.sim_connected && state?.current_risk !== "bridge_unavailable" &&
          state?.sensor_health?.odometry && data.position) {
        pushPosition(data.position.x, data.position.y);
      }
    });
    ws.connect(getWsStreamUrl());

    getStatus()
      .then((data) => {
        if (receivedStream) return;
        setTelemetry(data);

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

  const s: FlightState | undefined = telemetry?.safety;
  const online = Boolean(wsConnected && telemetry?.sim_connected && s && s.current_risk !== "bridge_unavailable");
  const healthy = hasCurrentSensors(s);
  const ready = Boolean(online && healthy && monitorOK(s) && s?.ready && !s.latched && !s.operator_required
    && !s.current_risk && !telemetry?.hazard_detected);
  const active = online && s?.motion_active;
  const title = !online ? "Telemetry disconnected" : !ready ? "Motion inhibited" : active ? "Command active" : "Motion ready";
  const detail = !online ? "Drive and recovery disabled. Check the API and simulation." :
    s?.current_risk ? explain(s.current_risk) :
    !monitorOK(s) ? "Check proximity and mast verification" :
    s?.latched ? "Awaiting authorized rearm" :
    !ready ? "Check the bridge and sensors." :
    active ? "The supervisor checks each command before publishing." : "Ready for a new request";
  const pose = online && s?.sensor_health?.odometry ? telemetry?.position : null;
  const heading = online && s?.sensor_health?.imu ? telemetry?.orientation?.yaw : undefined;

  const speed = pose && telemetry?.velocity?.linear;
  const views = ["Decision log", "Clearance", "Route map", "Vehicle", "Sessions"];
  return <main className="mission" data-state={!online ? "offline" : ready ? "ready" : "inhibited"}>
    <header className="mast">
      <div className="wrap mast-inner">
        <div className="brand">
          <svg width="34" height="30" viewBox="0 0 40 32" fill="currentColor" aria-hidden="true">
            <path d="M0 29 16 3h7L7 29zm12 0L26 6l14 23h-8l-6-10-6 10z"/>
            <circle cx="35" cy="6" r="3.5"/>
          </svg>
          <h1>HERMES</h1>
        </div>
        <span className="source">Mars rover</span>
        <nav aria-label="Workspace">
          <span aria-current="page">Mission control</span>
          <a href="/v8.html" target="_blank" rel="noreferrer">Trial review <span aria-hidden>↗</span></a>
        </nav>
        <OperatorSignal online={online} ready={ready} active={Boolean(active)}
          incident={s?.operator_required ? s.incident_id : null} acknowledged={s?.acknowledged}/>
        <EmergencyStop/>
      </div>
    </header>
    <div className="wrap mission-body">
      <section className="summary" aria-label="Motion gate">
        <div className="status-line">
          <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.7">
            <circle cx="20" cy="20" r="17"/>
            <path d={!online ? "M8 32 32 8" : ready ? "m11 20 6 6 12-13" : "M16 12v16m8-16v16"} strokeWidth="3.6"/>
          </svg>
          <div role="status"><h2>{title}</h2><p>{detail}</p></div>
        </div>
        <dl>
          <div><dt>Wheel speed</dt><dd>{typeof speed === "number" ? positionLabel(speed) : "—"} <small>m/s</small></dd></div>
          <div><dt>Heading</dt><dd>{typeof heading === "number" ? ((heading * 180 / Math.PI + 360) % 360).toFixed(1) + "°" : "—"}</dd></div>
          <div><dt>Position X / Y <small>m</small></dt><dd>{pose ? [pose.x, pose.y].map(v => positionLabel(v)).join(" / ") : "—"}</dd></div>
        </dl>
      </section>
      <div className="board">
        <Sensors data={telemetry} online={online}/>
        <aside aria-label="Operator controls">
          {online && s?.operator_required ?
            <HazardAlert key={s.incident_id} safety={s} connectionHealthy={online && monitorOK(s)}/> :
            <section className="panel instructions">
              <div className="section-head"><h2>Operator control</h2><span>{ready ? "Armed" : "Locked"}</span></div>
              <p>{ready ? "Emergency stop cancels movement and locks the gate. Recovery requires acknowledgement and a separate rearm." :
                online ? "Wait for a healthy sensor feed and a clear path before requesting motion." :
                "Waiting for the rover stream. You can still request an emergency stop or inspect recorded trials."}</p>
            </section>}
          {s && "proximity" in s ?
            <GuardedDrive enabled={Boolean(ready && !active)} observation={online ? s.proximity : null}/> :
            <CommandInput enabled={Boolean(ready && !active)}/>}
        </aside>
        <section className="panel inspector" aria-label="Telemetry details">
          <div className="switcher" role="group" aria-label="Inspect">
            {views.map(label => <button key={label} aria-pressed={view === label} onClick={() => setView(label)}>{label}</button>)}
          </div>
          {view === "Decision log" && <Activity safety={s} online={online}/>}
          {view === "Clearance" && <Clearance samples={samples}/>}
          {view === "Route map" && (pose ?
            <MapView telemetry={telemetry} hazards={hazards} positionHistory={positionHistory}/> :
            <p>Waiting for live odometry.</p>)}
          {view === "Vehicle" && <dl className="vehicle">
            {(["roll", "pitch", "yaw"] as const).map(key => <div key={key}><dt>{key}</dt>
              <dd>{online && s?.sensor_health?.imu && typeof telemetry?.orientation?.[key] === "number" ?
                (telemetry.orientation[key] * 180 / Math.PI).toFixed(2) + "°" : "—"}</dd></div>)}
            <div><dt>Uptime</dt><dd>{online && telemetry ? Math.floor(telemetry.uptime_seconds) + " s" : "—"}</dd></div>
          </dl>}
          {view === "Sessions" && <SessionTimeline/>}
        </section>
      </div>
      <footer>Gazebo simulation only · A zero command alone does not confirm rest.</footer>
    </div>
  </main>;
}
