"""Local-only Chrome native messaging preview; no network or browser control."""
import json
import struct
import sys
from urllib.parse import urlsplit

MAX=4096

def handle(obj):
    if not isinstance(obj,dict) or set(obj)!={"op","origin"} or obj["op"]!="preview":
        return {"accepted":False,"connected":False}
    try:
        v=obj["origin"]
        if not isinstance(v,str) or len(v)>512:
            raise ValueError
        u=urlsplit(v)
        if u.scheme!="https" or not u.hostname or u.username or u.password or u.path or u.query or u.fragment or u.port not in (None,443):
            raise ValueError
        if v!="https://"+u.hostname:
            raise ValueError
    except (ValueError,TypeError):
        return {"accepted":False,"connected":False}
    return {"accepted":True,"connected":False,"origin":v}

def main():
    inp,out=sys.stdin.buffer,sys.stdout.buffer
    head=inp.read(4)
    if len(head)!=4: return
    size=struct.unpack("=I",head)[0]
    if not 0<size<=MAX: return
    data=inp.read(size)
    if len(data)!=size: return
    try: result=handle(json.loads(data))
    except (ValueError,UnicodeError): result={"accepted":False,"connected":False}
    payload=json.dumps(result,separators=(",",":")).encode()
    out.write(struct.pack("=I",len(payload))+payload)
    out.flush()

if __name__=="__main__":
    main()
