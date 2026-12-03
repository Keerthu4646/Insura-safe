"""Azure Blob Storage helper (Azurite locally). Containers per tenant-context.md §5; versioning via v{n} paths."""
from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from azure.storage.blob import BlobSasPermissions, ContentSettings, generate_blob_sas
from azure.storage.blob.aio import BlobServiceClient

from .ids import utcnow

CONTAINERS = ["policies", "quotes", "claims", "reports", "notifications", "generated-documents", "audit-files"]


class BlobStore:
    def __init__(self, connection_string: str = "", account_url: str = "", public_endpoint: str = "") -> None:
        if connection_string:
            self.client = BlobServiceClient.from_connection_string(connection_string)
            parts = dict(p.split("=", 1) for p in connection_string.split(";") if "=" in p)
            self.account_name = parts.get("AccountName", "")
            self.account_key = parts.get("AccountKey", "")
        else:
            from azure.identity.aio import DefaultAzureCredential

            self.client = BlobServiceClient(account_url, credential=DefaultAzureCredential())
            self.account_name = account_url.split("//")[1].split(".")[0]
            self.account_key = ""
        self.public_endpoint = public_endpoint.rstrip("/")

    async def ensure_containers(self, names: list[str] | None = None) -> None:
        for name in names or CONTAINERS:
            try:
                await self.client.create_container(name)
            except Exception as exc:  # ResourceExistsError
                if "ContainerAlreadyExists" not in str(exc) and "already exists" not in str(exc).lower():
                    raise

    async def upload(self, container: str, path: str, data: bytes, content_type: str,
                     metadata: dict[str, str] | None = None) -> dict[str, Any]:
        blob = self.client.get_blob_client(container, path)
        res = await blob.upload_blob(data, overwrite=True, content_settings=ContentSettings(content_type=content_type),
                                     metadata={k: str(v) for k, v in (metadata or {}).items()})
        return {"version_id": res.get("version_id"), "sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}

    async def download(self, container: str, path: str) -> bytes:
        stream = await self.client.get_blob_client(container, path).download_blob()
        return await stream.readall()

    async def sas_url(self, container: str, path: str, ttl_seconds: int = 300, filename: str = "") -> str:
        expiry = utcnow() + timedelta(seconds=ttl_seconds)
        disposition = f'attachment; filename="{filename}"' if filename else None
        if self.account_key:
            sas = generate_blob_sas(self.account_name, container, path, account_key=self.account_key,
                                    permission=BlobSasPermissions(read=True), expiry=expiry, content_disposition=disposition)
        else:  # Azure: user delegation SAS via managed identity
            udk = await self.client.get_user_delegation_key(utcnow() - timedelta(minutes=1), expiry)
            sas = generate_blob_sas(self.account_name, container, path, user_delegation_key=udk,
                                    permission=BlobSasPermissions(read=True), expiry=expiry, content_disposition=disposition)
        base = self.client.get_blob_client(container, path).url
        if self.public_endpoint:
            base = f"{self.public_endpoint}/{container}/{path}"
        return f"{base}?{sas}"

    async def close(self) -> None:
        await self.client.close()
