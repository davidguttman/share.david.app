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
   with self.assertRaisesRegex(RuntimeError,'drift'):publish(self.db,storage)
 def test_deleted_pages_removed_from_all_indexes(self):
  p=self.new(listed=True);self.db.execute('UPDATE pages SET deleted=1 WHERE id=?',(p['id'],))
  _,objects=build(self.db);self.assertEqual(json.loads(objects['index.json'])['pages'],[]);self.assertEqual(self.tags(objects),[])
  self.assertIn(b'Page removed',objects['pages/'+p['path']+'.html'])

if __name__=='__main__':unittest.main()
