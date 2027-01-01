"""Everything the "Apocrypha Setup" app does, without the window: find MO2 installs, download the published stock pack,
build the user's overlay, and hand it to the site over a one-shot localhost server. Looks for MO2 folders on the PC's own drives,
reads the LoreRim folder it builds from, and writes only its cache (%LOCALAPPDATA%\\Apocrypha) and the setup file (Documents\\Apocrypha)."""
import os, re, json, glob, gzip, string, ctypes, time, threading, urllib.request, urllib.error, http.server, socket, concurrent.futures as cf

from .profile import Profile
from .build import DB
from .entities import Builder
from .emit import diff, write_overlay
from .builderdata import BuilderData
from .alchemy import ingredients, effects

APP_VERSION = (1, 5, 4)
UA = {"User-Agent": "Apocrypha-Setup/%d.%d.%d" % APP_VERSION, "Accept-Encoding": "gzip"}


# ---------- finding LoreRim ----------
def is_mo2(root):
    return os.path.isdir(os.path.join(root, "mods")) and os.path.isdir(os.path.join(root, "profiles"))


def looks_lorerim(root):
    return os.path.isdir(os.path.join(root, "mods", "Requiem - The Roleplaying Overhaul")) or \
        any(n.lower().startswith("lorerim") for n in os.listdir(os.path.join(root, "mods"))[:4000])


DRIVE_FIXED = 3


def _drive_type(d):
    """Windows' kind of drive: 3 is a drive of this PC (not network, removable or optical)."""
    try:
        return ctypes.windll.kernel32.GetDriveTypeW(d)
    except (AttributeError, OSError):
        return DRIVE_FIXED


def find_installs(max_depth=2):
    """MO2 folders that look like LoreRim, on the PC's own (fixed) drives, top two folder levels. Network and removable drives are
    left alone (2026-12-31 audit, P1-8)."""
    found = []
    drives = [d + ":\\" for d in string.ascii_uppercase if os.path.isdir(d + ":\\") and _drive_type(d + ":\\") == DRIVE_FIXED]
    for d in drives:
        level = [d]
        for _ in range(max_depth):
            nxt = []
            for base in level:
                try:
                    names = os.listdir(base)
                except OSError:
                    continue
                for n in names:
                    if n.startswith(("$", ".")) or n.lower() in ("windows", "program files", "program files (x86)", "programdata",
                                                                  "users", "recovery", "system volume information"):
                        continue
                    p = os.path.join(base, n)
                    if not os.path.isdir(p):
                        continue
                    if os.path.isfile(os.path.join(p, "ModOrganizer.exe")) and is_mo2(p):
                        try:
                            if looks_lorerim(p):
                                found.append(p)
                        except OSError:
                            pass
                    else:
                        nxt.append(p)
            level = nxt
    return found


def lorerim_version(root):
    """The LoreRim version Wabbajack installed here (its <name>.compiler_settings), or None. Goes into the setup file, so the site can
    say when the install and the data it shows are different versions (2026-12-31 audit, P1-3).
    Several such files ship with the list, some old (C:\\LoreRim has a Default.compiler_settings saying 1.5.7 next to LoreRim's 5.0.4.8):
    the one named LoreRim.compiler_settings wins, otherwise the newest LoreRim version among them."""
    found = []
    for f in glob.glob(os.path.join(root, "*.compiler_settings")):
        try:
            s = json.load(open(f, encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        v = s.get("Version") if isinstance(s, dict) and str(s.get("ModListName", "")).lower() == "lorerim" else None
        if isinstance(v, str) and re.fullmatch(r"\d{1,4}(\.\d{1,6}){0,4}", v):
            found.append((os.path.basename(f).lower() == "lorerim.compiler_settings", tuple(map(int, v.split("."))), v))
    return max(found)[2] if found else None


def profiles(root):
    d = os.path.join(root, "profiles")
    return sorted(n for n in os.listdir(d) if os.path.isfile(os.path.join(d, n, "plugins.txt")))


def last_profile(root):
    try:
        s = open(os.path.join(root, "ModOrganizer.ini"), encoding="utf-8", errors="replace").read()
        m = re.search(r"^selected_profile=@ByteArray\((.*?)\)", s, re.M)
        return m.group(1) if m else None
    except OSError:
        return None


# ---------- stock pack ----------
def _get(url, timeout=60, tries=5):
    """GET with retries: the site can answer 5xx or drop the connection for a minute while it republishes."""
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                data = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(3 * 2 ** i)     # 3, 6, 12, 24 s


def reachable_site(site, log=print):
    """The site address to use, after checking that it answers. A certificate error is raised like any other: since 1.5.3
    there is no plain-http fallback (the 2026-12 one let anyone on the network path feed fake data; 2026-12-31 audit, P0-1).
    Only an address given as http:// on purpose (--site, for a test server on this PC) is used as it is."""
    site = site.rstrip("/")
    if not site.startswith("https://"):
        return site
    _get(site + "/data/current.json", timeout=20, tries=2)
    return site


PACK = re.compile(r"lorerim-\d+(?:\.\d+){0,5}", re.A)    # what build_db.py names a pack: "lorerim-" + the LoreRim version
MAX_BUCKETS = 1024                                    # a pack has 128 (emit.BUCKETS); far more means a broken or hostile meta.json


def _inside(root, path):
    """True when path is root itself or in it, after resolving "..", links and drive letters."""
    root, path = os.path.realpath(root), os.path.realpath(path)
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:      # another drive
        return False


def fetch_base(site, cache_root, log=print):
    """Download (or reuse) the published stock pack. Returns its local folder."""
    site = site.rstrip("/")
    cur = json.loads(_get(site + "/data/current.json"))
    pack = cur.get("pack") if isinstance(cur, dict) else None
    if not isinstance(pack, str) or not PACK.fullmatch(pack):
        raise ValueError("The site's data/current.json names no valid data pack (%r). Nothing was downloaded." % (pack,))
    pack_url = site + "/data/" + pack
    meta_raw = _get(pack_url + "/meta.json")
    meta = json.loads(meta_raw)
    need = tuple(int(x) for x in str(meta.get("min_app", "0")).split("."))
    if need > APP_VERSION:
        raise RuntimeError("This Apocrypha Setup is too old for the current data (needs %s or newer). Download the latest one from %s/setup"
                           % (meta["min_app"], site))
    buckets = meta.get("buckets")
    if type(buckets) is not int or not 1 <= buckets <= MAX_BUCKETS:
        raise ValueError("The site's meta.json for %s gives %r data files; expected 1 to %d. Nothing was downloaded." % (pack, buckets, MAX_BUCKETS))
    built = re.sub(r"\D", "", str(meta.get("built", "")))
    if not built:
        raise ValueError("The site's meta.json for %s has no build time. Nothing was downloaded." % pack)
    d = os.path.join(cache_root, pack + "-" + built)
    if not _inside(cache_root, d) or os.path.realpath(d) == os.path.realpath(cache_root):
        raise ValueError("Refusing to write outside %s" % cache_root)
    done = os.path.join(d, ".complete")
    if os.path.isfile(done):
        log("Using the stock LoreRim %s data downloaded earlier." % meta["version"])
        return d
    for sub in ("d", "t"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    open(os.path.join(d, "meta.json"), "wb").write(meta_raw)
    # without it every stock mod reads as one of yours: a failure leaves the pack incomplete, so the next run fetches it again (audit P1-2)
    try:
        open(os.path.join(d, "stockmods.json"), "wb").write(_get(pack_url + "/stockmods.json"))
        mods_ok = True
    except Exception as e:
        log("Note: the list of stock mods couldn't be downloaded (%s); it is tried again next time." % e)
        mods_ok = False
    if meta.get("builder"):
        open(os.path.join(d, "builder.json"), "wb").write(_get(pack_url + "/builder.json"))
    jobs = [("d", b) for b in range(buckets)] + ([("t", b) for b in range(buckets)] if meta.get("book_text", "none") != "none" else [])
    log("Downloading the stock LoreRim %s data (%d files)…" % (meta["version"], len(jobs)))

    def one(job):
        sub, b = job
        try:
            data = _get("%s/%s/%03d.json" % (pack_url, sub, b))
        except urllib.error.HTTPError as e:
            if e.code == 404 and sub == "t":
                return
            raise
        open(os.path.join(d, sub, "%03d.json" % b), "wb").write(data)

    with cf.ThreadPoolExecutor(8) as ex:
        for i, _ in enumerate(ex.map(one, jobs), 1):
            if i % 32 == 0:
                log("  %d / %d" % (i, len(jobs)))
    if mods_ok:
        open(done, "w").write(time.strftime("%Y-%m-%d %H:%M"))
    return d


# ---------- build ----------
def make_overlay(root, profile, name, base_dir, out_path, log=print):
    log("Reading profile %s…" % profile)
    prof = Profile.from_mo2(root, profile)
    log("%d active plugins (%d full, %d light)." % (len(prof.plugins), *prof.counts))
    if prof.missing:
        log("Note: %d active plugins are not on disk, e.g. %s" % (len(prof.missing), ", ".join(prof.missing[:3])))
    db = DB(prof, log=lambda *a: None)
    log("Reading plugins (about a minute)…")
    db.walk()
    b = Builder(db)
    b.build()
    # records the reader couldn't parse: not "removed by your setup", and counted (2026-12-31 audit, P1-2)
    unparsed = sorted(set(getattr(db, "skipped", [])))
    if unparsed:
        log("Note: %d records could not be read, e.g. %s. They are left out, not shown as removed." % (len(unparsed), ", ".join(unparsed[:3])))
    sm = os.path.join(base_dir, "stockmods.json")
    stock_mods = {f: {} for f in json.load(open(sm, encoding="utf-8"))} if os.path.isfile(sm) else {}
    bd = BuilderData(db).build(json.load(open(os.path.join(base_dir, "meta.json"), encoding="utf-8"))["id"]) \
        if os.path.isfile(os.path.join(base_dir, "builder.json")) else None
    ov = diff(base_dir, b, prof, stock_mods, name, log=log, user_bdata=bd, unparsed=unparsed)
    version = lorerim_version(root)
    if version:
        ov["lorerim"] = version
    # every alchemy ingredient of this load order; the site compares it with stock alchemy.json (site/src/alchemy.js, withSetup)
    x = BuilderData(db)
    items = ingredients(db, x)
    ov["ingr"] = {"items": items, "fx": effects(db, x, items)}
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    write_overlay(out_path, ov)
    log("Saved %s" % out_path)
    return ov


# ---------- hand-off to the site ----------
def serve_once(path, origins, timeout=300):
    """Serve one overlay file on 127.0.0.1:<random port> to the given site origins, until fetched or timeout."""
    data = open(path, "rb").read()
    gz = path.endswith(".gz")
    served = threading.Event()

    class H(http.server.BaseHTTPRequestHandler):
        def _cors(self):
            o = self.headers.get("Origin")
            if o in origins:
                self.send_header("Access-Control-Allow-Origin", o)
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Access-Control-Allow-Methods", "GET")
                self.send_header("Vary", "Origin")
            return o in origins

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            if self.path.split("?")[0] != "/overlay.json" or not self.headers.get("Origin") in origins:
                self.send_error(404)
                return
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json")
            if gz:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            served.set()

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()

    def stopper():
        served.wait(timeout)
        time.sleep(2)
        srv.shutdown()
    threading.Thread(target=stopper, daemon=True).start()
    return port, served
