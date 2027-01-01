"""Remove private content from texts before they are logged or stored (NFR-03, BRL-07)."""

import os
import re

SECRET_VARIABLES = ("BLS_API_KEY", "CRP_S3_ACCESS_KEY", "CRP_S3_SECRET_KEY")

# Any digit after the Q: an identifier with a mistake can still belong to a real loan.
_LOAN_ID = re.compile(r"[FA]\d{2}Q\d{8}")
# A source line has 31 or 35 fields. Five separators in a row of text are enough to recognize a part of one.
_SOURCE_LINE = re.compile(r"[^\n|]*(?:\|[^\n|]*){5,}")
# Spark quotes the value that it could not convert, for example: The value '...' of the type "STRING" cannot be cast.
_SPARK_VALUE = re.compile(r"(?i)(the value )(?:'[^'\n]*'|\"[^\"\n]*\"|\S+)")
_MAX_LENGTH = 500


def mask(text: str) -> str:
    """Return the text without loan IDs, source lines, quoted values and keys."""
    for name in SECRET_VARIABLES:
        secret = os.environ.get(name)
        if secret:
            text = text.replace(secret, "<key>")
    text = _SOURCE_LINE.sub("<source line>", text)
    text = _LOAN_ID.sub("<loan id>", text)
    return _SPARK_VALUE.sub(r"\1<value>", text)


def mask_error(error: BaseException) -> str:
    """Return one short masked line that names the error."""
    first_lines = " ".join(line.strip() for line in str(error).splitlines()[:3] if line.strip())
    # The name of the error stays readable, also when the text holds a source line.
    return f"{type(error).__name__}: {mask(first_lines)}"[:_MAX_LENGTH]
