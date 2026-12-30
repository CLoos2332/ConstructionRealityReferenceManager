'use strict';
(() => {
  const TOKEN = document.querySelector('meta[name="crrm-token"]').content;
  // The native desktop launcher MUST NOT infer that the app has closed from
  // the Edge/Chrome helper process exiting. This small authenticated lease
  // keeps the local research server available while the UI is still open.
  function signalDesktop(path,keepalive=false) {
    return fetch(path,{method:'POST',headers:{'X-CRRM-Token':TOKEN},
      cache:'no-store',keepalive}).catch(()=>{});
  }
  signalDesktop('/api/desktop/heartbeat');
  setInterval(()=>signalDesktop('/api/desktop/heartbeat'),5000);
  if (typeof window.addEventListener === 'function') {
    window.addEventListener('pagehide',()=>{signalDesktop('/api/desktop/closing',true)});
    window.addEventListener('focus',()=>signalDesktop('/api/desktop/heartbeat'));
  }

  const PAGE_NAMES = {dashboard:'Overview',videos:'Video Library',gameui:'Game UI Research',activities:'Worker Activities',stages:'Construction & Equipment',insights:'Research Observations',tasks:'Game Implementation',tools:'Exports & Tools'};
  const CATS = ['sequencing','worker-animation','machinery','plumbing','materials','physics','safety','labor-productivity','audio','atmosphere','visuals','service','management','other'];
  const SYSTEMS = ['Construction','Workers & Animation','Machinery','Equipment & Plumbing','Materials & Physics','Audio','Visuals & Atmosphere','Management & Economy','Maintenance & Service','UI / UX','Other'];
  const STATUS = ['backlog','in-progress','blocked','done','archived'];
  const state = {page:'dashboard',dash:{},refs:[],stages:[],activities:[],insights:[],tasks:[],jobs:[],health:{},record:null,recordTab:'notes',transcript:null,filters:{q:'',stage:'',sort:'default',archived:false},gameFilters:{q:'',game:'',category:'',feature:'',status:''},gameRefs:[],gameObservations:[],gameProposals:[],gameFrames:[],gameComparisons:[],gameProfile:null,recordGameObs:[],recordGameProposals:[],editUiObservationId:'',busy:false};
  const $ = (sel, root=document) => root.querySelector(sel);
  const $$ = (sel,root=document) => Array.from(root.querySelectorAll(sel));
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const val = (obj,key) => esc(obj && obj[key] != null ? obj[key] : '');
  const opt = (value,label,current) => `<option value="${esc(value)}" ${String(current||'')===String(value)?'selected':''}>${esc(label)}</option>`;
  const stageOptions = (current,blank='Unassigned') => opt('',blank,current)+state.stages.map(s=>opt(s.key,s.title,current)).join('');
  const dateFmt = x => {try{return new Date(x).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'})}catch{return x||'—'}};
  const fmtBytes = n => {n=Number(n)||0;if(n<1024)return n+' B';const unit=['KB','MB','GB','TB'];let i=-1;do{n/=1024;i++}while(n>=1024&&i<3);return n.toFixed(n>=10?1:2)+' '+unit[i]};
  const fmtTime = ms => {const sec=Math.floor((Number(ms)||0)/1000);return `${Math.floor(sec/3600)?Math.floor(sec/3600)+':':''}${String(Math.floor(sec/60)%60).padStart(2,'0')}:${String(sec%60).padStart(2,'0')}`};
  const shorten = (text,n=100) => (String(text||'').length>n?String(text).slice(0,n-1)+'…':String(text||''));
  const toLines = text => esc(text).replace(/\n/g,'<br>');
  const btn = (text,action,extra='') => `<button type="button" class="button button-small" data-action="${action}" ${extra}>${text}</button>`;
  const titlebar = (title,description,action='') => `<div class="headline"><div><div class="eyebrow">REAL-WORLD RESEARCH / ${esc(state.page.toUpperCase())}</div><h1>${title}</h1><p>${description}</p></div><div class="headline-actions">${action}</div></div>`;
  const categoryTag = ref => ref.category==='youtube'?`<span class="badge ${ref.path?'mint':'purple'}">${ref.path?'Downloaded YouTube':'YouTube · '+esc(ref.status)}</span>`:'<span class="badge">Local video</span>'; 
  const stageLabel = key => (state.stages.find(s=>s.key===key)||{}).title || 'Unassigned stage';
  const safeUrl = u => {try{const o=new URL(u);return (o.protocol==='https:'||o.protocol==='http:')?o.href:''}catch{return ''}};
  const link = (u,label) => safeUrl(u)?`<a href="${esc(safeUrl(u))}" target="_blank" rel="noopener noreferrer">${esc(label||u)}</a>`:'—';
  async function api(path,method='GET',body) {
    const headers=method==='GET'?{}:{'X-CRRM-Token':TOKEN};
    if(body!==undefined)headers['Content-Type']='application/json';
    let res;
    try {
      res=await fetch(path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
    } catch (e) {
      // Network failures are not YouTube permission errors or 'already up to date'.
      const error=new Error('Cannot reach the local Reference Manager service. Close all Reference Manager windows and reopen the desktop app. Your saved research is not deleted.');
      error.connectionLost=true;
      throw error;
    }
    const data=await res.json().catch(()=>({error:'The local service returned an unreadable response'}));
    if(!res.ok)throw new Error(data.error||`Local service error: HTTP ${res.status}`);
    return data;
  }
  const get = p=>api(p);
  const post = (p,data={})=>api(p,'POST',data);
  const patch = (p,data)=>api(p,'PATCH',data);
  function toast(msg,error=false){const t=document.createElement('div');t.className='toast '+(error?'error':'success');t.textContent=msg;$('#toast-root').append(t);setTimeout(()=>t.remove(),5200)}
  function connectionLostDialog(message){
    modal('Reference Manager connection unavailable',`<div class="modal-body"><div class="info-box"><strong>The local service is not responding.</strong><p>${esc(message)}</p><p>Restart the desktop application if Retry connection does not succeed. For recovery without the local service, close the app and double-click <strong>RECOVER PREVIOUS VIDEOS.cmd</strong> in the installation folder. Your files are not erased by this message.</p></div></div>`,
      '<button class="button" data-action="close-modal">Close</button><button class="button button-primary" data-action="retry-connection">Retry connection</button>');
  }
  const guard=fn=>async(...args)=>{try{await fn(...args)}catch(e){console.error(e);if(e.connectionLost){connectionLostDialog(e.message)}else{toast(e.message||'Operation failed',true)}}};
  async function refresh(){
    const paths=['dashboard','references','references?archived=1','stages','activities','insights','tasks','jobs','health'];
    const results=await Promise.all(paths.map(p=>get('/api/'+p)));
    [state.dash,state.refs,state.archivedRefs,state.stages,state.activities,state.insights,state.tasks,state.jobs,state.health]=results;
    $('#footer-status').textContent=`${state.refs.filter(r=>r.media_type==='video').length} videos · ${state.dash.review_queue||0} findings to review · Separate from Unreal`;
  }
  async function showPage(page,doRefresh=false){
    if(doRefresh)await refresh();
    state.page=PAGE_NAMES[page]?page:'dashboard';
    if(state.page==='gameui')await loadGameResearch();
    $('#crumb-page').textContent=PAGE_NAMES[state.page];
    $$('.nav').forEach(n=>n.classList.toggle('active',n.dataset.nav===state.page));
    $('.sidebar').classList.remove('open');
    $('#global-search').placeholder=state.page==='videos'?'Search references...':'Search research...';
    render();
    window.scrollTo({top:0,behavior:'instant'});
  }
  function render(){
    let html='';
    if(state.page==='dashboard')html=renderDashboard();
    else if(state.page==='videos')html=renderLibrary();
    else if(state.page==='gameui')html=renderGameUi();
    else if(state.page==='stages')html=renderStages();
    else if(state.page==='activities')html=renderActivities();
    else if(state.page==='insights')html=renderInsights();
    else if(state.page==='tasks')html=renderTasks();
    else if(state.page==='tools')html=renderTools()+`<section class="panel game-panel"><div class="panel-title"><h2>Game UI research handoff</h2></div><p>Export timestamped interface observations, original design proposals, approvals, and optional permitted screenshots. Unreal stays untouched.</p><button class="button button-primary" data-action="export-game-ui">Export game UI handoff</button></section>`;
    $('#page').innerHTML=html;
  }
  // Keep the percentage and its available controls together in every download card.
  // The progress value of 100 on older failed/cancelled jobs is a terminal-job
  // bookkeeping marker, NOT proof that all video bytes were downloaded.
  // GAME UI REFERENCE LAB — Uses the SAME videos and managed database as pool footage.
  const gameStatus = ['pending','in-review','approved','rejected','needs-revision'];
  const gameCategories=['Real Pool Construction','Game UI & HUD','Main Menus','In-Game Menus','Building & Placement Systems','Camera Controls','Construction & Management Gameplay','Tutorials & Onboarding','Animations & Transitions','Other Game References'];
  const gameClasses=['menu','toolbar','panel','popup','camera','transition','HUD','building-tool','tutorial','other'];
  const gameTargets=['Main menu','New Game and Save/Load','Pool blueprint designer','Construction toolbar','Employee/crew management','Equipment management','Customer/job management','Finances and project budgets','Notifications and task tracking','Camera and time controls'];
  const gameTaxonomy=[['Top status information','Budgets, notifications, resources and state hierarchy'],['Task tracking','Objectives, priorities, completion and persistent alerts'],['Construction actions','Placement previews, invalid states and build queues'],['Information panels','Details, context and discoverable actions'],['Game speed controls','Pause, accelerate and time feedback'],['Contextual menus','Context, feedback and tooltips']];
  async function loadGameResearch(){
    const paths=['references','frames','observations','proposals','comparisons'];
    const data=await Promise.all(paths.map(p=>get('/api/game-research/'+p)));
    [state.gameRefs,state.gameFrames,state.gameObservations,state.gameProposals,state.gameComparisons]=data;
  }
  function gameFilterRefs(){
    const g=state.gameFilters||{};
    return (state.gameRefs||[]).filter(r=>{
      const text=(r.title+' '+r.source_game+' '+r.feature+' '+(r.notes||'')+' '+(r.tags||[]).join(' ')).toLowerCase();
      return (!g.q||text.includes(g.q.toLowerCase()))&&(!g.category||(r.categories||[]).includes(g.category))&&
        (!g.game||(r.source_game||'').toLowerCase().includes(g.game.toLowerCase()))&&(!g.feature||(r.feature||'').toLowerCase().includes(g.feature.toLowerCase()))&&(!g.status||r.review_status===g.status);
    });
  }
  function renderGameUi(){
    const f=state.gameFilters||{};const refs=gameFilterRefs();const selected=(state.gameObservations||[]).length;
    const options=arr=>arr.map(v=>opt(v,v,'')).join('');
    return `${titlebar('Game UI reference lab','Study Tropico-style management games and other interfaces to create original Pool Construction Simulator designs.',`<button class="button" data-action="import">＋ Import local video</button><button class="button button-primary" data-action="open-game-compare">Compare frames</button>`)}
      <div class="feature-panel game-workflow"><div><h3>Import → Categorize → Watch → Capture → Analyze → Compare → Approve → Export</h3><p>Research interface behavior without copying protected artwork, icons, or layouts. Nothing changes in Unreal automatically.</p></div></div>
      <section class="panel game-panel"><div class="panel-title"><h2>Game and pool footage — one video library</h2><span class="badge">${refs.length} matching · ${selected} UI observations</span></div>
      <div class="toolbar">
        <input type="search" id="game-query" placeholder="Search titles and tags" value="${esc(f.q||'')}">
        <input type="search" id="game-game" placeholder="Source game: Tropico 6…" value="${esc(f.game||'')}">
        <select id="game-category">${opt('','All reference categories',f.category)}${gameCategories.map(c=>opt(c,c,f.category)).join('')}</select>
        <input type="search" id="game-feature" placeholder="Feature: budget / build / HUD" value="${esc(f.feature||'')}">
        <select id="game-status">${opt('','Every review status',f.status)}${gameStatus.map(v=>opt(v,v,f.status)).join('')}</select>
      </div>
      ${refs.length?`<div class="game-ref-list">${refs.slice(0,160).map(r=>`<button class="game-ref" data-action="open-ref" data-id="${r.id}"><img src="/thumbnail/${r.id}" loading="lazy" alt=""><div><strong>${val(r,'title')}</strong><small>${esc(r.source_game||'Real construction / game not assigned')} · ${esc(r.feature||'No feature assigned')}</small><span class="small muted">${esc((r.categories||[]).join(' · '))}</span></div><span class="badge">${esc(r.review_status)}</span></button>`).join('')}</div>`:empty('No matching references','Import a video, or clear the research filters to see your existing pool videos.')}
      <div class="helper-row"><button class="button" data-action="open-game-compare">Compare captured frames</button><button class="button button-primary" data-action="export-game-ui">Export UI research handoff</button></div></section>
      <section class="panel game-panel"><div class="panel-title"><h2>Tropico-style study guide</h2><span class="badge purple">Research taxonomy</span></div>
      <div class="game-taxonomy">${gameTaxonomy.map(([a,d])=>`<div class="mini-card"><strong>${esc(a)}</strong><p>${esc(d)}</p></div>`).join('')}</div>
      <p class="form-note">Observe behavior and usability, then propose a distinct visual identity and interaction design for the pool game.</p></section>
      <section class="panel game-panel"><div class="panel-title"><h2>Design proposals</h2><span class="badge">${(state.gameProposals||[]).filter(p=>p.status==='approved').length} approved</span></div>
      <div class="mini-list">${(state.gameProposals||[]).slice(0,40).map(p=>`<div class="mini-card"><div class="split-row"><strong>${esc(p.target_system)}</strong><span class="badge">${esc(p.status)}</span></div><p>${toLines(p.requirement)}</p><small>Priority ${p.priority} · ${p.id.slice(0,8)}</small><div class="helper-row">${p.status!=='approved'?btn('Approve','approve-game-proposal',`data-id="${p.id}"`):btn(p.game_task_id?'Task linked':'Create game task','game-proposal-task',`data-id="${p.id}" ${p.game_task_id?'disabled':''}`)} ${p.status!=='rejected'?btn('Reject','reject-game-proposal',`data-id="${p.id}"`):''}</div></div>`).join('')||empty('No design proposals','Open a video, make a UI observation, and create a proposal for an original feature.')}</div></section>`;
  }
  async function loadRecordGameResearch(id){
    const [profile,obs,props]=await Promise.all([get('/api/game-research/profile/'+id),get('/api/game-research/observations?reference_id='+id),get('/api/game-research/proposals?reference_id='+id)]);
    state.gameProfile=profile;state.recordGameObs=obs;state.recordGameProposals=props;
  }
  function renderGameProfile(){
    const p=state.gameProfile||{}; const chosen=p.categories||['Real Pool Construction'];
    return `<div class="game-profile"><h3>Game / research classification</h3><form data-form="game-profile">
      <div class="form-grid">${field('Source game (if applicable)','source_game',p.source_game||'',{full:true,placeholder:'e.g. Tropico 6'})}
      ${field('Feature / system studied','feature',p.feature||'',{full:true,placeholder:'e.g. construction placement preview'})}
      <label class="field full"><span>Reference categories (select all that apply)</span><div class="game-check-grid">${gameCategories.map(c=>`<label class="checkline"><input type="checkbox" name="game_category" value="${esc(c)}" ${chosen.includes(c)?'checked':''}> ${esc(c)}</label>`).join('')}</div></label>
      ${field('Review status','status',p.review_status||'pending',{type:'select',full:true,options:gameStatus.map(v=>opt(v,v,p.review_status||'pending')).join('')})}</div>
      <button type="submit" class="button button-primary button-small">Save research classification</button></form></div>`;
  }
  function frameAnnotation(obs){
    const b=obs.annotation||{};
    if(!obs.frame_id)return '';
    return `<div class="ui-frame-thumb"><img loading="lazy" src="/frame/${obs.frame_id}" alt="Recorded UI frame">${b.w?`<div class="ui-frame-marker" style="left:${b.x*100}%;top:${b.y*100}%;width:${b.w*100}%;height:${b.h*100}%"></div>`:''}</div>`;
  }
  function renderUIReviewTab(){
    const r=state.record;const existing=(state.recordGameObs||[]).find(x=>x.id===state.editUiObservationId)||{};
    const frames=(r.frames||[]);
    const frameId=existing.frame_id||'';
    const b=existing.annotation||{};
    return `<div class="panel-title"><h3>Timestamped game UI observations</h3><span class="badge">${(state.recordGameObs||[]).length} observations</span></div>
      <p class="form-note">The existing video controls remain active. Frame stepping is approximate (1/30 second) unless media has known constant-frame-rate timing. Capture a local frame before highlighting a region.</p>
      <div class="video-review-controls"><button class="button button-small" data-action="step-frame" data-step="-1">◀ Frame</button><button class="button button-small" data-action="step-frame" data-step="1">Frame ▶</button><button class="button button-small" data-action="capture-frame">Capture still</button><label class="small">Playback speed <select id="review-speed"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></label></div>
      <div class="mini-list">${(state.recordGameObs||[]).map(o=>`<div class="mini-card">${frameAnnotation(o)}<div class="split-row"><strong>${esc(o.classification)} · ${fmtTime(o.time_ms)}</strong><span class="badge">${esc(o.status)}</span></div><p>${toLines(o.element_function)}</p>${o.effectiveness?`<p><strong>Effectiveness:</strong> ${toLines(o.effectiveness)}</p>`:''}${o.adaptation?`<p><strong>Adaptation idea:</strong> ${toLines(o.adaptation)}</p>`:''}${o.reviewer_notes?`<p><strong>Review notes:</strong> ${toLines(o.reviewer_notes)}</p>`:''}${o.original_direction?`<p><strong>Original direction:</strong> ${toLines(o.original_direction)}</p>`:''}<div class="helper-row"><button class="button button-small" data-action="seek-video" data-time="${o.time_ms}">Seek ${fmtTime(o.time_ms)}</button>${btn('Edit','edit-game-observation',`data-id="${o.id}"`)}${btn('Create proposal','new-game-proposal',`data-id="${o.id}"`)}</div></div>`).join('')||empty('No UI observations yet','Pause at a useful interaction, capture a frame, and record what it does.')}</div>
      <div class="hr"></div><form data-form="ui-observation" data-id="${esc(existing.id||'')}"><h3>${existing.id?'Edit UI observation':'Record UI observation'}</h3><div class="form-grid">
      ${field('Element classification','classification',existing.classification||'menu',{type:'select',options:gameClasses.map(c=>opt(c,c,existing.classification||'menu')).join('')})}
      ${field('Timestamp (seconds)','time_sec',((existing.time_ms||0)/1000).toFixed(2),{type:'number'})}
      ${field('What does this element do?','element_function',existing.element_function||'',{type:'textarea',full:true,required:true,rows:2})}
      ${field('Why is the interaction effective / ineffective?','effectiveness',existing.effectiveness||'',{type:'textarea',full:true,rows:2})}
      ${field('What could be adapted for our game?','adaptation',existing.adaptation||'',{type:'textarea',full:true,rows:2})}
      ${field('Original design direction (not a copy)','original_direction',existing.original_direction||'',{type:'textarea',full:true,rows:2})}
      ${field('Priority','priority',existing.priority||3,{type:'number',min:1,max:5})}
      ${field('Review status','status',existing.status||'pending',{type:'select',options:gameStatus.map(s=>opt(s,s,existing.status||'pending')).join('')})}
      ${field('Tags (comma separated)','tags',(existing.tags||[]).join(', '),{full:true})}
      ${field('Reviewer notes','reviewer_notes',existing.reviewer_notes||'',{type:'textarea',full:true,rows:2})}
      <label class="field full"><span>Linked captured frame (optional)</span><select name="frame_id" id="ui-frame-choice">${opt('','No captured frame',frameId)}${frames.map(f=>opt(f.id,fmtTime(f.time_ms),frameId)).join('')}</select></label>
      <div class="field full"><span>Highlight a UI region (drag on frame to draw a rectangle)</span><div id="ui-annotation-preview" class="ui-annotation-preview">${frameId?`<img src="/frame/${frameId}" alt="Selected frame">`:'Choose a frame to annotate.'}<div class="ui-frame-marker" id="ui-drag-marker" style="${b.w?`left:${b.x*100}%;top:${b.y*100}%;width:${b.w*100}%;height:${b.h*100}%`:'display:none'}"></div></div><div class="game-annotation-values"><input type="hidden" name="annotation_x" value="${b.x||0}"><input type="hidden" name="annotation_y" value="${b.y||0}"><input type="hidden" name="annotation_w" value="${b.w||0}"><input type="hidden" name="annotation_h" value="${b.h||0}"><button class="button button-small" data-action="clear-ui-annotation" type="button">Clear highlight</button></div></div>
      <label class="checkline full"><input type="checkbox" name="screenshot_permission" ${existing.screenshot_permission?'checked':''}> I confirm any linked screenshot may be included in an approved handoff (subject to source rights)</label></div>
      <div class="helper-row"><button type="button" class="button button-small" data-action="ui-current-time">Use current timestamp</button>${existing.id?btn('Discard changes','cancel-game-edit'):''}<button type="submit" class="button button-primary">${existing.id?'Save observation':'Add observation'}</button></div></form>
      <div class="hr"></div><h3>Structured design proposals</h3><div class="mini-list">${(state.recordGameProposals||[]).map(p=>`<div class="mini-card"><div class="split-row"><strong>${esc(p.target_system)}</strong><span class="badge">${esc(p.status)}</span></div><p>${toLines(p.requirement)}</p><p><strong>Original design:</strong> ${toLines(p.original_design)}</p><div class="helper-row">${btn('Edit proposal','edit-game-proposal',`data-id="${p.id}"`)}${p.status==='approved'?btn(p.game_task_id?'Task linked':'Create game task','game-proposal-task',`data-id="${p.id}" ${p.game_task_id?'disabled':''}`):''}</div></div>`).join('')||empty('No proposals','Create a proposal from a recorded observation. Approval is never automatic.')}</div>`;
  }
  function gameProposalModal(obs,existing){
    const p=existing||{};const o=obs||{};
    modal(p.id?'Edit UI design proposal':'Create UI design proposal',`<div class="modal-body"><form data-form="game-proposal" data-id="${esc(p.id||'')}" data-observation="${esc(o.id||p.observation_id||'')}"><div class="form-grid">
      ${field('Target game system','target_system',p.target_system||'Main menu',{type:'select',full:true,options:gameTargets.map(t=>opt(t,t,p.target_system||'Main menu')).join('')})}
      ${field('Original requirement (what needs to work)','requirement',p.requirement||o.adaptation||'',{type:'textarea',full:true,required:true,rows:4})}
      ${field('Distinct design direction','original_design',p.original_design||o.original_direction||'',{type:'textarea',full:true,required:true,rows:3})}
      ${field('Priority','priority',p.priority||o.priority||3,{type:'number',min:1,max:5})}
      ${field('Review status','status',p.status||'pending',{type:'select',options:gameStatus.map(s=>opt(s,s,p.status||'pending')).join('')})}
      ${field('Reviewer / approval notes','reviewer_notes',p.reviewer_notes||'',{type:'textarea',full:true,rows:2})}
      </div><p class="form-note">Approval is a manual reviewer decision. Only explicitly approved proposals can become game tasks.</p></form></div>`,
      '<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-game-proposal">Save proposal</button>');
  }
  function renderCompareModal(frames,comparisons=[]){
    state.gameFrames=frames;state.gameComparisons=comparisons;
    const labels=(frames||[]).map(fr=>({id:fr.id,label:`${fr.source_game||fr.title} · ${fmtTime(fr.time_ms)} — ${fr.title}`}));
    const f1=frames[0],f2=frames[1];
    modal('Compare game reference frames',`<div class="modal-body"><p class="form-note">Select captured frames (ideally from different games), then record what interactions work and your original alternative. No source artwork is copied into the game.</p>
      <div class="game-compare-controls"><label class="field"><span>Left reference frame</span><select id="compare-left">${labels.map(f=>opt(f.id,f.label,f1?.id)).join('')}</select></label><label class="field"><span>Right reference frame</span><select id="compare-right">${labels.map(f=>opt(f.id,f.label,f2?.id)).join('')}</select></label></div>
      <div class="game-compare-grid"><div><img id="compare-left-image" src="${f1?'/frame/'+f1.id:''}" alt="First captured frame"><small id="compare-left-caption">${esc(f1?.source_game||f1?.title||'No frame')}</small></div><div><img id="compare-right-image" src="${f2?'/frame/'+f2.id:''}" alt="Second captured frame"><small id="compare-right-caption">${esc(f2?.source_game||f2?.title||'No frame')}</small></div></div>
      <form data-form="game-comparison">${field('What differs, and what original design would be better?','notes','',{type:'textarea',full:true,rows:3,required:true})}</form>
      <h3>Saved comparisons</h3><div class="mini-list">${comparisons.slice(0,12).map(c=>`<div class="mini-card"><strong>Frame ${esc(c.left_frame_id.slice(0,8))} ↔ ${esc(c.right_frame_id.slice(0,8))}</strong><p>${toLines(c.notes)}</p></div>`).join('')||'<p class="muted small">No comparisons saved yet.</p>'}</div></div>`,
      '<button class="button" data-action="close-modal">Close</button><button class="button button-primary" data-action="submit-game-comparison" '+(frames.length<2?'disabled':'')+'>Save comparison</button>',true);
  }
  function updateCompareImages(){
    for(const side of ['left','right']){
      const id=$('#compare-'+side)?.value;const obj=(state.gameFrames||[]).find(fr=>fr.id===id);
      const imageEl=$('#compare-'+side+'-image'),caption=$('#compare-'+side+'-caption');
      if(imageEl)imageEl.src=obj?'/frame/'+obj.id:'';
      if(caption)caption.textContent=obj?(obj.source_game||obj.title)+' · '+fmtTime(obj.time_ms):'No frame';
    }
  }
  function setupAnnotationDrag(){
    const preview=$('#ui-annotation-preview');if(!preview||!preview.querySelector('img'))return;
    const mark=$('#ui-drag-marker');let start=null;
    const normal=(event)=>{const rect=preview.querySelector('img').getBoundingClientRect();return {x:Math.max(0,Math.min(1,(event.clientX-rect.left)/rect.width)),y:Math.max(0,Math.min(1,(event.clientY-rect.top)/rect.height))}};
    preview.onpointerdown=e=>{if(!e.isPrimary)return;start=normal(e);preview.setPointerCapture(e.pointerId);e.preventDefault()};
    preview.onpointermove=e=>{if(!start)return;const pt=normal(e);const x=Math.min(start.x,pt.x),y=Math.min(start.y,pt.y),w=Math.abs(pt.x-start.x),h=Math.abs(pt.y-start.y);
      Object.entries({annotation_x:x,annotation_y:y,annotation_w:w,annotation_h:h}).forEach(([name,v])=>{const inp=$(`[name="${name}"]`);if(inp)inp.value=v.toFixed(4)});
      Object.assign(mark.style,{display:'block',left:(x*100)+'%',top:(y*100)+'%',width:(w*100)+'%',height:(h*100)+'%'});
    };
    preview.onpointerup=e=>{if(start){preview.onpointermove(e);start=null}};
  }

  function renderDownloadProgress(job, ref){
    const pct=Math.max(0,Math.min(100,Math.round(Number(job.progress)||0)));
    const running=['processing','queued'].includes(job.state);
    const retryable=['failed','cancelled','interrupted'].includes(job.state);
    const displayPct=retryable&&pct===100?'—':`${pct}%`;
    const barPct=retryable&&pct===100?0:pct;
    const buttons=running?btn(job.state==='queued'?'Cancel':'Stop','cancel-download',`data-id="${esc(job.id)}" title="Stop this download and retain partial files for resuming"`):
      retryable&&ref.source_url?btn('Resume','retry-youtube',`data-id="${esc(ref.id)}" title="Resume the saved download"`):
      job.state==='complete'&&ref.id?btn('Review','open-ref',`data-id="${esc(ref.id)}" title="Review downloaded video"`):'';
    return `<div class="download-progress-row"><div class="progress-track" role="progressbar" aria-label="Download progress" aria-valuenow="${barPct}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar" style="width:${barPct}%"></div></div><div class="download-progress-actions"><span class="download-percent" aria-label="Download progress percentage">${displayPct}</span>${buttons}</div></div>`;
  }
  function renderDownloadJobs(){
    const jobs=state.jobs.filter(j=>j.kind==='youtube-download');
    if(!jobs.length)return empty('No YouTube downloads yet','Paste an authorized video URL and choose Download & prepare.');
    return `<div class="mini-list">${jobs.slice(0,8).map(j=>{
      const ref=state.refs.find(r=>r.id===j.ref_id)||{};
      const bad=['failed','cancelled','interrupted'].includes(j.state);
      return `<div class="download-entry"><div class="split-row"><strong>${esc(shorten(ref.title||'YouTube video',80))}</strong><span class="badge ${j.state==='complete'?'mint':bad?'orange':''}">${esc(j.state)}</span></div>
       <div class="small muted download-message">${esc(j.message)}</div>${renderDownloadProgress(j,ref)}</div>`;
    }).join('')}</div>`;
  }
  function videoQuickAdd(){return `<div class="quick-youtube"><div class="eyebrow">YOUTUBE VIDEO RESEARCH</div><h2>Paste a link. Download. Study the real work.</h2><p>Save footage directly to this app, extract timeline frames, and connect your findings to the game.</p><div class="youtube-entry"><input id="quick-youtube-url" type="url" placeholder="https://www.youtube.com/watch?v=..." aria-label="YouTube video URL"><button class="button button-primary" data-action="quick-youtube">Download video</button></div><small>Use only videos you are allowed to download. Download progress appears below.</small></div>`}
  function renderDashboard(){
    const videos=state.refs.filter(r=>r.media_type==='video');
    const ready=videos.filter(r=>r.path).length;
    const active=state.jobs.filter(j=>j.kind==='youtube-download'&&['queued','processing'].includes(j.state)).length;
    const cards=[['Video references',videos.length,'▣','','YouTube links + imported footage'],['Ready to watch',ready,'▶','mint','Videos stored locally'],['Downloads active',active,'◷','violet','Background queue (one at a time)'],['Research observations',state.insights.length,'✧','gold','Evidence linked to timestamps']];
    const recent=videos.slice().sort((a,b)=>(b.created_at||'').localeCompare(a.created_at||'')).slice(0,6);
    return `${titlebar('Video research workspace','Study real pool construction footage and turn observed methods, sounds, worker behavior and machinery into game-development requirements.',`<button class="button" data-action="import">＋ Local video</button>`)}
      ${videoQuickAdd()}
      <div class="info-box" style="margin:14px 0 18px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap"><div><strong>Missing videos from a previous version?</strong><p style="margin:4px 0 0">Find old Research Libraries and restore your videos and notes into one permanent library.</p></div><button class="button" data-action="recover-libraries">Recover Previous Videos</button></div>
      <div class="grid">${cards.map(([name,num,icon,color,sub])=>`<div class="stat"><span class="stat-icon ${color}">${icon}</span><h3>${Number(num)||0}</h3><label>${name}</label><small>${sub}</small></div>`).join('')}</div>
      <div class="two-col"><section class="panel"><div class="panel-title"><h2>YouTube download activity</h2><span class="subtle">Progress updates automatically</span></div>${renderDownloadJobs()}</section>
      <section class="panel"><div class="panel-title"><h2>Latest videos</h2><button class="link-button" data-nav="videos">See video library →</button></div>${recent.length?recent.map(r=>`<div class="activity-line"><img class="tiny-image" src="/thumbnail/${r.id}" loading="lazy" alt=""><button data-action="open-ref" data-id="${r.id}"><strong>${val(r,'title')}</strong><small>${dateFmt(r.created_at)} · ${esc(stageLabel(r.stage_key))}</small></button>${categoryTag(r)}</div>`).join(''):empty('No video references yet','Add your first permitted YouTube video URL to start.')}</section></div>
      <div class="two-col"><section class="panel"><div class="panel-title"><h2>Video analysis workflow</h2></div><div class="queue"><div class="queue-item"><strong>1. Download source footage</strong><p>Keep title, channel, video source and permission provenance.</p></div><div class="queue-item"><strong>2. Review timecoded frames</strong><p>FFmpeg automatically samples a few stills. These are not AI-generated conclusions.</p></div><div class="queue-item"><strong>3. Write evidence-based observations</strong><p>Track methods, workers, machinery, audio, and game impact.</p></div><div class="queue-item"><strong>4. Export actionable game tasks</strong><p>Offline versioned JSON; the Unreal project remains untouched.</p></div></div></section>
      <section class="panel"><div class="panel-title"><h2>Game implementation queue</h2></div><div class="stat"><h3>${Number(state.dash.tasks_open)||0}</h3><label>Pending development tasks</label><small>Link each requirement to footage or an observation.</small></div><div class="helper-row"><button class="button button-small" data-nav="insights">Research findings</button><button class="button button-small" data-nav="tasks">Implementation tasks</button></div></section></div>`;
  }
  function visibleRefs(){
    let refs=(state.filters.archived?(state.archivedRefs||[]):state.refs).filter(r=>r.media_type==='video' && (state.filters.archived?!!r.archived:!r.archived));
    if(state.filters.stage)refs=refs.filter(r=>r.stage_key===state.filters.stage);
    const q=(($('#global-search')||{}).value||state.filters.q||'').trim().toLowerCase();
    if(q)refs=refs.filter(r=>[r.title,r.notes,r.original_name,r.attribution,(r.tags||[]).join(' '),stageLabel(r.stage_key)].some(x=>String(x||'').toLowerCase().includes(q)));
    if(state.filters.sort==='newest')refs.sort((a,b)=>b.created_at.localeCompare(a.created_at));
    else if(state.filters.sort==='title')refs.sort((a,b)=>a.title.localeCompare(b.title));
    else if(state.filters.sort==='priority')refs.sort((a,b)=>b.priority-a.priority);
    return refs;
  }
  function renderLibrary(){
    const filtered=visibleRefs();
    return `${titlebar('Video research library','YouTube downloads and local video footage; searchable by stage and source.',`<button class="button button-primary" data-action="youtube">＋ Download from YouTube</button><button class="button" data-action="import">Import local video</button>`)}
      <div class="toolbar"><input id="library-query" type="search" placeholder="Search titles, sources, research notes..." value="${esc(state.filters.q)}"><select id="library-stage">${stageOptions(state.filters.stage,'All construction stages')}</select><select id="library-sort">${[['default','Research priority'],['newest','Newest first'],['priority','Highest priority'],['title','Title A–Z']].map(([v,l])=>opt(v,l,state.filters.sort)).join('')}</select><label class="checkline toolbar-right"><input id="library-archived" type="checkbox" ${state.filters.archived?'checked':''}> Show archived</label><span class="badge">${filtered.length} videos</span></div>
      ${filtered.length?`<div class="reference-grid">${filtered.slice(0,240).map(refCard).join('')}</div>`:empty('No matching videos','Paste your first YouTube URL or import a local video file.')}
      <section class="panel" style="margin-top:20px"><div class="panel-title"><h2>YouTube downloads</h2></div>${renderDownloadJobs()}</section>`;
  }
  function refCard(r){return `<button class="ref-card" data-action="open-ref" data-id="${r.id}" title="Open ${esc(r.title)}"><img src="/thumbnail/${r.id}" alt="" loading="lazy"><div class="ref-card-inner"><h3>${val(r,'title')}</h3><div class="ref-card-meta">▶ ${esc(r.path?'Downloaded and ready':r.category==='youtube'?(r.status==='download-failed'?'Download failed':'Not downloaded'):r.status||'Video')} · ${dateFmt(r.created_at)}</div><div class="ref-card-meta">${esc(stageLabel(r.stage_key))}</div><div class="ref-card-bottom">${categoryTag(r)}<small style="color:#95a5ba">P${Number(r.priority)||3}</small></div></div></button>`}
  function renderStages(){
    const q=($('#global-search').value||'').toLowerCase();let stages=state.stages.filter(s=>!q||[s.title,s.description,s.phase,s.crew,s.equipment].some(v=>String(v||'').toLowerCase().includes(q)));
    const groups=[...new Set(stages.map(s=>s.phase))];
    return `${titlebar('Construction & equipment','Stage-based research across pool designs, labor, machinery, materials, safety, seasonal conditions and real-world timing.')}
      <div class="feature-panel"><div><h3>Structured workflow, not simulated law</h3><p>Starter stages are research prompts. Dependencies differ between vinyl, fiberglass and concrete pools; always verify local codes, manufacturers and actual crew practices.</p></div><span class="badge purple">${state.stages.length} research stages</span></div>
      ${groups.map(g=>`<h2 class="section-title">${esc(g)}</h2><div class="stage-list">${stages.filter(s=>s.phase===g).map(s=>`<button class="stage-card" data-action="open-stage" data-id="${esc(s.key)}"><span class="stage-seq">${Number(s.sort_order)}</span><span><div class="phase-label">${esc(s.phase)} · ${state.refs.filter(r=>r.media_type==='video'&&r.stage_key===s.key).length} references</div><h3>${esc(s.title)}</h3><p>${esc(shorten(s.description,125))}</p></span></button>`).join('')}</div>`).join('')||empty('No stages match','Clear search to view the starter construction catalog.')}`;
  }
  function renderActivities(){
    let activities=state.activities;let q=($('#global-search').value||'').toLowerCase();if(q)activities=activities.filter(a=>[a.title,a.worker_role,a.actions,a.tools,a.movement,a.animation_notes].some(x=>String(x||'').toLowerCase().includes(q)));
    return `${titlebar('Worker activity library','Capture specific motions, tool handling, worker coordination, sound cues and animation requirements.',`<button class="button button-primary" data-action="new-activity">＋ New activity</button>`)}
      <div class="panel"><div class="table-wrap"><table class="data-table"><thead><tr><th>Activity / movement</th><th>Worker role</th><th>Construction stage</th><th>Source</th><th></th></tr></thead><tbody>${activities.map(a=>`<tr><td><strong>${val(a,'title')}</strong><div class="muted small">${esc(shorten(a.movement,83))}</div></td><td>${val(a,'worker_role')}</td><td>${esc(stageLabel(a.stage_key))}</td><td>${a.source_ref_id?`<button class="link-button" data-action="open-ref" data-id="${a.source_ref_id}">Linked</button>`:'<span class="badge">Starter / unlinked</span>'}</td><td>${btn('Edit','edit-activity',`data-id="${a.id}"`)}</td></tr>`).join('')}</tbody></table></div>${!activities.length?empty('No matching activities','Add a task to record worker movements and choreography.'):''}</div>`;
  }
  function renderInsights(){
    let insights=state.insights.filter(i=>state.refs.some(r=>r.id===i.reference_id&&r.media_type==='video'));let q=($('#global-search').value||'').toLowerCase();if(q)insights=insights.filter(i=>[i.category,i.observation,i.game_impact,i.proposed_action].some(v=>String(v||'').toLowerCase().includes(q)));
    return `${titlebar('Research observations','Distinguish directly observed evidence from inference, record precise video timecodes and turn discoveries into design tasks.')}
      <div class="feature-panel"><div><h3>Evidence → game decision</h3><p>Open a video, document what is visible, then describe how the finding should change worker AI, machinery, physics, audio or gameplay.</p></div><span class="badge purple">${state.dash.review_queue||0} unreviewed</span></div>
      ${insights.length?`<div class="panel"><div class="table-wrap"><table class="data-table"><thead><tr><th>Evidence</th><th>Reference & time</th><th>Confidence</th><th>Status</th><th>Action</th></tr></thead><tbody>${insights.map(i=>{const ref=state.refs.find(r=>r.id===i.reference_id)||{};return `<tr><td><strong>${esc(shorten(i.observation,115))}</strong><div class="muted small">${esc(i.category)} · ${esc(shorten(i.game_impact,90))}</div></td><td><button class="link-button" data-action="open-ref" data-id="${i.reference_id}">${esc(shorten(ref.title||'Original source',46))}</button><div class="small muted">${fmtTime(i.time_ms)}</div></td><td><span class="badge ${i.confidence==='observed'?'mint':i.confidence==='uncertain'?'orange':''}">${esc(i.confidence)}</span></td><td><span class="badge ${i.status==='actioned'?'mint':i.status==='unreviewed'?'orange':''}">${esc(i.status)}</span></td><td><div class="row-actions">${i.status==='unreviewed'?btn('Review','review-insight',`data-id="${i.id}"`):''}${btn('+ Task','task-from-insight',`data-id="${i.id}"`)}</div></td></tr>`}).join('')}</tbody></table></div></div>`:empty('No observations yet','Open a video and log a specific finding tied to the original source.')}`;
  }
  function renderTasks(){
    let tasks=state.tasks;let q=($('#global-search').value||'').toLowerCase();if(q)tasks=tasks.filter(t=>[t.title,t.details,t.system,t.acceptance].some(v=>String(v||'').toLowerCase().includes(q)));
    return `${titlebar('Game implementation queue','Connect your construction research to concrete design and development tasks—without opening or modifying your Unreal project.',`<button class="button button-primary" data-action="new-task">＋ New task</button>`)}
      <div class="grid">${[['Backlog',tasks.filter(t=>t.status==='backlog').length,'◫'],['In progress',tasks.filter(t=>t.status==='in-progress').length,'◷'],['Blocked',tasks.filter(t=>t.status==='blocked').length,'!'],['Complete',tasks.filter(t=>t.status==='done').length,'✓']].map(([label,n,ic])=>`<div class="stat"><span class="stat-icon">${ic}</span><h3>${n}</h3><label>${label}</label></div>`).join('')}</div>
      <div class="panel" style="margin-top:20px"><div class="table-wrap"><table class="data-table"><thead><tr><th>Game implementation task</th><th>System</th><th>Priority</th><th>Status</th><th></th></tr></thead><tbody>${tasks.map(t=>`<tr><td><strong>${val(t,'title')}</strong><div class="small muted">${esc(shorten(t.details,130))}</div></td><td>${val(t,'system')}</td><td>P${t.priority}</td><td><span class="badge ${t.status==='done'?'mint':t.status==='blocked'?'red':t.status==='in-progress'?'purple':''}">${esc(t.status)}</span></td><td>${btn('Edit','edit-task',`data-id="${t.id}"`)}</td></tr>`).join('')}</tbody></table></div>${!tasks.length?empty('No tasks yet','Add a practical development action or create one directly from an observation.'):''}</div>`;
  }
  function renderTools(){
    return `${titlebar('Exports, backup & maintenance','Keep the research manager separate, preserve your source library and share only deliberate versioned exports with the game.')}
    <div class="tool-tiles"><section class="tool-tile"><div class="tool-icon">⤓</div><h3>Export research knowledge</h3><p>Create a downloadable ZIP containing a versioned JSON game-data manifest, CSV files and a practical development brief. Imported media remains local.</p><button class="button button-primary" data-action="export">Generate export package</button></section>
    <section class="tool-tile"><div class="tool-icon">↻</div><h3>Check for Updates</h3><p>Check for new releases, download and verify them, and install automatically. Your videos and research stay protected.</p><button class="button button-green" data-action="update">Check for Updates</button></section>
    <section class="tool-tile"><div class="tool-icon">▣</div><h3>Back up the database</h3><p>Make a consistent SQLite backup of references, observations and tasks. Media files stay in Research Library and should also be copied when safeguarding the full library.</p><button class="button" data-action="backup">Create SQLite backup</button></section>
    <section class="tool-tile"><div class="tool-icon">◉</div><h3>Local processing diagnostics</h3><p>FFmpeg and FFprobe are optional. When detected, video imports can extract metadata and a poster image using bounded background jobs.</p><div class="chips"><span class="badge ${state.health.ffmpeg?'mint':'orange'}">FFmpeg: ${state.health.ffmpeg?'Available':'Not installed'}</span><span class="badge ${state.health.ffprobe?'mint':'orange'}">FFprobe: ${state.health.ffprobe?'Available':'Not installed'}</span></div></section>
    <section class="tool-tile"><div class="tool-icon">↺</div><h3>Recover previous videos</h3><p>Find research libraries in older extracted application folders and safely copy video files, bookmarks and observations into the permanent library. Your old files stay untouched.</p><button class="button button-primary" data-action="recover-libraries">Find and recover videos</button></section>
    <section class="tool-tile"><div class="tool-icon">⚙</div><h3>Independent project architecture</h3><p>No Unreal Engine installation, plugin, runtime call or game-project access is required. Media, settings, database and exports live in a dedicated application folder.</p><span class="badge mint">Separated by design</span></section></div>
    <div class="panel" style="margin-top:20px"><div class="panel-title"><h2>Recovery activity</h2><button class="button button-small" data-action="recover-libraries">Find old libraries</button></div>
      ${state.jobs.filter(j=>j.kind==='library-recovery').slice(0,5).map(j=>`<div class="info-box" style="margin:8px 0"><strong>${esc(j.state)} · ${Number(j.progress)}%</strong><p>${esc(j.message)}</p></div>`).join('')||'<p class="small muted">No recovery has been run yet.</p>'}</div>
    <div class="panel" style="margin-top:20px"><div class="panel-title"><h2>Workspace details</h2></div><div class="info-box"><strong>Application:</strong> Construction Reality Reference Manager ${esc(state.health.version)}<br><strong>Managed data folder:</strong> <span class="code-inline">${esc(state.health.data_dir)}</span><br><strong>Export interface:</strong> <span class="code-inline">com.poolconstructionsimulator.reference-manager · schema 1.0.0</span><br><strong>Game integration:</strong> Manual/offline JSON export only; no automatic sync, file watching, Unreal project modification or runtime dependency.<br><strong>Server:</strong> 127.0.0.1 only (this computer)</div></div>`;
  }
  // Discovery is a background job. A large Downloads folder must never
  // block an HTTP handler or the rest of this desktop application's UI.
  let recoveryScanGeneration=0;
  async function recoveryModal(){
    const generation=++recoveryScanGeneration;
    modal('Recover videos from previous versions',`<div class="modal-body"><div class="info-box"><strong>Starting library search…</strong><p>This runs independently of downloads and normal research. Your older libraries stay unchanged.</p></div></div>`,
      '<button class="button" data-action="close-modal">Close</button>');
    await post('/api/recovery/scan',{});
    await refreshRecoveryScan(generation);
  }
  async function refreshRecoveryScan(generation){
    if(generation!==recoveryScanGeneration || !$('#modal-root .modal-shade'))return;
    const response=await get('/api/recovery/sources');
    if(generation!==recoveryScanGeneration || !$('#modal-root .modal-shade'))return;
    const sources=response.sources||[];
    const scan=response.scan||{state:'failed',message:'Search status unavailable'};
    const scanning=scan.state==='scanning';
    const items=sources.map(src=>`<div class="info-box" style="margin:9px 0"><strong>${Number(src.videos)} video records · ${Number(src.with_file_record)} recorded with files</strong><div class="small" style="overflow-wrap:anywhere;opacity:.8;margin:6px 0">${esc(src.path)}</div><button class="button button-small" data-action="recover-source" data-id="${esc(src.id)}">Recover this library</button></div>`).join('');
    const heading=scanning?`<div class="info-box" role="status"><strong>Finding older libraries…</strong><p>${esc(scan.message)}</p><p>You can close this window and continue working; discovery runs independently.</p></div>`
      :scan.state==='failed'?`<div class="info-box"><strong>Search needs attention.</strong><p>${esc(scan.message)}</p></div>`
      :sources.length?items:'<div class="info-box"><strong>No previous libraries found in the searched folders.</strong><p>Your video files may be in another folder. Run RECOVER PREVIOUS VIDEOS.cmd outside the app for an independent scan, and keep old folders intact.</p></div>';
    const active=state.jobs.find(j=>j.kind==='library-recovery'&&['queued','processing'].includes(j.state));
    modal('Recover videos from previous versions',`<div class="modal-body"><p>Permanent Research Library: <span class="code-inline" style="overflow-wrap:anywhere">${esc(response.destination)}</span></p>
      <p>Recovery copies videos and research records. It never deletes older folders or overwrites existing videos.</p>
      ${active?`<div class="info-box"><strong>Recovery running: ${Number(active.progress)}%</strong><p>${esc(active.message)}</p></div>`:''}
      ${heading}<div id="recovery-live-status" class="info-box" style="display:none"></div>
      <p class="small muted">If the local server cannot connect, close the application and double-click <strong>RECOVER PREVIOUS VIDEOS.cmd</strong> from the installation folder.</p></div>`,
      `<button class="button" data-action="close-modal">Close</button>${!scanning&&sources.length>1?'<button class="button button-primary" data-action="recover-source" data-id="all">Recover all found libraries</button>':''}`);
    if(scanning)setTimeout(()=>refreshRecoveryScan(generation).catch(e=>{if(e.connectionLost)connectionLostDialog(e.message);else toast(e.message,true)}),1000);
  }
  async function startRecovery(sourceId){
    if(!sourceId)return;
    const response=await post('/api/recovery/import',{source_id:sourceId});
    const id=response.job.id;
    const status=$('#recovery-live-status');
    if(status){status.style.display='block';status.innerHTML='<strong>Recovery started.</strong><p>Copying old video files without changing the originals. You can close this dialog and track it from Exports & Tools.</p>'}
    toast('Recovery started. Older video files will be copied safely.');
    const poll=async()=>{
      const jobs=await get('/api/jobs');const job=jobs.find(j=>j.id===id);
      if(!job)return;
      const panel=$('#recovery-live-status');
      if(panel){panel.style.display='block';panel.innerHTML=`<strong>Recovery: ${esc(job.state)} · ${Number(job.progress)}%</strong><p>${esc(job.message)}</p>`}
      if(['queued','processing'].includes(job.state)){setTimeout(()=>poll().catch(e=>toast(e.message,true)),1300)}
      else{await refresh();render();toast(job.message,job.state!=='complete');}
    };
    setTimeout(()=>poll().catch(e=>toast(e.message,true)),1200);
  }
  // One-click updater: no ZIP picker and no user-selected URLs.
  // The only allowed release channel is the app's pinned GitHub repository.
  let updateDialogBusy = false;
  let updatePollTimer = null;
  async function updateModal(){
    if(updateDialogBusy)return;
    updateDialogBusy=true;
    if(typeof clearTimeout === 'function')clearTimeout(updatePollTimer);
    try {
      const info=await get('/api/update/status');
      const a=info.automatic||{};
      const pending=info.update_available;
      const label=pending?`v${esc(info.pending_version)} has been verified and is ready to install.`:esc(a.message||'Checking for the latest official release…');
      const description=!info.desktop_mode?'Automatic installation requires the desktop EXE.':pending?'Installing after active video downloads finish. The window will close and reopen.':
        a.state==='unavailable'?'The online release source could not be verified. No files were changed.':
        a.state==='current'?'No newer published version was found.':
        'Checking and downloading happen automatically. Your video library stays in its permanent folder.';
      modal('Check for Updates',`<div class="modal-body"><div class="form-grid">
        <div class="field full"><div class="split-row"><strong>Installed version v${esc(info.current_version)}</strong><span class="badge mint">Research protected</span></div></div>
        <div class="field full"><div class="info-box"><strong id="auto-update-message">${label}</strong><p id="auto-update-description">${esc(description)}</p></div></div>
        <div class="field full"><div class="split-row"><small>Official release check</small><strong id="auto-update-percent">${Number(a.progress)||0}%</strong></div>
          <div class="progress-track"><div class="progress-bar" id="auto-update-bar" style="width:${Number(a.progress)||0}%"></div></div></div>
        <div class="field full"><small>Only verified releases from the dedicated Construction Reality Reference Manager channel are accepted. No file selection is necessary.</small></div>
      </div></div>`, '<button class="button" data-action="close-modal">Close</button>',false,'Direct GitHub update with a verified backup, checksum validation and rollback.');
      if(!info.desktop_mode){return;}
      if(pending){await requestAutoInstall();return;}
      await post('/api/update/start');
      await pollAutomaticUpdate();
    }catch(err){
      modal('Update check unavailable',`<div class="modal-body"><div class="info-box"><strong>Could not reach the local updater.</strong><p>${esc(err.message)}</p><p>Your existing videos and research are not changed.</p></div></div>`,
        '<button class="button" data-action="close-modal">Close</button><button class="button button-primary" data-action="retry-update">Retry</button>');
    }finally{updateDialogBusy=false;}
  }
  let autoInstallRequested=false;
  async function requestAutoInstall(){
    if(autoInstallRequested)return;
    autoInstallRequested=true;
    try {await post('/api/update/install');
      const el=$('#auto-update-description');if(el)el.textContent='Update verified. The app will close and reopen automatically after any active downloads finish.';
    }catch(e){autoInstallRequested=false;throw e}
  }
  async function pollAutomaticUpdate(){
    if(typeof clearTimeout === 'function')clearTimeout(updatePollTimer);
    if(!$('#auto-update-message'))return;
    const data=await get('/api/update/status');const a=data.automatic||{};
    const msg=$('#auto-update-message'),desc=$('#auto-update-description'),pct=$('#auto-update-percent'),bar=$('#auto-update-bar');
    if(msg)msg.textContent=a.message||'Checking…';
    if(pct)pct.textContent=(Number(a.progress)||0)+'%';
    if(bar)bar.style.width=(Number(a.progress)||0)+'%';
    if(a.state==='ready'||data.update_available){
      if(msg)msg.textContent='Update verified — installing automatically';
      await requestAutoInstall();return;
    }
    if(['current','unavailable','error'].includes(a.state)){
      if(desc)desc.textContent=a.state==='current'?'You already have the latest published release.':
        a.state==='unavailable'?'Automatic updates cannot be checked yet. No files were changed.':
        'The update was not installed. Your existing application and research remain unchanged.';
      return;
    }
    updatePollTimer=setTimeout(()=>pollAutomaticUpdate().catch(e=>{
      const el=$('#auto-update-description');if(el)el.textContent=e.message;
    }),650);
  }
  function empty(title,description){return `<div class="empty"><div class="empty-icon">◫</div><strong>${esc(title)}</strong><p>${esc(description)}</p></div>`}
  function modal(title,body,foot='',wide=false,subtitle=''){
    $('#modal-root').innerHTML=`<div class="modal-shade" role="dialog" aria-modal="true" aria-label="${esc(title)}"><section class="modal ${wide?'wide':''}"><div class="modal-head"><div><h2>${esc(title)}</h2>${subtitle?`<p>${esc(subtitle)}</p>`:''}</div><button class="icon-button" data-action="close-modal" aria-label="Close">×</button></div>${body}<div class="modal-foot">${foot||'<button class="button" data-action="close-modal">Close</button>'}</div></section></div>`;
    $('.modal-shade').addEventListener('click',event=>{if(event.target.classList.contains('modal-shade'))closeModal()});
    $$('.modal form').forEach(form=>form.addEventListener('submit',event=>{event.preventDefault();handleForm(form)}));
  }
  function closeModal(){if(typeof clearTimeout === 'function')clearTimeout(updatePollTimer);recoveryScanGeneration++;const old=$('#modal-root');const vid=$('#viewer');if(vid)vid.pause();old.innerHTML='';state.record=null}
  function field(label,name,value='',opts={}){
    const {type='text',full=false,placeholder='',help='',required=false,rows=3}=opts;
    const v=value==null?'':value;
    const control=type==='textarea'?`<textarea name="${name}" rows="${rows}" placeholder="${esc(placeholder)}" ${required?'required':''}>${esc(v)}</textarea>`:type==='select'?`<select name="${name}">${opts.options||''}</select>`:`<input name="${name}" type="${type}" value="${esc(v)}" placeholder="${esc(placeholder)}" ${required?'required':''} ${type==='number'?`min="${opts.min===undefined?0:opts.min}" ${opts.max===undefined?'':`max="${opts.max}"`}`:''}>`;
    return `<label class="field ${full?'full':''}"><span>${esc(label)}${required?' *':''}</span>${control}${help?`<small>${esc(help)}</small>`:''}</label>`;
  }
  function objFrom(form){return Object.fromEntries(new FormData(form).entries())}
  function importModal(){
    modal('Import local video',`<div class="modal-body"><form data-form="import"><div class="form-grid">
       <label class="field full"><span>Choose video files</span><div class="dropzone" id="dropzone"><div><div style="font-size:30px;color:#7392d9">⇪</div><strong>Click or drop local video files here</strong><small>MP4, MOV, WebM, MKV and AVI · originals untouched</small><p id="file-summary" class="small muted">Nothing selected</p></div><input type="file" id="media-files" multiple accept="video/mp4,video/webm,video/quicktime,video/x-matroska,video/x-msvideo,video/x-ms-wmv,.m4v,.wmv,.mov,.mkv,.avi"></div></label>
       ${field('Reference category','research_category','Real Pool Construction',{type:'select',options:gameCategories.map(c=>opt(c,c,'Real Pool Construction')).join('')})}
       ${field('Source game (optional)','source_game','',{placeholder:'e.g. Tropico 6'})}
       ${field('Game feature (optional)','feature','',{full:true,placeholder:'e.g. placement, budget, camera'})}
       ${field('Construction stage','stage_key','',{type:'select',options:stageOptions('','Assign later')})}
       ${field('Source / original URL (optional)','source_url','',{full:true})}
       ${field('Attribution (optional)','attribution','',{full:true})}
       ${field('Permission / research notes','rights','',{full:true})}
       ${field('Research notes','notes','',{type:'textarea',full:true,placeholder:'What should we learn from this video?'})}</div>
       <div class="upload-progress" id="upload-progress"><div class="split-row"><strong id="progress-label" class="small">Importing...</strong><span id="progress-pct" class="small">0%</span></div><div class="progress-track"><div class="progress-bar" id="progress-bar"></div></div></div></form></div>`,
       '<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-import">Import videos</button>',false,'Video-only library. Previous photo records are preserved but hidden.');
    const dz=$('#dropzone'),inp=$('#media-files');dz.onclick=()=>inp.click();inp.onchange=()=>$('#file-summary').textContent=inp.files.length?`${inp.files.length} selected · ${fmtBytes([...inp.files].reduce((a,f)=>a+f.size,0))}`:'Nothing selected';
    ['dragenter','dragover'].forEach(e=>dz.addEventListener(e,ev=>{ev.preventDefault();dz.classList.add('drag')}));
    ['dragleave','drop'].forEach(e=>dz.addEventListener(e,ev=>{ev.preventDefault();dz.classList.remove('drag')}));
    dz.addEventListener('drop',ev=>{if(ev.dataTransfer?.files?.length){inp.files=ev.dataTransfer.files;inp.onchange()}});
  }
  async function sendFile(file,metadata,index,total){
    return new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();xhr.open('POST','/api/upload');xhr.setRequestHeader('X-CRRM-Token',TOKEN);xhr.setRequestHeader('X-CRRM-Metadata',encodeURIComponent(JSON.stringify({...metadata,name:file.name})));
      xhr.upload.onprogress=ev=>{if(!ev.lengthComputable)return;const pct=Math.min(100,Math.round(ev.loaded/ev.total*100));$('#progress-pct').textContent=pct+'%';$('#progress-bar').style.width=pct+'%'};
      xhr.onerror=()=>reject(new Error(`Connection failed importing ${file.name}`));xhr.onload=()=>{let body;try{body=JSON.parse(xhr.responseText)}catch{body={}}xhr.status>=200&&xhr.status<300?resolve(body):reject(new Error(body.error||`Import error ${xhr.status}: ${file.name}`))};
      $('#progress-label').textContent=`File ${index} of ${total}: ${shorten(file.name,60)}`;xhr.send(file);
    });
  }
  async function doImport(){
    if(state.busy)return;
    const input=$('#media-files');if(!input?.files?.length)throw new Error('Choose one or more video files');
    const form=$('form[data-form="import"]'),data=objFrom(form);
    const files=[...input.files];
    if(files.some(f=>!/[.](mp4|mov|webm|mkv|avi|wmv|m4v)$/i.test(f.name)))throw new Error('Video files only. This release no longer imports photographs.');
    state.busy=true;let imported=0,duplicates=0;$('#upload-progress').style.display='block';
    try{for(let i=0;i<files.length;i++){try{const result=await sendFile(files[i],{...data,category:'local',priority:3,research_categories:[data.research_category]},i+1,files.length);if(result.duplicate)duplicates++;else imported++}catch(e){throw new Error(`${e.message} (${imported} new, ${duplicates} duplicates before error)`)}}}
    finally{state.busy=false}
    closeModal();await showPage('videos',true);toast(`Import complete: ${imported} videos added, ${duplicates} duplicates skipped.`);
  }
  function youtubeModal(prefill=''){
    modal('Download YouTube video',`<div class="modal-body"><form data-form="youtube"><div class="form-grid">
      ${field('YouTube video URL','source_url',prefill,{required:true,full:true,type:'url',placeholder:'https://www.youtube.com/watch?v=...'})}
      <p class="form-note full">The video is saved to your separate Research Library. Only download material you have permission to save; some YouTube videos may be restricted or unavailable. Notes and construction stages can be added after download.</p>
      </div></form></div>`,
      '<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-youtube">Download video</button>');
  }
  async function startYoutubeDownload(url){
    const input=String(url||'').trim();
    if(!input){youtubeModal();return;}
    const result=await post('/api/youtube/download',{source_url:input});
    // A URL is not a downloaded video: only the background job's 'complete'
    // state means that a real playable file was saved.
    closeModal();
    await showPage('dashboard',true);
    if(result.already_downloaded)toast('This video is already saved in your library');
    else if(result.job)toast('Video download queued — follow its progress below');
    else toast('A download is already in progress for this video');
  }

  function youtubeEmbed(url){try{const u=new URL(url);const id=u.pathname==='/watch'?u.searchParams.get('v'):u.pathname.split('/').filter(Boolean).at(-1);if(id&&/^[\w-]{11}$/.test(id))return 'https://www.youtube-nocookie.com/embed/'+id;return ''}catch{return ''}}
  async function openReference(id,tab='notes'){
    const ref=await get('/api/references/'+id);state.record=ref;state.recordTab=tab;state.transcript=null;state.editUiObservationId='';await loadRecordGameResearch(id);renderReferenceModal();
  }
  function playerMs(){const v=$('#viewer');return v&&Number.isFinite(v.currentTime)?Math.round(v.currentTime*1000):0}
  function playerTime(){const t=playerMs();return t?Math.round(t/1000):0}
  function renderReferenceModal(keepTime=0){
    const r=state.record;const local=!!r.path;const isVideo=r.media_type==='video';
    const player=local?(isVideo?`<video id="viewer" controls preload="metadata" playsinline poster="/thumbnail/${r.id}" src="/media/${r.id}"></video>`:`<img src="/thumbnail/${r.id}" alt="${val(r,'title')}">`):r.category==='youtube'?`<div class="download-needed"><div class="download-needed-icon">▶</div><strong>${r.status==='download-failed'?'Previous download failed':r.status==='interrupted'?'Download interrupted':'Video not downloaded yet'}</strong><p>This reference currently stores a YouTube link, not the video file. Download it with permission to watch, capture frames, and analyze it locally.</p><button type="button" class="button button-primary" data-action="download-ref" data-id="${r.id}">${r.status==='download-failed'?'Retry video download':'Download this video'}</button><a href="${esc(safeUrl(r.source_url))}" target="_blank" rel="noopener noreferrer">Watch on YouTube ↗</a></div>`:`<div class="no-media">No local media. Open the original source link.</div>`;
    const referenceJob=state.jobs.find(j=>j.ref_id===r.id&&j.kind==='youtube-download');
    const downloadState=r.category==='youtube'?`<div class="download-status" id="reference-download-status"><strong>${local?'Downloaded video available':referenceJob?`Download: ${esc(referenceJob.state)}`:'Reference saved — no video downloaded'}</strong><p>${local?`${fmtBytes(r.bytes)} stored locally`:referenceJob?esc(referenceJob.message):'Use Download this video to start the download.'}</p>${referenceJob?renderDownloadProgress(referenceJob,r):''}${referenceJob&&referenceJob.state==='complete'&&!local?`<button type="button" class="button button-small" data-action="reload-reference" data-id="${r.id}">Reload downloaded video</button>`:''}</div>`:'';
    const side=`<form data-form="edit-reference"><div class="form-grid">${field('Reference title','title',r.title,{full:true,required:true})}${field('Stage','stage_key',r.stage_key||'',{type:'select',full:true,options:stageOptions(r.stage_key)})}${field('Priority (1–5)','priority',r.priority,{type:'number',min:1,max:5})}${field('Tags (comma-separated)','tags',(r.tags||[]).join(', '))}${field('My research notes','notes',r.notes,{type:'textarea',full:true,rows:4})}${field('Attribution','attribution',r.attribution,{full:true})}${field('Rights / permission record','rights',r.rights,{full:true})}${field('Original source URL','source_url',r.source_url,{full:true})}</div><div class="helper-row"><button type="submit" class="button button-primary button-small">Save changes</button><span class="badge">${r.media_type} · ${fmtBytes(r.bytes)}</span></div></form>`;
    modal(r.title,`<div class="modal-body"><div class="viewer-layout"><div><div class="viewer-media">${player}</div>${downloadState}<div class="helper-row"><div class="chips">${categoryTag(r)}<span class="badge">Priority ${r.priority}/5</span><span class="badge">${esc(stageLabel(r.stage_key))}</span></div><div class="sticky-actions">${r.category==='youtube'?`${!local?btn('Download video','download-ref',`data-id="${r.id}"`):''}<a class="button button-small" href="${esc(safeUrl(r.source_url))}" target="_blank" rel="noopener noreferrer">Open on YouTube ↗</a>`:isVideo&&local?btn('Open native player','open-native',`data-id="${r.id}"`):''}</div></div>
        <div class="tab-row">${[['notes','Bookmarks & details'],['insights','Observations'],['frames','Captured frames'],['ui','Game UI Review'],['transcript','Captions']].map(([key,l])=>`<button class="tab ${state.recordTab===key?'active':''}" data-action="record-tab" data-tab="${key}">${l} ${key==='notes'?`(${r.bookmarks.length})`:key==='insights'?`(${r.insights.length})`:key==='frames'?r.frames.length:(r.transcript_path?'✓':'—')}</button>`).join('')}</div><div class="detail-pane" id="detail-pane">${renderDetailTab()}</div></div><div>${side}${renderGameProfile()}<div class="info-box"><strong>Provenance:</strong> ${val(r,'provenance')}<br><strong>Imported:</strong> ${dateFmt(r.created_at)}<br><strong>Source:</strong> ${link(r.source_url,'Original website / video')}<br><strong>Content hash:</strong> <span class="code-inline">${r.sha256?esc(r.sha256.slice(0,20))+'…':'External link only'}</span></div></div></div></div>`,
      `<button class="button button-small" data-action="${r.archived?'unarchive-ref':'archive-ref'}" data-id="${r.id}">${r.archived?'Restore to library':'Archive reference'}</button>${local?btn('Create AI review pack','review-pack',`data-id="${r.id}"`):''}<button class="button" data-action="close-modal">Close</button>`,true,'Original source · evidence · implementation traceability');
    if(state.recordTab==='ui')setupAnnotationDrag();
    const v=$('#viewer');if(v&&keepTime){v.addEventListener('loadedmetadata',()=>{v.currentTime=Math.min(keepTime/1000,v.duration||keepTime/1000)},{once:true})}
  }
  function renderDetailTab(){
    const r=state.record;
    if(state.recordTab==='ui')return renderUIReviewTab();
    if(state.recordTab==='notes')return `<div class="panel-title"><h3>Timecoded bookmarks</h3><span class="badge">${r.bookmarks.length} bookmarks</span></div><div class="mini-list">${r.bookmarks.map(b=>`<div class="mini-card"><div class="split-row"><strong>${val(b,'label')}</strong><button class="button button-small" data-action="seek-video" data-time="${b.time_ms}">▶ ${fmtTime(b.time_ms)}</button></div>${b.note?`<p>${toLines(b.note)}</p>`:''}</div>`).join('')||empty('No bookmarks yet','Capture useful moments from a local video, or add notes for an external link.')}</div><div class="hr"></div><form data-form="bookmark"><div class="form-grid">${field('Bookmark label','label','',{full:true,required:true,placeholder:'e.g. Crew unloads trench compactor'})}${field('Time (seconds)','time_sec','0',{type:'number',help:'Use “Current time” for videos, or enter seconds manually.'})}${field('Detail notes','note','',{type:'textarea',full:true,rows:2})}</div><div class="helper-row"><button type="button" class="button button-small" data-action="bookmark-current">◷ Use current playback time</button><button type="submit" class="button button-primary button-small">＋ Add bookmark</button></div></form>`;
    if(state.recordTab==='insights')return `<div class="panel-title"><h3>Research observations</h3><span class="badge ${r.insights.some(i=>i.status==='unreviewed')?'orange':''}">${r.insights.length} findings</span></div><div class="mini-list">${r.insights.map(i=>`<div class="mini-card"><div class="split-row"><strong>${esc(i.category)} · ${fmtTime(i.time_ms)}</strong><span class="badge ${i.status==='unreviewed'?'orange':i.status==='actioned'?'mint':''}">${esc(i.status)}</span></div><p><strong>Observed:</strong> ${toLines(i.observation)}</p>${i.game_impact?`<p><strong>Game impact:</strong> ${toLines(i.game_impact)}</p>`:''}${i.proposed_action?`<p><strong>Action:</strong> ${toLines(i.proposed_action)}</p>`:''}<div class="helper-row"><span class="badge">${esc(i.confidence)}</span><div class="row-actions">${i.status==='unreviewed'?btn('Mark reviewed','review-insight',`data-id="${i.id}"`):''}${btn('Create game task','task-from-insight',`data-id="${i.id}"`)}</div></div></div>`).join('')||empty('No research observations','Describe the real-world finding, and what it should change in the game.')}</div><div class="hr"></div><form data-form="insight"><div class="form-grid">${field('Research category','category','worker-animation',{type:'select',options:CATS.map(c=>opt(c,c,'worker-animation')).join('')})}${field('Confidence','confidence','observed',{type:'select',options:['observed','inferred','uncertain'].map(s=>opt(s,s,'observed')).join('')})}${field('Timestamp (seconds)','time_sec','0',{type:'number'})}${field('Observation (what is actually visible)','observation','',{type:'textarea',full:true,required:true,rows:3,placeholder:'Be specific and avoid inferring hidden mechanisms.'})}${field('Impact on Pool Construction Simulator','game_impact','',{type:'textarea',full:true,rows:2,placeholder:'e.g. Add spotter signals and an excavator wait state.'})}${field('Suggested implementation action','proposed_action','',{type:'textarea',full:true,rows:2})}</div><div class="helper-row"><button type="button" class="button button-small" data-action="insight-current">◷ Use current playback time</button><button type="submit" class="button button-primary button-small">＋ Record observation</button></div></form>`;
    if(state.recordTab==='transcript'){
      const segments=state.transcript?.segments||[];
      if(!state.transcript)return '<div class="loading-panel"><div class="spinner"></div><p>Loading available captions...</p></div>';
      return `<div class="panel-title"><h3>Video captions</h3><span class="badge">${segments.length} segments</span></div><p class="form-note">Automatically provided captions, not verified descriptions of what workers or machines do.</p>
      ${segments.length?`<input id="transcript-query" type="search" placeholder="Search spoken words..." style="width:100%;padding:10px;border:1px solid #d7e1ef;border-radius:10px;margin:10px 0">${segments.slice(0,700).map(s=>`<div class="activity-line caption-row" data-text="${esc(s.text.toLowerCase())}"><button class="button button-small" data-action="seek-video" data-time="${s.time_ms}">▶ ${fmtTime(s.time_ms)}</button><span>${esc(s.text)}</span></div>`).join('')}`:empty('No English captions available','Use the video player, review frame snapshots and enter your own timecoded observations.')}`;
    }
    return `<div class="panel-title"><h3>Video frame snapshots</h3><span class="badge">${r.frames.length} frames</span></div><p class="form-note">Capture the current visible frame of a local browser-playable video, or use FFmpeg poster thumbnails for unsupported formats. YouTube frames become available after a successful local download.</p>${r.frames.length?`<div class="reference-grid" style="grid-template-columns:repeat(2,1fr)">${r.frames.map(f=>`<div class="ref-card" style="cursor:default"><img src="/frame/${f.id}" alt="Video frame at ${fmtTime(f.time_ms)}"><div class="ref-card-inner"><strong>${fmtTime(f.time_ms)}</strong><small>${esc(f.note||'Captured evidence')}</small></div></div>`).join('')}</div>`:empty('No captured frames','Use “Capture current frame” during local video playback.')}
      <div class="helper-row"><button class="button button-primary button-small" data-action="capture-frame" ${!r.path||r.media_type!=='video'?'disabled':''}>▧ Capture current frame</button><small class="muted">JPG snapshot · local video only</small></div>`;
  }
  async function rerenderDetail(tab){const id=state.record.id,t=playerMs();state.record=await get('/api/references/'+id);await loadRecordGameResearch(id);state.recordTab=tab||state.recordTab;renderReferenceModal(t)}
  function taskModal(task=null,insight=null){
    const i=insight||{};const existing=task||{};
    const refId=existing.reference_id||i.reference_id||'';
    const title=existing.title||(i.proposed_action?shorten(i.proposed_action,180):i.observation?shorten(i.observation,180):'');
    const body=`<div class="modal-body"><form data-form="task" data-id="${esc(existing.id||'')}" data-ref="${esc(refId)}" data-insight="${esc(existing.insight_id||i.id||'')}"><div class="form-grid">
      ${field('Implementation task title','title',title,{full:true,required:true})}
      ${field('Game system','system',existing.system||'Construction',{type:'select',options:SYSTEMS.map(s=>opt(s,s,existing.system||'Construction')).join('')})}
      ${field('Priority','priority',existing.priority||3,{type:'number',min:1,max:5})}
      ${field('Status','status',existing.status||'backlog',{type:'select',options:STATUS.map(s=>opt(s,s,existing.status||'backlog')).join('')})}
      ${field('Implementation details','details',existing.details||i.game_impact||'',{type:'textarea',full:true,rows:5})}
      ${field('Acceptance / verification criteria','acceptance',existing.acceptance||'',{type:'textarea',full:true,rows:3,placeholder:'What must be visible or testable in the finished game?'})}
      </div>${i.id?'<p class="form-note">This task will be linked to the originating research observation and reference.</p>':''}</form></div>`;
    modal(task?'Edit implementation task':'Create game implementation task',body,`<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-task">${task?'Save task':'Create task'}</button>`);
  }
  function activityModal(activity=null){
    const a=activity||{};const fields=[['Title','title'],['Worker role','worker_role'],['Construction stage','stage_key'],['Real-world actions','actions'],['Tools','tools'],['Physical movement','movement'],['Team coordination','teamwork'],['Safety & constraints','safety'],['Animation or interaction notes','animation_notes'],['Audio & ambience','audio']];
    modal(activity?'Edit worker activity':'Add worker activity',`<div class="modal-body"><form data-form="activity" data-id="${esc(a.id||'')}"><div class="form-grid">${fields.map(([label,key])=>key==='stage_key'?field(label,key,a.stage_key||'',{type:'select',options:stageOptions(a.stage_key,'Choose stage')}):field(label,key,a[key]||'',{required:key==='title',type:['actions','movement','teamwork','safety','animation_notes','audio'].includes(key)?'textarea':'text',full:!['title','worker_role','stage_key','tools'].includes(key),rows:2})).join('')}
      ${field('Source reference ID (optional)','source_ref_id',a.source_ref_id||'',{full:true,placeholder:'A saved media reference ID for traceability'})}</div></form></div>`,
      `<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-activity">Save activity</button>`);
  }
  function stageModal(stage){
    const related=state.refs.filter(r=>r.media_type==='video'&&r.stage_key===stage.key);
    modal(stage.title,`<div class="modal-body"><div class="feature-panel"><div><h3>${esc(stage.phase)} · Step ${stage.sort_order}</h3><p>Dependencies: ${stage.dependencies.map(stageLabel).join(', ')||'None'} · ${related.length} linked research references</p></div><span class="badge purple">Research template</span></div>
      <form data-form="stage" data-id="${esc(stage.key)}"><div class="form-grid">${field('Stage title','title',stage.title,{full:true,required:true})}${field('Description & sequence','description',stage.description,{type:'textarea',full:true,rows:4})}${field('Typical crew / roles','crew',stage.crew,{type:'textarea',full:true,rows:2})}${field('Tools / heavy equipment','equipment',stage.equipment,{type:'textarea',full:true,rows:2})}${field('Materials & physical changes','materials',stage.materials,{type:'textarea',full:true,rows:2})}${field('Quality checkpoints','quality',stage.quality,{type:'textarea',full:true,rows:2})}${field('Safety / code checks','safety',stage.safety,{type:'textarea',full:true,rows:2})}${field('Weather and ground conditions','weather',stage.weather,{type:'textarea',full:true,rows:2})}${field('Sound and atmosphere','audio',stage.audio,{type:'textarea',full:true,rows:2})}${field('Timing and labor research notes','duration_note',stage.duration_note,{type:'textarea',full:true,rows:2})}</div><p class="form-note">Stage dependencies and branch ordering remain read-only in this version to prevent accidentally corrupting the construction workflow.</p></form>
      ${related.length?`<h3 class="section-title">Linked reference media</h3><div class="mini-list">${related.slice(0,12).map(r=>`<div class="activity-line"><img class="tiny-image" src="/thumbnail/${r.id}" alt=""><button data-action="open-ref" data-id="${r.id}"><strong>${esc(r.title)}</strong><small>${esc(r.provenance)}</small></button>${categoryTag(r)}</div>`).join('')}</div>`:''}</div>`,
      '<button class="button" data-action="close-modal">Cancel</button><button class="button button-primary" data-action="submit-stage">Save stage research</button>',true);
  }
  async function handleForm(form){
    await guard(async()=>{
      if(state.busy)return;
      const type=form.dataset.form,d=objFrom(form);state.busy=true;
      try{
        if(type==='game-profile'){
          const cats=$$('input[name="game_category"]:checked',form).map(el=>el.value);
          await post('/api/game-research/profile/'+state.record.id,{source_game:d.source_game,feature:d.feature,categories:cats,status:d.status});
          await loadRecordGameResearch(state.record.id);renderReferenceModal(playerMs());toast('Game research classification saved');return;
        }
        if(type==='ui-observation'){
          const frame_id=d.frame_id||null; const annotation=frame_id&&Number(d.annotation_w)>0&&Number(d.annotation_h)>0?
            {x:Number(d.annotation_x),y:Number(d.annotation_y),w:Number(d.annotation_w),h:Number(d.annotation_h)}:{};
          const payload={reference_id:state.record.id,frame_id,time_ms:Math.round(Math.max(0,Number(d.time_sec)||0)*1000),
            classification:d.classification,element_function:d.element_function,effectiveness:d.effectiveness,
            adaptation:d.adaptation,original_direction:d.original_direction,priority:Number(d.priority),
            status:d.status,reviewer_notes:d.reviewer_notes,tags:d.tags.split(',').map(x=>x.trim()).filter(Boolean),
            annotation,screenshot_permission:!!form.elements.screenshot_permission?.checked};
          if(form.dataset.id)await patch('/api/game-research/observations/'+form.dataset.id,payload);
          else await post('/api/game-research/observations',payload);
          state.editUiObservationId='';await rerenderDetail('ui');toast('UI observation saved');return;
        }
        if(type==='game-proposal'){
          const payload={observation_id:form.dataset.observation,target_system:d.target_system,
            requirement:d.requirement,original_design:d.original_design,priority:Number(d.priority),
            status:d.status,reviewer_notes:d.reviewer_notes};
          if(form.dataset.id)await patch('/api/game-research/proposals/'+form.dataset.id,payload);
          else await post('/api/game-research/proposals',payload);
          closeModal();await showPage('gameui',true);toast('Design proposal saved; no game files changed');return;
        }
        if(type==='game-comparison'){
          await post('/api/game-research/comparisons',{left_frame_id:$('#compare-left').value,right_frame_id:$('#compare-right').value,notes:d.notes});
          const [frames,comparisons]=await Promise.all([get('/api/game-research/frames'),get('/api/game-research/comparisons')]);
          renderCompareModal(frames,comparisons);toast('Comparison saved');return;
        }
        if(type==='youtube'){
          if(!form.reportValidity())return;
          await startYoutubeDownload(d.source_url);return;
        }
        if(type==='bookmark'){
          await post('/api/bookmarks',{reference_id:state.record.id,label:d.label,note:d.note,time_ms:Math.round(Math.max(0,Number(d.time_sec)||0)*1000)});
          await rerenderDetail('notes');toast('Bookmark added to this reference');return;
        }
        if(type==='insight'){
          await post('/api/insights',{reference_id:state.record.id,category:d.category,confidence:d.confidence,observation:d.observation,game_impact:d.game_impact,proposed_action:d.proposed_action,time_ms:Math.round(Math.max(0,Number(d.time_sec)||0)*1000)});
          await refresh();await rerenderDetail('insights');toast('Observation linked to its original reference');return;
        }
        if(type==='edit-reference'){
          const x={title:d.title,stage_key:d.stage_key,priority:Number(d.priority),tags:d.tags.split(',').map(t=>t.trim()).filter(Boolean).slice(0,30),notes:d.notes,attribution:d.attribution,rights:d.rights,source_url:d.source_url};
          await patch('/api/references/'+state.record.id,x);await refresh();await rerenderDetail();toast('Reference metadata saved');return;
        }
        if(type==='task'){
          const x={title:d.title,system:d.system,priority:Number(d.priority),details:d.details,acceptance:d.acceptance,status:d.status};
          if(form.dataset.id){await patch('/api/tasks/'+form.dataset.id,x)}
          else{delete x.status;x.reference_id=form.dataset.ref||null;x.insight_id=form.dataset.insight||null;await post('/api/tasks',x);if(x.insight_id)await patch('/api/insights/'+x.insight_id,{status:'actioned'})}
          closeModal();await showPage('tasks',true);toast('Game implementation task saved');return;
        }
        if(type==='activity'){
          if(form.dataset.id)await patch('/api/activities/'+form.dataset.id,d);else await post('/api/activities',d);
          closeModal();await showPage('activities',true);toast('Worker activity saved');return;
        }
        if(type==='stage'){
          await patch('/api/stages/'+encodeURIComponent(form.dataset.id),d);closeModal();await showPage('stages',true);toast('Stage research updated');return;
        }
      }finally{state.busy=false}
    })();
  }
  async function captureFrame(){
    const vid=$('#viewer');if(!vid||!vid.videoWidth)throw new Error('Play a supported local video to capture its current frame. For MKV/MOV, use a supported browser codec or external player.');
    const cv=document.createElement('canvas');const k=Math.min(1,1280/vid.videoWidth,720/vid.videoHeight);cv.width=Math.max(1,Math.round(vid.videoWidth*k));cv.height=Math.max(1,Math.round(vid.videoHeight*k));
    cv.getContext('2d',{alpha:false}).drawImage(vid,0,0,cv.width,cv.height);
    const blob=await new Promise(resolve=>cv.toBlob(resolve,'image/jpeg',.78));if(!blob)throw new Error('Could not capture video frame');
    const ms=playerMs();const res=await fetch(`/api/references/${state.record.id}/snapshot?time_ms=${ms}`,{method:'POST',headers:{'X-CRRM-Token':TOKEN,'Content-Type':'image/jpeg'},body:blob});
    const obj=await res.json();if(!res.ok)throw new Error(obj.error||'Frame capture failed');await rerenderDetail('frames');toast('Video frame saved as an evidence snapshot');
  }
  async function downloadAction(path,kind){const x=await post(path);const a=document.createElement('a');a.href=x.download;a.download=x.name;document.body.appendChild(a);a.click();a.remove();toast(`${kind} ready: ${x.name} (${fmtBytes(x.bytes)}). A copy is also saved in the Research Library.`)}
  async function actions(event){
    const el=event.target.closest('[data-action],[data-nav]');if(!el)return;
    if(el.dataset.nav){event.preventDefault();await showPage(el.dataset.nav);return}
    const action=el.dataset.action;
    if(!action)return;
    event.preventDefault();
    await guard(async()=>{
      if(action==='close-modal'){closeModal();return}
      if(action==='open-game-compare'){
        const [frames,comparisons]=await Promise.all([get('/api/game-research/frames'),get('/api/game-research/comparisons')]);
        renderCompareModal(frames,comparisons);return;
      }
      if(action==='submit-game-proposal'){const f=$('form[data-form="game-proposal"]');if(f.reportValidity())await handleForm(f);return}
      if(action==='submit-game-comparison'){const f=$('form[data-form="game-comparison"]');if(f.reportValidity())await handleForm(f);return}
      if(action==='ui-current-time'){const f=$('form[data-form="ui-observation"]');f.elements.time_sec.value=(playerMs()/1000).toFixed(2);return}
      if(action==='step-frame'){const video=$('#viewer');if(video){video.pause();video.currentTime=Math.max(0,video.currentTime+Number(el.dataset.step)/30)}return}
      if(action==='clear-ui-annotation'){
        ['x','y','w','h'].forEach(k=>{const input=$(`[name="annotation_${k}"]`);if(input)input.value=0});
        const marker=$('#ui-drag-marker');if(marker)marker.style.display='none';return;
      }
      if(action==='edit-game-observation'){
        state.editUiObservationId=el.dataset.id;await rerenderDetail('ui');return;
      }
      if(action==='cancel-game-edit'){state.editUiObservationId='';await rerenderDetail('ui');return}
      if(action==='new-game-proposal'){
        const o=(state.recordGameObs||[]).find(x=>x.id===el.dataset.id);
        if(!o)throw new Error('Observation not available');gameProposalModal(o);return;
      }
      if(action==='edit-game-proposal'){
        let p=(state.recordGameProposals||[]).find(x=>x.id===el.dataset.id)||
          (state.gameProposals||[]).find(x=>x.id===el.dataset.id);
        if(!p)throw new Error('Proposal not available');gameProposalModal(null,p);return;
      }
      if(action==='approve-game-proposal'||action==='reject-game-proposal'){
        const p=(state.gameProposals||[]).find(x=>x.id===el.dataset.id);
        if(!p)throw new Error('Proposal not available');
        await patch('/api/game-research/proposals/'+p.id,{...p,status:action==='approve-game-proposal'?'approved':'rejected'});
        await showPage('gameui',true);toast('Reviewer decision saved');return;
      }
      if(action==='game-proposal-task'){
        await post('/api/game-research/proposals/'+el.dataset.id+'/create-task',{});
        await showPage('gameui',true);toast('Approved proposal linked to a game task');return;
      }
      if(action==='export-game-ui'){
        modal('Export game UI research',`<div class="modal-body"><p>Generate an offline versioned handoff for Pool Construction Simulator. References, notes, timestamps, review decisions and original proposals are included.</p><div class="info-box"><strong>Screenshot rights:</strong> Screenshots are added only when a reviewer explicitly permitted their inclusion AND the linked proposal is approved. You must still verify source rights. No game files are changed.</div></div>`,
          '<button class="button" data-action="close-modal">Cancel</button><button class="button" data-action="export-game-ui-meta">Metadata only</button><button class="button button-primary" data-action="export-game-ui-frames">Include permitted stills</button>');
        return;
      }
      if(action==='export-game-ui-meta'||action==='export-game-ui-frames'){
        const include=action==='export-game-ui-frames';
        const x=await post('/api/game-research/export',{include_screenshots:include});
        const a=document.createElement('a');a.href=x.download;a.download=x.name;document.body.appendChild(a);a.click();a.remove();
        closeModal();toast('Game UI handoff generated. No Unreal files changed.');return;
      }
      if(action==='import'){importModal();return}
      if(action==='youtube'){youtubeModal();return}
      if(action==='quick-youtube'){await startYoutubeDownload(($('#quick-youtube-url')||{}).value||'');return}
      if(action==='retry-connection'){
        await get('/api/health');closeModal();await showPage(state.page,true);
        toast('Local service reconnected');return;
      }
      if(action==='submit-import'){await doImport();return}
      if(action==='submit-youtube'){
        const f=$('form[data-form="youtube"]');if(!f.reportValidity())return;
        await handleForm(f);return;
      }
      if(action==='cancel-download'){await post('/api/jobs/'+el.dataset.id+'/cancel');await showPage(state.page,true);toast('Cancellation requested');return}
      if(action==='retry-youtube'||action==='download-ref'){
        const ref=state.refs.find(r=>r.id===el.dataset.id)||(state.record&&state.record.id===el.dataset.id?state.record:null);
        if(!ref||!ref.source_url)throw new Error('The original video URL is unavailable');
        if(action==='retry-youtube')await startYoutubeDownload(ref.source_url);
        else {closeModal();youtubeModal(ref.source_url)}
        return;
      }
      if(action==='reload-reference'){await refresh();await openReference(el.dataset.id);return}
      if(action==='review-pack'){await downloadAction('/api/references/'+el.dataset.id+'/review-pack','AI review pack');return}
      if(action==='recover-libraries'){await recoveryModal();return}
      if(action==='recover-source'){await startRecovery(el.dataset.id);return}
      if(action==='backup'){await downloadAction('/api/backup','Backup');return}
      if(action==='update'||action==='retry-update'){await updateModal();return}
      if(action==='export'){await downloadAction('/api/export','Export');return}
      if(action==='open-ref'){await openReference(el.dataset.id);return}
      if(action==='record-tab'){
        const time=playerMs();state.recordTab=el.dataset.tab;renderReferenceModal(time);
        if(el.dataset.tab==='transcript' && state.record && !state.transcript){
          const id=state.record.id;const data=await get('/api/references/'+id+'/transcript');
          if(state.record&&state.record.id===id){state.transcript=data;renderReferenceModal(time)}
        }
        return;
      }
      if(action==='archive-ref'||action==='unarchive-ref'){await patch('/api/references/'+el.dataset.id,{archived:action==='archive-ref'?1:0});closeModal();await showPage(state.page,true);toast(action==='archive-ref'?'Reference archived. Imported media is retained.':'Reference restored.');return}
      if(action==='bookmark-current'||action==='insight-current'){
        const f=$(`form[data-form="${action==='bookmark-current'?'bookmark':'insight'}"]`);
        f.elements.time_sec.value=playerTime();toast('Current timestamp populated');return;
      }
      if(action==='seek-video'){const v=$('#viewer');if(v){v.currentTime=Number(el.dataset.time)/1000;v.play().catch(()=>{});}else toast('Seek requires a local browser-playable video. Use timestamp notes for YouTube.',true);return}
      if(action==='capture-frame'){await captureFrame();return}
      if(action==='review-insight'){await patch('/api/insights/'+el.dataset.id,{status:'reviewed'});const r=state.record;await refresh();if(r)await rerenderDetail('insights');else render();toast('Observation marked reviewed');return}
      if(action==='task-from-insight'){const ins=state.insights.find(x=>x.id===el.dataset.id)||state.record?.insights.find(x=>x.id===el.dataset.id);taskModal(null,ins);return}
      if(action==='new-task'){taskModal();return}
      if(action==='edit-task'){taskModal(state.tasks.find(t=>t.id===el.dataset.id));return}
      if(action==='submit-task'||action==='submit-activity'||action==='submit-stage'){const form=$(`form[data-form="${action.slice(7)}"]`);if(form.reportValidity())await handleForm(form);return}
      if(action==='new-activity'){activityModal();return}
      if(action==='edit-activity'){activityModal(state.activities.find(a=>a.id===el.dataset.id));return}
      if(action==='open-stage'){const s=state.stages.find(x=>x.key===el.dataset.id);if(s)stageModal(s);return}
      if(action==='open-native'){await post('/api/references/'+el.dataset.id+'/open',{});return}
    })();
  }
  function controls(event){
    if(event.target.id==='transcript-query'){const q=event.target.value.toLowerCase();$$('.caption-row').forEach(row=>row.style.display=row.dataset.text.includes(q)?'':'none');return}
    if(['compare-left','compare-right'].includes(event.target.id)){updateCompareImages();return}
    if(event.target.id==='review-speed'){const v=$('#viewer');if(v)v.playbackRate=Number(event.target.value);return}
    if(event.target.id==='ui-frame-choice'){
      const root=$('#ui-annotation-preview');const id=event.target.value;
      if(root){root.innerHTML=id?`<img src="/frame/${esc(id)}" alt="Selected frame"><div class="ui-frame-marker" id="ui-drag-marker" style="display:none"></div>`:'Choose a frame to annotate.';}
      ['x','y','w','h'].forEach(k=>{const input=$(`[name="annotation_${k}"]`);if(input)input.value=0});
      setupAnnotationDrag();return;
    }
    if(event.target.id?.startsWith('game-')&&['game-query','game-game','game-category','game-feature','game-status'].includes(event.target.id)){
      state.gameFilters[event.target.id.slice(5)==='query'?'q':event.target.id.slice(5)]=event.target.value;render();return;
    }
    if(event.target.id==='library-query'){state.filters.q=event.target.value;const start=event.target.selectionStart;render();const input=$('#library-query');input.focus();input.setSelectionRange(start,start)}
    if(event.target.id==='library-stage'){state.filters.stage=event.target.value;render()}
    if(event.target.id==='library-sort'){state.filters.sort=event.target.value;render()}
    if(event.target.id==='library-archived'){state.filters.archived=event.target.checked;render()}
  }
  document.addEventListener('click',actions);
  document.addEventListener('change',controls);
  document.addEventListener('input',e=>{
    if(e.target.id==='library-query'||e.target.id==='transcript-query'||['game-query','game-game','game-feature'].includes(e.target.id))controls(e);
    if(e.target.id==='global-search')render();
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closeModal()});
  $('#menu').onclick=()=>$('.sidebar').classList.toggle('open');
  refresh().then(()=>showPage('dashboard')).catch(e=>{$('#page').innerHTML=`<div class="empty"><strong>Research workspace unavailable</strong><p>${esc(e.message)}</p><button class="button" data-action="retry-connection">Retry connection</button></div>`;if(e.connectionLost)connectionLostDialog(e.message);else toast(e.message,true)});
  setInterval(()=>{
    if(state.record){
      const id=state.record.id;
      get('/api/jobs').then(jobs=>{
        state.jobs=jobs;
        const job=jobs.find(j=>j.ref_id===id&&j.kind==='youtube-download');
        const panel=$('#reference-download-status');
        if(!panel||!job)return;
        panel.innerHTML=`<strong>Download: ${esc(job.state)}</strong><p>${esc(job.message)}</p>${renderDownloadProgress(job,state.record)}${job.state==='complete'?`<button class="button button-primary button-small" data-action="reload-reference" data-id="${id}">Open downloaded video</button>`:''}`;
      }).catch(()=>{});
    }else if(['dashboard','videos'].includes(state.page)&&state.jobs.some(j=>j.kind==='youtube-download'&&['queued','processing'].includes(j.state)))refresh().then(render).catch(()=>{});
  },2500);
})();
