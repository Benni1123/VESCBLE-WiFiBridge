# ─────────────────────────────────────────────────────────────────────────────
# Webseiten vor dem Uebersetzen packen
#
# Warum: HTML und JavaScript liegen als Klartext im Flash und machen den
# groessten Einzelposten der Firmware aus. Gepackt bleibt rund ein Drittel
# uebrig. Der ESP entpackt dabei NICHTS — er liefert die Bytes unveraendert mit
# dem Kopf "Content-Encoding: gzip" aus, der Browser macht den Rest. Dadurch
# ist es nicht nur kleiner, sondern auch schneller als vorher.
#
# Was passiert:
#
#     web/heat.html   ->   src/heat_page_gz.h
#     web/style.css   ->   src/style_page_gz.h
#     web/app.js      ->   src/app_page_gz.h
#
# Die Quelldatei bleibt normales, lesbares HTML. Erzeugt wird daraus ein
# Byte-Array in PROGMEM plus seine Laenge.
#
# Einbinden in platformio.ini (VOR dem Uebersetzen, deshalb "pre:"):
#
#     extra_scripts =
#         pre:tools/gzip_pages.py
#         post:generate_version.py
#         post:merge_firmware.py
#         post:archive_elf.py
#
# Die erzeugten Dateien gehoeren NICHT in die Versionsverwaltung — sie
# entstehen bei jedem Build neu. Eintrag fuer .gitignore:
#
#     src/*_page_gz.h
# ─────────────────────────────────────────────────────────────────────────────

# pyright: reportUndefinedVariable=false

import gzip
import json
import os
import re
import shutil
import subprocess

Import("env")  # noqa: F821  (von PlatformIO bereitgestellt)

PROJECT = env.subst("$PROJECT_DIR")  # noqa: F821
WEB_DIR = os.path.join(PROJECT, "web")
SRC_DIR = os.path.join(PROJECT, "src")

# Nur Build-Werkzeuge: auf dem ESP wird weiterhin ausschliesslich gzip ausgeliefert.
NODE = shutil.which("node")
if not NODE:
    raise RuntimeError("Node.js LTS fehlt: zum Minifizieren der Webassets installieren")
TERSER = os.path.join(PROJECT, "node_modules", "terser", "bin", "terser")
CLEAN_CSS = os.path.join(PROJECT, "node_modules", "clean-css")
with open(os.path.join(PROJECT, "package.json"), encoding="utf-8") as fh:
    minifiers = json.load(fh)["devDependencies"]
minifiers_ready = os.path.isfile(TERSER) and os.path.isdir(CLEAN_CSS)
for name, wanted in minifiers.items():
    try:
        with open(os.path.join(PROJECT, "node_modules", name, "package.json"),
                  encoding="utf-8") as fh:
            minifiers_ready = minifiers_ready and json.load(fh)["version"] == wanted
    except (OSError, ValueError, KeyError):
        minifiers_ready = False
if not minifiers_ready:
    npm = shutil.which("npm")
    if not npm or env.Execute(  # noqa: F821
        '"%s" ci --ignore-scripts --no-audit --no-fund --include=dev --prefix "%s"'
        % (npm, PROJECT)
    ) != 0:
        raise RuntimeError("JS/CSS-Minifier konnten nicht installiert werden (npm ci)")


def minify_text(text, kind):
    if kind == "script":
        # Ohne compress/mangle: Namen und Logik bleiben erhalten, auch globale
        # Funktionen fuer onclick-Attribute. Terser beruecksichtigt ASI.
        command = [NODE, TERSER]
    else:
        command = [
            NODE, "-e",
            "const fs=require('fs'),CleanCSS=require('clean-css');"
            "const result=new CleanCSS({level:1}).minify(fs.readFileSync(0,'utf8'));"
            "if(result.errors.length){console.error(result.errors.join('\\n'));process.exit(1);}"
            "process.stdout.write(result.styles);",
        ]
    return subprocess.run(
        command, input=text, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, cwd=PROJECT,
    ).stdout


def minify_asset(path, raw):
    """Nur JS/CSS verkleinern; HTML, Texte und Inline-Handler bleiben unveraendert."""
    text = raw.decode("utf-8")
    ext = os.path.splitext(path)[1]
    if ext == ".js":
        text = minify_text(text, "script")
    elif ext == ".css":
        text = minify_text(text, "style")
    elif ext == ".html":
        # Nur die eigenen, attributlosen Bloecke; externe Scripts und andere
        # Script-Typen (z.B. JSON) bleiben unveraendert.
        for tag in ("script", "style"):
            text = re.sub(
                r"(<%s>)(.*?)(</%s>)" % (tag, tag),
                lambda m: m[1] + minify_text(m[2], tag) + m[3],
                text,
                flags=re.DOTALL,
            )
    return text.encode("utf-8")


def c_name(stem):
    """heat -> HEAT_PAGE_GZ"""
    return re.sub(r"[^A-Za-z0-9]", "_", stem).upper() + "_PAGE_GZ"


def build_one(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    with open(path, "rb") as fh:
        raw = fh.read()
    compact = minify_asset(path, raw)

    # mtime=0: ohne das steckt der Zeitstempel im gzip-Kopf, und die Datei
    # aendert sich bei jedem Build — das wuerde jedes Mal eine neue
    # Firmware-Kennung erzeugen, obwohl sich nichts geaendert hat.
    packed = gzip.compress(compact, compresslevel=9, mtime=0)

    # Gegenprobe: wieder auspacken und vergleichen. Lieber hier ein harter
    # Abbruch als eine Firmware, die eine halbe Seite ausliefert.
    if gzip.decompress(packed) != compact:
        raise RuntimeError("gzip-Gegenprobe fehlgeschlagen fuer %s" % path)

    name = c_name(stem)
    out  = os.path.join(SRC_DIR, "%s_page_gz.h" % stem)

    lines = ["// Erzeugt von tools/gzip_pages.py aus web/%s - NICHT von Hand aendern."
             % os.path.basename(path),
             "// Quelle: %d Byte, gepackt: %d Byte (%.0f%% kleiner)."
             % (len(raw), len(packed), 100.0 - 100.0 * len(packed) / len(raw)),
             "#pragma once",
             "#include <pgmspace.h>",
             "",
             "static const unsigned char %s[] PROGMEM = {" % name]

    for i in range(0, len(packed), 16):
        chunk = packed[i:i + 16]
        lines.append("  " + ",".join("0x%02x" % b for b in chunk) + ",")

    lines.append("};")
    lines.append("static const unsigned int %s_LEN = %d;" % (name, len(packed)))
    lines.append("")

    text = "\n".join(lines)

    # Nur schreiben, wenn sich etwas geaendert hat: sonst stuft PlatformIO die
    # abhaengigen Dateien bei jedem Build als veraltet ein und uebersetzt alles
    # neu.
    if os.path.isfile(out):
        with open(out, "r", encoding="utf-8") as fh:
            if fh.read() == text:
                print("Seiten: %s unveraendert" % os.path.basename(out))
                return
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("Seiten: %s -> %s (%d -> %d Byte, %.0f%% kleiner)"
          % (os.path.basename(path), os.path.basename(out),
             len(raw), len(packed), 100.0 - 100.0 * len(packed) / len(raw)))


if not os.path.isdir(WEB_DIR):
    print("Seiten: kein web/-Verzeichnis - nichts zu packen")
else:
    for f in sorted(os.listdir(WEB_DIR)):
        if f.endswith((".html", ".css", ".js")):
            build_one(os.path.join(WEB_DIR, f))