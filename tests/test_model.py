from datetime import date

import pytest

from garim import Action, Finding, Kind, Masked, Policy, PolicyError, StreamClosed


def test_kind_order_is_detection_priority():
    assert [kind.name for kind in Kind] == [
        "SECRET",
        "EMAIL",
        "RRN",
        "CARD",
        "PHONE",
        "DRIVER_LICENSE",
        "PASSPORT",
        "ACCOUNT",
        "PRIVATE_IP",
    ]


def test_policy_defaults():
    policy = Policy()

    assert policy.kinds == frozenset(Kind)
    assert dict(policy.thresholds) == dict.fromkeys(Kind, 50)
    assert dict(policy.actions) == dict.fromkeys(Kind, Action.LABEL)
    assert policy.rrn_reform_date == date(2020, 10, 5)


def test_policy_keeps_defaults_for_kinds_not_given():
    policy = Policy(thresholds={Kind.RRN: 40}, actions={Kind.RRN: Action.GENERALIZE})

    assert policy.thresholds[Kind.RRN] == 40
    assert policy.thresholds[Kind.PHONE] == 50
    assert policy.actions[Kind.RRN] is Action.GENERALIZE
    assert policy.actions[Kind.PHONE] is Action.LABEL


@pytest.mark.parametrize("kind", [Kind.RRN, Kind.PHONE, Kind.PRIVATE_IP])
def test_generalize_is_allowed_for_supported_kinds(kind):
    assert Policy(actions={kind: Action.GENERALIZE}).actions[kind] is Action.GENERALIZE


@pytest.mark.parametrize("kind", sorted(set(Kind) - {Kind.RRN, Kind.PHONE, Kind.PRIVATE_IP}))
def test_generalize_is_rejected_for_unsupported_kinds(kind):
    with pytest.raises(PolicyError):
        Policy(actions={kind: Action.GENERALIZE})


@pytest.mark.parametrize("threshold", [-1, 101, 50.5, "50", None, True])
def test_invalid_threshold_is_rejected(threshold):
    with pytest.raises(PolicyError):
        Policy(thresholds={Kind.RRN: threshold})


@pytest.mark.parametrize("threshold", [0, 100])
def test_threshold_bounds_are_inclusive(threshold):
    assert Policy(thresholds={Kind.RRN: threshold}).thresholds[Kind.RRN] == threshold


@pytest.mark.parametrize(
    "fields",
    [
        {"kinds": {"address"}},
        {"thresholds": {"address": 50}},
        {"actions": {"address": Action.LABEL}},
        {"actions": {Kind.RRN: "erase"}},
        {"rrn_reform_date": "2020-10-05"},
    ],
)
def test_unknown_names_and_types_are_rejected(fields):
    with pytest.raises(PolicyError):
        Policy(**fields)


def test_policy_cannot_be_changed_after_creation():
    given = {Kind.RRN: 40}
    policy = Policy(thresholds=given)

    given[Kind.RRN] = 90

    assert policy.thresholds[Kind.RRN] == 40
    with pytest.raises(TypeError):
        policy.thresholds[Kind.RRN] = 90
    with pytest.raises(TypeError):
        policy.actions[Kind.RRN] = Action.GENERALIZE
    with pytest.raises(AttributeError):
        policy.kinds = frozenset()


def test_finding_is_immutable_and_masked_unpacks():
    finding = Finding(kind=Kind.RRN, start=0, end=14, score=80, rule="rrn")
    text, findings = Masked("[주민번호]", (finding,))

    assert (text, findings) == ("[주민번호]", (finding,))
    with pytest.raises(AttributeError):
        finding.start = 1


def test_exception_types():
    assert issubclass(PolicyError, ValueError)
    assert issubclass(StreamClosed, RuntimeError)


@pytest.mark.parametrize("fields", [{"kinds": {"가짜 원문"}}, {"actions": {Kind.RRN: "가짜 원문"}}])
def test_errors_name_the_choices_and_not_the_given_value(fields):
    with pytest.raises(PolicyError, match="expected one of") as caught:
        Policy(**fields)

    assert "가짜 원문" not in str(caught.value)
    assert caught.value.__context__ is None
