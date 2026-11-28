"""Protected WIE: structural metadata only; encrypted catalog, no raw financial records."""
import argparse, json, os, re, time, hashlib, base64, secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

HOST='monecloud.aboveo.com'
HOME='/user/puzzleMainPage'
LOGIN='https://www.mostedge.com/login'
# Confirmed from the signed-in navigation diagnostic. No administrative routes.
APPROVED=(HOME,'/shifts/index','/groceryAudit/index','/storeExpenses/index','/pricebook/inventory','/lottery/index','/fuelAudit/fuelMargins','/fuelAudit/fuelPumpPrices','/fuelAudit/ustReadings','/groceryAudit/atmCashDrops','/groceryAudit/bankReconcilation','/groceryAudit/financialsIndex','/shifts/posTransactions','/storeExpenses/purchaseindex','/taxSummary/accountingSummary','/taxSummary/monthlyInvoicesMain','/taxSummary/monthlyTaxSummary')
DENY=re.compile(r'logout|signout|delete|remove|save|update|edit|create|insert|submit|approve|cancel|reset|export|download|admin|setup|pending|pospush',re.I)

def path_only(url):
    try:
        u=urlsplit(url)
        if u.scheme!='https' or u.netloc!=HOST or u.query or u.fragment: return None
        if not re.fullmatch(r'/[A-Za-z][A-Za-z/_-]{0,100}',u.path):return None
        return u.path.rstrip('/') or '/'
    except ValueError:return None

def observed_endpoint(url):
    try:
        u=urlsplit(url)
        return path_only('https://'+u.netloc+u.path) if u.scheme=='https' else None
    except ValueError:return None

SCAN=r'''() => {
 const visible=e=>!!e.getClientRects().length && getComputedStyle(e).visibility==='visible';
 const label=s=>String(s||'').trim().replace(/\s+/g,' ').replace(/\$\s*[\d,.]+/g,'[amount]').replace(/\b\d{4,}\b/g,'[number]').replace(/\S+@\S+/g,'[email]').slice(0,100);
 const ident=s=>/^[A-Za-z_][A-Za-z0-9_-]{0,79}$/.test(String(s||''))?s:'';
 const typ=s=>{s=String(s||'').trim();if(!s)return 'empty';if(/^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$|^\d{4}-\d{2}-\d{2}$/.test(s))return 'date';if(/\$/.test(s))return 'currency';if(/%/.test(s))return 'percent';if(/^\(?-?[\d,.]+\)?$/.test(s))return 'number';return 'text';};
 const route=e=>{try{const u=new URL(e.getAttribute('href')||'',document.baseURI);if(!e.getAttribute('href')||u.origin!=='https://monecloud.aboveo.com'||u.search||u.hash||!/^\/[A-Za-z][A-Za-z/_-]{0,100}$/.test(u.pathname))return '';return u.pathname;}catch{return '';}};
 const controls=Array.from(document.querySelectorAll('a,button,area,input[type=button],input[type=submit],[role=button],[role=tab]')).filter(e=>!e.closest('tbody,tfoot,[role=gridcell]')).slice(0,1500).map(e=>({tag:e.tagName,id:ident(e.id),label:label(e.getAttribute('aria-label')||e.getAttribute('title')||e.getAttribute('alt')||((e.tagName==='INPUT')?e.value:e.innerText)),visible:visible(e),disabled:!!e.disabled,path:route(e),targetPanel:ident((e.getAttribute('aria-controls')||e.getAttribute('data-target')||e.getAttribute('href')||'').replace(/^#/,'')),form:ident(e.closest('form')?.id),panel:ident(e.closest('.tab-pane,[role=tabpanel]')?.id)}));
 const forms=Array.from(document.querySelectorAll('form')).slice(0,100).map(e=>({id:ident(e.id),visible:visible(e),method:(e.method||'get').toUpperCase(),fields:Array.from(e.querySelectorAll('input,select,textarea')).filter(x=>x.type!=='hidden'&&x.type!=='password').slice(0,100).map(x=>({id:ident(x.id),name:ident(x.name),type:x.type,visible:visible(x),optionCount:x.tagName==='SELECT'?x.options.length:null}))}));
 const tables=Array.from(document.querySelectorAll('table,[role=grid]')).slice(0,150).map(e=>{const rows=Array.from(e.tBodies||[]).flatMap(b=>Array.from(b.rows));const header=Array.from(e.tHead?.rows||[]).map(r=>Array.from(r.cells).map(c=>({label:label(c.textContent),span:c.colSpan,rowspan:c.rowSpan})));return {id:ident(e.id),visible:visible(e),clone:e.classList.contains('DTFC_Cloned')||!!e.closest('.dataTables_scrollHead,.dataTables_scrollFoot,.DTFC_LeftWrapper,.DTFC_RightWrapper'),wrapper:ident(e.closest('.dataTables_wrapper')?.id),panel:ident(e.closest('.tab-pane,[role=tabpanel]')?.id),headers:header,rowCount:rows.length,visibleRows:rows.filter(visible).length,columnCounts:[...new Set(rows.map(r=>r.cells.length))],sampleTypes:rows.slice(0,3).map(r=>Array.from(r.cells).map(c=>typ(c.innerText)))};});
 return {controls,forms,tables,frames:document.querySelectorAll('iframe').length};
}'''

# User-confirmed tab targets. The engine never activates a generic button or query.

def scan_page(page):
    result=[]
    for frame in page.frames:
        if not observed_endpoint(frame.url):continue
        try:result.append({'path':observed_endpoint(frame.url),'schema':frame.evaluate(SCAN)})
        except Exception as exc:result.append({'path':observed_endpoint(frame.url),'status':type(exc).__name__})
    return result

def account_ok(page,store):
    return page.evaluate('''store=>Array.from(document.querySelectorAll('a,span,label,div')).some(e=>!e.children.length&&e.getClientRects().length&&(e.innerText||'').trim().startsWith(store+'@'))''',store)

def open_report(page,path,approved):
    if path not in approved or DENY.search(path):return 'blocked'
    response=page.goto('https://'+HOST+path,wait_until='domcontentloaded',timeout=30000)
    if not response or response.status>=400 or observed_endpoint(page.url)!=path:return 'unverified'
    page.wait_for_timeout(10000)
    if page.locator('input[type=password]:visible').count():return 'authentication_required'
    return 'reached'

def safe_write(root,name,obj):
    p=root/name
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,indent=2,ensure_ascii=False),encoding='utf-8')
    tmp.replace(p)

def summarize(pages):
    out={}
    for p in pages:
        for f in p.get('frames',[]):
            if 'schema' not in f:continue
            for t in f['schema']['tables']:
                if t['clone'] or not t['visible'] or not t['headers']:continue
                if re.search(r'password|credential|login',t['id'],re.I):continue
                anon=hashlib.sha256(json.dumps(t['headers'],sort_keys=True).encode()).hexdigest()[:16]
                key=p['path']+'#'+(t['id'] or 'header-'+anon)
                out[key]=hashlib.sha256(json.dumps({'headers':t['headers'],'columns':t['columnCounts']},sort_keys=True).encode()).hexdigest()
    return out


AAD=b'OM-AI-WIE-CATALOG-V2'
def oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=AAD)
def seal(report,public):
    key=secrets.token_bytes(32); nonce=secrets.token_bytes(12)
    pub=serialization.load_pem_public_key(public)
    if not isinstance(pub,rsa.RSAPublicKey) or pub.key_size<3072:raise RuntimeError('Invalid encryption public key')
    raw=json.dumps(report,ensure_ascii=False,separators=(',',':')).encode()
    return json.dumps({'version':2,'key':base64.b64encode(pub.encrypt(key,oaep())).decode(),'nonce':base64.b64encode(nonce).decode(),'ciphertext':base64.b64encode(AESGCM(key).encrypt(nonce,raw,AAD)).decode()})
def unseal(blob,private):
    e=json.loads(blob)
    if e['version']!=2:raise RuntimeError('Unknown catalog version')
    priv=serialization.load_pem_private_key(private,password=None)
    key=priv.decrypt(base64.b64decode(e['key'],validate=True),oaep())
    return json.loads(AESGCM(key).decrypt(base64.b64decode(e['nonce'],validate=True),base64.b64decode(e['ciphertext'],validate=True),AAD))
def keygen(private,public):
    private.parent.mkdir(parents=True,exist_ok=True)
    if not private.exists():
        k=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        with private.open('xb') as f:f.write(k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        if os.name!='nt':private.chmod(0o600)
    k=serialization.load_pem_private_key(private.read_bytes(),password=None)
    public.write_bytes(k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))

def login(ctx,store):
    user=os.environ.get('MONECLOUD_USERNAME');pw=os.environ.get('MONECLOUD_PASSWORD')
    if not user or not pw or os.environ.get('MONECLOUD_ENABLED','').lower()!='true' or os.environ.get('AUTOMATION_MODE')!='READ_ONLY':raise RuntimeError('Protected login configuration missing')
    if not re.fullmatch(r'[0-9]{5,12}',store):raise RuntimeError('Invalid store configuration')
    page=ctx.new_page();r=page.goto(LOGIN,wait_until='domcontentloaded',timeout=60000)
    def trusted_login():
        u=urlsplit(page.url);return u.scheme=='https' and u.netloc=='www.mostedge.com' and u.path.rstrip('/')=='/login'
    if not r or r.status>=400 or not trusted_login():raise RuntimeError('Unexpected login route')
    u=page.locator('input[name="username"]:visible');p=page.locator('input[name="password"]:visible');b=page.locator('button:has-text("LOG IN"):visible')
    for x in (u,p,b):
        x.wait_for(state='visible',timeout=15000)
        if x.count()!=1:raise RuntimeError('Login control not unique')
    if not trusted_login():raise RuntimeError('Login destination changed')
    u.fill(user)
    if not trusted_login():raise RuntimeError('Login destination changed')
    p.fill(pw)
    if not trusted_login():raise RuntimeError('Login destination changed')
    b.click(timeout=15000)
    deadline=time.monotonic()+75
    while time.monotonic()<deadline:
        candidates=[]
        for tab in ctx.pages:
            if not tab.is_closed() and observed_endpoint(tab.url)==HOME:
                try:
                    if not tab.locator('input[type=password]:visible').count() and account_ok(tab,store):candidates.append(tab)
                except Exception:pass
        if len(candidates)==1:
            print('WIE authenticated account verified: True',flush=True);return candidates[0]
        if len(candidates)>1:raise RuntimeError('Multiple authenticated dashboard tabs')
        # sync Playwright wait even if the original login tab closed
        active=next((t for t in ctx.pages if not t.is_closed()),None)
        if active:active.wait_for_timeout(700)
        else:break
    raise RuntimeError('Expected dashboard/account not verified; MFA or redirect may require review')

# Narrowly scoped exceptions for report requests observed in the first audit.
REPORT_POSTS={
    '/shifts/index':'/shifts/getSummary',
    '/groceryAudit/index':'/groceryAudit/auditSearch',
    '/storeExpenses/index':'/storeExpenses/getExpensesSummary',
    '/pricebook/inventory':'/pricebook/inventorySummary',
    '/lottery/index':'/cloudLottery/getLotterySales',
}
def permit_report_post(method, url, resource, navigation, origin_page):
    if method!='POST' or navigation or resource not in ('xhr','fetch'):
        return False
    target=path_only(url)
    return bool(target and REPORT_POSTS.get(path_only(origin_page))==target)

def catalog(ctx,page,store):
    approved=set(APPROVED); requests=set(); blocked=set(); pages=[]
    def gate(route):
        req=route.request;path=observed_endpoint(req.url)
        try: origin=req.frame.url
        except Exception: origin=''
        if permit_report_post(req.method,req.url,req.resource_type,req.is_navigation_request(),origin):
            route.continue_();return
        if req.method not in ('GET','HEAD','OPTIONS') or (req.is_navigation_request() and path_only(req.url) not in approved) or (req.resource_type in ('xhr','fetch') and not path) or (path and DENY.search(path)):
            blocked.add((req.method,path or '[unclassified]'));route.abort();return
        route.continue_()
    def response(r):
        path=observed_endpoint(r.url)
        if path and r.request.resource_type in ('xhr','fetch','document'):requests.add((r.request.method,path,r.status,r.request.resource_type))
    ctx.route('**/*',gate);ctx.on('response',response)
    # Snapshot authenticated dashboard before reloading; inspect only exact allowlisted pages.
    for path in APPROVED:
        try:
            status='reached' if path==HOME and observed_endpoint(page.url)==HOME else open_report(page,path,approved)
            rec={'path':path,'status':status,'frames':[]}
            if status=='reached':
                deadline=time.monotonic()+8
                while not account_ok(page,store) and time.monotonic()<deadline:
                    page.wait_for_timeout(500)
                rec['account_context_verified']=account_ok(page,store)
                # Avoid reading a report if account context is absent.
                if rec['account_context_verified']:rec['frames']=scan_page(page)
                else:rec['status']='account_context_unverified'
            pages.append(rec)
        except Exception as exc:pages.append({'path':path,'status':type(exc).__name__,'frames':[]})
    links={c['path'] for rec in pages for f in rec['frames'] for c in f.get('schema',{}).get('controls',[]) if c['path']}
    candidates=sorted(x for x in links if x not in approved and not DENY.search(x));index=summarize(pages)
    report={'created_utc':datetime.now(timezone.utc).isoformat(),'mode':'protected_structural_discovery','pages':pages,'unvisited_candidates':candidates,'excluded_action_routes':sorted(x for x in links if DENY.search(x)),'observed_requests':[dict(method=m,path=p,status=s,resource=t) for m,p,s,t in sorted(requests)],'blocked_requests':[dict(method=m,path=p) for m,p in sorted(blocked)],'schema_index':index,'limitations':['Only approved static routes; no unknown controls clicked.','Only five previously observed, page-bound report POST patterns are allowed; all other non-GET/HEAD/OPTIONS and unknown navigation blocked. Report semantics are inferred from UI behavior, not server implementation.','Account context is not independent report scope.','No raw financial records intentionally captured. Structural labels and route metadata are private.','Backend database storage is not directly observable.']}
    print('WIE approved routes:',len(approved),flush=True);print('WIE account-verified pages:',sum(x['status']=='reached' for x in pages),flush=True);print('WIE candidate routes:',len(candidates),flush=True);print('WIE indexed tables:',len(index),flush=True);print('WIE blocked request patterns:',len(blocked),flush=True)
    return report

def cloud(public,out):
    store=os.environ.get('MONECLOUD_STORE_ID','').strip()
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True)
        try:
            ctx=browser.new_context(accept_downloads=False,service_workers='block')
            page=login(ctx,store);report=catalog(ctx,page,store)
            out.parent.mkdir(parents=True,exist_ok=True);out.write_text(seal(report,public.read_bytes()),encoding='utf-8')
            print('WIE encrypted catalog saved: True',flush=True)
            print('WIE full website coverage: NOT VERIFIED',flush=True)
            print('WIE financial records exported: 0',flush=True)
        finally:browser.close()

def local_report(blob,private,root):
    report=unseal(blob.read_text(encoding='utf-8'),private.read_bytes());root.mkdir(parents=True,exist_ok=True)
    index=report['schema_index'];old={};prior=root/'schema_index.json'
    if prior.exists():old=json.loads(prior.read_text(encoding='utf-8'))
    report['changes']={'baseline_exists':bool(old),'new':sorted(index.keys()-old.keys()),'changed':sorted(k for k in index.keys()&old.keys() if index[k]!=old[k]),'not_seen':sorted(old.keys()-index.keys())}
    safe_write(root,'audit_latest.json',report);safe_write(root,'schema_index.json',index)
    (root/'candidate_routes.txt').write_text('\n'.join(report['unvisited_candidates'])+'\n',encoding='utf-8')
    lines=['# OM AI private website catalog','','| Route | Status | Controls | Forms | Tables |','|---|---|---:|---:|---:|']
    for rec in report['pages']:
        schemas=[f['schema'] for f in rec['frames'] if 'schema' in f]
        lines.append('| '+rec['path']+' | '+rec['status']+' | '+' | '.join(str(sum(len(x[k]) for x in schemas)) for k in ('controls','forms','tables'))+' |')
    lines+=['','## Candidate routes']+['- `'+x+'`' for x in report['unvisited_candidates']]+['','## Limitations']+['- '+x for x in report['limitations']]
    (root/'audit_latest.md').write_text('\n'.join(lines)+'\n',encoding='utf-8');print('Private catalog saved locally.')

def selftest():
    assert path_only('https://'+HOST+'/shifts/index')=='/shifts/index'
    assert path_only('https://'+HOST+'/shifts/index?secret=x') is None
    assert path_only('https://other.test/shifts/index') is None
    assert path_only('https://'+HOST+'/report/123') is None
    assert DENY.search('/admin/update')
    base='https://'+HOST
    for origin,target in REPORT_POSTS.items():
        assert permit_report_post('POST',base+target,'xhr',False,base+origin)
        assert not permit_report_post('POST',base+target,'document',True,base+origin)
        assert not permit_report_post('POST',base+target+'?x=1','xhr',False,base+origin)
        assert not permit_report_post('POST',base+target,'xhr',False,base+HOME)
        assert not permit_report_post('POST','https://other.test'+target,'xhr',False,base+origin)
    assert not permit_report_post('POST',base+'/shifts/save','xhr',False,base+'/shifts/index')
    print('WIE V3 request policy tests passed.')
    opts={'headless':True}
    if os.environ.get('OM_TEST_CHROMIUM'):opts['executable_path']=os.environ['OM_TEST_CHROMIUM']
    with sync_playwright() as p:
        b=p.chromium.launch(**opts)
        try:
            page=b.new_page();page.set_content('''<a href="https://monecloud.aboveo.com/shifts/index">Sales</a><a href="https://monecloud.aboveo.com/shifts/index?token=secret">Bad</a><form id="search"><input name="user" value="secret"><input type="password" value="secret"><select id="month"><option>January</option></select></form><table id="dayResultsTable"><thead><tr><th>Date</th><th>Sales</th></tr></thead><tbody><tr><td>11/01/2026</td><td>$123.45</td></tr></tbody></table><table class="DTFC_Cloned"><tbody><tr><td>11/01/2026</td></tr></tbody></table>''')
            r=page.evaluate(SCAN);raw=json.dumps(r);assert 'secret' not in raw and '123.45' not in raw and '11/01/2026' not in raw
            assert r['controls'][0]['path']=='/shifts/index' and r['controls'][1]['path']==''
            assert r['tables'][0]['sampleTypes']==[['date','currency']] and r['tables'][1]['clone']
            assert r['forms'][0]['fields'][1]['optionCount']==1
            assert len(summarize([{'path':'/shifts/index','frames':[{'schema':r}]}]))==1
            page.locator('#dayResultsTable').evaluate('e=>e.hidden=true')
            assert not summarize([{'path':'/shifts/index','frames':[{'schema':page.evaluate(SCAN)}]}])
        finally:b.close()
    print('Website Intelligence Engine synthetic checks passed.')


def encryption_test():
    k=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    priv=k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption());pub=k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    sample={'private_schema':'synthetic marker'};blob=seal(sample,pub)
    assert 'synthetic marker' not in blob and unseal(blob,priv)==sample
    altered=json.loads(blob);data=bytearray(base64.b64decode(altered['ciphertext']));data[0]^=1;altered['ciphertext']=base64.b64encode(data).decode()
    try:unseal(json.dumps(altered),priv)
    except Exception:pass
    else:raise AssertionError('Tampered catalog accepted')
    print('WIE encryption roundtrip and tamper rejection passed.')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('mode',choices=['test','keygen','cloud','decrypt']);ap.add_argument('--public',type=Path);ap.add_argument('--private',type=Path);ap.add_argument('--blob',type=Path);ap.add_argument('--output',type=Path);a=ap.parse_args()
    try:
        if a.mode=='test':selftest();encryption_test()
        elif a.mode=='keygen':keygen(a.private,a.public)
        elif a.mode=='cloud':cloud(a.public,a.output)
        elif a.mode=='decrypt':local_report(a.blob,a.private,a.output)
    except Exception as e:
        print('WIE failed:',type(e).__name__,flush=True);raise SystemExit(1) from None
