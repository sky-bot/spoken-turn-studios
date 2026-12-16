from scripts.report_booking_latency import summarize


def test_latency_report_separates_modes_and_first_turns_and_counts_missing_stages():
    samples = [
        {"mode": "hands-free", "scenario": "confirmation", "firstAfterRefresh": False,
         "lastWordToPlaybackMs": value}
        for value in range(1, 21)
    ]
    samples.extend([
        {"mode": "hands-free", "scenario": "confirmation", "firstAfterRefresh": True,
         "lastWordToPlaybackMs": 99},
        {"mode": "push-to-talk", "scenario": "confirmation", "firstAfterRefresh": False,
         "lastWordToPlaybackMs": 70},
    ])
    rows = summarize(samples)
    assert ("unspecified", "hands-free", "confirmation", "later", 20, "Last word to playback", 20, 10.5, 19) in rows
    assert ("unspecified", "hands-free", "confirmation", "first", 1, "Last word to playback", 1, 99, 99) in rows
    assert ("unspecified", "push-to-talk", "confirmation", "later", 1, "Last word to playback", 1, 70, 70) in rows
    assert ("unspecified", "hands-free", "confirmation", "later", 20, "Extraction", 0, None, None) in rows
