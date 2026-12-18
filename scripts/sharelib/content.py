"""Private SQLite content store. No credentials or unlisted data in public indexes."""
import datetime as dt, hashlib, html, json, re, secrets, sqlite3, unicodedata
from pathlib import Path
from . import base

ROOT=Path(__file__).resolve().parents[2]
SCHEMA='''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS pages(
 id TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('summary','non-summary')),
 title TEXT NOT NULL, description TEXT NOT NULL, body_html TEXT NOT NULL, source_url TEXT NOT NULL,
 listed INTEGER NOT NULL CHECK(listed IN (0,1)), created TEXT NOT NULL, updated TEXT NOT NULL,
 template TEXT NOT NULL DEFAULT '', deleted INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS tags(id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS page_tags(page_id TEXT REFERENCES pages(id),tag_id TEXT REFERENCES tags(id),position INTEGER NOT NULL,PRIMARY KEY(page_id,tag_id));
CREATE TABLE IF NOT EXISTS redirects(path TEXT PRIMARY KEY,page_id TEXT NOT NULL REFERENCES pages(id));
CREATE TABLE IF NOT EXISTS opaque_objects(key TEXT PRIMARY KEY, body BLOB NOT NULL, sha256 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY, started TEXT NOT NULL, finished TEXT,status TEXT NOT NULL,error TEXT,manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS published(key TEXT PRIMARY KEY,sha256 TEXT NOT NULL,release_id TEXT NOT NULL);
'''

def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def tag_id(name):return hashlib.sha256(name.encode()).hexdigest()[:24]
def dump(value):return (json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def connect(path):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 db=sqlite3.connect(path);db.row_factory=sqlite3.Row;db.executescript(SCHEMA);return db

def backup(db,destination):
 destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
 other=sqlite3.connect(destination)
 with other:db.backup(other)
 other.close()

def pages(db,include_deleted=False):
 result=[]
 for row in db.execute('SELECT * FROM pages'+('' if include_deleted else ' WHERE deleted=0')+' ORDER BY id'):
  p=dict(row);p['listed']=bool(p['listed']);p['tags']=[r[0] for r in db.execute('SELECT name FROM tags JOIN page_tags ON tags.id=tag_id WHERE page_id=? ORDER BY position',(p['id'],))];p['url']=base.SITE+'/p/'+p['path'];result.append(p)
 return result

def get(db,identifier):
 for p in pages(db,True):
  if identifier in (p['id'],p['path']):return p
 alias=db.execute('SELECT page_id FROM redirects WHERE path=?',(identifier,)).fetchone()
 if alias:return get(db,alias[0])
 raise ValueError('Unknown page: '+identifier)

def readable(path):return bool(re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)+',path))
def slug(title):
 value=unicodedata.normalize('NFKD',title).encode('ascii','ignore').decode().lower()
 return re.sub('[^a-z0-9]+','-',value).strip('-')[:110].rstrip('-')
def unique_path(db,wanted,own_id=None):
 if not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',wanted):raise ValueError('Invalid path')
 owner=db.execute('SELECT id FROM pages WHERE path=? UNION SELECT page_id FROM redirects WHERE path=?',(wanted,wanted)).fetchall()
 if any(r[0]!=own_id for r in owner) or db.execute('SELECT 1 FROM opaque_objects WHERE key=?',('pages/'+wanted+'.html',)).fetchone():raise ValueError('Path collision: '+wanted)
 return wanted

def validate(p):
 if p['kind'] not in ('summary','non-summary'):raise ValueError('kind must be summary or non-summary')
 if not p['title'].strip():raise ValueError('Title is required')
 if re.search(r'(?:\s+[—–-]\s*(?:(?:detailed|article|video|keynote)\s+)*summary|\s*\(summary\)|\s*\[summary\])\s*$',p['title'],re.I):raise ValueError('Remove the added Summary label from the title')
 if p['listed'] and not readable(p['path']):raise ValueError('Listed pages require a readable hyphenated slug')
 if p['listed'] and p['kind']=='summary' and not p['tags']:raise ValueError('Indexed summaries require topic tags')
 if not isinstance(p['tags'],list) or any(not isinstance(t,str) or not t.strip() for t in p['tags']):raise ValueError('tags must be nonempty strings')
 if len(set(p['tags']))!=len(p['tags']):raise ValueError('Duplicate tags')
 for key in ('created','updated'):
  timestamp=dt.datetime.fromisoformat(p[key])
  if timestamp.tzinfo is None:raise ValueError(key+' must include timezone')
 if not p['template'] and not p['body_html'].strip():raise ValueError('body_html is required')
 base.sanitize_source_url(p['source_url'])

def persist(db,p):
 unique_path(db,p['path'],p['id'])
 keys=['id','path','kind','title','description','body_html','source_url','listed','created','updated','template','deleted','revision']
 db.execute('INSERT INTO pages('+','.join(keys)+') VALUES('+','.join('?' for _ in keys)+') ON CONFLICT(id) DO UPDATE SET '+','.join(k+'=excluded.'+k for k in keys if k!='id'),[p[k] for k in keys])
 db.execute('DELETE FROM page_tags WHERE page_id=?',(p['id'],))
 for i,t in enumerate(p['tags']):
  db.execute('INSERT OR IGNORE INTO tags VALUES(?,?)',(tag_id(t),t));db.execute('INSERT INTO page_tags VALUES(?,?,?)',(p['id'],tag_id(t),i))

def save(db,data,identifier=None):
 old=get(db,identifier) if identifier else None
 if old and 'kind' in data and data['kind']!=old['kind']:raise ValueError('Page kind is immutable; create a separate page instead')
 if old and old['deleted']:raise ValueError('Page is deleted')
 if old:
  p=dict(old);p.update({k:v for k,v in data.items() if k in ('title','description','body_html','source_url','listed','tags','kind','path')});p['revision']+=1
 else:
  if 'kind' not in data:raise ValueError('New pages require explicit kind')
  p=dict(id=secrets.token_urlsafe(12),path=secrets.token_urlsafe(6),kind=data['kind'],title='',description='',body_html='',source_url='',listed=False,tags=[],created=now(),updated=now(),template='',deleted=0,revision=1)
  p.update({k:v for k,v in data.items() if k in ('title','description','body_html','source_url','listed','tags','kind','path')})
 if type(p['listed']) is not bool:raise ValueError('listed must be a boolean')
 if not isinstance(p['tags'],list) or any(not isinstance(t,str) or not t.strip() for t in p['tags']):raise ValueError('tags must be nonempty strings')
 p['tags']=[t.strip() for t in p['tags']];p['source_url']=base.sanitize_source_url(p['source_url']);p['updated']=now()
 if p['listed'] and not readable(p['path']):p['path']=slug(p['title'])
 if ('body_html' in data or not old) and p['description'] and base.opening_paragraph_text(p['body_html'])==base.normalized_text(p['description']):raise ValueError('body_html must not duplicate the description')
 validate(p);unique_path(db,p['path'],p['id'])
 if old and old['path']!=p['path']:db.execute('INSERT OR REPLACE INTO redirects VALUES(?,?)',(old['path'],p['id']))
 persist(db,p);return get(db,p['id'])

def entry(p):return {k:p[k] for k in ('id','title','description','tags','created','url','kind')}

def redirect(url):
 u=html.escape(url,quote=True)
 return f'<!doctype html><html><head><meta charset="utf-8"><meta name="robots" content="noindex,follow"><meta http-equiv="refresh" content="0;url={u}"><link rel="canonical" href="{u}"><title>Page moved</title></head><body><a href="{u}">Continue to page</a></body></html>'

def render(p,css_name,js_name):
 if p['deleted']:return '<!doctype html><html><head><meta name="robots" content="noindex,nofollow"><title>Page removed</title></head><body>This page has been removed.</body></html>'
 meta={k:p[k] for k in ('id','title','description','source_url','tags','listed','created','updated','url','kind')};meta['tag_ids']=[tag_id(t) for t in p['tags']]
 if p['template']:
  s=p['template']
  # Custom non-summary documents are opaque: never rebuild or restyle them.
  if not base.META_RE.search(s):return s
  s=base.META_RE.sub(lambda _: '<script id="share-page-meta" type="application/json">'+base.safe_json_script(meta)+'</script>',s)
  for pattern,replacement in [
   (r'(<title>).*?(</title>)',html.escape(p['title'])),
   (r'(<h1\b[^>]*>).*?(</h1>)',html.escape(p['title'])),
   (r'(<p class="lede">).*?(</p>)',html.escape(p['description'])),
   (r'(<p class="eyebrow">).*?(</p>)',' · '.join(html.escape(t) for t in p['tags']) or ('Public share' if p['listed'] else 'Unlisted share')),
  ]:s=re.sub(pattern,lambda m:m[1]+replacement+m[2],s,count=1,flags=re.S)
  # Metadata attributes are rewritten by a narrow callback, not a full-document regeneration.
  values={'description':p['description'],'robots':'index,follow' if p['listed'] else 'noindex,nofollow','og:title':p['title'],'twitter:title':p['title'],'og:description':p['description'],'twitter:description':p['description'],'og:url':p['url']}
  def replace_meta(m):
   tag=m[0];name=re.search(r'(?:name|property)=["\']([^"\']+)',tag)
   return re.sub(r'content=["\'][^"\']*["\']',lambda _: 'content="'+html.escape(values[name[1]],quote=True)+'"',tag) if name and name[1] in values else tag
  s=re.sub(r'<meta\b[^>]*>',replace_meta,s)
  s=re.sub(r'<link rel="canonical" href="[^"]*">',lambda _:'<link rel="canonical" href="'+html.escape(p['url'],quote=True)+'">',s)
  a=re.search(r'<article\b[^>]*>',s);b=s.rfind('</article>')
  if a and b>a.end():s=s[:a.end()]+p['body_html']+s[b:]
  # Source link edits are reflected without touching other page actions.
  s=re.sub(r'<a\b[^>]*>Visit original</a>','',s)
  if p['source_url']:
   s=re.sub(r'(<div class="share-actions">.*?)(</div>)',lambda m:m[1]+'<a href="'+html.escape(p['source_url'],quote=True)+'" target="_blank" rel="noopener noreferrer">Visit original</a>'+m[2],s,count=1,flags=re.S)
 else:
  s=base.render_page(p)
  s=base.META_RE.sub(lambda _: '<script id="share-page-meta" type="application/json">'+base.safe_json_script(meta)+'</script>',s)
 if p['kind']=='summary':
  assets=f'<link rel="stylesheet" href="{base.ASSET_SITE}/assets/{css_name}"><script defer src="{base.ASSET_SITE}/assets/{js_name}"></script>'
  s=s.replace('</head>',assets+'\n</head>')
 return s
