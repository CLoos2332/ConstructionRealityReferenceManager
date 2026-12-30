"""Optional real-browser end-to-end check (requires Playwright + Edge/Chromium).

Uses an isolated library and a fake downloader. NO YouTube network requests are made.
The hosted build container blocks browser navigation by administrator policy;
run on an actual Windows machine or appropriate CI runner.
"""
import argparse, sys, tempfile, threading, time, hashlib, subprocess
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from crrm.server import serve
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser();p.add_argument('--screenshot');args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix='crrm_browser_') as tmp:
        server=serve(tmp)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        errors=[];steps=[]
        def fake(store,ref,job_id,cancel,progress):
            progress(65,'Simulated authorized YouTube download')
            path=store.root/'media'/'aa'/'e2e.mp4';path.parent.mkdir(parents=True,exist_ok=True)
            # Offline fixture, not an actual YouTube download.
            path.write_bytes(b'\x00\x00\x00\x18ftypisom'+b'research_fixture'*60)
            return {'path':'media/aa/e2e.mp4','sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'original_name':'e2e.mp4','bytes':path.stat().st_size,'status':'ready',
                    'title':'Offline construction test footage',
                    'provenance':'youtube-downloaded-user-requested','duration_ms':0}
        try:
            with patch('crrm.server.run_download_isolated',side_effect=fake):
                with sync_playwright() as pw:
                    if sys.platform=='win32':
                        try:browser=pw.chromium.launch(channel='msedge',headless=True)
                        except Exception:browser=pw.chromium.launch(headless=True)
                    else:
                        browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                    page=browser.new_page(viewport={'width':1440,'height':900},accept_downloads=True)
                    page.on('pageerror',lambda exc:errors.append(str(exc)))
                    page.goto(f'http://127.0.0.1:{server.server_port}/',wait_until='networkidle',timeout=15000)
                    page.get_by_role('heading',name='Video research workspace').wait_for()
                    steps.append('dashboard visible')
                    assert not page.get_by_role('button',name='My Personal Photos').count(), 'Photos still in navigation'
                    if args.screenshot:page.screenshot(path=args.screenshot,full_page=True)
                    page.locator('#quick-youtube-url').fill('https://youtu.be/aqz-KE-bpKQ')
                    page.get_by_role('button',name='Download video',exact=True).click()
                    assert not page.locator('form[data-form=youtube]').count(), 'Quick add should start directly'
                    assert not page.locator('form[data-form=youtube] input[name=rights_confirmed]').count()
                    page.get_by_text('Offline construction test footage').first.wait_for(timeout=16000)
                    steps.append('URL accepted and background job completed')
                    page.get_by_role('button',name='Video Library').click()
                    page.get_by_role('heading',name='Video research library').wait_for()
                    page.get_by_role('button',name='Open Offline construction test footage').click()
                    page.locator('form[data-form=edit-reference] textarea[name=notes]').fill('Observe safety and trench spotter behavior')
                    page.locator('form[data-form=edit-reference]').get_by_role('button',name='Save changes').click()
                    page.get_by_role('button',name='Observations').click()
                    page.locator('form[data-form=insight] textarea[name=observation]').fill('Worker directs excavator from trench edge')
                    page.locator('form[data-form=insight]').get_by_role('button',name='Record observation').click()
                    page.get_by_text('Worker directs excavator from trench edge').wait_for()
                    steps.append('notes and timecoded research observation')
                    with page.expect_download(timeout=12000) as dl:
                        page.get_by_role('button',name='Create AI review pack').click()
                    assert dl.value.suggested_filename.startswith('video-review-')
                    steps.append('AI review pack downloaded')
                    browser.close()
        finally:
            server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True)
            thread.join(timeout=3)
        if errors:raise AssertionError('Browser JS errors: '+str(errors))
        print('Browser tests passed:',len(steps),steps)

if __name__=='__main__':main()
