"""The migration step of the deploy (scripts/deploy/servicedesk-migrate.tpl, scripts/install_deploy_helper.sh) — docs/PROJECT_STATE.md §3."""
import os
import stat
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TPL = ROOT / "scripts" / "deploy" / "servicedesk-migrate.tpl"
INSTALLER = ROOT / "scripts" / "install_deploy_helper.sh"


def render(app_dir: Path, tmp: Path) -> Path:
    out = tmp / "servicedesk-migrate"
    out.write_text(TPL.read_text().replace("@APP_DIR@", str(app_dir)))
    out.chmod(0o755)
    return out


def fake_app(tmp: Path, env_text="MARKER=from-dotenv\nDATABASE_URL=postgresql://x\n") -> Path:
    app = tmp / "app"
    (app / "backend" / "venv" / "bin").mkdir(parents=True)
    (app / "backend" / ".env").write_text(env_text)
    alembic = app / "backend" / "venv" / "bin" / "alembic"
    alembic.write_text('#!/bin/bash\necho "alembic args: $@"\necho "marker: $MARKER"\necho "cwd: $PWD"\n')
    alembic.chmod(0o755)
    return app


def test_wrapper_loads_dotenv_and_runs_only_upgrade_head(tmp_path):
    app = fake_app(tmp_path)
    script = render(app, tmp_path)
    r = subprocess.run([str(script)], capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
    assert r.returncode == 0, r.stderr
    assert "alembic args: upgrade head" in r.stdout and "marker: from-dotenv" in r.stdout and f"cwd: {app}/backend" in r.stdout
    # arguments of the caller change nothing; the caller's environment does not choose the directory
    r = subprocess.run([str(script), "downgrade", "base", "; rm -rf /"], capture_output=True, text=True, env={"PATH": os.environ["PATH"], "APP_DIR": "/etc", "MARKER": "caller"})
    assert r.returncode == 0 and "alembic args: upgrade head" in r.stdout and "marker: from-dotenv" in r.stdout and f"cwd: {app}/backend" in r.stdout


def test_wrapper_refuses_without_env_or_alembic(tmp_path):
    app = fake_app(tmp_path)
    script = render(app, tmp_path)
    (app / "backend" / ".env").chmod(0)                     # the deploy user cannot read it (as in production): a clear message, not a silent skip
    if os.geteuid() != 0:
        r = subprocess.run([str(script)], capture_output=True, text=True)
        assert r.returncode == 3 and "cannot read .env" in r.stderr
    (app / "backend" / ".env").chmod(0o600)
    (app / "backend" / "venv" / "bin" / "alembic").unlink()
    r = subprocess.run([str(script)], capture_output=True, text=True)
    assert r.returncode == 2 and "no venv/bin/alembic" in r.stderr


def test_template_and_installer_are_safe_shell():
    for f in (TPL, INSTALLER):
        assert subprocess.run(["bash", "-n", str(f)], capture_output=True).returncode == 0, f
    text = INSTALLER.read_text()
    assert 'NOPASSWD: %s ""' in text and "visudo -cf" in text and "0440" in text            # no arguments allowed, validated before use
    assert "@APP_DIR@" in TPL.read_text() and "$@" not in TPL.read_text() and "$1" not in TPL.read_text()    # the wrapper never uses its arguments
    assert stat.S_IMODE(INSTALLER.stat().st_mode) & 0o111                                      # executable
    # its own sudoers file: servicedesk-deploy is the deploy user's «systemctl restart» rule on the server (found when installing, 2026-11-08)
    assert "SUDOERS=/etc/sudoers.d/servicedesk-migrate" in text and "SUDOERS=/etc/sudoers.d/servicedesk-deploy" not in text
    assert "was not made by this script" in text and text.index("was not made by this script") < text.index('if [ "$UNINSTALL" -eq 1 ]')   # checked before install AND uninstall


def test_installer_refuses_bad_input(tmp_path):
    if os.geteuid() == 0:
        return                                          # as root it would really install: only the refusal is tested, as a normal user
    r = subprocess.run(["bash", str(INSTALLER)], capture_output=True, text=True)
    assert r.returncode == 1 and "run with sudo" in r.stderr


def test_pbx_service_installer_needs_root_and_never_touches_sudoers():
    script = ROOT / "scripts" / "install_pbx_service.sh"
    text = script.read_text()
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    assert "/etc/sudoers" not in text.replace("/etc/sudoers.d/servicedesk-deploy of", "") or "never edits sudoers" in text      # only mentioned, never written
    assert "> /etc/sudoers" not in text and "tee /etc/sudoers" not in text and "visudo" not in text
    assert "ExecStart=$APP_DIR/backend/venv/bin/python -m app.services.pbx.ami_service" in text and "Restart=always" in text and "NoNewPrivileges=yes" in text
    assert "servicedesk-portal-ami-listener" in text                                      # the marker that stops it overwriting a foreign unit
    if os.geteuid() != 0:
        r = subprocess.run(["bash", str(script)], capture_output=True, text=True)
        assert r.returncode == 1 and "Run as root" in r.stderr
