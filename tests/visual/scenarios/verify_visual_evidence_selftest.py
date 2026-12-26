"""Unit-test the evidence gate with synthetic files only, never as gameplay proof."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from verify_visual_evidence import ROUTES, validate

SHA = "a" * 40
RUN = "123"


class EvidenceGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.root / "new-scenario.json"
        self.write_json(self.manifest, {"id": "new-scenario", "checkpoints": [
            {"id": "real-checkpoint", "screenshots": ["guest-*.png"]}]})
        self.routes = []
        for suffix, route in ROUTES:
            d = self.root / f"xenia-scenarios-{SHA}{suffix}"
            d.mkdir()
            self.routes.append(d)
            self.write_json(d / "result.json", {
                "commit": SHA, "route": route, "status": "passed", "gameplay_tested": True,
                **{key: True for key in ("title_update_logged", "local_profile_logged",
                    "software_adapter_logged", "plugin_loaded", "mods_menu_visible")},
            })
            self.write_json(d / "scenario.json", {"commit": SHA, "run_id": RUN})
            screenshot = d / "guest-01.png"
            Image.new("RGB", (320, 180), "black").save(screenshot)
            journal = [{"checkpoint": "guest-01", "screenshot": screenshot.name,
                        "sha256": hashlib.sha256(screenshot.read_bytes()).hexdigest()},
                       {"assertion": "real-checkpoint", "passed": True, "screenshot": screenshot.name}]
            (d / "campaign.jsonl").write_text("".join(json.dumps(row) + "\n" for row in journal))

    def write_json(self, path, value):
        path.write_text(json.dumps(value))

    def change(self, path, **changes):
        value = json.loads(path.read_text())
        value.update(changes)
        self.write_json(path, value)

    def verify(self):
        with contextlib.redirect_stdout(io.StringIO()):
            validate(self.root, SHA, RUN, [self.manifest])

    def test_accepts_complete_matching_evidence(self): self.verify()

    def test_wrong_sha(self):
        self.change(self.routes[0] / "result.json", commit="b"*40)
        with self.assertRaisesRegex(ValueError, "Wrong candidate SHA"): self.verify()

    def test_wrong_run(self):
        self.change(self.routes[0] / "scenario.json", run_id="999")
        with self.assertRaisesRegex(ValueError, "Wrong scenario workflow run"): self.verify()

    def test_boot_only(self):
        self.change(self.routes[0] / "result.json", gameplay_tested=False)
        with self.assertRaisesRegex(ValueError, "did not finish with real gameplay"): self.verify()

    def test_missing_named_checkpoint(self):
        self.change(self.manifest, checkpoints=[{"id":"other", "screenshots":["guest-*.png"]}])
        with self.assertRaisesRegex(ValueError, "no verified actual screenshot"): self.verify()

    def test_wrong_pattern(self):
        self.change(self.manifest, checkpoints=[{"id":"real-checkpoint", "screenshots":["other-*.png"]}])
        with self.assertRaisesRegex(ValueError, "no verified actual screenshot"): self.verify()

    def test_modified_frame(self):
        (self.routes[0] / "guest-01.png").write_bytes(b"not a screenshot")
        with self.assertRaisesRegex(ValueError, "hash mismatch"): self.verify()

    def test_failed_assertion(self):
        with (self.routes[0] / "campaign.jsonl").open("a") as journal:
            journal.write(json.dumps({"assertion":"anything", "passed":False}) + "\n")
        with self.assertRaisesRegex(ValueError, "Failed checkpoint"): self.verify()

    def test_spawn_observation_cannot_be_claimed_without_raw_records(self):
        with (self.routes[0] / "campaign.jsonl").open("a") as journal:
            journal.write(json.dumps({
                "assertion": "guest-observation-spawn", "passed": True,
                "screenshot": "guest-01.png", "guest_status_sequence": 7,
                "guest_observation": "observe-00000007.txt",
            }) + "\n")
        with self.assertRaisesRegex(ValueError, "Missing real guest record"):
            self.verify()

    def test_role_rotation_requires_two_raw_states(self):
        self.change(self.manifest, checkpoints=[{"id":"13-two-eligible-humans", "screenshots":["guest-*.png"]}])
        with (self.routes[2] / "campaign.jsonl").open("a") as journal:
            journal.write(json.dumps({"assertion":"13-two-eligible-humans", "passed":True,
                                      "screenshot":"guest-01.png"}) + "\n")
        with self.assertRaisesRegex(ValueError, "no verified actual screenshot"):
            self.verify()
        with (self.routes[2] / "campaign.jsonl").open("a") as journal:
            journal.write(json.dumps({"assertion":"13-two-eligible-humans", "passed":True,
                                      "screenshot":"guest-01.png", "before_sequence":1}) + "\n")
        with self.assertRaisesRegex(ValueError, "Missing real rotation status"):
            self.verify()

    def test_missing_route(self):
        self.routes[1].rename(self.root / "missing")
        with self.assertRaisesRegex(ValueError, "Missing scenario artifact"): self.verify()


if __name__ == "__main__":
    unittest.main()
