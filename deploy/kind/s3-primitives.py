"""Check the three S3 primitives the journal needs (design D1), against AWS_ENDPOINT_URL."""

import sys
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

bucket = sys.argv[1]
s3 = boto3.client("s3", config=Config(s3={"addressing_style": "path"}))
key = f"primitives/{uuid.uuid4().hex}"
s3.put_object(Bucket=bucket, Key=key, Body=b"1", IfNoneMatch="*")
try:
    s3.put_object(Bucket=bucket, Key=key, Body=b"2", IfNoneMatch="*")
    print("If-None-Match: NOT honoured")
except ClientError as exc:
    code = exc.response["Error"]["Code"]
    print(
        "If-None-Match: refused overwrite"
        if code in ("PreconditionFailed", "412")
        else f"If-None-Match: {code}"
    )
status = s3.get_bucket_versioning(Bucket=bucket).get("Status", "absent")
print(f"versioning: {status}")
for name in ("b", "a", "c"):
    s3.put_object(Bucket=bucket, Key=f"{key}-order/{name}", Body=b"")
keys = [
    o["Key"][-1]
    for o in s3.list_objects_v2(Bucket=bucket, Prefix=f"{key}-order/")["Contents"]
]
print("list order: ok" if keys == ["a", "b", "c"] else f"list order: {keys}")
