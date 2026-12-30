"""Investigate one case in the terminal.

python flippoint.py demo/invoice/case.json
python flippoint.py demo/invoice/case.json --check-test demo/invoice/bad_test.py
"""

import sys

from backend.cli import main

if __name__ == "__main__":
    sys.exit(main())
