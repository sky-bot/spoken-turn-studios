
import array, bisect, json, subprocess, sys, wave
from pathlib import Path
if len(sys.argv) != 4:
    raise SystemExit("Usage: encode_booking_demo.py CAPTURE_DIRECTORY OUTPUT_MP4 FFMPEG")
root = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2]).resolve()
ff = Path(sys.argv[3]).resolve()
frames = sorted((root).glob('*.jpg'))
times = [int(p.stem) for p in frames]
duration = (times[-1]-times[0])/1000
rate = 48000
mix = array.array('f', [0]) * int((duration+2)*rate)
events=json.loads((root/'audio.json').read_text())
first=events[0]
assert frames and events, "Missing captured video or audio"
assert all(b["frame"] == a["frame"] + len(a["pcm"]) for a,b in zip(events,events[1:])), "Audio capture contains missing or overlapping blocks"
assert all(e["rate"] == rate for e in events), "Unexpected capture sample rate"
assert all(abs(x) <= 1 for e in events for x in e["pcm"]), "Clipped capture" 
origin=round((first['time']-times[0])*rate/1000)
for e in events:
    start=origin+e['frame']-first['frame']
    for i in range(max(0,-start),min(len(e['pcm']),len(mix)-start)):
        mix[start+i]=e['pcm'][i]
out = array.array('h', (round(max(-32768,min(32767,x*32767))) for x in mix))
with wave.open(str(root/'mixed.wav'),'wb') as w:
    w.setparams((1,2,rate,0,'NONE',''))
    w.writeframes(out.tobytes())

cmd = [str(ff),'-loglevel','error','-y','-f','image2pipe','-framerate','12','-vcodec','mjpeg','-i','-',
       '-i',str(root/'mixed.wav'),'-c:v','libx264','-crf','19','-preset','veryfast','-threads','3',
       '-pix_fmt','yuv420p','-c:a','aac','-b:a','128k',
       '-shortest','-movflags','+faststart',str(output)]
p = subprocess.Popen(cmd,stdin=subprocess.PIPE)
for i in range(round(duration*12)):
    index = max(0,bisect.bisect_right(times,times[0]+i*1000/12)-1)
    p.stdin.write(frames[index].read_bytes())
p.stdin.close()
assert p.wait()==0
subprocess.run([str(ff),'-loglevel','error','-i',str(output),'-f','null','-'],check=True)
print('Duration',duration,'seconds. Bytes',output.stat().st_size)
