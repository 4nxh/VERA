"""Face-match module — Module 5 (optional, per SIH26188 spec).

This module is intentionally a stub for the initial submission.

Rationale
---------
The ``face_recognition`` library depends on dlib, which requires a native
C++ build toolchain.  On Windows in a hackathon environment this dependency
is non-trivial to satisfy reliably.  The spec explicitly marks this module
as "build last, only if time allows."

Interface contract
------------------
``match_faces(document_image_path, selfie_image_path)`` must always return
a dict with at least the keys shown below, regardless of implementation
state.  Calling code in main.py checks ``result["implemented"]`` before
including the face-match score in the aggregate risk calculation.

Activation
----------
To activate this module:
1.  Install dlib (pre-built wheel or from source):
        pip install dlib
2.  Install face_recognition:
        pip install face_recognition
3.  Replace the body of ``match_faces`` with the real implementation
    (face_recognition.load_image_file + face_encodings + face_distance).
4.  Change ``implemented`` to True in the return dict.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


def match_faces(
    document_image_path: str,
    selfie_image_path: str,
) -> dict[str, Any]:
    """Compare a face in a document photo against a live selfie.

    Parameters
    ----------
    document_image_path:
        Absolute path to the scanned/uploaded identity document image.
    selfie_image_path:
        Absolute path to the live-capture selfie image.

    Returns
    -------
    dict with keys:
        implemented  – bool  (False until dlib is wired in)
        match        – bool | None
        distance     – float | None  (lower = more similar; threshold ~0.6)
        confidence   – float | None  (1 - distance, normalised to 0-1)
        verdict      – plain-English summary
    """
    logger.info(
        "face_match called for document=%r selfie=%r — module is a stub.",
        document_image_path,
        selfie_image_path,
    )
    return {
        "implemented": False,
        "match": None,
        "distance": None,
        "confidence": None,
        "verdict": (
            "Face match module not yet activated.  "
            "Install dlib + face_recognition and implement this stub to enable Module 5."
        ),
    }
