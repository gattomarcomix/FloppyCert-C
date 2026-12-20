#!/usr/bin/env python3
"""FloppyCert v2: bounded authenticated streaming packages; private runner trust is out of scope."""
import argparse, hashlib, hmac, io, json, os, re, stat, struct, tarfile, tempfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

MAGIC=b'FLCERT02'
HEAD=struct.Struct('>8s12sQ')
AAD=b'FloppyCert-source-package-v2\0'
CHUNK=1024*1024
MAX_FILES=30000
MAX_FILE=192*1024*1024
MAX_TOTAL=512*1024*1024
MAX_PACKAGE=768*1024*1024

def valid_name(n):
    if (not n or not isinstance(n,str) or len(n.encode())>4096 or n.startswith('/')
        or '\\' in n or any(ord(x)<32 for x in n)
        or any(p in ('','.','..') for p in n.split('/')) or len(n.split('/'))>32):
        raise ValueError('unsafe path')
    return n

def digest(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        while b:=f.read(CHUNK): h.update(b)
    return h.hexdigest()

def files_from(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir(): raise ValueError('unsafe root')
    found=[]; total=0
    for directory,dirs,names in os.walk(root,followlinks=False):
        dirs[:]=sorted(x for x in dirs if x not in {'.git','__pycache__','.venv','node_modules'})
        if any((Path(directory)/x).is_symlink() for x in dirs): raise ValueError('symlink directory')
        for n in sorted(names):
            p=Path(directory)/n; rel=valid_name(p.relative_to(root).as_posix()); st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1: raise ValueError('nonregular source')
            if st.st_size>MAX_FILE: raise ValueError('oversize file')
            total+=st.st_size
            if total>MAX_TOTAL or len(found)>=MAX_FILES: raise ValueError('source bounds')
            found.append((rel,p,st.st_size))
    if not found: raise ValueError('empty source')
    return sorted(found)

def pack(root,output,key,source_sha):
    if len(key)!=32 or not re.fullmatch('[0-9a-f]{40}',source_sha): raise ValueError('invalid key/pin')
    output=Path(output)
    if output.exists(): raise ValueError('output exists')
    with tempfile.TemporaryDirectory(prefix='floppycert-pack-') as tmp:
        plain=Path(tmp)/'source.tar'; hashes={}
        with tarfile.open(plain,'w') as tar:
            for rel,p,size in files_from(root):
                fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
                try:
                    st=os.fstat(fd)
                    if not stat.S_ISREG(st.st_mode) or st.st_size!=size or st.st_nlink!=1:
                        raise ValueError('source changed')
                    class HashingReader:
                        def __init__(self, stream, expected):
                            self.stream=stream
                            self.remaining=expected
                            self.hash=hashlib.sha256()
                        def read(self, n=-1):
                            if self.remaining==0: return b''
                            n=min(self.remaining, CHUNK if n is None or n<0 else n, CHUNK)
                            data=self.stream.read(n)
                            if not data: raise ValueError('source changed during read')
                            self.remaining-=len(data)
                            self.hash.update(data)
                            return data
                    with os.fdopen(os.dup(fd),'rb') as src:
                        reader=HashingReader(src,size)
                        info=tarfile.TarInfo('src/'+rel); info.size=size; info.mode=0o600
                        tar.addfile(info,reader)
                        if reader.remaining or src.read(1): raise ValueError('source changed')
                        hashes[rel]=reader.hash.hexdigest()
                finally: os.close(fd)
            manifest={'schema':'floppycert-source-v2','source_sha':source_sha,'files':hashes}
            data=(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n').encode()
            info=tarfile.TarInfo('manifest.json'); info.size=len(data); info.mode=0o600
            tar.addfile(info,io.BytesIO(data))
        length=plain.stat().st_size
        if length>MAX_PACKAGE: raise ValueError('package too large')
        nonce=os.urandom(12); header=HEAD.pack(MAGIC,nonce,length)
        enc=Cipher(algorithms.AES(key),modes.GCM(nonce)).encryptor()
        enc.authenticate_additional_data(AAD+header)
        fd=os.open(output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        try:
            with os.fdopen(fd,'wb') as out,open(plain,'rb') as src:
                out.write(header)
                while b:=src.read(CHUNK): out.write(enc.update(b))
                out.write(enc.finalize()); out.write(enc.tag)
        except BaseException:
            output.unlink(missing_ok=True); raise
    return {'source_sha':source_sha,'files':len(hashes),'ciphertext_sha256':digest(output)}

def unpack(package,destination,key,source_sha,package_sha256):
    if len(key)!=32 or not re.fullmatch('[0-9a-f]{40}',source_sha): raise ValueError('invalid key/pin')
    if not re.fullmatch('[0-9a-f]{64}',package_sha256): raise ValueError('invalid digest')
    package=Path(package); size=package.stat().st_size
    if size<HEAD.size+16 or size>MAX_PACKAGE+HEAD.size+16: raise ValueError('invalid size')
    if not hmac.compare_digest(digest(package),package_sha256): raise ValueError('ciphertext digest mismatch')
    with open(package,'rb') as src:
        header=src.read(HEAD.size); magic,nonce,length=HEAD.unpack(header)
        if magic!=MAGIC or length>MAX_PACKAGE or size!=HEAD.size+length+16: raise ValueError('invalid header')
        src.seek(HEAD.size+length); tag=src.read(16)
    destination=Path(destination)
    if destination.exists(): raise ValueError('destination exists')
    with tempfile.TemporaryDirectory(prefix='floppycert-decrypt-') as tmp:
        plain=Path(tmp)/'source.tar'
        dec=Cipher(algorithms.AES(key),modes.GCM(nonce,tag)).decryptor()
        dec.authenticate_additional_data(AAD+header)
        with open(package,'rb') as src,open(plain,'wb') as out:
            src.seek(HEAD.size); remaining=length
            while remaining:
                b=src.read(min(CHUNK,remaining))
                if not b: raise ValueError('truncated ciphertext')
                out.write(dec.update(b)); remaining-=len(b)
            dec.finalize() # authenticate before extracting
        entries={}; total=0; manifest=None
        with tarfile.open(plain,'r:') as tar:
            for member in tar:
                if not member.isfile() or member.size>MAX_FILE: raise ValueError('invalid member')
                if member.name=='manifest.json':
                    if manifest is not None or member.size>4*1024*1024: raise ValueError('invalid manifest')
                    manifest=json.loads(tar.extractfile(member).read()); continue
                if not member.name.startswith('src/'): raise ValueError('unexpected member')
                rel=valid_name(member.name[4:])
                if rel in entries or len(entries)>=MAX_FILES: raise ValueError('duplicate/too many')
                total+=member.size
                if total>MAX_TOTAL: raise ValueError('extraction limit')
                entries[rel]=(member.offset_data,member.size)
        if (not isinstance(manifest,dict) or set(manifest)!={'schema','source_sha','files'}
            or manifest['schema']!='floppycert-source-v2' or manifest['source_sha']!=source_sha
            or not isinstance(manifest['files'],dict) or set(manifest['files'])!=set(entries)):
            raise ValueError('manifest mismatch')
        with open(plain,'rb') as src:
            for rel,(offset,n) in entries.items():
                src.seek(offset); h=hashlib.sha256(); remaining=n
                while remaining:
                    b=src.read(min(CHUNK,remaining))
                    if not b: raise ValueError('truncated tar')
                    h.update(b); remaining-=len(b)
                expected=manifest['files'][rel]
                if not isinstance(expected,str) or not hmac.compare_digest(h.hexdigest(),expected):
                    raise ValueError('file digest mismatch')
        destination.mkdir(mode=0o700)
        flags=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
        rootfd=os.open(destination,flags)
        try:
            with open(plain,'rb') as src:
                for rel,(offset,n) in sorted(entries.items()):
                    fd=os.dup(rootfd)
                    try:
                        parts=rel.split('/')
                        for part in parts[:-1]:
                            try: os.mkdir(part,0o700,dir_fd=fd)
                            except FileExistsError: pass
                            nextfd=os.open(part,flags,dir_fd=fd)
                            os.close(fd); fd=nextfd
                        outfd=os.open(parts[-1],os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
                        with os.fdopen(outfd,'wb') as out:
                            src.seek(offset); remaining=n
                            while remaining:
                                b=src.read(min(CHUNK,remaining))
                                if not b: raise ValueError('truncated tar')
                                out.write(b); remaining-=len(b)
                    finally: os.close(fd)
        except BaseException:
            import shutil
            shutil.rmtree(destination,ignore_errors=True)
            raise
        finally: os.close(rootfd)
    return {'source_sha':source_sha,'files':len(entries)}

def main():
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('pack'); p.add_argument('--root',required=True); p.add_argument('--out',required=True); p.add_argument('--source-sha',required=True)
    p=sub.add_parser('unpack'); p.add_argument('--package',required=True); p.add_argument('--dest',required=True); p.add_argument('--source-sha',required=True); p.add_argument('--package-sha256',required=True)
    a=parser.parse_args()
    secret=os.environ.get('FLOPPYCERT_KEY_HEX','')
    if not re.fullmatch('[0-9a-fA-F]{64}',secret): raise ValueError('missing AES-256 key')
    key=bytes.fromhex(secret)
    result=pack(a.root,a.out,key,a.source_sha) if a.command=='pack' else unpack(a.package,a.dest,key,a.source_sha,a.package_sha256)
    print(json.dumps(result,sort_keys=True))

if __name__=='__main__': main()
