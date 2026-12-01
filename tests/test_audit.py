import json

from agent_gateway.audit import AuditLog


def test_chain_verifies_and_survives_restart(tmp_path):
    path = tmp_path / "a.jsonl"
    log = AuditLog(path)
    log.append("e1", agent_id="a")
    log.append("e2", agent_id="a")

    reopened = AuditLog(path)
    reopened.append("e3", agent_id="a")

    result = reopened.verify()
    assert result.ok and result.records == 3


def test_editing_a_record_is_detected(tmp_path):
    path = tmp_path / "a.jsonl"
    log = AuditLog(path)
    for i in range(3):
        log.append("event", n=i, decision="denied")

    lines = path.read_text().splitlines()
    tampered = json.loads(lines[1])
    tampered["decision"] = "allowed"
    lines[1] = json.dumps(tampered, sort_keys=True)
    path.write_text("\n".join(lines) + "\n")

    result = log.verify()
    assert not result.ok and result.first_bad_seq == 2


def test_deleting_a_record_is_detected(tmp_path):
    path = tmp_path / "a.jsonl"
    log = AuditLog(path)
    for i in range(4):
        log.append("event", n=i)

    lines = path.read_text().splitlines()
    del lines[1]
    path.write_text("\n".join(lines) + "\n")

    assert not log.verify().ok


def test_empty_log_is_valid(tmp_path):
    assert AuditLog(tmp_path / "none.jsonl").verify().ok
