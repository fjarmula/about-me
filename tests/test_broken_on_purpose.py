import unittest


class BrokenOnPurpose(unittest.TestCase):
    def test_fails(self) -> None:
        self.assertEqual(1, 2)
