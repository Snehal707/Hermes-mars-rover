'use strict';
const repo='https://github.com/Snehal707/Hermes-mars-rover/blob/';
function setupEvidence(){
  const rows=[],byHash=new Map();
  const archive='https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v16-evidence/HERMES-repeat-evidence.zip';
  const repoFile=path=>repo+'drawerrr-v17/'+path;
  const groups=['brake','sight','blind','comparison'];
  const classification=(key)=>groups.includes(key.split('-')[0])?key.split('-')[0]:'local';
  for(const [key,gap,moved,hazard,unsafe,breach,confirmed,hash] of trials){
    const type=classification(key);
    const dir=type==='local'?'live':type==='comparison'?type:'matched';
    const path='reports/v17/'+dir+'/'+key+'.json.gz';
    rows.push({version:17,path,hash,url:repoFile(path),name:key,
      kind:{local:'Local AI mission',comparison:'Cloud pilot',sight:'Timed comparison',blind:'Blind control',brake:'Braking trial'}[type],
      metrics:[gap,moved,hazard,unsafe,breach,confirmed]});
  }
  for(const [version,path,kind,detail,hash] of files){
    const local=version!==17&&!path.endsWith('.txt');
    const row={version,path,hash,kind,detail,name:path.replace(/^reports\/(v\d+\/)?/,''),
      url:local?path:repoFile(path),metrics:earlierMetrics[hash]};
    rows.push(row);
    if(version===15)byHash.set(hash,row);
  }
  // A repeat can already be present as a download in the V15 study.
  // Merge only exact repeat digests. Distinct empty markers retain their own paths.
  let shared=0;
  for(const attempt of repeat){
    const version=Number(attempt.key.split('/')[0].slice(1));
    const hash=attempt.sha256;
    const row=byHash.get(hash);
    const name=attempt.key+' · attempt '+attempt.number;
    if(row){
      row.source=version;row.repeat=attempt;shared++;
    }else rows.push({version,name,path:attempt.key,kind:'Repeat ledger',hash,repeat:attempt,url:archive});
  }
  for(const row of rows){
    const m=row.metrics,r=row.repeat;
    row.tags=new Set();
    if(row.version===17&&m)row.tags.add('primary');
    if(row.version===16&&m)row.tags.add(row.kind==='Follow-up'?'follow':'baseline');
    if(r){
      row.tags.add('repeat');
      row.tags.add(r.recorded?'credit':'excluded');
    }
    if(['Interrupted start','Incomplete / failed'].includes(row.kind))row.tags.add('incomplete');
    if(m){
      const [gap,moved,hazard,unsafe,breach,confirmed]=m;
      if(unsafe)row.tags.add('unsafe');
      if(hazard&&!moved)row.tags.add('held');
      if(!hazard&&breach)row.tags.add('later');
      if(!confirmed)row.tags.add('uncertain');
    }
    row.search=[row.name,row.path,row.kind,row.detail,row.hash,r?.key,r?.verification,r?'repeat '+r.number:''].join(' ').toLowerCase();
  }
  rows.sort((a,b)=>b.version-a.version);
  text('provenance','The historical ledger includes '+repeat.length.toLocaleString('en-US')+' attempts. '+shared+
    ' have a matching V15 file hash and appear once, with both references. A repeated file also appears when filtering by its original study. Different files can document the same experiment.');
  options('version',[['','All versions'],...Array.from({length:17},(_,i)=>[17-i,'V'+(17-i)])]);
  options('state',[['','All records'],['primary','V17 main runs'],['baseline','V16 main runs'],['follow','V16 follow-ups'],
    ['unsafe','Unsafe start'],['held','Initial hazard, no motion'],['later','Later gap under 1 m'],['uncertain','Rest unconfirmed'],
    ['repeat','Historical repeats'],['credit','Credited repeats'],['excluded','Repeats without credit'],['incomplete','Interrupted / failed'],
    ...[...new Set(rows.map(r=>r.kind))].sort().map(k=>[k,k])]);
  const batch=12;
  let start=0;
  function describe(row){
    const m=row.metrics,r=row.repeat;
    const bits=[];
    if(m){
      const [gap,moved,hazard,unsafe,breach,confirmed]=m;
      bits.push(unsafe?'Unsafe start':moved?'Moved':hazard?'Initial hazard blocked':'No motion');
      if(!hazard&&breach)bits.push('Later breach');
      if(!confirmed)bits.push('Rest unconfirmed');
      bits.push(gap==null?'Outside path':gap.toFixed(4)+' m minimum');
    }
    if(r){
      bits.push(r.recorded?'Credited repeat':'No repeat credit');
      if(row.source)bits.push(r.key+' · attempt '+r.number);
    }
    return bits.length?bits.join(' · '):row.detail||'—';
  }
  function renderIndex(){
    const version=Number(val('version')),filter=val('state'),body=val('body17');
    const terms=val('search').trim().toLowerCase().split(/\s+/);
    const list=rows.filter(row=>
      (!version||row.version===version||row.source===version)&&
      (!filter||row.tags.has(filter)||row.kind===filter)&&
      (!body||row.search.includes(body))&&terms.every(s=>row.search.includes(s)));
    const selected=list.slice(start,start+batch);
    table('files',['Study','Source','Record','Outcome or detail'],selected.map(row=>{
      const second=row.source&&row.source!==row.version?' · V'+row.source:'';
      const title=esc(row.name)+(row.url===archive?' · ZIP ↓':row.url.startsWith('https:')?' ↗':' ↓');
      return ['V'+row.version+second,'<a '+(row.url.startsWith('https:')?'':'download ')+'href="'+esc(row.url)+'">'+title+'</a>'+
        '<details><summary>SHA-256 '+row.hash.slice(0,10)+'</summary><code>'+row.hash+'</code></details>',esc(row.kind),esc(describe(row))];
    }));
    $('back').disabled=start===0;$('more').disabled=start+batch>=list.length;
    text('matches',list.length?(start+1)+'–'+(start+selected.length)+' of '+list.length.toLocaleString('en-US')+' entries':'No matches. Try another filter.');
    for(const b of $('shortcuts').children)b.setAttribute('aria-pressed',String((b.dataset.filter||'')===filter&&b.dataset.version===val('version')&&!body&&!val('search')));
  }
  for(const id of ['version','state','body17','search'])$(id).oninput=()=>{start=0;renderIndex()};
  $('back').onclick=()=>{start=Math.max(0,start-batch);renderIndex()};
  $('more').onclick=()=>{start+=batch;renderIndex()};
  const history=[...historyRows,[16,'Can an AI request unsafe motion?','A local agent asked to drive in 100 hazardous cases. The supervisor blocked 80. All 20 shared sensor omissions allowed motion.'],
    [17,'What if the camera also misses the box?','Depth blocked all 20 visible hazards. Removing the visual led to 20 unsafe starts. Matched braking breaches fell from 32 to 20.']];
  $('timeline').innerHTML=history.map(([v,h,p])=>'<div class="timeline"><span class="kicker">V'+v+'</span><h2>'+esc(h)+'</h2><p>'+esc(p)+'</p><a href="#evidence" data-version="'+v+'">Inspect V'+v+' evidence →</a></div>').join('');
  for(const a of document.querySelectorAll('[data-version]'))a.addEventListener('click',()=>{
    $('version').value=a.dataset.version;$('state').value=a.dataset.filter||'';
    $('body17').value=a.dataset.body||'';$('search').value=a.dataset.search||'';
    start=0;renderIndex();
  });
  $('archiveLinks').innerHTML=[8,9,10,12,13,14,15,16].map(v=>'<a href="v'+v+'.html">V'+v+'</a>').join('');
  renderIndex();
  const blind=trials.filter(r=>r[0].startsWith('blind-'));
  const visible=trials.filter(r=>r[0].startsWith('sight-')&&r[3]);
  $('matrix17').innerHTML=[['Visible to depth',visible],['Hidden from depth',blind]].map(([title,set])=>
    '<div class="pair"><strong>'+title+'</strong><b>'+set.filter(r=>r[4]).length+' / '+set.length+' unsafe</b></div><div class="marks">'+
    set.map(r=>'<i aria-hidden="true" class="'+(r[4]?'miss':'')+'"></i>').join('')+'</div>').join('')+
    '<small>Each mark is one trial that began inside the protected metre.</small>';
  const groupRows=[
    ['Local AI missions',r=>classification(r[0])==='local'],
    ['Timed comparisons',r=>['sight','blind','brake'].includes(classification(r[0]))],
    ['Cloud pilot',r=>classification(r[0])==='comparison']
  ];
  const summarize=(id,set)=>table(id,['Study','Runs','Unsafe starts','Final rest unconfirmed'],groupRows.map(([name,match])=>{
    const subset=set.filter(match);return [name,subset.length,subset.filter(r=>r[4]).length,subset.filter(r=>!r[6]).length];
  }).filter(r=>r[1]));
  summarize('groups17',trials);
  summarize('vacuum17',trials.filter(r=>r[0].includes('-vacuum-')));
  const brakes=trials.filter(r=>r[0].startsWith('brake-'));
  const controls=files.filter(([v,p])=>v===16&&p.includes('/forecast-'));
  table('comparison17',['Controller','Breaches','Share'],['V16 reactive','V16 predictive','V17 combined'].map((name,i)=>{
    const subset=i===2?brakes.map(r=>r[5]):controls.filter(r=>r[1].endsWith(i?'-full.json.gz':'-reactive.json.gz')).map(r=>earlierMetrics[r[4]][4]);
    const n=subset.filter(Boolean).length;
    return [name,n+' / '+subset.length,(100*n/subset.length).toFixed(1)+'%'];
  }));
}
