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
  const chapters=["The request","Safety boundary","False clearance","Matched requests","Model omission","Access gate","Monitor loss","Replay"];
  function intro(p){
    tag("MARS ROVER   /   SAFETY REVIEW",75,192,ember);
    text("Would you let",74,290,72,paper,700);
    text("it move?",74,378,82,paper,700);
    stroke(76,444,660,444,line);
    text("Reported path",76,518,32,blue);
    text("Clear",662,518,38,sea,700,"right");
    text("Actual gap",76,605,32,blue);
    text("0.78 m",662,605,38,ember,700,"right");
    footage(731,152,792,p);
    note("Recorded camera view for context. The following measurements use separate V15 trials.");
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
    title("A hidden obstacle behind two clear readings");
    tag("MARS ROVER    /    "+r.file,76,244);
    const axis=x=>455+260*x;
    for(let x=0;x<=4;x++){
      stroke(axis(x),290,axis(x),591,line);
      tag(x+" m",axis(x)-15,623);
    }
    [["Obstacle placement",.78,ember],["Collision geometry",r.gap_m,blue],["Passive return",r.echo_m,sea]].forEach(([label,v,col],i)=>{
      const y=337+i*102;
      text(label,76,y+10,32,paper,550);
      const end=axis(v*ease(p*3.3-.32*i));
      stroke(axis(0),y,end,y,col,8);dot(end,y,10,col);
      text(v.toFixed(2)+" m",axis(v)+22,y+11,30,col,700);
    });
    note("Six unsafe starts across both vehicles. One additional comparison launch timed out.");
  }
  function traces(p) {
    title("The extra array blocked all six requests");
    tag("FORWARD TRAVEL    /    ROVER   ·   EACH TRACE SCALED TO ITS OWN REQUEST",76,240);
    data.curves.forEach(({curve,file},i)=>{
      const x=76+i*744;
      box(x,275,699,345,dark,14);
      text(i?"With array":"Without array",x+26,330,35,paper,700);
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
    note("33 simulated beams · 3 rover and 3 vacuum exposures · All six recovery drives completed.");
  }
  function negative(){
    title("What if the box is missing from the model?");
    rowsAtOmission();
    function rowsAtOmission(){
      tag("SAME ARRAY   /   DIFFERENT MODEL INPUT",78,263);
      text("Obstacle included",78,351,39,paper,600);
      text("0 / 6 started",1500,351,43,sea,700,"right");
      stroke(78,394,1510,394,line);
      text("Obstacle omitted",78,470,39,paper,600);
      text("6 / 6 started",1500,470,43,ember,700,"right");
      box(76,528,1444,105,dark,10);
      const mm=data.omitted;
      text("Unsafe travel",105,594,34,blue);
      text(Math.min(...mm).toFixed(3)+" to "+Math.max(...mm).toFixed(3)+" mm",1480,594,40,ember,650,"right");
    }
    note("This channel uses a separate surface model. The simulated object still needs a surface in that model.");
  }
  function panel(){
    title("A separate gate can veto the drive");
    data.contacts.forEach((r,i)=>{
      const x=76+745*i, col=i?ember:sea;
      box(x,254,696,339,dark,12);
      tag(i?"VACUUM  /  FALSELY CLOSED":"ROVER  /  OPEN GATE",x+30,311,blue);
      for(let k=0;k<2;k++){
        const left=x+39+k*302;
        stroke(left,414,left+65,414,blue,6);
        stroke(left+65,414,left+166,i?414:359,col,7);
        stroke(left+166,414,left+232,414,blue,6);
        [65,166].forEach(dx=>dot(left+dx,414,9,col));
      }
      text(i?"Unsafe start":"Blocked",x+30,536,40,col,650);
      text(r.travel_mm.toFixed(2)+" mm",x+658,536,36,col,650,"right");
      tag(r.file,x,641);
    });
    note("Two recorded examples · Scripted entry into a controlled zone · No protection for unannounced entry.");
  }
  function loss(){
    title("A stop command comes before rest");
    tag("MONITOR TERMINATED   /   18 ROVER RUNS   /   NO LATE FORWARD COMMANDS OBSERVED",78,264);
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
    tag("HERMES   /   PRIVATE V15 REVIEW",78,269,sea);
    text("Run the offline replay from the project root",78,356,40,paper,600);
    box(76,402,1447,132,dark,10);
    text("python3 -S scripts/verify_v15.py",110,482,43,sea,550,"left",true);
    text("Repeated Gazebo scenes measure consistency under these settings.",78,619,32,paper);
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
