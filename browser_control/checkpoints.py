"""Explicit shared research checkpoints: bounded URL lists, never session state."""
import json
import secrets
from urllib.parse import urlsplit,urlunsplit
from .passkeys import db
from .security import validate_target

MAX_CHECKPOINTS=8
MAX_URLS=5

def clean_url(value):
    url=validate_target(value,resolve=False)
    p=urlsplit(url)
    return urlunsplit((p.scheme,p.netloc,p.path,"",""))

def _list(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS research_checkpoints (id TEXT PRIMARY KEY,name TEXT NOT NULL,urls TEXT NOT NULL)")
    return [{"id":i,"name":n,"urls":json.loads(u)} for i,n,u in conn.execute(
        "SELECT id,name,urls FROM research_checkpoints ORDER BY name,id LIMIT ?",(MAX_CHECKPOINTS,))]

def list_saved():
    with db() as conn:
        return _list(conn)

def save(name,urls):
    if not isinstance(name,str) or not 1<=len(name.strip())<=60 or len(name)>60 or any(ord(c)<32 or ord(c)==127 for c in name):
        raise ValueError("Checkpoint name must contain 1–60 printable characters")
    if not isinstance(urls,list) or not 1<=len(urls)<=MAX_URLS or any(not isinstance(u,str) for u in urls):
        raise ValueError("Checkpoint requires 1–5 explicit public page addresses")
    clean=list(dict.fromkeys(clean_url(u) for u in urls))
    with db() as conn:
        existing=_list(conn)
        if len(existing)>=MAX_CHECKPOINTS:
            raise ValueError("Checkpoint limit reached; remove one first")
        conn.execute("INSERT INTO research_checkpoints VALUES(?,?,?)",
                     (secrets.token_hex(16),name.strip(),json.dumps(clean)))
        return _list(conn)

def remove(ident):
    if not isinstance(ident,str) or len(ident)!=32 or any(c not in "0123456789abcdef" for c in ident):
        raise ValueError("Invalid checkpoint identifier")
    with db() as conn:
        _list(conn)
        conn.execute("DELETE FROM research_checkpoints WHERE id=?",(ident,))
        return _list(conn)
