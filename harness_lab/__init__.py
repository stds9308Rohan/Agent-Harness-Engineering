"""Agent Harness Engineering — reusable runtime, orchestration, evaluation, observability, MCP & A2A modules.

This package turns the workshop notebooks (M1-M8) into a complete, importable,
testable, and hostable Python application that runs both against live LLM
providers (via ``workshop_utils.get_chat_client()``) and in deterministic local
demo mode when no cloud credentials are configured.
"""

from .a2a import A2ATaskStore, build_agent_card, handle_a2a_request
from .capstone import (
    get_memory_snapshot,
    get_skills_inventory,
    run_capstone_trip_planner,
)
from .demo_client import LocalDemoChatClient, resolve_chat_client
from .evaluation import (
    SIGN_OFF,
    load_catalog,
    load_golden_cases,
    run_contoso_evaluation,
)
from .middleware import (
    TraceRecorder,
    UsageAccumulator,
    create_secret_guard_middleware,
    create_tracing_middleware,
    create_usage_middleware,
)
from .orchestration import (
    run_fan_out_fan_in,
    run_group_chat,
    run_handoff_support,
    run_hitl_approval_workflow,
    run_revision_loop,
    run_sequential_pipeline,
    run_typed_graph,
)
from .tools import (
    check_return_eligibility,
    convert_currency,
    convert_units,
    get_all_tools,
    get_weather,
    lookup_order,
    search_conference_sessions,
    search_knowledge_base,
)

__all__ = [
    "A2ATaskStore",
    "LocalDemoChatClient",
    "SIGN_OFF",
    "TraceRecorder",
    "UsageAccumulator",
    "build_agent_card",
    "check_return_eligibility",
    "convert_currency",
    "convert_units",
    "create_secret_guard_middleware",
    "create_tracing_middleware",
    "create_usage_middleware",
    "get_all_tools",
    "get_memory_snapshot",
    "get_skills_inventory",
    "get_weather",
    "handle_a2a_request",
    "load_catalog",
    "load_golden_cases",
    "lookup_order",
    "resolve_chat_client",
    "run_capstone_trip_planner",
    "run_contoso_evaluation",
    "run_fan_out_fan_in",
    "run_group_chat",
    "run_handoff_support",
    "run_hitl_approval_workflow",
    "run_revision_loop",
    "run_sequential_pipeline",
    "run_typed_graph",
    "search_conference_sessions",
    "search_knowledge_base",
]
