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


class TestComputeClient:
    """google-cloud-compute waits on real Operation objects, so the LRO shape is exercised."""

    @pytest.fixture
    def compute_clients(self, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import compute_v1

        options = ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain)
        common = {"credentials": credentials, "client_options": options}
        return {
            "networks": compute_v1.NetworksClient(**common),
            "subnetworks": compute_v1.SubnetworksClient(**common),
            "instances": compute_v1.InstancesClient(**common),
            "disks": compute_v1.DisksClient(**common),
            "machine_types": compute_v1.MachineTypesClient(**common),
        }

    def test_machine_type_catalogue_is_the_s3ns_one(self, compute_clients):
        names = {
            machine.name
            for machine in compute_clients["machine_types"].list(
                project=PROJECT, zone=f"{S3NS.region}-a"
            )
        }
        assert "c3-standard-4" in names
        assert not any(name.startswith("e2-") for name in names)

    def test_network_subnetwork_and_instance_round_trip(self, compute_clients):
        from google.cloud import compute_v1

        zone = f"{S3NS.region}-a"
        compute_clients["networks"].insert(
            project=PROJECT,
            network_resource=compute_v1.Network(name="conf-vpc", auto_create_subnetworks=False),
        )
        compute_clients["subnetworks"].insert(
            project=PROJECT,
            region=S3NS.region,
            subnetwork_resource=compute_v1.Subnetwork(
                name="conf-subnet", network="conf-vpc", ip_cidr_range="10.20.0.0/24"
            ),
        )

        instance = compute_v1.Instance(
            name="conf-vm",
            machine_type=f"zones/{zone}/machineTypes/c3-standard-4",
            disks=[
                compute_v1.AttachedDisk(
                    boot=True,
                    auto_delete=True,
                    initialize_params=compute_v1.AttachedDiskInitializeParams(disk_size_gb=50),
                )
            ],
            network_interfaces=[
                compute_v1.NetworkInterface(network="conf-vpc", subnetwork="conf-subnet")
            ],
        )
        compute_clients["instances"].insert(project=PROJECT, zone=zone, instance_resource=instance)

        fetched = compute_clients["instances"].get(project=PROJECT, zone=zone, instance="conf-vm")
        assert fetched.status == "RUNNING"
        assert fetched.network_interfaces[0].network_i_p.startswith("10.20.0.")

        boot_disk = compute_clients["disks"].get(project=PROJECT, zone=zone, disk="conf-vm")
        assert boot_disk.size_gb == 50

        compute_clients["instances"].delete(project=PROJECT, zone=zone, instance="conf-vm")
        with pytest.raises(Exception):
            compute_clients["instances"].get(project=PROJECT, zone=zone, instance="conf-vm")

    def test_unavailable_machine_type_surfaces_the_parity_error(self, compute_clients):
        from google.api_core import exceptions
        from google.cloud import compute_v1

        compute_clients["networks"].insert(
            project=PROJECT, network_resource=compute_v1.Network(name="conf-vpc2")
        )
        with pytest.raises(exceptions.GoogleAPICallError) as raised:
            compute_clients["instances"].insert(
                project=PROJECT,
                zone=f"{S3NS.region}-a",
                instance_resource=compute_v1.Instance(
                    name="conf-bad",
                    machine_type="e2-medium",
                    network_interfaces=[compute_v1.NetworkInterface(network="conf-vpc2")],
                ),
            )
        assert "Cloud de Confiance" in str(raised.value)


class TestContainerClient:
    @pytest.fixture
    def cluster_manager(self, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import container_v1

        # The GKE client defaults to gRPC; the emulator serves container v1 over REST on the
        # shared HTTP port, so the REST transport is the one to exercise.
        return container_v1.ClusterManagerClient(
            credentials=credentials,
            transport="rest",
            client_options=ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain),
        )

    def test_autopilot_cluster_round_trip(self, cluster_manager, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import compute_v1, container_v1

        # The cluster's VPC has to exist: GKE enforces the "no default network" rule too.
        compute_v1.NetworksClient(
            credentials=credentials,
            client_options=ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain),
        ).insert(project=PROJECT, network_resource=compute_v1.Network(name="conf-gke-vpc"))

        parent = f"projects/{PROJECT}/locations/{S3NS.region}"
        cluster_manager.create_cluster(
            parent=parent,
            cluster=container_v1.Cluster(
                name="conf-cluster",
                network="conf-gke-vpc",
                autopilot=container_v1.Autopilot(enabled=True),
                release_channel=container_v1.ReleaseChannel(
                    channel=container_v1.ReleaseChannel.Channel.REGULAR
                ),
            ),
        )

        cluster = cluster_manager.get_cluster(name=f"{parent}/clusters/conf-cluster")
        assert cluster.status == container_v1.Cluster.Status.RUNNING
        assert cluster.autopilot.enabled is True
        assert cluster.workload_identity_config.workload_pool.endswith("s3ns.svc.id.goog")

        cluster_manager.delete_cluster(name=f"{parent}/clusters/conf-cluster")

    def test_standard_cluster_is_refused_by_the_parity_rules(self, cluster_manager):
        from google.api_core import exceptions
        from google.cloud import container_v1

        with pytest.raises(exceptions.GoogleAPICallError) as raised:
            cluster_manager.create_cluster(
                parent=f"projects/{PROJECT}/locations/{S3NS.region}",
                cluster=container_v1.Cluster(
                    name="conf-standard", network="conf-gke-vpc", initial_node_count=3
                ),
            )
        assert "Autopilot" in str(raised.value)


class TestCloudKmsClient:
    """The highest-value new client to prove out.

    Cloud KMS is proto3-JSON over a ``projects/*/locations/*`` path — the exact shape six of
    the newly emulated services share — and it round-trips real ciphertext, so a wire-format
    mistake shows up as a failed decrypt rather than a plausible-looking response.

    The client is driven over REST: its default transport is gRPC, and the emulator serves
    Cloud KMS over HTTP.
    """

    @pytest.fixture
    def kms_client(self, endpoint, credentials):
        from google.api_core.client_options import ClientOptions
        from google.cloud import kms_v1

        return kms_v1.KeyManagementServiceClient(
            credentials=credentials,
            transport="rest",
            client_options=ClientOptions(api_endpoint=endpoint, universe_domain=S3NS.api_domain),
        )

    def test_encrypt_decrypt_round_trip(self, kms_client):
        from google.cloud import kms_v1

        location = f"projects/{PROJECT}/locations/{S3NS.region}"
        kms_client.create_key_ring(
            parent=location, key_ring_id="conf-ring", key_ring=kms_v1.KeyRing()
        )
        key = kms_client.create_crypto_key(
            parent=f"{location}/keyRings/conf-ring",
            crypto_key_id="conf-key",
            crypto_key=kms_v1.CryptoKey(purpose=kms_v1.CryptoKey.CryptoKeyPurpose.ENCRYPT_DECRYPT),
        )
        assert key.version_template.protection_level == kms_v1.ProtectionLevel.SOFTWARE

        plaintext = b"bonjour le cloud de confiance"
        encrypted = kms_client.encrypt(name=key.name, plaintext=plaintext)
        assert encrypted.ciphertext != plaintext

        decrypted = kms_client.decrypt(name=key.name, ciphertext=encrypted.ciphertext)
        assert decrypted.plaintext == plaintext

    def test_hsm_protection_level_is_refused_by_the_parity_rules(self, kms_client):
        from google.api_core import exceptions
        from google.cloud import kms_v1

        location = f"projects/{PROJECT}/locations/{S3NS.region}"
        with pytest.raises(exceptions.GoogleAPICallError) as raised:
            kms_client.create_crypto_key(
                parent=f"{location}/keyRings/conf-ring",
                crypto_key_id="conf-hsm",
                crypto_key=kms_v1.CryptoKey(
                    purpose=kms_v1.CryptoKey.CryptoKeyPurpose.ENCRYPT_DECRYPT,
                    version_template=kms_v1.CryptoKeyVersionTemplate(
                        protection_level=kms_v1.ProtectionLevel.HSM
                    ),
                ),
            )
        assert "Cloud HSM" in str(raised.value)
