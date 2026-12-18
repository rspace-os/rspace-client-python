#!/usr/bin/env python3
"""
Created on Thu Nov  4 20:56:36 2021

@author: richard
"""

import os
import re
from typing import Any

from rspace_client.eln import eln
from rspace_client.eln.dcs import DocumentCreationStrategy as DCS


def assert_is_readable_dir(data_dir: str | os.PathLike[str]) -> None:
    if not os.access(data_dir, os.R_OK):
        raise ValueError(f"{data_dir} is not readable")
    if not os.path.isdir(data_dir):
        raise ValueError(f"{data_dir} is not a directory")


def _strip_trailing_separator(path: str, pathmod: Any = os.path) -> str:
    """
    "data/" -> "data". A root keeps its separator: "C:\\" -> "C:" would mean the
    current directory on drive C. Only the separator goes: normpath would rewrite
    "link/../x" without following the link, and import a different directory.
    """
    drive, rest = pathmod.splitdrive(path)
    stripped = rest.rstrip(pathmod.sep + (pathmod.altsep or ""))
    return drive + (stripped or rest[:1])


class TreeImporter:
    def __init__(self, eln_client: "eln.ELNClient") -> None:
        self.cli = eln_client

    def _create_file_linking_doc(
        self,
        content: str,
        parent_folder_id: int | str | None,
        name: str,
        path2Id: dict[str, str],
        path: str,
    ) -> None:
        rs_doc = self.cli.create_document(
            name,
            parent_folder_id=parent_folder_id,
            fields=[{"content": content}],
        )
        # Keyed by path, not name: a name can repeat, or match a folder's key.
        path2Id[path] = rs_doc["globalId"]

    def _generate_summary_content(self, rs_files: list) -> str:
        s = "<table><tr><th>Original file name</th><th>RSpace file</th></tr>"
        for o, r in rs_files:
            s = s + f"<tr><td>{o}</td><td><fileId={r['id']}></td></tr>"
        s = s + "</table>"
        return s

    def import_tree(
        self,
        data_dir: str,
        parent_folder_id: int | str | None = None,
        ignore_hidden_folders: bool = True,
        halt_on_error: bool = False,
        doc_creation: DCS = DCS.DOC_PER_FILE,
    ) -> dict:
        def _sanitize(path: str) -> str:
            return re.sub(r"/", "-", path)

        def _filter_dot_files(names: list[str]) -> None:
            # Replace the contents in place: os.walk only skips pruned subfolders
            # if the list it handed out is modified. Removing while iterating
            # skipped the entry after each removed one.
            names[:] = [n for n in names if not n.startswith(".")]

        assert_is_readable_dir(data_dir)
        # "data/" named the folder "" and keyed it unlike its children.
        data_dir = _strip_trailing_separator(data_dir)
        path2Id: dict[str, str] = {}

        # maintain mapping of local directory paths to RSpace folder Ids
        result: dict[str, Any] = {}
        result["status"] = "FAILED"
        result["path2Id"] = path2Id
        ## replace any forward slashes (e.g in windows path names)

        name = os.path.basename(data_dir)
        if name in ("", os.curdir, os.pardir):
            # ".", "./" and "..": use the directory's real name. Not for every path,
            # or a symlinked directory would be named after its target.
            # A filesystem root has no name: use the path as given.
            name = os.path.basename(os.path.realpath(data_dir)) or data_dir
        folder = self.cli.create_folder(_sanitize(name), parent_folder_id)
        path2Id[data_dir] = folder["globalId"]
        all_rs_files = []
        create_subfolders = doc_creation in (DCS.DOC_PER_FILE, DCS.DOC_PER_SUBFOLDER)

        for dirName, subdirList, fileList in os.walk(data_dir):
            if ignore_hidden_folders:
                _filter_dot_files(subdirList)
                _filter_dot_files(fileList)
            if create_subfolders:
                # os.walk visits each folder once, so no folder is created twice.
                for sf in subdirList:
                    rs_folder = self.cli.create_folder(
                        _sanitize(os.path.basename(sf)), path2Id[dirName]
                    )
                    path2Id[os.path.join(dirName, sf)] = rs_folder["globalId"]
            rs_files_in_subdir = []

            for f in fileList:
                try:
                    with open(os.path.join(dirName, f), "rb") as reader:
                        rs_file = self.cli.upload_file(reader)
                        all_rs_files.append((f, rs_file))
                        rs_files_in_subdir.append((f, rs_file))
                except OSError as x:
                    if halt_on_error:
                        self.cli.serr(
                            f"{x} raised while opening {f} - halting on error"
                        )
                        result["status"] = "HALTED_ON_ERROR"
                        return result
                    else:
                        self.cli.serr(f"{x} raised while opening {f} - continuing")
                        continue  ## next file
                doc_name = os.path.splitext(f)[0]

                ## just puts link to the document
                if doc_creation == DCS.DOC_PER_FILE:
                    parent_folder_id = path2Id[dirName]
                    content_string = f"<fileId={rs_file['id']}>"
                    self._create_file_linking_doc(
                        content_string,
                        parent_folder_id,
                        doc_name,
                        path2Id,
                        os.path.join(dirName, f),
                    )
            if (doc_creation == DCS.DOC_PER_SUBFOLDER) and (
                len(rs_files_in_subdir) > 0
            ):
                parent_folder_id = path2Id[dirName]
                content = self._generate_summary_content(rs_files_in_subdir)
                summary_name = f"Summary-doc{rs_files_in_subdir[0][1]['created']}"
                self._create_file_linking_doc(
                    content,
                    parent_folder_id,
                    summary_name,
                    path2Id,
                    os.path.join(dirName, summary_name),
                )
        if (doc_creation == DCS.SUMMARY_DOC) and (len(all_rs_files) > 0):
            content = self._generate_summary_content(all_rs_files)
            summary_name = f"Summary-doc{all_rs_files[0][1]['created']}"
            self._create_file_linking_doc(
                content,
                folder["id"],
                summary_name,
                path2Id,
                os.path.join(data_dir, summary_name),
            )
        result["status"] = "OK"
        return result
