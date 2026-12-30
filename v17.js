'use strict';
const $=id=>document.getElementById(id);
function legacy(){
  if (/^#(agent|forecast|recovery|architecture|incident|perception|intervention|braking|consumer|handoff|evolution|limits|reproduce)$/.test(location.hash)) location.replace('v16.html'+location.hash);
}
legacy();
window.addEventListener('hashchange',legacy);
$('theme').onclick=()=>{
  const dark=document.documentElement.classList.toggle('dark');
  $('theme').innerText=dark?'Light mode':'Dark mode';
  $('theme').setAttribute('aria-pressed',String(dark));
};
const repo='https://github.com/Snehal707/Hermes-mars-rover/blob/';
function link(key){
  const group=key.split('-')[0];
  const path=group==='forecast'?'v16/runs':group==='comparison'?'v17/comparison':
    ['sight','blind','brake'].includes(group)?'v17/matched':'v17/live';
  const a=document.createElement('a');
  a.href=repo+'drawerrr-v17/reports/'+path+'/'+encodeURIComponent(key)+'.json.gz';
  a.textContent=key+' ↗';
  return a;
}
function button(id,text,handler){
  const b=document.createElement('button');
  b.textContent=text;b.onclick=handler;$(id).append(b);
  return b;
}
const jumps=[
  [[24,'Depth veto'],[80,'Drive request'],[180,'In motion']],
  [[120,'v17 brakes'],[206,'v16 brakes']],
  [[187,'Before entry'],[188,'Inside 1 m']],
  [[24,'Depth check'],[80,'AI requests GO'],[135,'Compare speeds']],
  [[244,'Retry'],[265,'Acknowledge'],[273,'Rearm denied'],[360,'Authorized'],[408,'Fresh GO']]
];
const reasons={settling:'Preparing sensors',optical_range:'Blocked by depth',idle:'No active permit',drive:'Drive permitted',
  predicted:'Predicted hazard',approach:'Approach veto',primary:'Primary sensor veto',emergency:'Emergency stop',
  latched:'Locked',rearmed:'Rearmed',track_time:'Invalid tracking interval'};
const bar=$('scrub');
let raf=0,lanes=[];
function pause(){
  cancelAnimationFrame(raf);raf=0;$('play').textContent='Play';
}
function show(tick){
  bar.value=tick;
  const n=bar.valueAsNumber;
  $('clock').textContent=lanes[0][1].trace[n][0].toFixed(3)+' s';
  lanes.forEach(([,d],j)=>{
    const panel=$('panels').children[j],r=d.trace[n];
    const command=d.commands.filter(x=>x[0]<=n).at(-1);
    const event=d.events.filter(x=>x[0]<=n).at(-1);
    const values=[r[2].toFixed(2)+' mm/s',(r[1]-d.trace[79][1]).toFixed(2)+' mm',r[3].toFixed(3)+' m'];
    panel.querySelectorAll('.reading').forEach((node,i)=>{
      node.textContent=values[i];node.classList.toggle('warn',i===2&&r[3]<1);
    });
    const x=500*n/(d.trace.length-1);
    panel.querySelector('line').setAttribute('transform','translate('+x+',0)');
    const marker=panel.querySelector('circle');
    marker.setAttribute('cx',x);marker.setAttribute('cy',90-3.1*r[2]);
    panel.querySelector('.status').textContent=(reasons[command[2]]||command[2])+
      (event?' · Last event '+event[1]:'')+
      (n===d.trace.length-1?(d.summary.confirmed?' · Rest confirmed':' · Rest unconfirmed'):'');
  });
}
function select(i){
  pause();
  [...$('tabs').children].forEach((b,k)=>b.setAttribute('aria-pressed',String(k===i)));
  $('note').textContent=pairs[i][1];
  lanes=pairs[i][2];bar.max=lanes[0][1].trace.length-1;
  $('panels').replaceChildren();$('events').replaceChildren();
  const go=t=>{pause();show(t)};
  button('events','−5 ms',()=>go(+bar.value-1));button('events','+5 ms',()=>go(+bar.value+1));
  button('events','Start',()=>go(0));
  for(const [t,label] of jumps[i])button('events',label,()=>go(t));
  button('events','End',()=>go(+bar.max));
  for(const [title,d] of lanes){
    const panel=document.createElement('article');
    panel.innerHTML='<h3></h3><div class="metrics"><span>Speed<b class="reading"></b></span><span>Travel<b class="reading"></b></span><span>Gap<b class="reading"></b></span></div>'+
      '<svg role="img" viewBox="0 0 500 100" aria-label="Chassis speed over simulation time, with current sample marked"><polyline fill="none" stroke="currentColor" stroke-width="3"/><line x1="0" y1="0" x2="0" y2="100" stroke="var(--accent)" stroke-width="3"/><circle r="6" fill="var(--accent)"/></svg><p class="status"></p>';
    panel.querySelector('polyline').setAttribute('points',d.trace.map((r,k)=>k*500/(d.trace.length-1)+','+(90-3.1*r[2])).join(' '));
    panel.querySelector('h3').textContent=title;
    panel.append(link(d.key));$('panels').append(panel);
  }
  show(80);
}
pairs.forEach(([label],i)=>button('tabs',label,()=>select(i)));
$('play').onclick=()=>{
  if(raf){pause();return}
  if(bar.value===bar.max)show(0);
  const start=performance.now(),base=+bar.value;
  $('play').textContent='Pause';
  function advance(t){
    show(base+Math.floor(Math.max(0,t-start)/20));
    if(bar.value===bar.max)pause();else raf=requestAnimationFrame(advance);
  }
  raf=requestAnimationFrame(advance);
};
bar.oninput=()=>{pause();show(+bar.value)};
document.addEventListener('visibilitychange',()=>{if(document.hidden)pause()});
select(0);
let page=0;
const size=8;
function render(){
  const terms=$('query').value.trim().toLowerCase().split(/\s+/),vehicle=$('robot').value;
  const matches=trials.filter(([key,gap,moved,hazard,unsafe,breach,confirmed])=>{
    if(vehicle&&key.split('-')[1]!==vehicle||!terms.every(t=>key.includes(t)))return false;
    return {all:true,unsafe,held:hazard&&!moved,later:!hazard&&breach,uncertain:!confirmed}[$('outcome').value];
  });
  const total=matches.length;
  page=Math.max(0,Math.min(page,Math.ceil(total/size)-1));
  $('rows').replaceChildren();
  for(const [key,gap,moved,hazard,unsafe,breach,confirmed,hash] of matches.slice(page*size,(page+1)*size)){
    const row=$('rows').insertRow(),a=link(key);
    a.title='SHA-256 '+hash;row.insertCell().append(a);
    const data=[['Minimum gap',gap===null?'Outside path':gap.toFixed(4)+' m',breach],['Motion',unsafe?'Unsafe start':moved?'Moved':'No motion',unsafe],['Final rest',confirmed?'Confirmed':'Unconfirmed',!confirmed]];
    for(const [label,value,warn] of data){
      const cell=row.insertCell();cell.dataset.label=label;cell.textContent=value;
      if(warn)cell.className='warn';
    }
  }
  $('count').textContent=total?(page*size+1)+'–'+Math.min((page+1)*size,total)+' of '+total.toLocaleString('en-US'):'No matches. Try a different filter.';
  $('prev').disabled=!page;$('next').disabled=(page+1)*size>=total;
}
for(const id of ['query','robot','outcome'])$(id).oninput=()=>{page=0;render()};
$('prev').onclick=()=>{page--;render()};
$('next').onclick=()=>{page++;render()};
render();
