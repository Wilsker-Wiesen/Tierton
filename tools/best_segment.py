#!/usr/bin/env python3
"""Cuts the best stretch out of a long animal recording: the window (default 4–10 s) where the
expected animal classes are strongest and speech/music/engines are weakest, then converts it with
the normal sound filter. Usage (as a module): best_segment(raw, dst_m4a, expect=[...])"""
import json, os, re, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import fetch_media as f

ROOT = f.ROOT
ANIMAL = re.compile(r"(dog|cat|horse|cow|pig|sheep|fowl|chicken|rooster|turkey|duck|goose|lion|bird|pigeon|crow|owl|insect|cricket|"
                    r"bee_|frog|snake|whale|coyote|elk|howl|growl|purr|neigh|squawk|chirp|honk|moo|oink|bleat|burp|snoring)")
BAD = {"speech": 1.0, "male_speech_man_speaking": 1.0, "female_speech_woman_speaking": 1.0, "child_speech_kid_speaking": 1.0,
       "conversation": 1.0, "narration_monologue": 1.0, "chatter": 0.8, "crowd": 0.6, "laughter": 0.6, "baby_laughter": 0.6,
       "shout": 0.5, "music": 0.9, "singing": 0.9, "musical_instrument": 0.7, "engine": 0.5, "vehicle": 0.6, "car_passing_by": 0.6,
       "wind_noise_microphone": 0.4, "applause": 0.7}


def timeline(path):
    wav = tempfile.mktemp(suffix=".wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-t", "600", wav])
    out = subprocess.run(["swift", os.path.join(ROOT, "tools", "classify_timeline.swift"), wav], capture_output=True, text=True).stdout
    os.remove(wav)
    return [json.loads(l) for l in out.splitlines() if l.startswith("{")]


def window_score(s, expect):
    exp = max([s.get(e, 0) for e in expect] or [0])
    ani = max([v for k, v in s.items() if ANIMAL.search(k)] or [0])
    bad = max([s.get(k, 0) * w for k, w in BAD.items()] or [0])
    return 2 * exp + ani - 2.5 * bad, bad


def best_span(tl, expect, min_len=4.0, max_len=10.0):
    """Returns (start, end, mean score, worst speech/music in span)."""
    if not tl: return None
    hop = 0.5
    sc = [(w["t"], *window_score(w["s"], expect)) for w in tl]
    best = None
    for i in range(len(sc)):
        for j in range(i + int(min_len / hop), min(len(sc), i + int(max_len / hop) + 1)):
            span = sc[i:j]
            mean = sum(x[1] for x in span) / len(span)
            worst = max(x[2] for x in span)
            val = mean - (0.5 if worst > 0.5 else 0) + 0.02 * len(span)   # prefer clean and a bit longer
            if best is None or val > best[2]:
                best = (span[0][0], span[-1][0] + 1.0, val, worst)
    return best


def best_segment(raw, dst, expect=()):
    tl = timeline(raw)
    span = best_span(tl, list(expect))
    if not span:
        return None
    start, end, val, worst = span
    af = f"atrim={start:.2f}:{end:.2f},asetpts=PTS-STARTPTS," + f.SOUND_FILTER.split(",", 1)[1].replace("atrim=0:14,", "")
    f.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-vn", "-ac", "1", "-ar", "44100", "-af", af, "-c:a", "aac", "-b:a", "80k", dst])
    return {"start": round(start, 1), "end": round(end, 1), "score": round(val, 2), "worst_bad": worst}


if __name__ == "__main__":
    raw, dst = sys.argv[1], sys.argv[2]
    print(best_segment(raw, dst, sys.argv[3:]))
