"""Pub/Sub v1: topics, subscriptions, publish, pull/ack with redelivery, push delivery."""

from __future__ import annotations

import base64
from typing import Any

from ...domain.errors import AlreadyExists, InvalidArgument, NotFound
from ...domain.names import parse
from ..ports import PushDelivery
from .base import IamPolicyMixin, ServiceDeps

TOPICS = "pubsub_topics"
SUBSCRIPTIONS = "pubsub_subscriptions"
MESSAGES = "pubsub_messages"

DEFAULT_ACK_DEADLINE_SECONDS = 10


class PubSubService(IamPolicyMixin):
    def __init__(self, deps: ServiceDeps, push: PushDelivery | None = None):
        self.deps = deps
        self.push = push

    # --- topics -------------------------------------------------------------------------
    def create_topic(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        parse(name, "projects", "topics")
        if self.deps.store.get(TOPICS, name) is not None:
            raise AlreadyExists(f"Topic already exists: {name}")
        topic = {
            "name": name,
            "labels": payload.get("labels", {}),
        }
        # Only echoed when the caller set it. Real Pub/Sub leaves it unset on a topic, and
        # returning a default made every `terraform plan` propose removing it.
        if payload.get("messageRetentionDuration"):
            topic["messageRetentionDuration"] = payload["messageRetentionDuration"]
        # Recorded, not honoured: minis3ns stores messages in memory and encrypts nothing at
        # rest. The name has to come back so a CMEK topic reaches a stable plan.
        if payload.get("kmsKeyName"):
            topic["kmsKeyName"] = payload["kmsKeyName"]
        if "schemaSettings" in payload:
            topic["schemaSettings"] = payload["schemaSettings"]
        self.deps.store.put(TOPICS, name, topic)
        return topic

    def get_topic(self, name: str) -> dict[str, Any]:
        topic = self.deps.store.get(TOPICS, name)
        if topic is None:
            raise NotFound(f"Topic not found: {name}")
        return topic

    def list_topics(self, project: str) -> list[dict[str, Any]]:
        return [topic for _, topic in self.deps.store.scan(TOPICS, f"{project}/topics/")]

    def update_topic(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        topic = self.get_topic(name)
        topic.update(payload.get("topic", {}))
        topic["name"] = name
        self.deps.store.put(TOPICS, name, topic)
        return topic

    def delete_topic(self, name: str) -> None:
        if not self.deps.store.delete(TOPICS, name):
            raise NotFound(f"Topic not found: {name}")

    def list_topic_subscriptions(self, topic: str) -> list[str]:
        return [
            subscription["name"]
            for _, subscription in self.deps.store.scan(SUBSCRIPTIONS)
            if subscription.get("topic") == topic
        ]

    # --- subscriptions ------------------------------------------------------------------
    def create_subscription(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        parse(name, "projects", "subscriptions")
        topic = payload.get("topic")
        if not topic:
            raise InvalidArgument("Field 'topic' is required.")
        self.get_topic(topic)
        if self.deps.store.get(SUBSCRIPTIONS, name) is not None:
            raise AlreadyExists(f"Subscription already exists: {name}")

        subscription = {
            "name": name,
            "topic": topic,
            "pushConfig": payload.get("pushConfig", {}),
            "ackDeadlineSeconds": payload.get("ackDeadlineSeconds", DEFAULT_ACK_DEADLINE_SECONDS),
            "messageRetentionDuration": payload.get("messageRetentionDuration", "604800s"),
            "retainAckedMessages": payload.get("retainAckedMessages", False),
            "labels": payload.get("labels", {}),
            "enableMessageOrdering": payload.get("enableMessageOrdering", False),
            "filter": payload.get("filter", ""),
        }
        # Both are omitted rather than defaulted: a subscription without them gets neither
        # block back from real Pub/Sub, and echoing empty ones is drift on every plan.
        if payload.get("deadLetterPolicy"):
            subscription["deadLetterPolicy"] = self._dead_letter_policy(payload["deadLetterPolicy"])
        if payload.get("retryPolicy"):
            subscription["retryPolicy"] = {
                "minimumBackoff": payload["retryPolicy"].get("minimumBackoff", "10s"),
                "maximumBackoff": payload["retryPolicy"].get("maximumBackoff", "600s"),
            }
        self.deps.store.put(SUBSCRIPTIONS, name, subscription)
        return subscription

    @staticmethod
    def _dead_letter_policy(policy: dict[str, Any]) -> dict[str, Any]:
        """Where messages go once a subscriber has failed them often enough.

        The topic is not looked up: real Pub/Sub accepts one in another project, and a
        subscription whose dead-letter topic is created later in the same apply is ordinary.
        """
        return {
            "deadLetterTopic": policy.get("deadLetterTopic", ""),
            "maxDeliveryAttempts": policy.get("maxDeliveryAttempts", 5),
        }

    def get_subscription(self, name: str) -> dict[str, Any]:
        subscription = self.deps.store.get(SUBSCRIPTIONS, name)
        if subscription is None:
            raise NotFound(f"Subscription does not exist: {name}")
        return subscription

    def list_subscriptions(self, project: str) -> list[dict[str, Any]]:
        return [
            subscription
            for _, subscription in self.deps.store.scan(SUBSCRIPTIONS, f"{project}/subscriptions/")
        ]

    def update_subscription(self, name: str, payload: dict[str, Any]) -> dict[str, Any]:
        subscription = self.get_subscription(name)
        subscription.update(payload.get("subscription", {}))
        subscription["name"] = name
        self.deps.store.put(SUBSCRIPTIONS, name, subscription)
        return subscription

    def delete_subscription(self, name: str) -> None:
        if not self.deps.store.delete(SUBSCRIPTIONS, name):
            raise NotFound(f"Subscription does not exist: {name}")

    # --- messages -----------------------------------------------------------------------
    def publish(self, topic: str, messages: list[dict[str, Any]]) -> list[str]:
        self.get_topic(topic)
        if not messages:
            raise InvalidArgument("Field 'messages' must not be empty.")

        subscriptions = self.list_topic_subscriptions(topic)
        message_ids: list[str] = []
        for message in messages:
            message_id = self.deps.ids.next_id()[:16]
            message_ids.append(message_id)
            envelope = {
                "messageId": message_id,
                "data": message.get("data", ""),
                "attributes": message.get("attributes", {}),
                "publishTime": self.deps.clock.now_rfc3339(),
                "orderingKey": message.get("orderingKey", ""),
            }
            for subscription in subscriptions:
                self.deps.store.put(
                    MESSAGES,
                    f"{subscription}/{self.deps.clock.now_epoch_millis()}-{message_id}",
                    {
                        "subscription": subscription,
                        "message": envelope,
                        "ackId": self.deps.ids.next_id("ack-"),
                        "deliveryAttempt": 0,
                        "leaseExpiry": 0,
                    },
                )
        return message_ids

    def pull(self, subscription: str, max_messages: int = 1) -> list[dict[str, Any]]:
        self.get_subscription(subscription)
        now = self.deps.clock.now_epoch_millis()
        deadline = self.get_subscription(subscription)["ackDeadlineSeconds"]

        pulled: list[dict[str, Any]] = []
        for key, record in self.deps.store.scan(MESSAGES, f"{subscription}/"):
            if len(pulled) >= max(max_messages, 1):
                break
            if record["leaseExpiry"] > now:
                continue
            record["leaseExpiry"] = now + deadline * 1000
            record["deliveryAttempt"] += 1
            self.deps.store.put(MESSAGES, key, record)
            pulled.append(
                {
                    "ackId": record["ackId"],
                    "message": record["message"],
                    "deliveryAttempt": record["deliveryAttempt"],
                }
            )
        return pulled

    def acknowledge(self, subscription: str, ack_ids: list[str]) -> None:
        self.get_subscription(subscription)
        wanted = set(ack_ids)
        for key, record in list(self.deps.store.scan(MESSAGES, f"{subscription}/")):
            if record["ackId"] in wanted:
                self.deps.store.delete(MESSAGES, key)

    def modify_ack_deadline(self, subscription: str, ack_ids: list[str], seconds: int) -> None:
        """``seconds=0`` is a nack: the lease is dropped and the message redelivered."""
        self.get_subscription(subscription)
        wanted = set(ack_ids)
        now = self.deps.clock.now_epoch_millis()
        for key, record in list(self.deps.store.scan(MESSAGES, f"{subscription}/")):
            if record["ackId"] in wanted:
                record["leaseExpiry"] = now + seconds * 1000
                self.deps.store.put(MESSAGES, key, record)

    def seek(self, subscription: str) -> dict[str, Any]:
        """Only ``seek to now`` is meaningful without message history: drop the backlog."""
        self.get_subscription(subscription)
        for key, _ in list(self.deps.store.scan(MESSAGES, f"{subscription}/")):
            self.deps.store.delete(MESSAGES, key)
        return {}

    async def deliver_push_messages(self, subscription_name: str) -> int:
        """Push subscriptions: POST each pending message to the configured endpoint."""
        subscription = self.get_subscription(subscription_name)
        endpoint = subscription.get("pushConfig", {}).get("pushEndpoint")
        if not endpoint or self.push is None:
            return 0

        delivered = 0
        for pulled in self.pull(subscription_name, max_messages=100):
            body = {"message": pulled["message"], "subscription": subscription_name}
            if await self.push.deliver(endpoint, body):
                self.acknowledge(subscription_name, [pulled["ackId"]])
                delivered += 1
        return delivered


def encode_data(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")
