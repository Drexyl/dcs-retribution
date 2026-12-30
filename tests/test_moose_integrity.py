"""Guards the rule that the bundled MOOSE is never edited.

Changes to MOOSE behaviour belong in our own plugin scripts, as subclasses or
wrappers. Moose.lua may only be replaced whole with an unmodified upstream build. When
doing that, update both constants from the new build in
https://github.com/FlightControl-Master/MOOSE_INCLUDE
(Moose_Include_Static/Moose_.lua, develop branch); `git rev-parse <commit>:<path>`
there gives the blob id.
"""

import hashlib
from pathlib import Path

MOOSE_PATH = Path(__file__).parents[1] / "resources/plugins/base/Moose.lua"

#: The MOOSE commit the build was made from, as recorded on its first line.
MOOSE_COMMIT = "312be6b66962abaf78aa675547876f6aa3bb35d0"

#: Git blob id of the upstream build (MOOSE_INCLUDE commit 2eb6a3ae2d).
MOOSE_BLOB_ID = "5e0fbf079f4d7088ef307508b9dffdd57f3ec71f"


def test_moose_is_an_unmodified_upstream_build() -> None:
    # Git may check the file out with CRLF line endings on Windows. Upstream uses LF.
    content = MOOSE_PATH.read_bytes().replace(b"\r\n", b"\n")
    blob_id = hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest()

    assert MOOSE_COMMIT in content.split(b"\n", 1)[0].decode()
    assert blob_id == MOOSE_BLOB_ID, (
        "Moose.lua differs from the recorded upstream build. Do not edit it: put "
        "changes in our own plugin scripts."
    )
