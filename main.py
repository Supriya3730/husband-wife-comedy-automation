import os, re, json, asyncio, subprocess, math, textwrap, shutil, random, time, wave
from array import array
from pathlib import Path
import requests
from PIL import Image, ImageDraw

# ============================ settings ============================
W, H, FPS, S = 720, 1280, 24, 2            # video size, speed, supersampling (smooth edges)
CW, CH = W * S, H * S
OUT = Path("output"); AUD = OUT / "audio"
VOICES = {"husband": "hi-IN-MadhurNeural", "wife": "hi-IN-SwaraNeural"}
API = "https://generativelanguage.googleapis.com/v1beta/models"
KEY = lambda: os.environ["GEMINI_API_KEY"]
FLOOR, HORIZON = 1060, 900                  # where feet stand / where wall meets floor
POS = {"far_left": 130, "left": 210, "center_left": 280, "center": 360, "center_right": 440, "right": 510, "far_right": 590}
EMO = {"neutral", "happy", "angry", "surprised", "sad", "smirk", "laugh"}
GEST = {"talk", "point", "hands_hips", "shrug", "wave", "facepalm", "cross", "hold", "none"}
PROPS = {"none", "remote", "phone", "pan", "bag", "keys", "rolling_pin", "broom"}
SETS = {"living_room", "kitchen", "bedroom", "outside"}
SHOTS = {"wide", "medium", "close"}
TEXT_MODELS = []


def run(cmd):
    subprocess.run(cmd, check=True)


def smooth(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def lerp(a, b, t):
    return a + (b - a) * t


# ============================ Gemini story ============================
def init_models():
    global TEXT_MODELS
    r = requests.get(API, params={"key": KEY(), "pageSize": 200}, timeout=60)
    r.raise_for_status()
    names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    bad = ("lite", "image", "tts", "live", "audio", "exp", "thinking", "robotics", "embedding", "gemma", "omni", "antigravity", "research")
    flash = sorted(n for n in names if "flash" in n and not any(b in n for b in bad))
    pick = [os.getenv("GEMINI_MODEL"), "gemini-flash-latest", "gemini-2.5-flash"] + flash[::-1]
    TEXT_MODELS = [m for i, m in enumerate(pick) if m and m in names and m not in pick[:i]]
    print("Text models:", TEXT_MODELS[:4])


def make_story():
    topics = ["TV ka remote kaun rakhega", "khana jal gaya", "shopping ka bill", "chaabi kho gayi", "mobile ki lat",
              "kal se diet", "saas aa rahi hai", "wifi ka password", "shaadi ki taiyari", "sabzi lana bhool gaye",
              "pati ne ghar saaf karne ki koshish ki", "biwi ne naya haircut karaya"]
    prompt = f"""You write a funny, family-friendly HINDI comedy for a husband-wife animated YouTube Short.
Topic idea: {random.choice(topics)}.
The whole story happens AT HOME (and maybe at the front door outside). Characters physically interact: walk in,
walk towards each other, argue, point, shrug, hold props, react to each other. Settings and props MUST match the dialogue.
10 scenes, each has ONE spoken line in natural Hindi (Devanagari), max 12 words, alternating speakers mostly,
a clear beginning, escalating misunderstanding and a strong punchline in the last scene.
Allowed values:
 setting: living_room | kitchen | bedroom | outside
 emotion / listener_reaction: neutral | happy | angry | surprised | sad | smirk | laugh
 gesture: talk | point | hands_hips | shrug | wave | facepalm | cross | hold | none
 husband_prop / wife_prop: none | remote | phone | pan | bag | keys | rolling_pin | broom
 husband_x / wife_x: far_left | left | center_left | center | center_right | right | far_right   (keep them at least 2 steps apart)
 camera: wide | medium | close
Return ONLY JSON:
{{"title": "Hindi title under 60 chars", "description": "Hindi description",
 "husband_shirt_hex": "#RRGGBB", "wife_dress_hex": "#RRGGBB",
 "scenes": [{{"setting": "...", "speaker": "husband" or "wife", "hindi": "...", "emotion": "...",
   "listener_reaction": "...", "gesture": "...", "husband_prop": "...", "wife_prop": "...",
   "husband_x": "...", "wife_x": "...", "camera": "..."}}]}}"""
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


def hex_rgb(v, default):
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(v or "").strip())
    return tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else default


def clean(story):
    cyc = ["wide", "medium", "close", "medium", "close"]
    out = []
    for i, s in enumerate(story["scenes"][:12]):
        sp = s.get("speaker") if s.get("speaker") in ("husband", "wife") else ("husband" if i % 2 == 0 else "wife")
        pick = lambda k, ok, d: s.get(k) if s.get(k) in ok else d
        hx, wx = pick("husband_x", POS, "left"), pick("wife_x", POS, "right")
        if abs(POS[hx] - POS[wx]) < 150:
            hx, wx = "left", "right"
        out.append({"setting": pick("setting", SETS, "living_room"), "speaker": sp, "hindi": str(s.get("hindi", "")).strip() or "...",
                    "emotion": pick("emotion", EMO, "neutral"), "react": pick("listener_reaction", EMO, "neutral"),
                    "gesture": pick("gesture", GEST, "talk"), "hp": pick("husband_prop", PROPS, "none"),
                    "wp": pick("wife_prop", PROPS, "none"), "hx": POS[hx], "wx": POS[wx],
                    "camera": pick("camera", SHOTS, "wide" if i == 0 else cyc[i % 5])})
    return out


# ============================ backgrounds (drawn once per room) ============================
def _R(d, x0, y0, x1, y1, fill, outline=None, w=0, r=0):
    box = (x0 * S, y0 * S, x1 * S, y1 * S)
    (d.rounded_rectangle(box, r * S, fill=fill, outline=outline, width=w * S) if r else
     d.rectangle(box, fill=fill, outline=outline, width=w * S))


def _E(d, x0, y0, x1, y1, fill, outline=None, w=0):
    d.ellipse((x0 * S, y0 * S, x1 * S, y1 * S), fill=fill, outline=outline, width=w * S)


def _P(d, pts, fill):
    d.polygon([(x * S, y * S) for x, y in pts], fill=fill)


def _L(d, x0, y0, x1, y1, fill, w=2):
    d.line((x0 * S, y0 * S, x1 * S, y1 * S), fill=fill, width=max(1, int(w * S)))


def _G(d, x0, y0, x1, y1, c1, c2):
    n = max(1, int((y1 - y0) / 2))
    for i in range(n):
        t = i / n
        _R(d, x0, y0 + i * 2, x1, y0 + i * 2 + 3, tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2)))


def _floor_wood(d, c1, c2):
    _G(d, 0, HORIZON, W, H, c1, c2)
    for y in range(HORIZON + 40, H, 55):
        _L(d, 0, y, W, y, tuple(int(c * 0.85) for c in c1), 2)
    for y0 in range(HORIZON, H, 110):
        for x in range(((y0 // 110) % 2) * 90, W, 180):
            _L(d, x, y0, x, y0 + 55, tuple(int(c * 0.85) for c in c1), 2)


def bg_living():
    im = Image.new("RGB", (CW, CH)); d = ImageDraw.Draw(im)
    _G(d, 0, 0, W, HORIZON, (246, 222, 186), (228, 196, 156))
    _R(d, 0, HORIZON - 22, W, HORIZON, (140, 100, 70)); _floor_wood(d, (178, 128, 86), (138, 94, 60))
    _G(d, 70, 230, 300, 640, (140, 205, 245), (210, 238, 252)); _E(d, 110, 330, 200, 380, (255, 255, 255)); _E(d, 160, 350, 250, 395, (255, 255, 255))
    _R(d, 70, 230, 300, 640, None, (112, 78, 52), 10); _L(d, 185, 230, 185, 640, (112, 78, 52), 8); _L(d, 70, 435, 300, 435, (112, 78, 52), 8)
    _R(d, 30, 205, 105, 700, (150, 38, 52), r=10); _R(d, 265, 205, 340, 700, (150, 38, 52), r=10)
    _E(d, 320, 130, 400, 210, (250, 245, 235), (90, 60, 40), 8); _L(d, 360, 170, 360, 142, (40, 40, 40), 5); _L(d, 360, 170, 380, 176, (40, 40, 40), 5)
    for (x0, c) in ((440, (230, 180, 90)), (570, (140, 190, 160))):
        _R(d, x0, 250, x0 + 110, 390, (110, 78, 52)); _R(d, x0 + 10, 260, x0 + 100, 380, c)
    _R(d, 20, 735, 250, 900, (115, 80, 55), r=8); _R(d, 45, 640, 225, 745, (25, 28, 35), (60, 60, 65), 6, 8)
    _G(d, 55, 650, 215, 735, (70, 110, 150), (35, 55, 85))
    _R(d, 300, 700, 700, 905, (70, 120, 130), r=30); _R(d, 280, 740, 330, 905, (60, 105, 115), r=18); _R(d, 670, 740, 720, 905, (60, 105, 115), r=18)
    for x0, c in ((330, (235, 190, 90)), (560, (210, 90, 90))):
        _R(d, x0, 690, x0 + 90, 790, c, r=20)
    _E(d, 140, 1130, 580, 1260, (160, 60, 60)); _E(d, 190, 1150, 530, 1240, (190, 90, 80))
    return im


def bg_kitchen():
    im = Image.new("RGB", (CW, CH)); d = ImageDraw.Draw(im)
    _R(d, 0, 0, W, HORIZON, (225, 240, 245))
    for x in range(0, W, 60): _L(d, x, 0, x, HORIZON, (190, 210, 218), 2)
    for y in range(0, HORIZON, 60): _L(d, 0, y, W, y, (190, 210, 218), 2)
    for y in range(HORIZON, H, 70):
        for x in range(0, W, 70):
            c = (235, 225, 205) if ((x // 70 + y // 70) % 2) else (150, 120, 100)
            _R(d, x, y, x + 70, y + 70, c)
    _G(d, 260, 220, 440, 480, (150, 210, 245), (215, 240, 252)); _R(d, 260, 220, 440, 480, None, (120, 85, 60), 10); _L(d, 350, 220, 350, 480, (120, 85, 60), 8)
    _R(d, 20, 100, 230, 300, (170, 115, 70), (110, 75, 45), 5, 6); _R(d, 470, 100, 520, 300, (170, 115, 70), (110, 75, 45), 5, 6)
    _L(d, 125, 100, 125, 300, (110, 75, 45), 4); _R(d, 105, 190, 115, 215, (230, 200, 120)); _R(d, 135, 190, 145, 215, (230, 200, 120))
    _R(d, 0, 760, 520, 905, (160, 110, 70)); _R(d, 0, 735, 520, 770, (90, 90, 100))
    _R(d, 30, 780, 230, 900, (200, 205, 210), (120, 120, 125), 4, 6); _E(d, 60, 700, 120, 740, (40, 40, 45)); _E(d, 140, 700, 200, 740, (40, 40, 45))
    _R(d, 55, 640, 205, 705, (150, 150, 160), (60, 60, 65), 5, 8); _L(d, 40, 640, 220, 640, (60, 60, 65), 6)
    for x in (80, 125, 170): _E(d, x, 805, x + 22, 827, (60, 60, 65))
    _R(d, 520, 330, 710, 905, (235, 238, 245), (150, 155, 165), 5, 14); _L(d, 520, 560, 710, 560, (150, 155, 165), 5)
    _R(d, 540, 400, 552, 500, (140, 145, 155)); _R(d, 540, 600, 552, 720, (140, 145, 155))
    for x, h in ((250, 90), (300, 70), (350, 100)): _L(d, x, 40, x, 40 + h, (90, 90, 95), 4)
    _L(d, 220, 40, 400, 40, (90, 90, 95), 6)
    return im


def bg_bedroom():
    im = Image.new("RGB", (CW, CH)); d = ImageDraw.Draw(im)
    _G(d, 0, 0, W, HORIZON, (205, 190, 225), (175, 160, 205))
    _R(d, 0, HORIZON - 22, W, HORIZON, (110, 90, 120)); _floor_wood(d, (150, 112, 90), (118, 85, 68))
    _G(d, 520, 220, 700, 560, (30, 40, 90), (70, 80, 140)); _E(d, 600, 270, 650, 320, (250, 245, 200)); _R(d, 520, 220, 700, 560, None, (95, 70, 55), 10)
    _L(d, 610, 220, 610, 560, (95, 70, 55), 8)
    _R(d, 10, 300, 170, 900, (150, 105, 75), (100, 70, 50), 5, 8); _L(d, 90, 310, 90, 890, (100, 70, 50), 5)
    _R(d, 70, 560, 80, 600, (230, 200, 120)); _R(d, 100, 560, 110, 600, (230, 200, 120))
    _R(d, 205, 560, 555, 780, (120, 80, 70), r=20); _R(d, 190, 740, 570, 905, (235, 230, 240), r=14)
    _R(d, 190, 790, 570, 905, (200, 90, 110), r=14); _R(d, 190, 790, 570, 815, (225, 120, 135), r=8)
    _E(d, 230, 720, 340, 785, (250, 250, 255)); _E(d, 420, 720, 530, 785, (250, 250, 255))
    _R(d, 585, 780, 650, 905, (150, 105, 75), r=6); _R(d, 605, 700, 635, 780, (240, 200, 90), r=6); _P(d, [(595, 700), (645, 700), (630, 650), (610, 650)], (250, 225, 150))
    _R(d, 235, 380, 525, 520, (110, 78, 52)); _R(d, 247, 392, 513, 508, (240, 215, 160)); _E(d, 330, 420, 440, 490, (220, 120, 120))
    _E(d, 160, 1130, 600, 1260, (120, 90, 150)); _E(d, 210, 1150, 550, 1240, (150, 120, 180))
    return im


def bg_outside():
    im = Image.new("RGB", (CW, CH)); d = ImageDraw.Draw(im)
    _G(d, 0, 0, W, HORIZON, (110, 185, 240), (200, 232, 250)); _E(d, 560, 90, 650, 180, (255, 235, 140))
    _E(d, 80, 130, 230, 190, (255, 255, 255)); _E(d, 150, 110, 300, 180, (255, 255, 255))
    _R(d, 0, 330, 520, 880, (238, 214, 170)); _P(d, [(-20, 340), (260, 190), (540, 340)], (170, 80, 60))
    _R(d, 90, 560, 230, 880, (110, 70, 45), (70, 45, 30), 6, 6); _E(d, 200, 720, 216, 736, (230, 200, 90))
    _R(d, 290, 450, 450, 600, (150, 205, 235), (110, 75, 50), 8); _L(d, 370, 450, 370, 600, (110, 75, 50), 6)
    _R(d, 40, 450, 200, 540, (150, 205, 235), (110, 75, 50), 8)
    _R(d, 0, 840, W, 900, (150, 150, 155)); _R(d, 0, 820, W, 850, (120, 120, 125))
    _R(d, 600, 480, 640, 840, (110, 75, 45)); _E(d, 520, 270, 720, 520, (60, 150, 70)); _E(d, 560, 220, 700, 400, (80, 170, 85))
    _G(d, 0, HORIZON, W, H, (170, 170, 175), (130, 130, 138))
    _R(d, 0, 900, W, 960, (90, 160, 90)); _R(d, 0, 960, W, 972, (195, 195, 200))
    return im


BG_FUN = {"living_room": bg_living, "kitchen": bg_kitchen, "bedroom": bg_bedroom, "outside": bg_outside}
BGS = {}


# ============================ camera + drawing helpers ============================
class Cam:
    def __init__(self, cx, cy, z):
        hw, hh = W / 2 / z, H / 2 / z
        self.z = z
        self.cx, self.cy = min(max(cx, hw), W - hw), min(max(cy, hh), H - hh)
        self.x0, self.y0, self.k = self.cx - hw, self.cy - hh, S * z

    def p(self, x, y):
        return ((x - self.x0) * self.k, (y - self.y0) * self.k)

    def l(self, v):
        return v * self.k


def grab_bg(setting, cam):
    if setting not in BGS:
        BGS[setting] = BG_FUN[setting]()
    bg = BGS[setting]
    if cam.z <= 1.001:
        return bg.copy()
    box = (cam.x0 * S, cam.y0 * S, (cam.x0 + W / cam.z) * S, (cam.y0 + H / cam.z) * S)
    return bg.resize((CW, CH), Image.BILINEAR, box=box)


def limb(d, cam, pts, w, col):
    P = [cam.p(*q) for q in pts]
    lw = max(1, int(cam.l(w)))
    d.line(P, fill=col, width=lw, joint="curve")
    for x, y in (P[0], P[-1]):
        d.ellipse((x - lw / 2, y - lw / 2, x + lw / 2, y + lw / 2), fill=col)


def circ(d, cam, x, y, r, fill=None, outline=None, w=0):
    cx, cy = cam.p(x, y); rr = cam.l(r)
    d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=fill, outline=outline, width=max(0, int(cam.l(w))))


def ell(d, cam, x0, y0, x1, y1, fill=None, outline=None, w=0):
    a, b = cam.p(x0, y0), cam.p(x1, y1)
    d.ellipse((a[0], a[1], b[0], b[1]), fill=fill, outline=outline, width=max(0, int(cam.l(w))))


def poly(d, cam, pts, fill):
    d.polygon([cam.p(*q) for q in pts], fill=fill)


def ik(sx, sy, tx, ty, l1, l2, pick):
    dx, dy = tx - sx, ty - sy
    dist = min(max(math.hypot(dx, dy), abs(l1 - l2) + 1), l1 + l2 - 0.5)
    a = math.atan2(dy, dx)
    b = math.acos(max(-1, min(1, (l1 * l1 + dist * dist - l2 * l2) / (2 * l1 * dist))))
    c = []
    for s in (1, -1):
        c.append((sx + l1 * math.cos(a + s * b), sy + l1 * math.sin(a + s * b)))
    e = max(c, key=pick)
    return e, (sx + dist * math.cos(a), sy + dist * math.sin(a))


# ============================ characters ============================
DARK, SKIN = (25, 25, 28), (255, 255, 255)


def hand_targets(gest, f, t, e, walkamt, phase, has_prop):
    """hand offsets from each shoulder, in the character's facing frame (+x = towards the other person)."""
    amp = 0.45 + 0.55 * e
    idle = (8, 122)
    front, back, fp, bp = idle, (-8, 122), "down", "down"
    if gest == "talk":
        front = (55 + 28 * amp * math.sin(t * 4.1), 45 + 38 * amp * math.sin(t * 6.3 + 1)); back = (-30 + 14 * amp * math.sin(t * 3.1), 80 + 30 * amp * math.sin(t * 4.7))
    elif gest == "point":
        front = (138, -8 + 10 * math.sin(t * 9)); back = (-48, 95); bp = "out"
    elif gest == "hands_hips":
        front, back, fp, bp = (62, 98), (-62, 98), "out", "out"
    elif gest == "shrug":
        k = 0.5 + 0.5 * math.sin(t * 5)
        front, back, fp, bp = (78, 15 + 12 * k), (-78, 15 + 12 * k), "out", "out"
    elif gest == "wave":
        front = (52 + 36 * math.sin(t * 9), -92); back = (-12, 122)
    elif gest == "facepalm":
        front = (24, -112 + 5 * math.sin(t * 6)); back = (-40, 80)
    elif gest == "cross":
        front, back = (-42, 52), (42, 52)
    elif gest == "hold":
        front = (92, 28 + 10 * math.sin(t * 4)); back = (-20, 100)
    if has_prop and gest not in ("point", "wave", "facepalm"):
        front, fp = (88, 30 + 14 * amp * math.sin(t * 5)), "down"
    sw = math.sin(phase) * 48
    front = (lerp(front[0], sw, walkamt) if not has_prop else lerp(front[0], 70, walkamt), lerp(front[1], 118, walkamt))
    back = (lerp(back[0], -sw, walkamt), lerp(back[1], 118, walkamt))
    return front, back, fp, bp


def draw_prop(d, cam, item, hand, elbow, col_shirt):
    ux, uy = hand[0] - elbow[0], hand[1] - elbow[1]
    n = math.hypot(ux, uy) or 1
    ux, uy = ux / n, uy / n
    nx, ny = -uy, ux
    hx, hy = hand

    def box(a0, a1, b0, b1):
        return [(hx + ux * a + nx * b, hy + uy * a + ny * b) for a, b in ((a0, b0), (a1, b0), (a1, b1), (a0, b1))]
    if item == "remote":
        poly(d, cam, box(-12, 62, -10, 10), (35, 35, 40)); circ(d, cam, hx + ux * 38, hy + uy * 38, 5, (230, 50, 50))
        circ(d, cam, hx + ux * 20, hy + uy * 20, 4, (120, 200, 120))
    elif item == "phone":
        poly(d, cam, box(-8, 52, -17, 17), (25, 25, 30)); poly(d, cam, box(-2, 46, -13, 13), (130, 205, 255))
    elif item == "pan":
        limb(d, cam, [(hx, hy), (hx + ux * 55, hy + uy * 55)], 10, (50, 50, 55))
        circ(d, cam, hx + ux * 92, hy + uy * 92, 40, (45, 45, 50)); circ(d, cam, hx + ux * 92, hy + uy * 92, 30, (85, 85, 92))
    elif item == "bag":
        poly(d, cam, [(hx - 30, hy + 14), (hx + 30, hy + 14), (hx + 38, hy + 110), (hx - 38, hy + 110)], (200, 130, 50))
        limb(d, cam, [(hx - 16, hy + 14), (hx, hy - 6), (hx + 16, hy + 14)], 6, (120, 75, 30))
    elif item == "keys":
        circ(d, cam, hx + ux * 14, hy + uy * 14, 14, None, (230, 195, 60), 5)
        for a in (-0.5, 0, 0.5):
            limb(d, cam, [(hx + ux * 26, hy + uy * 26), (hx + ux * 26 + math.cos(a) * 34, hy + uy * 26 + 30 * math.sin(a) + 12)], 6, (225, 190, 70))
    elif item == "rolling_pin":
        limb(d, cam, [(hx - nx * 50, hy - ny * 50), (hx + nx * 50, hy + ny * 50)], 18, (215, 170, 105))
        limb(d, cam, [(hx - nx * 66, hy - ny * 66), (hx + nx * 66, hy + ny * 66)], 8, (150, 100, 55))
    elif item == "broom":
        limb(d, cam, [(hx - 8, hy - 150), (hx + 8, hy + 135)], 8, (140, 95, 55))
        poly(d, cam, [(hx - 2, hy + 120), (hx + 22, hy + 120), (hx + 40, hy + 205), (hx - 22, hy + 205)], (225, 190, 80))


def draw_face(d, cam, hx, hy, st):
    who, emo, mouth, look, t = st["who"], st["emo"], st["mouth"], st["look"], st["t"]
    blink = (t + st["seed"]) % 3.6 < 0.13 or emo == "laugh"
    for sx in (-1, 1):
        ex, ey = hx + sx * 22 + look * 10, hy - 8
        if blink:
            limb(d, cam, [(ex - 12, ey + 3), (ex, ey - 4 if emo == "laugh" else ey + 5), (ex + 12, ey + 3)], 5, DARK)
        else:
            ry = 15 if emo != "surprised" else 19
            if emo in ("angry", "smirk"): ry = 12
            ell(d, cam, ex - 12, ey - ry, ex + 12, ey + ry, (255, 255, 255), DARK, 3.5)
            circ(d, cam, ex + look * 5, ey + (3 if emo == "sad" else 0), 6.5 if emo != "surprised" else 4.5, DARK)
        inner = 1 if sx > 0 else -1
        raise_ = {"surprised": 15, "happy": 4, "sad": 0, "angry": -4, "smirk": 0, "laugh": 6, "neutral": 0}[emo] + 6 * st["env"]
        by = ey - 24 - raise_
        a, b = {"angry": (9, -3), "sad": (-11, 3), "surprised": (-2, -2), "smirk": (2, -3) if sx > 0 else (0, 4)}.get(emo, (0, 0))
        limb(d, cam, [(ex - sx * 15, by + b), (ex + sx * 13, by + a)], 6, DARK)
    mx, my = hx + look * 10, hy + (34 if who == "husband" else 30)
    if who == "husband":
        for sx in (-1, 1):
            limb(d, cam, [(mx, my - 8), (mx + sx * 22, my - 3), (mx + sx * 30, my + 6)], 7, DARK)
    if mouth > 0.12 or emo == "laugh":
        o = max(mouth, 0.55 + 0.4 * math.sin(t * 22)) if emo == "laugh" else mouth
        wd = 17 - 5 * o + 3 * math.sin(t * 17) * o
        ell(d, cam, mx - wd, my - 3, mx + wd, my + 4 + 30 * o, (150, 30, 40), DARK, 4)
        if o > 0.4:
            ell(d, cam, mx - wd * 0.6, my - 1, mx + wd * 0.6, my + 7, (255, 255, 255))
    else:
        if emo in ("happy", "smirk"):
            d.arc(cam.p(mx - 22, my - 14) + cam.p(mx + 22, my + 16), 20, 160, fill=DARK, width=max(1, int(cam.l(5))))
        elif emo in ("sad", "angry"):
            d.arc(cam.p(mx - 18, my + 2) + cam.p(mx + 18, my + 28), 200, 340, fill=DARK, width=max(1, int(cam.l(5))))
        elif emo == "surprised":
            ell(d, cam, mx - 9, my - 2, mx + 9, my + 20, (150, 30, 40), DARK, 4)
        else:
            limb(d, cam, [(mx - 14, my + 8), (mx + 14, my + 8)], 5, DARK)


def draw_char(d, cam, st, shirt, other_x):
    x, f, t, who = st["x"], st["f"], st["t"], st["who"]
    w, phase, e = st["walk"], st["phase"], st["env"]
    bob = abs(math.sin(phase)) * 9 * w + (math.sin(t * 2.2 + st["seed"]) * 2.5 + e * 4 * math.sin(t * 9)) * (1 - w)
    if st["emo"] == "laugh": bob += 4 * math.sin(t * 20)
    hip = (x, FLOOR - 176 - bob)
    neck = (x, hip[1] - 148)
    head = (x + f * 3, neck[1] - 74)
    pant = (45, 60, 100) if who == "husband" else DARK
    shoe = (30, 30, 34)
    # legs
    feet = []
    for i, s in enumerate((1, -1)):
        idle = (x + s * 26, FLOOR)
        step = x + s * 52 * math.sin(phase), FLOOR - max(0.0, s * math.cos(phase)) * 24
        feet.append((lerp(idle[0], step[0], w), lerp(idle[1], step[1], w)))
    for fx, fy in feet:
        k, ft = ik(hip[0] + (fx - x) * 0.2, hip[1], fx, fy, 96, 96, lambda c: c[0] * f)
        limb(d, cam, [(hip[0] + (fx - x) * 0.2, hip[1]), k, ft], 14 if who == "husband" else 10, pant)
        ell(d, cam, ft[0] - 16 + f * 6, ft[1] - 6, ft[0] + 18 + f * 6, ft[1] + 9, shoe)
    # torso
    if who == "husband":
        poly(d, cam, [(x - 36, neck[1] + 12), (x + 36, neck[1] + 12), (x + 31, hip[1] + 12), (x - 31, hip[1] + 12)], shirt)
        limb(d, cam, [(x - 31, hip[1] + 12), (x + 31, hip[1] + 12)], 10, (60, 45, 35))
    else:
        poly(d, cam, [(x - 30, neck[1] + 12), (x + 30, neck[1] + 12), (x + 26, hip[1] - 20), (x + 70, hip[1] + 98), (x - 70, hip[1] + 98), (x - 26, hip[1] - 20)], shirt)
        limb(d, cam, [(x - 28, hip[1] - 6), (x + 28, hip[1] - 6)], 8, tuple(int(c * 0.7) for c in shirt))
        poly(d, cam, [(x - 36, neck[1] + 10), (x - 10, neck[1] + 10), (x + 40, hip[1] + 95), (x + 18, hip[1] + 95)], tuple(min(255, int(c * 1.25)) for c in shirt))
    limb(d, cam, [(x, head[1] + 55), (x, neck[1] + 14)], 9, DARK)
    # arms
    ft, bk, fpick, bpick = hand_targets(st["gest"], f, t, e, w, phase, st["prop"] != "none")
    for kind, (ox, oy), pick in (("back", bk, bpick), ("front", ft, fpick)):
        sx = x + (f if kind == "front" else -f) * 30
        sy = neck[1] + 24
        tx, ty = sx + ox * f, sy + oy
        if pick == "out":
            key = lambda c, sx=sx: (c[0] - x) * (1 if sx >= x else -1)
        else:
            key = lambda c: c[1]
        el, ha = ik(sx, sy, tx, ty, 68, 68, key)
        limb(d, cam, [(sx, sy), el, ha], 12, shirt if who == "husband" else DARK)
        limb(d, cam, [(sx, sy), el], 12, shirt)
        circ(d, cam, ha[0], ha[1], 10, (255, 255, 255), DARK, 3.5)
        if kind == "front" and st["prop"] != "none":
            draw_prop(d, cam, st["prop"], ha, el, shirt)
    # head + hair
    if who == "wife":
        ell(d, cam, head[0] - 70, head[1] - 68, head[0] + 70, head[1] + 40, (35, 22, 20))
        for sx in (-1, 1):
            limb(d, cam, [(head[0] + sx * 60, head[1]), (head[0] + sx * 66, head[1] + 105)], 24, (35, 22, 20))
        circ(d, cam, head[0] - f * 4, head[1] - 76, 26, (35, 22, 20))
    circ(d, cam, head[0], head[1], 63, SKIN, DARK, 8)
    d.chord(cam.p(head[0] - 62, head[1] - 62) + cam.p(head[0] + 62, head[1] + 62), 218, 322, fill=(35, 22, 20) if who == "wife" else (20, 20, 22))
    if who == "wife":
        circ(d, cam, head[0] + st["look"] * 10, head[1] - 38, 5, (210, 40, 60))
        for sx in (-1, 1): circ(d, cam, head[0] + sx * 62, head[1] + 18, 6, (235, 195, 70))
    draw_face(d, cam, head[0], head[1], st)


# ============================ voice, lip-sync, subtitles ============================
async def tts(scenes):
    import edge_tts
    for i, s in enumerate(scenes):
        await edge_tts.Communicate(s["hindi"], VOICES[s["speaker"]], rate="+6%").save(str(AUD / f"{i}.mp3"))


def duration(f):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(f)]))


def envelope(wav_path, n):
    """mouth-opening value (0..1) for each video frame, taken from the real voice loudness."""
    with wave.open(str(wav_path)) as w:
        sr, data = w.getframerate(), array("h", w.readframes(w.getnframes()))
    per = max(1, int(sr / FPS))
    rms = []
    for k in range(n):
        seg = data[k * per:(k + 1) * per]
        rms.append(math.sqrt(sum(v * v for v in seg) / len(seg)) if seg else 0.0)
    ref = sorted(rms)[int(len(rms) * 0.9)] or 1.0
    env, prev = [], 0.0
    for r in rms:
        v = min(1.0, (r / ref) ** 0.8) if r > 0.07 * ref else 0.0
        prev = lerp(prev, v, 0.65)
        env.append(prev)
    return env


def ass_time(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def write_subs(scenes, starts, ends, path):
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 720\nPlayResY: 1280\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            "Style: husband,Noto Sans Devanagari,56,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,1,8,40,40,150,1\n"
            "Style: wife,Noto Sans Devanagari,56,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,6,1,8,40,40,150,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    ev = ""
    for s, a, b in zip(scenes, starts, ends):
        txt = "\\N".join(textwrap.wrap(s["hindi"], 20))
        ev += f"Dialogue: 0,{ass_time(a)},{ass_time(b)},{s['speaker']},,0,0,0,,{txt}\n"
    Path(path).write_text(head + ev, encoding="utf-8")


def ensure_fonts():
    try:
        if "Devanagari" in subprocess.run(["fc-list"], capture_output=True, text=True).stdout:
            return
    except Exception:
        pass
    subprocess.run("sudo apt-get install -y fonts-noto-core && sudo fc-cache -f", shell=True)


# ============================ animation of one scene ============================
SHOT_Z = {"wide": 1.12, "medium": 1.5, "close": 2.3}


def new_char(who, x):
    return {"who": who, "x": x, "phase": 0.0, "seed": 0.0 if who == "husband" else 1.7, "px": x}


def render_scene(i, sc, n, env, chars, cam_prev, story_cols, g0):
    """yield one RGB frame (bytes) per video frame; chars/cam_prev carry the state to the next scene."""
    hus, wif = chars["husband"], chars["wife"]
    start = {"husband": hus["x"], "wife": wif["x"]}
    if i == 0:                                         # husband walks in from outside the screen
        start["husband"] = -150 if sc["hx"] < W / 2 else W + 150
    target = {"husband": sc["hx"], "wife": sc["wx"]}
    dur = n / FPS
    md = min(1.9 if i == 0 else 1.3, dur * 0.7)
    spk, lis = sc["speaker"], ("wife" if sc["speaker"] == "husband" else "husband")
    shot = sc["camera"]
    for k in range(n):
        t = k / FPS
        pr = smooth(t / md) if md > 0 else 1
        for who, c in chars.items():
            nx = lerp(start[who], target[who], pr)
            c["phase"] += abs(nx - c["x"]) * 0.045
            vel = abs(nx - c["x"]) * FPS
            c["walk"] = min(1.0, vel / 55)
            c["x"] = nx
            c["f"] = 1 if chars["wife" if who == "husband" else "husband"]["x"] > c["x"] else -1
            c["t"] = g0 + t
            c["look"] = c["f"] * 0.7
            c["env"] = env[k] if who == spk else 0.0
            c["mouth"] = env[k] if who == spk else 0.0
            c["emo"] = sc["emotion"] if who == spk else sc["react"]
            c["gest"] = sc["gesture"] if who == spk else ("shrug" if sc["react"] == "surprised" else "hands_hips" if sc["react"] == "angry" else "cross" if sc["react"] == "laugh" else "none")
            c["prop"] = sc["hp"] if who == "husband" else sc["wp"]
        z0 = SHOT_Z[shot] * (1 + 0.08 * t / max(dur, 0.1))
        sx, lx = chars[spk]["x"], chars[lis]["x"]
        tx = sx if shot == "close" else lerp(sx, lx, 0.35 if shot == "medium" else 0.5)
        ty = {"wide": 700, "medium": 700, "close": 610}[shot]
        a = smooth(t / 0.6)
        cam = Cam(lerp(cam_prev[0], tx, a), lerp(cam_prev[1], ty, a), lerp(cam_prev[2], z0, a))
        canvas = grab_bg(sc["setting"], cam)
        d = ImageDraw.Draw(canvas, "RGBA")
        for c in chars.values():
            sxp, syp = cam.p(c["x"], FLOOR + 6)
            rr = cam.l(70)
            d.ellipse((sxp - rr, syp - rr * 0.18, sxp + rr, syp + rr * 0.18), fill=(0, 0, 0, 70))
        order = sorted(chars.values(), key=lambda c: (c["who"] == spk, c["x"]))
        for c in order:
            draw_char(d, cam, c, story_cols[c["who"]], 0)
        cam_prev[:] = [cam.cx, cam.cy, cam.z]
        yield canvas.reduce(S).tobytes()


# ============================ YouTube upload ============================
def upload(story, path):
    ids = [os.getenv(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")]
    if not all(ids):
        print("YouTube secrets missing - skipping upload (video is saved as an artifact).")
        return
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    creds = Credentials(None, refresh_token=ids[2], token_uri="https://oauth2.googleapis.com/token",
                        client_id=ids[0], client_secret=ids[1], scopes=["https://www.googleapis.com/auth/youtube.upload"])
    yt = build("youtube", "v3", credentials=creds)
    body = {"snippet": {"title": story.get("title", "Pati Patni Comedy")[:88] + " #Shorts",
                        "description": story.get("description", "") + "\n#Shorts #hindicomedy #husbandwife #funny",
                        "categoryId": "23"},
            "status": {"privacyStatus": os.getenv("PRIVACY", "private"), "selfDeclaredMadeForKids": False}}
    res = yt.videos().insert(part="snippet,status", body=body, media_body=MediaFileUpload(str(path), resumable=True)).execute()
    print("Uploaded:", res["id"])


# ============================ main ============================
def main():
    shutil.rmtree(OUT, ignore_errors=True)
    AUD.mkdir(parents=True)
    init_models(); ensure_fonts()
    story = make_story()
    scenes = clean(story)
    cols = {"husband": hex_rgb(story.get("husband_shirt_hex"), (60, 120, 220)), "wife": hex_rgb(story.get("wife_dress_hex"), (220, 70, 120))}
    print("Story:", story.get("title"), "| scenes:", len(scenes))
    asyncio.run(tts(scenes))

    durs, wavs = [], []
    for i in range(len(scenes)):
        wav = AUD / f"{i}.wav"
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(AUD / f"{i}.mp3"), "-ar", "44100", "-ac", "1",
             "-af", "apad=pad_dur=0.5", str(wav)])
        durs.append(duration(wav)); wavs.append(wav)
    (AUD / "list.txt").write_text("".join(f"file '{w.resolve()}'\n" for w in wavs))
    run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(AUD / "list.txt"), "-c", "copy", str(OUT / "audio.wav")])
    starts, ends, t = [], [], 0.0
    for dd in durs:
        starts.append(t); ends.append(t + dd - 0.15); t += dd
    write_subs(scenes, starts, ends, OUT / "subs.ass")

    final = OUT / "final.mp4"
    proc = subprocess.Popen(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", str(OUT / "audio.wav"), "-vf", f"vignette=angle=PI/5,subtitles={OUT / 'subs.ass'}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(final)],
        stdin=subprocess.PIPE)
    chars = {"husband": new_char("husband", scenes[0]["hx"]), "wife": new_char("wife", scenes[0]["wx"])}
    cam_prev, done, used, g0 = [360, 640, 1.0], 0.0, 0, 0.0
    for i, sc in enumerate(scenes):
        done += durs[i]
        n = round(done * FPS) - used
        used += n
        env = envelope(wavs[i], n)
        for fr in render_scene(i, sc, n, env, chars, cam_prev, cols, g0):
            proc.stdin.write(fr)
        g0 += n / FPS
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed while building the video")
    shutil.rmtree(AUD)
    print("Video ready:", final, f"({used / FPS:.1f}s)")
    upload(story, final)


if __name__ == "__main__":
    main()
