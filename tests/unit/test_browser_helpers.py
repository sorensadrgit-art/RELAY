from relay_worker.browser import child_env, classify_signals, resolver_rules


def test_child_env_keeps_only_runtime_basics() -> None:
    env = {
        "PATH": "/bin",
        "RELAY_WORKER_DATABASE_URL": "postgresql://x",
        "AWS_SECRET_ACCESS_KEY": "k",
        "GITHUB_TOKEN": "t",
        "PLAYWRIGHT_BROWSERS_PATH": "/pw",
        "HOME": "/home/w",
    }
    assert child_env(env) == {"PATH": "/bin", "PLAYWRIGHT_BROWSERS_PATH": "/pw", "HOME": "/home/w"}


def test_resolver_rules_pin_one_host_and_drop_the_rest() -> None:
    assert (
        resolver_rules("a.example", "203.0.113.5")
        == "MAP a.example 203.0.113.5, MAP * ~NOTFOUND"
    )


def test_classify_signals() -> None:
    assert classify_signals(1, 0, 0) == "BROWSER_LOGIN"
    assert classify_signals(0, 1, 0) == "BROWSER_CAPTCHA"
    assert classify_signals(0, 0, 1) == "BROWSER_PAYMENT"
    assert classify_signals(1, 0, 1) == "BROWSER_LOGIN"
    assert classify_signals(0, 0, 0) is None
