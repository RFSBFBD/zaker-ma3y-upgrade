import sys, time, resource
from faster_whisper import WhisperModel
name, f = sys.argv[1], sys.argv[2]
t=time.time(); m=WhisperModel(name, device="cpu", compute_type="int8"); lt=time.time()-t
t=time.time(); segs,info=m.transcribe(f, language="ar", beam_size=1, vad_filter=True); txt=" ".join(s.text.strip() for s in segs); tt=time.time()-t
print(name, "load %.1fs transcribe %.1fs dur %.1fs peakRSS %d MB"%(lt,tt,info.duration,resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)); print(txt[:400])
