import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gate.folders import load_folders, new_folder, remove_folder, save_folders, upsert_folder


class FolderStoreTests(unittest.TestCase):
    def test_new_folder_normalizes_domains(self) -> None:
        folder = new_folder("Social media", ["https://www.reddit.com", "reddit.com"])
        self.assertEqual(folder["name"], "Social media")
        self.assertEqual(folder["domains"], ["reddit.com"])

    def test_upsert_and_remove(self) -> None:
        first = new_folder("Work", ["google.com"])
        folders = upsert_folder([], first)
        second = new_folder("Social media", ["reddit.com"])
        folders = upsert_folder(folders, second)
        self.assertEqual(len(folders), 2)
        updated = {**first, "domains": ["google.com", "gemini.google.com"]}
        folders = upsert_folder(folders, updated)
        self.assertEqual(len(folders), 2)
        folders = remove_folder(folders, first["id"])
        self.assertEqual(len(folders), 1)
        self.assertEqual(folders[0]["name"], "Social media")

    def test_save_and_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "folders.json"
            with patch("gate.folders.FOLDERS_PATH", path):
                folder = new_folder("Streaming", ["netflix.com"])
                save_folders([folder])
                loaded = load_folders()
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["domains"], ["netflix.com"])


if __name__ == "__main__":
    unittest.main()
