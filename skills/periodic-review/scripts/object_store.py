"""Built-in lightweight S3-compatible object store adapter for periodic-review."""

from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import tempfile
from urllib.parse import parse_qs, quote, unquote, urlsplit


def client(config_path: Path):
    import boto3
    from botocore.config import Config

    config = json.loads(Path(config_path).expanduser().read_text(encoding="utf-8"))
    credentials_path = Path(config["credentials_file"]).expanduser()
    credentials = dict(
        line.strip().split("=", 1)
        for line in credentials_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    )
    if credentials_path.stat().st_mode & 0o077:
        raise ValueError("credentials_file must be readable only by its owner (chmod 600)")
    s3 = boto3.client(
        "s3",
        endpoint_url=config["endpoint"],
        region_name=config.get("region", "us-east-1"),
        aws_access_key_id=credentials["RUSTFS_ACCESS_KEY"],
        aws_secret_access_key=credentials["RUSTFS_SECRET_KEY"],
        config=Config(
            s3={"addressing_style": "path"},
            retries={"max_attempts": 3},
            connect_timeout=5,
            read_timeout=60,
        ),
    )
    return s3, config["bucket"]


def key_path(value: str, bucket: str) -> tuple[str, str | None]:
    version = None
    if value.startswith("s3://"):
        uri = urlsplit(value)
        if uri.netloc != bucket:
            raise ValueError(f"URI bucket must be {bucket}")
        value = unquote(uri.path.lstrip("/"))
        version = parse_qs(uri.query).get("versionId", [None])[0]
    if not value or value.startswith("/") or ".." in PurePosixPath(value).parts:
        raise ValueError("key must be a nonempty relative object path without '..'")
    return value, version


def object_uri(bucket: str, key: str, version: str | None = None) -> str:
    uri = f"s3://{bucket}/{quote(key, safe='/')}"
    return uri + (f"?versionId={quote(version, safe='')}" if version else "")


def read(s3, bucket: str, key: str, output, version: str | None = None) -> dict:
    response = s3.get_object(Bucket=bucket, Key=key, **({"VersionId": version} if version else {}))
    size = 0
    try:
        for chunk in response["Body"].iter_chunks(1024 * 1024):
            output.write(chunk)
            size += len(chunk)
        if size != response["ContentLength"]:
            raise IOError(f"incomplete read: {key}")
    finally:
        response["Body"].close()
    return {"key": key, "bytes": size, "version_id": response.get("VersionId")}


def stat(s3, bucket: str, key: str, version: str | None = None) -> dict:
    response = s3.head_object(Bucket=bucket, Key=key, **({"VersionId": version} if version else {}))
    return {"key": key, "bytes": response["ContentLength"], "version_id": response.get("VersionId")}


def put(s3, bucket: str, source: Path, key: str, immutable: bool = False) -> dict:
    source = Path(source)
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"not a regular file: {source}")
    if immutable:
        try:
            existing = s3.get_object(Bucket=bucket, Key=key)
        except Exception as exc:
            response_err = getattr(exc, "response", None)
            code = response_err.get("Error", {}).get("Code") if isinstance(response_err, dict) else None
            if code not in {"NoSuchKey", "404"}:
                raise
        else:
            try:
                with source.open("rb") as local:
                    while True:
                        chunk = local.read(1024 * 1024)
                        remote = existing["Body"].read(len(chunk) or 1)
                        if chunk != remote:
                            raise ValueError(f"immutable object differs: {key}")
                        if not chunk:
                            break
            finally:
                existing["Body"].close()
            version = existing.get("VersionId")
            uri = object_uri(bucket, key, version)
            return {"key": key, "version_id": version, "uri": uri, "unchanged": True}
    with source.open("rb") as stream:
        options = {"IfNoneMatch": "*"} if immutable else {}
        response = s3.put_object(Bucket=bucket, Key=key, Body=stream, **options)
    version = response.get("VersionId")
    uri = object_uri(bucket, key, version)
    return {"key": key, "version_id": version, "bytes": source.stat().st_size, "uri": uri}


def get(s3, bucket: str, key: str, destination: Path, version: str | None = None) -> dict:
    destination = Path(destination)
    options = {"VersionId": version} if version else {}
    response = s3.get_object(Bucket=bucket, Key=key, **options)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=".download-", delete=False) as stream:
            temporary = Path(stream.name)
            for chunk in response["Body"].iter_chunks(1024 * 1024):
                stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        if temporary.stat().st_size != response["ContentLength"]:
            raise IOError(f"incomplete download: {key}")
        temporary.replace(destination)
    finally:
        response["Body"].close()
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {
        "key": key,
        "path": str(destination),
        "bytes": response["ContentLength"],
        "version_id": response.get("VersionId"),
    }
