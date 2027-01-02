function toast(msg,type){
  const w=document.getElementById('toastWrap');
  const el=document.createElement('div');el.className='toast '+(type||'good');el.textContent=msg;
  w.appendChild(el);requestAnimationFrame(()=>el.classList.add('show'));
  setTimeout(()=>{el.classList.remove('show');setTimeout(()=>el.remove(),300);},3600);
}
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
/* ---- asking the app ---- */
const ANSWER_LIMIT=10000;                  // milliseconds, for the start of an answer and for each further part
const NOT_SAVED="This couldn't be saved. Is Photo Curator still running?";
const LOST='The connection to Photo Curator was lost. Is it still running?';
/* Sends a request: a POST if there is a `body`, which is null for one without content. Resolves to
   the HTTP `status` and the answer `d`, also if the app refuses something, and never fails: no
   connection, an answer that is not JSON, or nothing of it within the `limit` is the status 0 and
   the error `failure`. The limit begins again with each part that arrives: a long list over a slow
   connection takes longer than the limit, and is no lost connection. Without a limit, where the
   user or a model decides how long it takes. After going back to the page, a browser would take old
   answers from its cache. */
function ask(address,{body,limit=ANSWER_LIMIT,failure}={}){
  const end=new AbortController();
  let timer;
  const wait=()=>{clearTimeout(timer);if(limit)timer=setTimeout(()=>end.abort(),limit);};
  wait();
  return fetch(address,{cache:'no-store',signal:end.signal,...(body===undefined?{}:{method:'POST'}),
    ...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})})
    .then(async r=>{
      const parts=[],from=r.body.getReader();
      for(;;){const {done,value}=await from.read();if(done)break;parts.push(value);wait();}
      return {status:r.status,d:JSON.parse(await new Blob(parts).text())};})
    .catch(()=>({status:0,d:{error:failure}})).finally(()=>clearTimeout(timer));
}
/* Asks again and again. `once` asks, as ask() does, and `each` gets the answer and returns whether to
   go on. `failed` says how many requests in a row had no usable answer. One alone means little, so
   it tries twice more, after a longer wait each time, and then calls `lost`. */
function keepAsking(once,each,lost,failed=0){
  once().then(({status,d})=>{
    if(status===200){if(each(d))setTimeout(()=>keepAsking(once,each,lost),300);}
    else if(failed<2)setTimeout(()=>keepAsking(once,each,lost,failed+1),1000*(failed+1));
    else lost();});
}
let folder=null, photos=[], lbList=[], lbIndex=0, currentStep='cull';
let lastRankSig='', lastStep=null, weightTimer=null;
const CATS=[['aesthetic','Aesthetic'],['composition','Composition'],['technical','Technical'],['sharpness','Sharpness'],['color','Color']];
const catColor=(i,n)=>`hsl(${Math.round(i*360/(n||CATS.length))},80%,62%)`;
const CATCOLORS=CATS.map((_,i)=>catColor(i,CATS.length));
/* The settings. SETTINGS has the default of each one, and its limits or choices, by its name in a
   request. The defaults count until the page has what the app holds. */
let strictness, adaptive, rescue, similarity, cullType, pairMode, weights, topn, peopleCoverage, suggestCrops, suggestBrighter, alike;
const defaultOf=name=>SETTINGS[name].default, defaultWeights=()=>({...defaultOf('weights')});
const limits=name=>`min="${SETTINGS[name].min}" max="${SETTINGS[name].max}"`;
const useOptions=those=>{({strictness,adaptive,rescue,similarity,type:cullType,pairs:pairMode,weights,topn,people_coverage:peopleCoverage,
  suggest_crops:suggestCrops,suggest_brighter:suggestBrighter,alike}=those);};
useOptions({...Object.fromEntries(Object.keys(SETTINGS).map(name=>[name,defaultOf(name)])),weights:defaultWeights()});
let rankedFolder=null;   // what Rank finished with
let alikeTimer=null, peopleRequest=0, peopleShown=false;
let peopleFolder=null;   // whose faces are all known, from People or from Rank
let runFolder=null, runCoverage=false;   // of the step that runs: both can change meanwhile
let culled=[], culledFolder=null;        // what Cull showed last, to go back to it
let culledAll=false;                     // whether it has all photos, because that Cull has finished

/* theme */
const tt=document.getElementById('themeToggle');
tt.onclick=()=>{const d=document.documentElement.getAttribute('data-theme')==='dark';
  document.documentElement.setAttribute('data-theme',d?'light':'dark');tt.textContent=d?'🌙':'☀️';};

/* ---- dates ---- */
/* When the photos of the chosen folder were taken, once the app has read it, and the part of it
   that is selected. The times are text, such as 2024-06-01T19:02:33, as the camera recorded them,
   and never converted. An empty `dateStart` or `dateEnd` is an open end. */
let dates=null, datesProgress=null, dateStart='', dateEnd='', dateTimer=null, dateRequest=0, rangeRequest=0;
const minuteOf=time=>time.slice(0,16);
const hasDates=()=>!!dates&&dates.folder===folder&&dates.sessions.length>0;
const firstMinute=()=>minuteOf(dates.sessions[0].first), lastMinute=()=>minuteOf(dates.sessions[dates.sessions.length-1].last);
const sayTime=time=>new Date(minuteOf(time)+'Z').toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'});
/* What a step gets. An end that leaves out no photo is not sent, so the full range also has the
   photos without a date and those that were added since. */
function selectedRange(){
  return hasDates()?{start:dateStart>firstMinute()?dateStart:null,end:dateEnd&&dateEnd<lastMinute()?dateEnd:null}:{start:null,end:null};
}
const sameRange=(a,b)=>a.start===b.start&&a.end===b.end;
const isNarrowed=()=>!sameRange(selectedRange(),{start:null,end:null});
function photosInRange(){
  if(!isNarrowed())return dates.total;
  const {start,end}=selectedRange();
  return dates.times.filter(t=>(!start||minuteOf(t)>=start)&&(!end||minuteOf(t)<=end)).length;
}
/* While a part of a date is missing, the field has no value, like an empty one. That must not
   become an open end: the last date stays selected, and nothing can start. */
const isUnfinished=id=>!!document.getElementById(id)?.validity.badInput;
const dateProblem=()=>!hasDates()?'':isUnfinished('startTime')||isUnfinished('endTime')?'A date or time is not complete.'
  :(dateStart||firstMinute())>(dateEnd||lastMinute())?'The start of the dates is after their end.':'';
/* Whether the selected dates keep `step` from starting. Says why. */
function datesRefused(step){
  const why=dateProblem()||(step==='cull'&&hasDates()&&!photosInRange()?'No photo is in the selected dates.':'');
  if(why)toast(why+' Nothing was started.','bad');
  return !!why;
}
/* Ask the app to read them. The path field changes with each key, so wait for a short pause. */
function loadDates(){
  const n=++dateRequest,asked=folder;
  clearTimeout(dateTimer);datesProgress=null;
  if(dates&&dates.folder!==asked){dates=null;dateStart=dateEnd='';}
  renderDates();
  if(!asked)return;
  const outdated=()=>n!==dateRequest;
  const follow=()=>fetch('/api/progress/dates').then(r=>r.json()).then(d=>{
    if(outdated())return;
    if(d.folder!==asked){dateTimer=setTimeout(read,1000);return;}       // another tab has asked for its folder since
    if(d.running){datesProgress=d;if(!hasDates())renderDates();dateTimer=setTimeout(()=>follow().catch(()=>{}),300);return;}
    const {start,end}=selectedRange();       // the same folder again keeps what was selected
    datesProgress=null;dates=d;dateStart=start||'';dateEnd=end||'';
    renderDates();showUsedDates();});
  const read=()=>fetch('/api/dates',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({folder:asked})})
    .then(r=>r.json()).then(d=>{if(!outdated()&&!d.error)return follow();}).catch(()=>{});
  dateTimer=setTimeout(read,400);
}
function renderDates(){
  const box=document.getElementById('dateBox');if(!box)return;
  const known=dates&&dates.folder===folder;
  if(!hasDates()){
    const p=datesProgress;
    const text=p?`Reading when the photos were taken…${p.total?` ${p.done} of ${p.total}.`:''} You can start already, with all photos.`
      :known&&dates.error?dates.error+'. Cull uses all photos.':known&&dates.total?'No photo in this folder has a date, so Cull uses all of them.':'';
    box.innerHTML=text?`<div class="dates slider-value">📅 ${esc(text)}</div>`:'';
    return;}
  const those=dates.sessions,last=those.length-1,most=Math.max(...those.map(s=>s.count));
  const slider=(id,label)=>`<input type="range" id="${id}" min="0" max="${last}" step="1" aria-label="${label}" autocomplete="off">`;
  box.innerHTML=`<div class="wgroup dates" role="group" aria-label="When the photos were taken"><label>📅 When the photos were taken</label>
    ${last?`<div class="bars" aria-hidden="true">${those.map((s,i)=>`<i style="--at:${i/last};--of:${last+1};height:${Math.round(6+22*Math.sqrt(s.count/most))}px" title="${esc(sayTime(s.first)+' – '+sayTime(s.last)+' · '+(s.count===1?'1 photo':s.count+' photos'))}"></i>`).join('')}</div>
    <div class="handles">${slider('dateFrom','Start of the dates')}${slider('dateTo','End of the dates')}</div>`:''}
    <div class="times"><label for="startTime">From</label><input type="datetime-local" id="startTime" aria-describedby="dateProblem" autocomplete="off"><label for="endTime">To</label><input type="datetime-local" id="endTime" aria-describedby="dateProblem" autocomplete="off"></div>
    <div class="notice" id="dateProblem" role="status"></div>
    <div class="slider-value" id="dateCount" role="status"></div></div>`;
  const from=document.getElementById('dateFrom'),to=document.getElementById('dateTo');
  const start=document.getElementById('startTime'),end=document.getElementById('endTime');
  if(last){
    // Also replaces an unfinished date.
    from.oninput=()=>{start.value=dateStart=minuteOf(those[Math.min(from.value,to.value)].first);showDates();};
    to.oninput=()=>{end.value=dateEnd=minuteOf(those[Math.max(from.value,to.value)].last);showDates();};}
  start.oninput=()=>{if(!isUnfinished('startTime'))dateStart=start.value.slice(0,16);showDates();};
  end.oninput=()=>{if(!isUnfinished('endTime'))dateEnd=end.value.slice(0,16);showDates();};
  start.onblur=end.onblur=()=>showDates();
  showDates();
}
/* Everything that changes with the selected dates. */
function showDates(){
  if(!document.getElementById('dateCount'))return;
  const those=dates.sessions,last=those.length-1,start=dateStart||firstMinute(),end=dateEnd||lastMinute(),wrong=dateProblem();
  const unfinished=['startTime','endTime'].some(isUnfinished);
  // Not the field in which the user is typing, and not an unfinished date: it would be lost.
  [['startTime',start],['endTime',end]].forEach(([id,time])=>{const f=document.getElementById(id);
    if(f!==document.activeElement&&!isUnfinished(id))f.value=time;f.setAttribute('aria-invalid',unfinished?isUnfinished(id):!!wrong);});
  const n=photosInRange();
  if(last){
    // A time within a session belongs to it.
    let a=those.findIndex(s=>minuteOf(s.last)>=start),b=last;
    while(b>0&&minuteOf(those[b].first)>end)b--;
    if(a<0)a=last;
    document.querySelectorAll('.dates .bars i').forEach((bar,i)=>bar.classList.toggle('in',n>0&&!wrong&&i>=a&&i<=b));
    b=Math.max(a,b);
    [['dateFrom',a,start],['dateTo',b,end]].forEach(([id,i,time])=>{const h=document.getElementById(id);
      h.value=i;h.setAttribute('aria-valuetext',`${sayTime(time)}, session ${i+1} of ${last+1}`);});}
  document.getElementById('dateProblem').textContent=wrong?'⚠️ '+wrong:'';
  const {total,undated}=dates,narrowed=isNarrowed();
  document.getElementById('dateCount').textContent=wrong?'':(narrowed?`${n} of ${total} photos ${n===1?'is':'are'} in the range.`:total===1?'The only photo is in the range.':`All ${total} photos are in the range.`)
    +(undated?narrowed?` ${undated} without a date ${undated===1?'is':'are'} left out.`:` ${undated} of them ${undated===1?'has':'have'} no date.`:'');
}
const rangeText=r=>r.start&&r.end?`${sayTime(r.start)} – ${r.start.slice(0,10)===r.end.slice(0,10)?r.end.slice(11):sayTime(r.end)}`:r.start?`from ${sayTime(r.start)}`:r.end?`until ${sayTime(r.end)}`:'all';
function sayUsedDates(range){const line=document.getElementById('datesUsed');if(line)line.textContent=range?'📅 Dates: '+rangeText(range):'';}
/* In the steps after Cull: the dates that this step used or will use, which the app knows, and a
   note if those are not the selected ones any more. */
function showUsedDates(){
  const n=++rangeRequest,note=document.getElementById('datesChanged'),here=currentStep,asked=folder;
  if(here==='cull'||!asked||here==='finish'&&!isRanked()){note.textContent='';sayUsedDates(null);return;}
  fetch('/api/ranges?folder='+encodeURIComponent(asked)).then(r=>r.json()).then(d=>{
    if(n!==rangeRequest)return;
    const step=here==='finish'?'rank':here,about=d[step],selected=selectedRange();
    const used=step==='rank'&&!isRanked()?null:about.used, differs=r=>!!r&&!sameRange(r,selected);
    // Dedup doesn't show its last result again, so there it is about the next one.
    if(!isRunning)sayUsedDates((step==='dedup'?null:used)||about.next||selected);
    const name=x=>x[0].toUpperCase()+x.slice(1);
    note.textContent=differs(about.next)?`⚠️ The dates were changed. ${name(here)} uses those of the last ${name(about.from)}. Run ${name(about.from)} again to use the selected ones.`
      :differs(used)?`⚠️ The dates were changed after ${name(step)} ran. ${here==='finish'?'Run Rank again':'Press Start'} to use the selected ones.`:'';
  }).catch(()=>{});
}
/* Settings panels per step. After going back to the page or reloading it, a browser can put earlier
   values into the controls without an event, even those of another control. `autocomplete="off"`
   keeps it from doing so: each control here, those of the dates and the folder field have to show
   what the script has in its variables. */
function settingsHTML(step){
  if(step==='cull') return `<div id="dateBox"></div><div class="wgroup"><label>Strictness <b id="optVal"></b></label>
      <input type="range" id="opt" ${limits('strictness')} step="0.05" autocomplete="off">
      <div class="slider-value">Lower = keep more · higher = stricter</div></div>
      <label class="check"><input type="checkbox" id="cAdaptive" autocomplete="off"> Adaptive thresholds (per folder)</label>
      <label class="check" style="margin-top:6px"><input type="checkbox" id="cRescue" autocomplete="off"> Quality rescue (protect soft but well-composed)</label>`;
  if(step==='dedup') return `<div class="wgroup"><label>Similarity threshold</label>
      <input type="range" id="opt" ${limits('similarity')} step="0.05" autocomplete="off">
      <div class="slider-value">Group when similarity ≥ <b id="optVal"></b> · lower = more aggressive</div></div>
      <div class="wgroup" style="margin-top:10px"><label>RAW+JPG pairs (same frame)</label>
      <select id="pairMode" autocomplete="off">
        <option value="both">Keep both</option>
        <option value="raw">Keep RAW only</option>
        <option value="jpg">Keep JPG only</option>
      </select>
      <div class="slider-value">Same-name pairs (IMG_0001.CR2 + .JPG) collapse to one before dedup</div></div>`;
  if(step==='people') return `<div class="wgroup"><label for="alike">How alike faces must be <b id="alikeVal">${alike.toFixed(2)}</b></label>
      <input type="range" id="alike" ${limits('alike')} step="0.01" value="${alike}" autocomplete="off">
      <div class="slider-value">Lower = different people can become one · higher = one person can appear as two</div></div>
      <div class="slider-value" style="margin-top:10px">Looks at all photos in the folder, or in the dates you selected in Cull, also at blurry ones and duplicates. Changes nothing in the other steps, unless People Coverage is on in Rank: then this slider and the people you ignore also change the selection.</div>
      <div id="faceData" style="margin-top:14px"></div>`;
  if(step==='finish') return `<label class="check"><input type="checkbox" id="suggestCrops" aria-describedby="cropsHelp" autocomplete="off"> Suggest crops</label>
    <div class="slider-value" id="cropsHelp" style="margin-top:4px">For photos in which the people are far away. You compare each suggestion with the whole photo and decide. Your originals never change.</div>
    <div class="notice" id="cropsProblem" role="status"></div>
    <label class="check" style="margin-top:10px"><input type="checkbox" id="suggestBrighter" aria-describedby="brighterHelp" autocomplete="off"> Suggest brighter faces</label>
    <div class="slider-value" id="brighterHelp" style="margin-top:4px">For photos in which the faces are dark, and much darker than the rest. You compare each photo with two brighter versions and decide. Your originals never change.</div>
    <div class="notice" id="brighterProblem" role="status"></div>`;
  // rank
  return `<div class="sidebar-title" style="margin-bottom:4px">⚖️ Scoring weights</div>
    <div class="panel-box" id="weightPanel"></div>
    <button class="btn-ghost" id="resetWeights" style="margin-top:8px">↺ Recommended defaults</button>
    <div class="wgroup" style="margin-top:10px"><label>Keep TOP N</label><input type="number" id="topn" ${limits('topn')} autocomplete="off"></div>
    <div class="wgroup" style="margin-top:10px"><label for="peopleCoverage">Photos of each person <b id="coverageVal"></b></label>
      <input type="range" id="peopleCoverage" ${limits('people_coverage')} step="1" aria-describedby="coverageHelp" autocomplete="off">
      <div class="slider-value" id="coverageHelp">People Coverage: selects photos so that everyone who is recognised appears, in this many photos if possible. You can ignore people in the People tab. Run Dedup first, so that similar photos count once. Needs people recognition.</div></div>
    <div class="notice" id="coverageProblem"></div>`;
}
function renderWeights(){
  const wp=document.getElementById('weightPanel'); if(!wp)return;
  wp.innerHTML=CATS.map(([k,lab])=>`<div class="wgroup"><label>${lab} <b id="wv_${k}">${weights[k]}</b></label>
     <input type="range" ${limits('weights')} value="${weights[k]}" id="w_${k}" autocomplete="off"></div>`).join('');
  CATS.forEach(([k])=>{const el=document.getElementById('w_'+k);
    el.oninput=()=>{weights[k]=parseInt(el.value);changedHere.add(k);document.getElementById('wv_'+k).textContent=el.value;scheduleReweight();};});
}
function scheduleReweight(){clearTimeout(weightTimer);weightTimer=setTimeout(selectAgain,140);}
/* Rank and Finish show the same TOP N, that of the last ranking. The app keeps it, and the
   page asks for it whenever one of them is opened. */
const showsRanking=step=>step==='rank'||step==='finish';
const isRanked=()=>!!folder&&folder===rankedFolder;
/* After a change of any setting, and for what changes the selection without measuring anything.
   Resolves to whether the app has it. */
let selectRequest=0, selecting=Promise.resolve(false);      // nothing was sent yet
/* Everything that the window shows. Sent with a start and before an export. */
const chosenOptions=()=>({strictness,adaptive,rescue,similarity,type:cullType,pairs:pairMode,weights,topn,people_coverage:peopleCoverage,
  suggest_crops:suggestCrops,suggest_brighter:suggestBrighter,alike});
/* Only what was changed here, so that a window doesn't undo what another one changed. */
function changedOptions(){
  const all=chosenOptions(),some={},those={};
  changedHere.forEach(name=>{if(name in all)some[name]=all[name];else those[name]=weights[name];});
  return Object.keys(those).length?{...some,weights:those}:some;
}
function selectAgain(everything=false){
  clearTimeout(weightTimer);weightTimer=null;
  const n=++selectRequest,failure=showsRanking(currentStep)?"The selection couldn't be updated. Is Photo Curator still running?":NOT_SAVED;
  let sent=[];
  return selecting=hasOptions().then(has=>{
      if(!has)return {status:0,d:{error:failure}};
      const body=everything?chosenOptions():changedOptions();
      // During a search they stay: the window that started it sends them once more at its end.
      if(runningStep!=='finish'){sent=[...changedHere];changedHere.clear();}
      onTheWay.add(sent);
      return ask('/api/weights',{body,failure});})
    .then(({status,d})=>{
      onTheWay.delete(sent);
      if(d.error)sent.forEach(name=>changedHere.add(name));
      if(status&&n!==selectRequest)return !d.error;   // outdated
      if(d.error){toast(d.error,'bad');return false;}
      showChanged(takeOptions(d.options));
      // The app still has the ranking of the folder before, or none after a restart.
      if(isRunning?d.folder===runFolder:isRanked()&&d.folder===folder)renderRanking(d);
      else if(!isRunning&&isRanked()&&showsRanking(currentStep)){rankedFolder=null;activateStep(currentStep);}
      return true;});
}
/* ---- what the app holds ---- */
/* The page sends no options before it has those of the app: they would be the defaults of this script,
   or from before another window changed them. `optionsKnown` says whether it has them, and `changedHere`
   has the names of those that the user changed on this page and that the app doesn't have yet, with each
   weight on its own. */
let optionsKnown=false, readingOptions=null;
const changedHere=new Set();
const onTheWay=new Set();                  // such names, of each request that has no answer yet
/* Resolves to what the app holds, or to null if it doesn't answer. */
const readState=()=>new Promise(done=>keepAsking(()=>ask('/api/state'),d=>{done(d);},()=>done(null)));
/* Resolves as readState() does, and takes the answer. */
function readOptions(){
  return readingOptions=readingOptions||readState().then(held=>{
    readingOptions=null;if(held)takeState(held);
    return held;});
}
/* Resolves to whether the page has the app's options, and asks for them if not. */
const hasOptions=async()=>optionsKnown||!!await readOptions();
/* Into the variables, with the names that chosenOptions() sends. What was changed here stays as it is,
   also if the app can have got it after it gave this answer.
   Returns the names of those that are different now. */
function takeOptions(options){
  const mine=chosenOptions(),now={...mine,...options,weights:{...weights,...options.weights}};
  [...changedHere,...[...onTheWay].flat()].forEach(name=>{if(name in mine)now[name]=mine[name];else now.weights[name]=weights[name];});
  useOptions(now);
  return Object.keys(now).filter(name=>JSON.stringify(now[name])!==JSON.stringify(mine[name]));
}
/* What another window changed, into the controls of this step. They stay the same ones: the user can
   be moving one right now. */
function showChanged(names){
  if(!names.length)return;
  const has=(...those)=>those.some(name=>names.includes(name)),top=document.getElementById('topn'),typed=top&&top.value;
  fillControls();
  if(top&&!has('topn'))top.value=typed;      // it can be empty while the user types another number
  if(has('type')&&currentStep==='cull'){setupFilterBar();if(photos.length)renderCullStep(photos);}
  // Also if the page has asked for the people but not shown them yet.
  if(has('alike')&&currentStep==='people'&&(peopleShown||folder&&folder===peopleFolder))loadPeople();
  if(currentStep==='rank')coverageSwitched();
  if(has('suggest_crops','suggest_brighter')&&currentStep==='finish'){
    ['crops','brighter'].forEach(kind=>{document.getElementById(kind+'Problem').innerHTML='';});
    showStartBtn();checkSuggestions();}
}
/* And into the variables and the controls, when the page is loaded or follows a step. */
function takeState(held){
  takeOptions(held.options);
  optionsKnown=true;rankedFolder=held.ranked_folder;
  renderSettings();showStartBtn();
  if(currentStep==='cull'){setupFilterBar();if(photos.length)renderCullStep(photos);}
}
/* When a step ends that this page only followed: another window can have changed an option since. */
async function takeStateAgain(){
  let last;
  do{last=selecting;await last;}while(last!==selecting);      // what was changed here gets there first
  optionsKnown=false;
  await readOptions();
}
/* ---- installing what People needs ---- */
/* People and Rank show the same box. Nothing is downloaded before the user presses the button.
   The download runs in the app, so it goes on when this page shows something else. */
let installRequest=0;
function installPlace(){                     // where the box belongs now, or null
  if(currentStep==='people'&&!isRunning&&!peopleShown){
    const inside=document.querySelector('#gallery .install-place');
    if(inside)return inside;
    const g=document.getElementById('gallery');
    g.innerHTML='<div class="empty"><div class="icon">👥</div><div class="title"></div><div class="install-place"></div></div>';
    return g.querySelector('.install-place');}
  return currentStep==='rank'&&peopleCoverage?document.getElementById('coverageProblem'):null;
}
/* What is missing (`needs`), and how the download goes. Resolves as ask() does. */
async function askInstall(){
  // In this order: if the download ends in between, the second answer knows the file.
  const s=await ask('/api/progress/install');
  if(s.status!==200)return s;
  const {status,d}=await ask('/api/people/problem');
  return {status,d:{needs:d,download:s.d}};
}
/* Ask the app what is missing, and show it. Resolves to whether something is, or to null without an
   answer. */
async function checkInstall(){
  const n=++installRequest,{status,d}=await askInstall();
  if(status!==200)return null;
  if(n===installRequest&&showInstall(d.needs,d.download))followInstall(d.needs);
  return !!d.needs.problem;
}
/* Returns whether it shows a download that runs. */
function showInstall(d,s){
  const old=document.querySelector('.install');
  if(!d.problem&&!old)return false;          // there was nothing to install
  const place=installPlace();
  if(!place)return false;
  const state=!d.problem?'done':s.running?'running':!d.can_install?'broken':s.error?'failed':'offer';
  let box=place.querySelector('.install');
  if(!box||box.dataset.state!==state){
    const focused=!!box&&box.contains(document.activeElement);
    box=document.createElement('div');box.className='install';box.dataset.state=state;
    const files=(d.files||[]).map(f=>`<li>${esc(f.title)}: ${esc(f.size)} from ${esc(f.host)}, licence ${esc(f.licence)}</li>`).join('');
    const what=files&&`<p>Photo Curator can download what is missing:</p><ul>${files}</ul><p>The download says nothing about you or your photos. After that, everything works offline again.</p>`;
    box.innerHTML={
      offer:()=>`<p role="status">⚠️ ${esc(d.problem)}</p>${what}<button class="btn">${d.problem.includes('damaged')?'Install again':'Install'}</button>`,
      running:()=>`<p role="status">Downloading what People needs. You can use the other steps meanwhile.</p><div class="progress-bar" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100"><div class="progress-fill"></div></div><p class="install-text"></p><button class="btn stopping">Stop</button>`,
      failed:()=>`<p role="alert">⚠️ ${esc(s.error)}</p><button class="btn">Try again</button>
        <p style="margin-top:12px">Or install it by hand. Download this file, also on another computer:</p>${d.files.map(f=>`<code>${esc(f.url)}</code>`).join('')}
        <p>Put it into this folder without changing its name, and then press <b>Start</b>:</p><code>${esc(d.folder)}</code>`,
      broken:()=>`<p role="status">⚠️ ${esc(d.problem)}</p>`,
      done:()=>`<p role="status" tabindex="-1">✅ People recognition is installed. Press <b>Start</b> to use it.</p>`
    }[state]();
    place.replaceChildren(box);
    if(currentStep==='people')place.previousElementSibling.textContent=state==='done'?'People is ready':state==='broken'?"People can't be used":'People needs an extra file';
    const b=box.querySelector('button');       // not disabled meanwhile, or it would lose the focus
    if(b)b.onclick=()=>{if(b.dataset.busy)return;b.dataset.busy='1';state==='running'?stopInstall(b):startInstall(d,s);};
    if(focused)(b||box.querySelector('[tabindex]')||startBtn).focus();     // the keyboard keeps its place
    if(currentStep==='rank')box.scrollIntoView({block:'nearest'});
  }
  if(state==='running'){
    box.querySelector('.progress-fill').style.width=s.progress+'%';
    box.querySelector('.progress-bar').setAttribute('aria-valuenow',s.progress);
    box.querySelector('.install-text').textContent=s.status;}
  return state==='running';
}
/* If the connection is lost, the download may go on. "Try again" then leads back to it. */
function followInstall(needs){
  // If not, the user has opened another step.
  const n=installRequest,isShown=()=>n===installRequest&&!!document.querySelector('.install');
  keepAsking(askInstall,d=>isShown()&&showInstall(needs=d.needs,d.download),
    ()=>{if(isShown())showInstall(needs,{error:LOST});});
}
function startInstall(d,s){
  installRequest++;                          // an answer from before is outdated
  showInstall(d,{running:true,progress:0,status:'Connecting…'});      // at once, or a quick error looks like nothing happened
  const b=document.querySelector('.install button');
  if(b)b.dataset.busy='1';                   // nothing to stop yet
  fetch('/api/install/people',{method:'POST'}).then(r=>r.json()).then(r=>{if(r.error)toast(r.error,'bad');return checkInstall();})
    .then(missing=>{if(missing===null)throw new Error('no answer');})
    .catch(()=>{toast("The download couldn't be started. Is Photo Curator still running?",'bad');showInstall(d,s);})
    .finally(()=>{if(b)delete b.dataset.busy;});
}
function stopInstall(b){
  b.textContent='Stopping…';
  fetch('/api/stop/install',{method:'POST'}).catch(()=>{delete b.dataset.busy;b.textContent='Stop';});
}
/* Without what People Coverage needs, offer to install it. Resolves as checkInstall() does. */
async function checkCoverage(){return peopleCoverage?checkInstall():false;}
/* The box for that depends on whether People Coverage is on, and not on the number. `coverageWasOn`
   is what the box in Rank was made for, so that it stays while the slider only changes the number. */
let coverageWasOn=false;
function coverageSwitched(){
  if(!!peopleCoverage===coverageWasOn)return;
  coverageWasOn=!!peopleCoverage;
  document.getElementById('coverageProblem').innerHTML='';
  checkCoverage();
}
/* The number of People Coverage at its slider. */
function sayCoverage(){
  const control=document.getElementById('peopleCoverage');if(!control)return;
  const text=peopleCoverage?String(peopleCoverage):'off';
  document.getElementById('coverageVal').textContent=text;control.setAttribute('aria-valuetext',text);
}
/* What suggestions need is part of the app, so it is only missing if that is damaged. Each
   switch says why it can't be used. Resolves to whether one that is on can't, or to null without an
   answer. */
async function checkSuggestions(){
  const check=async(kind,isOn)=>{
    if(!isOn())return false;
    const {status,d:{problems}}=await ask(`/api/${kind}/problems`), box=document.getElementById(kind+'Problem');
    if(status!==200)return null;
    if(box&&isOn())box.innerHTML=problems.map(p=>`⚠️ ${esc(p)}`).join('<br>');
    if(box&&problems.length)box.scrollIntoView({block:'nearest'});
    return problems.length>0;};
  const all=await Promise.all([check('crops',()=>suggestCrops),check('brighter',()=>suggestBrighter)]);
  return all.includes(null)?null:all.includes(true);
}
const suggests=()=>suggestCrops||suggestBrighter;
function applyStepStats(){
  // Show only the stat rows relevant to the current step so irrelevant zeros
  // (e.g. Sharp/Blurry/Unique while Ranking) don't look like errors.
  document.querySelectorAll('.stat-row[data-steps]').forEach(row=>{
    row.style.display=row.dataset.steps.split(' ').includes(currentStep)?'':'none';
  });
}
/* The settings that the variables have, into the controls of this step. */
function fillControls(){
  const fill=(control,value)=>{if(control)control[typeof value==='boolean'?'checked':'value']=value;},
    say=(label,text)=>{if(label)label.textContent=text;},opt=currentStep==='cull'?strictness:similarity;
  fill(document.getElementById('opt'),opt);say(document.getElementById('optVal'),opt.toFixed(2));
  fill(document.getElementById('cAdaptive'),adaptive);
  fill(document.getElementById('cRescue'),rescue);
  fill(document.getElementById('pairMode'),pairMode);
  fill(document.getElementById('alike'),alike);say(document.getElementById('alikeVal'),alike.toFixed(2));
  CATS.forEach(([k])=>{fill(document.getElementById('w_'+k),weights[k]);say(document.getElementById('wv_'+k),weights[k]);});
  fill(document.getElementById('topn'),topn);
  fill(document.getElementById('peopleCoverage'),peopleCoverage);sayCoverage();
  fill(document.getElementById('suggestCrops'),suggestCrops);
  fill(document.getElementById('suggestBrighter'),suggestBrighter);
}
function renderSettings(){
  applyStepStats();
  document.getElementById('settingsPanel').innerHTML=(currentStep==='cull'?'':'<div class="slider-value" id="datesUsed"></div>')+settingsHTML(currentStep);
  renderDates();
  const opt=document.getElementById('opt'),val=document.getElementById('optVal');
  if(opt){
    opt.oninput=()=>{const n=parseFloat(opt.value);val.textContent=n.toFixed(2);
      if(currentStep==='cull'){strictness=n;changedHere.add('strictness');}else{similarity=n;changedHere.add('similarity');}
      scheduleReweight();};}
  if(currentStep==='cull'){
    const ad=document.getElementById('cAdaptive'),rs=document.getElementById('cRescue');
    ad.onchange=()=>{adaptive=ad.checked;changedHere.add('adaptive');selectAgain();};
    rs.onchange=()=>{rescue=rs.checked;changedHere.add('rescue');selectAgain();};}
  const pm=document.getElementById('pairMode');
  if(pm)pm.onchange=()=>{pairMode=pm.value;changedHere.add('pairs');selectAgain();};
  const al=document.getElementById('alike');
  if(al)al.oninput=()=>{alike=parseFloat(al.value);changedHere.add('alike');document.getElementById('alikeVal').textContent=alike.toFixed(2);
    scheduleReweight();clearTimeout(alikeTimer);if(peopleShown)alikeTimer=setTimeout(loadPeople,140);};
  if(currentStep==='rank'){renderWeights();
    const tn=document.getElementById('topn'),pc=document.getElementById('peopleCoverage');
    tn.oninput=()=>{const n=Number(tn.value);if(Number.isInteger(n)&&n>=SETTINGS.topn.min&&n<=SETTINGS.topn.max){topn=n;changedHere.add('topn');scheduleReweight();}};
    tn.onchange=()=>{tn.value=topn;};      // what isn't a number within the limits doesn't count
    pc.oninput=()=>{peopleCoverage=Number(pc.value);changedHere.add('people_coverage');sayCoverage();coverageSwitched();scheduleReweight();};
    coverageWasOn=!!peopleCoverage;checkCoverage();
    const rw=document.getElementById('resetWeights');if(rw)rw.onclick=()=>{weights=defaultWeights();CATS.forEach(([k])=>changedHere.add(k));renderWeights();scheduleReweight();};}
  if(currentStep==='people')offerDeletingFaces();
  if(currentStep==='finish'){
    const sc=document.getElementById('suggestCrops'),sb=document.getElementById('suggestBrighter');
    const changed=kind=>{document.getElementById(kind+'Problem').innerHTML='';
      showStartBtn();checkSuggestions();selectAgain();};
    sc.onchange=()=>{suggestCrops=sc.checked;changedHere.add('suggest_crops');changed('crops');};
    sb.onchange=()=>{suggestBrighter=sb.checked;changedHere.add('suggest_brighter');changed('brighter');};
    checkSuggestions();}
  fillControls();
}

/* Switch the visible step (used by tab clicks AND God mode). */
function activateStep(step){
  currentStep=step;
  document.querySelectorAll('.step').forEach(x=>{const on=x.dataset.step===step;
    x.classList.toggle('active',on);if(on)x.setAttribute('aria-current','step');else x.removeAttribute('aria-current');});
  renderSettings();showStartBtn();
  document.getElementById('progressWrap').style.display='none';  // clear stale summary
  const again=showsRanking(step)&&isRanked();     // then the answer fills the gallery
  document.getElementById('gallery').innerHTML=again?'':emptyHTML(currentStep);
  photos=step==='cull'&&folder&&folder===culledFolder?culled:[];
  lastRankSig='';lastCullSig='';lastStep=null;
  gPage=0;lastGallerySig='';gItems=[];document.getElementById('pager').style.display='none';
  setupFilterBar();
  peopleShown=false;
  clearRanking();
  if(photos.length){
    renderCullStep(photos);document.getElementById('sImages').textContent=photos.length;
    [['sSharp','sharp'],['sSoft','soft'],['sBlurry','blurry']].forEach(([id,tier])=>{
      document.getElementById(id).textContent=photos.filter(p=>p.tier===tier).length;});}
  if(step==='people'){if(folder&&folder===peopleFolder)loadPeople();else checkInstall();}
  // Other weights, the slider and the ignored people in People, and marks in Cull can have
  // changed the TOP N since it was last shown.
  if(again)selectAgain();
  showUsedDates();
}
/* Another folder was chosen. The ranking and the dates belong to one folder. */
function chooseFolder(f){
  const before=isRanked();folder=f;loadDates();
  if(!isRunning&&showsRanking(currentStep)&&before!==isRanked())activateStep(currentStep);
  else showUsedDates();
}
/* step tabs (blocked while a step is running) */
let stepChosen=false;                      // whether the user has opened a step since the page was loaded
document.querySelectorAll('.step').forEach(t=>t.onclick=()=>{
  if(isRunning){toast('Stop the current step first.','bad');return;}
  stepChosen=true;activateStep(t.dataset.step);
});
renderSettings();

/* cull filter chips */
let cullFilter='all', lastFmtSig='';
/* Whether the page has all photos of the chosen folder, and so knows which file types there are. */
const knowsTypes=()=>culledAll&&!!folder&&folder===culledFolder;
const fmtSig=()=>[knowsTypes(),...new Set(photos.map(p=>p.raw?p.fmt||'RAW':p.heic?'HEIC':'').sort())].join();
/* The order of the photos that Finish shows, and of the faces of a person in People. Exactly one
   is selected. It only changes what is shown: the ranks and an export stay the same. The browser
   remembers both, like the profile of the export. */
const ORDERS=[['rank','By rank','The best photos first'],['date','By date','In the order in which the photos were taken']];
const rememberedOrder=key=>remembered(key)==='date'?'date':'rank';
let finishOrder=rememberedOrder('finishOrder'), peopleOrder=rememberedOrder('peopleOrder');
function orderChips(selected,ranked=true){
  return ORDERS.map(([k,label,title])=>{const off=k==='rank'&&!ranked;
    return `<button class="chip${k===selected?' active':''}" data-order="${k}" aria-pressed="${k===selected}"`
      +` title="${off?'Rank this folder first':title}"${off?' disabled':''}>${label}</button>`;}).join('');
}
const byDate=(a,b)=>(!a.taken)-(!b.taken)||(a.taken<b.taken?-1:a.taken>b.taken?1:0)||a.rank-b.rank;
/* A list of photos of the ranking that nothing else uses, in the order that the step shows. */
const inShownOrder=list=>currentStep==='finish'&&finishOrder==='date'?list.sort(byDate):list;
/* People: the app says which order it used, and whether the folder is ranked. */
function showPeopleOrder(d){
  const bar=document.getElementById('filterBar');
  bar.innerHTML=orderChips(d.order,d.ranked);bar.style.display='flex';
  bar.querySelectorAll('.chip[data-order]').forEach(c=>c.onclick=()=>{peopleOrder=c.dataset.order;
    remember('peopleOrder',peopleOrder);loadPeople();});
}
function setupFilterBar(){
  const bar=document.getElementById('filterBar');
  if(currentStep==='cull'){
    lastFmtSig=fmtSig();
    const opts=[['all','All'],['sharp','Sharp'],['soft','Soft ★'],['blurry','Blurry']];
    // Per-format chips (NEF, CR2, ARW, ...) built from what's actually loaded.
    const rawFmts=[...new Set(photos.filter(p=>p.raw).map(p=>p.fmt||'RAW'))].sort();
    const hasHeic=photos.some(p=>p.heic);
    const types=[['all','All types'],['raw','RAW only'],['jpg','JPG only'],
      ...(hasHeic?[['heic','HEIC only']]:[]),
      ...(rawFmts.length>1?rawFmts.map(f=>['ext:'+f.toLowerCase(),f+' only']):[])];
    if(!types.some(([k])=>k===cullType)){
      // Until all photos are known, the one that the app holds stays: one of them can still have it.
      if(photos.length&&knowsTypes()){cullType='all';changedHere.add('type');}
      else types.push([cullType,cullType.replace('ext:','').toUpperCase()+' only']);}
    bar.style.display='flex';
    bar.innerHTML=opts.map(([k,l])=>`<button class="chip${k===cullFilter?' active':''}" data-f="${k}">${l}</button>`).join('')
      +`<span class="chip-sep"></span>`
      +types.map(([k,l])=>`<button class="chip${k===cullType?' active':''}" data-t="${k}">${l}</button>`).join('');
    bar.querySelectorAll('.chip[data-f]').forEach(c=>c.onclick=()=>{cullFilter=c.dataset.f;
      bar.querySelectorAll('.chip[data-f]').forEach(x=>x.classList.toggle('active',x.dataset.f===cullFilter));
      renderCullStep(photos);});
    bar.querySelectorAll('.chip[data-t]').forEach(c=>c.onclick=()=>{cullType=c.dataset.t;
      bar.querySelectorAll('.chip[data-t]').forEach(x=>x.classList.toggle('active',x.dataset.t===cullType));
      changedHere.add('type');selectAgain();renderCullStep(photos);});
    return;
  }
  // In Finish, renderRanking() shows them together with the photos. Each one is a switch.
  bar.innerHTML=currentStep!=='finish'?'':Object.entries(SUGGESTED).map(([kind,{label}])=>
    `<button class="chip${finishFilter.has(kind)?' active':''}" data-kind="${kind}" aria-pressed="${finishFilter.has(kind)}">${label}</button>`).join('')
    +'<span class="chip-sep"></span>'+orderChips(finishOrder);
  bar.querySelectorAll('.chip[data-order]').forEach(c=>c.onclick=()=>{finishOrder=c.dataset.order;
    remember('finishOrder',finishOrder);
    bar.querySelectorAll('.chip[data-order]').forEach(x=>{const on=x.dataset.order===finishOrder;
      x.classList.toggle('active',on);x.setAttribute('aria-pressed',on);});
    renderRank(ranked);});
  bar.querySelectorAll('.chip[data-kind]').forEach(c=>c.onclick=()=>{
    const kind=c.dataset.kind,on=!finishFilter.has(kind);
    if(on)finishFilter.add(kind);else finishFilter.delete(kind);
    c.classList.toggle('active',on);c.setAttribute('aria-pressed',on);
    renderRank(ranked);showReview();});
  bar.style.display='none';
}
setupFilterBar();
document.getElementById('gallery').innerHTML=emptyHTML(currentStep);  // step explainer on load

/* shortcuts */
function sdLabel(p){const parts=p.split(/[\\/]/).filter(Boolean);
  const tail=parts.slice(-2).join('/');
  const m=/^([A-Za-z]:)/.exec(p);return m?m[1]+' '+tail:tail;}
function loadShortcuts(){fetch('/api/shortcuts').then(r=>r.json()).then(d=>{
  let h='';(d.sd||[]).forEach(o=>{const p=(typeof o==='string')?o:o.path;
    const br=(o&&o.brand)?(' · '+o.brand):'';
    h+=`<button class="shortcut" data-p="${esc(p)}"><span class="tag sd">SD${br}</span>${esc(sdLabel(p))}</button>`;});
  (d.recent||[]).slice(0,4).forEach(p=>h+=`<button class="shortcut" data-p="${esc(p)}"><span class="tag recent">RECENT</span>${esc(sdLabel(p))}</button>`);
  if(d.rawpy===false)h=`<div style="background:#fff3cd;border:1px solid #ffc107;border-radius:8px;`
    +`padding:8px 10px;font-size:11px;line-height:1.5;margin-bottom:6px">⚠️ <b>RAW support off</b> — `
    +`rawpy is not installed, so CR2/NEF/ARW/DNG files are skipped.<br>`
    +`From source: run <code>pip install -r requirements.txt -c packaging/constraints.txt</code> in the source folder and restart. `
    +`With a bundle: download it again.</div>`+h;
  if(d.heif===false)h=`<div style="background:#fff3cd;border:1px solid #ffc107;border-radius:8px;`
    +`padding:8px 10px;font-size:11px;line-height:1.5;margin-bottom:6px">⚠️ <b>HEIC support off</b> — `
    +`pillow-heif is not installed, so iPhone .heic files are skipped.<br>`
    +`From source: run <code>pip install -r requirements.txt -c packaging/constraints.txt</code> in the source folder and restart. `
    +`With a bundle: download it again.</div>`+h;
  if(!(d.sd||[]).length)h+=`<div style="font-size:11px;color:var(--muted);margin-top:6px">No memory card detected \u2014 insert one (it appears here automatically) or use Browse.</div>`;
  document.getElementById('shortcuts').innerHTML=h;
  document.querySelectorAll('.shortcut').forEach(b=>b.onclick=()=>{chooseFolder(b.dataset.p);document.getElementById('folderInput').value=folder;});});}
loadShortcuts();
setInterval(()=>{if(!document.hidden)loadShortcuts();},8000);  // pick up a card inserted later
document.getElementById('folderInput').oninput=e=>chooseFolder(e.target.value.trim());
document.getElementById('browseBtn').onclick=()=>ask('/api/browse',{body:null,limit:null,failure:"The folder couldn't be chosen. Is Photo Curator still running?"}).then(({d})=>{
  if(d.error)toast(d.error,'bad');
  if(d.folder){chooseFolder(d.folder);document.getElementById('folderInput').value=folder;loadShortcuts();}});

/* start / stop (the same button toggles) */
let isRunning=false, runningStep=null;
let starting=false, stopWanted=false;    // whether a start is on its way, and whether to stop that step then
const startBtn=document.getElementById('startBtn');
function setStartBtn(running){
  isRunning=running;
  startBtn.textContent=running?'■ Stop':'🚀 Start';
  startBtn.classList.toggle('stopping',running);
  showStartBtn();
}
/* In Finish, there is only something to start if an improvement is on and the folder is ranked. */
function showStartBtn(){startBtn.hidden=currentStep==='finish'&&!isRunning&&!(suggests()&&isRanked());}
/* The page shows a step that runs from now on, or one that ran already, for the folder f. */
function showRunning(step,f){
  runningStep=step;runFolder=f;runCoverage=peopleCoverage;
  document.getElementById('progressWrap').style.display='block';
  document.getElementById('progressFill').style.width='0';document.getElementById('progressText').textContent='…';
  if(step!=='finish'){                     // which keeps the TOP N as it is
    document.getElementById('gallery').innerHTML='';
    lastRankSig='';lastCullSig='';lastStep=step;
    gPage=0;lastGallerySig='';document.getElementById('pager').style.display='none';
    peopleShown=false;
    clearRanking();
    if(step==='people')document.getElementById('filterBar').style.display='none';   // its faces are gone
    if(step==='people')peopleFolder=null;else rankedFolder=null;
    if(step==='cull')culledFolder=null;
    selectRequest++;                       // an answer about the last ranking is outdated
  }
  setStartBtn(true);
  if(step==='people')document.getElementById('sPeople').textContent=0;
}
const stepName=step=>step[0].toUpperCase()+step.slice(1);
function startStep(step){
  const before=[rankedFolder,culledFolder,peopleFolder];
  showRunning(step,folder);starting=true;
  // Carry the Cull file-type filter (RAW only / JPG only) into Dedup & Rank.
  if((step==='dedup'||step==='rank')&&cullType!=='all'){
    const tl=cullType.startsWith('ext:')?cullType.slice(4).toUpperCase():cullType.toUpperCase();
    toast('Continuing with '+tl+' files only — switch the Cull filter to "All types" to include everything','');
  }
  ask('/api/run/'+step,{limit:null,
    // No connection, or an error in the app, whose answer is not JSON.
    failure:`${godMode?'God Mode stopped, because ':''}${stepName(step)} couldn't be started. Is Photo Curator still running?`,
    body:{folder,...selectedRange(),...chosenOptions()}})
    .then(async({status,d})=>{
      if(!status){                           // the app can have taken the start all the same
        const held=await readState();
        if(held&&held.running===step&&held.running_folder===runFolder)d={};}
      if(status===409){                      // another step runs: follow it, with the app's options
        toast(d.error+(d.folder===folder?'':'. Its folder: '+d.folder),'bad');
        optionsKnown=false;changedHere.clear();
        const held=await readOptions();
        if(held)refuseStep(step,'',before,()=>joinStep(d.running,d.folder,held));
        else refuseStep(step,LOST,before);
        return;}
      if(d.error){refuseStep(step,d.error,before);return;}
      const stop=stopWanted;starting=stopWanted=false;
      if(stop)doStop();
      follow(step);});
}
/* The run never started, so all results are as before, and a Stop was for nothing. `join` follows the
   step that runs instead. */
function refuseStep(step,reason,before,join){
  if(reason)toast(reason,'bad');
  starting=stopWanted=startBtn.disabled=false;
  runningStep=null;[rankedFolder,culledFolder,peopleFolder]=before;setStartBtn(false);
  if(join)join();
  else if(showsRanking(step))activateStep(step);
  else{                                    // not activateStep(), which draws the settings of the step anew
    document.getElementById('progressWrap').style.display='none';
    document.getElementById('gallery').innerHTML=emptyHTML(step);
    if(step==='cull'&&folder===culledFolder)renderCullStep(culled);
    if(step==='people'){if(folder===peopleFolder)loadPeople();else checkInstall();}}
  if(godResolve){const r=godResolve;godResolve=null;godAbort=true;r();}
}
function follow(step,joined=false){
  if(['cull','dedup','rank'].includes(step))finishFilter.clear();          // the ranking is gone
  setTimeout(()=>poll(step,joined),200);
}
/* This step was running already, for the folder f: it was started before this page was loaded, or
   in another window. So the page takes the options that the app holds. */
function joinStep(step,f,held){
  if(step==='cull')culledFolder=null;        // what the last one showed says nothing about this one
  takeState(held);
  if(showsRanking(step))rankedFolder=null;   // or activateStep() would ask for the ranking, which comes with the progress
  activateStep(step);showRunning(step,f);
  runCoverage=false;                         // the app says what is on now, not what the step was started with
  if(step==='finish')rankedFolder=held.ranked_folder;
  follow(step,true);
}
async function doStart(){
  const step=currentStep;
  if(!folder){toast('Pick a folder first','bad');return;}
  if(step!=='finish'&&datesRefused(step))return;                     // Finish has its photos already
  if(!await canStart())toast(`${stepName(step)} couldn't be started. Is Photo Curator still running?`,'bad');
  else if(step===currentStep)startStep(step);
}
/* A start sends the options too. */
async function canStart(){
  if(optionsKnown)return true;
  startBtn.disabled=godBtn.disabled=true;
  const has=await hasOptions();
  startBtn.disabled=godBtn.disabled=false;
  return has;
}
/* Before the app has taken a start, it would forget a Stop, or stop that step of another window.
   If the app doesn't get the Stop, the step goes on, and the button can stop it again. */
function doStop(){
  if(!runningStep)return;
  const step=runningStep;
  startBtn.textContent='Stopping…';startBtn.disabled=true;
  if(starting){stopWanted=true;return;}
  ask('/api/stop/'+step,{body:null,failure:`${stepName(step)} couldn't be stopped. Is Photo Curator still running?`}).then(({d})=>{
    startBtn.disabled=false;
    if(d.error){toast(d.error,'bad');if(runningStep===step)setStartBtn(true);}});
}
startBtn.onclick=()=>{ isRunning?doStop():doStart(); };

/* ---- God mode: run Cull → Dedup → Rank back-to-back, and go on to Finish ---- */
let godMode=false, godAbort=false, godResolve=null;
const godBtn=document.getElementById('godBtn');
function setGodBtn(on){ godBtn.textContent=on?'■ Stop God Mode':'⚡ God Mode · Run All'; godBtn.classList.toggle('stopping',on); }
async function godRun(){
  if(!folder){toast('Pick a folder first','bad');return;}
  if(isRunning){toast('Stop the current step first.','bad');return;}
  if(datesRefused('cull'))return;
  // Else the user would only find out after Cull and Dedup.
  const coverageMissing=await canStart()?await checkCoverage():null;
  const suggestionsMissing=coverageMissing===false&&await checkSuggestions();
  if(coverageMissing===null||suggestionsMissing===null){
    toast("God Mode couldn't be started. Is Photo Curator still running?",'bad');
    return;}
  if(coverageMissing){
    activateStep('rank');
    toast('People Coverage needs people recognition, which can\'t be used. Nothing was started.','bad');
    return;}
  if(suggestionsMissing){
    activateStep('finish');
    toast('The suggestions in Finish need a file that can\'t be used. Nothing was started.','bad');
    return;}
  if(isRunning||godMode)return;
  godMode=true;godAbort=false;setGodBtn(true);startBtn.disabled=true;
  const chosen=folder,improve=suggests();
  try{
    for(const step of ['cull','dedup','rank','finish']){
      if(folder!==chosen&&!godAbort){godAbort=true;toast('You chose another folder, so God Mode stopped.','bad');}
      if(godAbort)break;
      if(step==='finish'&&!ranked.length)return;       // Rank says why
      activateStep(step);
      if(step==='finish'&&!improve)continue;
      const ended=await new Promise(res=>{ godResolve=res; startStep(step); });
      if(!godAbort&&ended.outcome!=='finished'){
        const name=stepName(step);
        godAbort=true;
        toast(ended.outcome==='failed'?`God Mode stopped, because ${name} failed. ${ended.status}`:`God Mode stopped, because ${name} was stopped.`,'bad');}
    }
    if(folder!==chosen&&!godAbort){godAbort=true;toast('You chose another folder, so God Mode stopped.','bad');}
    if(!godAbort)toast('✨ God mode complete — your TOP photos are ready to export','good');
  } finally {
    godMode=false;setGodBtn(false);startBtn.disabled=false;
    // The photos on the page are those of the folder before.
    if(folder!==chosen&&showsRanking(currentStep))activateStep(currentStep);
  }
}
godBtn.onclick=()=>{
  if(godMode){ godAbort=true; doStop(); toast('Stopping God mode…','bad'); }
  else godRun();
};
/* The page can't follow the step any more. It may still run: then the next Start is refused, and
   leads back to it. So nothing counts as done, and what the page shows of it stays. */
function loseStep(step,joined){
  toast(godMode?`God Mode stopped, because the connection to Photo Curator was lost during ${stepName(step)}. Is it still running?`:LOST,'bad');
  document.getElementById('progressText').textContent='The connection was lost.';
  runningStep=null;setStartBtn(false);
  if(folder!==runFolder&&!godMode&&(joined||showsRanking(step)))activateStep(step);      // another one is chosen
  if(godResolve){const r=godResolve;godResolve=null;godAbort=true;r();}
}
async function askProgress(step,joined){
  const answer=await ask('/api/progress/'+step);
  if(joined&&answer.status===200&&!answer.d.running)await takeStateAgain();
  return answer;
}
function poll(step,joined){
  keepAsking(()=>askProgress(step,joined),d=>{
    document.getElementById('progressFill').style.width=d.progress+'%';
    document.getElementById('progressText').textContent=d.status;
    if(d.range)sayUsedDates(d.range);
    const st=d.stats||{};
    if('images'in st)document.getElementById('sImages').textContent=st.images;
    if('sharp'in st)document.getElementById('sSharp').textContent=st.sharp;
    if('blurry'in st)document.getElementById('sBlurry').textContent=st.blurry;
    if('soft'in st)document.getElementById('sSoft').textContent=st.soft;
    if('groups'in st)document.getElementById('sGroups').textContent=st.groups;
    if('faces'in st)document.getElementById('sFaces').textContent=st.faces;
    takeDecisions(step,d);
    if(step==='people'){if(!d.running&&!(joined&&folder!==runFolder))loadPeople();}
    else if(showsRanking(step))renderRanking(d);
    else if(step==='cull'){
      if(!d.running){culled=d.photos||[];culledFolder=runFolder;culledAll=d.outcome==='finished';}
      renderCullStep(d.photos||[]);}
    else renderGallery(d.photos||[]);
    if(!d.running){
      // Finished: keep the summary line visible (full bar + "Done in … · Sharp
      // N (x%) / Soft … / Blurry …") instead of hiding it.
      document.getElementById('progressFill').style.width='100%';
      runningStep=null;
      if(step==='rank')rankedFolder=d.folder;
      setStartBtn(false);
      if(d.progress===100&&(step==='people'||step==='rank'&&(runCoverage||d.coverage&&d.coverage.applied)))peopleFolder=runFolder;
      if(showsRanking(step))showExportControls();
      if(folder!==runFolder&&!godMode&&(joined||showsRanking(step))){      // another one is chosen
        if(joined)for(const kind in st){const id='s'+kind[0].toUpperCase()+kind.slice(1);document.getElementById(id).textContent=0;}
        activateStep(step);}
      else if(step==='finish'||joined&&step==='rank')selectAgain();      // for what was changed just now
      showUsedDates();
      // God mode: let the orchestrator advance to the next step, or stop.
      if(godResolve){const r=godResolve;godResolve=null;r(d);}}
    return d.running;
  },()=>loseStep(step,joined));
}

/* ---- radar ---- */
function radarSVG(metrics,size=210){
  const cx=size/2,cy=size/2,R=size/2-30,n=metrics.length;
  const ang=i=>-Math.PI/2+i*2*Math.PI/n,pt=(i,r)=>[cx+Math.cos(ang(i))*r,cy+Math.sin(ang(i))*r];
  let grid='';[0.25,0.5,0.75,1].forEach(f=>{const p=metrics.map((m,i)=>pt(i,R*f).map(v=>v.toFixed(1)).join(',')).join(' ');grid+=`<polygon points="${p}" fill="none" stroke="rgba(255,255,255,.18)"/>`;});
  const col=i=>catColor(i,n);
  let sp='',lb='';metrics.forEach((m,i)=>{const[x,y]=pt(i,R);sp+=`<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="rgba(255,255,255,.18)"/>`;
    const[lx,ly]=pt(i,R+15);lb+=`<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" font-size="9.5" font-weight="600" fill="${col(i)}" text-anchor="middle" dominant-baseline="middle">${m.label}</text>`;});
  // data vertices + a full multi-colour fill: each wedge blends its two corner colours
  const dpt=metrics.map((m,i)=>pt(i,R*Math.max(0,Math.min(1,(m.value||0)/100))));
  const uid='rg'+(radarSVG._n=(radarSVG._n||0)+1);
  let defs='',fill='';
  for(let i=0;i<n;i++){const j=(i+1)%n;const[ax,ay]=dpt[i],[bx,by]=dpt[j];const gid=uid+'_'+i;
    defs+=`<linearGradient id="${gid}" gradientUnits="userSpaceOnUse" x1="${ax.toFixed(1)}" y1="${ay.toFixed(1)}" x2="${bx.toFixed(1)}" y2="${by.toFixed(1)}"><stop offset="0" stop-color="${col(i)}"/><stop offset="1" stop-color="${col(j)}"/></linearGradient>`;
    fill+=`<polygon points="${cx},${cy} ${ax.toFixed(1)},${ay.toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}" fill="url(#${gid})" fill-opacity=".5" stroke="none"/>`;}
  const dp=dpt.map(p=>p.map(v=>v.toFixed(1)).join(',')).join(' ');
  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}"><defs>${defs}</defs>${grid}${sp}${fill}<polygon points="${dp}" fill="none" stroke="rgba(255,255,255,.65)" stroke-width="1.5"/>${lb}</svg>`;
}

/* ---- renderers ---- */
const EMPTY='<div class="empty"><div class="icon">🎞️</div><div>No results</div></div>';
function emptyHTML(step){
  const C={
    cull:['✂️','Step 1 · Cull','Drop the out-of-focus shots before anything else.',
      ['🔍 Measures real sharpness — haze &amp; night skies aren’t mistaken for blur',
       '🟢 Sharp &nbsp;·&nbsp; 🟠 Soft (recoverable) &nbsp;·&nbsp; 🔴 Blurry',
       '📁 Pick a folder, then press <b>Start</b>']],
    dedup:['🪢','Step 2 · Dedup','Collapse burst sequences down to a single best frame.',
      ['📸 Near-identical shots are grouped automatically',
       '⭐ The sharpest frame wins — labelled “Best of N”',
       '🚀 Press <b>Start</b> — uses your Cull keepers, or the whole folder']],
    rank:['🏆','Step 3 · Rank','Surface your very best photos.',
      ['🎯 Scores composition, lighting, focus, color &amp; contrast',
       '🥇 Shows your TOP N with a per-photo radar chart',
       '🚀 Press <b>Start</b>, then go on to <b>Finish</b> to export them']],
    finish:['🎁','Step 4 · Finish','Improve and export your TOP photos.',
      ['🏆 First, this folder has to be ranked: run <b>Rank</b>, or <b>God Mode</b> for everything',
       '✂️ Suggests closer crops and brighter faces, if you switch that on. You decide about each one',
       '⬇️ Exports your TOP N. Your originals never change']],
    people:['👥','People','See who is in which photos.',
      ['🙂 Finds the faces in all photos, and shows the same person in one row',
       '🔒 No names, and nothing leaves your computer',
       '📁 Pick a folder, then press <b>Start</b>']]
  };
  const c=C[step]||C.cull;
  return `<div class="empty"><div class="icon">${c[0]}</div>
    <div class="title">${c[1]}</div><p>${c[2]}</p>
    <div class="lines">${c[3].map(l=>`<div>${l}</div>`).join('')}</div></div>`;
}
function dedupCard(p){
  const path=String(p.path).replace(/"/g,'&quot;');
  // The badge tells you this frame won a burst ("Best of N"); the info line says how many
  // near-duplicates were set aside. The raw sharpness number (used only to pick the winner) is
  // no longer shown — it wasn't meaningful. The caller sets data-i.
  const g=p.group||1;
  const cls=p.kept?'kept':(p.rejected?'rejected':'');
  return `<div class="photo-card ${cls}" data-i="" data-path="${path}"><div class="badge good">${g>1?('★ Best of '+g):'KEPT'}</div>
    <img class="photo-img" src="${p.thumb}" loading="lazy" decoding="async">
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span></div><div class="photo-score" style="font-weight:500;opacity:.75">${g>1?((g-1)+' similar set aside'):'Original'}</div></div></div>`;
}
/* ---- included photos ---- */
/* The paths of the photos that the user included, for the folder of each step's results, as its
   last answer had them. Rank and Finish show the same ranking. */
const includedOf={cull:new Set(),dedup:new Set(),rank:new Set(),people:new Set()};
const decidedIn=step=>includedOf[step==='finish'?'rank':step];
const isIncluded=path=>decidedIn(currentStep).has(path);
function takeDecisions(step,d){if(d&&d.decisions)includedOf[step==='finish'?'rank':step]=new Set(d.decisions.included);}
/* The cards of the step that is shown say which photos are included. The galleries keep their
   cards when nothing else changed, so this goes over them after each one is drawn. */
function markIncluded(){
  const mine=decidedIn(currentStep);
  document.querySelectorAll('#gallery .photo-card').forEach(card=>{
    const on=mine.has(card.dataset.path);let mark=card.querySelector('.mine');
    card.classList.toggle('included',on);
    if(on&&!mark){mark=document.createElement('div');mark.className='mine';mark.textContent='★ Included';
      mark.title='You included this photo: it is always selected';card.appendChild(mark);}
    else if(!on&&mark)mark.remove();});
}
let lastGallerySig='', gPage=0, gItems=[];
const PAGE_SIZE=400;
function renderGallery(items){drawGallery(items);markIncluded();}
function drawGallery(items){   /* dedup: paginated + reconciling (order-stable) */
  gItems=items;photos=items;const g=document.getElementById('gallery');
  if(lastStep!==currentStep){g.innerHTML='';lastGallerySig='';lastStep=currentStep;gPage=0;}
  if(!items.length){g.innerHTML=EMPTY;lastGallerySig='';updatePager();document.getElementById('sShowing').textContent=0;return;}
  const pages=Math.max(1,Math.ceil(items.length/PAGE_SIZE));
  if(gPage>=pages)gPage=pages-1;if(gPage<0)gPage=0;
  const start=gPage*PAGE_SIZE,end=Math.min(items.length,start+PAGE_SIZE);
  const slice=items.slice(start,end);
  // Signature includes the page + group size so paging and growing clusters
  // ("Best of N") always re-render; reconcile within.
  const sig=gPage+'#'+slice.map(p=>p.path+':'+(p.group||1)).join('|');
  if(sig===lastGallerySig){updatePager();document.getElementById('sShowing').textContent=items.length;return;}
  lastGallerySig=sig;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  // Reuse existing card nodes by path so reordering/paging never duplicates
  // thumbnails or reloads images. data-i keeps the GLOBAL index (lightbox).
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  slice.forEach((p,k)=>{const i=start+k;const key=String(p.path);let node=existing[key];
    if(node){
      // Keep reused cards in sync. For Dedup show "Best of N"/"no duplicates"
      // (never the raw sharpness number); the badge updates as clusters grow.
      const g=p.group||1;
      const b=node.querySelector('.badge');
      const sc=node.querySelector('.photo-score');
      if(b)b.textContent=(g>1?('★ Best of '+g):'KEPT');
      if(sc)sc.textContent=(g>1?((g-1)+' similar set aside'):'Original');
      node.dataset.i=i;delete existing[key];}
    else{const w=document.createElement('div');w.innerHTML=dedupCard(p);node=w.firstElementChild;node.dataset.i=i;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
  updatePager();
  document.getElementById('sShowing').textContent=items.length;
}
function updatePager(){
  const pager=document.getElementById('pager');if(!pager)return;
  const total=gItems.length,pages=Math.max(1,Math.ceil(total/PAGE_SIZE));
  if(currentStep!=='dedup'||total<=PAGE_SIZE){pager.style.display='none';return;}
  const start=gPage*PAGE_SIZE+1,end=Math.min(total,(gPage+1)*PAGE_SIZE);
  pager.style.display='flex';
  pager.innerHTML=`<button id="pgPrev" ${gPage===0?'disabled':''}>← Prev</button>`
    +`<span>Page ${gPage+1} / ${pages} · ${start}–${end} of ${total}</span>`
    +`<button id="pgNext" ${gPage>=pages-1?'disabled':''}>Next →</button>`;
  document.getElementById('pgPrev').onclick=()=>{if(gPage>0){gPage--;lastGallerySig='';renderGallery(gItems);window.scrollTo(0,0);}};
  document.getElementById('pgNext').onclick=()=>{if(gPage<pages-1){gPage++;lastGallerySig='';renderGallery(gItems);window.scrollTo(0,0);}};
}
const COVER_LABEL=p=>[p.for_coverage?'For coverage':'',p.blurred_face?'Blurred face':''].filter(Boolean).join(' · ');
const COVER_TITLE=p=>[p.for_coverage?'Selected so that everyone appears':'',
  p.blurred_face?'Someone has no sharper face in another photo':''].filter(Boolean).join('. ');
/* The suggestions that are still to be decided. The labels, the numbers and the filters in
   Finish all follow from this. */
const SUGGESTED={crop:{label:'Crop suggested',open:p=>!!p.crops&&!p.cropped},
  light:{label:'Dark faces',open:p=>!!p.brighter&&!p.brighter.accepted&&!p.brighter.kept}};
/* The filters in Finish that are on. They only change what is shown, not the TOP N. */
const finishFilter=new Set();
const isShown=p=>currentStep!=='finish'||!finishFilter.size||[...finishFilter].some(kind=>SUGGESTED[kind].open(p));
/* Only Finish shows improvements: the scores in Rank are for the photo as it is. */
const CROP_LABEL=p=>currentStep!=='finish'?'':p.cropped?'Cropped':SUGGESTED.crop.open(p)?SUGGESTED.crop.label:'';
const LIGHT_LABEL=p=>currentStep!=='finish'||!p.brighter?'':p.brighter.accepted?'Brightened':SUGGESTED.light.open(p)?SUGGESTED.light.label:'';
const RANK_THUMB=p=>currentStep==='finish'&&p.accepted_thumb||p.thumb;
const improvable=p=>!!(p.crops||p.brighter&&!p.brighter.kept);
function rankCard(p,idx){const path=String(p.path).replace(/"/g,'&quot;');
  return `<div class="photo-card kept" data-i="${idx}" data-path="${path}"><div class="rank-num">${p.rank!=null?p.rank:idx+1}</div>
    <div class="badge cover" title="${COVER_TITLE(p)}"${COVER_LABEL(p)?'':' hidden'}>${COVER_LABEL(p)}</div>
    <div class="thumb"><img class="photo-img" src="${esc(RANK_THUMB(p))}" loading="lazy" decoding="async">
      <div class="marks"><div class="badge crop"${CROP_LABEL(p)?'':' hidden'}>${CROP_LABEL(p)}</div><div class="badge light"${LIGHT_LABEL(p)?'':' hidden'}>${LIGHT_LABEL(p)}</div></div></div>
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span>
      <button class="remove-btn" data-path="${path}" title="Remove from the TOP photos (does not delete the file)">✕ Remove</button></div>
      ${currentStep==='rank'?`<div class="photo-score">${p.score}</div>`:''}</div></div>`;}
const NOT_SHOWN=()=>`No photo here has the label ${[...finishFilter].map(kind=>`“${SUGGESTED[kind].label}”`).join(' or ')}. `
  +`Switch the filter${finishFilter.size>1?'s':''} off to see all photos.`;
let rankView=[];                           // the photos of the TOP N that are shown
function renderRank(items){drawRank(items);markIncluded();}
function drawRank(items){
  photos=items;rankView=inShownOrder(items.filter(isShown));const g=document.getElementById('gallery');
  if(lastStep!==currentStep){g.innerHTML='';lastRankSig='';lastStep=currentStep;}
  const filtered=currentStep==='finish'&&finishFilter.size&&items.length;
  document.getElementById('sShowing').textContent=filtered?`${rankView.length} of ${items.length}`:items.length;
  if(!rankView.length){
    g.innerHTML=EMPTY;lastRankSig='';
    if(filtered||allRemoved)g.querySelector('.empty div:last-child').textContent=filtered?NOT_SHOWN()
      :'You removed all of these photos. “restore all” in the sidebar brings them back.';
    return;}
  const sig=rankView.map(p=>p.rank+':'+p.path+':'+p.score+':'+COVER_LABEL(p)+':'+CROP_LABEL(p)+':'+LIGHT_LABEL(p)+':'+RANK_THUMB(p)).join('|');if(sig===lastRankSig)return;lastRankSig=sig;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  rankView.forEach((p,idx)=>{let node=existing[p.path];
    if(node){const rn=node.querySelector('.rank-num');if(rn)rn.textContent=p.rank!=null?p.rank:idx+1;
      const sc=node.querySelector('.photo-score');if(sc)sc.textContent=p.score;
      const cv=node.querySelector('.badge.cover');cv.textContent=COVER_LABEL(p);cv.title=COVER_TITLE(p);cv.hidden=!COVER_LABEL(p);
      const im=node.querySelector('.photo-img');
      [['crop',CROP_LABEL(p)],['light',LIGHT_LABEL(p)]].forEach(([kind,text])=>{
        const b=node.querySelector('.badge.'+kind);b.textContent=text;b.hidden=!text;});
      if(askedFor(im)!==RANK_THUMB(p))im.src=RANK_THUMB(p);
      node.dataset.i=idx;delete existing[p.path];}
    else{const w=document.createElement('div');w.innerHTML=rankCard(p,idx);node=w.firstElementChild;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
}
let ranked=[];                             // the ranking that is shown, if any
let allRemoved=false;                      // nothing is selected because the user removed it
/* The included photos that a filter of the user leaves out: the first three, each with the reason. */
function notSelected(out){
  if(!out.length)return '';
  const more=out.length-3;
  return `⚠️ Included, but not selected: ${out.slice(0,3).map(p=>`${p.name} (${p.reason})`).join(', ')}${more>0?` and ${more} more`:''}. `;
}
function renderRanking(d){
  takeDecisions('rank',d);
  if(!showsRanking(currentStep))return;    // the user has opened another step since
  ranked=d.photos;allRemoved=!!d.all_removed;setRemoved(d.removed,d.taken_out);renderRank(ranked);
  if(currentStep==='finish')document.getElementById('filterBar').style.display=ranked.length||d.removed?'flex':'none';
  const again=currentStep==='rank'?'Press Start':'Run Rank again',part=d.only_scored;
  document.getElementById('cullChanged').textContent=(part?`⚠️ Only ${part.scored} of ${part.total} photos were scored, so better ones can be missing from this TOP N. ${again} to score the others. `:'')
    +(d.cull_changed?`⚠️ You changed in Cull which photos are kept, so this TOP N can be out of date. ${again} to update it. `:'')
    +(d.included_changed?`⚠️ You changed which photos are included, so this TOP N can be out of date. ${again} to update it. `:'')
    +notSelected(d.included_out||[])
    +(d.only_included?`★ You included ${d.only_included} photos, which is more than TOP ${topn}: all of them are selected, and no others. `:'')
    +(d.without_dedup?`⚠️ ${d.without_dedup}, so this TOP N can have duplicates. Run Dedup and then Rank again to leave them out.`:'');
  renderAppear(d.coverage);renderSuggestions(d);showNotApplied();showExportControls();
}
function clearRanking(){
  ranked=rankView=[];setRemoved(0);document.getElementById('cullChanged').textContent='';
  document.getElementById('sShowing').textContent=0;
  renderAppear(null);renderSuggestions({});showNotApplied();showExportControls();}
/* How many improvements there are in the TOP N. For each kind, `d` says whether all were looked
   for, or has null if its suggestions are off. What was accepted counts then too. */
function renderSuggestions(d){
  const inFinish=currentStep==='finish',count=n=>n===1?'1 photo':n+' photos';
  const text=(known,used,open,what,many,done,kept=0)=>[
    open?`${count(open)} with ${what}.`
      :known&&known.complete?(used+kept?`No other suggestions for ${many}.`:`No suggestions for ${many} in these photos.`):'',
    used?`${count(used)} ${done}.`:''].filter(Boolean).join(' ');
  const n=test=>inFinish?ranked.filter(test).length:0;
  const crops=text(d.crop_suggestions,n(p=>p.cropped),n(SUGGESTED.crop.open),'a suggestion for a crop','crops','cropped');
  const light=text(d.brighter_suggestions,n(p=>p.brighter&&p.brighter.accepted),n(SUGGESTED.light.open),'dark faces','brighter versions','brightened',n(p=>p.brighter&&p.brighter.kept));
  const show=(id,icon,t)=>{document.getElementById(id).textContent=inFinish&&t?icon+' '+t:'';return inFinish&&!!t;};
  const any=[show('cropText','✂️',crops),show('lightText','☀️',light),show('notSearched','🔎',d.not_searched)].includes(true);
  document.getElementById('cropLine').hidden=!any;
  showReview();
}
function showReview(){document.getElementById('cropReview').hidden=currentStep!=='finish'||!rankView.some(improvable);}
document.getElementById('cropReview').onclick=()=>{
  lbList=rankView.filter(improvable);if(!lbList.length)return;
  openLb(0,true);(document.querySelector('#lbCompare button')||document.getElementById('lbStage')).focus();};
/* Who appears in the TOP N, and the faces of those who don't. */
let appearSig='';
function renderAppear(c){
  const box=document.getElementById('appear'),sig=JSON.stringify(c||null);
  box.style.display=c?'block':'none';
  if(sig===appearSig)return;
  appearSig=sig;box.replaceChildren();
  if(!c)return;
  const say=(text,cls)=>{const p=document.createElement('p');p.textContent=text;if(cls)p.className=cls;box.appendChild(p);};
  if(!c.applied){say('👥 '+c.message);return;}
  // Those who are missing come first. The label of each face says why it is here.
  const list=[...c.missing,...c.ignored],show=()=>{
    const faces=document.createElement('div');faces.className='faces';
    list.forEach((f,i)=>faces.appendChild(faceButton(list,i,f.reason)).classList.toggle('ignored',i>=c.missing.length));
    if(list.length)box.appendChild(faces);};
  if(!c.people){
    say(`👥 ${c.ignored.length?'You ignore everyone who was recognised':'No people were found'}, so these are the photos with the best scores.`);
    show();return;}
  const people=n=>n===1?'1 person':n+' people';
  const who=c.ignored.length?"you don't ignore":'who was recognised',ignored=c.ignored.length?` You ignore ${people(c.ignored.length)}.`:'';
  // How many appear as often as the user chose. Once is what appearing means.
  const often=c.each===2?'twice':c.each+' times',some=`${c.reached||'none'} of them at least ${often}`;
  const all=c.each>1&&c.reached===c.people?' at least '+often:'';
  if(!c.missing.length)say((c.people===1?`👥 The only person ${who} appears${all||(c.each>1?`, but not ${often}`:'')}.`
    :`👥 Everyone ${who} appears${all}: ${people(c.people)}.${c.each>1&&!all?` ${some[0].toUpperCase()+some.slice(1)}.`:''}`)+ignored);
  else say(`👥 ${c.covered} of ${people(c.people)} appear${c.covered===1&&c.people===1?'s':''}${c.each>1&&c.covered?', '+some:''}.${ignored||' Not covered:'}`);
  show();
  say('People who were not recognised can still be missing.','muted');
}
/* ---- people ---- */
/* A face that opens its photo. `old` can have the button from before, whose image is loaded. */
function faceButton(list,i,label,old){
  const f=list[i];let b=old&&old[f.thumb];
  if(!b){b=document.createElement('button');b.className='face';b.dataset.src=f.thumb;
    const img=document.createElement('img');img.loading='lazy';img.decoding='async';img.alt='';img.src=f.thumb;b.appendChild(img);}
  while(b.children.length>1)b.lastChild.remove();
  if(label){const s=document.createElement('span');s.textContent=label;b.appendChild(s);}
  b.title=f.name;b.setAttribute('aria-label',(label?label+', ':'')+'open '+f.name);
  b.onclick=()=>{lbList=list;openLb(i);};
  return b;
}
/* The button that deletes face data, with what the last one did. The page asks before it does. */
function offerDeletingFaces(said='',focus=false){
  const box=document.getElementById('faceData');
  box.innerHTML=`<button class="btn plain">Delete face data…</button><div class="slider-value" role="status" style="margin-top:6px;overflow-wrap:anywhere">${esc(said)}</div>`;
  const b=box.querySelector('button');b.onclick=askDeletingFaces;if(focus)b.focus();
}
function askDeletingFaces(){
  const box=document.getElementById('faceData');
  if(isRunning||godMode){toast('Stop the current step first.','bad');return;}
  box.innerHTML=`<div class="notice" role="group" aria-labelledby="deleteFacesAsk"><p id="deleteFacesAsk"><b>Delete the face data of all photo folders?</b> This removes where faces are, the descriptions that tell people apart, whom you ignore and the face thumbnails. It can't be undone.</p>
    <p>Your photos, the tiers you set by hand and the crops and brighter versions you accepted stay. People stays installed.</p>
    <div style="display:flex;gap:8px"><button class="btn stopping">Delete</button><button class="btn plain">Cancel</button></div></div>`;
  const [yes,no]=box.querySelectorAll('button');
  no.onclick=()=>offerDeletingFaces('',true);
  box.firstChild.onkeydown=e=>{if(e.key==='Escape'&&!yes.disabled)no.onclick();};
  yes.onclick=()=>{yes.disabled=no.disabled=true;yes.textContent='Deleting…';deleteFaces();};
  no.focus();
}
function deleteFaces(){
  fetch('/api/people/delete',{method:'POST'}).then(r=>r.json().then(d=>({d,refused:r.status===400})))
    .catch(()=>({d:{error:"The face data couldn't be deleted. Is Photo Curator still running?"},refused:true})).then(({d,refused})=>{
      if(!refused){peopleFolder=null;peopleRequest++;}      // also if a part is left, the app no longer shows it
      if(currentStep!=='people'){toast(d.error||'Face data deleted',d.error?'bad':'good');if(!refused&&showsRanking(currentStep))selectAgain();return;}
      if(!refused)activateStep('people');
      offerDeletingFaces(d.error||(d.deleted?'All face data was deleted.':'There was no face data.')
        +(d.damaged.length?` This damaged file was kept and can still contain some. Delete it yourself if you don't need it: ${d.damaged.join(', ')}`:''),true);});
}
function loadPeople(){
  const n=++peopleRequest;
  fetch('/api/people?alike='+alike+'&order='+peopleOrder).then(r=>r.json()).then(d=>{
    if(n!==peopleRequest||currentStep!=='people'||isRunning)return;   // outdated
    if(d.error)toast(d.error,'bad');else{takeDecisions('people',d);renderPeople(d);}});
}
// Rows are one line high. Those that don't fit get a button that shows all faces, because
// not every mouse can scroll sideways.
function markLongRows(){
  document.querySelectorAll('.person:not(.open)').forEach(row=>{const f=row.querySelector('.faces');
    row.classList.toggle('long',f.scrollWidth>f.clientWidth);});}
window.addEventListener('resize',markLongRows);
function openRow(row,open){
  row.classList.toggle('open',open);
  const b=row.querySelector('.show-all');b.textContent=open?'Show less':'Show all';b.setAttribute('aria-expanded',open);}
const isIgnored=person=>person.every(f=>f.ignored);
/* The button that ignores a person or undoes it. `box` has their faces and gets dimmed; it
   stays where it is, or the next face would slide under the pointer. `show` says the rest. */
function ignoreButton(box,person,name,show){
  const b=document.createElement('button');let busy=false;b.className='ignore';
  const update=()=>{const on=isIgnored(person);box.classList.toggle('ignored',on);
    b.textContent=on?'Undo':'Ignore';b.setAttribute('aria-label',on?`Undo: ${name} is ignored`:'Ignore '+name);show(on);};
  b.onclick=()=>{
    if(busy)return;
    const ignored=!isIgnored(person);busy=true;
    ask('/api/people/ignore',{body:{ignored,faces:person.map(f=>({path:f.path,number:f.number}))},failure:NOT_SAVED})
      .then(({d})=>{
        busy=false;
        if(d.error){toast(d.error,'bad');return;}
        box.style.minHeight=box.getBoundingClientRect().height+'px';      // also if what `show` says gets shorter
        person.forEach(f=>{f.ignored=ignored;});update();
        if(box.isConnected)countPeople();
        // Meanwhile the page has asked for something that depends on it.
        else if(showsRanking(currentStep))selectAgain();
        else if(peopleShown)loadPeople();});};
  update();return b;
}
let countPeople=()=>{};   // the numbers in the People view, without those who are ignored
function renderPeople(d){
  const g=document.getElementById('gallery'),old={};
  peopleShown=true;
  // Rows change with the slider, so an open one is recognised by its faces.
  const open=new Set([...g.querySelectorAll('.person.open .face')].map(b=>b.dataset.src));
  document.getElementById('sPeople').textContent=d.people.length;
  if(!d.people.length&&!d.ignored.length&&!d.partly.length&&!d.small.length){
    document.getElementById('filterBar').style.display='none';
    g.innerHTML='<div class="empty"><div class="icon">👥</div><div>No faces found</div></div>';return;}
  showPeopleOrder(d);
  const add=(parent,tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;
    if(text!=null)e.textContent=text;parent.appendChild(e);return e;};
  // Faces that are already on the page move to their new place without loading again.
  g.querySelectorAll('.face').forEach(b=>old[b.dataset.src]=b);
  const all=document.createElement('div');all.className='people';
  const heading=(title,count,text)=>{const n=add(add(all,'h2','',title+' '),'span','',count);add(all,'p','',text);return n;};
  const face=(parent,list,i,label)=>parent.appendChild(faceButton(list,i,label,old));
  const rows=(people,first)=>people.forEach((p,k)=>{
    const name='Person '+(first+k),row=add(all,'div','person'),label=add(row,'div','person-label',name);
    add(label,'span','',p.length+' photos');
    const more=add(label,'button','show-all');more.title='Faces of '+name;
    more.onclick=()=>{openRow(row,!row.classList.contains('open'));markLongRows();};
    const note=document.createElement('span');note.className='note';
    label.append(ignoreButton(row,p,name,on=>{const n=p.filter(f=>f.ignored).length;
      note.textContent=on?'Ignored':n?`${n} of ${p.length} faces ignored`:'';}),note);
    const strip=add(row,'div','faces');p.forEach((_,i)=>face(strip,p,i));
    openRow(row,p.some(f=>open.has(f.thumb)));});
  const singles=(people,first)=>{const box=add(all,'div','faces'),list=people.map(p=>p[0]);
    people.forEach((p,i)=>{
      const name='Person '+(first+i),single=add(box,'div','single'),b=face(single,list,i,name);
      single.appendChild(ignoreButton(single,p,name,on=>faceButton(list,i,on?'Ignored':name,{[p[0].thumb]:b})));});};
  const split=people=>[people.filter(p=>p.length>1),people.filter(p=>p.length===1)];
  const [several,once]=split(d.people),[severalIgnored,onceIgnored]=split(d.ignored),counts=[];
  if(several.length){
    counts.push([heading('In several photos',several.length,'Each row is one person. Select a face to open its photo.'),several,false]);
    rows(several,1);}
  if(once.length){
    counts.push([heading('In one photo',once.length,'Each face is one person who was not recognised in another photo.'),once,false]);
    singles(once,several.length+1);}
  if(d.ignored.length){
    counts.push([heading('Ignored',d.ignored.length,"People Coverage selects no photos for them. Someone counts again when a face that you didn't ignore joins theirs."),d.ignored,true]);
    rows(severalIgnored,d.people.length+1);
    if(onceIgnored.length)singles(onceIgnored,d.people.length+severalIgnored.length+1);}
  countPeople=()=>{
    counts.forEach(([n,people,ignored])=>{n.textContent=people.filter(p=>isIgnored(p)===ignored).length;});
    document.getElementById('sPeople').textContent=[...d.people,...d.ignored].filter(p=>!isIgnored(p)).length;};
  if(d.partly.length){
    heading('Only partly visible',d.partly.length,'Faces at the edge of a photo that are not alike enough to one that is completely visible. They can be of a person above, and the same person can be in here more than once.');
    const box=add(all,'div','faces');d.partly.forEach((_,i)=>face(box,d.partly,i));}
  if(d.small.length){
    heading('Too small to compare',d.small.length,`Faces under ${PEOPLE.smallest} pixels, often in the background. The same person can be in here more than once.`);
    const box=add(all,'div','faces');d.small.forEach((_,i)=>face(box,d.small,i));}
  g.replaceChildren(all);
  markLongRows();
}
/* ---- cull (3-tier, reconciling, filterable) ---- */
let cullView=[], lastCullSig='';
const TIER_NAME={sharp:'Sharp',soft:'Soft',blurry:'Blurry'};
const NEXT_TIER={sharp:'soft',soft:'blurry',blurry:'sharp'};
function cullCardHtml(p,idx){const path=String(p.path).replace(/"/g,'&quot;');
  const cls=p.tier==='sharp'?'kept':p.tier==='soft'?'soft':'rejected';
  return `<div class="photo-card ${cls}" data-i="${idx}" data-path="${path}" data-tier="${p.tier}">
    <button class="badge ${p.badgeType} badge-tier" data-path="${path}" data-tier="${p.tier}" title="Click to change: Sharp → Soft → Blurry">⇄ ${p.badge}</button>
    <img class="photo-img" src="${p.thumb}" loading="lazy" decoding="async">
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span><span class="ftype${p.raw?'':(p.heic?' heic':' jpg')}">${p.fmt||(p.raw?'RAW':p.heic?'HEIC':'JPG')}</span></div><div class="photo-score">${p.score}</div></div></div>`;}
function renderCullStep(items){drawCullStep(items);markIncluded();}
function drawCullStep(items){
  photos=items;
  // Rebuild the type chips if a new format appeared during the run, and when all photos are known.
  if(fmtSig()!==lastFmtSig)setupFilterBar();
  cullView=items.filter(p=>(cullFilter==='all'||p.tier===cullFilter)
    &&(cullType==='all'||(cullType==='raw'?!!p.raw
      :cullType==='heic'?!!p.heic
      :cullType==='jpg'?(!p.raw&&!p.heic)
      :('ext:'+String(p.fmt||'').toLowerCase())===cullType)));
  const g=document.getElementById('gallery');
  if(!cullView.length){g.innerHTML=EMPTY;lastCullSig='';lastStep=currentStep;document.getElementById('sShowing').textContent=0;return;}
  const sig=cullView.map(p=>p.path+':'+p.tier).join('|');
  if(sig===lastCullSig&&lastStep===currentStep)return;
  lastCullSig=sig;lastStep=currentStep;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  cullView.forEach((p,idx)=>{let node=existing[p.path];
    if(node&&node.dataset.tier===p.tier){node.dataset.i=idx;delete existing[p.path];}
    else{if(node)node.remove();const w=document.createElement('div');w.innerHTML=cullCardHtml(p,idx);node=w.firstElementChild;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
  document.getElementById('sShowing').textContent=cullView.length;
}
/* From the gallery and from the large view. Resolves to whether the app has it. */
function cullSetTier(path,tier){
  return ask('/api/toggle-status',{body:{path,tier},failure:NOT_SAVED}).then(({d})=>{
    if(d.error){toast(d.error,'bad');return false;}
    // The user can have opened another step since: then `photos` are those of that step.
    const inCull=currentStep==='cull',pp=(inCull?photos:culled).find(x=>x.path===path);
    if(pp){pp.tier=d.tier;pp.badge=d.badge;pp.badgeType=d.badgeType;pp.kept=d.kept;pp.rejected=!d.kept;}
    if(!inCull)return true;
    document.getElementById('sSharp').textContent=d.sharp;document.getElementById('sSoft').textContent=d.soft;document.getElementById('sBlurry').textContent=d.blurry;
    lastCullSig='';renderCullStep(photos);return true;});
}

/* ---- remove / restore (rank and finish) ---- */
function setRemoved(n,inFinish=0){document.getElementById('removedN').textContent=n;
  document.getElementById('takenOut').textContent=inFinish?` (${inFinish} in Finish, not replaced)`:'';
  document.getElementById('removedBox').style.display=n>0?'block':'none';}
/* What the user decides about a photo is saved for its folder. The answer is the ranking, which
   follows at once. Resolves to whether the app has it. */
function changeDecision(body){
  return ask('/api/decision',{body,failure:NOT_SAVED}).then(({d})=>{
    if(d.error){toast(d.error,'bad');return false;}
    if(body.path)Object.values(includedOf).forEach(mine=>{   // every step that has the photo shows it
      if(body.choice==='included')mine.add(body.path);else mine.delete(body.path);});
    renderRanking(d);
    if(!showsRanking(currentStep))markIncluded();
    return true;});
}
function removePhoto(path){return changeDecision({path,choice:'removed',step:currentStep});}
function restoreAll(){changeDecision({restore:true});}
/* Include a photo, or no longer. Dedup then keeps another photo of its group, which it says. */
function includePhoto(path,on){
  const step=currentStep;
  return changeDecision({path,choice:on?'included':null,step}).then(async saved=>{
    if(saved&&step==='dedup'&&!isRunning){
      const {d}=await ask('/api/progress/dedup');
      if(currentStep==='dedup'&&d.photos){takeDecisions('dedup',d);renderGallery(d.photos);}}
    return saved;});
}
document.getElementById('restoreAll').onclick=restoreAll;

/* ---- gallery clicks ---- */
document.getElementById('gallery').addEventListener('click',e=>{
  const rm=e.target.closest('.remove-btn');if(rm){e.stopPropagation();removePhoto(rm.dataset.path);return;}
  const tg=e.target.closest('.badge-tier');
  if(tg){e.stopPropagation();cullSetTier(tg.dataset.path,NEXT_TIER[tg.dataset.tier||'sharp']);return;}
  const c=e.target.closest('.photo-card');if(!c)return;
  lbList=(currentStep==='cull'?cullView:showsRanking(currentStep)?rankView:photos).slice();
  openLb(parseInt(c.dataset.i));});

/* ---- lightbox ---- */
let lbReview=false;                        // only the photos with improvements, one after the other
let lbSkip=new Set();                      // those whose brightness was decided before the review
let lbPart='crop';                         // which kind is compared, if the photo has both
let lbHad=new Set();                       // those it has had: they stay, whatever is decided
let lbGone=null;                           // the photo removed here, until the user goes on
const lbPhotos=()=>inShownOrder(photos.filter(p=>lbHad.has(p.path)||isShown(p)&&(!lbReview||improvable(p))));
/* The kinds of improvements of a photo. That of the filter comes first if only one is on. */
const lbParts=p=>{
  const parts=currentStep==='finish'&&p?[p.crops&&'crop',p.brighter&&'light'].filter(Boolean):[];
  return finishFilter.size===1&&finishFilter.has('light')?parts.reverse():parts;};
const lbAsked=p=>lbParts(p).filter(part=>part!=='light'||!lbReview||!lbSkip.has(p.path));
function openLb(i,review=false){lbReview=review;lbIndex=i;lightShown={};lbGone=null;
  lbSkip=new Set(photos.filter(p=>p.brighter&&p.brighter.kept).map(p=>p.path));
  lbHad=new Set(lbList.map(p=>p.path));lbPart=lbAsked(lbList[i])[0]||'crop';
  showLb();document.getElementById('lightbox').classList.add('open');}
/* The next or previous photo. A review asks about both kinds before it goes on. */
function lbMove(by){
  lbGone=null;
  const at=lbAsked(lbList[lbIndex]),other=at.includes(lbPart)&&at[at.indexOf(lbPart)+by];
  if(lbReview&&other)lbPart=other;
  else{
    lbIndex=(lbIndex+by+lbList.length)%lbList.length;
    const parts=lbAsked(lbList[lbIndex]);
    lbPart=(lbReview&&by<0?parts[parts.length-1]:parts[0])||'crop';}
  showLb();
}
/* Opening it again also loads pictures again that couldn't be loaded. */
function closeLb(){
  holdLight(false);lbStage.dataset.key=document.getElementById('lbCompare').dataset.key='';
  showWhole('');dropAhead([]);
  document.getElementById('lightbox').classList.remove('open');}
/* After photos were removed or restored. Shows the photo that was just removed if it is back, or
   else the same one, or the next one that is left. Others can be new in the list, also in front
   of it. Another photo begins with the first part, as in lbMove(). */
function lbRefresh(){
  const before=lbList[lbIndex],wanted=[lbGone,...lbList.slice(lbIndex).map(p=>p.path)];
  lbList=lbPhotos();lbList.forEach(p=>lbHad.add(p.path));
  if(!lbList.length){closeLb();return;}
  const found=wanted.map(path=>lbList.findIndex(p=>p.path===path)).find(i=>i>=0);
  lbIndex=found===undefined?lbList.length-1:found;
  const p=lbList[lbIndex];
  if(!before||p.path!==before.path)lbPart=lbAsked(p)[0]||'crop';
  showLb();
}
const CATINFO={aesthetic:'Overall "magazine appeal" — a transparent blend of composition, color, sharpness, dynamic range and exposure.',
  composition:'Subject placement, horizon leveling and visual balance.',technical:'Exposure, dynamic range, tonal spread, white balance and noise.',
  sharpness:'Contrast-normalized focus. High = crisp; haze does NOT count as blur.',color:'Vividness plus how well the hues relate.'};
const SUBINFO={'Rule of thirds':'Closeness of the main subject to a rule-of-thirds / golden-ratio point.','Horizon level':'How level the dominant straight line is (100=straight, ~60=no clear horizon).',
  'Balance':'Even spread of visual weight left vs right.','Exposure':'Freedom from clipped blacks/whites.','Dynamic range':'Spread between deepest shadow and brightest highlight.',
  'Tonal range':'How richly tones fill the histogram (entropy).','White balance':'Neutrality of color cast (artistic warm/cool lowers it).','Noise (clean)':'Cleanliness in flat areas (high=clean).',
  'Colorfulness':'Saturation & color variety.','Color harmony':'How well dominant hues relate (analogous/complementary).'};
const GROUPS=[['composition','Composition',['Rule of thirds','Horizon level','Balance']],
  ['technical','Technical',['Exposure','Dynamic range','Tonal range','White balance','Noise (clean)']],['color','Color',['Colorfulness','Color harmony']]];
function barColor(v){return v>=70?'#22c55e':v>=45?'#f59e0b':'#ef4444';}
function barRow(label,v,info,cat,color){const t=(info||'').replace(/"/g,'&quot;');
  const fillBg=color?color:barColor(v);
  const labStyle=color?` style="color:${color};font-weight:600;border-left:3px solid ${color};padding-left:6px"`:'';
  return `<div class="bar${cat?' cat':''}" title="${label}: ${t}"><span class="lab"${labStyle}>${label}</span><span class="track"><span class="fill" style="width:${v}%;background:${fillBg}"></span></span><span class="num">${v}</span></div>`;}
function showLb(){
  const p=lbList[lbIndex];if(!p)return;
  showPhoto(p);
  document.getElementById('lbName').textContent=(p.rank!=null?'#'+p.rank+'  ':'')+p.name;
  const extra=(currentStep==='dedup')
    ? ((p.group>1)?('   ·   Best of '+p.group+' ('+(p.group-1)+' set aside)'):'   ·   Original')
    : (p.score!=null&&currentStep!=='finish'?'   ·   '+p.score:'');
  document.getElementById('lbCount').textContent=(lbIndex+1)+' / '+lbList.length+extra;
  const rm=document.getElementById('lbRemove'),tg=document.getElementById('lbToggle');
  const inc=document.getElementById('lbInclude'),mine=isIncluded(p.path);
  inc.textContent=mine?'★ Included':'☆ Include';inc.setAttribute('aria-pressed',mine);inc.classList.toggle('on',mine);
  inc.title=mine?'You included this photo: it is always selected. Press to let Photo Curator decide again (I)'
    :'Always select this photo, also if it is blurry, similar to another one or scores low (I)';
  rm.style.display=(showsRanking(currentStep)&&p.rank!=null)?'inline-block':'none';
  tg.style.display=currentStep==='cull'?'inline-block':'none';
  if(currentStep==='cull')tg.textContent='⇄ '+(TIER_NAME[p.tier]||'Sharp')+' → '+(TIER_NAME[NEXT_TIER[p.tier||'sharp']]);
  const side=document.getElementById('lbSide');
  if(currentStep==='rank'&&p.scores){
    const metrics=CATS.map(([k,lab])=>({label:lab,value:(p.scores&&p.scores[k])||0}));
    let html=`<div style="text-align:center">${radarSVG(metrics,150)}</div><h3>Category scores</h3>`;
    CATS.forEach(([k,lab],ci)=>html+=barRow(lab,(p.scores&&p.scores[k])||0,CATINFO[k],true,CATCOLORS[ci]));
    const d=p.detail||{};GROUPS.forEach(([k,lab,keys])=>{const cv=(p.scores&&p.scores[k]);html+=`<h3>${lab}<span>${cv!=null?cv:''}</span></h3>`;keys.forEach(key=>{if(key in d)html+=barRow(key,d[key],SUBINFO[key]);});});
    html+=`<div style="font-size:10px;opacity:.5;margin-top:14px">Hover any row for what it measures.</div>`;
    side.style.display='block';side.innerHTML=html;
  }else{side.style.display='block';side.innerHTML=`<h3>${currentStep==='cull'?'Sharpness':'Photo'}</h3><div style="font-size:13px;opacity:.85">${esc(p.name)}</div><div style="font-size:26px;font-weight:700;margin-top:8px">${p.score!=null&&currentStep!=='finish'?p.score:''}</div>`;}
  loadExif(p.path,side);
}
/* The photo, or a comparison: the whole photo next to its crops, or the photo and its brighter
   versions in the same place. The choices stay the same elements while only what is used
   changes, so that nothing moves and the keyboard keeps its place. */
let choiceSaving=false;
const cropChoices=p=>[{image:p.whole,title:'Whole photo',label:'Keep whole photo',alt:'The whole photo',used:!p.cropped,kind:null},
  ...p.crops.map(c=>({kind:c.kind,image:c.image,used:c.accepted,title:c.zoom>1?c.zoom+'× closer':c.zoom?'Vertical':'Your crop',
    label:c.kind==='vertical'?'Use vertical crop':'Use this crop',alt:c.kind==='vertical'?'Vertical crop':'Crop'}))]
  .map(c=>({...c,use:()=>useChoice('/api/crop',{path:p.path,kind:c.kind})}));
/* A download can be cut off, for example in a remote session. Another address then keeps the
   browser from using the broken picture again. */
function loadPicture(im,url,done,tries=0){
  im.onload=()=>done(im);
  im.onerror=()=>{
    if(tries<3)setTimeout(()=>{if(im.isConnected)loadPicture(im,url,done,tries+1);},300*(tries+1));
    else{const s=document.createElement('span');s.textContent="This picture couldn't be loaded. Close this view and open it again.";
      s.className=im.className;s.dataset.kind=im.dataset.kind||'';im.replaceWith(s);done(null);}};
  im.src=url+(tries?'&again='+Date.now():'');
}
/* The small pictures of a list are loaded by the markup. One that was cut off is asked for
   again in the same way, up to three times. */
const askedFor=im=>(im.getAttribute('src')||'').replace(/[?&]again=\d+$/,'');
document.addEventListener('error',e=>{
  const im=e.target;if(!(im instanceof HTMLImageElement)||im.onerror)return;
  const url=askedFor(im);if(!url)return;
  const tries=im.dataset.asked===url?+im.dataset.tries:0;if(tries>=3)return;
  im.dataset.asked=url;im.dataset.tries=tries+1;
  setTimeout(()=>{if(im.isConnected&&askedFor(im)===url)im.src=url+(url.includes('?')?'&':'?')+'again='+Date.now();},300*(tries+1));
},true);
/* Without its address, the browser stops loading a picture that nobody will see. */
function stopPicture(im){im.onload=im.onerror=null;im.removeAttribute('src');}
/* The whole photo, on its own. */
const lbWhole=document.getElementById('lbWhole');
const wholeImage=p=>'/api/image?path='+encodeURIComponent(p.path);
function showWhole(url,name){
  if(lbWhole.dataset.url===url)return;
  lbWhole.querySelectorAll('img').forEach(stopPicture);
  lbWhole.dataset.url=url;lbWhole.classList.toggle('loading',!!url);lbWhole.replaceChildren();
  if(!url)return;
  const im=document.createElement('img');im.className='lb-img';im.alt=name;lbWhole.append(im);
  loadPicture(im,url,()=>{
    if(lbWhole.dataset.url!==url)return;
    lbWhole.classList.remove('loading');loadAhead();});
}
/* The pictures of the next and the previous photo are loaded once those of this one are there.
   The page holds on to them, so that the browser shows them without asking for them again. */
let lbAhead=[];
const picturesOf=p=>{
  const parts=lbParts(p);
  return parts.length?parts.flatMap(part=>(part==='light'?lightVersions(p):cropChoices(p)).map(c=>c.image)):[wholeImage(p)];};
const picturesNear=()=>[0,1,lbList.length-1].flatMap(by=>picturesOf(lbList[(lbIndex+by)%lbList.length]));
function dropAhead(wanted){
  lbAhead.filter(im=>!wanted.includes(im.dataset.url)).forEach(stopPicture);
  lbAhead=lbAhead.filter(im=>wanted.includes(im.dataset.url));
}
function loadAhead(){
  const lb=document.getElementById('lightbox');
  if(!lb.classList.contains('open')
    ||![...lb.querySelectorAll('#lbWhole img,#lbCompare img,#lbStage img')].every(im=>im.complete))return;
  new Set(picturesNear()).forEach(url=>{
    if(lbAhead.some(im=>im.dataset.url===url))return;
    const im=new Image();im.dataset.url=url;im.src=url;lbAhead.push(im);});
}
/* The brightness. Selecting a version only shows it: using it takes another button. */
let lightShown={};                         // {path, kind} of the version in the large picture
let lightHeld=false;                       // shows the photo as it is, until the user lets go
const LIGHT_TITLE={before:'As it is',little:'A little brighter',full:'Brighter',accepted:'Your brighter version'};
const lightVersions=p=>[{kind:'before',image:p.brighter.before,accepted:!p.brighter.accepted},...p.brighter.versions];
const lbStage=document.getElementById('lbStage'),lbLight=document.getElementById('lbLight'),
  lbUse=document.getElementById('lbUse'),lbKeep=document.getElementById('lbKeep');
function showLight(p){
  const those=lightVersions(p),strip=document.getElementById('lbVersions'),key=those.map(v=>v.image).join('|');
  if(lightShown.path!==p.path||!those.some(v=>v.kind===lightShown.kind))
    lightShown={path:p.path,kind:p.brighter.accepted?those.find(v=>v.accepted).kind:p.brighter.kept?'before':'full'};
  if(lbStage.dataset.key!==key){
    const focused=strip.contains(document.activeElement);
    lbStage.dataset.key=key;lbStage.classList.add('loading');
    lbStage.replaceChildren(...those.map(v=>{const im=document.createElement('img');im.alt='';im.dataset.kind=v.kind;return im;}));
    strip.replaceChildren(...those.map(v=>{
      const b=document.createElement('button');b.dataset.kind=v.kind;
      b.innerHTML=`<img alt=""><span>${LIGHT_TITLE[v.kind]}</span><span class="used-text"></span>`;
      b.onclick=()=>{lightShown.kind=v.kind;renderLight();};
      return b;}));
    /* All of them before the first one is shown, so that nothing flickers. */
    let open=those.length;
    [...lbStage.children].forEach((im,i)=>loadPicture(im,those[i].image,loaded=>{
      if(lbStage.dataset.key!==key)return;
      if(loaded)strip.children[i].querySelector('img').src=loaded.src;
      if(!--open){lbStage.classList.remove('loading');loadAhead();}}));
    if(focused)lbStage.focus();
  }
  renderLight();
}
function renderLight(){
  const p=lbList[lbIndex];if(lbLight.hidden||!p||!p.brighter)return;
  const those=lightVersions(p),shown=those.find(v=>v.kind===lightShown.kind),now=lightHeld?those[0]:shown;
  if(!shown)return;
  const say=LIGHT_TITLE[now.kind]+(now.accepted?' · In use':' · Not in use');
  [...lbStage.children].forEach(c=>c.classList.toggle('on',c.dataset.kind===now.kind));
  lbStage.setAttribute('aria-label',LIGHT_TITLE[now.kind]+(shown===those[0]?'':'. Hold the space bar to see the photo as it is'));
  document.getElementById('lbShown').textContent=say;
  document.querySelectorAll('#lbVersions button').forEach(b=>{
    const v=those.find(v=>v.kind===b.dataset.kind);
    b.setAttribute('aria-pressed',v===shown);b.querySelector('.used-text').textContent=v.accepted?'✓ In use':'';});
  if(shown===those[0]&&document.activeElement===lbUse)lbStage.focus();
  lbUse.style.visibility=shown===those[0]?'hidden':'';
  lbUse.textContent=shown.accepted?'✓ In use':`Use “${LIGHT_TITLE[shown.kind]}”`;lbUse.classList.toggle('done',shown.accepted);
  lbKeep.textContent=p.brighter.kept?'✓ Kept as it is':'Keep as it is';lbKeep.classList.toggle('done',p.brighter.kept);
  document.getElementById('lbHold').textContent=shown===those[0]?'':'Hold the picture or the space bar to see the photo as it is';
}
function decideLight(kind){
  const p=lbList[lbIndex];
  useChoice('/api/brighter',{path:p.path,kind},()=>{if(lightShown.path===p.path)lightShown.kind=kind||'before';});}
lbUse.onclick=()=>{if(!lbUse.classList.contains('done'))decideLight(lightShown.kind);};
lbKeep.onclick=()=>{if(!lbKeep.classList.contains('done'))decideLight(null);};
function holdLight(on){if(lightHeld!==on){lightHeld=on;renderLight();}}
lbStage.addEventListener('pointerdown',e=>{if(e.button)return;lbStage.setPointerCapture(e.pointerId);holdLight(true);});
['pointerup','pointercancel','lostpointercapture'].forEach(t=>lbStage.addEventListener(t,()=>holdLight(false)));
lbStage.addEventListener('contextmenu',e=>{if(lightHeld)e.preventDefault();});       // a long touch
window.addEventListener('blur',()=>holdLight(false));
document.addEventListener('keyup',e=>{if(e.key===' ')holdLight(false);});
document.addEventListener('keydown',e=>{
  if(e.key!==' '||lbLight.hidden||!document.getElementById('lightbox').classList.contains('open')
    ||document.activeElement.closest('button,input,select'))return;
  e.preventDefault();holdLight(true);});
/* After a click, the space bar belongs to the picture and not to the button. */
document.getElementById('lightbox').addEventListener('click',e=>{
  if(e.detail&&!lbLight.hidden&&e.target.closest('button'))lbStage.focus();});
function showPhoto(p){
  const box=document.getElementById('lbCompare');
  const parts=lbParts(p),bar=document.getElementById('lbParts');
  dropAhead(picturesNear());
  let focused=[...box.querySelectorAll('button')].indexOf(document.activeElement);
  const inLight=lbLight.contains(document.activeElement);
  if(inLight)focused=0;
  if(!parts.includes(lbPart))lbPart=parts[0]||'crop';
  if(parts.length<2&&bar.contains(document.activeElement))focused=0;       // the switch goes away
  bar.hidden=parts.length<2;
  bar.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.part===lbPart));
  const one=parts.length>0&&lbPart==='light';
  document.getElementById('lightbox').classList.toggle('comparing',parts.length>0);
  document.getElementById('lightbox').classList.toggle('one',one);
  box.hidden=!parts.length||one;lbLight.hidden=!one;
  showWhole(parts.length?'':wholeImage(p),p.name);
  if(!parts.length){
    box.replaceChildren();box.dataset.key='';
    if(focused>=0)document.getElementById('lbNext').focus();
    return;}
  if(one){
    box.replaceChildren();box.dataset.key='';showLight(p);
    if(focused>=0&&!inLight)lbStage.focus();
    return;}
  const choices=cropChoices(p);
  const key=choices.map(c=>c.image).join('|');
  if(box.dataset.key!==key){
    box.dataset.key=key;box.scrollTop=0;
    box.replaceChildren(...choices.map(c=>{
      const f=document.createElement('figure');f.className='lb-choice';
      f.innerHTML=`<span class="closer">${c.title}</span><img alt="${c.alt}"><button>${c.label}</button><span class="used-text"></span>`;
      loadPicture(f.querySelector('img'),c.image,im=>{if(im)f.style.flexGrow=im.naturalWidth/im.naturalHeight;loadAhead();});
      return f;}));
    if(focused>=0)box.querySelectorAll('button')[Math.min(focused,choices.length-1)].focus();
  }
  choices.forEach((c,i)=>{const f=box.children[i],b=f.querySelector('button');
    f.classList.toggle('used',c.used);b.setAttribute('aria-pressed',c.used);
    f.querySelector('.used-text').textContent=c.used?'✓ In use':'';
    b.onclick=()=>{if(!c.used)c.use();};});
}
function useChoice(address,what,saved){
  if(choiceSaving)return;
  choiceSaving=true;
  ask(address,{body:what,failure:NOT_SAVED}).then(({d})=>{
      choiceSaving=false;
      if(d.error){toast(d.error,'bad');return;}
      if(!showsRanking(currentStep))return;
      if(saved)saved();
      renderRanking(d);
      const now=Object.fromEntries(photos.map(p=>[p.path,p]));
      lbList=lbList.map(p=>now[p.path]||p);
      if(document.getElementById('lightbox').classList.contains('open'))showLb();});
}
/* val is HTML: pass anything read from the photo through esc() first */
function exifRow(label,val){return `<div class="exrow"><span class="lab">${label}</span><span class="val">${val}</span></div>`;}
function loadExif(path,side){
  const token=path;side.dataset.exifToken=token;
  fetch('/api/exif?path='+encodeURIComponent(path)).then(r=>r.json()).then(e=>{
    if(side.dataset.exifToken!==token)return; // user moved on
    let rows='';
    if(e.date)rows+=exifRow('Date',esc(e.date));
    if(e.time)rows+=exifRow('Time',esc(e.time.split('+')[0]));
    if(e.camera)rows+=exifRow('Camera',esc(e.camera));
    if(e.lens)rows+=exifRow('Lens',esc(e.lens));
    const settings=[e.focal,e.aperture,e.shutter,e.iso].filter(Boolean)
      .map(s=>`<span style="white-space:nowrap">${esc(s)}</span>`).join(' · ');
    if(settings)rows+=exifRow('Settings',settings);
    if(e.lat!=null&&e.lon!=null)
      rows+=exifRow('Location',`<span style="white-space:nowrap">${e.lat.toFixed(5)}, ${e.lon.toFixed(5)}</span>`);
    if(!rows)rows=`<div style="font-size:12px;opacity:.5">No EXIF metadata.</div>`;
    side.insertAdjacentHTML('beforeend',`<h3>Details</h3>${rows}`);
  }).catch(()=>{});
}

document.getElementById('lbClose').onclick=closeLb;
document.getElementById('lightbox').addEventListener('click',e=>{if(e.target.id==='lightbox')closeLb();});
document.getElementById('lbPrev').onclick=()=>lbMove(-1);
document.getElementById('lbNext').onclick=()=>lbMove(1);
document.querySelectorAll('#lbParts button').forEach(b=>b.onclick=()=>{lbPart=b.dataset.part;showLb();});
function lbRemoveCurrent(){const p=lbList[lbIndex];if(!p||p.rank==null)return;   // not in the selection
  lbGone=lbGone||p.path;
  removePhoto(p.path).then(saved=>{
    if(saved)lbRefresh();else if(lbGone===p.path)lbGone=null;});}
function lbIncludeCurrent(){const p=lbList[lbIndex];if(!p)return;
  includePhoto(p.path,!isIncluded(p.path)).then(saved=>{
    if(!saved||!document.getElementById('lightbox').classList.contains('open'))return;
    if(showsRanking(currentStep))lbRefresh();else showLb();});}
document.getElementById('lbInclude').onclick=lbIncludeCurrent;
document.getElementById('lbRemove').onclick=lbRemoveCurrent;
document.getElementById('lbToggle').onclick=()=>{const p=lbList[lbIndex];if(!p)return;
  const next=NEXT_TIER[p.tier||'sharp'];
  cullSetTier(p.path,next).then(saved=>{if(saved){p.tier=next;showLb();}});};
document.addEventListener('keydown',e=>{
  if(!document.getElementById('lightbox').classList.contains('open'))return;
  if(e.key==='Escape')closeLb();
  if(e.key==='ArrowLeft')document.getElementById('lbPrev').click();
  if(e.key==='ArrowRight')document.getElementById('lbNext').click();
  if((e.key==='i'||e.key==='I')&&!e.metaKey&&!e.ctrlKey&&!e.altKey){e.preventDefault();lbIncludeCurrent();}
  if(showsRanking(currentStep)&&(e.key==='x'||e.key==='X'||e.key==='Delete'||e.key==='Backspace')){e.preventDefault();lbRemoveCurrent();}});

/* export: runs in the background on the server, next to any other step */
const exportBtn=document.getElementById('exportBtn'), exportProfile=document.getElementById('exportProfile'),
  exportOutput=document.getElementById('exportOutput'), exportNames=document.getElementById('exportOriginalNames');
let exporting=false;
exportOutput.placeholder=DOWNLOADS;
/* Without a chosen folder, the app makes one in the downloads. It has the date by then. */
function showExportFolder(){
  const d=new Date(),day=[d.getFullYear(),d.getMonth()+1,d.getDate()].map(n=>String(n).padStart(2,'0')).join('-');
  document.getElementById('exportWhere').innerHTML=exportOutput.value.trim()?'Each export gets a new folder in here. Leave this empty for '+esc(DOWNLOADS)+'.'
    :`Goes to a new folder in ${esc(DOWNLOADS)}:<br>${day}_Photo_Curator_Photos`;
}
exportOutput.oninput=showExportFolder;
function remembered(key){try{return localStorage.getItem(key)||'';}catch(e){return '';}}
function remember(key,value){try{localStorage.setItem(key,value);}catch(e){}}
function showProfile(){
  const p=PROFILES.find(p=>p.id===exportProfile.value);
  document.getElementById('exportDescription').textContent=p.description;
  document.getElementById('exportWarning').textContent=p.warning?'⚠️ '+p.warning:'';
  showNotApplied();
}
function showNotApplied(){
  const n=ranked.filter(p=>p.cropped).length,light=ranked.filter(p=>p.brighter&&p.brighter.accepted).length;
  const copies=PROFILES.find(p=>p.id===exportProfile.value).kind==='copy';
  document.getElementById('exportCrops').textContent=n&&copies
    ?`✂️ Crops don't apply to original files. ${n===1?'1 photo that you cropped is':n+' photos that you cropped are'} copied whole.`:'';
  document.getElementById('exportLight').textContent=light&&copies
    ?`☀️ Original files are not brightened. ${light===1?'1 photo that you brightened is':light+' photos that you brightened are'} copied as ${light===1?'it is':'they are'}.`:'';
}
exportProfile.innerHTML=PROFILES.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
if(PROFILES.some(p=>p.id===remembered('exportProfile')))exportProfile.value=remembered('exportProfile');
exportOutput.value=remembered('exportOutput');
exportProfile.onchange=showProfile;showProfile();
/* With the rank in front, the files sort from the best photo to the worst. */
function showExportNames(){
  document.getElementById('exportNamesHelp').textContent=exportNames.checked
    ?'The files have the names of the photos, so they no longer sort from best to worst. If two would get the same name, the second one gets a number.'
    :'The files get their rank in front, such as 001_name.jpg, so they sort from best to worst.';
}
exportNames.checked=remembered('exportOriginalNames')==='yes';
exportNames.onchange=showExportNames;showExportNames();
/* They belong to Finish, and the button needs photos too. While an export runs, its progress and
   the button that stops it are in every step. */
function showExportControls(){
  const n=currentStep==='finish'?ranked.length:0;
  showExportFolder();
  document.getElementById('exportPanel').style.display=currentStep==='finish'?'block':'none';
  document.getElementById('exportProgress').style.display=exporting?'block':'none';
  exportBtn.style.display=(n||exporting)?'block':'none';
  exportBtn.classList.toggle('stopping',exporting);
  exportBtn.textContent=exporting?'■ Stop export':`⬇ Export ${n} photo${n===1?'':'s'}`;
}
showExportControls();
document.getElementById('exportBrowse').onclick=()=>ask('/api/browse-output',{body:null,limit:null,failure:"The folder couldn't be chosen. Is Photo Curator still running?"})
  .then(({d})=>{if(d.error)toast(d.error,'bad');if(d.folder){exportOutput.value=d.folder;showExportFolder();}});
exportBtn.onclick=()=>{
  if(exporting){exportBtn.disabled=true;exportBtn.textContent='Stopping…';
    ask('/api/stop/export',{body:null,failure:"The export couldn't be stopped. Is Photo Curator still running?"}).then(({d})=>{
      if(d.error){toast(d.error,'bad');exportBtn.disabled=false;showExportControls();}});   // it goes on
    return;}
  const profile=exportProfile.value, output=exportOutput.value.trim(), original_names=exportNames.checked;
  exportBtn.disabled=true;
  // First what was changed just now, so that the export has the photos on the page.
  (weightTimer?selectAgain(true):selecting.then(ok=>ok||selectAgain(true))).then(ok=>ok?ask('/api/export',{
    body:{profile,output,topn,original_names},
    failure:"The export couldn't be started. Is Photo Curator still running?"}):null).then(answer=>{
      exportBtn.disabled=false;
      if(!answer)return;                   // the reason was already shown
      const {status,d}=answer;
      if(status===409){toast(d.error,'bad');followExport();return;}        // one runs already
      if(d.missing&&output){               // renamed, deleted or unplugged since, or mistyped
        const old=output===remembered('exportOutput');
        if(old){exportOutput.value='';showExportFolder();}
        toast(d.error+(old?`. Press Export again to use ${DOWNLOADS}, or choose another folder.`
          :`. Choose another one, or leave it empty for ${DOWNLOADS}.`),'bad');return;}
      if(d.error){toast(d.error,'bad');return;}
      remember('exportProfile',profile);remember('exportOutput',output);
      remember('exportOriginalNames',original_names?'yes':'');
      followExport();});
};
function followExport(){
  exporting=true;showExportControls();
  document.getElementById('exportResult').innerHTML='';
  pollExport();
}
function pollExport(){
  keepAsking(()=>ask('/api/progress/export'),d=>{
    document.getElementById('exportFill').style.width=d.progress+'%';
    document.getElementById('exportStatus').textContent=d.status;
    if(d.running)return true;
    exporting=false;exportBtn.disabled=false;showExportControls();
    showExportResult(d.result);
    toast(d.status,d.result&&!d.result.failed.length?'good':'bad');
    return false;
  },()=>{exporting=false;exportBtn.disabled=false;showExportControls();toast(LOST,'bad');});
}
function showExportResult(r){
  const list=(title,items,text)=>items.length?`<div style="margin-top:8px"><b>${title}</b></div><ul>`
    +items.map(i=>`<li>${esc(i.name)}: ${esc(i[text])}</li>`).join('')+'</ul>':'';
  document.getElementById('exportResult').innerHTML=r?((r.folder?`<div style="margin-top:6px">Saved in ${esc(r.folder)}</div>`:'')
    +list('Not exported',r.failed,'reason')+list('Good to know',r.notes,'note')):'';
}
/* An export goes on when the page is reloaded. */
ask('/api/progress/export').then(({d})=>{if(d.running)followExport();});
/* What the app still holds, from before this page was loaded or from another window. Until that is
   known, nothing can start. */
startBtn.disabled=godBtn.disabled=true;
readOptions().then(held=>{
  startBtn.disabled=godBtn.disabled=false;
  if(!held){toast("Photo Curator doesn't answer. Is it still running?",'bad');return;}
  if(held.folder&&!folder){chooseFolder(held.folder);document.getElementById('folderInput').value=folder;}
  if(held.running){
    if(held.running_folder!==folder)toast(`${stepName(held.running)} is running for another folder: ${held.running_folder}`);
    joinStep(held.running,held.running_folder,held);}
  // The steps can be opened before the answer is here: then the page stays where the user went.
  else if(isRanked()&&(!stepChosen||showsRanking(currentStep)))activateStep(stepChosen?currentStep:'rank');});
