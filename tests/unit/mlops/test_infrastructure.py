"""Configuration files name real files, ports, commands and settings. Images are built in CI only."""

import importlib.util
import os
import re
import shlex
import sys

import pytest
import yaml

from mlops.train import PIPELINES
from shared.config import REPO_ROOT, Settings

COMPOSE = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
SERVICES = COMPOSE["services"]
DVC = yaml.safe_load((REPO_ROOT / "dvc.yaml").read_text(encoding="utf-8"))["stages"]
DOCKERFILES = sorted((REPO_ROOT / "docker").glob("*.Dockerfile"))
WORKFLOWS = sorted((REPO_ROOT / ".github" / "workflows").glob("*.yml"))


def read(path: str) -> str:
    return (REPO_ROOT / path).read_text(encoding="utf-8")


def module_exists(name: str) -> bool:
    return (REPO_ROOT / (name.replace(".", "/") + ".py")).exists() or importlib.util.find_spec(name) is not None


# --------------------------------------------------------------------------------- images ---
def context_sources(dockerfile) -> list[str]:
    copies = re.findall(r"^COPY (?!--from)(.+)$", dockerfile.read_text(encoding="utf-8"), flags=re.MULTILINE)
    return [source for line in copies for source in line.split()[:-1]]


@pytest.mark.parametrize("dockerfile", DOCKERFILES, ids=lambda p: p.name)
def test_copied_files_exist_and_are_in_the_build_context(dockerfile):
    allowed = [line[1:] for line in read(".dockerignore").splitlines() if line.startswith("!")]
    sources = context_sources(dockerfile)
    assert sources
    for source in sources:
        assert (REPO_ROOT / source).exists(), source
        assert any(source.rstrip("/") == a or source.startswith(f"{a}/") for a in allowed), f"{source} is ignored"


def test_build_context_leaves_out_secrets_and_licensed_data():
    lines = read(".dockerignore").splitlines()
    assert "*" in lines and "**/.env*" in lines
    assert [line for line in lines if line.startswith("!data")] == ["!data/sample"]


def test_images_do_not_run_as_root():
    assert "\nUSER sentinel\n" in read("docker/backend.Dockerfile")
    assert "nginx-unprivileged" in read("docker/frontend.Dockerfile")


def test_backend_image_contains_every_package():
    packages = {p.parent.name for p in REPO_ROOT.glob("*/__init__.py")} - {"tests", "scripts", "notebooks"}
    assert packages <= set(context_sources(REPO_ROOT / "docker" / "backend.Dockerfile"))


def test_nginx_matches_the_application():
    config = read("docker/nginx.conf.template")
    limit = int(re.search(r"client_max_body_size (\d+)m", config)[1])
    assert limit > Settings(_env_file=None).max_video_upload_mb
    assert "listen 8080;" in config and "EXPOSE 8080" in read("docker/frontend.Dockerfile")
    assert "try_files $uri $uri/ /index.html;" in config
    assert config.count("{") == config.count("}")


# -------------------------------------------------------------------------------- compose ---
def test_compose_services_and_profiles():
    assert {"postgres", "migrate", "backend", "worker", "frontend"} == {
        name for name, service in SERVICES.items() if "profiles" not in service}
    for service in SERVICES.values():
        for name in service.get("depends_on", {}):
            assert name in SERVICES


@pytest.mark.parametrize("name", ["migrate", "worker"])
def test_compose_commands_name_real_modules(name):
    command = SERVICES[name]["command"]
    assert command[:2] == ["python", "-m"] and module_exists(command[2])


def test_compose_uses_known_settings_and_no_default_secrets():
    from backend.core.config import BackendSettings

    known = {f"SENTINEL_{field.upper()}" for field in (*Settings.model_fields, *BackendSettings.model_fields)}
    environment = SERVICES["backend"]["environment"]
    assert {key for key in environment if key.startswith("SENTINEL_")} <= known
    text = read("docker-compose.yml")
    for secret in ("POSTGRES_PASSWORD", "SENTINEL_JWT_SECRET", "SENTINEL_ADMIN_PASSWORD"):
        uses = re.findall(r"\$\{" + secret + r"([^}]*)\}", text)
        assert uses and all(use.startswith(":?") for use in uses), secret


def test_only_local_ports_are_published():
    for name, service in SERVICES.items():
        for port in service.get("ports", []):
            assert port.startswith("127.0.0.1:"), f"{name} publishes {port}"
    assert "ports" not in SERVICES["postgres"] and "ports" not in SERVICES["backend"]
    assert SERVICES["frontend"]["ports"][0].endswith(":8080")


def test_named_volumes_are_declared():
    used = {v.split(":")[0] for s in SERVICES.values() for v in s.get("volumes", []) if not v.startswith((".", "/"))}
    assert used == set(COMPOSE["volumes"])


# ------------------------------------------------------------------------------------ dvc ---
def test_dvc_commands_name_real_modules_and_cover_every_pipeline():
    trained = set()
    for stage in DVC.values():
        words = shlex.split(stage["cmd"])
        assert words[:2] == ["python", "-m"] and module_exists(words[2])
        if words[2] == "mlops.train":
            trained.add(words[words.index("--pipeline") + 1])
        if "--metrics-file" in words:
            assert words[words.index("--metrics-file") + 1] in stage["metrics"][0]
    assert trained == set(PIPELINES) - {"all"}


# ------------------------------------------------------------------------------ workflows ---
@pytest.mark.parametrize("workflow", WORKFLOWS, ids=lambda p: p.name)
def test_workflows_are_pinned_limited_and_use_real_files(workflow):
    text = workflow.read_text(encoding="utf-8")
    config = yaml.safe_load(text)
    assert config["permissions"] == {"contents": "read"}
    for job in config["jobs"].values():
        assert job["timeout-minutes"]
        for step in job["steps"]:
            if "uses" in step:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@v\d+(\.\d+\.\d+)?", step["uses"]), step["uses"]
    for path in re.findall(r"(?:docker/[\w.]+Dockerfile|scripts/\w+\.py|frontend/[\w-]+\.json|requirements[\w-]*\.txt)", text):
        assert (REPO_ROOT / path).exists(), path


def test_frontend_scripts_used_by_ci_and_check_exist():
    import json

    scripts = json.loads(read("frontend/package.json"))["scripts"]
    ci = yaml.safe_load(read(".github/workflows/ci.yml"))
    assert set(ci["jobs"]["frontend"]["strategy"]["matrix"]["check"]) <= set(scripts)
    assert {"dev", "lint", "typecheck", "test"} <= set(scripts)


# -------------------------------------------------------------------------------- scripts ---
@pytest.fixture
def create_env(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    sys.modules.pop("create_env", None)
    import create_env as module

    (tmp_path / ".env.example").write_text(read(".env.example"), encoding="utf-8")
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["create_env.py", "--runtime-dir", str(tmp_path / "runtime")])
    return module


def test_create_env_generates_working_settings_without_printing_them(create_env, tmp_path, capsys, monkeypatch):
    # variables of the machine that runs the tests win over the file
    for key in [k for k in os.environ if k.startswith("SENTINEL_")]:
        monkeypatch.delenv(key)
    create_env.main()
    settings = Settings(_env_file=tmp_path / ".env")
    assert len(settings.jwt_secret) >= 32 and len(settings.admin_password) >= 12
    assert settings.runtime_dir == tmp_path / "runtime"
    values = dict(line.split("=", 1) for line in (tmp_path / ".env").read_text().splitlines()
                  if "=" in line and not line.startswith("#"))
    assert f":{values['POSTGRES_PASSWORD']}@" in settings.database_url
    shown = capsys.readouterr().out
    assert not any(secret in shown for secret in (settings.jwt_secret, settings.admin_password, values["POSTGRES_PASSWORD"]))


def test_create_env_never_overwrites(create_env, tmp_path):
    (tmp_path / ".env").write_text("SENTINEL_JWT_SECRET=mine\n")
    create_env.main()
    assert (tmp_path / ".env").read_text() == "SENTINEL_JWT_SECRET=mine\n"


def test_two_environments_never_share_a_secret(create_env, tmp_path):
    example = read(".env.example")
    first, second = (create_env.render(example, tmp_path).splitlines() for _ in range(2))
    same = set(first) & set(second)
    assert not [line for line in same if re.match(r"(SENTINEL_JWT_SECRET|SENTINEL_ADMIN_PASSWORD|POSTGRES_PASSWORD)=.", line)]
