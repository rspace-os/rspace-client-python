import os
import tempfile
import unittest

from rspace_client.eln.filetree_importer import TreeImporter


class RecordingClient:
    """Stands in for ELNClient: records what TreeImporter creates."""

    def __init__(self, root):
        self.root = root  # uploads are recorded relative to the imported tree
        self.next_id = 0
        self.folders = []
        self.documents = []
        self.uploads = []

    def _new_id(self):
        self.next_id += 1
        return self.next_id

    def create_folder(self, name, parent_folder_id=None):
        self.folders.append(name)
        i = self._new_id()
        return {"id": i, "globalId": f"FL{i}"}

    def create_document(self, name, parent_folder_id=None, fields=None):
        self.documents.append(name)
        i = self._new_id()
        return {"id": i, "globalId": f"SD{i}"}

    def upload_file(self, reader):
        self.uploads.append(os.path.relpath(reader.name, self.root))
        return {"id": self._new_id(), "created": "2026-01-01"}


def make_tree(root, paths):
    for rel in paths:
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("x")


class TreeImporterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "data")
        self.client = RecordingClient(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_hidden_files_and_folders_are_all_skipped(self):
        # Four hidden entries among five, so whatever order the OS lists them in,
        # at least two hidden ones are next to each other.
        make_tree(
            self.root,
            [".h1", ".h2", ".h3", ".h4", "visible.txt"]
            + [".hd1/x.txt", ".hd2/x.txt", ".hd3/x.txt", ".hd4/x.txt", "vd/y.txt"]
            # Filtering inside a subfolder too. One of each kind, so these don't
            # exercise the adjacent-entries bug; the top-level ones above do.
            + ["vd/.h5", "vd/.hd5/z.txt"],
        )
        TreeImporter(self.client).import_tree(self.root)
        self.assertEqual(
            sorted(["visible.txt", os.path.join("vd", "y.txt")]),
            sorted(self.client.uploads),
        )
        self.assertEqual(["data", "vd"], sorted(self.client.folders))

    def test_hidden_entries_are_imported_when_not_ignored(self):
        make_tree(self.root, [".h1", ".h2", "visible.txt", ".hd1/x.txt"])
        TreeImporter(self.client).import_tree(self.root, ignore_hidden_folders=False)
        self.assertEqual(
            sorted([".h1", ".h2", "visible.txt", os.path.join(".hd1", "x.txt")]),
            sorted(self.client.uploads),
        )

    def test_subfolder_named_like_an_earlier_document_is_created(self):
        # data/foo.txt becomes document "foo"; the folder data/sub/foo must still be made.
        make_tree(self.root, ["foo.txt", "sub/foo/y.txt"])
        result = TreeImporter(self.client).import_tree(self.root)
        self.assertEqual("OK", result["status"])
        self.assertEqual(["data", "foo", "sub"], sorted(self.client.folders))
        self.assertEqual(["foo", "y"], sorted(self.client.documents))
