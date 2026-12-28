import shutil
import subprocess
import unittest
from pathlib import Path


class ReviewWorkloadTest(unittest.TestCase):
    def test_packet_drives_sample_description(self):
        base = Path(__file__).resolve().parents[1] / "apps/hybrid-review"
        script = (base / "app.js").read_text()
        self.assertNotIn("3%", (base / "template.html").read_text() + script)
        self.assertIn("sampleDescription(P.plan)", script)
        if not shutil.which("node"):
            self.skipTest("Node required to execute the dashboard helper")
        code = script[script.index("function sampleDescription"):script.index("function summary()")]
        subprocess.run(["node", "-e", code + """
const assert = require("node:assert/strict");
assert.match(sampleDescription({fraction:0.06, minimum:5}), /6%.*minimum of 5/);
assert.match(sampleDescription({fraction:0.035, minimum:2}), /3[.]5%.*minimum of 2/);
assert.equal(sampleDescription({phase:"calibration"}), "Initial calibration sample.");
assert.equal(sampleDescription({}), "");
"""], check=True)
