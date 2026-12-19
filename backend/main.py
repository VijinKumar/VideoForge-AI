import asyncio, shutil
from longvideo import segments, last_frame, normalize, merge
from fastapi.responses import FileResponse
import os, secrets, sqlite3, json, uuid, time, io
from pathlib import Path
import httpx
from PIL import Image
from fastapi import FastAPI, File, Form, UploadFile, HTTPException, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from workflow import graph

COMFY=os.getenv('COMFY_URL','http://127.0.0.1:8188').rstrip('/')
TOKEN=os.environ.get('VIDEOFORGE_TOKEN','')
DB=Path(os.getenv('VIDEOFORGE_DB','jobs.sqlite3'))
MEDIA=Path(os.getenv('VIDEOFORGE_MEDIA','media')).resolve()
MEDIA.mkdir(parents=True,exist_ok=True)
LOCK=asyncio.Lock()
TASKS=set()
app=FastAPI(title='VideoForge AI')
@app.on_event('startup')
async def recover():
    with db() as c:
        rows=c.execute('SELECT data FROM jobs').fetchall()
    for row in rows:
        j=json.loads(row[0])
        if j.get('long') and j['status'] not in ('complete','failed'):
            j.update(status='failed',error='Server restarted; submit a new job. Completed parent videos are preserved.')
            save(j)
app.add_middleware(CORSMiddleware,allow_origins=os.getenv('ALLOWED_ORIGINS','http://localhost,https://localhost,capacitor://localhost,http://localhost:5173').split(','),allow_methods=['GET','POST'],allow_headers=['Authorization','Content-Type'])
def auth(authorization:str=Header(default='')):
    if not TOKEN or not secrets.compare_digest(authorization,'Bearer '+TOKEN): raise HTTPException(401,'Invalid server access token')
def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, data TEXT NOT NULL)'); return c
def save(j):
    with db() as c: c.execute('INSERT OR REPLACE INTO jobs VALUES (?,?)',(j['id'],json.dumps(j)))
def get(id):
    with db() as c: r=c.execute('SELECT data FROM jobs WHERE id=?',(id,)).fetchone()
    if not r: raise HTTPException(404,'Job not found')
    return json.loads(r[0])
async def call(method,path,**kw):
    try:
        async with httpx.AsyncClient(timeout=60) as c:
            r=await c.request(method,COMFY+path,**kw); r.raise_for_status(); return r.json()
    except (httpx.HTTPError,ValueError) as e: raise HTTPException(502,'ComfyUI request failed: '+str(e)) from e
@app.get('/health',dependencies=[Depends(auth)])
async def health():
    info=await call('GET','/object_info'); g=graph('test','',640,384,49,1,'test','test.png'); missing=[n['class_type'] for n in g.values() if n['class_type'] not in info]; models=[]
    for k,field in [('1','unet_name'),('2','clip_name'),('3','vae_name')]:
        n=g[k]; choices=info.get(n['class_type'],{}).get('input',{}).get('required',{}).get(field,[])
        if choices and isinstance(choices[0],list) and n['inputs'][field] not in choices[0]: models.append(n['inputs'][field])
    return {'ready':not missing and not models,'missing_nodes':missing,'missing_models':models}
@app.post('/jobs',dependencies=[Depends(auth)])
async def create(prompt:str=Form(...),negative:str=Form('blurry, distorted, flicker'),ratio:str=Form('9:16'),resolution:str=Form('480p'),seconds:int=Form(30),image:UploadFile|None=File(None),parent_id:str=Form('')):
    sizes={'480p':{'16:9':(832,480),'9:16':(480,832),'1:1':(480,480)},'720p':{'16:9':(1280,704),'9:16':(704,1280),'1:1':(704,704)}}
    if not prompt.strip() or len(prompt)>4000 or len(negative)>4000 or resolution not in sizes or ratio not in sizes[resolution] or seconds not in (30,60,120): raise HTTPException(422,'Invalid generation settings')
    id=uuid.uuid4().hex; name=None
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'): raise HTTPException(503,'Install FFmpeg and FFprobe')
    parent=get(parent_id) if parent_id else None
    if parent and (parent['status']!='complete' or not parent.get('long')): raise HTTPException(422,'Select a completed V1.2 video')
    if parent and image: raise HTTPException(422,'Continuation uses the previous final frame')
    if image:
        raw=await image.read(10*1024*1024+1)
        if len(raw)>10*1024*1024: raise HTTPException(413,'Image exceeds 10 MB')
        try:
            im=Image.open(io.BytesIO(raw)); im.thumbnail((1920,1920)); out=io.BytesIO(); im.convert('RGB').save(out,format='PNG')
        except Exception: raise HTTPException(422,'Invalid image')
        upload=await call('POST','/upload/image',files={'image':(id+'.png',out.getvalue(),'image/png')},data={'type':'input','overwrite':'false'}); name='/'.join(filter(None,[upload.get('subfolder'),upload['name']]))
    w,h=sizes[resolution][ratio]
    if parent: w,h=parent['width'],parent['height']
    seed=parent['seed'] if parent else secrets.randbelow(2**32)
    j={'id':id,'prompt':prompt,'status':'queued','created':time.time(),'width':w,'height':h,'seed':seed,'seconds':seconds+(parent['seconds'] if parent else 0),'added_seconds':seconds,'negative':parent.get('negative',negative) if parent else negative,'long':True,'parent_id':parent_id,'done':0,'total':len(segments(seconds))}
    save(j); task=asyncio.create_task(run_long(j,name,parent)); TASKS.add(task); task.add_done_callback(TASKS.discard); return j

async def upload_frame(path,id):
    u=await call('POST','/upload/image',files={'image':(id+'.png',path.read_bytes(),'image/png')},data={'type':'input','overwrite':'false'})
    return '/'.join(filter(None,[u.get('subfolder'),u['name']]))

async def fetch_clip(pid,path):
    deadline=time.monotonic()+7200
    while time.monotonic()<deadline:
        h=(await call('GET','/history/'+pid)).get(pid)
        if h:
            for node in h.get('outputs',{}).values():
                for items in node.values():
                    if isinstance(items,list):
                        for f in items:
                            if isinstance(f,dict) and str(f.get('filename','')).endswith('.mp4') and f.get('type')=='output':
                                async with httpx.AsyncClient(timeout=180) as c:
                                    async with c.stream('GET',COMFY+'/view',params={k:f[k] for k in ('filename','subfolder','type')}) as r:
                                        r.raise_for_status()
                                        with path.open('wb') as out:
                                            async for chunk in r.aiter_bytes(): out.write(chunk)
                                return
            if h.get('status',{}).get('completed') or h.get('status',{}).get('status_str')=='error': raise RuntimeError('ComfyUI failed or did not output MP4')
        await asyncio.sleep(3)
    raise RuntimeError('Clip timed out after two hours')

async def run_long(j,name,parent):
    folder=MEDIA/j['id']; folder.mkdir(exist_ok=True)
    try:
        async with LOCK:
            j['status']='running'; save(j); files=[]
            if parent:
                prev=MEDIA/parent['id']/'final.mp4'; files.append(prev)
                await last_frame(prev,folder/'parent.png'); name=await upload_frame(folder/'parent.png',j['id']+'-parent')
            for i,seconds in enumerate(segments(j['added_seconds'])):
                prefix=j['id']+'-'+str(i); raw=folder/(prefix+'-raw.mp4'); clip=folder/(prefix+'.mp4')
                g=graph(j['prompt'],j['negative'],j['width'],j['height'],seconds*24+1,j['seed'],prefix,name)
                result=await call('POST','/prompt',json={'prompt':g,'client_id':prefix})
                j['prompt_id']=result['prompt_id']; save(j)
                await fetch_clip(j['prompt_id'],raw)
                await normalize(raw,clip,j['width'],j['height'],seconds,1 if files else 0)
                files.append(clip); raw.unlink(); j['done']=i+1; save(j)
                if i+1<j['total']:
                    frame=folder/(prefix+'.png'); await last_frame(clip,frame); name=await upload_frame(frame,prefix)
            await merge(files,folder/'final.mp4'); j['status']='complete'; save(j)
    except Exception as e:
        j.update(status='failed',error=str(e)); save(j)

async def refresh(j):
    if j.get('long') or j['status'] in ('complete','failed'): return j
    h=(await call('GET','/history/'+j['prompt_id'])).get(j['prompt_id'])
    if h:
        status=h.get('status',{}); outputs=h.get('outputs',{}); found=None
        for node in outputs.values():
            for items in node.values():
                if isinstance(items,list):
                    for f in items:
                        if isinstance(f,dict) and str(f.get('filename','')).endswith('.mp4') and f.get('type')=='output': found=f; break
        if found: j.update(status='complete',file=found)
        elif status.get('completed') or status.get('status_str')=='error': j.update(status='failed',error='Generation failed or no MP4 output. Check ComfyUI console.')
    else:
        q=await call('GET','/queue'); running=any(len(x)>1 and x[1]==j['prompt_id'] for x in q.get('queue_running',[])); pending=any(len(x)>1 and x[1]==j['prompt_id'] for x in q.get('queue_pending',[])); j['status']='running' if running else 'queued' if pending else 'unknown'
    save(j); return j
@app.get('/jobs',dependencies=[Depends(auth)])
async def jobs():
    with db() as c: return [json.loads(r[0]) for r in c.execute('SELECT data FROM jobs ORDER BY rowid DESC LIMIT 100')]
@app.get('/jobs/{id}',dependencies=[Depends(auth)])
async def job(id:str): return await refresh(get(id))
@app.get('/jobs/{id}/video',dependencies=[Depends(auth)])
async def video(id:str):
    j=get(id)
    if j['status']!='complete': raise HTTPException(409,'Video not ready')
    if j.get('long'):
        return FileResponse(MEDIA/j['id']/'final.mp4',media_type='video/mp4',filename=f'videoforge-{id}.mp4')
    f=j['file']; c=httpx.AsyncClient(timeout=120)
    try:
        r=await c.send(c.build_request('GET',COMFY+'/view',params={k:f[k] for k in ('filename','subfolder','type')}),stream=True); r.raise_for_status()
    except Exception:
        await c.aclose(); raise HTTPException(502,'Video unavailable')
    async def chunks():
        try:
            async for chunk in r.aiter_bytes(): yield chunk
        finally: await r.aclose(); await c.aclose()
    return StreamingResponse(chunks(),media_type='video/mp4',headers={'Content-Disposition':f'attachment; filename="videoforge-{id}.mp4"'})
