import Image from "next/image";
import type {SafetyState} from "../lib/types";

type Extension = {
  preview?: {jpeg?:string; age_s:number; stamp:[number,number]} | null;
  proximity?: {minimum?:number | null; age_s?:number | null};
  witness?: {risk?:string | null; matched?:{minimum:number} | null};
};
export type FlightState = SafetyState & Extension;

export function monitorOK(state?: FlightState) {
  if (!state || !("witness" in state)) return true; // historical profiles
  const age = state.proximity?.age_s, distance = state.proximity?.minimum;
  return state.witness?.risk === null && state.witness.matched?.minimum === state.lidar_min_m &&
    typeof age === "number" && age >= 0 && age <= .5 && typeof distance === "number" &&
    Number.isFinite(distance) && distance >= 1;
}

export function Flight({state, online}:{state:FlightState; online:boolean}) {
  const frame = online && state.sensor_health.navcam ? state.preview : null;
  const live = frame?.jpeg && frame.age_s >= 0 && frame.age_s <= .75 && /^[a-zA-Z0-9+/]+=*$/.test(frame.jpeg);
  const proof = state.witness;
  const measured = proof?.matched?.minimum;
  const valid = online && proof?.risk === null && typeof measured === "number" && measured === state.lidar_min_m;
  const disagrees = online && proof?.risk === "witness_disagreement";
  return <section className="flight" aria-label="Navigation camera and independent receipt">
    <figure>
      {live ? <Image unoptimized src={"data:image/jpeg;base64," + frame.jpeg} alt="Gazebo navigation camera"
        width={384} height={288}/> : <span>Preview unavailable</span>}
      <figcaption>Navcam · {live ? Math.round(frame.age_s*1000) + " ms at bridge" : "No recent image"}</figcaption>
    </figure>
    <div>
      <b>{valid ? "Mast subscribers agree" : disagrees ? "Mast readings disagree" : "Mast reading unverified"}</b>
      <p>{valid ? "Both subscribers received the same minimum for this scan." :
        disagrees && typeof measured === "number" ? "Second subscriber measured " + measured.toFixed(3) + " m. Drive blocked." :
        "Check both sensor streams before rearming."}</p>
      <small>Preview only · The camera can miss obstacles.</small>
    </div>
  </section>;
}
