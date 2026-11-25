'''
Test suite. Run from the project root:

    python3 -m unittest discover -s tests -t . -b        # -b hides the simulator's prints of passing tests

Tests marked "SUSPECTED BUG" in their docstring assert the behaviour that looks intended; they fail on purpose
until the code (or the test) is changed.
'''
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen') # no windows popping up, works without a display
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT) # app loads indicator and trader modules by paths relative to the project root
