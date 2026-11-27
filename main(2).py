import os, io, json, base64, asyncio, subprocess, math, textwrap, shutil, random, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw

# ---------------- settings ----------------
W, H, FPS = 720, 1280, 24            # same size and speed as a normal Short
BW, BH = 1080, 1920                  # working size of each scene picture
OUT = Path("output"); AUD = OUT / "audio"
VOICES = {"husband": "hi-IN-MadhurNeural", "wife": "hi-IN-SwaraNeural"}
API = "https://generativelanguage.googleapis.com/v1beta/models"
KEY = lambda: os.environ["GEMINI_API_KEY"]
STYLE = ("2D cartoon stickman comedy illustration like a viral YouTube Short: round white head with a thick "
         "black outline, thin black stick arms and legs, big expressive eyes and eyebrows, rich detailed "
         "painted cinematic background, dramatic lighting, vertical 9:16 frame, no text, no letters, no watermark")
NAMES, TEXT_MODELS, IMG_MODELS, IMAGES_OK = [], [], [], True


def run(cmd):
    subprocess.run(cmd, check=True)


# ---------------- Gemini helpers ----------------
def init_models():
    global NAMES, TEXT_MODELS, IMG_MODELS
    r = requests.get(API, params={"key": KEY(), "pageSize": 200}, timeout=60)
    r.raise_for_status()
    NAMES = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("lite", "image", "tts", "live", "audio", "exp", "thinking", "robotics", "embedding", "gemma", "omni", "antigravity", "research")
    flash = sorted(n for n in NAMES if "flash" in n and not any(b in n for b in bad))
    pick = [os.getenv("GEMINI_MODEL"), "gemini-flash-latest", "gemini-2.5-flash"] + flash[::-1]
    TEXT_MODELS = [m for i, m in enumerate(pick) if m and m in NAMES and m not in pick[:i]]
    want = ["gemini-2.5-flash-image", "gemini-3.1-flash-image", "gemini-3.1-flash-image-preview"]
    IMG_MODELS = [m for m in want if m in NAMES] or [n for n in NAMES if "flash" in n and "image" in n][:2]
    print("Text models:", TEXT_MODELS[:4], "| Image models:", IMG_MODELS)


def make_story():
    topics = ["TV ka remote", "khana banane ki galti", "shopping ka bill", "chaabi kho gayi", "mobile ki lat",
              "kal se diet", "saas ka aana", "wifi ka password", "shaadi mein jaane ki taiyari", "sabzi lana bhool gaye"]
    prompt = f"""Write a short, funny, family-friendly Hindi comedy for a husband-wife YouTube Short.
Topic idea: {random.choice(topics)}. Use natural everyday spoken Hindi in Devanagari script.
8 or 9 scenes, each scene has ONE spoken line (max 12 words), alternating speakers, strong punchline last.
Return ONLY JSON:
{{"title": "Hindi title under 60 characters", "description": "Hindi description",
"husband_look": "English: look of the husband stickman (clothes colour, accessories)",
"wife_look": "English: look of the wife stickman (hair, saree/dress colour, accessories)",
"scenes": [{{"speaker": "husband" or "wife", "hindi": "spoken line in Devanagari",
"shot": "English: where they are, camera shot type (wide/medium/close-up), their emotion, key props"}}]}}"""
    last = None
    for model in TEXT_MODELS:
        for attempt in range(3):
            try:
                r = requests.post(f"{API}/{model}:generateContent", params={"key": KEY()}, timeout=120,
                                  json={"contents": [{"parts": [{"text": prompt}]}],
                                        "generationConfig": {"responseMimeType": "application/json"}})
            except requests.RequestException as e:
                last = e; time.sleep(5); continue
            if r.status_code == 200:
                try:
                    story = json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                    if story.get("scenes"):
                        print("Story made with:", model)
                        return story
                except Exception as e:
                    last = e
                break
            print(f"{model} attempt {attempt + 1}: HTTP {r.status_code}")
            last = r.text[:300]
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(8 * (attempt + 1)); continue
            break
    raise RuntimeError(f"All Gemini models failed. Last error: {last}")


def gen_image(prompt):
    for model in IMG_MODELS:
        for cfg in ({"responseModalities": ["TEXT", "IMAGE"], "imageConfig": {"aspectRatio": "9:16"}},
                    {"responseModalities": ["TEXT", "IMAGE"]}):
            for attempt in range(2):
                try:
                    r = requests.post(f"{API}/{model}:generateContent", params={"key": KEY()}, timeout=180,
                                      json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": cfg})
                except requests.RequestException as e:
                    print("image request error:", e); time.sleep(5); continue
                if r.status_code == 200:
                    parts = (r.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                    for p in parts:
                        d = p.get("inlineData") or p.get("inline_data")
                        if d:
                            return Image.open(io.BytesIO(base64.b64decode(d["data"]))).convert("RGB")
                    break
                print(f"image {model}: HTTP {r.status_code} {r.text[:120]}")
                if r.status_code in (429, 500, 503):
                    time.sleep(10); continue
                break
    return None


# ---------------- backup picture (used only if image AI is unavailable) ----------------
def stick(d, cx, base, who, talking, look):
    line = (20, 20, 20)
    hy = base - 560
    d.line((cx, hy + 100, cx, base - 250), fill=line, width=16)
    d.line((cx, base - 250, cx - 80, base), fill=line, width=16)
    d.line((cx, base - 250, cx + 80, base), fill=line, width=16)
    d.line((cx, hy + 150, cx - 120, hy + 340), fill=line, width=14)
    d.line((cx, hy + 150, cx + 120, hy + (240 if talking else 340)), fill=line, width=14)
    if who == "wife":
        d.polygon([(cx, hy + 100), (cx - 110, base - 230), (cx + 110, base - 230)], fill=(220, 60, 110))
        d.ellipse((cx - 115, hy - 100, cx + 115, hy + 190), fill=(30, 20, 20))
    else:
        d.rectangle((cx - 28, hy + 100, cx + 28, base - 250), fill=(50, 110, 220))
    d.ellipse((cx - 95, hy - 95, cx + 95, hy + 95), fill="white", outline=line, width=10)
    d.ellipse((cx - 42, hy - 20, cx - 22, hy), fill=line); d.ellipse((cx + 22, hy - 20, cx + 42, hy), fill=line)
    d.line((cx - 55, hy - 38, cx - 18, hy - 30), fill=line, width=8); d.line((cx + 18, hy - 30, cx + 55, hy - 38), fill=line, width=8)
    if talking:
        d.ellipse((cx - 26, hy + 30, cx + 26, hy + 70), fill=(120, 20, 20), outline=line, width=5)
    else:
        d.arc((cx - 30, hy + 20, cx + 30, hy + 65), 20, 160, fill=line, width=7)


def backup_scene(i, speaker):
    rnd = random.Random(i)
    img = Image.new("RGB", (BW, BH)); d = ImageDraw.Draw(img)
    for y in range(0, BH, 4):
        t = y / BH
        d.rectangle((0, y, BW, y + 4), fill=(int(40 + 60 * t), int(50 + 60 * t), int(100 + 50 * t)))
    x = -40
    while x < BW:
        w, h = rnd.randint(150, 260), rnd.randint(500, 1000)
        d.rectangle((x, 1350 - h, x + w, 1350), fill=(rnd.randint(50, 90), rnd.randint(50, 80), rnd.randint(70, 100)))
        for wy in range(1350 - h + 40, 1300, 90):
            for wx in range(x + 25, x + w - 40, 60):
                if rnd.random() < 0.6:
                    d.rectangle((wx, wy, wx + 30, wy + 45), fill=(255, 220, 130))
        x += w + 10
    d.rectangle((0, 1350, BW, BH), fill=(70, 70, 80))
    for who, cx in (("husband", 340), ("wife", 740)):
        stick(d, cx, 1560, who, who == speaker, None)
    return img


def cover(img):
    s = max(BW / img.width, BH / img.height)
    img = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.LANCZOS)
    l, t = (img.width - BW) // 2, (img.height - BH) // 2
    return img.crop((l, t, l + BW, t + BH))


# ---------------- voice, subtitles ----------------
async def tts(scenes):
    import edge_tts
    for i, s in enumerate(scenes):
        await edge_tts.Communicate(s["hindi"], VOICES[s["speaker"]]).save(str(AUD / f"{i}.mp3"))


def duration(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]))


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_subs(scenes, starts, ends, path):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
            "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: Default,Noto Sans Devanagari,54,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,1,2,40,40,300,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    ev = ""
    for s, a, b in zip(scenes, starts, ends):
        txt = "\\N".join(textwrap.wrap(s["hindi"], 20))
        ev += f"Dialogue: 0,{ass_time(a)},{ass_time(b)},Default,,0,0,0,,{txt}\n"
    Path(path).write_text(head + ev, encoding="utf-8")


def ensure_fonts():
    try:
        if "Devanagari" in subprocess.run(["fc-list"], capture_output=True, text=True).stdout:
            return
    except Exception:
        pass
    subprocess.run("sudo apt-get install -y fonts-noto-core && sudo fc-cache -f", shell=True)


# ---------------- camera moves on the pictures ----------------
def camera(img, n, mode, seed):
    for k in range(n):
        p = k / max(n - 1, 1)
        if mode == "in":      z, px = 1.06 + 0.16 * p, 0.5
        elif mode == "out":   z, px = 1.22 - 0.16 * p, 0.5
        elif mode == "left":  z, px = 1.15, 1.0 - p
        else:                 z, px = 1.15, p
        cw, ch = BW / z, BH / z
        bob = math.sin(k / FPS * 3 + seed) * 5            # gentle breathing movement
        x0 = min(max((BW - cw) * px, 0), BW - cw)
        y0 = min(max((BH - ch) * 0.5 + bob, 0), BH - ch)
        yield img.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


# ---------------- YouTube upload ----------------
def upload(story, path):
    ids = [os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")]
    if not all(ids):
        print("YouTube secrets missing - skipping upload (video is saved as an artifact).")
        return
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = Credentials(None, refresh_token=ids[2], token_uri="https://oauth2.googleapis.com/token",
                        client_id=ids[0], client_secret=ids[1],
                        scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": story["title"][:88] + " #Shorts",
                        "description": story.get("description", "") + "\n#Shorts #hindicomedy #husbandwife #funny",
                        "categoryId": "23"},
            "status": {"privacyStatus": os.getenv("PRIVACY", "private"), "selfDeclaredMadeForKids": False}}
    res = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(path), resumable=True)).execute()
    print("Uploaded:", res["id"])


# ---------------- main ----------------
def main():
    global IMAGES_OK
    shutil.rmtree(OUT, ignore_errors=True)
    AUD.mkdir(parents=True)
    init_models(); ensure_fonts()
    story = make_story()
    scenes = story["scenes"][:10]
    print("Story:", story["title"])
    asyncio.run(tts(scenes))

    durs, wavs = [], []
    for i in range(len(scenes)):
        wav = AUD / f"{i}.wav"
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(AUD / f"{i}.mp3"), "-ar", "44100", "-ac", "1",
             "-af", "apad=pad_dur=0.45", str(wav)])
        durs.append(duration(wav)); wavs.append(wav)
    (AUD / "list.txt").write_text("".join(f"file '{w.resolve()}'\n" for w in wavs))
    run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(AUD / "list.txt"),
         "-c", "copy", str(OUT / "audio.wav")])

    starts, ends, t = [], [], 0.0
    for dd in durs:
        starts.append(t); ends.append(t + dd - 0.1); t += dd
    write_subs(scenes, starts, ends, OUT / "subs.ass")

    final = OUT / "final.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-i", str(OUT / "audio.wav"), "-vf", f"subtitles={OUT / 'subs.ass'}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(final)],
        stdin=subprocess.PIPE)
    modes, done, frames_so_far = ["in", "left", "out", "right"], 0.0, 0
    look = f"Husband: {story.get('husband_look', '')}. Wife: {story.get('wife_look', '')}."
    for i, s in enumerate(scenes):
        img = None
        if IMAGES_OK:
            prompt = (f"{STYLE}. Characters in this story: {look} Indian home or street setting. "
                      f"Scene: {s['shot']}. The speaker is the {s['speaker']}.")
            img = gen_image(prompt)
            if img is None:
                print("Image AI not available - using backup pictures for the whole video.")
                IMAGES_OK = False
            else:
                time.sleep(4)
        base = cover(img) if img is not None else backup_scene(i, s["speaker"])
        done += durs[i]
        n = round(done * FPS) - frames_so_far
        frames_so_far += n
        for fr in camera(base, n, modes[i % 4], i):
            proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed while building the video")
    shutil.rmtree(AUD)
    print("Video ready:", final, "| AI pictures used:", IMAGES_OK)
    upload(story, final)


if __name__ == "__main__":
    main()
