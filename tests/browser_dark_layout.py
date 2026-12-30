"""Visual/interaction smoke test at quarter-screen sizes using real Chromium.

An isolated API bridge is used because localhost navigation from headless
Chromium is restricted in this environment. This tests real HTML, CSS and JS,
not native Win32 geometry (that is covered by Go + Windows validation).
"""
from pathlib import Path
import base64
import json, sys, tempfile, threading
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from crrm.server import serve

def main():
    with tempfile.TemporaryDirectory(prefix='crrm_036_layout_') as tmp:
        server=serve(Path(tmp)/'Research Library')
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        errors=[]
        def bridge(source,path,method='GET',body=None,token=None):
            if not path.startswith('/api/'):
                raise ValueError('Unrecognized API path')
            payload=None if body is None else json.dumps(body).encode()
            headers={'Content-Type':'application/json'} if payload else {}
            if method!='GET': headers['X-CRRM-Token']=token or ''
            req=Request(f'http://127.0.0.1:{server.server_port}'+path,data=payload,headers=headers,method=method)
            try:
                with urlopen(req,timeout=10) as response:return {'status':response.status,'data':json.loads(response.read())}
            except HTTPError as exc:
                return {'status':exc.code,'data':json.loads(exc.read())}
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
                for width,height in ((960,540),(700,430),(1280,720)):
                    page=browser.new_page(viewport={'width':width,'height':height},device_scale_factor=1)
                    page.on('pageerror',lambda exc:errors.append(str(exc)))
                    page.expose_binding('__apiBridge',bridge)
                    raw=(ROOT/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__',server.token).replace('__APP_VERSION__','0.3.8')
                    raw=raw.replace('src="/app-icon.png"', 'src="data:image/png;base64,'+base64.b64encode((ROOT/'crrm/static/app-icon.png').read_bytes()).decode()+'"')
                    raw=raw.replace('<script src="/app.js" defer></script>','')
                    raw=raw.replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
                    page.set_content(raw)
                    page.add_style_tag(content=(ROOT/'crrm/static/app.css').read_text())
                    page.add_style_tag(content=(ROOT/'crrm/static/dark.css').read_text())
                    page.evaluate('''() => {window.fetch=async(url,options={})=>{
                       const result=await window.__apiBridge(String(url),options.method||'GET',
                           options.body?JSON.parse(options.body):null,
                           options.headers?.['X-CRRM-Token']||null);
                       return {ok:result.status>=200&&result.status<300,status:result.status,json:async()=>result.data};
                    }}''')
                    page.add_script_tag(content=(ROOT/'crrm/static/app.js').read_text())
                    page.get_by_role('heading',name='Video research workspace').wait_for(timeout=12000)
                    css=page.evaluate('''() => ({background:getComputedStyle(document.body).backgroundColor,
                            panel:getComputedStyle(document.querySelector('.panel')).backgroundColor,
                            overflow:document.documentElement.scrollWidth>window.innerWidth+1,
                            button:document.querySelector('[data-action="youtube"]').getBoundingClientRect().toJSON()})''')
                    assert css['background']=='rgb(12, 20, 34)',f'dark background missing: {css}'
                    assert css['panel']=='rgb(25, 36, 54)',f'panel is not dark: {css}'
                    assert not css['overflow'],f'horizontal overflow at {width}x{height}'
                    button=page.locator('[data-action="youtube"]')
                    assert button.is_visible(),f'YouTube button hidden at {width}x{height}'
                    assert css['button']['right']<=width+1,f'YouTube button clipped at {width}'
                    button.click()
                    form=page.locator('form[data-form="youtube"]')
                    assert form.count()==1
                    assert form.locator('input').count()==1, 'Extra form fields reintroduced'
                    assert not form.locator('input[type="checkbox"]').count(), 'Checkbox reintroduced'
                    dialog=page.locator('.modal')
                    assert dialog.is_visible() and dialog.bounding_box()['height']<=height+1,'Dialog overflows screen'
                    # Store a diagnostic image from the working desktop-scaled view.
                    page.locator('[data-action="close-modal"]').first.click()
                    if width==960:
                        screenshot=Path('/mnt/data/CRRM_v0.3.8_dark_quarter_preview.png')
                        page.screenshot(path=str(screenshot),full_page=False)
                    print(f'PASS Chromium dark theme + download form: {width}x{height}, panel {css["panel"]}')
                    page.wait_for_timeout(120)
                    page.close()
                assert not errors, 'Browser JS errors: '+str(errors)
                browser.close()
        finally:
            server.shutdown();server.server_close();server.pool.shutdown(wait=True,cancel_futures=True);thread.join(timeout=3)

if __name__=='__main__':main()
