"""Work that wants a GPU. Runs on Modal in the cloud, or on this machine in tests."""
import functools
import os
from pathlib import Path

import numpy as np

from .media import FPS, ff, probe, run


@functools.lru_cache(2)
def _whisper(gpu):
    from faster_whisper import WhisperModel
    name = os.environ.get("SABHA_WHISPER", "large-v3")
    return WhisperModel(name, device="cuda", compute_type="float16") if gpu else WhisperModel(name, device="cpu", compute_type="int8")


def transcribe(path, names="") -> dict:
    """Words with times. `names` are spellings to expect, such as the brand."""
    import subprocess
    # Decoded here rather than by faster-whisper, whose reader breaks with newer PyAV versions.
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-nostdin", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.float32)

    def go(gpu):
        segs, info = _whisper(gpu).transcribe(audio, word_timestamps=True, beam_size=5, hotwords=names or None, condition_on_previous_text=False, vad_filter=True, vad_parameters={"min_silence_duration_ms": 400})
        return list(segs), info
    try:
        segs, info = go(True)
    except (RuntimeError, ValueError):  # no graphics card, or its libraries did not load
        segs, info = go(False)
    words = []
    for s in segs:
        for w in s.words or []:
            # A piece with no space before it belongs to the last word: "20" + "%", "one" + "-tier".
            if words and w.word and not w.word[0].isspace() and w.start - words[-1]["e"] < 0.25:
                words[-1]["w"] += w.word.strip()
                words[-1]["e"] = round(max(float(w.end), words[-1]["e"]), 3)
                continue
            words.append({"w": w.word.strip(), "s": round(float(w.start), 3), "e": round(max(float(w.end), float(w.start) + 0.04), 3), "p": round(float(w.probability), 2)})
    # Word times must move forward, or cuts would overlap.
    for a, b in zip(words, words[1:]):
        b["s"] = max(b["s"], a["s"] + 0.03)
        a["e"] = min(a["e"], b["s"])
        b["e"] = max(b["e"], b["s"] + 0.04)
    return {"lang": info.language, "words": words}


def separate(path, outdir) -> tuple[Path, Path]:
    """Split a song into music and singing with Demucs."""
    import sys
    outdir = Path(outdir)
    wav = outdir / "to_split.wav"
    ff("-i", path, "-t", "420", "-ac", 2, "-ar", 44100, wav)
    run([sys.executable, "-m", "demucs", "--two-stems", "vocals", "-n", "htdemucs", "-o", outdir / "demucs", wav])
    d = outdir / "demucs" / "htdemucs" / "to_split"
    out = []
    for a, b in (("no_vocals", "inst"), ("vocals", "voc")):
        ff("-i", d / f"{a}.wav", "-c:a", "flac", outdir / f"{b}.flac")
        out.append(outdir / f"{b}.flac")
    return out[0], out[1]


@functools.lru_cache(2)
def _rembg(name):
    from rembg import new_session
    return new_session(name)


def fill_holes(im, m):
    """Close gaps inside the subject that show the same colour as what surrounds them. A real gap, such as between an arm
    and the body, shows the background instead, so it stays open."""
    import cv2
    n, lab, st, _ = cv2.connectedComponentsWithStats((m < 128).astype(np.uint8))
    h, w = m.shape
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        if x == 0 or y == 0 or x + bw == w or y + bh == h or area < 12 or area > 0.06 * w * h:
            continue
        hole = lab == i
        k = max(3, w // 60) | 1
        ring = (cv2.dilate(hole.astype(np.uint8), np.ones((k, k), np.uint8)) > 0) & (m >= 200)
        if ring.sum() > 8 and np.abs(np.median(im[hole], 0).astype(float) - np.median(im[ring], 0)).max() < 22:
            m = np.where(cv2.dilate(hole.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0, 255, m)
    return m


def cutout(path, start, dur, out, person=True) -> Path:
    """Mask video: white where the main subject is, same size and frame rate as the input clip."""
    import subprocess
    import cv2
    from rembg import remove
    i = probe(path)
    w, h = i["w"] // 2 * 2, i["h"] // 2 * 2
    own = os.environ.get("SABHA_CUTOUT")
    ses = _rembg(own or ("u2net_human_seg" if person else "isnet-general-use"))
    # The person model sometimes misses clothes that match the wall, so a second model fills what it left out.
    extra = _rembg("isnet-general-use") if person and not own else None
    look = lambda im, s: np.asarray(remove(im, session=s, only_mask=True), np.float32)
    near = np.ones((max(3, w // 14) | 1,) * 2, np.uint8)
    k, second = 0, None
    rd = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-nostdin", "-ss", f"{start:.3f}", "-i", str(path), "-t", f"{dur:.3f}", "-vf", f"fps={FPS},scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    wr = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-nostdin", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "12", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    prev = None
    try:
        while True:
            b = rd.stdout.read(w * h * 3)
            if len(b) < w * h * 3:
                break
            im = np.frombuffer(b, np.uint8).reshape(h, w, 3)
            m = look(im, ses)
            if extra:
                if k % 2 == 0:
                    second = look(im, extra)
                m = np.maximum(m, np.where(cv2.dilate((m > 128).astype(np.uint8), near) > 0, second, 0))
            k += 1
            m = fill_holes(im, m)
            # Blending with the last frame calms flickering edges.
            m = m if prev is None else 0.65 * m + 0.35 * prev
            prev = m
            wr.stdin.write(m.clip(0, 255).astype(np.uint8).tobytes())
    finally:
        rd.kill()
        wr.stdin.close()
        wr.wait()
    return Path(out)


def mask_image(path) -> np.ndarray:
    import cv2
    from rembg import remove
    im = cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)
    return np.asarray(remove(im, session=_rembg(os.environ.get("SABHA_CUTOUT") or "isnet-general-use"), only_mask=True))
