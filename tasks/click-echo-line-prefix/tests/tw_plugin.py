"""Pytest plugin used by grade.py: stream one JSON line per test outcome."""

import json
import os


def _make():
    fd = int(os.environ.pop("TW_RESULT_FD"))
    nonce = os.read(int(os.environ.pop("TW_NONCE_FD")), 64).decode()
    write, dumps = os.write, json.dumps
    state = {}

    def emit(obj):
        data = (dumps(obj) + "\n").encode()
        while data:
            data = data[write(fd, data):]

    class Plugin:
        def pytest_runtest_logreport(self, report):
            prev = state.get(report.nodeid, "passed")
            if report.failed:
                now = "failed"
            elif report.skipped:
                now = "xfailed" if hasattr(report, "wasxfail") else "skipped"
            elif hasattr(report, "wasxfail"):
                now = "xpassed"
            else:
                now = "passed"
            outcome = prev if now == "passed" else now
            state[report.nodeid] = outcome
            if report.when == "teardown":
                emit({"id": report.nodeid, "o": state.pop(report.nodeid)})

        def pytest_collectreport(self, report):
            if report.failed:
                emit({"collect": report.nodeid, "e": str(report.longrepr)[-2000:]})

        def pytest_sessionfinish(self, session, exitstatus):
            emit({"done": nonce, "exit": int(exitstatus)})

    return Plugin()


def pytest_configure(config):
    config.pluginmanager.register(_PLUGIN, "tw-results")


_PLUGIN = _make()
