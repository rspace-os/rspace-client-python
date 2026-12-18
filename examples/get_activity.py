#!/usr/bin/env python3

import sys
from datetime import date, timedelta

import rspace_client

# Reads RSPACE_URL and RSPACE_API_KEY from the environment
client = rspace_client.utils.create_eln_client()

# Get all activity related to documents being created or modified last week
date_from = date.today() - timedelta(days=7)
response = client.get_activity(
    date_from=date_from, domains=["RECORD"], actions=["CREATE", "WRITE"]
)

print(
    f"All activity related to documents being created or modified from {date_from.isoformat()} to now:"
)
for activity in response["activities"]:
    print(activity)

# Get all activity for a document
print("Document ID to get all activity for (for example, SD123456)?")
document_id = sys.stdin.readline().strip()
response = client.get_activity(global_id=document_id)

print(f"Activities for document {document_id}:")
for activity in response["activities"]:
    print(activity)
