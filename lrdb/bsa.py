"""Minimal Skyrim SE BSA (v104/v105) reader: file index + single-file read (zlib for v104, LZ4 frame for v105). Read-only."""
import struct, zlib

try:
    import lz4.frame as _lz4
except ImportError:  # pragma: no cover
    _lz4 = None


class BSA:
    def __init__(self, path):
        self.path = path
        self._index = None
        self.ver = self.aflags = 0

    def _load(self):
        with open(self.path, "rb") as f:
            h = f.read(36)
            magic, ver, off, aflags, nfold, nfile, lfold, lfile, fflags = struct.unpack("<4sIIIIIIII", h)
            if magic != b"BSA\0":
                raise ValueError("not a BSA: %s" % self.path)
            self.ver, self.aflags = ver, aflags
            rec = 24 if ver == 105 else 16
            folders = []
            for _ in range(nfold):
                b = f.read(rec)
                folders.append(struct.unpack_from("<QI", b)[1])
            entries = []
            for cnt in folders:
                nl = f.read(1)[0]
                fname = f.read(nl)[:-1].decode("cp1252", "replace").lower()
                for _ in range(cnt):
                    _, size, offset = struct.unpack("<QII", f.read(16))
                    entries.append((fname, size, offset))
            names = f.read(lfile).split(b"\0")
        self._index = {}
        for (fold, size, offset), n in zip(entries, names):
            self._index[fold + "\\" + n.decode("cp1252", "replace").lower()] = (size, offset)

    @property
    def index(self):
        if self._index is None:
            self._load()
        return self._index

    def has(self, name):
        return name.lower().replace("/", "\\") in self.index

    def read(self, name):
        size, offset = self.index[name.lower().replace("/", "\\")]
        comp = bool(self.aflags & 4) ^ bool(size & 0x40000000)
        size &= 0x3FFFFFFF
        with open(self.path, "rb") as f:
            f.seek(offset)
            if self.aflags & 0x100:  # embedded file names
                n = f.read(1)[0]
                f.read(n)
                size -= n + 1
            if not comp:
                return f.read(size)
            f.read(4)  # original size
            data = f.read(size - 4)
        if self.ver == 105:
            return _lz4.decompress(data)
        return zlib.decompress(data)
