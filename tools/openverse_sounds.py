#!/usr/bin/env python3
"""Searches Openverse (indexes Freesound, Wikimedia Commons, Jamendo …) for freely licensed animal
sounds (CC0 / CC BY / CC BY-SA only), downloads each hit, cuts its best speech-free stretch and
scores it. Results: tools/.cache/ov/<id>_<n>.m4a and tools/openverse_results.json (ranked).
Usage: python3 tools/openverse_sounds.py <id> [<id> ...]"""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request
sys.path.insert(0, os.path.dirname(__file__))
import fetch_media as f
import best_segment as b

ROOT = f.ROOT
OUT = os.path.join(f.CACHE, "ov")
RES = os.path.join(ROOT, "tools", "openverse_results.json")
API = "https://api.openverse.org/v1/audio/"

Q = {
    "elefant": ["elephant trumpet", "elephant", "Loxodonta africana"], "giraffe": ["giraffe hum", "giraffe grunt", "giraffe snort"],
    "kamel": ["camel grunt", "dromedary", "camel growl", "camel"], "nashorn": ["rhinoceros", "rhino snort"],
    "leopard": ["leopard growl", "leopard roar", "leopard"], "gorilla": ["gorilla", "gorilla grunt"], "orangutan": ["orangutan"],
    "pavian": ["baboon", "baboon bark"], "erdmaennchen": ["meerkat"], "kaenguru": ["kangaroo"], "beutelteufel": ["tasmanian devil"],
    "emu": ["emu bird", "emu drumming"], "strauss": ["ostrich"], "gnu": ["wildebeest", "gnu"], "luchs": ["lynx", "lynx call"],
    "polarfuchs": ["arctic fox"], "moschusochse": ["musk ox", "muskox"], "alpaka": ["alpaca", "alpaca hum"],
    "igel": ["hedgehog"], "ochsenfrosch": ["bullfrog", "american bullfrog"], "rotaugenfrosch": ["red-eyed tree frog", "tree frog rainforest"],
    "narwal": ["narwhal"], "seeelefant": ["elephant seal"], "eselspinguin": ["gentoo penguin"], "zuegelpinguin": ["chinstrap penguin"],
    "zebra": ["zebra bark", "zebra call"], "asiat_elefant": ["asian elephant", "elephant trumpet"],
}
EXPECT = {
    "elefant": ["elk_bugle", "lion_roar", "cow_moo"], "asiat_elefant": ["elk_bugle", "lion_roar"], "giraffe": ["cow_moo", "snoring"],
    "kamel": ["cow_moo", "pig_oink", "lion_roar"], "nashorn": ["pig_oink", "cow_moo"], "leopard": ["lion_roar", "cat", "dog_growl"],
    "gorilla": ["dog_growl", "lion_roar"], "orangutan": ["lion_roar", "dog_growl"], "pavian": ["dog_bark", "dog"],
    "erdmaennchen": ["bird_chirp_tweet", "squeak"], "kaenguru": ["pig_oink", "dog_growl"], "beutelteufel": ["cat", "dog_growl"],
    "emu": ["bird", "owl_hoot"], "strauss": ["bird", "owl_hoot", "lion_roar"], "gnu": ["cow_moo", "pig_oink"],
    "luchs": ["cat", "cat_meow", "lion_roar"], "polarfuchs": ["dog_bark", "dog"], "moschusochse": ["cow_moo", "pig_oink"],
    "alpaka": ["sheep_bleat", "cow_moo"], "igel": ["pig_oink", "snake_hiss"], "ochsenfrosch": ["frog_croak", "frog"],
    "rotaugenfrosch": ["frog", "frog_croak"], "narwal": ["whale_vocalization"], "seeelefant": ["pig_oink", "lion_roar", "dog_growl"],
    "eselspinguin": ["bird", "bird_squawk", "goose_honk"], "zuegelpinguin": ["bird", "bird_squawk", "goose_honk"],
    "zebra": ["horse_neigh", "dog_bark"],
}
# pronunciations, music, sound design and obviously unrelated titles
JUNK = re.compile(r"(^(LL-Q\d+|[A-Z][a-z]{1,2}(-[a-z]{2,4})?-)|pronunc|spoken|\bsong\b|music|remix|synth|drone|design|glitch|"
                  r"glass|robot|monster|creature|toy|cartoon|game|intro|loop|beat|ringtone|voice actor|imitation|mimic|"
                  r"impression|whoosh|ambience pad|story|poem|reading|lecture|kids|children|xc\d+ - (?!.*penguin))", re.I)
UA = "TiertonContentBot/0.1 (educational animal-sound app; build script)"


def ov_search(q, page_size=20):
    url = API + "?" + urllib.parse.urlencode({"q": q, "license": "cc0,by,by-sa", "page_size": page_size})
    for i in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60, context=f.SSL) as r:
                return json.loads(r.read()).get("results", [])
        except Exception as e:
            time.sleep(5 * (i + 1))
    return []


def download(url, dst):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=90, context=f.SSL) as r:
        open(dst, "wb").write(r.read())


def main():
    os.makedirs(OUT, exist_ok=True)
    res = json.load(open(RES)) if os.path.exists(RES) else {}
    for aid in sys.argv[1:]:
        if aid in res: continue
        hits, seen = [], set()
        for q in Q.get(aid, []):
            for r in ov_search(q):
                if r["id"] in seen: continue
                seen.add(r["id"])
                dur = (r.get("duration") or 0) / 1000
                if JUNK.search(r.get("title") or "") or (dur and (dur < 1.0 or dur > 600)): continue
                if r["license"] not in ("cc0", "by", "by-sa", "pdm"): continue
                hits.append(r)
        print(f"{aid}: {len(hits)} hits", flush=True)
        ranked = []
        for i, r in enumerate(hits[:10]):
            ext = os.path.splitext(urllib.parse.urlparse(r["url"]).path)[1] or ".mp3"
            raw = os.path.join(OUT, f"{aid}_{i}_raw{ext}")
            dst = os.path.join(OUT, f"{aid}_{i}.m4a")
            try:
                download(r["url"], raw)
                seg = b.best_segment(raw, dst, EXPECT.get(aid, []))
            except Exception as e:
                print("   fail", r["title"][:50], str(e)[:80]); continue
            if not seg: continue
            ranked.append({"key": f"{aid}_{i}", "file": dst, "score": seg["score"], "worst_bad": seg["worst_bad"],
                           "span": [seg["start"], seg["end"]], "title": r["title"], "creator": r.get("creator"),
                           "license": (r["license"].upper().replace("BY", "CC BY") if r["license"] != "cc0" else "CC0") + " " + (r.get("license_version") or ""),
                           "licenseUrl": r.get("license_url"), "page": r.get("foreign_landing_url"), "source": r.get("source"),
                           "tags": [t["name"] for t in (r.get("tags") or [])][:12]})
            print(f"   {seg['score']:5} bad={seg['worst_bad']:.2f} {r['source']:15} {r['title'][:60]}", flush=True)
        ranked.sort(key=lambda x: -x["score"])
        res[aid] = ranked
        json.dump(res, open(RES, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
