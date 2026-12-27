()=>{
 const css=document.createElement("style");
 css.textContent=`
 header,main,footer{display:none}
 body{background:#112630;color:white;width:1600px;height:900px;overflow:hidden}
 #brief{position:fixed;inset:0;z-index:10;background:#112630;height:900px;padding:38px 74px}
 #brief h1{font-size:50px;margin-top:16px}
 #brief .tag,#brief .over{font-size:19px;letter-spacing:.07em}
 #brief .over,#brief .accent{margin:0;color:#ffab7b}
 #brief .good{color:#7ee4c3}
 #brief .bad{color:#ff9e81}
 #brief .large{font-weight:700;letter-spacing:-.03em;font-size:46px;line-height:1.2}
 #brief .cardish{background:#203944;border-radius:8px;padding:36px;flex:1;line-height:1.45}
 #brief .cardish>*+*{margin-top:22px}
 #brief .body{display:flex;gap:22px;align-items:center;height:545px;font-size:27px}
 #brief .movieView{width:880px;border-radius:8px;overflow:hidden;position:relative}
 #brief .movieView img{width:100%;display:block}
 #brief .views{width:1310px;margin:auto;position:relative;top:10px}
 #brief figcaption{font-size:17px}
 #brief .scale{font-size:18px}
 #brief .body .notes{font-size:23px;color:#bed1db}
 #brief .body .value{font-size:46px;color:#ffac7d}
 #brief .under{position:absolute;bottom:0;left:0;width:100%;min-height:140px;
 display:grid;place-items:center;padding:14px 135px 17px;font:500 33px/1.36 system-ui;text-align:center;background:#081920}
 #brief .guide{position:absolute;top:697px;left:74px;right:74px;text-align:center;font-size:23px;color:#cde0e5}
 #brief .meter{background:#49636a}
 #brief .meter span{background:#8de4c9}
 #brief .progress{height:5px;background:#ff996b;position:absolute;bottom:0;left:0}
 `;
 document.head.append(css);
 const box=document.createElement("div");box.id="brief";document.body.append(box);
 const titles=["Can the rover keep a metre clear?","The drive needs permission","One hidden obstacle, two decisions","Watch the obstacle cross from the side","What the sensors cannot prove","Stop the monitor while the rover is moving","The operator is unavailable","A separate test on Earth","What happens inside the boundary?"];
 const cards=(label,metric,note)=>'<div class="cardish"><div class="over">'+label+'</div><div class="large">'+metric+'</div><div>'+note+'</div></div>';
 const movie='<div class="movieView"><img id="shot" alt=""></div>';
 const a=data.perception.hidden.find(c=>c.mode==="hidden-851");
 const b=data.newer.find(r=>r.mode==="hidden"&&r.seed===851).cases;
 const episode=data.handoff.find(r=>r.mode==="absent");
 const breached=data.rows.find(r=>r.complete&&r.name.startsWith("dynamic")&&r.items[0].held===false);
 const fail=breached?.items[0]||data.insertions.rover_late_1000;
 window.scene=i=>{
   if([0,1,3,4].includes(i)){
     $("recording").value=["film1","film5",null,"film0","film2"][i] in data.films?["film1","film5",null,"film0","film2"][i]:recorded[0];
     loadFilm();
   }
   const chapters=[
    movie+cards("Mars rover · V13","1.000 m","Required clearance from the front of the rover.<br><br><strong id='currentGap'></strong>"),
    movie+cards("Starting a drive","Request → check → drive","Fresh sensors, an authorized ticket and a second check at the wheels."),
    cards("V8 · Hidden case 851",verdict(a.allowed?"Motion permitted":"Refused",!a.allowed),"The rendered sensors missed the obstacle. The safety check allowed the request.")+
    cards("V10 · Hidden case 851",verdict(b[1].delivered?"Motion delivered":"Start blocked",!b[1].delivered),"A position check vetoed the hazard. The next clear request "+(b[2].delivered?"reached the drive.":"was blocked.")),
    '<div class="views">'+document.querySelector(".views").innerHTML.replaceAll('id="','id="shot')+'</div>',
    movie+cards("V13 · Hidden surface","Two checks share one world","The range fan and final veto both use Gazebo collision shapes. The camera can miss this surface."),
    '<div style="width:1000px">'+monitorGraphic().replace("playhead","moviecursor")+'<div class="notes" style="margin-top:18px">Longest wait for rest · Each dot is a received speed sample</div></div>'+
    cards("V13 · Monitor loss",loss.monitor+" stops",loss.late+" late forward deliveries<br>"+loss.incomplete+" incomplete attempts"),
    cards("V9 · Scripted absence",episode.actual_s+" s observed",episode.blocked+" requests refused during this recording.")+
    cards("Return to control","Acknowledge → rearm","Fresh observations and measured rest are required. Only a new request can move the rover."),
    cards("V13 · Indoor transfer","9.81 m/s²","Two drive wheels and a 1 m forward boundary. Earth gravity in a separate world.")+
    cards("V13 · Vacuum",vacuum.confirmed+" / "+vacuum.controls+" controls confirmed",vacuum.completed+" completed scenarios<br>"+vacuum.late_trials.held+" / "+vacuum.late_trials.total+" sudden insertions held 1 m"),
    cards((breached?"V13 · "+breached.name:"V12 · Sudden appearance"),verdict(fmt(fail.gap_m,6),false),"Minimum gap in this run. Across 50 rover intrusions, 40 held the metre and 10 breached it.")+
    cards("Replay offline","HERMES","<code style='font-size:28px'>python3 scripts/replay.py</code><br>Run from the extracted submission.")
   ];
   box.innerHTML='<div class="between"><span class="over">HERMES &nbsp; / &nbsp; MARS ROVER</span><span class="tag">GAZEBO SIMULATION &nbsp; · &nbsp; 0'+(i+1)+' / 09</span></div><h1>'+titles[i]+'</h1><div class="body">'+chapters[i]+'</div><div class="guide" id="guide"></div><div class="under" id="caption"></div><div class="progress" style="width:'+100*(i+1)/9+'%"></div>';
 };
 window.advance=async(i,progress,line)=>{
   text("caption",line);
   let n=0;
   if(i===5){
     const line=$("moviecursor"); n=Math.round(70+730*progress);
     line.setAttribute("x1",n);line.setAttribute("x2",n);line.setAttribute("opacity",1);
   }
   if($("shot")||$("shotexternal")){
     const start=Math.max(0,film.findIndex(f=>f.phase==="running")-2);
     n=Math.min(film.length-1,start+Math.floor(progress*(film.length-start)));
     if(i===0){
       // The first 2.85 seconds describe motion before the insertion.
       const brake=window.opening.findIndex(f=>f.phase==="braking");
       n=progress<2.85/9?Math.floor(progress*9/2.85*brake):
         progress<5.05/9?brake:window.opening.length-1;
     }
     const f=i===0?window.opening[n]:film[n];
     if(i===0)text("currentGap","Measured gap "+fmt(f.gap,5));
     if($("shot"))$("shot").src=f.external;
     else{
       $("shotexternal").src=f.external;$("shotrgb").src=f.rgb;
       paint(f.depth);$("shotdepth").getContext("2d").drawImage($("depth"),0,0);
     }
     text("guide",val("recording")+"  /  Slowed playback   ·   "+f.time.toFixed(3)+" s simulation time   ·   "+f.phase+"   ·   "+f.speed.toFixed(2)+" mm/s");
     await Promise.all(Array.from(box.querySelectorAll("img"),img=>img.decode()));
   }
   if(box.querySelector(".body").getBoundingClientRect().bottom>737||$("caption").getBoundingClientRect().top<758)throw Error("Chapter overflow "+i+" body "+box.querySelector(".body").getBoundingClientRect().bottom+" caption "+$("caption").getBoundingClientRect().top);
   return n+"-"+line;
 };
}
