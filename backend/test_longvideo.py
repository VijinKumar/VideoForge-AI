import unittest, tempfile, asyncio
from pathlib import Path
from longvideo import segments, ff, normalize, merge, last_frame
class Tests(unittest.TestCase):
 def test_plan(self):
  for n,k in [(30,6),(60,12),(120,24)]:
   self.assertEqual(len(segments(n)),k); self.assertEqual(sum(segments(n)),n)
 def test_media(self):
  async def go():
   with tempfile.TemporaryDirectory() as d:
    p=Path(d); raw=p/'raw.mp4'
    await ff('-f','lavfi','-i','testsrc2=size=64x64:rate=24','-frames:v','121','-c:v','libx264',raw)
    await normalize(raw,p/'a.mp4',64,64,5); await normalize(raw,p/'b.mp4',64,64,5,1)
    await last_frame(p/'a.mp4',p/'end.png'); self.assertTrue((p/'end.png').exists())
    await merge([p/'a.mp4',p/'b.mp4'],p/'final.mp4')
    proc=await asyncio.create_subprocess_exec('ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(p/'final.mp4'),stdout=asyncio.subprocess.PIPE)
    out,_=await proc.communicate(); self.assertAlmostEqual(float(out),10,places=2)
    for duration in (30,60,120):
     dest=p/f'{duration}.mp4'; await merge([p/'a.mp4']*(duration//5),dest)
     proc=await asyncio.create_subprocess_exec('ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(dest),stdout=asyncio.subprocess.PIPE)
     out,_=await proc.communicate(); self.assertAlmostEqual(float(out),duration,places=2)
    await merge([p/'30.mp4',p/'60.mp4'],p/'continued.mp4')
    proc=await asyncio.create_subprocess_exec('ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(p/'continued.mp4'),stdout=asyncio.subprocess.PIPE)
    out,_=await proc.communicate(); self.assertAlmostEqual(float(out),90,places=2)
  asyncio.run(go())
