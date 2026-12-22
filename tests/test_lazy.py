"""The package loads only what is asked for, and still offers every name it did."""

from __future__ import annotations

import subprocess
import sys

import pytest

import kdx_core
import kdx_core.cli
import kdx_core.kernel


def test_importing_the_package_does_not_load_the_chassis() -> None:
    probe = "import sys, kdx_core; print('kdx_core.kernel.chassis' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, check=True)
    assert done.stdout.strip() == "False"


@pytest.mark.parametrize("package", [kdx_core, kdx_core.kernel, kdx_core.cli])
def test_every_public_name_still_resolves(package: object) -> None:
    for name in package.__all__:  # type: ignore[attr-defined]
        assert getattr(package, name) is not None, name
