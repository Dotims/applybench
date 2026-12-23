"""Settings shared by all tests."""

from hypothesis import HealthCheck, settings

# The first text drawn in a fresh checkout builds a table of Unicode, which can take half a minute.
settings.register_profile("shared", deadline=None, suppress_health_check=[HealthCheck.too_slow])
settings.load_profile("shared")
