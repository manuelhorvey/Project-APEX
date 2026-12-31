# Thin launcher: Wine's embedded Python (python311._pth) ignores PYTHONPATH, so add
# the repo src dir, a side directory of Windows wheels (pydantic, pyyaml,
# pydantic-settings) and a small fcntl shim explicitly, then run the shipped
# bridge entrypoint unchanged.
import runpy
import sys

sys.path.insert(0, r"Z:\workspace\apex-demo-test-evidence\winshim")
sys.path.insert(0, r"Z:\workspace\apex-demo-test-evidence\winpkgs")
sys.path.insert(0, r"Z:\workspace\apex-demo-test\src")
sys.argv = [r"Z:\workspace\apex-demo-test\scripts\mt5_demo_write_bridge.py"] + sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
