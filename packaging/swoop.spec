# uv run --group build pyinstaller packaging/swoop.spec --noconfirm
from pathlib import Path

import comtypes.client
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, copy_metadata
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
                                                 VSVersionInfo)

root = Path(SPECPATH).parent
version = next(line.split('"')[1] for line in (root / "pyproject.toml").read_text("utf-8").splitlines() if line.startswith("version"))
numbers = tuple(int(n) for n in version.split(".")) + (0,)

# Windows' own description of UI Automation, as Python. Made now, so that the app need not make it at every start.
comtypes.client.GetModule("UIAutomationCore.dll")
comtypes.client.CreateObject("SAPI.SpVoice")

datas = copy_metadata("swoop") + [(str(root / "swoop/ui/swoop.ico"), "swoop/ui"), (str(root / "LICENSE"), ".")]
binaries = collect_dynamic_libs("sherpa_onnx")
hidden = [f"comtypes.gen.{p.stem}" for p in Path(comtypes.client.gen_dir).glob("*.py") if p.stem != "__init__"]
for package in ("winrt", "faster_whisper"):
    d, b, h = collect_all(package)
    datas, binaries, hidden = datas + d, binaries + b, hidden + h

a = Analysis([str(root / "packaging/main.py")], pathex=[str(root)], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "pytest", "_pytest", "pygments", "IPython", "matplotlib", "PySide6.QtQml", "PySide6.QtQuick",
                       "PySide6.QtNetwork", "PySide6.QtOpenGL", "PySide6.QtSql", "PySide6.QtTest"])
# Qt parts that nothing here uses: its software OpenGL alone is 20 MB.
unused = ("opengl32sw", "Qt6Quick", "Qt6Qml", "Qt6Pdf", "Qt6VirtualKeyboard", "Qt6OpenGL", "Qt6Network", "translations")
a.binaries = [x for x in a.binaries if not any(u in x[0] for u in unused)]
a.datas = [x for x in a.datas if "PySide6" not in x[0] or not any(u in x[0] for u in unused)]

about = VSVersionInfo(ffi=FixedFileInfo(filevers=numbers, prodvers=numbers), kids=[
    StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in {
        "CompanyName": "Shaktisinh Chavda", "FileDescription": "Swoop", "FileVersion": version, "InternalName": "Swoop",
        "LegalCopyright": "MIT License", "OriginalFilename": "Swoop.exe", "ProductName": "Swoop", "ProductVersion": version}.items()])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Swoop", console=False, icon=str(root / "swoop/ui/swoop.ico"),
          version=about, upx=False)
COLLECT(exe, a.binaries, a.datas, name="Swoop", upx=False)
