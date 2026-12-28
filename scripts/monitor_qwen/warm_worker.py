"""One private offline inference process per bounded Mac recovery session."""
import os
from pathlib import Path
import socket
import subprocess


class WarmWorker:
    def __init__(self, interpreter, models):
        self.interpreter = interpreter
        self.models = models
        self.process = None
        self.channel = None

    def __enter__(self):
        return self

    def _start(self):
        self.channel, child = socket.socketpair()
        try:
            self.process = subprocess.Popen(
                [str(self.interpreter), str(Path(__file__).with_name('infer.py')),
                 '--serve', str(self.models), str(child.fileno())],
                pass_fds=(child.fileno(),), stdin=subprocess.PIPE, text=True,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env=dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', OMP_NUM_THREADS='2'))
        finally:
            child.close()

    def infer(self, directory, timeout):
        if self.process is None:
            self._start()
        self.process.stdin.write(str(directory) + '\n')
        self.process.stdin.flush()
        self.channel.settimeout(timeout)
        if self.channel.recv(1) != b'1':
            raise RuntimeError('Local inference stopped before producing a candidate')

    def __exit__(self, *exc):
        if self.process is not None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self.channel is not None:
            self.channel.close()
