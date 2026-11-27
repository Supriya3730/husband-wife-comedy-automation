# ---- PASTE THIS INTO main.py, REPLACING the old `async def tts(scenes):` (around line 455-465) ----
# It uses the same globals your file already has: AUD, VOICES.
# Add these imports at the top of main.py if missing:  import asyncio, re, subprocess, unicodedata
import asyncio, re, subprocess, unicodedata
from pathlib import Path

def clean_tts_text(text):
    """edge-tts raises NoAudioReceived for empty text, text with only punctuation/emoji,
    or stage directions. Clean the line before sending it."""
    t = str(text or "")
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]|\*[^*]*\*", " ", t)                 # (stage directions) [x] *x*
    t = "".join(ch for ch in t
                if unicodedata.category(ch) not in ("So", "Sk", "Cf", "Cs", "Co") )  # emoji / invisible chars
    t = re.sub(r"[\"“”‘’`~^_#@|\\<>{}]", " ", t)
    t = re.sub(r"\.{2,}|…", ", ", t)                                       # "..." -> pause
    t = re.sub(r"\s+", " ", t).strip()
    return t if any(ch.isalnum() for ch in t) else ""

async def _edge_save(text, voice, path, rate):
    import edge_tts
    await asyncio.wait_for(edge_tts.Communicate(text, voice, rate=rate).save(str(path)), timeout=60)
    if Path(path).stat().st_size < 1000:
        raise RuntimeError("edge-tts wrote an empty file")

def _gtts_save(text, path):
    from gtts import gTTS                       # needs: pip install gTTS   (Hindi, one female voice)
    gTTS(text=text, lang="hi").save(str(path))

def _silence(path, sec=0.8):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", str(sec), "-acodec", "libmp3lame", "-q:a", "9", str(path)], check=True)

async def tts(scenes):
    for i, s in enumerate(scenes):
        out = AUD / f"{i}.mp3"
        text = clean_tts_text(s.get("hindi", ""))
        voice = VOICES[s["speaker"]]
        if not text:
            print(f"[tts] scene {i}: empty/unspeakable text {s.get('hindi')!r} -> short silence")
            _silence(out); continue
        done = False
        for attempt, wait in enumerate((0, 2, 5, 10), start=1):               # retry with back-off
            if wait: await asyncio.sleep(wait)
            try:
                await _edge_save(text, voice, out, "+6%" if attempt < 3 else "+0%")
                done = True; break
            except Exception as e:                                           # NoAudioReceived, timeout, 403...
                print(f"[tts] scene {i} edge-tts attempt {attempt} failed: {type(e).__name__}: {e}")
        if not done:
            try:
                print(f"[tts] scene {i}: falling back to gTTS")
                _gtts_save(text, out); done = True
            except Exception as e:
                print(f"[tts] scene {i}: gTTS failed too: {e} -> silence so the run does not crash")
                _silence(out)
        await asyncio.sleep(0.4)                                             # be gentle with the service
