import json
import os
import urllib.error
import urllib.request

import legal_search_core as core

DEFAULT_MODEL = "gpt-5.4-mini"
RESPONSES_URL = "https://api.openai.com/v1/responses"


class OpenAIAnswerError(Exception):
    """User-facing error for OpenAI answer generation failures."""


def api_key_available():
    return bool(secret_value("OPENAI_API_KEY"))


def model_name():
    return secret_value("OPENAI_MODEL") or DEFAULT_MODEL


def secret_value(name):
    value = os.environ.get(name)
    if value:
        return value
    try:
        import streamlit as st

        return st.secrets.get(name)
    except Exception:
        return None


def build_context(rows, max_chars=18000):
    chunks = []
    used = 0
    for index, row in enumerate(rows, 1):
        text = core.compact_text(row["text"], 1800)
        citation = core.row_citation(row)
        chunk = (
            f"[{index}] {citation}\n"
            f"Classification: {row['classification'] or 'Not classified'}\n"
            f"Text: {text}"
        )
        if used + len(chunk) > max_chars:
            break
        chunks.append(chunk)
        used += len(chunk)
    return "\n\n".join(chunks)


def build_prompt(query, rows):
    context = build_context(rows)
    return f"""Question:
{query}

Retrieved legal chunks:
{context}

Write a user-friendly legal research answer for a non-lawyer. Use only the retrieved chunks above.

Rules:
- Do not add legal facts, timelines, fees, authorities, appeal paths, documents, or penalties unless they appear in the chunks.
- Cite every legal claim with bracket citations like [1], [2]. Use the numbers from the retrieved chunks.
- If a requested detail is missing, say "Not found in the retrieved chunks."
- Preserve uncertainty and conflicts.
- This is legal research support, not legal advice.

Format:
### Short answer
2-5 sentences.

### What the cited law says
Bullets with the exact Act/section idea in plain English and bracket citations.

### Who has power / who must act
Plain English. Say missing if not found.

### Procedure
Numbered steps if found. Say missing if not found.

### Documents / approvals
Bullets if found. Say missing if not found.

### Appeal / risk
Bullets if found. Say missing if not found.

### Confidence
High, Medium, or Low with one sentence explaining why."""


def generate_digestible_answer(query, rows, model=None):
    if not rows:
        return "### Short answer\nNo answer can be generated because no legal chunks were retrieved."

    api_key = secret_value("OPENAI_API_KEY")
    if not api_key:
        raise OpenAIAnswerError("OPENAI_API_KEY is not set.")

    payload = {
        "model": model or model_name(),
        "reasoning": {"effort": "low"},
        "instructions": (
            "You are a careful Rajasthan legal-research assistant. You make legal search results easier "
            "to understand, but you never go beyond the retrieved citations."
        ),
        "input": build_prompt(query, rows),
    }
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        RESPONSES_URL,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise OpenAIAnswerError(f"OpenAI API returned HTTP {exc.code}: {detail[:500]}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise OpenAIAnswerError(f"Could not reach OpenAI API: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise OpenAIAnswerError("OpenAI API returned invalid JSON.") from exc

    output_text = body.get("output_text")
    if output_text:
        return output_text

    texts = []
    for item in body.get("output", []):
        for content in item.get("content", []):
            text = content.get("text")
            if text:
                texts.append(text)
    if texts:
        return "\n\n".join(texts)
    raise OpenAIAnswerError("OpenAI API response did not include text output.")
