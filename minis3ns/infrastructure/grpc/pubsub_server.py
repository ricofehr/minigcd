"""Pub/Sub over gRPC, so ``PUBSUB_EMULATOR_HOST`` works with the stock client library.

The generated *servicer* base classes are not shipped by ``google-cloud-pubsub`` — only the
client-side stubs are — so the service is registered through gRPC's generic handler API and
the protobuf types are reused for serialisation. Both are re-exported by the client library,
which keeps this adapter free of a code-generation step.

Requires the ``grpc`` extra plus ``google-cloud-pubsub``; without them the server is skipped
and the REST surface on the main port remains available.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent import futures
from typing import TYPE_CHECKING, Any, Callable, Iterator

from ...domain.errors import ApiError

if TYPE_CHECKING:
    from ...context import Context

logger = logging.getLogger("minis3ns.grpc.pubsub")

PUBLISHER = "google.pubsub.v1.Publisher"
SUBSCRIBER = "google.pubsub.v1.Subscriber"

STREAMING_POLL_SECONDS = 0.2
STREAMING_BATCH_SIZE = 100

MAX_WORKERS = 64
"""Each open StreamingPull holds a worker for the life of the stream, plus one for its
inbound reader, so the pool has to be well above the number of expected subscribers."""

GRPC_CODE_BY_STATUS = {
    "INVALID_ARGUMENT": "INVALID_ARGUMENT",
    "NOT_FOUND": "NOT_FOUND",
    "ALREADY_EXISTS": "ALREADY_EXISTS",
    "PERMISSION_DENIED": "PERMISSION_DENIED",
    "UNAUTHENTICATED": "UNAUTHENTICATED",
    "FAILED_PRECONDITION": "FAILED_PRECONDITION",
    "UNIMPLEMENTED": "UNIMPLEMENTED",
    "INTERNAL": "INTERNAL",
}


class PubSubGrpcUnavailable(RuntimeError):
    """Raised when the optional gRPC dependencies are missing."""


def _imports() -> tuple[Any, Any, Any]:
    try:
        import grpc
        from google.protobuf import empty_pb2
        from google.pubsub_v1 import types
    except ImportError as error:  # pragma: no cover - depends on optional extras
        raise PubSubGrpcUnavailable(
            "gRPC Pub/Sub needs the optional dependencies: "
            "pip install 'minis3ns[grpc]' google-cloud-pubsub"
        ) from error
    return grpc, types, empty_pb2


def build_server(context: "Context", address: str) -> Any:
    """Create (but do not start) the gRPC server."""
    grpc, types, empty_pb2 = _imports()

    def to_dict(message: Any) -> dict[str, Any]:
        """Proto to the camelCase dict shape the use cases already speak."""
        return type(message).to_dict(message, preserving_proto_field_name=False)

    def from_dict(message_type: Any, payload: dict[str, Any]) -> Any:
        """Dict back to proto.

        Goes through JSON rather than the proto-plus constructor: the constructor only
        accepts snake_case field names, while the use cases speak the camelCase names the
        REST surface uses.
        """
        return message_type.from_json(json.dumps(payload), ignore_unknown_fields=True)

    def guard(function: Callable[[Any], Any]) -> Callable[[Any, Any], Any]:
        def wrapper(request: Any, servicer_context: Any) -> Any:
            try:
                return function(request)
            except ApiError as error:
                code = getattr(grpc.StatusCode, GRPC_CODE_BY_STATUS.get(error.status, "INTERNAL"))
                servicer_context.abort(code, error.message)

        return wrapper

    service = context.pubsub

    # --- publisher ----------------------------------------------------------------------
    def create_topic(request: Any) -> Any:
        payload = to_dict(request)
        return from_dict(types.Topic, service.create_topic(payload.pop("name"), payload))

    def get_topic(request: Any) -> Any:
        return from_dict(types.Topic, service.get_topic(request.topic))

    def list_topics(request: Any) -> Any:
        return from_dict(types.ListTopicsResponse, {"topics": service.list_topics(request.project)})

    def delete_topic(request: Any) -> None:
        service.delete_topic(request.topic)

    def publish(request: Any) -> Any:
        payload = to_dict(request)
        ids = service.publish(payload["topic"], payload.get("messages", []))
        return from_dict(types.PublishResponse, {"messageIds": ids})

    def list_topic_subscriptions(request: Any) -> Any:
        return from_dict(
            types.ListTopicSubscriptionsResponse,
            {"subscriptions": service.list_topic_subscriptions(request.topic)},
        )

    # --- subscriber ---------------------------------------------------------------------
    def create_subscription(request: Any) -> Any:
        payload = to_dict(request)
        return from_dict(
            types.Subscription, service.create_subscription(payload.pop("name"), payload)
        )

    def get_subscription(request: Any) -> Any:
        return from_dict(types.Subscription, service.get_subscription(request.subscription))

    def list_subscriptions(request: Any) -> Any:
        return from_dict(
            types.ListSubscriptionsResponse,
            {"subscriptions": service.list_subscriptions(request.project)},
        )

    def delete_subscription(request: Any) -> None:
        service.delete_subscription(request.subscription)

    def pull(request: Any) -> Any:
        messages = service.pull(request.subscription, request.max_messages or 1)
        return from_dict(types.PullResponse, {"receivedMessages": messages})

    def acknowledge(request: Any) -> None:
        service.acknowledge(request.subscription, list(request.ack_ids))

    def modify_ack_deadline(request: Any) -> None:
        service.modify_ack_deadline(
            request.subscription, list(request.ack_ids), request.ack_deadline_seconds
        )

    def streaming_pull(requests: Iterator[Any], servicer_context: Any) -> Iterator[Any]:
        """Long-lived duplex stream: the first request names the subscription.

        Requests and responses are genuinely independent here — the client keeps sending acks
        while the server keeps pushing messages — so the inbound stream is drained on its own
        thread. Reading it inline would block delivery until the client happened to speak,
        which is exactly what ``SubscriberClient.subscribe()`` never does when it has nothing
        to acknowledge.
        """
        state: dict[str, str] = {"subscription": ""}

        def drain_requests() -> None:
            for request in requests:
                if request.subscription:
                    state["subscription"] = request.subscription
                if request.ack_ids and state["subscription"]:
                    service.acknowledge(state["subscription"], list(request.ack_ids))

        reader = threading.Thread(target=drain_requests, daemon=True)
        reader.start()

        try:
            while servicer_context.is_active():
                subscription = state["subscription"]
                if not subscription:
                    time.sleep(STREAMING_POLL_SECONDS)
                    continue
                messages = service.pull(subscription, max_messages=STREAMING_BATCH_SIZE)
                if messages:
                    yield from_dict(types.StreamingPullResponse, {"receivedMessages": messages})
                else:
                    time.sleep(STREAMING_POLL_SECONDS)
        except ApiError as error:
            code = getattr(grpc.StatusCode, GRPC_CODE_BY_STATUS.get(error.status, "INTERNAL"))
            servicer_context.abort(code, error.message)

    def unary(function: Callable[[Any], Any], request_type: Any, response_type: Any) -> Any:
        return grpc.unary_unary_rpc_method_handler(
            guard(function),
            request_deserializer=request_type.deserialize,
            response_serializer=response_type.serialize,
        )

    def empty_handler(function: Callable[[Any], None], request_type: Any) -> Any:
        def call(request: Any) -> Any:
            function(request)
            return empty_pb2.Empty()

        return grpc.unary_unary_rpc_method_handler(
            guard(call),
            request_deserializer=request_type.deserialize,
            response_serializer=empty_pb2.Empty.SerializeToString,
        )

    publisher_handlers = {
        "CreateTopic": unary(create_topic, types.Topic, types.Topic),
        "GetTopic": unary(get_topic, types.GetTopicRequest, types.Topic),
        "ListTopics": unary(list_topics, types.ListTopicsRequest, types.ListTopicsResponse),
        "DeleteTopic": empty_handler(delete_topic, types.DeleteTopicRequest),
        "Publish": unary(publish, types.PublishRequest, types.PublishResponse),
        "ListTopicSubscriptions": unary(
            list_topic_subscriptions,
            types.ListTopicSubscriptionsRequest,
            types.ListTopicSubscriptionsResponse,
        ),
    }
    subscriber_handlers = {
        "CreateSubscription": unary(create_subscription, types.Subscription, types.Subscription),
        "GetSubscription": unary(
            get_subscription, types.GetSubscriptionRequest, types.Subscription
        ),
        "ListSubscriptions": unary(
            list_subscriptions, types.ListSubscriptionsRequest, types.ListSubscriptionsResponse
        ),
        "DeleteSubscription": empty_handler(delete_subscription, types.DeleteSubscriptionRequest),
        "Pull": unary(pull, types.PullRequest, types.PullResponse),
        "Acknowledge": empty_handler(acknowledge, types.AcknowledgeRequest),
        "ModifyAckDeadline": empty_handler(modify_ack_deadline, types.ModifyAckDeadlineRequest),
        "StreamingPull": grpc.stream_stream_rpc_method_handler(
            streaming_pull,
            request_deserializer=types.StreamingPullRequest.deserialize,
            response_serializer=types.StreamingPullResponse.serialize,
        ),
    }

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=MAX_WORKERS))
    server.add_generic_rpc_handlers(
        (
            grpc.method_handlers_generic_handler(PUBLISHER, publisher_handlers),
            grpc.method_handlers_generic_handler(SUBSCRIBER, subscriber_handlers),
        )
    )
    server.add_insecure_port(address)
    return server


def serve(context: "Context", address: str) -> Any | None:
    """Start the gRPC server, or return ``None`` when the optional extras are missing."""
    try:
        server = build_server(context, address)
    except PubSubGrpcUnavailable as error:
        logger.info("Pub/Sub gRPC disabled: %s", error)
        return None
    server.start()
    logger.info("Pub/Sub gRPC listening on %s (set PUBSUB_EMULATOR_HOST to it)", address)
    return server
