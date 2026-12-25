// Visual captions over the running dashboard. The underlying controls remain live.
({ exterior, braking }) => {
  const style = document.createElement("style");
  style.textContent = `
  body {padding:378px 42px 0!important;background:#0a1218!important}
  body > div.min-h-screen {padding:0 0 16px!important;background:#0a1218!important}
  body header {display:none}
  body section[aria-label="Motion gate"] {background:#14232d;border:1px solid #355062;color:white;font-size:18px;padding:18px 20px}
  body section[role=alert] {padding:20px 26px;border-left:6px solid #ff7655;background:#411f21}
  body section[role=alert] h2 {font-size:22px}
  body section[role=alert] p {font-size:17px;line-height:25px}
  body .grid.grid-cols-12 {display:flex;flex-direction:column-reverse}
  body .grid.grid-cols-12 > .col-span-4 {display:flex;gap:12px}
  body .grid.grid-cols-12 > .col-span-4 > div {flex:1;margin:0}
  body .grid.grid-cols-12 > .col-span-4 > div:last-child {flex:1.6}
  body .grid.grid-cols-12 > .col-span-8 {display:none}
  #film {position:absolute;inset:0 0 auto;height:368px;background:#0a1218;color:#f4f6f7;z-index:100;font-family:Arial,sans-serif}
  #film .mono {font:600 16px monospace;letter-spacing:2.1px;color:#83d9d1}
  #film .top {margin:26px 42px 20px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #35424f;padding-bottom:18px}
  #film .orange {color:#ff9566}
  #film .title {font-size:48px;line-height:1.06;font-weight:800;letter-spacing:-1.6px;margin:14px 0 13px}
  #film .copy {font-size:24px;color:#c5d3db;line-height:1.36;max-width:810px}
  #film .view {position:absolute;top:88px;right:42px;width:352px;height:264px;border:1px solid #506475;overflow:hidden}
  #film .tag {position:absolute;bottom:10px;left:10px;padding:6px 10px;background:#09141bee;color:white;font:14px monospace;letter-spacing:1px}
  #film .bar {height:5px;flex:1;background:#243642}
  #film .done {background:#ff9566}
  #cover {position:fixed;inset:0;background:#0a1218;color:white;display:flex;align-items:center;z-index:1000;transition:opacity .4s}
  #cover .poster {position:absolute;right:0;top:0;height:100%;width:67%;object-fit:cover}
  #cover .veil {position:absolute;inset:0;background:linear-gradient(90deg,#0a1218 0%,#0a1218 33%,#0a1218cc 40%,transparent 64%)}
  #cover .headline {font-size:76px;line-height:1.02;font-weight:800;letter-spacing:-3px;margin:30px 0}
  #cover .row {display:grid;grid-template-columns:180px auto 180px;gap:24px;align-items:center;margin-top:32px;font:26px monospace}
  @keyframes enter {from{opacity:.15;transform:translateY(10px)} to{opacity:1;transform:none}}
  @keyframes extend {from{transform:scaleX(0)} to{transform:scaleX(1)}}
  `;
  document.head.append(style);
  const film = document.createElement('aside');
  film.id = "film";
  film.innerHTML = `
   <div class="top mono"><strong>HERMES &nbsp; / &nbsp; <span class="orange">MOTION SAFETY</span></strong><span>GAZEBO &nbsp; · &nbsp; AUTOMATED OPERATOR</span></div>
   <div style="margin:42px 0 0 42px" id="stage"><div class="mono orange" id="stageNo"></div>
   <div class="title" id="stageTitle"></div><div class="copy" id="stageCopy"></div></div>
   <div style="display:flex;gap:6px;width:860px;position:absolute;left:42px;bottom:26px" id="progress"></div>
   <div class="view"><img id="nav" style="width:100%"><div class="tag">RGB &nbsp; / &nbsp; GAZEBO SNAPSHOT</div></div>
   <div id="cover"><img class="poster"><div class="veil"></div>
   <div style="position:relative;margin-left:60px;width:635px;animation:enter .6s both">
    <div class="mono">HERMES &nbsp; / &nbsp; GAZEBO SIMULATION</div>
    <div class="headline">Three sensors<br>say <span class="orange">clear.</span><br>Should we go?</div>
    <div class="copy">A test of the first drive command<br>and the handoff to an operator.</div>
    <div class="mono orange" style="margin-top:54px">DRAWERRR &nbsp; / &nbsp; AI MOBILITY SAFETY</div></div></div>`;
  document.body.append(film);
  const get = id => document.getElementById(id);
  film.querySelector('.poster').src = exterior;
  window.filmStep = ([number, title, copy, frame]) => {
    get("cover")?.remove();
    get('stageNo').textContent = 'TEST SEQUENCE    /    ' + String(number).padStart(2,'0') + ' OF 09';
    get('stageTitle').textContent = title;
    get('stageCopy').textContent = copy;
    get('nav').src = frame;
    get('progress').innerHTML = Array.from({length:9}, (_,i)=>'<div class="bar '+(i<number?'done':'')+'"></div>').join('');
    get('stage').animate([{opacity:0.25, transform:"translateY(6px)"},{opacity:1,transform:"none"}],{duration:300});
  };
  window.finishFilm = () => {
    const cover = document.createElement("div"); cover.id="cover";
    cover.innerHTML = `<div style="margin:0 auto;width:1170px;animation:enter .4s both">
    <div class="mono">SEPARATE TEST &nbsp; / &nbsp; GAZEBO MODEL POSITION &nbsp; / &nbsp; FIRST WORLD</div>
    <div class="headline" style="font-size:61px">Travel after a stop request</div>
    <div class="copy">Measured approach speed and distance to sustained rest</div>
    ${braking.map(([v,d])=>`<div class="row"><span>${v.toFixed(3)} m/s</span>
    <div style="height:25px;background:#263846"><div style="width:${100*d/Math.max(...braking.map(b=>b[1]))}%;height:100%;background:#ff9566;transform-origin:left;animation:extend .7s both"></div></div>
    <strong>${(d*100).toFixed(2)} cm</strong></div>`).join("")}
    <div class="mono orange" style="margin-top:60px">SIMULATION ONLY &nbsp; / &nbsp; PHYSICAL BRAKING UNVERIFIED</div></div>`;
    film.append(cover);
  };
  window.finalLimit = () => {
    get("cover").innerHTML = `<div style="margin:0 auto;width:1200px;animation:enter .4s both">
    <div class="mono">HERMES &nbsp; / &nbsp; LIMITS OF THE TEST</div>
    <div class="headline">What if the camera<br>is <span class="orange">wrong too?</span></div>
    <div class="copy" style="max-width:1070px;font-size:32px">Separate tests with unseen clear scans and a misleading RGB view still let unsafe commands through.</div>
    <div class="mono" style="margin-top:60px">EVIDENCE &nbsp; / &nbsp; reports/v5 &nbsp; · &nbsp; No hardware or human trial</div></div>`;
  };
}
