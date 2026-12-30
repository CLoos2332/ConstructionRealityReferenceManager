"""Actual Chromium DOM: one-click Update calls check + install without a ZIP picker.
The network is mocked because no official release has been published yet.
"""
import base64
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':960,'height':540})
        errors=[]
        page.on('pageerror',lambda exc:errors.append(str(exc)))
        raw=(ROOT/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__','test-token').replace('__APP_VERSION__','0.4.2')
        raw=raw.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
        raw=raw.replace('src="/app-icon.png"','src="data:image/png;base64,'+base64.b64encode((ROOT/'crrm/static/app-icon.png').read_bytes()).decode()+'"')
        page.set_content(raw)
        page.add_style_tag(content=(ROOT/'crrm/static/app.css').read_text())
        page.add_style_tag(content=(ROOT/'crrm/static/dark.css').read_text())
        page.evaluate('''() => {
          window.__updateCalls=[];
          let checks=0;
          const fixtures={dashboard:{review_queue:0,recent:[],recent_insights:[],videos:0,jobs:[]},references:[],
            'references?archived=1':[],stages:[],activities:[],insights:[],tasks:[],jobs:[],
            health:{version:'0.4.2',data_dir:'Research Library',ffmpeg:true,ffprobe:true}};
          window.fetch=async (path,opts={})=>{
            window.__updateCalls.push(String(path));
            const name=String(path).replace('/api/','');
            let data;
            if(name==='update/status'){
              checks++;
              const ready=checks>2;
              data={current_version:'0.4.2',desktop_mode:true,update_available:ready,pending_version:ready?'0.4.3':null,
                automatic:{state:ready?'ready':'checking',progress:ready?100:20,message:ready?'Verified and ready':'Checking official release…'}};
            }else if(name==='update/start'){data={state:'checking'};}
            else if(name==='update/install'){data={ok:true,waiting_for_downloads:true};}
            else {data=fixtures[name];if(data===undefined)throw Error('Unexpected request '+name);}
            return {ok:true,status:200,json:async()=>data};
          }
        }''')
        page.add_script_tag(content=(ROOT/'crrm/static/app.js').read_text())
        page.get_by_role('heading',name='Video research workspace').wait_for(timeout=10000)
        page.locator('[data-action="update"]').first.click()
        page.get_by_text('Automatic updates',exact=True).wait_for(timeout=8000)
        page.get_by_text('Update verified — installing automatically').wait_for(timeout=8000)
        assert page.locator('#app-update-file').count()==0,'File picker unexpectedly shown'
        assert page.locator('input[type=file]').count()==0,'Unexpected file input in update modal'
        calls=page.evaluate('window.__updateCalls')
        for need in ('/api/update/status','/api/update/start','/api/update/install'):
            assert need in calls, f'Missing automatic update action: {need}'
        assert not errors,'Browser JavaScript errors: '+str(errors)
        print('PASS: Chromium 960x540 one-click official-release check, staging display, automatic install request and no file chooser')
        browser.close()

if __name__=='__main__':main()
