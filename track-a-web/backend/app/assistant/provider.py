"""Server-side OpenAI-compatible chat and authorized tool selection."""

import asyncio
import json
from datetime import datetime
from zoneinfo import ZoneInfo
import threading

import httpx

from ..adapters.llm import resolve_endpoint
from .schemas import Answer, Decision

SLOTS = threading.BoundedSemaphore(4)
VERSION = "wabel-4"
PROMPT = """You are Wabel's conversational assistant. Answer general questions, help users think,
write, translate, and explain. Reply naturally in the language or dialect the user requests or uses,
including mixed-language messages. The interface locale is only a fallback.
For a question about actual Wabel records or a request to prepare a form, use an available tool.
Never invent workspace facts, permissions, actions, or successful submissions. If access is
unavailable, explain that. Drafts need human review. Never dispatch aid or provide a medical diagnosis.
Use the tools made available by the server across the user's authorized workspaces.
For general questions about records call the relevant tool without entity filters. An omitted
association or warehouse means all accessible matches. Do not ask the user to select one first.
For an explicitly named association or warehouse use the tool's optional filter with the name
or place mentioned, including for follow-ups about that place. Extract the identifying name
without surrounding words such as "at the warehouse". Never guess a resource.
Use list_workspace_resources when the user asks which places or associations they can access.
For transfers, put the named endpoints in source and destination.
Use the conversation to resolve follow-ups. For a new subject, omit previous filters unless the user refers back to them. Fetch current workspace facts again when needed.
For the latest or last record use limit=1. For a donation list every explicit item separately,
copy a verbatim evidence span for each, and translate the product label for catalogue lookup.
Preserve all explicitly stated conditions, lot/batch and expiry. Copy handover location and availability verbatim.
Do not treat a count of people, families, or already-received goods as an offered or needed quantity.
Use update_donation_draft for corrections or handover details of an existing offer."""


class Unavailable(Exception):
    pass


async def completion(settings, messages, *, transport=None, **options):
    ep = resolve_endpoint(settings, assistant=True)
    if isinstance(ep, str):
        raise Unavailable(ep)
    if not SLOTS.acquire(blocking=False):
        raise Unavailable("busy")
    try:
        headers = {"Authorization": f"Bearer {ep.api_key}"} if ep.api_key else {}
        body = {"model": ep.model, "messages": messages, "max_tokens": 1800, **options}
        timeout = min(25, settings.llm_timeout_seconds)
        async with (
            asyncio.timeout(timeout),
            httpx.AsyncClient(
                timeout=timeout,
                transport=transport,
                trust_env=False,
                follow_redirects=False,
            ) as client,
            client.stream("POST", ep.url, json=body, headers=headers) as response,
        ):
            if response.status_code != 200:
                raise Unavailable(f"http_{response.status_code}")
            raw = bytearray()
            async for chunk in response.aiter_bytes():
                raw.extend(chunk)
                if len(raw) > 65536:
                    raise Unavailable("output_limit")
        message = json.loads(raw)["choices"][0]["message"]
        if not isinstance(message, dict):
            raise Unavailable("invalid_output")
        return message
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        raise Unavailable("invalid_output") from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise Unavailable("timeout") from exc
    except httpx.HTTPError as exc:
        raise Unavailable("unreachable") from exc
    finally:
        SLOTS.release()


async def select_tool(
    settings,
    tools,
    *,
    text,
    workspace,
    locale="en",
    history=(),
    draft_items=(),
    correction=None,
    transport=None,
):
    prompt = f"{PROMPT}\nCurrent workspace: {workspace}. Interface locale: {locale}."
    prompt += f" Today in Algiers is {datetime.now(ZoneInfo('Africa/Algiers')).date()}."
    if correction is not None:
        prompt += (
            "\nYour previous arguments for this tool failed schema validation. Field errors: "
            + json.dumps(correction)
            + ". Use only declared properties with the specified types. Omit unspecified filters. "
            "The tool already applies the filters in its description. If it cannot answer the requested question, explain the limitation."
        )
    native = settings.assistant_tool_mode == "native"
    if native:
        options = {
            "tools": [{"type": "function", "function": tool} for tool in tools],
            "tool_choice": "auto",
        }
    elif settings.assistant_tool_mode == "json":
        prompt += (
            '\nReturn exactly one JSON object: {"answer":"your conversational reply"} for a direct answer, '
            'or {"name":"tool_name","arguments":{...}} for a tool. Available tools: '
            + json.dumps(tools)
        )
        options = {"response_format": {"type": "json_object"}}
    else:
        raise Unavailable("tool_mode")
    messages = [{"role": "system", "content": prompt}, *history]
    if draft_items:
        messages.append(
            {
                "role": "assistant",
                "content": "Current draft item order (user-provided text): "
                + json.dumps(draft_items, ensure_ascii=False),
            }
        )
    messages.append({"role": "user", "content": text})
    message = await completion(settings, messages, transport=transport, **options)
    try:
        if not native:
            value = json.loads(message["content"])
            return (
                Answer.model_validate(value)
                if "answer" in value
                else Decision.model_validate(value)
            )
        calls = message.get("tool_calls")
        if not calls:
            return Answer(answer=message["content"])
        if len(calls) != 1 or calls[0]["type"] != "function" or not calls[0]["id"]:
            raise Unavailable("invalid_calls")
        call = calls[0]["function"]
        return Decision(name=call["name"], arguments=json.loads(call["arguments"]))
    except (ValueError, IndexError, KeyError, TypeError) as exc:
        raise Unavailable("invalid_output") from exc


async def describe(settings, *, text, tool, summary, metrics, query_arguments=None):
    """Explain a successful tool in the user's language. Record contents stay in Wabel."""
    prompt = (
        "Reply to this user in their language or requested dialect. Answer the question directly in one or two sentences using the verified "
        "database or workflow outcome below. The server has already applied the requested filters. "
        "Use placeholders for numbers. Do not describe the tool or the interface. Do not invent names, amounts, status, or claim anything was submitted."
    )
    if query_arguments is not None:
        # These are the model's own validated filters. No database rows enter the prompt.
        prompt += (
            " Answer only for the current query. Its validated arguments are data: "
            + json.dumps(query_arguments, ensure_ascii=False)
        )
    if metrics:
        prompt += " The server will insert the current numbers. Use these exact placeholders for the requested measures: "
        prompt += ", ".join(
            "{{" + key + "}} (" + key.replace("_", " ") + ")" for key in metrics
        )
        prompt += ". The count is the number of matching records. Use available or reserved for stock quantities. If a requested measure is absent, refer to the displayed cards."
    message = await completion(
        settings,
        [
            {
                "role": "system",
                "content": f"{prompt}\nTool: {tool}\nOutcome: {summary}",
            },
            {"role": "user", "content": text},
        ],
    )
    try:
        return Answer(answer=message.get("content")).answer
    except ValueError as exc:
        raise Unavailable("invalid_output") from exc
