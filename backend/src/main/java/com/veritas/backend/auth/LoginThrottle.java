package com.veritas.backend.auth;

import com.veritas.backend.exception.TooManyAttemptsException;
import org.springframework.stereotype.Component;

import java.time.Clock;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Counts failed attempts in memory. After 5 failures the key is blocked for 5 minutes.
 * A restart clears the counts, and each server instance has its own counts.
 */
@Component
public class LoginThrottle {

    static final int MAX_FAILURES = 5;
    static final long WINDOW_MS = 5 * 60_000;
    private static final int MAX_KEYS = 10_000;

    private record Attempts(int count, long resetAt) {}

    private final ConcurrentHashMap<String, Attempts> attempts = new ConcurrentHashMap<>();
    private final Clock clock;

    public LoginThrottle() {
        this(Clock.systemUTC());
    }

    LoginThrottle(Clock clock) {
        this.clock = clock;
    }

    /**
     * Reserves an attempt before the password check, so parallel requests cannot pass the limit.
     * Call succeeded() to clear the count.
     */
    public void attempt(String key) {
        long now = clock.millis();
        if (attempts.size() >= MAX_KEYS) attempts.values().removeIf(a -> a.resetAt() <= now);
        Attempts current = attempts.compute(key, (k, old) ->
                old == null || old.resetAt() <= now
                        ? new Attempts(1, now + WINDOW_MS)
                        : new Attempts(old.count() + 1, old.resetAt()));
        if (current.count() > MAX_FAILURES) {
            throw new TooManyAttemptsException(Math.max(1, (current.resetAt() - now + 999) / 1000));
        }
    }

    public void succeeded(String key) {
        attempts.remove(key);
    }
}
