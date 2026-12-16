import ntpath
import os
import posixpath
import tempfile
import unittest
from unittest import mock

from rspace_client.eln.dcs import DocumentCreationStrategy as DCS
from rspace_client.eln.filetree_importer import TreeImporter, _strip_trailing_separator


class RecordingClient:
    """Stands in for ELNClient: records what TreeImporter creates."""

    def __init__(self, root):
        self.root = root  # uploads are recorded relative to the imported tree
        self.next_id = 0
        self.folders = []
        self.documents = []
        self.document_parents = []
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
        self.document_parents.append(parent_folder_id)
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


_real_walk = os.walk


def walk_listing(first):
    """os.walk with each folder's files in a fixed order, `first` first."""

    def walk(top, *args, **kwargs):
        for dir_name, subdirs, files in _real_walk(top, *args, **kwargs):
            subdirs.sort()
            files.sort(key=lambda f: (f != first, f))
            yield dir_name, subdirs, files

    # Replaces os.walk process-wide (filetree_importer.os is the os module).
    return mock.patch.object(os, "walk", walk)


class Path2IdTest(unittest.TestCase):
    """path2Id maps local folder and file paths to RSpace global IDs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "data")

    def tearDown(self):
        self.tmp.cleanup()

    def import_tree(self, data_dir, **kwargs):
        self.client = RecordingClient(data_dir)
        result = TreeImporter(self.client).import_tree(data_dir, **kwargs)
        self.assertEqual("OK", result["status"])
        return result["path2Id"]

    def test_documents_are_keyed_by_file_path(self):
        make_tree(self.root, ["a.txt", "sub/b.txt"])
        path2Id = self.import_tree(self.root)
        self.assertEqual(
            {
                self.root,
                os.path.join(self.root, "sub"),
                os.path.join(self.root, "a.txt"),
                os.path.join(self.root, "sub", "b.txt"),
            },
            set(path2Id),
        )
        self.assertTrue(path2Id[self.root].startswith("FL"))
        self.assertTrue(path2Id[os.path.join(self.root, "a.txt")].startswith("SD"))

    def test_same_file_name_in_two_folders_keeps_both_entries(self):
        make_tree(self.root, ["a/x.txt", "b/x.txt"])
        path2Id = self.import_tree(self.root)
        self.assertIn(os.path.join(self.root, "a", "x.txt"), path2Id)
        self.assertIn(os.path.join(self.root, "b", "x.txt"), path2Id)

    def test_a_file_named_like_a_relative_data_dir_goes_in_the_folder(self):
        # import_tree("data") with data/data.txt listed first: the document "data"
        # replaced the root folder's entry, so later files were created inside it.
        make_tree(self.root, ["data.txt", "b.txt", "c.txt"])
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp.name)
        with walk_listing(first="data.txt"):
            path2Id = self.import_tree("data")
        self.assertTrue(path2Id["data"].startswith("FL"))
        self.assertEqual([path2Id["data"]] * 3, self.client.document_parents)

    def test_each_subfolder_summary_has_its_own_entry(self):
        # Summary names come from the upload time, so two can be the same.
        make_tree(self.root, ["s1/x.txt", "s2/y.txt"])
        path2Id = self.import_tree(self.root, doc_creation=DCS.DOC_PER_SUBFOLDER)
        summaries = [k for k, v in path2Id.items() if v.startswith("SD")]
        self.assertEqual(2, len(summaries))

    def test_a_trailing_slash_names_the_root_folder_and_keys_it_like_its_children(self):
        # basename("data/") is "": ELNClient.create_folder refused the empty name
        # (ValueError), so nothing was imported. RecordingClient records the name.
        make_tree(self.root, ["a.txt", "sub/b.txt"])
        path2Id = self.import_tree(self.root + os.sep)
        self.assertEqual("data", self.client.folders[0])
        self.assertEqual(
            {
                self.root,
                os.path.join(self.root, "a.txt"),
                os.path.join(self.root, "sub"),
                os.path.join(self.root, "sub", "b.txt"),
            },
            set(path2Id),
        )

    def test_dot_paths_name_the_folder_after_the_real_directory(self):
        make_tree(self.root, ["a.txt"])
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        for data_dir in [".", "./"]:
            with self.subTest(data_dir=data_dir):
                path2Id = self.import_tree(data_dir)
                self.assertEqual("data", self.client.folders[0])
                self.assertEqual({".", os.path.join(".", "a.txt")}, set(path2Id))
        os.chdir(os.path.join(self.root, os.pardir))
        self.import_tree(os.path.join("data", os.pardir))
        self.assertEqual(os.path.basename(self.tmp.name), self.client.folders[0])

    def test_dot_dot_after_a_symlink_imports_the_directory_it_points_to(self):
        # normpath("link/../x") is "x", but on disk it is the link target's sibling.
        make_tree(self.root, ["x/near.txt"])
        make_tree(os.path.join(self.tmp.name, "elsewhere"), ["x/far.txt"])
        os.makedirs(os.path.join(self.tmp.name, "elsewhere", "inner"))
        try:
            os.symlink(
                os.path.join(self.tmp.name, "elsewhere", "inner"),
                os.path.join(self.root, "link"),
                target_is_directory=True,
            )
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        self.import_tree(os.path.join("link", os.pardir, "x"))
        self.assertEqual(["far.txt"], self.client.uploads)

    def test_a_symlinked_directory_is_named_after_the_link(self):
        make_tree(os.path.join(self.tmp.name, "real_target"), ["a.txt"])
        try:
            os.symlink(os.path.join(self.tmp.name, "real_target"), self.root)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create symlinks here")
        self.import_tree(self.root)
        self.assertEqual("data", self.client.folders[0])

    def test_a_filesystem_root_gets_a_folder_name(self):
        # basename("/") is "", and the real client refuses an empty folder name.
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(os.path.abspath(os.sep))
        for data_dir in [os.curdir, os.path.abspath(os.sep)]:
            with (
                self.subTest(data_dir=data_dir),
                mock.patch.object(os, "walk", lambda *args, **kwargs: iter([])),
            ):
                self.import_tree(data_dir)
                self.assertNotEqual("", self.client.folders[-1])


class StripTrailingSeparatorTest(unittest.TestCase):
    # CI runs on Linux only, so Windows rules are checked through ntpath.
    def test_strips_a_trailing_separator_but_leaves_roots_alone(self):
        for pathmod, given, expected in [
            (posixpath, "data/", "data"),
            (posixpath, "//data//", "//data"),
            (posixpath, "/", "/"),
            (posixpath, "data", "data"),
            (ntpath, "data\\", "data"),
            (ntpath, "C:\\data\\", "C:\\data"),
            (ntpath, "C:\\", "C:\\"),  # "C:" would be the current directory on C:
            (ntpath, "C:\\\\", "C:\\"),
            (ntpath, "C:/", "C:/"),
            (ntpath, "C:", "C:"),
            (ntpath, "\\\\srv\\share\\", "\\\\srv\\share\\"),
            (ntpath, "\\\\srv\\share\\\\", "\\\\srv\\share\\"),
        ]:
            with self.subTest(path=given, os=pathmod.__name__):
                self.assertEqual(expected, _strip_trailing_separator(given, pathmod))
