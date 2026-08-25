"""A persona's TTS chain must be closed when the persona stops speaking.

Every persona builds its own chain in ``__init__``. Nothing closed them, so a
call routed Triage -> Billing -> Technical ended with three live provider chains
-- and each FallbackAdapter that had already failed a synthesis kept a recovery
task probing that provider for the rest of the worker's life. On a deployment
where the fallback list resolves to a single usable provider, every one of those
loops targets the same endpoint.

The audit in RAPPORT_AUDIT_FUITE_TTS_CARTESIA.md measured six chains built and
zero closed for one call.
"""
from __future__ import annotations

import pytest
from providers import tts as tts_module
from tools.voice_flow import release_persona_tts


class _Child:
    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


class _Chain:
    def __init__(self, children) -> None:
        self.closed = False
        setattr(self, tts_module._CHILDREN_ATTR, tuple(children))

    async def aclose(self) -> None:
        self.closed = True


class _Agent:
    def __init__(self, tts) -> None:
        self.tts = tts


@pytest.mark.asyncio
async def test_release_closes_the_adapter_and_every_provider_under_it() -> None:
    children = [_Child(), _Child()]
    chain = _Chain(children)

    await tts_module.release(chain)

    assert chain.closed
    assert all(child.closed for child in children), (
        "FallbackAdapter.aclose() does not close the adapters it wraps - "
        "closing only the wrapper leaves every provider connection pool open"
    )


@pytest.mark.asyncio
async def test_release_never_raises_on_a_failing_provider() -> None:
    class _Angry(_Child):
        async def aclose(self) -> None:
            raise RuntimeError("provider refused to close")

    chain = _Chain([_Angry(), _Child()])
    await tts_module.release(chain)  # must not raise
    assert chain.closed


@pytest.mark.asyncio
async def test_release_persona_tts_handles_an_agent_without_a_voice() -> None:
    from livekit.agents.types import NOT_GIVEN

    await release_persona_tts(_Agent(None))
    await release_persona_tts(_Agent(NOT_GIVEN))


@pytest.mark.asyncio
async def test_release_persona_tts_closes_the_personas_own_chain() -> None:
    chain = _Chain([_Child()])
    await release_persona_tts(_Agent(chain))
    assert chain.closed
