"""Made-up swap points and a made-up MCP request, for tests of the request handler."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime

from mcp_gateway.gateway_types import Caller, CallRecord
from mcp_gateway.swap_points import GatewayParts

KEY_OF_AGENT_FOR_ALICE = "key-of-support-agent-for-alice"
KEY_OF_AGENT_FOR_NOBODY = "key-of-report-agent"
AGENT_FOR_ALICE = Caller(agent="support-agent", person="alice")
AGENT_FOR_NOBODY = Caller(agent="report-agent", person=None)


def mcp_request(
    method: str = "server/discover", request_id: str | int = 7, **params: object
) -> tuple[dict[str, str], bytes]:
    """Return the headers and the body of one request the gateway can read."""
    meta = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    body = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
        "params": params | {"_meta": meta},
    }
    headers = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method}
    if isinstance(params.get("name"), str):
        headers["Mcp-Name"] = str(params["name"])
    return headers, json.dumps(body).encode()


@dataclass
class MadeUpCallers:
    caller_of_key: dict[str, Caller]

    async def find_caller(self, gateway_key: str) -> Caller | None:
        return self.caller_of_key.get(gateway_key)


@dataclass
class RecordingRateLimiter:
    allows: bool = True
    asked_for: list[Caller] = field(default_factory=list)

    async def allow(self, caller: Caller) -> bool:
        self.asked_for.append(caller)
        return self.allows


@dataclass
class RecordingCallRecorder:
    fails: bool = False
    records: list[CallRecord] = field(default_factory=list)

    async def record(self, call: CallRecord) -> None:
        if self.fails:
            raise RuntimeError("the made-up call recorder was told to fail")
        self.records.append(call)


@dataclass
class SettableClock:
    time: float = 1000.0
    time_of_day: datetime = datetime(2026, 12, 4, 10, 30, 0, tzinfo=UTC)

    def now(self) -> float:
        return self.time

    def utc_now(self) -> datetime:
        return self.time_of_day


@dataclass
class MadeUpGateway:
    """The handler's parts, with each made-up part kept for a test to read."""

    rate_limiter: RecordingRateLimiter = field(default_factory=RecordingRateLimiter)
    recorder: RecordingCallRecorder = field(default_factory=RecordingCallRecorder)
    clock: SettableClock = field(default_factory=SettableClock)

    @property
    def parts(self) -> GatewayParts:
        return GatewayParts(
            callers=MadeUpCallers(
                {
                    KEY_OF_AGENT_FOR_ALICE: AGENT_FOR_ALICE,
                    KEY_OF_AGENT_FOR_NOBODY: AGENT_FOR_NOBODY,
                }
            ),
            rate_limiter=self.rate_limiter,
            recorder=self.recorder,
            clock=self.clock,
        )
