"""The VM stream carries complete local phrases and an explicit stop frame."""
import io
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from desktop.reader.speech import HEADER, frames, pipe_path


class SpeechChannel(unittest.TestCase):
    def test_phrase_then_stop(self):
        word = "João, ação e café"
        stream = b"noise" + HEADER + word.encode() + b"\n" + HEADER + b"\n"
        self.assertEqual(list(frames(io.BytesIO(stream))), [word, ""])

    def test_interrupted_phrase_and_corrupt_bytes(self):
        invalid = (HEADER + b"old" + HEADER + b"new\n" + HEADER + b"\xc0\x80\n" +
                   HEADER + b"\x1b[2J\n" + HEADER + b"\x00\n" + HEADER + b"cut")
        self.assertEqual(list(frames(io.BytesIO(invalid))), ["new"])

    def test_limit_and_resynchronization(self):
        valid = "é" * 110
        stream = (HEADER + b"x" * 221 + b"\n" +
                  HEADER + valid.encode() + b"\n" + HEADER + b"next\n")
        self.assertEqual(list(frames(io.BytesIO(stream))), [valid, "next"])

    def test_local_name(self):
        self.assertEqual(pipe_path("slurb-reader"), r"\\.\pipe\slurb-reader")
        for name in ("", "../data", "slurb-reader-../x", "host", "slurb-reader-\n"):
            with self.assertRaises(ValueError):
                pipe_path(name)


if __name__ == "__main__":
    unittest.main()
