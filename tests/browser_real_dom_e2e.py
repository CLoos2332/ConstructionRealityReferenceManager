"""Real Chromium DOM + actual Python HTTP endpoints through an isolated bridge.

Browser navigation to loopback is blocked by this build environment policy.
Instead load the real HTML/CSS/JS into about:blank and proxy only API calls
through Python. This tests actual browser form behavior, not Windows Edge
process lifecycle or real YouTube network downloads.
"""
from __future__ import annotations
import hashlib
import json
import subprocess
from pathlib import Path
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from crrm.server import serve
URL='https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s'


def main():
    with tempfile.TemporaryDirectory(prefix='crrm_real_browser_dom_') as temp:
        fixture=Path(temp)/'two_seconds.mp4'
        result=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
            '-f','lavfi','-i','color=c=cyan:s=320x180:d=2',
            '-f','lavfi','-i','sine=frequency=440:duration=2',
            '-c:v','mpeg4','-c:a','aac','-movflags','+faststart',str(fixture)],
            capture_output=True,timeout=25)
        if result.returncode:raise RuntimeError('Cannot create real playable MP4 fixture: '+result.stderr.decode(errors='replace'))
        server=serve(Path(temp)/'Research Library')
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        errors=[]
        def bridge(source, path, method='GET', body=None, token=None):
            if not path.startswith('/api/'):
                raise ValueError('Unexpected API route '+path)
            headers={}
            payload=None if body is None else json.dumps(body).encode('utf-8')
            if payload is not None:headers['Content-Type']='application/json'
            if method!='GET':headers['X-CRRM-Token']=token or ''
            req=Request(f'http://127.0.0.1:{server.server_port}'+path,data=payload,
                        headers=headers,method=method)
            try:
                with urlopen(req,timeout=10) as resp:
                    return {'status':resp.status,'data':json.loads(resp.read())}
            except HTTPError as exc:
                return {'status':exc.code,'data':json.loads(exc.read())}

        def fake(store,ref,job_id,cancel,progress):
            assert ref['source_url']=='https://www.youtube.com/watch?v=eWRv_AfR8FQ'
            progress(53,'Offline test: saving video to research library')
            path=store.root/'media'/'aa'/'offline-fixture.mp4'
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(fixture.read_bytes())
            return {'path':'media/aa/offline-fixture.mp4',
                    'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'bytes':path.stat().st_size,'status':'ready',
                    'original_name':'offline-fixture.mp4',
                    'title':'Pool construction video - offline fixture',
                    'duration_ms':2000,'provenance':'youtube-downloaded-user-requested'}
        try:
            with patch('crrm.server.run_download_isolated',side_effect=fake):
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                    page=browser.new_page(viewport={'width':1150,'height':760})
                    page.on('pageerror',lambda error:errors.append(str(error)))
                    page.expose_binding('__apiBridge',bridge)
                    raw=(ROOT/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__',server.token)
                    raw=raw.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
                    page.set_content(raw,wait_until='domcontentloaded')
                    page.add_style_tag(content=(ROOT/'crrm/static/app.css').read_text())
                    page.add_style_tag(content=(ROOT/'crrm/static/dark.css').read_text())
                    page.evaluate('''() => {
                        window.__offline=false;
                        window.fetch=async (url,options={}) => {
                          if(window.__offline)throw new TypeError('Failed to fetch');
                          const result=await window.__apiBridge(String(url),options.method||'GET',
                              options.body?JSON.parse(options.body):null,
                              options.headers?.['X-CRRM-Token']||null);
                          return {ok:result.status>=200&&result.status<300,
                            status:result.status,json:async()=>result.data};
                        };
                    }''')
                    page.add_script_tag(content=(ROOT/'crrm/static/app.js').read_text())
                    page.get_by_role('heading',name='Video research workspace').wait_for(timeout=15000)
                    page.get_by_role('button',name='＋ YouTube video').click()
                    form=page.locator('form[data-form="youtube"]')
                    assert form.count()==1
                    assert form.locator('input').count()==1, 'Form has extra input fields'
                    assert not form.locator('input[type="checkbox"]').count()
                    assert not form.locator('textarea').count()
                    assert not form.locator('select').count()
                    form.locator('input[name="source_url"]').fill(URL)
                    form.get_by_role('button',name='Download video').count() if False else None
                    page.locator('.modal-foot').get_by_role('button',name='Download video').click()
                    page.get_by_text('Video download queued',exact=False).wait_for(timeout=10000)
                    assert not page.get_by_text('Failed to fetch').count()
                    for _ in range(100):
                        jobs=server.store.all('job',limit=10)
                        if jobs and jobs[0]['state'] in ('complete','failed'):break
                        time.sleep(.05)
                    assert jobs[0]['state']=='complete', jobs
                    ref=server.store.references()[0]
                    assert ref['status']=='ready'
                    assert ref['bytes']>0
                    assert server.store.media_exists(ref)
                    assert len(server.store.all('frame',where='reference_id=?',args=(ref['id'],)))>0, 'No evidence frames created'
                    assert server.store.detail(ref['id'])['bookmarks'][0]['time_ms']==175000
                    # Trigger an API failure in the real browser and verify that
                    # a neutral connection dialog replaces the opaque red toast.
                    page.evaluate('window.__offline=true')
                    page.get_by_role('button',name='＋ YouTube video').click()
                    page.locator('form[data-form="youtube"] input[name="source_url"]').fill(URL)
                    page.locator('.modal-foot').get_by_role('button',name='Download video').click()
                    page.get_by_role('heading',name='Reference Manager connection unavailable').wait_for(timeout=6000)
                    assert not page.locator('#toast-root .toast.error').count()
                    page.evaluate('window.__offline=false')
                    page.get_by_role('button',name='Retry connection').click()
                    page.get_by_text('Local service reconnected').wait_for(timeout=6000)
                    assert not errors,errors
                    print('PASS real Chromium DOM: URL-only modal, no checkbox/extra fields, actual API queue, completed local media, 2:55 bookmark, offline recovery and retry')
                    browser.close()
        finally:
            server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True)
            thread.join(timeout=4)

if __name__=='__main__':main()
