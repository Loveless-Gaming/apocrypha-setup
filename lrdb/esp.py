"""Skyrim SE plugin reading: header, record walk with group context, subrecord decoding. Read-only (mmap)."""
import mmap, struct, zlib

FL_MASTER, FL_LOCALIZED, FL_LIGHT = 0x1, 0x80, 0x200
RF_DELETED, RF_DISABLED, RF_COMPRESSED = 0x20, 0x800, 0x40000


def subrecords(data):
    """[(type str, bytes)] with XXXX (oversized) support."""
    out, i, n = [], 0, len(data)
    big = None
    while i + 6 <= n:
        t = data[i:i + 4]
        ln = struct.unpack_from("<H", data, i + 4)[0]
        if t == b"XXXX":
            big = struct.unpack_from("<I", data, i + 6)[0]
            i += 10
            continue
        if big is not None:
            ln, big = big, None
        out.append((t.decode("ascii", "replace"), data[i + 6:i + 6 + ln]))
        i += 6 + ln
    return out


class Header:
    def __init__(self, flags, masters, form):
        self.flags, self.masters, self.form = flags, masters, form

    @property
    def localized(self):
        return bool(self.flags & FL_LOCALIZED)


def read_header(path):
    with open(path, "rb") as f:
        h = f.read(24)
        if len(h) < 24 or h[:4] != b"TES4":
            return None
        size, flags = struct.unpack_from("<II", h, 4)
        form = struct.unpack_from("<H", h, 20)[0]
        body = f.read(size)
    masters = [d.rstrip(b"\0").decode("cp1252", "replace") for t, d in subrecords(body) if t == "MAST"]
    return Header(flags, masters, form)


class Plugin:
    """One plugin file. walk() yields (type, flags, fid, data_offset, data_size, cell_fid, wrld_fid)."""

    def __init__(self, name, path, header, light):
        self.name, self.path, self.header, self.light = name, path, header, light
        self.lname = name.lower()
        self.masters_l = [m.lower() for m in header.masters]
        self._mm = None

    def open(self):
        if self._mm is None:
            f = open(self.path, "rb")
            self._mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
            f.close()
        return self._mm

    def close(self):
        if self._mm is not None:
            self._mm.close()
            self._mm = None

    def key(self, fid):
        """FormID as stored in this plugin -> (origin plugin lower, local id)."""
        mi = fid >> 24
        if mi < len(self.masters_l):
            return self.masters_l[mi], fid & 0xFFFFFF
        return self.lname, fid & (0xFFF if self.light else 0xFFFFFF)

    def walk(self):
        mm = self.open()
        size = struct.unpack_from("<I", mm, 4)[0]
        pos, end, stack = 24 + size, len(mm), []
        while pos + 24 <= end:
            while stack and pos >= stack[-1][1]:
                stack.pop()
            typ = mm[pos:pos + 4]
            if typ == b"GRUP":
                gsz, label, gt = struct.unpack_from("<IIi", mm, pos + 4)
                stack.append((gt, pos + gsz, label))
                pos += 24
                continue
            dsz, rfl, fid = struct.unpack_from("<III", mm, pos + 4)
            cell = wrld = None
            for g in reversed(stack):
                if cell is None and g[0] in (6, 8, 9):
                    cell = g[2]
                if g[0] == 1:
                    wrld = g[2]
                    break
            yield typ.decode("ascii", "replace"), rfl, fid, pos + 24, dsz, cell, wrld
            pos += 24 + dsz

    def data(self, off, dsz, rfl):
        mm = self.open()
        d = mm[off:off + dsz]
        if rfl & RF_COMPRESSED:
            d = zlib.decompress(d[4:])
        return d
