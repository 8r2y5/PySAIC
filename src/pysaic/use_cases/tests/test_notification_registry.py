from unittest.mock import patch

import pytest

from pysaic.use_cases import notification_registry


@pytest.mark.parametrize("error", [PermissionError, OSError])
def test_registry_failure_does_not_stop_the_app(error):
    with patch.object(
        notification_registry.winreg, "OpenKey", side_effect=error
    ):
        notification_registry.check_and_register_uri_protocol()
