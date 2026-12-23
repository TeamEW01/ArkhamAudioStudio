import os, sys, tempfile, subprocess
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
base = Path(tempfile.mkdtemp())
os.environ.pop("ARKHAM_STUDIO_HOME", None)
os.environ["APPDATA"] = str(base / "appdata"); os.environ["HOME"] = str(base / "home"); os.environ["USERPROFILE"] = str(base / "home")
(base / "home").mkdir()
from aas import common, project
from aas.common import Ctx

assert common.data_root() == (base / "home" / "ArkhamAudioStudio"), common.data_root()      # default
old = common.data_root()
p = project.Project("knight"); (p.edit_dir / "x.wav").write_bytes(b"1234"); (p.dir / "index.json").write_text("{}")
(old / "tools").mkdir(exist_ok=True); (old / "tools" / "t.bin").write_bytes(b"t")

new = base / "D_drive" / "AAS data"
assert common.check_data_target(new, old) == ""
assert common.check_data_target(old / "sub", old) == "nested" and common.check_data_target(base / "home", old) == "nested"
n = common.copy_data(old, new, Ctx(log=lambda *a, **k: None)); assert n >= 3, n
common.set_data_root(new)
assert common.data_root() == new and common.tools_dir() == new / "tools"
p2 = project.Project("knight"); assert p2.dir == new / "knight" and (p2.edit_dir / "x.wav").read_bytes() == b"1234"
assert (old / "knight" / "1_EDIT_WAV" / "x.wav").exists()                                   # old data untouched

# remembered across a restart (fresh interpreter, no env override)
code = "import sys; sys.path.insert(0, %r); from aas import common; print(common.data_root())" % str(Path(__file__).resolve().parent.parent)
out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ).stdout.strip()
assert out == str(new), out
# back to default removes the pointer
common.set_data_root(common.default_data_root()); assert not common._pointer().exists()
out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=os.environ).stdout.strip()
assert out == str(old), out
# tool folder option is next to the program
assert common.tool_folder_data().parent == common.app_dir()
# read-only target is rejected
ro = base / "ro"; ro.mkdir(); os.chmod(ro, 0o500)
if os.geteuid() != 0: assert common.check_data_target(ro / "x", old) == "readonly"
print("DATA FOLDER TESTS PASSED")
