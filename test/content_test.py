import json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from sharelib.content import *
from sharelib.publish import build,publish,audit,check_drift

class MemoryStorage:
 def __init__(self):self.objects={};self.fail=None
 def get_public(self,key):
  if key not in self.objects:raise FileNotFoundError(key)
  return self.objects[key]
 def verified_put(self,key,raw,ctype):
  if key==self.fail:raise RuntimeError('injected upload failure')
  self.objects[key]=raw

class ContentTest(unittest.TestCase):
 def setUp(self):self.temp=tempfile.TemporaryDirectory();self.db=connect(Path(self.temp.name)/'content.sqlite3')
 def tearDown(self):self.db.close();self.temp.cleanup()
 def new(self,**kw):
  data=dict(kind='summary',title='An Example Article',description='Description',body_html='<h2>Detail</h2><p>Content</p>',source_url='',tags=['AI','writing']);data.update(kw)
  return save(self.db,data)
 def tags(self,objects):return [json.loads(v) for k,v in objects.items() if k.startswith('releases/')]
 def test_visibility_tags_and_redirects(self):
  unlisted=self.new();listed=save(self.db,{'listed':True},unlisted['id'])
  self.assertEqual(listed['created'],unlisted['created']);self.assertTrue(readable(listed['path']))
  self.assertEqual(get(self.db,unlisted['path'])['id'],listed['id'])
  private=self.new(title='Private',tags=['AI'])
  _,objects=build(self.db);serialized=b''.join(v for k,v in objects.items() if k.endswith('.json'))
  self.assertNotIn(private['id'].encode(),serialized)
  self.assertEqual(sum(len(t['pages']) for t in self.tags(objects)),2)
  save(self.db,{'tags':['new tag']},listed['id']);_,objects=build(self.db)
  self.assertEqual([t['tag'] for t in self.tags(objects)],['new tag'])
  save(self.db,{'listed':False},listed['id']);_,objects=build(self.db)
  self.assertEqual(self.tags(objects),[])
 def test_new_summary_updates_candidates_without_changing_existing_html(self):
  first=self.new(listed=True);_,old=build(self.db)
  second=self.new(title='A Newly Published Article',listed=True)
  _,new=build(self.db)
  self.assertEqual(old['pages/'+first['path']+'.html'],new['pages/'+first['path']+'.html'])
  ai=next(t for t in self.tags(new) if t['tag']=='AI')
  self.assertEqual({p['id'] for p in ai['pages']},{first['id'],second['id']})
  save(self.db,{'tags':['unrelated']},second['id']);_,retagged=build(self.db)
  ai=next(t for t in self.tags(retagged) if t['tag']=='AI')
  self.assertEqual([p['id'] for p in ai['pages']],[first['id']])
 def test_validation_and_collision(self):
  for title in ['Test — Summary','Test - Summary','Test (Summary)','Test — Detailed Summary']:
   with self.assertRaises(ValueError):self.new(title=title)
  with self.assertRaises(ValueError):self.new(tags=[],listed=True)
  with self.assertRaises(ValueError):self.new(tags='AI')
  with self.assertRaises(ValueError):self.new(source_url='https://user:password@example.com')
  a=self.new(listed=True)
  with self.assertRaises(ValueError):self.new(listed=True)
  with self.assertRaises(ValueError):self.new(path=a['path'])
 def test_publish_failure_retry_and_drift(self):
  p=self.new(listed=True);self.db.commit();storage=MemoryStorage()
  class Response:
   status=200
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return storage.objects['pages/'+p['path']+'.html']
  with patch('urllib.request.urlopen',return_value=Response()):
   storage.fail='tags/current.json'
   with self.assertRaises(RuntimeError):publish(self.db,storage)
   self.assertNotIn('tags/current.json',storage.objects)
   self.assertEqual(self.db.execute('SELECT status FROM releases ORDER BY started DESC LIMIT 1').fetchone()[0],'failed')
   storage.fail=None;result=publish(self.db,storage);self.assertEqual(result['status'],'verified')
   self.assertEqual(publish(self.db,storage)['uploaded'],0)
   storage.objects['pages/'+p['path']+'.html']=b'external edit'
   # Unchanged drift must not block a no-op or a new unrelated page.
   self.assertEqual(publish(self.db,storage)['uploaded'],0)
   other=self.new(title='Another New Article',listed=True)
   class NewResponse(Response):
    def read(self):return storage.objects['pages/'+other['path']+'.html']
   with patch('urllib.request.urlopen',return_value=NewResponse()):
    self.assertEqual(publish(self.db,storage)['status'],'verified')
   self.assertEqual(storage.objects['pages/'+p['path']+'.html'],b'external edit')
   save(self.db,{'description':'An intentional edit'},p['id'])
   with self.assertRaisesRegex(RuntimeError,'drift'):publish(self.db,storage)
   # A new page must still refuse to overwrite an unknown existing object.
   storage.objects['pages/'+p['path']+'.html']=build(self.db)[1]['pages/'+p['path']+'.html']
   collision=self.new(title='Collision Article',listed=True)
   storage.objects['pages/'+collision['path']+'.html']=b'unknown page'
   with self.assertRaisesRegex(RuntimeError,'collision'):publish(self.db,storage)
 def test_kind_pipelines_are_isolated(self):
  summary=self.new(listed=True)
  board=self.new(kind='non-summary',title='Activity Board',listed=True)
  save(self.db,{'path':'old-board-path'},board['id'])
  sr,summary_objects=build(self.db)
  nr,board_objects=build(self.db,'non-summary')
  self.assertEqual([p['id'] for p in json.loads(summary_objects['index.json'])['pages']],[summary['id']])
  self.assertNotIn('index.json',board_objects)
  self.assertNotIn('tags/current.json',board_objects)
  self.assertFalse(any(k.startswith('assets/') for k in board_objects))
  self.assertEqual([p['id'] for p in json.loads(board_objects['non-summaries/index.json'])['pages']],[board['id']])
  self.assertTrue(set(summary_objects).isdisjoint(board_objects))
  # Even invalid drafts in the other kind cannot affect build, release ID or publication.
  self.db.execute("UPDATE pages SET title='' WHERE id=?",(board['id'],))
  self.assertEqual(build(self.db),(sr,summary_objects))
  storage=MemoryStorage()
  class Response:
   status=200
   def __enter__(self):return self
   def __exit__(self,*args):pass
   def read(self):return summary_objects['pages/'+summary['path']+'.html']
  with patch('urllib.request.urlopen',return_value=Response()):
   publish(self.db,storage)
  self.assertEqual(set(storage.objects),set(summary_objects))
  self.db.execute("UPDATE pages SET title='Updated board' WHERE id=?",(board['id'],))
  self.assertNotEqual(build(self.db,'non-summary')[0],nr)
  self.db.execute("UPDATE pages SET title='' WHERE id=?",(summary['id'],))
  _,board_objects=build(self.db,'non-summary')
  class BoardResponse(Response):
   def read(self):return board_objects['pages/old-board-path.html']
  def board_response(url,**kwargs):
   response=BoardResponse();response.read=lambda:board_objects['pages/'+url.rsplit('/',1)[-1]+'.html'];return response
  with patch('urllib.request.urlopen',side_effect=board_response):
   publish(self.db,storage,kind='non-summary')
  self.assertEqual({k:storage.objects[k] for k in summary_objects},summary_objects)
  with self.assertRaisesRegex(ValueError,'immutable'):save(self.db,{'kind':'summary'},board['id'])
 def test_deleted_pages_removed_from_all_indexes(self):
  p=self.new(listed=True);self.db.execute('UPDATE pages SET deleted=1 WHERE id=?',(p['id'],))
  _,objects=build(self.db);self.assertEqual(json.loads(objects['index.json'])['pages'],[]);self.assertEqual(self.tags(objects),[])
  self.assertIn(b'Page removed',objects['pages/'+p['path']+'.html'])

if __name__=='__main__':unittest.main()
