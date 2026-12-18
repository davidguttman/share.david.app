"""Build deterministic artifacts, detect drift, publish and verify a release."""
import concurrent.futures,hashlib,json,mimetypes,urllib.request
from pathlib import Path
from .content import *
from .storage import Storage,load_env

def sha(raw):return hashlib.sha256(raw).hexdigest()
def build(db,kind='summary'):
 if kind not in ('summary','non-summary'):raise ValueError('Invalid publishing kind')
 allpages=[p for p in pages(db,True) if p['kind']==kind]
 for p in allpages:
  if not p['deleted']:validate(p)
 css=(ROOT/'src/assets/related.css').read_bytes() if kind=='summary' else b'';js=(ROOT/'src/assets/related.js').read_bytes() if kind=='summary' else b''
 cssname='related-'+sha(css)[:16]+'.css';jsname='related-'+sha(js)[:16]+'.js'
 objects=({'assets/'+cssname:css,'assets/'+jsname:js} if kind=='summary' else {});catalog={};listed=[];tagged={}
 for p in allpages:
  objects['pages/'+p['path']+'.html']=render(p,cssname,jsname).encode()
  if p['listed'] and not p['deleted']:
   listed.append(entry(p))
   if p['kind']=='summary':
    for name in p['tags']:tagged.setdefault(name,[]).append(entry(p))
 listed.sort(key=lambda p:(p['created'],p['id']),reverse=True)
 # Release ID is content addressed: rebuilding/retrying the same state is idempotent.
 release=sha(dump({'kind':kind,'pages':[dict(p,template=sha(p['template'].encode())) for p in allpages],'css':cssname,'js':jsname}))[:24]
 for name,rows in sorted(tagged.items()):
  tid=tag_id(name);key=f'releases/{release}/tags/{tid}.json'
  objects[key]=dump({'tag':name,'tag_id':tid,'release':release,'pages':sorted(rows,key=lambda p:p['id'])});catalog[tid]={'name':name,'key':key}
 objects['index.json' if kind=='summary' else 'non-summaries/index.json']=dump({'pages':listed})
 if kind=='summary':objects['tags/current.json']=dump({'version':1,'release':release,'tags':catalog})
 for row in db.execute('SELECT path,page_id FROM redirects'):
  p=get(db,row['page_id'])
  if p['kind']!=kind:continue
  objects['pages/'+row['path']+'.html']=(render(p,cssname,jsname) if p['deleted'] else redirect(p['url'])).encode()
 return release,objects

def check_drift(db,storage,objects):
 known={r['key']:r['sha256'] for r in db.execute('SELECT * FROM published')}
 # Only prospective writes need overwrite/collision checks. Unchanged objects
 # remain untouched; audit --live separately reports their drift.
 checks={key:raw for key,raw in objects.items() if known.get(key)!=sha(raw)}
 def check(item):
  key,raw=item
  try:current=sha(storage.get_public(key))
  except FileNotFoundError:current=None
  expected=known.get(key)
  if current!=expected and current!=sha(raw):raise RuntimeError('Live drift or collision: '+key+' (import/reconcile before publishing)')
 with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(check,checks.items()))

def publish(db,storage=None,kind='summary'):
 storage=storage or Storage(load_env());release,objects=build(db,kind)
 check_drift(db,storage,objects)
 run=release+'-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%f')
 db.execute('INSERT INTO releases VALUES(?,?,NULL,?,NULL,?)',(run,now(),'publishing',dump({k:sha(v) for k,v in objects.items()}).decode()));db.commit()
 known={r['key']:r['sha256'] for r in db.execute('SELECT * FROM published')}
 changed={k:v for k,v in objects.items() if known.get(k)!=sha(v)}
 def put(item):
  key,raw=item;ctype='application/json; charset=utf-8' if key.endswith('.json') else ('text/html; charset=utf-8' if key.endswith('.html') else ('text/javascript; charset=utf-8' if key.endswith('.js') else 'text/css; charset=utf-8'))
  storage.verified_put(key,raw,ctype)
  if key.startswith('pages/'):
   with urllib.request.urlopen(base.SITE+'/p/'+key[6:-5],timeout=45) as r:
    if r.status!=200 or r.read()!=raw:raise RuntimeError('Friendly URL mismatch: '+key)
  return key,sha(raw)
 def stage(items):
  # Uploads are independent; publication pointers are switched sequentially below.
  failures=[]
  with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
   futures=[pool.submit(put,item) for item in items]
   for f in concurrent.futures.as_completed(futures):
    try:
     key,digest=f.result();db.execute('INSERT OR REPLACE INTO published VALUES(?,?,?)',(key,digest,run));db.commit()
    except Exception as e:failures.append(str(e))
  if failures:raise RuntimeError('; '.join(failures))
 try:
  stage([(k,v) for k,v in changed.items() if k not in ('index.json','tags/current.json','non-summaries/index.json')])
  # Every immutable tag object is read back before exposing its catalog pointer.
  for key in ('tags/current.json','index.json','non-summaries/index.json'):
   if key in changed:stage([(key,changed[key])])
  db.execute('UPDATE releases SET status=?,finished=? WHERE id=?',('verified',now(),run));db.commit()
 except Exception as e:
  db.execute('UPDATE releases SET status=?,finished=?,error=? WHERE id=?',('failed',now(),str(e),run));db.commit();raise
 return {'release':release,'run':run,'status':'verified','uploaded':len(changed),'kind':kind,'pages':sum(p['kind']==kind for p in pages(db)),'tag_indexes':len(json.loads(objects.get('tags/current.json',b'{"tags":{}}'))['tags'])}

def audit(db,live=False,kind='summary'):
 errors=[]
 for p in pages(db):
  if p['kind']!=kind:continue
  try:validate(p)
  except (ValueError,SystemExit) as e:errors.append({'id':p['id'],'error':str(e)})
 if errors:return {'ok':False,'errors':errors}
 release,objects=build(db,kind)
 if live:
  storage=Storage(load_env())
  def check(item):
   key,raw=item
   try:
    if storage.get_public(key)!=raw:return {'key':key,'error':'live content differs'}
   except Exception as e:return {'key':key,'error':str(e)}
  with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:errors.extend(x for x in pool.map(check,objects.items()) if x)
  # Opaque custom apps/resources must remain exactly as imported.
  for row in (db.execute('SELECT key,sha256 FROM opaque_objects') if kind=='non-summary' else []):
   if sha(storage.get_public(row['key']))!=row['sha256']:errors.append({'key':row['key'],'error':'opaque object changed'})
 return {'ok':not errors,'release':release,'kind':kind,'pages':sum(p['kind']==kind for p in pages(db)),'redirects':db.execute('SELECT count(*) FROM redirects').fetchone()[0],'tag_indexes':len(json.loads(objects.get('tags/current.json',b'{"tags":{}}'))['tags']),'errors':errors}
