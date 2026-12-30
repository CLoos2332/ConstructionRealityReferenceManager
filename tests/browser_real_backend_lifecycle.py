"""Real Chromium + unmocked HTTP stack with a mocked external YouTube network boundary.

Tests the user's exact URL in a realistic open window. This is NOT a YouTube
live acquisition test. Browser requests, Python server, SQLite, frame sampler,
retries, and the new authenticated supervisor heartbeat are real.
"""
import hashlib
import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright
from crrm.server import serve

URL = 'https://www.youtube.com/watch?v=eWRv_AfR8FQ&t=175s'

def main():
    with tempfile.TemporaryDirectory(prefix='crrm_chromium_lifecycle_') as td:
        root=Path(td)
        fixture=root/'valid_sample.mp4'
        result=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
            '-f','lavfi','-i','color=c=blue:s=320x240:d=3',
            '-f','lavfi','-i','sine=frequency=442:duration=3',
            '-c:v','mpeg4','-c:a','aac','-movflags','+faststart',str(fixture)],
            capture_output=True,timeout=30)
        assert result.returncode==0, result.stderr.decode(errors='replace')
        server=serve(root/'Research Library')
        host=f'http://127.0.0.1:{server.server_port}/'
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        external_calls=[]
        def fake_external_downloader(store,ref,job_id,cancel,progress):
            external_calls.append(ref['source_url'])
            assert ref['source_url']=='https://www.youtube.com/watch?v=eWRv_AfR8FQ'
            if len(external_calls)==1:
                progress(12,'Test fixture: intentionally unavailable video')
                time.sleep(.15)
                raise RuntimeError('Simulated YouTube unavailable: no media saved')
            progress(30,'Test fixture: writing real playable MP4')
            path=store.root/'media'/'fixture'/'verified.mp4'
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(fixture.read_bytes())
            return {'path':'media/fixture/verified.mp4','bytes':path.stat().st_size,
                'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'status':'ready','original_name':'verified.mp4',
                'duration_ms':3000,'provenance':'youtube-downloaded-user-requested',
                'title':'Fixture for specified YouTube link — not source content'}
        errors=[]
        try:
            with patch('crrm.server.run_download_isolated',side_effect=fake_external_downloader):
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                    page=browser.new_page(viewport={'width':1000,'height':750})
                    page.on('pageerror',lambda exc:errors.append(str(exc)))
                    # This environment's Chromium policy blocks all navigations
                    # to localhost. Bridge fetch to the REAL HTTP server while
                    # still exercising the real browser DOM and JavaScript.
                    def bridge(source,path,method='GET',body=None,token=None):
                        if not path.startswith('/api/'):
                            return {'status':404,'data':{'error':'Unexpected route'}}
                        raw=json.dumps(body).encode() if body is not None else (b'' if method!='GET' else None)
                        headers={'X-CRRM-Token':token} if token else {}
                        if body is not None:headers['Content-Type']='application/json'
                        req=Request(host.rstrip('/')+path,method=method,data=raw,headers=headers)
                        try:
                            with urlopen(req,timeout=5) as response:return {'status':response.status,'data':json.load(response)}
                        except HTTPError as error:return {'status':error.code,'data':json.load(error)}
                    page.expose_binding('__apiBridge',bridge)
                    html=(Path(__file__).resolve().parents[1]/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__',server.token)
                    html=html.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','')
                    css=(Path(__file__).resolve().parents[1]/'crrm/static/app.css').read_text()
                    js=(Path(__file__).resolve().parents[1]/'crrm/static/app.js').read_text()
                    def init_page():
                        page.set_content(html,wait_until='domcontentloaded')
                        page.add_style_tag(content=css)
                        page.evaluate('''() => {
                            window.fetch=async (url,options={}) => {
                              const result=await window.__apiBridge(String(url),options.method||'GET',
                                  options.body?JSON.parse(options.body):null,
                                  options.headers?.['X-CRRM-Token']||null);
                              return {ok:result.status>=200&&result.status<300,
                                status:result.status,json:async()=>result.data};
                            };
                        }''')
                        page.add_script_tag(content=js)
                    init_page()
                    page.get_by_role('heading',name='Video research workspace').wait_for(timeout=10000)
                    def lease():
                        with urlopen(host+'api/desktop/lease',timeout=3) as response:
                            return json.load(response)
                    for _ in range(20):
                        if lease()['seen']:break
                        time.sleep(.1)
                    assert lease()['seen'],'Real browser never leased backend'
                    assert lease()['idle_ms']<3000
                    page.locator('#quick-youtube-url').fill(URL)
                    page.get_by_role('button',name='Download video').first.click()
                    page.get_by_text('Video download queued',exact=False).wait_for(timeout=10000)
                    for _ in range(40):
                        jobs=server.store.all('job',limit=10)
                        if jobs and jobs[0]['state']=='failed':break
                        time.sleep(.1)
                    assert jobs[0]['state']=='failed',jobs
                    assert server.store.references()[0]['bytes']==0
                    # Browser stays open; the HTTP service must remain alive
                    # after a download exception (and after the Go browser
                    # helper would have detached).
                    with urlopen(host+'api/health',timeout=3) as r:
                        assert json.load(r)['ok']
                    assert lease()['seen']
                    page.goto('about:blank')
                    init_page()
                    page.get_by_role('heading',name='Video research workspace').wait_for(timeout=10000)
                    page.locator('#quick-youtube-url').fill(URL)
                    page.get_by_role('button',name='Download video').first.click()
                    for _ in range(50):
                        jobs=server.store.all('job',limit=10)
                        if len(jobs)>=2 and any(j['state']=='complete' for j in jobs):
                            break
                        time.sleep(.1)
                    assert any(j['state']=='complete' for j in jobs),jobs
                    ref=server.store.references()[0]
                    assert ref['bytes']>5000 and server.store.media_exists(ref),ref
                    assert server.store.detail(ref['id'])['bookmarks'][0]['time_ms']==175000
                    media_url=host+'media/'+ref['id']
                    with urlopen(Request(media_url,headers={'Range':'bytes=0-99'}),timeout=4) as r:
                        assert r.status==206
                        assert len(r.read())==100
                    # Page reload/pagehide signals must not permanently
                    # mark the session as closing: new heartbeat resets it.
                    for _ in range(15):
                        if lease()['closing']==False:break
                        time.sleep(.1)
                    assert not lease()['closing'],lease()
                    assert not errors,errors
                    print('PASS REAL CHROMIUM + LOOPBACK API: heartbeat, exact URL, failed-download survival, retry, playable MP4, HTTP 206, timestamp, reload')
                    browser.close()
        finally:
            server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True)
            thread.join(timeout=5)

if __name__=='__main__':main()
