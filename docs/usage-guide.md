# Usage Guide

This is the full worked-example reference for `rspace-client`. For install steps, a quick-start snippet, and a one-page feature overview, see the [README](../README.md).

All examples assume you've set `RSPACE_URL` and `RSPACE_API_KEY` as environment variables:

```bash
bash> export RSPACE_URL=https://myrspace.com
bash> export RSPACE_API_KEY=abcdefgh...
```

- [Using RSpace as a filesystem (fsspec)](#using-rspace-as-a-filesystem-fsspec)
- [A basic query to list documents](#a-basic-query-to-list-documents)
- [Iterating over pages of results](#iterating-over-pages-of-results)
- [Searching](#searching)
- [Retrieving document content](#retrieving-document-content)
- [Getting attached files](#getting-attached-files)
- [Creating / editing a document](#creating--editing-a-new-document)
- [Uploading a file to gallery](#uploading-a-file-to-gallery)
- [Linking to files and other RSpace documents](#linking-to-files-and-other-rspace-documents)
- [Activity](#activity)
- [Creating a Folder / Notebook](#creating-a-folder--notebook)
- [Getting Information About a Folder / Notebook](#getting-information-about-a-folder--notebook)
- [Forms](#forms)
- [Export](#export)

## Using RSpace as a filesystem (fsspec)

`rspace_client.fs` presents RSpace as an [fsspec](https://filesystem-spec.readthedocs.io)
filesystem, the same interface pandas, pyarrow, dask, zarr, `universal_pathlib` and Galaxy
use for remote storage. One mount holds three branches:

```
gallery/      Gallery folders and files
inventory/    benches and the sections Containers, Samples, Templates; every record is a
              folder holding its child records and its attachments
workspace/    ELN folders, notebooks and documents; a document is a folder of its text
              fields, a field is a folder of the files linked into it
```

A directory is anything that contains files; a file is a downloadable blob. Paths are the
records' own names, without a leading slash (`gallery/Images/microscope.png`). Every entry
returned by `ls()` or `info()` is a dict with `name`, `type`, `size`, `mtime`, `created`,
`globalId` and `rspace` (the raw RSpace record).

```python
from rspace_client.fs import RSpaceFilesystem, print_tree

fs = RSpaceFilesystem(os.getenv("RSPACE_URL"), os.getenv("RSPACE_API_KEY"))

fs.ls("", detail=False)                      # ['gallery', 'inventory', 'workspace']
fs.ls("gallery/Images", detail=False)        # ['gallery/Images/microscope.png', ...]
fs.info("gallery/Images/microscope.png")     # {'name': ..., 'type': 'file', 'size': 1096, 'globalId': 'GL100', ...}
data = fs.cat_file("gallery/Images/microscope.png")
fs.get_file("inventory/Containers/Freezer -80/manual.pdf", "manual.pdf")
print_tree(fs, "workspace/Project Alpha", max_depth=3)
```

With `RSPACE_API_KEY` in the environment the filesystem also opens from a URL. The URL
carries the host and options only, never the key:

```python
import fsspec
from upath import UPath

fs = fsspec.filesystem("rspace", server="https://my.rspace.host")
with fsspec.open("rspace://my.rspace.host/gallery/Documents/data.csv") as f:
    ...
for entry in UPath("rspace://my.rspace.host/inventory/Samples").iterdir():
    print(entry.name)
```

Plain http is accepted for loopback hosts only (`rspace://localhost:8080/...?scheme=http`).

### Writing

Everything is read-only by default. `writable=True` allows uploads and folder creation,
`allow_delete=True` allows removals; the two are separate on purpose.

```python
fs = RSpaceFilesystem(url, api_key, writable=True, allow_delete=True)

with fs.open("gallery/Documents/notes.txt", "wb") as f:   # uploads when closed
    f.write(b"...")
fs.put_file("results.csv", "workspace/Project Alpha/Alpha protocol/Results/results.csv")
fs.mkdir("gallery/Images/2026-10 run")
fs.rm_file("inventory/Samples/Plasmid pUC19/old_gel.png")   # deletes the attachment
fs.rm_file("workspace/Project Alpha/Alpha protocol/Results/old.csv")  # unlinks; the Gallery file stays
```

What a write means depends on the branch: a file put into a Gallery folder is a Gallery
upload; into an Inventory record it is uploaded to the Gallery and attached to the record;
into a document field it is uploaded to the Gallery and linked into that field. A copy from
any Gallery-backed file into Inventory or a document field (`fs.cp_file`) links the existing
file instead of moving bytes. Transactions defer uploads until the block ends:

```python
with fs.transaction:
    with fs.open("gallery/Documents/a.txt", "wb") as f: f.write(b"a")
    with fs.open("gallery/Documents/b.txt", "wb") as f: f.write(b"b")
# both uploaded here; neither if the block raised
```

A signed ELN document is locked and its fields are listed with a `(signed)` suffix. An
Inventory attachment field holds one file and refuses an upload while occupied. A bench or
sample template takes no attachments, and the Gallery API cannot delete Gallery files; each
refusal says so before anything is sent.

Folders are not created on the way: a file can only be written into a folder that already
exists, and `fs.makedirs` and `fs.mkdir(..., create_parents=True)` create only the last
segment of the path, unlike `os.makedirs`. Writing `gallery/Documents/run-42/data.csv` when
`run-42` does not exist raises `FileNotFoundError` for `Documents/run-42`; create each level
with `fs.mkdir` first. (Only Gallery and Workspace folders can be created at all; files in the
Workspace go into a document's text field, and Inventory records are not made from paths.)

#### Names, duplicates and global IDs

Where two records in a folder share a name, the second and later ones are listed with their
global ID before the extension (`data [GL112].csv`), and a name that would itself read as an
address gets its real ID the same way. A segment carrying a global ID always resolves to that
record, whatever the style, and survives a rename. For a file the folder above it must really
hold it: `Results/GL112` is refused with `FileNotFoundError` when GL112 is not linked into
`Results`, rather than reaching a file that lives somewhere else. `path_style="labelled"` lists every
segment as `Name [GID]`; `path_style="id"` lists bare global IDs.

#### Gallery sections

The Gallery is split into media-type sections (Images, Documents, Chemistry, ...) and a file
can only go into a folder of the matching section. A mismatch raises
`GallerySectionMismatch`, which names the folder's section; `on_mismatch="reroute"` (on the
filesystem or per `upload_fileobj` call) lets RSpace file it in the right section instead
and the returned `Placement` says where it landed.

```python
placement = fs.upload_fileobj("gallery/Images/report.pdf", file_obj, on_mismatch="reroute")
placement.rerouted, placement.section, placement.path, placement.file_global_id
```

#### Galaxy

Galaxy's file sources are built on fsspec. `tools/galaxy/rspace_fsspec_source.py` is the
reference plugin for `RSpaceFilesystem`; the shipped Galaxy plugin still uses the
deprecated classes below. Because folders are not created on the way (see
[Writing](#writing)), a Galaxy export into a folder typed into the export form's "enter
directory name" box fails with "not found" unless that folder already exists in RSpace;
choose an existing folder, or create it first.

### Deprecated: the PyFilesystem classes

`rspace_client.eln.fs.GalleryFilesystem` and
`rspace_client.inv.attachment_fs.InventoryAttachmentFilesystem` implement the unmaintained
[PyFilesystem2](https://github.com/PyFilesystem/pyfilesystem2) API with global IDs as path
segments (`/GF123`, `/IF123`). They are kept unchanged for the Galaxy plugin that imports
them, emit a `DeprecationWarning`, and will be removed in rspace-client 3.0 together with
the `fs` dependency. New code should use `rspace_client.fs`.

## A basic query to list documents

First of all we'll get our URL and key from a command-line parameters.

```python
parser = argparse.ArgumentParser()
parser.add_argument("server", help="RSpace server URL (for example, https://community.researchspace.com)", type=str)
parser.add_argument("apiKey", help="RSpace API key can be found on 'My Profile'", type=str)
args = parser.parse_args()

client = rspace_client.ELNClient(args.server, args.apiKey)
documents = client.get_documents()
```

In the above example, the 'documents' variable is a dictionary that can easily be accessed for data:

```python
print(document['name'], document['id'], document['lastModified'])
```

To run the example scripts in the examples folder, set `RSPACE_URL` and `RSPACE_API_KEY` as above, cd to that folder, then run

```bash
python3 ExampleScript.py
```

replacing ExampleScript.py with the name of the script you want to run. The scripts get a client from `rspace_client.utils.create_eln_client()` or `create_inventory_client()`, which read those two environment variables. You can also pass them as arguments: `create_eln_client(server, api_key)`.


### Iterating over pages of results

The JSON response also contains a `_links` field that uses HATEOAS conventions to provide links to related content. For document listings and searches, links to `previous`, `next`, `first` and `last` pages are provided when needed.

Using this approach we can iterate through pages of results, getting summary information for each document.

```python
while client.link_exists(response, 'next'):
    print('Retrieving next page...')
    response = client.get_link_contents(response, 'next')
```

A complete example of this is `examples/paging_through_results.py`.

## Searching

RSpace API provides  two sorts of search - a basic search that searches all searchable fields, and an advanced search where more fine-grained queries can be made and combined with boolean operators.

A simple search can be run by calling get_documents with a query parameter:

```python
  response = client.get_documents(query='query_text')

```

Here are some examples of advanced search constructs:

```python   
    // search by tag:
    search = json.dumps([terms:[[query:"ATag", queryType:"tag"]]])
    
    // by name
    search = json.dumps([terms:[[query:"AName", queryType:"name"]]])
    
    // for items created on a given date using IS0-8601 or yyyy-MM-dd format
    search = json.dumps([terms:[[query:"2016-07-23", queryType:"created"]]])
    
    // for items modified between 2  dates using IS0-8601 or yyyy-MM-dd format
    search = json.dumps([terms:[[query:"2016-07-23;2016-08-23 ", queryType:"lastModified"]]])
    
    // for items last modified on either of 2  dates:
    search = json.dumps([operator:"or",terms:[[query:"2015-07-06", queryType:"lastModified"],
                                    [query:"2015-07-07", queryType:"lastModified"] ])

    // search for documents created from a given form:
    search = json.dumps([terms:[[query:"Basic Document", queryType:"form"]]])
    
    // search for documents created from a given form and a specific tag:
    search = json.dumps([operator:"and", terms:[[query:"Basic Document", queryType:"form"], [query:"ATag", queryType:"tag"]]])        
```

or by using AdvancedQueryBuilder

```python
# Creation date (documents created between 2017-01-01 and 2017-12-01
advanced_query = rspace_client.AdvancedQueryBuilder().\
    add_term('2017-01-01;2017-12-01', rspace_client.AdvancedQueryBuilder.QueryType.CREATED).\
    get_advanced_query()
```

To submit these queries pass them as a parameter to `get_get_documents_advanced_query`:

```python
    response = client.get_documents_advanced_query(advanced_query)
    for document in response['documents']:
        print(document['name'], document['id'], document['lastModified'])

```

## Retrieving document content

Content can be retrieved from the endpoint `/documents/{id}` where {id} is a documentID.

Here is an example retrieving a document in CSV format taken from `forms.py` script:

```python
advanced_query = rspace_client.AdvancedQueryBuilder(operator='and').\
    add_term(form_id, rspace_client.AdvancedQueryBuilder.QueryType.FORM).\
    get_advanced_query()

response = client.get_documents_advanced_query(advanced_query)

print('Found answers:')
for document in response['documents']:
    print('Answer name:', document['name'])
    document_response = client.get_document_csv(document['id'])
    print(document_response)

```

## Getting attached files

Here's an example where we download file attachments associated with some documents. The code is in `download_attachments.py`.

```python
try:
    response = client.get_document(doc_id=document_id)
    for field in response['fields']:
        for file in field['files']:
            download_metadata_link = client.get_link_contents(file, 'self')
            filename = '/tmp/' + download_metadata_link['name']
            print('Downloading to file', filename)
            client.download_link_to_file(client.get_link(download_metadata_link, 'enclosure'), filename)
except ValueError:
    print('Document with id %s not found' % str(document_id))
```

## Creating / editing a new document

A document can be created by sending a POST request to `/documents`. Document name, form from which the document is created, tags and field values can be specified. The example code is in `create_document.py`.

```python
# Creating a new Basic document in Api Inbox folder
new_document = client.create_document(name='Python API Example Basic Document', tags=['Python', 'API', 'example'],
                                      fields=[{'content': 'Some example text'}])
```

You can also supply the `parentFolderId` of the workspace folder you want the document created in:


```python
# Creating a new Basic document in specified folder:
new_document = client.create_document(name='Python API Example Basic Document', tags=['Python', 'API', 'example'],
                                      fields=[{'content': 'Some example text'}], parent_folder_id=21);
```

It is possible to edit a document by sending a PUT request to `/documents/{id}`, where {id} is a documentID. Document name, tags and field values can be edited.

```python
# Editing the document to link to the uploaded file
client.update_document(document['id'], fields=[{'content': 'Edited example text.'}])
```

## Uploading a file to gallery

Any file that can be uploaded by using the UI can be uploaded by sending a POST request to `/files`. Also, it is possible to link to the file from any document as shown in `create_document.py` example.

```python
# Uploading a file to the gallery
with open('resources/2017-05-10_1670091041_CNVts.csv', 'rb') as f:
    new_file = client.upload_file(f, caption='some caption')
```


## Linking to files and other RSpace documents

There is a convenient syntax to link to either files or other RSpace documents.

To include links to files in your document content, you can use the syntax <fileId=12345> where '12345' is the ID of a file uploaded through the
`files/` endpoint.


```python
# Editing a document to link to an uploaded file
client.update_document(new_document['id'], fields=[{
    'content': 'Some example text. Link to the uploaded file: <fileId={}>'.format(new_file['id'])
}])
```

To include links to RSpace documents, folders or notebooks in your document content, you can use the syntax <docId=12345> where '12345' is the ID of an RSpace document,folder or notebook. E.g.


```python
# Editing a document to link to another RSpace document
client.update_document(new_document['id'], fields=[{
    'content': 'Some example text. Link to another document: <docId={}>'.format(anotherDocument['id'])
}])
```

## Activity

Access to the information that is available from the RSpace audit trail. This provides logged information on 'who did what, when'.

For example, to get all activity for a particular document:

```python
response = client.get_activity(global_id=document_id)

print('Activities for document {}:'.format(document_id))
for activity in response['activities']:
    print(activity)
```

To get all activity related to documents being created or modified last week:

```python
date_from = date.today() - timedelta(days=7)
response = client.get_activity(date_from=date_from, domains=['RECORD'], actions=['CREATE', 'WRITE'])

print('All activity related to documents being created or modified from {} to now:'.format(date_from.isoformat()))
for activity in response['activities']:
    print(activity)
```

## Creating a Folder / Notebook

A folder can be created by sending a POST request to `/folders`. All arguments are optional. Name, parent folder id and whether to create a notebook can be specified. For example, to create a folder named 'Testing Folder', `create_folder` method can be used:

```python
# Creating a folder named 'Testing Folder'
new_folder = client.create_folder('Testing Folder')
```

Notebooks can be created by setting `notebook=True`. To create a new notebook inside the previously created folder:

```python
# Creating a notebook named 'Testing Notebook' inside the previously created folder:
new_notebook = client.create_folder('Testing Notebook', parent_folder_id=new_folder['globalId'], notebook=True)
```

There are some restrictions on where you can create folders and notebooks, which are required to maintain consistent behaviour with the web application.

* You can't create folders or notebooks inside notebooks
* You can't create notebooks inside the Shared Folder; create them in a User folder first, then share. (Sharing is not yet supported in the API, but you can do this in the web application).

> **Note:** this is one of several places the Python client currently trails the full REST API — see [Compatibility & limitations](../README.md#compatibility--limitations) in the README for the general caveat.

## Getting Information About a Folder / Notebook

Folder or notebook information can be retrieved by sending a GET request to `/folders/{folderId}` where folder id is a numerical ID of a folder or a notebook. Python client accepts both numerical IDs and global IDs. Method `get_folder` can be used to get information about a folder:

```python
# Get information about a folder
folder_info = client.get_folder('FL123')  # or client.get_folder(123)
print(folder_info['globalId'], folder_info['name'])
```

## Forms

Published forms can be listed by sending a GET request to `/forms`. The results might be paginated if there are too many forms (see `create_form.py` example for a more in depth usage example).

```python
# Listing all published forms
response = client.get_forms()
for form in response['forms']:
    print(form['globalId'], form['name'])
```

A new form can be created by sending a POST request to `/forms`. Name, tags (optionally) and fields can be specified. Currently, supported types of form fields are: 'String', 'Text', 'Number', 'Radio', 'Date'. More information about the available parameters can be found in [API documentation](https://community.researchspace.com/public/apiDocs) or by looking at `create_form.py` source code.

```python
# Creating a new form
fields = [
    {
      "name": "A String Field",
      "type": "String",
      "defaultValue": "An optional default value"
    }
]
client.create_form('Test Form', tags=['testing', 'example'], fields=fields)
```

Form information can be retrieved by sending a GET request to `/forms/{formId}` where formId is a numerical ID of a form. Python client accepts both numerical IDs and global IDs.
```python
# Getting information about a form
response = client.get_form('FM3')  # or client.get_form(3)
print('Retrieved information about a form:', response['globalId'], response['name'])
print('Fields:')
for field in response['fields']:
    print(field['type'], field['name'])
```

A newly created form is not available to create documents from until it has been published. Sending a POST request to `/forms/{formId}/publish` publishes a form.
```python
# Publishing form FM123
client.publish_form('FM123')  # or client.publish_form(123)

# Unpublish the form
client.unpublish_form('FM123')  # or client.unpublish_form(123)
```

It is possible to share a form with your groups. Once it is shared the `accessControl.groupPermissionType` property is `READ`.
```python
# Sharing form FM123
client.share_form('FM123')

# Unsharing the form
client.unshare_form('FM123')
```

## Export

You can programmatically export your work in HTML or XML format. This might be useful if you want to make scheduled backups, for example. If you're an admin or PI you can export a particular user's work if you have permission.

You can also export specific documents, notebooks or folders. _Note_ this requires RSpace 1.69.19 or later.

Because export can be quite time-consuming, this is an asynchronous operation. On initial export you will receive a link to a job that you can query for progress updates. When the export has completed there will be a link to access the exported file - which may be very large.

This Python API client provides an easy to use method that handles starting an export, polling the job's status and downloading the exported archive once it's ready. For example, to export current user's work in XML format:

```python
export_archive_file_path = client.download_export('xml', 'user', file_path='/tmp')
```

or to export a group's work in HTML by id, passing an appendable file to record progress (requires >= 2.5):

```python
group_id=12345
export_archive_file_path = client.download_export('html', 'group', uid=group_id, file_path='/tmp', progress_log="a-writeable-file.log")
```

There are ```start_export(self, format, scope, id=None)``` and ```get_job_status(self, job_id)``` functions to start the export and check its status as well. When a job is complete, the response contains a download link that can be accessed directly, without making an API call:

```
{
 'id': 1595,
 'status': 'COMPLETED',
 'result': {'expiryDate': '2022-03-12T18:27:52.261Z',
  'size': 304694398,
  'checksum': '20038299',
  'algorithm': 'CRC32'},
 'percentComplete': 100.0,
 '_links': [{'link': 'https://community.researchspace.com/api/v1/export/RSpace-2022-06-11-18-28-html-123456.zip',
   'rel': 'enclosure'}]
}
```
