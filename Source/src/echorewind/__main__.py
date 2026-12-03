"""Entry point: ``python -m echorewind`` (the Windows launcher runs exactly this)."""

import sys

from echorewind.app import main

if __name__ == "__main__":
    sys.exit(main(sys.argv))
