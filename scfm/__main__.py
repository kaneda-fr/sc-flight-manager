"""`python -m scfm`: same as the `scfm` command, without its launcher exe.

Windows Smart App Control can block the unsigned scfm.exe launcher that uv
generates (os error 4551); python.exe itself is signed, so this still runs.
"""
from scfm.app import main

main()
