import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "modules/workloads"), str(ROOT / "modules/telemetry")]
from emit import trace_payload
from install import archive_id, stamp_images
from render import chart


class Workloads(unittest.TestCase):
    def test_rollout_stamp_accepts_null_or_existing_helm_annotations(self):
        for initial in (None, {"example": "keep"}):
            template = {
                "metadata": {"annotations": initial},
                "spec": {"containers": [{"image": "example"}]},
            }
            resources = {
                "items": [{"kind": "Deployment", "spec": {"template": template}}]
            }
            stamp_images(resources, {"example": "digest"})
            result = template["metadata"]["annotations"]
            self.assertIn("stean.invalid/image-set", result)
            if initial:
                self.assertEqual(result["example"], "keep")

    def test_archive_verifies_the_named_image_configuration(self):
        tag = "localhost/stean/test:locked"
        config = b'{"architecture":"amd64","os":"linux"}'
        manifest = json.dumps([{"RepoTags": [tag], "Config": "image.json"}]).encode()
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "image.tar"
            with tarfile.open(path, "w") as archive:
                for name, data in [("manifest.json", manifest), ("image.json", config)]:
                    item = tarfile.TarInfo(name)
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
            self.assertEqual(
                archive_id(path, tag), "sha256:" + hashlib.sha256(config).hexdigest()
            )
            with self.assertRaises(ValueError):
                archive_id(path, "localhost/stean/another:locked")

    def test_homarr_replaces_existing_environment_variables(self):
        image = json.loads((ROOT / "modules/workloads/images.json").read_text())[
            "homarr-workload"
        ]
        env = [
            {"name": key, "value": "upstream"}
            for key in ("NO_EXTERNAL_CONNECTION", "NEXTAUTH_URL")
        ]
        obj = {
            "kind": "Deployment",
            "metadata": {"name": "homarr-workload"},
            "spec": {
                "template": {
                    "spec": {
                        "containers": [{"name": "web", "image": image, "env": env}]
                    }
                }
            },
        }
        container = chart(obj)["spec"]["template"]["spec"]["containers"][0]
        names = [entry["name"] for entry in container["env"]]
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual(container["imagePullPolicy"], "Never")

    def test_synthetic_child_preserves_trace_session_and_parent(self):
        payload = trace_payload(
            "right", "1" * 32, "2" * 16, "3" * 16, "Fixture", 20000000
        )
        root, generation, child = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual(root["traceId"], child["traceId"])
        self.assertEqual(child["parentSpanId"], generation["spanId"])
        self.assertEqual(generation["parentSpanId"],root["spanId"])
        attrs = {a["key"]: a["value"]["stringValue"] for a in child["attributes"]}
        self.assertEqual(
            (attrs["session.id"], attrs["langfuse.observation.type"]),
            ("session-right", "tool"),
        )
