"""Shared type aliases for compiled agents."""

from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langgraph.graph.state import CompiledStateGraph

AgentGraph = CompiledStateGraph[Any, Any, Any, Any]
AnyMiddleware = AgentMiddleware[Any, Any]
