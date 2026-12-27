"""Food and drink (food.json): everything the game flags as food, the ingredients its recipes use, how and where to cook it, and where
to find it. Stock only and separate from the main pack, so setup files made with older apps keep working.

Shapes (keys are "Plugin.esp:XXXXXX"):
- items: {n, kind, fx (as builder.json "alch"), value, weight, e, add/by (mod indexes), rec: [recipe], used: [[product key, name]], src: {...}}
- fx: magic effects by key, as builder.json "mgef"
- src: sold (vendors), lie (lying about), plant, cont (containers), drop (animals and people when killed), carry, quest
"""
import collections, re
from .build import DB, KEEP, REF_BASES, u32, u16, i32, f32
from .builderdata import BuilderData, sig
from .entities import _qa, _holding as _hold
from .emit import mod_table

FOOD_KEEP = KEEP | {"FURN", "FLOR", "TREE", "FACT", "SNDR"}
FOOD_REFS = REF_BASES | {"ALCH", "INGR", "MISC", "FURN", "FLOR", "TREE"}
STATIONS = {"CraftingCookpot": "Cooking pot or spit", "BYOHCraftingOven": "Oven", "Camping_CampfireCookingShared": "Campfire you build",
            "isGrainMill": "Grain mill", "ccVSVSSE004_K_CraftingButterChurn": "Butter churn"}
DISABLED = ("disable",)


def _holding(name):
    """Holding cells, plus cells that only have an editor name like "dtaUtilityCell" (nobody can walk in)."""
    return _hold(name) or bool(re.fullmatch(r"[A-Za-z0-9_]*[a-z][A-Z][A-Za-z0-9_]*", name or ""))


ALCOHOL = "Skyrim.esm:10C645"        # Inebriation
WEAK_STOMACH = "Requiem.esp:04A316"


class FoodData:
    keep, ref_bases = FOOD_KEEP, FOOD_REFS          # alchemy.py reads a few more record types

    def __init__(self, profile, stock_mods, log=print):
        self.p, self.log, self.stock_mods = profile, log, stock_mods
        self.db = DB(profile, log=log, keep=self.keep, ref_bases=self.ref_bases)
        self.db.walk()
        self.bd = BuilderData(self.db)
        self.mods, self.modlist, self._npc = {}, [], {}

    def mod_idx(self, pi):
        f = self.p.plugins[pi].mod
        if f not in self.mods:
            self.mods[f] = len(self.modlist)
            self.modlist.append(f)
        return self.mods[f]

    # ---------- items ----------
    def item(self, k, r):
        db = self.db
        kws = set(db.kw_edids(r))
        e = {"n": db.text(r) or db.edid(r), "e": db.edid(r), "add": self.mod_idx(db.p.pos.get(k[0], r.chain[0]))}
        by = [i for i in dict.fromkeys(self.mod_idx(pi) for pi in r.chain[1:]) if i != e["add"]]
        if by:
            e["by"] = by
        if r.type == "ALCH":
            en, w = r.first("ENIT") or b"", r.first("DATA")
            e["fx"] = self.bd.effect_list(r)
            if len(en) >= 4:
                e["value"] = i32(en, 0)
            if w and len(w) >= 4:
                e["weight"] = sig(f32(w))
            fx = {x["m"] for x in e["fx"]}
            snd = db.recs.get(db.ref(r.pi, u32(en, 16))) if len(en) >= 20 and u32(en, 16) else None
            snd = db.edid(snd) if snd is not None else ""
            # butter and one cake use the soup sound; a real soup weighs at least half a unit and isn't tagged as cheese or baked goods
            # (the record's own name settles the rest: cheese soup and fondue are soups, milk is a drink)
            ed = (e.get("e") or "").lower()
            soup = snd == "NPCHumanEatSoup" and e.get("weight", 0) >= 0.5 and "VendorItemBakery" not in kws and (
                "FoodCheese" not in kws or "soup" in ed or "fondue" in ed)
            e["kind"] = ("Alcohol" if ALCOHOL in fx or any(x.startswith("Alcohol") for x in kws) else
                         "Drink" if snd == "ITMPotionUse" or "drink" in ed else "Raw" if "VendorItemFoodRaw" in kws or WEAK_STOMACH in fx else
                         "Soup or stew" if soup else "Food")
        else:
            d = r.first("DATA")
            if d and len(d) >= 8:
                e["value"], e["weight"] = i32(d, 0), sig(f32(d, 4))
            e["kind"] = "Ingredient"
        return e

    def is_food(self, r):
        """Flagged as food, and either tagged or with an eating sound: leaves out two mods' menu tricks ("Training", "Talk From Afar")."""
        en = r.first("ENIT")
        if r.type != "ALCH" or not self.db.text(r) or not en or len(en) < 8 or u32(en, 4) & 0x20002 != 0x2:      # 0x20000: a poison
            return False
        return bool(self.db.kw_edids(r)) or len(en) >= 20 and u32(en, 16) != 0

    # ---------- recipes ----------
    def conds(self, r, items):
        """The recipe's extra conditions in plain words. "You have the ingredient" lines (they only hide the recipe) are dropped."""
        db, out = self.db, []
        cs = db.ctdas(r)
        have = {db.keystr(i) for i in items}
        for c in cs:
            fn, name, v = c["fn"], c.get("refn"), c["v"]
            yes = c["op"] in ("==", ">=", ">") and v != 0
            if fn == "GetItemCount":
                if c.get("ref") in have:
                    continue
                k = c.get("ref")
                rec = db.recs.get(self._key(k)) if k else None
                full = db.text(rec) if rec is not None else None
                if full and " " in full:
                    out.append("shows once you carry %s" % full)
                else:
                    out.append("unlocked by something in %s" % self.mod_of(k) if rec is not None else "needs %s" % name)
            elif fn == "GetGlobalValue" and str(name).startswith("Survival_ModeEnabled"):
                if not yes:
                    out.append("only with Survival Mode off")
            elif fn in ("GetStageDone", "GetStage"):
                out.append(("at a point in the quest %s" if yes else "before a point in the quest %s") % name)
            elif fn == "GetQuestCompleted":
                rec = db.recs.get(self._key(c["ref"]))
                t = db.text(rec) if rec is not None else None
                out.append("after the quest %s" % t if t else "after a favor quest (%s)" % name)
            elif fn == "GetGlobalValue" and c.get("ref"):
                out.append("unlocked by something in %s" % self.mod_of(c["ref"]))
            elif fn == "HasPerk":
                out.append("needs the perk %s" % name)
            elif fn == "HasMagicEffect":
                out.append("needs %s" % name)
            else:
                out.append("needs %s %s %s" % (name or fn, c["op"], v))
        return list(dict.fromkeys(out))

    def mod_of(self, ks):
        return self.p.plugins[self.db.p.pos[self._key(ks)[0]]].mod

    def _key(self, ks):
        if not hasattr(self, "_keys"):
            self._keys = {self.db.keystr(k): k for k in self.db.recs}
        return self._keys.get(ks)

    def recipes(self):
        db, made, used, skipped = self.db, collections.defaultdict(list), collections.defaultdict(list), collections.Counter()
        for k, r in db.recs.items():
            cn, bn = (r.first("CNAM"), r.first("BNAM")) if r.type == "COBJ" else (None, None)
            if not cn:
                continue
            prod = db.ref(r.pi, u32(cn))
            bk = db.ref(r.pi, u32(bn)) if bn else None
            bench = db.edid(db.recs[bk]) if bk in db.recs else ""
            food = prod in self.food
            if not bench or any(w in bench.lower() for w in DISABLED):
                skipped[bench or "no station"] += food
                continue
            items = [(db.ref(r.pi, u32(v)), i32(v, 4)) for v in r.all("CNTO")]
            if not food:
                for ik, _ in items:
                    if ik in self.food and prod in db.recs:
                        used[ik].append((prod, db.name_of(prod)))
                continue
            nam1 = r.first("NAM1")
            rec = {"k": db.keystr(k), "st": bench, "items": [[db.keystr(i), q] for i, q in items],
                   "mod": self.mod_idx(db.p.pos.get(k[0], r.chain[0]))}
            if self.mod_idx(r.pi) != rec["mod"]:
                rec["by"] = self.mod_idx(r.pi)
            if nam1 and u16(nam1) > 1:
                rec["qty"] = u16(nam1)
            c = self.conds(r, [i for i, _ in items])
            if c:
                rec["cond"] = c
            made[prod].append(rec)
            for ik, _ in items:
                used[ik].append((prod, db.name_of(prod)))
        self.skipped = {k: v for k, v in skipped.items() if v}
        return made, used

    # ---------- where to find it ----------
    def places(self, cells, top):
        """[[place, count]] by count; unnamed wilderness (only the world's name) is counted as "" at the end."""
        c = collections.Counter()
        for ck in cells:
            nm, wk = self.db.cell_name(ck), self.db.cell_wrld.get(ck)
            wn = self.db.name_of(wk) if wk else None
            if not nm or wn and (nm == wn or re.fullmatch(re.escape(wn) + r" -?\d+,-?\d+", nm)):
                nm = ""
            elif nm.endswith(" (Skyrim)"):
                nm = nm[:-9]
            c[nm] += 1
        rows = sorted(((n, q) for n, q in c.items() if n), key=lambda x: (-x[1], x[0]))
        return [list(x) for x in (rows[:top] if top else rows)], len(rows), c[""]

    def index(self):
        db = self.db
        self.parents, self.holders = collections.defaultdict(set), collections.defaultdict(set)
        self.placed, self.vend, self.chests = collections.defaultdict(list), collections.defaultdict(list), set()
        outfit, member = collections.defaultdict(set), collections.defaultdict(set)
        ok, self.exists = {}, {v[0] for v in db.refs.values() if v}     # exists: placed at all, even if a quest or script switches it on later
        for v in db.refs.values():
            if v and not v[3] and v[1]:
                if v[1] not in ok:
                    nm = db.cell_name(v[1])
                    ok[v[1]] = not _qa(nm) and not _holding(nm)
                if ok[v[1]]:
                    self.placed[v[0]].append(v[1])
        for k, r in db.recs.items():
            t = r.type
            if t == "LVLI":
                for v in r.all("LVLO"):
                    if len(v) >= 8:
                        self.parents[db.ref(r.pi, u32(v, 4))].add(k)
            elif t in ("CONT", "NPC_"):
                for v in r.all("CNTO"):
                    self.holders[db.ref(r.pi, u32(v))].add((k, "cont" if t == "CONT" else "carry"))
                if t == "NPC_":
                    if r.first("INAM"):
                        self.holders[db.ref(r.pi, u32(r.first("INAM")))].add((k, "drop"))
                    if r.first("DOFT"):
                        outfit[db.ref(r.pi, u32(r.first("DOFT")))].add(k)
                    for v in r.all("SNAM"):
                        if v[4] < 128:                                  # a negative rank: not in it (yet)
                            member[db.ref(r.pi, u32(v))].add(k)
            elif t in ("FLOR", "TREE") and r.first("PFIG"):
                self.holders[db.ref(r.pi, u32(r.first("PFIG")))].add((k, "plant"))
            elif t == "QUST":
                for st, v in r.subs():
                    if st in ("ALCO", "CNTO") and len(v) >= 4:
                        self.holders[db.ref(r.pi, u32(v))].add((k, "quest"))
        for k, r in db.recs.items():
            if r.type == "OTFT" and r.first("INAM"):
                v = r.first("INAM")
                for i in range(0, len(v) - 3, 4):
                    for n in outfit.get(k, ()):
                        self.holders[db.ref(r.pi, u32(v, i))].add((n, "carry"))
            elif r.type == "FACT" and r.first("VENC"):          # vendor faction -> its chest (a placed reference) -> the people in it
                ref, d, hours = db.refs.get(db.ref(r.pi, u32(r.first("VENC")))), r.first("DATA"), r.first("VENV") or b""
                if not ref:
                    continue
                self.chests.add(ref[0])
                if not d or not u32(d) & 0x4000:                # the Vendor flag is off: they only share the chest
                    continue
                goods = db.recs.get(db.ref(r.pi, u32(r.first("VEND")))) if r.first("VEND") else None
                goods = {db.ref(goods.pi, u32(v)) for v in goods.all("LNAM")} if goods is not None else None
                nm = db.cell_name(ref[1])
                shop = self.places([ref[1]], 1)[0] if ref[1] and not _qa(nm) and not _holding(nm) and "test cell" not in (nm or "").lower() else []
                self.vend[ref[0]].append((goods, len(hours) > 9 and hours[9] == 1, shop[0][0] if shop else None, member.get(k, set())))

    def npc_places(self, k):
        if k not in self._npc:
            self._npc[k] = self.places(self.placed.get(k, []), 1)[0]
        return self._npc[k]

    def source(self, k):
        db = self.db
        seen, todo, roots, lists = {k}, [k], collections.defaultdict(set), 0
        while todo:
            x = todo.pop()
            for h, t in self.holders.get(x, ()):
                roots[t].add(h)
            for p in self.parents.get(x, ()):
                if p not in seen:
                    seen.add(p)
                    lists += 1
                    todo.append(p)
        s, sold, r = {}, {}, db.recs[k]
        kw = r.first("KWDA") or b""
        tags = {k} | {db.ref(r.pi, u32(kw, i)) for i in range(0, len(kw) - 3, 4)}
        for c in roots["cont"]:
            for goods, barred, shop, people in self.vend.get(c, ()):
                # a shop only sells what its goods list names (or, for a "not these" list, everything else)
                if goods is not None and bool(goods & tags) == barred:
                    continue
                for n in people:
                    pl, nm = self.npc_places(n), db.text(db.recs[n])
                    if nm and (pl or n in self.exists):          # caravans and others who move about have no fixed place: ""
                        sold[(nm, shop or (pl[0][0] if pl else ""))] = 1
        if sold:
            s["sold"], s["nsold"] = [list(x) for x in sorted(sold)][:400], len(sold)
        cells = self.placed.get(k, [])
        if cells:
            pl, n, wild = self.places(cells, 12)
            s["lie"] = {"n": len(cells), "at": pl, "more": max(0, n - len(pl))}
            if wild:
                s["lie"]["wild"] = wild
        for t, need in (("plant", True), ("cont", True), ("drop", False), ("carry", True)):
            c = collections.Counter()
            for h in roots[t]:
                if t == "cont" and h in self.chests:
                    continue
                nm = db.text(db.recs[h])
                n = len(self.placed.get(h, []))
                if nm and (n or not need):
                    c[nm] += n
            if c:
                rows = sorted(c.items(), key=lambda x: (-x[1], x[0]))
                s[t] = [list(x) for x in rows[:12]]
                if len(rows) > 12:
                    s["n" + t] = len(rows)
        q = sorted({db.text(db.recs[h]) or "" for h in roots["quest"]} - {""})
        if roots["quest"]:
            s["quest"] = q[:6]
        return s

    def stations(self, used):
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "FURN":
                continue
            for b in set(db.kw_edids(r)) & used:
                o = out.setdefault(b, {"n": STATIONS.get(b, b), "cells": [], "names": set()})
                o["cells"] += self.placed.get(k, [])
                if db.text(r):
                    o["names"].add(db.text(r))
        for b in used - set(out):
            out[b] = {"n": STATIONS.get(b, b), "none": 1, "cells": [], "names": set()}
        for o in out.values():
            cells = o.pop("cells")
            pl, n, wild = self.places(cells, 0)
            o["count"], o["at"], o["names"] = len(cells), pl, sorted(o["names"])
            if wild:
                o["wild"] = wild
        return dict(sorted(out.items(), key=lambda x: -x[1]["count"]))

    # ---------- all ----------
    def build(self):
        db = self.db
        self.food = {k for k, r in db.recs.items() if self.is_food(r)}
        made, used = self.recipes()
        self.index()
        ingr = {k for k in used if k not in self.food and any(p in self.food for p, _ in used[k])}
        items = {}
        for k in sorted(self.food | ingr):
            r = db.recs.get(k)
            if r is None:
                continue
            e = self.item(k, r)
            if k in made:
                e["rec"] = sorted(made[k], key=lambda x: x["k"])
            if k in used:
                e["used"] = [[db.keystr(p), n] for p, n in sorted(set(used[k]), key=lambda x: (x[1] or "", x[0]))][:60]
            s = self.source(k)
            if s:
                e["src"] = s
            items[db.keystr(k)] = e
        fx = {db.keystr(k): m for k in sorted(self.bd._want_mgef) if (m := self.bd.mgef(k))}
        for m in fx.values():
            if "<Global=" in m.get("desc", ""):
                m["desc"] = db.fill_globals(m["desc"])
        st = self.stations({r["st"] for l in made.values() for r in l})
        mods = [{x: m[x] for x in ("f", "n", "nx", "g") if x in m} for m in mod_table(self, self.p, self.stock_mods)]
        return {"schema": 1, "items": dict(sorted(items.items())), "fx": fx, "stations": st, "mods": mods, "strong": self.strong_stomach()}

    def strong_stomach(self):
        """Who can eat raw food: races and abilities that carry Requiem's REQ_StrongStomach keyword."""
        db, out = self.db, set()
        fx = {k for k, r in db.recs.items() if r.type == "MGEF" and "REQ_StrongStomach" in db.kw_edids(r)}
        for k, r in db.recs.items():
            if r.type == "RACE" and "REQ_StrongStomach" in db.kw_edids(r) and db.text(r):
                d = r.first("DATA")
                if d and u32(d, 32) & 1:
                    out.add(("race", db.text(r)))
            elif r.type == "SPEL" and any(st == "EFID" and db.ref(r.pi, u32(v)) in fx for st, v in r.subs()):
                out.add(("ability", db.text(r) or db.edid(r)))
        return sorted(map(list, out))
