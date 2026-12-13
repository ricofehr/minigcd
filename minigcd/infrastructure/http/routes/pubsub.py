"""Pub/Sub v1 REST routes."""

from __future__ import annotations

from typing import TYPE_CHECKING

from starlette.requests import Request
from starlette.responses import Response

from ..envelope import json_response
from ..router import Router, read_json

if TYPE_CHECKING:
    from ....context import Context


def build(context: "Context") -> list[Router]:
    router = Router("pubsub")
    service = context.pubsub

    # --- IAM, on topics and subscriptions alike ------------------------------------------
    @router.get("/v1/{resource=**}:getIamPolicy")
    async def get_iam_policy(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_iam_policy(params["resource"]))

    @router.post("/v1/{resource=**}:setIamPolicy")
    async def set_iam_policy(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.set_iam_policy(params["resource"], body))

    @router.post("/v1/{resource=**}:testIamPermissions")
    async def test_iam_permissions(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(
            service.test_iam_permissions(params["resource"], body.get("permissions", []))
        )

    # --- custom methods first: their literal suffix disambiguates the resource path ------
    @router.post("/v1/projects/{project}/topics/{topic}:publish")
    async def publish(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        ids = service.publish(_topic(params), body.get("messages", []))
        await _flush_push_subscriptions(context, _topic(params))
        return json_response({"messageIds": ids})

    @router.post("/v1/projects/{project}/subscriptions/{subscription}:pull")
    async def pull(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        messages = service.pull(_subscription(params), int(body.get("maxMessages", 1)))
        return json_response({"receivedMessages": messages})

    @router.post("/v1/projects/{project}/subscriptions/{subscription}:acknowledge")
    async def acknowledge(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        service.acknowledge(_subscription(params), body.get("ackIds", []))
        return json_response({})

    @router.post("/v1/projects/{project}/subscriptions/{subscription}:modifyAckDeadline")
    async def modify_ack_deadline(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        service.modify_ack_deadline(
            _subscription(params), body.get("ackIds", []), int(body.get("ackDeadlineSeconds", 0))
        )
        return json_response({})

    @router.post("/v1/projects/{project}/subscriptions/{subscription}:seek")
    async def seek(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.seek(_subscription(params)))

    # --- topics -------------------------------------------------------------------------
    @router.put("/v1/projects/{project}/topics/{topic}")
    async def create_topic(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_topic(_topic(params), body))

    @router.get("/v1/projects/{project}/topics/{topic}/subscriptions")
    async def list_topic_subscriptions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"subscriptions": service.list_topic_subscriptions(_topic(params))})

    @router.get("/v1/projects/{project}/topics/{topic}")
    async def get_topic(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_topic(_topic(params)))

    @router.patch("/v1/projects/{project}/topics/{topic}")
    async def update_topic(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_topic(_topic(params), body))

    @router.delete("/v1/projects/{project}/topics/{topic}")
    async def delete_topic(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_topic(_topic(params))
        return json_response({})

    @router.get("/v1/projects/{project}/topics")
    async def list_topics(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response({"topics": service.list_topics(f"projects/{params['project']}")})

    # --- subscriptions ------------------------------------------------------------------
    @router.put("/v1/projects/{project}/subscriptions/{subscription}")
    async def create_subscription(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        context.ensure_project(params["project"])
        return json_response(service.create_subscription(_subscription(params), body))

    @router.get("/v1/projects/{project}/subscriptions/{subscription}")
    async def get_subscription(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(service.get_subscription(_subscription(params)))

    @router.patch("/v1/projects/{project}/subscriptions/{subscription}")
    async def update_subscription(request: Request, params: dict[str, str]) -> Response:
        body = await read_json(request)
        return json_response(service.update_subscription(_subscription(params), body))

    @router.delete("/v1/projects/{project}/subscriptions/{subscription}")
    async def delete_subscription(request: Request, params: dict[str, str]) -> Response:
        del request
        service.delete_subscription(_subscription(params))
        return json_response({})

    @router.get("/v1/projects/{project}/subscriptions")
    async def list_subscriptions(request: Request, params: dict[str, str]) -> Response:
        del request
        return json_response(
            {"subscriptions": service.list_subscriptions(f"projects/{params['project']}")}
        )

    return [router]


def _topic(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/topics/{params['topic']}"


def _subscription(params: dict[str, str]) -> str:
    return f"projects/{params['project']}/subscriptions/{params['subscription']}"


async def _flush_push_subscriptions(context: "Context", topic: str) -> None:
    """Publishing is what triggers push delivery; there is no background dispatcher."""
    for name in context.pubsub.list_topic_subscriptions(topic):
        subscription = context.pubsub.get_subscription(name)
        if subscription.get("pushConfig", {}).get("pushEndpoint"):
            await context.pubsub.deliver_push_messages(name)
