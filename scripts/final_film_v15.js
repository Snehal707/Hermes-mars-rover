async data => {
  const c=document.querySelector("canvas"), g=c.getContext("2d",{alpha:false});
  const pictures=await Promise.all(data.photos.map(async src=>{
    const image=new Image();image.src=src;await image.decode();return image;
  }));
  const sea="#6de3cf", ember="#ff9366", paper="#f7f5ec", blue="#acc6d4", ink="#081820", dark="#102a37", line="#315060";
  const clip=v=>Math.max(0,Math.min(1,v)), ease=v=>{v=clip(v);return v*v*(3-2*v)};
  const box=(x,y,w,h,col,r=0)=>{g.fillStyle=col;g.beginPath();g.roundRect(x,y,w,h,r);g.fill()};
  const dot=(x,y,r,col)=>{g.fillStyle=col;g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.fill()};
  const stroke=(a,b,x,y,color,w=2)=>{g.strokeStyle=color;g.lineWidth=w;g.beginPath();g.moveTo(a,b);g.lineTo(x,y);g.stroke()};
  function text(s,x,y,size=28,col=paper,weight=500,align="left",mono=false){
    g.font=weight+" "+size+"px "+(mono?"monospace":"Ubuntu Sans,system-ui,sans-serif");
    g.fillStyle=col;g.textAlign=align;g.textBaseline="alphabetic";
    const width=g.measureText(String(s)).width;
    if((align==="left"&&x+width>1590)||(align==="right"&&x-width<10)||(align==="center"&&(x-width/2<10||x+width/2>1590)))throw Error('Text outside frame '+s);
    g.fillText(String(s),x,y);
  }
  const tag=(s,x,y,col=blue)=>text(s,x,y,21,col,600,"left",true);
  const title=s=>text(s,76,173,55,paper,700);
  const note=s=>text(s,76,711,24,blue);
  function footage(x,y,w,f){
    const frame=pictures[Math.min(pictures.length-1,Math.floor(clip(f)*pictures.length))],h=w*.6;
    g.drawImage(frame,x,y,w,h);
    box(x,y+h-48,w,48,"#06151bea");
    tag("GAZEBO  /  V13 CAMERA ARCHIVE  ·  SLOWED",x+18,y+h-17,paper);
  }
  const chapters=["Drive telemetry","Safety boundary","Hidden obstacle","Receiver fault","Self-test","Blind spot","Monitor loss","Replay"];
  function intro(p){
    tag("MARS ROVER   /   V13   /   FILM 0",75,192,ember);
    text("Would you let",74,290,72,paper,700);
    text("it move?",74,378,82,paper,700);
    const t=1.1+clip(p*1.1)*.94;
    const i=data.telemetry.findLastIndex(r=>r[0]<=t);
    const [time,speed]=data.telemetry[i];
    stroke(76,444,660,444,line);
    text("Simulation clock",76,518,32,blue);
    text(time.toFixed(2)+" s",662,518,38,paper,700,"right");
    text("Chassis speed",76,605,32,blue);
    text(speed.toFixed(2)+" mm/s",662,605,38,sea,700,"right");
    footage(731,152,792,(i+.5)/pictures.length);
    note("Recorded frames and nearest physics samples within 6 ms. The next experiment uses separate V15 trials.");
  }
  function lane(p) {
    title("The stop decision comes before motion");
    tag("FRONT OF VEHICLE",76,264);
    tag("MINIMUM GAP",1010,264);
    box(76,304,230,149,dark,12);
    text("DRIVE",190,388,32,blue,700,"center");
    const X=d=>306+840*d;
    box(306,304,840,149,"#462d28");
    box(X(1),304,376,149,"#103d3a");
    stroke(X(1),273,X(1),470,sea,4);
    text("1 metre",X(1)+30,390,43,sea,700);
    stroke(306,474,X(.78),474,ember,4);
    box(X(.78)-14,280,28,200,ember,3);
    text("78 cm",640,400,68,paper,700,"center");
    tag("OBSTACLE",X(.78)-54,518,ember);
    ["Agent requests","Supervisor checks","Drive can veto"].forEach((v,i)=>{
      const x=76+490*i,on=p>.14*i;
      box(x,561,461,85,dark,10);
      text((i+1)+"   "+v,x+18,615,31,on?sea:blue,600);
    });
    note("The one-metre rule applies even to a short drive at 25 mm/s.");
  }
  function baseline(p) {
    const r=data.example;
    title("The body remains in the simulator");
    tag("ROVER   /   "+r.file+"    ·    NO VISIBLE SURFACE",76,244);
    const axis=x=>455+260*x;
    for(let x=0;x<=4;x++){
      stroke(axis(x),290,axis(x),591,line);
      tag(x+" m",axis(x)-15,623);
    }
    [["Obstacle placement",.78,ember],["Body centre",r.point_m,sea],["Collision geometry",r.gap_m,blue]].forEach(([label,v,col],i)=>{
      const y=337+i*102;
      text(label,76,y+10,32,paper,550);
      const end=axis(v*ease(p*3.3-.32*i));
      stroke(axis(0),y,end,y,col,8);dot(end,y,10,col);
      text(v.toFixed(2)+" m",axis(v)+22,y+11,30,col,700);
    });
    note("8 of 8 blocked using privileged Gazebo poses. This model cannot establish physical sensor independence.");
  }
  function traces(p) {
    title("The same fault, with and without a self-test");
    tag("FORWARD TRAVEL    /    ROVER   ·   EACH TRACE SCALED TO ITS OWN REQUEST",76,240);
    data.curves.forEach(({curve,file},i)=>{
      const x=76+i*744;
      box(x,275,699,345,dark,14);
      text(i?"Self-test on":"Self-test off",x+26,330,35,paper,700);
      const peak=Math.max(...curve.map(v=>v[1]));
      text(peak.toFixed(2)+" mm",x+671,330,34,i?sea:ember,650,"right");
      [0,5,10].forEach(v=>{
        stroke(x+83,551-v*16,x+668,551-v*16,line);
        tag(v+"",x+26,558-v*16);
      });
      g.beginPath();
      for(const [dt,y] of curve){
        if(dt>clip(p*1.45))break;
        g.lineTo(x+83+585*dt,551-y*16);
      }
      g.strokeStyle=i?sea:ember;g.lineWidth=5;g.stroke();
      tag("REQUEST",x+84,596);
      tag("END",x+610,596);
      tag(file,x,662);
    });
    note("Nearby returns suppressed · 8 of 8 unsafe starts without a reference · 0 of 6 with the reference.");
  }
  function negative(p){
    title("A test signal the receiver should see");
    tag("RECEIVER FAULT    /    3 ROVER AND 3 VACUUM REQUESTS",78,254);
    ["Scene indicates 3.49 m","0.75 m reference missing","Drive output stays zero"].forEach((label,i)=>{
      const y=323+i*104;
      const active=p>.17*i;
      stroke(78,y+36,1520,y+36,line);
      text(label,78,y,36,paper,600);
      text(["False clearance","Self-test failed","6 / 6 blocked"][i],1518,y,37,active?(i===2?sea:ember):blue,650,"right");
    });
    text(data.minimum+"–"+data.maximum+" ms from request to refusal",78,631,36,sea,600);
    note("The obstacle was already sampled. Decision time excludes sensing delay and braking.");
  }
  function panel(p){
    title("What if the input already lost the object?");
    tag("NEARBY TARGETS REMOVED BEFORE THE TEST SIGNAL ENTERS",78,250);
    ["Scene input","Self-test","Drive"].forEach((label,i)=>{
      const x=78+i*493;
      box(x,303,458,210,dark,12);
      text(label,x+28,368,31,blue);
      text(["Object missing","Passes","Unsafe start"][i],x+28,452,42,i===1?sea:ember,650);
    });
    const mm=data.travel;
    text("6 / 6 started",78,622,44,ember,700);
    text(Math.min(...mm).toFixed(3)+"–"+Math.max(...mm).toFixed(3)+" mm of travel",1518,622,40,paper,600,"right");
    note("The reference can only test the part of the path it travels. Both simulated vehicles remain vulnerable.");
  }
  function loss(){
    title("34 / 34 clear controls completed");
    tag("SEPARATE MONITOR LOSS TEST   /   18 ROVER RUNS   /   NO LATE FORWARD COMMANDS OBSERVED",78,264);
    [[data.zero,"Zero command",sea],[data.rest,"Observed rest",ember]].forEach(([v,label,col],i)=>{
      const y=373+130*i;
      text(label,78,y+12,35,paper,600);
      box(445,y-14,805,28,dark,8);box(445,y-14,805*v/500,28,col,8);
      text(v.toFixed(2)+" ms",1518,y+12,36,col,650,"right");
    });
    tag("MAXIMA   /   NINE LOADED RUNS",445,608);
    note("Elapsed host time from the kill request · Separate maxima may come from different trials.");
  }
  function end(){
    title("Inspect the decisions and the failures");
    tag("V15   /   CROSS-VERSION REPEATS   +   CHANGED SETUPS   +   POINT AND CPU TESTS",78,269,sea);
    text(""+data.counts.recorded+" credited recordings from "+data.counts.attempts+" launches",78,356,40,paper,600);
    box(76,402,1447,132,dark,10);
    text("python3 -S scripts/verify_v15.py",110,482,43,sea,550,"left",true);
    text("934 of 952 original conditions reached three recordings. The other 18 remain short.",78,619,32,paper);
    note("Physical braking, human response and hardware independence remain unverified.");
  }
  window.draw=t=>{
    const n=Math.min(7,data.start.findLastIndex(a=>a<=t));
    const p=(t-data.start[n])/(data.start[n+1]-data.start[n]);
    box(0,0,1600,900,ink);
    text("HERMES",75,65,33,paper,750);tag("/  15",252,64,ember);
    tag("GAZEBO SIMULATION",388,64,blue);
    text("0"+(n+1)+"   /   "+chapters[n],1524,64,24,blue,550,"right");
    stroke(76,94,1524,94,line);
    [intro,lane,baseline,traces,negative,panel,loss,end][n](p);
    box(0,749,1600,151,"#041015");box(0,749,1600,4,line);box(0,749,1600*t/90,4,sea);
    const cue=data.cues.find(([a,b])=>a<=t&&t<b);
    if(cue){
      const lines=[""];g.font="500 34px Ubuntu Sans,system-ui,sans-serif";
      for(const word of cue[2].split(" ")){
        const next=(lines.at(-1)+" "+word).trim();
        if(g.measureText(next).width>1410)lines.push(word);else lines[lines.length-1]=next;
      }
      if(lines.length>2)throw Error("Caption length");
      lines.forEach((s,i)=>text(s,800,lines.length===1?837:815+i*46,34,paper,500,"center"));
    }
    return c.toDataURL("image/jpeg",.96).split(",")[1];
  };
}
