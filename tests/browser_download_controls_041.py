"""v0.4.1 actual Chromium DOM test: download actions stay beside percentage.
Offline fixture; not a live YouTube or native Windows test.
"""
from __future__ import annotations
from pathlib import Path
from playwright.sync_api import sync_playwright
import json

ROOT=Path(__file__).resolve().parents[1]
ids=['a'*32,'b'*32,'c'*32,'d'*32,'e'*32]
statuses=['processing','queued','failed','complete','cancelled']
urls=[f'https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s' for _ in ids]
refs=[{'id':i,'title':f'Test download {status}', 'media_type':'video','category':'youtube',
  'source_url':u,'archived':0,'status':'link-only','path':None,'created_at':'2026-12-29T00:00:00Z',
  'stage_key':'','priority':3,'tags':[],'notes':''} for i,status,u in zip(ids,statuses,urls)]
jobs=[{'id':f'{n+1:032x}','ref_id':i,'kind':'youtube-download','state':s,'progress':p,
  'message':f'Fixture state: {s}', 'created_at':'2026-12-29T00:00:00Z'} for n,(i,s,p) in enumerate(zip(ids,statuses,[42,0,100,100,100]))]
fixture={'dashboard':{'total':5,'videos':5,'review_queue':0,'tasks_open':0,'recent':refs[:2],'recent_insights':[],
  'media_bytes':0},'references':refs,'references?archived=1':[],'stages':[],'activities':[],
  'insights':[],'tasks':[],'jobs':jobs,'health':{'version':'0.4.1','data_dir':'Test Library','ffmpeg':True,'ffprobe':True}}

with sync_playwright() as p:
  browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
  for w,h in [(960,540),(760,540),(500,600),(380,680)]:
    page=browser.new_page(viewport={'width':w,'height':h})
    errors=[]
    page.on('pageerror',lambda err:errors.append(str(err)))
    markup=(ROOT/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__','test-session').replace('__APP_VERSION__','0.4.1')
    markup=markup.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
    page.set_content(markup)
    page.add_style_tag(content=(ROOT/'crrm/static/app.css').read_text())
    page.add_style_tag(content=(ROOT/'crrm/static/dark.css').read_text())
    page.evaluate('''(fixture)=>{
        window.__requests=[];
        window.__fixtures=fixture;
        window.fetch=async(path,options={})=>{
          window.__requests.push({path,method:options.method||'GET',body:options.body||''});
          const name=String(path).replace('/api/','');
          if(options.method==='POST'&&name.startsWith('jobs/')&&name.endsWith('/cancel'))
            return {ok:true,status:200,json:async()=>({ok:true})};
          if(options.method==='POST'&&name==='youtube/download')
            return {ok:true,status:200,json:async()=>({job:{id:'queued-fixture'},duplicate:false})};
          if(options.method==='POST'&&name.startsWith('desktop/'))
            return {ok:true,status:200,json:async()=>({ok:true})};
          if(name in fixture)
            return {ok:true,status:200,json:async()=>fixture[name]};
          throw new Error('Unexpected route '+path);
        };
      }''',fixture)
    page.add_script_tag(content=(ROOT/'crrm/static/app.js').read_text())
    page.get_by_role('heading',name='YouTube download activity').wait_for(timeout=7000)
    entries=page.locator('.download-entry')
    assert entries.count()==5,(w,entries.count())
    expected=[('42%','Stop'),('0%','Cancel'),('—','Resume'),('100%','Review'),('—','Resume')]
    for idx,(pct,action) in enumerate(expected):
      entry=entries.nth(idx)
      controls=entry.locator('.download-progress-actions')
      assert controls.count()==1,(w,idx,'Missing action group')
      assert controls.locator('.download-percent').inner_text()==pct,(w,idx,pct)
      assert controls.get_by_role('button',name=action).count()==1,(w,idx,action)
      percent_box=controls.locator('.download-percent').bounding_box()
      button_box=controls.locator('.button').bounding_box()
      assert percent_box and button_box,(w,idx,'Clipped button')
      assert abs(button_box['x']-(percent_box['x']+percent_box['width']))<14,(w,idx,'Controls not next to percent')
      assert button_box['x']+button_box['width']<=w+1,(w,idx,'Button outside viewport')
      assert button_box['width']>=34,(w,idx,'Button too small')
      assert entry.locator('.progress-track').count()==1,(w,idx,'Progress bar missing')
    # Page content should not overflow the viewport horizontally in quarter-screen mode.
    overflow=page.evaluate('document.documentElement.scrollWidth > innerWidth+2')
    assert not overflow,(w,'Horizontal overflow')
    if w==960:
      entries.nth(0).scroll_into_view_if_needed()
      page.screenshot(path='/mnt/data/CRRM_v0.4.1_download_controls_preview.png',full_page=False)
      entries.nth(0).get_by_role('button',name='Stop').click()
      page.wait_for_timeout(80)
      assert any(r['method']=='POST' and r['path']==f'/api/jobs/{jobs[0]["id"]}/cancel' for r in page.evaluate('window.__requests')),'Stop failed to use cancellation endpoint'
      entries.nth(2).get_by_role('button',name='Resume').click()
      page.wait_for_timeout(120)
      assert any(r['method']=='POST' and r['path']=='/api/youtube/download' and 'eWRv_AfR8FQ' in r['body'] for r in page.evaluate('window.__requests')),'Resume did not queue the original video URL'
      assert page.locator('form[data-form="youtube"]').count()==0, 'Resume unexpectedly opened download dialog'
    assert not errors,(w,errors)
    print(f'PASS Chromium {w}x{h}: 5 status actions visible beside %, no clipped controls or JS exceptions')
    page.close()
  browser.close()
