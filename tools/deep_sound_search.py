#!/usr/bin/env python3
"""Thorough search for animal sounds on Wikimedia Commons.

For every target animal:
  1. candidates from the species' Commons category (via Wikidata P373, two levels of
     subcategories, audio + video files) and from several worded searches (EN/DE, call types),
  2. download (audio transcode / smallest video transcode, original as fallback),
     drop silent files,
  3. score with Apple's sound classifier: expected animal classes count most, any animal class
     counts, speech/music/engine noise is penalised.
Writes tools/deep_sound_results.json with the ranked candidates for manual review.
Usage: python3 tools/deep_sound_search.py [id ...]   (default: all animals without sound + listed extras)
"""
import json, os, re, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
import fetch_media as f

ROOT = f.ROOT
WORK = os.path.join(f.CACHE, "deep")
RES = os.path.join(ROOT, "tools", "deep_sound_results.json")
EXTRA = ["seeloewe", "seehund"]

# what the call is called, for searches
CALLS = {
    "pferd": ["horse neigh", "horse whinny", "Wiehern"], "esel": ["donkey bray"], "elefant": ["elephant trumpet", "elephant rumble"],
    "asiat_elefant": ["elephant trumpet"], "giraffe": ["giraffe hum", "giraffe sound"], "delfin": ["dolphin whistle", "dolphin clicks"],
    "orca": ["killer whale call"], "zebra": ["zebra bark", "zebra call"], "nashorn": ["rhinoceros sound"], "nilpferd": ["hippo grunt"],
    "kamel": ["camel grunt", "dromedary sound"], "kaiserpinguin": ["emperor penguin call"], "adeliepinguin": ["adelie penguin call"],
    "eselspinguin": ["gentoo penguin call"], "zuegelpinguin": ["chinstrap penguin call"], "seeelefant": ["elephant seal roar"],
    "seeloewe": ["sea lion bark"], "seehund": ["harbor seal vocalization", "seal pup call"], "gorilla": ["gorilla chest beat", "gorilla vocalization"],
    "orangutan": ["orangutan long call"], "biene": ["bee buzzing", "beehive sound"], "rentier": ["reindeer grunt"],
    "moschusochse": ["muskox"], "polarfuchs": ["arctic fox bark"], "luchs": ["lynx call"], "reh": ["roe deer bark"],
    "igel": ["hedgehog snort"], "biber": ["beaver sound"], "erdmaennchen": ["meerkat call"], "pavian": ["baboon bark"],
    "strauss": ["ostrich boom"], "kaenguru": ["kangaroo sound"], "dingo": ["dingo howl"], "beutelteufel": ["tasmanian devil screech"],
    "ochsenfrosch": ["bullfrog call"], "rotaugenfrosch": ["red-eyed tree frog call"], "narwal": ["narwhal clicks"],
    "albatros": ["albatross call"], "gnu": ["wildebeest grunt"], "leopard": ["leopard sawing"], "weddellrobbe": ["weddell seal"],
}
# classifier labels that the right sound should trigger
EXPECT = {
    "pferd": ["horse_neigh"], "esel": ["horse_neigh"], "zebra": ["horse_neigh", "dog_bark"], "delfin": ["whale_vocalization"],
    "orca": ["whale_vocalization"], "narwal": ["whale_vocalization"], "seeloewe": ["dog_bark", "dog"], "seehund": ["dog", "whale_vocalization"],
    "biene": ["bee_buzz", "insect"], "ochsenfrosch": ["frog_croak", "frog"], "rotaugenfrosch": ["frog", "frog_croak"],
    "polarfuchs": ["dog_bark", "dog"], "dingo": ["dog_howl", "coyote_howl"], "luchs": ["cat", "lion_roar"], "leopard": ["lion_roar", "cat"],
    "reh": ["dog_bark", "elk_bugle"], "rentier": ["elk_bugle", "pig_oink"], "moschusochse": ["cow_moo", "elk_bugle"],
    "kaiserpinguin": ["bird", "bird_vocalization"], "adeliepinguin": ["bird", "bird_squawk"], "eselspinguin": ["bird", "bird_squawk"],
    "zuegelpinguin": ["bird", "bird_squawk"], "albatros": ["bird", "bird_vocalization"], "strauss": ["bird", "owl_hoot"],
    "kamel": ["cow_moo", "pig_oink"], "nilpferd": ["pig_oink", "cow_moo"], "gnu": ["cow_moo", "pig_oink"],
}
ANIMAL = re.compile(r"(dog|cat|horse|cow|pig|sheep|fowl|chicken|rooster|turkey|duck|goose|lion|bird|pigeon|crow|owl|insect|cricket|"
                    r"bee_|frog|snake|whale|coyote|elk|howl|growl|purr|neigh|squawk|chirp|honk|moo|oink|bleat)")
BAD = {"speech": 1.0, "male_speech_man_speaking": 1.0, "female_speech_woman_speaking": 1.0, "child_speech_kid_speaking": 1.0,
       "conversation": 1.0, "narration_monologue": 1.0, "music": 0.8, "singing": 0.8, "musical_instrument": 0.6,
       "engine": 0.4, "vehicle": 0.5, "car_passing_by": 0.5, "crowd": 0.4, "laughter": 0.3, "applause": 0.6}
JUNK = re.compile(r"(^File:(LL-Q\d+|[A-Z][a-z]{1,2}(-[a-z]{2,4})?-)|pronunciation|spoken|wikipedia|lecture|interview|speech|"
                  r"song of|anthem|hymn|podcast|radio|story|poem|remix|cartoon|sonic|elevator|toy|music)", re.I)
MEDIA_EXT = re.compile(r"\.(ogg|oga|opus|wav|mp3|flac|webm|ogv|mp4|mpg|mpeg)$", re.I)


def category_files(cat, depth=2, limit=150, sound_only=False):
    """Audio/video files in a Commons category and its subcategories (sound/video subcats first)."""
    out, queue, seen = [], [(cat, 0)], set()
    while queue and len(out) < limit:
        c, d = queue.pop(0)
        if c in seen: continue
        seen.add(c)
        cont = {}
        while True:
            try:
                r = f.api(f.COMMONS, action="query", list="categorymembers", cmtitle=c, cmlimit=500, cmtype="file|subcat", **cont)
            except Exception:
                break
            for m in r.get("query", {}).get("categorymembers", []):
                t = m["title"]
                if m["ns"] == 14 and d < depth and (not sound_only or re.search(r"(sound|audio|vocal|video|call|song)", t, re.I)):
                    # sound/video subcategories go first
                    (queue.insert(0, (t, d + 1)) if re.search(r"(sound|audio|vocal|video|call|song)", t, re.I) else queue.append((t, d + 1)))
                elif m["ns"] == 6 and MEDIA_EXT.search(t):
                    out.append(t)
            if "continue" not in r: break
            cont = {"cmcontinue": r["continue"]["cmcontinue"]}
    return out


def commons_category_of(qid):
    if not qid: return None
    try:
        e = f.api(f.WIKIDATA, action="wbgetentities", ids=qid, props="claims")["entities"][qid]
        v = [c["mainsnak"]["datavalue"]["value"] for c in e["claims"].get("P373", []) if c["mainsnak"].get("datavalue")]
        return "Category:" + v[0] if v else None
    except Exception:
        return None


def fetch_audio(c, dst_wav):
    """Downloads a playable version and converts the first 30 s to 16 kHz mono WAV; returns path of raw file or None."""
    url = c["url"]
    try:
        r2 = f.api(f.COMMONS, action="query", titles=c["title"], prop="videoinfo", viprop="derivatives")
        for pg in r2["query"]["pages"].values():
            ders = (pg.get("videoinfo") or [{}])[0].get("derivatives", [])
            mp3 = [d["src"] for d in ders if d.get("type") == "audio/mpeg"]
            vids = sorted((d for d in ders if str(d.get("type", "")).startswith("video") and "/transcoded/" in d["src"]),
                          key=lambda d: int(d.get("height") or 9999))
            if mp3: url = mp3[0]
            elif vids: url = vids[0]["src"]
    except Exception:
        pass
    raw = dst_wav[:-4] + "_raw" + os.path.splitext(url.split("?")[0])[1]
    for u in ([url, c["url"]] if url != c["url"] else [url]):
        try:
            open(raw, "wb").write(f.get(u, binary=True))
        except Exception:
            continue
        has_audio = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type",
                                    "-of", "csv=p=0", raw], capture_output=True, text=True).stdout.strip()
        if has_audio:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-vn", "-ac", "1", "-ar", "16000", "-t", "30", dst_wav])
            vol = subprocess.run(["ffmpeg", "-i", dst_wav, "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
            m = re.search(r"max_volume: (-?[\d.]+)", vol)
            if os.path.exists(dst_wav) and m and float(m.group(1)) > -35:
                return raw
            if os.path.exists(dst_wav): os.remove(dst_wav)
        os.remove(raw)
        if os.path.getsize(raw) if os.path.exists(raw) else 0 > 80e6: break
    return None


def score(aid, scores):
    exp = EXPECT.get(aid, [])
    s_exp = max([scores.get(l, 0) for l in exp] or [0])
    s_ani = max([v for k, v in scores.items() if ANIMAL.search(k)] or [0])
    pen = max([scores.get(k, 0) * w for k, w in BAD.items()] or [0])
    return round(2 * s_exp + s_ani - 1.5 * pen, 3)


def main():
    cat = json.load(open(f.CATALOG))
    cands_meta = json.load(open(f.CANDIDATES))
    reject = json.load(open(os.path.join(ROOT, "tools", "sound_reject.json")))
    have = {a["id"] for a in cat["animals"] if os.path.exists(os.path.join(f.OUT_DIR, a["id"] + ".m4a"))}
    targets = sys.argv[1:] or [a["id"] for a in cat["animals"] if not a.get("hidden") and a["id"] not in have] + EXTRA
    results = json.load(open(RES)) if os.path.exists(RES) else {}
    by_id = {a["id"]: a for a in cat["animals"]}
    for aid in targets:
        if aid in results and results[aid].get("done"): continue
        a = by_id[aid]
        g_s = " ".join(a["sci"].split()[:2])
        qid = (cands_meta.get(aid) or {}).get("qid")
        cat_name = commons_category_of(qid)
        queries = [f'"{g_s}" filetype:audio', f'"{g_s}" filetype:video'] + [f"{q} filetype:audio" for q in CALLS.get(aid, [])] \
                  + [f"{q} filetype:video" for q in CALLS.get(aid, [])[:1]] + [f'"{a["name"]}" filetype:audio']
        found = []
        for q in queries:
            try: found += f.commons_search(q, limit=15)
            except Exception: pass
        from_search = set(found)
        titles = found + (category_files(cat_name, depth=1, limit=60, sound_only=True) if cat_name else [])
        titles = [t for t in dict.fromkeys(titles) if not JUNK.search(t) and t not in reject.get(aid, [])]
        infos = f.file_infos(titles) if titles else {}
        cands = []
        for t, c in infos.items():
            if not f.license_ok(c["license"]): continue
            L = c.get("length")
            if L is not None and (L < 0.7 or L > 900): continue
            pri = (3 if t in from_search else 0) + (2 if (c["mime"] or "").startswith("audio") else 0) + (2 if g_s.lower() in (t + c.get("description", "")).lower() else 0) \
                  + (1 if L and 2 <= L <= 120 else 0)
            cands.append((pri, c))
        cands = [c for _, c in sorted(cands, key=lambda x: -x[0])][:12]
        print(f"{aid}: category={cat_name} titles={len(titles)} candidates={len(cands)}", flush=True)
        wd = os.path.join(WORK, aid)
        shutil.rmtree(wd, ignore_errors=True); os.makedirs(wd)
        meta = {}
        for i, c in enumerate(cands):
            raw = fetch_audio(c, os.path.join(wd, f"c{i:02d}.wav"))
            if raw: meta[f"c{i:02d}"] = dict(c, raw=raw)
        out = subprocess.run(["swift", os.path.join(ROOT, "tools", "classify_json.swift"), wd], capture_output=True, text=True).stdout
        ranked = []
        for line in out.splitlines():
            name, js = line.split("\t", 1)
            if name not in meta: continue
            sc = json.loads(js)
            top = sorted(sc.items(), key=lambda kv: -kv[1])[:5]
            ranked.append({"key": name, "score": score(aid, sc), "top": top,
                           **{k: meta[name][k] for k in ("title", "url", "page", "license", "artist", "licenseUrl", "length", "mime", "raw")}})
        ranked.sort(key=lambda r: -r["score"])
        results[aid] = {"done": True, "ranked": ranked}
        json.dump(results, open(RES, "w"), ensure_ascii=False, indent=1)
        best = ranked[0] if ranked else None
        print(f"   best: {best['score'] if best else '-'} {best['title'][5:70] if best else ''} {best['top'][:3] if best else ''}", flush=True)


if __name__ == "__main__":
    main()
