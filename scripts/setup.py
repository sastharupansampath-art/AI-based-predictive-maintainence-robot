import hashlib
import os
import secrets
from base64 import b64encode
from pathlib import Path


def hashed(password):
    salt = os.urandom(12)
    key = hashlib.pbkdf2_hmac("sha512", password.encode(), salt, 101, 64)
    return "$7$101$" + b64encode(salt).decode() + "$" + b64encode(key).decode()


os.umask(0o077)
if Path("config/mqtt/users.passwd").exists():
    raise FileExistsError("Broker file exists, restore the matching environment first")
with (
    open(".env", "x", newline="\n") as env,
    open("config/mqtt/users.passwd", "x", newline="\n") as broker,
):
    for name in ["operator", "viewer", "api", "gateway"]:
        key = secrets.token_urlsafe(32)
        print(f"PM_{name.upper()}={key}", file=env)
        if name in ("api", "gateway"):
            print(f"{name}:{hashed(key)}", file=broker)
Path("config/mqtt/users.passwd").chmod(0o644)
Path("config/mqtt").chmod(0o755)
for f in ("acl", "mosquitto.conf"):
    (Path("config/mqtt") / f).chmod(0o644)
