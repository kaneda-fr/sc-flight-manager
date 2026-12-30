"""`python -m scfm`: same as the `scfm` command, without its launcher exe. Also the packaged program's entry.

Windows Smart App Control can block the unsigned scfm.exe launcher that uv
generates (os error 4551); python.exe itself is signed, so this still runs.
"""
import sys

from scfm.ocr import worker

# the price reader's child process: before the lock, the windows and the log, none of which are its business
if sys.argv[1:2] == [worker.ARGUMENT]:
    sys.exit(worker.run(sys.argv[2:]))

from scfm.app import main  # noqa: E402

main()
