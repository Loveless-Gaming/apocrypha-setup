"""Alchemy ingredients (alchemy.json): the four effects of each, price, weight, where to find it and in which hold. Its own file, so
setup files made with older apps keep working. Perks and settings come from builder.json; the potion rules live in site/src/alchemy.js.

Shapes (keys are "Plugin.esp:XXXXXX"):
- items: {n, e, fx: [{m, mag, dur}], value, weight, add/by (mod indexes), src: as food.json plus catch: [[critter, spots]],
          holds: {hold: [sellers, plants, critter spots, lying about]}}
- fx: magic effects by key, as builder.json "mgef"
"""
import collections, struct
from .build import u32, i32, f32
from .builderdata import sig
from .food import FoodData, FOOD_KEEP, FOOD_REFS, _holding
from .entities import _qa
from .emit import mod_table


def vmad_props(v, resolve):
    """[(script, property, [form keys])]: the object properties of a record's scripts (single ones and lists)."""
    out, o = [], 0

    def n(fmt):
        nonlocal o
        x = struct.unpack_from("<" + fmt, v, o)[0]
        o += struct.calcsize(fmt)
        return x

    def s():
        nonlocal o
        k = n("H")
        o += k
        return v[o - k:o].decode("cp1252", "replace")

    def obj():
        a = (n("H"), n("H"), n("I")) if fmt_ == 2 else (0, 0, n("I"))[:2] + (None,)
        if fmt_ == 2:
            return a[2]
        f = u32(v, o - 4)
        n("I")
        return f

    ver, fmt_ = n("h"), n("h")
    for _ in range(n("H")):
        name = s()
        if ver >= 4:
            n("B")
        for _ in range(n("H")):
            pn, t = s(), n("B")
            if ver >= 4:
                n("B")
            forms = []
            for _ in range(n("I") if t > 10 else 1):
                k = t - 10 if t > 10 else t
                if k == 1:
                    f = obj()
                    if f:
                        forms.append(resolve(f))
                elif k == 2:
                    s()
                elif k in (3, 4):
                    n("I")
                elif k == 5:
                    n("B")
                elif k == 0:
                    pass
                else:
                    raise ValueError("property type %d" % t)
            if forms:
                out.append((name, pn, forms))
    return out


def ingredients(db, bd):
    """{key: name, effects, price, weight} of every ingredient with a name: what the site needs from a setup, too."""
    out = {}
    for k, r in db.recs.items():
        if r.type != "INGR" or not db.text(r):
            continue
        e, d = {"n": db.text(r), "fx": bd.effect_list(r)}, r.first("DATA")
        for f in e["fx"]:
            for x in [x for x in ("area",) if x in f and not f[x]]:
                del f[x]
        if d and len(d) >= 8:
            e["value"], e["weight"] = i32(d, 0), sig(f32(d, 4))
        e["e"] = db.edid(r)
        out[db.keystr(k)] = e
    return dict(sorted(out.items()))


def effects(db, bd, items):
    want = {f["m"] for x in items.values() for f in x["fx"]}
    out = {db.keystr(k): m for k in sorted(bd._want_mgef) if db.keystr(k) in want and (m := bd.mgef(k))}
    for m in out.values():
        if "<Global=" in m.get("desc", ""):
            m["desc"] = db.fill_globals(m["desc"])
    return out


class AlchemyData(FoodData):
    keep, ref_bases = FOOD_KEEP | {"ACTI"}, FOOD_REFS | {"ACTI"}

    # ---------- critters and plants that a script hands over ----------
    def index(self):
        super().index()
        db, refer = self.db, collections.defaultdict(set)       # form -> activators whose scripts name it
        self.script, bad = {}, 0
        for k, r in db.recs.items():
            v = r.first("VMAD") if r.type == "ACTI" else None
            if v is None:
                continue
            try:
                props = vmad_props(v, lambda f, pi=r.pi: db.ref(pi, f))
            except (struct.error, ValueError):
                bad += 1
                continue
            self.script[k] = props
            for _, _, forms in props:
                for f in forms:
                    refer[f].add(k)
                    if db.recs.get(f) is not None and db.recs[f].type == "FLST":
                        for m in db.recs[f].all("LNAM"):
                            refer[db.ref(db.recs[f].pi, u32(m))].add(k)
        self.log("activators with scripts: %d (%d unreadable)" % (len(self.script), bad))
        self.caught = collections.defaultdict(set)
        for k, r in db.recs.items():
            if r.type != "INGR":
                continue
            for a in refer.get(k, ()):
                names = " ".join(s for s, _, _ in self.script[a]).lower()
                if "critter" in names or "firefly" in names or "fish" in names:
                    self.caught[k].add(a)
                elif db.text(db.recs[a]):
                    self.holders[k].add((a, "plant"))
        self.spots = {}                                         # critter -> cells of the spots that make it
        for a in {a for l in self.caught.values() for a in l}:
            c = list(self.placed.get(a, []))
            for sp in refer.get(a, ()):
                if sp != a:
                    c += self.placed.get(sp, [])
            self.spots[a] = c
        self._holds()

    # ---------- holds ----------
    def _holds(self):
        """Cell -> hold. Interiors and named places through their location; open country takes the nearest named cell's hold."""
        db, loc = self.db, {}

        def of(lk, depth=0):
            if lk not in loc:
                r = db.recs.get(lk)
                if r is None or r.type != "LCTN" or depth > 12:
                    loc[lk] = None
                elif "LocTypeHold" in db.kw_edids(r):
                    loc[lk] = db.text(r)
                else:
                    loc[lk] = of(db.ref(r.pi, u32(r.first("PNAM"))), depth + 1) if r.first("PNAM") else None
            return loc[lk]

        self.hold, grid, todo = {}, collections.defaultdict(dict), []
        for k, r in db.recs.items():
            if r.type != "CELL":
                continue
            x, c, w = r.first("XLCN"), r.first("XCLC"), db.cell_wrld.get(k)
            h = of(db.ref(r.pi, u32(x))) if x else None
            if h:
                self.hold[k] = h
                if c and w:
                    grid[w][(i32(c, 0), i32(c, 4))] = h
            elif c and w:
                todo.append((k, w, i32(c, 0), i32(c, 4)))
        near = 0
        for k, w, x, y in todo:
            if w not in grid:        # a world with no named cell at all
                continue
            for d in range(1, 13):
                ring = collections.Counter(h for dx in range(-d, d + 1) for dy in range(-d, d + 1) if max(abs(dx), abs(dy)) == d
                                           and (h := grid[w].get((x + dx, y + dy))))
                if ring:
                    self.hold[k] = ring.most_common(1)[0][0]
                    near += 1
                    break
        self.log("holds: %d cells by their location, %d by the nearest one, %d open cells without" % (len(self.hold) - near, near, len(todo) - near))
        by = collections.defaultdict(collections.Counter)       # place name -> hold, for shops
        for k, h in self.hold.items():
            nm = self.places([k], 1)[0]
            if nm:
                by[nm[0][0]][h] += 1
        self.place_hold = {n: c.most_common(1)[0][0] for n, c in by.items()}

    def source(self, k):
        s = super().source(k)
        holds = collections.defaultdict(lambda: [0, 0, 0, 0])
        for at in {at for _, at in s.get("sold", [])}:
            if at in self.place_hold:
                holds[self.place_hold[at]][0] += 1

        def add(cells, i):
            for c in cells:
                if c in self.hold:
                    holds[self.hold[c]][i] += 1
        c = collections.Counter()
        for a in self.caught.get(k, ()):
            n = self.spots[a]
            if n:
                c[self.db.text(self.db.recs[a]) or self.db.text(self.db.recs[k])] += len(n)
                add(n, 2)
        if c:
            s["catch"] = [list(x) for x in c.most_common(6)]
        for h, t in self.holders.get(k, ()):
            if t == "plant":
                add(self.placed.get(h, []), 1)
        add(self.placed.get(k, []), 3)
        if holds:
            s["holds"] = dict(sorted(holds.items()))
        return s

    # ---------- all ----------
    def build(self):
        db = self.db
        items = ingredients(db, self.bd)
        self.index()
        for ks, e in items.items():
            k = self._key(ks)
            r = db.recs[k]
            e["add"] = self.mod_idx(db.p.pos.get(k[0], r.chain[0]))
            by = [i for i in dict.fromkeys(self.mod_idx(pi) for pi in r.chain[1:]) if i != e["add"]]
            if by:
                e["by"] = by
            s = self.source(k)
            if s:
                e["src"] = s
        fx = effects(db, self.bd, items)
        mods = [{x: m[x] for x in ("f", "n", "nx", "g") if x in m} for m in mod_table(self, self.p, self.stock_mods)]
        return {"schema": 1, "items": items, "fx": fx, "mods": mods}
