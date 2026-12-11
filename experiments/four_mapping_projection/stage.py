"""Stage the original project kernels unchanged with a two-projection host."""
from pathlib import Path
import shutil
import sys

src = Path(__file__).resolve().parent.parent / "unified_evaluation/unified_eval"
dest = Path(sys.argv[1])
for name in ("common.h", "kernel.cpp"):
    shutil.copyfile(src / name, dest / name)
makefile = (src / "Makefile").read_text()
(dest / "Makefile").write_text(makefile.replace("include ../common.mk", "include $(ROOT_DIR)/tests/regression/common.mk"))
host = (src / "main.cpp").read_text()
for before, after in [
    ("argc != 5", "argc != 6"),
    ("arg.M = 256; arg.N = 128;", "arg.M = std::strtoul(argv[5], nullptr, 10); arg.N = 64;\n  if (arg.M < 128 || arg.M > 4096 || arg.M % 64) return 2;"),
    ("std::vector<std::string> stages = separate", 'setenv("P20_OBS_Y", std::to_string(arg.Y_addr).c_str(), 1);\n  setenv("P20_OBS_TILES", std::to_string(tiles).c_str(), 1);\n\n  std::vector<std::string> stages = separate'),
]:
    if host.count(before) != 1:
        raise ValueError(before)
    host = host.replace(before, after)
(dest / "main.cpp").write_text(host)
