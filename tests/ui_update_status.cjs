'use strict';
// Check update button without a file chooser: disconnected backend; recovery;
// online check completes with no new published version.
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const script=fs.readFileSync(path.join(__dirname,'../crrm/static/app.js'),'utf8');
class Element {
  constructor(){this.innerHTML='';this.textContent='';this.dataset={};this.style={};this.classList={remove(){},add(){},toggle(){}};this.children=[];}
  addEventListener(){} append(x){this.children.push(x)}
}
const nodes={},el=s=>nodes[s]??(nodes[s]=new Element());
const document={querySelector:s=>s==='meta[name="crrm-token"]'?{content:'token'}:el(s),querySelectorAll:()=>[],
  addEventListener:(event,handler)=>{document[event]=handler},createElement:()=>new Element()};
let unavailable=true,checks=0,started=0;
const fixtures={dashboard:{review_queue:0,recent:[],recent_insights:[],videos:0,jobs:[]},references:[],
 'references?archived=1':[],stages:[],activities:[],insights:[],tasks:[],jobs:[],
 health:{version:'0.4.2',data_dir:'Research Library'},
 'update/status':{current_version:'0.4.2',update_available:false,desktop_mode:true,
   automatic:{state:'current',message:'You have the latest published version.',progress:100}}};
const context={document,console,URL,setTimeout:fn=>fn(),clearTimeout(){},setInterval(){},window:{scrollTo(){}},
 fetch:async (p,opts={})=>{
   const k=p.replace('/api/','');
   if(k==='update/status'){checks++;if(unavailable)throw new TypeError('Failed to fetch');}
   if(k==='update/start'){started++;return {ok:true,json:async()=>({state:'checking'})}}
   if(!(k in fixtures))throw new Error(`Unexpected API ${p}`);
   return {ok:true,json:async()=>fixtures[k]};
 }};
vm.runInNewContext(script,context,{filename:'app.js'});
async function click(action){const target={closest:()=>({dataset:{action}})};await document.click({target,preventDefault(){}})}
(async()=>{
  await new Promise(done=>setImmediate(done));
  await click('update');
  let html=el('#modal-root').innerHTML;
  assert(html.includes('Update check unavailable'),html);
  assert(html.includes('Your existing videos and research are not changed.'),html);
  assert(!html.includes('Failed to fetch'),html);
  assert.strictEqual(started,0);
  unavailable=false;
  await click('retry-update');
  html=el('#modal-root').innerHTML;
  assert(html.includes('Check for Updates'),html);
  assert(!html.includes('Select a release ZIP'),html);
  assert(!html.includes('type="file"'),html);
  assert.strictEqual(started,1);
  assert(checks>=3);
  console.log('PASS: one-click update checks the release channel without a file picker; disconnected service gets a neutral diagnostic.');
})().catch(error=>{console.error(error);process.exitCode=1});
