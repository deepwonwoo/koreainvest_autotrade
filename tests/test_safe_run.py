from src.engine.trader import safe_run


class _N:
    def __init__(self):
        self.msgs = []

    def send(self, m):
        self.msgs.append(m)


def test_safe_run_catches_and_alerts():
    n = _N()
    out = safe_run(lambda: (_ for _ in ()).throw(RuntimeError("boom")), n, "LIVE")
    assert out is None and any("실패" in m for m in n.msgs)


def test_safe_run_passes_through():
    assert safe_run(lambda: 42, None, "X") == 42
