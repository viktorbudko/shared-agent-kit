"""Shared capability: a small agent loop reused by every agent in this repo.

The model decides WHICH tool to call. This file decides what is ALLOWED:
step limit, error handling, trace logging, and when the run is finished.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


class ToolError(Exception):
    """Raise inside a tool to send a readable error back to the model."""


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    run: Callable[..., Any]
    is_final: bool = False  # a successful call to a final tool ends the run

    def spec(self) -> dict:
        return {"name": self.name, "description": self.description, "input_schema": self.schema}


@dataclass
class Result:
    output: Any
    steps: int
    input_tokens: int
    output_tokens: int
    trace: list = field(default_factory=list)


def run_agent(client, model: str, system: str, task: str, tools: list[Tool],
              server_tools: list[dict] | None = None, max_steps: int = 12,
              log_dir: str | None = "runs", verbose: bool = True,
              on_block: Callable[[Any], None] | None = None) -> Result:
    by_name = {t.name: t for t in tools}
    specs = [t.spec() for t in tools] + (server_tools or [])
    messages: list[dict] = [{"role": "user", "content": task}]
    trace: list[dict] = []
    tokens_in = tokens_out = 0

    def note(kind: str, **data):
        trace.append({"kind": kind, **data})
        if verbose:
            print(f"  [{kind}] {json.dumps(data, ensure_ascii=False, default=str)[:220]}")

    def finish(output, steps):
        if log_dir:
            Path(log_dir).mkdir(exist_ok=True)
            path = Path(log_dir) / f"{time.time_ns()}.json"
            path.write_text(json.dumps({"task": task, "model": model, "output": output, "trace": trace},
                                       ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        return Result(output, steps, tokens_in, tokens_out, trace)

    for step in range(1, max_steps + 1):
        reply = client.messages.create(model=model, max_tokens=8000, system=system,
                                       messages=messages, tools=specs)
        tokens_in += reply.usage.input_tokens
        tokens_out += reply.usage.output_tokens
        messages.append({"role": "assistant", "content": reply.content})

        for block in reply.content:
            if on_block:
                on_block(block)
            if block.type == "server_tool_use":
                note("web", input=block.input)
            elif block.type == "text" and block.text.strip():
                note("text", text=block.text)

        if reply.stop_reason == "pause_turn":  # long web search: just continue
            continue
        if reply.stop_reason == "tool_use":
            results, final = [], None
            for block in reply.content:
                if block.type != "tool_use":
                    continue
                note("call", tool=block.name, input=block.input)
                try:
                    if block.name not in by_name:
                        raise ToolError(f"Unknown tool: {block.name}")
                    tool = by_name[block.name]
                    output = tool.run(**block.input)
                    if tool.is_final:
                        final = output
                    content, is_error = json.dumps(output, ensure_ascii=False), False
                except (ToolError, TypeError, KeyError, AttributeError) as exc:
                    content, is_error = str(exc), True
                    note("error", tool=block.name, message=content)
                results.append({"type": "tool_result", "tool_use_id": block.id,
                                "content": content, "is_error": is_error})
            if final is not None:
                return finish(final, step)
            messages.append({"role": "user", "content": results})
            continue
        if reply.stop_reason == "end_turn":  # answered in prose instead of the final tool
            messages.append({"role": "user", "content": "Finish by calling the final submit tool."})
            continue
        finish(None, step)
        raise RuntimeError(f"Agent stopped early: {reply.stop_reason}")

    finish(None, max_steps)
    raise RuntimeError(f"No result after {max_steps} steps. See the trace in {log_dir}/")
