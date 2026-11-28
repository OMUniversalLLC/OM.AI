"""Discover only explicitly approved puzzle navigation controls; no private DOM logs."""
import os
import re
import time
from urllib.parse import urlsplit

HOST = 'monecloud.aboveo.com'
DASH = '/user/puzzleMainPage'
APPROVED = {'Store Sales', 'Grocery', 'Grocery Purchases', 'Inventory'}
SUBMENU = ('Grocery Sales', 'Grocery Purchases', 'Inventory', 'Pricebook / Deals')
# A selector with a stable DOM index is used only after a second in-page check.
SELECTOR = 'a,button,area,[role=button],[role=link],[role=menuitem],[onclick],[onmouseover],[onmouseenter],img,svg text,span,div,label'
SCAN_NAV = r'''({selector,label}) => {
 const norm=v=>String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
 const target=norm(label);
 const all=Array.from(document.querySelectorAll(selector));
 const index=new Map(all.map((e,i)=>[e,i]));
 const interactive='a,button,area,[role=button],[role=link],[role=menuitem],[onclick],[onmouseover],[onmouseenter]';
 const vis=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&getComputedStyle(e).display!=='none';
 const areaVisible=e=>{const map=e.closest('map');return !!map&&Array.from(document.querySelectorAll('img[usemap]')).some(img=>vis(img)&&img.getAttribute('usemap')?.replace(/^#/,'')===map.name);};
 const labels=e=>[e.getAttribute('aria-label'),e.getAttribute('title'),e.getAttribute('alt'),e.tagName==='INPUT'?e.value:null,e.innerText||e.textContent,...Array.from(e.querySelectorAll('img[alt]')).map(i=>i.alt)].filter(Boolean).map(norm);
 const prohibited=e=>e.disabled||e.getAttribute('aria-disabled')==='true'||e.closest('form,table,[role=grid],dialog,[role=dialog]')||e.matches('button[type=submit],button[type=reset],input[type=submit]');
 const result=new Map();let textMatches=0, hidden=0, plain=0;
 for(const e of all){
  if(!labels(e).includes(target))continue;
  textMatches++;
  let node=e.closest(interactive);
  if(!node){if(getComputedStyle(e).cursor==='pointer')node=e;else{plain++;continue;}}
  // Collapse text and image descendants to their actual actionable ancestor.
  if(!index.has(node)||prohibited(node))continue;
  if(node.tagName==='AREA'?!areaVisible(node):!vis(node)){hidden++;continue;}
  const semantic=labels(node).includes(target)||labels(e).includes(target);
  if(!semantic)continue;
  const href=node.getAttribute('href')||'';
  if(href&&!/^javascript:\s*(?:void\s*\(\s*0\s*\)|;?)\s*;?$/i.test(href)&&!href.startsWith('#')){
   let u;try{u=new URL(href,document.baseURI);}catch{continue;}
   if(u.protocol!=='https:'||u.hostname!=='monecloud.aboveo.com'||u.port||u.username||u.password)continue;
   if(/(?:^|[\/_.-])(?:delete|remove|save|update|edit|add|post|submit|logout|pending|payment|print|export|download)(?:[\/_.-]|$)/i.test(u.pathname))continue;
  }
  result.set(node,{index:index.get(node),tag:node.tagName.toLowerCase(),href,kind:node.matches(interactive)?'semantic':'pointer'});
 }
 return {items:[...result.values()],textMatches,hidden,plain};
}'''

def trusted(url):
    u=urlsplit(url)
    return u.scheme=='https' and u.netloc==HOST


def dashboard_frames(context):
    for page in context.pages:
        if page.is_closed() or not trusted(page.url) or urlsplit(page.url).path.rstrip('/')!=DASH:
            continue
        for frame in page.frames:
            if trusted(frame.url):
                yield frame


def collect(frame,label):
    return frame.evaluate(SCAN_NAV,{'selector':SELECTOR,'label':label})


def actionable(context,label,emit=False):
    found=[]
    for frame in dashboard_frames(context):
        info=collect(frame,label)
        if emit:
            print(f'Puzzle selector {label}: text={info["textMatches"]} hidden={info["hidden"]} plain={info["plain"]} actionable={len(info["items"])}')
        for item in info['items']:
            found.append((frame,item))
    return found


def safe_report_href(href,label):
    # No query strings, tokens, fragments or inferred routes. Only a same-origin
    # report link actually present in the DOM and bearing an approved label.
    u=urlsplit(href)
    if not trusted(href) or u.query or u.fragment: return False
    path=u.path.lower()
    if not re.fullmatch(r'/[a-z0-9_/-]+',path):return False
    if re.search(r'delete|remove|save|update|edit|add|post|submit|logout|pending|payment|print|export|download',path):return False
    return {'Store Sales':'sales','Grocery Purchases':'purchase','Inventory':'inventory'}.get(label,'\x00') in path


def handle_for(frame,label,item):
    # Re-read the candidate list before any input. Resolve the exact element.
    current=collect(frame,label)['items']
    if item not in current:return None
    return frame.locator(SELECTOR).nth(item['index']).element_handle(timeout=2000)


def submenu_open(context):
    return len(actionable(context,'Grocery Purchases'))==1 and any(len(actionable(context,x))==1 for x in ('Grocery Sales','Inventory','Pricebook / Deals'))


def wait_submenu(context,seconds=3):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        if submenu_open(context):return True
        time.sleep(.25)
    return False


def open_menu(context,label,timeout=15):
    if label not in APPROVED:raise RuntimeError('Navigation not approved')
    if label=='Grocery' and submenu_open(context):
        print('Puzzle submenu already visible: Grocery');return True
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        found=actionable(context,label,emit=True)
        if len(found)==1:
            frame,item=found[0]
            if not trusted(frame.url) or not trusted(frame.page.url):return False
            # Native image-map areas are not reliably clickable in Playwright.
            # Use only an explicit verified report href, never javascript: URLs.
            if item['tag']=='area':
                from urllib.parse import urljoin
                href=urljoin(frame.url,item['href'])
                if safe_report_href(href,label):
                    frame.goto(href,wait_until='domcontentloaded',timeout=20000)
                    print('Puzzle report link opened:',label);return trusted(frame.url)
                print('Puzzle image-map requires manual inspection:',label);return False
            try:
                node=handle_for(frame,label,item)
                if node is None:continue
                if label=='Grocery':
                    node.hover(timeout=3000)
                    if wait_submenu(context):
                        print('Puzzle submenu opened by hover:',label);return True
                    # Click only if the same unique target is still present.
                    now=actionable(context,label)
                    if len(now)!=1 or now[0]!=(frame,item):return False
                    node=handle_for(frame,label,item)
                    if node is None:return False
                node.click(trial=True,timeout=3000)
                node.click(timeout=5000)
                if label=='Grocery':
                    ok=wait_submenu(context,5)
                    print('Puzzle submenu opened by click:',ok);return ok
                print('Puzzle navigation opened:',label);return True
            except Exception as exc:
                print('Puzzle navigation action failed:',label,type(exc).__name__)
                return False
        if len(found)>1:
            print('Puzzle navigation ambiguous:',label)
            return False
        time.sleep(.5)
    print('Puzzle navigation not identified:',label);return False


def self_test():
    from playwright.sync_api import sync_playwright
    options={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):options['executable_path']=os.environ['OM_TEST_CHROMIUM']
    with sync_playwright() as p:
        browser=p.chromium.launch(**options)
        try:
            page=browser.new_page()
            # Offline test fixtures; no live portal or credentials.
            from unittest.mock import patch
            def fixture(html):
                page.set_content('<base href="https://monecloud.aboveo.com/">'+html)
            def test_open():
                # Test the interaction against about:blank fixtures only.
                with patch(__name__+'.dashboard_frames',return_value=[page.main_frame]), patch(__name__+'.trusted',return_value=True):
                    return open_menu(page.context,'Grocery')
            fixture('<div>Store Sales</div><a href="/sales/summary"><span>Store Sales</span></a>')
            assert len(collect(page.main_frame,'Store Sales')['items'])==1
            fixture('<a href="/sales/summary"><img alt="Store Sales" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="></a>')
            assert len(collect(page.main_frame,'Store Sales')['items'])==1
            fixture('<button type="button">Store Sales</button><button type="button">Store Sales</button>')
            assert len(collect(page.main_frame,'Store Sales')['items'])==2
            fixture('<a href="https://example.com/sales">Store Sales</a><a href="/sales/delete">Store Sales</a><form><button>Store Sales</button></form>')
            assert len(collect(page.main_frame,'Store Sales')['items'])==0
            fixture('<button type="button" style="display:none">Inventory</button><button type="button">Inventory</button>')
            assert len(collect(page.main_frame,'Inventory')['items'])==1
            fixture('''<button type="button" onmouseover="document.getElementById('sub').style.display='block'">Grocery</button><div id="sub" style="display:none"><button type="button">Grocery Purchases</button><button type="button">Inventory</button></div>''')
            assert test_open()
            fixture('''<button type="button" onclick="document.getElementById('sub').style.display='block'">Grocery</button><div id="sub" style="display:none"><button type="button">Grocery Purchases</button><button type="button">Inventory</button></div>''')
            assert test_open()
            fixture('<img width="100" height="100" usemap="#m" src="data:image/gif;base64,R0lGODlhAQABAAAAACw="><map name="m"><area shape="rect" coords="0,0,100,100" alt="Inventory" href="/pricebook/inventory"></map>')
            assert len(collect(page.main_frame,'Inventory')['items'])==1
            assert safe_report_href('https://monecloud.aboveo.com/pricebook/inventory','Inventory')
            assert not safe_report_href('https://monecloud.aboveo.com/pricebook/inventory?token=x','Inventory')
            print('Puzzle navigation synthetic tests passed: text deduplication, image links, ambiguity rejection, prohibited links, hidden controls, hover, click, image maps, URL guards.')
        finally:browser.close()

if __name__=='__main__':self_test()
