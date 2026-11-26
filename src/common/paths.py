"""Open, list, read and write files the same way on a laptop and on GCS.

Why this exists: `data_root` is a local folder in the trial run
(`data/trial`) and a bucket in the cloud run (`gs://...`). The `fsspec`
library gives both the same file interface and picks the right backend from
the start of the path (no prefix = local disk, `gs://` = Google Cloud
Storage through `gcsfs`). If every script goes through the functions below,
moving to the cloud changes the config file and nothing else.
"""

from pathlib import Path
from typing import IO

import fsspec
import pandas as pd

from src.common.config import PROJECT_ROOT, Config


def data_path(cfg: Config, *parts: str) -> str:
    """Build a path under data_root, e.g. data_path(cfg, "raw", "sec", "x.parquet").

    Joined with "/" by hand rather than os.path.join, because bucket paths
    always use "/" whatever the operating system.
    """
    return "/".join([cfg.data_root.rstrip("/"), *parts])


def results_path(cfg: Config, *parts: str) -> Path:
    """Build a path under the run's public results folder, e.g. results_path(cfg, "q2_main.csv").

    The folder comes from the config (results_dir), not from a constant,
    because the trial run and the cloud run write files of the same names:
    the trial's go to results/trial/ and the cloud's to results/, so
    rerunning one never overwrites the other. Unlike data_root this is
    always a folder inside the repo, never a bucket, so a Path is returned.
    """
    return PROJECT_ROOT.joinpath(cfg.results_dir, *parts)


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


def read_parquet(path: str, columns: list[str] | None = None) -> pd.DataFrame:
    """Read one Parquet file into a pandas DataFrame.

    `columns` names the columns to load; None loads them all. Parquet stores
    each column separately, so asking for two small columns skips the rest of
    the file. That matters for the SEC files, where one column holds whole
    filings.
    """
    with open_file(path, "rb") as f:
        return pd.read_parquet(f, columns=columns)


def read_parquet_files(pattern: str, columns: list[str] | None = None) -> pd.DataFrame:
    """Read every Parquet file matching a glob pattern into one DataFrame.

    For tables saved as many files: a Spark output folder (one part-NNNNN
    file per task) or the month files of the call passages. The files are
    read in sorted order (see list_files), so the rows come out in the same
    order on every run.
    """
    return pd.concat(
        [read_parquet(path, columns) for path in list_files(pattern)], ignore_index=True
    )


def write_parquet(df: pd.DataFrame, path: str) -> None:
    """Write a DataFrame to one Parquet file, without the pandas row index.

    The index is dropped because it is only a row counter; any column that
    matters should be a real, named column.
    """
    with open_file(path, "wb") as f:
        df.to_parquet(f, index=False)


def read_csv(path: str, **options) -> pd.DataFrame:
    """Read one local or gs:// CSV file. `options` go straight to pandas.read_csv.

    Used for the hand-labelling sheets and answers. Those of earnings calls
    live under data_root (the private bucket in the cloud run), so they are
    opened through open_file like every other data file.
    """
    with open_file(str(path), "r") as f:
        return pd.read_csv(f, **options)


def write_csv(df: pd.DataFrame, path: str) -> None:
    """Write a DataFrame to one local or gs:// CSV file, without the pandas row index."""
    with open_file(str(path), "w") as f:
        df.to_csv(f, index=False)


def write_text(text: str, path: str) -> None:
    """Write a string to one local or gs:// text file (e.g. an HTML labelling form)."""
    with open_file(str(path), "w") as f:
        f.write(text)


def is_under_folder(path: str, folder: str) -> bool:
    """Say whether `path` lies inside `folder`. Both are local paths or both are URLs such as gs://.

    Used to check that a file holding WRDS text is about to be written under
    data_root and nowhere else. A URL is compared as text, since a bucket has
    no "..", links or relative paths. A local path is first made absolute, so
    "data/trial/x" and "/home/me/repo/data/trial/x" count as the same place.
    """
    if "://" in path or "://" in folder:
        return path.startswith(folder.rstrip("/") + "/")
    return Path(path).resolve().is_relative_to(Path(folder).resolve())


def move_file(source: str, destination: str) -> None:
    """Rename a file. Both paths must be in the same place (local disk or one bucket).

    On a local disk a rename is atomic: other programs see either the old
    name or the new one, never a half-moved file. A bucket has no rename, so
    there fsspec copies the object and then deletes the original.
    """
    fs, source_path = fsspec.core.url_to_fs(source)
    fs.mv(source_path, fs._strip_protocol(destination))
