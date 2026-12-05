"""Compile and run tools/test_stream_heap.cpp: the startup heap-size rules (src/skate3_stream_heap.h) change
only their own pool rows (StreamerHeap 39 -> 64, AudioHeap 30 -> 34, SystemHeap 10 -> 16, LWHeap 5 -> 8 MiB)
and only once.
Usage (repository root): python tools/test_stream_heap.py
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class StreamHeapRules(unittest.TestCase):
    def test_heap_rules(self):
        compiler = (os.environ.get('CXX') or shutil.which('clang++-20')
                    or shutil.which('clang++') or shutil.which('c++'))
        self.assertIsNotNone(compiler, 'A C++ compiler is required for the heap rule test')
        with tempfile.TemporaryDirectory(prefix='skate3_heap_rules_') as tmp:
            binary = Path(tmp) / ('heap_rules.exe' if os.name == 'nt' else 'heap_rules')
            # The checks are assert()s: compiled without NDEBUG.
            subprocess.run([compiler, '-std=c++20', '-O1', str(ROOT / 'tools' / 'test_stream_heap.cpp'), '-o',
                            str(binary)], check=True)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())


if __name__ == '__main__':
    unittest.main()
