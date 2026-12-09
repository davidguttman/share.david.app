"""S3 storage with signed listing and explicit cache policy."""
import hashlib, hmac, datetime as dt, urllib.request, urllib.parse, xml.etree.ElementTree as ET
from .base import Wasabi, load_env

class Storage(Wasabi):
    def headers(self, method, path, payload=b'', content_type=None, query='', cache=None):
        now=dt.datetime.now(dt.timezone.utc); date=now.strftime('%Y%m%d'); stamp=now.strftime('%Y%m%dT%H%M%SZ')
        digest=hashlib.sha256(payload).hexdigest()
        headers={'host':f'{self.bucket}.{self.host}','x-amz-date':stamp,'x-amz-content-sha256':digest}
        if content_type: headers['content-type']=content_type
        if cache: headers['cache-control']=cache
        signed=';'.join(sorted(headers)); canonical=''.join(f'{k}:{headers[k]}\n' for k in sorted(headers))
        scope=f'{date}/{self.region}/s3/aws4_request'
        request='\n'.join([method,path,query,canonical,signed,digest])
        message='\n'.join(['AWS4-HMAC-SHA256',stamp,scope,hashlib.sha256(request.encode()).hexdigest()])
        key=self._hmac(('AWS4'+self.signing_key).encode(),date)
        for part in [self.region,'s3','aws4_request']: key=self._hmac(key,part)
        signature=hmac.new(key,message.encode(),hashlib.sha256).hexdigest()
        headers['authorization']=f'AWS4-HMAC-SHA256 Credential={self.access}/{scope}, SignedHeaders={signed}, Signature={signature}'
        return headers

    def list_pages(self):
        token=None
        while True:
            args={'list-type':'2','prefix':'pages/'}
            if token: args['continuation-token']=token
            query=urllib.parse.urlencode(sorted(args.items()),quote_via=urllib.parse.quote)
            req=urllib.request.Request(self.base+'/?'+query,headers=self.headers('GET','/',query=query))
            with urllib.request.urlopen(req,timeout=45) as r: root=ET.fromstring(r.read())
            ns={'s':'http://s3.amazonaws.com/doc/2006-03-01/'}
            for item in root.findall('s:Contents',ns):
                key=item.findtext('s:Key',namespaces=ns)
                if key.endswith('.html'): yield key
            token=root.findtext('s:NextContinuationToken',namespaces=ns)
            if not token: break

    def put(self,key,payload,content_type):
        path='/'+urllib.parse.quote(key,safe='/')
        cache='public,max-age=31536000,immutable' if key.startswith(('releases/','assets/related-')) else 'no-cache,max-age=0,must-revalidate'
        req=urllib.request.Request(self.base+path,data=payload,method='PUT',headers=self.headers('PUT',path,payload,content_type,cache=cache))
        with urllib.request.urlopen(req,timeout=45) as r:r.read()

    def verified_put(self,key,payload,content_type):
        self.put(key,payload,content_type)
        if self.get_public(key)!=payload: raise RuntimeError('Read-back mismatch: '+key)
