"""The human console, from stored threads to a final decision."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from prebind.console.app import create_app
from prebind.console.store import Store
from prebind.protocol.thread import Thread
from prebind.schemas.documents import Citation, Document
from prebind.schemas.messages import (
    Assertion,
    HumanActionPayload,
    QuoteReadyPayload,
    ReferralPayload,
    ReferralReason,
    RuleResult,
    SubmissionPayload,
)
from prebind.schemas.risk import FieldName

TEXT = "Built in 1987. <script>alert('x')</script> & more"
SAME_SITE = {"Origin": "http://localhost"}


def thread(thread_id: str, referral: bool = False) -> Thread:
    document = Document(doc_id="form_01", kind="proposal_form", title="Form", dated=None, text=TEXT)
    t = Thread(thread_id, max_rounds=6, documents=[document])
    year = Assertion(
        field=FieldName.YEAR_BUILT,
        value=1987,
        confidence=0.9,
        citation=Citation(doc_id="form_01", span=(0, 13)),
    )
    t.send("broker", SubmissionPayload(documents=(), assertions=(year,)))
    if referral:
        reason = ReferralReason.CLIENT_UNKNOWN
        t.send("underwriter", ReferralPayload(reason=reason, detail="Not known."))
    else:
        rule = RuleResult(rule="min_year_built", passed=True, detail="Built in 1987")
        t.send("underwriter", QuoteReadyPayload(rules=(rule,)))
    return t


@pytest.fixture
def store(tmp_path: Path) -> Store:
    s = Store(tmp_path / "threads.db")
    s.save(thread("thr_0001"))
    s.save(thread("thr_0002", referral=True))
    return s


@pytest.fixture
def client(store: Store) -> Iterator[TestClient]:
    with TestClient(create_app(store), base_url="http://localhost") as c:
        yield c


def act(client: TestClient, thread_id: str, headers: dict[str, str] = SAME_SITE, **form: str):  # type: ignore[no-untyped-def]
    data = {"target_message_id": "msg_0002", "note": ""} | form
    return client.post(
        f"/threads/{thread_id}/action", data=data, headers=headers, follow_redirects=False
    )


def test_threads_survive_storage(store: Store) -> None:
    original = thread("thr_0003")
    store.save(original)
    loaded = store.load("thr_0003")
    assert loaded.messages == original.messages
    assert (loaded.state, loaded.documents) == (original.state, original.documents)


def test_the_log_cannot_be_edited_or_deleted(store: Store) -> None:
    with sqlite3.connect(store.path) as db:
        for statement in ("UPDATE messages SET body = '{}'", "DELETE FROM messages"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                db.execute(statement)


def test_pages_show_the_thread_and_escape_document_text(client: TestClient) -> None:
    assert "thr_0001" in client.get("/").text
    page = client.get("/threads/thr_0001").text
    assert "<mark" in page and "Built in 1987" in page
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page


def test_approval_closes_the_thread(client: TestClient, store: Store) -> None:
    assert act(client, "thr_0001", action="approve").status_code == 303
    closed = store.load("thr_0001")
    assert closed.state == "closed"
    assert closed.messages[-1].sender == "human"
    assert act(client, "thr_0001", action="approve").status_code == 409  # already closed


def test_edit_needs_an_outcome(client: TestClient, store: Store) -> None:
    assert act(client, "thr_0001", action="edit").status_code == 422
    assert act(client, "thr_0001", action="edit", outcome="decline").status_code == 303
    assert store.load("thr_0001").messages[-1].payload.outcome == "decline"


def test_a_referral_cannot_simply_be_approved(client: TestClient, store: Store) -> None:
    assert act(client, "thr_0002", action="approve").status_code == 409
    assert store.load("thr_0002").state == "awaiting_human"
    assert 'value="approve"' not in client.get("/threads/thr_0002").text


@pytest.mark.parametrize("headers", [{}, {"Origin": "http://evil.example"}, {"Origin": "null"}])
def test_posts_from_elsewhere_are_refused(
    client: TestClient, store: Store, headers: dict[str, str]
) -> None:
    assert act(client, "thr_0001", headers=headers, action="approve").status_code == 403
    assert store.load("thr_0001").state == "awaiting_human"


def test_unknown_threads_and_hosts_are_refused(client: TestClient) -> None:
    assert client.get("/threads/thr_9999").status_code == 404
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_two_people_cannot_both_decide(store: Store) -> None:
    first, second = store.load("thr_0001"), store.load("thr_0001")
    decision = HumanActionPayload(action="approve", target_message_id="msg_0002")
    first.send("human", decision)
    second.send("human", decision)
    store.save(first)
    with pytest.raises(sqlite3.IntegrityError):
        store.save(second)
