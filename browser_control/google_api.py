"""Staged, unconnected Google API adapter using the official OAuth endpoints.

The caller must first obtain a user-approved external-browser authorization
transaction via ExternalOAuth.consume. No browser-cookie import, refresh-token
persistence, API route, registered client or live provider access is supplied.
"""
import json
import time
from dataclasses import dataclass, field
import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
ENDPOINTS = {
    "drive_metadata": ("https://www.googleapis.com/auth/drive.metadata.readonly",
        "https://www.googleapis.com/drive/v3/files", {"pageSize":"25","fields":"nextPageToken,files(id,name,mimeType,modifiedTime)"}),
    "calendar_list": ("https://www.googleapis.com/auth/calendar.readonly",
        "https://www.googleapis.com/calendar/v3/users/me/calendarList", {"maxResults":"25","fields":"nextPageToken,items(id,summary,timeZone)"}),
    "gmail_labels": ("https://www.googleapis.com/auth/gmail.readonly",
        "https://gmail.googleapis.com/gmail/v1/users/me/labels", {"fields":"labels(id,name,type)"}),
}

@dataclass(frozen=True)
class AccessGrant:
    token: str = field(repr=False)
    scopes: frozenset
    until: float

class GoogleReadOnly:
    def __init__(self, transport=None):
        self.transport = transport

    async def _json(self, method, url, limit, **kwargs):
        try:
            async with httpx.AsyncClient(transport=self.transport, trust_env=False, follow_redirects=False, timeout=10) as client:
                async with client.stream(method,url,**kwargs) as response:
                    if response.status_code != 200:
                        raise ValueError("Provider request rejected")
                    buf=bytearray()
                    async for chunk in response.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf)>limit:
                            raise ValueError("Provider response exceeded limit")
            value=json.loads(buf)
            if not isinstance(value,dict):
                raise ValueError("Unexpected provider response")
            return value
        except (httpx.HTTPError, UnicodeError, json.JSONDecodeError):
            raise ValueError("Provider response unavailable") from None

    async def exchange(self, client_id, client_secret, code, pending):
        if not all(isinstance(x,str) and x and len(x)<=4096 for x in (client_id,client_secret,code)):
            raise ValueError("Invalid authorization exchange")
        if time.monotonic()>=pending.expires:
            raise ValueError("Authorization expired")
        value=await self._json("POST",TOKEN_URL,65536,data={"grant_type":"authorization_code",
            "client_id":client_id,"client_secret":client_secret,"code":code,
            "redirect_uri":pending.redirect,"code_verifier":pending.verifier})
        token=value.get("access_token")
        ttl=value.get("expires_in")
        scopes=value.get("scope"," ".join(pending.scopes))
        if (not isinstance(token,str) or not 1<=len(token)<=4096 or
            not isinstance(value.get("token_type"),str) or value["token_type"].lower()!="bearer" or
            type(ttl) is not int or not 0<ttl<=86400 or not isinstance(scopes,str)):
            raise ValueError("Invalid provider authorization response")
        granted=frozenset(scopes.split())
        if not granted or not granted<=frozenset(pending.scopes):
            raise ValueError("Unexpected provider scopes")
        return AccessGrant(token,granted,time.monotonic()+ttl)

    async def read(self, grant, operation):
        if operation not in ENDPOINTS:
            raise ValueError("Unapproved API operation")
        scope,url,params=ENDPOINTS[operation]
        if scope not in grant.scopes or time.monotonic()>=grant.until:
            raise PermissionError("Explicit unexpired API scope required")
        return await self._json("GET",url,1048576,headers={"Authorization":"Bearer "+grant.token},params=params)
