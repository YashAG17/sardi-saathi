"""Proof photos and videos for a report, kept in a private S3 bucket.

Flow: the signed-in reporter asks for an upload ticket (a presigned POST that only accepts the
declared file type and size, valid for 5 minutes), the browser uploads straight to S3, and the
report carries the S3 keys. Coordinators get 10-minute links to look at them before approving.
"""
import os
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from .core import ApiError

TYPES = {
    "image/jpeg": ("jpg", 8), "image/png": ("png", 8), "image/webp": ("webp", 8),
    "video/mp4": ("mp4", 25), "video/webm": ("webm", 25), "video/quicktime": ("mov", 25),
}
MAX_FILES = 3
AVATAR_TYPES = ("image/jpeg", "image/png", "image/webp")
AVATAR_MB = 3
_s3 = None


def s3():
    global _s3
    if _s3 is None:
        # Regional endpoint + SigV4: a brand-new bucket outside us-east-1 would otherwise answer the
        # browser's upload with a redirect, which browsers refuse to follow for CORS requests.
        region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
        _s3 = boto3.client("s3", region_name=region, endpoint_url="https://s3.%s.amazonaws.com" % region,
                           config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def bucket():
    return os.environ["PROOF_BUCKET"]


def local():
    """Laptop demo: the dev server stands in for S3 (the browser cannot reach a mocked bucket)."""
    return os.environ.get("LOCAL_UPLOADS") == "1"


def upload_ticket(user_id, content_type, size, kind="proof"):
    """kind "proof": report evidence (private). kind "avatar": a volunteer's own face for the Santa banner."""
    if kind == "avatar":
        if content_type not in AVATAR_TYPES:
            raise ApiError(400, "Please use a photo (JPG, PNG or WebP)")
    elif content_type not in TYPES:
        raise ApiError(400, "Please attach a photo (JPG, PNG, WebP) or a video (MP4, WebM, MOV)")
    ext, max_mb = TYPES[content_type]
    if kind == "avatar":
        max_mb = AVATAR_MB
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise ApiError(400, "File size missing")
    if size <= 0 or size > max_mb * 1024 * 1024:
        raise ApiError(400, "That photo is too big (up to 3 MB)." if kind == "avatar"
                       else "That file is too big. Photos up to 8 MB, videos up to 25 MB.")
    key = "%s/%s/%s.%s" % ("avatars" if kind == "avatar" else "proofs", user_id, uuid.uuid4(), ext)
    if local():
        return {"key": key, "url": "/api/dev/upload", "fields": {"key": key, "Content-Type": content_type}}
    post = s3().generate_presigned_post(
        Bucket=bucket(), Key=key, Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, max_mb * 1024 * 1024]],
        ExpiresIn=300)
    return {"key": key, "url": post["url"], "fields": post["fields"]}


def attach(user_id, keys):
    """Check the keys belong to this user and really were uploaded. Returns [{key, type}]."""
    if not isinstance(keys, list) or not keys:
        raise ApiError(400, "Please add at least one photo or short video as proof")
    if len(keys) > MAX_FILES:
        raise ApiError(400, "Up to %d proof files please" % MAX_FILES)
    out = []
    for key in keys:
        if not isinstance(key, str) or not key.startswith("proofs/%s/" % user_id) or ".." in key:
            raise ApiError(400, "That proof file does not belong to you")
        try:
            head = s3().head_object(Bucket=bucket(), Key=key)
        except ClientError:
            raise ApiError(400, "A proof file did not finish uploading. Please add it again.")
        ctype = head.get("ContentType", "")
        if ctype not in TYPES:
            raise ApiError(400, "Proof must be a photo or a video")
        out.append({"key": key, "type": ctype})
    return out


def check_avatar(user_id, key):
    """The volunteer's own photo really was uploaded by them."""
    if not isinstance(key, str) or not key.startswith("avatars/%s/" % user_id) or ".." in key:
        raise ApiError(400, "That photo does not belong to you")
    try:
        head = s3().head_object(Bucket=bucket(), Key=key)
    except ClientError:
        raise ApiError(400, "The photo did not finish uploading. Please try again.")
    if head.get("ContentType", "") not in AVATAR_TYPES:
        raise ApiError(400, "That is not a photo")
    return key


def avatar_link(key, ttl=3600):
    """Link to a volunteer photo that they chose to show on the home page."""
    if not key or not str(key).startswith("avatars/"):
        return ""
    if local():
        return "/api/dev/proof?key=" + key
    return s3().generate_presigned_url("get_object", Params={"Bucket": bucket(), "Key": key}, ExpiresIn=ttl)


def view_links(proofs):
    links = []
    for p in proofs or []:
        if local():
            url = "/api/dev/proof?key=" + p["key"]
        else:
            url = s3().generate_presigned_url("get_object", Params={"Bucket": bucket(), "Key": p["key"]},
                                              ExpiresIn=600)
        links.append({"type": p["type"], "url": url, "kind": p["type"].split("/")[0]})
    return links
