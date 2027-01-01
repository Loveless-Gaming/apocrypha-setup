"""Apocrypha Setup: one window that turns your Mod Organizer profile into an Apocrypha setup and opens the site with it.
Looks for LoreRim on this PC's own drives and only reads it; writes its download cache and your setup file. Run: py setup_app.py  (packaged as "Apocrypha-Setup.exe")"""
import urllib.error
import os, sys, re, ssl, threading, queue, webbrowser, traceback
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lrdb import setupjob as J

DEFAULT_SITE = "https://apocrypha.guide"
OLD_SITE = "https://apocrypha.lovelessgaming.com"     # address until the 2026-12 move; 1.3.8 and older open it
SITE = os.environ.get("LRDB_SITE", DEFAULT_SITE)
for i, a in enumerate(sys.argv):
    if a == "--site" and i + 1 < len(sys.argv):
        SITE = sys.argv[i + 1]
SITE = SITE.rstrip("/")
AUTO, NO_BROWSER = "--auto" in sys.argv, "--no-browser" in sys.argv     # test switches
OUT_ARG = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
ORIGINS = {SITE, DEFAULT_SITE, OLD_SITE, "http://localhost:8765", "http://localhost:5178", "http://127.0.0.1:8765"}
APPDATA = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Apocrypha")
OUTDIR = OUT_ARG or os.path.join(os.path.expanduser("~"), "Documents", "Apocrypha")
os.makedirs(APPDATA, exist_ok=True)
LOGFILE = os.path.join(APPDATA, "last-run.log")
open(LOGFILE, "w", encoding="utf-8").close()

BG, FG, ACC, MUTED = "#15110e", "#f2e8dc", "#ff5b3a", "#a8998a"


class App:
    def __init__(self, root):
        self.root = root
        root.title("Apocrypha Setup")
        root.configure(bg=BG)
        root.geometry("640x500")
        st = ttk.Style()
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=FG, fieldbackground="#241d18", font=("Segoe UI", 10))
        st.configure("TButton", background="#2c231d", foreground=FG, padding=6)
        st.configure("Go.TButton", background=ACC, foreground="#1a0f0a", font=("Segoe UI", 11, "bold"), padding=8)
        st.map("TButton", background=[("active", "#3a2e26")])
        st.map("Go.TButton", background=[("active", "#ff7a5e"), ("disabled", "#5a3a30")])
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("H.TLabel", font=("Segoe UI", 15, "bold"), foreground=ACC)

        f = ttk.Frame(root, padding=16)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Apocrypha Setup", style="H.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(f, text="Marks the mods you added and uses your load order for console IDs on Apocrypha.\n"
                          "Looks for LoreRim on this PC's own drives and only reads it; nothing in it is changed and nothing is uploaded.", wraplength=560, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(2, 12))

        ttk.Label(f, text="LoreRim folder").grid(row=2, column=0, sticky="w")
        self.root_var = tk.StringVar()
        self.root_box = ttk.Combobox(f, textvariable=self.root_var, width=52)
        self.root_box.grid(row=2, column=1, sticky="we", padx=6)
        ttk.Button(f, text="Browse…", command=self.browse).grid(row=2, column=2)
        self.root_box.bind("<<ComboboxSelected>>", lambda e: self.load_profiles())
        self.root_box.bind("<FocusOut>", lambda e: self.load_profiles())

        ttk.Label(f, text="MO2 profile").grid(row=3, column=0, sticky="w", pady=6)
        self.prof_var = tk.StringVar()
        self.prof_box = ttk.Combobox(f, textvariable=self.prof_var, state="readonly", width=30)
        self.prof_box.grid(row=3, column=1, sticky="w", padx=6)

        ttk.Label(f, text="Name").grid(row=4, column=0, sticky="w")
        self.name_var = tk.StringVar(value="My LoreRim")
        ttk.Entry(f, textvariable=self.name_var, width=32).grid(row=4, column=1, sticky="w", padx=6)

        self.go = ttk.Button(f, text="Build my setup and open Apocrypha", style="Go.TButton", command=self.start)
        self.go.grid(row=5, column=0, columnspan=3, sticky="we", pady=14)

        self.log_box = tk.Text(f, height=12, bg="#0f0c0a", fg=FG, relief="flat", font=("Consolas", 9), wrap="word")
        self.log_box.grid(row=6, column=0, columnspan=3, sticky="nsew")
        f.columnconfigure(1, weight=1)
        f.rowconfigure(6, weight=1)
        ttk.Label(f, text="Site: " + SITE, style="Muted.TLabel").grid(row=7, column=0, columnspan=3, sticky="w", pady=(6, 0))

        self.q = queue.Queue()
        self.out_path = None
        root.after(100, self.pump)
        self.log("Looking for LoreRim…")
        threading.Thread(target=self.detect, daemon=True).start()

    # ---- helpers ----
    def log(self, *a):
        line = " ".join(str(x) for x in a)
        with open(LOGFILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        self.q.put(("log", line))

    def pump(self):
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self.log_box.insert("end", val + "\n")
                    self.log_box.see("end")
                elif kind == "found":
                    self.root_box["values"] = val
                    if val and not self.root_var.get():
                        self.root_var.set(val[0])
                        self.load_profiles()
                    if AUTO and val:
                        self.start()
                elif kind == "done":
                    self.go.configure(state="normal")
                    if AUTO:
                        self.root.after(500, self.root.destroy)
                elif kind == "error":
                    self.go.configure(state="normal")
                    messagebox.showerror("Apocrypha Setup", val)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def detect(self):
        try:
            found = J.find_installs()
        except Exception:
            found = []
        self.q.put(("found", found))
        self.log("Found: " + ", ".join(found) if found else "Didn't find LoreRim automatically. Use Browse to pick the folder that has ModOrganizer.exe.")

    def browse(self):
        d = filedialog.askdirectory(title="Pick your LoreRim folder (the one with ModOrganizer.exe)")
        if d:
            self.root_var.set(os.path.normpath(d))
            self.load_profiles()

    def load_profiles(self):
        r = self.root_var.get().strip()
        if not r or not J.is_mo2(r):
            return
        ps = J.profiles(r)
        self.prof_box["values"] = ps
        last = J.last_profile(r)
        self.prof_var.set(last if last in ps else (ps[0] if ps else ""))

    # ---- work ----
    def start(self):
        r, p, n = self.root_var.get().strip(), self.prof_var.get(), self.name_var.get().strip() or "My LoreRim"
        if not r or not J.is_mo2(r):
            messagebox.showwarning("Apocrypha Setup", "Pick your LoreRim folder first (it has ModOrganizer.exe, mods and profiles).")
            return
        if not p:
            messagebox.showwarning("Apocrypha Setup", "Pick an MO2 profile.")
            return
        self.go.configure(state="disabled")
        threading.Thread(target=self.work, args=(r, p, n), daemon=True).start()

    def work(self, r, p, n):
        try:
            site = J.reachable_site(SITE, log=self.log)
            base = J.fetch_base(site, APPDATA, log=self.log)
            slug = re.sub(r"[^a-z0-9]+", "-", n.lower()).strip("-") or "setup"
            out = os.path.join(OUTDIR, "overlay-%s.json.gz" % slug)
            J.make_overlay(r, p, n, base, out, log=self.log)
            port, served = J.serve_once(out, ORIGINS)
            url = "%s/setup?import=%d" % (site, port)
            self.log("Opening " + url)
            if NO_BROWSER:
                self.log("(--no-browser: not opening it)")
                self.q.put(("done", None))
                return
            webbrowser.open(url)
            if served.wait(120):
                self.log("Loaded into the site. You can close this window.")
            else:
                self.log("The site didn't pick it up. On the site's Your setup page, use 'Load a setup file' and pick:\n  " + out)
            self.q.put(("done", None))
        except Exception as e:
            with open(LOGFILE, "a", encoding="utf-8") as f:      # details go to the log file, not the window
                f.write(traceback.format_exc())
            msg = str(e)
            # HTTPError is a URLError too: only server errors and dropped connections mean "try again later"
            if (e.code >= 500) if isinstance(e, urllib.error.HTTPError) else isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError)):
                msg = ("Couldn't reach %s (%s). The site may be updating: wait a minute and click the button again." % (SITE, e))
            if isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):      # no plain-http fallback since 1.5.3
                msg = ("%s's certificate couldn't be checked, so nothing was downloaded. Something on your network may be intercepting the "
                       "connection (public Wi-Fi, a proxy or antivirus). Try again from another network. (%s)" % (SITE, e.reason))
            self.log("Stopped: " + msg)
            self.log("Details: " + LOGFILE)
            self.q.put(("error", msg))


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
