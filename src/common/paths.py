"""Open, list, read and write files the same way on a laptop and on GCS.

Why this exists: `data_root` is a local folder in the trial run
(`data/trial`) and a bucket in the cloud run (`gs://...`). The `fsspec`
library gives both the same file interface and picks the right backend from
the start of the path (no prefix = local disk, `gs://` = Google Cloud
Storage through `gcsfs`). If every script goes through the functions below,
moving to the cloud changes the config file and nothing else.
"""

from typing import IO

import fsspec
import pandas as pd

from src.common.config import Config


def data_path(cfg: Config, *parts: str) -> str:
    """Build a path under data_root, e.g. data_path(cfg, "raw", "sec", "x.parquet").

    Joined with "/" by hand rather than os.path.join, because bucket paths
    always use "/" whatever the operating system.
    """
    return "/".join([cfg.data_root.rstrip("/"), *parts])


def open_file(path: str, mode: str = "rb") -> IO:
    """Open a local or gs:// file. Use it in a `with` block, like built-in open().

    When writing, the parent folder is created first. A local disk needs
    that; a bucket has no real folders, so there the call does nothing.
    """
    fs, fs_path = fsspec.core.url_to_fs(path)
    if "w" in mode or "a" in mode:
        fs.makedirs(fs._parent(fs_path), exist_ok=True)
    return fs.open(fs_path, mode)


def list_files(pattern: str) -> list[str]:
    """Return the sorted paths matching a glob pattern such as ".../labels/*.parquet".

    Sorted so that every run processes files in the same order. Each returned
    path keeps its protocol prefix, so it can go straight back into open_file.
    """
    fs, fs_pattern = fsspec.core.url_to_fs(pattern)
    return sorted(fs.unstrip_protocol(match) for match in fs.glob(fs_pattern))


def read_parquet(path: str) -> pd.DataFrame:
    """Read one Parquet file into a pandas DataFrame."""
    with open_file(path, "rb") as f:
        return pd.read_parquet(f)


def write_parquet(df: pd.DataFrame, path: str) -> None:
    """Write a DataFrame to one Parquet file, without the pandas row index.

    The index is dropped because it is only a row counter; any column that
    matters should be a real, named column.
    """
    with open_file(path, "wb") as f:
        df.to_parquet(f, index=False)
