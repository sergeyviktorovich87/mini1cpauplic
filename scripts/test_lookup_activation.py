"""Network-free preflight for the existing proxy owner activation script."""
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

source=Path(__file__).resolve().parents[1]/"deploy/lookup/activate-existing.sh"
subprocess.run(["bash","-n",str(source)],check=True)
raw=source.read_text()
needle="python3 - <<'PY2'\n"
assert raw.count(needle)==1
code=raw.split(needle,1)[1].split("\nPY2\n",1)[0]
with tempfile.TemporaryDirectory() as d:
    env=Path(d)/"mini.env"
    for old,new in [
        (b'MINI_HOST=example.invalid\nSECRET_KEY=synthetic-secret',b'MINI_HOST=example.invalid\nSECRET_KEY=synthetic-secret\nMINI_INN_LOOKUP_ENABLED=1\n'),
        (b'MINI_INN_LOOKUP_ENABLED=0\nKEEP=1\n',b'MINI_INN_LOOKUP_ENABLED=1\nKEEP=1\n'),
        (b'MINI_INN_LOOKUP_ENABLED=1\nKEEP=1\n',b'MINI_INN_LOOKUP_ENABLED=1\nKEEP=1\n')]:
        env.write_bytes(old);env.chmod(0o600)
        result=subprocess.run([sys.executable,"-c",code],cwd=d,capture_output=True)
        assert result.returncode==0,result.stderr
        assert env.read_bytes()==new
        assert stat.S_IMODE(env.stat().st_mode)==0o600 and env.stat().st_uid==os.getuid()
        assert b"synthetic-secret" not in result.stdout+result.stderr
    for invalid in [b"MINI_INN_LOOKUP_ENABLED=0\nMINI_INN_LOOKUP_ENABLED=1\n",b"export MINI_INN_LOOKUP_ENABLED=0\n",b"MINI_INN_LOOKUP_ENABLED=maybe\n",b" MINI_INN_LOOKUP_ENABLED=0\n"]:
        env.write_bytes(invalid)
        result=subprocess.run([sys.executable,"-c",code],cwd=d,capture_output=True)
        assert result.returncode!=0 and env.read_bytes()==invalid
print("MINI_LOOKUP_ACTIVATION_ENV_OK synthetic update, mode/owner, duplicate/ambiguous fail closed, no output of secrets")
