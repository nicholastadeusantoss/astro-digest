from astro_digest.arxiv_client import RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def test_rate_limiter_enforces_min_interval():
    fake = FakeClock()
    limiter = RateLimiter(3.0, clock=fake.clock, sleep=fake.sleep)
    limiter.wait()          # primeira chamada não espera
    fake.now += 1.0         # 1s depois...
    limiter.wait()          # ...precisa esperar mais 2s
    assert fake.slept == [2.0]
