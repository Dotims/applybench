from typer.testing import CliRunner

from applybench import __version__
from applybench.cli import app


def test_version_flag_prints_the_package_version() -> None:
    result = CliRunner().invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"applybench {__version__}"
