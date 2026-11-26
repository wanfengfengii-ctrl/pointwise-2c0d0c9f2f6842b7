import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from http.client import RemoteDisconnected

import check_project
from tests.support import Classroom, DESKS, sample


def prepare(school, round_id):
    issued = school.issue(round_id=round_id, mode="comparison").require(201)
    school.load(issued)
    return issued["comparison_id"]


def drop_post(school, desk, path, payload):
    with ThreadPoolExecutor(max_workers=1) as pool:
        with school.pause_reply(desk, "POST", path, drop=True) as gate:
            response = pool.submit(school.request, desk, path, payload)
            if not gate.arrived.wait(5):
                raise AssertionError(f"{desk} did not reach its reply for {path}")
            gate.released.set()
            try:
                response.result(timeout=10)
            except RemoteDisconnected:
                return
            raise AssertionError(f"{desk} did not lose its reply for {path}")


def review_request(school, round_id, review_id, receipts):
    return school.request("office", f"/rounds/{round_id}/reviews", {
        "review_id": review_id, "receipt_ids": [r["receipt_id"] for r in receipts],
        "content": "对照两版句尾的停顿",
    })


def sign_and_reopen(school, round_id, label, comparison_id, first, second):
    assert first["comparison_id"] == second["comparison_id"] == comparison_id
    assert [first["step"], second["step"]] == [1, 2]
    assert second["previous_receipt_id"] == first["receipt_id"]
    review_id = f"{label}-review"
    receipt_ids = [first["receipt_id"], second["receipt_id"]]
    review_request(school, round_id, review_id, [second, first]).require(409)
    review = review_request(school, round_id, review_id, [first, second]).require(201)
    assert review["receipt_ids"] == receipt_ids
    book_id = f"{label}-book"
    book = school.book(round_id, book_id, [review_id]).require(201)
    row, = book["rows"]
    assert row["review"] == review
    assert [hearing["receipt"] for hearing in row["hearings"]] == [first, second]
    seats = {desk_id: seat for seat, desk_id in enumerate(DESKS.values(), 1)}
    originals = dict(zip(("X", "Y"), sample("classroom.json")["takes"], strict=True))
    for hearing in row["hearings"]:
        receipt = hearing["receipt"]
        original = originals[receipt["item_id"]]
        assert hearing["seat"] == seats[receipt["desk_id"]]
        for key in ("take_id", "revision_id", "source_ref", "segment"):
            assert hearing["source"][key] == original[key]
    school.restart("office")
    assert school.request("office", f"/books/{book_id}").require(200) == book
    print(json.dumps(book, ensure_ascii=False))


def transfer_case(school):
    target = "river-transfer"
    other = "other-comparison"
    comparison_id = prepare(school, target)
    prepare(school, other)
    listen_path = f"/rounds/{target}/listen"
    move_path = f"/rounds/{target}/handoff"
    move_request = {"handoff_id": "move-to-beta"}
    school.request("alpha", move_path, {"handoff_id": "too-early"}).require(409)
    first_request = {"request_id": "transfer-x", "item_id": "X"}
    drop_post(school, "alpha", listen_path, first_request)
    drop_post(school, "alpha", move_path, move_request)
    move_result = school.request("alpha", move_path, move_request).require(200)
    ticket = move_result["handoff"]

    school.stop("alpha")
    school.stop("office")
    second_request = {"request_id": "transfer-y", "item_id": "Y"}
    school.request("beta", listen_path, second_request).require(409)
    school.request("beta", listen_path, {**second_request, "item_id": "X", "handoff": ticket}).require(409)
    school.request("beta", f"/rounds/{other}/listen", {**second_request, "handoff": ticket}).require(409)
    school.request("beta", "/listen-receipts/transfer-y").require(404)
    second_request["handoff"] = ticket
    second_result = school.request("beta", listen_path, second_request).require(200)
    second = second_result["receipt"]
    assert second["item_id"] == "Y" and second["desk_id"] == DESKS["beta"]
    assert second["handoff"] == ticket
    school.restart("beta")
    assert school.request("beta", listen_path, second_request).require(200) == second_result
    assert school.request("beta", "/listen-receipts/transfer-y").require(200) == second
    school.request("beta", listen_path, {**second_request, "request_id": "extra-y"}).require(409)

    school.start("alpha")
    school.listen("alpha", target, "late-alpha-y", "Y", status=409)
    school.request("alpha", "/listen-receipts/late-alpha-y").require(404)
    first = school.request("alpha", "/listen-receipts/transfer-x").require(200)
    assert first["item_id"] == "X" and first["desk_id"] == DESKS["alpha"]
    assert school.request("alpha", listen_path, first_request).require(200)["receipt"] == first
    school.request("alpha", listen_path, {**first_request, "item_id": "Y"}).require(409)
    assert school.request("alpha", move_path, move_request).require(200) == move_result
    foreign_first = school.hear("alpha", other, "other-x", "X")
    school.request("alpha", f"/rounds/{other}/handoff", move_request).require(409)

    school.start("office")
    school.import_receipt(second).require(200)
    school.import_receipt(foreign_first).require(200)
    review_request(school, target, "transfer-review", [first, second]).require(409)
    review_request(school, target, "transfer-review", [foreign_first, second]).require(409)
    school.book(target, "transfer-book", ["transfer-review"]).require(409)
    school.import_receipt(first).require(200)
    sign_and_reopen(school, target, "transfer", comparison_id, first, second)


def onsite_case(school):
    target = "river-onsite"
    comparison_id = prepare(school, target)
    first = school.hear("alpha", target, "onsite-y", "Y")
    second = school.hear("alpha", target, "onsite-x", "X")
    school.request("alpha", f"/rounds/{target}/handoff", {"handoff_id": "too-late"}).require(409)
    assert school.hear("alpha", target, "onsite-x", "X") == second
    assert "handoff" not in second
    school.listen("beta", target, "extra-x", "X", status=409)
    for receipt in (first, second):
        school.import_receipt(receipt).require(200)
    sign_and_reopen(school, target, "onsite", comparison_id, first, second)


def main():
    parser = argparse.ArgumentParser(description="Run the classroom handoff rehearsal.")
    parser.add_argument("--with-regression", action="store_true")
    args = parser.parse_args()
    if args.with_regression and check_project.main() != 0:
        return 1
    with Classroom() as school:
        school.register()
        transfer_case(school)
        onsite_case(school)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
