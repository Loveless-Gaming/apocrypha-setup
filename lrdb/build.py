"""Read a Profile's load order and produce the database: entities (weapons, armor, spells, perks, books) with winning
overrides resolved, override chains, mods, recipes, perk trees, tomes and where-to-find links. Read-only."""
import struct, zlib, time, collections, re, os
from .esp import subrecords, RF_DELETED, RF_DISABLED, RF_COMPRESSED
from .strings import Strings
from . import gamedata as G
from . import tables as T

KEEP = {"WEAP", "ARMO", "AMMO", "SPEL", "MGEF", "ENCH", "BOOK", "PERK", "AVIF", "KYWD", "GLOB", "COBJ", "LVLI", "CONT",
        "NPC_", "OTFT", "MISC", "INGR", "ALCH", "SLGM", "SCRL", "KEYM", "LIGH", "CELL", "LCTN", "WRLD", "FLST", "SHOU", "QUST",
        "GMST", "RACE", "LVLN"}
REF_BASES = {"WEAP", "ARMO", "BOOK", "AMMO", "CONT", "NPC_", "SCRL"}
ITEMS = {"WEAP", "ARMO", "AMMO", "BOOK", "MISC", "INGR", "ALCH", "SLGM", "SCRL", "KEYM", "LIGH"}
LSTRING = {"FULL": "strings", "DESC": "dlstrings", "CNAM": "dlstrings", "DNAM": "strings", "SHRT": "strings"}


def u32(b, o=0): return struct.unpack_from("<I", b, o)[0]
def i32(b, o=0): return struct.unpack_from("<i", b, o)[0]
def f32(b, o=0): return struct.unpack_from("<f", b, o)[0]
def u16(b, o=0): return struct.unpack_from("<H", b, o)[0]
def rnd(x, n=2):
    x = round(x, n)
    return int(x) if x == int(x) else x


class Rec:
    __slots__ = ("type", "key", "pi", "rfl", "raw", "chain", "cell", "wrld", "_subs")

    def __init__(self, type_, key, pi, rfl, raw, cell, wrld):
        self.type, self.key, self.pi, self.rfl, self.raw, self.cell, self.wrld = type_, key, pi, rfl, raw, cell, wrld
        self.chain = [pi]
        self._subs = None

    def subs(self):
        if self._subs is None:
            d = self.raw
            if self.rfl & RF_COMPRESSED:
                d = zlib.decompress(d[4:])
            self._subs = subrecords(d)
        return self._subs

    def first(self, t):
        for st, v in self.subs():
            if st == t:
                return v
        return None

    def all(self, t):
        return [v for st, v in self.subs() if st == t]


class DB:
    def __init__(self, profile, log=print, keep=KEEP, ref_bases=REF_BASES):
        self.p, self.log, self.keep, self.ref_bases = profile, log, keep, ref_bases
        self.strings = Strings(profile)
        self.recs = {}          # key -> Rec (winner, with chain)
        self.refs = {}          # ref key -> (base key, cell key, plugin idx) ; None if deleted
        self.cell_wrld = {}
        self.skipped = []       # keys (as keystr) of records a reader couldn't parse: entities.py, Builder.build

    # ---------- pass 1: walk ----------
    def walk(self):
        t0 = time.time()
        recs, refs = self.recs, self.refs
        for pl in self.p.plugins:
            try:
                for typ, rfl, fid, off, dsz, cell, wrld in pl.walk():
                    if typ in ("REFR", "ACHR"):
                        key = pl.key(fid)
                        if rfl & RF_DELETED:
                            refs[key] = None
                            continue
                        mm = pl._mm
                        d = mm[off:off + dsz]
                        if rfl & RF_COMPRESSED:
                            d = zlib.decompress(d[4:])
                        base = None
                        i = 0
                        while i + 6 <= len(d):
                            st = d[i:i + 4]
                            ln = u16(d, i + 4)
                            if st == b"NAME":
                                base = pl.key(u32(d, i + 6))
                                break
                            i += 6 + ln
                        if base is None:
                            continue
                        b = recs.get(base)
                        if b is None or b.type not in self.ref_bases:
                            if key in refs:
                                refs[key] = None
                            continue
                        refs[key] = (base, pl.key(cell) if cell is not None else None, pl.index, bool(rfl & RF_DISABLED))
                        continue
                    if typ not in self.keep:
                        continue
                    key = pl.key(fid)
                    r = recs.get(key)
                    raw = pl._mm[off:off + dsz]
                    if r is None:
                        recs[key] = Rec(typ, key, pl.index, rfl, raw, None, None)
                        r = recs[key]
                    else:
                        r.chain.append(pl.index)
                        r.pi, r.rfl, r.raw, r._subs = pl.index, rfl, raw, None
                    if typ == "CELL" and wrld is not None:
                        self.cell_wrld[key] = pl.key(wrld)
            finally:
                pl.close()
        self.log("walk: %d records kept, %d refs, %.1fs" % (len(recs), sum(1 for v in refs.values() if v), time.time() - t0))

    # ---------- helpers ----------
    def pname(self, pi):
        return self.p.plugins[pi].name

    def keystr(self, key):
        pi = self.p.pos.get(key[0])
        return "%s:%06X" % (self.p.plugins[pi].name if pi is not None else key[0], key[1])

    def text(self, r, sub="FULL"):
        v = r.first(sub)
        if v is None:
            return None
        pl = self.p.plugins[r.pi]
        if pl.header.localized and len(v) == 4:
            s = self.strings.get(pl.lname, u32(v), LSTRING.get(sub, "strings"))
            return s
        return v.rstrip(b"\0").decode("utf-8", "replace") if not _is_cp(v) else v.rstrip(b"\0").decode("cp1252", "replace")

    def edid(self, r):
        v = r.first("EDID")
        return v.rstrip(b"\0").decode("cp1252", "replace") if v else ""

    def ref(self, pi, fid):
        """FormID inside a record of plugin index pi -> key."""
        return self.p.plugins[pi].key(fid)

    def name_of(self, key):
        r = self.recs.get(key)
        if r is None:
            return None
        return self.text(r) or self.edid(r)

    def kw_edids(self, r):
        v = r.first("KWDA")
        if not v:
            return []
        out = []
        for i in range(0, len(v) - 3, 4):
            k = self.recs.get(self.ref(r.pi, u32(v, i)))
            if k is not None:
                out.append(self.edid(k))
        return out

    def ctdas(self, r, only=None, stop=None):
        """CTDA conditions; stop = subrecord type that ends the record-level block (PERK: PRKE starts the effects)."""
        out = []
        if stop:
            vs = []
            for t, v in r.subs():
                if t == stop:
                    break
                if t == "CTDA":
                    vs.append(v)
        else:
            vs = r.all("CTDA")
        for v in vs:
            if len(v) < 28:
                continue
            op = v[0]
            fn = u16(v, 8)
            p1 = u32(v, 12)
            cmp_ = f32(v, 4)
            c = {"fn": T.COND_FUNCS.get(fn, "Function %d" % fn), "op": G.OPS.get(op >> 5, "?"), "v": rnd(cmp_), "or": bool(op & 1)}
            if op & 0x04:   # compare to global
                gk = self.ref(r.pi, u32(v, 4))
                c["v"] = self.name_of(gk) or "global"
            p1t = T.COND_PARAMS.get(fn, ("None", "None"))[0]
            if p1t in T.FORM_PARAM_TYPES and p1:
                k = self.ref(r.pi, p1)
                c["ref"] = self.keystr(k)
                c["refn"] = self.name_of(k)
            elif p1t == "ActorValue":
                c["av"] = G.AV.get(p1) or T.ACTOR_VALUES.get(p1, "AV %d" % p1)
            out.append(c)
        return out

    # ---------- cells / locations ----------
    def cell_name(self, ck):
        if ck is None:
            return None
        if not hasattr(self, "_cellcache"):
            self._cellcache = {}
        if ck in self._cellcache:
            return self._cellcache[ck]
        r = self.recs.get(ck)
        out = None
        if r is not None:
            data = r.first("DATA")
            interior = bool(data and data[0] & 1)
            nm = self.text(r)
            loc = r.first("XLCN")
            locn = self.name_of(self.ref(r.pi, u32(loc))) if loc else None
            if interior:
                out = nm or locn or self.edid(r) or None
            else:
                wk = self.cell_wrld.get(ck)
                wn = self.name_of(wk) if wk else None
                out = locn or nm or wn
                if out and wn and out != wn:
                    out = "%s (%s)" % (out, wn)
                if not out:
                    xc = r.first("XCLC")
                    out = "%s %d,%d" % (wn or "Exterior", i32(xc, 0), i32(xc, 4)) if xc else (wn or "Exterior")
        self._cellcache[ck] = out
        return out

    # ---------- magic ----------
    def effects(self, r):
        out = []
        cur = None
        for st, v in r.subs():
            if st == "EFID":
                cur = {"mgef": self.ref(r.pi, u32(v))}
                out.append(cur)
            elif st == "EFIT" and cur is not None and len(v) >= 12:
                cur["mag"], cur["area"], cur["dur"] = rnd(f32(v, 0)), u32(v, 4), u32(v, 8)
        res = []
        for e in out:
            m = self.recs.get(e["mgef"])
            if m is None:
                continue
            d = m.first("DATA")
            skill = i32(d, 12) if d and len(d) >= 16 else -1
            minlv = u32(d, 40) if d and len(d) >= 44 else 0
            flags = u32(d, 0) if d else 0
            name = self.text(m)
            if flags & 0x8000 or not name:      # "Hide in UI" helper effects (scripts, absorb/hazard hooks)
                continue
            desc = self.text(m, "DNAM") or ""
            mag, dur, area = e.get("mag", 0), e.get("dur", 0), e.get("area", 0)
            desc = desc.replace("<mag>", str(mag)).replace("<dur>", str(dur)).replace("<area>", str(area))
            desc = re.sub(r"<([^>]+)>", r"\1", desc)
            res.append({"k": self.keystr(e["mgef"]), "n": name, "mag": mag, "dur": dur, "area": area,
                        "skill": skill, "minlv": minlv, "desc": desc.strip(), "hostile": bool(flags & 0x1)})
        return res

    def ench(self, key):
        r = self.recs.get(key)
        if r is None:
            return None
        return {"k": self.keystr(key), "n": self.text(r) or self.edid(r), "fx": [
            {"n": e["n"], "desc": e["desc"], "mag": e["mag"], "dur": e["dur"]} for e in self.effects(r)]}

    def globals_(self):
        if hasattr(self, "_glob"):
            return self._glob
        g = {}
        for k, r in self.recs.items():
            if r.type == "GLOB":
                v = r.first("FLTV")
                if v:
                    g[self.edid(r).lower()] = rnd(f32(v))
        self._glob = g
        return g

    def fill_globals(self, s):
        if not s or "<" not in s:
            return s
        g = self.globals_()

        def rep(m):
            v = g.get(m.group(1).lower())
            return str(v) if v is not None else m.group(0)
        s = re.sub(r"<Global=([^>]+)>", rep, s)
        return s


def _is_cp(v):
    try:
        v.decode("utf-8")
        return False
    except UnicodeDecodeError:
        return True
