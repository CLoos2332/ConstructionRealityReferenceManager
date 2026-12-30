/* Optional dependency-free Node.js render smoke test.
 * Uses a small fake DOM and real UI script to verify all page templates
 * render without uncaught JS errors. Not a replacement for browser testing.
 */
'use strict';
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const path = require('path');

const stages=[{key:'survey',title:'Site survey & consultation',phase:'Planning',sort_order:10,dependencies:[],description:'Consult on the property',crew:'Designer',equipment:'Survey kit',materials:'Plans',quality:'Check grades',safety:'Utility locates',weather:'Rain',audio:'Traffic',duration_note:'Variable'},
 {key:'equipment',title:'Equipment pad, filtration & automation',phase:'Utilities',sort_order:120,dependencies:['survey'],description:'Install accessible equipment',crew:'Pool technician',equipment:'Pump and filter',materials:'PVC',quality:'Flow',safety:'Isolation',weather:'Cold',audio:'Pump',duration_note:'Time study'}];
const references=[{id:'f'.repeat(32),title:'Outdoor firsthand equipment installation',original_name:'pad.jpg',media_type:'photo',category:'personal',provenance:'user-confirmed-firsthand',created_at:'2026-12-29T00:00:00Z',stage_key:'equipment',priority:5,bytes:12000,tags:['plumbing'],notes:'PVC joints, clean setup',rights:'Own work',source_url:'',archived:0},
 {id:'e'.repeat(32),title:'Excavation workflow video',media_type:'video',category:'local',created_at:'2026-12-29T00:00:00Z',stage_key:'survey',priority:3,tags:[],notes:'',archived:0}];
const insight={id:'d'.repeat(32),reference_id:references[0].id,category:'plumbing',observation:'Real pad plumbing spacing',game_impact:'Provide player access',proposed_action:'Add tool reach',confidence:'observed',status:'unreviewed',time_ms:0,created_at:'2026-12-29T00:00:00Z'};
const task={id:'c'.repeat(32),title:'Tool reach animation',details:'Replicate firsthand setup',system:'Equipment & Plumbing',status:'backlog',priority:5,acceptance:'Player can reach pump',created_at:'2026-12-29T00:00:00Z'};
const activity={id:'b'.repeat(32),title:'PVC fitting dry-fit',stage_key:'equipment',worker_role:'Technician',actions:'Fit',tools:'Pipe cutter',movement:'Reach and twist',teamwork:'Helper',safety:'Ventilation',animation_notes:'Use IK',audio:'Cutting',created_at:'2026-12-29T00:00:00Z'};
const fixtures={dashboard:{total:2,personal:1,internet:0,linked:0,insights:1,review_queue:1,tasks_open:1,activities:1,media_bytes:20000,videos:1,photos:1,jobs:[],recent:references,recent_insights:[insight]},references, 'references?archived=1':[],
 'game-research/references':[], 'game-research/frames':[],
 'game-research/observations':[], 'game-research/proposals':[], 'game-research/comparisons':[], stages,activities:[activity],insights:[insight],tasks:[task],jobs:[],health:{version:'0.3.0',data_dir:'Research Library',ffmpeg:false,ffprobe:false}};
class FakeEl {
 constructor(){this.innerHTML='';this.textContent='';this.value='';this.placeholder='';this.onclick=null;this.dataset={};this.classList={toggle:()=>{},remove:()=>{},add:()=>{}}}
 addEventListener(){}
 setAttribute(){}
}
const elems={};
function el(sel){if(!elems[sel])elems[sel]=new FakeEl();return elems[sel]}
const doc={querySelector:s=>s==='meta[name="crrm-token"]'?{content:'sandbox-token'}:el(s),querySelectorAll:s=>s==='.nav'?[]:[],addEventListener:(name,fn)=>{doc['on_'+name]=fn}};
const context={document:doc,window:{scrollTo:()=>{}},URL,console,setInterval:()=>{},setTimeout,
 fetch:async url=>{const key=url.replace('/api/','');if(!(key in fixtures))throw new Error('Unknown API path '+url);return {ok:true,status:200,json:async()=>fixtures[key]}}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../crrm/static/app.js'),'utf8'),context,{filename:'app.js'});
async function verify(){
 await new Promise(resolve=>setTimeout(resolve,60));
 assert(el('#page').innerHTML.includes('Video research workspace'),'Dashboard failed to render');
 let n=0;
 for(const [page,expected] of [
  ['videos','Video research library'],['gameui','Game UI reference lab'],
  ['activities','Worker activity library'],['stages','Construction & equipment'],['insights','Research observations'],['tasks','Game implementation queue'],['tools','Exports, backup & maintenance'],['dashboard','Video research workspace']]){
   const fake={dataset:{nav:page},closest:()=>fake};
   await doc.on_click({target:fake,preventDefault:()=>{}});
   assert(el('#page').innerHTML.includes(expected),`Page ${page} did not render expected heading`);
   n++;
 }
 assert(!el('#page').innerHTML.includes('undefined'),'Visible dashboard includes undefined');
 assert(!el('#page').innerHTML.includes('My Personal Photos'),'Photograph navigation still displayed');
 process.stdout.write(`PASS: ${n} page templates rendered with real app.js and representative API fixtures.\n`);
}
verify().catch(e=>{console.error(e);process.exitCode=1});
