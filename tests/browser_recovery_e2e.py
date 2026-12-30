"""Real Chromium + real local HTTP API recovery workflow (offline MP4 fixture)."""
from pathlib import Path
import base64
import io
import json
import tempfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from playwright.sync_api import sync_playwright
from crrm.media import MediaLibrary
from crrm.storage import Store
from crrm.server import serve
from crrm.recovery import scan_libraries
import crrm.server as srvmod

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory(prefix='crrm_recovery_browser_') as tmp:
        base=Path(tmp)
        old=Store(base/'Downloads'/'CRRM_v0.3.7'/'ConstructionRealityReferenceManager_v0.3.7'/'Research Library')
        mp4=b'\x00\x00\x00\x18ftypisom'+b'pool footage test'*240
        existing=MediaLibrary(old).ingest(io.BytesIO(mp4),len(mp4),'prior-pool-install.mp4',category='local')['reference']
        old.insert('bookmark',{'reference_id':existing['id'],'time_ms':175000,'label':'2:55 excavation setup'})
        new=base/'AppData'/'Local'/'ConstructionRealityReferenceManager'/'Research Library'
        original_scan=srvmod.scan_libraries
        srvmod.scan_libraries=lambda current,app_dir=None,**kw:scan_libraries(current,roots=[base/'Downloads'],**kw)
        server=serve(new)
        t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
        def bridge(source,path,method='GET',body=None,token=None):
            payload=None if body is None else json.dumps(body).encode()
            headers={'Content-Type':'application/json'} if payload else {}
            if method!='GET': headers['X-CRRM-Token']=token or ''
            req=Request(f'http://127.0.0.1:{server.server_port}'+path,data=payload,headers=headers,method=method)
            try:
                with urlopen(req,timeout=20) as resp:return {'status':resp.status,'data':json.load(resp)}
            except HTTPError as err:return {'status':err.code,'data':json.loads(err.read())}
        errors=[]
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                page=browser.new_page(viewport={'width':960,'height':540})
                page.on('pageerror',lambda exc:errors.append(str(exc)))
                page.expose_binding('__apiBridge',bridge)
                raw=(ROOT/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__',server.token).replace('__APP_VERSION__','0.4.0')
                raw=raw.replace('src="/app-icon.png"','src="data:image/png;base64,'+base64.b64encode((ROOT/'crrm/static/app-icon.png').read_bytes()).decode()+'"')
                raw=raw.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
                page.set_content(raw)
                page.add_style_tag(content=(ROOT/'crrm/static/app.css').read_text())
                page.add_style_tag(content=(ROOT/'crrm/static/dark.css').read_text())
                page.evaluate('''() => {window.fetch=async(url,options={})=>{
                    const result=await window.__apiBridge(String(url),options.method||'GET',
                        options.body?JSON.parse(options.body):null,options.headers?.['X-CRRM-Token']||null);
                    return {ok:result.status>=200&&result.status<300,status:result.status,json:async()=>result.data};
                }}''')
                page.add_script_tag(content=(ROOT/'crrm/static/app.js').read_text())
                page.get_by_role('heading',name='Video research workspace').wait_for(timeout=12000)
                page.locator('[data-action="recover-libraries"]').first.click()
                page.get_by_text('1 video records',exact=False).wait_for(timeout=20000)
                page.locator('[data-action="recover-source"]').first.click()
                page.get_by_text('Recovery started.',exact=True).wait_for(timeout=10000)
                for _ in range(120):
                    jobs=server.store.all('job',where="kind='library-recovery'",limit=3)
                    if jobs and jobs[-1]['state'] in ('complete','failed'):break
                    page.wait_for_timeout(75)
                assert jobs and jobs[-1]['state']=='complete',f'Recovery incomplete: {jobs}'
                page.locator('[data-action="close-modal"]').last.click()
                page.locator('[data-nav="videos"]').first.click()
                page.get_by_text('prior-pool-install',exact=True).first.wait_for(timeout=12000)
                assert new.joinpath(server.store.one('reference',existing['id'])['path']).read_bytes()==mp4
                assert not errors,errors
                print('PASS Chromium 960x540: discovered old library → recovered video → Video Library shows restored reference')
                browser.close()
        finally:
            server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True)
            t.join(timeout=3);srvmod.scan_libraries=original_scan

if __name__=='__main__': main()
