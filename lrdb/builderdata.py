"""Round 2 builder data (builder.json): game settings, perk effects (entry points with their conditions), the spells and magic
effects perks and races use, playable races, and potions/food/poisons. Read-only; values keep 6 significant digits.

Layouts were checked against known records on 2026-12-20 (probes/probe_layouts.py):
- PERK effect EPFD for the actor-value functions (EPFT 2) is two floats: the actor value index stored as a float, then the multiplier.
- MGEF DATA: flags @0, base cost @4, skill @12, resist AV @16, minimum skill @40, archetype @64, primary AV @68, cast type @80,
  delivery @84, second AV @88, second AV weight @60.
- RACE DATA: 7 skill boosts (u8 AV, s8 boost) @0, flags @32, starting health/magicka/stamina @36/40/44, carry weight @48,
  health/magicka/stamina regen @84/88/92, unarmed damage @96, unarmed reach @100.
"""
import struct
from . import tables as T

SCHEMA = 1
VANILLA = {"skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm"}
RUN_ON = {0: "Subject", 1: "Target", 2: "Reference", 3: "Combat target", 4: "Linked reference", 5: "Quest alias",
          6: "Package data", 7: "Event data"}
OPS = {0: "==", 1: "!=", 2: ">", 3: ">=", 4: "<", 5: "<="}
EFFECT_TYPES = {0: "quest", 1: "ability", 2: "entry"}
SPELL_TYPE = {0: "Spell", 1: "Disease", 2: "Greater power", 3: "Lesser power", 4: "Ability", 5: "Poison", 6: "Addition", 7: "Voice"}


def u32(b, o=0): return struct.unpack_from("<I", b, o)[0]
def i32(b, o=0): return struct.unpack_from("<i", b, o)[0]
def f32(b, o=0): return struct.unpack_from("<f", b, o)[0]


def sig(x):
    """6 significant digits; ints stay ints (multipliers like 1.025 survive, float noise doesn't)."""
    if x != x or x in (float("inf"), float("-inf")):
        return None
    y = float("%.6g" % x)
    return int(y) if y == int(y) and abs(y) < 1e15 else y


class BuilderData:
    def __init__(self, db):
        self.db = db
        self.spells, self.mgefs = {}, {}
        self._want_spells, self._want_mgef = set(), set()
        self._want_flst = set()                           # form lists that IsInList conditions point at (R2.4)

    # ---------- conditions ----------
    def param(self, pi, ptype, raw):
        db = self.db
        if ptype in ("None", None):
            return None
        if ptype == "ActorValue":
            return T.ACTOR_VALUES.get(i32(struct.pack("<I", raw)), "AV %d" % raw)
        if ptype in T.FORM_PARAM_TYPES:
            if raw == 0:
                return None
            k = db.ref(pi, raw)
            out = {"k": db.keystr(k)}
            n = db.name_of(k)
            if n:
                out["n"] = n
            r = db.recs.get(k)
            if r is not None:
                ed = db.edid(r)
                if ed and ed != n:
                    out["ed"] = ed
            return out
        return i32(struct.pack("<I", raw))

    def cond(self, pi, v):
        db = self.db
        if len(v) < 28:
            return None
        op = v[0]
        fn = struct.unpack_from("<H", v, 8)[0]
        p1t, p2t = T.COND_PARAMS.get(fn, ("None", "None"))   # functions Mutagen lists no parameters for take none
        c = {"f": T.COND_FUNCS.get(fn, "Function %d" % fn), "op": OPS.get(op >> 5, "?")}
        if op & 0x04:
            gk = db.ref(pi, u32(v, 4))
            c["v"] = {"global": db.keystr(gk), "n": db.edid(db.recs[gk]) if gk in db.recs else None}
        else:
            c["v"] = sig(f32(v, 4))
        a = self.param(pi, p1t, u32(v, 12))
        if a is not None:
            c["a"] = a
            if fn == 372:                                 # IsInList: keep the list's members for the calculators
                self._want_flst.add(db.ref(pi, u32(v, 12)))
        b = self.param(pi, p2t, u32(v, 16))
        if b is not None:
            c["b"] = b
        ro = u32(v, 20)
        if ro:
            c["on"] = RUN_ON.get(ro, ro)
        if ro == 2 and u32(v, 24):
            c["ref"] = db.keystr(db.ref(pi, u32(v, 24)))
        if op & 0x01:
            c["or"] = 1
        if op & 0x10:
            c["swap"] = 1
        return c

    def conds(self, r, vs):
        return [c for c in (self.cond(r.pi, v) for v in vs) if c]

    # ---------- game settings ----------
    def gmst(self):
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "GMST":
                continue
            ed = db.edid(r)
            d = r.first("DATA")
            if not ed or d is None:
                continue
            t = ed[0]
            if t == "f" and len(d) >= 4:
                v = sig(f32(d))
            elif t in "iu" and len(d) >= 4:
                v = i32(d)
            elif t == "b" and len(d) >= 4:
                v = bool(u32(d))
            else:
                continue   # string settings: UI text, not needed by the builder
            plugins = [db.pname(i) for i in r.chain]
            e = {"v": v, "by": plugins[-1]}
            if len(plugins) > 1 or plugins[0].lower() not in VANILLA:
                e["mod"] = 1      # set or overridden by a plugin other than the base game (the value may still equal vanilla)
            out[ed] = e
        return dict(sorted(out.items(), key=lambda kv: kv[0].lower()))

    # ---------- perks ----------
    def perk(self, r):
        db = self.db
        rec_conds, fx, cur, tab = [], [], None, None
        data = nnam = None
        for st, v in r.subs():
            if st == "PRKE":
                cur = {"t": EFFECT_TYPES.get(v[0], v[0]), "rank": v[1], "prio": v[2] if len(v) > 2 else 0}
                fx.append(cur)
                tab = None
                continue
            if cur is None:
                if st == "CTDA":
                    rec_conds.append(v)
                elif st == "DATA":
                    data = v
                elif st == "NNAM":
                    nnam = v
                continue
            if st == "DATA":
                if cur["t"] == "entry" and len(v) >= 3:
                    cur["ep"] = T.ENTRY_POINTS.get(v[0], "Entry point %d" % v[0])
                    cur["epi"] = v[0]
                    cur["fn"] = T.EP_FUNCTIONS.get(v[1], "Function %d" % v[1])
                elif cur["t"] == "ability" and len(v) >= 4:
                    k = db.ref(r.pi, u32(v))
                    cur["spell"] = db.keystr(k)
                    self._want_spells.add(k)
                elif cur["t"] == "quest" and len(v) >= 5:
                    cur["quest"] = db.keystr(db.ref(r.pi, u32(v)))
                    cur["stage"] = v[4]
            elif st == "PRKC":
                tab = {"tab": struct.unpack_from("b", v)[0], "c": []}
                cur.setdefault("tabs", []).append(tab)
            elif st == "CTDA" and tab is not None:
                c = self.cond(r.pi, v)
                if c:
                    tab["c"].append(c)
            elif st == "EPFT":
                cur["vt"] = v[0]
            elif st == "EPFD":
                vt = cur.get("vt")
                if vt == 1 and len(v) >= 4:
                    cur["val"] = sig(f32(v))
                elif vt == 2 and len(v) >= 8 and cur.get("fn") == "AddRangeToValue":
                    cur["from"], cur["to"] = sig(f32(v)), sig(f32(v, 4))
                elif vt == 2 and len(v) >= 8:
                    cur["av"] = T.ACTOR_VALUES.get(int(f32(v)), "AV %d" % int(f32(v)))
                    cur["val"] = sig(f32(v, 4))
                elif vt == 3 and len(v) >= 4:
                    cur["lvli"] = db.keystr(db.ref(r.pi, u32(v)))
                elif vt in (4, 5) and len(v) >= 4:
                    k = db.ref(r.pi, u32(v))
                    cur["spell"] = db.keystr(k)
                    self._want_spells.add(k)
                elif vt in (6, 7):
                    if vt == 7 and len(v) == 4:
                        pl = db.p.plugins[r.pi]
                        s = db.strings.get(pl.lname, u32(v), "strings") if pl.header.localized else None
                        cur["text"] = s
                    else:
                        cur["text"] = v.rstrip(b"\0").decode("cp1252", "replace")
            elif st == "EPF2" and len(v) == 4:
                pl = db.p.plugins[r.pi]
                if pl.header.localized:
                    cur["label"] = db.strings.get(pl.lname, u32(v), "strings")
            elif st == "PRKF":
                cur = None
        for e in fx:
            e.pop("vt", None)
            if "tabs" in e:
                e["tabs"] = [t for t in e["tabs"] if t["c"]] or None
                if e["tabs"] is None:
                    del e["tabs"]
        out = {"n": db.text(r) or db.edid(r), "ed": db.edid(r), "fx": fx}
        if data and len(data) >= 5:
            out["ranks"], out["playable"], out["hidden"] = data[2], bool(data[3]), bool(data[4])
            if data[0]:
                out["trait"] = 1
        rc = self.conds(r, rec_conds)
        if rc:
            out["req"] = rc
        if nnam and u32(nnam):
            out["next"] = db.keystr(db.ref(r.pi, u32(nnam)))
        if r.first("VMAD") is not None:
            out["script"] = 1     # Papyrus: its effects aren't modelled (DESIGN-r2 §4)
        return out

    def perks(self):
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type == "PERK":
                try:
                    out[db.keystr(k)] = self.perk(r)
                except (struct.error, IndexError, ValueError) as ex:
                    db.log("builder: skip perk %s: %s" % (db.keystr(k), ex))
        return dict(sorted(out.items()))

    # ---------- spells and magic effects ----------
    def effect_list(self, r):
        """EFID/EFIT/CTDA blocks of a SPEL/ALCH/ENCH/INGR, raw (hidden helper effects kept: abilities rely on them)."""
        db, out, cur = self.db, [], None
        for st, v in r.subs():
            if st == "EFID":
                k = db.ref(r.pi, u32(v))
                cur = {"m": db.keystr(k)}
                self._want_mgef.add(k)
                out.append(cur)
            elif st == "EFIT" and cur is not None and len(v) >= 12:
                cur["mag"], cur["area"], cur["dur"] = sig(f32(v, 0)), u32(v, 4), u32(v, 8)
            elif st == "CTDA" and cur is not None:
                c = self.cond(r.pi, v)
                if c:
                    cur.setdefault("c", []).append(c)
        return out

    def spell(self, k):
        db = self.db
        r = db.recs.get(k)
        if r is None or r.type not in ("SPEL", "ENCH", "SCRL"):
            return None
        out = {"n": db.text(r) or db.edid(r), "ed": db.edid(r), "rt": r.type}
        sp = r.first("SPIT") if r.type != "ENCH" else r.first("ENIT")
        if r.type == "SPEL" and sp and len(sp) >= 24:
            out["cost"] = u32(sp, 0)
            out["type"] = SPELL_TYPE.get(u32(sp, 8), u32(sp, 8))
            out["cast"], out["deliv"] = u32(sp, 16), u32(sp, 20)
            if len(sp) >= 36 and u32(sp, 32):             # casting perk (Novice..Master <School>): SpellHasCastingPerk checks it
                out["perk"] = db.keystr(db.ref(r.pi, u32(sp, 32)))
        out["fx"] = self.effect_list(r)
        return out

    def mgef(self, k):
        db = self.db
        r = db.recs.get(k)
        if r is None:
            return None
        d = r.first("DATA")
        out = {"n": db.text(r) or db.edid(r), "ed": db.edid(r)}
        if d and len(d) >= 92:
            out["flags"] = u32(d, 0)
            out["arch"] = T.ARCHETYPES.get(u32(d, 64), u32(d, 64))
            av1, av2 = i32(d, 68), i32(d, 88)
            if av1 >= 0:
                out["av"] = T.ACTOR_VALUES.get(av1, av1)
            if av2 >= 0:
                out["av2"], out["av2w"] = T.ACTOR_VALUES.get(av2, av2), sig(f32(d, 60))
            sk, rs = i32(d, 12), i32(d, 16)
            if sk >= 0:
                out["skill"] = T.ACTOR_VALUES.get(sk, sk)
            if rs >= 0:
                out["resist"] = T.ACTOR_VALUES.get(rs, rs)
            out["cost"] = sig(f32(d, 4))
            out["cast"], out["deliv"] = u32(d, 80), u32(d, 84)
            if u32(d, 0) & 0x1:
                out["hostile"] = 1
            if u32(d, 0) & 0x8000:
                out["hideui"] = 1
        desc = db.text(r, "DNAM")
        if desc:
            out["desc"] = desc
        kw = db.kw_edids(r)
        if kw:
            out["kw"] = kw
        if r.first("VMAD") is not None:
            out["script"] = 1
        c = self.conds(r, r.all("CTDA"))
        if c:
            out["c"] = c
        return out

    # ---------- races ----------
    def races(self):
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "RACE":
                continue
            d = r.first("DATA")
            if not d or len(d) < 104 or not (u32(d, 32) & 0x1):    # playable only
                continue
            boosts = {}
            for i in range(0, 14, 2):
                if d[i] != 0xFF and struct.unpack_from("b", d, i + 1)[0]:
                    boosts[T.ACTOR_VALUES.get(d[i], d[i])] = struct.unpack_from("b", d, i + 1)[0]
            spells = []
            for st, v in r.subs():
                if st == "SPLO" and len(v) >= 4:
                    sk = db.ref(r.pi, u32(v))
                    spells.append(db.keystr(sk))
                    self._want_spells.add(sk)
            out[db.keystr(k)] = {
                "n": db.text(r) or db.edid(r), "ed": db.edid(r), "skills": boosts,
                "health": sig(f32(d, 36)), "magicka": sig(f32(d, 40)), "stamina": sig(f32(d, 44)), "carry": sig(f32(d, 48)),
                "regen": {"health": sig(f32(d, 84)), "magicka": sig(f32(d, 88)), "stamina": sig(f32(d, 92))},
                "unarmed": sig(f32(d, 96)), "reach": sig(f32(d, 100)), "spells": spells, "desc": db.text(r, "DESC") or "",
                "kw": db.kw_edids(r)}
        return dict(sorted(out.items()))

    # ---------- potions, food, poisons ----------
    def alch(self):
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "ALCH":
                continue
            n = db.text(r)
            if not n:
                continue
            en = r.first("ENIT")
            flags = u32(en, 4) if en and len(en) >= 8 else 0
            kind = "poison" if flags & 0x20000 else "food" if flags & 0x2 else "potion"
            e = {"n": n, "kind": kind, "fx": self.effect_list(r)}
            if en and len(en) >= 4:
                e["value"] = i32(en, 0)
            w = r.first("DATA")
            if w and len(w) >= 4:
                e["weight"] = sig(f32(w))
            out[db.keystr(k)] = e
        return dict(sorted(out.items()))

    # ---------- all ----------
    def build(self, pack_id):
        g = self.gmst()
        perks = self.perks()
        races = self.races()
        alch = self.alch()
        self.want_buffs()
        done = set()
        while self._want_spells - done:                   # spells can point at more spells only via effects; one pass is enough
            for k in sorted(self._want_spells - done):
                done.add(k)
                s = self.spell(k)
                if s:
                    self.spells[self.db.keystr(k)] = s
        for k in sorted(self._want_mgef):
            m = self.mgef(k)
            if m:
                self.mgefs[self.db.keystr(k)] = m
        flst = self.flst()
        return {"schema": SCHEMA, "pack": pack_id, "gmst": g, "perks": perks, "races": races,
                "spells": dict(sorted(self.spells.items())), "mgef": dict(sorted(self.mgefs.items())), "alch": alch,
                "sets": self.sets(), "player": self.player(), "ammo": self.ammo(), "atk": self.atk(), "flst": flst}

    # ---------- R2.3 buffs: item enchantments and self-cast spells/powers, with their magic effects ----------
    def want_buffs(self):
        """Every ENCH (worn and weapon enchantments) and every self-delivered spell or power, so the calculators can read
        their effects through the MGEF records (actor value, archetype, flags) instead of matching effect names."""
        db = self.db
        for k, r in db.recs.items():
            if r.type == "ENCH":
                self._want_spells.add(k)
            elif r.type == "SPEL":
                sp = r.first("SPIT")
                # R2.4: every named spell or power (any delivery), so the spell calculator has each effect's conditions
                if sp and len(sp) >= 24 and u32(sp, 8) in (0, 2, 3) and db.text(r):
                    self._want_spells.add(k)

    def flst(self):
        """Form lists named by IsInList conditions (perks, spells, effects): list key -> {ed, m: member keys}. Nested lists
        are flattened (a FLST member that is itself a FLST)."""
        db, out = self.db, {}
        def members(k, seen):
            r = db.recs.get(k)
            if r is None or r.type != "FLST" or k in seen:
                return []
            seen.add(k)
            res = []
            for st, v in r.subs():
                if st == "LNAM" and len(v) >= 4:
                    mk = db.ref(r.pi, u32(v))
                    mr = db.recs.get(mk)
                    res += members(mk, seen) if mr is not None and mr.type == "FLST" else [db.keystr(mk)]
            return res
        for k in sorted(self._want_flst, key=lambda x: db.keystr(x)):
            r = db.recs.get(k)
            if r is not None and r.type == "FLST":
                out[db.keystr(k)] = {"ed": db.edid(r), "m": sorted(set(members(k, set())))}
        return out

    # ---------- R2.2 weapons ----------
    def player(self):
        """Perks on the Player record (PRKR): Requiem's always-on mechanics (armor penetration, sneak rules, power modifiers...)."""
        db = self.db
        r = db.recs.get(next((k for k in db.recs if db.keystr(k) == "Skyrim.esm:000007"), None))
        out = {}
        if r is not None:
            for st, v in r.subs():
                if st == "PRKR" and len(v) >= 4:
                    k = db.ref(r.pi, u32(v))
                    pr = db.recs.get(k)
                    out[db.keystr(k)] = (db.edid(pr) if pr is not None else None) or ""
        return dict(sorted(out.items()))

    def ammo(self):
        """Arrows and bolts: DATA projectile @0, flags @4 (0x2 non-playable), damage @8, value @12, weight @16."""
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "AMMO":
                continue
            n, d = db.text(r), r.first("DATA")
            if not n or not d or len(d) < 12 or u32(d, 4) & 0x2:
                continue
            e = {"n": n, "dmg": sig(f32(d, 8)), "kw": db.kw_edids(r)}
            if len(d) >= 20:
                e["weight"] = sig(f32(d, 16))
            out[db.keystr(k)] = e
        return dict(sorted(out.items()))

    def atk(self):
        """Playable races' attack data: event name -> [damage mult, attack-type keyword]. Probed 2026-12-20 (probes/probe_r22.py):
        humanoid power attacks are x2.0, dual-wield power x1.5, MCO combo events x2.2 / x1.2."""
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "RACE":
                continue
            d = r.first("DATA")
            if not d or len(d) < 104 or not (u32(d, 32) & 0x1):
                continue
            ev, cur = {}, None
            for st, v in r.subs():
                if st == "ATKD" and len(v) >= 32:
                    t = u32(v, 28)
                    cur = [sig(f32(v, 0)), (db.edid(db.recs.get(db.ref(r.pi, t))) or None) if t else None]
                elif st == "ATKE" and cur is not None:
                    ev[v.rstrip(b"\0").decode("latin1")] = cur
                    cur = None
            out[db.keystr(k)] = dict(sorted(ev.items()))
        return dict(sorted(out.items()))

    # ---------- armor sets: keyword -> armor pieces, for the keywords set bonuses count (WornApparelHasKeywordCount) ----------
    def sets(self):
        want = set()
        for s in self.spells.values():
            for f in s.get("fx", []):
                for c in f.get("c", []):
                    if c.get("f") == "WornApparelHasKeywordCount":
                        a = c.get("a") or {}
                        if a.get("ed") or a.get("n"):
                            want.add(a.get("ed") or a.get("n"))
        db, out = self.db, {}
        for k, r in db.recs.items():
            if r.type != "ARMO":
                continue
            for kw in db.kw_edids(r):
                if kw in want:
                    out.setdefault(kw, []).append(db.keystr(k))
        return {kw: sorted(v) for kw, v in sorted(out.items())}
