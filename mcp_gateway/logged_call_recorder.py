"""The built recorder: one JSON line per record, through Python's logger."""

import dataclasses
import json
import logging
import sys

from mcp_gateway.gateway_types import CallRecord

# A logger of their own, so whoever runs the gateway can send the records to another
# place than the rest of its log.
records_logger = logging.getLogger("mcp_gateway.call_records")


class LoggedCallRecorder:
    async def record(self, call: CallRecord) -> None:
        """Log the record at INFO as one JSON object on one line."""
        # `json` writes a line break inside a value as `\\n`, so text a caller chose,
        # such as the method, cannot start a line of its own in the log.
        line = json.dumps(dataclasses.asdict(call))
        # Not handled: a log that cannot be written. This recorder does not refuse a
        # call for it. Most handlers report their own failure and return. One that
        # raises because its file cannot be opened or written is caught here. A
        # recorder that must not lose a record writes to its store and raises.
        try:
            records_logger.info("%s", line)
        except OSError as error:
            # Said on standard error and not through the logging that just failed,
            # with the error's class and not its text.
            print(
                f"mcp_gateway: a call record was not logged: {type(error).__name__}",
                file=sys.stderr,
            )
