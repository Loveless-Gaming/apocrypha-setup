"""MO2 profile view: mod priority, plugin order, file owners, loose-file and BSA lookup, runtime FormID prefixes. Read-only.

A Profile is built from the text of modlist.txt / plugins.txt / loadorder.txt, so the stock list (inlined in the .wabbajack)
and a live MO2 profile go through the same code."""
import os, configparser
from .esp import read_header, Plugin, FL_LIGHT
from .bsa import BSA

BASE = ("skyrim.esm", "update.esm", "dawnguard.esm", "hearthfires.esm", "dragonborn.esm")
PLUGIN_EXT = (".esp", ".esm", ".esl")


def lines_of(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return [l.rstrip("\r\n") for l in f]
    except OSError:
        return []


class Profile:
    def __init__(self, root, modlist, plugins, loadorder, overrides=None, label="profile", overwrite=False):
        """root: MO2 folder (has mods\\ and Stock Game\\). modlist/plugins/loadorder: lists of lines.
        overrides: {plugin lower: path} to read a different copy of a plugin (stock copies of files the user changed)."""
        self.root, self.label = root, label
        self.mods_dir = os.path.join(root, "mods")
        self.data_dir = os.path.join(root, "Stock Game", "Data")
        ml = [l.strip() for l in modlist if l.strip() and not l.startswith("#")]
        # modlist.txt: top line = highest priority
        self.enabled = [l[1:] for l in ml if l.startswith("+") and not l.endswith("_separator")]
        self.priority = list(reversed(self.enabled))          # lowest -> highest
        # MO2 separators: in the MO2 window (lowest priority at top) a separator heads the mods below it
        self.section, cur = {}, None
        for l in reversed(ml):
            if l[:1] in "+-*" and l.endswith("_separator"):
                cur = l[1:-len("_separator")].strip() or None
            elif l[:1] in "+-*":
                self.section[l[1:]] = cur
        self.owner = {}
        for m in self.priority:
            d = os.path.join(self.mods_dir, m)
            try:
                for fn in os.listdir(d):
                    if fn.lower().endswith(PLUGIN_EXT):
                        self.owner[fn.lower()] = (m, os.path.join(d, fn), fn)
            except OSError:
                pass
        for fn in os.listdir(self.data_dir):
            if fn.lower().endswith(PLUGIN_EXT) and fn.lower() not in self.owner:
                self.owner[fn.lower()] = ("<Stock Game>", os.path.join(self.data_dir, fn), fn)
        if overwrite:   # MO2's overwrite folder wins over every mod
            ow = os.path.join(root, "overwrite")
            if os.path.isdir(ow):
                for fn in os.listdir(ow):
                    if fn.lower().endswith(PLUGIN_EXT):
                        self.owner[fn.lower()] = ("<overwrite>", os.path.join(ow, fn), fn)
        for k, p in (overrides or {}).items():
            if k in self.owner:
                self.owner[k] = (self.owner[k][0], p, self.owner[k][2])
        pl = [l.strip() for l in plugins if l.strip() and not l.startswith("#")]
        active = {l[1:].lower() for l in pl if l.startswith("*")} | set(BASE)
        for l in lines_of(os.path.join(root, "Stock Game", "Skyrim.ccc")):
            if l.strip().lower() in self.owner:
                active.add(l.strip().lower())
        lo = [l.strip() for l in loadorder if l.strip() and not l.startswith("#")]
        self.missing = [p for p in lo if p.lower() in active and p.lower() not in self.owner]
        names = [p for p in lo if p.lower() in active and p.lower() in self.owner]
        self.plugins, self.pos = [], {}
        full = light = 0
        self.prefix = {}
        for p in names:
            mod, path, fn = self.owner[p.lower()]
            h = read_header(path)
            if h is None:
                continue
            is_light = bool(h.flags & FL_LIGHT) or p.lower().endswith(".esl")
            pl_ = Plugin(fn, path, h, is_light)
            pl_.mod = mod
            pl_.index = len(self.plugins)
            self.pos[p.lower()] = pl_.index
            self.plugins.append(pl_)
            if is_light:
                self.prefix[p.lower()] = "FE%03X" % light
                light += 1
            else:
                self.prefix[p.lower()] = "%02X" % full
                full += 1
        self.counts = (full, light)
        self._bsas = None
        self._loose = {}

    @classmethod
    def from_mo2(cls, root, profile="Default", **kw):
        p = os.path.join(root, "profiles", profile)
        return cls(root, lines_of(os.path.join(p, "modlist.txt")), lines_of(os.path.join(p, "plugins.txt")),
                   lines_of(os.path.join(p, "loadorder.txt")), label=profile, overwrite=True, **kw)

    def plugin(self, name):
        i = self.pos.get(name.lower())
        return None if i is None else self.plugins[i]

    def runtime_id(self, key):
        """(origin plugin lower, local id) -> console FormID string, or None if the plugin isn't loaded."""
        pre = self.prefix.get(key[0])
        if pre is None:
            return None
        return pre + ("%03X" % key[1] if len(pre) == 5 else "%06X" % key[1])

    def mod_meta(self, mod):
        """meta.ini of a mod folder -> {modid, game, version}."""
        cp = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            cp.read(os.path.join(self.mods_dir, mod, "meta.ini"), encoding="utf-8")
            g = cp["General"]
            mid = int(g.get("modid", "0") or 0)
            return {"modid": mid if mid > 0 else None, "game": g.get("gameName", ""), "version": g.get("version", "")}
        except Exception:
            return {"modid": None, "game": "", "version": ""}

    # ---- loose files and archives (for STRINGS) ----
    def find_loose(self, rel):
        """Highest-priority loose copy of a Data-relative path, or None."""
        rel_l = rel.lower()
        if rel_l in self._loose:
            return self._loose[rel_l]
        top = rel_l.split("\\")[0]
        if not hasattr(self, "_dirs"):
            self._dirs = {}
        if top not in self._dirs:   # mods that have this top-level folder, highest priority first
            self._dirs[top] = [m for m in reversed(self.priority) if os.path.isdir(os.path.join(self.mods_dir, m, top))]
        found = None
        for m in self._dirs[top]:
            p = os.path.join(self.mods_dir, m, rel)
            if os.path.isfile(p):
                found = p
                break
        if found is None:
            p = os.path.join(self.data_dir, rel)
            if os.path.isfile(p):
                found = p
        self._loose[rel_l] = found
        return found

    def bsas_for(self, plugin_base):
        """BSAs whose name starts with the plugin's base name (MO2 winner per file name), plus the vanilla string archive."""
        if self._bsas is None:
            self._bsas = {}
            for m in self.priority:
                d = os.path.join(self.mods_dir, m)
                try:
                    for fn in os.listdir(d):
                        if fn.lower().endswith(".bsa"):
                            self._bsas[fn.lower()] = os.path.join(d, fn)
                except OSError:
                    pass
            for fn in os.listdir(self.data_dir):
                if fn.lower().endswith(".bsa") and fn.lower() not in self._bsas:
                    self._bsas[fn.lower()] = os.path.join(self.data_dir, fn)
        b = plugin_base.lower()
        out = [BSA(p) for n, p in self._bsas.items() if n == b + ".bsa" or n.startswith(b + " - ")]
        for v in ("skyrim - interface.bsa", "skyrim - patch.bsa"):
            if v in self._bsas:
                out.append(BSA(self._bsas[v]))
        return out
