#!/usr/bin/env python3

import os

import rspace_client

# Reads RSPACE_URL and RSPACE_API_KEY from the environment
client = rspace_client.utils.create_eln_client()
folder_id = client.create_folder("Word Import Folder")["id"]
print(
    "Importing an example word file in 'resources' folder : {}".format(
        "fish_method.doc"
    )
)
with open(os.sep.join(["resources", "fish_method.doc"]), "rb") as f:
    rspaceDoc = client.import_word(f, folder_id)
    print(
        'File "{}" was imported to  folder {} as {} ({})'.format(
            f.name, folder_id, rspaceDoc["name"], rspaceDoc["globalId"]
        )
    )
