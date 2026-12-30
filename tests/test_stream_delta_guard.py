from app.services import paper_stream as stream

def test_metadata_and_deltas(tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "time", type("Clock", (), {"time": lambda: 100}))
    f = stream.Feed(tmp_path)
    f.names = ("A",)
    def send(**data):
        f.receive({"content": [dict(key="A", **data)]})
    book = dict(BID_PRICE=1, ASK_PRICE=1.1, BID_SIZE=2, ASK_SIZE=2)
    send(delayed=False, QUOTE_TIME_MILLIS=90000, **book)
    assert not f.cache and f.queue.empty()
    send(QUOTE_TIME_MILLIS=99000, **book)
    assert f.cache["A"]["BID_PRICE"] == 1
    f.queue.get_nowait()
    send(LAST_PRICE=1.04)
    assert f.queue.empty()
    send(QUOTE_TIME_MILLIS=99500, BID_PRICE=1.01)
    assert f.cache["A"]["ASK_PRICE"] == 1.1
    f.queue.get_nowait()
    send(BID_PRICE=1.02)
    assert not f.cache and f.queue.empty()
    send(delayed=True)
    send(QUOTE_TIME_MILLIS=99900, **book)
    assert not f.cache and f.queue.empty()
