from shadowseed.benchmark.threshold_review import record_cases


def test_withheld_case_is_in_undamped_top_k_and_changes_one_candidate():
    a = (0.6, "a", "keep")
    b = (0.5, "b", "test")
    c = (0.4, "c", "other")
    pending = []
    history = [("First question", "Earlier answer")]
    record_cases(
        pending, conversation_id="C", turn_index=2, turn={"question": "Next?"},
        history=history, selected=[a, c], undamped=[a, b],
        decision_by_id={
            "a": {"reason": "selected"}, "b": {"reason": "repeat_margin"},
            "c": {"reason": "selected"},
        },
    )
    history.append(("Later question", "Must not be included"))
    by_group = {case.group: case for case in pending}
    withheld = by_group["withheld"]
    assert withheld.candidate_id == "b"
    assert withheld.with_candidate == ("keep", "test")
    assert withheld.without_candidate == ("keep",)
    assert withheld.history == (("First question", "Earlier answer"),)
    assert by_group["admitted"].without_candidate == ("other",)


def test_zero_top_k_cannot_create_a_review_case():
    pending = []
    record_cases(
        pending, conversation_id="C", turn_index=2, turn={"question": "Next?"},
        history=[], selected=[], undamped=[],
        decision_by_id={"x": {"reason": "repeat_margin"}},
    )
    assert pending == []
