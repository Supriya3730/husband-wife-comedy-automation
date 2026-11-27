import os, json, asyncio, subprocess, math, textwrap, shutil, random, time
from pathlib import Path
import requests
from PIL import Image, ImageDraw, ImageFont
import edge_tts

W, H, FPS = 720, 1280, 15
OUT = Path("output"); FR = OUT / "frames"; AUD = OUT / "audio"
VOICES = {"husband": "en-IN-PrabhatNeural", "wife": "en-IN-NeerjaNeural"}


def pick_model():
    r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                     params={"key": os.environ["GEMINI_API_KEY"], "pageSize": 200}, timeout=60)
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    print("Models available to your key:", names)
    bad = ("lite", "image", "tts", "live", "audio", "exp", "thinking", "robotics", "embedding")
    flash = sorted(n for n in names if "flash" in n and not any(b in n for b in bad))
    if "gemini-flash-latest" in names:
        return "gemini-flash-latest"
    if flash:
        return flash[-1]
    return names[0]


MODEL = os.getenv("GEMINI_MODEL") or pick_model()
print("Using model:", MODEL)
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(size):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except Exception:
        return ImageFont.load_default(size)


def run(cmd):
    subprocess.run(cmd, check=True)


# ---------- 1. Story from Gemini ----------
def make_story():
    topics = ["TV remote fight", "cooking disaster", "shopping bill", "who forgot the keys",
              "phone addiction", "diet starting tomorrow", "mother-in-law visit", "wifi password"]
    prompt = f"""Write a short, funny, family-friendly husband-wife comedy dialogue for a YouTube Short.
Topic: {random.choice(topics)}. 8 to 10 lines, alternating speakers, each line under 14 words,
relatable everyday situation, strong punchline at the end.
Return ONLY JSON: {{"title": "...", "description": "...",
"lines": [{{"speaker": "husband" or "wife", "text": "..."}}]}}"""
    candidates = []
    for m in (MODEL, "gemini-2.5-flash", "gemini-3.5-flash", "gemini-2.5-flash-lite", "gemini-flash-latest"):
        if m not in candidates:
            candidates.append(m)
    last = None
    for model in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        for attempt in range(4):
            try:
                r = requests.post(
                    url,
                    params={"key": os.environ["GEMINI_API_KEY"]},
                    json={"contents": [{"parts": [{"text": prompt}]}],
                          "generationConfig": {"responseMimeType": "application/json"}},
                    timeout=120,
                )
            except requests.RequestException as e:
                last = e
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code == 200:
                try:
                    print("Story made with:", model)
                    return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"])
                except Exception as e:
                    last = e
                    break
            print(f"{model} attempt {attempt + 1}: HTTP {r.status_code}")
            last = r.text[:300]
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(8 * (attempt + 1))
                continue
            break
    raise RuntimeError(f"All Gemini models failed. Last error: {last}")


# ---------- 2. Voices ----------
async def tts(lines):
    for i, l in enumerate(lines):
        await edge_tts.Communicate(l["text"], VOICES[l["speaker"]]).save(str(AUD / f"{i}.mp3"))


def duration(f):
    o = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", str(f)])
    return float(o)


# ---------- 3. Drawing ----------
def make_background():
    img = Image.new("RGB", (W, H), (255, 240, 220))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 1000, W, H), fill=(196, 150, 110))                 # floor
    d.rectangle((60, 520, 260, 760), fill=(170, 220, 255), outline=(90, 60, 40), width=10)  # window
    d.line((160, 520, 160, 760), fill=(90, 60, 40), width=8)
    d.rectangle((470, 540, 650, 700), fill=(250, 200, 120), outline=(90, 60, 40), width=10)  # picture
    d.rectangle((250, 1010, 470, 1060), fill=(130, 90, 60))             # table top
    d.rectangle((270, 1060, 290, 1150), fill=(130, 90, 60))
    d.rectangle((430, 1060, 450, 1150), fill=(130, 90, 60))
    return img


def draw_person(d, cx, base, who, talking, t):
    female = who == "wife"
    ph = 1.7 if female else 0
    b = math.sin(t * 9 + ph) * 7 if talking else math.sin(t * 2 + ph) * 3
    hy = base - 330 + b
    neck = hy + 50
    hip = base - 140 + b
    skin, line = (255, 224, 189), (30, 30, 30)
    shirt = (230, 90, 140) if female else (50, 110, 220)
    sway = math.sin(t * 5 + ph) * 10 if talking else 0
    d.line((cx, hip, cx - 45 + sway, base), fill=line, width=12)
    d.line((cx, hip, cx + 45 - sway, base), fill=line, width=12)
    if female:
        d.polygon([(cx, neck), (cx - 60, hip + 20), (cx + 60, hip + 20)], fill=shirt)
    else:
        d.line((cx, neck, cx, hip), fill=shirt, width=34)
    sy = neck + 25
    amp = 0.9 if talking else 0.08
    for side in (-1, 1):
        a = 0.45 + math.sin(t * 7 + (0 if side < 0 else 2.2) + ph) * amp
        ex, ey = cx + side * 95 * math.sin(a), sy + 95 * math.cos(a)
        d.line((cx, sy, ex, ey), fill=line, width=10)
        d.ellipse((ex - 9, ey - 9, ex + 9, ey + 9), fill=skin, outline=line)
    if female:
        d.ellipse((cx - 58, hy - 58, cx + 58, hy + 95), fill=(40, 25, 20))   # long hair
    d.ellipse((cx - 48, hy - 48, cx + 48, hy + 48), fill=skin, outline=line, width=5)
    d.ellipse((cx - 20, hy - 12, cx - 12, hy - 4), fill=line)
    d.ellipse((cx + 12, hy - 12, cx + 20, hy - 4), fill=line)
    if talking:
        o = abs(math.sin(t * 13)) * 14 + 3
        d.ellipse((cx - 14, hy + 22, cx + 14, hy + 22 + o), fill=(150, 30, 30))
    else:
        d.arc((cx - 16, hy + 8, cx + 16, hy + 34), 20, 160, fill=line, width=4)
    if not female:
        d.line((cx - 18, hy + 16, cx + 18, hy + 16), fill=line, width=5)      # moustache


def bubble(d, text, speaker_x, f):
    txt = textwrap.fill(text, 20)
    bb = d.multiline_textbbox((0, 0), txt, font=f, align="center")
    tw, th, pad = bb[2] - bb[0], bb[3] - bb[1], 30
    x0, y0 = W // 2 - tw // 2 - pad, 200
    x1, y1 = W // 2 + tw // 2 + pad, 200 + th + 2 * pad
    d.rounded_rectangle((x0, y0, x1, y1), 30, fill="white", outline="black", width=5)
    d.polygon([(speaker_x - 25, y1 - 2), (speaker_x + 25, y1 - 2), (speaker_x, y1 + 60)],
              fill="white", outline="black")
    d.multiline_text((W // 2, y0 + pad), txt, font=f, fill="black", anchor="ma", align="center")


def render_frame(bg, speaker, text, t, f):
    img = bg.copy()
    d = ImageDraw.Draw(img)
    for who, x in (("husband", 190), ("wife", 530)):
        draw_person(d, x, 1000, who, who == speaker, t)
    bubble(d, text, 190 if speaker == "husband" else 530, f)
    return img


# ---------- 4. YouTube upload ----------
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
                        "description": story.get("description", "") + "\n#Shorts #comedy #husbandwife",
                        "categoryId": "23"},
            "status": {"privacyStatus": os.getenv("PRIVACY", "private"),
                       "selfDeclaredMadeForKids": False}}
    res = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(path), resumable=True)).execute()
    print("Uploaded:", res["id"])


# ---------- main ----------
def main():
    shutil.rmtree(OUT, ignore_errors=True)
    FR.mkdir(parents=True); AUD.mkdir(parents=True)
    story = make_story()
    lines = story["lines"][:12]
    print("Story:", story["title"])
    asyncio.run(tts(lines))

    durs, wavs = [], []
    for i in range(len(lines)):
        wav = AUD / f"{i}.wav"
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(AUD / f"{i}.mp3"), "-ar", "44100",
             "-ac", "1", "-af", "apad=pad_dur=0.35", str(wav)])
        durs.append(duration(wav)); wavs.append(wav)
    (AUD / "list.txt").write_text("".join(f"file '{w.resolve()}'\n" for w in wavs))
    run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i",
         str(AUD / "list.txt"), "-c", "copy", str(OUT / "audio.wav")])

    bg, f, n = make_background(), font(44), 0
    for i, l in enumerate(lines):
        for _ in range(round(durs[i] * FPS)):
            render_frame(bg, l["speaker"], l["text"], n / FPS, f).save(FR / f"{n:05d}.png")
            n += 1

    final = OUT / "final.mp4"
    run(["ffmpeg", "-loglevel", "error", "-y", "-framerate", str(FPS), "-i", str(FR / "%05d.png"),
         "-i", str(OUT / "audio.wav"), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
         "-shortest", str(final)])
    shutil.rmtree(FR); shutil.rmtree(AUD)
    upload(story, final)


if __name__ == "__main__":
    main()
