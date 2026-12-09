import hashlib,html,json,re
from pathlib import Path
from . import base
from .content import *

def migrate(db,source,classification,index):
 if db.execute('SELECT count(*) FROM pages').fetchone()[0]:raise ValueError('Migration requires an empty database')
 classified=json.loads(Path(classification).read_text());listed={p['id'] for p in json.loads(Path(index).read_text())['pages']}; pending=[]
 for f in sorted(Path(source).glob('*.html')):
  raw=f.read_bytes()
  try:s=raw.decode()
  except UnicodeDecodeError:s=''
  match=base.META_RE.search(s)
  if not match:
   db.execute('INSERT INTO opaque_objects VALUES(?,?,?)',('pages/'+f.name,raw,hashlib.sha256(raw).hexdigest()));continue
  meta=json.loads(match[1]);pid=f.stem
  if pid not in classified:raise ValueError('Missing classification: '+pid)
  decision=classified[pid];a=re.search(r'<article\b[^>]*>',s);b=s.rfind('</article>')
  if (not a or b<a.end()) and decision['kind']=='summary':raise ValueError('Missing article body: '+pid)
  body=s[a.end():b] if a and b>=a.end() else ''
  # Remove the specifically approved prototype; the shared component replaces it.
  if pid=='experiments-with-monstrousness':
   body,n=re.subn(r'<details id="related-articles".*?</details>\s*<style>.*?</style>\s*<script>.*?</script>','',body,flags=re.S);assert n==1
  p=dict(id=pid,path=pid,kind=decision['kind'],title=decision.get('title',meta['title']),description=meta.get('description',''),body_html=body,source_url=meta.get('source_url') or '',listed=pid in listed,created=meta['created'],updated=meta.get('updated') or now(),template=s,deleted=0,revision=1,tags=meta.get('tags',[]))
  # Strip only the prototype in the stored template as well.
  p['template']=s[:a.end()]+body+s[b:] if a and b>=a.end() else s
  persist(db,p);pending.append(p)
 for p in pending:
  if p['listed'] and not readable(p['path']):
   wanted=slug(p['title']);unique_path(db,wanted,p['id']);db.execute('UPDATE pages SET path=? WHERE id=?',(wanted,p['id']));db.execute('INSERT INTO redirects VALUES(?,?)',(p['path'],p['id']))
 # Known same-site redirects are explicit URL evidence, not inferred duplicates.
 for row in list(db.execute('SELECT key,body FROM opaque_objects')):
  try:s=bytes(row['body']).decode()
  except UnicodeDecodeError:continue
  match=re.search(r'<meta[^>]+http-equiv=["\']refresh["\'][^>]+content=["\'][^"\']*?url=([^"\']+)',s,re.I)
  if not match:continue
  url=html.unescape(match[1]);path=url.removeprefix(base.SITE).removeprefix('/p/')
  try:target=get(db,path)
  except ValueError:continue
  alias=row['key'][6:-5];db.execute('DELETE FROM opaque_objects WHERE key=?',(row['key'],));db.execute('INSERT INTO redirects VALUES(?,?)',(alias,target['id']))
 for p in pages(db):validate(p)
 return {'pages':len(pending),'redirects':db.execute('SELECT count(*) FROM redirects').fetchone()[0],'preserved_objects':db.execute('SELECT count(*) FROM opaque_objects').fetchone()[0]}
