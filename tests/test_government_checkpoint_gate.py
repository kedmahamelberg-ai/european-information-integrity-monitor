from pathlib import Path
import os
import subprocess
import tempfile
import textwrap
import unittest


class GovernmentCheckpointGate(unittest.TestCase):
    def test_waiting_checkpoint_keeps_its_pages_slot(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/government-source-audit.yml').read_text()
        gate, audit = workflow.split('  checkpoint_gate:\n', 1)[1].split('\n  audit:\n', 1)
        self.assertNotIn('group: pages', gate)
        self.assertIn('needs: checkpoint_gate', audit)
        self.assertIn("needs.checkpoint_gate.outputs.idle == 'true'", audit)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", audit)
        self.assertIn('group: pages', audit)
        self.assertIn('select(.status != "completed")', gate)
        script = textwrap.dedent(gate.split('run: |\n', 1)[1])
        for count, expected in [('0', 'true'), ('1', 'false'), ('2', 'false')]:
            with tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / 'result'
                subprocess.run(['bash', '-c', 'gh() { echo "$COUNT"; }\n' + script],
                               env=dict(os.environ, COUNT=count, GITHUB_OUTPUT=str(output),
                                        GITHUB_REPOSITORY='test/monitor'), check=True)
                self.assertEqual(output.read_text().strip(), 'idle=' + expected)

