from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from demo.practicum import init_demo, checked_root, location, verify_demo, REPO


class PracticumTests(unittest.TestCase):
    def test_checkout_and_unmarked_directory_refused(self):
        with self.assertRaises(ValueError):location(REPO/'demo'/'data')
        with TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):checked_root(directory)

    def test_fresh_synthetic_database_and_safe_repeat(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)/'new-demo'
            init_demo(root)
            self.assertEqual(checked_root(root),root.resolve())
            verify_demo(root)
            before=(root/'workspace-demo.sqlite3').read_bytes()
            with self.assertRaises(FileExistsError):init_demo(root)
            self.assertEqual((root/'workspace-demo.sqlite3').read_bytes(),before)


if __name__=='__main__':unittest.main()
