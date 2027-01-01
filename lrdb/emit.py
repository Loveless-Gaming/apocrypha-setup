"""Write the site's data files for one build (a "pack"), and the overlay diff between two builds."""
import re, json, os, zlib, time, collections, gzip

BUCKETS = 128
DOMAINS = {"skyrimspecialedition": "skyrimspecialedition", "skyrimse": "skyrimspecialedition", "skyrim": "skyrim",
           "moddingtools": "site", "site": "site"}


def bucket(k):
    return zlib.crc32(k.encode("utf-8")) % BUCKETS


def row(e):
    """List-view summary of an entity (also used by the overlay)."""
    c = e["c"]
    r = {"k": e["k"], "n": e["n"], "s": e["s"], "m": e["add"], "o": 1 if e.get("obt") else 0}
    if e.get("basen"):
        r["v"] = e["basen"]
    if c == "weapons":
        for a, b in (("mat", "mat"), ("dmg", "dmg"), ("speed", "spd"), ("reach", "rch"), ("stagger", "stg"), ("weight", "w"),
                     ("value", "val")):
            if e.get(a) is not None:
                r[b] = e[a]
        if e.get("ench"):
            r["en"] = e["ench"]["n"]
    elif c == "armor":
        for a, b in (("atype", "at"), ("mat", "mat"), ("ar", "ar"), ("weight", "w"), ("value", "val")):
            if e.get(a) is not None:
                r[b] = e[a]
        r["sl"] = "/".join(e.get("slots", []))
        if e.get("ench"):
            r["en"] = e["ench"]["n"]
    elif c == "spells":
        for a, b in (("level", "lv"), ("cost", "cost"), ("cast", "cast"), ("deliv", "dl"), ("school", "sch")):
            if e.get(a) is not None:
                r[b] = e[a]
    elif c == "perks":
        req = e.get("req") or []
        if req:
            q = max(req, key=lambda c: c["v"] if isinstance(c["v"], (int, float)) else 0)
            r["rq"] = "%s %s" % (q.get("av", q["fn"]), q["v"])
        if e.get("rank"):
            r["rk"] = e["rank"]
        r["t"] = 1 if e.get("tree") or e.get("rankof") else 0
    elif c == "books":
        if e.get("skill"):
            r["tc"] = e["skill"]
        if e.get("spelln"):
            r["tc"] = e["spelln"]
        for a, b in (("value", "val"), ("weight", "w")):
            if e.get(a) is not None:
                r[b] = e[a]
    return r


def mod_table(builder, profile, stock_mods):
    out = []
    for folder in builder.modlist:
        sm = stock_mods.get(folder) or {}
        if sm.get("nexus_id"):
            m = {"f": folder, "nx": sm["nexus_id"], "g": DOMAINS.get((sm.get("game") or "").lower(), "skyrimspecialedition"),
                 "n": sm.get("name") or folder, "a": sm.get("author") or "", "ver": sm.get("version") or ""}
        else:
            meta = profile.mod_meta(folder) if folder != "<Stock Game>" else {}
            m = {"f": folder, "n": "Skyrim SE (base game, Creation Club)" if folder == "<Stock Game>" else folder}
            if meta.get("modid"):
                m["nx"] = meta["modid"]
                m["g"] = DOMAINS.get((meta.get("game") or "").lower(), "skyrimspecialedition")
                m["ver"] = meta.get("version", "")
        sec = getattr(profile, "section", {}).get(folder)
        if sec:
            m["sep"] = sec          # the LoreRim list's own MO2 separator (its category for the mod)
        out.append(m)
    return out


BETHESDA = re.compile(r"^(skyrim|update|dawnguard|hearthfires|dragonborn)\.esm:|^cc[a-z0-9]+-[^:]*\.es[lm]:", re.I)


def keep_text(k, policy):
    return policy == "all" or (policy == "bethesda" and BETHESDA.match(k))


# Oldest setup app whose extractor matches this pack (bump when entity or builder output changes)
MIN_APP = "1.3.8"


def write_pack(out_dir, pack, builder, profile, stock_mods, log=print, book_text="all", bdata=None):
    """book_text: all | bethesda (base game, DLC, Creation Club only) | none. Texts go to t/NNN.json, loaded on demand."""
    ent = builder.ent
    for sub in ("l", "d", "t"):
        os.makedirs(os.path.join(out_dir, sub), exist_ok=True)
    texts = collections.defaultdict(dict)
    stripped = {}
    for k, e in ent.items():
        if "text" in e:
            e = dict(e)
            t = e.pop("text")
            if keep_text(e["k"], book_text):
                texts[bucket(e["k"])][e["k"]] = t
                e["tlen"] = len(t)
        stripped[k] = e
    ent = stripped
    mods = mod_table(builder, profile, stock_mods)
    counts = collections.defaultdict(collections.Counter)
    lists = collections.defaultdict(list)
    buckets = collections.defaultdict(dict)
    search = []
    for e in ent.values():
        counts[e["c"]][e["s"]] += 1
        lists[e["c"]].append(row(e))
        buckets[bucket(e["k"])][e["k"]] = e
        search.append([e["k"], e["n"], e["e"], e["c"], e["s"], e["add"], 1 if e.get("obt") else 0])
    for c, rows in lists.items():
        rows.sort(key=lambda r: (r["n"].lower(), r["k"]))
        _dump(os.path.join(out_dir, "l", c + ".json"), rows)
    for b, d in buckets.items():
        _dump(os.path.join(out_dir, "d", "%03d.json" % b), d)
    for b, d in texts.items():
        _dump(os.path.join(out_dir, "t", "%03d.json" % b), d)
    # perk trees for the constellation view: first-rank perks with a position in an AVIF tree
    trees = collections.defaultdict(list)
    for e in ent.values():
        if e["c"] == "perks" and e.get("tree") and not e.get("rankof"):
            req = e.get("req") or []
            q = max(req, key=lambda c: c["v"] if isinstance(c["v"], (int, float)) else 0) if req else None
            trees[e["s"]].append({"k": e["k"], "n": e["n"], "x": e["tree"]["x"], "y": e["tree"]["y"], "to": e.get("to") or [],
                                  "rq": ("%s %s" % (q.get("av", q["fn"]), q["v"])) if q else None, "rk": e.get("ranks") or 1})
    _dump(os.path.join(out_dir, "trees.json"), trees)
    search.sort(key=lambda r: r[1].lower())
    _dump(os.path.join(out_dir, "search.json"), search)
    plugins = [[pl.name, profile.prefix[pl.lname], builder.mod_idx(pl.mod)] for pl in profile.plugins]
    mods = mod_table(builder, profile, stock_mods)     # again: plugin table may have added mods
    meta = dict(pack, built=time.strftime("%Y-%m-%d %H:%M"), book_text=book_text, counts={c: dict(v) for c, v in counts.items()},
                total=len(ent), plugins=plugins, mods=mods, nfull=profile.counts[0], nlight=profile.counts[1], buckets=BUCKETS)
    if bdata is not None:      # Round 2 builder data, loaded only by the builder page
        _dump(os.path.join(out_dir, "builder.json"), bdata)
        meta["builder"] = bdata["schema"]
    meta["min_app"] = MIN_APP
    _dump(os.path.join(out_dir, "meta.json"), meta)
    log("wrote %s: %d entities, %d mods, %d plugins" % (out_dir, len(ent), len(mods), len(plugins)))
    return meta


def _dump(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))


# ---------------- overlay ----------------
VOLATILE = ("add", "chain", "m")


def _strip(e, modnames):
    """Entity -> comparable form: mod indexes replaced by folder names (indexes differ between builds)."""
    x = dict(e)
    x["add"] = modnames[e["add"]]
    x["chain"] = [[p, modnames[m]] for p, m in e["chain"]]
    for f in ("craft", "temper"):
        if f in x:
            x[f] = [dict(r, mod=modnames[r["mod"]]) for r in x[f]]
    return x


def diff(base_dir, user_builder, user_profile, stock_mods, name, log=print, user_bdata=None, unparsed=None):
    """Compare a user build against the published stock pack; return the overlay object. unparsed: keys the reader couldn't parse;
    stock ones among them go in "unparsed", not in "removed" (2026-12-31 audit, P1-2)."""
    bmeta = json.load(open(os.path.join(base_dir, "meta.json"), encoding="utf-8"))
    bmods = [m["f"] for m in bmeta["mods"]]
    base = {}
    for fn in os.listdir(os.path.join(base_dir, "d")):
        base.update(json.load(open(os.path.join(base_dir, "d", fn), encoding="utf-8")))
    tdir = os.path.join(base_dir, "t")
    btext = {}
    if os.path.isdir(tdir):
        for fn in os.listdir(tdir):
            btext.update(json.load(open(os.path.join(tdir, fn), encoding="utf-8")))
    policy = bmeta.get("book_text", "none")
    for k, e in base.items():
        e.pop("tlen", None)
        if k in btext:
            e["text"] = btext[k]
    umods_tab = mod_table(user_builder, user_profile, stock_mods)
    umods = [m["f"] for m in umods_tab]
    stock_folders = set(bmods) | set(stock_mods)
    added, changed, removed, more = {}, {}, [], {}
    uent = {e["k"]: e for e in user_builder.ent.values()}
    for k, e in uent.items():
        ue = _strip(e, umods)
        if k in base and "text" in ue and not keep_text(k, policy):
            ue.pop("text")          # the published pack leaves this text out: don't count it as a change
        if k not in base:
            added[k] = ue
        else:
            be = _strip(base[k], bmods)
            if json.dumps(ue, sort_keys=True) != json.dumps(be, sort_keys=True):
                fields = sorted(f for f in set(ue) | set(be) if ue.get(f) != be.get(f))
                if set(fields) <= {"found", "obt"}:
                    extra = _new_sources(be.get("found") or {}, ue.get("found") or {})
                    if extra:
                        more[k] = extra
                    continue
                ue["_diff"] = fields
                ue["_by"] = sorted({m for p, m in ue["chain"]} - {m for p, m in be["chain"]})
                changed[k] = ue
    skip, unread = set(unparsed or ()), []
    for k in base:
        if k not in uent:
            (unread if k in skip else removed).append(k)
    warn = None
    if base and len(removed) > 0.1 * len(base):
        warn = ("%d of the %d stock entries are missing from this profile. It may be a different LoreRim version than %s, "
                "so many entries can show as changed or missing." % (len(removed), len(base), bmeta["version"]))
        log("WARNING: " + warn)
    your_mods = [m for m in umods_tab if m["f"] not in stock_folders and m["f"] != "<Stock Game>"]
    plugins = [[pl.name, user_profile.prefix[pl.lname], pl.mod] for pl in user_profile.plugins]
    ov = {"format": 1, "name": name, "base": {"id": bmeta["id"], "version": bmeta["version"], "built": bmeta["built"]},
          "built": time.strftime("%Y-%m-%d %H:%M"), "plugins": plugins, "mods": umods_tab, "your_mods": [m["f"] for m in your_mods],
          "added": added, "changed": changed, "removed": removed, "unparsed": unread, "more": more, "warn": warn,
          "rows": {k: row(dict(e, add=umods.index(e["add"]))) for k, e in {**added, **changed}.items()}}
    bpath = os.path.join(base_dir, "builder.json")
    if user_bdata is not None and os.path.isfile(bpath):
        ov["bd"] = diff_builder(json.load(open(bpath, encoding="utf-8")), user_bdata)
        log("builder data: " + ", ".join("%s %d" % (sec, len(d["set"]) + len(d["del"])) for sec, d in ov["bd"].items() if isinstance(d, dict)))
    # rows carry the user mod index (into ov["mods"])
    log("overlay %s: %d added, %d changed, %d with extra sources, %d removed, %d unreadable; %d of your mods"
        % (name, len(added), len(changed), len(more), len(removed), len(unread), len(your_mods)))
    return ov


BUILDER_SECTIONS = ("gmst", "perks", "races", "spells", "mgef", "alch", "sets", "player", "ammo", "atk", "flst")


def diff_builder(base, user):
    """Per section: entries your setup adds or changes ("set") and stock entries it lacks ("del")."""
    out = {"schema": user["schema"]}
    for sec in BUILDER_SECTIONS:
        b, u = base.get(sec) or {}, user.get(sec) or {}
        st = {k: v for k, v in u.items() if k not in b or json.dumps(v, sort_keys=True) != json.dumps(b[k], sort_keys=True)}
        out[sec] = {"set": st, "del": sorted(k for k in b if k not in u)}
    return out


def _new_sources(bf, uf):
    """Sources (containers, NPCs, places, quests, leveled lists) your setup adds for a stock entry."""
    out = {}
    for f in ("cont", "npc", "quests"):
        seen = {x["k"] for x in bf.get(f) or []}
        new = [x for x in uf.get(f) or [] if x["k"] not in seen]
        if new:
            out[f] = new
    for f in ("placed",):
        seen = set(bf.get(f) or [])
        new = [x for x in uf.get(f) or [] if x not in seen]
        if new:
            out[f] = new
    seen = {x["e"] for x in bf.get("lvl") or []}
    new = [x for x in uf.get("lvl") or [] if x["e"] not in seen]
    if new:
        out["lvl"] = new
    if not out:   # counts moved but the shown top-N didn't: say how many more
        d = {f: uf.get(f, 0) - bf.get(f, 0) for f in ("conts", "npcs", "lists", "nplaced") if uf.get(f, 0) != bf.get(f, 0)}
        if any(v > 0 for v in d.values()):
            out["counts"] = d
    return out


def write_overlay(path, ov):
    data = json.dumps(ov, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if path.endswith(".gz"):
        with gzip.open(path, "wb") as f:
            f.write(data)
    else:
        open(path, "wb").write(data)
