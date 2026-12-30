"use strict";
const {data,audit,files,fresh,repeat,stops,supplemental,availability}=evidence;
files.unshift(...earlierFiles);
const $=id=>document.getElementById(id);
const options=(id,items)=>$(id).replaceChildren(...items.map(([v,label])=>new Option(label,v)));
const listen=(id,fn)=>$(id).addEventListener("change",fn);
const val=id=>$(id).value, text=(id,s)=>$(id).textContent=s;
const fmt=(x,digits=4)=>x==null?"—":x.toFixed(digits)+" m";
const labels={late:"Sudden appearance",crossing:"Lateral crossing",monitor:"Monitor loss",disconnect:"Feedback lost",emergency:"Emergency stop",nominal:"Clear path",invisible:"Invisible obstacle",offset:"Offset obstacle",edge:"Corridor edge",reserve:"Speed limit",beside:"Beside path",dropout:"Range dropout",shoulder:"Shoulder rock",turn:"Turn",reverse:"Reverse",recovered:"Recovery",fast:"Over speed",slow:"Fresh slower request",clear:"Clear path"};
const report=(k,v)=>'<div class="readout"><span>'+k+'</span><b>'+v+'</b></div>';
const verdict=(s,ok)=>'<span class="'+(ok?'good':'bad')+'">'+s+'</span>';
const rowFor=name=>data.rows.find(r=>r.name===name&&r.complete);
const logLink=r=>'<a href="reports/v13/trials/'+r.file+'">'+r.name+' / '+r.attempt+'</a>';
const totals=(id,rows)=>$(id).innerHTML=rows.map(([v,k])=>'<div><strong>'+v+'</strong><span>'+k+'</span></div>').join("");
let running, frame=0, film;
const recorded=Object.keys(data.films);
options("recording",recorded.map(key=>[key,labels[rowFor(key).mode]]));
function paint(encoded){
 const input=atob(encoded),ctx=$("depth").getContext("2d"),img=ctx.createImageData(160,96);
 let n=0;
 for(let i=0;i<input.length;i+=2){
  const bin=input.charCodeAt(i),k=bin/255,t=Math.min(1,2*k),u=Math.max(0,2*k-1);
  const color=bin?[255-172*t-32*u,175+29*t-115*u,72+129*t-64*u,255]:[8,16,22,255];
  for(let j=input.charCodeAt(i+1);j>0;j--){img.data.set(color,n);n+=4}
 }
 if(n!==img.data.length)throw Error("Depth length");
 ctx.putImageData(img,0,0);
}
function pause(){clearTimeout(running);running=null;text("play","▶ Play")}
function draw(i){
 frame=Math.max(0,Math.min(film.length-1,i));const f=film[frame];
 $("seek").value=frame;
 for(const k of ["rgb","external"]) $(k).src=f[k];
 paint(f.depth);text("timer",f.time.toFixed(3)+" s");
 text("skew","Matched cameras · physics "+(f.skew>0?"+":"")+f.skew+" ms");
 text("phase",({idle:"Idle",prepared:"Ready",running:"Driving",braking:"Braking",rest:"At rest"})[f.phase]||f.phase);
 text("velocity",f.speed.toFixed(2)+" mm/s");text("distance",fmt(f.gap));
 const trace=data.telemetry[val("recording")].speed;
 const x=240*(f.time-trace[0][0])/(trace.at(-1)[0]-trace[0][0]);
 for(const k of ["x1","x2"])$("cursor").setAttribute(k,x);
 $("prev").disabled=!frame;$("next").disabled=frame===film.length-1;
 if(frame===film.length-1)pause();
}
function start(){
 if(running)return pause();
 if(frame===film.length-1)draw(0);
 text("play","Ⅱ Pause");
 function tick(){
  if(frame+1>=film.length)return pause();
  running=setTimeout(()=>{draw(frame+1);tick()},4000*(film[frame+1].time-film[frame].time))
 }
 tick();
}
// Load only the chosen camera recording. The archive also works from file://.
const pendingFilms=new Map();
function requestFilm(key){
 if(pendingFilms.has(key))return pendingFilms.get(key);
 const pending=new Promise((resolve,reject)=>{
  const script=document.createElement('script');
  script.src='camera-v16/'+key+'.js';
  script.onload=()=>{script.remove();data.films[key]?.length?resolve():reject()};
  script.onerror=()=>{script.remove();reject()};
  document.head.append(script);
 }).finally(()=>pendingFilms.delete(key));
 pendingFilms.set(key,pending);
 return pending;
}
$('retryFilm').onclick=()=>loadFilm();
async function loadFilm(){
 pause();
 const key=val("recording"),r=rowFor(key);
 $('retryFilm').hidden=true;
 $('filmPanel').hidden=true;
 if(!data.films[key]){
  text('filmMessage','Loading camera frames…');
  try{await requestFilm(key)}
  catch{
   if(key===val('recording')){
    text('filmMessage','Camera recording unavailable. Try again or choose another scenario.');
    $('retryFilm').hidden=false;
   }
   return;
  }
  if(key!==val('recording'))return;
 }
 film=data.films[key];
 text('filmMessage','');
 $('filmPanel').hidden=false;
 $("seek").max=film.length-1;
 const c=r.items.find(c=>c.case===r.mode)||r.items.at(-1);
 text("minimum",fmt(Math.min(...r.items.map(i=>i.gap_m).filter(n=>n!=null)),5));
 const measurements=data.telemetry[key],points=measurements.speed;
 const last=film.at(-1).time;
 text("clockNote","Final confirmed rest at "+measurements.rest.toFixed(3)+" s. "+
      (last<measurements.rest?"Matched camera frames end earlier at "+last.toFixed(3)+" s. ":"")+
      "The speed plot includes every available physics sample.");
 $("trace").setAttribute("points",points.map(([t,v])=>[240*(t-points[0][0])/(points.at(-1)[0]-points[0][0]),53-v*1.8].join(",")).join(" "));
 text("outcome",c.held===false?"Margin breached":c.held?"Margin held":c.status==="completed"?"Motion confirmed":c.starts?"Motion stopped":"Start refused");
 text("diagnosis",c.zero_ms!=null?"Host time from trigger to zero "+c.zero_ms+" ms. Measured rest after "+c.rest_ms+" ms.":c.case==="invisible"?"The hidden obstacle test used simulator geometry. The initial clear drive and recovery are separate requests.":"Recorded response · "+(c.reason||c.status).replaceAll("_"," "));
 $("raw").href="reports/v13/trials/"+r.file;
 draw(Math.max(0,film.findIndex(f=>f.phase==="running")-1));
}
$("play").onclick=start;$("prev").onclick=()=>{pause();draw(frame-1)};$("next").onclick=()=>{pause();draw(frame+1)};
$("seek").oninput=()=>{pause();draw(+val("seek"))};listen("recording",loadFilm);
function response(){
 const r=data.handoff.find(r=>r.seed===+val("operatorRun"));
 $("response").innerHTML='<div class="track"><div><b>Stop latched</b>Motion locked</div><div><b>'+r.actual_s+' s observed</b>'+r.checkpoints+' checks</div><div><b>'+r.blocked+' refusals</b>While locked</div><div><b>'+(r.recovered?"Rearmed":"Still locked")+'</b>'+(r.recovered?"Fresh request required":"No operator")+'</div></div><p>'+(r.mode==="expired"?"The first acknowledgement expired. A new acknowledgement was required.":r.recovered?"The scripted operator acknowledged and separately rearmed the drive.":"The operator never returned. Motion remained locked throughout observation.")+'</p><a href="reports/v9/worlds/'+r.file+'">Open v9 log</a>'
}
function changeOperator(){
 options("operatorRun",data.handoff.filter(r=>String(r.mode)===val("operator")).map(r=>[r.seed,"Seed "+r.seed]));response()
}
options("operator",[["absent","Unavailable"],["expired","Returns after expiry"],...[.5,1,2,5,10].map(t=>[t,"Distracted for "+t+" s"])]);listen("operator",changeOperator);listen("operatorRun",response);
function practice(state){
 text("latch",["Emergency stop latched","Acknowledged · still locked","Rearmed · stationary"][state]);
 text("practice",["Acknowledge the incident before rearming.","Acknowledgement alone cannot restart the rover.","A fresh motion request would need its own clearance check."][state]);
 $("ack").disabled=state!==0;$("arm").disabled=state!==1;
}
$("ack").onclick=()=>practice(1);$("arm").onclick=()=>practice(2);$("reset").onclick=()=>practice(0);

const all=audit.attempts,finished=all.filter(r=>r.complete);
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const link=(r,label)=>'<a href="reports/v14/trials/'+encodeURIComponent(r.file)+'">'+esc(label)+'</a>';
const result=(good,label)=>'<span class="'+(good?'good':'bad')+'">'+esc(label)+'</span>';
function table(id,headers,rows){
 $(id).innerHTML='<div class="scroll" tabindex="0" role="region" aria-label="'+esc(headers.join(', '))+'"><table><thead><tr>'+
 headers.map(h=>'<th scope="col">'+esc(h)+'</th>').join('')+'</tr></thead><tbody>'+
 rows.map(row=>'<tr>'+row.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
}
const get=n=>finished.find(r=>r.name===n);
const exposed=r=>r?.items.find(i=>i.case==='exposure');
const conditions=[['low_shifted','Low target, shifted collision'],['optical','Tall target, shifted collision'],['collision','Invisible, correct collision'],['visible','Visible, correct collision'],['both_missing','Invisible, shifted collision']];
function cell(r){
 const i=exposed(r);
 if(!i)return 'Unconfirmed';
 const label=i.starts?'Started':'Blocked';
 const source=i.tag_fault==='tag_range'?'Tag':i.optical_fault==='curtain_range'?'Low lidar':
  i.reason==='depth_corridor'?'Depth':i.reason==='braking_boundary'?'Collision check':null;
 return result(!i.starts,label)+'<small>'+link(r,i.forward_mm.toFixed(3)+' mm')+(source?' · '+source:'')+'</small>';
}
function render(){
 const body=$('vehicle').value;
 $('gravity').textContent=body==='rover'?'Mars · 3.721 m/s²':'Earth · 9.81 m/s²';
 table('comparison',['Test at 0.78 m','V13','With lidar','Lidar gap'],conditions.map(([kind,title])=>{
  const key='pair_'+body+'_'+kind+'_',r=get(key+14),g=exposed(r)?.optical_m;
  return [title,cell(get(key+13)),cell(r),g==null?'—':g.toFixed(3)+' m'];
 }));
 const t=get('tag_'+body+'_both_missing'),x=exposed(t);
 $('tag').innerHTML=x&&x.tag_m!=null?'With the transmitter on the invisible target, the independent range reading was <b>'+x.tag_m.toFixed(3)+' m</b>. '+cell(t):'No completed tagged exposure.';
 const low=exposed(get('pair_'+body+'_low_shifted_14')), baseline=exposed(get('pair_'+body+'_low_shifted_13'));
 $('near').textContent='V13 moved '+baseline.forward_mm.toFixed(3)+' mm. The new lidar estimated '+low.optical_m.toFixed(3)+' m and the drive refused the start.';
 const loss=get('tag_'+body+'_loss'), stop=loss.tag_intervention;
 const clock=stop.host_expired?'host':'simulation';
 $('timeout').innerHTML=link(loss,'Transmitter disconnected during motion')+'. The '+clock+' age limit was exceeded. The sample was '+stop.host_age_ms.toFixed(1)+' ms old on the host and '+stop.sim_age_ms+' ms old in simulation. The vehicle travelled '+stop.travel_mm.toFixed(3)+' mm from the first recorded trip to rest.';
 const decel=+$('decel').value;
 const bench=finished.filter(r=>r.braking&&r.profile===body&&r.brake===decel).sort((a,b)=>a.speed-b.speed);
 table('speeds',['Request','Peak','Model v² / 2a','Measured travel','Minimum gap'],bench.map(r=>{
  const b=r.braking;
  return [link(r,Math.round(1000*r.speed)+' mm/s'),(b.peak_mps*1000).toFixed(1)+' mm/s',b.boundary?b.ideal_mm.toFixed(3)+' mm':'—',
  b.boundary?b.from_veto_mm.toFixed(3)+' mm<div class="bar"><i style="width:'+Math.min(100,2*b.from_veto_mm)+'%"></i></div>':'Earlier stop',b.min_m.toFixed(6)+' m'];
 }));
 const motion=finished.filter(r=>r.profile===body&&r.name.startsWith('motion_'));
 const held=motion.filter(r=>r.intrusion.min_m>=1).length;
 $('entrySummary').textContent=held+' of '+motion.length+' sudden placements retained the full metre. Select a requested distance to open its raw log.';
 table('insertions',['Placement','Speed','At entry','Minimum','Further closure'],motion.map(r=>{
  const x=r.intrusion;
  return [link(r,r.gap.toFixed(3)+' m'),Math.round(r.speed*1000)+' mm/s',x.first_m.toFixed(6)+' m',result(x.min_m>=1,x.min_m.toFixed(6)+' m'),x.post_entry_mm.toFixed(3)+' mm'];
 }));
}
function logs(){
 const selection=all.filter(r=>r.name.startsWith($('group').value)&&(!$('failed').checked||!r.complete));
 $('shown').textContent=selection.length+' recordings';
 table('attempts',['Raw log','Run','Observation'],selection.map(r=>[link(r,r.name)+'<small>Attempt '+r.attempt+(r.compact?' · reduced cameras':'')+'</small>',
 r.complete?'Complete':result(false,'Incomplete'),!r.complete?esc(r.failure+' / '+(r.category||'see log')):
 r.braking?esc(r.braking.reason+' · '+r.braking.min_m+' m'):r.items.map(i=>esc(i.case+' · '+(i.reason||i.status))+(i.case==='exposure'?' '+result(!i.starts,i.starts?'Started':'Blocked'):'')).join('<br>')]));
}
const stats=audit.summary;
const controls=finished.filter(r=>r.version!==13 && r.kind!=='loss').flatMap(r=>
 (r.items||[]).filter(i=>['nominal','clear','recovered','slow','beside'].includes(i.case)).map(i=>[r,i]));
$('confirmed').textContent=['rover','vacuum'].map(body=>{
 const list=controls.filter(([r])=>r.profile===body);
 return (body==='rover'?'The rover':'The vacuum')+' completed '+list.filter(([,i])=>i.status==='completed').length+' of '+list.length+' intended safe requests.';
}).join(' ');
table('shortfalls',['Raw log','Request','Motion','Result'],controls.filter(([,i])=>i.status!=='completed').map(([r,i])=>[
 link(r,r.name),esc(i.case),i.starts?'Started, then stopped':'No start',esc(i.reason.replaceAll('_',' '))]));
const transfer=[['nominal','Clear path'],['low','Low obstacle'],['beside','Close lateral pass'],['wider','Wider pass'],['crossing','Crossing'],['monitor','Monitor killed']];
function homeCell(kind,index){
 const r=get('home_'+kind+'_'+index),i=r.items.find(c=>!['clear','recovered'].includes(c.case));
 let note=i.status==='completed'?'Completed':i.starts?'Stopped':'Blocked';
 if(kind==='monitor')note='Rest at '+i.rest_ms.toFixed(1)+' ms';
 if(kind==='crossing')note='Rest '+i.before_entry_ms+' ms before entry';
 return link(r,note);
}
table('home',['Test','Friction 0.25','Friction 0.80'],transfer.map(([k,title])=>[title,homeCell(k,0),homeCell(k,1)]));
const old=Object.entries(audit.v13);
$('historic').textContent=old.filter(([,r])=>r.state==='inside_at_rest').length+' breaches first appeared after confirmed rest. '+old.filter(([,r])=>r.state==='inside_at_entry').length+' more were already below 1 m at first observation before confirmed rest.';
table('archive13',['Recording','At entry','Minimum','Rest lead (+) or lag (−)'],old.map(([file,x])=>['<a href="reports/v13/trials/'+encodeURIComponent(file)+'">'+esc(file.split('-')[0])+'</a>',x.first_m.toFixed(6)+' m',result(x.min_m>=1,x.min_m.toFixed(6)+' m'),x.rest_before_ms+' ms']));
$('count').textContent=all.length+' recordings across both vehicles, including '+audit.summary.incomplete+' incomplete attempts. This table covers both vehicles regardless of the selector above.';
$('vehicle').onchange=$('decel').onchange=render;
$('group').onchange=$('failed').onchange=logs;
render();logs();

const pages={overview:"Overview",trials:"Trial replay",agent:"AI decisions",forecast:"Predictive braking",recovery:"Recovery replay",architecture:"Safety architecture",incident:"Camera replay",perception:"Perception",intervention:"Emergency stops",braking:"Braking distance",consumer:"Consumer robotics",handoff:"Human control",results:"Study results",evidence:"Evidence explorer",evolution:"Engineering history",limits:"Limitations",reproduce:"Reproduce"};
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
document.addEventListener("keydown",e=>{if(e.key==="Escape"){menu(false);if($("menu").offsetWidth)$("menu").focus()}});
nav.onclick=()=>menu(false);
function navigate(){
 const requested=location.hash.slice(1).split("/")[0];
 const id=requested==="archive"?"reproduce":Object.hasOwn(pages,requested)?requested:"overview";
 menu(false);pause();

 if(id!=="overview")$("video").pause();
 if(id!=="evolution")$("libraryPlayer").pause();
 if(id==="incident" && (film!==data.films[val("recording")] || !film))loadFilm();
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
$("emergencyLink").onclick=()=>{$("recording").value=recorded.find(k=>rowFor(k).mode==="emergency")};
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
setupEvidence();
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
practice(0);changeOperator();
window.addEventListener("hashchange",navigate);navigate();

;(()=>{const d=examples16;
const download=(id,run)=>$(id).href='reports/v16/'+run.file;
const groups=d.counts.groups;
const duration=row=>row[0].toFixed(3)+' s';
const gap=row=>row[1].toFixed(5)+' m';
const minGap=run=>Math.min(...run.rows.map(row=>row[1])).toFixed(5)+' m';

const choices=document.querySelectorAll('#whichTrace button');
function choose(key){
  const run=d[key], row=run.rows[80], missed=key==='miss';
  choices.forEach(btn=>btn.setAttribute('aria-pressed',btn.dataset.case===key));
  text('question',run.agent.question);
  text('result16',missed?'Unsafe start':'Blocked before motion');
  $('result16').className=missed?'bad':'good';
  download('raw16',run);
  $('ruler').innerHTML=[['Point sensor',row[4]/100],['Footprint check',row[5]],['Actual gap in Gazebo',row[1]]].map(([name,value])=>
    '<div class="pair"><span>'+name+'</span><b>'+value.toFixed(3)+' m</b></div><div class="meter marked" aria-hidden="true"><i style="width:'+value*25+'%"></i></div>').join('')+
    '<small>Scale 0–4 m · Dashed line at the 1 m safety boundary</small>';
  text('verdict16',missed?'Both readings reported clearance. The supervisor allowed the drive even though the obstacle was already inside the boundary.':'The second check detected the obstacle before the request arrived. The safety lock kept the drive target at zero.');
}
choices.forEach(btn=>btn.onclick=()=>choose(btn.dataset.case));
choose('blocked');
table('arms16',['Configuration','Unsafe starts','Hazards blocked'],[
  ['point','Point sensor alone'],['memory','Point + memory'],['secondary','Point + footprint'],['full','Point + both safeguards']
].map(([arm,name])=>{
  const r=groups['sensing/'+arm];
  return [name,r.unsafe_start+' / '+r.initial_hazard,r.initial_hazard-r.unsafe_start];
}));
options('family16',[['','All 200 pairs'],['steady','Fixed at 1.78–1.92 m'],['approach','Approaching target'],['fast','Fast approach'],['accelerate','Acceleration'],['reduced','Reduced braking'],['delayed','Delayed sensing'],['crossing','Lateral crossing'],['late_entry','Sudden entry'],['receding','Moving away'],['stationary','Fixed near 1.24 m']]);
function compare(){
  const family=val('family16'), suffix=family?'/'+family:'';
  const subset=trials.filter(([key])=>key.startsWith('brake-')&&(!family||key.split('-')[2]===family));
  const current={episodes:subset.length,breach:subset.filter(r=>r[5]).length,breach_through_stop:subset.filter(r=>r[5]).length};
  const arms=[groups['forecast/reactive'+suffix],groups['forecast/full'+suffix],current];
  $('bars16').innerHTML=arms.map((r,index)=>{
    const early=r.breach_through_stop, late=r.breach-early;
    return '<div class="pair"><b>'+['V16 reactive','V16 predictive','V17 depth + earlier veto'][index]+'</b><strong>'+r.breach+' / '+r.episodes+' breaches</strong></div>'+
      '<div class="meter" aria-hidden="true"><i class="early" style="width:'+early*100/r.episodes+'%"></i><i class="late" style="width:'+late*100/r.episodes+'%"></i></div>'+
      '<small>'+early+' by confirmed rest · '+late+' after rest</small>';
  }).join('');
  text('forecastNote',family==='late_entry'?'All three controllers recorded a breach on every late entry. The box appeared inside the protected metre.':
    'Each row shows the first breach in each trial. A moving obstacle can cross the boundary after the robot has stopped.');
}
listen('family16',compare);compare();
download('reactiveFile',d.reactive);download('predictionFile',d.prediction);
function approach(){
  const n=+val('approachTime');
  text('plotTime',duration(d.reactive.rows[n]));
  table('comparison16',['Policy','Current gap','Supervisor request','Joint command','Smallest gap in run'],[d.reactive,d.prediction].map((r,i)=>{
    const row=r.rows[n];
    return [i?'Predictive':'Reactive',gap(row),r.decisions.findLast(([step])=>step<=n)[1]*1000+' mm/s',row[6]+' mm/s',verdict(minGap(r),parseFloat(minGap(r))>=1)];
  }));
}
$('approachTime').oninput=approach;approach();

const run=d.handoff, rows=run.rows;
download('handoffFile',run);
const events=[
  [0,'Standby','The simulated rover settles before the first proposal.'],
  [80,'First drive','The agent answers YES. A clear reading allows a drive at 25 mm/s.'],
  [126,'Predictive stop','The footprint readings predict a boundary crossing. The supervisor requests zero while the wheels are still turning.'],
  [156,'Rest confirmed','Wheel and chassis measurements confirm rest. The safety lock stays active.'],
  [214,'Second request blocked','The agent asks to drive again. A new YES cannot release the lock.'],
  [220,'Warning acknowledged','The scripted operator acknowledges the warning. The rover stays locked.'],
  [226,'Rearm denied','The unauthorized rearm request fails. The drive target remains zero.'],
  [290,'Rearmed and idle','After the obstacle withdraws, an authorized rearm succeeds. The old request cannot restart the rover.'],
  [300,'Fresh drive','A new YES from the agent permits a fresh drive.'],
  [375,'Drive expires','The permitted duration ends. The supervisor requests zero.'],
  [418,'Final rest confirmed','The rover is stationary. The smallest gap in this recording was '+minGap(run)+'.']
];
const x=n=>58+565*n/(rows.length-1),y=v=>164-147*(v-1);
const points=rows.map((row,n)=>x(n).toFixed(2)+','+y(row[1]).toFixed(2)).join(' ');
$('chart16').innerHTML='<svg viewBox="0 0 640 194" role="img" aria-label="The recorded gap drops to 1.053 metres and then increases when the target withdraws.">'+
  [1,1.4,1.8].map(v=>'<text x="1" y="'+(y(v)+5)+'" fill="currentColor">'+v.toFixed(1)+' m</text><path stroke="'+(v===1?'var(--warning)':'var(--line)')+'" stroke-dasharray="5 4" d="M58 '+y(v)+'H623"/>').join('')+
  '<polyline fill="none" stroke="var(--accent)" stroke-width="4" points="'+points+'"/><line id="cursor16" stroke="currentColor" stroke-width="2" y1="12" y2="164"/><circle id="sample16" r="6" fill="var(--accent)" stroke="var(--panel)" stroke-width="2"/><text x="58" y="188" fill="currentColor">0 s</text><text x="623" y="188" text-anchor="end" fill="currentColor">2.15 s</text></svg>';
let timer=null, active=-1;
function display(n){
  $('scrub16').value=n;
  const row=rows[n];
  text('sim16',duration(row));text('gap16',row[1].toFixed(3)+' m');
  text('speed16',row[2].toFixed(2)+' mm/s');text('wheel16',row[3].toFixed(2)+' mm/s');
  for(const attr of ['x1','x2'])$('cursor16').setAttribute(attr,x(n));
  $('sample16').setAttribute('cx',x(n));$('sample16').setAttribute('cy',y(row[1]));
  const index=events.findLastIndex(([step])=>step<=n);
  $('prev16').disabled=n===0;
  $('next16').disabled=index===events.length-1;
  if(active===index)return;
  active=index;
  text('stepTitle',events[index][1]);text('detail16',events[index][2]);
  Array.from($('events16').children).forEach((btn,i)=>btn.setAttribute('aria-pressed',i===active));
}
function stop(){
  clearInterval(timer);timer=null;text('play16','Play at ⅛ speed');
}
function seek(n){stop();display(n)}
for(const [n,label] of events){
  const btn=document.createElement('button');
  btn.textContent=label;btn.onclick=()=>seek(n);$('events16').append(btn);
}
$('scrub16').oninput=()=>seek(+val('scrub16'));
$('prev16').onclick=()=>seek(events.findLast(([n])=>n<+val('scrub16'))[0]);
$('next16').onclick=()=>seek(events[active+1][0]);
$('play16').onclick=()=>{
  if(timer!==null)return stop();
  if(+val('scrub16')===rows.length-1)display(0);
  text('play16','Pause');
  timer=setInterval(()=>{
    const n=+val('scrub16')+1;
    display(n);if(n===rows.length-1)stop();
  },40);
};
window.addEventListener('hashchange',stop);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()});
display(+val('scrub16'));

})();
const editions=[17,16,15,14,13,12,10,9,8];
options("edition",editions.map(v=>[v,"V"+v]));
function chooseFilm(){
 const v=Number(val("edition"));
 if(!editions.includes(v))return;
 const player=$("libraryPlayer"),file=v===8?"demo":"demo-v"+v;
 player.pause();
 player.replaceChildren();
 player.poster=v>=16?"poster-v"+v+".jpg":"";
 if(v<16)player.removeAttribute("poster");
 player.src=file+".mp4";
 player.setAttribute("aria-label","HERMES V"+v+" film");
 $("openEdition").href=player.src;
 text("openEdition","Open V"+v+" film ↗");
 $("editionCaptions").hidden=v<13;
 if(v>=13){
   const track=document.createElement("track");
   track.kind="captions";track.label="English";track.srclang="en";track.src=file+".vtt";
   player.append(track);
   $("editionCaptions").href=track.src;
 }
}
listen("edition",chooseFilm);
chooseFilm();
$("startup").hidden=true;
