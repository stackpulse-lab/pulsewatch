#!/usr/bin/env python3
"""Run the PulseWatch test suite with the standard library only."""

import sys
import unittest


def main() -> int:
    suite = unittest.TestLoader().discover("tests", top_level_dir=".")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
