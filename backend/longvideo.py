"""Frame-exact, silent MP4 assembly; AI continuity remains best effort."""
import asyncio
from pathlib import Path
FPS=24
CLIP_SECONDS=5

def segments(seconds):
    if seconds not in (30,60,120): raise ValueError('Unsupported duration')
    return [CLIP_SECONDS]*(seconds//CLIP_SECONDS)

async def ff(*args):
    p=await asyncio.create_subprocess_exec('ffmpeg','-nostdin','-hide_banner','-loglevel','error','-y',*map(str,args),stderr=asyncio.subprocess.PIPE)
    _,err=await p.communicate()
    if p.returncode: raise RuntimeError(err.decode(errors='replace')[-1500:])

async def last_frame(video,output):
    await ff('-sseof','-1','-i',video,'-an','-update','1',output)

async def normalize(raw,out,w,h,seconds,skip=0):
    # For continuation, omit the repeated conditioning frame. Keep a fixed frame count.
    await ff('-i',raw,'-vf',f'fps=24,scale={w}:{h},setsar=1,trim=start_frame={skip}:end_frame={skip+seconds*FPS},setpts=N/(24*TB)','-an','-c:v','libx264','-preset','fast','-bf','0','-crf','18','-pix_fmt','yuv420p','-video_track_timescale','24000',out)
    p=await asyncio.create_subprocess_exec('ffprobe','-v','error','-select_streams','v:0','-count_frames','-show_entries','stream=nb_read_frames','-of','default=nw=1:nk=1',str(out),stdout=asyncio.subprocess.PIPE)
    data,_=await p.communicate()
    if p.returncode or int(data.strip())!=seconds*FPS: raise RuntimeError('Unexpected clip frame count; refusing incomplete merge')

async def merge(files,out):
    listing=out.parent/'concat.txt'
    listing.write_text(''.join("file '"+str(Path(f).resolve()).replace("'", "'\\''")+"'\n" for f in files))
    await ff('-f','concat','-safe','0','-i',listing,'-c','copy','-bsf:v','setts=pts=N*1000:dts=N*1000:duration=1000:time_base=1/24000','-video_track_timescale','24000','-movflags','+faststart',out)
