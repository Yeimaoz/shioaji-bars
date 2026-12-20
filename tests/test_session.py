from unittest.mock import MagicMock, patch
import pytest

from shioaji_bars.session import login, logout, ShioajiAuthError


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Empty home directory and no credential env vars, so no test reads the
    real `~/.shioaji/.env`."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    for name in ("SHIOAJI_API_KEY", "SHIOAJI_SECRET", "SHIOAJI_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    return home


def _write_credentials_file(home, **values):
    directory = home / ".shioaji"
    directory.mkdir()
    lines = [f"{name}={value}" for name, value in values.items()]
    (directory / ".env").write_text("\n".join(lines) + "\n")


def _login_call():
    """Run login() against a mocked shioaji API; return the kwargs it logged in with."""
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api):
        login()
    fake_api.login.assert_called_once()
    return fake_api.login.call_args.kwargs


def test_login_with_explicit_credentials():
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api) as ctor:
        api = login(api_key="key123", secret="sec456")
    assert api is fake_api
    fake_api.login.assert_called_once_with(api_key="key123", secret_key="sec456")
    ctor.assert_called_once()


def test_login_reads_from_env(monkeypatch):
    monkeypatch.setenv("SHIOAJI_API_KEY", "env_key")
    monkeypatch.setenv("SHIOAJI_SECRET", "env_secret")
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api):
        _ = login()
    fake_api.login.assert_called_once_with(api_key="env_key", secret_key="env_secret")


def test_login_missing_credentials_raises(monkeypatch):
    monkeypatch.delenv("SHIOAJI_API_KEY", raising=False)
    monkeypatch.delenv("SHIOAJI_SECRET", raising=False)
    monkeypatch.delenv("SHIOAJI_SECRET_KEY", raising=False)
    with pytest.raises(ShioajiAuthError, match="SHIOAJI_API_KEY"):
        login()


def test_login_accepts_shioaji_secret_key_env_alias(monkeypatch):
    """v0.1.1: SHIOAJI_SECRET_KEY (shioaji-doc convention) is a valid alias."""
    monkeypatch.setenv("SHIOAJI_API_KEY", "env_key")
    monkeypatch.delenv("SHIOAJI_SECRET", raising=False)
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "env_secret_via_key_alias")
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api):
        _ = login()
    fake_api.login.assert_called_once_with(
        api_key="env_key", secret_key="env_secret_via_key_alias"
    )


def test_login_prefers_shioaji_secret_over_secret_key(monkeypatch):
    """If both env vars set, SHIOAJI_SECRET wins (matches docstring order)."""
    monkeypatch.setenv("SHIOAJI_API_KEY", "env_key")
    monkeypatch.setenv("SHIOAJI_SECRET", "primary")
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "alias")
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api):
        _ = login()
    fake_api.login.assert_called_once_with(api_key="env_key", secret_key="primary")


def test_login_ignores_dotenv_in_current_directory(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    (project / ".env").write_text("SHIOAJI_API_KEY=cwd_key\nSHIOAJI_SECRET=cwd_secret\n")
    monkeypatch.chdir(project)
    with pytest.raises(ShioajiAuthError):
        login()


def test_login_reads_home_credentials_file(home):
    _write_credentials_file(home, SHIOAJI_API_KEY="file_key", SHIOAJI_SECRET="file_secret")
    assert _login_call() == {"api_key": "file_key", "secret_key": "file_secret"}


def test_login_accepts_secret_key_alias_in_credentials_file(home):
    _write_credentials_file(home, SHIOAJI_API_KEY="file_key", SHIOAJI_SECRET_KEY="file_alias")
    assert _login_call() == {"api_key": "file_key", "secret_key": "file_alias"}


def test_login_env_wins_over_credentials_file(home, monkeypatch):
    _write_credentials_file(home, SHIOAJI_API_KEY="file_key", SHIOAJI_SECRET="file_secret")
    monkeypatch.setenv("SHIOAJI_API_KEY", "env_key")
    monkeypatch.setenv("SHIOAJI_SECRET", "env_secret")
    assert _login_call() == {"api_key": "env_key", "secret_key": "env_secret"}


def test_login_env_secret_alias_wins_over_credentials_file(home, monkeypatch):
    _write_credentials_file(home, SHIOAJI_API_KEY="file_key", SHIOAJI_SECRET="file_secret")
    monkeypatch.setenv("SHIOAJI_SECRET_KEY", "env_alias")
    assert _login_call() == {"api_key": "file_key", "secret_key": "env_alias"}


def test_login_explicit_args_win_over_env_and_credentials_file(home, monkeypatch):
    _write_credentials_file(home, SHIOAJI_API_KEY="file_key", SHIOAJI_SECRET="file_secret")
    monkeypatch.setenv("SHIOAJI_API_KEY", "env_key")
    monkeypatch.setenv("SHIOAJI_SECRET", "env_secret")
    fake_api = MagicMock()
    with patch("shioaji_bars.session.shioaji.Shioaji", return_value=fake_api):
        login(api_key="arg_key", secret="arg_secret")
    fake_api.login.assert_called_once_with(api_key="arg_key", secret_key="arg_secret")


def test_logout_calls_api():
    fake_api = MagicMock()
    logout(fake_api)
    fake_api.logout.assert_called_once()
