from types import SimpleNamespace


def test_screen_capture_recovers_after_a_settings_read_fails(monkeypatch):
    from argus.recorder import Recorder
    from argus.settings import Settings

    def get_settings():
        if not waits:
            raise OSError("fixture: settings temporarily unavailable")
        return Settings()

    def capture():
        captures.append(True)
        recorder._stop.set()

    def wait(interval):
        if not waits:
            assert recorder.last_error == "fixture: settings temporarily unavailable"
        waits.append(interval)

    waits, captures = [], []
    recorder = Recorder(None, SimpleNamespace(get=get_settings), None, None, None)
    monkeypatch.setattr(recorder, "tick", capture)
    monkeypatch.setattr(recorder._wake, "wait", wait)
    recorder._run()

    assert len(waits) == 2
    assert captures == [True]
    assert recorder.last_error is None
