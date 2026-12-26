import type { Channel, GateEvent, RoverTelemetry, SafetyState } from "../lib/types";

export function explain(reason?: string | null) {
  const phrases: Record<string,string> = {
    navcam_frame_replayed: "Repeated camera frame",
    navcam_view_obscured: "Camera view obstructed",
    startup_requires_operator: "Startup check required",
    operator_stop: "Emergency stop requested",
    obstacle_inside_clearance: "Mast lidar below 1 m",
    depth_inside_clearance: "Depth below 1 m",
    lower_inside_clearance: "Lower scan below 1 m",
    scans_nearly_repeated: "Both scans nearly repeated",
    bridge_unavailable: "Bridge unavailable",
    lidar_scan_rejected: "Lidar scan rejected",
  };
  return reason ? phrases[reason] || reason.replaceAll("_", " ").replace(/^./, c => c.toUpperCase()) : "";
}

function reading(value?: number | null, digits = 2) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "—";
}

export function Sensors({ data, online }: { data: RoverTelemetry | null; online: boolean }) {
  const s = data?.safety;
  const ranges = [
    ["lidar", "Mast lidar", s?.lidar_min_m],
    ["depth", "Depth camera", s?.depth_min_m],
    ["lower", "Lower scan", s?.lower_min_m],
  ] as const;
  function fresh(key: Channel) {
    return online && s?.sensor_health?.[key] === true;
  }
  function age(key: Channel) {
    const value = s?.sensor_age_s?.[key];
    return online && typeof value === "number" ? reading(value, 1) + " s" : "—";
  }
  const speed = data?.velocity?.linear;
  const tilt = s?.imu_tilt_rad;
  const camera = s?.navcam_repeated ? "Replay" : (s?.obscured_columns ?? 96) >= 12 ? "Obscured" : "No veto";
  const other = [
    ["navcam", "RGB camera", camera, camera !== "No veto"],
    ["imu", "Body tilt", reading(tilt, 3) + " rad", (tilt ?? 1) >= 0.35],
    ["odometry", "Wheel speed", reading(speed, 3) + " m/s", false],
  ] as const;
  return <section className="panel sensors" aria-label="Sensor readings">
    <div className="section-head"><h2>Sensor readings</h2><span>Max age 3 s</span></div>
    <div className="range labels"><span>Channel</span><span className="scale">0<span>1 m limit</span><em>6+ m</em></span><span>Range</span><span>Age</span></div>
    {ranges.map(([key,label,value]) => {
      const valid = fresh(key) && typeof value === "number" && Number.isFinite(value);
      const unsafe = valid && value < 1;
      const suspicious = key !== "depth" && s?.low_scan_innovation;
      return <div className="range" key={key} data-bad={!valid || unsafe || suspicious}>
        <span>{label}</span>
        <span className="rail" aria-hidden><i style={{width: valid ? Math.min(value / 6 * 100,100) + "%" : 0}}/></span>
        <b>{valid ? (unsafe && value >= 0.995 ? "<1.00" : reading(value)) + " m" : "No data"}</b>
        <span>{age(key)}</span>
      </div>;
    })}
    {online && s?.low_scan_innovation && <p className="warn">Both noisy scans nearly repeated. Check the feeds.</p>}
    <div className="aux">
      {other.map(([key,label,value,bad]) =>
        <div key={key} data-bad={!fresh(key) || bad}><span>{label}</span><b>{fresh(key) ? value : "No data"}</b>
          <small>{fresh(key) ? "Age " + age(key) : "Unavailable"}</small></div>)}
    </div>
  </section>;
}

function eventName(e: GateEvent) {
  if (e.event === "decision") return e.allowed ? "Drive allowed" : "Drive blocked";
  if (e.event === "motion_finished") return e.status === "completed" ? "Drive complete" : "Request ended";
  return explain(e.event);
}

export function Activity({ safety, online }: { safety?: SafetyState; online: boolean }) {
  const rows = safety?.recent_events || [];
  return <section className="panel activity">
    <div className="section-head"><h2>Decision log</h2><span>{online ? "Newest first" : "Offline"}</span></div>
    {!online || !rows.length ? <p>Waiting for supervisor events.</p> :
      <ol>{rows.map(e => <li key={e.sequence} data-bad={e.allowed === false || (e.event === "motion_finished" && e.status !== "completed") || ["stop_requested","publish_error","rearm_denied"].includes(e.event)}>
        <span className="seq">#{e.sequence}</span><strong>{eventName(e)}</strong>
        <span>{explain(e.reason) || (e.event === "acknowledged" ? "Still locked" : e.event === "rearmed" ? "New request required" : "")}</span>
        <time>{Math.floor(e.age_s)}s ago</time>
      </li>)}</ol>}
  </section>;
}
