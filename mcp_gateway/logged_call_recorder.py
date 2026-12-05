"""The built recorder: one JSON line per record, through Python's logger."""

import dataclasses
import json
import logging

from mcp_gateway.gateway_types import CallRecord

# A logger of their own, so whoever runs the gateway can send the records to another
# place than the rest of its log.
records_logger = logging.getLogger("mcp_gateway.call_records")


class LoggedCallRecorder:
    async def record(self, call: CallRecord) -> None:
        """Log the record at INFO as one JSON object on one line."""
        # `json` writes a line break inside a value as `\\n`, so text a caller chose,
        # such as the method, cannot start a line of its own in the log.
        #
        # Not handled: a log that cannot be written. Python's logging does not raise
        # when a handler fails, so this recorder never refuses a call. A recorder
        # that must not lose a record writes to its store here and raises.
        records_logger.info("%s", json.dumps(dataclasses.asdict(call)))
