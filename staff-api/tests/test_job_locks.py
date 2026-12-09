import pytest

from infrastructure.job_locks import postgres_advisory_lock


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one(self):
        return self.value


class FakeConnection:
    def __init__(self, results):
        self.results = list(results)
        self.executed = []
        self.commits = 0
        self.invalidated = False

    def execute(self, statement, parameters):
        self.executed.append((str(statement), parameters))
        return FakeResult(self.results.pop(0))

    def commit(self):
        self.commits += 1

    def invalidate(self):
        self.invalidated = True


def test_advisory_lock_is_acquired_and_released_on_the_same_connection():
    connection = FakeConnection([True, True])

    with postgres_advisory_lock(connection, 10, 20) as acquired:
        assert acquired is True

    assert "pg_try_advisory_lock" in connection.executed[0][0]
    assert "pg_advisory_unlock" in connection.executed[1][0]
    assert (
        connection.executed[0][1]
        == connection.executed[1][1]
        == {
            "namespace_id": 10,
            "lock_id": 20,
        }
    )
    assert connection.commits == 2
    assert connection.invalidated is False


def test_busy_advisory_lock_skips_without_attempting_unlock():
    connection = FakeConnection([False])

    with postgres_advisory_lock(connection, 10, 20) as acquired:
        assert acquired is False

    assert len(connection.executed) == 1
    assert connection.commits == 1


def test_advisory_lock_releases_after_job_failure():
    connection = FakeConnection([True, True])

    with pytest.raises(RuntimeError, match="job failed"):
        with postgres_advisory_lock(connection, 10, 20):
            raise RuntimeError("job failed")

    assert len(connection.executed) == 2
    assert connection.commits == 2


def test_failed_lock_release_invalidates_the_connection():
    connection = FakeConnection([True, False])

    with pytest.raises(RuntimeError, match="lock was not held"):
        with postgres_advisory_lock(connection, 10, 20):
            pass

    assert connection.invalidated is True
