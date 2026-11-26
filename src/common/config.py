"""Load the project settings from a YAML file into typed, read-only objects.

Why this exists: the same scripts must run on a laptop (trial run) and on
Google Cloud (full run). Everything that differs between the two lives in
`config/trial.yaml` and `config/cloud.yaml`, and the environment variable
CAPEX_CONFIG says which file to use. No script hard-codes a path, a URL or
a tuning number.

Why dataclasses instead of a plain dict: `cfg.sec.max_rps` is checked by the
editor and fails loudly on a typo, while `cfg["sec"]["max_rps"]` is only
checked when that line runs. The classes are frozen (read-only) so no script
can change a setting halfway through a run.

A key that is missing from the YAML, or an extra key the code does not know,
raises a TypeError when the file is loaded. That is deliberate: there are no
default values, so a run can never silently use a setting nobody chose.
"""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

CONFIG_ENV_VAR = "CAPEX_CONFIG"
WRDS_USER_ENV_VAR = "WRDS_USER"

# config.py sits at <repo>/src/common/config.py, so the repo is two folders up.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "trial.yaml"
CLOUD_CONFIG_PATH = PROJECT_ROOT / "config" / "cloud.yaml"
PGPASS_PATH = Path.home() / ".pgpass"


@dataclass(frozen=True)
class SampleConfig:
    # None means "no random draw: the run covers every study firm" (cloud run).
    n_random_firms: int | None
    random_seed: int
    min_market_cap_usd_millions: float
    # ISO date (YYYY-MM-DD) of the trading day on which market cap is measured.
    market_cap_date: str


@dataclass(frozen=True)
class SparkConfig:
    # Where Spark runs, e.g. "local[4]" = inside this process on 4 CPU cores.
    # None means "do not choose": a Dataproc cluster tells the job itself.
    master: str | None
    # Memory for the driver's Java process, e.g. "6g". None for the same reason.
    driver_memory: str | None
    # How many pieces Spark cuts the data into for parallel work.
    shuffle_partitions: int
    # The three settings below size one "executor", the Java process on a
    # cluster machine that runs the tasks. On a laptop (local[N]) there are no
    # separate executors, so all three are None there. config/cloud.yaml
    # explains the numbers.
    #
    # Tasks one executor runs at the same time. Each running task of a Python
    # UDF has a Python worker process of its own.
    executor_cores: int | None
    # The executor's Java heap (the JVM's -Xmx), e.g. "2048m".
    executor_memory: str | None
    # Memory the executor needs outside the Java heap, e.g. "1229m": the
    # JVM's own non-heap memory plus the Python workers. The cluster manager
    # (YARN) reserves executor_memory + executor_memory_overhead per executor.
    executor_memory_overhead: str | None


@dataclass(frozen=True)
class LabellerConfig:
    """One LLM server that labels the units of one source (sec or call).

    Each source has its own labeller because the two sources have different
    licences: SEC filings are public, but earnings-call text is licensed from
    WRDS and may never leave machines we run ourselves.
    """

    # The server's OpenAI-compatible address, e.g. Ollama's or the OpenAI API's.
    base_url: str
    model: str
    # Name of the environment variable that holds the API key, never the key
    # itself. None for a server we run ourselves, which needs no key.
    api_key_env: str | None
    # Requests in flight at once. A GPU batches many; a hosted API limits how
    # many it accepts per minute.
    max_concurrent_requests: int
    # 0 = always pick the most likely token, so labels are repeatable. None =
    # leave the field out of the request, for a model that accepts only its
    # own fixed temperature and rejects any other value.
    temperature: float | None
    # Name of the request field that caps the reply length. The OpenAI API
    # accepts only "max_completion_tokens"; Ollama knows only "max_tokens".
    max_tokens_field: str
    # Extra fields added to every request body, for settings that servers
    # spell differently (today: turning off the model's thinking mode).
    # Keeping them here means the code never asks which server it talks to.
    request_extras: dict
    # Whether this labeller may be sent WRDS (earnings-call) text. The WRDS
    # licence forbids sending it to any hosted model, so only a server we run
    # ourselves may say true. label_units.py refuses to send call units to a
    # labeller that says false, before any request leaves the machine.
    may_receive_wrds: bool
    # Whether to check at start-up that the server really reads prompts as
    # long as context_length (see label_units.check_context_window). Needed
    # for Ollama, which silently cuts longer prompts; a hosted API's window is
    # fixed and far larger, so there is no server setting to check.
    check_context_window: bool
    # The most tokens the account may have waiting in OpenAI's Batch API for
    # this model at one time ("enqueued tokens"). label_units_batch.py keeps
    # its batches under it. None for a labeller that never uses the Batch
    # API, which then refuses to build a batch for it.
    batch_max_enqueued_tokens: int | None


@dataclass(frozen=True)
class LabellersConfig:
    """One labeller per unit source. The field names are the source names of build_units.py."""

    sec: LabellerConfig
    call: LabellerConfig


@dataclass(frozen=True)
class LlmConfig:
    # Tokens the model can read in one request; checked at start-up for the
    # labellers that set check_context_window.
    context_length: int
    # Longest text the LLM reads at once, in characters: one SEC passage or one
    # piece of a call speaker turn. Shared by src/spark/extract_ai_passages.py
    # and src/llm/build_units.py, so both sources are cut to the same size.
    unit_char_cap: int
    # Most tokens the model may write for one label. A reply cut off at this
    # limit is not valid JSON, so it is retried and then recorded as an error.
    max_completion_tokens: int
    # How many labels src/llm/label_units.py collects before it saves a file.
    # A crash loses at most this many labels.
    labels_per_file: int
    labellers: LabellersConfig

    def labeller(self, name: str) -> LabellerConfig:
        """Return the labeller of one source by its name, e.g. "sec"."""
        return getattr(self.labellers, name)


def llm_config(raw: dict) -> LlmConfig:
    """Build the llm section, whose labellers are one level deeper than the other settings."""
    labellers = {name: LabellerConfig(**settings) for name, settings in raw["labellers"].items()}
    return LlmConfig(**{**raw, "labellers": LabellersConfig(**labellers)})


@dataclass(frozen=True)
class SecConfig:
    user_agent: str
    max_rps: int
    download_threads: int
    # Filings filed from 1 January of first_year to 31 December of last_year.
    first_year: int
    last_year: int


@dataclass(frozen=True)
class WrdsConfig:
    host: str
    port: int
    dbname: str
    # ISO date (YYYY-MM-DD). No WRDS pull asks for data dated before this day.
    start_date: str
    # Months as YYYY-MM. Earnings calls held from the first to the last of
    # these months are pulled, both included (src/ingest/wrds_calls.py).
    calls_first_month: str
    calls_last_month: str
    # Calendar years. The lender data for question 3 (capex surprises, CDS and
    # bond trades) is pulled from 1 January of the first to 31 December of the
    # last (src/ingest/wrds_lenders.py).
    lenders_first_year: int
    lenders_last_year: int


@dataclass(frozen=True)
class Config:
    data_root: str
    # Folder of the public result tables and figures, relative to the repo's
    # root: "results/trial" for the trial run and "results" for the cloud run.
    # Scripts read it through results_path() in src/common/paths.py.
    results_dir: str
    sample: SampleConfig
    big_tech_tickers: tuple[str, ...]
    spark: SparkConfig
    llm: LlmConfig
    sec: SecConfig
    wrds: WrdsConfig


def selected_config_path() -> Path:
    """Return the config file named by CAPEX_CONFIG, or the trial file if unset."""
    return Path(os.environ.get(CONFIG_ENV_VAR, DEFAULT_CONFIG_PATH))


def load_config(path: Path | None = None) -> Config:
    """Read one YAML settings file and return it as a Config object."""
    with open(path or selected_config_path()) as f:
        raw = yaml.safe_load(f)

    # Each sub-dict is unpacked into its dataclass. A missing or unknown key
    # makes the dataclass constructor raise, which is the validation we want.
    return Config(
        data_root=raw.pop("data_root"),
        results_dir=raw.pop("results_dir"),
        sample=SampleConfig(**raw.pop("sample")),
        # A tuple, not a list, so the frozen Config cannot be changed in place.
        big_tech_tickers=tuple(raw.pop("big_tech_tickers")),
        spark=SparkConfig(**raw.pop("spark")),
        llm=llm_config(raw.pop("llm")),
        sec=SecConfig(**raw.pop("sec")),
        wrds=WrdsConfig(**raw.pop("wrds")),
        # Whatever is left is a key the code does not know. Passing it on
        # makes Config raise instead of ignoring it.
        **raw,
    )


def wrds_username(wrds: WrdsConfig, pgpass_path: Path = PGPASS_PATH) -> str:
    """Return the WRDS username from WRDS_USER, or else from ~/.pgpass.

    Credentials are personal, so they stay out of the config files and out of
    git. `~/.pgpass` is PostgreSQL's own password file, one login per line:
    `host:port:dbname:username:password`. PostgreSQL looks up the password
    there by itself, but it does not look up the username, so we read it here.
    """
    if WRDS_USER_ENV_VAR in os.environ:
        return os.environ[WRDS_USER_ENV_VAR]

    wanted_server = [wrds.host, str(wrds.port), wrds.dbname]
    for line in pgpass_path.read_text().splitlines():
        fields = line.split(":")
        if fields[:3] == wanted_server:
            return fields[3]
    raise LookupError(
        f"No WRDS username: set {WRDS_USER_ENV_VAR} or add a line for "
        f"{':'.join(wanted_server)} to {pgpass_path}"
    )
