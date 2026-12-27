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
  const cmp=(body,kind,v=14)=>data.pairs['pair_'+body+'_'+kind+'_'+v];
  const chapters=['The decision','Permission to move','Fault injection','Mars rover','Indoor vacuum','Shared failure','Braking distance','Sudden obstacles','Reproduce the study'];
  function footage(x,y,w,f){
    const frame=pictures[Math.min(pictures.length-1,Math.floor(clip(f)*pictures.length))],h=w*.6;
    g.drawImage(frame,x,y,w,h);
    box(x,y+h-48,w,48,"#06151bea");
    tag("GAZEBO  /  V13 CAMERA ARCHIVE  ·  SLOWED",x+18,y+h-17,paper);
  }
  function intro(p){
    footage(739,135,785,p);
    tag("MARS ROVER   /   SIMULATION",76,188,ember);
    text("Would you let",74,290,72,paper,700);
    text("it move?",74,377,83,paper,700);
    const verdicts=['Range estimate','Collision model'];
    verdicts.forEach((s,j)=>{
      const y=467+j*72;
      text(s,78,y,30,blue);text("2.38 m",638,y,32,sea,600,'right');
      stroke(76,y+20,638,y+20,line);
    });
    if(p>.53)text("Actual target     0.78 m",77,630,38,ember,700);
    note("V14 test scenario   /   The two checks share the same incorrect world model.");
  }
  function gate(p){
    title("A drive request needs permission.");
    const names=["AI request","Safety supervisor","Drive interlock"];
    const labels=["Move forward","Check the path","Verify the ticket"];
    const info=["25 mm/s  ·  scripted","Sensor age and clearance","Wheel and chassis feedback"];
    names.forEach((v,i)=>{
      let x=76+i*496,active=p>.1+.26*i;
      box(x,254,453,297,dark,14);box(x,254,453,5,active?sea:line);
      tag("0"+(i+1)+"  /  "+v.toUpperCase(),x+24,312,active?sea:blue);
      text(labels[i],x+24,397,36,paper,700);text(info[i],x+24,453,24,blue);
      if(i<2)text("→",x+474,414,35,blue,500,'center');
    });
    box(76,590,1448,66,"#1d3842",8);
    text("Any veto keeps motion locked. Acknowledgement and rearm alone cannot start a drive.",102,633,28);
    note("HERMES   /   Straight forward motion in private Gazebo worlds under Mars gravity.");
  }
  function range(p){
    title("One obstacle. Two different distances.");
    const x=120, y=458, scale=476, truth=cmp('rover','low_shifted'),a=x+truth.target_m*scale, b=x+truth.collision_m*scale;
    box(x,244,scale,340,"#492d27",9);box(x+scale,244,scale*1.82,340,dark,9);
    for(let i=0;i<=11;i++){
      const pos=x+i*.25*scale;
      stroke(pos,562,pos,595,line);
      if(!(i%2))text((i*.25).toFixed(1)+" m",pos,630,22,blue,500,'center',true);
    }
    stroke(x,562,x+scale*2.82,562,blue,2);
    stroke(x+scale,244,x+scale,562,ember,3);
    tag("PROTECTED   /   1.00 m",x+20,285,ember);
    tag("DISTANCE FROM FRONT",x+scale+27,285,blue);
    box(x-44,382,44,140,paper,5);text("Rover",x+18,456,29,paper,600);
    box(a,y-30,38,102,ember,5);
    text("0.78 m",a+18,397,40,ember,700,'center');
    text("Target",a+18,347,24,paper,500,'center');
    let f=ease((p-.22)/.31),pos=a+(b-a)*f;
    g.setLineDash([10,7]);g.lineWidth=4;g.strokeStyle=sea;g.strokeRect(pos,y-30,38,102);g.setLineDash([]);
    if(f>.8){
      text("2.38 m",b+20,397,40,sea,700,'center');
      text("Collision model",b+20,347,24,paper,500,'center');
      stroke(a+65,477,b-25,477,blue,2);text("+1.60 m",865,460,31,blue,700,'center');
    }
    note("Test setup   /   The visible surface stays in place while its collision shape moves.");
  }
  function comparison(body,p){
    let a=cmp(body,"low_shifted",13),b=cmp(body,"low_shifted");
    title(body==="rover"?"The first 8 millimetres matter.":"Same hazard, smaller vehicle.");
    const x=76,y=227;
    box(x,y,694,424,dark,12);tag("V13   /   MOVEMENT RECORDED",x+29,y+45,ember);
    const t=clip((p-.04)/.36)*a.curve.at(-1)[0],samples=a.curve.filter(d=>d[0]<=t);
    text(samples.at(-1)[1].toFixed(3)+" mm",x+26,y+136,67,ember,700);
    for(let i=0;i<=3;i++)stroke(x+32,y+196+i*51,x+650,y+196+i*51,line);
    const X=t=>x+32+t*618/a.curve.at(-1)[0],Y=m=>y+349-151*m/a.forward_mm;
    samples.forEach(([t,m],i)=>{if(i)stroke(X(samples[i-1][0]),Y(samples[i-1][1]),X(t),Y(m),ember,5)});
    dot(X(samples.at(-1)[0]),Y(samples.at(-1)[1]),7,ember);
    text("Request",x+31,y+389,22,blue);text(a.curve.at(-1)[0]+" ms  /  simulation",x+650,y+389,22,blue,500,'right');
    box(797,y,727,424,dark,12);tag("V14   /   LOW LIDAR",828,y+45,sea);
    const cx=1158,cy=568;
    g.save();g.beginPath();g.rect(820,390,675,199);g.clip();
    b.rays.forEach((r,i)=>{
      const ang=-1.12+i*2.24/120, u=cx+Math.sin(ang)*r*157,v=cy-Math.cos(ang)*r*157;
      if(i>120*ease((p-.31)/.34))return;
      stroke(cx,cy,u,v,r<1?"#ff946777":"#6de3cf45",1.6);
      dot(u,v,r<1?4:2,r<1?ember:sea);
    });g.restore();dot(cx,cy,9,sea);
    if(p>.48)text("Start blocked",824,359,59,sea,700);
    else text("121 laser rays",824,359,55,blue,600);
    text("Clearance estimate  "+b.optical_m.toFixed(3)+" m",828,616,26,paper);
    note((body==="rover"?"Mars rover   /   3.721 m/s²":"Indoor vacuum   /   9.81 m/s²")+"     ·     Measured forward travel and a scan from the matched V14 decision.");
  }
  function hidden(p){
    title("When the target disappears from view");
    const tagOn=p>.44;
    for(const [i,body] of ["rover","vacuum"].entries()){
      const row=cmp(body,"both_missing"), t=data.pairs[body+"_tag"], x=76+i*736;
      box(x,225,711,426,dark,12);
      tag(i?"INDOOR VACUUM":"MARS ROVER",x+30,279);
      text("Without tag",x+30,351,31);
      text(row.forward_mm.toFixed(3)+" mm moved",x+30,426,53,ember,700);
      stroke(x+30,465,x+680,465,line);
      if(tagOn){
        text("Tag range   "+t.tag_m.toFixed(3)+" m",x+30,525,29,blue);
        text(t.starts?"Started":"Start blocked",x+30,600,50,sea,700);
      }else text("Hidden surface  ·  incorrect geometry",x+30,553,29,blue);
    }
    note("The cooperative range signal uses simulated endpoints. An ordinary rock has no transmitter.");
  }
  function bench(p){
    title("Double the speed. About four times the travel.");
    tag("V11 FIXED-TARGET BENCH    /    ROVER    /    DECELERATION  0.25 m/s²",78,232,ember);
    data.brake.forEach((r,i)=>{
      const v=(i+1)*25,y=290+i*64,col=i===2?sea:i===5?ember:"#7995a2",w=r.from_veto_mm*22;
      text(v+" mm/s",248,y+20,27,paper,600,"right",true);
      box(282,y,996,23,dark,5);box(282,y,w*ease((p-.12-i*.08)/.26),23,col,5);
      text(r.from_veto_mm.toFixed(3)+" mm",1518,y+20,26,col,600,"right",true);
    });
    note("Veto to measured rest   /   Separate bench only. The V14 operating controller refused 150 mm/s.");
  }
  function insert(p){
    title("Did the rover and vacuum keep a metre clear?");
    const gs=[1.02,1.01,1.002,1];
    gs.forEach((gap,i)=>{
      const x=76+i*367;
      tag(gap.toFixed(3)+" m REQUEST",x+8,264);
      for(let j=0;j<4;j++){
        const speed=j%2?.025:.015, body=j>=2?"vacuum":"rover";
        const r=data.motion.find(d=>d.profile===body&&d.gap===gap&&d.speed===speed);
        const y=287+j*75,ok=r.min_m>=1;
        box(x,y,346,63,dark,7);
        if(p<.055*(i*3+j))continue;
        box(x,y,6,63,ok?sea:ember);
        text(body==="rover"?"R":"V",x+22,y+41,24,blue,700);
        text((speed*1000).toFixed(0),x+61,y+41,22,blue,500,"left",true);
        text(r.min_m.toFixed(6)+" m",x+325,y+41,26,ok?sea:ember,700,"right",true);
      }
    });
    text("12 held the boundary",77,651,38,sea,700);
    text("4 already inside at first observation",1522,651,35,ember,650,"right");
    note("R = rover    V = vacuum    /    Speed in mm/s    /    Cells show minimum recorded clearance.");
  }
  function outro(p){
    title("Check the evidence yourself.");
    tag("V14   /   BOTH VEHICLES",76,249,ember);
    const s=data.summary;
    [[s.untagged_blocked,s.untagged_exposures,"Untagged hazards blocked"],[s.confirmed,s.controls,"Safe requests completed"],[s.held,s.insertions,"Insertions holding 1 m"]].forEach(([n,d,label],i)=>{
      const x=76+i*495;
      text(n+" / "+d,x,354,67,paper,700);text(label,x,406,28,blue);
    });
    box(76,470,1448,108,dark,10);
    text("python3 scripts/replay.py",112,541,45,sea,600,"left",true);
    text(s.completed+" finished recordings   ·   "+s.incomplete+" incomplete attempts retained",78,645,31);
    note("Simulation only   /   No physical braking or human response time was measured.");
  }
  window.draw=t=>{
    const n=Math.min(8,data.start.findLastIndex(a=>a<=t)),start=data.start[n],p=(t-start)/(data.start[n+1]-start);
    box(0,0,1600,900,ink);
    text("HERMES",75,65,33,paper,750);tag("/  14",241,64,ember);
    tag("GAZEBO SIMULATION",382,64,blue);
    text("0"+(n+1)+"   /   "+chapters[n],1524,64,24,blue,550,'right');
    stroke(76,94,1524,94,line);
    [intro,gate,range,p=>comparison("rover",p),p=>comparison("vacuum",p),hidden,bench,insert,outro][n](p);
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
