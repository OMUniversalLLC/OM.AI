"""Current dashboard route audit with synthetic gateway replies; no private reads."""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parents[1]
html=(root/'index.html').read_text(encoding='utf-8')
with sync_playwright() as p:
    options={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):options['executable_path']=os.environ['OM_TEST_CHROMIUM']
    browser=p.chromium.launch(**options)
    for width in [1440,390,320]:
        page=browser.new_page(viewport={'width':width,'height':900})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def route(r):
            if r.request.url.startswith('https://om-ai.test/'):
                r.fulfill(status=200,content_type='text/html',body=html)
            elif r.request.url.startswith('https://script.google.com/'):
                q=r.request.post_data_json;result={'ok':True}
                if q['action']=='catalog':result.update(books=['monecloud','exports','sales','history25','master','inventory','traffic'],expires=2000000000000)
                elif q['action']=='meta':result.update(properties={'title':'OM AI Private Operations Data'},sheets=[])
                else:result['values']=[]
                r.fulfill(status=200,content_type='application/json',headers={'Access-Control-Allow-Origin':'*'},body=json.dumps(result))
            else:r.abort()
        page.route('**/*',route)
        page.add_init_script("localStorage.setItem('omai.cloud.session.v12',JSON.stringify({token:'a'.repeat(64),expires:2000000000000,url:'https://script.google.com/macros/s/AKfycbyHz6mbBRiRDoKXsHICBVX61XiNVyKHA_NzWnFDLSQyqMbNl6vpWz4bW_cSzvFP_8uNfw/exec'}));")
        page.goto('https://om-ai.test/#overview');page.locator('#v14Compare').wait_for()
        routes=page.locator('[data-nav]').evaluate_all('(nodes)=>[...new Set(nodes.map(n=>n.dataset.nav))]')
        overflow=[];missing=[]
        for view in routes:
            page.evaluate('(view)=>location.hash=view',view);page.wait_for_timeout(120)
            if not page.locator('#view').inner_text().strip():missing.append(view)
            excess=page.evaluate('document.documentElement.scrollWidth-window.innerWidth')
            if excess>1:
                nodes=page.locator('#view *').evaluate_all('(nodes)=>nodes.filter(n=>{const r=n.getBoundingClientRect();return r.width>0&&r.right>innerWidth+1&&!n.closest(".table-wrap,.v14-chart-wrap")}).map(n=>({tag:n.tagName,id:n.id,text:n.innerText.slice(0,100),parent:n.parentElement.className,classes:n.className,right:n.getBoundingClientRect().right,position:getComputedStyle(n).position})).slice(0,12)')
                overflow.append({'route':view,'pixels':excess,'elements':nodes})
        print(json.dumps({'width':width,'routes_checked':len(routes),'page_errors':errors,'empty_views':missing,'overflow':overflow}))
        assert not errors, errors
        assert not missing, missing
        assert not overflow, overflow
        page.close()
    browser.close()
