from ecoadapt_exporter.backoff import Backoff


def test_delay_doubles_up_to_the_maximum():
    b = Backoff(1.0, 60.0, rng=lambda: 1.0)  # no jitter: upper bound
    assert [b.next_delay() for _ in range(8)] == [1, 2, 4, 8, 16, 32, 60, 60]


def test_jitter_keeps_delay_between_half_and_full():
    low = Backoff(4.0, 60.0, rng=lambda: 0.0)
    high = Backoff(4.0, 60.0, rng=lambda: 1.0)
    assert (low.next_delay(), high.next_delay()) == (2.0, 4.0)


def test_jitter_spreads_bridges_apart():
    # 100 bridges losing the backend at the same time do not retry together
    delays = {round(Backoff(1.0, 60.0).next_delay(), 3) for _ in range(100)}
    assert len(delays) > 50


def test_reset_starts_again_from_the_minimum():
    b = Backoff(1.0, 60.0, rng=lambda: 1.0)
    for _ in range(5):
        b.next_delay()
    b.reset()
    assert b.next_delay() == 1.0


def test_very_long_outage_does_not_overflow():
    b = Backoff(1.0, 60.0, rng=lambda: 1.0)
    for _ in range(10000):
        delay = b.next_delay()
    assert delay == 60.0
