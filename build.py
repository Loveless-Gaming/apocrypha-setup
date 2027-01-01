"""Compile Apocrypha Setup into a folder program and zip it.

    py -m pip install -r requirements.txt
    py build.py [--jobs N]

Needs Windows and the Visual Studio C++ build tools. Everything goes to build\\ next to this file.
A folder program, not one single exe: virus scanners often flag single-file Python programs by mistake.
"""
import argparse, hashlib, importlib.metadata, os, re, shutil, subprocess, sys, sysconfig, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = 'https://github.com/Loveless-Gaming/apocrypha-setup'
TOP = 'Apocrypha Setup'
README = """Apocrypha Setup %s

Unzip the whole folder, then run Apocrypha-Setup.exe. The other files have to stay next to it.
It looks for LoreRim on this PC's own drives (not network or removable ones) and only reads it. Nothing in it is changed and nothing is uploaded.
The stock data it downloads is kept in %%LOCALAPPDATA%%\\Apocrypha. Your setup is saved in Documents\\Apocrypha and opened on https://apocrypha.guide/setup
Windows may say the publisher is unknown, because the program isn't signed.

Free software under the GNU GPL, version 3 (LICENSE.txt). The source code and how to compile it:
%s
"""


def text(path, s):
    with open(path, 'wb') as f:
        f.write(s.replace('\r\n', '\n').replace('\n', '\r\n').encode('utf-8'))


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def notices():
    out = ['This program includes the Python runtime, compiled with Nuitka, and the lz4 package.\n'
           'The lists in lrdb/tables.py are generated from Mutagen (GPL-3.0, https://github.com/Mutagen-Modding/Mutagen).\n',
           '==== Python ====\n\n' + read(os.path.join(sysconfig.get_paths()['stdlib'], '..', 'LICENSE.txt'))]
    for f in importlib.metadata.files('lz4') or []:
        if 'LICENSE' in f.name.upper():
            out.append('==== lz4 ====\n\n' + read(f.locate()))
    return '\n\n'.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--jobs', type=int, default=max(1, (os.cpu_count() or 2) // 2))
    a = ap.parse_args()
    out = os.path.join(HERE, 'build')
    obj, rel = os.path.join(out, 'nuitka'), os.path.join(out, 'release')
    for d in (obj, rel):
        if os.path.isdir(d):
            shutil.rmtree(d)
        os.makedirs(d)
    ver = '.'.join(re.search(r'^APP_VERSION = \((\d+), (\d+), (\d+)\)', read(os.path.join(HERE, 'lrdb', 'setupjob.py')), re.M).groups())
    subprocess.run([sys.executable, '-m', 'nuitka', '--mode=standalone', '--msvc=latest', '--output-dir=' + obj,
                    '--output-filename=Apocrypha-Setup.exe', '--windows-console-mode=disable', '--enable-plugin=tk-inter',
                    '--include-module=lz4.frame', '--include-windows-runtime-dlls=yes', '--assume-yes-for-downloads',
                    '--nofollow-import-to=unittest,pydoc,doctest,setuptools,pip', '--jobs=%d' % a.jobs,
                    '--company-name=Loveless Gaming', '--product-name=Apocrypha Setup',
                    '--file-description=Apocrypha Setup (LoreRim database)', '--file-version=' + ver, '--product-version=' + ver,
                    '--copyright=(c) 2026 Loveless Gaming. GNU GPL version 3.', '--no-progressbar', 'setup_app.py'],
                   cwd=HERE, check=True, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
    dest = os.path.join(rel, TOP)
    shutil.copytree(os.path.join(obj, 'setup_app.dist'), dest)
    text(os.path.join(dest, 'README.txt'), README % (ver, SOURCE))
    text(os.path.join(dest, 'LICENSE.txt'), read(os.path.join(HERE, 'LICENSE')))
    text(os.path.join(dest, 'THIRD-PARTY-NOTICES.txt'), notices())
    zp = os.path.join(rel, 'Apocrypha-Setup.zip')
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for root, _, files in os.walk(dest):
            for f in sorted(files):
                p = os.path.join(root, f)
                z.write(p, os.path.relpath(p, rel).replace('\\', '/'))
    for p in (zp, os.path.join(dest, 'Apocrypha-Setup.exe')):
        with open(p, 'rb') as f:
            print(hashlib.sha256(f.read()).hexdigest(), os.path.getsize(p), os.path.basename(p))
    print('version', ver, 'in', rel)


if __name__ == '__main__':
    main()
