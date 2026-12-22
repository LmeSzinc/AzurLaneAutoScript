import os
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


class cached_property(Generic[T]):
    """
    cached-property from https://github.com/pydanny/cached-property
    Add typing support

    A property that is only computed once per instance and then replaces itself
    with an ordinary attribute. Deleting the attribute resets the property.
    Source: https://github.com/bottlepy/bottle/commit/fa7733e075da0d790d809aa3d2f53071897e6f76
    """

    def __init__(self, func: Callable[..., T]):
        self.func = func

    def __get__(self, obj, cls) -> T:
        if obj is None:
            return self

        value = obj.__dict__[self.func.__name__] = self.func(obj)
        return value


def iter_folder(folder, is_dir=False, ext=None):
    """
    Args:
        folder (str):
        is_dir (bool): True to iter directories only
        ext (str): File extension, such as `.yaml`

    Yields:
        str: Absolute path of files
    """
    try:
        entries = os.scandir(folder)
    except (FileNotFoundError, NotADirectoryError):
        return
    # os.scandir() holds an OS level directory handle,
    # close it even if the consumer stops iterating early
    with entries:
        for entry in entries:
            if is_dir:
                # Iter folders
                try:
                    if entry.is_dir():
                        yield entry.path.replace('\\\\', '/').replace('\\', '/')
                except FileNotFoundError:
                    continue
            elif ext is not None:
                # Iter files with given extension (directory not included)
                _, extension = os.path.splitext(entry.name)
                if extension != ext:
                    continue
                try:
                    if not entry.is_dir():
                        yield entry.path.replace('\\\\', '/').replace('\\', '/')
                except FileNotFoundError:
                    continue
            else:
                yield entry.path.replace('\\\\', '/').replace('\\', '/')


def iter_entry(root, recursive=False, follow_symlinks=False):
    """
    Iter DirEntry objects in folder with good performance

    This yields the actual DirEntry objects from os.scandir(), which can be
    more efficient than yielding paths since DirEntry caches filesystem info.
    You can then call entry.path, entry.name, entry.is_file(), entry.is_dir(),
    entry.stat(), etc. on the results without additional filesystem calls.

    Args:
        root (str): Root directory to iterate
        recursive (bool): True to recursively traverse subdirectories
        follow_symlinks (bool): True to follow symlinks

    Yields:
        os.DirEntry: Directory entry object with cached filesystem info
    """
    try:
        entries = os.scandir(root)
    except (FileNotFoundError, NotADirectoryError):
        return
    # os.scandir() holds an OS level directory handle,
    # close it even if the consumer stops iterating early
    with entries:
        if recursive:
            for entry in entries:
                # Yield the entry itself
                yield entry
                # Recurse into subdirectories
                try:
                    is_dir = entry.is_dir(follow_symlinks=follow_symlinks)
                except FileNotFoundError:
                    continue
                if is_dir:
                    yield from iter_entry(entry.path, recursive, follow_symlinks)
        else:
            # Yield the entry itself
            yield from entries
