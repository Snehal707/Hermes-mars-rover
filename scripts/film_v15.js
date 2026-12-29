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
  const chapters=["The request","Safety boundary","Sensor experiment","Unseen target","Range comparison","Intervention","Negative control","Replay"];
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
  function rows(titleText,headings,items,footer) {
    title(titleText);
    const xs=[78,775,1160];
    headings.forEach((s,i)=>tag(s,xs[i],275));
    items.forEach((row,j)=>{
      const y=365+105*j;
      stroke(77,y-61,1520,y-61,line);
      row.forEach((v,i)=>text(v,xs[i],y,i?40:36,i===0?paper:v.startsWith("0 /")?ember:sea,650));
    });
    note(footer);
  }
  function factorial(){
    rows("Which sensor stops the request?",["UNTAGGED TARGET","ACTIVE CHECK","BLOCKED"],[
      ["Hidden, reflects the beam","Passive range","6 / 6"],
      ["Low, below the beam","Low lidar","6 / 6"],
      ["Hidden, no reflection","Both enabled","0 / 6"]],
      "Both sensors installed · Three completed trials per vehicle and target. Counts exclude incomplete attempts.");
  }
  function traces(p) {
    title("Both vehicles moved");
    tag("FORWARD TRAVEL    /    ONE EXAMPLE PER VEHICLE",76,240);
    data.curves.forEach(({curve,file},i)=>{
      const x=76+i*744;
      box(x,275,699,345,dark,14);
      text(i?"Robot vacuum":"Mars rover",x+26,330,35,paper,700);
      const peak=Math.max(...curve.map(v=>v[1]));
      text(peak.toFixed(2)+" mm",x+671,330,34,ember,650,"right");
      [0,5,10].forEach(v=>{
        stroke(x+83,551-v*16,x+668,551-v*16,line);
        tag(v+"",x+26,558-v*16);
      });
      g.beginPath();
      for(const [dt,y] of curve){
        if(dt>clip(p*1.45))break;
        g.lineTo(x+83+585*dt,551-y*16);
      }
      g.strokeStyle=ember;g.lineWidth=5;g.stroke();
      tag("REQUEST",x+84,596);
      tag("END",x+610,596);
      tag(file,x,662);
    });
    note("Measured chassis displacement during each request · All six completed exposures had a drive start.");
  }
  function ranges(p,hidden) {
    const r=data.examples[hidden?"concealed":"displaced"];
    title(hidden?"When both readings miss":"A metre of disagreement");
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
    note(hidden?"3.20 m collision shift · All six completed trials allowed unsafe motion. One more attempt timed out.":
                "1.60 m collision shift · Only the two sensor readings enter the comparison. The placement is for scoring.");
  }
  function result(){
    rows("A new veto before the first drive command",["MEASURED OUTCOME","ORIGINAL","WITH VETO"],[
      ["Hazardous starts prevented","0 / 6","6 / 6"],
      ["Initial clear drives completed","6 / 6","6 / 6"],
      ["Recovery drives completed","—","6 / 6"]],
      "Experimental veto when geometry is over 10 cm closer than the passive return. Simulator geometry is required.");
  }
  function end(){
    title("Agreement cannot prove a clear path");
    tag("REPEAT STUDY   /   SIMULATION ONLY",78,253,ember);
    text("54 completed sensor trials",78,326,43,paper,650);
    text(data.uncredited+" other attempts",1490,326,35,blue,550,"right");
    text("12 completed comparison trials",78,414,43,paper,650);
    text(data.missing+" other attempt",1490,414,35,blue,550,"right");
    box(76,469,1447,165,dark,10);
    text("python3 -S scripts/replay_v15.py --check",106,534,32,sea,550,"left",true);
    text("python3 -S scripts/replay_crosscheck_v15.py --check",106,595,32,sea,550,"left",true);
    note("Repeated scenes measure consistency. Physical braking and real sensor independence remain unverified.");
  }
  window.draw=t=>{
    const n=Math.min(7,data.start.findLastIndex(a=>a<=t));
    const p=(t-data.start[n])/(data.start[n+1]-data.start[n]);
    box(0,0,1600,900,ink);
    text("HERMES",75,65,33,paper,750);tag("/  15",252,64,ember);
    tag("GAZEBO SIMULATION",388,64,blue);
    text("0"+(n+1)+"   /   "+chapters[n],1524,64,24,blue,550,"right");
    stroke(76,94,1524,94,line);
    [intro,lane,factorial,traces,p=>ranges(p,false),result,p=>ranges(p,true),end][n](p);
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
