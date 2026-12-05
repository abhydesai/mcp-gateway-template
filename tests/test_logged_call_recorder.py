"""The recorder that writes each record as one JSON line, and the system clock."""

import dataclasses
import json
import logging
from datetime import UTC, datetime, timedelta

import pytest

from mcp_gateway.gateway_types import CallRecord
from mcp_gateway.logged_call_recorder import LoggedCallRecorder, records_logger
from mcp_gateway.system_clock import SystemClock

A_RECORD = CallRecord(
    at="2026-12-04T10:30:00Z",
    request_id="0123abcd",
    agent="support-agent",
    person="alice",
    method="tools/call",
    server_name="notes",
    tool_name="get_note",
    outcome="allowed",
    duration_ms=12,
)


async def test_a_record_is_logged_as_one_json_line_with_each_of_its_fields(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO):
        await LoggedCallRecorder().record(A_RECORD)

    [line] = caplog.records
    assert (line.name, line.levelno) == ("mcp_gateway.call_records", logging.INFO)
    assert json.loads(line.getMessage()) == {
        "at": "2026-12-04T10:30:00Z",
        "request_id": "0123abcd",
        "agent": "support-agent",
        "person": "alice",
        "method": "tools/call",
        "server_name": "notes",
        "tool_name": "get_note",
        "outcome": "allowed",
        "duration_ms": 12,
    }


async def test_a_record_with_a_line_break_in_a_name_is_still_one_line(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A method is text the caller chose.
    method = 'tools/call\n{"outcome": "ok"} '
    record = dataclasses.replace(A_RECORD, method=method)

    with caplog.at_level(logging.INFO):
        await LoggedCallRecorder().record(record)

    [line] = caplog.records
    assert len(line.getMessage().splitlines()) == 1
    assert json.loads(line.getMessage())["method"] == method


class HandlerThatRaises(logging.Handler):
    def handle(self, record: logging.LogRecord) -> bool:
        raise OSError(TEXT_OF_A_HANDLER_ERROR)


TEXT_OF_A_HANDLER_ERROR = "the log file of the made-up handler cannot be opened"


async def test_a_handler_that_raises_does_not_stop_the_recorder(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    handler = HandlerThatRaises()
    records_logger.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO):
            await LoggedCallRecorder().record(A_RECORD)
    finally:
        records_logger.removeHandler(handler)

    said = capsys.readouterr().err
    assert "a call record was not logged: OSError" in said
    assert TEXT_OF_A_HANDLER_ERROR not in said


def test_the_system_clock_counts_up_and_gives_the_time_of_day_in_utc() -> None:
    clock = SystemClock()

    first, second = clock.now(), clock.now()
    time_of_day = clock.utc_now()

    assert second >= first
    assert time_of_day.tzinfo is UTC
    assert abs(time_of_day - datetime.now(UTC)) < timedelta(seconds=5)
