from __future__ import annotations

import pytest

import tools.updata_data as data_entry
from tools.update_data_runtime import UpdateRuntime


pytestmark = pytest.mark.unit


def test_runtime_builds_from_owner_namespace_and_publishes_mutations() -> None:
    namespace = dict(vars(data_entry))
    runtime = UpdateRuntime.from_namespace(namespace)

    runtime.dry_run = not bool(namespace["DRY_RUN"])
    runtime.mysql_port = 3307
    runtime.publish("dry_run", "mysql_port")

    assert namespace["DRY_RUN"] is runtime.dry_run
    assert namespace["MYSQL_PORT"] == 3307


def test_runtime_rejects_missing_dependencies() -> None:
    with pytest.raises(RuntimeError, match="dependencies missing"):
        UpdateRuntime.from_namespace({})


def test_runtime_rejects_unknown_publish_field() -> None:
    runtime = UpdateRuntime.from_namespace(dict(vars(data_entry)))

    with pytest.raises(ValueError, match="unsupported update runtime field"):
        runtime.publish("unknown")
