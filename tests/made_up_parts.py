"""Made-up swap points and a made-up MCP request, for tests of the request handler."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime

from mcp_gateway.gateway_types import (
    Caller,
    CallRecord,
    Grant,
    ToolCallResult,
    ToolList,
    ToolName,
)
from mcp_gateway.swap_points import GatewayParts

KEY_OF_AGENT_FOR_ALICE = "key-of-support-agent-for-alice"
KEY_OF_AGENT_FOR_BOB = "key-of-support-agent-for-bob"
KEY_OF_AGENT_FOR_NOBODY = "key-of-report-agent"
AGENT_FOR_ALICE = Caller(agent="support-agent", person="alice")
AGENT_FOR_BOB = Caller(agent="support-agent", person="bob")
AGENT_FOR_NOBODY = Caller(agent="report-agent", person=None)

GRANTS = {
    AGENT_FOR_ALICE: (
        Grant("notes", frozenset({"search_notes", "get_note"})),
        Grant("glossary", None),
    ),
    AGENT_FOR_BOB: (Grant("notes", frozenset({"search_notes", "get_note"})),),
    AGENT_FOR_NOBODY: (Grant("glossary", None),),
}
CREDENTIALS = {
    (AGENT_FOR_ALICE, "notes"): "notes-token-of-alice",
    (AGENT_FOR_ALICE, "glossary"): "glossary-token-of-alice",
    (AGENT_FOR_BOB, "notes"): "notes-token-of-bob",
    (AGENT_FOR_NOBODY, "glossary"): "glossary-token-of-report-agent",
}
A_COMPLETE_RESULT = ToolCallResult(
    body={"resultType": "complete", "content": []}, kind="complete"
)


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
class MadeUpAccessPolicy:
    grants: Mapping[Caller, tuple[Grant, ...]]
    asked_about: list[tuple[Caller, ToolName]] = field(default_factory=list)

    async def grants_of(self, caller: Caller) -> tuple[Grant, ...]:
        return self.grants.get(caller, ())

    async def may_call(self, caller: Caller, tool: ToolName) -> bool:
        self.asked_about.append((caller, tool))
        return any(
            grant.server_name == tool.server_name
            and (grant.tool_names is None or tool.tool_name in grant.tool_names)
            for grant in self.grants.get(caller, ())
        )


@dataclass
class MadeUpCredentials:
    credential_of: Mapping[tuple[Caller, str], str]

    async def credential_for(self, caller: Caller, server_name: str) -> str | None:
        return self.credential_of.get((caller, server_name))


@dataclass(frozen=True)
class CallTheServerGot:
    tool_name: str
    params: Mapping[str, object]
    param_headers: Mapping[str, str]
    credential: str | None


@dataclass
class MadeUpToolServer:
    """Returns the result it is given, or fails with the error it is given."""

    result: ToolCallResult = A_COMPLETE_RESULT
    fails_with: Exception | None = None
    calls: list[CallTheServerGot] = field(default_factory=list)

    async def list_tools(self, credential: str | None) -> ToolList:
        return ToolList(tools=(), seconds_to_live=0.0, same_for_every_caller=False)

    async def call_tool(
        self,
        tool_name: str,
        params: Mapping[str, object],
        param_headers: Mapping[str, str],
        credential: str | None,
    ) -> ToolCallResult:
        self.calls.append(CallTheServerGot(tool_name, params, param_headers, credential))
        if self.fails_with is not None:
            raise self.fails_with
        return self.result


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
    """The handler's parts, with each made-up part kept for a test to read.

    Two servers stand behind it, "notes" and "glossary". The agent for alice is granted
    two tools on notes and all of glossary. The same agent for bob is granted the two
    tools on notes. The agent for nobody is granted glossary only. Each grant has a
    credential of its own.
    """

    access: MadeUpAccessPolicy = field(default_factory=lambda: MadeUpAccessPolicy(GRANTS))
    notes: MadeUpToolServer = field(default_factory=MadeUpToolServer)
    glossary: MadeUpToolServer = field(default_factory=MadeUpToolServer)
    rate_limiter: RecordingRateLimiter = field(default_factory=RecordingRateLimiter)
    recorder: RecordingCallRecorder = field(default_factory=RecordingCallRecorder)
    clock: SettableClock = field(default_factory=SettableClock)

    @property
    def parts(self) -> GatewayParts:
        return GatewayParts(
            callers=MadeUpCallers(
                {
                    KEY_OF_AGENT_FOR_ALICE: AGENT_FOR_ALICE,
                    KEY_OF_AGENT_FOR_BOB: AGENT_FOR_BOB,
                    KEY_OF_AGENT_FOR_NOBODY: AGENT_FOR_NOBODY,
                }
            ),
            access=self.access,
            credentials=MadeUpCredentials(CREDENTIALS),
            tool_servers={"notes": self.notes, "glossary": self.glossary},
            rate_limiter=self.rate_limiter,
            recorder=self.recorder,
            clock=self.clock,
        )
