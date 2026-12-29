#!/usr/bin/env python3
"""Mini1C-only, owner-signed release downloader; no automatic schema/data rollback."""
import argparse,ast,base64,datetime,fcntl,hashlib,hmac,ipaddress,json,os,re,signal,ssl,stat,subprocess,sys,tempfile,time,uuid,urllib.error,urllib.parse,urllib.request,zipfile
from pathlib import Path,PurePosixPath

# The clean public source never contains the previous private origin. The
# private updater stays in its original release and root-private backup;
# a public build must not implicitly fall back to any private channel.
REPO=""
PRIVATE_CHANNEL_ENABLED=False
# Build-time pins independently confirmed via GitHub API. Never choose a
# repository from runtime settings, a user-supplied URL or an API request.
PUBLIC_REPO="sergeyviktorovich87/mini1cpauplic"
PUBLIC_REPO_ID=1511372361
OWNER_ID=53120168
PUBLIC_WORKFLOW=PUBLIC_REPO+"/.github/workflows/mini1c-public-release.yml"
PUBLIC_MODE="github-attestation-v1"
PUBLIC_CONFIG="public-channel.json"
MAX_BUNDLE=1024*1024
COMMIT=re.compile(r"[0-9a-f]{40}")
API="https://api.github.com"
ASSET_HOSTS={"release-assets.githubusercontent.com","objects.githubusercontent.com","github-releases.githubusercontent.com"}
IDENTITY="mini1c-release"
NAMESPACE="mini1c-vps-release"
CONFIG=Path("/etc/mini1c")
STATE=Path("/var/lib/mini1c-update")
APP=Path("/opt/mini1c")
LOCK=STATE/"lock"
MAX_ZIP=64*1024*1024
MAX_EXPANDED=128*1024*1024
MAX_METADATA=4*1024*1024
MAX_MEMBERS=2048
VERSION=re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})-alpha(?:([1-9][0-9]{0,5}))?")
SHA=re.compile(r"[0-9a-f]{64}")
SAFE_COMPONENT=re.compile(r"[a-zA-Z0-9._+@-]{1,128}")
class UpdateError(Exception):pass

PUBLIC_COOLDOWN="public-cooldown.json"
ADVICE_NAME="update-advice.json"
DEFER_REASONS={"GITHUB_RATE_LIMITED","GITHUB_RATE_BUDGET_LOW","ATTESTATION_TRUST_ROOT_UNAVAILABLE"}
MIN_COOLDOWN=60
MAX_COOLDOWN=7200
RESET_MARGIN=5

class PublicDeferred(UpdateError):
    def __init__(self,reason,retry_at):
        require(reason in DEFER_REASONS and type(retry_at) is int and retry_at>0,"PUBLIC_DEFER_INVALID")
        super().__init__(reason)
        self.reason=reason
        self.retry_at=retry_at
        self.reported=False

def rate_header(headers,key):
    # Only bounded, canonical ASCII integer headers. Never include remote
    # header values, response bodies, or untrusted strings in logs or UI.
    if headers is None:return None
    if hasattr(headers,"get_all"):
        values=headers.get_all(key) or []
    else:
        value=headers.get(key)
        values=[] if value is None else [value]
    if len(values)!=1 or not isinstance(values[0],str) or not re.fullmatch(r"[0-9]{1,12}",values[0]):return None
    return int(values[0])

class PublicCooldown:
    # Production instances reside under the same root-only updater flock.
    # This file is separate from state.json: run_update's healthy observation
    # and final anchor writes must never overwrite a newly recorded cooldown.
    def __init__(self,state=None,clock=None):
        self.state=state
        self.clock=clock or time.time
        self.record=None
        self.remaining=None
        self.reset=None
        if state is not None:root_dir(state)
    def now(self):return int(self.clock())
    def read(self):
        if self.state is None:return self.record
        try:raw=only_root_file(self.state/PUBLIC_COOLDOWN,1024)
        except FileNotFoundError:return None
        try:
            def unique(pairs):
                out={}
                for k,v in pairs:
                    if k in out:raise ValueError()
                    out[k]=v
                return out
            data=json.loads(raw,object_pairs_hook=unique)
            require(type(data) is dict and set(data)=={"reason","observed","retry_at"} and type(data["reason"]) is str and data["reason"] in DEFER_REASONS and type(data["observed"]) is int and type(data["retry_at"]) is int and 0<data["observed"]<=self.now()+60 and MIN_COOLDOWN<=data["retry_at"]-data["observed"]<=MAX_COOLDOWN,"PUBLIC_COOLDOWN_INVALID")
            return data
        except (ValueError,TypeError,KeyError,UnicodeDecodeError):raise UpdateError("PUBLIC_COOLDOWN_INVALID") from None
    def before_request(self):
        data=self.read()
        if data and self.now()<data["retry_at"]:
            if self.state is not None:discard_available(self.state)
            raise PublicDeferred(data["reason"],data["retry_at"])
    def _record(self,reason,delay):
        require(type(delay) is int and reason in DEFER_REASONS,"PUBLIC_DEFER_INVALID")
        now=self.now()
        data={"reason":reason,"observed":now,"retry_at":now+max(MIN_COOLDOWN,min(MAX_COOLDOWN,delay))}
        prior=self.read()
        # Invalidate any previous UI approval before persisting a network
        # cooldown, even if the last HTTP response itself succeeded.
        if self.state is not None:discard_available(self.state)
        # A later temporary failure cannot shorten an already promised wait.
        if prior and prior["retry_at"]>=data["retry_at"]:return prior
        if self.state is None:self.record=data
        else:
            fd,temp=tempfile.mkstemp(prefix=".public-cooldown-",dir=self.state)
            try:
                with os.fdopen(fd,"w") as w:json.dump(data,w,separators=(",",":"));w.write("\n");w.flush();os.fsync(w.fileno())
                os.replace(temp,self.state/PUBLIC_COOLDOWN)
                dfd=os.open(self.state,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
                try:os.fsync(dfd)
                finally:os.close(dfd)
            finally:
                if os.path.exists(temp):os.unlink(temp)
        return data
    def defer(self,reason,delay):
        data=self._record(reason,delay)
        raise PublicDeferred(data["reason"],data["retry_at"])
    def _delay(self,retry=None,reset=None,primary=False):
        waits=[]
        if retry is not None:waits.append(retry+RESET_MARGIN)
        if reset is not None and primary:waits.append(reset-self.now()+RESET_MARGIN)
        # Missing/malformed/stale reset must not cause immediate retry.
        # An unreasonable positive delay is capped; no unbounded service sleep.
        if not waits:return 3600 if primary else 300
        return max(MIN_COOLDOWN,*waits)
    def observe(self,headers):
        self.remaining=rate_header(headers,"X-RateLimit-Remaining")
        self.reset=rate_header(headers,"X-RateLimit-Reset")
        if self.remaining==0:
            # The final successful HTTP response may have completed all
            # security checks. Record the wait but let it be evaluated by the
            # next request (or by the check-only budget guard).
            self._record("GITHUB_RATE_LIMITED",self._delay(reset=self.reset,primary=True))
    def http_error(self,code,headers):
        remaining=rate_header(headers,"X-RateLimit-Remaining")
        reset=rate_header(headers,"X-RateLimit-Reset")
        retry=rate_header(headers,"Retry-After")
        primary=remaining==0
        # A plain 403 without a rate-limit signal is not silently relabelled.
        if code==429 or (code==403 and (primary or retry is not None)):
            self.defer("GITHUB_RATE_LIMITED",self._delay(retry,reset,primary))
    def budget(self,needed):
        self.before_request()
        if self.remaining is not None and self.remaining<needed:
            self.defer("GITHUB_RATE_BUDGET_LOW",self._delay(reset=self.reset,primary=True))


def require(condition,message):
    if not condition:raise UpdateError(message)

def version_key(v):
    m=VERSION.fullmatch(v) if isinstance(v,str) else None
    require(m is not None,"INVALID_VERSION")
    return tuple(int(x or 0) for x in m.groups())

def release_names(v,public=False):
    version_key(v)
    z=f"Mini-1C-v{v}-pilot.zip"
    return z,z+".sha256",z+(".intoto.jsonl" if public else ".sha256.sig")

def only_root_file(p,max_size):
    st=p.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1 and st.st_size<=max_size,"CONFIG_FILE_PERMISSIONS")
    return p.read_bytes()

def trusted_token(config):
    raw=only_root_file(config/"github-token",1024).strip()
    require(re.fullmatch(rb"[A-Za-z0-9_]{20,255}",raw) is not None,"TOKEN_FORMAT")
    return raw.decode("ascii")

def trusted_signers(config):
    p=config/"allowed-release-signers"
    raw=only_root_file(p,4096)
    require(re.fullmatch(rb'mini1c-release namespaces="mini1c-vps-release" ssh-ed25519 [A-Za-z0-9+/=]+\n?',raw) is not None,"SIGNER_FORMAT")
    return p

def valid_url(url,hosts,query=True):
    try:
        u=urllib.parse.urlsplit(url)
        return u.scheme=="https" and u.hostname in hosts and u.netloc==u.hostname and not u.username and not u.password and not u.fragment and (query or not u.query)
    except ValueError:return False

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*_a,**_k):return None

class GitHub:
    def __init__(self,token):
        self.token=token
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def _fetch(self,url,limit,asset=False):
        require(valid_url(url,{"api.github.com"}),"GITHUB_URL")
        deadline=time.monotonic()+120
        for hop in range(3):
            host=urllib.parse.urlsplit(url).hostname
            allowed=host=="api.github.com" if hop==0 else asset and host in ASSET_HOSTS
            require(allowed and valid_url(url,{host}),"GITHUB_REDIRECT_HOST")
            headers={"User-Agent":"Mini1C-Verified-Updater/1","Accept":"application/octet-stream" if asset else "application/vnd.github+json"}
            if hop==0:
                headers["X-GitHub-Api-Version"]="2022-11-28"
                if self.token:headers["Authorization"]="Bearer "+self.token
            req=urllib.request.Request(url,headers=headers,method="GET")
            guard=getattr(self,"rate_guard",None) if hop==0 else None
            if guard:guard.before_request()
            try:
                response=self.opener.open(req,timeout=10)
            except urllib.error.HTTPError as e:
                if asset and e.code in {301,302,303,307,308}:
                    dest=e.headers.get("Location",""); e.close()
                    require(valid_url(dest,ASSET_HOSTS),"GITHUB_REDIRECT_DENIED")
                    url=dest;continue
                code=e.code
                try:
                    if guard:guard.http_error(code,e.headers)
                finally:e.close()
                raise UpdateError(f"GITHUB_HTTP_{code}") from None
            except (OSError,ValueError,urllib.error.URLError):raise UpdateError("GITHUB_NETWORK_FAILURE") from None
            try:
                with response:
                    require(response.status==200,"GITHUB_BAD_STATUS")
                    length=response.headers.get("Content-Length")
                    if length is not None:
                        require(length.isascii() and length.isdigit() and int(length)<=limit,"GITHUB_RESPONSE_LIMIT")
                    chunks=[];size=0
                    while True:
                        require(time.monotonic()<=deadline,"GITHUB_RESPONSE_TIMEOUT")
                        b=getattr(response,"read1",response.read)(min(65536,limit-size+1))
                        if not b:break
                        size+=len(b);require(size<=limit,"GITHUB_RESPONSE_LIMIT");chunks.append(b)
                    require(length is None or size==int(length),"GITHUB_INCOMPLETE_RESPONSE")
                    if guard:guard.observe(response.headers)
                    return b"".join(chunks)
            except (OSError,ValueError,urllib.error.URLError):raise UpdateError("GITHUB_READ_FAILURE") from None
        raise UpdateError("GITHUB_REDIRECT_LIMIT")
    def get_json(self,path):
        try:return json.loads(self._fetch(API+path,MAX_METADATA))
        except (ValueError,UnicodeDecodeError):raise UpdateError("GITHUB_JSON_INVALID") from None
    def verify_repo(self):
        require(PRIVATE_CHANNEL_ENABLED and bool(REPO),"PRIVATE_CHANNEL_NOT_IN_PUBLIC_BUILD")
        meta=self.get_json("/repos/"+REPO)
        require(isinstance(meta,dict) and meta.get("full_name")==REPO and meta.get("private") is True,"GITHUB_REPOSITORY_NOT_PINNED_PRIVATE")
    def releases(self):
        data=self.get_json("/repos/"+REPO+"/releases?per_page=50")
        require(isinstance(data,list) and len(data)<=50,"GITHUB_RELEASES_INVALID")
        return data
    def asset(self,info,limit):
        require(info["size"]<=limit,"ASSET_SIZE_LIMIT")
        raw=self._fetch(API+"/repos/"+REPO+"/releases/assets/"+str(info["id"]),limit,asset=True)
        require(len(raw)==info["size"],"ASSET_SIZE_MISMATCH")
        return raw

class PublicGitHub(GitHub):
    public_attestation=True
    def __init__(self,state=None):
        super().__init__(None)
        self.rate_guard=PublicCooldown(state)
    def verify_repo(self):
        require(re.fullmatch(r"sergeyviktorovich87/[A-Za-z0-9._-]{1,100}",PUBLIC_REPO) is not None and type(PUBLIC_REPO_ID) is int and PUBLIC_REPO_ID>0 and PUBLIC_REPO!=REPO,"PUBLIC_REPOSITORY_NOT_CONFIGURED")
        meta=self.get_json("/repos/"+PUBLIC_REPO)
        require(isinstance(meta,dict) and meta.get("full_name")==PUBLIC_REPO and meta.get("id")==PUBLIC_REPO_ID and meta.get("private") is False and meta.get("default_branch")=="main" and isinstance(meta.get("owner"),dict) and meta["owner"].get("id")==OWNER_ID,"GITHUB_PUBLIC_REPOSITORY_NOT_PINNED")
        branch=self.get_json("/repos/"+PUBLIC_REPO+"/branches/main")
        require(isinstance(branch,dict) and branch.get("name")=="main" and branch.get("protected") is True,"GITHUB_PUBLIC_MAIN_UNPROTECTED")
    def releases(self):
        data=self.get_json("/repos/"+PUBLIC_REPO+"/releases?per_page=50")
        require(isinstance(data,list) and len(data)<=50,"GITHUB_RELEASES_INVALID")
        return data
    def asset(self,info,limit):
        # Unauthenticated REST release asset API may return JSON metadata, not
        # bytes; use our fixed browser download URL, never a supplied URL.
        name=info["name"]
        require(re.fullmatch(r"Mini-1C-v"+VERSION.pattern+r"-pilot\.zip(?:\.sha256|\.intoto\.jsonl)?",name) is not None,"PUBLIC_ASSET_NAME")
        v=name.split("-pilot.zip",1)[0].removeprefix("Mini-1C-v");version_key(v)
        require(name in release_names(v,True) and 0<info["size"]<=limit,"ASSET_SIZE_LIMIT")
        guard=getattr(self,"rate_guard",None)
        if guard:guard.before_request()
        raw=public_download("https://github.com/"+PUBLIC_REPO+"/releases/download/v"+v+"/"+name,limit)
        require(len(raw)==info["size"],"ASSET_SIZE_MISMATCH")
        return raw
    def ref_commit(self,ref):
        obj=self.get_json("/repos/"+PUBLIC_REPO+"/git/ref/"+ref).get("object",{})
        sha=obj.get("sha")
        require(obj.get("type")=="commit" and isinstance(sha,str) and COMMIT.fullmatch(sha),"GITHUB_REF_NOT_COMMIT")
        return sha
    def main_descends(self,sha):
        require(isinstance(sha,str) and COMMIT.fullmatch(sha),"INVALID_SOURCE_SHA")
        main=self.ref_commit("heads/main")
        if main==sha:return
        compare=self.get_json("/repos/"+PUBLIC_REPO+"/compare/"+sha+"..."+main+"?per_page=1")
        require(compare.get("status")=="ahead" and compare.get("merge_base_commit",{}).get("sha")==sha,"GITHUB_SOURCE_NOT_MAIN_ANCESTOR")
    def release_source(self,v,current_sha):
        version_key(v)
        commit=self.ref_commit("tags/v"+v)
        require(self.ref_commit("heads/release-approved/"+v)==commit,"GITHUB_RELEASE_APPROVAL_REF")
        self.main_descends(commit)
        meta=self.get_json("/repos/"+PUBLIC_REPO+"/git/commits/"+commit)
        parents=meta.get("parents")
        require(meta.get("sha")==commit and isinstance(parents,list) and len(parents)>=1 and parents[0].get("sha")==current_sha,"GITHUB_RELEASE_PREDECESSOR_MISMATCH")
        release=self.get_json("/repos/"+PUBLIC_REPO+"/releases/tags/v"+v)
        require(release.get("tag_name")=="v"+v and release.get("draft") is False and release.get("prerelease") is False and release.get("target_commitish")==commit,"GITHUB_RELEASE_NOT_PROMOTED")
        return commit
    def bootstrap_manifest(self,sha):
        self.main_descends(sha)
        data=self.get_json("/repos/"+PUBLIC_REPO+"/contents/MANIFEST.sha256?ref="+sha)
        require(data.get("type")=="file" and data.get("path")=="MANIFEST.sha256" and data.get("encoding")=="base64" and type(data.get("size")) is int and 0<data["size"]<=MAX_METADATA,"PUBLIC_BOOTSTRAP_MANIFEST_INVALID")
        encoded=data.get("content")
        require(isinstance(encoded,str) and len(encoded)<=MAX_METADATA*2,"PUBLIC_BOOTSTRAP_MANIFEST_INVALID")
        raw=base64.b64decode("".join(encoded.split()),validate=True)
        require(len(raw)==data["size"] and hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()==data.get("sha"),"PUBLIC_BOOTSTRAP_MANIFEST_INVALID")
        return b"".join(row for row in raw.splitlines(keepends=True) if b"  .github/" not in row)

def public_download(url,limit):
    # No auth/proxy secrets. Redirect only from github.com to GitHub's exact
    # documented release asset hosts. TLS verification remains enabled.
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    deadline=time.monotonic()+120
    for hop in range(3):
        require(valid_url(url,{"github.com"} if hop==0 else ASSET_HOSTS),"PUBLIC_DOWNLOAD_URL")
        req=urllib.request.Request(url,headers={"User-Agent":"Mini1C-Verified-Updater/1"},method="GET")
        try:response=opener.open(req,timeout=10)
        except urllib.error.HTTPError as e:
            if e.code in {301,302,303,307,308}:
                dest=e.headers.get("Location","");e.close()
                require(valid_url(dest,ASSET_HOSTS),"PUBLIC_DOWNLOAD_REDIRECT")
                url=dest;continue
            code=e.code;e.close();raise UpdateError(f"PUBLIC_HTTP_{code}") from None
        try:
            with response:
                require(response.status==200,"PUBLIC_DOWNLOAD_STATUS")
                length=response.headers.get("Content-Length")
                if length is not None:require(length.isascii() and length.isdigit() and int(length)<=limit,"PUBLIC_DOWNLOAD_LIMIT")
                chunks=[];size=0
                while True:
                    require(time.monotonic()<=deadline,"PUBLIC_DOWNLOAD_TIMEOUT")
                    b=getattr(response,"read1",response.read)(min(65536,limit-size+1))
                    if not b:break
                    size+=len(b);require(size<=limit,"PUBLIC_DOWNLOAD_LIMIT");chunks.append(b)
                require(length is None or size==int(length),"PUBLIC_DOWNLOAD_INCOMPLETE")
                return b"".join(chunks)
        except (OSError,ValueError,urllib.error.URLError):raise UpdateError("PUBLIC_DOWNLOAD_FAILURE") from None
    raise UpdateError("PUBLIC_DOWNLOAD_REDIRECT_LIMIT")

def gh_binary():
    # A root-approved official installation in a fixed trusted directory only;
    # caller PATH, gh config, token env and application directory never used.
    for p in (Path("/usr/bin/gh"),Path("/usr/local/bin/gh")):
        try:
            st=p.lstat()
            if stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and st.st_mode&0o111:return str(p)
        except OSError:pass
    raise UpdateError("GITHUB_CLI_MISSING")

TUF_CACHE_NAME="gh-tuf-cache"
TUF_CACHE_PIN="gh-tuf-cache-approved.sha256"
GH_BINARY_MAX=256*1024*1024
TUF_ATTEMPT_TIMEOUT=180
TUF_TRANSIENT_RETRY_DELAY=3
TUF_COOLDOWN=900
TUF_STDERR_LIMIT=8192

def tuf_cache(work):
    # The official GH CLI chooses its TUF cache under XDG_CACHE_HOME. Only
    # TUF metadata/targets are reused; the separately exported root JSONL
    # stays ephemeral. The official trusted-root command forces online refresh.
    # Do not let caller HOME/config/token/proxy determine this cache.
    root_dir(work.parent)
    root_dir(work)
    cache=work.parent/TUF_CACHE_NAME
    cache.mkdir(mode=0o700,exist_ok=True)
    root_dir(cache)
    # Reject unexpected symlinks, non-root ownership or writable paths even
    # inside this root-private cache. No automatic deletion or repair.
    count=0
    def traversal_error(error):
        raise error
    for directory,dirs,files in os.walk(cache,followlinks=False,onerror=traversal_error):
        for name in dirs+files:
            count+=1
            require(count<=4096,"TUF_CACHE_LIMIT")
            require(name not in {"trusted-root.jsonl","trusted_root.jsonl"},"TUF_EXPORTED_ROOT_CACHE_FORBIDDEN")
            st=(Path(directory)/name).lstat()
            require(st.st_uid==0 and not st.st_mode&0o022 and (stat.S_ISDIR(st.st_mode) or stat.S_ISREG(st.st_mode) and st.st_nlink==1),"TUF_CACHE_PERMISSIONS")
    return cache

def gh_binary_digest(p):
    # Re-check the approved fixed root-owned executable without following a
    # symlink. Bound hashing time and memory; no token or config involved.
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and st.st_mode&0o111 and 0<st.st_size<=GH_BINARY_MAX,"GITHUB_CLI_BINARY_INVALID")
        digest=hashlib.sha256();size=0
        while True:
            data=f.read(65536)
            if not data:break
            size+=len(data);require(size<=GH_BINARY_MAX,"GITHUB_CLI_BINARY_INVALID");digest.update(data)
        require(size==st.st_size,"GITHUB_CLI_BINARY_CHANGED")
        return digest.hexdigest()

def approved_tuf_binary(p):
    # Opt-in only after independent review of the EXACT official binary and
    # upstream forced-online refresh semantics. A version floor alone cannot
    # establish those semantics. Unknown or upgraded CLI uses fresh dirs.
    pin=CONFIG/TUF_CACHE_PIN
    try:pin.lstat()
    except FileNotFoundError:return None
    root_dir(CONFIG)
    raw=only_root_file(pin,65)
    require(re.fullmatch(rb"[0-9a-f]{64}\n?",raw) is not None,"TUF_CACHE_PIN_INVALID")
    expected=raw.strip().decode("ascii")
    if gh_binary_digest(p)!=expected:
        print("MINI1C_TUF_CACHE_PIN_MISMATCH",flush=True)
        return None
    return expected

def gh_environment(work):
    # Help/verify stay fully isolated; only the trusted-root subprocess below
    # can use the independently approved persistent TUF metadata cache.
    root_dir(work)
    cfg=work/"gh-config";cfg.mkdir(exist_ok=True,mode=0o700);root_dir(cfg)
    cache=cfg/"xdg-cache";cache.mkdir(exist_ok=True,mode=0o700);root_dir(cache)
    return {"PATH":"/usr/bin:/bin","HOME":str(cfg),"GH_CONFIG_DIR":str(cfg),"XDG_CACHE_HOME":str(cache),"GH_HOST":"github.com","GH_PROMPT_DISABLED":"1","GH_NO_UPDATE_NOTIFIER":"1","GH_NO_EXTENSION_UPDATE_NOTIFIER":"1","NO_COLOR":"1","LC_ALL":"C.UTF-8"}

def verify_gh_support(work):
    p=gh_binary();env=gh_environment(work)
    try:out=subprocess.check_output([p,"attestation","verify","--help"],env=env,stderr=subprocess.DEVNULL,timeout=15)
    except (OSError,subprocess.SubprocessError):raise UpdateError("GITHUB_CLI_TOO_OLD") from None
    require(all(flag in out for flag in (b"--bundle",b"--signer-workflow",b"--source-ref",b"--source-digest",b"--deny-self-hosted-runners",b"--custom-trusted-root",b"--format",b"--predicate-type")),"GITHUB_CLI_TOO_OLD")
    return p,env

def validate_verified_attestations(raw):
    # GitHub CLI confirms cryptography and filters signer/ref/digest/runner.
    # The verified certificate's numeric source repository ID prevents a
    # renamed/deleted repo being replaced by another using the same name.
    require(0<len(raw)<=MAX_METADATA,"ATTESTATION_RESULT_LIMIT")
    try:
        results=json.loads(raw)
        require(isinstance(results,list) and 0<len(results)<=100,"ATTESTATION_RESULT_INVALID")
        for result in results:
            certificate=result["verificationResult"]["signature"]["certificate"]
            require(str(certificate.get("sourceRepositoryIdentifier"))==str(PUBLIC_REPO_ID),"ATTESTATION_REPOSITORY_ID")
    except (ValueError,TypeError,KeyError,AttributeError):raise UpdateError("ATTESTATION_RESULT_INVALID") from None

def tuf_diagnostic(stderr):
    # Only fixed diagnostic codes leave this helper, never remote strings,
    # URLs, certificate details, or captured stderr. Unknown/invalid metadata
    # must not be interpreted as a retryable network error.
    s=stderr.lower()
    if any(x in s for x in (b"signature",b"expired",b"expiration",b"rollback",b"hash mismatch",b"invalid metadata",b"verification failed")):
        return "TUF_METADATA_OR_UNKNOWN",False
    if any(x in s for x in (b"certificate signed by unknown authority",b"certificate is not valid",b"x509:",b"tls:")):
        return "TUF_TLS",False
    if any(x in s for x in (b"no such host",b"temporary failure in name resolution")):
        return "TUF_DNS",True
    if any(x in s for x in (b"i/o timeout",b"context deadline exceeded",b"tls handshake timeout")):
        return "TUF_TIMEOUT",True
    if any(x in s for x in (b"connection reset by peer",b"connection refused",b"network is unreachable")):
        return "TUF_NETWORK",True
    if b"429" in s and (b"status" in s or b"http" in s):
        return "TUF_RATE_LIMIT",False
    if any(x in s for x in (b"status code: 502",b"status code: 503",b"status code: 504",b"http status 502",b"http status 503",b"http status 504")):
        return "TUF_REMOTE_TRANSIENT",True
    return "TUF_METADATA_OR_UNKNOWN",False

def current_trusted_roots(p,env):
    # Never use an exported cached trust root as a fallback. The CLI must
    # succeed on the official fresh online TUF refresh for *each* verification.
    # The metadata cache is merely an input to its validated refresh.
    approved=approved_tuf_binary(p)
    for attempt in (1,2):
        start=time.monotonic()
        reason="TUF_METADATA_OR_UNKNOWN";retry=False;exit_code=None
        # A failed attempt can leave partial files even with an unknown CLI.
        # Always use a new HOME/config/XDG per attempt in that case, rather
        # than relying on unknown CLI cache policy. Approved TUF metadata is
        # the only persistent input; exported roots are never in this cache.
        with tempfile.TemporaryDirectory(prefix="tuf-attempt-",dir=env.get("GH_CONFIG_DIR")) as dirname:
            home=Path(dirname)
            attempt_env=dict(env)
            if approved is not None:
                require(gh_binary_digest(p)==approved,"TUF_APPROVED_CLI_CHANGED")
                cache=tuf_cache(Path(env["GH_CONFIG_DIR"]).parent)
            else:
                cache=home/"xdg-cache";cache.mkdir(mode=0o700)
            attempt_env.update(HOME=dirname,GH_CONFIG_DIR=dirname,XDG_CACHE_HOME=str(cache))
            with tempfile.TemporaryFile(dir=home) as diagnostic:
                try:
                    trusted=subprocess.check_output([p,"attestation","trusted-root"],env=attempt_env,stderr=diagnostic,timeout=TUF_ATTEMPT_TIMEOUT)
                except subprocess.TimeoutExpired:
                    reason,retry="TUF_TIMEOUT",True
                except subprocess.CalledProcessError as error:
                    exit_code=error.returncode
                    diagnostic.seek(0)
                    reason,retry=tuf_diagnostic(diagnostic.read(TUF_STDERR_LIMIT))
                except OSError:
                    reason="TUF_CLI_EXECUTION"
                except subprocess.SubprocessError:
                    pass
                else:
                    require(approved is None or gh_binary_digest(p)==approved,"TUF_APPROVED_CLI_CHANGED")
                    require(0<len(trusted)<=MAX_METADATA,"ATTESTATION_TRUST_ROOT_INVALID")
                    return trusted
        elapsed=max(0,int(time.monotonic()-start))
        print("MINI1C_TUF_DIAGNOSTIC",reason,"attempt",attempt,"seconds",elapsed,"exit",exit_code if exit_code is not None else "unavailable",flush=True)
        if not retry or attempt==2:break
        time.sleep(TUF_TRANSIENT_RETRY_DELAY)
    raise UpdateError("ATTESTATION_TRUST_ROOT_UNAVAILABLE") from None

def probe_public_verifier(work):
    p,env=verify_gh_support(work)
    current_trusted_roots(p,env)

def verify_attestation(blob,bundle,commit,work):
    require(isinstance(commit,str) and COMMIT.fullmatch(commit) and 0<len(bundle)<=MAX_BUNDLE,"ATTESTATION_INPUT_INVALID")
    p,env=verify_gh_support(work)
    archive=work/"candidate.zip";archive.write_bytes(blob)
    path=work/"candidate.intoto.jsonl";path.write_bytes(bundle)
    root=work/"trusted-root.jsonl"
    try:
        # Official GH CLI obtains TUF-verified current trust roots. Offline
        # bundle verification requires no GitHub token and cannot use a root
        # supplied alongside the untrusted candidate.
        root.write_bytes(current_trusted_roots(p,env))
        raw=subprocess.check_output([p,"attestation","verify",str(archive),"--bundle",str(path),"--custom-trusted-root",str(root),"--repo",PUBLIC_REPO,"--signer-workflow",PUBLIC_WORKFLOW,"--source-ref","refs/heads/main","--source-digest",commit,"--deny-self-hosted-runners","--predicate-type","https://slsa.dev/provenance/v1","--format","json"],env=env,stderr=subprocess.DEVNULL,timeout=120)
    except (OSError,subprocess.SubprocessError):raise UpdateError("ATTESTATION_REJECTED") from None
    validate_verified_attestations(raw)

def select_release(data,lower,public=False):
    candidates={}
    for release in data:
        require(isinstance(release,dict),"RELEASE_METADATA_INVALID")
        if release.get("draft") is not False or (public and release.get("prerelease") is not False):continue
        tag=release.get("tag_name")
        if not isinstance(tag,str) or not tag.startswith("v") or not VERSION.fullmatch(tag[1:]):continue
        v=tag[1:]
        if version_key(v)<=version_key(lower):continue
        require(v not in candidates,"DUPLICATE_RELEASE_TAG")
        candidates[v]=release
    if not candidates:return None
    # Each reviewed pilot installer accepts only its exact predecessor.
    # Select the next numbered alpha in this series, even when later releases
    # exist. A gap (including a change of version series) must not enter the
    # installer or create a failed-attempt latch. A major/minor/patch transition
    # requires a separately reviewed manual bridge and healthy observation.
    major,minor,patch,alpha=version_key(lower)
    v=f"{major}.{minor}.{patch}-alpha{alpha+1}"
    require(v in candidates,"RELEASE_CHAIN_GAP")
    release=candidates[v]
    require(isinstance(release.get("id"),int) and type(release["id"]) is int and release["id"]>0 and isinstance(release.get("published_at"),str) and release["published_at"],"RELEASE_METADATA_INVALID")
    require(release.get("prerelease") is (not public),"RELEASE_CHANNEL_MISMATCH" if public else "RELEASE_NOT_ALPHA_PRERELEASE")
    assets=release.get("assets")
    require(isinstance(assets,list) and len(assets)<=100,"RELEASE_ASSETS_INVALID")
    wanted=release_names(v,public);selected={}
    for a in assets:
        require(isinstance(a,dict),"RELEASE_ASSETS_INVALID")
        name=a.get("name")
        if name not in wanted:continue
        require(name not in selected,"DUPLICATE_RELEASE_ASSET")
        aid=a.get("id");size=a.get("size")
        require(type(aid) is int and 0<aid<10**16 and type(size) is int and size>0 and a.get("state")=="uploaded","ASSET_METADATA_INVALID")
        require(a.get("url")==API+"/repos/"+(PUBLIC_REPO if public else REPO)+"/releases/assets/"+str(aid),"ASSET_REPOSITORY_MISMATCH")
        selected[name]=a
    require(set(selected)==set(wanted) and len({a["id"] for a in selected.values()})==3,"RELEASE_ASSETS_MISSING_OR_AMBIGUOUS")
    return v,selected

def verify_checksum(checksum,zipname):
    expected=re.fullmatch(rb"([0-9a-f]{64})  "+re.escape(zipname.encode())+rb"\n?",checksum)
    require(expected is not None,"OUTER_CHECKSUM_FORMAT")
    return expected.group(1).decode()

def verify_signature(checksum,signature,signers,work):
    require(len(signature)<=16384 and signature.startswith(b"-----BEGIN SSH SIGNATURE-----\n"),"SIGNATURE_FORMAT")
    sig=work/"release.sha256.sig"
    sig.write_bytes(signature)
    try:
        result=subprocess.run(["/usr/bin/ssh-keygen","-Y","verify","-f",str(signers),"-I",IDENTITY,"-n",NAMESPACE,"-s",str(sig)],input=checksum,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15,check=False)
    except (OSError,subprocess.TimeoutExpired):raise UpdateError("SIGNATURE_VERIFY_ERROR") from None
    require(result.returncode==0,"SIGNATURE_REJECTED")

def safe_rel(raw,rooted=True):
    require(isinstance(raw,str) and raw and len(raw)<=512 and "\\" not in raw and "\x00" not in raw,"ZIP_UNSAFE_PATH")
    require(not raw.startswith("/") and not raw.endswith("/") and all(SAFE_COMPONENT.fullmatch(p) and p not in {".",".."} for p in raw.split("/")),"ZIP_UNSAFE_PATH")
    p=PurePosixPath(raw)
    if rooted:
        require(len(p.parts)>=2 and p.parts[0]=="mini1c","ZIP_ROOT_INVALID")
        p=PurePosixPath(*p.parts[1:])
    require(not any(x in {"state","data",".git","mini.env","backups","releases","__pycache__","node_modules",".venv",".test-browsers","id_ed25519"} or x.startswith(".env") or re.search(r"\.(?:sqlite3(?:-.*)?|db|pem|key|pyc|p12|pfx)$",x,re.I) for x in p.parts),"ZIP_PRIVATE_PATH")
    return p.as_posix()

def safe_unpack(blob,work):
    import io
    try:
        z=zipfile.ZipFile(io.BytesIO(blob))
        with z:
            infos=z.infolist()
            require(0<len(infos)<=MAX_MEMBERS,"ZIP_MEMBER_LIMIT")
            members={}; dirs=set();expanded=0
            for i in infos:
                require(i.orig_filename==i.filename,"ZIP_NUL_PATH")
                mode=(i.external_attr>>16)&0xffff
                kind=stat.S_IFMT(mode)
                require(not i.flag_bits&1 and i.compress_type in {zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED},"ZIP_UNSUPPORTED_MEMBER")
                if i.is_dir():
                    require(kind in {0,stat.S_IFDIR} and i.file_size==0,"ZIP_SPECIAL_MEMBER")
                    if i.filename=="mini1c/": rel=""
                    else:rel=safe_rel(i.filename.rstrip("/"))
                    require(rel not in dirs and rel not in members,"ZIP_DUPLICATE_MEMBER")
                    dirs.add(rel);continue
                require(kind in {0,stat.S_IFREG},"ZIP_SPECIAL_MEMBER")
                rel=safe_rel(i.filename)
                require(rel not in members and rel not in dirs,"ZIP_DUPLICATE_MEMBER")
                expanded+=i.file_size
                require(i.file_size<=MAX_ZIP and expanded<=MAX_EXPANDED,"ZIP_EXPANDED_LIMIT")
                require(i.file_size<=max(1024*1024, i.compress_size*200),"ZIP_COMPRESSION_LIMIT")
                members[rel]=i
            require("MANIFEST.sha256" in members and "deploy/update-pilot.sh" in members,"ZIP_INNER_MANIFEST_MISSING")
            required_dirs={p.as_posix() for r in members for p in PurePosixPath(r).parents if p!=PurePosixPath(".")}
            require(not (required_dirs&set(members)) and dirs<=required_dirs|{""},"ZIP_PATH_COLLISION")
            require(members["MANIFEST.sha256"].file_size<=MAX_METADATA,"INNER_MANIFEST_LIMIT")
            manifest=z.read(members["MANIFEST.sha256"])
            require(len(manifest)<=MAX_METADATA,"INNER_MANIFEST_LIMIT")
            listed={}
            for line in manifest.decode("utf-8").splitlines():
                m=re.fullmatch(r"([0-9a-f]{64})  (.+)",line)
                require(m is not None,"INNER_MANIFEST_FORMAT")
                sha,raw=m.groups();rel=safe_rel(raw,rooted=False)
                require(rel not in listed and rel!="MANIFEST.sha256","INNER_MANIFEST_DUPLICATE")
                listed[rel]=sha
            require(set(listed)==set(members)-{"MANIFEST.sha256"},"INNER_MANIFEST_SET_MISMATCH")
            root=work/"mini1c"; root.mkdir(mode=0o700)
            for rel,info in members.items():
                dest=root/rel;dest.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,dest.open("xb") as dst:
                    digest=hashlib.sha256();size=0
                    for b in iter(lambda:src.read(65536),b""):
                        size+=len(b);require(size<=info.file_size,"ZIP_MEMBER_SIZE")
                        digest.update(b);dst.write(b)
                require(size==info.file_size,"ZIP_MEMBER_SIZE")
                if rel!="MANIFEST.sha256":require(hmac.compare_digest(digest.hexdigest(),listed[rel]),"INNER_MANIFEST_HASH_MISMATCH")
                dest.chmod(0o600)
            return root
    except (zipfile.BadZipFile,RuntimeError,ValueError,UnicodeDecodeError,OSError) as exc:
        if isinstance(exc,UpdateError):raise
        raise UpdateError("ZIP_INVALID") from None

def verify_package_target(root,v):
    # Independent check of the publisher's content contract, before any
    # installer invocation; a signed ZIP with the wrong internal target fails.
    required=("Dockerfile","compose.yaml","manage.py","requirements.txt","ledger/views.py","deploy/update-pilot.sh","web/sw.js")
    require(all((root/f).is_file() for f in required),"PACKAGE_REQUIRED_MEMBERS")
    try:
        text=(root/"deploy/update-pilot.sh").read_text()
        require(re.findall(r"^target=([^\r\n]+)$",text,re.M)==[v],"PACKAGE_TARGET_MISMATCH")
        tree=ast.parse((root/"ledger/views.py").read_bytes())
        values=[]
        for n in ast.walk(tree):
            if isinstance(n,ast.Dict) and all(isinstance(k,ast.Constant) and isinstance(val,ast.Constant) for k,val in zip(n.keys,n.values)):
                values.append(ast.literal_eval(n))
        require(any(d.get("status")=="ok" and d.get("service")=="Mini1C" and d.get("version")==v for d in values),"PACKAGE_HEALTH_VERSION_MISMATCH")
    except (OSError,SyntaxError,UnicodeDecodeError,ValueError,TypeError):
        raise UpdateError("PACKAGE_VERSION_INVALID") from None

def installed(app):
    text=(app/".env").read_text()
    m=re.findall(r"^MINI_IMAGE=mini1c:([^\r\n]+)$",text,re.M)
    require(len(m)==1,"INSTALLED_IMAGE_UNKNOWN");version_key(m[0]);return m[0]

def local_health(app,v):
    hosts=re.findall(r"^MINI_HOST=([^\r\n]+)$",(app/"mini.env").read_text(),re.M)
    require(len(hosts)==1 and re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]{0,251}[a-zA-Z0-9])?",hosts[0]) and "." in hosts[0],"HEALTH_HOST_INVALID")
    host=hosts[0]
    try:
        reply=subprocess.check_output(["/usr/bin/curl","-fsS","--max-time","10","--resolve",f"{host}:443:127.0.0.1",f"https://{host}/healthz"],stderr=subprocess.DEVNULL,timeout=12)
        data=json.loads(reply)
        return (data.get("status"),data.get("service"),data.get("version"))==("ok","Mini1C",v)
    except (OSError,subprocess.SubprocessError,ValueError,AttributeError):return False

def load_state(state):
    p=state/"state.json"
    if not p.exists():return {}
    try:
        data=json.loads(only_root_file(p,32768))
        require(isinstance(data,dict),"STATE_INVALID")
        if "highest_success" in data:version_key(data["highest_success"])
        if "highest_attempt" in data:version_key(data["highest_attempt"])
        if "failed" in data:
            f=data["failed"];require(isinstance(f,dict) and SHA.fullmatch(f.get("sha256","")) is not None,"STATE_INVALID");version_key(f.get("version"))
        return data
    except (OSError,ValueError,TypeError):raise UpdateError("STATE_INVALID") from None

def save_state(state,data):
    fd,tmp=tempfile.mkstemp(prefix=".state-",dir=state)
    try:
        with os.fdopen(fd,"w") as f:json.dump(data,f);f.write("\n");f.flush();os.fsync(f.fileno())
        os.replace(tmp,state/"state.json")
        fd=os.open(state,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def discard_available(state):
    saved=load_state(state)
    if "available" in saved:
        saved.pop("available");save_state(state,saved)

def apply_package(root,app):
    # No read token in command arguments/environment. The signed, reviewed
    # package owns Mini1C deployment lock, schema check, backup, rollback.
    env={k:os.environ[k] for k in ("PATH","LANG","LC_ALL","TZ") if k in os.environ}
    # On systemd timeout/stop, forward TERM to the signed installer and its
    # children, allowing its rollback trap a finite recovery window. SIGKILL
    # or machine failure cannot guarantee rollback; the pre-entry latch stays.
    proc=subprocess.Popen(["/bin/bash",str(root/"deploy/update-pilot.sh")],cwd=app,env=env,start_new_session=True)
    old_handlers={}
    def forward(sig,_frame):
        try:os.killpg(proc.pid,sig)
        except ProcessLookupError:pass
    try:
        for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):
            old_handlers[sig]=signal.signal(sig,forward)
        return proc.wait()
    finally:
        for sig,handler in old_handlers.items():signal.signal(sig,handler)

def migration_hashes(manifest):
    rows={}
    for line in manifest.decode("utf-8").splitlines():
        m=re.fullmatch(r"([0-9a-f]{64})  (.+)",line)
        require(m is not None,"SCHEMA_MANIFEST_INVALID")
        digest,raw=m.groups();rel=safe_rel(raw,rooted=False)
        require(rel not in rows,"SCHEMA_MANIFEST_INVALID")
        rows[rel]=digest
    migrations={p:h for p,h in rows.items() if "migrations" in PurePosixPath(p).parts}
    require(bool(migrations),"SCHEMA_MANIFEST_EMPTY")
    return migrations

def installed_manifest(app,current):
    version_key(current)
    # The current release sources and manifest are private to root. Tie the
    # manifest to the running container image label, not a mutable app path.
    for directory in (app,app/"releases",app/"releases"/current):
        st=directory.lstat()
        require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022,"SCHEMA_MANIFEST_DIRECTORY")
    p=app/"releases"/current/"MANIFEST.sha256"
    st=p.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and not st.st_mode&0o022 and st.st_nlink==1 and 0<st.st_size<=MAX_METADATA,"SCHEMA_MANIFEST_FILE")
    data=p.read_bytes()
    actual=subprocess.check_output(["/usr/bin/docker","inspect","-f","{{.Config.Image}} {{.Image}}","mini1c-app-1"],stderr=subprocess.DEVNULL,timeout=10).decode().strip().split()
    require(len(actual)==2 and actual[0]=="mini1c:"+current and re.fullmatch(r"sha256:[0-9a-f]{64}",actual[1]),"SCHEMA_RUNNING_IMAGE_UNCONFIRMED")
    label=subprocess.check_output(["/usr/bin/docker","image","inspect","-f",'{{index .Config.Labels "org.mini1c.release-manifest"}}',actual[1]],stderr=subprocess.DEVNULL,timeout=10).decode().strip()
    require(hmac.compare_digest(label,hashlib.sha256(data).hexdigest()),"SCHEMA_MANIFEST_IMAGE_MISMATCH")
    return data

def same_schema(app,current,candidate):
    try:
        return migration_hashes(installed_manifest(app,current))==migration_hashes((candidate/"MANIFEST.sha256").read_bytes())
    except (OSError,ValueError,TypeError,UnicodeDecodeError,UpdateError,subprocess.SubprocessError):return False

def valid_changes(value):
    return type(value) is list and len(value)<=10 and all(isinstance(item,str) and 1<=len(item)<=160 and item.strip() and item.isprintable() for item in value)

def release_changes(root,v):
    # This file may be absent from older signed packages. Never display mutable
    # GitHub release title/body; these notes are covered by the signed ZIP.
    p=root/"deploy/release/notes.json"
    if not p.exists():return []
    require(p.is_file() and p.stat().st_size<=4096,"RELEASE_NOTES_INVALID")
    try:
        def unique_object(pairs):
            obj={}
            for key,val in pairs:
                require(key not in obj,"RELEASE_NOTES_INVALID");obj[key]=val
            return obj
        data=json.loads(p.read_bytes().decode("utf-8"),object_pairs_hook=unique_object)
        require(type(data) is dict and set(data)=={"version","changes"} and data["version"]==v and valid_changes(data["changes"]),"RELEASE_NOTES_INVALID")
        return data["changes"]
    except (OSError,ValueError,TypeError):raise UpdateError("RELEASE_NOTES_INVALID") from None

def run_update(api,signers,app,state,retry=False,health=local_health,apply=apply_package,check_only=False,progress=None,manual=False,schema_guard=same_schema,check_request_id=None,checked_request_id=None):
    require(not check_only or isinstance(check_request_id,str) and UUID_RE.fullmatch(check_request_id),"CHECK_REQUEST_ID_REQUIRED")
    require(not manual or isinstance(checked_request_id,str) and UUID_RE.fullmatch(checked_request_id),"CHECKED_REQUEST_ID_REQUIRED")
    current=installed(app)
    require(health(app,current),"INSTALLED_HEALTH_UNCONFIRMED")
    status=load_state(state)
    high=max((current,status.get("highest_success",current)),key=version_key)
    # Persist every healthy observation immediately, even when no release is
    # found or the channel fails. A manual rollback cannot erase this floor.
    previous=dict(status)
    approved=status.get("available")
    if check_only:status.pop("available",None)
    status["highest_success"]=high
    failed=status.get("failed",{})
    attempt=max((high,status.get("highest_attempt",high),failed.get("version",high)),key=version_key)
    if version_key(attempt)>version_key(high):
        status["highest_attempt"]=attempt
        # Older state schema stored just "failed"; promote its observed floor.
        require(failed.get("version")==attempt,"STATE_ATTEMPT_LATCH_MISMATCH")
    else:
        status.pop("highest_attempt",None);status.pop("failed",None)
        failed={}
    if status!=previous:save_state(state,status)
    if current!=high:
        print("MINI1C_MANUAL_ROLLBACK_HELD",current,flush=True);return ("held",current,None)
    if manual:
        require(isinstance(approved,dict) and approved.get("from")==current and approved.get("check_request_id")==checked_request_id and type(approved.get("checked")) is int and 0<=time.time()-approved["checked"]<=1800,"FRESH_VERIFIED_CHECK_REQUIRED")
    public=getattr(api,"public_attestation",False) is True
    if public:
        require(status.get("channel_mode")==PUBLIC_MODE and status.get("public_version")==current and isinstance(status.get("public_commit"),str) and COMMIT.fullmatch(status["public_commit"]),"PUBLIC_CHANNEL_ANCHOR_REQUIRED")
    selected=select_release(api.releases(),high,public)
    if selected is None:print("MINI1C_NO_UPDATE",current,flush=True);return ("up_to_date",current,None)
    v,assets=selected
    if manual:require(approved.get("version")==v,"VERIFIED_RELEASE_CHANGED")
    if version_key(v)<version_key(attempt):
        print("MINI1C_ATTEMPT_FLOOR_HELD",v,flush=True);return ("held",current,None)
    if v==attempt and not retry:
        print("MINI1C_FAILED_RELEASE_HELD",v,flush=True);return ("held",current,None)
    guard=getattr(api,"rate_guard",None) if public else None
    # Worst case after discovery: 6 early source checks + 2 repo checks +
    # 6 final source checks. A check-only action also leaves reserve for the
    # likely immediate separately verified apply (17 more REST calls).
    if guard:guard.budget(14+(17 if check_only else 0))
    commit=api.release_source(v,status["public_commit"]) if public else None
    if public and manual:require(approved.get("public_commit")==commit,"VERIFIED_RELEASE_CHANGED")
    if guard:guard.budget(8+(17 if check_only else 0))
    z,s,sig=release_names(v,public)
    checksum=api.asset(assets[s],4096);signature=api.asset(assets[sig],MAX_BUNDLE if public else 16384)
    digest=verify_checksum(checksum,z)
    if manual:require(approved.get("sha256")==digest,"VERIFIED_RELEASE_CHANGED")
    with tempfile.TemporaryDirectory(prefix="download-",dir=state) as d:
        work=Path(d)
        if not public:verify_signature(checksum,signature,signers,work)
        if v==attempt:
            require(retry and failed.get("version")==v and hmac.compare_digest(failed["sha256"],digest) and (not public or failed.get("public_commit")==commit),"FAILED_RELEASE_RETRY_MISMATCH")
        blob=api.asset(assets[z],MAX_ZIP)
        require(hmac.compare_digest(hashlib.sha256(blob).hexdigest(),digest),"OUTER_CHECKSUM_MISMATCH")
        if public:verify_attestation(blob,signature,commit,work)
        root=safe_unpack(blob,work)
        verify_package_target(root,v)
        changes=release_changes(root,v)
        require(installed(app)==current and health(app,current),"INSTALL_STATE_CHANGED")
        if not schema_guard(app,current,root):
            status.pop("available",None);save_state(state,status)
            print("MINI1C_SCHEMA_BRIDGE_REQUIRED",v,flush=True)
            return ("held",current,None)
        if public:
            api.verify_repo()
            require(api.release_source(v,status["public_commit"])==commit,"PUBLIC_RELEASE_CHANGED_BEFORE_INSTALL")
        if check_only:
            # Never authorize a queued apply when the final successful REST
            # reply exhausted the quota, or the remaining budget is too low.
            if guard:guard.budget(17)
            status["available"]={"from":current,"version":v,"sha256":digest,"checked":int(time.time()),"check_request_id":check_request_id,"changes":changes}
            if public:status["available"]["public_commit"]=commit
            save_state(state,status)
            print("MINI1C_VERIFIED_AVAILABLE",v,flush=True)
            return ("available",current,v)
        if progress:progress("applying",current,v)
        # Latch before entrypoint: even sudden termination cannot loop a bad
        # release nightly. Retry only the identical signed next version expressly;
        # a later alpha cannot skip this required predecessor.
        status.pop("available",None)
        status["highest_success"]=high;status["highest_attempt"]=v;status["failed"]={"version":v,"sha256":digest}
        if public:status["failed"]["public_commit"]=commit
        save_state(state,status)
        print("MINI1C_VERIFIED_RELEASE",v,flush=True)
        code=apply(root,app)
        require(code==0,"MINI1C_INSTALLER_FAILED")
        require(installed(app)==v and health(app,v),"MINI1C_INSTALL_HEALTH_UNCONFIRMED")
        status["highest_success"]=v;status.pop("highest_attempt",None);status.pop("failed",None)
        if public:status["public_version"]=v;status["public_commit"]=commit
        save_state(state,status)
        print("MINI1C_UPDATE_OK",v,flush=True)
        return ("updated",v,None)

def root_dir(p):
    st=p.lstat();require(stat.S_ISDIR(st.st_mode) and st.st_uid==0 and stat.S_IMODE(st.st_mode)==0o700,"CONFIG_DIRECTORY_PERMISSIONS")

# The application directory is untrusted at the final /data mount boundary.
# Only fixed data names cross it. Root never executes, follows, or interprets a
# file supplied by the app as code, a command, a path, or a release version.
REQUEST_NAME="update-request.json"
STATUS_NAME="update-status.json"
APP_UID=10001
REQUEST_LIMIT=1024
STATUS_LIMIT=8192
UUID_RE=re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
STATUS_STATES={"checking","available","up_to_date","applying","updated","held","error","ready"}
OPEN_DIR=os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW
OPEN_DATA=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK

def app_data_fd(app):
    # All ancestors up to state/ are root-owned and non-writable by others;
    # walk using directory descriptors, never resolve symlinks.
    require(app.is_absolute(),"APP_PATH_INVALID")
    fd=os.open("/",OPEN_DIR)
    try:
        for part in app.parts[1:]:
            new=os.open(part,OPEN_DIR,dir_fd=fd)
            os.close(fd);fd=new
            st=os.fstat(fd)
            require(st.st_uid==0 and not st.st_mode&0o022,"APP_DIRECTORY_PERMISSIONS")
        new=os.open("state",OPEN_DIR,dir_fd=fd)
        try:
            st=os.fstat(new)
            require(st.st_uid==APP_UID and st.st_gid==APP_UID and stat.S_IMODE(st.st_mode)==0o700,"APP_DATA_DIRECTORY_PERMISSIONS")
        except Exception:
            os.close(new);raise
        return new
    finally:os.close(fd)

def bounded_json(fd,name,uid,limit,mode):
    f=os.open(name,OPEN_DATA,dir_fd=fd)
    try:
        st=os.fstat(f)
        require(stat.S_ISREG(st.st_mode) and st.st_uid==uid and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==mode and 0<st.st_size<=limit,"BRIDGE_FILE_INVALID")
        value=os.read(f,limit+1)
        require(len(value)<=limit and not os.read(f,1),"BRIDGE_FILE_LIMIT")
        def exact_object(pairs):
            result={}
            for k,v in pairs:
                require(k not in result,"BRIDGE_DUPLICATE_FIELD");result[k]=v
            return result
        return json.loads(value.decode("utf-8"),object_pairs_hook=exact_object)
    finally:os.close(f)

def validated_request(fd,name):
    data=bounded_json(fd,name,APP_UID,REQUEST_LIMIT,0o600)
    require(type(data) is dict and data.get("action") in ("check","apply"),"BRIDGE_REQUEST_INVALID")
    expected={"action","request_id"}|({"checked_request_id"} if data["action"]=="apply" else set())
    require(set(data)==expected,"BRIDGE_REQUEST_INVALID")
    for key in expected-{"action"}:
        require(isinstance(data[key],str) and UUID_RE.fullmatch(data[key]),"BRIDGE_REQUEST_INVALID")
    return data

def consume_request(fd,before_claim=None):
    # Mark checking while the original mailbox is still present. Application
    # writers see either the mailbox or root-owned busy status; no legitimate
    # double click can post into the gap while the root worker is networking.
    # Re-read claimed bytes afterward: never execute a changed request.
    claimed=".update-claimed-"+uuid.uuid4().hex
    preview=None
    try:
        initial=os.stat(REQUEST_NAME,dir_fd=fd,follow_symlinks=False)
        if stat.S_ISREG(initial.st_mode) and initial.st_nlink==2:return None # atomic hardlink publication still completing
        if before_claim:
            try:preview=validated_request(fd,REQUEST_NAME)
            except (OSError,UpdateError,ValueError,TypeError):pass # claim/remove malformed mailbox
            if preview:before_claim(preview)
        os.rename(REQUEST_NAME,claimed,src_dir_fd=fd,dst_dir_fd=fd)
    except FileNotFoundError:return None
    try:
        data=validated_request(fd,claimed)
        require(not before_claim or preview==data,"BRIDGE_REQUEST_CHANGED")
        return data
    finally:
        try:os.unlink(claimed,dir_fd=fd)
        except (FileNotFoundError,IsADirectoryError):pass

def timer_enabled():
    try:return subprocess.run(["/usr/bin/systemctl","is-enabled","--quiet","mini1c-update.timer"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5).returncode==0
    except (OSError,subprocess.TimeoutExpired):return False

def publish_status(fd,state,installed_v=None,available_v=None,request=None,auto_enabled=None,changes=None):
    require(state in STATUS_STATES,"BRIDGE_STATUS_INVALID")
    for v in (installed_v,available_v):
        if v is not None:version_key(v)
    require(request is None or isinstance(request,str) and UUID_RE.fullmatch(request),"BRIDGE_STATUS_INVALID")
    changes=changes if state=="available" and changes is not None else []
    require(valid_changes(changes),"BRIDGE_STATUS_INVALID")
    data={"changes":changes,"state":state,"installed":installed_v,"available":available_v,"request_id":request,
          "checked_at":datetime.datetime.fromtimestamp(time.time(),datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00","Z"),
          "auto_enabled":timer_enabled() if auto_enabled is None else bool(auto_enabled),"schedule":"03:00 Asia/Yakutsk"}
    # Advice is optional, tied to one final status, and never an input to
    # the updater. Remove old advice before publishing any new state.
    try:os.unlink(ADVICE_NAME,dir_fd=fd)
    except (FileNotFoundError,IsADirectoryError):pass
    name=".update-status-"+uuid.uuid4().hex
    # Create a new confined file, not any app-selected path. Never follow the
    # status target. The app can suppress status by unlinking its directory
    # entry; it cannot fabricate a uid=0 regular file.
    f=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
    try:
        with os.fdopen(f,"w") as w:
            json.dump(data,w,separators=(",",":"),ensure_ascii=False);w.write("\n");w.flush();os.fchmod(w.fileno(),0o644);os.fsync(w.fileno())
        os.replace(name,STATUS_NAME,src_dir_fd=fd,dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:os.unlink(name,dir_fd=fd)
        except (FileNotFoundError,IsADirectoryError):pass
    return data

def publish_advice(fd,status,error):
    require(isinstance(error,PublicDeferred) and status["state"]=="error" and error.reason in DEFER_REASONS,"PUBLIC_DEFER_INVALID")
    checked=int(datetime.datetime.fromisoformat(status["checked_at"].replace("Z","+00:00")).timestamp())
    require(checked-60<=error.retry_at<=checked+MAX_COOLDOWN+60,"PUBLIC_DEFER_INVALID")
    data={"reason":error.reason,"retry_at":error.retry_at,"request_id":status["request_id"],"checked_at":status["checked_at"],"installed":status["installed"]}
    name=".update-advice-"+uuid.uuid4().hex
    f=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
    try:
        with os.fdopen(f,"w") as w:
            json.dump(data,w,separators=(",",":"));w.write("\n");w.flush();os.fchmod(w.fileno(),0o644);os.fsync(w.fileno())
        os.replace(name,ADVICE_NAME,src_dir_fd=fd,dst_dir_fd=fd);os.fsync(fd)
    finally:
        try:os.unlink(name,dir_fd=fd)
        except (FileNotFoundError,IsADirectoryError):pass

def report_public_defer(fd,app,state,request_id,error):
    # Only typed local errors or exact allowlisted errors, not server text.
    if isinstance(error,PublicDeferred):
        if error.reported:return error
        deferred=error
    elif isinstance(error,UpdateError) and str(error) in {"ATTESTATION_TRUST_ROOT_UNAVAILABLE","PUBLIC_HTTP_429"}:
        reason="ATTESTATION_TRUST_ROOT_UNAVAILABLE" if str(error)=="ATTESTATION_TRUST_ROOT_UNAVAILABLE" else "GITHUB_RATE_LIMITED"
        try:PublicCooldown(state).defer(reason,TUF_COOLDOWN if reason=="ATTESTATION_TRUST_ROOT_UNAVAILABLE" else 300)
        except PublicDeferred as e:deferred=e
    else:return None
    # Any apply whose previously verified check predates the deferred request
    # must be checked anew. Never touch anchor, floor, or failed installer latch.
    discard_available(state)
    status=publish_status(fd,"error",observed_version(app),request=request_id)
    try:publish_advice(fd,status,deferred)
    except OSError:print("MINI1C_UPDATE_ADVICE_UNAVAILABLE",flush=True)
    deferred.reported=True
    return deferred

def status_or_none(fd):
    try:return bounded_json(fd,STATUS_NAME,0,STATUS_LIMIT,0o644)
    except (OSError,UpdateError,ValueError,TypeError):return None

def observed_version(app):
    try:
        v=installed(app)
        return v if local_health(app,v) else None
    except (OSError,UpdateError):return None

def process_bridge(fd,api,signers,app,state,request=None,retry=False):
    request_id=request["request_id"] if request else None
    check_only=bool(request and request["action"]=="check")
    # The published current version is independently checked, never supplied
    # by the request. Failed installer latches are not cleared by the UI.
    publish_status(fd,"checking",observed_version(app),request=request_id)
    try:
        result=run_update(api,signers,app,state,retry=retry,check_only=check_only,
                          progress=lambda phase,current,available:publish_status(fd,phase,current,available,request_id),manual=bool(request and request["action"]=="apply"),check_request_id=request_id if check_only else None,checked_request_id=request.get("checked_request_id") if request else None)
        changes=load_state(state).get("available",{}).get("changes",[]) if result[0]=="available" else []
        publish_status(fd,*result,request=request_id,changes=changes)
        return result
    except Exception as error:
        deferred=report_public_defer(fd,app,state,request_id,error)
        if deferred is not None:raise deferred from None
        publish_status(fd,"error",observed_version(app),request=request_id)
        raise

def public_channel_marker():
    return {"mode":PUBLIC_MODE,"repository":PUBLIC_REPO,"repository_id":PUBLIC_REPO_ID,"owner_id":OWNER_ID,"workflow":PUBLIC_WORKFLOW}

def configured_channel(config,state):
    root_dir(config)
    saved=load_state(state)
    marker=config/PUBLIC_CONFIG
    if marker.exists() or marker.is_symlink() or saved.get("channel_mode")==PUBLIC_MODE:
        try:require(json.loads(only_root_file(marker,4096))==public_channel_marker() and saved.get("channel_mode")==PUBLIC_MODE,"PUBLIC_CHANNEL_CONFIG_INVALID")
        except (OSError,ValueError,TypeError):raise UpdateError("PUBLIC_CHANNEL_CONFIG_INVALID") from None
        api=PublicGitHub(state);api.verify_repo();return api,None
    require("channel_mode" not in saved,"INVALID_CHANNEL_MODE")
    require(PRIVATE_CHANNEL_ENABLED,"PUBLIC_CHANNEL_NOT_ACTIVATED")
    signers=trusted_signers(config)
    api=GitHub(trusted_token(config));api.verify_repo();return api,signers

def activate_public_channel(config,app,state,commit,api=None,health=local_health,manifest_reader=installed_manifest,cli_check=probe_public_verifier):
    # Not reachable from the web API. Explicit root-only mode switch/re-anchor
    # retains the monotonic floor and rejects unresolved installer latches.
    require(isinstance(commit,str) and COMMIT.fullmatch(commit),"PUBLIC_BOOTSTRAP_SHA_INVALID")
    current=installed(app);require(health(app,current),"INSTALLED_HEALTH_UNCONFIRMED")
    api=PublicGitHub(state) if api is None else api;api.verify_repo()
    local=manifest_reader(app,current)
    migration_hashes(local)
    require(hmac.compare_digest(local,api.bootstrap_manifest(commit)),"PUBLIC_BOOTSTRAP_MANIFEST_MISMATCH")
    with tempfile.TemporaryDirectory(prefix="attestation-preflight-",dir=state) as d:cli_check(Path(d))
    old=load_state(state)
    require(version_key(current)>=version_key(old.get("highest_success",current)) and version_key(current)>=version_key(old.get("highest_attempt",current)),"PUBLIC_BOOTSTRAP_BELOW_MONOTONIC_FLOOR")
    marker=config/PUBLIC_CONFIG
    if marker.exists() or marker.is_symlink():
        require(json.loads(only_root_file(marker,4096))==public_channel_marker(),"PUBLIC_CHANNEL_CONFIG_INVALID")
    if old.get("channel_mode")==PUBLIC_MODE and old.get("public_version")==current:
        require(old.get("public_commit")==commit,"PUBLIC_BOOTSTRAP_REANCHOR_SAME_VERSION")
    if old.get("channel_mode")==PUBLIC_MODE and old.get("public_version")!=current:
        require(version_key(current)>version_key(old["public_version"]),"PUBLIC_BOOTSTRAP_REANCHOR_DOWNGRADE")
        api.main_descends(old["public_commit"])
        # Explicit manual bridge can include intervening commits, but the
        # reviewed bootstrap must descend from the previous pinned source.
        comparison=api.get_json("/repos/"+PUBLIC_REPO+"/compare/"+old["public_commit"]+"..."+commit+"?per_page=1")
        require(comparison.get("status")=="ahead" and comparison.get("merge_base_commit",{}).get("sha")==old["public_commit"],"PUBLIC_BOOTSTRAP_REANCHOR_GRAPH")
    require(old.get("channel_mode") in (None,PUBLIC_MODE),"INVALID_CHANNEL_MODE")
    old.update(channel_mode=PUBLIC_MODE,highest_success=current,public_version=current,public_commit=commit)
    for k in ("available","highest_attempt","failed"):old.pop(k,None)
    # State first: interruption before marker write denies either channel, never
    # quietly falls back to private Ed25519. Same-anchor repair can be rerun.
    save_state(state,old)
    if not marker.exists():
        fd,temp=tempfile.mkstemp(prefix=".public-channel-",dir=config)
        try:
            with os.fdopen(fd,"w") as w:json.dump(public_channel_marker(),w);w.write("\n");w.flush();os.fsync(w.fileno())
            os.replace(temp,marker)
            dfd=os.open(config,os.O_DIRECTORY|os.O_RDONLY)
            try:os.fsync(dfd)
            finally:os.close(dfd)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    return current

def verify_public_ready(config,app,state,fd,commit,health=local_health):
    require(isinstance(commit,str) and COMMIT.fullmatch(commit),"PUBLIC_READY_COMMIT_INVALID")
    root_dir(config);root_dir(state)
    current=installed(app);require(health(app,current),"INSTALLED_HEALTH_UNCONFIRMED")
    require(json.loads(only_root_file(config/PUBLIC_CONFIG,4096))==public_channel_marker(),"PUBLIC_CHANNEL_CONFIG_INVALID")
    saved=load_state(state)
    require(saved.get("channel_mode")==PUBLIC_MODE and saved.get("public_commit")==commit and saved.get("public_version")==current and saved.get("highest_success")==current and "failed" not in saved and "highest_attempt" not in saved,"PUBLIC_CHANNEL_ANCHOR_UNCONFIRMED")
    status_data=status_or_none(fd)
    require(isinstance(status_data,dict) and status_data.get("state")=="ready" and status_data.get("installed")==current and status_data.get("available") is None and status_data.get("request_id") is None and status_data.get("auto_enabled") is timer_enabled(),"PUBLIC_CHANNEL_STATUS_UNCONFIRMED")
    return current

def main(argv=None):
    parser=argparse.ArgumentParser()
    parser.add_argument("--check-config",action="store_true")
    parser.add_argument("--config-dir",type=Path,default=CONFIG)
    parser.add_argument("--retry-failed",action="store_true")
    parser.add_argument("--poll-requests",action="store_true")
    parser.add_argument("--initialize-status",action="store_true")
    parser.add_argument("--activate-public",metavar="REVIEWED_INSTALLED_COMMIT")
    parser.add_argument("--verify-public-ready",metavar="REVIEWED_INSTALLED_COMMIT")
    args=parser.parse_args(argv)
    os.umask(0o077)
    fd=None;request=None
    try:
        require(os.geteuid()==0,"ROOT_REQUIRED")
        require(args.check_config or args.config_dir==CONFIG,"CONFIG_OVERRIDE_DENIED")
        require(sum((args.check_config,args.retry_failed,args.poll_requests,args.initialize_status,bool(args.activate_public),bool(args.verify_public_ready)))<=1,"MODE_CONFLICT")
        if args.check_config:
            require(PRIVATE_CHANNEL_ENABLED,"PRIVATE_CHANNEL_NOT_IN_PUBLIC_BUILD")
            root_dir(args.config_dir);trusted_signers(args.config_dir)
            api=GitHub(trusted_token(args.config_dir));api.verify_repo();api.releases()
            print("MINI1C_CHANNEL_READ_ACCESS_OK");return 0
        STATE.mkdir(mode=0o700,parents=True,exist_ok=True);root_dir(STATE)
        lockfd=os.open(LOCK,os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
        with os.fdopen(lockfd,"a") as lock:
            st=os.fstat(lock.fileno());require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600,"LOCK_PERMISSIONS")
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                print("MINI1C_UPDATE_ALREADY_RUNNING",flush=True)
                # Normal timer/poll contention is an expected harmless no-op.
                # Explicit activation/verification/initialization must not be
                # reported successful without acquiring the updater lock.
                return 1 if args.activate_public or args.initialize_status or args.verify_public_ready else 0
            fd=app_data_fd(APP)
            if args.activate_public:
                root_dir(CONFIG)
                try:current=activate_public_channel(CONFIG,APP,STATE,args.activate_public)
                except UpdateError as error:
                    deferred=report_public_defer(fd,APP,STATE,None,error)
                    if deferred is not None:raise deferred from None
                    raise
                # A pending app request from old trust mode must not be replayed.
                try:consume_request(fd)
                except (OSError,UpdateError,ValueError,TypeError):pass
                publish_status(fd,"ready",current)
                print("MINI1C_PUBLIC_CHANNEL_READY",current,flush=True)
                return 0
            if args.verify_public_ready:
                current=verify_public_ready(CONFIG,APP,STATE,fd,args.verify_public_ready)
                print("MINI1C_PUBLIC_READY_CONFIRMED",current,flush=True)
                return 0
            if args.initialize_status:
                v=observed_version(APP);require(v is not None,"INSTALLED_HEALTH_UNCONFIRMED")
                migration_hashes(installed_manifest(APP,v))
                publish_status(fd,"ready",v)
                print("MINI1C_STATUS_READY",v,flush=True);return 0
            if args.poll_requests:
                try:request=consume_request(fd,lambda req:publish_status(fd,"checking",observed_version(APP),request=req["request_id"]))
                except (OSError,UpdateError,ValueError,TypeError):
                    publish_status(fd,"error",observed_version(APP))
                    raise UpdateError("BRIDGE_REQUEST_INVALID") from None
                if request is None:
                    # No network IO or root installer on ordinary idle polls.
                    # A crash while holding the shared lock cannot leave the UI
                    # forever showing "applying"; the pre-entry latch remains.
                    old=status_or_none(fd)
                    if isinstance(old,dict) and old.get("state") in ("checking","applying"):
                        rid=old.get("request_id")
                        if not isinstance(rid,str) or not UUID_RE.fullmatch(rid):rid=None
                        publish_status(fd,"error",observed_version(APP),request=rid)
                    return 0
            try:
                api,signers=configured_channel(CONFIG,STATE)
                process_bridge(fd,api,signers,APP,STATE,request,retry=args.retry_failed)
            except Exception as error:
                # Configuration/network failures may occur before process_bridge.
                rid=request["request_id"] if request else None
                deferred=report_public_defer(fd,APP,STATE,rid,error)
                if deferred is not None:raise deferred from None
                old=status_or_none(fd)
                if not isinstance(old,dict) or old.get("state")!="error" or old.get("request_id")!=rid:
                    publish_status(fd,"error",observed_version(APP),request=rid)
                raise
        return 0
    except UpdateError as e:
        print("MINI1C_UPDATE_ERROR",str(e),file=sys.stderr,flush=True);return 1
    except Exception:
        print("MINI1C_UPDATE_ERROR LOCAL_OR_REMOTE_FAILURE",file=sys.stderr,flush=True);return 1
    finally:
        if fd is not None:os.close(fd)
if __name__=="__main__":sys.exit(main())
