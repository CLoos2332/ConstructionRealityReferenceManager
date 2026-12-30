'use strict';
const vm=require('vm'), fs=require('fs'),path=require('path'), assert=require('assert');
const id='a'.repeat(32),url='https://www.youtube.com/watch?v=eWRv_AfR8FQ';
const ref={id,title:'YouTube • eWRv_AfR8FQ',category:'youtube',media_type:'video',
 source_url:url,stage_key:null,priority:3,tags:[],rights:'Authorized link; verify before download',
 provenance:'externally-linked',status:'link-only',notes:'',created_at:'2026-12-29T23:00:00Z',
 attribution:'',bytes:0,path:null,archived:0,bookmarks:[],insights:[],frames:[]};
class FakeEl{
 constructor(){this.innerHTML='';this.textContent='';this.value='';this.placeholder='';this.dataset={};this.style={};this.classList={add(){},remove(){},toggle(){}}}
 addEventListener(){} setAttribute(){}
}
const elems={}; const el=s=>elems[s]||(elems[s]=new FakeEl());
const document={querySelector:s=>s==='meta[name="crrm-token"]'?{content:'token'}:s==='#viewer'?null:el(s),
 querySelectorAll:()=>[],addEventListener:(name,fn)=>{document['on_'+name]=fn}};
const data={dashboard:{},references:[ref],'references?archived=1':[],stages:[],activities:[],insights:[],tasks:[],jobs:[],health:{version:'0.3.2'},
 ['references/'+id]:ref,
 ['game-research/profile/'+id]:{reference_id:id,categories:['Real Pool Construction'],source_game:'',feature:'',review_status:'pending'},
 ['game-research/observations?reference_id='+id]:[],
 ['game-research/proposals?reference_id='+id]:[]};
const ctx={document,window:{scrollTo(){}},URL,console,setInterval(){},setTimeout,
 fetch:async url=>{const key=url.replace('/api/','');assert(key in data,'Unexpected API '+key);return {ok:true,json:async()=>data[key],status:200}}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../crrm/static/app.js'),'utf8'),ctx,{filename:'app.js'});
async function click(action){const target={dataset:{action,id},closest:()=>target};await document.on_click({target,preventDefault(){}})}
async function run(){
 await new Promise(r=>setTimeout(r,40));
 await click('open-ref');
 let html=el('#modal-root').innerHTML;
 assert(html.includes('Video not downloaded yet'),html);
 assert(html.includes('Download this video'),html);
 assert(html.includes('0 B'),html);
 assert(!html.includes('<iframe'), 'Link-only reference must not show failed YouTube embed');
 assert(html.includes('Open on YouTube'),html);
 await click('download-ref');
 html=el('#modal-root').innerHTML;
 assert(html.includes('Download YouTube video'),html);
 assert(html.includes(url),html);
 assert(!html.includes('rights_confirmed'),'No mandatory checkbox');
 assert(!html.includes('Construction stage'),'No stage field');
 assert(!html.includes('Research notes'),'No notes field');
 console.log('PASS: actual user link: link-only detected, broken embed absent, in-record download action opens minimal URL-only form.');
}
run().catch(err=>{console.error(err);process.exitCode=1});
