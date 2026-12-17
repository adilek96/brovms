"""Create an isolated Python distribution from a clean broVMS environment."""
import hashlib
import os
from pathlib import Path
import shutil
import sys
from urllib.request import urlopen
import zipfile

ROOT=Path(__file__).resolve().parents[1]
BUILD=ROOT/"build"
APP=BUILD/"app"
RUNTIME=APP/"runtime"
SITE=Path(sys.prefix)/"Lib/site-packages"
VERSION="3.12.10"
HASH="4ACBED6DD1C744B0376E3B1CF57CE906F9DC9E95E68824584C8099A63025A3C3"
modules="""annotated_doc annotated_types anyio av av.libs click cv2 fastapi flatbuffers google h11 idna numpy numpy.libs
onnxruntime opentelemetry packaging pydantic pydantic_core starlette typing_inspection uvicorn typing_extensions.py""".split()


def copy(source,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    if source.is_dir():
        shutil.copytree(source,dest,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pdb'))
    else:
        shutil.copy2(source,dest)


def runtime():
    if sys.version_info[:2]!=(3,12) or sys.maxsize<2**32:
        raise SystemExit("Use 64-bit Python 3.12")
    BUILD.mkdir(exist_ok=True)
    bundle=BUILD/"python.zip"
    if not bundle.exists():
        with urlopen(f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip",timeout=120) as r:
            bundle.write_bytes(r.read())
    if hashlib.sha256(bundle.read_bytes()).hexdigest().upper()!=HASH:
        raise SystemExit("Python archive hash mismatch")
    with zipfile.ZipFile(bundle) as file:
        file.extractall(RUNTIME)
    (RUNTIME/"python312._pth").write_text("python312.zip\n.\n..\nLib/site-packages\n",encoding="ascii")
    for name in modules:
        copy(SITE/name,RUNTIME/"Lib/site-packages"/name)
    for entry in SITE.glob("*.dist-info"):
        if not entry.name.startswith(("pip-","imageio_ffmpeg-")):
            copy(entry,RUNTIME/"Lib/site-packages"/entry.name)
    for name in ["win32/_win32sysloader.pyd","win32/win32crypt.pyd","pywin32_system32/pywintypes312.dll"]:
        copy(SITE/name,RUNTIME/Path(name).name)
    copy(SITE/"win32/lib/pywintypes.py",RUNTIME/"pywintypes.py")
    crt=sorted(Path(os.environ["ProgramFiles"]).glob("Microsoft Visual Studio/*/*/VC/Redist/MSVC/14.4*/x64/Microsoft.VC143.CRT"))
    if not crt:
        raise SystemExit("Install VS 2022 x64 VC143 redistributable files")
    for lib in crt[-1].glob("*.dll"):
        copy(lib,RUNTIME/lib.name)


def application():
    for pattern in ("web/*.html","web/*.js","web/*.css","ai/*.py","ai/*LICENSE.txt"):
        for f in ROOT.glob(pattern):
            if not f.name.startswith("test_"):
                copy(f,APP/f.relative_to(ROOT))
    for name in ("yunet","sface","ocr","plate","yolox_nano"):
        copy(ROOT/f"ai/{name}.onnx",APP/f"ai/{name}.onnx")
    copy(ROOT/"installer/server.py",APP/"server.py")
    copy(ROOT/"README.md",APP/"README.md")


if __name__=="__main__":
    if "--app-only" not in sys.argv:
        runtime()
    application()

