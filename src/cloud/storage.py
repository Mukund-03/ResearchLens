"""Private Storage requests; callers check scopes before privileged operations."""
from __future__ import annotations
import io
from urllib.parse import quote
import httpx
from fastapi import HTTPException
from PIL import Image
from src.cloud.settings import Settings
from src.provider_policy import BudgetTransport, ProviderError, operation_budget, transport_timeout


def normalize_avatar(content: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.format not in ('PNG', 'JPEG', 'WEBP') or image.width * image.height > 16_000_000:
                raise ValueError('Invalid image')
            image.load()
            image = image.convert('RGB')
            image.thumbnail((512, 512))
            output = io.BytesIO()
            image.save(output, format='PNG')
            return output.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, 'Use a valid PNG, JPEG or WebP picture (maximum 16 megapixels)') from exc


class Storage:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def request(self, method: str, path: str, token: str | None = None, **kwargs) -> httpx.Response:
        key = self.settings.publishable_key if token else self.settings.secret_key
        if not key:
            raise HTTPException(503, 'Storage service configuration is incomplete')
        headers = {'apikey': key, **kwargs.pop('headers', {})}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        elif key.startswith('eyJ'):
            headers['Authorization'] = 'Bearer ' + key
        try:
            with operation_budget(30), httpx.Client(timeout=transport_timeout(20), follow_redirects=False,
                    transport=BudgetTransport(response_limit=self.settings.max_pdf_bytes),
                    headers={'Accept-Encoding':'identity'},trust_env=False) as client:
                result = client.request(method, self.settings.supabase_url + '/storage/v1/' + path, headers=headers, **kwargs)
            if result.status_code == 404:
                raise HTTPException(404, 'Storage object unavailable')
            if result.is_error:
                raise HTTPException(503, 'Storage operation failed')
            return result
        except (httpx.HTTPError,ProviderError):
            raise HTTPException(503, 'Storage service unavailable') from None

    def put(self, bucket: str, key: str, content: bytes, mime: str) -> None:
        self.request('POST', 'object/' + bucket + '/' + quote(key, safe='/'), content=content,
                     headers={'Content-Type': mime, 'x-upsert': 'true'})

    def get(self, bucket: str, key: str, token: str | None = None) -> bytes:
        content=self.request('GET', 'object/authenticated/' + bucket + '/' + quote(key, safe='/'), token).content
        maximum={'research-pdfs':self.settings.max_pdf_bytes,'research-assets':self.settings.max_asset_bytes,'profile-avatars':2_000_000}.get(bucket,0)
        if not maximum or len(content)>maximum:raise HTTPException(503,'Storage object exceeds application limit')
        return content

    def remove(self, bucket: str, keys: list[str]) -> None:
        if keys:
            self.request('DELETE', 'object/' + bucket, json={'prefixes': keys})

    def list_objects(self, bucket: str, prefix: str) -> list[str]:
        result: list[str] = []
        offset = 0
        while True:
            rows = self.request('POST', 'object/list/' + bucket,
                json={'prefix': prefix, 'limit': 100, 'offset': offset, 'sortBy': {'column': 'name', 'order': 'asc'}}).json()
            for row in rows:
                key = prefix.rstrip('/') + '/' + row['name'] if prefix else row['name']
                if row.get('id'):
                    result.append(key)
                else:
                    result.extend(self.list_objects(bucket, key))
            if len(rows) < 100:
                break
            offset += len(rows)
        return result

    def delete_prefix(self, bucket: str, prefix: str) -> None:
        keys = self.list_objects(bucket, prefix)
        for start in range(0, len(keys), 100):
            self.remove(bucket, keys[start:start+100])
