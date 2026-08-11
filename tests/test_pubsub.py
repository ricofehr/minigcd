"""Pub/Sub REST surface, including ack, nack and push delivery."""

from __future__ import annotations

import base64

import pytest

from .conftest import PROJECT

TOPIC = f"/pubsub/v1/projects/{PROJECT}/topics/orders"
SUBSCRIPTION = f"/pubsub/v1/projects/{PROJECT}/subscriptions/orders-sub"


@pytest.fixture
def topic(client) -> str:
    assert client.put(TOPIC, json={}).status_code == 200
    return f"projects/{PROJECT}/topics/orders"


@pytest.fixture
def subscription(client, topic) -> str:
    assert client.put(SUBSCRIPTION, json={"topic": topic}).status_code == 200
    return f"projects/{PROJECT}/subscriptions/orders-sub"


class TestTopics:
    def test_create_and_get(self, client, topic):
        assert client.get(TOPIC).json()["name"] == topic

    def test_duplicate_conflicts(self, client, topic):
        del topic
        assert client.put(TOPIC, json={}).status_code == 409

    def test_list(self, client, topic):
        names = [
            item["name"]
            for item in client.get(f"/pubsub/v1/projects/{PROJECT}/topics").json()["topics"]
        ]
        assert names == [topic]

    def test_kms_key_is_echoed_only_when_it_was_sent(self, client):
        """Recorded, not honoured — but a CMEK topic never reaches a stable plan without it."""
        key = "projects/p/locations/u-france-east1/keyRings/kr/cryptoKeys/k"
        client.put(f"/pubsub/v1/projects/{PROJECT}/topics/encrypted", json={"kmsKeyName": key})
        assert (
            client.get(f"/pubsub/v1/projects/{PROJECT}/topics/encrypted").json()["kmsKeyName"]
            == key
        )

    def test_topic_without_a_key_omits_the_field(self, client, topic):
        del topic
        assert "kmsKeyName" not in client.get(TOPIC).json()

    def test_iam_policy_round_trips(self, client, topic):
        """Least-privilege publisher and subscriber bindings need this; Terraform sets them."""
        binding = {
            "role": "roles/pubsub.publisher",
            "members": [f"serviceAccount:app@{PROJECT}.iam.gserviceaccount.com"],
        }
        response = client.post(f"{TOPIC}:setIamPolicy", json={"policy": {"bindings": [binding]}})
        assert response.status_code == 200

        policy = client.get(f"{TOPIC}:getIamPolicy").json()
        assert policy["bindings"] == [binding]

    def test_test_iam_permissions_answers_for_a_topic(self, client, topic):
        del topic
        response = client.post(
            f"{TOPIC}:testIamPermissions", json={"permissions": ["pubsub.topics.publish"]}
        )
        assert response.json()["permissions"] == ["pubsub.topics.publish"]

    def test_delete(self, client, topic):
        del topic
        assert client.delete(TOPIC).status_code == 200
        assert client.get(TOPIC).status_code == 404

    def test_get_unknown(self, client):
        assert client.get(TOPIC).status_code == 404


class TestMessages:
    def test_publish_without_a_subscription_drops_the_message(self, client, topic):
        del topic
        response = client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})
        assert len(response.json()["messageIds"]) == 1

    def test_publish_then_pull(self, client, subscription):
        del subscription
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("hello")}]})
        received = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()[
            "receivedMessages"
        ]
        assert len(received) == 1
        assert _decode(received[0]["message"]["data"]) == "hello"
        assert received[0]["deliveryAttempt"] == 1

    def test_attributes_and_ordering_key_survive(self, client, subscription):
        del subscription
        client.post(
            f"{TOPIC}:publish",
            json={
                "messages": [
                    {"data": _encode("x"), "attributes": {"k": "v"}, "orderingKey": "key-1"}
                ]
            },
        )
        message = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 1}).json()[
            "receivedMessages"
        ][0]["message"]
        assert message["attributes"] == {"k": "v"}
        assert message["orderingKey"] == "key-1"

    def test_pull_leases_so_a_second_pull_sees_nothing(self, client, subscription):
        del subscription
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})
        client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10})
        again = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()
        assert again["receivedMessages"] == []

    def test_max_messages_is_honoured(self, client, subscription):
        del subscription
        client.post(
            f"{TOPIC}:publish",
            json={"messages": [{"data": _encode(str(index))} for index in range(5)]},
        )
        received = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 2}).json()
        assert len(received["receivedMessages"]) == 2

    def test_acknowledge_removes_the_message(self, client, subscription):
        del subscription
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})
        received = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 1}).json()[
            "receivedMessages"
        ]
        client.post(f"{SUBSCRIPTION}:acknowledge", json={"ackIds": [received[0]["ackId"]]})
        client.post(
            f"{SUBSCRIPTION}:modifyAckDeadline", json={"ackIds": [], "ackDeadlineSeconds": 0}
        )
        assert (
            client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()["receivedMessages"]
            == []
        )

    def test_nack_redelivers_and_counts_the_attempt(self, client, subscription):
        del subscription
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})
        first = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 1}).json()[
            "receivedMessages"
        ][0]
        client.post(
            f"{SUBSCRIPTION}:modifyAckDeadline",
            json={"ackIds": [first["ackId"]], "ackDeadlineSeconds": 0},
        )
        second = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 1}).json()[
            "receivedMessages"
        ][0]
        assert second["deliveryAttempt"] == 2

    def test_seek_drops_the_backlog(self, client, subscription):
        del subscription
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})
        client.post(f"{SUBSCRIPTION}:seek", json={})
        assert (
            client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()["receivedMessages"]
            == []
        )


class TestSubscriptions:
    def test_create_requires_an_existing_topic(self, client):
        response = client.put(SUBSCRIPTION, json={"topic": f"projects/{PROJECT}/topics/absent"})
        assert response.status_code == 404

    def test_create_requires_a_topic_field(self, client, topic):
        del topic
        assert client.put(SUBSCRIPTION, json={}).status_code == 400

    def test_defaults(self, client, subscription):
        del subscription
        body = client.get(SUBSCRIPTION).json()
        assert body["ackDeadlineSeconds"] == 10
        assert body["messageRetentionDuration"] == "604800s"

    def test_defaults_omit_the_optional_policies(self, client, subscription):
        """Real Pub/Sub returns neither block on a plain subscription, and echoing an empty
        one is drift on every plan."""
        del subscription
        body = client.get(SUBSCRIPTION).json()
        assert "deadLetterPolicy" not in body
        assert "retryPolicy" not in body

    def test_dead_letter_and_retry_policies_round_trip(self, client, topic):
        dead_letter = f"projects/{PROJECT}/topics/orders-dead-letter"
        client.put(f"/pubsub/v1/projects/{PROJECT}/topics/orders-dead-letter", json={})
        client.put(
            SUBSCRIPTION,
            json={
                "topic": topic,
                "deadLetterPolicy": {"deadLetterTopic": dead_letter, "maxDeliveryAttempts": 5},
                "retryPolicy": {"minimumBackoff": "10s", "maximumBackoff": "600s"},
            },
        )
        body = client.get(SUBSCRIPTION).json()
        assert body["deadLetterPolicy"] == {
            "deadLetterTopic": dead_letter,
            "maxDeliveryAttempts": 5,
        }
        assert body["retryPolicy"] == {"minimumBackoff": "10s", "maximumBackoff": "600s"}

    def test_a_dead_letter_topic_need_not_exist_yet(self, client, topic):
        """Real Pub/Sub accepts a topic in another project, or one created later in the same
        apply — validating it here would reject an ordinary configuration."""
        response = client.put(
            SUBSCRIPTION,
            json={
                "topic": topic,
                "deadLetterPolicy": {"deadLetterTopic": f"projects/{PROJECT}/topics/later"},
            },
        )
        assert response.status_code == 200

    def test_topic_lists_its_subscriptions(self, client, subscription):
        assert client.get(f"{TOPIC}/subscriptions").json()["subscriptions"] == [subscription]

    def test_delete(self, client, subscription):
        del subscription
        assert client.delete(SUBSCRIPTION).status_code == 200
        assert client.get(SUBSCRIPTION).status_code == 404


class TestPushDelivery:
    def test_publish_delivers_to_the_push_endpoint(self, client, topic, monkeypatch):
        delivered: list[dict] = []

        async def fake_deliver(endpoint: str, payload: dict) -> bool:
            delivered.append({"endpoint": endpoint, "payload": payload})
            return True

        monkeypatch.setattr(client.app.state.context.pubsub.push, "deliver", fake_deliver)
        client.put(
            SUBSCRIPTION,
            json={"topic": topic, "pushConfig": {"pushEndpoint": "http://localhost:9/hook"}},
        )
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("pushed")}]})

        assert len(delivered) == 1
        assert delivered[0]["endpoint"] == "http://localhost:9/hook"
        assert _decode(delivered[0]["payload"]["message"]["data"]) == "pushed"
        # A delivered message is acknowledged, so it must not also be pullable.
        assert (
            client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()["receivedMessages"]
            == []
        )

    def test_failed_delivery_leaves_the_message_for_retry(self, client, topic, monkeypatch):
        async def failing_deliver(endpoint: str, payload: dict) -> bool:
            del endpoint, payload
            return False

        monkeypatch.setattr(client.app.state.context.pubsub.push, "deliver", failing_deliver)
        client.put(
            SUBSCRIPTION,
            json={
                "topic": topic,
                "pushConfig": {"pushEndpoint": "http://localhost:9/hook"},
                # Zero deadline so the failed delivery's lease expires immediately and the
                # message is pullable again, which is what a real retry would observe.
                "ackDeadlineSeconds": 0,
            },
        )
        client.post(f"{TOPIC}:publish", json={"messages": [{"data": _encode("x")}]})

        remaining = client.post(f"{SUBSCRIPTION}:pull", json={"maxMessages": 10}).json()
        assert len(remaining["receivedMessages"]) == 1


def _encode(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _decode(data: str) -> str:
    return base64.b64decode(data).decode()
