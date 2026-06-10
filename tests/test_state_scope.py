"""PAPER 스코프 — dryrun이 LIVE 상태·학습데이터를 오염시키지 않게 분리."""
import src.utils.state as state


def teardown_function():
    state.set_scope("")          # 테스트 후 LIVE(루트)로 복원


def test_paper_scope_redirects_mutable_state(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_DIR", tmp_path)
    state.set_scope("paper")
    state.save_json("risk.json", {"x": 1})
    assert (tmp_path / "paper" / "risk.json").exists()      # paper 하위로
    assert not (tmp_path / "risk.json").exists()            # 루트 오염 없음
    assert state.load_json("risk.json")["x"] == 1


def test_shared_inputs_stay_at_root(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_DIR", tmp_path)
    state.set_scope("paper")
    state.save_json("decision.json", {"target_exposure": 0.5})
    assert (tmp_path / "decision.json").exists()            # 공유 입력은 루트
    assert not (tmp_path / "paper" / "decision.json").exists()


def test_live_scope_is_root(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_DIR", tmp_path)
    state.set_scope("")
    state.save_json("risk.json", {"y": 2})
    assert (tmp_path / "risk.json").exists()
