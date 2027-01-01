"""Turn the DB's winning records into site entities: weapons, armor, spells, perks, books, plus the links between them
(recipes, tempering, tomes, perk trees, leveled lists, containers, NPCs, placements)."""
import collections, html, os, re, struct
from .build import u32, i32, f32, u16, rnd, ITEMS
from . import gamedata as G

CATS = ("weapons", "armor", "spells", "perks", "books")


class Builder:
    def __init__(self, db):
        self.db = db
        self.recs = db.recs
        self.ent = {}            # key -> entity dict
        self.mods = {}           # mod folder -> index
        self.modlist = []

    # ---------- common ----------
    def mod_idx(self, folder):
        if folder not in self.mods:
            self.mods[folder] = len(self.modlist)
            self.modlist.append(folder)
        return self.mods[folder]

    def base(self, r, cat, sub):
        db = self.db
        origin_pi = db.p.pos.get(r.key[0], r.chain[0])
        e = {"k": db.keystr(r.key), "c": cat, "s": sub, "n": db.text(r) or db.edid(r), "e": db.edid(r),
             "add": self.mod_idx(db.p.plugins[origin_pi].mod), "win": db.pname(r.pi),
             "chain": [[db.pname(i), self.mod_idx(db.p.plugins[i].mod)] for i in r.chain]}
        return e

    # ---------- items ----------
    def weapon(self, r):
        db = self.db
        if r.rfl & 0x4:
            return None
        dn = r.first("DNAM")
        if dn and len(dn) >= 14 and u16(dn, 12) & 0x80:
            return None
        if not db.text(r):
            return None
        kws = db.kw_edids(r)
        anim = dn[0] if dn else 0
        sub = G.ANIM_TYPE.get(anim, "Other")
        for kw, label in G.WEAP_KW_TYPE:
            if kw in kws:
                sub = label
                break
        e = self.base(r, "weapons", sub)
        data = r.first("DATA")
        if data and len(data) >= 10:
            e["value"], e["weight"], e["dmg"] = u32(data, 0), rnd(f32(data, 4)), u16(data, 8)
        if dn and len(dn) >= 12:
            e["speed"], e["reach"] = rnd(f32(dn, 4)), rnd(f32(dn, 8))
            if len(dn) >= 100:
                e["stagger"] = rnd(f32(dn, 96))
        cr = r.first("CRDT")
        if cr and len(cr) >= 8:
            e["critdmg"] = u16(cr, 0)
        e["mat"] = _material(kws, ("WeapMaterial", "DLC1WeapMaterial", "DLC2WeaponMaterial", "REQ_WeapMaterial"))
        e["kw"] = kws
        en = r.first("EITM")
        if en:
            e["ench"] = db.ench(db.ref(r.pi, u32(en)))
            ea = r.first("EAMT")
            if ea:
                e["charge"] = u16(ea)
        t = r.first("CNAM")
        if t:
            tk = db.ref(r.pi, u32(t))
            e["tmpl"] = db.keystr(tk)
            # enchanted copies: the game takes damage from the template (CK greys the field out); many records keep a vanilla-scale
            # value (8,165 in LoreRim, 3,341 left so by Requiem.esp itself). The record's own value stays as own_dmg. In-game test 12.
            tr = db.recs.get(tk)
            td = tr.first("DATA") if tr is not None else None
            if td and len(td) >= 10 and "dmg" in e and u16(td, 8) != e["dmg"]:
                e["own_dmg"], e["dmg"] = e["dmg"], u16(td, 8)
        d = db.text(r, "DESC")
        if d:
            e["desc"] = d
        return e

    def armor(self, r):
        db = self.db
        if r.rfl & 0x4 or not db.text(r):
            return None
        bod = r.first("BOD2")
        slots, atype = [], 2
        if bod and len(bod) >= 8:
            m = u32(bod, 0)
            slots = [G.SLOTS[i] for i in range(14) if m & (1 << i) and i in G.SLOTS]
            atype = u32(bod, 4)
        elif r.first("BODT"):
            b = r.first("BODT")
            m = u32(b, 0)
            slots = [G.SLOTS[i] for i in range(14) if m & (1 << i) and i in G.SLOTS]
            atype = u32(b, 8) if len(b) >= 12 else 2
        if not slots:
            return None
        if "Shield" in slots:
            sub = "Shield"
        elif any(s in slots for s in ("Ring", "Amulet")) or (slots == ["Circlet"] and atype == 2):
            sub = "Jewelry"
        elif "Body" in slots:
            sub = "Body"
        elif "Head" in slots or "Hair" in slots or "Circlet" in slots:
            sub = "Head"
        elif "Hands" in slots or "Forearms" in slots:
            sub = "Hands"
        elif "Feet" in slots or "Calves" in slots:
            sub = "Feet"
        else:
            sub = "Other"
        e = self.base(r, "armor", sub)
        e["atype"] = G.ARMOR_TYPE.get(atype, "?")
        e["slots"] = slots
        data = r.first("DATA")
        if data and len(data) >= 8:
            e["value"], e["weight"] = i32(data, 0), rnd(f32(data, 4))
        dn = r.first("DNAM")
        if dn:
            e["ar"] = rnd(i32(dn) / 100.0)
        kws = db.kw_edids(r)
        e["kw"] = kws
        e["mat"] = _material(kws, ("ArmorMaterial", "DLC1ArmorMaterial", "DLC2ArmorMaterial", "REQ_ArmorMaterial"))
        en = r.first("EITM")
        if en:
            e["ench"] = db.ench(db.ref(r.pi, u32(en)))
        t = r.first("TNAM")
        if t:
            tk = db.ref(r.pi, u32(t))
            e["tmpl"] = db.keystr(tk)
            tr = db.recs.get(tk)                       # as for weapons: the template's armor rating, the record's own kept
            tdn = tr.first("DNAM") if tr is not None else None
            if tdn and len(tdn) >= 4 and "ar" in e and rnd(i32(tdn) / 100.0) != e["ar"]:
                e["own_ar"], e["ar"] = e["ar"], rnd(i32(tdn) / 100.0)
        d = db.text(r, "DESC")
        if d:
            e["desc"] = d
        return e

    def book(self, r):
        db = self.db
        if not db.text(r):
            return None
        d = r.first("DATA")
        flags, btype, teach = (d[0], d[1], u32(d, 4)) if d and len(d) >= 8 else (0, 0, 0)
        if flags & 0x04:
            sub = "Spell tome"
        elif flags & 0x01:
            sub = "Skill book"
        elif btype == 255 or _is_note_model(r):
            sub = "Note"
        else:
            sub = "Book"
        e = self.base(r, "books", sub)
        if d and len(d) >= 16:
            e["value"], e["weight"] = u32(d, 8), rnd(f32(d, 12))
        if flags & 0x04:
            sk = db.ref(r.pi, teach)
            e["spell"] = db.keystr(sk)
            e["spelln"] = db.name_of(sk)
        elif flags & 0x01:
            e["skill"] = G.AV.get(i32(d, 4), "?")
        t = book_html(db.text(r, "DESC"))
        if t:
            e["text"] = t
        if sub == "Note":
            e["note"] = 1
        return e

    def spell(self, r):
        db = self.db
        if not db.text(r):
            return None
        sp = r.first("SPIT")
        if not sp or len(sp) >= 12 and u32(sp, 8) not in (0, 2, 3, 7):
            return None
        stype = u32(sp, 8)
        fx = db.effects(r)
        if not fx:
            return None
        school = next((G.SCHOOLS[x["skill"]] for x in fx if x["skill"] in G.SCHOOLS), None)
        minlv = max(x["minlv"] for x in fx)
        sub = G.SPELL_TYPE[stype] if stype != 0 else (school or "Other")
        e = self.base(r, "spells", sub)
        e["stype"] = G.SPELL_TYPE.get(stype)
        e["school"] = school
        e["level"] = G.spell_level(minlv) if stype == 0 else None
        e["minlv"] = minlv
        e["cost"] = u32(sp, 0)
        if len(sp) >= 24:
            e["cast"], e["deliv"] = G.CAST.get(u32(sp, 16)), G.DELIVERY.get(u32(sp, 20))
        if len(sp) >= 36:
            pk = u32(sp, 32)
            if pk:
                k = db.ref(r.pi, pk)
                e["perk"] = db.keystr(k)
                e["perkn"] = db.name_of(k)
        e["fx"] = fx
        d = db.text(r, "DESC")
        if d:
            e["desc"] = d
        return e

    def perk(self, r):
        db = self.db
        d = r.first("DATA")
        if not db.text(r) or not d or len(d) < 4 or not d[3]:
            return None
        e = self.base(r, "perks", "Other")
        e["ranks"] = d[2]
        desc = db.fill_globals(db.text(r, "DESC") or "").replace("<br>", "\n").replace("<BR>", "\n")
        e["desc"] = desc
        conds = db.ctdas(r, stop="PRKE")
        e["req"] = [c for c in conds if c["fn"] in ("GetBaseActorValue", "GetActorValue")]
        e["conds"] = conds            # in record order; c["or"] = OR with the next condition
        nn = r.first("NNAM")
        if nn and u32(nn):
            k = db.ref(r.pi, u32(nn))
            e["next"] = db.keystr(k)
        return e

    # ---------- build all ----------
    def build(self):
        db = self.db
        fn = {"WEAP": self.weapon, "ARMO": self.armor, "BOOK": self.book, "SPEL": self.spell, "PERK": self.perk}
        for k, r in self.recs.items():
            f = fn.get(r.type)
            if f is None:
                continue
            try:
                e = f(r)
            except (struct.error, IndexError, ValueError, KeyError) as ex:
                db.log("skip %s %s: %s" % (r.type, db.keystr(k), ex))
                db.skipped.append(db.keystr(k))
                continue
            if e:
                self.ent[k] = e
        self.perk_trees()
        self.link_tomes()
        self.link_recipes()
        self.link_found()
        self.variants()
        return self.ent

    def perk_trees(self):
        db = self.db
        keystr_to_key = {e["k"]: k for k, e in self.ent.items() if e["c"] == "perks"}
        for k, r in self.recs.items():
            if r.type != "AVIF":
                continue
            tree = db.text(r)
            if not tree:
                continue
            nodes, cur = {}, None
            for st, v in r.subs():
                if st == "PNAM":
                    cur = {"perk": db.ref(r.pi, u32(v)) if u32(v) else None, "conn": []}
                elif cur is not None and st == "XNAM":
                    cur["x"] = u32(v)
                elif cur is not None and st == "YNAM":
                    cur["y"] = u32(v)
                elif cur is not None and st == "HNAM":
                    cur["h"] = f32(v)
                elif cur is not None and st == "VNAM":
                    cur["v"] = f32(v)
                elif cur is not None and st == "CNAM":
                    cur["conn"].append(u32(v))
                elif cur is not None and st == "INAM":
                    nodes[u32(v)] = cur
                    cur = None
            if not any(n["perk"] in self.ent for n in nodes.values()):
                continue
            parents = collections.defaultdict(list)
            for i, n in nodes.items():
                for c in n["conn"]:
                    parents[c].append(i)
            for i, n in nodes.items():
                pk = n["perk"]
                if pk not in self.ent:
                    continue
                e = self.ent[pk]
                e["s"] = tree
                e["tree"] = {"x": n.get("x", 0) + n.get("h", 0), "y": n.get("y", 0) + n.get("v", 0)}
                e["from"] = [db.keystr(nodes[p]["perk"]) for p in parents.get(i, []) if nodes[p]["perk"] in self.ent]
                e["to"] = [db.keystr(nodes[c]["perk"]) for c in n["conn"] if c in nodes and nodes[c]["perk"] in self.ent]
                # later ranks inherit the tree
                seen, nk = set(), e.get("next")
                rank = 2
                while nk and nk in keystr_to_key and nk not in seen:
                    seen.add(nk)
                    ne = self.ent[keystr_to_key[nk]]
                    ne["s"], ne["rankof"], ne["rank"] = tree, e["k"], rank
                    rank += 1
                    nk = ne.get("next")

    def link_tomes(self):
        by = {e["k"]: e for e in self.ent.values()}
        for e in list(self.ent.values()):
            if e["c"] == "books" and e.get("spell") in by:
                by[e["spell"]].setdefault("tomes", []).append({"k": e["k"], "n": e["n"]})
        for e in self.ent.values():
            if e["c"] == "spells":
                e["obt"] = bool(e.get("tomes"))

    def link_recipes(self):
        db = self.db
        for k, r in self.recs.items():
            if r.type != "COBJ":
                continue
            cn = r.first("CNAM")
            if not cn:
                continue
            prod = db.ref(r.pi, u32(cn))
            bn = r.first("BNAM")
            bench = db.edid(db.recs[db.ref(r.pi, u32(bn))]) if bn and db.ref(r.pi, u32(bn)) in db.recs else ""
            if "disable" in bench.lower():
                continue
            items = []
            for v in r.all("CNTO"):
                ik = db.ref(r.pi, u32(v))
                items.append({"k": db.keystr(ik), "n": db.name_of(ik) or db.keystr(ik), "q": i32(v, 4)})
            conds = db.ctdas(r)
            nam1 = r.first("NAM1")
            rec = {"k": db.keystr(k), "e": db.edid(r), "bench": G.WORKBENCH.get(bench, bench), "items": items,
                   "qty": u16(nam1) if nam1 else 1, "perks": [{"k": c["ref"], "n": c.get("refn")} for c in conds if c["fn"] == "HasPerk"],
                   "cond": [c for c in conds if c["fn"] != "HasPerk"][:6], "mod": self.mod_idx(db.p.plugins[r.pi].mod)}
            if prod in self.ent:
                field = "temper" if bench in G.TEMPER else "craft"
                if field == "temper":
                    rec.pop("qty", None)
                self.ent[prod].setdefault(field, []).append(rec)
            for it in r.all("CNTO"):
                ik = db.ref(r.pi, u32(it))
                if ik in self.ent and bench not in G.TEMPER:
                    if len(self.ent[ik].get("usedin", [])) < 40:
                        self.ent[ik].setdefault("usedin", []).append({"k": db.keystr(prod), "n": db.name_of(prod), "bench": rec["bench"]})

    def link_found(self):
        """Leveled lists -> containers / NPCs / outfits, and direct placements in cells."""
        db = self.db
        parents = collections.defaultdict(list)     # child key -> [(lvli key, level)]
        holders = collections.defaultdict(list)     # item or lvli key -> [(holder key, type)]
        for k, r in self.recs.items():
            if r.type == "LVLI":
                for v in r.all("LVLO"):
                    if len(v) >= 8:
                        parents[db.ref(r.pi, u32(v, 4))].append((k, u16(v, 0)))
            elif r.type in ("CONT", "NPC_"):
                for v in r.all("CNTO"):
                    holders[db.ref(r.pi, u32(v))].append((k, r.type))
            elif r.type == "OTFT":
                v = r.first("INAM")
                if v:
                    for i in range(0, len(v) - 3, 4):
                        holders[db.ref(r.pi, u32(v, i))].append((k, "OTFT"))
        quests = collections.defaultdict(list)       # item key -> [{quest}] (alias-created or alias inventory)
        for k, r in self.recs.items():
            if r.type != "QUST":
                continue
            qn = {"k": db.keystr(k), "n": db.text(r) or "", "e": db.edid(r)}
            for st, v in r.subs():
                if st in ("ALCO", "CNTO") and len(v) >= 4:
                    ik = db.ref(r.pi, u32(v))
                    if ik in self.ent and qn not in quests[ik]:
                        quests[ik].append(qn)
        outfit_npcs = collections.defaultdict(list)
        for k, r in self.recs.items():
            if r.type == "NPC_":
                v = r.first("DOFT")
                if v:
                    outfit_npcs[db.ref(r.pi, u32(v))].append(k)
        placed = collections.defaultdict(list)        # base key -> [cell key]
        for rk, v in db.refs.items():
            if v:
                placed[v[0]].append(v[1])
        self._placed = placed

        ncache, ccache = {}, {}

        def npc_info(nk):
            if nk in ncache:
                return ncache[nk]
            ncache[nk] = v = _npc_info(nk)
            return v

        def cont_info(ck):
            if ck not in ccache:
                ccache[ck] = _cont_info(ck)
            return ccache[ck]

        def _npc_info(nk):
            r = self.recs.get(nk)
            if r is None:
                return None
            ac = r.first("ACBS")
            unique = bool(ac and u32(ac) & 0x20)
            locs = sorted({db.cell_name(c) for c in placed.get(nk, []) if c} - {None})
            return {"k": db.keystr(nk), "n": db.text(r) or db.edid(r), "unique": unique, "where": locs[:2]}

        def _cont_info(ck):
            r = self.recs.get(ck)
            cells = [c for c in placed.get(ck, []) if not _qa(db.cell_name(c))]
            locs = sorted({db.cell_name(c) for c in cells if c} - {None})
            return {"k": db.keystr(ck), "n": db.text(r) or db.edid(r), "e": db.edid(r), "count": len(cells), "where": locs[:3] if len(cells) <= 6 else []}

        for k, e in self.ent.items():
            if e["c"] not in ("weapons", "armor", "books"):
                continue
            # BFS up through leveled lists
            lists, seen, frontier = [], {k}, [(k, 0)]
            roots = []
            while frontier and len(seen) < 400:
                nk, lv = frontier.pop()
                for h, ht in holders.get(nk, []):
                    roots.append((h, ht, lv))
                for pk, plv in parents.get(nk, []):
                    if pk not in seen:
                        seen.add(pk)
                        lists.append((pk, max(lv, plv)))
                        frontier.append((pk, max(lv, plv)))
            f = {}
            if lists:
                f["lists"] = len(lists)
                f["lvl"] = [{"e": db.edid(self.recs[pk]), "lv": lv} for pk, lv in sorted(lists, key=lambda x: x[1])[:6]]
                f["minlv"] = min(lv for _, lv in lists)
            conts = [h for h, ht, _ in roots if ht == "CONT" and not db.edid(self.recs[h]).upper().startswith("QA")]
            npcs = [h for h, ht, _ in roots if ht == "NPC_"]
            for h, ht, _ in roots:
                if ht == "OTFT":
                    npcs.extend(outfit_npcs.get(h, []))
            if conts:
                uniq = list(dict.fromkeys(conts))
                f["conts"] = len(uniq)
                infos = [cont_info(c) for c in uniq]
                infos = [i for i in infos if i["count"] or "merchant" in i["e"].lower()]
                infos.sort(key=lambda x: ("merchant" not in x["e"].lower(), x["count"] > 6, x["count"]))
                f["cont"] = infos[:8]
            if npcs:
                uniq = list(dict.fromkeys(npcs))
                f["npcs"] = len(uniq)
                infos = [i for i in (npc_info(n) for n in uniq) if i]
                infos = [i for i in infos if i["unique"] or i["where"]]
                infos.sort(key=lambda x: (not x["unique"], not x["where"]))
                f["npc"] = infos[:8]
            cells = [c for c in placed.get(k, []) if c and not _qa(db.cell_name(c))]
            hold = [c for c in cells if _holding(db.cell_name(c))]
            if hold:
                f["holding"] = sorted({db.cell_name(c) for c in hold})[:3]
                cells = [c for c in cells if c not in hold]
            if cells:
                f["placed"] = sorted({db.cell_name(c) for c in cells} - {None})[:15]
                f["nplaced"] = len(cells)
            q = quests.get(k)
            if q:
                f["quests"] = q
            if f:
                e["found"] = f
            e["obt"] = bool(f.get("placed") or f.get("quests") or f.get("holding") or e.get("craft") or f.get("lists")
                            or any(c["count"] for c in f.get("cont", [])) or any(n["where"] for n in f.get("npc", [])))

    def variants(self):
        by = {e["k"]: e for e in self.ent.values()}
        for e in self.ent.values():
            t = e.get("tmpl")
            if t and t in by and by[t]["c"] == e["c"]:
                by[t].setdefault("vars", []).append({"k": e["k"], "n": e["n"]})
                e["basen"] = by[t]["n"]


_TOKEN = re.compile(r"(<[^<>]*>|\[pagebreak\])", re.I)
_ATTR = re.compile(r"""([a-z]+)\s*=\s*(?:'([^']*)'|"([^"]*)"|([^\s>]+))""", re.I)
_FACES = {"handwritten": "hand", "skyrimbooks_unreadablefont": "rune", "falmer": "rune", "dwemer": "rune", "daedric": "rune",
          "dragon": "rune", "magescript": "rune", "skyrimbooks": "book"}
_ALIGN = {"left", "center", "right", "justify"}


def _face(v):
    v = v.lower().lstrip("$")
    for k, c in _FACES.items():
        if k in v:
            return c, (v.replace("font", "").replace("_", " ").strip() if c == "rune" else None)
    return None, None


def _is_note_model(r):
    """Loose notes, letters and scraps: the DATA type byte is 0 for them in practice, but their models are note/letter/paper meshes."""
    m = (r.first("MODL") or b"").rstrip(b"\0").decode("cp1252", "replace").lower().replace("/", "\\").rsplit("\\", 1)[-1]
    return any(w in m for w in ("note", "letter", "paper", "parchment", "scrap"))


def book_html(raw):
    """Skyrim book markup -> a small, safe HTML subset that keeps the in-game layout: paragraphs and alignment, font face
    (book / handwritten / unreadable scripts), size, colour, bold/italic/underline, line breaks, illuminated drop caps
    and [pagebreak]. Everything else is escaped; game images are not hosted (illustrations become a labelled frame)."""
    if not raw:
        return None
    raw = raw.replace("\r\n", "\n")
    out, stack = [], []          # stack of (tag, open_html)

    def close_all():
        return "".join("</%s>" % t for t, _ in reversed(stack))

    def reopen():
        return "".join(h for _, h in stack)

    for tok in _TOKEN.split(raw):
        if not tok:
            continue
        if tok.lower() == "[pagebreak]":
            out.append(close_all() + '<div class="pb"></div>' + reopen())
            continue
        if not tok.startswith("<"):
            out.append(html.escape(tok, quote=False).replace("\n", "<br>"))
            continue
        m = re.match(r"<\s*(/?)\s*([a-z]+)([^>]*)>", tok, re.I)
        if not m:
            out.append(html.escape(tok, quote=False))
            continue
        closing, name, rest = m.group(1) == "/", m.group(2).lower(), m.group(3)
        attrs = {k.lower(): (a1 or a2 or a3 or "") for k, a1, a2, a3 in _ATTR.findall(rest)}
        tag = {"p": "p", "font": "span", "b": "b", "i": "i", "u": "u"}.get(name)
        if name == "br":
            out.append("<br>")
            continue
        if name == "img":
            src = attrs.get("src", "")
            lm = re.search(r"/([A-Za-z])_letter", src, re.I)
            if lm:
                out.append('<span class="dropcap">%s</span>' % lm.group(1).upper())
            else:
                label = re.sub(r"[_-]+", " ", os.path.splitext(os.path.basename(src.replace("\\", "/")))[0]).strip() or "illustration"
                out.append('<span class="bimg">%s</span>' % html.escape(label))
            continue
        if not tag:
            continue
        if closing:
            if any(t == tag for t, _ in stack):
                while stack:
                    t, _ = stack.pop()
                    out.append("</%s>" % t)
                    if t == tag:
                        break
            continue
        if tag == "p" and any(t == "p" for t, _ in stack):      # unclosed <p>: close it first
            while stack:
                t, _ = stack.pop()
                out.append("</%s>" % t)
                if t == "p":
                    break
        cls, style = [], []
        if tag == "p" and attrs.get("align", "").lower() in _ALIGN:
            cls.append("a-" + attrs["align"].lower())
        if tag == "span":
            if "face" in attrs:
                c, script = _face(attrs["face"])
                if c:
                    cls.append("f-" + c)
                    if script:
                        attrs["_title"] = "In game this is written in %s" % script
            sz = re.match(r"^\d{1,2}$", attrs.get("size", ""))
            if sz and 6 <= int(sz.group(0)) <= 72:
                style.append("font-size:%.2fem" % (int(sz.group(0)) / 20.0))
            col = re.match(r"^#?([0-9a-f]{6})$", attrs.get("color", ""), re.I)
            if col:
                style.append("color:#%s" % col.group(1).lower())
        h = "<%s%s%s%s>" % (tag, ' class="%s"' % " ".join(cls) if cls else "", ' style="%s"' % ";".join(style) if style else "",
                            ' title="%s"' % html.escape(attrs["_title"]) if attrs.get("_title") else "")
        stack.append((tag, h))
        out.append(h)
    out.append(close_all())
    res = "".join(out).strip()
    res = re.sub(r"(<br>\s*){3,}", "<br><br>", res)
    return res if re.sub(r"<[^>]+>|\s", "", res) else None


def _holding(cellname):
    c = (cellname or "").lower()
    return any(w in c for w in ("do not delete", "holding cell", "holding", "storage cell", "dummy", "dev cell", "marker storage"))


def _qa(cellname):
    c = (cellname or "").lower()
    return "smoke test" in c or c.startswith("qa") or "testing hall" in c or c.startswith("aaa")


def _material(kws, prefixes):
    for kw in kws:
        for p in prefixes:
            if kw.startswith(p) and len(kw) > len(p):
                return kw[len(p):]
    return None
