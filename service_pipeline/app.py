import asyncio
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import ConfigDict, Field, field_validator
from fastapi.responses import FileResponse
from iat_service.iat_app import IATApp
from iat_service.router import IATRouter
from iat_service.models import (
    IATRequest,
    IATResponse,
    IATServiceConfig,
    IATAppRouters,
    IATRouterArgs,
)

from agent_pipeline.run_agent import build_card_agent
from agent_pipeline.session_cache import SessionCache


class CardChatRequest(IATRequest):
    model_config = ConfigDict(
        populate_by_name=False,
        validate_by_name=False,
        validate_by_alias=True,
        alias_generator=None,
    )

    message: str = Field(min_length=1, validation_alias="question")
    conversation_id: str | None = None

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message must not be empty.")
        return value


class CardChatResponse(IATResponse):
    model_config = ConfigDict(
        populate_by_name=True,
        alias_generator=None,
    )

    status: Literal["COMPLETE", "ERROR"]
    conversation_id: str
    request_id: str
    answer: str | None
    next_step: str | None
    error: str | None


class CardPolicyService:
    def __init__(self):
        # Cache case state, not the compiled graph.
        self.sessions = SessionCache(ttl_seconds=1800, max_entries=500)
        self.graph = None
        self.lock = asyncio.Lock()

    async def _get_graph(self):
        if self.graph is None:
            self.graph = await build_card_agent()
        return self.graph

    async def chat(self, request: CardChatRequest) -> CardChatResponse:
        async with self.lock:
            try:
                graph = await self._get_graph()
            except Exception as error:
                raise HTTPException(
                    status_code=503,
                    detail=f"Card agent initialization failed: {error}",
                ) from error

            conversation_id = request.conversation_id

            if conversation_id is None:
                conversation_id = "conv-" + uuid4().hex
                case_state = {}
            else:
                case_state = self.sessions.get(conversation_id)
                if case_state is None:
                    raise HTTPException(
                        status_code=404,
                        detail=(
                            "Conversation not found or expired. "
                            "Start a new case."
                        ),
                    )

            input_state = {
                **case_state,
                "latest_user_message": request.message,
            }

            try:
                updated_state = await graph.ainvoke(input_state)
            except Exception as error:
                raise HTTPException(
                    status_code=500,
                    detail=f"Card agent turn failed: {error}",
                ) from error

            # Save the graph's complete state for the next turn.
            self.sessions.set(conversation_id, updated_state)

            answer = (
                updated_state.get("final_response")
                or updated_state.get("clarification_question")
                or "I couldn’t complete the request with the available information."
            )

            return CardChatResponse(
                status="COMPLETE",
                conversation_id=conversation_id,
                request_id="req-" + uuid4().hex,
                answer=answer,
                next_step=updated_state.get("next_step"),
                error=None,
            )


class CardChatRouter(IATRouter):
    async def __call__(self, request: CardChatRequest) -> CardChatResponse:
        service = self.additional_kwargs["card_policy_service"]
        return await service.chat(request)


service = CardPolicyService()

chat_router = IATAppRouters(
    label="chat",
    router_class=CardChatRouter,
    router_args=IATRouterArgs(
        path="/chat",
        methods=["POST"],
        response_model=CardChatResponse,
    ),
    additional_kwargs={
        "card_policy_service": service,
    },
)

config = IATServiceConfig(
    routers={"chat": chat_router},
)

iat_application = IATApp(
    config=config,
    router_args=[chat_router],
    middlewares=[],
    shutdown_hooks={},
    health_checks_calls={},
)

app = iat_application.app
app.title = "Card Policy Explainer"
app.version = "1.0.0"


POLICY_PDF = (
    Path(__file__).resolve().parents[1]
    / "knowledge-base"
    / "Demo_Card_Policy.pdf"
)


@app.get("/sources/demo-card-policy.pdf", include_in_schema=False)
async def demo_card_policy_pdf():
    if not POLICY_PDF.is_file():
        raise HTTPException(status_code=404, detail="Demo policy PDF not found.")

    return FileResponse(
        POLICY_PDF,
        media_type="application/pdf",
        filename=POLICY_PDF.name,
        content_disposition_type="inline",
    )

FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"

app.mount(
    "/ui",
    StaticFiles(directory=FRONTEND_DIR, html=True),
    name="ui",
)