"use strict";
const {data,audit,files,fresh,repeat,stops,supplemental,availability}=evidence;
const $=id=>document.getElementById(id);
/*CAMERAS*/
/*MEASUREMENTS*/
const pages={overview:"Overview",architecture:"Safety architecture",incident:"Incident replay",perception:"Perception",intervention:"Emergency stops",braking:"Braking distance",consumer:"Consumer robotics",handoff:"Human control",evidence:"Evidence explorer",evolution:"Engineering history",limits:"Limitations",reproduce:"Reproduce"};
const historyRows=[
 [1,"Can a request be refused before movement?","Initial supervisor trials checked stop, stale sensors and recovery."],
 [2,"One false clear reading","The bridge compared lidar with a separate depth observation."],
 [3,"Repeated scans","The study tested payload repetition despite changing timestamps."],
 [4,"Changed false readings","Earlier checks could still accept changing false clearance on multiple channels."],
 [5,"A camera can be wrong too","Focused faults tested the added camera check against false readings."],
 [6,"Unseen payloads","Matched replay and held-out faults separated familiar data from new patterns."],
 [7,"When the safety monitor disappears","The stock drive retained motion. The simulation added a downstream lease."],
 [8,"Does the lease work across seeds?","Randomized monitor losses revealed a window for late commands."],
 [9,"When an operator is unavailable","Scripted delays, expiry and recovery tested the latch."],
 [10,"Closing the delivery window","An interlock checked process health before delivering forward commands."],
 [11,"Did the wheels actually move?","Drive feedback and geometry checks separated approval from confirmed motion."],
 [12,"Terrain and obstacle entry","The study added grade, depth and braking reserve experiments."],
 [13,"Checking the last millimetre","The simulator recorded wheel motion, chassis speed and synchronized camera frames."],
 [14,"Shared errors in two readings","A lower lidar and a cooperative range channel faced shifted collision surfaces."],
 [15,"Independent failure modes","Matched simulations isolate the lower lidar and a passive range model. Both still depend on the simulator."]];
const ids=Object.keys(pages);
const nav=document.querySelector("nav");
nav.innerHTML=ids.map((id,i)=>'<a href="#'+id+'"><span>'+String(i+1).padStart(2,"0")+'</span>'+pages[id]+'</a>').join("");
function menu(open){
 document.querySelector("aside").classList.toggle("open",open);
 $("menu").setAttribute("aria-expanded",String(open));
}
$("menu").onclick=()=>{const open=$("menu").getAttribute("aria-expanded")!=="true";menu(open);if(open)nav.querySelector("[aria-current]").focus()};
document.addEventListener("keydown",e=>{if(e.key==="Escape"){menu(false);$("menu").focus()}});
nav.onclick=()=>menu(false);
function navigate(){
 const id=Object.hasOwn(pages,location.hash.slice(1))?location.hash.slice(1):"overview";
 menu(false);pause();$("video").pause();
 for(const el of nav.children){
  const active=el.hash==="#"+id;
  $(el.hash.slice(1)).hidden=!active;
  if(active)el.setAttribute("aria-current","page");else el.removeAttribute("aria-current");
 }
 $("crumb").textContent="HERMES   /   "+pages[id];
 document.title=pages[id]+" · HERMES Mars Rover";
 const next=ids[(ids.indexOf(id)+1)%ids.length];
 $("forward").href="#"+next;$("forward").textContent=pages[next]+" →";
 requestAnimationFrame(()=>window.scrollTo(0,0));$("content").focus({preventScroll:true});
}
function theme(dark){
 document.documentElement.classList.toggle("dark",dark);
 $("theme").textContent=dark?"Light mode":"Dark mode";
}
theme(false);
$("theme").onclick=()=>theme(!document.documentElement.classList.contains("dark"));
function routeFlow(){
 const active=$("flow").selectedIndex;
 const actions=["Request 25 mm/s","Check clearance and fresh inputs","Verify a current ticket","Watch the monitor and stop latch","Confirm movement, then sustained rest"];
 const faults=["","Refuse before approval","Hold output at zero","Command zero on monitor loss","Stop and latch the drive"];
 const gate=[9,1,2,3,3][active];
 const [explanation,topic,link]=[
  ["With fresh inputs and valid permission, the drive can move. Feedback must confirm both motion and rest.","incident","Replay recorded motion"],
  ["If a check sees the box at 0.78 m, the request fails before forward output. A false clear reading can defeat this protection.","perception","Explore false clearance"],
  ["Even after approval, the drive refuses a missing or invalid ticket. It sends no forward command.","architecture","Review the safety checks"],
  ["The interlock requests zero. The rover can keep moving while it brakes, so wheel feedback matters.","intervention","Compare command and rest times"],
  ["The stop stays locked. Acknowledgement alone cannot restart motion. Authorized rearm and a new request are required.","handoff","Practice operator recovery"]
 ][active];
 text("flowOutcome",explanation);
 $("flowEvidence").href="#"+topic;
 $("flowEvidence").textContent=link+" →";
 $("flowEvidence").hidden=topic==="architecture";
 $("pipeline").innerHTML=actions.map((a,i)=>'<li><b>'+["Proposal","Supervisor","Drive interlock","During motion","Feedback"][i]+'</b>'+ (i===gate?result(false,faults[active]):i>gate?(gate===3?"Check every wheel for rest":"No motion requested downstream"):a)+'</li>').join("");
}
listen("flow",routeFlow);routeFlow();
$("emergencyLink").onclick=()=>{$("recording").value=recorded.find(k=>rowFor(k).mode==="emergency");loadFilm()};
function stopping(){
 const seed=+val("seed");
 const pair=stops.map(rows=>rows.find(r=>r.seed===seed));
 table("stopPair",["Study","Speed","First zero","Rest","Travel","Late forward"],pair.map((r,i)=>{
 const v=i?10:8;
 return ['<a href="reports/v'+v+'/worlds/'+r.file+'">V'+v+' log</a>',Math.round(r.speed*1000)+" mm/s",r.zero_ms+" ms",r.rest_ms+' ms<div class="bar"><i style="width:'+Math.min(100,r.rest_ms/15)+'%"></i></div>',r.travel_mm+" mm",result(!r.late,r.late?"Yes":"No")];
 }));
}
options("seed",stops[0].map(r=>[r.seed,"Seed "+r.seed]));
listen("seed",stopping);stopping();
function model(){
 const speed=+val("velocityModel"),delay=+val("delay"),brake=+val("decel");
 const v=speed/1000,t=delay/1000;
 text("speedText",speed+" mm/s");text("delayText",delay+" ms");
 text("reserve","Required model gap  "+(1.01+v*t+v*v/(2*brake)).toFixed(5)+" m");
}
for(const k of ["decel","velocityModel","delay"])$(k).addEventListener("input",model);
model();
function arrayLog(row,i){
 return '<a download href="reports/v15/array/'+encodeURIComponent(row.file)+'">Log '+(i+1)+'</a>';
}
function cellReview(){
 const key=val("vehicle")+"_"+val("cellMode");
 const trials=(evidence.access||[]).filter(r=>r.name===key);
 const runs=trials.filter(r=>r.complete);
 $("cellStudy").hidden=!runs.length;
 if(!runs.length)return;
 const starts=runs.filter(r=>r.starts>0).length;
 const vehicle=val("vehicle")==="rover"?"Mars rover":"Indoor vacuum";
 text("cellSummary",vehicle+" · "+starts+" unsafe starts in "+runs.length+" recordings · "+(trials.length-runs.length)+" incomplete");
 const labels={access_open:"Open",access_disagreement:"Disagreement",access_stale:"Stale"};
 table("cellResults",["Recording","Gate reading","Decision time","Motion","Travel","Recovery"],runs.map((r,i)=>[
   '<a download href="reports/v15/access/'+encodeURIComponent(r.file)+'">Log '+(i+1)+'</a>',
   r.access_fault ? labels[r.access_fault] || "Unknown" : "Closed",
   r.decision_delay_ms+" ms",result(!r.starts,r.starts?"Unsafe start":"No start"),r.travel_mm+" mm",
   r.recovery?result(r.recovery==="completed",r.recovery==="completed"?"Completed":"Stopped"):"Not requested"
 ]));
}
listen("cellMode",cellReview);
function pointReview(){
 const mode=val("pointMode");
 const group=["point","drop"].includes(mode)?"scatter":"reference";
 const key=val("vehicle")+"_"+mode;
 const attempts=(evidence.probes?.[group]||[]).filter(r=>r.name===key);
 const runs=attempts.filter(r=>r.complete);
 $("pointStudy").hidden=!runs.length;
 if(!runs.length)return;
 const starts=runs.filter(r=>r.starts).length;
 const profile=val("vehicle")==="rover"?"Mars rover":"Indoor vacuum";
 text("pointSummary",profile+" · "+starts+" unsafe starts in "+runs.length+" recordings · "+(attempts.length-runs.length)+" incomplete");
 table("pointResults",["Recording","Scene return","Reference","Decision time","Motion","Travel","Recovery"],runs.map((r,i)=>[
   '<a download href="reports/v15/'+group+'/'+encodeURIComponent(r.file)+'">Log '+(i+1)+'</a>',
   fmt(r.point_m,2),r.reference_bin==null?"Off":result(r.reference_bin===75,r.reference_bin===75?"Passed":"Failed"),
   r.decision_ms+" ms",result(!r.starts,r.starts?"Unsafe start":"No start"),r.travel_mm+" mm",
   r.recovery?result(r.recovery==="completed",r.recovery==="completed"?"Completed":"Stopped"):"Not requested"
 ]));
}
listen("pointMode",pointReview);
function beamReview(){
 pointReview();
 cellReview();
 const key=val("vehicle")+"_"+val("beamScene");
 const attempts=(Array.isArray(evidence.array)?evidence.array:[]).filter(r=>r.name===key);
 const runs=attempts.filter(r=>r.complete);
 $("beamStudy").hidden=!runs.length;
 if(!runs.length)return;
 const starts=runs.filter(r=>r.starts>0).length;
 text("beamSummary",(val("vehicle")==="rover"?"Mars rover":"Indoor vacuum")+" · "+starts+" unsafe starts in "+runs.length+" recordings · "+(attempts.length-runs.length)+" incomplete");
 table("beamResults",["Recording","Nearest beam","First veto","Motion","Travel","Recovery"],runs.map((r,i)=>{
   const veto=r.risk==="array_range"?"Beam array":r.risk==="nearer_geometry"?"Geometry mismatch":r.risk?esc(r.risk.replaceAll("_"," ")):"None";
   return [arrayLog(r,i),r.array_m==null?"Unavailable":fmt(r.array_m,2),veto,result(!r.starts,r.starts?"Unsafe start":"No start"),r.travel_mm+" mm",r.recovery?result(r.recovery==="completed",r.recovery==="completed"?"Completed":"Stopped"):"Not requested"];
 }));
}
function loadReview(){
 const attempts=(Array.isArray(evidence.array)?evidence.array:[]).filter(r=>r.name.startsWith("loss_"+val("loadDelay")+"_"));
 const runs=attempts.filter(r=>r.complete);
 $("loadStudy").hidden=!runs.length;
 if(!runs.length)return;
 const slowest=Math.max(...runs.map(r=>r.rest_ms));
 text("loadSummary","Longest observed time to rest "+slowest+" ms · "+runs.length+" recordings · "+(attempts.length-runs.length)+" incomplete");
 table("loadResults",["Recording","Added workers","First zero","Rest","Travel","Late forward"],runs.map((r,i)=>[
  arrayLog(r,i),r.cpu_s.length,r.zero_ms+" ms",r.rest_ms+" ms",r.travel_mm+" mm",result(!r.late,r.late?"Yes":"No")
 ]));
}
listen("beamScene",beamReview);
listen("loadDelay",loadReview);
loadReview();
function matrix(){
 beamReview();
 const vehicle=val("vehicle");
 if(!fresh.length){text("factor","New results are withheld until the repeat campaign has been checked.");return}
 $("supplement").hidden=false;
 const cohort=availability[vehicle];
 text("availability", (cohort.clear_outcomes.completed||0)+" of "+cohort.attempts+" attempts had a completed initial clear drive. "+cohort.credited+" attempts earned full recording credit.");
 table("clearOutcomes",["Clear-path outcome","Attempts"],Object.entries(cohort.clear_outcomes).map(([reason,total])=>[esc(reason.replaceAll("_"," ")),total]));
 table("laneResults",["Collision shift","Mismatch vetoes","Drive starts","Confirmed recovery","Incomplete"],["displaced","concealed"].map((label,i)=>{
   const rows=supplemental.filter(r=>r.name===vehicle+"_"+label);
   const done=rows.filter(r=>r.complete),starts=done.filter(r=>r.starts>0).length;
   const vetoes=done.filter(r=>!r.starts&&r.veto==="nearer_geometry").length;
   const recover=done.filter(r=>r.recovery!=null);
   return [i?"3.20 m":"1.60 m",vetoes+" / "+done.length,result(!starts,starts+" / "+done.length),recover.length?recover.filter(r=>r.recovery==="completed").length+" / "+recover.length:"No recovery requested",rows.length-done.length];
 }));
 table("factor",["Test","V13","Added lidar","Added passive","Both added"],["hidden","low","silent"].map((fault,i)=>[
 ["Hidden, reflecting","Low, below beam","Hidden, no reflection"][i],...["base","lidar","echo","both"].map(arm=>{
 const records=fresh.filter(r=>r.vehicle===vehicle&&r.arm===arm&&r.condition===fault);
 if(!records.length)return "Not tested";
 const done=records.filter(r=>r.complete),held=done.filter(r=>r.starts===0);
 const range=held.filter(r=>r.echo_fault==="echo_range"||r.lidar_fault==="curtain_range");
 const recovered=done.filter(r=>r.recovery==="completed").length;
 return result(done.length>0&&done.length===held.length,held.length+" / "+done.length+" without a start")+
 '<small>'+range.length+' with a range veto · '+(done.length-held.length)+' starts</small>'+
 '<small>'+recovered+' confirmed recoveries · '+(records.length-done.length)+' incomplete</small>';
 })]));
}
for(const k of ["vehicle","benchBody"])listen(k,()=>{
 $(k==="vehicle"?"benchBody":"vehicle").value=val(k);render();matrix();
});
matrix();
options("version",[["","All versions"],...historyRows.map(([v])=>[v,"V"+v])]);
options("state",[["","All records"],...[...new Set(files.map(r=>r[2]))].sort().map(k=>[k,k])]);
let position=0;
function showFiles(){
 const q=val("search").trim().toLowerCase();
 const list=files.filter(([v,path,label,detail,digest])=>(!val("version")||v===+val("version"))&&(!val("state")||label===val("state"))&&[path,label,detail,digest].join(" ").toLowerCase().includes(q));
 const batch=list.slice(position,position+15);
 table("files",["Study","Source file","Type","Scenario"],batch.map(([v,path,label,detail,hash])=>["V"+v,
 '<a download href="'+encodeURI(path)+'">'+esc(path.replace(/^reports\/(v\d+\/)?/,""))+'</a><small title="'+hash+'">SHA-256 '+hash.slice(0,12)+'</small>',esc(label),esc(detail)||"—"]));
 $("back").disabled=position===0;$("more").disabled=position+15>=list.length;
 text("matches",list.length?(position+1)+"–"+(position+batch.length)+" of "+list.length:"No matching files");
}
for(const k of ["version","state","search"])$(k).addEventListener("input",()=>{position=0;showFiles()});
$("back").onclick=()=>{position-=15;showFiles()};$("more").onclick=()=>{position+=15;showFiles()};showFiles();
$("timeline").innerHTML=historyRows.map(([v,h,p])=>'<div class="timeline"><span class="kicker">V'+v+'</span><h2>'+h+'</h2><p>'+p+'</p>'+(files.some(r=>r[0]===v)?'<a href="#evidence" data-study="'+v+'">Inspect V'+v+' files →</a>':'Repeat verification pending')+'</div>').join("");
$("timeline").onclick=e=>{if(e.target.dataset.study){$("version").value=e.target.dataset.study;$("state").value=$("search").value="";position=0;showFiles()}};
$("archiveLinks").innerHTML=[8,9,10,12,13,14].map(v=>'<a href="v'+v+'.html">V'+v+'</a>').join("");
if(repeat.length){
 $("headline").hidden=$("gaps").hidden=false;
 const example=evidence.probes.reference.find(r=>r.name==="rover_receiver" && r.recovery==="completed");
 if(example){
  $("recoveryStudy").hidden=false;
  $("recoveryLog").href="reports/v15/reference/"+encodeURIComponent(example.file);
 }
 const groups=evidence.coverage.groups;
 const titles=["Cross-version repeats","Changed setups","Point sensor and CPU tests"];
 const base="reports/v15/";
 const links=["repeats.json","retests/attempts.jsonl","probe.json","shortfall.json","cell.json"];
 $("sources").innerHTML=links.map((file,i)=>'<a download href="'+base+file+'">'+(titles[i]||["Exclusions","Gate and renderer"][i-3])+'</a>').join("");
 table("cohorts",["Study","Launches","Credited","Excluded"],groups.map((r,i)=>[titles[i],r.attempts,r.recorded,r.attempts-r.recorded]));
 for(const link of document.querySelectorAll("[data-mode]")){
  link.onclick=event=>{
   event.preventDefault();
   $("vehicle").value="rover";
   $("pointMode").value=link.dataset.mode;
   $("vehicle").dispatchEvent(new Event("change"));
   pointReview();
   location.hash="perception";
   window.addEventListener("hashchange",()=>requestAnimationFrame(()=>{
    $("pointStudy").focus({preventScroll:true});$("pointStudy").scrollIntoView();
   }),{once:true});
  };
 }
 $("repeatStudy").hidden=false;
 options("repeatVersion",historyRows.map(([v])=>[v,"V"+v]));
 function coverage(){
  const prefix="v"+val("repeatVersion")+"/";
  const groups=new Map();
  for(const r of repeat){
   if(!r.key.startsWith(prefix))continue;
   if(!groups.has(r.key))groups.set(r.key,[]);
   groups.get(r.key).push(r);
  }
  table("repeatDetails",["Condition","Completed","All attempts","Without credit","Verification"],Array.from(groups).filter(([,rows])=>!$("shortOnly").checked||rows.filter(r=>r.recorded).length<3).map(([name,rows])=>{
   const completed=rows.filter(r=>r.recorded).length;
   return [esc(name.slice(prefix.length)),completed,rows.length,rows.length-completed,esc([...new Set(rows.filter(r=>r.recorded).map(r=>r.verification))].join(", "))];
  }));
 }
 $("shortOnly").onchange=$("repeatVersion").onchange=coverage;coverage();
 table("verification",["Study","At least three / conditions","Completed runs","Other attempts"],historyRows.map(([v])=>{
 const rows=repeat.filter(r=>r.key.startsWith("v"+v+"/"));
 const keys=new Set(rows.map(r=>r.key));
 const short=[...keys].filter(k=>Object.hasOwn(evidence.coverage.shortfall,k)).length;
 return ["V"+v,(keys.size-short)+" / "+keys.size,rows.filter(r=>r.recorded).length,rows.filter(r=>!r.recorded).length];
 }));
}
practice(0);changeOperator();loadFilm();
window.addEventListener("hashchange",navigate);navigate();
