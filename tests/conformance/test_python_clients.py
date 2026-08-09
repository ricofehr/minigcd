"""Drive the emulator through the stock google-cloud-* client libraries."""

from __future__ import annotations

import pytest

from minis3ns.domain.universe import S3NS

from .conftest import PROJECT

pytestmark = pytest.mark.conformance


class TestCloudStorageClient:
    @pytest.fixture
    def storage_client(self, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import storage

        return storage.Client(
            project=PROJECT,
            credentials=credentials,
            client_options=ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain),
        )

    def test_bucket_and_blob_round_trip(self, storage_client):
        bucket = storage_client.create_bucket("conformance-bucket", location=S3NS.region)
        assert bucket.location == "U-FRANCE-EAST1"

        blob = bucket.blob("hello.txt")
        blob.upload_from_string("bonjour", content_type="text/plain")
        assert blob.download_as_bytes() == b"bonjour"

        assert [item.name for item in storage_client.list_blobs("conformance-bucket")] == [
            "hello.txt"
        ]

        blob.delete()
        assert not bucket.blob("hello.txt").exists()

    def test_multi_region_location_is_rejected_by_the_parity_rules(self, storage_client):
        from google.api_core import exceptions

        with pytest.raises(exceptions.GoogleAPICallError) as raised:
            storage_client.create_bucket("conformance-eu", location="EU")
        assert "Cloud de Confiance" in str(raised.value)

    def test_prefix_listing_behaves_like_directories(self, storage_client):
        bucket = storage_client.create_bucket("conformance-prefixes", location=S3NS.region)
        for name in ("logs/a.txt", "logs/b.txt", "logs/deep/c.txt"):
            bucket.blob(name).upload_from_string("x")

        iterator = storage_client.list_blobs(bucket, prefix="logs/", delimiter="/")
        names = [blob.name for blob in iterator]
        assert names == ["logs/a.txt", "logs/b.txt"]
        assert iterator.prefixes == {"logs/deep/"}


class TestPubSubClient:
    @pytest.fixture
    def pubsub_clients(self, emulator, monkeypatch):
        pytest.importorskip("grpc")
        monkeypatch.setenv("PUBSUB_EMULATOR_HOST", str(emulator["grpc_endpoint"]))
        from google.cloud import pubsub_v1

        return pubsub_v1.PublisherClient(), pubsub_v1.SubscriberClient()

    def test_publish_and_pull_over_grpc(self, pubsub_clients):
        publisher, subscriber = pubsub_clients
        topic = publisher.topic_path(PROJECT, "conformance-topic")
        subscription = subscriber.subscription_path(PROJECT, "conformance-sub")

        publisher.create_topic(name=topic)
        subscriber.create_subscription(name=subscription, topic=topic)

        message_id = publisher.publish(topic, b"over grpc", origin="conformance").result(timeout=10)
        assert message_id

        response = subscriber.pull(subscription=subscription, max_messages=10, timeout=10)
        assert [item.message.data for item in response.received_messages] == [b"over grpc"]
        assert response.received_messages[0].message.attributes["origin"] == "conformance"

        subscriber.acknowledge(
            subscription=subscription,
            ack_ids=[item.ack_id for item in response.received_messages],
        )
        drained = subscriber.pull(subscription=subscription, max_messages=10, timeout=10)
        assert list(drained.received_messages) == []

    def test_grpc_errors_map_to_api_core_exceptions(self, pubsub_clients):
        from google.api_core import exceptions

        publisher, _ = pubsub_clients
        with pytest.raises(exceptions.NotFound):
            publisher.get_topic(topic=publisher.topic_path(PROJECT, "absent-topic"))


class TestBigQueryClient:
    @pytest.fixture
    def bigquery_client(self, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import bigquery

        return bigquery.Client(
            project=PROJECT,
            credentials=credentials,
            client_options=ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain),
        )

    def test_dataset_table_and_query(self, bigquery_client):
        from google.cloud import bigquery

        dataset = bigquery.Dataset(f"{PROJECT}.conformance")
        dataset.location = S3NS.region.upper()
        bigquery_client.create_dataset(dataset)

        table = bigquery.Table(
            f"{PROJECT}.conformance.events",
            schema=[
                bigquery.SchemaField("id", "INTEGER"),
                bigquery.SchemaField("name", "STRING"),
            ],
        )
        bigquery_client.create_table(table)
        errors = bigquery_client.insert_rows_json(
            table, [{"id": 1, "name": "alpha"}, {"id": 2, "name": "beta"}]
        )
        assert errors == []

        rows = list(
            bigquery_client.query(
                f"SELECT name FROM `{PROJECT}.conformance.events` ORDER BY id"
            ).result()
        )
        assert [row["name"] for row in rows] == ["alpha", "beta"]
