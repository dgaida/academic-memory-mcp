"""Tests for test_memory_logic.py."""
import unittest
from mcp_university.utils.memory import normalize_memory_class_paths, resolve_memory_index_names

class TestMemoryLogic(unittest.TestCase):
    """Test class."""
    def test_shared_paths(self):
        """Test function docstring."""
        class_paths = {
            "PAV_Anerkennung": "D:/TH_Koeln/PAV/Memory",
            "PAV_Nachteilsausgleich": "D:/TH_Koeln/PAV/Memory",
            "Individual": "D:/Other/Path"
        }
        mapping = resolve_memory_index_names(class_paths)

        self.assertEqual(mapping["PAV_Anerkennung"], "PAV")
        self.assertEqual(mapping["PAV_Nachteilsausgleich"], "PAV")
        self.assertEqual(mapping["Individual"], "Individual")

    def test_shared_paths_no_underscore(self):
        """Test function docstring."""
        class_paths = {
            "ClassA": "D:/shared",
            "ClassB": "D:/shared"
        }
        mapping = resolve_memory_index_names(class_paths)

        index_name = mapping["ClassA"]
        self.assertIn(index_name, ["ClassA", "ClassB"])
        self.assertEqual(mapping["ClassB"], index_name)

    def test_unique_paths(self):
        """Test function docstring."""
        class_paths = {
            "A": "path/a",
            "B": "path/b"
        }
        mapping = resolve_memory_index_names(class_paths)
        self.assertEqual(mapping["A"], "A")
        self.assertEqual(mapping["B"], "B")

    def test_memory_and_okf_paths_share_index(self) -> None:
        """Tests that Memory and adjacent OKF notation resolve identically."""
        class_paths = {
            "PAV_A": "D:/TH_Koeln/PAV/Memory",
            "PAV_B": "D:/TH_Koeln/PAV/okf",
        }

        normalized_paths = normalize_memory_class_paths(class_paths)
        mapping = resolve_memory_index_names(class_paths)

        self.assertEqual(normalized_paths["PAV_A"], normalized_paths["PAV_B"])
        self.assertEqual(mapping, {"PAV_A": "PAV", "PAV_B": "PAV"})

    def test_resolve_memory_index_names_exception(self) -> None:
        """Tests that resolve_memory_index_names handles Path conversion exceptions.

        Args:
            None

        Returns:
            None
        """
        class_paths = {
            "ClassWithIntPath": 123
        }
        mapping = resolve_memory_index_names(class_paths)
        self.assertEqual(mapping["ClassWithIntPath"], "ClassWithIntPath")

if __name__ == "__main__":
    unittest.main()
