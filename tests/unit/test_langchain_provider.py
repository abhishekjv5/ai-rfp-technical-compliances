import asyncio
import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from langsmith.utils import tracing_is_enabled

from backend.ai.execution import AIExecutor, Limits
from backend.ai.gemini_pilot import Capacity, sample
from backend.ai.langchain_provider import ChatBinding, LangChainProvider
from backend.core.exceptions import AIProviderError, AIResponseError

pytestmark = pytest.mark.unit
ANSWER = '{"usable_tb":100,"evidence":[{"source_id":"sample","quote":"Usable capacity is 100 TB."}]}'


def execute(fn):
    request = sample()

    def bind(task, schema):
        assert task == request and schema is Capacity
        return ChatBinding(RunnableLambda(fn), "offline", "test-chat")

    return asyncio.run(AIExecutor(Limits(attempts=1)).generate(
        LangChainProvider(bind), request, Capacity,
    ))


def test_prompt_and_metadata(monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    async def chat(prompt):
        assert not tracing_is_enabled()
        system, human = prompt.to_messages()
        assert system.content == sample().instructions
        assert json.loads(human.content) == [sample().sources[0].model_dump()]
        return AIMessage(content=ANSWER, response_metadata={"model_name": "test-v1"},
                         usage_metadata={"input_tokens": 15, "output_tokens": 9, "total_tokens": 24})

    result = execute(chat)
    assert result.output.usable_tb == 100
    assert result.metadata.resolved_model == "test-v1"
    assert result.metadata.usage.output_tokens == 9
    with pytest.raises(AIResponseError):
        result.require_live()


@pytest.mark.parametrize("message", [
    AIMessage(content=ANSWER, response_metadata={"finish_reason": "length"}),
    AIMessage(content=ANSWER, additional_kwargs={"refusal": "no"}),
    AIMessage(content=ANSWER, response_metadata={"usage": {"input_tokens": -1}}),
    AIMessage(content=ANSWER.replace("100 TB", "999 TB")),
    AIMessage(content="not json"),
    AIMessage(content=ANSWER.replace("100,", '100,"usable_tb":101,')),
    AIMessage(content=[{"type": "text", "text": ANSWER}]),
])
def test_rejected_output(message):
    with pytest.raises(AIResponseError):
        execute(lambda _: message)


def test_safe_failure():
    def fail(_):
        raise RuntimeError("private data")

    with pytest.raises(AIProviderError) as error:
        execute(fail)
    assert "private data" not in str(error.value)
