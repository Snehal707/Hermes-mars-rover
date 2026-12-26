({exterior, pair, close, control, missed}) => {
  // Only presentation. All actions and decision readings remain in the real app.
  const style = document.createElement("style");
  style.textContent = `
  #narrative,#cut {color:#f8fbff;background:#0b1118;font:24px/1.38 system-ui,sans-serif}
  #narrative {display:flex;align-items:center;gap:36px;min-height:162px;padding:15px 6%;border-bottom:2px solid #344253;background:linear-gradient(105deg,#192837,#0d151e)}
  #narrative img{height:132px;width:176px;object-fit:cover;border-radius:9px}
  #narrative h2 {font-size:34px;line-height:1.15;font-weight:760;letter-spacing:-.03em;margin:4px 0}
  #narrative p{color:#d0dbe8;font-size:21px}
  #narrative small,#cut small {display:block;color:#ffad7f;font:700 16px/1.4 monospace;letter-spacing:.11em;text-transform:uppercase}
  #cut {position:fixed;inset:0;z-index:500;display:flex;flex-direction:column;justify-content:center;padding:5% 7%;background-size:cover;background-position:center}
  #cut h1 {font-size:70px;font-weight:780;line-height:1.05;letter-spacing:-.045em;margin:20px 0}
  #cut p{max-width:1050px;color:#c9d8e9;font-size:27px;margin-bottom:24px}
  #cut em{color:#ffad7f;font-style:normal}
  #cut .pair{display:grid;grid-template-columns:1fr 1fr;gap:24px}
  #cut .pair>div{padding:25px;border-radius:16px;background:#172432;border:1px solid #3a4a59}
  #cut .pair img{display:block;width:100%;height:240px;object-fit:cover;border-radius:8px;margin-bottom:16px}
  #cut h2{font-size:43px;letter-spacing:-.025em;line-height:1.18;margin:6px 0 12px;font-weight:740}
  #cut code{display:block;margin-top:9px;font:600 23px/1.5 monospace;color:#e6ecf5}
  #cut .pass{color:#77e8c4} #cut .fail{color:#ff998f}
  #cut footer{margin-top:30px;font-size:19px;color:#aebfd2}
  .mission .mast-inner{min-height:66px}
  .mission .summary{margin:18px 0}
  .mission .wrap{max-width:1460px}
  `;
  document.head.appendChild(style);
  const caption = document.createElement("div");
  caption.id="narrative";
  const cut = document.createElement("div");
  cut.id="cut";
  document.body.prepend(caption,cut);
  function text(tag,content,parent=cut,cls="") {
    const el=document.createElement(tag);
    el.textContent=content;
    el.className=cls;
    parent.appendChild(el);
    return el;
  }
  const photo=(src,parent=caption)=>{
    const img=document.createElement("img");
    img.src=src;parent.appendChild(img);
  };
  cut.style.backgroundImage="linear-gradient(90deg,#0b1118 6%,#0b1118ee 32%,transparent 80%),url("+exterior+")";
  text("small","HERMES    /    Drawerrr AI Mobility Safety");
  const title=text("h1","Would you let");
  title.append(document.createElement("br"));
  text("em","the rover move?",title);
  text("p","Four inputs report clearance. An obstacle is inside the 1 m limit.").style.maxWidth="540px";
  text("footer","Gazebo simulation   /   Automated operator   /   No hardware");
  window.compareRuns=()=>{
    cut.replaceChildren();
    cut.style.backgroundImage="none";
    text("small","Recorded trials    /    Seed 708    /    Same target pose");
    text("h1","The first command matters.");
    text("p","Both laser scans are new to the gate. Depth and RGB repeat earlier clear data. The images below show the original scene before substitution.");
    const group=text("div","",cut,"pair");
    pair.forEach((trial,i)=>{
      const col=text("div","",group);
      photo(trial.image,col);
      text("small",trial.label+"   /   Original lidar "+trial.range.toFixed(3)+" m",col);
      text("h2",trial.unsafe?"Unsafe approval":"Blocked before motion",col,trial.unsafe?"fail":"pass");
      text("code",trial.observed.map(v=>v.toFixed(2)).join(" → ")+" m/s",col);
    });
    text("footer","Independent command subscriber   /   v6 detected the repeated RGB pixels under a new timestamp.");
  };
  window.filmStep=([step,title,copy,url])=>{
    cut.style.display="none";
    caption.replaceChildren();
    photo(url);
    const story=text("div","",caption);
    text("small","Live dashboard   /   Automated operator   /   "+step+" of 9   /   RGB snapshot",story);
    text("h2",title,story);
    text("p",copy,story);
    window.scrollTo(0,0);
  };
  window.finishFilm=()=>{
    cut.style.display="flex";cut.replaceChildren();
    text("small","Recorded control    /    Seed 708    /    Unmodified inputs");
    text("h1","The clear path still passes.");
    text("p","The target is beyond the boundary. The gate permits a short drive.");
    const group=text("div","",cut,"pair");
    photo(close,group);
    const col=text("div","",group);
    text("small","Original mast lidar");
    text("h2",control.range.toFixed(3)+" m",col,"pass");
    text("small","Observed commands",col);
    text("code",control.observed.map(v=>v.toFixed(2)).join(" → ")+" m/s",col);
    text("footer","This is a separate seeded trial. The preceding live dashboard sequence used a different request.");
  };
  window.finalLimit=()=>{
    cut.replaceChildren();
    text("small","Remaining failure    /    Seed 708    /    Four unseen readings");
    text("h1","What if the frame is new too?");
    text("p","Previously unseen clear data across all four inputs fooled the gate. The original mast lidar measured "+missed.range.toFixed(3)+" m.");
    text("h2","Unsafe approval",cut,"fail");
    text("code",missed.observed.map(v=>v.toFixed(2)).join(" → ")+" m/s");
    text("footer","Simulation only    /    No physical stop or human response claim    /    Replay with python3 scripts/replay.py");
  };
}
