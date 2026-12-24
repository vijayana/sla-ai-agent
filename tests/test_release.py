"""LL-28 release: settings from the environment, Docker files, release workflow (no Ollama, no Docker)."""
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import config

ROOT = Path(__file__).parent.parent


# --- Settings from the environment ----------------------------------------------------------------

def test_defaults_are_unchanged_on_the_mac():
    assert config.ollama_url({}) == "http://localhost:11434"
    assert config.data_path("llm_log.db", {}) == "llm_log.db"


@pytest.mark.parametrize("value,expected", [
    ("http://host.docker.internal:11434", "http://host.docker.internal:11434"),
    ("http://host.docker.internal:11434/", "http://host.docker.internal:11434"),
    ("10.0.0.5:11434", "http://10.0.0.5:11434"),
    ("", "http://localhost:11434"),
])
def test_ollama_url_from_ollama_host(value, expected):
    assert config.ollama_url({"OLLAMA_HOST": value}) == expected


def test_data_path_uses_sla_data_dir():
    assert config.data_path("feedback.db", {"SLA_DATA_DIR": "/data"}) == "/data/feedback.db"


def test_version_from_env_else_version_file():
    assert config.app_version({"APP_VERSION": "1.2.3"}) == "1.2.3"
    assert config.app_version({}) == (ROOT / "VERSION").read_text().strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", config.app_version({}))


def _in_fresh_python(code, **env):
    """Run code in a new interpreter, so module-level settings are read from this environment."""
    clean = {k: v for k, v in os.environ.items() if k not in {"OLLAMA_HOST", "SLA_DATA_DIR", "APP_VERSION"}}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**clean, **env},
                         capture_output=True, text=True, check=True)
    return out.stdout.split()


def test_one_variable_moves_both_the_ollama_library_and_the_requests_calls():
    lib, ours = _in_fresh_python("import ollama, config; print(ollama._client._client.base_url, config.OLLAMA_URL)",
                                 OLLAMA_HOST="http://host.docker.internal:11434")
    assert lib == ours == "http://host.docker.internal:11434"


def test_every_app_database_moves_to_the_data_folder(tmp_path):
    paths = _in_fresh_python("import llm_log, llm_cache, feedback; "
                             "print(llm_log.LOG_DB, llm_cache.CACHE_DB, feedback.FEEDBACK_DB)",
                             SLA_DATA_DIR=str(tmp_path))
    assert [Path(p).parent for p in paths] == [tmp_path] * 3
    assert [Path(p).name for p in paths] == ["llm_log.db", "llm_cache.db", "feedback.db"]


def test_without_settings_the_databases_stay_where_they_were():
    assert _in_fresh_python("import llm_log, llm_cache, feedback; "
                            "print(llm_log.LOG_DB, llm_cache.CACHE_DB, feedback.FEEDBACK_DB)") == \
        ["llm_log.db", "llm_cache.db", "feedback.db"]


# --- Docker files ------------------------------------------------------------------------------------

def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_dockerfile_is_slim_non_root_healthy_and_builds_its_own_db():
    d = read("Dockerfile")
    assert d.startswith("#") and "FROM python:3.12-slim" in d
    assert re.search(r"^USER app$", d, re.M) and "useradd" in d
    assert "HEALTHCHECK" in d and "/_stcore/health" in d
    assert "grep -v '^sentence-transformers'" in d   # no torch, as in CI
    assert "RUN python setup_db.py" in d              # itsm.db built from the spreadsheet
    assert "OLLAMA_HOST=http://host.docker.internal:11434" in d and "SLA_DATA_DIR=/data" in d
    assert not re.search(r"^COPY .*\.(db|pkl)\b", d, re.M)


def test_dockerignore_keeps_secrets_data_and_logs_out():
    lines = set(read(".dockerignore").split())
    assert {".env", ".git", "venv", "*.db", "*.pkl", "eval_runs", "*.log", "logs"} <= lines


def test_compose_publishes_on_localhost_only():
    c = read("compose.yaml")
    ports = re.findall(r'^\s*- "([^"]+:8501)"', c, re.M)
    assert ports == ["127.0.0.1:${SLA_PORT:-8501}:8501"]
    assert "0.0.0.0" not in c.split("services:")[1]
    assert "sla-data:/data" in c and "OLLAMA_HOST: http://host.docker.internal:11434" in c


def test_app_listens_on_localhost_and_only_docker_opens_it():
    assert tomllib.loads(read(".streamlit/config.toml"))["server"]["address"] == "localhost"
    assert '"--server.address=0.0.0.0"' in read("Dockerfile")  # published on 127.0.0.1 by compose
    ignore = read(".gitignore").split("\n")
    assert ignore.index(".streamlit/*") < ignore.index("!.streamlit/config.toml")  # secrets.toml stays ignored


def test_ci_builds_and_starts_the_image_but_never_pushes():
    ci = read(".github/workflows/ci.yml")
    job = ci.split("  docker:")[1]
    assert "docker build" in job and "healthy" in job and "/_stcore/health" in job
    assert "ZoneInfo('Asia/Kuala_Lumpur')" in job  # without zone data, times would silently show UTC
    assert "push" not in job.replace("pushes", "")


def test_release_runs_only_on_version_tags_checks_the_gate_and_builds_both_platforms():
    r = read(".github/workflows/release.yml")
    trigger = r.split("on:")[1].split("permissions:")[0]
    assert 'tags: ["v*"]' in trigger and "branches" not in trigger and "pull_request" not in trigger
    gate, publish = r.split("  publish:")
    assert "python check_eval_gate.py" in gate and "cat VERSION" in gate
    assert "needs: gate" in publish and "platforms: linux/amd64,linux/arm64" in publish
    assert "ghcr.io/${{ github.repository }}:${{ steps.v.outputs.version }}" in publish
    assert ":latest" not in publish
