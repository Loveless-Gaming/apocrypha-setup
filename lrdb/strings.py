"""Localized string tables (STRINGS / DLSTRINGS / ILSTRINGS), loose files first (MO2 priority), then BSAs. Read-only."""
import struct, os

KINDS = ("strings", "dlstrings", "ilstrings")


def parse(buf, kind):
    n = struct.unpack_from("<I", buf)[0]
    base = 8 + n * 8
    out = {}
    for i in range(n):
        sid, off = struct.unpack_from("<II", buf, 8 + i * 8)
        p = base + off
        try:
            if kind == "strings":
                end = buf.index(b"\0", p)
                raw = buf[p:end]
            else:
                ln = struct.unpack_from("<I", buf, p)[0]
                raw = buf[p + 4:p + 4 + ln].rstrip(b"\0")
        except (ValueError, struct.error):
            continue
        try:
            out[sid] = raw.decode("utf-8")
        except UnicodeDecodeError:
            out[sid] = raw.decode("cp1252", "replace")
    return out


class Strings:
    def __init__(self, profile, lang="english"):
        self.profile, self.lang = profile, lang
        self.tables = {}
        self.missing = set()

    def _table(self, plugin_l, kind):
        k = (plugin_l, kind)
        if k in self.tables:
            return self.tables[k]
        base = os.path.splitext(plugin_l)[0]
        rel = "strings\\%s_%s.%s" % (base, self.lang, kind)
        buf = None
        p = self.profile.find_loose(rel)
        if p:
            buf = open(p, "rb").read()
        else:
            for b in self.profile.bsas_for(base):
                try:
                    if b.has(rel):
                        buf = b.read(rel)
                        break
                except (OSError, ValueError):
                    continue
        t = parse(buf, kind) if buf else {}
        if not buf:
            self.missing.add(rel)
        self.tables[k] = t
        return t

    def get(self, plugin_l, sid, prefer="strings"):
        if sid == 0:
            return ""
        order = [prefer] + [k for k in KINDS if k != prefer]
        for kind in order:
            t = self._table(plugin_l, kind)
            if sid in t:
                return t[sid]
        return None
