import sqlite3,os,re,io,hashlib,json
from pathlib import Path
from urllib.parse import urlsplit
import httpx
from PIL import Image
from printlab import core,bambuddy,history
root=Path.home()/'Library/Caches/com.bambulab.bambu-studio'
c=sqlite3.connect(f'file:{root}/Cache.db?mode=ro',uri=True)
rows=c.execute('select r.request_key,d.isDataOnFS,d.receiver_data from cfurl_cache_response r join cfurl_cache_receiver_data d using(entry_ID) order by r.entry_ID desc').fetchall()
client=bambuddy.Client(); archives=history.pages(client,'archives',1);client.close()
out=core.read_json(core.ROOT/'Library/References/PrintHistory/recovered-previews.json',{})
for a in archives:
 raw=(a.get('extra_data')or{}).get('_print_data',{}).get('raw_data',{})
 profile=str(raw.get('profile_id') or '0');plate=str(raw.get('plate_idx') or raw.get('plate_id') or 1)
 if profile=='0':continue
 for url,onfs,blob in rows:
  u=urlsplit(url)
  if u.hostname!='bbl-prod-model.oss-cn-shanghai.aliyuncs.com' or not u.path.endswith(f'/{profile}/3mf/Metadata/plate_{plate}.png'):continue
  try:
   cache=root/'fsCachedData'/(blob if isinstance(blob,str) else bytes(blob).decode()) if onfs else None
   data=cache.read_bytes() if cache and cache.is_file() else (bytes(blob) if not onfs else None)
   if data is None:
    with httpx.Client(timeout=15,follow_redirects=False) as h:
     resp=h.get(url);resp.raise_for_status();data=resp.content
   if len(data)>8*1024*1024:raise ValueError()
   with Image.open(io.BytesIO(data)) as im: im.verify()
   rel=f'Library/References/PrintHistory/CloudPreviews/{profile}-{plate}-{hashlib.sha256(data).hexdigest()[:16]}.png'
   (core.ROOT/rel).write_bytes(data)
   out[str(a['id'])]={'url':'/api/documents/'+rel,'kind':'cloud_plate','profile_id':profile,'plate':plate,'archive_id':a['id'],'printer_id':a['printer_id'],'source':'official_studio_cache','retrieved_at':core.now()}
   print(a['id'],'recovered');break
  except Exception as e:print(a['id'],type(e).__name__)
core.write_json(core.ROOT/'Library/References/PrintHistory/recovered-previews.json',out)
# WebKit cache holds previews loaded by the official history page.
root2=root/'WebKit/NetworkCache/Version 17/Records'
for p in root2.rglob('*'):
 if not p.is_file() or p.stat().st_size>10*1024*1024:continue
 b=p.read_bytes()
 for ub in re.findall(rb'https://[^\x00-\x20\x7f-\xff]+',b):
  try: url=ub.decode();u=urlsplit(url)
  except ValueError: continue
  if u.hostname not in {'public-cdn.bblmw.cn','public-cdn.bblmw.com','bbl-prod-model.oss-cn-shanghai.aliyuncs.com'}:continue
  m=re.search(r'/(\d+)/3mf/(?:[^?]*?/)?Metadata/plate_(\d+)\.png',u.path)
  if not m:continue
  for a in archives:
   raw=(a.get('extra_data')or{}).get('_print_data',{}).get('raw_data',{})
   if str(raw.get('profile_id'))!=m[1] or str(raw.get('plate_idx')or raw.get('plate_id')or 1)!=m[2]:continue
   if str(a['id']) in out:continue
   try:
    start=b.find(b'\x89PNG\r\n\x1a\n');end=b.find(b'IEND',start)
    if start>=0 and end>start:data=b[start:end+8]
    elif Path(str(p)+'-blob').is_file():data=Path(str(p)+'-blob').read_bytes()
    else:
     rr=httpx.get(url,timeout=10,follow_redirects=False);rr.raise_for_status();data=rr.content
    with Image.open(io.BytesIO(data)) as im:im.verify()
    rel=f'Library/References/PrintHistory/CloudPreviews/{m[1]}-{m[2]}-{hashlib.sha256(data).hexdigest()[:16]}.png';(core.ROOT/rel).write_bytes(data)
    out[str(a['id'])]={'url':'/api/documents/'+rel,'kind':'cloud_plate','profile_id':m[1],'plate':m[2],'archive_id':a['id'],'printer_id':a['printer_id'],'source':'official_studio_webkit_cache','retrieved_at':core.now()}; print(a['id'],'webkit recovered')
   except Exception as e: print(a['id'],'webkit',type(e).__name__)
core.write_json(core.ROOT/'Library/References/PrintHistory/recovered-previews.json',out)
