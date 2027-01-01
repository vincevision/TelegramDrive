#!/usr/bin/env python3
"""Assemble the Disney-style 'two-piece inspo' animated pitch video."""
import math
import os
import subprocess
import wave
from PIL import Image, ImageDraw, ImageFont
import numpy as np
import imageio_ffmpeg

ROOT = os.path.dirname(os.path.abspath(__file__))
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
W, H, FPS = 720, 1280, 24
TRANS = 0.35

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"

SCENES = [
    (1, "SELLER", "Okay bestie, hear me out —\nthis two-piece is made for you.", 5.80),
    (2, "SELLER", "Look at the fit, look at the colors —\nstraight out of a dream.", 6.60),
    (3, "BUYER", "Hmm, I don't know…\nisn't it a little much?", 4.80),
    (4, "SELLER", "A little much? Baby, it's a whole vibe!\nTrust me.", 5.20),
    (5, "BUYER", "Wait… okay, the top is kinda cute,\nI'll admit it.", 5.50),
    (6, "SELLER", "Kinda cute? It's a showstopper!\nJust try it on!", 5.20),
    (7, "BUYER", "Fine… but only if you\nhelp me style it.", 4.30),
    (8, "BUYER", "Oh wow… okay, you were right.\nI'm obsessed!", 5.70),
    (9, "SELLER", "Sold! That's what I'm\ntalking about!", 3.80),
]

TOTAL = sum(s[3] for s in SCENES) - (len(SCENES) - 1) * TRANS


def rounded_pill(w, h, radius, fill):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill)
    return im


def make_captions():
    """Render dialogue caption cards and the opening title."""
    font_line = ImageFont.truetype(FONT_BOLD, 30)
    font_tag = ImageFont.truetype(FONT_BOLD, 19)
    for idx, speaker, text, dur in SCENES:
        lines = text.split("\n")
        pad_x, pad_y = 34, 20
        line_h = 42
        widths = [ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), ln, font=font_line)[2]
                  for ln in lines]
        tag_w = ImageDraw.Draw(Image.new("RGB", (1, 1))).textbbox((0, 0), speaker, font=font_tag)[2]
        box_w = min(W - 60, max(max(widths), tag_w) + 2 * pad_x)
        box_h = tag_w * 0 + 34 + len(lines) * line_h + pad_y
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        pill = rounded_pill(box_w, box_h, 26, (38, 24, 20, 205))
        pill_border = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
        bd = ImageDraw.Draw(pill_border)
        bd.rounded_rectangle((0, 0, box_w - 1, box_h - 1), radius=26,
                             outline=(255, 214, 140, 190), width=2)
        pill.alpha_composite(pill_border)
        x0 = (W - box_w) // 2
        y0 = H - 240 - box_h
        im.alpha_composite(pill, (x0, y0))
        d = ImageDraw.Draw(im)
        # speaker tag
        tag_color = (255, 205, 120, 255) if speaker == "SELLER" else (255, 178, 205, 255)
        d.text((x0 + (box_w - tag_w) // 2, y0 + 9), speaker,
               font=font_tag, fill=tag_color)
        # dialogue lines with soft shadow
        for i, ln in enumerate(lines):
            tw = d.textbbox((0, 0), ln, font=font_line)[2]
            tx = x0 + (box_w - tw) // 2
            ty = y0 + 38 + i * line_h
            d.text((tx + 2, ty + 2), ln, font=font_line, fill=(20, 10, 8, 220))
            d.text((tx, ty), ln, font=font_line, fill=(255, 248, 232, 255))
        im.save(os.path.join(ROOT, f"cap{idx:02d}.png"))

    # opening title
    title = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    td = ImageDraw.Draw(title)
    font_title = ImageFont.truetype(FONT_SERIF, 40)
    font_sub = ImageFont.truetype(FONT_BOLD, 20)
    t1 = "The Two-Piece Inspo"
    t2 = "a boutique pitch"
    tw1 = td.textbbox((0, 0), t1, font=font_title)[2]
    tw2 = td.textbbox((0, 0), t2, font=font_sub)[2]
    for y in (118, 122):
        pass
    td.rounded_rectangle((60, 92, W - 60, 214), radius=28, fill=(38, 24, 20, 175),
                         outline=(255, 214, 140, 180), width=2)
    td.text(((W - tw1) // 2 + 2, 120 + 2), t1, font=font_title, fill=(20, 10, 8, 190))
    td.text(((W - tw1) // 2, 120), t1, font=font_title, fill=(255, 228, 168, 255))
    td.text(((W - tw2) // 2, 174), t2, font=font_sub, fill=(255, 245, 225, 235))
    title.save(os.path.join(ROOT, "title.png"))


def make_sparkles():
    """Two drifting star/bokeh fields for a magical shimmer."""
    rng = np.random.default_rng(7)
    for layer, count in ((1, 22), (2, 14)):
        im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for _ in range(count):
            x = int(rng.integers(20, W - 20))
            y = int(rng.integers(20, H - 20))
            r = int(rng.integers(3, 9))
            a = int(rng.integers(110, 220))
            col = (255, 232, 170, a)
            # 4-point star
            d.polygon([(x, y - r * 2), (x + r // 2, y - r // 2),
                       (x + r * 2, y), (x + r // 2, y + r // 2),
                       (x, y + r * 2), (x - r // 2, y + r // 2),
                       (x - r * 2, y), (x - r // 2, y - r // 2)], fill=col)
            d.ellipse((x - r // 2, y - r // 2, x + r // 2, y + r // 2),
                      fill=(255, 255, 235, min(255, a + 30)))
        im.save(os.path.join(ROOT, f"sparkle{layer}.png"))


def make_music():
    """Soft whimsical harp/marimba + pad + chimes, Disney boutique mood."""
    sr = 44100
    n = int((TOTAL + 1.0) * sr)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    def note_freq(midi):
        return 440.0 * 2 ** ((midi - 69) / 12.0)

    def add_pluck(start, midi, amp=0.14, dur=0.95, pan=0.0):
        s = int(start * sr)
        ln = int(dur * sr)
        if s >= n:
            return
        ln = min(ln, n - s)
        t = np.arange(ln) / sr
        f = note_freq(midi)
        env = (1 - np.exp(-t / 0.008)) * np.exp(-t / 0.28)
        sig = (np.sin(2 * np.pi * f * t)
               + 0.32 * np.sin(2 * np.pi * 2 * f * t) * np.exp(-t / 0.14)
               + 0.12 * np.sin(2 * np.pi * 3 * f * t) * np.exp(-t / 0.09))
        sig *= amp * env
        left[s:s + ln] += sig * math.sqrt((1 - pan) / 2)
        right[s:s + ln] += sig * math.sqrt((1 + pan) / 2)

    def add_pad(start, midis, dur, amp=0.028):
        s = int(start * sr)
        ln = min(int(dur * sr), n - s)
        if ln <= 0:
            return
        t = np.arange(ln) / sr
        env = np.minimum(1, t / 0.45) * np.minimum(1, (dur - t) / 0.55)
        env = np.clip(env, 0, 1)
        sig = np.zeros(ln)
        for m in midis:
            f = note_freq(m)
            sig += np.sin(2 * np.pi * f * t) + 0.12 * np.sin(2 * np.pi * 2 * f * t)
        sig *= amp * env / len(midis)
        left[s:s + ln] += sig
        right[s:s + ln] += sig

    # C - G - Am - F, one chord per 2.6s
    chords = [
        [48, 55, 60, 64, 67, 72],
        [43, 50, 55, 59, 62, 67],
        [45, 52, 57, 60, 64, 69],
        [41, 48, 53, 57, 60, 65],
    ]
    bar = 2.6
    step = bar / 8
    k = 0
    while k * bar < TOTAL + 1:
        ch = chords[k % len(chords)]
        t0 = k * bar
        add_pad(t0, ch[:4], bar + 0.3)
        pattern = [2, 3, 4, 5, 4, 3, 2, 1]
        for j, p in enumerate(pattern):
            add_pluck(t0 + j * step, ch[p] + 12 if j % 4 == 3 else ch[p],
                      amp=0.105 if j % 2 == 0 else 0.075,
                      pan=-0.25 if j % 2 == 0 else 0.25)
        k += 1

    # magical chimes on the outfit reveal and makeover
    for chime_t in (6.3, 39.5, TOTAL - 1.4):
        for i, m in enumerate([84, 88, 91, 96]):
            add_pluck(chime_t + i * 0.11, m, amp=0.09, dur=1.4,
                      pan=-0.3 + 0.2 * i)

    # gentle master fade in/out
    fade_in = np.minimum(1, np.arange(n) / (0.8 * sr))
    fade_out = np.minimum(1, (n - np.arange(n)) / (1.4 * sr))
    env = np.minimum(fade_in, fade_out)
    left *= env
    right *= env
    stereo = np.stack([left, right], axis=1)
    stereo = np.tanh(stereo * 1.1)
    pcm = (stereo * 32767).astype(np.int16)
    path = os.path.join(ROOT, "music.wav")
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return path


def scene_start(i):
    return sum(s[3] for s in SCENES[:i]) - i * TRANS


def run(cmd):
    print("RUN:", " ".join(cmd[:12]), "...")
    subprocess.run(cmd, check=True)


def main():
    make_captions()
    make_sparkles()
    music = make_music()

    # 1) Ken Burns per-scene clips
    inputs = []
    for idx, _, _, dur in SCENES:
        src = os.path.join(ROOT, f"scene{idx:02d}.png")
        out = os.path.join(ROOT, f"clip{idx:02d}.mp4")
        frames = int(round(dur * FPS))
        direction = 1 if idx % 2 else -1
        z = f"1+0.00045*on"
        x = f"(iw-iw/zoom)/2+({direction})*8*sin(on/40)"
        y = f"(ih-ih/zoom)/2+({direction})*6*cos(on/45)"
        vf = (f"scale=900:1610,zoompan=z='{z}':x='{x}':y='{y}':"
              f"d=1:s={W}x{H}:fps={FPS},format=yuv420p")
        run([FFMPEG, "-y", "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.3f}",
             "-i", src, "-vf", vf, "-an", "-c:v", "libx264", "-preset", "fast",
             "-crf", "18", "-pix_fmt", "yuv420p", out])
        inputs.append(out)

    # 2) Concatenate with crossfades
    cmd = [FFMPEG, "-y"]
    for p in inputs:
        cmd += ["-i", p]
    filter_parts = []
    prev = "[0:v]"
    for i in range(1, len(SCENES)):
        off = sum(s[3] for s in SCENES[:i]) - i * TRANS
        label = f"[v{i}]" if i == len(SCENES) - 1 else f"[vx{i}]"
        filter_parts.append(f"{prev}[{i}:v]xfade=transition=fade:duration={TRANS}:offset={off:.3f}{label}")
        prev = label
    if prev == "[0:v]":
        prev = "[0:v]null[base]"
        filter_parts.append(prev)
        prev = "[base]"
    cmd += ["-filter_complex", ";".join(filter_parts), "-map", prev,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-pix_fmt", "yuv420p", os.path.join(ROOT, "base_video.mp4")]
    run(cmd)

    # 3) Overlay sparkles, title, captions
    cmd = [FFMPEG, "-y", "-i", os.path.join(ROOT, "base_video.mp4")]
    for layer in (1, 2):
        cmd += ["-loop", "1", "-i", os.path.join(ROOT, f"sparkle{layer}.png")]
    cmd += ["-loop", "1", "-i", os.path.join(ROOT, "title.png")]
    for idx, _, _, _ in SCENES:
        cmd += ["-loop", "1", "-i", os.path.join(ROOT, f"cap{idx:02d}.png")]

    # input indices: 0 base, 1 sparkle1, 2 sparkle2, 3 title, 4..12 captions
    fc = []
    fc.append("[1:v]format=rgba,colorchannelmixer=aa=0.42,"
              "crop=720:1280:0:0[sp1]")
    fc.append("[2:v]format=rgba,colorchannelmixer=aa=0.30,"
              "crop=720:1280:0:0[sp2]")
    fc.append("[0:v][sp1]overlay=x='10*sin(t/2.5)':y='14*cos(t/3.1)':format=auto[v1]")
    fc.append("[v1][sp2]overlay=x='-12*cos(t/3.4)':y='-10*sin(t/2.2)':format=auto[v2]")
    fc.append("[3:v]format=rgba,fade=t=in:st=0.2:d=0.3:alpha=1,"
              "fade=t=out:st=2.4:d=0.6:alpha=1[ttl]")
    fc.append("[v2][ttl]overlay=0:0:format=auto:enable='between(t,0,3.1)'[v3]")
    prev = "[v3]"
    for i, (idx, _, _, dur) in enumerate(SCENES):
        st = scene_start(i) + 0.20
        en = scene_start(i) + dur - TRANS - 0.15
        if en <= st:
            en = st + 0.5
        inp = 4 + i
        fc.append(f"[{inp}:v]format=rgba,setpts=PTS+{st:.3f}/TB,"
                  f"fade=t=in:st={st:.3f}:d=0.18:alpha=1,"
                  f"fade=t=out:st={en-0.18:.3f}:d=0.18:alpha=1[c{i}]")
        fc.append(f"{prev}[c{i}]overlay=0:0:format=auto:enable='between(t,{st:.3f},{en:.3f})'[vc{i}]")
        prev = f"[vc{i}]"
    fc.append(f"{prev}format=yuv420p[outv]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[outv]",
            "-t", f"{TOTAL:.3f}", "-c:v", "libx264", "-preset", "fast",
            "-crf", "18", "-pix_fmt", "yuv420p", os.path.join(ROOT, "visual_final.mp4")]
    run(cmd)

    # 4) Dialogue + music audio mix
    acmd = [FFMPEG, "-y", "-i", os.path.join(ROOT, "visual_final.mp4"),
            "-i", music]
    for i in range(len(SCENES)):
        acmd += ["-i", os.path.join(ROOT, f"line{i+1:02d}.mp3")]
    afc = ["[1:a]volume=0.30[mus]"]
    mix_inputs = ["[mus]"]
    for i, (idx, _, _, dur) in enumerate(SCENES):
        delay_ms = int(round((scene_start(i) + 0.30) * 1000))
        inp = 2 + i
        afc.append(f"[{inp}:a]adelay={delay_ms}|{delay_ms},volume=1.25[d{i}]")
        mix_inputs.append(f"[d{i}]")
    afc.append("".join(mix_inputs) + f"amix=inputs={len(mix_inputs)}:duration=first:normalize=0,"
               "alimiter=limit=0.95,afade=t=out:st=%.3f:d=0.6[aout]" % (TOTAL - 0.6))
    acmd += ["-filter_complex", ";".join(afc), "-map", "0:v", "-map", "[aout]",
             "-t", f"{TOTAL:.3f}", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-movflags", "+faststart", os.path.join(ROOT, "two_piece_inspo.mp4")]
    run(acmd)
    print("DONE:", os.path.join(ROOT, "two_piece_inspo.mp4"), "duration", round(TOTAL, 2))


if __name__ == "__main__":
    main()
