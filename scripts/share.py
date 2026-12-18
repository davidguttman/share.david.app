#!/usr/bin/env python3
"""One writer for share.david.app. Run --help for commands."""
import argparse,fcntl,json,os,sqlite3,sys
from pathlib import Path
from sharelib.content import *
from sharelib.publish import build,publish,audit,sha
from sharelib.migrate import migrate

os.umask(0o077)
def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--db',type=Path,default=ROOT/'data/share.sqlite3');sub=parser.add_subparsers(dest='command',required=True)
 for name in ('create','edit'):
  p=sub.add_parser(name);p.add_argument('--manifest',type=Path,required=True)
  if name=='edit':p.add_argument('--id',required=True)
 p=sub.add_parser('show');p.add_argument('--id',required=True)
 sub.add_parser('pages');sub.add_parser('tags')
 p=sub.add_parser('publish');p.add_argument('--kind',choices=('summary','non-summary'),default='summary')
 p=sub.add_parser('tag');p.add_argument('--id',required=True);p.add_argument('tags',nargs='*')
 for name in ('list','unlist','delete'):
  p=sub.add_parser(name);p.add_argument('--id',required=True)
 p=sub.add_parser('build');p.add_argument('--out',type=Path,default=ROOT/'data/preview')
 p=sub.add_parser('preview');p.add_argument('--id',required=True);p.add_argument('--out',type=Path,default=ROOT/'data/preview')
 p=sub.add_parser('audit');p.add_argument('--live',action='store_true')
 p=sub.add_parser('backup');p.add_argument('--out',type=Path,required=True)
 p=sub.add_parser('migrate');p.add_argument('--source',type=Path,required=True);p.add_argument('--classification',type=Path,required=True);p.add_argument('--index',type=Path,required=True)
 for command in ('build','audit'):
  sub.choices[command].add_argument('--kind',choices=('summary','non-summary'),default='summary')
 args=parser.parse_args();args.db.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
 with open(str(args.db)+'.lock','a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX);db=connect(args.db)
  mutation=args.command in ('create','edit','tag','list','unlist','delete','migrate','publish')
  if mutation:backup(db,args.db.parent/'backups'/(now().replace(':','-')+'.sqlite3'))
  with db:
   if args.command in ('create','edit'):result=save(db,json.loads(args.manifest.read_text()),getattr(args,'id',None))
   elif args.command=='show':result=get(db,args.id)
   elif args.command=='pages':result=[{k:p[k] for k in ('id','path','title','kind','listed','revision')} for p in pages(db)]
   elif args.command=='tags':result=[dict(r) for r in db.execute('SELECT tags.id,tags.name,count(page_tags.page_id) AS pages FROM tags LEFT JOIN page_tags ON tags.id=tag_id GROUP BY tags.id ORDER BY name')]
   elif args.command=='tag':result=save(db,{'tags':args.tags},args.id)
   elif args.command in ('list','unlist'):result=save(db,{'listed':args.command=='list'},args.id)
   elif args.command=='delete':
    p=get(db,args.id);db.execute('UPDATE pages SET deleted=1,listed=0,revision=revision+1,updated=? WHERE id=?',(now(),p['id']));result={'deleted':p['id'],'published':False}
   elif args.command=='migrate':
    result=migrate(db,args.source,args.classification,args.index)
    # Establish remote drift baseline from the read-only snapshot, including aliases.
    for f in args.source.glob('*.html'):db.execute('INSERT INTO published VALUES(?,?,?)',('pages/'+f.name,sha(f.read_bytes()),'import'))
    db.execute('INSERT INTO published VALUES(?,?,?)',('index.json',sha(args.index.read_bytes()),'import'))
   elif args.command in ('build','preview'):
    release,objects=build(db,get(db,args.id)['kind'] if args.command=='preview' else args.kind);args.out.mkdir(parents=True,exist_ok=True)
    for key,raw in objects.items():
     path=args.out/key;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(raw)
    result={'release':release,'directory':str(args.out),'artifacts':len(objects)}
    if args.command=='preview':result['page']=str(args.out/'pages'/(get(db,args.id)['path']+'.html'))
   elif args.command=='backup':backup(db,args.out);result={'backup':str(args.out)}
   elif args.command=='audit':result=audit(db,args.live,args.kind)
   else:
    db.commit();result=publish(db,kind=args.kind)
  if args.command in ('create','edit','tag','list','unlist'):result={k:result[k] for k in ('id','path','url','revision') }|{'published':False}
  print(json.dumps(result,ensure_ascii=False,indent=2))
  if args.command=='audit' and not result['ok']:raise SystemExit(1)

if __name__=='__main__':
 try:main()
 except (ValueError,RuntimeError,sqlite3.Error,OSError) as e:print(str(e),file=sys.stderr);raise SystemExit(1)
