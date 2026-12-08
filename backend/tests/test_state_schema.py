import pytest
from app.orchestration import agent
from app.orchestration.state_schema import SCHEMAS, validate_output


def test_every_enabled_tool_declares_a_schema():
    for name, tl in agent.REGISTRY.items():
        if tl.kind != "disabled":
            assert name in SCHEMAS, name


def test_valid_outputs_pass():
    validate_output("load_lecture", {"n_chars": 10})
    validate_output("retrieve_segments", {"hits": [1, 2]})
    validate_output("verify_quiz", {"support": 0.5})
    validate_output("generate_pack", {"_skip": "cached"})
    validate_output("persist_pack", {})


@pytest.mark.parametrize("tool,out", [
    ("load_lecture", {"n_chars": "10"}),             # wrong type (strict)
    ("load_lecture", {"n_chars": 1, "extra": 1}),    # undeclared key
    ("retrieve_segments", {"hits": ["a"]}),
    ("persist_pack", {"pack": {}}),                  # a persist step must not smuggle data into state
    ("generate_pack", {"_skip": "x", "pack": {}}),   # skip must be only the marker
    ("nonexistent", {}),
])
def test_bad_outputs_fail(tool, out):
    with pytest.raises(ValueError):
        validate_output(tool, out)


def test_bad_tool_output_fails_the_step_closed(db, monkeypatch):
    """A tool that returns an undeclared key stops the run with bad_step_output and nothing leaks into later steps."""
    from sqlalchemy import select
    from app.models import AgentStep
    from app.orchestration.agent import run_goal
    from conftest import FakeProvider, GOOD_PACK, LECTURE, make_user
    u = make_user(db)
    from app.models import Lecture, Subject
    sub = Subject(user_id=u.id, name="مادة")
    db.add(sub)
    db.flush()
    lec = Lecture(user_id=u.id, subject_id=sub.id, title="t", source="text", status="processing", transcript=LECTURE)
    db.add(lec)
    db.commit()
    real = agent.REGISTRY["segment"]
    monkeypatch.setitem(agent.REGISTRY, "segment", agent.Tool(real.name, real.description, real.kind, lambda c: {"n_segs": 1, "sneaky": "x"}))
    p = FakeProvider(GOOD_PACK)
    run = run_goal(db, p, u, "study_pack", "ks", lec.id)
    assert run.status == "failed" and run.error == "bad_step_output" and p.calls == 0
    st = db.scalars(select(AgentStep).where(AgentStep.run_id == run.id, AgentStep.status == "failed")).all()
    assert [x.tool for x in st] == ["segment"] and "sneaky" not in str(st[0].output)
