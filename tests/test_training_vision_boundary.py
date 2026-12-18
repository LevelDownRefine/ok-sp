from pathlib import Path
import subprocess
import sys
import unittest


class TrainingVisionBoundaryTest(unittest.TestCase):
    def test_target_recognition_does_not_load_training_runner(self):
        root = Path(__file__).resolve().parents[1]
        code = """
import sys
from src.daily_flow.modules import training_targets
from src.daily_flow.modules.training_vision import Scene

runner = 'src.daily_flow.modules.training_run'
assert runner not in sys.modules

def hit(name, *args):
    return (1, 1) if name in ('hud_h', 'training_gate') else None

assert training_targets.recognize(None, None, hit, training_targets.EXERCISE) == Scene('gate_walk')
assert training_targets.recognize(None, None, hit, training_targets.OFF) == Scene()
assert runner not in sys.modules
"""
        result = subprocess.run([sys.executable, '-c', code], cwd=root,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
