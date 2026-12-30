"""Actual Chromium + local Python API end-to-end test, no live YouTube or native Windows.
Run: python tests/browser_game_ui_e2e.py
"""
import io, json, tempfile, threading, time
from pathlib import Path
import base64
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlparse
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from crrm.server import serve
from crrm.storage import Store
from crrm.media import MediaLibrary

root=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='crrm_ui_browser_') as td:
    s=serve(td)
    t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
    st=s.store
    ref1=st.insert('reference',{'media_type':'video','category':'local','title':'Original pool excavation','original_name':'pool.mp4','status':'ready','rights':'Own work'})
    ref2=st.insert('reference',{'media_type':'video','category':'youtube','title':'Sample game HUD footage','original_name':'game.mp4','status':'link-only','source_url':'https://www.youtube.com/watch?v=eWRv_AfR8FQ','rights':'For internal research; screenshot permission pending'})
    fids=[]
    for ref,color in [(ref1,'steelblue'),(ref2,'cadetblue')]:
        mem=io.BytesIO();img=Image.new('RGB',(640,360),color);dr=ImageDraw.Draw(img);dr.rectangle((100,60,420,140),outline='yellow',width=5);img.save(mem,format='JPEG')
        frame=st.insert('frame',{'reference_id':ref['id'],'time_ms':175000,'path':f'frames/{ref["id"]}.jpg'})
        st.safe_path(frame['path']).write_bytes(mem.getvalue());fids.append(frame['id'])
    errors=[]
    try:
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path='/usr/bin/chromium',headless=True,args=['--no-sandbox'])
            for width,height in [(960,540),(500,680)]:
                page=browser.new_page(viewport={'width':width,'height':height})
                page.on('pageerror',lambda e:errors.append(str(e)))
                # Browser sandbox blocks every HTTP navigation. The UI still runs in real
                # Chromium; route JSON API requests over a Python test bridge to the real
                # local service. This is not a native/real-network browser test.
                def request_bridge(args):
                    path=args['path']
                    if not str(path).startswith('/api/'):
                        return {'ok':False,'status':404,'data':{'error':'Non-API path'}}
                    headers=args.get('headers') or {}
                    body=args.get('body')
                    data=body.encode() if isinstance(body,str) else None
                    req=Request(f'http://127.0.0.1:{s.server_port}'+path,method=args.get('method','GET'),
                                headers=headers,data=data)
                    try:
                        with urlopen(req,timeout=20) as rsp:
                            return {'ok':True,'status':rsp.status,'data':json.loads(rsp.read())}
                    except HTTPError as e:
                        return {'ok':False,'status':e.code,'data':json.loads(e.read())}
                page.expose_function('__crrm_bridge',request_bridge)
                html=(root/'crrm/static/index.html').read_text().replace('__APP_SESSION_TOKEN__',s.token).replace('__APP_VERSION__','0.4.2')
                html=html.replace('<script src="/app.js" defer></script>','').replace('<link rel="stylesheet" href="/app.css">','').replace('<link rel="stylesheet" href="/dark.css">','')
                page.set_content(html)
                page.add_style_tag(content=(root/'crrm/static/app.css').read_text())
                page.add_style_tag(content=(root/'crrm/static/dark.css').read_text())
                page.evaluate("""() => {window.fetch=async(path,options={}) => {
                    const response=await window.__crrm_bridge({path:String(path),method:options.method||'GET',
                        headers:options.headers||{},body:options.body||null});
                    return {ok:response.ok,status:response.status,json:async()=>response.data};
                }}""")
                page.add_script_tag(content=(root/'crrm/static/app.js').read_text())
                page.get_by_text('Video research workspace',exact=False).first.wait_for(timeout=12000)
                if width<750:page.locator('#menu').click()
                page.locator('[data-nav="gameui"]').click()
                page.get_by_text('Game UI reference lab',exact=False).first.wait_for(timeout=12000)
                assert page.get_by_text('Tropico-style study guide').count()==1
                assert page.get_by_text('Original pool excavation').count()>=1
                assert page.get_by_text('Sample game HUD footage').count()>=1
                assert not page.evaluate('document.documentElement.scrollWidth > innerWidth + 2'),f'{width} document overflow'
                print('PASS Game UI page at',width,height)
                if width==960:
                    page.locator(f'.game-ref[data-id="{ref2["id"]}"]').click()
                    page.get_by_text('Game / research classification').wait_for(timeout=6000)
                    page.locator('form[data-form="game-profile"] input[name="source_game"]').fill('Tropico 6')
                    page.locator('form[data-form="game-profile"] input[name="feature"]').fill('Placement HUD')
                    page.locator('form[data-form="game-profile"] input[value="Real Pool Construction"]').uncheck()
                    page.locator('form[data-form="game-profile"] input[value="Game UI & HUD"]').check()
                    page.locator('form[data-form="game-profile"] button[type="submit"]').click()
                    page.wait_for_timeout(150)
                    assert st.game_research.profile(ref2['id'])['source_game']=='Tropico 6'
                    page.get_by_role('button',name='Game UI Review').click()
                    page.locator('form[data-form="ui-observation"] textarea[name="element_function"]').fill('Cost warning panel explains placement')
                    page.locator('form[data-form="ui-observation"] textarea[name="adaptation"]').fill('Use a cost-and-clearance preview for pools')
                    page.locator('form[data-form="ui-observation"] textarea[name="original_direction"]').fill('Distinct blueprint diagram overlays')
                    page.locator('form[data-form="ui-observation"] #ui-frame-choice').select_option(fids[1])
                    # Images are not delivered to Chromium in the bridge environment;
                    # use the same actual saved JPEG as a data URL for annotation UX.
                    jpeg=st.safe_path('frames/'+ref2['id']+'.jpg').read_bytes()
                    page.locator('#ui-annotation-preview img').evaluate('(img,source)=>img.src=source', 'data:image/jpeg;base64,'+base64.b64encode(jpeg).decode())
                    page.locator('#ui-annotation-preview img').evaluate('(img)=>img.decode()')
                    preview=page.locator('#ui-annotation-preview')
                    preview.scroll_into_view_if_needed()
                    box=preview.bounding_box();assert box
                    page.mouse.move(box['x']+box['width']*.25,box['y']+box['height']*.25)
                    page.mouse.down();page.mouse.move(box['x']+box['width']*.65,box['y']+box['height']*.65);page.mouse.up()
                    page.locator('form[data-form="ui-observation"] button[type="submit"]').click()
                    page.wait_for_timeout(250)
                    obs=st.game_research.observations(ref2['id']);assert len(obs)==1,obs
                    assert obs[0]['frame_id']==fids[1]
                    assert obs[0]['annotation']['w']>.1, obs[0]['annotation']
                    page.locator('[data-action="new-game-proposal"]').first.click()
                    form=page.locator('form[data-form="game-proposal"]')
                    form.locator('select[name="target_system"]').select_option('Construction toolbar')
                    form.locator('textarea[name="requirement"]').fill('Show the cost of a pending pool construction action before placement')
                    form.locator('textarea[name="original_design"]').fill('Unique pool blueprint themed cost card')
                    page.locator('[data-action="submit-game-proposal"]').click()
                    page.wait_for_timeout(250)
                    proposals=st.game_research.proposals(ref2['id'])
                    assert len(proposals)==1 and proposals[0]['status']=='pending',proposals
                    page.locator('[data-action="approve-game-proposal"]').first.click()
                    page.wait_for_timeout(120)
                    assert st.game_research.proposals(ref2['id'])[0]['status']=='approved'
                    page.locator('[data-action="game-proposal-task"]').first.click()
                    page.wait_for_timeout(140)
                    assert st.game_research.proposals(ref2['id'])[0]['game_task_id']
                    print('PASS category, frame annotation, observation, proposal, approval and explicit game task')
                    page.locator('[data-action="open-game-compare"]').first.click()
                    page.locator('#compare-left').select_option(fids[0]);page.locator('#compare-right').select_option(fids[1])
                    page.locator('form[data-form="game-comparison"] textarea[name="notes"]').fill('Use readable contextual hints without copying either layout')
                    page.locator('[data-action="submit-game-comparison"]').click()
                    page.wait_for_timeout(150)
                    assert len(st.game_research.comparisons())==1
                    print('PASS side-by-side comparison and saved notes')
                assert not errors,(width,errors)
                page.close()
            browser.close()
    finally:
        s.shutdown();s.server_close();s.pool.shutdown(wait=True,cancel_futures=True)
        s.recovery_pool.shutdown(wait=True,cancel_futures=True);s.scan_pool.shutdown(wait=True,cancel_futures=True)
        t.join(timeout=5)
    print('PASS all browser checks, no uncaught JavaScript errors')
