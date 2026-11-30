"""Directory redirects for persistence containment tests."""

from collections.abc import Callable
import os
from pathlib import Path

import pytest


@pytest.fixture
def directory_redirect(request: pytest.FixtureRequest) -> Callable[[Path, Path], None]:
    """Create a temporary junction on Windows or a directory symlink on POSIX."""
    def create(link: Path, target: Path) -> None:
        if os.name == 'nt':
            # Use native error codes so permission checks also work on localized Windows.
            from _winapi import CreateJunction, ERROR_ACCESS_DENIED, ERROR_PRIVILEGE_NOT_HELD

            try:
                CreateJunction(str(target), str(link))
            except OSError as exc:
                permission_denied = exc.winerror in (ERROR_ACCESS_DENIED, ERROR_PRIVILEGE_NOT_HELD)
                if permission_denied and os.environ.get('WORMHOLE_REQUIRE_JUNCTIONS') != '1':
                    pytest.skip(f'Windows junction creation denied: {exc}')
                raise
            request.addfinalizer(link.rmdir)
        else:
            link.symlink_to(target, target_is_directory=True)
            request.addfinalizer(link.unlink)

    return create
