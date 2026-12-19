"""Stores uploaded photos on Cloudinary, because free server disks are wiped on restart."""

import uuid

import cloudinary
import cloudinary.uploader
from cloudinary.utils import cloudinary_url
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible


@deconstructible
class CloudinaryStorage(Storage):
    def __init__(self):
        # The library reads the account from the CLOUDINARY_URL environment variable.
        cloudinary.config(secure=True)

    def _save(self, name, content):
        public_id = f"nexturn/{uuid.uuid4().hex}"
        result = cloudinary.uploader.upload(
            content, public_id=public_id, resource_type="image", timeout=30
        )
        return f"{result['public_id']}.{result['format']}"

    def _open(self, name, mode="rb"):
        raise NotImplementedError("Photos are served from their URL and never read back.")

    def exists(self, name):
        return False

    def delete(self, name):
        cloudinary.uploader.destroy(name.rsplit(".", 1)[0], timeout=10)

    def url(self, name):
        return cloudinary_url(name, secure=True)[0]
