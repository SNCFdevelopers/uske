"""An in-memory S3 client: only the calls uske.journal makes."""

from __future__ import annotations

import io

from botocore.exceptions import ClientError, EndpointConnectionError


class _Paginator:
    def __init__(self, store: dict[str, bytes]):
        self.store = store

    def paginate(self, Bucket, Prefix, Delimiter=None):
        keys = sorted(k for k in self.store if k.startswith(Prefix))
        if Delimiter:
            contents, prefixes = [], []
            for k in keys:
                rest = k[len(Prefix) :]
                if Delimiter in rest:
                    p = Prefix + rest.split(Delimiter, 1)[0] + Delimiter
                    if p not in prefixes:
                        prefixes.append(p)
                else:
                    contents.append(k)
        else:
            contents, prefixes = keys, []
        items = [("Contents", {"Key": k}) for k in contents] + [
            ("CommonPrefixes", {"Prefix": p}) for p in prefixes
        ]
        for i in range(0, max(len(items), 1), 2):
            page: dict = {}
            for kind, item in items[i : i + 2]:
                page.setdefault(kind, []).append(item)
            yield page


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.fail_puts = False
        self.versioning = "Enabled"

    def put_object(self, Bucket, Key, Body, IfNoneMatch=None):
        if self.fail_puts:
            raise EndpointConnectionError(endpoint_url="fake")
        if IfNoneMatch == "*" and Key in self.objects:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {}

    def get_bucket_versioning(self, Bucket):
        return {"Status": self.versioning}

    def get_paginator(self, name):
        assert name == "list_objects_v2"
        return _Paginator(self.objects)
