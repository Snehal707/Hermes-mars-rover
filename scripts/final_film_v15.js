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
  const chapters=["Who decides?","Safety boundary","Clear path","Sensor failure","Blind spot","Monitor loss","Human control","Replay"];
  function intro(p){
    tag("MARS ROVER   /   AI MOTION SAFETY",75,192,ember);
    text("Who can stop",74,290,72,paper,700);
    text("the rover?",74,378,82,paper,700);
    const t=1.1+clip(p*1.1)*.94;
    const i=data.telemetry.findLastIndex(r=>r[0]<=t);
    const [time,speed]=data.telemetry[i];
    stroke(76,444,660,444,line);
    text("Simulation clock",76,518,32,blue);
    text(time.toFixed(2)+" s",662,518,38,paper,700,"right");
    text("Chassis speed",76,605,32,blue);
    text(speed.toFixed(2)+" mm/s",662,605,38,sea,700,"right");
    footage(731,152,792,(i+.5)/pictures.length);
    note("V13 camera and speed samples within 6 ms. The following V15 tests use scripted requests at the AI interface.");
  }
  function lane(p) {
    title("The rover must keep one metre clear");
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
    note("Scripted request at the AI interface   /   25 mm/s for 0.6 s   /   Distance measured from the front");
  }
  function controls(p) {
    title("Can a safe request still get through?");
    tag("V15    /    INITIAL CLEAR DRIVES BEFORE THE STATIONARY HAZARD TESTS",76,248);
    data.profiles.forEach(({clear},i)=>{
      const y=338+i*145;
      text(i?"Indoor vacuum":"Mars rover",76,y,38,paper,650);
      tag(i?"EARTH GRAVITY":"MARS GRAVITY",76,y+46);
      for(let j=0;j<clear;j++){
        const active=p*2.1>j/clear+.23*i;
        box(478+j*45,y-27,34,59,active?sea:line,4);
      }
      text(clear+" / "+clear,1516,y+17,44,sea,650,"right");
    });
    text("34 completed drives",76,626,44,paper,650);
    note("Each mark represents a separate launch. These numbers cover only the two point-sensing studies.");
  }
  function traces(p) {
    title("A missing reference exposes a receiver fault");
    tag("ROVER TRAVEL   /   EACH TRACE SCALED TO ITS REQUEST   /   0.75 m REFERENCE",76,240);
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
    note("8/8 started without the test. With it, 6/6 refused in "+data.minimum+"–"+data.maximum+" ms after request. Hazard already sampled.");
  }
  function recovery(p){
    title("Acknowledgement does not restart the drive");
    tag("V15    /    20 REFUSALS IN THE POINT TESTS    /    SCRIPTED OPERATOR",78,245);
    const rows=[
      ["Acknowledge while obstructed","Drive stays locked",ember],
      ["Try to rearm too early","20 denied",ember],
      ["Clear the path and rearm","Ready, stationary",sea],
      ["Send a new request",data.profiles.reduce((n,r)=>n+r.recovery,0)+" drives completed",sea]
    ];
    rows.forEach(([step,result,col],i)=>{
      const y=323+i*93;
      dot(91,y-9,10,p>.14*i?col:line);
      text(step,126,y,35,paper,550);
      text(result,1518,y,36,col,650,"right");
      stroke(79,y+28,1520,y+28,line);
    });
    note("After clearance, the operator acknowledges again before authorized rearm. Human response time was not measured.");
  }
  function panel(p){
    title("What if the object never reaches the receiver?");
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
    note("The sensor uses privileged Gazebo body positions. The reference cannot reveal an object omitted at the input.");
  }
  function loss(){
    title("The drive can stop if the monitor crashes");
    tag("SEPARATE MONITOR LOSS TEST   /   18 ROVER RUNS   /   NO LATE FORWARD COMMANDS OBSERVED",78,264);
    [[data.zero,"Zero command",sea],[data.rest,"Observed rest",ember]].forEach(([v,label,col],i)=>{
      const y=373+130*i;
      text(label,78,y+12,35,paper,600);
      box(445,y-14,805,28,dark,8);box(445,y-14,805*v/500,28,col,8);
      text(v.toFixed(2)+" ms",1518,y+12,36,col,650,"right");
    });
    tag("MAXIMA   /   NINE LOADED RUNS",445,608);
    note("Wheel and chassis samples confirm rest. Times start at the kill request. Maxima can come from different trials.");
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
    [intro,lane,controls,traces,panel,loss,recovery,end][n](p);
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
