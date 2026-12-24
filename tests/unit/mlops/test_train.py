import json
import types

import pytest

from mlops import train


@pytest.fixture
def fake_modules(monkeypatch):
    """Replaces every trainer. ``calls`` records the order, ``fail`` holds targets that raise."""
    state = types.SimpleNamespace(calls=[], fail={}, result={})

    def import_module(name):
        def run():
            state.calls.append(name)
            if name in state.fail:
                raise state.fail[name]
            return state.result.get(name, [len(state.calls)])
        return types.SimpleNamespace(train=run, run=run)

    monkeypatch.setattr(train.importlib, "import_module", import_module)
    monkeypatch.setattr(train, "describe_models", lambda ids: [
        {"id": i, "name": f"model_{i}", "version": "v", "algorithm": "a", "metrics": {"loss": 0.5}, "data_version": "d",
         "is_active": True} for i in ids])
    return state


def test_all_runs_every_stage_in_dependency_order(fake_modules):
    summary = train.run_pipeline("all")
    assert fake_modules.calls == [
        "ml_engine.training.match_outcome", "ml_engine.training.xg", "recommendation_engine.training",
        "ml_engine.anomaly.detect", "deep_learning.lstm.train", "deep_learning.cnn.train",
        "deep_learning.autoencoders.train"]
    assert [m["id"] for m in summary["models"]] == [1, 2, 3, 4, 5, 6, 7]
    assert {s["status"] for s in summary["stages"]} == {"succeeded"}


@pytest.mark.parametrize("stage", train.STAGES, ids=lambda s: s.key)
def test_needed_stages_come_first(stage):
    order = [s.key for s in train.STAGES]
    assert all(order.index(needed) < order.index(stage.key) for needed in stage.needs)


def test_deep_alone_does_not_retrain_players(fake_modules):
    train.run_pipeline("deep")
    assert fake_modules.calls == ["deep_learning.lstm.train", "deep_learning.cnn.train", "deep_learning.autoencoders.train"]


def test_progress_rises_to_one(fake_modules):
    seen = []
    train.run_pipeline("all", lambda fraction, message: seen.append((fraction, message)))
    fractions = [f for f, _ in seen]
    assert fractions == sorted(fractions) and fractions[0] == 0 and fractions[-1] == 1
    assert seen[0][1] == "Match outcome (1 of 7)"


def test_failure_skips_dependants_and_keeps_the_rest(fake_modules):
    fake_modules.fail["recommendation_engine.training"] = ValueError("no rows")
    with pytest.raises(train.PipelineError) as caught:
        train.run_pipeline("all")
    status = {s["key"]: s["status"] for s in caught.value.summary["stages"]}
    assert status["players"] == "failed" and status["deep_roles"] == "skipped"
    assert status["anomaly"] == status["deep_autoencoder"] == "succeeded"
    assert "deep_learning.cnn.train" not in fake_modules.calls
    assert len(caught.value.summary["models"]) == 5
    message = str(caught.value)
    assert "1 of 7" in message and "Player profiles (ValueError: no rows)" in message and "Playing role network" in message


def test_missing_module_is_a_stage_failure(monkeypatch):
    def missing(name):
        raise ModuleNotFoundError(f"No module named '{name}'")
    monkeypatch.setattr(train.importlib, "import_module", missing)
    with pytest.raises(train.PipelineError, match=r"No module named 'ml_engine\.training\.xg'"):
        train.run_pipeline("xg")


@pytest.mark.parametrize("result", [None, [], ["7"]])
def test_a_trainer_without_model_ids_fails(fake_modules, result):
    fake_modules.result["ml_engine.training.xg"] = result
    with pytest.raises(train.PipelineError, match="must return the registered model ids"):
        train.run_pipeline("xg")


def test_exception_from_progress_callback_stops_the_run(fake_modules):
    class Cancelled(Exception):
        pass

    def cancel_at_third(fraction, message):
        if "(3 of" in message:
            raise Cancelled
    with pytest.raises(Cancelled):
        train.run_pipeline("all", cancel_at_third)
    assert len(fake_modules.calls) == 2


def test_unknown_pipeline():
    with pytest.raises(ValueError, match="Choose one of: match_outcome"):
        train.run_pipeline("everything")


def test_pipelines_match_the_api_contract():
    from typing import get_args

    from backend.schemas.api import TrainIn
    assert set(train.PIPELINES) == set(get_args(TrainIn.model_fields["pipeline"].annotation))


def test_command_line_writes_metrics_only_after_success(fake_modules, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(train, "describe_models", lambda ids: [
        {"id": 1, "name": "xg", "version": "v1", "algorithm": "lightgbm", "data_version": "abc", "is_active": True,
         "metrics": {"brier": 0.07, "nested": {"auc": 0.8}, "note": "text", "bad": float("nan"), "flag": True}}])
    target = tmp_path / "metrics" / "xg.json"
    assert train.main(["--pipeline", "xg", "--metrics-file", str(target)]) == 0
    assert json.loads(target.read_text())["models"]["xg"]["metrics"] == {"brier": 0.07, "nested.auc": 0.8}
    assert "registered #1 xg v1" in capsys.readouterr().out

    target.unlink()
    fake_modules.fail["ml_engine.training.xg"] = RuntimeError("boom")
    assert train.main(["--pipeline", "xg", "--metrics-file", str(target)]) == 1
    assert not target.exists() and "boom" in capsys.readouterr().err
