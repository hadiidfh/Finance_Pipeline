"""Replace a folder as a whole: a reader finds the old files or the new files, never a mixture (TSK-12)."""

import shutil
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def replace_folder(target: Path) -> Iterator[Path]:
    """Give an empty folder beside `target`. It takes the place of `target` when the block ends without an error.

    The folder above `target` must be on the same disk and writable, because the swap is two changes of a name.
    """
    unfinished, old = target.with_name(f"{target.name}.unfinished"), target.with_name(f"{target.name}.old")
    _repair(target, unfinished, old)
    unfinished.mkdir(parents=True)
    yield unfinished
    if target.exists():
        target.rename(old)
    try:
        unfinished.rename(target)
    except BaseException:
        if old.exists():
            old.rename(target)
        raise
    shutil.rmtree(old, ignore_errors=True)


def _repair(target: Path, unfinished: Path, old: Path) -> None:
    """Clean up after a run that was stopped, for example by a restart of the server."""
    if unfinished.exists():
        shutil.rmtree(unfinished)
    if not old.exists():
        return
    # A setup script may have made the folder again, still empty. The old files are the last good ones then.
    if target.exists() and not any(target.iterdir()):
        target.rmdir()
    if target.exists():
        shutil.rmtree(old)
    else:
        old.rename(target)
